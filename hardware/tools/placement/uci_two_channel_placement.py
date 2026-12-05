"""Where to put two forearm electrodes for rest / fist / wrist flexion / wrist extension?

Data: UCI EMG for Gestures (data/raw/EMG_data_for_gestures-master): Myo armband, 8 sensors
equally spaced around the proximal forearm, about 1 kHz, 36 subjects x 2 recordings.
The dataset does not say how the armband was rotated, so every subject is aligned to anatomy
from the data:
    angle 0      = channel with the largest wrist-flexion activity (palmar flexor centre)
    + direction  = toward the radial-deviation peak (thumb side); 45 degrees per channel
Evaluation ("calibrate on stage, then use"): within subject, train on one recording and test
on the other, both ways; features log RMS / MAV / WL (emginsight.features); 200-sample windows,
50-sample step; standardise + LDA. Accuracy is per window (no smoothing).

Run from the repository root:
    .venv\\Scripts\\python hardware\\tools\\placement\\uci_two_channel_placement.py
Writes hardware/docs/figures/uci-two-channel-placement.png and .json.
"""
from __future__ import annotations

import itertools
import json
import sys
from pathlib import Path

import numpy as np
from sklearn.discriminant_analysis import LinearDiscriminantAnalysis
from sklearn.metrics import accuracy_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from emginsight.features.time_domain import extract_time_features
from emginsight.gesture import load_uci_gesture_record
from emginsight.gesture.windowing import window_gesture_record

REPO = Path(__file__).resolve().parents[3]
DATA = REPO / "data" / "raw" / "EMG_data_for_gestures-master"
OUT = REPO / "hardware" / "docs" / "figures"
CLASSES = [1, 2, 3, 4]                     # rest, fist, wrist flexion, wrist extension


def angle(pos: int) -> int:
    """Position 0..7 (x45 deg, + radial) -> signed degrees in (-180, 180]."""
    return pos * 45 if pos <= 4 else (pos - 8) * 45


def features(w: np.ndarray) -> np.ndarray:
    return np.log(extract_time_features(w) + 1e-9)


def within_subject_accuracy(data, channels) -> float:
    cols = [ch * 3 + k for ch in channels for k in range(3)]
    acc = []
    for wa, wb in ((data[0], data[1]), (data[1], data[0])):
        ma, mb = np.isin(wa.labels, CLASSES), np.isin(wb.labels, CLASSES)
        model = make_pipeline(StandardScaler(), LinearDiscriminantAnalysis())
        model.fit(features(wa.signal[ma])[:, cols], wa.labels[ma])
        acc.append(accuracy_score(wb.labels[mb], model.predict(features(wb.signal[mb])[:, cols])))
    return float(np.mean(acc))


def analyse() -> dict:
    subjects, skipped = [], []
    for d in sorted(p for p in DATA.iterdir() if p.is_dir()):
        try:
            data = [window_gesture_record(load_uci_gesture_record(f), window_size=200, step_size=50)
                    for f in sorted(d.glob("*.txt"))[:2]]
        except ValueError:
            skipped.append(d.name)              # a malformed raw file (subject 34)
            continue
        sig = np.concatenate([w.signal for w in data])
        lab = np.concatenate([w.labels for w in data])
        rms = np.sqrt((sig ** 2).mean(axis=1))
        rest = rms[lab == 1].mean(axis=0)
        act = {k: rms[lab == k].mean(axis=0) / rest for k in (2, 3, 4, 5, 6) if np.any(lab == k)}
        flex = int(np.argmax(act[3]))
        step = (int(np.argmax(act[5])) - flex) % 8
        sign = 1 if 0 < step <= 4 else -1
        if step == 0:
            sign = 1 if act[5][(flex + 1) % 8] >= act[5][(flex - 1) % 8] else -1
        pos = {ch: ((ch - flex) * sign) % 8 for ch in range(8)}
        pairs = {tuple(sorted((pos[a], pos[b]))): within_subject_accuracy(data, (a, b))
                 for a, b in itertools.combinations(range(8), 2)}
        order = sorted(range(8), key=lambda ch: pos[ch])
        subjects.append({
            "subject": d.name,
            "all8": within_subject_accuracy(data, tuple(range(8))),
            "pairs": pairs,
            "profile": {k: act[k][order].tolist() for k in (2, 3, 4)},
            "ext_peak": pos[int(np.argmax(act[4]))],
        })
    pair_keys = sorted({k for s in subjects for k in s["pairs"]})
    table = []
    for k in pair_keys:
        v = np.array([s["pairs"][k] for s in subjects])
        table.append({"pos": list(k), "deg": [angle(k[0]), angle(k[1])], "mean": float(v.mean()),
                      "median": float(np.median(v)), "p10": float(np.percentile(v, 10)),
                      "share90": float(np.mean(v >= 0.9))})
    table.sort(key=lambda t: -t["mean"])
    ext = np.array([s["ext_peak"] for s in subjects])
    return {
        "n_subjects": len(subjects), "skipped": skipped,
        "all8_mean": float(np.mean([s["all8"] for s in subjects])),
        "pairs": table,
        "profile": {name: np.mean([s["profile"][k] for s in subjects], axis=0).tolist()
                    for k, name in ((2, "fist"), (3, "flexion"), (4, "extension"))},
        "extension_peak_counts": {str(angle(int(p))): int(c) for p, c in zip(*np.unique(ext, return_counts=True))},
    }


