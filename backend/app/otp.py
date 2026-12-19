"""One-time passwords for the second step of login / signup, delivered by email or SMS."""
import base64
import hashlib
import hmac
import json
import logging
import secrets
import smtplib
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timedelta
from email.message import EmailMessage

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.config import settings
from app.models import OtpChallenge, User

log = logging.getLogger("medlucid.otp")


def _hash(challenge_id: str, code: str) -> str:
    key = settings.jwt_secret_key.encode()
    return hmac.new(key, f"{challenge_id}:{code}".encode(), hashlib.sha256).hexdigest()


def mask_email(email: str) -> str:
    name, _, domain = email.partition("@")
    return f"{name[:2]}{'*' * max(len(name) - 2, 1)}@{domain}"


def mask_phone(phone: str) -> str:
    return f"{phone[:3]}{'*' * max(len(phone) - 5, 3)}{phone[-2:]}"


def sms_configured() -> bool:
    return bool(settings.sms_gateway_url) or bool(settings.twilio_account_sid and settings.twilio_auth_token and settings.twilio_from)


def _send_email(user: User, code: str, purpose: str = "login") -> None:
    if not settings.smtp_host or (settings.smtp_user and not settings.smtp_password):
        # Dev fallback only: nothing is shown in the UI. The code appears in the server log.
        log.warning("SMTP not configured - OTP for %s: %s", user.email, code)
        print(f"[MedLucid OTP:email] {user.email}: {code}", flush=True)
        return
    msg = EmailMessage()
    msg["Subject"] = "Your MedLucid password reset code" if purpose == "reset" else "Your MedLucid verification code"
    msg["From"] = settings.smtp_from
    msg["To"] = user.email
    msg.set_content(
        f"Your MedLucid {'password reset' if purpose == 'reset' else 'verification'} code is {code}.\n\n"
        f"It expires in {settings.otp_expire_minutes} minutes. Never share it with anyone. "
        "If this wasn't you, ignore this email - your password has not changed."
    )
    try:
        if settings.smtp_port == 465:
            smtp = smtplib.SMTP_SSL(settings.smtp_host, 465, timeout=15)
        else:
            smtp = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15)
            smtp.ehlo()
            if smtp.has_extn("starttls"):
                smtp.starttls()
                smtp.ehlo()
            elif settings.smtp_host not in ("127.0.0.1", "localhost"):
                raise RuntimeError("SMTP server does not offer TLS; refusing to send credentials/codes in plaintext")
        with smtp:
            if settings.smtp_user:
                smtp.login(settings.smtp_user, settings.smtp_password)
            smtp.send_message(msg)
    except Exception:
        log.exception("Failed to send OTP email")
        raise HTTPException(status_code=502, detail="Could not send the verification email. Please try again.")


def _send_sms_gateway(user: User, body: str) -> None:
    """Android 'SMS Gateway' app in Local Server mode: POST {url}/message with Basic auth."""
    url = settings.sms_gateway_url.rstrip("/") + "/message"
    payload = json.dumps({"textMessage": {"text": body}, "phoneNumbers": [user.phone]}).encode()
    token = base64.b64encode(f"{settings.sms_gateway_user}:{settings.sms_gateway_password}".encode()).decode()
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json", "Authorization": f"Basic {token}"})
    try:
        urllib.request.urlopen(req, timeout=15).read()
    except Exception:
        log.exception("Failed to send OTP via SMS gateway")
        raise HTTPException(status_code=502, detail="Could not send the SMS. Is the phone gateway online? Try email instead.")


