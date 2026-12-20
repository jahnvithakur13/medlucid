import json

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from pydantic import BaseModel, Field

from app import activity, healthbot, ml_service, nearby, report_reader, scheduling, smear_service, smears, uploads
from app.database import get_db
from app.dependencies import require_role
from app.doctors import verified_doctors, is_verified_doctor, nearby_doctors
from app.models import (
    User, Case, Prediction, Appointment, DoctorProfile, StatusUpdate, RoleEnum, CaseStatusEnum, CbcScreening, SmearAnalysis
)
from app.schemas import CaseCreate, PatientCaseOut, DoctorOut, AppointmentCreate, StatusUpdateCreate

router = APIRouter(prefix="/patient", tags=["Patient"])


@router.post("/cases", response_model=PatientCaseOut)
def create_case(
    payload: CaseCreate,
    current_user: User = Depends(require_role(RoleEnum.patient)),
    db: Session = Depends(get_db),
):
    """Patient submits a report. Lab values are optional; when age, Hb, MCV and MCH are all present the model
    runs immediately and is stored for the doctor. The patient only ever gets a normal/abnormal flag."""
    values = payload.to_model_input()
    screening = ml_service.screen(values)   # HbE / alpha pattern screen: needs Hb, MCV, MCH and RDW (doctor-only result)
    result = None
    if ml_service.can_predict(values):
        try:
            result = ml_service.predict(values)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))

    case = Case(
        patient_id=current_user.id,
        age=payload.age,
        cbc_hb=payload.cbc_hb,
        cbc_mcv=payload.cbc_mcv,
        cbc_mch=payload.cbc_mch,
        cbc_hba2=payload.cbc_hba2,
        cbc_hbf=payload.cbc_hbf,
        region=payload.region,
        family_history_text=payload.family_history_text,
        weight_kg=payload.weight_kg,
        blood_type=payload.blood_type,
        bp_systolic=payload.bp_systolic,
        bp_diastolic=payload.bp_diastolic,
        status=CaseStatusEnum.predicted if result else CaseStatusEnum.uploaded,
    )
    if result:
        case.prediction = Prediction(
            predicted_class=result["predicted_class"],
            confidence=result["confidence"],
            class_probabilities=json.dumps(result["class_probabilities"]),
            top_factors=json.dumps(result["top_factors"]),
            model_variant=result["model_variant"],
            warning=result["warning"],
        )
    if screening:
        case.screening_row = CbcScreening(rdw=payload.cbc_rdw, result=json.dumps(screening))
    db.add(case)
    db.commit()
    db.refresh(case)
    activity.log(db, current_user, "case_created", case.id, f"model={result['model_variant'] if result else 'none (values incomplete)'} region={payload.region or 'n/a'}")
    return case


@router.post("/report/extract")
def extract_report(
    file: UploadFile = File(...),
    current_user: User = Depends(require_role(RoleEnum.patient)),
):
    """Reads values off a report photo with local OCR to pre-fill the form. Nothing is stored or sent elsewhere;
    the patient reviews the values before submitting."""
    data = file.file.read(uploads.MAX_BYTES + 1)
    if len(data) > uploads.MAX_BYTES:
        raise HTTPException(status_code=413, detail="Image is too large (max 5 MB).")
    if not uploads._sniff(data):
        raise HTTPException(status_code=415, detail="Only PNG or JPEG images are accepted.")
    try:
        values = report_reader.extract(data)
    except ImportError:
        raise HTTPException(status_code=503, detail="Automatic reading isn't installed on this server. Please type the values.")
    except Exception:
        raise HTTPException(status_code=422, detail="Could not read this image. Please type the values.")
    return {"values": values}


