from collections import defaultdict

from datetime import datetime

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app import activity, nearby, nmc, scheduling, smears, uploads, verification
from app.config import settings
from app.database import get_db
from app.dependencies import require_role, require_verified_doctor
from app.doctors import verified_doctors, is_verified_doctor
from app.models import (
    RoleEnum, DoctorStatusEnum, User, Case, DoctorDecision, DoctorProfile, StatusUpdate, Appointment, DecisionEnum, CaseStatusEnum
)
from app.schemas import CaseOut, DoctorDecisionCreate, DoctorOut, AppointmentRespond, PracticeLocation

router = APIRouter(prefix="/doctor", tags=["Doctor"])


def _decided_by(db: Session, case_id: int, doctor_id: int) -> bool:
    return db.query(DoctorDecision).filter(
        DoctorDecision.case_id == case_id, DoctorDecision.doctor_id == doctor_id
    ).first() is not None


def _can_view(db: Session, case: Case, doctor_id: int) -> bool:
    """Assigned to me, in the open (unassigned) queue, or one I already acted on (e.g. referred out)."""
    return case.assigned_doctor_id in (doctor_id, None) or _decided_by(db, case.id, doctor_id)


def _can_decide(case: Case, doctor_id: int) -> bool:
    return case.assigned_doctor_id in (doctor_id, None)


def _verification_state(profile: DoctorProfile):
    return {"mode": settings.doctor_verification.strip().lower(), "status": profile.status.value,
            "nmc_registration_number": profile.nmc_registration_number, "council": profile.council, "specialty": profile.specialty,
            "has_certificate": bool(profile.certificate_path), "has_id": bool(profile.id_path),
            "cert_number_found": profile.cert_number_found, "cert_name_found": profile.cert_name_found,
            "note": profile.approval_note}


@router.get("/verification")
def my_verification(current_user: User = Depends(require_role(RoleEnum.doctor)), db: Session = Depends(get_db)):
    """What a (possibly not-yet-verified) doctor sees about their own verification."""
    profile = db.query(DoctorProfile).filter(DoctorProfile.user_id == current_user.id).first()
    if not profile:
        raise HTTPException(status_code=404, detail="No doctor profile")
    return _verification_state(profile)


@router.post("/verification/documents/{kind}")
def upload_verification_document(
    kind: str,
    file: UploadFile = File(...),
    current_user: User = Depends(require_role(RoleEnum.doctor)),
    db: Session = Depends(get_db),
):
    """Registration certificate / photo ID for the admin's manual review. Only while the account is pending."""
    if kind not in verification.KINDS:
        raise HTTPException(status_code=404, detail="Unknown document type")
    profile = db.query(DoctorProfile).filter(DoctorProfile.user_id == current_user.id).first()
    if not profile or profile.status != DoctorStatusEnum.pending:
        raise HTTPException(status_code=400, detail="Documents can only be uploaded while your account is awaiting verification.")
    if kind == "certificate":
        name, ext, data = verification.save(file, profile.certificate_path)
        profile.certificate_path = name
        profile.cert_number_found, profile.cert_name_found = verification.check_certificate(
            data, ext, profile.nmc_registration_number, current_user.full_name)
    else:
        profile.id_path = verification.save(file, profile.id_path)[0]
    profile.docs_uploaded_at = datetime.utcnow()
    db.commit()
    activity.log(db, current_user, "doctor_document_uploaded", detail=kind)
    return _verification_state(profile)


@router.get("/me")
def get_me(
    current_user: User = Depends(require_verified_doctor),
    db: Session = Depends(get_db),
):
    profile = db.query(DoctorProfile).filter(DoctorProfile.user_id == current_user.id).first()
    return {
        "user_id": current_user.id,
        "full_name": current_user.full_name,
        "nmc_registration_number": profile.nmc_registration_number,
        "specialty": profile.specialty,
        "council": profile.council,
        "clinic_name": profile.clinic_name, "clinic_address": profile.clinic_address, "city": profile.city,
        "latitude": profile.latitude, "longitude": profile.longitude,
    }


