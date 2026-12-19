from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import require_role
from app.schemas import DoctorReview
from app import activity, nmc, verification
from app.doctors import live_profile, manual_mode
from app.accounts import contact
from datetime import date, datetime, timedelta
from statistics import median

from sqlalchemy import func
from app import clinix
from app.models import (User, DoctorProfile, RoleEnum, DoctorStatusEnum, Case, DoctorDecision, DecisionEnum, Prediction,
                        StatusUpdate, Appointment, ActivityLog, ChatMessage, CaseStatusEnum)

router = APIRouter(prefix="/admin", tags=["Admin"])



@router.get("/doctors")
def list_doctors(
    current_user: User = Depends(require_role(RoleEnum.admin)),
    db: Session = Depends(get_db),
):
    """Doctor accounts: stored details plus a live registry check."""
    rows = (
        db.query(DoctorProfile, User)
        .join(User, User.id == DoctorProfile.user_id)
        .order_by(DoctorProfile.id.desc())
        .all()
    )
    out = []
    for profile, user in rows:
        live = live_profile(profile)
        manual = manual_mode()
        out.append({
            "profile_id": profile.id,
            "user_id": user.id,
            "full_name": user.full_name,
            "email": contact(user),
            "nmc_registration_number": profile.nmc_registration_number,
            "specialty": profile.specialty,
            "council": profile.council,
            "status": profile.status,
            "nmc_check_status": "verified" if live else "not_verified",
            "nmc_check_message": ("Approved by an admin after checking the register." if live else "Not verified yet.") if manual
                                 else (nmc.MESSAGES[nmc.VERIFIED] if live else "Not active in the registry right now (or registry unreachable)."),
            "manual": manual,
            "has_certificate": bool(profile.certificate_path), "has_id": bool(profile.id_path),
            "cert_number_found": profile.cert_number_found, "cert_name_found": profile.cert_name_found,
            "docs_uploaded_at": profile.docs_uploaded_at, "approval_note": profile.approval_note,
        })
    return out


@router.get("/users")
def list_users(
    current_user: User = Depends(require_role(RoleEnum.admin)),
    db: Session = Depends(get_db),
):
    """Everyone with an account, for the admin's database view. Passwords are never returned
    (they are stored only as bcrypt hashes, which cannot be turned back into the password)."""
    case_counts = dict(db.query(Case.patient_id, func.count(Case.id)).group_by(Case.patient_id).all())
    decision_counts = dict(db.query(DoctorDecision.doctor_id, func.count(DoctorDecision.id)).group_by(DoctorDecision.doctor_id).all())
    profiles = {p.user_id: p for p in db.query(DoctorProfile).all()}
    out = []
    for u in db.query(User).order_by(User.id).all():
        p = profiles.get(u.id)
        out.append({
            "id": u.id,
            "role": u.role.value,
            "full_name": u.full_name,
            "email": None if u.email.endswith("@phone.medlucid.invalid") else u.email,
            "phone": u.phone,
            "registered": u.created_at,
            "cases": case_counts.get(u.id, 0) if u.role == RoleEnum.patient else None,
            "decisions": decision_counts.get(u.id, 0) if u.role == RoleEnum.doctor else None,
            "nmc_number": p.nmc_registration_number if p else None,
            "specialty": p.specialty if p else None,
            "council": p.council if p else None,
            "doctor_status": p.status.value if p else None,
        })
    return out


@router.get("/doctors/{profile_id}/documents/{kind}")
def doctor_document(
    profile_id: int, kind: str,
    current_user: User = Depends(require_role(RoleEnum.admin)),
    db: Session = Depends(get_db),
):
    """Admin-only view of an uploaded certificate / photo ID."""
    profile = db.query(DoctorProfile).filter(DoctorProfile.id == profile_id).first()
    if not profile or kind not in verification.KINDS:
        raise HTTPException(status_code=404, detail="Document not found")
    activity.log(db, current_user, "doctor_document_viewed", detail=f"{kind} of doctor user #{profile.user_id}")
    return verification.response(profile.certificate_path if kind == "certificate" else profile.id_path)


