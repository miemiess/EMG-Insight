"""Draw figure 1 of the final report: one raw signal and its label from each public dataset.

Needs the three raw datasets unpacked under data/raw/ (see the report, appendix A):
    data/raw/EMG_data_for_gestures-master/     UCI EMG Data for Gestures
    data/raw/EMG_data_for_putemgforce/         putEMG-Force
    data/raw/EMG_data_for_ZenodoTired/         Zenodo self-perceived fatigue v2
Run from the repository root:
    .venv/Scripts/python docs/make_dataset_figure.py
Writes docs/images/dataset-signals.png
"""
from __future__ import annotations

import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from emginsight.fatigue.reading import discover_fatigue_pairs, load_fatigue_record  # noqa: E402
from emginsight.gesture.reading import load_uci_gesture_record  # noqa: E402

RAW = ROOT / "data" / "raw"
OUT = ROOT / "docs" / "images" / "dataset-signals.png"
# The example records and time spans shown in the figure.
GESTURE_FILE = RAW / "EMG_data_for_gestures-master" / "01" / "1_raw_data_13-12_22.03.16.txt"
GESTURE_SPAN = (1.5, 9.7)                      # seconds
FORCE_SUBJECT, FORCE_SPAN = "03", (218.0, 235.0)
FATIGUE_SUBJECT, FATIGUE_TRIAL = "1", 5        # trial 5 = right biceps brachii

INK, LINE, TEAL, ORANGE = "#1b313a", "#1f5f86", "#1b7f6f", "#c0581a"
plt.rcParams.update({"font.family": "sans-serif", "font.sans-serif": ["DejaVu Sans"], "font.size": 9,
                     "axes.spines.top": False, "axes.spines.right": False, "axes.titlesize": 10.5,
                     "axes.titleweight": "bold", "axes.titlelocation": "left", "axes.titlecolor": INK})


def steps(ax, t, y, names):
    """Label track drawn as a step line, with class names on the y axis."""
    ax.step(t, y, where="post", color=TEAL, lw=2)
    ax.set_yticks(list(names), [f"{k} {v}" for k, v in names.items()])
    ax.set_ylim(min(names) - 0.25, max(names) + 0.25)
    ax.grid(axis="y", color="#dfe9ea", lw=0.7)


def gesture(ax_sig, ax_lab):
    rec = load_uci_gesture_record(GESTURE_FILE)
    t = rec.time / 1000.0                       # UCI time stamps are in milliseconds
    m = (t >= GESTURE_SPAN[0]) & (t <= GESTURE_SPAN[1])
    ax_sig.plot(t[m], rec.signal[m, 0], color=LINE, lw=0.6)
    ax_sig.set_title("C   Gesture / forearm channel1")
    ax_sig.set_ylabel("raw reading")
    ax_sig.ticklabel_format(axis="y", style="sci", scilimits=(0, 0))
    steps(ax_lab, t[m], rec.labels[m], {0: "unlabelled", 1: "rest", 2: "fist"})
    ax_lab.set_title("Gesture label at the same time")
    for ax in (ax_sig, ax_lab):
        ax.set_xlim(*GESTURE_SPAN)
        ax.set_xlabel("recording time (s)")


def force(ax_sig, ax_lab):
    path = next((RAW / "EMG_data_for_putemgforce" / f"emg_force_{FORCE_SUBJECT}").glob("*-repeats_long-*.csv"))
    frame = pd.read_csv(path, usecols=[0, 8, 32, 39])   # time, EMG_8, FORCE_8, TRAJ_4
    frame.columns = ["time", "EMG_8", "FORCE_8", "TRAJ_4"]
    part = frame[(frame.time >= FORCE_SPAN[0]) & (frame.time <= FORCE_SPAN[1])]
    ax_sig.plot(part.time, part.EMG_8, color=LINE, lw=0.4)
    ax_sig.set_title("D   Finger force / forearm EMG_8")
    ax_sig.set_ylabel("raw reading")
    ax_lab.plot(part.time, part.FORCE_8, color=TEAL, lw=1.1, label="measured FORCE_8")
    ax_lab.plot(part.time, part.TRAJ_4, color=ORANGE, lw=1.6, ls="--", label="command TRAJ_4")
    ax_lab.set_title("Force reading and command, same record")
    ax_lab.set_ylabel("dataset units")
    ax_lab.legend(frameon=False, loc="upper left")
    ax_lab.grid(axis="y", color="#dfe9ea", lw=0.7)
    for ax in (ax_sig, ax_lab):
        ax.set_xlim(*FORCE_SPAN)
        ax.set_xlabel("recording time (s)")


def fatigue(ax_sig, ax_lab):
    pair = next(p for p in discover_fatigue_pairs(RAW / "EMG_data_for_ZenodoTired")
                if p.subject_id == FATIGUE_SUBJECT and p.trial_id == FATIGUE_TRIAL)
    rec = load_fatigue_record(pair.emg_path, pair.rating_path)
    t = rec.time - rec.time[0]
    ax_sig.plot(t, rec.signal[:, 0] * 1e6, color=LINE, lw=0.3)
    ax_sig.set_title("E   Fatigue / right biceps brachii")
    ax_sig.set_ylabel("µV")
    rt = rec.rating_time - rec.time[0]
    steps(ax_lab, rt, rec.ratings, {0: "not tired", 1: "transition", 2: "tired"})
    ax_lab.set_title("Self-reported level, same trial")
    for ax in (ax_sig, ax_lab):
        ax.set_xlim(0, t[-1])
        ax.set_xlabel("recording time (s)")


def main():
    fig, axes = plt.subplots(3, 2, figsize=(11, 7.4), gridspec_kw={"hspace": 0.62, "wspace": 0.32})
    gesture(*axes[0])
    force(*axes[1])
    fatigue(*axes[2])
    OUT.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT, dpi=150, bbox_inches="tight")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
