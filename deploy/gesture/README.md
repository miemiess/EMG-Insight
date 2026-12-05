# Gesture-recognition container

Packages the trained gesture model of task C, its windowing and feature configuration and pinned dependencies as a Docker image: given raw 8-channel EMG files, it outputs one of six gestures or "unknown" per window, together with the class probabilities. The image only runs offline batch recognition; it does not retrain.

## 1. Prepare the model and build the image

Build the image from the repository root the first time, and again after updating the packaged model or code.

```powershell
docker build -f deploy/gesture/Dockerfile -t emginsight-gesture .
```

Before building, you need `results/runs/gesture/gesture_model.joblib` and `results/gesture/classification/model_card.json`:

- with the UCI data in place, run `python -m emginsight.gesture.experiment` to generate them (about 12 s on our machine); or
- download the model and its model card (final report, Appendix A.1) and place them at those paths.

`.dockerignore` lets through only the source code, the dependency list `deploy/requirements.txt` shared by the images, and the model files, so raw data never enters the image. The image is about 0.8 GB.

## 2. Predict

Put the TXT or CSV files to recognise in `deploy/gesture/input/` and run **Compose Up** on `deploy/gesture/docker-compose.yml`. Results are written to `deploy/gesture/output/`. For command-line use see [Docker batch prediction](../README.md).

Without Docker, run the same entry point in the project's virtual environment:

```powershell
.\.venv\Scripts\python.exe -m emginsight.gesture.predict --input deploy/gesture/input --output-dir deploy/gesture/output
```

### Input format

Raw UCI txt (tab or space separated) or CSV (comma separated).

| Column | Required | Description |
| --- | --- | --- |
| `channel1` … `channel8` | yes | Raw EMG of the 8 MYO armband channels |
| `time` | no | Milliseconds, must not go backwards. If missing, a 1 ms interval is assumed; files whose median sample interval is outside 0.8–1.25 ms are rejected |
| `class` | no | UCI label 0–7. If present, accuracy and macro-F1 are computed on windows whose label is uniform and in 1–6, as in experiment C |

A recording needs at least one complete 200-sample window. File names are free.

### Output (per input file)

- `<file name>_predictions.csv`: one row per window. Windows are 200 samples with a step of 100 (about 200/100 ms). Columns are `start_sample`, `time_ms` (window centre), `prediction` (0 unknown or 1–6), `prediction_name`, `raw_prediction` (the six-class result without rejection) and `prob_1` … `prob_6`; with labels, `label` is added, with mixed-label windows recorded as −1.
- `<file name>_gestures.png`: the top panel shows the predicted gesture over time, with single-label windows as a wide grey band when labels exist; the bottom panel shows the six class probabilities.
- `summary.json`: in addition to the [common summary fields](../README.md#results), the share of each class and of unknown, confidence monitoring and rejection metrics.

Classes: 0 unknown, 1 rest, 2 fist, 3 wrist flexion, 4 wrist extension, 5 radial deviation, 6 ulnar deviation.

**"Unknown"**: the output is 0 when the highest of the six probabilities is below 0.75. The threshold was chosen on the validation users of experiment C and is stored in the model file. Transitions between gestures, untrained gestures and windows the model is unsure about are marked unknown. The cost is that some real gestures are also rejected: about 41% on test users, while accuracy on accepted gestures rises from 77.6% to 93.6%. Use `raw_prediction` when a six-class answer is required. See the [experiment report](../../results/gesture/classification/report.md) (Chinese) for all metrics.

## 3. Consistency check

Checked on our machine with raw files of held-out test users from experiment C:

| Input | Local entry point and experiment | Container |
| --- | --- | --- |
| User 09, two recordings | Labels and six-class predictions of 323 single-label windows match the experiment's `test_predictions.csv` exactly; accuracy 99.36% and 98.80%; unknown is 14.1% and 18.7% of all windows | Output CSV identical to the local run |
| User 15, first recording | Six-class accuracy 64.77% (the lowest user in experiment C, 62.82% over both recordings); unknown 52.7%, accuracy on accepted windows 97.3% | Output CSV identical to the local run |
| User 09, first recording as a CSV with only the 8 channels (no time, no labels) | Predictions identical to the original file | Same |

- A recording of about 1 minute has about 600 windows.
- Features plus inference take about 0.05–0.1 ms per window; the whole run including container start-up takes a few seconds.
- When the model is loaded, the SHA-256 and scikit-learn version in `model_card.json` are checked, and a mismatch stops the run.

## 4. What to monitor in deployment

- **Latency**: `ms_per_window` in `summary.json`. For live use it should be far below the 100 ms step.
- **Confidence and unknown share**: `monitoring` gives the mean highest class probability and the share of low-confidence windows; `predicted_share.unknown` gives the unknown share. A clearly higher unknown share (for example above half) usually means that electrode placement, user or movements differ from the training data.
- **Class distribution**: `predicted_share` gives the share of each predicted class. If it leans toward one class for a long time, check signal quality.
- **Scope**: the model was trained only on the 22 UCI training users, the 8 electrodes of the MYO armband and these six gestures. Accuracy on the 7 held-out users is 77.61%, ranging from 62.82% to 99.07% per user. A different device, wearing position or gesture set needs new recordings and validation. For research only, not for clinical use.
