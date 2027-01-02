"""The send engine. Idempotent, per-provider paced, soft-failure backoff, dry-run —
plus optional open/click tracking and two-phase A/B subject testing."""
import datetime as dt
import re
import time
import uuid
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor, wait as futures_wait
from urllib.parse import quote

from sqlalchemy import select, update

from .database import SessionLocal
from .homoglyphs import to_homoglyphs
from .subjects import is_clean_subject
from .models import Campaign, Recipient, Suppression
from .smtp_client import SenderPool, provider_of, resolve_pool, get_or_create_settings
from .rotate import rotate_email, resolve_ai, name_from_email
from .tokens import unsub_token, track_token


def _merge(text: str, name: str | None) -> str:
    who = name or "there"
    return text.replace("{first_name}", who).replace("{name}", who)


def subject_as_sent(subject: str, homoglyph: bool) -> str:
    """The subject an email goes out with: the one chosen for it, written with
    look-alike letters when the campaign uses them."""
    return to_homoglyphs(subject) if homoglyph else subject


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


def _in_charge(db, campaign, run) -> bool:
    """True while this job may keep sending the campaign: it has not been stopped, and
    no other job has taken the campaign over. Read with a plain query so nothing that
    is waiting to be saved gets lost or written early."""
    with db.no_autoflush:
        state = db.execute(
            select(Campaign.status, Campaign.run_id).where(Campaign.id == campaign.id)
        ).one()
    return state.status != "stopped" and (run is None or state.run_id == run)


def _taken_over(db, campaign, run) -> bool:
    """True when another job has taken charge of this campaign."""
    if run is None:
        return False
    with db.no_autoflush:
        current = db.execute(select(Campaign.run_id).where(Campaign.id == campaign.id)).scalar()
    return current != run


def _claim(db, campaign) -> str:
    """Take charge of sending this campaign. A job that is still sending it notices the
    change at its next email and steps aside, so two jobs never send the same one."""
    run = uuid.uuid4().hex
    campaign.run_id = run
    db.commit()
    return run


