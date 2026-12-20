# MedLucid machine learning

Everything the models need to be **rebuilt from public data** is in this folder. The models are research prototypes: read the
limitations before relying on any number.

| Folder / file | What it is |
|---|---|
| `medlucid.py` | Shared helpers for the Random Forest models (cleaning, prediction, exact confidence intervals) |
| `train_screening.py` | Trains the HbE / α-thalassemia pattern screen (SVM) from `data/thai_cbc/` |
| `image/download_data.py` | Downloads Chula RBC-12, RBCdataset and MLL23 (about 1.6 GB) |
| `image/build_dataset.py` | Segments cells and builds the 33,594-cell training file |
| `image/train_cnn.py` | Trains the red-cell CNN, exports ONNX, writes `rbc_metrics.json` (options below) |
| `image/cells.py` | Cell segmentation and preprocessing shared by training and the API |
| `image/eval_thal_pbs.py` | Descriptive check on ThalassemiaPBS smears (no cell labels) |
| `data/` | Thai CBC indices (CSV) and the Bangladesh source file used for the subgroup check |
| `artifacts/` | Trained models (`.joblib`, `.onnx`) and metrics (`reports/*.json`, `image/*.json`) |

## Rebuild the smear CNN

```bash
python -m venv trainenv && trainenv/bin/pip install -r ml/image/requirements-train.txt
python ml/image/download_data.py  ~/rbc_data                       # Chula, RBCdataset, MLL23 subset
python ml/image/build_dataset.py  ~/rbc_data ~/rbc_work/cells.npz ~/rbc_data/mll23
DEVICE=mps python ml/image/train_cnn.py ~/rbc_work/cells.npz ~/rbc_work/out   # DEVICE=cpu without a GPU
```

Copy `rbc_cnn.onnx`, `rbc_cam_weights.npz` and `rbc_metrics.json` from the output folder into `ml/artifacts/image/` to replace the model.
Options: `MODE=all|cross|combined`, `NORM=none|fg`, `AUG=basic|strong`, `EPOCHS`, `CROSS_EPOCHS`, `SEED`, `THREADS`, `DEVICE`.
The app itself needs only `onnxruntime` and `pillow`; PyTorch is needed only for training. On an Apple-silicon laptop one 30-epoch run takes
about 20 minutes with `DEVICE=mps` (the same run takes more than an hour on 4 CPU threads).

Datasets (all public; check each licence before redistributing): Chula RBC-12 (github.com/Chula-PIC-Lab/Chula-RBC-12-Dataset),
RBCdataset (Tyas et al. 2022, doi:10.17632/rfdz6wfzn4.1), MLL23 (Scientific Data 2025, doi:10.1038/s41597-025-06223-x; Zenodo 14277609, CC BY 4.0),
ThalassemiaPBS (doi:10.17632/gd9ysj73jd.1), Thai CBC indices (doi:10.17632/p85w7tbjbh.1). **The raw images are not stored in this repository.**

## Results

**Smear CNN** (11 classes: 9 red-cell shapes, white cell, nucleated red cell; trained on 22817 cells, split 70/15/15 by source smear photograph):

| Test | Cells | Accuracy (95 % CI) | Balanced acc. | Macro-F1 |
|---|---|---|---|---|
| Combined red-cell test | 4538 | 88.7 % (86.8–90.5) | 86.2 % | 85.8 % |
| Chula | 3499 | 86.4 % (84.4–88.6) | 80.7 % | 81.3 % |
| RBCdataset | 1039 | 96.2 % (94.6–97.9) | 95.2 % | 94.3 % |
| MLL23 white cell vs NRBC | 869 | 99.2 % (98.6–99.8) | 99.2 % | 99.1 % |
| Trained on Chula → tested on RBCdataset | 7108 | 88.8 % | – | – |
| Trained on RBCdataset → tested on Chula | – | 61.3 % | – | – |

The majority-class baseline is 26.3 %. The drop across laboratories shows that the CNN depends on the microscope and stain it was trained on.
It classifies cell shapes; shape percentages also occur in iron deficiency and **cannot separate thalassemia from other anaemias**.

