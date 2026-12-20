"""Loads the trained MedLucid research models and runs predictions in-process."""

import json
import sys
from functools import lru_cache
from pathlib import Path

import joblib
import pandas as pd

ML_DIR = Path(__file__).resolve().parent.parent / "ml"
ARTIFACTS = ML_DIR / "artifacts"
# The pickled pipelines reference `medlucid.LabCleaner`, so the module must be importable by that name.
if str(ML_DIR) not in sys.path:
    sys.path.insert(0, str(ML_DIR))

import medlucid  # noqa: E402

DISPLAY_LABELS = {
    "Normal": "Normal",
    "Minor": "Trait / Minor",
    "Intermedia": "Intermedia",
    "Major": "Major",
}
FEATURE_LABELS = {
    "age": ("Age", "years"),
    "mcv": ("MCV", "fL"),
    "mch": ("MCH", "pg"),
    "hemoglobin": ("Hemoglobin", "g/dL"),
    "hba2": ("HbA2", "%"),
    "hbf": ("HbF", "%"),
}


@lru_cache
def load_models():
    return {
        variant: joblib.load(ARTIFACTS / "models" / f"{variant}.joblib")
        for variant in ("full", "cbc_only")
    }


@lru_cache
def load_metrics():
    return json.loads((ARTIFACTS / "reports" / "metrics.json").read_text(encoding="utf-8"))


def choose_variant(values):
    """Full model needs both HbA2 and HbF; otherwise fall back to the CBC-only model."""
    has_hplc = values.get("hba2") is not None and values.get("hbf") is not None
    return "full" if has_hplc else "cbc_only"


def explain(artifact, values, predicted_class):
    """Perturbation explanation: how much the predicted-class score drops when one
    input is replaced by the training median. Positive = the value supports the prediction."""
    pipeline = artifact["pipeline"]
    features = artifact["features"]
    medians = dict(zip(features, pipeline.named_steps["impute"].statistics_[: len(features)]))
    class_index = list(pipeline.classes_).index(predicted_class)
    base_row = {name: values[name] for name in features}
    base = pipeline.predict_proba(pd.DataFrame([base_row]))[0][class_index]

    factors = []
    for name in features:
        changed = dict(base_row, **{name: float(medians[name])})
        score = pipeline.predict_proba(pd.DataFrame([changed]))[0][class_index]
        label, unit = FEATURE_LABELS[name]
        factors.append({
            "feature": name,
            "label": f"{label} = {values[name]:g} {unit}",
            "value": float(values[name]),
            "reference_median": round(float(medians[name]), 2),
            "contribution": round(float(base - score), 4),
        })
    return sorted(factors, key=lambda f: abs(f["contribution"]), reverse=True)


def can_screen(values):
    """The HbE / alpha screen needs Hb, MCV, MCH and RDW (age is not used)."""
    return all(values.get(k) is not None for k in ("hemoglobin", "mcv", "mch", "rdw"))


def can_predict(values):
    """The model needs age, Hb, MCV and MCH; HbA2/HbF are optional extras."""
    return all(values.get(k) is not None for k in ("age", "hemoglobin", "mcv", "mch"))


def predict(values):
    """values: dict with age, hemoglobin, mcv, mch and optional hba2, hbf.
    Raises ValueError for missing or implausible inputs."""
    variant = choose_variant(values)
    artifact = load_models()[variant]
    result = medlucid.predict_case(artifact, values)
    predicted = result["research_prediction"]
    scores = result["uncalibrated_scores"]
    return {
        "predicted_class": predicted,
        "display_label": DISPLAY_LABELS[predicted],
        "confidence": scores[predicted],
        "class_probabilities": {name: scores.get(name, 0.0) for name in medlucid.LABELS},
        "top_factors": explain(artifact, values, predicted),
        "model_variant": variant,
        "warning": result["warning"],
        "clinical_use_allowed": False,
    }


def _pct(value):
    return None if value is None else round(100 * value, 1)


@lru_cache
def load_screening():
    return joblib.load(ARTIFACTS / "models" / "screening.joblib")


@lru_cache
def load_screening_metrics():
    return json.loads((ARTIFACTS / "reports" / "screening_metrics.json").read_text(encoding="utf-8"))