def _send_sms(user: User, code: str, purpose: str = "login") -> None:
    body = f"Your MedLucid {'password reset' if purpose == 'reset' else 'verification'} code is {code}. It expires in {settings.otp_expire_minutes} minutes."
    if settings.sms_gateway_url:
        return _send_sms_gateway(user, body)
    url = f"https://api.twilio.com/2010-04-01/Accounts/{settings.twilio_account_sid}/Messages.json"
    data = urllib.parse.urlencode({"To": user.phone, "From": settings.twilio_from, "Body": body}).encode()
    token = base64.b64encode(f"{settings.twilio_account_sid}:{settings.twilio_auth_token}".encode()).decode()
    req = urllib.request.Request(url, data=data, headers={"Authorization": f"Basic {token}"})
    try:
        urllib.request.urlopen(req, timeout=15).read()
    except Exception:
        log.exception("Failed to send OTP SMS")
        raise HTTPException(status_code=502, detail="Could not send the SMS. Please try again or use email.")


def _check_channel(user: User, channel: str) -> None:
    if channel == "sms":
        if not user.phone:
            raise HTTPException(status_code=400, detail="No mobile number is saved on this account. Use email instead.")
        if not sms_configured():
            raise HTTPException(status_code=400, detail="SMS codes are not available right now. Use email instead.")


def _issue(db: Session, user: User, challenge: OtpChallenge) -> dict:
    _check_channel(user, challenge.channel)
    code = f"{secrets.randbelow(10**6):06d}"
    challenge.code_hash = _hash(challenge.id, code)
    challenge.expires_at = datetime.utcnow() + timedelta(minutes=settings.otp_expire_minutes)
    challenge.attempts = 0
    challenge.last_sent_at = datetime.utcnow()
    db.add(challenge)
    db.commit()
    (_send_sms if challenge.channel == "sms" else _send_email)(user, code, challenge.purpose or "login")
    return {
        "otp_required": True,
        "challenge_id": challenge.id,
        "channel": challenge.channel,
        "sent_to": mask_phone(user.phone) if challenge.channel == "sms" else mask_email(user.email),
        "expires_in": settings.otp_expire_minutes * 60,
        "dev_otp": code if settings.otp_dev_mode else None,  # tests only; the UI never displays it
    }


def start_challenge(db: Session, user: User, channel: str = "email", purpose: str = "login") -> dict:
    _check_channel(user, channel)
    db.query(OtpChallenge).filter(OtpChallenge.user_id == user.id, OtpChallenge.used == False,  # noqa: E712
                                  OtpChallenge.purpose == purpose).update({"used": True})
    return _issue(db, user, OtpChallenge(id=uuid.uuid4().hex, user_id=user.id, code_hash="", channel=channel, purpose=purpose))


def recently_sent(db: Session, user: User, purpose: str) -> bool:
    last = (db.query(OtpChallenge).filter(OtpChallenge.user_id == user.id, OtpChallenge.purpose == purpose)
            .order_by(OtpChallenge.created_at.desc()).first())
    return bool(last and (datetime.utcnow() - last.last_sent_at).total_seconds() < settings.otp_resend_cooldown_seconds)


def resend(db: Session, challenge_id: str) -> dict:
    ch = db.get(OtpChallenge, challenge_id)
    if not ch or ch.used:
        raise HTTPException(status_code=400, detail="Verification expired. Please log in again.")
    wait = settings.otp_resend_cooldown_seconds - (datetime.utcnow() - ch.last_sent_at).total_seconds()
    if wait > 0:
        raise HTTPException(status_code=429, detail=f"Wait {int(wait) + 1}s before requesting another code.")
    return _issue(db, db.get(User, ch.user_id), ch)


def verify(db: Session, challenge_id: str, code: str, purpose: str = "login") -> User:
    ch = db.get(OtpChallenge, challenge_id)
    if not ch or ch.used or ch.expires_at < datetime.utcnow() or (ch.purpose or "login") != purpose:
        raise HTTPException(status_code=400, detail="Code expired. Please log in again.")
    if ch.attempts >= settings.otp_max_attempts:
        ch.used = True
        db.commit()
        raise HTTPException(status_code=429, detail="Too many wrong attempts. Please log in again.")
    ch.attempts += 1
    if not hmac.compare_digest(ch.code_hash, _hash(ch.id, code)):
        db.commit()
        raise HTTPException(status_code=400, detail="Incorrect code.")
    ch.used = True
    db.commit()
    return db.get(User, ch.user_id)
