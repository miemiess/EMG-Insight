# Finger-force container

Packages the two trained models of task D, their preprocessing configuration and pinned dependencies as a Docker image: given a raw EMG CSV, it outputs both a continuous prediction of ten finger-force sensors and a whole-hand force level (rest / light / heavy). The image only runs offline batch prediction; it does not retrain.

## 1. Prepare the models and build the image

Build the image from the repository root the first time, and again after updating the packaged models or code.

```powershell
docker build -f deploy/force/Dockerfile -t emginsight-force .
```

Before building, you need `force_model.joblib` (continuous force) and `force_level_model.joblib` (levels) in `results/runs/force/`. Their model cards are `results/force/regression/model_card.json` and `results/force/levels/model_card.json`. The regression folder also needs `monitoring_reference.json`.

- Generate them by running `python -m emginsight.force.regression` and then `python -m emginsight.force.levels`; or
- download the models and their model cards (final report, Appendix A.1) and place them at those paths.

`.dockerignore` lets through only the source code, the dependency list `deploy/requirements.txt` shared by the images, and the model files, so raw data never enters the image. The image is about 0.9 GB; the first build takes about 45 s on our machine.

## 2. Predict

Put the CSV files in `deploy/force/input/` and run **Compose Up** on `deploy/force/docker-compose.yml`. Results are written to `deploy/force/output/`. For command-line use see [Docker batch prediction](../README.md).

Without Docker, run the same entry point in the project's virtual environment:

```powershell
.\.venv\Scripts\python.exe -m emginsight.force.predict --input deploy/force/input --output-dir deploy/force/output
```

### Input format

| Column | Required | Description |
| --- | --- | --- |
| `EMG_1` … `EMG_24` | yes | Raw EMG of the 24 putEMG electrodes, about 5120 Hz |
| Time column (`time`, `Timestamp` or putEMG's unnamed first column) | no | Seconds, strictly increasing; if missing, 5120 Hz is assumed. A sampling rate more than 2% off is rejected |
| `FORCE_1` … `FORCE_10` | no | If present, MAE, RMSE and R² are computed for comparison |
| `FORCE_MVC` | no | Together with `FORCE_*`, level labels are built with the experiment's rules and level accuracy and macro-F1 are computed |
| `TRAJ_*` | no | If present, checks that there is no force command in the first 4 seconds |

- **Rest requirement**: the hand must stay relaxed for the first 4 seconds of the recording; the model uses this stretch for EMG calibration.
- **Length requirement**: the recording must be longer than 4 seconds plus one window.
- **File name**: free.

### Output (per input file)

- `<file name>_predictions.csv`: one row per window. Windows are about 200 ms with a step of about 100 ms; columns are `start_sample`, `time_s` and `FORCE_1_pred` … `FORCE_10_pred`; with measured force in the input, `_true` columns are added.
  The level result is in the same file: `level_pred` (0 rest, 1 light, 2 heavy), `level_name` and `level_prob_rest/light/heavy`; `level_true` is added when labels can be computed.
- `<file name>_curves.png`: the ten predicted curves, with measured force when available.
- `<file name>_levels.png`: the level timeline and the probability of each level.
- `summary.json`: in addition to the [common summary fields](../README.md#results), the drift check and level predictions.

Predictions are **putEMG raw force units relative to rest, not newtons**; they show trends and relative size, and amplitudes are usually underestimated. Levels are defined against each person's own maximum: light is about 25% MVC, heavy about 50% MVC. Level macro-F1 on test users is 0.511, and "light" is often classified as rest. See the [regression report](../../results/force/regression/report.md) and the [level report](../../results/force/levels/report.md) (Chinese) for all metrics.

## 3. Consistency check

Checked on our machine with the full recording of held-out test user 46 (`emg_force-46-repeats_long-2018-04-20-17-36-28-641.csv`):

| How it was run | Result |
| --- | --- |
| Local entry point | Predictions match the experiment's saved per-window results; differences come only from rounding when the CSV was saved |
| Container | Output CSV identical to the local run; against measured force RMSE 80.64, R² −0.048; level predictions, labels and probabilities match the level experiment window for window, macro-F1 0.516 |

This user is the median user with R² 0.131 over both recordings; a single recording can be lower.

- After reading, a 6-minute recording has about 3,500 windows.
- Features plus inference take about 0.5 ms per window, far below the 100 ms step.
- Reading the 400 MB CSV dominates; the whole run including container start-up takes about 12 s.

When the models are loaded, the SHA-256 and scikit-learn version in `model_card.json` are checked, and a mismatch stops the run.

## 4. What to monitor in deployment

- **Latency**: `ms_per_window` in `summary.json`. For live use it should be far below the window step (about 100 ms).
- **Input drift**: the program compares the log RMS of each channel in this recording's rest stretch with the 50 training records. When 6 channels deviate by more than 3 standard deviations, it raises a drift alert; this usually means electrode position, contact or device gain differ from the training data, and predictions become less reliable.
- **Force zero drift**: in the experiments, the force zero of a recording drifts during use. For long sessions, repeat the rest calibration regularly.
- **Scope**: the models were trained only on putEMG's 24-electrode layout, the `repeats_long` task and 44 healthy adults. A different device, electrode position or population needs new recordings and validation. For research only, not for clinical use.
