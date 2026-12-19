"""Clinix - records assistant for doctors and admins.

The AI (if configured) only turns a typed request into a *filter*; the server validates that filter and runs the
query itself, inside the caller's own access rights. Patient records are never sent to the AI provider."""
import json
import re
from datetime import datetime, timedelta
from statistics import median

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.doctors import live_profile
from app import healthbot, nmc
from app.models import (Case, CaseStatusEnum, DoctorDecision, DoctorProfile, Prediction, RoleEnum,
                        StatusUpdate, User, DecisionEnum, ChatMessage, ActivityLog)

CLASSES = ["Normal", "Minor", "Intermedia", "Major"]
STATUSES = [e.value for e in CaseStatusEnum]
OPEN = [CaseStatusEnum.uploaded, CaseStatusEnum.predicted, CaseStatusEnum.under_review, CaseStatusEnum.referred]
REFUSE = "Sorry, I can only help with clinic records, patients, cases and workload."

ACTIONS = {
    "doctor": [
        {"id": "urgent", "label": "🚨 Urgent cases", "filter": {"classes": ["Major", "Intermedia"], "awaiting": True}},
        {"id": "awaiting", "label": "📋 Awaiting my review", "filter": {"awaiting": True}},
        {"id": "followups", "label": "✉ Unread follow-ups", "filter": {"unread_followups": True}},
        {"id": "referred", "label": "↪ Referred cases", "filter": {"status": ["referred"]}},
        {"id": "cbconly", "label": "⚑ CBC-only (low reliability)", "filter": {"model_variant": "cbc_only", "awaiting": True}},
        {"id": "lowconf", "label": "❓ Low-confidence predictions", "filter": {"max_confidence": 0.6, "awaiting": True}},
        {"id": "smear", "label": "🖼 With smear image", "filter": {"has_smear": True}},
        {"id": "mystats", "label": "📊 My stats", "stats": True},
    ],
    "admin": [
        {"id": "summary", "label": "📊 System summary", "stats": True},
        {"id": "urgent", "label": "🚨 Urgent cases", "filter": {"classes": ["Major", "Intermedia"], "awaiting": True}},
        {"id": "waiting", "label": "⏳ Waiting longest", "filter": {"awaiting": True, "sort": "oldest"}},
        {"id": "newusers", "label": "🆕 Signups (7 days)", "entity": "users", "filter": {"days": 7}},
        {"id": "doctors", "label": "🩺 Doctors", "entity": "doctors", "filter": {}},
        {"id": "patients", "label": "🧑 Patients", "entity": "patients", "filter": {}},
        {"id": "failing", "label": "⚠ Doctors failing registry check", "entity": "doctors", "filter": {"registry_failing": True}},
    ],
}

PARSE_SYSTEM = """You turn a clinic staff member's request into a JSON search filter. Output ONLY one JSON object, no other text.
Optional fields: entity: "cases"|"patients"|"doctors"|"stats"; classes: subset of ["Normal","Minor","Intermedia","Major"] ("trait" means "Minor");
status: subset of ["uploaded","predicted","under_review","confirmed","referred"]; region: "Urban"|"Rural"; model_variant: "full"|"cbc_only";
awaiting: true for cases that are pending/waiting/not yet confirmed; unread_followups: true; has_smear: true; assigned_to_me: true;
name_contains: text; case_id: number; days: number (created within the last N days: today=1, this week=7, this month=30);
max_confidence / min_confidence: 0-1; sort: "newest"|"oldest"|"confidence"; limit: 1-25;
registry_failing: true for doctors whose NMC registry check is failing (use entity "doctors").
Rules: "urgent" or "priority" means classes ["Major","Intermedia"] together with awaiting: true. Never invent a status the user did not mention.
If the request is not about clinic records, patients, cases, doctors or workload, output {"refuse": true}."""


