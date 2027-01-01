"""The send engine. Idempotent, per-provider paced, soft-failure backoff, dry-run —
plus optional open/click tracking and two-phase A/B subject testing."""
import datetime as dt
import re
import time
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote

from .database import SessionLocal
from .models import Campaign, Recipient, Suppression
from .smtp_client import SenderPool, provider_of, resolve_pool, get_or_create_settings
from .rotate import rotate_email, resolve_ai, name_from_email
from .tokens import unsub_token, track_token


def _merge(text: str, name: str | None) -> str:
    who = name or "there"
    return text.replace("{first_name}", who).replace("{name}", who)


def _track(body: str, cid: int, email: str, public_url: str) -> str:
    """Rewrite links through a click-logger and append an open pixel."""
    tok = track_token(cid, email)
    # Public routes live at the API root (no /api prefix): /t/c/... and /t/o/...
    base = f"{public_url}/t"

    def rl(m):
        q, url = m.group(1), m.group(2)
        if url.startswith("mailto:") or "/unsubscribe?" in url:
            return m.group(0)
        return f'href={q}{base}/c/{cid}/{quote(email)}/{tok}?u={quote(url, safe="")}{q}'

    body = re.sub(r'href=(["\'])(https?://[^"\']*)\1', rl, body, flags=re.I)
    return body + f'<img src="{base}/o/{cid}/{quote(email)}/{tok}" width="1" height="1" alt="" style="display:none">'


