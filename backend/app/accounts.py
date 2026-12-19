"""One 'identifier' field = email OR mobile number. Phone-only accounts get a non-deliverable placeholder email
(the users.email column is NOT NULL); it is never shown or mailed."""
import re
from typing import Optional

from pydantic import TypeAdapter, EmailStr
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models import User

PLACEHOLDER_DOMAIN = "phone.medlucid.invalid"
_EMAIL = TypeAdapter(EmailStr)


def parse_identifier(raw: str) -> tuple[str, str]:
    """-> ("email", lowercased email) or ("phone", E.164). Raises ValueError if it is neither."""
    from app.schemas import normalize_phone  # local import: schemas imports this module's constants
    raw = (raw or "").strip()
    if "@" in raw:
        try:
            return "email", str(_EMAIL.validate_python(raw)).lower()
        except Exception:
            raise ValueError("Enter a valid email address or mobile number")
    return "phone", normalize_phone(raw)


def placeholder_email(phone: str) -> str:
    digits = re.sub(r"\D", "", phone)
    return f"{digits}@{PLACEHOLDER_DOMAIN}"


def find_user(db: Session, raw: str) -> Optional[User]:
    try:
        kind, value = parse_identifier(raw)
    except ValueError:
        return None
    if kind == "email":
        return db.query(User).filter(func.lower(User.email) == value).first()
    return db.query(User).filter((User.phone == value) | (User.email == placeholder_email(value))).first()


def contact(user: User) -> str:
    """What to show for this account: the email, or the phone for phone-only accounts."""
    return user.phone if user.email.endswith("@" + PLACEHOLDER_DOMAIN) and user.phone else user.email