@router.post("/doctors/{profile_id}/approve")
def restore_doctor(
    profile_id: int,
    review: DoctorReview = Body(default_factory=DoctorReview),
    current_user: User = Depends(require_role(RoleEnum.admin)),
    db: Session = Depends(get_db),
):
    """Approve (real mode) or restore (registry mode) a doctor."""
    profile = db.query(DoctorProfile).filter(DoctorProfile.id == profile_id).first()
    if not profile:
        raise HTTPException(status_code=404, detail="Doctor profile not found")
    if manual_mode() and profile.verified_at and profile.status == DoctorStatusEnum.rejected:
        pass  # restoring a doctor an admin approved earlier and later revoked: no need to repeat the document review
    elif manual_mode():
        if not review.checked_register:
            raise HTTPException(status_code=400, detail="Tick the box to confirm you checked this number on the NMC / State Medical Council register.")
        if not profile.certificate_path:
            raise HTTPException(status_code=400, detail="The doctor has not uploaded a registration certificate yet.")
        profile.verified_at = datetime.utcnow()
        profile.approval_note = review.note or "Checked on the council register by an admin"
        verification.delete(profile.id_path)   # the photo ID is not kept once the decision is made
        profile.id_path = None
    elif not nmc.profile(profile.nmc_registration_number):
        raise HTTPException(status_code=409, detail="Not active in the NMC registry right now, so access cannot be restored.")
    profile.status = DoctorStatusEnum.verified
    db.commit()
    activity.log(db, current_user, "doctor_approved" if manual_mode() else "doctor_restored", detail=f"doctor user #{profile.user_id}")
    return {"message": "Doctor approved" if manual_mode() else "Doctor access restored"}


@router.post("/doctors/{profile_id}/reject")
def reject_doctor(
    profile_id: int,
    review: DoctorReview = Body(default_factory=DoctorReview),
    current_user: User = Depends(require_role(RoleEnum.admin)),
    db: Session = Depends(get_db),
):
    """Reject a pending doctor, or revoke/block a verified one."""
    profile = db.query(DoctorProfile).filter(DoctorProfile.id == profile_id).first()
    if not profile:
        raise HTTPException(status_code=404, detail="Doctor profile not found")
    profile.status = DoctorStatusEnum.rejected
    if review.note:
        profile.approval_note = review.note
    verification.delete(profile.id_path)
    profile.id_path = None
    db.commit()
    activity.log(db, current_user, "doctor_revoked", detail=f"doctor user #{profile.user_id}")
    return {"message": "Doctor access revoked"}


# ---------------- admin insights: analytics, activity history, chat records, cases ----------------
def _admin(current_user: User = Depends(require_role(RoleEnum.admin))):
    return current_user


def _daily(db, column, days, *filters):
    start = datetime.combine(date.today() - timedelta(days=days - 1), datetime.min.time())
    rows = db.query(func.date(column), func.count()).filter(column >= start, *filters).group_by(func.date(column)).all()
    got = {str(d): n for d, n in rows}
    return [{"date": str(date.today() - timedelta(days=days - 1 - i)), "count": got.get(str(date.today() - timedelta(days=days - 1 - i)), 0)} for i in range(days)]


