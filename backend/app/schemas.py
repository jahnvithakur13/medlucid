import json
import re
from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, ValidationInfo, field_validator, model_validator

from app.models import RoleEnum, DoctorStatusEnum, CaseStatusEnum, DecisionEnum

ClassName = Literal["Normal", "Minor", "Intermedia", "Major"]


# ---------- Auth ----------
COMMON_PASSWORDS = {"password", "password1", "password123", "qwerty123", "welcome123", "admin123", "letmein123",
                    "iloveyou123", "abc12345", "12345678", "123456789", "medlucid123"}


def password_problems(password: str, email: str = "") -> list[str]:
    problems = []
    if not 8 <= len(password) <= 128:
        problems.append("be 8-128 characters long")
    if not re.search(r"[A-Z]", password):
        problems.append("contain an uppercase letter")
    if not re.search(r"[a-z]", password):
        problems.append("contain a lowercase letter")
    if not re.search(r"\d", password):
        problems.append("contain a number")
    if not re.search(r"[^A-Za-z0-9\s]", password):
        problems.append("contain a special character (e.g. ! @ # $ %)")
    if re.search(r"\s", password):
        problems.append("not contain spaces")
    if password.lower() in COMMON_PASSWORDS:
        problems.append("not be a commonly used password")
    local = email.split("@")[0].lower()
    if len(local) >= 4 and local in password.lower():
        problems.append("not contain your email name")
    return problems


def normalize_phone(raw: str) -> str:
    """-> E.164. A 10-digit Indian mobile (starts 6-9) gets +91; anything else must start with + and a country code."""
    s = re.sub(r"[\s\-()]", "", raw or "")
    if re.fullmatch(r"[6-9]\d{9}", s):
        return "+91" + s
    if re.fullmatch(r"\+91[6-9]\d{9}", s):
        return s
    if re.fullmatch(r"\+(?!91)[1-9]\d{7,14}", s):
        return s
    raise ValueError("Enter a valid mobile number (10-digit Indian number, or +country code)")


class UserRegister(BaseModel):
    identifier: str  # email OR mobile number
    password: str
    full_name: str = Field(min_length=1)
    role: RoleEnum
    nmc_registration_number: Optional[str] = None  # required if role == doctor
    council: Optional[str] = Field(default=None, max_length=100)     # doctors: e.g. "Delhi Medical Council"
    specialty: Optional[str] = Field(default=None, max_length=100)   # doctors: e.g. "Hematology"
    # filled in by the validator below
    email: Optional[str] = None
    phone: Optional[str] = None

    @model_validator(mode="after")
    def _check(self):
        from app.accounts import parse_identifier
        kind, value = parse_identifier(self.identifier)
        self.email, self.phone = (value, None) if kind == "email" else (None, value)
        problems = password_problems(self.password, self.email or "")
        if problems:
            raise ValueError("Password must " + ", ".join(problems) + ".")
        return self

    @property
    def channel(self) -> str:
        return "email" if self.email else "sms"


class UserLogin(BaseModel):
    identifier: str  # email OR mobile number
    password: str


class ForgotPassword(BaseModel):
    identifier: str


class ResetPassword(BaseModel):
    challenge_id: str
    otp: str = Field(min_length=6, max_length=6)
    new_password: str

    @field_validator("new_password")
    @classmethod
    def _strong(cls, v):
        problems = password_problems(v)
        if problems:
            raise ValueError("Password must " + ", ".join(problems) + ".")
        return v


class OtpChallengeOut(BaseModel):
    otp_required: bool = True
    challenge_id: str
    channel: str = "email"
    sent_to: str
    expires_in: int
    dev_otp: Optional[str] = None  # only populated when OTP_DEV_MODE=true


class OtpVerify(BaseModel):
    challenge_id: str
    otp: str = Field(min_length=6, max_length=6)


class OtpResend(BaseModel):
    challenge_id: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: RoleEnum
    doctor_status: Optional[DoctorStatusEnum] = None
    user_id: Optional[int] = None
    full_name: Optional[str] = None
    email: Optional[str] = None


class UserOut(BaseModel):
    id: int
    email: str
    full_name: str
    role: RoleEnum

    class Config:
        from_attributes = True


# ---------- ML ----------
class LabValues(BaseModel):
    """Bounds match medlucid.BOUNDS (gross-error checks, not clinical reference ranges)."""
    # All optional: the patient form only requires the report image. The model runs only when
    # age, Hb, MCV and MCH are all present (see ml_service.can_predict).
    age: Optional[float] = Field(default=None, ge=0, le=120)
    cbc_hb: Optional[float] = Field(default=None, gt=0, le=25, description="Hemoglobin g/dL")
    cbc_mcv: Optional[float] = Field(default=None, ge=30, le=200, description="MCV fL")
    cbc_mch: Optional[float] = Field(default=None, ge=5, le=70, description="MCH pg")
    cbc_hba2: Optional[float] = Field(default=None, ge=0, le=100, description="HbA2 %")
    cbc_hbf: Optional[float] = Field(default=None, ge=0, le=100, description="HbF %")
    cbc_rdw: Optional[float] = Field(default=None, ge=5, le=60, description="RDW-CV % (enables the HbE / alpha screen)")

    def to_model_input(self):
        return {
            "age": self.age,
            "hemoglobin": self.cbc_hb,
            "mcv": self.cbc_mcv,
            "mch": self.cbc_mch,
            "hba2": self.cbc_hba2,
            "hbf": self.cbc_hbf,
            "rdw": self.cbc_rdw,
        }