def sanitize(raw: dict, role: str) -> dict:
    """Whitelist and type-check everything - the model's output is untrusted."""
    f = {}
    ent = raw.get("entity")
    f["entity"] = ent if ent in ("cases", "patients", "doctors", "stats", "users") else "cases"
    if role != "admin" and f["entity"] not in ("cases", "stats"):
        f["entity"] = "cases"
    if isinstance(raw.get("classes"), list):
        f["classes"] = [c for c in raw["classes"] if c in CLASSES]
    if isinstance(raw.get("status"), list):
        f["status"] = [c for c in raw["status"] if c in STATUSES]
    if raw.get("region") in ("Urban", "Rural"):
        f["region"] = raw["region"]
    if raw.get("model_variant") in ("full", "cbc_only"):
        f["model_variant"] = raw["model_variant"]
    for k in ("awaiting", "unread_followups", "has_smear", "assigned_to_me", "registry_failing"):
        if raw.get(k) is True:
            f[k] = True
    if isinstance(raw.get("name_contains"), str) and raw["name_contains"].strip():
        f["name_contains"] = raw["name_contains"].strip()[:60]
    for k, lo, hi in (("case_id", 1, 10**9), ("days", 1, 365)):
        try:
            if raw.get(k) is not None:
                f[k] = max(lo, min(hi, int(raw[k])))
        except (TypeError, ValueError):
            pass
    for k in ("max_confidence", "min_confidence"):
        try:
            if raw.get(k) is not None:
                f[k] = max(0.0, min(1.0, float(raw[k])))
        except (TypeError, ValueError):
            pass
    f["sort"] = raw.get("sort") if raw.get("sort") in ("newest", "oldest", "confidence") else "newest"
    try:
        f["limit"] = max(1, min(25, int(raw.get("limit") or 10)))
    except (TypeError, ValueError):
        f["limit"] = 10
    return f


def keyword_parse(text: str) -> dict:
    """Offline fallback when no AI provider is configured."""
    t = text.lower()
    raw = {}
    cls = [c for c, words in (("Major", ("major",)), ("Intermedia", ("intermedia",)), ("Minor", ("trait", "minor")), ("Normal", ("normal",))) if any(w in t for w in words)]
    if "urgent" in t or "priority" in t:
        cls = cls or ["Major", "Intermedia"]
        raw["awaiting"] = True
    if cls:
        raw["classes"] = cls
    if re.search(r"pending|waiting|awaiting|unreviewed|not confirmed|open", t):
        raw["awaiting"] = True
    if "rural" in t: raw["region"] = "Rural"
    if "urban" in t: raw["region"] = "Urban"
    if "cbc" in t: raw["model_variant"] = "cbc_only"
    if "smear" in t or "image" in t: raw["has_smear"] = True
    if "follow" in t or "unread" in t: raw["unread_followups"] = True
    if "referred" in t: raw["status"] = ["referred"]
    if "confirmed" in t: raw["status"] = ["confirmed"]
    if "today" in t: raw["days"] = 1
    elif "week" in t: raw["days"] = 7
    elif "month" in t: raw["days"] = 30
    if "oldest" in t: raw["sort"] = "oldest"
    if re.search(r"\bdoctors?\b", t) and "refer" not in t: raw["entity"] = "doctors"
    elif re.search(r"\bpatients?\b", t): raw["entity"] = "patients"
    if re.search(r"\b(stats|summary|overview|how many)\b", t): raw["entity"] = "stats"
    m = re.search(r"case\s*#?\s*0*(\d+)", t)
    if m: raw["case_id"] = int(m.group(1))
    m = re.search(r"(?:named|called|for|of)\s+([a-z][a-z .'-]{1,40})$", t)
    if m: raw["name_contains"] = m.group(1).strip()
    return raw


def parse_request(text: str, role: str) -> dict:
    if healthbot.configured():
        try:
            out = healthbot._call_model([{"role": "user", "content": text}], system=PARSE_SYSTEM)
            m = re.search(r"\{.*\}", out, re.S)
            raw = json.loads(m.group(0)) if m else {}
            if raw.get("refuse"):
                return {"refuse": True}
            return sanitize(raw, role)
        except Exception:
            pass  # fall back to keywords
    raw = keyword_parse(text)
    if not raw:
        return {"refuse": True}
    return sanitize(raw, role)


def _visible(db: Session, user: User, q):
    if user.role == RoleEnum.doctor:
        mine = db.query(DoctorDecision.case_id).filter(DoctorDecision.doctor_id == user.id)
        q = q.filter(or_(Case.assigned_doctor_id == user.id, Case.assigned_doctor_id.is_(None), Case.id.in_(mine)))
    return q


