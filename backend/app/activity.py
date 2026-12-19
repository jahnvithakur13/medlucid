"""Writes the admin-visible activity history and chat records."""
from sqlalchemy.orm import Session

from app.models import ActivityLog, ChatMessage, User


def log(db: Session, actor: User | None, action: str, case_id: int | None = None, detail: str | None = None, role: str | None = None):
    db.add(ActivityLog(actor_id=actor.id if actor else None, actor_role=(actor.role.value if actor else (role or "system")),
                       action=action, case_id=case_id, detail=(detail or None) and detail[:500]))
    db.commit()


def save_chat(db: Session, user: User, bot: str, user_text: str, reply: str):
    db.add(ChatMessage(user_id=user.id, bot=bot, role="user", content=user_text[:2000]))
    db.add(ChatMessage(user_id=user.id, bot=bot, role="assistant", content=reply[:4000]))
    db.commit()
