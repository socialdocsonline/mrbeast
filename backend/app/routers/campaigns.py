"""Create a campaign, enqueue it (now or scheduled), and watch it send."""
import datetime as dt
from concurrent.futures import ThreadPoolExecutor

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..models import Campaign, Recipient, User
from ..schemas import CampaignIn, CampaignOut, PreviewOut, PreviewItem, EstimateOut, AdhocPreviewIn
from ..security import current_user
from ..smtp_client import provider_of, get_or_create_settings
from ..ai_providers import FREE_ACCESS

FREE_PROVIDER = next(iter(FREE_ACCESS))

from ..rotate import rotate_email, rotate_preview, resolve_ai, name_from_email
from ..queue import task_queue
from ..tasks import send_campaign, _merge, subject_as_sent

router = APIRouter(prefix="/campaigns", tags=["campaigns"])
settings = get_settings()


def _owned(db: Session, campaign_id: int, user: User) -> Campaign:
    """Fetch a campaign and guarantee it belongs to this user (404 otherwise, so one
    user can never see or touch another's campaigns)."""
    campaign = db.get(Campaign, campaign_id)
    if campaign is None or campaign.user_id != user.id:
        raise HTTPException(status_code=404, detail="Campaign not found.")
    return campaign


def _render_samples(ai, mode, subject, html_body, pairs, homoglyph=False):
    """Build preview items for (email, name) pairs. In Rotate mode the AI samples are
    generated in parallel so the preview comes back fast instead of one-by-one.
    Returns (items, note). Subjects are shown as they will be sent, so they are
    written with homoglyphs when the campaign uses them."""
    items: list[PreviewItem] = []
    note = None
    if mode == "rotate" and ai.get("enabled"):
        workers = max(1, min(len(pairs), ai.get("concurrency", 10)))
        with ThreadPoolExecutor(max_workers=workers) as ex:
            # Each sample takes the next design in the rotation, as real sends do.
            gens = list(ex.map(
                lambda i: rotate_preview(ai, subject, html_body, pairs[i][1], turn=i),
                range(len(pairs)),
            ))
        for (email, name), (gen, reason) in zip(pairs, gens):
            if gen:
                items.append(PreviewItem(email=email, name=name,
                    subject=subject_as_sent(gen[0], homoglyph), html=gen[1], ai=True))
            else:
                note = f"Fell back to Stable — {reason}"
                items.append(PreviewItem(email=email, name=name,
                    subject=subject_as_sent(_merge(subject, name), homoglyph), html=_merge(html_body, name), ai=False))
    else:
        for email, name in pairs:
            items.append(PreviewItem(email=email, name=name,
                subject=subject_as_sent(_merge(subject, name), homoglyph), html=_merge(html_body, name), ai=False))
        if mode == "rotate" and not ai.get("enabled"):
            note = "AI is off — enable it in Settings to preview Rotate versions. Showing Stable."
    return items, note


