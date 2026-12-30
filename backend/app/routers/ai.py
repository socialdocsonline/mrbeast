"""AI command bar — turn a plain-language instruction into a ready-to-review campaign."""
import datetime as dt

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import User
from ..schemas import CommandIn, CommandOut, SmtpTestOut, AiContentIn, SubjectsOut, PolishOut
from ..security import current_user
from ..rotate import resolve_ai, _call_ai, _parse_json, ai_diagnostics, generate_subjects, polish_email
from ..deliverability import spam_score

router = APIRouter(prefix="/ai", tags=["ai"])

SYSTEM = (
    "You are a marketing-email campaign assistant. Turn the user's instruction into a "
    "complete, ready-to-send campaign. Return ONLY a JSON object with keys: "
    "name (short campaign name), subject (email subject line), html_body (a full, well-"
    "formatted HTML email using {name} for the recipient and {unsubscribe} for the "
    "unsubscribe link), mode ('rotate' if they want it personalized/varied per customer, "
    "else 'stable'), schedule_at (ISO-8601 datetime if they named a clear send time, else "
    "null), audience_note (who they said to send to, in a few words, or null). Write real, "
    "usable copy — not placeholders. No text outside the JSON."
)


@router.post("/test", response_model=SmtpTestOut)
def test_ai(user: User = Depends(current_user), db: Session = Depends(get_db)):
    ok, detail = ai_diagnostics(resolve_ai(db, user.id))
    return SmtpTestOut(ok=ok, detail=detail)


@router.post("/subjects", response_model=SubjectsOut)
def subjects(body: AiContentIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    ai = resolve_ai(db, user.id)
    if not ai.get("key"):
        return SubjectsOut(ok=False, detail="Add your AI key in Settings first.")
    result, reason = generate_subjects(ai, body.subject, body.html_body)
    if not result:
        return SubjectsOut(ok=False, detail=reason)
    return SubjectsOut(ok=True, subjects=result)


@router.post("/polish", response_model=PolishOut)
def polish(body: AiContentIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    # Heuristic spam scan always runs (free, instant); the AI adds pro suggestions.
    scan = spam_score(body.subject, body.html_body)
    ai = resolve_ai(db, user.id)
    out = PolishOut(ok=True, score=scan["score"], issues=scan["issues"])
    if ai.get("key"):
        report, reason = polish_email(ai, body.subject, body.html_body)
        if report:
            out.better_subject = report["better_subject"]
            out.spam_words = report["spam_words"]
            out.tips = report["tips"]
        else:
            out.detail = reason
    else:
        out.detail = "Add your AI key in Settings for AI suggestions (spam scan shown below)."
    return out


@router.post("/command", response_model=CommandOut)
def command(body: CommandIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    ai = resolve_ai(db, user.id)
    if not ai.get("key"):
        return CommandOut(ok=False, detail="Add your AI key in Settings to use the command bar.")
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    user = f"Current time (UTC): {now}\n\nInstruction: {body.instruction}"
    data = _parse_json(_call_ai(ai, SYSTEM, user))
    if not data:
        return CommandOut(ok=False, detail="The AI couldn't draft that — try rephrasing.")
    return CommandOut(
        ok=True,
        name=str(data.get("name", "") or ""),
        subject=str(data.get("subject", "") or ""),
        html_body=str(data.get("html_body", "") or ""),
        mode="rotate" if data.get("mode") == "rotate" else "stable",
        schedule_at=(str(data["schedule_at"]) if data.get("schedule_at") else None),
        audience_note=(str(data["audience_note"]) if data.get("audience_note") else None),
    )