def screening_summary():
    m = load_screening_metrics()
    model = m["models"]["screen_basic"]
    ext, internal, rule = model["external"], model["internal_test"], m["rule_baseline_mcv80_or_mch27"]["external"]
    return {
        "dataset": m["dataset"],
        "features": model["features"],
        "estimator": model["selected_estimator"],
        "internal_accuracy_pct": _pct(internal["accuracy"]),
        "external_n": ext["n"],
        "external_accuracy_pct": _pct(ext["accuracy"]),
        "external_accuracy_95ci_pct": [_pct(x) for x in ext["accuracy_95pct_ci"]],
        "external_per_class_recall_pct": {k: _pct(v) for k, v in ext["per_class_recall"].items()},
        "external_abnormal_sensitivity_pct": _pct(ext["binary_abnormal"]["sensitivity"]),
        "external_abnormal_specificity_pct": _pct(ext["binary_abnormal"]["specificity"]),
        "rule_mcv80_mch27_sensitivity_pct": _pct(rule["sensitivity"]),
        "rule_mcv80_mch27_specificity_pct": _pct(rule["specificity"]),
        "limitations": m["limitations"],
    }


def screen(values):
    """HbE / alpha-thalassemia pattern screen. Returns None when RDW (or Hb / MCV / MCH) was not supplied."""
    if not can_screen(values):
        return None
    artifact = load_screening()
    row = pd.DataFrame([{name: float(values[name]) for name in artifact["features"]}])
    probs = dict(zip(artifact["pipeline"].classes_, map(float, artifact["pipeline"].predict_proba(row)[0])))
    pattern = max(probs, key=probs.get)
    summary = screening_summary()
    return {
        "predicted_pattern": pattern,
        "display_label": artifact["class_labels"][pattern],
        "probabilities": {c: round(probs.get(c, 0.0), 4) for c in artifact["classes"]},
        "class_labels": artifact["class_labels"],
        "abnormal_probability": round(1 - probs.get("normal", 0.0), 4),
        "rule_mcv80_or_mch27_positive": bool(values["mcv"] < 80 or values["mch"] < 27),
        "external_accuracy_pct": summary["external_accuracy_pct"],
        "warning": artifact["warning"],
        "clinical_use_allowed": False,
    }


def model_info():
    """Compact, frontend-friendly summary of metrics.json."""
    metrics = load_metrics()
    models = {}
    for variant, data in metrics["models"].items():
        internal = data["internal_test"]
        entry = {
            "features": data["features"],
            "estimator": data["selected_estimator"],
            "internal_test": {
                "n": internal["n"],
                "accuracy_pct": _pct(internal["accuracy"]),
                "accuracy_95ci_pct": [_pct(x) for x in internal["accuracy_95pct_ci"]],
                "balanced_accuracy_pct": _pct(internal["balanced_accuracy_present_classes"]),
                "per_class_recall_pct": {
                    name: _pct(internal["classification_report"][name]["recall"])
                    for name in medlucid.LABELS
                },
            },
            "majority_baseline_accuracy_pct": _pct(data["majority_baseline"]["accuracy"]),
        }
        external = data.get("external_bangladesh")
        if external and "n" in external:
            entry["external_bangladesh"] = {
                "n": external["n"],
                "accuracy_pct": _pct(external["accuracy"]),
                "thalassemia_sensitivity_pct": _pct(external["thalassemia_sensitivity"]),
            }
        elif external:
            entry["external_bangladesh"] = {"not_evaluated": external.get("reason", "Not evaluated")}
        subgroups = data.get("external_subgroups", {}).get("Residence_Type")
        if subgroups:
            entry["fairness_by_residence"] = {
                group: {
                    "n": g["n"],
                    "accuracy_pct": _pct(g["accuracy"]),
                    "small_group_warning": g["small_group_warning"],
                }
                for group, g in subgroups.items()
            }
        models[variant] = entry
    return {
        "warning": metrics["warning"],
        "clinical_validation": metrics["clinical_validation"],
        "limitations": metrics["limitations"],
        "training_rows": metrics["data_audit"]["rows"],
        "training_class_counts": metrics["data_audit"]["class_counts"],
        "models": models,
        "screening": screening_summary(),
    }
