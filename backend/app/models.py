import enum
import json
from datetime import datetime

from sqlalchemy import (
    Column, Integer, String, Float, Boolean, DateTime, ForeignKey, Text, Enum, LargeBinary
)
from sqlalchemy.orm import relationship

from app.database import Base


class RoleEnum(str, enum.Enum):
    patient = "patient"
    doctor = "doctor"
    admin = "admin"


class DoctorStatusEnum(str, enum.Enum):
    pending = "pending"       # signed up, NMC check not yet passed
    verified = "verified"     # NMC check passed + admin approved
    rejected = "rejected"


class CaseStatusEnum(str, enum.Enum):
    uploaded = "uploaded"
    predicted = "predicted"
    under_review = "under_review"
    confirmed = "confirmed"
    referred = "referred"


class DecisionEnum(str, enum.Enum):
    accept = "accept"
    modify = "modify"
    reject = "reject"
    refer = "refer"


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    full_name = Column(String, nullable=False)
    role = Column(Enum(RoleEnum), nullable=False)
    phone = Column(String, nullable=True)  # E.164, optional; lets the user receive OTPs by SMS
    created_at = Column(DateTime, default=datetime.utcnow)

    # only populated when role == doctor
    doctor_profile = relationship("DoctorProfile", back_populates="user", uselist=False)


class DoctorProfile(Base):
    __tablename__ = "doctor_profiles"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), unique=True, nullable=False)
    nmc_registration_number = Column(String, nullable=False)
    specialty = Column(String, nullable=True)  # copied from the registry at signup
    council = Column(String, nullable=True)    # issuing medical council, copied from the registry at signup
    status = Column(Enum(DoctorStatusEnum), default=DoctorStatusEnum.pending)
    verified_at = Column(DateTime, nullable=True)
    nmc_check_status = Column(String, nullable=True)      # see app/nmc.py (verified / not_found / ...)
    nmc_checked_at = Column(DateTime, nullable=True)
    approval_note = Column(Text, nullable=True)            # reason when an admin overrides a failed NMC check
    # Manual verification (DOCTOR_VERIFICATION=manual): uploaded documents and what OCR found on the certificate
    certificate_path = Column(String, nullable=True)
    id_path = Column(String, nullable=True)                # deleted as soon as the admin decides (data minimisation)
    docs_uploaded_at = Column(DateTime, nullable=True)
    cert_number_found = Column(Boolean, nullable=True)     # registration number readable on the certificate (None = not checked)
    cert_name_found = Column(Boolean, nullable=True)       # doctor's name readable on the certificate
    # Practice location (set by the doctor; NOT part of the NMC registry) — powers "nearby thalassemia doctors"
    clinic_name = Column(String, nullable=True)
    clinic_address = Column(String, nullable=True)
    city = Column(String, nullable=True)
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)

    user = relationship("User", back_populates="doctor_profile")


class Case(Base):
    """One patient screening case — from upload through to confirmed diagnosis."""
    __tablename__ = "cases"

    id = Column(Integer, primary_key=True, index=True)
    patient_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    assigned_doctor_id = Column(Integer, ForeignKey("users.id"), nullable=True)

    # raw uploaded data references (store files on disk/S3, path here)
    blood_smear_image_path = Column(String, nullable=True)
    age = Column(Float, nullable=True)
    cbc_hb = Column(Float, nullable=True)
    cbc_mcv = Column(Float, nullable=True)
    cbc_mch = Column(Float, nullable=True)
    cbc_hba2 = Column(Float, nullable=True)
    cbc_hbf = Column(Float, nullable=True)
    region = Column(String, nullable=True)  # Urban / Rural — shown for fairness context
    family_history_text = Column(Text, nullable=True)
    weight_kg = Column(Float, nullable=True)
    blood_type = Column(String, nullable=True)
    bp_systolic = Column(Integer, nullable=True)
    bp_diastolic = Column(Integer, nullable=True)

    status = Column(Enum(CaseStatusEnum), default=CaseStatusEnum.uploaded)
    final_class = Column(String, nullable=True)  # doctor-confirmed class
    created_at = Column(DateTime, default=datetime.utcnow)

    patient = relationship("User", foreign_keys=[patient_id])
    assigned_doctor = relationship("User", foreign_keys=[assigned_doctor_id])
    prediction = relationship("Prediction", back_populates="case", uselist=False)
    decisions = relationship("DoctorDecision", back_populates="case")
    screening_row = relationship("CbcScreening", uselist=False)

    @property
    def cbc_rdw(self):
        return self.screening_row.rdw if self.screening_row else None

    @property
    def screening(self):
        """HbE / alpha-thalassemia pattern screen (doctor-only); None when RDW was not supplied."""
        return json.loads(self.screening_row.result) if self.screening_row else None

    @property
    def screening_result(self):
        """Patient-facing screening flag derived from the model: normal / abnormal / incomplete (not enough values)."""
        if not self.prediction:
            return "incomplete"
        return "normal" if self.prediction.predicted_class == "Normal" else "abnormal"

    @property
    def has_smear(self):
        return bool(self.blood_smear_image_path)

    @property
    def patient_name(self):
        return self.patient.full_name if self.patient else None

    @property
    def assigned_doctor_name(self):
        from app.doctors import display_name  # live registry lookup; doctor names are not stored
        return display_name(self.assigned_doctor) if self.assigned_doctor else None


