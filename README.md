# EMG-Insight

**61.501 Production Machine Learning · Group 12**

Ma Mingyang, Han Yuchen, Zhou Ying, Wei Xin, Gao Ruiyan and Li Ji

Can surface electromyography (sEMG) tell us which gesture a new user is making, how much force they exert, or how tired they feel? We tested classical machine learning on three public datasets and built a two-channel forearm recorder. The project explores assistive interaction, prosthetics and rehabilitation in an offline research setting; it is not for clinical use.

We completed data preparation, shared features and models, the three public-data experiments, a gesture channel-count study and prototype testing. Read the [final report](docs/Final-Report.pdf) or its [Markdown source](docs/Final-Report.md). Internal working documents (development log, hardware planning notes, the generated experiment reports under `results/` and presentation notes) are in Chinese; every number needed is in the final report.

## Results

For the public datasets, we split participants before windowing, selected models on validation participants and then evaluated on held-out participants. The hardware experiment held out recording rounds from one participant.

| Task | Data and evaluation | Selected method | Result | Baseline or comparison |
| --- | --- | --- | --- | --- |
| [Six gestures](results/gesture/classification/report.md) | UCI, 8 channels, 7 test participants | RMS, MAV and waveform length with a random forest | Macro-F1 0.773, accuracy 77.6% | Majority-class macro-F1 0.049 |
| [Continuous finger force](results/force/regression/report.md) | putEMG-Force, 24 channels, 9 test participants | Rest calibration, random forest and five-window smoothing | Mean RMSE 73.2, R² 0.24 | Training-mean RMSE 83.5 |
| [Three force levels](results/force/levels/report.md) | Same force dataset and split | Class-balanced random forest | Macro-F1 0.511 | Majority class 0.230, binned regression 0.376 |
| [Force change across two days](results/force/change/report.md) | Repeat visits in the same force dataset | Ten force predictions and ridge regression | Change MAE 27.8, correct direction in 14/18 cases | Predicting zero change gave MAE 38.0 |
| [Three self-rated fatigue levels](results/fatigue/full_dataset/report.md) | Zenodo, four muscles on one side, 13 participants, four folds | Smoothed and personal-baseline features, logistic regression and monotonic output | Macro-F1 0.496, up from 0.388 | Elapsed time alone 0.526, majority class 0.215 |
| [Two-channel prototype](results/hardware/report.md) | ESP32-S3 and ADS1292R, two forearm channels, one team member, leave-one-round-out | RMS, MAV and waveform length with LDA | Four-class accuracy 85.8% | On UCI, the corresponding electrode positions gave 78.4% without personal calibration and 89.8% after 12 s. In the mixed device cohort, calibration raised accuracy from 52.3% to 90.5%. |

The [learning curves](results/learning_curve/report.md) show how performance changes with the number of training participants. A short rest recording improves force estimates on a new participant. For gestures, rejecting uncertain windows raises accuracy to 93.6% on the accepted windows, with 59.0% coverage of known gestures. For fatigue, the improved EMG model still trails elapsed time on this protocol.

The prototype uses one electrode board over the forearm flexors and one over the extensors. Noise at the dry palmar contact limited the recording. Its six-participant workflow check combines S01's recorded signal with five explicitly simulated users (SIM01–SIM05) derived from that recording. Only S01 contributes measured prototype evidence.

### How many gesture channels are needed?

Keeping the six classes, participant split and 100-tree forest fixed, we selected nested sets of 1, 2, 4 and 8 channels on validation participants. Channels 2, 4, 5 and 8 achieved test macro-F1 0.713, compared with 0.770 for all eight in this experiment. This exploratory comparison reuses the existing test participants. See the [configuration, participant results and limitations](results/gesture/channel_ablation/report.md).

```bash
python -m emginsight.gesture.channel_ablation
```

## Try the project

