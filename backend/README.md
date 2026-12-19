# MedLucid Backend

FastAPI backend for MedLucid — role-based (patient/doctor/admin), JWT-authenticated,
with the doctor-verification and trust-score logic built in.

**This has been tested end-to-end** — register → login → case creation → doctor
verification gate → doctor decision → trust score, all confirmed working.

## Setup

```bash
cd medlucid_backend
python3 -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate

pip install -r requirements.txt
cp .env.example .env              # edit if you want Postgres instead of SQLite

uvicorn app.main:app --reload --port 8000
```

Open **http://127.0.0.1:8000/docs** — FastAPI auto-generates an interactive
Swagger UI for every endpoint. Use this to test routes by hand before your
frontend teammate wires up real calls.

## Project structure

```
app/
  main.py         entrypoint, wires up routers + CORS
  config.py       loads settings from .env
  database.py     SQLAlchemy engine/session
  models.py       ORM tables: User, DoctorProfile, Case, Prediction,
                  DoctorDecision, Appointment, StatusUpdate
  schemas.py      Pydantic request/response models
  auth.py         JWT + password hashing
  dependencies.py role-based access control (require_role, require_verified_doctor)
  routers/
    auth.py       /auth/register, /auth/login
    patient.py    /patient/cases, /patient/appointments, /patient/status-updates
    doctor.py     /doctor/case-queue, /doctor/cases/{id}/decision, /doctor/trust-score
    admin.py      /admin/doctors/pending, /admin/doctors/{id}/approve
```

## How the accountability flow actually works in code

1. `POST /auth/register` with `role: "doctor"` creates the user AND a
   `DoctorProfile` row with `status: pending` — the doctor role is NOT usable yet.
2. Any doctor-only route (`/doctor/*`) is gated by `require_verified_doctor` in
   `dependencies.py` — it checks `DoctorProfile.status == verified` and returns
   403 if not. This is what makes "fake doctor account" impossible to exploit.
3. `POST /admin/doctors/{id}/approve` is the only thing that flips status to
   `verified`. In production, call the real NMC registry API inside this
   endpoint before approving — right now it just trusts the admin's judgment,
   which is fine for your demo but flag this as a known simplification if asked.
4. `POST /doctor/cases/{id}/decision` logs every accept/modify/reject/refer to
   `DoctorDecision`. `GET /doctor/trust-score` aggregates those into the
   agreement-rate number for your trust-score feature.

## Where to plug in the ML team's models

Open `app/routers/patient.py` and look at `_run_stub_prediction()` — right now
it returns hardcoded fake numbers so the rest of the app has something to work
with. Replace that function's body with a real call to whatever the ML
pipeline exposes, e.g.:

```python
import requests

def _run_real_prediction(case: Case, db: Session):
    response = requests.post("http://localhost:8001/predict", json={
        "cbc_hb": case.cbc_hb,
        "cbc_mcv": case.cbc_mcv,
        "cbc_hba2": case.cbc_hba2,
        "image_path": case.blood_smear_image_path,
        "family_history_text": case.family_history_text,
    })
    result = response.json()
    prediction = Prediction(
        case_id=case.id,
        predicted_class=result["predicted_class"],
        confidence=result["confidence"],
        class_probabilities=json.dumps(result["class_probabilities"]),
        shap_top_factors=json.dumps(result["shap_top_factors"]),
        gradcam_image_path=result.get("gradcam_image_path"),
    )
    db.add(prediction)
    case.status = CaseStatusEnum.predicted
    db.commit()
```

Don't wait for the ML model to be finished before building the rest — the stub
lets you build and demo the whole app today, and you swap one function's body
later.

## Still to add (not built yet, listed so nothing gets forgotten)

- Image upload endpoint for the blood smear (`python-multipart` is already in
  requirements.txt for this — use `UploadFile` in a new route)
- Alembic migrations (currently `Base.metadata.create_all` just creates tables
  on startup — fine for now, but you'll want real migrations once your schema
  stabilizes and you have data you can't afford to drop)
- Rate limiting / stricter CORS before this touches anything beyond your demo
- The alpha/beta dual-pathway routing logic discussed separately — this would
  live inside the real `_run_real_prediction` function once the ML side
  decides on the routing rule (e.g. based on HbA2 presence)
