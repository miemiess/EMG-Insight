# Docker batch prediction

For online inference (HTTP API, Kubernetes deployment and CI/CD) see [api/README.md](api/README.md); this page covers the four images that process a folder of files.

Each task has its own Compose entry point. Start Docker Desktop and build the images you need from the repository root; before building, prepare the model file and model card as described for each task.

| Task | Input and folder | Configuration and model preparation |
| --- | --- | --- |
| Gesture | Eight-channel UCI TXT or CSV files in `deploy/gesture/input/` | [Gesture deployment](gesture/README.md) · [Compose file](gesture/docker-compose.yml) |
| Finger force | 24-channel putEMG-Force CSV files in `deploy/force/input/` | [Force deployment](force/README.md) · [Compose file](force/docker-compose.yml) |
| Two-day force change | Recordings from two days (24 channels) and a `visits.csv` movement list in `deploy/force_change/input/` | [Model preparation, single-value output and usage](force_change/README.md) · [Compose file](force_change/docker-compose.yml) |
| Self-reported fatigue | Raw four-muscle, one-side Zenodo CSV files in `deploy/fatigue/input/` | [Model and usage](fatigue/README.md) · [Compose file](fatigue/docker-compose.yml) |

## Running from VS Code

Install Microsoft's Container Tools extension. Put the files in the task's `input/` folder, right-click that task's `docker-compose.yml` and choose **Compose Up**. The container exits when it has finished; exit code `0` means the whole batch succeeded. Logs are in the terminal or the **Containers** panel. Each start processes every supported file at the top level of `input/` at that moment and writes the results to the sibling `output/` folder. Git tracks only placeholder files in the input and output folders.

You can also run the matching command from a terminal in the repository root:

```powershell
docker compose -f deploy/gesture/docker-compose.yml up --exit-code-from predict
docker compose -f deploy/force/docker-compose.yml up --exit-code-from predict
```

Both images accept `--input` and `--output-dir`; the input can be one file, several files or a folder. For example, to run a single force file:

```powershell
docker compose -f deploy/force/docker-compose.yml run --rm predict --input "/data/input/recording.csv" --output-dir /data/output
```

The force image still accepts the older `--csv` argument. If you have an older image, rebuild it once before using the current Compose file and summary fields.

## Results

The gesture, continuous-force and fatigue tasks write a per-window prediction CSV, plots and `summary.json`. The summary contains `task`, `model`, `counts` (total, succeeded, failed) and `files` (the result for each input file).

- Fatigue summarises, per file, the number of windows, the count of each predicted class and the time per window.
- For gesture and continuous force, a successful file has `status: "ok"`, the number of windows, duration, processing time and the feature-extraction and inference time per window. When measured values or labels are present, comparison metrics are added.
- A failed file has `status: "error"` and a reason. Processing continues with the other inputs, and the run ends with exit code `1`.
- Gesture also records confidence and the share of each predicted class; force also records rest-EMG drift and the three-level predictions.
