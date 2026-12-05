# Two-day finger-force change

The image `emginsight-force-change` contains the trained ten-sensor force model and the cross-person ridge model. One run compares a person's baseline day with a repeat day, outputs one signed change value and keeps the full inference details.

## 1. Prepare the models

If `results/runs/force/force_model.joblib` and `force_change_model.joblib` are not present yet, download them with their model cards (final report, Appendix A.1), or run in order:

```powershell
.\.venv\Scripts\python.exe -m emginsight.force.regression
.\.venv\Scripts\python.exe -m emginsight.force.change_experiment
```

The first command produces the frozen model and a feature cache for every record. The second fits, validates, tests and reloads the second-stage model and writes the [experiment report and model card](../../results/force/change/report.md) (Chinese). After updating the models or source code, build the image from the repository root:

```powershell
docker compose -f deploy/force_change/docker-compose.yml build
```

## 2. Add the recordings from both days

Each row of `input/visits.csv` marks the steady hold phase of one movement. The fields are `patient,protocol,date,record,start_s,end_s`. Recordings from both days use the same participant ID and movement protocol; `record` is the CSV path relative to the list, and times are seconds from the start of the recording. Each raw CSV needs `EMG_1` to `EMG_24` at about 5120 Hz, with rest during the first 4 seconds. Inference needs only EMG and the marked movement intervals.

The pre-trained model supports `traj4-20` and `traj4-40`, the 20% and 40% MVC hold phases of the independent fourth command group. One comparison uses one protocol. MVC is measured separately on each day. The 40% example of user 04 can be prepared like this:

```powershell
Copy-Item results/force/change/visits.csv deploy/force_change/input/
Copy-Item data/raw/EMG_data_for_putemgforce/emg_force_04/*repeats_long*.csv deploy/force_change/input/
```

## 3. Run and inspect

In VS Code, right-click this folder's `docker-compose.yml` and choose **Compose Up**, or run from the repository root:

```powershell
docker compose -f deploy/force_change/docker-compose.yml run --rm predict
```

Local Python uses the same entry point:

```powershell
.\.venv\Scripts\python.exe -m emginsight.force.change_predict --trials deploy/force_change/input/visits.csv --output-dir deploy/force_change/output
```

| Output file | Purpose |
| --- | --- |
| `patient_result.txt` | One line for display, with sign and unit |
| `trials.csv` | Each movement's record, start and end, the ten intermediate features and the fused prediction |
| `daily.csv` | Repetitions and median prediction per day |
| `force_change.png` | Per-movement estimates on both days, joined at their medians |
| `summary.json` | Participant ID, protocol, dates, change value, unit and checksums of both stages |

## 4. Personal calibration in newtons

The public model outputs putEMG raw units. Once paired force-gauge readings are available, prepare `input/calibration.csv` in the [personal calibration list format](../../src/emginsight/force/README.md#准备两份清单) (Chinese) and run from the repository root:

```powershell
.\.venv\Scripts\python.exe -m emginsight.force.change fit --trials deploy/force_change/input/calibration.csv --calibration deploy/force_change/input/personal.joblib
docker compose -f deploy/force_change/docker-compose.yml run --rm predict --trials /data/input/visits.csv --model /data/input/personal.joblib --card /data/input/personal.card.json --output-dir /data/output/personal
```

A personal model carries the newton unit from the force-gauge calibration, the person and protocol it applies to and its error on a held-out day; inference checks these conditions. The participant ID and protocol of both input CSVs must match. Each comparison uses one model, and the model file determines the output unit.
