<p align="center">
  <img src="frontend/public/logo-full.png" alt="MedLucid" width="260" />
</p>

<h1 align="center">MedLucid</h1>
<p align="center"><b>Explainable, doctor-accountable thalassemia screening, care and doctor finder.</b></p>

<p align="center">
  <img alt="FastAPI" src="https://img.shields.io/badge/backend-FastAPI-009688" />
  <img alt="React" src="https://img.shields.io/badge/frontend-React%2019%20%2B%20Vite-61dafb" />
  <img alt="ML" src="https://img.shields.io/badge/ML-scikit--learn%20RandomForest-f7931e" />
  <img alt="Status" src="https://img.shields.io/badge/status-academic%20prototype-lightgrey" />
</p>

MedLucid helps people find out early whether their blood report could point to **thalassemia**, and makes sure a **verified hematologist** — not an algorithm — has the last word. A patient uploads a lab report, the values are read automatically, a quick normal / abnormal screen is shown, and a doctor reviews the case with the reasons behind the AI's suggestion. Patients can also find thalassemia specialists near them and book a video or in-person consultation.

> **Not a medical device.** MedLucid supports screening; it does not diagnose or replace a doctor.

Built as the **B.Tech Major Project** of the Department of Computer Science, **IMS Engineering College, Ghaziabad** (session 2026–27).

<p align="center">
  <img src="docs/screenshots/01-login.png" alt="Login" width="32%" />
  <img src="docs/screenshots/02-about-thalassemia.png" alt="About thalassemia" width="32%" />
  <img src="docs/screenshots/03-about-team.png" alt="About the team" width="32%" />
</p>

## Features

**Patients**
- Upload a lab-report photo — the values (Hb, MCV, MCH, age, HbA2, HbF, …) are **read on the server with local OCR** and pre-filled for you to check. Only the image is mandatory.
- Quick **Normal / Abnormal** screening result. The detailed prediction is deliberately *not* shown to patients.
- Weight, blood group and blood pressure can be recorded with each case; RDW enables the HbE / α-thalassemia pattern screen.
- A **blood-smear photo** can be attached: a red-cell CNN classifies cell shapes and draws Grad-CAM heatmaps (shown to the doctor only).
- **Nearby thalassemia / hematology doctors** from GPS or a city / PIN code; book a **video or in-person consultation** from a list of free slots.
- **Genny** — a health assistant restricted to medical questions, which always ends with “please consult a doctor”.

**Doctors**
- Case queue with the model's class scores, a *what drove the score* chart, lab values against reference ranges, the HbE / α pattern screen and the smear's red-cell morphology with Grad-CAM.
- Accept, modify or refer; every decision is logged and feeds a personal agreement (trust) score.
- Consultation requests with a live notification badge: confirm, reschedule or decline; Jitsi video links are created on confirmation.
- Doctors set their own practice location so patients can find them.
- **Clinix** — a records assistant that turns plain-language questions into safe, role-scoped database filters (patient data is never sent to the AI).

**Admins**
- Dashboard: sign-ups, logins, cases, decisions, bot usage, activity history and bot chat records.
- **Real doctor verification**: doctors upload a registration certificate and photo ID; OCR checks that the registration number and name appear on the certificate; the admin confirms the number on the NMC / State Medical Council register and approves. The ID photo is deleted as soon as the admin decides.

**Accounts & security**
- Sign-up confirmed by a 6-digit OTP (email or mobile), forgot-password with OTP, strong-password rules, bcrypt hashes, JWT sessions, role-based access (patient / doctor / admin).
- Patients only see their own cases; doctors only see cases assigned to them or in the open queue.

## Tech stack

| Layer | Technology |
|---|---|
| Frontend | React 19, Vite, plain CSS (no chart library — custom accessible HTML/CSS charts) |
| Backend | FastAPI, SQLAlchemy, SQLite (swap `DATABASE_URL` for Postgres), JWT |
| ML | scikit-learn RandomForest (two variants) + SVM HbE/α screen; red-cell CNN (PyTorch → ONNX Runtime) with Grad-CAM; perturbation explanations |
| OCR | RapidOCR (ONNX) — runs locally, nothing is sent to outside services |
| Maps | OpenStreetMap (Overpass / Nominatim) — free, no API key |
| Video | Jitsi Meet rooms with unguessable names |
| Chat bots | Any OpenAI-compatible provider (e.g. Groq) or Anthropic, configured by an API key you supply |
| Registry | A small stand-alone verification service (`registry_service/`) used in demo mode |