def find_cases(db: Session, user: User, f: dict):
    q = _visible(db, user, db.query(Case).outerjoin(Prediction, Prediction.case_id == Case.id))
    if f.get("awaiting"):
        q = q.filter(Case.status.in_(OPEN))
        if user.role == RoleEnum.doctor:
            q = q.filter(or_(Case.assigned_doctor_id == user.id, Case.assigned_doctor_id.is_(None)))
    if f.get("status"):
        q = q.filter(Case.status.in_([CaseStatusEnum(s) for s in f["status"]]))
    if f.get("classes"):
        q = q.filter(Prediction.predicted_class.in_(f["classes"]))
    if f.get("region"):
        q = q.filter(Case.region == f["region"])
    if f.get("model_variant"):
        q = q.filter(Prediction.model_variant == f["model_variant"])
    if f.get("has_smear"):
        q = q.filter(Case.blood_smear_image_path.isnot(None))
    if f.get("assigned_to_me") and user.role == RoleEnum.doctor:
        q = q.filter(Case.assigned_doctor_id == user.id)
    if f.get("unread_followups"):
        unread = db.query(StatusUpdate.case_id).filter(StatusUpdate.doctor_seen == False)  # noqa: E712
        q = q.filter(Case.id.in_(unread))
        if user.role == RoleEnum.doctor:
            q = q.filter(Case.assigned_doctor_id == user.id)
    if f.get("case_id"):
        q = q.filter(Case.id == f["case_id"])
    if f.get("days"):
        q = q.filter(Case.created_at >= datetime.utcnow() - timedelta(days=f["days"]))
    if f.get("max_confidence") is not None:
        q = q.filter(Prediction.confidence <= f["max_confidence"])
    if f.get("min_confidence") is not None:
        q = q.filter(Prediction.confidence >= f["min_confidence"])
    if f.get("name_contains"):
        like = "%" + f["name_contains"].lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        q = q.join(User, User.id == Case.patient_id).filter(func.lower(User.full_name).like(like, escape="\\"))
    total = q.count()
    order = {"oldest": Case.created_at.asc(), "confidence": Prediction.confidence.asc()}.get(f.get("sort"), Case.created_at.desc())
    rows = q.order_by(order, Case.id.desc()).limit(f.get("limit", 10)).all()
    unread = dict(db.query(StatusUpdate.case_id, func.count(StatusUpdate.id))
                  .filter(StatusUpdate.doctor_seen == False, StatusUpdate.case_id.in_([c.id for c in rows]) if rows else False)  # noqa: E712
                  .group_by(StatusUpdate.case_id).all()) if rows else {}
    items = [{"id": c.id, "patient": c.patient_name, "age": c.age, "region": c.region, "status": c.status.value,
              "predicted": c.prediction.predicted_class if c.prediction else None,
              "confidence": round(c.prediction.confidence, 3) if c.prediction else None,
              "variant": c.prediction.model_variant if c.prediction else None,
              "created_at": c.created_at.isoformat(), "has_smear": c.has_smear,
              "doctor": c.assigned_doctor_name, "unread": unread.get(c.id, 0)} for c in rows]
    return items, total


def find_users(db: Session, f: dict, entity: str):
    q = db.query(User)
    if entity == "doctors":
        q = q.filter(User.role == RoleEnum.doctor)
    elif entity == "patients":
        q = q.filter(User.role == RoleEnum.patient)
    if f.get("days"):
        q = q.filter(User.created_at >= datetime.utcnow() - timedelta(days=f["days"]))
    if f.get("name_contains"):
        like = "%" + f["name_contains"].lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        q = q.filter(or_(func.lower(User.full_name).like(like, escape="\\"), func.lower(User.email).like(like, escape="\\")))
    users = q.order_by(User.created_at.desc()).all()
    profiles = {p.user_id: p for p in db.query(DoctorProfile).all()}
    out = []
    for u in users:
        p = profiles.get(u.id)
        failing = bool(p) and not live_profile(p)
        if f.get("registry_failing") and not failing:
            continue
        out.append({"id": u.id, "role": u.role.value, "name": u.full_name or "—",
                    "contact": u.phone if u.email.endswith("@phone.medlucid.invalid") else u.email,
                    "registered": u.created_at.isoformat(), "nmc": p.nmc_registration_number if p else None,
                    "registry_ok": (not failing) if p else None})
    total = len(out)
    return out[: f.get("limit", 10)], total