def plot(res: dict, path: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["font.sans-serif"] = ["DejaVu Sans"]

    fig = plt.figure(figsize=(15, 5.2))
    # (a) activity around the forearm
    ax = fig.add_subplot(1, 3, 1, projection="polar")
    th = np.deg2rad([p * 45 for p in range(8)] + [0])   # 0..315 deg; negative angles shrink the polar range
    for name, label, color in (("flexion", "flexion", "#1f77b4"), ("extension", "extension", "#d62728"), ("fist", "fist", "#7f7f7f")):
        v = res["profile"][name]
        ax.plot(th, v + v[:1], color=color, lw=2, label=label)
    ax.set_theta_zero_location("S")      # 0 deg (palmar) at the bottom, thumb side on the left
    ax.set_theta_direction(-1)
    ax.set_rlabel_position(292)
    ax.set_thetalim(0, 2 * np.pi)
    ax.set_xticks(np.deg2rad([0, 45, 90, 135, 180, 225, 270, 315]))
    ax.set_xticklabels(["0°\npalmar flexors", "45°", "90°\nradial", "135°\ndorsoradial\nextensors", "180°\ndorsal", "-135°", "-90°\nulnar", "-45°"],
                       fontsize=8)
    ax.set_title("(a) EMG activity around the forearm (× rest)", fontsize=11, pad=18)
    ax.legend(loc="upper right", bbox_to_anchor=(1.25, 1.12), fontsize=8)

    # (b) pair accuracy matrix
    ax = fig.add_subplot(1, 3, 2)
    order = [0, 1, 2, 3, 4, 5, 6, 7]
    m = np.full((8, 8), np.nan)
    for t in res["pairs"]:
        a, b = t["pos"]
        m[a, b] = m[b, a] = t["mean"] * 100
    im = ax.imshow(m[np.ix_(order, order)], cmap="viridis", vmin=75, vmax=92)
    labels = [f"{angle(p)}°" for p in order]
    ax.set_xticks(range(8), labels, fontsize=8)
    ax.set_yticks(range(8), labels, fontsize=8)
    for i in range(8):
        for j in range(8):
            if not np.isnan(m[i, j]):
                ax.text(j, i, f"{m[i, j]:.0f}", ha="center", va="center", fontsize=7,
                        color="white" if m[i, j] < 86 else "black")
    best = res["pairs"][0]["pos"]
    for a, b in ((best[0], best[1]), (best[1], best[0])):
        ax.add_patch(plt.Rectangle((b - 0.5, a - 0.5), 1, 1, fill=False, ec="red", lw=2))
    ax.set_title("(b) Angles of the two electrodes: 4-class accuracy %", fontsize=11)
    ax.set_xlabel("electrode 2 angle (0° = centre of palmar flexors, + = thumb side)", fontsize=8)
    fig.colorbar(im, ax=ax, fraction=0.046)

    # (c) how much two channels give up
    ax = fig.add_subplot(1, 3, 3)
    p = {tuple(t["deg"]): t for t in res["pairs"]}
    bars = [
        ("8 channels (Myo)", res["all8_mean"]),
        ("2 channels: 0° + 135°\n(recommended)", p[(0, 135)]["mean"]),
        ("2 channels: 0° + 180°", p[(0, 180)]["mean"]),
        ("2 channels: adjacent 0° + 45°", p[(0, 45)]["mean"]),
        ("2 channels: worst pair", res["pairs"][-1]["mean"]),
    ]
    colors = ["#555", "#2ca02c", "#98df8a", "#ffbb78", "#ff9896"]
    ax.barh(range(len(bars)), [b[1] * 100 for b in bars], color=colors)
    for i, (_, v) in enumerate(bars):
        ax.text(v * 100 + 0.3, i, f"{v * 100:.1f}", va="center", fontsize=9)
    ax.set_yticks(range(len(bars)), [b[0] for b in bars], fontsize=9)
    ax.invert_yaxis()
    ax.set_xlim(70, 101)
    ax.set_xlabel("4-class accuracy % (35-person mean, own calibration)", fontsize=8)
    ax.set_title("(c) Cost of using only 2 channels", fontsize=11)
    fig.suptitle("UCI gestures (rest / fist / flexion / extension): best positions for two electrodes", fontsize=13)
    fig.tight_layout()
    fig.savefig(path, dpi=150)


def main() -> int:
    if not DATA.exists():
        print(f"UCI data not found: {DATA}", file=sys.stderr)
        return 1
    OUT.mkdir(parents=True, exist_ok=True)
    res = analyse()
    (OUT / "uci-two-channel-placement.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), "utf-8")
    plot(res, OUT / "uci-two-channel-placement.png")
    best = res["pairs"][0]
    print(f"subjects {res['n_subjects']} (skipped {res['skipped']}), 8 channels {res['all8_mean'] * 100:.1f} %")
    for t in res["pairs"][:5]:
        print(f"  {t['deg'][0]:+4d} & {t['deg'][1]:+4d} deg: mean {t['mean'] * 100:.1f} %  median {t['median'] * 100:.1f} %  "
              f">=90 %: {t['share90'] * 100:.0f} %")
    print(f"best: {best['deg']}  extension peak counts: {res['extension_peak_counts']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