@router.post("", response_model=CampaignOut)
def create_campaign(body: CampaignIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    cfg = get_or_create_settings(db, user.id)  # throttle defaults come from this user's settings
    mode = "rotate" if body.mode == "rotate" else "stable"
    campaign = Campaign(
        user_id=user.id,
        name=body.name,
        subject=body.subject,
        html_body=body.html_body,
        preheader=(body.preheader or "")[:300],
        mode=mode,
        status="draft",
        dry_run=body.dry_run,
        throttle_per_second=body.throttle_per_second or cfg.throttle_per_second,
        batch_size=body.batch_size or cfg.batch_size,
        pause_seconds=body.pause_seconds if body.pause_seconds is not None else cfg.pause_seconds,
        scheduled_at=body.schedule_at,
        track=body.track if body.track is not None else cfg.track_default,
        subject_b=body.subject_b,
        homoglyph_subject=body.homoglyph_subject,
        ab_test=bool(body.ab_test and body.subject_b),
        ab_percent=min(max(body.ab_percent, 5), 50),
        ab_window_min=max(body.ab_window_min, 1),
    )
    # De-duplicate within the upload so one address is never queued twice.
    seen: set[str] = set()
    for item in body.recipients:
        email = item.email.lower()
        if email in seen:
            continue
        seen.add(email)
        campaign.recipients.append(
            Recipient(email=email, name=item.name, provider=provider_of(email))
        )
    campaign.total = len(campaign.recipients)
    db.add(campaign)
    db.commit()
    db.refresh(campaign)
    return campaign


@router.post("/{campaign_id}/attachment", response_model=CampaignOut)
async def upload_attachment(campaign_id: int, file: UploadFile = File(...),
                            user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Optional per-campaign attachment. Kept small on purpose — big attachments on a
    bulk blast hurt deliverability and hit the 10MB message limit; use a link instead."""
    campaign = _owned(db, campaign_id, user)
    data = await file.read()
    if len(data) > 50 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Attachment too large (max 50MB). For big files, host it and put a link in the letter.")
    campaign.attachment_name = (file.filename or "attachment")[:255]
    campaign.attachment_type = (file.content_type or "application/octet-stream")[:120]
    campaign.attachment_data = data
    db.commit(); db.refresh(campaign)
    return campaign


@router.delete("/{campaign_id}/attachment", response_model=CampaignOut)
def remove_attachment(campaign_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    campaign = _owned(db, campaign_id, user)
    campaign.attachment_name = None
    campaign.attachment_type = None
    campaign.attachment_data = None
    db.commit(); db.refresh(campaign)
    return campaign


@router.post("/{campaign_id}/send", response_model=CampaignOut)
def start_send(campaign_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    campaign = _owned(db, campaign_id, user)
    if campaign.status in ("queued", "sending", "scheduled"):
        raise HTTPException(status_code=409, detail="Campaign is already running or scheduled.")
    now = dt.datetime.now(dt.timezone.utc)
    sched = campaign.scheduled_at
    if sched is not None and sched.tzinfo is None:
        sched = sched.replace(tzinfo=dt.timezone.utc)
    if sched and sched > now:
        campaign.status = "scheduled"
        db.commit()
        task_queue.enqueue_at(sched, send_campaign, campaign.id, job_timeout="6h")
    else:
        campaign.status = "queued"
        db.commit()
        task_queue.enqueue(send_campaign, campaign.id, job_timeout="6h")
    db.refresh(campaign)
    return campaign


@router.post("/{campaign_id}/stop", response_model=CampaignOut)
def stop_send(campaign_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    campaign = _owned(db, campaign_id, user)
    campaign.status = "stopped"
    db.commit()
    db.refresh(campaign)
    return campaign


@router.get("", response_model=list[CampaignOut])
def list_campaigns(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return db.query(Campaign).filter(Campaign.user_id == user.id).order_by(Campaign.id.desc()).all()


@router.get("/{campaign_id}", response_model=CampaignOut)
def get_campaign(campaign_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _owned(db, campaign_id, user)


@router.post("/preview", response_model=PreviewOut)
def preview_adhoc(body: AdhocPreviewIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Generate a few real samples from unsaved compose content, before creating a campaign."""
    ai = resolve_ai(db, user.id)
    pairs = [(r.email, r.name or name_from_email(r.email)) for r in body.recipients[:10]]
    items, note = _render_samples(ai, body.mode, body.subject, body.html_body, pairs, body.homoglyph_subject)
    return PreviewOut(items=items, note=note)


@router.post("/{campaign_id}/preview", response_model=PreviewOut)
def preview_campaign(campaign_id: int, count: int = 3, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Generate a few real Rotate samples so you can see and approve before sending."""
    campaign = _owned(db, campaign_id, user)
    recipients = (
        db.query(Recipient).filter(Recipient.campaign_id == campaign_id)
        .order_by(Recipient.id).limit(max(1, min(count, 5))).all()
    )
    ai = resolve_ai(db, user.id)
    pairs = [(r.email, r.name or name_from_email(r.email)) for r in recipients]
    items, note = _render_samples(ai, campaign.mode, campaign.subject, campaign.html_body, pairs,
                                   campaign.homoglyph_subject)
    return PreviewOut(items=items, note=note)


@router.get("/{campaign_id}/estimate", response_model=EstimateOut)
def estimate_campaign(campaign_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Rough AI cost before you send (Rotate only). Stable mode is free."""
    campaign = _owned(db, campaign_id, user)
    n = campaign.total
    if campaign.mode != "rotate":
        return EstimateOut(recipients=n, est_usd=0.0, per_email_usd=0.0, note="Stable mode uses no AI — $0.")
    ai = resolve_ai(db, user.id)
    if ai.get("provider") == FREE_PROVIDER:
        return EstimateOut(recipients=n, est_usd=0.0, per_email_usd=0.0, note="AI Horde is free.")
    # A guess at the price of a low-cost uncensored model: $0.15 / 1M tokens sent and
    # $0.60 / 1M generated. ~chars/4 = tokens, plus the instructions the app adds.
    in_tok = len(campaign.html_body) / 4 + 2000
    out_tok = len(campaign.html_body) / 2 + 500
    per = in_tok * 0.15 / 1e6 + out_tok * 0.60 / 1e6
    return EstimateOut(
        recipients=n, est_usd=round(per * n, 2), per_email_usd=round(per, 6),
        note=(
            "Rough guess at the price of a low-cost uncensored model. Prices differ "
            "between providers and models, so check your provider's pricing page."
        ),
    )
