"""Train the HbE / alpha-thalassemia CBC screening models on the Thai CBC indices dataset.

Data: "CBC indices data set" (Mendeley Data, doi:10.17632/p85w7tbjbh.1), 5,778 records for
development and an independent 625-record external cohort.
Labels (from the dataset authors): 0 = normal / not clinically significant,
1 = normal Hb typing +/- possible alpha-thalassemia, 2 = Hb E trait +/- alpha-thalassemia,
3 = other thalassemic patterns.

Run from backend/:  venv\\Scripts\\python.exe ml\\train_screening.py
"""

import hashlib
import json
import platform
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.metrics import accuracy_score, balanced_accuracy_score, confusion_matrix, f1_score, recall_score, roc_auc_score
from sklearn.model_selection import GridSearchCV, StratifiedGroupKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC

from medlucid import accuracy_interval

SEED = 42
ML = Path(__file__).resolve().parent
DATA = ML / "data"
OUT = ML / "artifacts"
CLASSES = ["normal", "alpha_possible", "hbe_trait", "other_thal"]
CLASS_LABELS = {
    "normal": "Normal / not clinically significant",
    "alpha_possible": "Normal Hb typing ± possible α-thalassemia",
    "hbe_trait": "Hb E trait ± α-thalassemia",
    "other_thal": "Other thalassemic pattern",
}
VARIANTS = {
    "screen_full": ["rbc", "hemoglobin", "mcv", "mch", "rdw"],
    "screen_basic": ["hemoglobin", "mcv", "mch", "rdw"],
}
RENAME = {"RBC": "rbc", "HGB": "hemoglobin", "MCV": "mcv", "MCH": "mch", "RDW": "rdw"}
WARNING = (
    "Research prototype trained on one Thai hospital dataset. It estimates which Hb-typing "
    "pattern a CBC resembles; it does not replace Hb typing / HPLC or DNA testing."
)


def load(name):
    frame = pd.read_csv(DATA / "thai_cbc" / name)
    frame.columns = frame.columns.str.strip()
    frame = frame.rename(columns=RENAME)
    frame["label"] = frame["Label"].map(dict(enumerate(CLASSES)))
    return frame


def rule_positive(frame):
    """Classic microcytosis screening rule (MCV < 80 fL or MCH < 27 pg)."""
    return ((frame["mcv"] < 80) | (frame["mch"] < 27)).to_numpy()


def metrics(truth, pred, proba=None, classes=None):
    truth, pred = np.asarray(truth), np.asarray(pred)
    correct = int((truth == pred).sum())
    present = [c for c in CLASSES if c in set(truth)]
    result = {
        "n": len(truth),
        "accuracy": float(accuracy_score(truth, pred)),
        "accuracy_95pct_ci": accuracy_interval(correct, len(truth)),
        "balanced_accuracy": float(balanced_accuracy_score(truth, pred)),
        "macro_f1": float(f1_score(truth, pred, labels=present, average="macro", zero_division=0)),
        "per_class_recall": dict(zip(present, map(float, recall_score(truth, pred, labels=present, average=None, zero_division=0)))),
        "confusion_matrix": {"labels": CLASSES, "matrix": confusion_matrix(truth, pred, labels=CLASSES).tolist()},
    }
    result["binary_abnormal"] = binary(truth != "normal", pred != "normal")
    if proba is not None:
        score = 1 - proba[:, list(classes).index("normal")]
        result["binary_abnormal"]["auc"] = float(roc_auc_score(truth != "normal", score))
    return result


def binary(truth, pred):
    truth, pred = np.asarray(truth, bool), np.asarray(pred, bool)
    tp, tn = int((truth & pred).sum()), int((~truth & ~pred).sum())
    pos, neg = int(truth.sum()), int((~truth).sum())
    return {
        "accuracy": float((truth == pred).mean()),
        "sensitivity": tp / pos if pos else None,
        "sensitivity_95pct_ci": accuracy_interval(tp, pos) if pos else None,
        "specificity": tn / neg if neg else None,
        "specificity_95pct_ci": accuracy_interval(tn, neg) if neg else None,
    }


def grid():
    return [
        {"classifier": [RandomForestClassifier(n_estimators=300, class_weight="balanced", random_state=SEED, n_jobs=1)],
         "classifier__min_samples_leaf": [1, 5], "classifier__max_depth": [None, 10]},
        {"classifier": [HistGradientBoostingClassifier(max_iter=200, class_weight="balanced", random_state=SEED)],
         "classifier__max_leaf_nodes": [7, 15], "classifier__learning_rate": [0.05, 0.1]},
        {"classifier": [SVC(class_weight="balanced", probability=True, random_state=SEED)],
         "classifier__C": [1, 10]},
    ]