| Goal | Entry point |
| --- | --- |
| Explore the results | Open the [web lab](https://miemiess.github.io/EMG-Insight/) or export the snapshots and open `demo/web/index.html` locally. Each lab includes replay, training and development views. See the [web instructions](demo/web/README.md). |
| Run the API | Install with `pip install -e ".[api]"`, run `uvicorn emginsight.serving.app:app` and open `/docs`. Alternatively, run `docker build -f deploy/api/Dockerfile -t emginsight-api .` and `docker run -p 8000:8000 emginsight-api`. The [API guide](deploy/api/README.md) covers gesture and fatigue inference, health checks and monitoring. |
| Predict from a file | Put the file in the relevant `input/` directory and run the corresponding Compose configuration. Separate images support gesture, force, two-day force change and fatigue. See [batch deployment](deploy/README.md). |
| Reproduce experiments | Run the modules listed below. The prototype analysis also requires the recordings described in Appendix A of the final report. |
| Run tests | Run `python -m pytest`. The [GitHub Actions workflow](.github/workflows/ci-cd.yml) tests the code, builds and smoke-tests the API image, and verifies deployment to Kubernetes. |
| Use the hardware | Build the ESP32-S3 and ADS1292R [firmware](hardware/README.md) with ESP-IDF v6.1 and `idf.py build` in `hardware/`. Install `pip install -e ".[hardware]"` and follow the [viewer guide](hardware/tools/viewer/README.md), [implementation plan](hardware/docs/实施计划-双通道手势识别.md) and [electrode placement guide](hardware/docs/贴放指引-前臂双通道手势.md) (both in Chinese). |

```bash
python -m emginsight.gesture.experiment
python -m emginsight.gesture.channel_ablation
python -m emginsight.force.regression
python -m emginsight.force.levels
python -m emginsight.force.change_experiment
python -m emginsight.fatigue.full_dataset
python -m emginsight.learning_curve
python hardware/tools/analysis/device_experiments.py
```

Extract the public recordings under `data/raw/` as described in [dataset preparation](docs/datasets.md). Experiments write large local models to `results/runs/`. The deployed gesture and fatigue models are included in `deploy/api/models/`.

## Project layout

| Directory | Contents |
| --- | --- |
| `src/emginsight/common/`, `features/`, `models/` | Participant splitting, band-pass filtering, integrity checks, batch prediction and plotting. Shared features include RMS, MAV and waveform length. Shared models include kNN, logistic regression, ridge regression, baselines and scaling. |
| `src/emginsight/gesture/`, `force/`, `fatigue/` | Dataset-specific loading, windowing, experiments and inference. Force includes three-level classification and cross-day change. Fatigue includes single-channel and full-trial experiments. |
| `src/emginsight/learning_curve.py`, `serving/` | Training-cohort-size experiments and the FastAPI inference service, respectively. |
| `tests/`, `results/` | Tests organised by package, experiment reports and tables, including prototype results. |
| `demo/web/` | The lab and presentation. Export utilities create snapshots and package the static site into `build/pages/`. |
| `deploy/`, `.github/` | Four batch inference images, the API image, Kubernetes manifests and GitHub Actions workflows. |
| `docs/`, `data/` | Report, guides, development log, course brief, proposal and dataset instructions. Raw recordings are stored locally. |
| `hardware/` | ESP-IDF firmware, the PySide6 acquisition viewer, electrode placement studies, recorded-device analysis and simulation tools. Vendor material stays local. |

Shared modules are dataset-independent. Each task owns its readers, labels and experiment pipeline. See the [source overview](src/emginsight/README.md).

## Datasets and evaluation

| Task | Dataset | Interpretation |
| --- | --- | --- |
| Gestures | [UCI EMG Data for Gestures](https://archive.ics.uci.edu/dataset/481/emg+data), 8 channels | Label 0 is unlabelled and 1 is rest. The seventh gesture is available for only some participants. |
| Force | [putEMG-Force](https://biolab.put.poznan.pl/putemg-dataset/), 24 channels | Targets are the measured `FORCE_*` readings. The `TRAJ_*` columns are instructions. Force is expressed in the device's native units. |
| Fatigue | [Zenodo self-rated fatigue dataset](https://zenodo.org/records/14182446), 8 muscles | Align EMG and ratings by time because their sampling rates differ. Ratings are 0, 1 and 2. |

We record library versions, parameters and seeds. We fit scaling on training data, tune on validation data and compare the selected configuration with simple baselines on held-out data. Record each experiment using the [experiment template](docs/experiment_template.md).

## Installation

Use Python 3.11 or later.

```bash
git clone https://github.com/miemiess/EMG-Insight.git
cd EMG-Insight
python -m venv .venv
```

Activate the environment with `.venv\Scripts\Activate.ps1` on Windows PowerShell or `source .venv/bin/activate` on macOS/Linux. Then run:

```bash
python -m pip install -r requirements.txt
python -m pytest
```

For the hardware viewer, install `python -m pip install -e ".[hardware]"` to add PySide6, pyqtgraph and pyserial. The PySide6-dependent test is skipped when that optional package is unavailable. On Windows you can invoke `.venv\Scripts\python.exe` directly. See the [contributing guide](CONTRIBUTING.md), [development log](docs/开发日志.md) (Chinese) and [project proposal](docs/Group_12_EMGInsight_Visual_Proposal_Revised.pdf).