class Prediction(Base):
    """AI output for a case — the provisional, pre-doctor-confirmation result."""
    __tablename__ = "predictions"

    id = Column(Integer, primary_key=True, index=True)
    case_id = Column(Integer, ForeignKey("cases.id"), unique=True, nullable=False)

    predicted_class = Column(String, nullable=False)   # Normal / Minor / Intermedia / Major
    confidence = Column(Float, nullable=False)          # uncalibrated model score, 0.0 - 1.0
    class_probabilities = Column(Text, nullable=True)   # JSON string, e.g. pie chart data
    top_factors = Column(Text, nullable=True)           # JSON string, perturbation explanation
    model_variant = Column(String, nullable=True)       # "full" or "cbc_only"
    warning = Column(Text, nullable=True)
    gradcam_image_path = Column(String, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow)

    case = relationship("Case", back_populates="prediction")


class DoctorDecision(Base):
    """Every accept/modify/reject/refer action — feeds the trust score."""
    __tablename__ = "doctor_decisions"

    id = Column(Integer, primary_key=True, index=True)
    case_id = Column(Integer, ForeignKey("cases.id"), nullable=False)
    doctor_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    decision = Column(Enum(DecisionEnum), nullable=False)
    final_class = Column(String, nullable=True)
    notes = Column(Text, nullable=True)
    referred_to_doctor_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    case = relationship("Case", back_populates="decisions")


class Appointment(Base):
    __tablename__ = "appointments"

    id = Column(Integer, primary_key=True, index=True)
    case_id = Column(Integer, ForeignKey("cases.id"), nullable=False)
    patient_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    doctor_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    scheduled_time = Column(DateTime, nullable=True)
    # booked = plain review request (no time); requested -> confirmed / declined / cancelled -> completed
    status = Column(String, default="booked")
    mode = Column(String, nullable=True)            # video / in_person
    meeting_token = Column(String, nullable=True)   # video room name, set when the doctor confirms
    doctor_note = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class StatusUpdate(Base):
    """Patient-submitted follow-up updates (e.g. post-transfusion status)."""
    __tablename__ = "status_updates"

    id = Column(Integer, primary_key=True, index=True)
    case_id = Column(Integer, ForeignKey("cases.id"), nullable=False)
    patient_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    update_text = Column(Text, nullable=False)
    doctor_seen = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class OtpChallenge(Base):
    """One pending one-time-password check. The code itself is never stored, only its HMAC."""
    __tablename__ = "otp_challenges"

    id = Column(String, primary_key=True)          # random token handed to the browser
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    code_hash = Column(String, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    attempts = Column(Integer, default=0)
    used = Column(Boolean, default=False)
    channel = Column(String, default="email")  # email | sms
    purpose = Column(String, default="login")  # login | reset  (a code only works for its own purpose)
    last_sent_at = Column(DateTime, default=datetime.utcnow)
    created_at = Column(DateTime, default=datetime.utcnow)


class ActivityLog(Base):
    """Who did what, when - shown to the admin as the system history."""
    __tablename__ = "activity_log"

    id = Column(Integer, primary_key=True, index=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    actor_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    actor_role = Column(String, nullable=False, default="system")
    action = Column(String, nullable=False, index=True)
    case_id = Column(Integer, ForeignKey("cases.id"), nullable=True)
    detail = Column(Text, nullable=True)


class ChatMessage(Base):
    """Every Genny (patient) and Clinix (doctor/admin) message, kept for the admin's records."""
    __tablename__ = "chat_messages"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    bot = Column(String, nullable=False)       # genny | clinix
    role = Column(String, nullable=False)      # user | assistant
    content = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)


class CbcScreening(Base):
    """HbE / alpha-thalassemia pattern screen (Thai CBC model). A separate table so existing
    databases pick it up through create_all without a migration."""
    __tablename__ = "cbc_screenings"

    id = Column(Integer, primary_key=True, index=True)
    case_id = Column(Integer, ForeignKey("cases.id"), unique=True, nullable=False)
    rdw = Column(Float, nullable=False)
    result = Column(Text, nullable=False)  # JSON from ml_service.screen
    created_at = Column(DateTime, default=datetime.utcnow)


class SmearAnalysis(Base):
    """Red-cell morphology result for a blood-smear photo attached to a case (doctor-only)."""
    __tablename__ = "smear_analyses"

    id = Column(Integer, primary_key=True, index=True)
    case_id = Column(Integer, ForeignKey("cases.id"), nullable=False, index=True)
    summary = Column(Text, nullable=False)        # JSON from smear_service.analyze, minus the overlay image
    overlay_jpeg = Column(LargeBinary, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