## Architecture

```
frontend/          React SPA (src/pages, src/components); built into frontend/dist
backend/
  app/             FastAPI app: routers (auth, patient, doctor, admin, ml, clinix), models, OTP,
                   report_reader (OCR), nearby (maps), scheduling (slots + video links), healthbot, clinix
  ml/              training scripts (train_screening.py, image/), datasets (Thai CBC), model artifacts (.joblib, .onnx) and metrics
  tests/           end-to-end API tests (34)
registry_service/  stand-alone doctor-registry API used when DOCTOR_VERIFICATION=registry
docs/screenshots/  images used in this README
```

The model is chosen per request: the **full** model (CBC + HbA2 + HbF) when both HbA2 and HbF are present, otherwise the **CBC-only** model, whose cases are flagged as low reliability.

## Quick start

Requirements: Python 3.11+ and Node.js 18+.

**macOS / Linux**
```bash
python3 -m venv backend/venv
backend/venv/bin/pip install -r backend/requirements.txt
cp backend/.env.example backend/.env       # then set JWT_SECRET_KEY (see the file)
(cd backend && venv/bin/python seed_demo.py)   # creates the demo accounts
./start_all.sh                              # registry service (8001) + MedLucid (8000)
```
Open **http://127.0.0.1:8000** (API docs at `/docs`).

**Windows:** `start.bat` builds the UI, creates the virtual environment, seeds demo data and serves MedLucid. It does not start the registry service — set `DOCTOR_VERIFICATION=manual` (below) or start `registry_service` yourself.

### Configuration (`backend/.env`)

| Variable | Purpose |
|---|---|
| `JWT_SECRET_KEY` | **Required.** Generate with `python -c "import secrets; print(secrets.token_hex(32))"`. The app refuses the placeholder. |
| `DOCTOR_VERIFICATION` | `manual` = real mode (certificate + ID + admin approval). `registry` = demo mode (auto-check against `registry_service`). |
| `SMTP_*` | Email OTPs (e.g. Gmail with an App Password). Without it, codes are printed in the server log. |
| `SMS_GATEWAY_*` / `TWILIO_*` | Optional SMS OTPs. |
| `HEALTHBOT_*` / `ANTHROPIC_API_KEY` | Optional — enables the Genny and Clinix assistants. |
| `NMC_VERIFY_URL`, `NMC_VERIFY_KEY` | Point at a registry/verifier service (demo mode). |

Never commit `.env` — it is git-ignored.

## Machine-learning models

| Model | Input | Result (honest reading) |
|---|---|---|
| Random Forest, full | age, Hb, MCV, MCH, HbA2, HbF | 99.5 % on the internal test set, but the labels were derived from HbA2/HbF/Hb rules, so this is agreement with those rules |
| Random Forest, CBC-only | age, Hb, MCV, MCH | 63.8 % internally (baseline 62.2 %), 8.3 % on an external cohort — a weak hint, flagged as low reliability |
| SVM, HbE / α pattern screen | Hb, MCV, MCH, RDW | 74.1 % four-class on an external cohort; for abnormal vs normal it is **no better than the MCV < 80 / MCH < 27 rule** |
| Red-cell CNN + Grad-CAM (ONNX) | blood-smear photo | 88.7 % on held-out smears, but only 61–89 % on a laboratory it was not trained on; it classifies cell *shapes*, it does not diagnose thalassemia |

All model outputs except the normal/abnormal flag are shown to verified doctors only. Training scripts, public-data download and the experiment results (a retraining study that reproduces the CNN and tests stain-robustness tricks and a pre-registered 30-vs-50-epoch confirmation) are described in [backend/ml/README.md](backend/ml/README.md).

## Tests

```bash
cd backend
venv/bin/python -m unittest discover -s tests
```

## Team

**Jahnvi Singh · Palak Tripathi · Satyam Kumar** — B.Tech Computer Science (4th year), IMS Engineering College, Ghaziabad.
Project guide: **Mr. R.K. Singh**, Assistant Professor, Department of Computer Science.
