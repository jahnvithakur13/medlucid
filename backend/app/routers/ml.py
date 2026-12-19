from fastapi import APIRouter, Depends, HTTPException

from app import ml_service
from app.dependencies import require_verified_doctor
from app.schemas import LabValues, PredictionResult

router = APIRouter(prefix="/ml", tags=["ML model"])


@router.get("/model-info")
def model_info():
    """Model metrics, fairness-by-residence results and limitations (from metrics.json)."""
    return ml_service.model_info()


@router.post("/predict", response_model=PredictionResult)
def predict(payload: LabValues, _doctor=Depends(require_verified_doctor)):
    """Verified doctors only (returns raw scores and factors). Stateless prediction — nothing is stored. Use /patient/cases to save a screening."""
    try:
        return ml_service.predict(payload.to_model_input())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