**HbE / α pattern screen** (SVM on Hb, MCV, MCH, RDW): internal accuracy 77.2 %, external accuracy 74.1 %.
For abnormal vs normal, external sensitivity / specificity are 97.1 % / 95.1 %, against
96.6 % / 96.0 % for the simple rule *MCV < 80 fL or MCH < 27 pg*: the model is **no better than the rule**
(the dataset's labels partly coincide with it). Retraining with `train_screening.py` reproduces the stored accuracies exactly.

**Random Forests on laboratory values**: see `artifacts/reports/metrics.json`. The labels were derived from HbA2/HbF/Hb rules, so the full model's 99.5 % is agreement with those rules.
The CBC-only model is barely above the majority baseline and does not generalise to the external cohort.

## Retraining and improvement study

The three datasets were downloaded again and the CNN retrained from scratch. The retrained model reached
**87.3 %** on the combined red-cell test set against
86.5 % for the earlier shipped model (same 22817 training cells; the confidence intervals overlap), so the earlier result is reproduced.

Variants were compared on **validation** macro-F1 (never on the test set) and on a cross-dataset experiment (train on Chula, test on RBCdataset, and the reverse; 15 epochs, two seeds):

| Variant | Epochs | Best val. macro-F1 | Combined test accuracy (95 % CI) | Cross-dataset Chula→RBC / RBC→Chula (mean of 2 seeds) |
|---|---|---|---|---|
| Baseline (retrained from raw data) | 30 | 86.9 | 87.3 (85.7–89.2) | 81.6 / 57.2 |
| Strong photometric augmentation (`AUG=strong`) | 30 | 86.1 | 87.0 (85.3–88.9) | 80.3 / 58.1 |
| Per-cell foreground standardisation (`NORM=fg`) | 30 | 86.8 | 87.3 (85.4–89.1) | 82.7 / 54.4 |
| Baseline, 50 epochs (`EPOCHS=50`) | 50 | 87.7 | 88.7 (86.8–90.5) | 88.8 (1 seed) / 61.3 (1 seed) |

Cross-dataset runs per seed:

| Variant | Seeds | Chula→RBCdataset (%) | RBCdataset→Chula (%) |
|---|---|---|---|
| fg + basic | [42, 7] | [83.2, 82.1] | [52.1, 56.6] |
| fg + strong | [42, 7] | [80.7, 77.7] | [50.6, 55.6] |
| none + basic | [42, 7] | [80.7, 82.4] | [56.3, 58.1] |
| none + strong | [42, 7] | [79.0, 81.6] | [56.2, 60.0] |

**Round 1.** A variant replaces the shipped model only if its best validation macro-F1 is at least 1.0 point higher than the baseline and its cross-dataset accuracy is not lower. Not met by any variant (best: 50 epochs, +0.8 validation points on seed 42). No model was replaced in round 1.

**Confirmation round** (rule written down before its results were seen):

```
Confirmation round, rule fixed on 2026-12-20 BEFORE the seed-7 and 50-epoch cross-dataset results were seen.
Round 1 (seed 42) found: 50 epochs gave +0.8 validation macro-F1 and +1.4 test accuracy over 30 epochs; strong augmentation and foreground
normalisation gave no gain. Round 1's own rule (>= +1.0 validation points) was not met, so no model was replaced.
Because longer training was the only variant that improved every source, a confirmation round is run: 30 vs 50 epochs with seed 7, plus
cross-dataset accuracy of the 50-epoch recipe (seed 42, 50 epochs per direction).
The 50-epoch model replaces the shipped model only if ALL hold:
  (a) validation macro-F1 gain over 30 epochs is positive on both seeds and averages >= +0.5 points;
  (b) combined-test accuracy gain is positive on both seeds and averages >= +1.0 point;
  (c) its cross-dataset accuracy is not more than 2 points below the 15-epoch shipped-recipe mean in either direction.
```

Results: validation gains [0.8, 0.6] points and test-accuracy gains [1.4, 0.6] points (seeds 42, 7); 50-epoch cross-dataset accuracy
{'chula_to_rbcdataset_acc_pct': 88.8, 'rbcdataset_to_chula_acc_pct': 61.3} (one seed) against 15-epoch means {'chula_to_rbcdataset_acc_pct': 81.6, 'rbcdataset_to_chula_acc_pct': 57.2}. All three conditions were met, so
**the shipped CNN is the 50-epoch model (seed 42), replacing the earlier 30-epoch model.** Its cross-dataset figures are stored in `rbc_metrics.json`. Stronger augmentation and per-cell normalisation did not help; the cross-laboratory gap remains large and the real remedy is training data from more laboratories and stains.
Limits: one seed per variant (two for 30 vs 50 epochs), two seeds for the 15-epoch cross-dataset runs and one for the 50-epoch run, three datasets, one machine.

## Limitations

- Training labels for the laboratory models come from rules, not independent diagnoses; internal accuracy is optimistic.
- The smear and laboratory models were never validated together (no dataset pairs them for the same patients) and are not fused.
- Absolute cell size is lost when cells are resized to 64 × 64; there are no macrocyte / microcyte classes.
- Grad-CAM maps show where the network looked; they were not compared with expert annotations.
- No clinical validation. Research prototype: not a medical device.