class NearbyQuery(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    radius_km: float = Field(default=5, ge=1, le=25)


@router.post("/nearby")
def nearby_care(payload: NearbyQuery, current_user: User = Depends(require_role(RoleEnum.patient))):
    """Hospitals, clinics and doctors near the given point (OpenStreetMap). The location is not stored."""
    return {"places": nearby.search(current_user.id, payload.lat, payload.lon, payload.radius_km)}


@router.get("/geocode")
def geocode_place(q: str, current_user: User = Depends(require_role(RoleEnum.patient))):
    """Turn a city / PIN code into coordinates when the patient does not share GPS."""
    q = q.strip()
    if not 2 <= len(q) <= 100:
        raise HTTPException(status_code=400, detail="Enter a city name or PIN code.")
    return nearby.geocode(current_user.id, q)


@router.get("/cases", response_model=list[PatientCaseOut])
def list_my_cases(
    current_user: User = Depends(require_role(RoleEnum.patient)),
    db: Session = Depends(get_db),
):
    return (
        db.query(Case)
        .filter(Case.patient_id == current_user.id)
        .order_by(Case.created_at.desc(), Case.id.desc())
        .all()
    )


@router.get("/cases/{case_id}/prediction")
def get_prediction(
    case_id: int,
    current_user: User = Depends(require_role(RoleEnum.patient)),
    db: Session = Depends(get_db),
):
    """Patients never receive raw model output. They get only status and, once a verified
    doctor has confirmed the case, the doctor's final class."""
    case = db.query(Case).filter(Case.id == case_id, Case.patient_id == current_user.id).first()
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")
    return {"status": case.status, "final_class": case.final_class, "screening_result": case.screening_result}


def _own_case(db, case_id, user):
    case = db.query(Case).filter(Case.id == case_id, Case.patient_id == user.id).first()
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")
    return case


@router.post("/cases/{case_id}/smear")
def upload_smear(
    case_id: int,
    file: UploadFile = File(...),
    kind: str = Form("report"),
    current_user: User = Depends(require_role(RoleEnum.patient)),
    db: Session = Depends(get_db),
):
    """Attach the report / smear image (PNG/JPEG, max 5 MB) for the reviewing doctor. When kind == "smear" the photo is also
    analysed by the red-cell CNN; that analysis is stored for the doctor and never shown to the patient."""
    if kind not in ("report", "smear"):
        raise HTTPException(status_code=422, detail="kind must be 'report' or 'smear'")
    case = _own_case(db, case_id, current_user)
    case.blood_smear_image_path = uploads.save_smear(file, case.blood_smear_image_path)
    db.query(SmearAnalysis).filter(SmearAnalysis.case_id == case.id).delete()   # an analysis belongs to the image it was run on
    db.commit()
    analysed, note = False, None
    if kind == "smear":
        data = (uploads.UPLOAD_DIR / case.blood_smear_image_path).read_bytes()
        try:
            looks_like_report = len(report_reader.extract(data)) >= 2   # a lab report is not a smear: never run the cell CNN on it
        except Exception:
            looks_like_report = False
        if looks_like_report:
            note = "This looks like a lab report, not a blood-smear photo, so no cell analysis was run. The image is saved for your doctor."
        else:
            try:
                smears.save(db, case.id, smear_service.analyze(data))
                analysed = True
            except ValueError as exc:   # unreadable photo or no red cells found: the image itself is still saved for the doctor
                note = str(exc)
    activity.log(db, current_user, "smear_uploaded", case.id, f"kind={kind} analysed={analysed}")
    return {"message": "Image attached", "has_smear": True, "analysed": analysed, "note": note}


@router.get("/cases/{case_id}/smear")
def get_smear(
    case_id: int,
    current_user: User = Depends(require_role(RoleEnum.patient)),
    db: Session = Depends(get_db),
):
    return uploads.smear_response(_own_case(db, case_id, current_user).blood_smear_image_path)


@router.get("/cases/{case_id}/updates")
def my_updates(
    case_id: int,
    current_user: User = Depends(require_role(RoleEnum.patient)),
    db: Session = Depends(get_db),
):
    _own_case(db, case_id, current_user)
    rows = db.query(StatusUpdate).filter(StatusUpdate.case_id == case_id).order_by(StatusUpdate.id.desc()).all()
    return [{"id": r.id, "text": r.update_text, "created_at": r.created_at, "seen_by_doctor": bool(r.doctor_seen)} for r in rows]


@router.get("/doctors", response_model=list[DoctorOut])
def list_doctors(
    current_user: User = Depends(require_role(RoleEnum.patient)),
    db: Session = Depends(get_db),
):
    """Verified doctors only — the patient picks one to review their case."""
    return verified_doctors(db)


def appointment_out(a: Appointment, db: Session):
    doctor = db.query(User).filter(User.id == a.doctor_id).first()
    prof = db.query(DoctorProfile).filter(DoctorProfile.user_id == a.doctor_id).first()
    return {"id": a.id, "case_id": a.case_id, "doctor_id": a.doctor_id, "doctor_name": doctor.full_name if doctor else None,
            "clinic_name": prof.clinic_name if prof else None, "clinic_address": prof.clinic_address if prof else None,
            "scheduled_time": a.scheduled_time, "mode": a.mode, "status": a.status, "doctor_note": a.doctor_note,
            "join_url": scheduling.join_url(a), "created_at": a.created_at}


@router.get("/doctors/nearby")
def doctors_near_me(
    lat: float, lon: float, radius_km: float = 25,
    current_user: User = Depends(require_role(RoleEnum.patient)),
    db: Session = Depends(get_db),
):
    """Verified MedLucid hematology / thalassemia doctors near the given point. These can be booked."""
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise HTTPException(status_code=422, detail="Invalid location")
    return {"doctors": nearby_doctors(db, round(lat, 3), round(lon, 3), min(max(radius_km, 1), 100))}


@router.get("/doctors/{doctor_id}/slots")
def doctor_slots(
    doctor_id: int,
    current_user: User = Depends(require_role(RoleEnum.patient)),
    db: Session = Depends(get_db),
):
    if not is_verified_doctor(db, doctor_id):
        raise HTTPException(status_code=404, detail="Doctor not found")
    return {"timezone": "IST", "slots": [s.strftime("%Y-%m-%dT%H:%M") for s in scheduling.free_slots(db, doctor_id)]}


@router.post("/appointments")
def book_appointment(
    payload: AppointmentCreate,
    current_user: User = Depends(require_role(RoleEnum.patient)),
    db: Session = Depends(get_db),
):
    """Without scheduled_time: asks the doctor to review the case. With scheduled_time + mode: books a consultation
    slot (needs the doctor's confirmation)."""
    case = db.query(Case).filter(
        Case.id == payload.case_id, Case.patient_id == current_user.id
    ).first()
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")
    if not is_verified_doctor(db, payload.doctor_id):
        raise HTTPException(status_code=400, detail="Doctor is not a verified doctor")

    when, status = None, "booked"
    if payload.scheduled_time:
        if payload.mode not in ("video", "in_person"):
            raise HTTPException(status_code=422, detail="Choose video or in-person")
        if db.query(Appointment).filter(Appointment.patient_id == current_user.id, Appointment.case_id == case.id,
                                        Appointment.status.in_(scheduling.ACTIVE)).first():
            raise HTTPException(status_code=409, detail="You already have an open consultation for this case. Cancel it first to book another.")
        when, status = scheduling.require_free_slot(db, payload.doctor_id, payload.scheduled_time), "requested"

    appointment = Appointment(
        case_id=payload.case_id,
        patient_id=current_user.id,
        doctor_id=payload.doctor_id,
        scheduled_time=when,
        mode=payload.mode if when else None,
        status=status,
    )
    case.assigned_doctor_id = payload.doctor_id
    if case.status in (CaseStatusEnum.predicted, CaseStatusEnum.uploaded):
        case.status = CaseStatusEnum.under_review
    db.add(appointment)
    db.commit()
    db.refresh(appointment)
    activity.log(db, current_user, "consult_requested" if when else "review_requested", case.id,
                 f"doctor user #{payload.doctor_id}" + (f" {when:%Y-%m-%d %H:%M} {payload.mode}" if when else ""))
    return {"message": "Consultation requested — waiting for the doctor to confirm" if when else "Appointment booked",
            "appointment_id": appointment.id, "status": status}


@router.get("/appointments")
def my_appointments(
    current_user: User = Depends(require_role(RoleEnum.patient)),
    db: Session = Depends(get_db),
):
    rows = db.query(Appointment).filter(Appointment.patient_id == current_user.id, Appointment.scheduled_time.isnot(None)) \
             .order_by(Appointment.scheduled_time.desc()).all()
    return [appointment_out(a, db) for a in rows]


@router.post("/appointments/{appointment_id}/cancel")
def cancel_appointment(
    appointment_id: int,
    current_user: User = Depends(require_role(RoleEnum.patient)),
    db: Session = Depends(get_db),
):
    a = db.query(Appointment).filter(Appointment.id == appointment_id, Appointment.patient_id == current_user.id).first()
    if not a:
        raise HTTPException(status_code=404, detail="Appointment not found")
    if a.status not in scheduling.ACTIVE:
        raise HTTPException(status_code=400, detail="This appointment can't be cancelled")
    a.status = "cancelled"
    db.commit()
    activity.log(db, current_user, "consult_cancelled", a.case_id, f"appointment #{a.id}")
    return {"message": "Appointment cancelled"}


@router.post("/status-updates")
def send_status_update(
    payload: StatusUpdateCreate,
    current_user: User = Depends(require_role(RoleEnum.patient)),
    db: Session = Depends(get_db),
):
    case = db.query(Case).filter(
        Case.id == payload.case_id, Case.patient_id == current_user.id
    ).first()
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")
    update = StatusUpdate(
        case_id=payload.case_id,
        patient_id=current_user.id,
        update_text=payload.update_text,
        doctor_seen=False,
    )
    db.add(update)
    db.commit()
    activity.log(db, current_user, "followup_sent", payload.case_id)
    return {"message": "Update sent to your doctor"}


class ChatIn(BaseModel):
    message: str


@router.get("/chat")
def chat_history(current_user: User = Depends(require_role(RoleEnum.patient))):
    return {"configured": healthbot.configured(), "messages": healthbot.history(current_user.id)}


@router.post("/chat")
def chat(payload: ChatIn, current_user: User = Depends(require_role(RoleEnum.patient)), db: Session = Depends(get_db)):
    """Health Q&A add-on (Genny). Only health/medical questions are answered; not a diagnosis.
    Conversations are stored for the clinic admin (the chat window tells patients so)."""
    out = healthbot.ask(current_user.id, payload.message)
    activity.save_chat(db, current_user, "genny", payload.message, out["reply"])
    return out


@router.delete("/chat")
def chat_reset(current_user: User = Depends(require_role(RoleEnum.patient))):
    healthbot.reset(current_user.id)
    return {"message": "Conversation cleared"}
