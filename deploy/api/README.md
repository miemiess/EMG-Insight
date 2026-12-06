# Online inference API (FastAPI)

Wraps the trained gesture-recognition and self-reported-fatigue models as an HTTP service. The code is in [`src/emginsight/serving/app.py`](../../src/emginsight/serving/app.py), the image is built from this folder's [Dockerfile](Dockerfile), the Kubernetes manifests are in [`deploy/k8s/`](../k8s/), and continuous integration and deployment are in [`.github/workflows/ci-cd.yml`](../../.github/workflows/ci-cd.yml).

## Endpoints

| Method and path | Purpose |
| --- | --- |
| `GET /demo` | Demo page: upload a recording (or use the example), see the request, one answer per window, `/metrics` and the model card |
| `GET /docs` | Swagger page for interactive use, including file upload |
| `GET /health` | Whether both models are loaded; used by the container health check and Kubernetes probes |
| `GET /models` | Model-card summary: SHA-256, classes, features, rejection threshold, number of training people and test metrics |
| `GET /metrics` | Since start-up: requests, failures, windows, time per window, share of each class, share of "unknown" and low-confidence windows |
| `POST /gesture/predict` | JSON: `signal` is N × 8 raw UCI EMG (about 1 kHz), with optional `time_ms` and `labels`; returns the gesture per window, the six class probabilities and a summary |
| `POST /gesture/predict-file` | Upload a UCI `.txt` / `.csv` recording; read with the same rules as the batch image |
| `POST /fatigue/predict-file` | Upload a raw Zenodo four-muscle, one-side trial CSV; returns the self-reported fatigue level and probabilities per window |

Invalid input returns 422 (shape, length, non-finite values) or 400 (shorter than one window, missing channels and similar). Uploads are limited to 60 MB by default (environment variable `EMG_MAX_UPLOAD_MB`). The fatigue model did not beat the "elapsed time only" baseline in four-fold cross-validation (0.496 against 0.526); the `note` field of the response says so.

## Model files

The two model files in [`models/`](models/) are copied from `results/runs/` and are the only model files tracked by Git (gesture 2.4 MB, fatigue 4 KB), so that CI can build the image. At start-up the service checks the SHA-256 and the scikit-learn version, and the test `tests/serving/test_api.py` checks that the model cards here match the official ones in `results/`. After retraining, run:

```powershell
Copy-Item results/runs/gesture/gesture_model.joblib, results/runs/fatigue/full_dataset/fatigue_model.joblib deploy/api/models/
Copy-Item results/gesture/classification/model_card.json deploy/api/models/gesture_model_card.json
Copy-Item results/fatigue/full_dataset/model_card.json deploy/api/models/fatigue_model_card.json
```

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

The demo page [`demo/web/model.html`](../../demo/web/model.html) is packaged into the image and served at `/demo`. The same page is published on the project web site as `model.html`: there it connects to a running service on request (the API allows cross-origin calls from the project site and from local files, `EMG_CORS_ORIGINS`), and without one it runs the exported forest of the same model file in the browser and labels the result as such.

[`examples/uci_p09_rest_fist.txt`](examples/uci_p09_rest_fist.txt) is an excerpt of test user 09 from the public UCI dataset (about 5 s, rest → fist, labelled). This user never took part in training or selection. The smoke test sends it to the gesture endpoint and requires at least 0.9 accuracy on the labelled windows (currently 31/31). The fatigue endpoint is checked with a synthetic four-muscle CSV, which only tests the pipeline.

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