def stats(db: Session, user: User):
    if user.role == RoleEnum.admin:
        n = lambda m, *c: db.query(func.count(m.id)).filter(*c).scalar()
        return [("Patients", n(User, User.role == RoleEnum.patient)), ("Doctors", n(User, User.role == RoleEnum.doctor)),
                ("Cases", n(Case)), ("Awaiting a doctor", n(Case, Case.status.in_(OPEN))), ("Confirmed", n(Case, Case.status == CaseStatusEnum.confirmed)),
                ("Doctor decisions", n(DoctorDecision)), ("Unread follow-ups", n(StatusUpdate, StatusUpdate.doctor_seen == False)),  # noqa: E712
                ("Chat messages", n(ChatMessage)), ("Activity events", n(ActivityLog))]
    _, n_wait = find_cases(db, user, {"awaiting": True, "limit": 1})
    _, n_urgent = find_cases(db, user, {"awaiting": True, "classes": ["Major", "Intermedia"], "limit": 1})
    _, n_follow = find_cases(db, user, {"unread_followups": True, "limit": 1})
    mine = db.query(DoctorDecision).filter(DoctorDecision.doctor_id == user.id, DoctorDecision.decision.notin_([DecisionEnum.refer, DecisionEnum.reject])).all()
    accepted = sum(d.decision == DecisionEnum.accept for d in mine)
    return [("Waiting for review", n_wait), ("Urgent (Major/Intermedia)", n_urgent), ("Unread follow-ups", n_follow),
            ("Cases you reviewed", len(mine)), ("Agreement with AI", f"{round(100 * accepted / len(mine))}%" if mine else "—")]


def describe(f: dict) -> str:
    bits = []
    if f.get("classes"): bits.append("/".join("Trait" if c == "Minor" else c for c in f["classes"]))
    if f.get("awaiting"): bits.append("awaiting review")
    if f.get("status"): bits.append("status " + "/".join(f["status"]))
    for k, label in (("region", "{}"), ("model_variant", "{} model")):
        if f.get(k): bits.append(label.format(f[k]))
    if f.get("has_smear"): bits.append("with smear image")
    if f.get("unread_followups"): bits.append("unread follow-ups")
    if f.get("days"): bits.append(f"last {f['days']} day(s)")
    if f.get("name_contains"): bits.append(f"name/contact contains “{f['name_contains']}”")
    if f.get("max_confidence") is not None: bits.append(f"confidence ≤ {round(f['max_confidence'] * 100)}%")
    return ", ".join(bits) or "no filters"


def run(db: Session, user: User, f: dict) -> dict:
    role = user.role.value
    entity = f.get("entity", "cases")
    if entity == "stats":
        rows = stats(db, user)
        return {"kind": "stats", "title": "System summary" if role == "admin" else "Your stats",
                "summary": "Here are the current numbers.", "stats": [{"label": a, "value": b} for a, b in rows]}
    if entity in ("patients", "doctors", "users"):
        items, total = find_users(db, f, entity)
        word = {"patients": "patient", "doctors": "doctor", "users": "user"}[entity]
        return {"kind": "users", "title": f"{word.capitalize()}s", "items": items, "total": total,
                "summary": f"Found {total} {word}{'' if total == 1 else 's'} ({describe(f)})."
                           + (f" Showing the first {len(items)}." if total > len(items) else "")}
    items, total = find_cases(db, user, f)
    return {"kind": "cases", "title": "Cases", "items": items, "total": total,
            "summary": f"Found {total} case{'' if total == 1 else 's'} ({describe(f)})."
                       + (f" Showing the first {len(items)} — narrow it down for fewer." if total > len(items) else "")}


def action_filter(role: str, action_id: str):
    for a in ACTIONS.get(role, []):
        if a["id"] == action_id:
            if a.get("stats"):
                return {"entity": "stats"}, a["label"]
            return sanitize({"entity": a.get("entity", "cases"), **a.get("filter", {})}, role), a["label"]
    return None, None
