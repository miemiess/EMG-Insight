   """Draw the three "training process" figures of the final report (figures 3, 5, 7).

Everything is read from files already in the repository, so no data download or retraining is needed:
    results/gesture/classification/validation.csv, rejection_validation.csv
    results/force/regression/validation.csv
    results/fatigue/full_dataset/validation.csv, metrics.json, metrics_v1.json
    results/learning_curve/gesture.csv, force.csv
    demo/web/assets/present/fatigue-walk.js   (one held-out trial, from demo/web/export/present_fatigue.py)
Run from the repository root:
    .venv/Scripts/python docs/make_training_figures.py
Writes docs/figures/train_gesture.png, train_force.png, train_fatigue.png
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "results"
OUT = ROOT / "docs" / "figures"
plt.rcParams.update({"font.family": "sans-serif", "font.sans-serif": ["DejaVu Sans"], "axes.spines.top": False, "axes.spines.right": False,
                     "font.size": 8, "axes.titlesize": 8.5, "axes.titleweight": "bold", "axes.titlelocation": "left"})
TEAL, BLUE, ORANGE, GREY, RED, PURPLE = "#0f766e", "#1565c0", "#ef6c00", "#90a4ae", "#c62828", "#7e57c2"


def learning(ax, df, col, base_col, ylabel, better="high"):
    """Learning curve: each dot is one random draw of training people, the line is the median."""
    for u, g in df.groupby("users"):
        ax.scatter(np.full(len(g), u), g[col], s=12, color=TEAL, alpha=.45, lw=0)
    med = df.groupby("users")[[col, base_col]].median()
    ax.plot(med.index, med[col], "-o", color=TEAL, ms=3.5, lw=1.8, label="model (median)")
    ax.plot(med.index, med[base_col], "--", color=GREY, lw=1.3, label="baseline")
    ax.set_xscale("log", base=2)
    ax.set_xticks(med.index, [str(v) for v in med.index])
    ax.set_xlabel("training participants (log scale)")
    ax.set_ylabel(ylabel)
    ax.legend(frameon=False, fontsize=7.5, loc="center right" if better == "high" else "upper right")


def gesture():
    v = pd.read_csv(RES / "gesture/classification/validation.csv")
    rej = pd.read_csv(RES / "gesture/classification/rejection_validation.csv")
    lc = pd.read_csv(RES / "learning_curve/gesture.csv")
    fig, ax = plt.subplots(1, 3, figsize=(11, 3.3), gridspec_kw={"width_ratios": [1.3, 1, 1]})
    names = {"logistic": "logistic", "knn": "kNN", "forest": "forest"}
    labels = [f"{names[m]}\n{p}" for m, p in v[v.features == "RMS+MAV"].assign(parameter=lambda t: t.parameter.str.replace("trees=", "n="))[["model", "parameter"]].itertuples(index=False)]
    x = np.arange(len(labels))
    for k, (feat, col, dx) in enumerate([("RMS+MAV", GREY, -.17), ("RMS+MAV+WL", TEAL, .17)]):
        s = v[v.features == feat].macro_f1.to_numpy()
        ax[0].bar(x + dx, s, .32, color=col, label=feat + (" (24 features)" if k else " (16 features)"))
    best = v.macro_f1.idxmax()
    bx = x[list(v[v.features == v.features[best]].index).index(best)] + .17
    ax[0].annotate(f"selected {v.macro_f1[best]:.4f}", (bx, v.macro_f1[best]), (bx - 1.9, .829),
                   arrowprops=dict(arrowstyle="->", color=RED, lw=1), color=RED, fontsize=7.5)
    ax[0].set_ylim(.77, .85)
    ax[0].set_xticks(x, labels, fontsize=6.8)
    ax[0].set_ylabel("validation macro-F1 (7 people)")
    ax[0].set_title("(a) 12 candidates on validation")
    ax[0].legend(frameon=False, fontsize=7, loc="upper left", ncol=2)
    ax[1].plot(rej.threshold, rej.known_coverage, color=BLUE, lw=1.6, label="known-gesture coverage")
    ax[1].plot(rej.threshold, rej.known_accuracy_accepted, color=TEAL, lw=1.6, label="accuracy of accepted windows")
    ax[1].plot(rej.threshold, rej.macro_f1_7, color=ORANGE, lw=1.6, label="7-class macro-F1")
    ax[1].axvline(.75, color=RED, ls=":", lw=1.2)
    ax[1].text(.74, 1.02, "selected 0.75", color=RED, fontsize=7.5, ha="right")
    ax[1].set_xlabel("threshold on the highest class probability")
    ax[1].set_title("(b) Rejection threshold")
    ax[1].legend(frameon=False, fontsize=7, loc="center left")
    learning(ax[2], lc, "macro_f1", "baseline_macro_f1", "validation macro-F1")
    ax[2].set_title("(c) Learning curve")
    fig.tight_layout()
    fig.savefig(OUT / "train_gesture.png", dpi=170)
    plt.close(fig)


def force():
    v = pd.read_csv(RES / "force/regression/validation.csv")
    lc = pd.read_csv(RES / "learning_curve/force.csv")
    fig, ax = plt.subplots(1, 2, figsize=(10, 3.0), gridspec_kw={"width_ratios": [1.35, 1]})
    scales = {"raw": "raw amplitude", "log": "log", "log_rest": "log − own rest"}
    colors = {"raw": GREY, "log": BLUE, "log_rest": TEAL}
    for sc, name in scales.items():
        for model, ls, mk in [("forest", "-", "o"), ("ridge", "--", "s")]:
            best = v[(v.scale == sc) & (v.model == model)].groupby("smoothing").mean_rmse.min()
            ax[0].plot(best.index, best.to_numpy(), ls, marker=mk, ms=4, color=colors[sc], lw=1.6,
                       label=f"{name} · {'forest' if model == 'forest' else 'ridge'}")
    win = v.loc[v.mean_rmse.idxmin()]
    ax[0].annotate(f"selected {win.mean_rmse:.2f}", (win.smoothing, win.mean_rmse), (3.6, 75.2),
                   arrowprops=dict(arrowstyle="->", color=RED, lw=1), color=RED, fontsize=7.5)
    ax[0].set_xticks([1, 3, 5], ["none", "3 windows", "5 windows"])
    ax[0].set_xlim(.6, 6.6)
    ax[0].set_ylabel("validation mean RMSE (9 people)")
    ax[0].set_title(f"(a) {len(v)} candidates: scale × features × model × smoothing")
    ax[0].legend(frameon=False, fontsize=6.8, loc="upper right", ncol=1)
    learning(ax[1], lc, "rmse", "baseline_rmse", "validation RMSE", better="low")
    ax[1].set_title("(b) Learning curve: still falling at 26 people")
    fig.tight_layout()
    fig.savefig(OUT / "train_force.png", dpi=170)
    plt.close(fig)


def fatigue():
    v = pd.read_csv(RES / "fatigue/full_dataset/validation.csv")
    m2 = json.loads((RES / "fatigue/full_dataset/metrics.json").read_text("utf-8"))["grouped_cv"]
    m1 = json.loads((RES / "fatigue/full_dataset/metrics_v1.json").read_text("utf-8"))["grouped_cv"]
    s = (ROOT / "demo/web/assets/present/fatigue-walk.js").read_text("utf-8")
    w = json.loads(s[s.index("=") + 1:].rstrip().rstrip(";"))
    fig = plt.figure(figsize=(11, 5.6))
    gs = fig.add_gridspec(2, 2, height_ratios=[1, 1.15], width_ratios=[1.1, 1], hspace=.55, wspace=.5)
    a, b = fig.add_subplot(gs[0, 0]), fig.add_subplot(gs[0, 1])
    scopes = {"four": "four muscles", "agonist": "prime mover", "four_time": "four muscles\n+ elapsed time"}
    models = {"logistic": ("class-balanced logistic", TEAL), "trees_leaf5": ("extra trees, leaf ≥ 5", BLUE), "trees_leaf20": ("extra trees, leaf ≥ 20", GREY)}
    x = np.arange(3)
    for k, (mk, (name, col)) in enumerate(models.items()):
        vals = [v[(v.scope == sc) & (v.model == mk)].validation_subject_macro_f1.iloc[0] for sc in scopes]
        a.bar(x + (k - 1) * .26, vals, .24, color=col, label=name)
    a.set_xticks(x, list(scopes.values()))
    a.set_ylim(.4, .64)
    a.set_ylabel("validation macro-F1\n(mean per person)")
    a.set_title("(a) Selection on the fixed split (3 people)")
    a.legend(frameon=False, fontsize=7, ncol=1, loc="upper left")
    rows = [("v1: per window", m1["four"]["macro_f1"], GREY), ("v2: smoothed + baseline", m2["four"]["macro_f1"], TEAL),
            ("elapsed time (baseline)", m2["elapsed"]["macro_f1"], ORANGE), ("majority (baseline)", m2["majority"]["macro_f1"], "#cfd8dc")]
    for i, (name, val, col) in enumerate(rows):
        b.barh(i, val, color=col, height=.6)
        b.text(val + .006, i, f"{val:.3f}", va="center", fontsize=7.5)
    b.set_yticks(range(len(rows)), [r[0] for r in rows], fontsize=7.5)
    b.invert_yaxis()
    b.set_xlim(0, .62)
    b.set_xlabel("macro-F1, 4 person-level folds, 13 people pooled")
    b.set_title("(b) Four-muscle EMG model, v1 → v2")
    t, mdf = np.array(w["seconds"]), w["mdf"]
    c = fig.add_subplot(gs[1, 0])
    c.axvspan(t[0], t[4] + 2, color=ORANGE, alpha=.12)
    c.scatter(t, mdf["raw"], s=9, color=PURPLE, alpha=.6, lw=0, label="single window (4 s)")
    c.plot(t, mdf["smooth"], color=TEAL, lw=2, label="causal mean of past 30 s")
    c.axhline(mdf["smooth"][4], color=ORANGE, ls="--", lw=1, label="baseline: first 10 s of the trial")
    c.annotate(f"{mdf['delta'][-1]:.0f} Hz", (t[-1], mdf["smooth"][-1]), (t[-1] - 25, mdf["smooth"][-1] + 9),
               arrowprops=dict(arrowstyle="->", color=ORANGE), color=ORANGE, fontsize=8)
    c.set_xlabel("exercise time (s)")
    c.set_ylabel("median frequency (Hz)")
    c.set_title(f"(c) Participant {w['subject']}, trial {w['trial']}, posterior deltoid")
    c.legend(frameon=False, fontsize=7, loc="lower left")
    d = fig.add_subplot(gs[1, 1])
    p = np.array(w["proba"])
    cols = ["#b0bec5", "#4f8f7c", "#9ccc65"]
    d.stackplot(t, p[:, 0] * .9 + 0, p[:, 1] * .9, p[:, 2] * .9, colors=cols, baseline="zero")
    d.stackplot(t, np.zeros_like(t))
    for r, (name, arr) in enumerate([("self-report", w["label"]), ("per window", w["raw_pred"]), ("cumulative max", w["pred"])]):
        y = -.35 - r * .32
        for ti, lab in zip(t, arr):
            d.add_patch(plt.Rectangle((ti, y), 2, .24, color=cols[lab], lw=0))
        d.text(t[0] - 3, y + .12, name, ha="right", va="center", fontsize=7.5)
    flip = next(i for i in range(1, len(w["raw_pred"])) if w["raw_pred"][i] < w["raw_pred"][i - 1])
    d.add_patch(plt.Rectangle((t[flip] - .5, -.35 - .32 - .03), 3, .30, fill=False, ec=RED, lw=1.4))
    d.set_xlim(t[0] - 1, t[-1] + 3)
    d.set_ylim(-1.05, 1.18)
    d.set_yticks([])
    d.spines["left"].set_visible(False)
    d.text(t[-1] + 2, .45, "probability", ha="left", va="center", fontsize=7.5)
    d.set_xlabel("exercise time (s)")
    d.set_title("(d) Probabilities → per window → cumulative max")
    handles = [plt.Rectangle((0, 0), 1, 1, color=c_) for c_ in cols]
    d.legend(handles, ["not tired", "transition", "tired"], frameon=False, fontsize=7, ncol=3, loc="upper left", bbox_to_anchor=(0, 1.0))
    fig.savefig(OUT / "train_fatigue.png", dpi=170, bbox_inches="tight")
    plt.close(fig)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    gesture()
    force()
    fatigue()
    print("wrote", *(OUT / f"train_{n}.png" for n in ("gesture", "force", "fatigue")))