@router.put("/me/location")
def set_practice_location(
    payload: PracticeLocation,
    current_user: User = Depends(require_verified_doctor),
    db: Session = Depends(get_db),
):
    """Where the doctor practises — lets patients find them under 'nearby thalassemia doctors'."""
    profile = db.query(DoctorProfile).filter(DoctorProfile.user_id == current_user.id).first()
    profile.clinic_name, profile.clinic_address, profile.city = payload.clinic_name, payload.clinic_address, payload.city
    profile.latitude, profile.longitude = payload.latitude, payload.longitude
    db.commit()
    activity.log(db, current_user, "practice_location_set", None, payload.city or "")
    return {"message": "Practice location saved"}


@router.get("/geocode")
def geocode_place(q: str, current_user: User = Depends(require_verified_doctor)):
    q = q.strip()
    if not 2 <= len(q) <= 100:
        raise HTTPException(status_code=400, detail="Enter a city name or PIN code.")
    return nearby.geocode(current_user.id, q)


def _appointment_row(a: Appointment, db: Session):
    patient = db.query(User).filter(User.id == a.patient_id).first()
    return {"id": a.id, "case_id": a.case_id, "patient_name": patient.full_name if patient else None,
            "scheduled_time": a.scheduled_time, "mode": a.mode, "status": a.status, "doctor_note": a.doctor_note,
            "join_url": scheduling.join_url(a), "created_at": a.created_at}


@router.get("/slots")
def my_free_slots(current_user: User = Depends(require_verified_doctor), db: Session = Depends(get_db)):
    return {"timezone": "IST", "slots": [s.strftime("%Y-%m-%dT%H:%M") for s in scheduling.free_slots(db, current_user.id)]}


@router.get("/appointments/summary")
def appointment_summary(current_user: User = Depends(require_verified_doctor), db: Session = Depends(get_db)):
    """Counts for the notification badge: consultation requests waiting for this doctor, and the next confirmed one."""
    waiting = db.query(Appointment).filter(Appointment.doctor_id == current_user.id, Appointment.status == "requested").all()
    nxt = db.query(Appointment).filter(Appointment.doctor_id == current_user.id, Appointment.status == "confirmed",
                                       Appointment.scheduled_time >= scheduling.now_ist()).order_by(Appointment.scheduled_time).first()
    return {"requested": len(waiting), "video_requested": sum(1 for a in waiting if a.mode == "video"),
            "next_confirmed": nxt.scheduled_time if nxt else None}


@router.get("/appointments")
def my_appointments(current_user: User = Depends(require_verified_doctor), db: Session = Depends(get_db)):
    rows = db.query(Appointment).filter(Appointment.doctor_id == current_user.id, Appointment.scheduled_time.isnot(None)) \
             .order_by(Appointment.scheduled_time.asc()).all()
    return [_appointment_row(a, db) for a in rows]


@router.post("/appointments/{appointment_id}/respond")
def respond_to_appointment(
    appointment_id: int,
    payload: AppointmentRespond,
    current_user: User = Depends(require_verified_doctor),
    db: Session = Depends(get_db),
):
    a = db.query(Appointment).filter(Appointment.id == appointment_id, Appointment.doctor_id == current_user.id).first()
    if not a:
        raise HTTPException(status_code=404, detail="Appointment not found")
    if a.status not in scheduling.ACTIVE:
        raise HTTPException(status_code=400, detail=f"This appointment is already {a.status}")
    if payload.action == "confirm":
        if a.status != "requested":
            raise HTTPException(status_code=400, detail="Already confirmed")
        a.status = "confirmed"
        if a.mode == "video" and not a.meeting_token:
            a.meeting_token = scheduling.new_meeting_token()
    elif payload.action == "decline":
        a.status = "declined"
    elif payload.action == "complete":
        if a.status != "confirmed":
            raise HTTPException(status_code=400, detail="Only a confirmed appointment can be completed")
        a.status = "completed"
    else:  # reschedule: move to another free slot and confirm it
        if not payload.scheduled_time:
            raise HTTPException(status_code=422, detail="Pick a new time")
        old = a.scheduled_time
        a.scheduled_time = scheduling.require_free_slot(db, current_user.id, payload.scheduled_time)
        a.status = "confirmed"
        if a.mode == "video" and not a.meeting_token:
            a.meeting_token = scheduling.new_meeting_token()
        payload.note = payload.note or f"Rescheduled by the doctor (was {old:%d %b %H:%M})"
    if payload.note:
        a.doctor_note = payload.note
    db.commit()
    activity.log(db, current_user, f"consult_{payload.action}", a.case_id, f"appointment #{a.id}")
    return _appointment_row(a, db)


