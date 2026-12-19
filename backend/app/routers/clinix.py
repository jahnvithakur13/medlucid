from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import activity, clinix, healthbot
from app.database import get_db
from app.dependencies import get_current_user, require_verified_doctor
from app.models import ChatMessage, RoleEnum, User

router = APIRouter(prefix="/clinix", tags=["Clinix"])


def staff(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> User:
    if current_user.role == RoleEnum.admin:
        return current_user
    if current_user.role == RoleEnum.doctor:
        return require_verified_doctor(current_user, db)  # doctors must pass the live registry check
    raise HTTPException(status_code=403, detail="Clinix is for doctors and admins")


class QueryIn(BaseModel):
    action: Optional[str] = None
    text: Optional[str] = Field(default=None, max_length=300)


@router.get("/actions")
def actions(user: User = Depends(staff)):
    return [{"id": a["id"], "label": a["label"]} for a in clinix.ACTIONS[user.role.value]]


@router.get("/history")
def history(user: User = Depends(staff), db: Session = Depends(get_db)):
    rows = db.query(ChatMessage).filter(ChatMessage.user_id == user.id, ChatMessage.bot == "clinix").order_by(ChatMessage.id.desc()).limit(20).all()
    return [{"role": r.role, "content": r.content} for r in reversed(rows)]


@router.post("/query")
def query(payload: QueryIn, user: User = Depends(staff), db: Session = Depends(get_db)):
    role = user.role.value
    if payload.action:
        f, label = clinix.action_filter(role, payload.action)
        if f is None:
            raise HTTPException(status_code=400, detail="Unknown quick action")
        asked = label
    else:
        asked = (payload.text or "").strip()
        if not asked:
            raise HTTPException(status_code=400, detail="Type a request or pick a quick action.")
        healthbot._rate_limit(-user.id)
        f = clinix.parse_request(asked, role)
        if f.get("refuse"):
            out = {"kind": "text", "title": "Clinix", "summary": clinix.REFUSE}
            activity.save_chat(db, user, "clinix", asked, out["summary"])
            return out
    out = clinix.run(db, user, f)
    activity.save_chat(db, user, "clinix", asked, out["summary"])
    return out