@router.get("/analytics")
def analytics(days: int = 14, current_user: User = Depends(_admin), db: Session = Depends(get_db)):
    days = max(7, min(60, days))
    count = lambda model, *f: db.query(func.count(model.id)).filter(*f).scalar() or 0
    groups = lambda q: {str(getattr(k, "value", k)): v for k, v in q.all()}
    decisions = db.query(DoctorDecision).all()
    first = {}
    for d in sorted(decisions, key=lambda d: d.created_at):
        first.setdefault(d.case_id, d.created_at)
    created = dict(db.query(Case.id, Case.created_at).filter(Case.id.in_(list(first))).all()) if first else {}
    hours = [(first[c] - created[c]).total_seconds() / 3600 for c in first if c in created]
    docs = []
    for u, p in db.query(User, DoctorProfile).join(DoctorProfile, DoctorProfile.user_id == User.id).all():
        mine = [d for d in decisions if d.doctor_id == u.id]
        judged = [d for d in mine if d.decision not in (DecisionEnum.refer, DecisionEnum.reject)]
        docs.append({"name": u.full_name or "Doctor", "decisions": len(mine),
                     "agreement_pct": round(100 * sum(d.decision == DecisionEnum.accept for d in judged) / len(judged)) if judged else None,
                     "open_cases": count(Case, Case.assigned_doctor_id == u.id, Case.status.in_(clinix.OPEN))})
    return {
        "days": days,
        "totals": {"patients": count(User, User.role == RoleEnum.patient), "doctors": count(User, User.role == RoleEnum.doctor),
                   "cases": count(Case), "awaiting": count(Case, Case.status.in_(clinix.OPEN)),
                   "confirmed": count(Case, Case.status == CaseStatusEnum.confirmed), "decisions": len(decisions),
                   "followups": count(StatusUpdate), "appointments": count(Appointment), "smears": count(Case, Case.blood_smear_image_path.isnot(None)),
                   "genny_messages": count(ChatMessage, ChatMessage.bot == "genny"), "clinix_messages": count(ChatMessage, ChatMessage.bot == "clinix"),
                   "events": count(ActivityLog), "median_hours_to_decision": round(median(hours), 1) if hours else None},
        "daily": {"signups": _daily(db, User.created_at, days), "cases": _daily(db, Case.created_at, days),
                  "decisions": _daily(db, DoctorDecision.created_at, days),
                  "logins": _daily(db, ActivityLog.created_at, days, ActivityLog.action == "login"),
                  "genny": _daily(db, ChatMessage.created_at, days, ChatMessage.bot == "genny", ChatMessage.role == "user"),
                  "clinix": _daily(db, ChatMessage.created_at, days, ChatMessage.bot == "clinix", ChatMessage.role == "user")},
        "by_status": groups(db.query(Case.status, func.count(Case.id)).group_by(Case.status)),
        "by_class": groups(db.query(Prediction.predicted_class, func.count(Prediction.id)).group_by(Prediction.predicted_class)),
        "by_variant": groups(db.query(Prediction.model_variant, func.count(Prediction.id)).group_by(Prediction.model_variant)),
        "by_region": groups(db.query(func.coalesce(Case.region, "Not given"), func.count(Case.id)).group_by(func.coalesce(Case.region, "Not given"))),
        "by_decision": groups(db.query(DoctorDecision.decision, func.count(DoctorDecision.id)).group_by(DoctorDecision.decision)),
        "by_action": dict(db.query(ActivityLog.action, func.count(ActivityLog.id)).group_by(ActivityLog.action).order_by(func.count(ActivityLog.id).desc()).limit(14).all()),
        "doctors": sorted(docs, key=lambda d: -d["decisions"]),
    }


@router.get("/activity")
def activity_feed(limit: int = 100, action: str | None = None, role: str | None = None, q: str | None = None,
                  current_user: User = Depends(_admin), db: Session = Depends(get_db)):
    query = db.query(ActivityLog)
    if action:
        if action.endswith("*"):   # e.g. "decision_*" = every kind of doctor decision
            query = query.filter(ActivityLog.action.startswith(action[:-1], autoescape=True))
        else:
            query = query.filter(ActivityLog.action == action)
    if role:
        query = query.filter(ActivityLog.actor_role == role)
    if q:
        term = q.strip().lstrip("#")
        if term.isdigit():
            query = query.filter(ActivityLog.case_id == int(term))
        else:
            like = "%" + term.lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            query = query.filter(func.lower(func.coalesce(ActivityLog.detail, "")).like(like, escape="\\"))
    rows = query.order_by(ActivityLog.id.desc()).limit(max(1, min(300, limit))).all()
    users = {u.id: u for u in db.query(User).filter(User.id.in_([r.actor_id for r in rows if r.actor_id])).all()} if rows else {}
    return [{"id": r.id, "time": r.created_at, "role": r.actor_role, "actor": (contact(users[r.actor_id]) if r.actor_id in users else "—"),
             "name": users[r.actor_id].full_name if r.actor_id in users else None, "action": r.action, "case_id": r.case_id, "detail": r.detail} for r in rows]


