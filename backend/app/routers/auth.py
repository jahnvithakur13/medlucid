from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.auth import hash_password, verify_password, create_access_token
from app.database import get_db
from app.models import OtpChallenge, User, DoctorProfile, RoleEnum, DoctorStatusEnum
from datetime import datetime

from app import activity, nmc, otp
from app.accounts import find_user, contact, placeholder_email
from app.doctors import live_profile, manual_mode
from app.schemas import (UserRegister, UserLogin, TokenResponse, OtpChallengeOut, OtpVerify, OtpResend,
                         ForgotPassword, ResetPassword, password_problems)
import secrets as _secrets

router = APIRouter(prefix="/auth", tags=["Auth"])


@router.post("/register", response_model=OtpChallengeOut, status_code=status.HTTP_201_CREATED)
def register(payload: UserRegister, db: Session = Depends(get_db)):
    if find_user(db, payload.identifier):
        raise HTTPException(status_code=400, detail="An account with this email or mobile number already exists")

    if payload.role == RoleEnum.admin:
        raise HTTPException(
            status_code=403,
            detail="Admin accounts cannot be self-registered (create them with seed_demo.py)",
        )

    if payload.role == RoleEnum.doctor and not payload.nmc_registration_number:
        raise HTTPException(
            status_code=400,
            detail="NMC registration number is required for doctor signup",
        )

    if payload.channel == "sms" and not otp.sms_configured():
        raise HTTPException(status_code=400, detail="SMS codes are not available right now. Sign up with an email address instead.")
    nmc_result, info = None, None
    manual = manual_mode()
    if payload.role == RoleEnum.doctor:
        number = nmc.normalize(payload.nmc_registration_number)
        if db.query(DoctorProfile).filter(DoctorProfile.nmc_registration_number == number).first():
            raise HTTPException(status_code=400, detail="That NMC registration number is already registered")
        if manual:
            if not nmc.FORMAT_RE.match(number):
                raise HTTPException(status_code=400, detail=nmc.MESSAGES[nmc.BAD_FORMAT])
            if not (payload.council or "").strip():
                raise HTTPException(status_code=400, detail="Enter the medical council you are registered with (e.g. Delhi Medical Council).")
        else:
            nmc_result = nmc.verify(number, payload.full_name)
            if not nmc_result.ok:
                raise HTTPException(status_code=400, detail=nmc_result.message + " Check the number and your name as registered with NMC.")
            info = nmc.profile(number)  # official name/specialty/council, stored on the account below
        payload.nmc_registration_number = number

    user = User(
        email=payload.email or placeholder_email(payload.phone),
        hashed_password=hash_password(payload.password),
        # Doctors: the name as registered with the NMC (already matched against what they typed).
        full_name=(info["full_name"] if info else payload.full_name),
        role=payload.role,
        phone=payload.phone,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    doctor_status = None
    if payload.role == RoleEnum.doctor:
        # Account is created but NOT usable as a doctor until an admin verifies it.
        # In production, kick off an async NMC registry check here instead of
        # trusting the number at face value.
        profile = DoctorProfile(
            user_id=user.id,
            nmc_registration_number=payload.nmc_registration_number,
            specialty=info["specialty"] if info else ((payload.specialty or "").strip() or "Hematology"),
            council=info["council"] if info else (payload.council or "").strip(),
            # registry mode: the check above passed and access is re-checked live on every request.
            # manual mode: stays pending until an admin reviews the uploaded documents.
            status=DoctorStatusEnum.pending if manual else DoctorStatusEnum.verified,
        )
        db.add(profile)
        db.commit()
        doctor_status = DoctorStatusEnum.pending

    activity.log(db, user, "signup", detail=f"{payload.role.value} account created")
    return otp.start_challenge(db, user, payload.channel)  # token is issued only after the OTP is verified


@router.post("/login", response_model=TokenResponse)
def login(payload: UserLogin, db: Session = Depends(get_db)):
    user = find_user(db, payload.identifier)
    if not user or not verify_password(payload.password, user.hashed_password):
        activity.log(db, user, "login_failed", detail="wrong password" if user else "unknown account", role=None if user else "unknown")
        raise HTTPException(status_code=401, detail="Incorrect email/mobile number or password")
    # Correct password = logged in. OTP is used only to confirm a new signup and to reset a forgotten password.
    activity.log(db, user, "login")
    return _token_response(db, user)


def _token_response(db: Session, user: User) -> TokenResponse:
    doctor_status, name = None, user.full_name
    if user.role == RoleEnum.doctor:
        profile = db.query(DoctorProfile).filter(DoctorProfile.user_id == user.id).first()
        live = live_profile(profile)
        name = user.full_name or "Doctor"
        if profile and profile.status == DoctorStatusEnum.rejected:
            doctor_status = DoctorStatusEnum.rejected
        else:
            doctor_status = DoctorStatusEnum.verified if live else DoctorStatusEnum.pending  # pending = registry check failing
    token = create_access_token({"sub": str(user.id), "role": user.role.value})
    return TokenResponse(access_token=token, role=user.role, doctor_status=doctor_status,
                         user_id=user.id, full_name=name, email=contact(user))


@router.post("/verify-otp", response_model=TokenResponse)
def verify_otp(payload: OtpVerify, db: Session = Depends(get_db)):
    user = otp.verify(db, payload.challenge_id, payload.otp)
    activity.log(db, user, "contact_verified", detail="signup code confirmed")
    return _token_response(db, user)


@router.post("/resend-otp", response_model=OtpChallengeOut)
def resend_otp(payload: OtpResend, db: Session = Depends(get_db)):
    return otp.resend(db, payload.challenge_id)


@router.post("/forgot-password", response_model=OtpChallengeOut)
def forgot_password(payload: ForgotPassword, db: Session = Depends(get_db)):
    """Always answers the same way, whether or not the account exists (no account enumeration)."""
    channel = "email" if "@" in payload.identifier else "sms"
    generic = {"otp_required": True, "challenge_id": _secrets.token_hex(16), "channel": channel,
               "sent_to": "the email or mobile number you entered, if it has an account",
               "expires_in": 60 * 5, "dev_otp": None}
    user = find_user(db, payload.identifier)
    if not user or otp.recently_sent(db, user, "reset"):
        return generic
    try:
        out = otp.start_challenge(db, user, channel, purpose="reset")
    except HTTPException:
        return generic  # e.g. SMS not configured - do not reveal that the account exists
    return {**out, "sent_to": generic["sent_to"]}


@router.post("/reset-password")
def reset_password(payload: ResetPassword, db: Session = Depends(get_db)):
    ch = db.get(OtpChallenge, payload.challenge_id)  # peek, so a weak password doesn't burn the code
    if ch and not ch.used and (ch.purpose or "") == "reset":
        owner = db.get(User, ch.user_id)
        problems = password_problems(payload.new_password, contact(owner))
        if problems:
            raise HTTPException(status_code=422, detail="Password must " + ", ".join(problems) + ".")
    user = otp.verify(db, payload.challenge_id, payload.otp, purpose="reset")
    user.hashed_password = hash_password(payload.new_password)
    db.commit()
    activity.log(db, user, "password_reset")
    return {"message": "Password updated. You can now log in."}
