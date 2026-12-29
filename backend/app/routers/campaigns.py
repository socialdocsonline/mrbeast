"""Create a campaign, enqueue it (now or scheduled), and watch it send."""
import datetime as dt

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..models import Campaign, Recipient, User
from ..schemas import CampaignIn, CampaignOut, PreviewOut, PreviewItem, EstimateOut, AdhocPreviewIn
from ..security import current_user
from ..smtp_client import provider_of, get_or_create_settings
from ..rotate import rotate_email, resolve_ai, name_from_email
from ..queue import task_queue
from ..tasks import send_campaign, _merge

router = APIRouter(prefix="/campaigns", tags=["campaigns"])
settings = get_settings()


@router.post("", response_model=CampaignOut)
def create_campaign(body: CampaignIn, _: User = Depends(current_user), db: Session = Depends(get_db)):
    cfg = get_or_create_settings(db)  # throttle defaults come from dashboard settings
    mode = "rotate" if body.mode == "rotate" else "stable"
    campaign = Campaign(
        name=body.name,
        subject=body.subject,
        html_body=body.html_body,
        mode=mode,
        status="draft",
        dry_run=body.dry_run,
        throttle_per_second=body.throttle_per_second or cfg.throttle_per_second,
        batch_size=body.batch_size or cfg.batch_size,
        pause_seconds=body.pause_seconds if body.pause_seconds is not None else cfg.pause_seconds,
        scheduled_at=body.schedule_at,
        track=body.track if body.track is not None else cfg.track_default,
        subject_b=body.subject_b,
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


@router.post("/{campaign_id}/send", response_model=CampaignOut)
def start_send(campaign_id: int, _: User = Depends(current_user), db: Session = Depends(get_db)):
    campaign = db.get(Campaign, campaign_id)
    if campaign is None:
        raise HTTPException(status_code=404, detail="Campaign not found.")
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
def stop_send(campaign_id: int, _: User = Depends(current_user), db: Session = Depends(get_db)):
    campaign = db.get(Campaign, campaign_id)
    if campaign is None:
        raise HTTPException(status_code=404, detail="Campaign not found.")
    campaign.status = "stopped"
    db.commit()
    db.refresh(campaign)
    return campaign


@router.get("", response_model=list[CampaignOut])
def list_campaigns(_: User = Depends(current_user), db: Session = Depends(get_db)):
    return db.query(Campaign).order_by(Campaign.id.desc()).all()


@router.get("/{campaign_id}", response_model=CampaignOut)
def get_campaign(campaign_id: int, _: User = Depends(current_user), db: Session = Depends(get_db)):
    campaign = db.get(Campaign, campaign_id)
    if campaign is None:
        raise HTTPException(status_code=404, detail="Campaign not found.")
    return campaign


@router.post("/preview", response_model=PreviewOut)
def preview_adhoc(body: AdhocPreviewIn, _: User = Depends(current_user), db: Session = Depends(get_db)):
    """Generate a few real samples from unsaved compose content, before creating a campaign."""
    ai = resolve_ai(db)
    items: list[PreviewItem] = []
    note = None
    for r in body.recipients[:3]:
        name = r.name or name_from_email(r.email)
        if body.mode == "rotate" and ai.get("enabled"):
            gen = rotate_email(ai, body.subject, body.html_body, name)
            if gen:
                items.append(PreviewItem(email=r.email, name=name, subject=gen[0], html=gen[1], ai=True))
                continue
            note = "Some samples fell back to Stable (AI validation failed or key/model issue)."
        items.append(PreviewItem(
            email=r.email, name=name,
            subject=_merge(body.subject, name), html=_merge(body.html_body, name), ai=False,
        ))
    if body.mode == "rotate" and not ai.get("enabled"):
        note = "AI is off — enable it in Settings to preview Rotate versions. Showing Stable."
    return PreviewOut(items=items, note=note)


@router.post("/{campaign_id}/preview", response_model=PreviewOut)
def preview_campaign(campaign_id: int, count: int = 3, _: User = Depends(current_user), db: Session = Depends(get_db)):
    """Generate a few real Rotate samples so you can see and approve before sending."""
    campaign = db.get(Campaign, campaign_id)
    if campaign is None:
        raise HTTPException(status_code=404, detail="Campaign not found.")
    recipients = (
        db.query(Recipient).filter(Recipient.campaign_id == campaign_id)
        .order_by(Recipient.id).limit(max(1, min(count, 5))).all()
    )
    ai = resolve_ai(db)
    items: list[PreviewItem] = []
    note = None
    for r in recipients:
        name = r.name or name_from_email(r.email)
        if campaign.mode == "rotate" and ai.get("enabled"):
            gen = rotate_email(ai, campaign.subject, campaign.html_body, name)
            if gen:
                items.append(PreviewItem(email=r.email, name=name, subject=gen[0], html=gen[1], ai=True))
                continue
            note = "Some samples fell back to your Stable copy (AI validation failed or key/model issue)."
        items.append(PreviewItem(
            email=r.email, name=name,
            subject=_merge(campaign.subject, name), html=_merge(campaign.html_body, name), ai=False,
        ))
    if campaign.mode == "rotate" and not ai.get("enabled"):
        note = "AI is off — turn it on in Settings to see Rotate versions. Showing Stable preview."
    return PreviewOut(items=items, note=note)


@router.get("/{campaign_id}/estimate", response_model=EstimateOut)
def estimate_campaign(campaign_id: int, _: User = Depends(current_user), db: Session = Depends(get_db)):
    """Rough AI cost before you send (Rotate only). Stable mode is free."""
    campaign = db.get(Campaign, campaign_id)
    if campaign is None:
        raise HTTPException(status_code=404, detail="Campaign not found.")
    n = campaign.total
    if campaign.mode != "rotate":
        return EstimateOut(recipients=n, est_usd=0.0, per_email_usd=0.0, note="Stable mode uses no AI — $0.")
    # Haiku 5.5: $0.10 / 1M input, $0.50 / 1M output. ~chars/4 = tokens.
    in_tok = len(campaign.html_body) / 4 + 400
    out_tok = len(campaign.html_body) / 4 + 200
    per = in_tok * 0.10 / 1e6 + out_tok * 0.50 / 1e6
    return EstimateOut(
        recipients=n, est_usd=round(per * n, 2), per_email_usd=round(per, 6),
        note="Estimate for Haiku 5.5. Actuals come from the API usage once sent.",
    )
