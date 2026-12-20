from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

from app import ml_service, smear_service, smears
from app.dependencies import require_verified_doctor
from app.schemas import LabValues, PredictionResult

router = APIRouter(prefix="/ml", tags=["ML model"])


@router.get("/model-info")
def model_info():
    """Model metrics, fairness-by-residence results, the HbE / alpha screen summary and limitations."""
    return ml_service.model_info()


@router.post("/predict", response_model=PredictionResult)
def predict(payload: LabValues, _doctor=Depends(require_verified_doctor)):
    """Verified doctors only (returns raw scores and factors). Stateless prediction — nothing is stored.
    Use /patient/cases to save a screening. The HbE / alpha screen is added when RDW is supplied."""
    try:
        values = payload.to_model_input()
        return {**ml_service.predict(values), "screening": ml_service.screen(values)}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.get("/smear-model-info")
def smear_model_info():
    """Red-cell morphology CNN: datasets, test metrics and cross-dataset (external) results."""
    return smear_service.model_info()


@router.post("/smear")
def analyse_smear(file: UploadFile = File(...), _doctor=Depends(require_verified_doctor)):
    """Verified doctors only. Stateless smear analysis (nothing is stored); patients' smear photos are analysed
    when they attach them to a case."""
    return smears.run(file)
