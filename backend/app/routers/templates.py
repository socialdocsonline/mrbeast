"""Saved letters you can reuse."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Template, User
from ..schemas import TemplateIn, TemplateOut
from ..security import current_user

router = APIRouter(prefix="/templates", tags=["templates"])


@router.get("", response_model=list[TemplateOut])
def list_templates(_: User = Depends(current_user), db: Session = Depends(get_db)):
    return db.query(Template).order_by(Template.id.desc()).all()


@router.post("", response_model=TemplateOut)
def create_template(body: TemplateIn, _: User = Depends(current_user), db: Session = Depends(get_db)):
    t = Template(name=body.name, subject=body.subject, html_body=body.html_body)
    db.add(t); db.commit(); db.refresh(t)
    return t


@router.delete("/{tid}")
def delete_template(tid: int, _: User = Depends(current_user), db: Session = Depends(get_db)):
    t = db.get(Template, tid)
    if t:
        db.delete(t); db.commit()
    return {"deleted": True}
