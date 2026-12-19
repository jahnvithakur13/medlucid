"""Research-only beta-thalassemia model utilities."""

import numpy as np
import pandas as pd
from scipy.stats import beta
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
)
from sklearn.utils.validation import check_is_fitted


LABELS = ["Normal", "Minor", "Intermedia", "Major"]
CBC = ["age", "mcv", "mch", "hemoglobin"]
FULL = CBC + ["hba2", "hbf"]
FEATURE_SETS = {"full": FULL, "cbc_only": CBC}
# Broad error-detection bounds, not diagnostic reference intervals.
BOUNDS = {
    "age": (0, 120),
    "mcv": (30, 200),
    "mch": (5, 70),
    "hemoglobin": (0.1, 25),
    "hba2": (0, 100),
    "hbf": (0, 100),
}
DISCLAIMER = (
    "Research prototype, not a diagnosis or a clinically validated screening tool. "
    "Training labels were derived from laboratory rules rather than independently "
    "confirmed diagnoses. Normal means the dataset's rule-based comparison class; "
    "it does not establish health or exclude anemia. Model probabilities are "
    "uncalibrated scores, not clinical confidence. A qualified clinician must "
    "review findings and arrange appropriate confirmatory testing."
)


def clean_features(frame, features):
    missing = set(features) - set(frame.columns)
    if missing:
        raise ValueError(f"Missing columns: {sorted(missing)}")
    result = frame.loc[:, features].apply(pd.to_numeric, errors="coerce")
    for name in features:
        low, high = BOUNDS[name]
        result[name] = result[name].where(result[name].between(low, high))
    return result.astype(float)


class LabCleaner(TransformerMixin, BaseEstimator):
    def fit(self, X, y=None):
        self.feature_names_in_ = np.asarray(X.columns, dtype=object)
        self.n_features_in_ = len(self.feature_names_in_)
        return self

    def transform(self, X):
        check_is_fitted(self)
        return clean_features(X, list(self.feature_names_in_))

    def get_feature_names_out(self, input_features=None):
        check_is_fitted(self)
        return self.feature_names_in_


def profile_groups(frame):
    """Keep identical observed CBC profiles together across both model variants."""
    clean = clean_features(frame, CBC)
    return pd.util.hash_pandas_object(clean, index=False).to_numpy()


def audit(frame):
    clean = clean_features(frame, FULL)
    raw = frame[FULL].apply(pd.to_numeric, errors="coerce")
    result = {
        "rows": len(frame),
        "class_counts": frame["label"].value_counts().to_dict(),
        "missing_or_unparseable": raw.isna().sum().to_dict(),
        "invalid_values_set_missing": (raw.notna() & clean.isna()).sum().to_dict(),
        "repeated_cbc_profiles": int(pd.Series(profile_groups(frame)).duplicated().sum()),
        "missing_hbf_by_label": pd.crosstab(
            frame["label"], clean["hbf"].isna()
        ).to_dict(),
    }
    return result


def accuracy_interval(correct, total):
    """Exact two-sided 95% Clopper-Pearson interval for a binomial proportion."""
    if total == 0:
        return [None, None]
    return [
        0.0 if correct == 0 else float(beta.ppf(0.025, correct, total - correct + 1)),
        1.0 if correct == total else float(beta.ppf(0.975, correct + 1, total - correct)),
    ]


def evaluate(y_true, y_pred):
    truth, pred = np.asarray(y_true), np.asarray(y_pred)
    present = [label for label in LABELS if label in set(truth)]
    report = classification_report(
        truth, pred, labels=LABELS, output_dict=True, zero_division=0
    )
    positive = truth != "Normal"
    negative = ~positive
    recalls = [report[label]["recall"] for label in present]
    return {
        "n": len(truth),
        "accuracy": float(accuracy_score(truth, pred)),
        "accuracy_95pct_ci": accuracy_interval(int((truth == pred).sum()), len(truth)),
        "balanced_accuracy_present_classes": float(np.mean(recalls)),
        "macro_f1_present_classes": float(
            f1_score(truth, pred, labels=present, average="macro", zero_division=0)
        ),
        "thalassemia_sensitivity": (
            float(np.mean(pred[positive] != "Normal")) if positive.any() else None
        ),
        "normal_specificity": (
            float(np.mean(pred[negative] == "Normal")) if negative.any() else None
        ),
        "class_order": LABELS,
        "absent_true_classes": [label for label in LABELS if label not in present],
        "classification_report": report,
        "confusion_matrix": confusion_matrix(truth, pred, labels=LABELS).tolist(),
    }


def subgroup_metrics(y_true, y_pred, groups):
    truth, pred, group = np.asarray(y_true), np.asarray(y_pred), np.asarray(groups)
    result = {}
    for value in pd.unique(group):
        mask = pd.isna(group) if pd.isna(value) else group == value
        metrics = evaluate(truth[mask], pred[mask])
        result[str(value)] = {
            "n": metrics["n"],
            "accuracy": metrics["accuracy"],
            "accuracy_95pct_ci": metrics["accuracy_95pct_ci"],
            "thalassemia_sensitivity": metrics["thalassemia_sensitivity"],
            "normal_specificity": metrics["normal_specificity"],
            "per_class_recall": {
                name: metrics["classification_report"][name]["recall"]
                for name in LABELS if name not in metrics["absent_true_classes"]
            },
            "small_group_warning": metrics["n"] < 100,
        }
    return result


def load_external(path):
    raw = pd.read_csv(path)
    renamed = raw.rename(columns={
        "Current_Age": "age",
        "MCV (fL)": "mcv",
        "MCH (pg)": "mch",
        "Pre-Transfusion_Hb (g/dL)": "hemoglobin",
        "HbF_Percent (%)": "hbf",
        "Thalassemia_Type": "label",
    })
    if not set(renamed["label"]).issubset(LABELS):
        raise ValueError("External dataset has unknown labels.")
    return renamed, raw


def predict_case(artifact, values):
    features = artifact["features"]
    required = CBC + (["hba2", "hbf"] if artifact["variant"] == "full" else [])
    for name in required:
        if values.get(name) is None:
            raise ValueError(f"{name} is required for {artifact['variant']}.")
    row = pd.DataFrame([{name: values.get(name, np.nan) for name in features}])
    cleaned = clean_features(row, features)
    if cleaned.isna().any().any():
        invalid = cleaned.columns[cleaned.isna().any()].tolist()
        raise ValueError(f"Missing, nonnumeric or implausible inputs: {invalid}")
    model = artifact["pipeline"]
    scores = model.predict_proba(row)[0]
    classes = list(model.classes_)
    return {
        "model": artifact["variant"],
        "research_prediction": str(model.predict(row)[0]),
        "uncalibrated_scores": dict(zip(classes, map(float, scores))),
        "clinical_use_allowed": False,
        "warning": DISCLAIMER,
    }