@router.get("/chats")
def chat_overview(current_user: User = Depends(_admin), db: Session = Depends(get_db)):
    rows = (db.query(ChatMessage.user_id, ChatMessage.bot, func.count(ChatMessage.id), func.min(ChatMessage.created_at), func.max(ChatMessage.created_at))
            .group_by(ChatMessage.user_id, ChatMessage.bot).order_by(func.max(ChatMessage.created_at).desc()).all())
    users = {u.id: u for u in db.query(User).filter(User.id.in_([r[0] for r in rows])).all()} if rows else {}
    return [{"user_id": uid, "bot": bot, "messages": n, "first": first, "last": last,
             "name": users[uid].full_name or "Doctor", "contact": contact(users[uid]), "role": users[uid].role.value} for uid, bot, n, first, last in rows]


@router.get("/chats/{user_id}/{bot}")
def chat_transcript(user_id: int, bot: str, current_user: User = Depends(_admin), db: Session = Depends(get_db)):
    if bot not in ("genny", "clinix"):
        raise HTTPException(status_code=404, detail="Unknown bot")
    rows = db.query(ChatMessage).filter(ChatMessage.user_id == user_id, ChatMessage.bot == bot).order_by(ChatMessage.id).limit(500).all()
    return [{"role": r.role, "content": r.content, "time": r.created_at} for r in rows]


@router.get("/cases")
def all_cases(status: str | None = None, q: str | None = None, limit: int = 100,
              current_user: User = Depends(_admin), db: Session = Depends(get_db)):
    f = clinix.sanitize({"status": [status] if status else [], "name_contains": q, "limit": max(1, min(100, limit))}, "admin")
    items, total = clinix.find_cases(db, current_user, f)
    return {"total": total, "items": items}


@router.get("/cases/{case_id}")
def case_detail(case_id: int, current_user: User = Depends(_admin), db: Session = Depends(get_db)):
    c = db.query(Case).filter(Case.id == case_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Case not found")
    decisions = db.query(DoctorDecision).filter(DoctorDecision.case_id == case_id).order_by(DoctorDecision.id).all()
    updates = db.query(StatusUpdate).filter(StatusUpdate.case_id == case_id).order_by(StatusUpdate.id).all()
    events = db.query(ActivityLog).filter(ActivityLog.case_id == case_id).order_by(ActivityLog.id).all()
    names = {u.id: (u.full_name or "Doctor") for u in db.query(User).filter(User.id.in_([d.doctor_id for d in decisions] or [0])).all()}
    p = c.prediction
    return {"id": c.id, "patient": c.patient_name, "age": c.age, "region": c.region, "status": c.status.value, "final_class": c.final_class,
            "created_at": c.created_at, "doctor": c.assigned_doctor_name, "has_smear": c.has_smear, "family_history": c.family_history_text,
            "labs": {"hemoglobin": c.cbc_hb, "mcv": c.cbc_mcv, "mch": c.cbc_mch, "hba2": c.cbc_hba2, "hbf": c.cbc_hbf},
            "prediction": ({"class": p.predicted_class, "confidence": p.confidence, "variant": p.model_variant} if p else None),
            "decisions": [{"doctor": names.get(d.doctor_id), "decision": d.decision.value, "final_class": d.final_class, "notes": d.notes, "time": d.created_at} for d in decisions],
            "followups": [{"text": u.update_text, "time": u.created_at, "seen": bool(u.doctor_seen)} for u in updates],
            "events": [{"action": e.action, "detail": e.detail, "role": e.actor_role, "time": e.created_at} for e in events]}