@router.get("/case-queue", response_model=list[CaseOut])
def get_case_queue(
    current_user: User = Depends(require_verified_doctor),
    db: Session = Depends(get_db),
):
    """Cases assigned to this doctor, or unassigned + predicted (open queue)."""
    return (
        db.query(Case)
        .filter(
            Case.status.in_([CaseStatusEnum.uploaded, CaseStatusEnum.predicted, CaseStatusEnum.under_review, CaseStatusEnum.referred]),
            (Case.assigned_doctor_id == current_user.id) | (Case.assigned_doctor_id.is_(None)),
        )
        .order_by(Case.created_at.desc(), Case.id.desc())
        .all()
    )


@router.get("/archive", response_model=list[CaseOut])
def get_archive(
    current_user: User = Depends(require_verified_doctor),
    db: Session = Depends(get_db),
):
    """Doctor-confirmed cases this doctor owned or decided on."""
    mine = db.query(DoctorDecision.case_id).filter(DoctorDecision.doctor_id == current_user.id)
    return (
        db.query(Case)
        .filter(Case.status == CaseStatusEnum.confirmed,
                (Case.assigned_doctor_id == current_user.id) | Case.id.in_(mine))
        .order_by(Case.created_at.desc(), Case.id.desc())
        .all()
    )


@router.get("/doctors", response_model=list[DoctorOut])
def list_doctors(
    current_user: User = Depends(require_verified_doctor),
    db: Session = Depends(get_db),
):
    """Verified colleagues a case can be referred to."""
    return [d for d in verified_doctors(db) if d["user_id"] != current_user.id]


@router.get("/cases/{case_id}", response_model=CaseOut)
def get_case_detail(
    case_id: int,
    current_user: User = Depends(require_verified_doctor),
    db: Session = Depends(get_db),
):
    """Returns case + prediction + explainability."""
    case = db.query(Case).filter(Case.id == case_id).first()
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")
    if not _can_view(db, case, current_user.id):
        raise HTTPException(status_code=403, detail="This case is assigned to another doctor")
    return case


@router.post("/cases/{case_id}/decision")
def submit_decision(
    case_id: int,
    payload: DoctorDecisionCreate,
    current_user: User = Depends(require_verified_doctor),
    db: Session = Depends(get_db),
):
    """This is the accountability checkpoint — every decision is permanently logged
    and feeds the trust-score calculation. This is the one endpoint that should
    never be allowed to silently fail."""
    case = db.query(Case).filter(Case.id == case_id).first()
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")
    if not _can_decide(case, current_user.id):
        raise HTTPException(status_code=403, detail="This case is assigned to another doctor")
    if case.status == CaseStatusEnum.confirmed:
        raise HTTPException(status_code=400, detail="Case is already confirmed")

    predicted = case.prediction.predicted_class if case.prediction else None
    final_class = None
    if payload.decision == DecisionEnum.refer:
        if not payload.referred_to_doctor_id:
            raise HTTPException(status_code=400, detail="referred_to_doctor_id required for referral")
        if payload.referred_to_doctor_id == current_user.id or not is_verified_doctor(db, payload.referred_to_doctor_id):
            raise HTTPException(status_code=400, detail="Referral target must be another verified doctor")
    elif payload.decision == DecisionEnum.accept:
        if not predicted:
            raise HTTPException(status_code=400, detail="This case has no AI prediction (lab values incomplete). Use Modify to set the class.")
        final_class = predicted
    elif payload.decision == DecisionEnum.modify:
        if not payload.final_class:
            raise HTTPException(status_code=400, detail="final_class required when modifying")
        final_class = payload.final_class
    else:  # reject: AI result discarded; the case stays open (no final class, not confirmed)
        final_class = None

    db.add(DoctorDecision(
        case_id=case_id,
        doctor_id=current_user.id,
        decision=payload.decision,
        final_class=final_class,
        notes=payload.notes,
        referred_to_doctor_id=payload.referred_to_doctor_id,
    ))

    if payload.decision == DecisionEnum.refer:
        case.assigned_doctor_id = payload.referred_to_doctor_id
        case.status = CaseStatusEnum.referred
    elif payload.decision == DecisionEnum.reject:
        case.assigned_doctor_id = current_user.id
        case.status = CaseStatusEnum.under_review
    else:
        case.assigned_doctor_id = current_user.id
        case.final_class = final_class
        case.status = CaseStatusEnum.confirmed

    db.commit()
    activity.log(db, current_user, f"decision_{payload.decision.value}", case_id,
                 f"AI said {predicted}; final {final_class or '—'}" + (f"; referred to user #{payload.referred_to_doctor_id}" if payload.referred_to_doctor_id else ""))
    return {"message": f"Decision '{payload.decision.value}' recorded", "case_status": case.status}