def main():
    dev, ext = load("thai_cbc_5778.csv"), load("thai_cbc_external_625.csv")
    bangladesh = pd.read_csv(DATA / "fairness_source_bangladesh.csv").rename(columns={
        "Pre-Transfusion_Hb (g/dL)": "hemoglobin", "MCV (fL)": "mcv", "MCH (pg)": "mch",
        "RDW (%)": "rdw", "Thalassemia_Type": "beta_type"})
    groups = pd.util.hash_pandas_object(dev[VARIANTS["screen_full"]], index=False).to_numpy()
    y = dev["label"]
    outer = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=SEED)
    train_idx, test_idx = next(outer.split(dev, y, groups))
    inner = list(StratifiedGroupKFold(n_splits=4, shuffle=True, random_state=SEED + 1).split(
        dev.iloc[train_idx], y.iloc[train_idx], groups[train_idx]))
    test = dev.iloc[test_idx]
    report = {
        "warning": WARNING,
        "clinical_validation": False,
        "dataset": "CBC indices data set, Mendeley Data doi:10.17632/p85w7tbjbh.1 (Thailand)",
        "classes": CLASSES, "class_labels": CLASS_LABELS,
        "sha256": {n: hashlib.sha256((DATA / "thai_cbc" / n).read_bytes()).hexdigest()
                   for n in ("thai_cbc_5778.csv", "thai_cbc_external_625.csv")},
        "versions": {"python": platform.python_version(), "sklearn": sklearn.__version__},
        "split": {"method": "first fold of 5-fold StratifiedGroupKFold (groups = identical CBC profiles)",
                  "train_n": len(train_idx), "test_n": len(test_idx), "external_n": len(ext),
                  "train_class_counts": y.iloc[train_idx].value_counts().to_dict()},
        "rule_baseline_mcv80_or_mch27": {
            "source": "MCV/MCH microcytosis screening rule, e.g. Tran et al. 2023 (PMC10171208)",
            "internal_test": binary(test["label"] != "normal", rule_positive(test)),
            "external": binary(ext["label"] != "normal", rule_positive(ext)),
            "bangladesh_sensitivity": float(rule_positive(bangladesh).mean()),
        },
        "majority_baseline_internal_accuracy": float((test["label"] == y.iloc[train_idx].mode()[0]).mean()),
        "limitations": [
            "Class 1 labels coincide with MCV<80 or MCH<27, so normal-vs-abnormal largely re-learns that rule.",
            "Separating HbE trait, possible alpha-thalassemia and other patterns from a CBC alone is uncertain; "
            "Hb typing (HPLC/CE) and DNA analysis remain necessary.",
            "Both cohorts come from Thailand; HbE prevalence there differs from other populations.",
            "Bangladesh patients are known beta-thalassemia cases on transfusion (no controls), "
            "so only sensitivity can be checked and the Hb is pre-transfusion.",
        ],
        "models": {},
    }
    for variant, features in VARIANTS.items():
        pipe = Pipeline([("scale", StandardScaler()), ("classifier", DummyClassifier())])
        search = GridSearchCV(pipe, grid(), cv=inner, scoring="balanced_accuracy", n_jobs=2)
        search.fit(dev.iloc[train_idx][features], y.iloc[train_idx])
        model = search.best_estimator_
        result = {
            "features": features,
            "selected_estimator": type(model["classifier"]).__name__,
            "selection_cv_balanced_accuracy": float(search.best_score_),
            "internal_test": metrics(test["label"], model.predict(test[features]),
                                     model.predict_proba(test[features]), model.classes_),
            # External cohort is only touched after model selection is finished.
            "external": metrics(ext["label"], model.predict(ext[features]),
                                model.predict_proba(ext[features]), model.classes_),
        }
        if set(features) <= set(bangladesh.columns):
            ok = bangladesh[features].notna().all(axis=1)
            pred = model.predict(bangladesh.loc[ok, features])
            result["bangladesh_beta_thal"] = {
                "n": int(ok.sum()),
                "flagged_abnormal": float((pred != "normal").mean()),
                "flagged_abnormal_by_type": pd.Series(pred != "normal").groupby(
                    bangladesh.loc[ok, "beta_type"].to_numpy()).mean().round(3).to_dict(),
                "predicted_class_share": pd.Series(pred).value_counts(normalize=True).round(3).to_dict(),
            }
        report["models"][variant] = result
        if variant == "screen_basic":  # RBC count adds nothing (see screen_full), so the app uses this one
            joblib.dump({"pipeline": model, "features": features, "variant": variant, "classes": CLASSES,
                         "class_labels": CLASS_LABELS, "warning": WARNING, "clinical_use_allowed": False,
                         "sklearn_version": sklearn.__version__}, OUT / "models" / "screening.joblib")
        i, e = result["internal_test"], result["external"]
        print(f"{variant} [{result['selected_estimator']}]: internal acc {i['accuracy']:.3f} bal {i['balanced_accuracy']:.3f} "
              f"| external acc {e['accuracy']:.3f} bal {e['balanced_accuracy']:.3f} "
              f"| ext abnormal sens {e['binary_abnormal']['sensitivity']:.3f} spec {e['binary_abnormal']['specificity']:.3f}", flush=True)
    (OUT / "reports" / "screening_metrics.json").write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    print("rule baseline", json.dumps(report["rule_baseline_mcv80_or_mch27"]))


if __name__ == "__main__":
    main()
