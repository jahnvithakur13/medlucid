"""Consultation slots and video-call links.

Slots are clinic wall-clock times in India (IST), stored as naive datetimes: Mon-Sat, hourly from 10:00 to 16:00.
A doctor's slot is taken while a 'requested' or 'confirmed' appointment holds it. Video calls use a Jitsi Meet room
with an unguessable name (free, no API key); anyone who has the link can join, so the link is only shown to the
patient and doctor of that appointment."""
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models import Appointment

IST = timezone(timedelta(hours=5, minutes=30))
START_HOUR, END_HOUR = 10, 17       # last slot starts at 16:00
ACTIVE = ("requested", "confirmed")
MIN_LEAD = timedelta(hours=1)


def now_ist() -> datetime:
    return datetime.now(IST).replace(tzinfo=None)


def free_slots(db: Session, doctor_id: int, days: int = 7) -> list[datetime]:
    now = now_ist()
    taken = {a.scheduled_time for a in db.query(Appointment).filter(
        Appointment.doctor_id == doctor_id, Appointment.status.in_(ACTIVE), Appointment.scheduled_time.isnot(None)).all()}
    out = []
    for offset in range(days + 1):
        day = (now + timedelta(days=offset)).replace(hour=0, minute=0, second=0, microsecond=0)
        if day.weekday() == 6:  # Sunday
            continue
        for hour in range(START_HOUR, END_HOUR):
            slot = day.replace(hour=hour)
            if slot >= now + MIN_LEAD and slot not in taken:
                out.append(slot)
    return out


def normalise(value: datetime) -> datetime:
    """Accept naive or timezone-aware input; slots are compared as IST wall-clock time."""
    if value.tzinfo:
        value = value.astimezone(IST).replace(tzinfo=None)
    return value.replace(second=0, microsecond=0)


def require_free_slot(db: Session, doctor_id: int, when: datetime) -> datetime:
    when = normalise(when)
    if when not in free_slots(db, doctor_id, days=14):
        raise HTTPException(status_code=409, detail="That time is no longer available. Please pick another slot.")
    return when


def new_meeting_token() -> str:
    return secrets.token_urlsafe(10)


def join_url(appt: Appointment) -> str | None:
    if appt.mode == "video" and appt.status == "confirmed" and appt.meeting_token:
        return f"https://meet.jit.si/MedLucid-{appt.meeting_token}"
    return None
