"""Saved letters you can reuse."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Template, User
from ..schemas import TemplateIn, TemplateOut
from ..security import current_user

router = APIRouter(prefix="/templates", tags=["templates"])


@router.get("", response_model=list[TemplateOut])
def list_templates(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return db.query(Template).filter(Template.user_id == user.id).order_by(Template.id.desc()).all()


@router.post("", response_model=TemplateOut)
def create_template(body: TemplateIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    t = Template(
        user_id=user.id, name=body.name, subject=body.subject, html_body=body.html_body,
        mode=body.mode, subject_b=body.subject_b, ab_test=body.ab_test, ab_percent=body.ab_percent,
    )
    db.add(t); db.commit(); db.refresh(t)
    return t


@router.delete("/{tid}")
def delete_template(tid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    t = db.get(Template, tid)
    if t and t.user_id == user.id:
        db.delete(t); db.commit()
    return {"deleted": True}