def _preheader(text: str) -> str:
    """Hidden inbox-preview line: shows in the inbox list, invisible in the open email."""
    safe = (text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return (
        '<div style="display:none;max-height:0;overflow:hidden;mso-hide:all;'
        'opacity:0;color:transparent;height:0;width:0;font-size:1px;line-height:1px;">'
        f"{safe}&nbsp;&zwnj;&nbsp;&zwnj;&nbsp;&zwnj;&nbsp;&zwnj;&nbsp;&zwnj;</div>"
    )


def _unsub_link(srow, email: str, user_id) -> str:
    u = f"&u={user_id}" if user_id else ""
    return f"{srow.public_url}/unsubscribe?e={quote(email)}&t={unsub_token(email)}{u}"


def _footer(body: str, email: str, srow, user_id=None) -> str:
    if not srow.public_url:
        return body.replace("{unsubscribe}", "#")
    link = _unsub_link(srow, email, user_id)
    if "{unsubscribe}" in body:
        return body.replace("{unsubscribe}", link)
    if not srow.append_unsubscribe:
        return body
    extra = (srow.footer_text + "<br>") if srow.footer_text else ""
    return body + (
        f'<hr style="border:none;border-top:1px solid #ddd;margin:24px 0">'
        f'<p style="font-size:12px;color:#888">{extra}'
        f'<a href="{link}" style="color:#888">Unsubscribe</a></p>'
    )


def _interleave(recipients):
    buckets = defaultdict(deque)
    for r in recipients:
        buckets[r.provider or "other"].append(r)
    order = list(buckets.keys())
    out = []
    while any(buckets[p] for p in order):
        for p in order:
            if buckets[p]:
                out.append(buckets[p].popleft())
    return out


def _deliver(db, pool, campaign, recipients, srow, ai, use_ai, subj_fn):
    """Throttled, crash-safe delivery. AI rewriting (the slow part) runs across a thread
    pool so a big list finishes in a fraction of the time; the SMTP send itself stays
    sequential and paced to your limit, so deliverability is never put at risk.

    Worker threads do pure work only (HTTP to the AI + string building) — they never
    touch the DB session — so this stays thread-safe and crash-safe."""
    if not recipients:
        return
    suppressed = {s.email for s in db.query(Suppression.email).filter(Suppression.user_id == campaign.user_id).all()}
    ordered = _interleave(recipients)

    # Capture plain values so the worker threads never touch the ORM/session.
    html_body = campaign.html_body
    cid = campaign.id
    uid = campaign.user_id
    track = campaign.track
    public_url = srow.public_url
    mode = campaign.mode
    preheader = (campaign.preheader or "").strip()
    attachments = None
    if campaign.attachment_data:
        attachments = [(
            campaign.attachment_name or "attachment",
            campaign.attachment_type or "application/octet-stream",
            campaign.attachment_data,
        )]

    def _render(job):
        """Pure: produce (subject, body, list_unsub) for one recipient. No DB."""
        email, name, base_subject, turn = job
        subject = _merge(base_subject, name)
        body = _merge(html_body, name)
        if use_ai:
            # `turn` moves each email one step along the design rotation; the campaign id
            # gives each campaign a different starting point.
            gen = rotate_email(ai, base_subject, html_body, name, turn=turn, seed=cid)
            if gen:
                subject, body = gen
        if track and public_url:
            body = _track(body, cid, email, public_url)
        body = _footer(body, email, srow, uid)
        if preheader:
            body = _preheader(preheader) + body
        list_unsub = _unsub_link(srow, email, uid) if public_url else None
        return subject, body, list_unsub

    # Mark suppressed up front; build the (recipient, job) worklist.
    todo = []
    for r in ordered:
        if r.email in suppressed:
            r.status = "skipped"; r.error = "on suppression list"; campaign.skipped += 1
            continue
        name = r.name or (name_from_email(r.email) if mode == "rotate" else None)
        todo.append((r, (r.email, name, subj_fn(r), len(todo))))
    db.commit()
    if not todo:
        return

    interval = 1.0 / max(campaign.throttle_per_second, 1)
    cooldown = defaultdict(float)
    next_global = time.monotonic()
    sent_in_batch = 0
    workers = max(1, min(ai.get("concurrency", 10) if use_ai else 1, 32))

    executor = ThreadPoolExecutor(max_workers=workers)
    try:
        # map yields in order while workers render ahead; sending stays paced below.
        rendered = executor.map(_render, [job for _, job in todo])
        for (r, _job), (subject, body, list_unsub) in zip(todo, rendered):
            db.refresh(campaign)
            if campaign.status == "stopped":
                break

            now = time.monotonic()
            wait = max(next_global - now, cooldown[r.provider] - now, 0.0)
            if wait > 0:
                time.sleep(wait)

            r.status = "sending"; db.commit()
            try:
                if not campaign.dry_run:
                    pool.send(r.email, r.name, subject, body, list_unsub, attachments=attachments)
                r.status = "sent"; r.sent_at = dt.datetime.now(dt.timezone.utc); campaign.sent += 1
            except Exception as exc:  # noqa: BLE001
                r.status = "failed"; r.error = f"{type(exc).__name__}: {exc}"; campaign.failed += 1
                cooldown[r.provider] = time.monotonic() + 5.0  # pool already cooled the account
            db.commit()

            next_global = time.monotonic() + interval
            sent_in_batch += 1
            if sent_in_batch >= campaign.batch_size:
                sent_in_batch = 0
                pool.persist(db)  # checkpoint per-account daily counts
                time.sleep(campaign.pause_seconds)
    finally:
        try:
            executor.shutdown(wait=False, cancel_futures=True)
        except TypeError:  # Python < 3.9
            executor.shutdown(wait=False)
        pool.persist(db)


def _close_interrupted(db, campaign) -> None:
    """A row is only ever 'sending' while this job holds it. If the process died in
    between, the row stays 'sending' forever and is never counted. The worker handles
    one job at a time, so any 'sending' row found at the start of a job was cut off by
    a crash or restart: close it as failed. It is deliberately NOT retried, because
    the email may have left before the crash and a resend would double-send."""
    interrupted = db.query(Recipient).filter(
        Recipient.campaign_id == campaign.id, Recipient.status == "sending"
    ).all()
    for r in interrupted:
        r.status = "failed"
        r.error = "Interrupted by a crash or restart. Delivery is unknown — check before resending."
        campaign.failed += 1
    if interrupted:
        db.commit()


def send_campaign(campaign_id: int) -> None:
    db = SessionLocal()
    pool = None
    try:
        c = db.get(Campaign, campaign_id)
        if c is None or c.status in ("done", "stopped"):
            return
        pool = SenderPool(resolve_pool(db, c.user_id)[1])
        ai = resolve_ai(db, c.user_id)
        srow = get_or_create_settings(db, c.user_id)
        use_ai = c.mode == "rotate" and ai.get("enabled") and not c.dry_run

        _close_interrupted(db, c)

        pending = db.query(Recipient).filter(Recipient.campaign_id == campaign_id, Recipient.status == "pending").all()
        for r in pending:
            if not r.provider:
                r.provider = provider_of(r.email)
        db.commit()

        if c.ab_test and c.subject_b and c.ab_phase in ("none", ""):
            # Phase 1: send a test slice split A/B, then schedule the winner send.
            n = max(2, len(pending) * c.ab_percent // 100)
            test_slice = pending[:n]
            for i, r in enumerate(test_slice):
                r.variant = "a" if i % 2 == 0 else "b"
            c.ab_phase = "testing"; c.status = "testing"; db.commit()
            _deliver(db, pool, c, test_slice, srow, ai, use_ai, lambda r: c.subject_b if r.variant == "b" else c.subject)
            from .queue import task_queue
            when = dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=max(1, c.ab_window_min))
            task_queue.enqueue_at(when, finalize_ab, campaign_id, job_timeout="6h")
            return

        c.status = "sending"; db.commit()
        _deliver(db, pool, c, pending, srow, ai, use_ai, lambda r: c.subject)
        c = db.get(Campaign, campaign_id)
        if c.status != "stopped":
            c.status = "done"
        db.commit()
    finally:
        if pool is not None:
            pool.close()
        db.close()


def finalize_ab(campaign_id: int) -> None:
    """Phase 2: pick the subject with more opens and send it to everyone else."""
    db = SessionLocal()
    pool = None
    try:
        c = db.get(Campaign, campaign_id)
        if c is None or c.ab_phase == "sent" or c.status == "stopped":
            return
        pool = SenderPool(resolve_pool(db, c.user_id)[1])
        a = db.query(Recipient).filter(Recipient.campaign_id == campaign_id, Recipient.variant == "a", Recipient.opened == True).count()  # noqa: E712
        b = db.query(Recipient).filter(Recipient.campaign_id == campaign_id, Recipient.variant == "b", Recipient.opened == True).count()  # noqa: E712
        winner = "b" if b > a else "a"
        win_subject = c.subject_b if winner == "b" else c.subject
        c.winner = winner; c.subject = win_subject; c.ab_phase = "sent"; c.status = "sending"; db.commit()

        ai = resolve_ai(db, c.user_id); srow = get_or_create_settings(db, c.user_id)
        use_ai = c.mode == "rotate" and ai.get("enabled") and not c.dry_run
        remaining = db.query(Recipient).filter(
            Recipient.campaign_id == campaign_id, Recipient.status == "pending", Recipient.variant.is_(None)
        ).all()
        for r in remaining:
            if not r.provider:
                r.provider = provider_of(r.email)
        db.commit()
        _deliver(db, pool, c, remaining, srow, ai, use_ai, lambda r: win_subject)
        c = db.get(Campaign, campaign_id)
        if c.status != "stopped":
            c.status = "done"
        db.commit()
    finally:
        if pool is not None:
            pool.close()
        db.close()
