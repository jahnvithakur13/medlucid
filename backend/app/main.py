from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app import ml_service, report_reader
from app.config import settings
from app.database import Base, engine, ensure_columns, backfill_doctor_details
from app.routers import auth, patient, doctor, admin, ml, clinix

# Creates tables if they don't exist yet. Fine for dev; use Alembic migrations
# once the schema stabilizes and you have real data you can't just drop.
Base.metadata.create_all(bind=engine)
ensure_columns()
backfill_doctor_details()
ml_service.load_models()  # fail fast at startup if the model files are missing
report_reader.warm_up()

app = FastAPI(
    title="MedLucid API",
    description="Backend for MedLucid — explainable, fair, doctor-accountable thalassemia screening",
    version="0.2.0",
)

# Auth uses Bearer tokens (no cookies), so credentials stay off and origins are an explicit list.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(patient.router)
app.include_router(doctor.router)
app.include_router(admin.router)
app.include_router(ml.router)
app.include_router(clinix.router)


@app.get("/health")
def health_check():
    return {"status": "MedLucid API is running", "models_loaded": sorted(ml_service.load_models())}


# Serve the built React app (frontend/dist) from the same server when it exists.
FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if FRONTEND_DIST.is_dir():
    app.mount("/", StaticFiles(directory=FRONTEND_DIST, html=True), name="frontend")
else:
    @app.get("/")
    def root():
        return {"status": "MedLucid API is running", "docs": "/docs"}
