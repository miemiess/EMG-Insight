# Four-muscle EMG fatigue classification

Each CSV is one complete trial with the raw voltages of four muscles on one side (biceps brachii and the anterior, middle and posterior deltoid), keeping the Zenodo column names and the time column `X [s]` before each channel. The sampling rate is about 1259 Hz, windows are 4 s with a 2 s step. Keep the start of the recording: features use roughly the first 10 s as the personal baseline and are smoothed over roughly the past 30 s, always using only windows that have already occurred. Inference does not need a rating file.

## Running

Run from the repository root. The model is `results/runs/fatigue/full_dataset/fatigue_model.joblib`. In a fresh checkout, download it (final report, Appendix A.1) or prepare the Zenodo data and run `python -m emginsight.fatigue.full_dataset` to produce the model, model card and evaluation outputs.

1. Put the raw CSV files in `deploy/fatigue/input/`, with a different name for each recording, for example `subject_10_trial_11.csv`.
2. Start Docker Desktop, then build and run the image:

```powershell
docker compose -f deploy/fatigue/docker-compose.yml build
docker compose -f deploy/fatigue/docker-compose.yml run --rm predict
```

You can also right-click this folder's `docker-compose.yml` in VS Code's Container Tools extension and choose **Compose Up**. The equivalent local Python command is:

```powershell
.\.venv\Scripts\python.exe -m emginsight.fatigue.predict --input deploy/fatigue/input --output-dir deploy/fatigue/output
```

## Results

In `output/`, the per-window CSV holds start and end time, the predicted class and the three class probabilities: 0 not tired, 1 transitioning, 2 tired. Each recording also gets a PNG timeline of the level. `summary.json` summarises successful and failed recordings, class counts and processing time.

The web lab replays only test windows with a consistent self-report, while deployment predicts every complete window that meets the signal requirements, so the number of windows for the same recording can differ. The predicted class takes the cumulative maximum over time (ratings only rise within a trial); the three probabilities are the raw outputs before that step. In four-fold cross-person evaluation, the second four-muscle model reaches macro-F1 0.496 (first version 0.388), still below elapsed time alone at 0.526. The output is meant for reproducing the experiments and comparing trends; medical assessment would need independent validation. See the [experiment report](../../results/fatigue/full_dataset/report.md) (Chinese).