@router.get("/trust-score")
def get_trust_score(
    current_user: User = Depends(require_verified_doctor),
    db: Session = Depends(get_db),
):
    """% of this doctor's reviews (excluding referrals and rejections, which give no verdict) where they accepted the AI
    prediction, overall and per predicted class."""
    rows = (
        db.query(DoctorDecision, Case)
        .join(Case, Case.id == DoctorDecision.case_id)
        .filter(DoctorDecision.doctor_id == current_user.id, DoctorDecision.decision.notin_([DecisionEnum.refer, DecisionEnum.reject]))
        .all()
    )
    per_class = defaultdict(lambda: [0, 0])
    for decision, case in rows:
        key = case.prediction.predicted_class if case.prediction else "Unknown"
        per_class[key][1] += 1
        per_class[key][0] += decision.decision == DecisionEnum.accept
    total = len(rows)
    accepted = sum(v[0] for v in per_class.values())
    return {
        "total_reviewed": total,
        "agreement_rate": round(accepted / total, 3) if total else None,
        "by_predicted_class": {
            k: {"reviewed": n, "agreement_rate": round(a / n, 3)} for k, (a, n) in per_class.items()
        },
    }


@router.get("/cases/{case_id}/smear-analysis")
def get_case_smear_analysis(
    case_id: int,
    current_user: User = Depends(require_verified_doctor),
    db: Session = Depends(get_db),
):
    """Latest red-cell morphology analysis (CNN + Grad-CAM) for the case; 404 if the patient did not upload a smear photo."""
    case = db.query(Case).filter(Case.id == case_id).first()
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")
    if not _can_view(db, case, current_user.id):
        raise HTTPException(status_code=403, detail="This case is assigned to another doctor")
    return smears.latest(db, case_id)


@router.get("/cases/{case_id}/smear")
def case_smear(
    case_id: int,
    current_user: User = Depends(require_verified_doctor),
    db: Session = Depends(get_db),
):
    case = db.query(Case).filter(Case.id == case_id).first()
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")
    if not _can_view(db, case, current_user.id):
        raise HTTPException(status_code=403, detail="This case is assigned to another doctor")
    return uploads.smear_response(case.blood_smear_image_path)


@router.get("/cases/{case_id}/updates")
def case_updates(
    case_id: int,
    current_user: User = Depends(require_verified_doctor),
    db: Session = Depends(get_db),
):
    """Patient follow-up notes for a case; opening them marks them as seen."""
    case = db.query(Case).filter(Case.id == case_id).first()
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")
    if not _can_view(db, case, current_user.id):
        raise HTTPException(status_code=403, detail="This case is assigned to another doctor")
    rows = db.query(StatusUpdate).filter(StatusUpdate.case_id == case_id).order_by(StatusUpdate.id.desc()).all()
    for r in rows:
        r.doctor_seen = True
    db.commit()
    return [{"id": r.id, "text": r.update_text, "created_at": r.created_at} for r in rows]


@router.get("/status-updates/unread")
def get_unread_status_updates(
    current_user: User = Depends(require_verified_doctor),
    db: Session = Depends(get_db),
):
    """Unread patient follow-ups on this doctor's cases: {"total": n, "by_case": {case_id: n}}."""
    case_ids = [c.id for c in db.query(Case).filter(Case.assigned_doctor_id == current_user.id)]
    by_case = defaultdict(int)
    for u in db.query(StatusUpdate).filter(StatusUpdate.case_id.in_(case_ids), StatusUpdate.doctor_seen == False):  # noqa: E712
        by_case[u.case_id] += 1
    return {"total": sum(by_case.values()), "by_case": dict(by_case)}