def _deliver(db, pool, campaign, recipients, srow, ai, use_ai, subj_fn, run=None):
    """Throttled, crash-safe delivery. AI rewriting (the slow part) runs across a thread
    pool so a big list finishes in a fraction of the time; the SMTP send itself stays
    sequential and paced to your limit, so deliverability is never put at risk.

    Emails go out as they become ready. Preparing one (writing it with the AI, adding
    tracking and the footer) can take seconds for one recipient and moments for the
    next, so a slow one no longer holds up every email behind it.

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
    homoglyph = bool(campaign.homoglyph_subject)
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
                # The AI's own subject is used only when it has no spam sign. When it is
                # set aside, the email goes out under the campaign's subject, with the
                # recipient's name filled in.
                if not is_clean_subject(subject):
                    subject = _merge(base_subject, name)
        if track and public_url:
            body = _track(body, cid, email, public_url)
        body = _footer(body, email, srow, uid)
        if preheader:
            body = _preheader(preheader) + body
        list_unsub = _unsub_link(srow, email, uid) if public_url else None
        # Applied last, so it covers the AI's own subject and the recipient's name too.
        return subject_as_sent(subject, homoglyph), body, list_unsub

    # Mark suppressed up front; build the (recipient, job) worklist.
    todo = []
    for r in ordered:
        if r.email in suppressed:
            r.status = "skipped"; r.error = "on suppression list"; campaign.skipped += 1
            continue
        name = r.name or (name_from_email(r.email) if mode == "rotate" else None)
        todo.append((r, (r.email, name, subj_fn(r), len(todo))))
    db.commit()  # also saves the skipped rows and the skipped count marked above
    if not todo:
        return

    interval = 1.0 / max(campaign.throttle_per_second, 1)
    cooldown = defaultdict(float)
    next_global = time.monotonic()
    sent_in_batch = 0
    unlogged = {"sent": 0, "failed": 0}  # outcomes reached in memory but not yet saved
    workers = max(1, min(ai.get("concurrency", 10) if use_ai else 1, 32))
    # How many emails may be prepared ahead of the send. Bounded, so a long list does
    # not hold every prepared email in memory at once.
    window = workers * 4

    executor = ThreadPoolExecutor(max_workers=workers)
    ahead = deque()  # (recipient, prepared email) in list order, not sent yet
    upcoming = iter(todo)

    def _prepare_more():
        while len(ahead) < window:
            nxt = next(upcoming, None)
            if nxt is None:
                return
            ahead.append((nxt[0], executor.submit(_render, nxt[1])))

    def _first_ready():
        """The first email in list order that is prepared, or None if none is yet."""
        for entry in ahead:
            if entry[1].done():
                return entry
        return None

    try:
        _prepare_more()
        while ahead:
            if not _in_charge(db, campaign, run):
                break
            entry = _first_ready()
            if entry is None:
                # Nothing is ready yet. Wait on the earliest one, a little at a time,
                # so a stop is noticed quickly.
                futures_wait([ahead[0][1]], timeout=0.5)
                continue
            ahead.remove(entry)
            r, prepared = entry
            _prepare_more()

            try:
                subject, body, list_unsub = prepared.result()
            except Exception as exc:  # noqa: BLE001 — one email failing to prepare must not end the campaign
                r.status = "failed"; r.error = f"{type(exc).__name__}: {exc}"; campaign.failed += 1
                unlogged["failed"] += 1
                continue

            now = time.monotonic()
            wait = max(next_global - now, cooldown[r.provider] - now, 0.0)
            if wait > 0:
                time.sleep(wait)
            if not _in_charge(db, campaign, run):
                break

            # Claim the email and save that before it goes out. The change only succeeds
            # while the row is still pending, so if another job has already taken this
            # email, this job leaves it alone. A crash from here on leaves the row
            # "sending", which the next job closes as "delivery unknown" instead of
            # sending that email a second time.
            claimed = db.execute(
                update(Recipient).where(Recipient.id == r.id, Recipient.status == "pending")
                .values(status="sending").execution_options(synchronize_session="evaluate")
            ).rowcount
            db.commit()
            unlogged = {"sent": 0, "failed": 0}
            if not claimed:
                continue
            try:
                if not campaign.dry_run:
                    pool.send(r.email, r.name, subject, body, list_unsub, attachments=attachments)
                r.status = "sent"; r.sent_at = dt.datetime.now(dt.timezone.utc); campaign.sent += 1
                unlogged["sent"] += 1
            except Exception as exc:  # noqa: BLE001
                r.status = "failed"; r.error = f"{type(exc).__name__}: {exc}"; campaign.failed += 1
                unlogged["failed"] += 1
                cooldown[r.provider] = time.monotonic() + 5.0  # pool already cooled the account
            # The outcome is saved with the next save (the next email's claim or the
            # final save below), not in a save of its own.

            next_global = time.monotonic() + interval
            sent_in_batch += 1
            if sent_in_batch >= campaign.batch_size:
                sent_in_batch = 0
                pool.persist(db)  # checkpoint per-account daily counts
                unlogged = {"sent": 0, "failed": 0}
                time.sleep(campaign.pause_seconds)
    finally:
        for _, prepared in ahead:
            prepared.cancel()
        try:
            executor.shutdown(wait=False, cancel_futures=True)
        except TypeError:  # Python < 3.9
            executor.shutdown(wait=False)
        with db.no_autoflush:
            if _taken_over(db, campaign, run):
                # Another job has this campaign now. Add this job's outcomes reached
                # since the last save to the stored totals (never replace the totals:
                # the other job is adding to them as well), then let go of this job's
                # copy of the totals, which does not know about the other job's emails.
                if unlogged["sent"] or unlogged["failed"]:
                    db.execute(
                        update(Campaign).where(Campaign.id == cid).values(
                            sent=Campaign.sent + unlogged["sent"],
                            failed=Campaign.failed + unlogged["failed"],
                        ).execution_options(synchronize_session=False)
                    )
                db.expunge(campaign)
        db.commit()
        pool.persist(db)


def _close_interrupted(db, campaign, wait_seconds: float = 45.0) -> None:
    """Close emails that were left in the middle of being sent.

    A row is only ever "sending" while a job holds it. A job that is still sending one
    stops as soon as it sees the campaign has changed hands, so wait briefly for rows
    in "sending" to get their final outcome. Whatever is still "sending" after that was
    cut off by a crash or restart: close it as failed. It is deliberately NOT retried,
    because the email may have left before the crash and a resend would double-send."""
    def interrupted():
        return db.query(Recipient).filter(
            Recipient.campaign_id == campaign.id, Recipient.status == "sending"
        ).all()

    deadline = time.monotonic() + wait_seconds
    rows = interrupted()
    while rows and time.monotonic() < deadline:
        time.sleep(1.0)
        rows = interrupted()
    for r in rows:
        r.status = "failed"
        r.error = "Interrupted by a crash or restart. Delivery is unknown — check before resending."
        campaign.failed += 1
    if rows:
        db.commit()


def _finish(db, campaign_id: int, run: str | None) -> None:
    """Mark the campaign done, but only if this job is still the one sending it and it
    was not stopped in the meantime."""
    state = db.execute(
        select(Campaign.status, Campaign.run_id).where(Campaign.id == campaign_id)
    ).one()
    if run is not None and state.run_id != run:
        return
    if state.status == "stopped":
        return
    db.execute(update(Campaign).where(Campaign.id == campaign_id).values(status="done"))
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

        run = _claim(db, c)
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
            _deliver(db, pool, c, test_slice, srow, ai, use_ai, lambda r: c.subject_b if r.variant == "b" else c.subject, run)
            from .queue import task_queue
            when = dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=max(1, c.ab_window_min))
            task_queue.enqueue_at(when, finalize_ab, campaign_id, job_timeout="6h")
            return

        c.status = "sending"; db.commit()
        _deliver(db, pool, c, pending, srow, ai, use_ai, lambda r: c.subject, run)
        _finish(db, campaign_id, run)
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
        c.winner = winner; c.subject = win_subject; c.ab_phase = "sent"
        db.commit()

        run = _claim(db, c)
        _close_interrupted(db, c)
        c.status = "sending"; db.commit()
        ai = resolve_ai(db, c.user_id); srow = get_or_create_settings(db, c.user_id)
        use_ai = c.mode == "rotate" and ai.get("enabled") and not c.dry_run
        remaining = db.query(Recipient).filter(
            Recipient.campaign_id == campaign_id, Recipient.status == "pending", Recipient.variant.is_(None)
        ).all()
        for r in remaining:
            if not r.provider:
                r.provider = provider_of(r.email)
        db.commit()
        _deliver(db, pool, c, remaining, srow, ai, use_ai, lambda r: win_subject, run)
        _finish(db, campaign_id, run)
    finally:
        if pool is not None:
            pool.close()
        db.close()