class Factor(BaseModel):
    feature: str
    label: str
    value: float
    reference_median: float
    contribution: float


class PredictionResult(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    predicted_class: str
    display_label: Optional[str] = None
    confidence: float
    class_probabilities: dict[str, float] = {}
    top_factors: list[Factor] = []
    model_variant: Optional[str] = None
    warning: Optional[str] = None
    clinical_use_allowed: bool = False
    screening: Optional[dict] = None   # HbE / alpha pattern screen; only when RDW was supplied


# ---------- Cases ----------
class CaseCreate(LabValues):
    region: Optional[Literal["Urban", "Rural"]] = None
    family_history_text: Optional[str] = Field(default=None, max_length=2000)
    # Extra health details (stored for the doctor; the model does not use them)
    weight_kg: Optional[float] = Field(default=None, ge=1, le=400)
    blood_type: Optional[Literal["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"]] = None
    bp_systolic: Optional[int] = Field(default=None, ge=50, le=300)
    bp_diastolic: Optional[int] = Field(default=None, ge=30, le=200)
    # blood_smear_image handled separately via file upload endpoint


class PredictionOut(PredictionResult):
    model_config = ConfigDict(protected_namespaces=(), from_attributes=True)

    created_at: Optional[datetime] = None

    @field_validator("class_probabilities", "top_factors", mode="before")
    @classmethod
    def _parse_json(cls, value: Any, info: ValidationInfo):
        if value is None:
            return {} if info.field_name == "class_probabilities" else []
        return json.loads(value) if isinstance(value, str) else value


class CaseOut(BaseModel):
    id: int
    patient_id: int
    patient_name: Optional[str] = None
    assigned_doctor_id: Optional[int] = None
    assigned_doctor_name: Optional[str] = None
    status: CaseStatusEnum
    final_class: Optional[str] = None
    created_at: datetime
    age: Optional[float] = None
    cbc_hb: Optional[float] = None
    cbc_mcv: Optional[float] = None
    cbc_mch: Optional[float] = None
    cbc_hba2: Optional[float] = None
    cbc_hbf: Optional[float] = None
    cbc_rdw: Optional[float] = None
    region: Optional[str] = None
    family_history_text: Optional[str] = None
    weight_kg: Optional[float] = None
    blood_type: Optional[str] = None
    bp_systolic: Optional[int] = None
    bp_diastolic: Optional[int] = None
    has_smear: bool = False
    prediction: Optional[PredictionOut] = None
    screening: Optional[dict] = None

    class Config:
        from_attributes = True


class PatientCaseOut(BaseModel):
    """What a patient may see: inputs, workflow status and the doctor-confirmed class.
    Shows only a coarse normal/abnormal screening flag; NO predicted class, probabilities, confidence or factors (doctor-only)."""
    id: int
    status: CaseStatusEnum
    final_class: Optional[str] = None
    created_at: datetime
    assigned_doctor_id: Optional[int] = None
    assigned_doctor_name: Optional[str] = None
    age: Optional[float] = None
    cbc_hb: Optional[float] = None
    cbc_mcv: Optional[float] = None
    cbc_mch: Optional[float] = None
    cbc_hba2: Optional[float] = None
    cbc_hbf: Optional[float] = None
    region: Optional[str] = None
    family_history_text: Optional[str] = None
    weight_kg: Optional[float] = None
    blood_type: Optional[str] = None
    bp_systolic: Optional[int] = None
    bp_diastolic: Optional[int] = None
    has_smear: bool = False
    # Coarse screening outcome only: "normal" | "abnormal" | "incomplete". No scores, class or factors.
    screening_result: str = "incomplete"

    class Config:
        from_attributes = True


class DoctorDecisionCreate(BaseModel):
    decision: DecisionEnum
    final_class: Optional[ClassName] = None  # required for "modify"
    notes: Optional[str] = None
    referred_to_doctor_id: Optional[int] = None


class DoctorOut(BaseModel):
    user_id: int
    full_name: str
    specialty: Optional[str] = None
    nmc_registration_number: str


# ---------- Appointments ----------
class AppointmentCreate(BaseModel):
    case_id: int
    doctor_id: int
    scheduled_time: Optional[datetime] = None      # omit for a plain "review my case" request
    mode: Optional[Literal["video", "in_person"]] = None


class AppointmentRespond(BaseModel):
    action: Literal["confirm", "decline", "reschedule", "complete"]
    scheduled_time: Optional[datetime] = None      # required for reschedule
    note: Optional[str] = Field(default=None, max_length=500)


class PracticeLocation(BaseModel):
    clinic_name: Optional[str] = Field(default=None, max_length=120)
    clinic_address: Optional[str] = Field(default=None, max_length=250)
    city: Optional[str] = Field(default=None, max_length=80)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)


# ---------- Status updates ----------
class StatusUpdateCreate(BaseModel):
    case_id: int
    update_text: str = Field(min_length=1, max_length=2000)


class DoctorReview(BaseModel):
    checked_register: bool = False      # admin confirms they looked the number up on the NMC / State council register
    note: Optional[str] = Field(default=None, max_length=500)
