# Online inference API (FastAPI)

Wraps the six trained models as one HTTP service: gesture recognition (UCI), ten-finger force and three force levels (putEMG-Force), the two-visit force change, and self-reported fatigue from four muscles or from the biceps alone (Zenodo). The code is in [`src/emginsight/serving/app.py`](../../src/emginsight/serving/app.py), the image is built from this folder's [Dockerfile](Dockerfile), the Kubernetes manifests are in [`deploy/k8s/`](../k8s/), and continuous integration and deployment are in [`.github/workflows/ci-cd.yml`](../../.github/workflows/ci-cd.yml).

## Endpoints

| Method and path | Purpose |
| --- | --- |
| `GET /demo` | Demo page: connection screen, then a model picker, input files with their SHA-256, the request (curl / Python / HTTP), the response as a visual view or a terminal view, `/metrics` and the model card |
| `GET /demo/examples` | Example inputs found on this server, one or more per task (see *Example inputs* below); `GET /demo/examples/{name}` returns one |
| `GET /docs` | Swagger page for interactive use, including file upload |
| `GET /health` | Which of the six models are loaded, and why a missing one is not; used by the container health check and Kubernetes probes |
| `GET /models` | Model-card summary per loaded model: SHA-256, features, training people and held-out test metrics |
| `GET /metrics` | Per task since start-up: requests, failures, windows (holds for the force change), time per window, share of each predicted class |
| `GET /logs?after=N` | The service's recent request log lines (the same lines it prints to its console) |
| `POST /gesture/predict` | JSON: `signal` is N × 8 raw UCI EMG (about 1 kHz), with optional `time_ms` and `labels`; returns the gesture per window, the six class probabilities and a summary |
| `POST /gesture/predict-file` | Upload a UCI `.txt` / `.csv` recording; read with the same rules as the batch image |
| `POST /force/predict-file` | Upload a putEMG-Force CSV (5120 Hz, `EMG_1` … `EMG_24`, the first 4 s at rest); returns ten finger forces every 100 ms and, when the force-level model is loaded, rest / light / heavy per window. With `FORCE_*` columns the response also scores itself (RMSE, MAE, R²); the 4 s rest is compared with the training records as a drift check |
| `POST /force-change/predict-file` | Upload `visits` (a `visits.csv` listing two dates of one person and one protocol, with the hold times) and the `recordings` it names; returns each hold's ten finger medians, the stage-2 estimate per hold, the two daily medians and their signed difference |
| `POST /fatigue/predict-file` | Upload a raw Zenodo four-muscle, one-side trial CSV; returns the self-reported fatigue level and probabilities per window |
| `POST /fatigue-single/predict-file` | Upload a Zenodo CSV containing `R BICEPS BRACHII: EMG 1 [V]` and its time column; returns the fatigue level per window from the biceps alone |
| `GET /device/ports`, `POST /device/connect?port=COM4`, `POST /device/disconnect` | Live device: open the project's ADS1292 board on this computer's USB serial port (2000 SPS, PGA 6, electrodes) |
| `POST /device/calibrate?rounds=2`, `POST /device/calibrate/cancel` | Guided calibration of the wearer: rest, fist, wrist flexion, wrist extension, 3 s each per round; an LDA is fitted when it ends and saved |
| `POST /device/model/load`, `POST /device/model/forget` | Predict with the saved model of the last calibration without calibrating (loaded automatically on connect when rate, gain and input match); delete it |
| `POST /device/params?rate=4&range=4&input=0`, `POST /device/stream?on=true` | The desktop viewer's controls: sampling rate, range and input (index tables in `hardware/docs/通信协议.md`, address 0x12), start / stop the stream; locked during calibration |
| `GET /device/live?after=N&detail=true` | Waveform since sample N as min/max per 8 samples (filtered and raw), device settings, received rate, lead-off per electrode, link counters of host and board, calibration phase, the session's model and one gesture every 50 ms; `detail` adds the per-second RMS trend and the spectrum, MNF and MDF of the last second |

Invalid input returns 422 (shape, length, non-finite values) or 400 (shorter than one window, missing channels and similar); a model that is not loaded returns 503 with the reason. Uploads are limited to 60 MB by default (environment variable `EMG_MAX_UPLOAD_MB`). The four-muscle fatigue model did not beat the "elapsed time only" baseline in four-fold cross-validation (0.496 against 0.526); the `note` field of the response says so.

Every response carries `X-Request-ID` and `Server-Timing` (total and model time); uploads also get `X-Upload-SHA256` and `X-Upload-Bytes`, the hash and size of the bytes the server actually received. The demo page hashes the file in the browser and compares the two, and its terminal view prints the raw request, headers, JSON and the matching `/logs` lines, so a reader can see that each result comes from the running service and not from the page.

## Live device

The gesture model in this service was trained on the 8-channel UCI armband and cannot read the project's two-channel board, so live recognition follows report section 7: the wearer calibrates once (1–3 rounds of rest, fist, wrist flexion and wrist extension, 3 s each), and a StandardScaler + LDA on log RMS / MAV / WL per channel is fitted in the service and answers every 50 ms. With two or more rounds the service reports a leave-one-round-out accuracy. The calibration is timed by received samples, so the labels match the signal exactly. The fitted model is saved to `data/processed/device/gesture_live.joblib` (ignored by git; the calibration signal itself is not written), and the next connection with the same rate, gain and input loads it and predicts straight away. That model was checked only on the wearing it came from; after taking the electrodes off, recalibrate. A model of other people without any calibration is not offered: trained on 35 UCI people at the same two positions and run on the S01 board recording, it was right 28 % of the time (chance 25 %), 50 % after centring on 3 s of the wearer's rest, against 91 % after one round of the wearer's own calibration. The code is [`hardware/tools/viewer/live.py`](../../hardware/tools/viewer/live.py); it needs a clone of the repository and pyserial:

```powershell
pip install -e ".[api,hardware]"
uvicorn emginsight.serving.app:app --port 8000      # then /demo → Gesture recognition → Live device
```

Close the desktop viewer first: only one program can open the board's serial port. The Docker image has no access to USB devices and does not include `hardware/`, so `/device/*` returns 503 there.

## Model files

| Task | File | Where it comes from |
| --- | --- | --- |
| gesture | `deploy/api/models/gesture_model.joblib` (2.4 MB) + card | tracked by Git |
| fatigue (four muscles) | `deploy/api/models/fatigue_model.joblib` (4 KB) + card | tracked by Git |
| force | `results/runs/force/force_model.joblib` (66 MB) | Google Drive (final report, Appendix A.1) or `python -m emginsight.force.regression`; card in `results/force/regression/` |
| force levels | `results/runs/force/force_level_model.joblib` (25 MB) | Google Drive or retrain; card in `results/force/levels/` |
| force change | `results/runs/force/force_change_model.joblib` | Google Drive or retrain; card in `results/force/change/`; needs the force model as stage 1 |
| fatigue (biceps) | `results/runs/fatigue/single_channel_biceps/model.npz` | Google Drive or retrain; no card, the SHA-256 is checked against the value in Appendix A.1 |

Each path can be overridden with an environment variable (`EMG_GESTURE_MODEL`, `EMG_FORCE_MODEL`, `EMG_FORCE_LEVELS_MODEL`, `EMG_FORCE_CHANGE_MODEL`, `EMG_FATIGUE_MODEL`, `EMG_FATIGUE_SINGLE_MODEL`, and the matching `*_CARD`). At start-up the service checks every file's SHA-256 and the scikit-learn version and refuses a file that does not match; a missing file only disables its endpoints. Only the gesture and four-muscle fatigue files are tracked, so the CI image and the published container serve those two; the test `tests/serving/test_api.py` checks that their cards match the official ones in `results/`. After retraining, run:

```powershell
Copy-Item results/runs/gesture/gesture_model.joblib, results/runs/fatigue/full_dataset/fatigue_model.joblib deploy/api/models/
Copy-Item results/gesture/classification/model_card.json deploy/api/models/gesture_model_card.json
Copy-Item results/fatigue/full_dataset/model_card.json deploy/api/models/fatigue_model_card.json
```

## Example inputs

[`examples/uci_p09_rest_fist.txt`](examples/uci_p09_rest_fist.txt) is an excerpt of test user 09 from the public UCI dataset (about 5 s, rest → fist, labelled). This user never took part in training or selection. The smoke test sends it to the gesture endpoint and requires at least 0.9 accuracy on the labelled windows (currently 31/31). The fatigue endpoint is checked with a synthetic four-muscle CSV, which only tests the pipeline.

The other tasks need recordings that are too large for Git. With the public datasets unpacked under `data/raw/`, run

```powershell
python deploy/api/examples/make_local_examples.py
```

It copies rows (never values) from held-out test participants into `deploy/api/examples/local/` (ignored by Git, about 130 MB): putEMG participant 46 (first 32 s), participant 04's two visits cut to the rest and hold phases (the force change it gives, −22.27, equals the published value), and Zenodo participant 10, trial 2 (ratings go from not tired to tired), trial 1 (an example where the model is wrong) and trial 5 (biceps only). The service lists them at `/demo/examples` and the demo page offers them as "Use example".

## Running locally

```powershell
pip install -e ".[api]"
uvicorn emginsight.serving.app:app --port 8000     # open http://localhost:8000/demo or /docs
```

Or with Docker (from the repository root):

```powershell
docker build -f deploy/api/Dockerfile -t emginsight-api .
docker run --rm -p 8000:8000 emginsight-api
python deploy/api/smoke_test.py http://localhost:8000
```

The demo page [`demo/web/model.html`](../../demo/web/model.html) is packaged into the image and served at `/demo`. It opens on a connection screen and keeps polling `GET /health`; once the service answers, the screen shrinks to a status bar and the model picker appears. The same page is published on the project web site as `model.html`: there it connects to a service on this computer on request (the API allows cross-origin calls from the project site and from local files, `EMG_CORS_ORIGINS`), and without one it can run the exported forest of the gesture model in the browser and labels the result as such.

Page options: `?api=http://host:port` (server to connect to), `?model=force` (preselect a model), `?run=example` (send the first example after connecting), `?view=terminal` (open the terminal view).

## Kubernetes

```powershell
kubectl apply -k deploy/k8s                       # Deployment (2 replicas, /health probes), Service, HPA
kubectl set image deployment/emginsight-api api=ghcr.io/<owner>/emginsight-api:<tag>
kubectl port-forward service/emginsight-api 8080:80
```

Each container runs one uvicorn process, so `/metrics` counts per process; scaling is done by the replica count and the HPA (CPU 70%).

## CI/CD

GitHub Actions runs on every push and pull request:

1. **test**: install the pinned dependencies in `deploy/requirements.txt` and `deploy/api/requirements.txt` and run all tests.
2. **package**: build the API image, start a container and run the smoke test; on pushes to `main`, publish the image to GitHub Container Registry as `latest` and with the commit hash.
3. **deploy**: apply `deploy/k8s/` to a temporary kind cluster, wait for the rollout and run the same smoke test through the Service. If the repository has a `KUBE_CONFIG` secret (a base64-encoded kubeconfig, for example for an EKS cluster), the `main` branch also deploys the same manifests and GHCR image to that cluster; if the image is private, the cluster needs pull credentials.
