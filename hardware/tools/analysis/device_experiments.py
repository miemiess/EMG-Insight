"""Experiments for the two-channel device (task G: report section 7, docs/README.md section 6.9).

Measured:   data/raw/AD1292/S01/session_20261203_4/gestures_1 - one volunteer, dry electrodes,
            5 rounds x (rest, fist, wrist flexion, wrist extension), 3 s holds
Public:     UCI EMG for Gestures at the two electrode positions the device uses
            (0 deg palmar flexors + 135 deg dorsal-radial extensors), 35 real subjects
Simulated:  SIM01..SIM05 from simulate_users.py (derived from S01; simulation, not participants)

Pipeline everywhere: 20-450 Hz band-pass + 50 Hz notches, 200 ms windows / 50 ms step,
log RMS / MAV / WL per channel, LDA. Within a recording, leave-one-round-out.

Run from the repository root (UCI data optional; the UCI part is skipped without it):
    .venv\\Scripts\\python hardware\\tools\\analysis\\device_experiments.py
Writes results/hardware/: metrics.json, report.md, s01_signals.png, s01_results.png, cohort.png
"""
from __future__ import annotations

import itertools
import json
import sys
import time
from pathlib import Path

import numpy as np
from scipy import signal
from sklearn.discriminant_analysis import LinearDiscriminantAnalysis
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import confusion_matrix, f1_score
from sklearn.neighbors import KNeighborsClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO / "hardware" / "tools" / "placement"))
import simulate_users as SU  # noqa: E402  (also puts the viewer modules on sys.path)
import dsp  # noqa: E402
import gesture_eval as GE  # noqa: E402
from recording import load_recording  # noqa: E402

OUT = REPO / "results" / "hardware"
CODES = [1, 2, 3, 4]
NAMES = [GE.NAME[c] for c in CODES]
COLORS = {1: "#78909c", 2: "#c62828", 3: "#1565c0", 4: "#2e7d32"}
STRATEGIES = {   # key: (Chinese label, short description)
    "A": ("他人模型直接用", "用其他人的全部数据训练，新用户不做任何校准"),
    "B": ("+ 静息校准", "同 A，但每人的特征减去本人静息段的平均值"),
    "C": ("他人 + 本人 1 轮", "其他人的数据加上新用户 1 轮校准数据，二者权重相同"),
    "D": ("仅本人 1 轮", "只用新用户 1 轮（每个动作 3 s）训练"),
    "E": ("共享协方差 + 本人均值", "LDA 的类内协方差用所有人估计，类均值只用新用户 1 轮"),
    "F": ("本人 4 轮", "同一次记录内留一轮：本人 4 轮训练，测第 5 轮"),
}


# ----------------------------------------------------------------------------- features
def raw_windows(rec: dict, window_s: float = 0.2, step_s: float = 0.05, trim_s: float = 0.5):
    """Raw filtered windows (n, samples, ch), labels, rounds, flagged - same rule as GE.windows."""
    fs = rec["fs"]
    x = signal.sosfiltfilt(dsp.design_sos(fs), np.nan_to_num(rec["uv"].astype(float)), axis=0)
    labels, rounds = GE.labels_from_events(rec)
    flags = rec["flags"]
    w, step, trim = int(window_s * fs), int(step_s * fs), int(trim_s * fs)
    W, y, r, bad = [], [], [], []
    change = np.flatnonzero(np.diff(np.r_[0, labels, 0]) != 0)
    for a, b in zip(change[:-1], change[1:]):
        if labels[a] == 0:
            continue
        for s in range(a + trim, b - trim - w + 1, step):
            W.append(x[s:s + w])
            y.append(labels[a])
            r.append(rounds[a])
            bad.append(bool(np.any(flags[s:s + w])))
    return np.array(W), np.array(y), np.array(r), np.array(bad)


def features(W: np.ndarray, kind: str = "td3", fs: float = 2000.0) -> np.ndarray:
    """(n, ch, k) features. td3 = log RMS, MAV, WL (the deployed set, = GE._features);
    td5 adds zero crossings and slope sign changes; td5+freq adds mean / median frequency."""
    rms = np.sqrt(np.mean(W ** 2, axis=1))
    mav = np.mean(np.abs(W), axis=1)
    wl = np.sum(np.abs(np.diff(W, axis=1)), axis=1)
    cols = [np.log(rms + 1e-9)]
    if kind != "rms":
        cols += [np.log(mav + 1e-9), np.log(wl + 1e-9)]
    if kind.startswith("td5"):
        thr = 0.01 * np.median(rms, axis=0)          # small dead band against quantisation noise
        d = np.diff(W, axis=1)
        zc = np.mean((W[:, :-1] * W[:, 1:] < 0) & (np.abs(W[:, :-1] - W[:, 1:]) > thr), axis=1)
        ssc = np.mean((d[:, :-1] * d[:, 1:] < 0) & ((np.abs(d[:, :-1]) > thr) | (np.abs(d[:, 1:]) > thr)), axis=1)
        cols += [zc, ssc]
    if kind == "td5+freq":
        f = np.fft.rfftfreq(W.shape[1], 1 / fs)
        P = np.abs(np.fft.rfft(W * np.hanning(W.shape[1])[None, :, None], axis=1)) ** 2
        keep = (f >= 20) & (f <= 450)
        P, f = P[:, keep], f[keep]
        mnf = (P * f[None, :, None]).sum(1) / P.sum(1)
        c = np.cumsum(P, axis=1)
        mdf = f[np.argmax(c >= c[:, -1:] / 2, axis=1)]
        cols += [mnf / 100, mdf / 100]
    return np.stack(cols, axis=2)


def flat(F: np.ndarray, channels=(0, 1)) -> np.ndarray:
    return F[:, list(channels), :].reshape(len(F), -1)


MODELS = {
    "LDA": lambda: make_pipeline(StandardScaler(), LinearDiscriminantAnalysis()),
    "逻辑回归": lambda: make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=2000)),
    "SVM-RBF": lambda: make_pipeline(StandardScaler(), SVC(C=1.0, gamma="scale")),
    "kNN（k=15）": lambda: make_pipeline(StandardScaler(), KNeighborsClassifier(15)),
    "随机森林": lambda: RandomForestClassifier(200, min_samples_leaf=5, random_state=0, n_jobs=-1),
}


def loro(X: np.ndarray, y: np.ndarray, r: np.ndarray, model: str = "LDA") -> dict:
    pred = np.zeros_like(y)
    for k in sorted(set(r)):
        test = r == k
        pred[test] = MODELS[model]().fit(X[~test], y[~test]).predict(X[test])
    return {"accuracy": float(np.mean(pred == y)), "macro_f1": float(f1_score(y, pred, average="macro")),
            "per_round": [float(np.mean(pred[r == k] == y[r == k])) for k in sorted(set(r))], "pred": pred}


# ----------------------------------------------------------------------------- S01 (measured)
def _clusters(seconds: list[int]) -> list[list[int]]:
    """[24, 29, 152, 153] -> [[24, 24], [29, 29], [152, 153]]"""
    out = []
    for v in seconds:
        if out and v - out[-1][1] <= 1:
            out[-1][1] = v
        else:
            out.append([v, v])
    return out


def s01_quality(rec: dict, profile) -> dict:
    fs = rec["fs"]
    meta = rec["meta"]
    codes, flags = rec["codes"], rec["flags"]
    x = signal.sosfiltfilt(dsp.design_sos(fs), np.nan_to_num(rec["uv"].astype(float)), axis=0)
    labels, rounds = GE.labels_from_events(rec)
    t = np.arange(len(x)) / fs
    sat = np.abs(codes) >= 8388606
    bad = ((flags >> 5) & 1).astype(bool)
    in1n = ((flags >> 1) & 1).astype(bool)

    # ECG cross-talk on CH1: heart-rate periodic peaks where CH2 is quiet
    n = int(0.05 * fs)
    env2 = np.sqrt(np.convolve(x[:, 1] ** 2, np.ones(n) / n, mode="same"))
    quiet = (env2 < 2.5 * profile.noise_rms[1]) & ~sat[:, 0] & (t > 10)
    edges = np.flatnonzero(np.diff(np.r_[0, quiet.astype(int), 0]))
    intervals, heights = [], []
    for a, b in zip(edges[::2], edges[1::2]):
        if b - a < 2 * fs:
            continue
        seg = x[a:b, 0]
        mad = np.median(np.abs(seg)) / 0.6745
        pk, prop = signal.find_peaks(np.abs(seg), height=5 * mad, distance=int(0.45 * fs))
        if len(pk) >= 2:
            iv = np.diff(pk) / fs
            intervals += iv[(iv > 0.45) & (iv < 1.5)].tolist()
            heights += prop["peak_heights"].tolist()
    per_round = {}
    clean_rms = {}
    for code, rr, a, b in SU._holds(labels, rounds):
        seg, n_art = SU._clean_blocks(x, a, b, fs)
        per_round.setdefault(GE.NAME[code], []).append(
            {"round": rr, "rms_uv": dsp.rms(seg).round(1).tolist(), "artefact_blocks": n_art})
        clean_rms.setdefault(GE.NAME[code], []).append(dsp.rms(seg) ** 2)
    first10 = t < 10
    return {
        "duration_s": round(len(x) / fs, 1),
        "samples": int(len(x)),
        "lost_samples": int(meta.get("lost_samples", 0)),
        "link_crc_errors": int(meta.get("link_crc_errors", 0)),
        "bad_frame_samples": int(bad.sum()),
        "bad_frame_share": float(bad.mean()),
        "bad_frame_seconds": _clusters(sorted({int(v) for v in t[bad]})),
        "ch1_saturated_share": float(sat[:, 0].mean()),
        "ch1_saturated_share_first_10s": float(sat[first10, 0].mean()),
        "in1n_off_share": float(in1n.mean()),
        "in1n_off_after_10s": int(in1n[~first10].sum()),
        "rest_rms_uv": profile.noise_rms.round(2).tolist(),
        "ecg": {"beats_used": len(intervals), "interval_s": float(np.median(intervals)) if intervals else None,
                "heart_rate_bpm": float(60 / np.median(intervals)) if intervals else None,
                "peak_uv_median": float(np.median(heights)) if heights else None},
        "clean_rms_uv": {k: np.sqrt(np.mean(v, axis=0)).round(1).tolist() for k, v in clean_rms.items()},
        "per_round": per_round,
        "artefact_extension_holds": int(sum(1 for v in per_round["伸腕"] if v["artefact_blocks"])),
    }


def s01_experiments(rec: dict) -> dict:
    W, y, r, bad = raw_windows(rec)
    F3 = features(W, "td3")
    base = loro(flat(F3), y, r)
    ref = GE.evaluate(rec)                                   # what the viewer showed
    assert abs(base["accuracy"] - ref["accuracy"]) < 1e-9, "baseline must match the viewer's quick evaluation"
    cm = confusion_matrix(y, base["pred"], labels=CODES)
    out = {
        "n_windows": int(len(y)),
        "windows_per_class": {GE.NAME[c]: int(np.sum(y == c)) for c in CODES},
        "flagged_windows": int(bad.sum()),
        "baseline": {
            "accuracy": base["accuracy"], "macro_f1": base["macro_f1"], "per_round": base["per_round"],
            "confusion": cm.tolist(), "labels": NAMES,
            "recall": {GE.NAME[c]: float(cm[i, i] / cm[i].sum()) for i, c in enumerate(CODES)},
        },
        "scatter": {"log_rms": F3[:, :, 0].round(4).tolist(), "y": y.tolist()},
    }
    out["channels"] = {name: loro(flat(F3, ch), y, r)["accuracy"]
                       for name, ch in (("仅 CH1（掌侧）", (0,)), ("仅 CH2（背侧）", (1,)), ("两路", (0, 1)))}
    out["features"] = {name: loro(flat(features(W, kind)), y, r)["accuracy"]
                       for name, kind in (("log RMS", "rms"), ("RMS+MAV+WL", "td3"),
                                          ("+ZC+SSC", "td5"), ("+MNF+MDF", "td5+freq"))}
    out["models"] = {}
    for name in MODELS:
        res = loro(flat(F3), y, r, name)
        out["models"][name] = {"accuracy": res["accuracy"], "macro_f1": res["macro_f1"], "per_round": res["per_round"]}
    out["window_ms"] = {}
    for ms in (100, 150, 200, 250, 300, 400):
        Wk, yk, rk, _ = raw_windows(rec, window_s=ms / 1000)
        out["window_ms"][str(ms)] = loro(flat(features(Wk, "td3")), yk, rk)["accuracy"]
    X = flat(F3)
    out["train_rounds"] = {}
    for k in (1, 2, 3, 4):
        accs = []
        for tr in itertools.combinations(sorted(set(r)), k):
            m = np.isin(r, tr)
            accs.append(float(np.mean(MODELS["LDA"]().fit(X[m], y[m]).predict(X[~m]) == y[~m])))
        out["train_rounds"][str(k)] = {"mean": float(np.mean(accs)), "min": float(np.min(accs)),
                                       "max": float(np.max(accs)), "n_splits": len(accs)}
    return out


# ----------------------------------------------------------------------------- adaptation
class SharedCovLDA:
    """LDA whose within-class covariance is pooled over many people while the class means come
    only from the new user's calibration data."""

    def fit(self, train_sets: list[tuple[np.ndarray, np.ndarray]], own_X: np.ndarray, own_y: np.ndarray):
        resid = [X[y == c] - X[y == c].mean(0) for X, y in train_sets + [(own_X, own_y)]
                 for c in CODES if np.any(y == c)]
        S = np.cov(np.vstack(resid), rowvar=False)
        Si = np.linalg.pinv(S)
        mu = np.array([own_X[own_y == c].mean(0) for c in CODES])
        self.W = mu @ Si
        self.b = -0.5 * np.sum(self.W * mu, axis=1)
        return self

    def predict(self, X: np.ndarray) -> np.ndarray:
        return np.array(CODES)[np.argmax(X @ self.W.T + self.b, axis=1)]


def lda():
    return make_pipeline(StandardScaler(), LinearDiscriminantAnalysis())


def strategies(users: list[dict], strategy_keys=("A", "B", "C", "D", "E", "F")) -> dict:
    """Per-user accuracy of every calibration strategy.

    users: dicts with X, y, r (r = round or recording number). Calibration unit = one round
    (one recording for UCI); every unit takes a turn as calibration and the rest are tested."""
    res = {k: [] for k in strategy_keys}
    for i, u in enumerate(users):
        others = [o for j, o in enumerate(users) if j != i]
        Xo = np.vstack([o["X"] for o in others])
        yo = np.concatenate([o["y"] for o in others])
        units = sorted(set(u["r"]))
        if "A" in res:
            res["A"].append(float(np.mean(lda().fit(Xo, yo).predict(u["X"]) == u["y"])))
        if "B" in res:
            def centred(o, unit):
                cal = (o["r"] == unit) & (o["y"] == 1)
                return o["X"] - o["X"][cal].mean(0)
            Xn = np.vstack([centred(o, sorted(set(o["r"]))[0]) for o in others])
            m = lda().fit(Xn, yo)
            accs = []
            for c in units:
                test = u["r"] != c
                accs.append(np.mean(m.predict(centred(u, c)[test]) == u["y"][test]))
            res["B"].append(float(np.mean(accs)))
        acc = {k: [] for k in ("C", "D", "E")}
        for c in units:
            cal, test = u["r"] == c, u["r"] != c
            Xc, yc = u["X"][cal], u["y"][cal]
            if "C" in res:
                rep = max(1, int(round(len(yo) / len(yc))))
                m = lda().fit(np.vstack([Xo] + [Xc] * rep), np.r_[yo, np.tile(yc, rep)])
                acc["C"].append(np.mean(m.predict(u["X"][test]) == u["y"][test]))
            if "D" in res:
                acc["D"].append(np.mean(lda().fit(Xc, yc).predict(u["X"][test]) == u["y"][test]))
            if "E" in res:
                m = SharedCovLDA().fit([(o["X"], o["y"]) for o in others], Xc, yc)
                acc["E"].append(np.mean(m.predict(u["X"][test]) == u["y"][test]))
        for k, v in acc.items():
            if k in res:
                res[k].append(float(np.mean(v)))
        if "F" in res:
            pred = np.zeros_like(u["y"])
            for c in units:
                test = u["r"] == c
                pred[test] = lda().fit(u["X"][~test], u["y"][~test]).predict(u["X"][test])
            res["F"].append(float(np.mean(pred == u["y"])))
    return res


def summary(v) -> dict:
    v = np.asarray(v, float)
    return {"mean": float(v.mean()), "median": float(np.median(v)), "p10": float(np.percentile(v, 10)),
            "p90": float(np.percentile(v, 90)), "min": float(v.min()), "max": float(v.max()), "n": int(len(v))}


def device_user(rec: dict) -> dict:
    X, y, r = GE.windows(rec)
    return {"X": X, "y": y, "r": r, "id": rec["meta"].get("subject_id", "?")}


# ----------------------------------------------------------------------------- UCI (public, real)
def uci_users():
    """Per subject, windows of the two device positions (0 deg flexor centre, 135 deg extensors)."""
    import uci_two_channel_placement as U
    if not U.DATA.exists():
        return None, None
    users, levels = [], []
    for d in sorted(p for p in U.DATA.iterdir() if p.is_dir()):
        try:
            data = [U.window_gesture_record(U.load_uci_gesture_record(f), window_size=200, step_size=50)
                    for f in sorted(d.glob("*.txt"))[:2]]
        except ValueError:
            continue                                       # malformed raw file (subject 34)
        sig = np.concatenate([w.signal for w in data])
        lab = np.concatenate([w.labels for w in data])
        rms = np.sqrt((sig ** 2).mean(axis=1))
        act = {k: rms[lab == k].mean(axis=0) / rms[lab == 1].mean(axis=0) for k in (2, 3, 4, 5) if np.any(lab == k)}
        flex = int(np.argmax(act[3]))                      # same anatomical alignment as the placement study
        step = (int(np.argmax(act[5])) - flex) % 8
        sign = 1 if 0 < step <= 4 else -1
        if step == 0:
            sign = 1 if act[5][(flex + 1) % 8] >= act[5][(flex - 1) % 8] else -1
        ch = (flex, (flex + 3 * sign) % 8)
        cols = [c * 3 + k for c in ch for k in range(3)]
        X, y, r = [], [], []
        for i, w in enumerate(data):
            m = np.isin(w.labels, CODES)
            X.append(U.features(w.signal[m])[:, cols])
            y.append(w.labels[m])
            r.append(np.full(m.sum(), i + 1))
        users.append({"X": np.vstack(X), "y": np.concatenate(y), "r": np.concatenate(r), "id": d.name})
        levels.append([[rms[lab == k][:, c].mean() for c in ch] for k in CODES])
    return users, np.log(np.array(levels))                # (subjects, gesture, ch)


def uci_variability(log_levels: np.ndarray) -> dict:
    gain = log_levels[:, 1:, :].mean(axis=1)               # mean active level per channel
    pattern = log_levels[:, 1:, :] - gain[:, None, :]
    return {"gain_sd": gain.std(axis=0, ddof=1).round(3).tolist(),
            "pattern_sd": pattern.std(axis=0, ddof=1).round(3).tolist(),
            "gain_sd_mean": float(gain.std(axis=0, ddof=1).mean()),
            "pattern_sd_pooled": float(np.sqrt((pattern.std(axis=0, ddof=1) ** 2).mean()))}


# ----------------------------------------------------------------------------- plots
# metrics.json keeps the original (Chinese) keys; figures use these English labels.
EN = {"静息": "rest", "握拳": "fist", "屈腕": "flexion", "伸腕": "extension",
      "仅 CH1（掌侧）": "CH1 only (palmar)", "仅 CH2（背侧）": "CH2 only (dorsal)", "两路": "both channels",
      "逻辑回归": "logistic regression", "kNN（k=15）": "kNN (k=15)", "随机森林": "random forest"}
STRATEGY_EN = {"A": "others' model, no calibration", "B": "A + rest calibration", "C": "others + own 1 round",
               "D": "own 1 round only", "E": "shared covariance + own means", "F": "own 4 rounds"}


def en(text: str) -> str:
    return EN.get(text, text)


def _font():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["font.sans-serif"] = ["DejaVu Sans"]
    plt.rcParams["axes.spines.top"] = False
    plt.rcParams["axes.spines.right"] = False
    return plt


def _shade(ax, rec, labels_y=None, t0=0.0, span=(-np.inf, np.inf)):
    fs = rec["fs"]
    labels, _ = GE.labels_from_events(rec)
    change = np.flatnonzero(np.diff(np.r_[0, labels, 0]) != 0)
    for a, b in zip(change[:-1], change[1:]):
        if labels[a] and span[0] <= a / fs - t0 and b / fs - t0 <= span[1]:
            ax.axvspan(a / fs - t0, b / fs - t0, color=COLORS[labels[a]], alpha=0.13, lw=0)
            if labels_y is not None:
                ax.text((a + b) / 2 / fs - t0, labels_y, en(GE.NAME[labels[a]]), ha="center", va="bottom",
                        fontsize=7, color=COLORS[labels[a]], clip_on=True)


def plot_s01_signals(rec: dict, q: dict, profile, path: Path) -> None:
    plt = _font()
    fs = rec["fs"]
    x = signal.sosfiltfilt(dsp.design_sos(fs), np.nan_to_num(rec["uv"].astype(float)), axis=0)
    t = np.arange(len(x)) / fs
    bad = ((rec["flags"] >> 5) & 1).astype(bool)
    fig = plt.figure(figsize=(14, 10.5))
    gs = fig.add_gridspec(3, 3, height_ratios=[1.15, 1, 0.9], hspace=0.42, wspace=0.3)

    ax = fig.add_subplot(gs[0, :])
    off = 900
    ax.plot(t, np.clip(x[:, 0], -400, 400) + off, lw=0.25, color="#1565c0")
    ax.plot(t, np.clip(x[:, 1], -400, 400), lw=0.25, color="#ef6c00")
    _shade(ax, rec, labels_y=1330)
    ax.plot(t[bad], np.full(bad.sum(), -520), "|", color="#d32f2f", ms=6)
    ax.set_yticks([0, off], ["CH2 dorsal", "CH1 palmar"])
    ax.set_ylim(-600, 1450)
    ax.set_xlim(0, t[-1])
    ax.set_xlabel("recording time (s)")
    ax.set_title(f"(a) S01, whole recording: 5 rounds × 4 gestures (filtered, clipped at ±400 µV; red ticks = bad frames, {q['bad_frame_share'] * 100:.1f}%)",
                 fontsize=10, loc="left")

    # (b) one round
    labels, rounds = GE.labels_from_events(rec)
    idx = np.flatnonzero(rounds == 3)
    a, b = idx[0] - int(2.5 * fs), idx[-1] + int(2.5 * fs)
    ax = fig.add_subplot(gs[1, :2])
    ax.plot(t[a:b], x[a:b, 0] + 700, lw=0.35, color="#1565c0")
    ax.plot(t[a:b], x[a:b, 1], lw=0.35, color="#ef6c00")
    _shade(ax, rec, labels_y=1020, span=(t[a], t[b]))
    ax.set_xlim(t[a], t[b])
    ax.set_ylim(-450, 1150)
    ax.set_yticks([0, 700], ["CH2", "CH1"])
    ax.set_xlabel("recording time (s)")
    ax.set_title("(b) Round 3: clear CH2 bursts for fist, flexion and extension; CH1 has a noisy baseline", fontsize=10, loc="left")

    # (c) per-gesture RMS
    ax = fig.add_subplot(gs[1, 2])
    rms = np.array([q["clean_rms_uv"][GE.NAME[c]] for c in CODES])
    xx = np.arange(4)
    ax.bar(xx - 0.2, rms[:, 0], 0.4, color="#1565c0", label="CH1 palmar")
    ax.bar(xx + 0.2, rms[:, 1], 0.4, color="#ef6c00", label="CH2 dorsal")
    for i in range(4):
        for j, dx in ((0, -0.2), (1, 0.2)):
            ax.text(i + dx, rms[i, j] * 1.12, f"{rms[i, j]:.0f}", ha="center", fontsize=7)
    ax.set_yscale("log")
    ax.set_ylim(1, 1000)
    ax.set_xticks(xx, [en(n) for n in NAMES])
    ax.set_ylabel("RMS (µV, artefacts removed)")
    ax.legend(fontsize=8, frameon=False, loc="upper left")
    ax.set_title("(c) Signal level per gesture", fontsize=10, loc="left")

    # (d) ECG on CH1
    ax = fig.add_subplot(gs[2, :2])
    m = (t >= 33.0) & (t < 37.0)
    ax.plot(t[m], x[m, 0], lw=0.6, color="#1565c0", label="CH1 palmar")
    ax.plot(t[m], x[m, 1], lw=0.6, color="#ef6c00", label="CH2 dorsal")
    seg = x[m, 0]
    pk, _ = signal.find_peaks(np.abs(seg), height=5 * np.median(np.abs(seg)) / 0.6745, distance=int(0.45 * fs))
    ax.plot(t[m][pk], seg[pk], "v", color="#d32f2f", ms=5)
    hr = q["ecg"]["heart_rate_bpm"]
    ax.set_title(f"(d) Periodic CH1 spikes at rest: every {q['ecg']['interval_s']:.2f} s ≈ {hr:.0f} beats/min (ECG crosstalk)",
                 fontsize=10, loc="left")
    ax.set_xlabel("recording time (s)")
    ax.set_ylabel("µV")
    ax.legend(fontsize=8, frameon=False, ncol=2, loc="lower right")

    # (e) rest spectra
    ax = fig.add_subplot(gs[2, 2])
    labels_, _ = GE.labels_from_events(rec)
    for c, color, name in ((0, "#1565c0", "CH1"), (1, "#ef6c00", "CH2")):
        f, p = signal.welch(x[labels_ == 1, c], fs=fs, nperseg=1024)
        ax.semilogy(f, p, color=color, lw=1, label=f"{name} rest {q['rest_rms_uv'][c]:.1f} µV")
    ax.set_xlim(0, 500)
    ax.set_xlabel("frequency (Hz)")
    ax.set_ylabel("power spectral density (µV²/Hz)")
    ax.legend(fontsize=8, frameon=False)
    ax.set_title("(e) Noise spectrum at rest", fontsize=10, loc="left")
    fig.suptitle("Two-channel device · recording of S01 (dry electrodes, left forearm)", fontsize=13, y=0.995)
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)


def plot_s01_results(res: dict, path: Path) -> None:
    plt = _font()
    fig = plt.figure(figsize=(14, 9.5))
    gs = fig.add_gridspec(2, 3, hspace=0.42, wspace=0.42, width_ratios=[1, 1, 1.15])

    ax = fig.add_subplot(gs[0, 0])
    cm = np.array(res["baseline"]["confusion"])
    ax.imshow(cm / cm.sum(1, keepdims=True), cmap="Blues", vmin=0, vmax=1)
    for i in range(4):
        for j in range(4):
            ax.text(j, i, cm[i, j], ha="center", va="center", fontsize=9,
                    color="white" if cm[i, j] / cm[i].sum() > 0.6 else "black")
    ax.set_xticks(range(4), [en(n) for n in NAMES])
    ax.set_yticks(range(4), [f"{en(n)}\nrecall {res['baseline']['recall'][n] * 100:.0f}%" for n in NAMES], fontsize=8)
    ax.set_xlabel("predicted")
    ax.set_title(f"(a) Leave-one-round-out counts: accuracy {res['baseline']['accuracy'] * 100:.1f}%", fontsize=10, loc="left")

    ax = fig.add_subplot(gs[0, 1])
    lr = np.array(res["scatter"]["log_rms"]) / np.log(10)
    yy = np.array(res["scatter"]["y"])
    for c in CODES:
        m = yy == c
        ax.scatter(lr[m, 0], lr[m, 1], s=6, alpha=0.5, color=COLORS[c], label=en(GE.NAME[c]), lw=0)
    ax.set_xlabel("CH1 palmar log10 RMS (µV)")
    ax.set_ylabel("CH2 dorsal log10 RMS (µV)")
    ax.legend(fontsize=8, frameon=False, markerscale=2)
    ax.set_title("(b) Both channels, one dot per 200 ms window", fontsize=10, loc="left")

    ax = fig.add_subplot(gs[0, 2])
    groups = [("channels", res["channels"]), ("features (LDA)", res["features"]),
              ("models (RMS+MAV+WL)", {k: v["accuracy"] for k, v in res["models"].items()})]
    labels, vals, colors = [], [], []
    palette = ["#5c6bc0", "#26a69a", "#8d6e63"]
    for gi, (g, d) in enumerate(groups):
        for k, v in d.items():
            labels.append(en(k))
            vals.append(v * 100)
            colors.append(palette[gi])
        labels.append("")
        vals.append(np.nan)
        colors.append("white")
    labels, vals, colors = labels[:-1], vals[:-1], colors[:-1]
    yy = np.arange(len(labels))
    ax.barh(yy, vals, color=colors)
    for i, v in enumerate(vals):
        if not np.isnan(v):
            ax.text(v + 0.5, i, f"{v:.1f}", va="center", fontsize=8)
    ax.axvline(res["baseline"]["accuracy"] * 100, color="#555", ls="--", lw=0.8)
    ax.set_yticks(yy, labels, fontsize=8)
    ax.invert_yaxis()
    ax.set_xlim(50, 100)
    ax.set_xlabel("leave-one-round-out accuracy %")
    ax.set_title("(c) Channels, features and models (exploratory)", fontsize=10, loc="left")

    ax = fig.add_subplot(gs[1, 0])
    tr = res["train_rounds"]
    k = [int(v) for v in tr]
    mean = [tr[str(v)]["mean"] * 100 for v in k]
    ax.fill_between(k, [tr[str(v)]["min"] * 100 for v in k], [tr[str(v)]["max"] * 100 for v in k],
                    color="#90caf9", alpha=0.5, label="range over round combinations")
    ax.plot(k, mean, "o-", color="#1565c0", label="mean")
    for v, mv in zip(k, mean):
        ax.text(v, mv + 1.5, f"{mv:.1f}", ha="center", fontsize=8)
    ax.set_xticks(k, [f"{v} round{'s' if v > 1 else ''}\n({v * 12} s)" for v in k])
    ax.set_ylim(50, 100)
    ax.set_ylabel("accuracy on remaining rounds %")
    ax.legend(fontsize=8, frameon=False, loc="lower right")
    ax.set_title("(d) Amount of own calibration data", fontsize=10, loc="left")

    ax = fig.add_subplot(gs[1, 1])
    wm = res["window_ms"]
    ms = [int(v) for v in wm]
    ax.plot(ms, [wm[str(v)] * 100 for v in ms], "o-", color="#6a1b9a")
    for v in ms:
        ax.text(v, wm[str(v)] * 100 + 0.25, f"{wm[str(v)] * 100:.1f}", ha="center", fontsize=8)
    ax.set_xlabel("window length (ms), step 50 ms")
    ax.set_ylabel("leave-one-round-out accuracy %")
    ax.set_ylim(80, 90)
    ax.set_title("(e) Longer windows: steadier but slower", fontsize=10, loc="left")

    ax = fig.add_subplot(gs[1, 2])
    pr = res["baseline"]["per_round"]
    ax.bar(range(1, len(pr) + 1), [v * 100 for v in pr], color="#26a69a")
    for i, v in enumerate(pr):
        ax.text(i + 1, v * 100 + 1, f"{v * 100:.1f}", ha="center", fontsize=8)
    ax.set_ylim(50, 100)
    ax.set_xlabel("round used for testing")
    ax.set_ylabel("accuracy %")
    ax.set_title("(f) Accuracy per test round", fontsize=10, loc="left")
    fig.suptitle("S01: leave-one-round-out cross-validation (same person, same session)", fontsize=13, y=0.995)
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)


def plot_cohort(rec: dict, sims: list[dict], m: dict, path: Path) -> None:
    plt = _font()
    fig = plt.figure(figsize=(14, 10.5))
    gs = fig.add_gridspec(2, 2, hspace=0.42, wspace=0.3)

    # (a) real vs simulated waveform, round 3, each trace scaled to its own range
    ax = fig.add_subplot(gs[0, 0])
    sim = next(s for s in sims if s["meta"]["subject_id"] == m["cohort"]["example_user"])
    contact = "/".join(sim["meta"]["simulation"]["user"]["contact"])
    show = [("S01 measured (contact poor/good)", rec), (f"{sim['meta']['subject_id']} simulated (contact {contact})", sim)]
    for i, (name, rr) in enumerate(show):
        fs = rr["fs"]
        x = signal.sosfiltfilt(dsp.design_sos(fs), np.nan_to_num(rr["uv"].astype(float)), axis=0)
        _, rounds = GE.labels_from_events(rr)
        idx = np.flatnonzero(rounds == 3)
        a, b = idx[0] - int(1.5 * fs), idx[-1] + int(1.5 * fs)
        t = np.arange(b - a) / fs
        base = (1 - i) * 5.2
        for c, color in ((0, "#1565c0"), (1, "#ef6c00")):
            scale = np.percentile(np.abs(x[a:b, c]), 99.7)
            ax.plot(t, x[a:b, c] / scale + base + (1 - c) * 2.3, lw=0.3, color=color)
            ax.text(t[-1] + 0.4, base + (1 - c) * 2.3, f"±{scale:.0f} µV", fontsize=7, va="center", color=color)
        ax.text(0, base + 3.55, name, fontsize=9, fontweight="bold")
    ax.set_yticks([0, 2.3, 5.2, 7.5], ["CH2", "CH1", "CH2", "CH1"], fontsize=8)
    ax.set_xlim(0, t[-1] + 4)
    ax.set_xlabel("time within round 3 (s); each trace scaled to its own range, full scale on the right")
    ax.set_title("(a) Same round: measured S01 and one simulated user", fontsize=10, loc="left")

    # (b) within-user accuracy
    ax = fig.add_subplot(gs[0, 1])
    users = m["cohort"]["users"]
    acc = [u["within_loro"] * 100 for u in users]
    bars = ax.bar(range(len(users)), acc, color=["#00695c" if not u["synthetic"] else "#b0bec5" for u in users])
    for bar, u in zip(bars, users):
        if u["synthetic"]:
            bar.set_hatch("//")
            bar.set_edgecolor("white")
    for i, (u, v) in enumerate(zip(users, acc)):
        ax.text(i, v + 0.6, f"{v:.0f}", ha="center", fontsize=8)
        ax.text(i, 51, "\n".join(u.get("contact", ["poor", "good"])), ha="center", va="bottom", fontsize=8,
                color="white" if not u["synthetic"] else "#263238")
    ax.set_xticks(range(len(users)), [u["id"] for u in users], fontsize=8)
    ax.set_ylim(50, 103)
    ax.set_ylabel("own 4 rounds train, held-out round test %")
    ax.set_title("(b) Own model per person (dark = measured, hatched = simulated; bar base = CH1/CH2 contact)", fontsize=10, loc="left")

    # (c) strategies: UCI real vs simulated cohort
    ax = fig.add_subplot(gs[1, 0])
    keys = ["A", "B", "C", "D", "E", "F"]
    short = {"A": "as is", "B": "rest calib.", "C": "others+own", "D": "own only", "E": "shared cov.", "F": "own 4 rounds"}
    groups = []
    if m.get("uci"):
        groups.append(("UCI, 35 real people (same two positions)", m["uci"]["strategies"], "#455a64"))
    n = len(m["cohort"]["users"])
    groups.append((f"cohort of {n} (S01 + {n - 1} simulated)", m["cohort"]["strategies"], "#90a4ae"))
    w = 0.38
    for gi, (gname, st, color) in enumerate(groups):
        xs, mean, lo, hi = [], [], [], []
        for ki, k in enumerate(keys):
            if k not in st:
                continue
            xs.append(ki + (gi - (len(groups) - 1) / 2) * w)
            mean.append(st[k]["mean"] * 100)
            lo.append((st[k]["mean"] - st[k]["p10"]) * 100)
            hi.append((st[k]["p90"] - st[k]["mean"]) * 100)
        ax.bar(xs, mean, w, color=color, label=gname, yerr=[lo, hi], capsize=2, error_kw={"lw": 0.8})
        for x_, v in zip(xs, mean):
            ax.text(x_, 41, f"{v:.0f}", ha="center", fontsize=7, color="white")
    s1 = m["cohort"]["s01_as_new_user"]
    xs = [ki + (len(groups) - 1) / 2 * w for ki, k in enumerate(keys) if k in s1]
    ax.plot(xs, [s1[k] * 100 for k in keys if k in s1], "D", color="#00695c", ms=6, label="S01 (measured) as the new user")
    ax.set_xticks(range(len(keys)), [f"{k}\n{short[k]}" for k in keys], fontsize=8)
    ax.set_ylim(40, 108)
    ax.set_ylabel("new-user accuracy % (bars: 10th–90th percentile)")
    ax.legend(fontsize=8, frameon=False, loc="upper left", ncol=1)
    ax.set_title("(c) New user: calibrate or not, and how (1 round = 3 s per gesture)", fontsize=10, loc="left")

    # (d) sensitivity
    ax = fig.add_subplot(gs[1, 1])
    sens = m["sensitivity"]
    sp = sens["spread"]
    for k, color in (("A", "#c62828"), ("D", "#1565c0"), ("E", "#2e7d32")):
        mean = np.array([v["mean"] for v in sens[k]]) * 100
        p10 = np.array([v["p10"] for v in sens[k]]) * 100
        ax.plot(sp, mean, "o-", color=color, label=f"{k} {STRATEGY_EN[k]}")
        ax.fill_between(sp, p10, mean, color=color, alpha=0.10)
        if m.get("uci"):
            ax.plot(1.0, m["uci"]["strategies"][k]["mean"] * 100, "*", color=color, ms=13, mec="black", mew=0.5)
    good = np.array([v["mean"] for v in sens["A_good_contact"]]) * 100
    ax.plot(sp, good, "o--", color="#c62828", mfc="white", label="A, but good contact for everyone (e.g. gel electrodes)")
    ax.axvline(1.0, color="#999", ls=":", lw=0.8)
    ax.text(1.03, 99, "1 = spread measured in UCI (35 people)", fontsize=8, color="#666")
    ax.set_xlabel("between-person physiological spread (× UCI)")
    ax.set_ylabel(f"new-user accuracy %\n({sens['n_users']} simulated users per point; shade to 10th percentile)")
    ax.set_ylim(40, 102)
    ax.legend(fontsize=8, frameon=False, loc="lower left")
    ax.set_title("(d) Simulation sensitivity (★ = real UCI value)", fontsize=10, loc="left")
    fig.suptitle("Across users: real UCI data and users simulated from S01 (simulated users test the workflow; they are not participants)", fontsize=13, y=0.995)
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)


# ----------------------------------------------------------------------------- report
def write_report(m: dict, path: Path) -> None:
    s = m["s01"]
    q = s["quality"]
    e = s["experiments"]
    b = e["baseline"]
    lines = [
        "# G 任务 · 自制双通道设备：实测 S01、UCI 两位置对照与仿真用户",
        "",
        f"实测 S01（干电极、左前臂）5 轮 × 4 个动作，留一轮交叉验证准确率 **{b['accuracy'] * 100:.1f}%**，"
        f"macro-F1 {b['macro_f1']:.3f}。仿真用户由 S01 生成，只用于检验跨用户流程，不是实测参与者。",
        "",
        "## 数据",
        "",
        f"- 实测：`{m['s01']['recording']}`，{q['duration_s']} s、{q['samples']:,} 个样本，丢样 {q['lost_samples']}，"
        f"CRC 错误 {q['link_crc_errors']}，坏帧样本 {q['bad_frame_share'] * 100:.2f}%（第 "
        + "、".join(f"{a}" if a == b else f"{a}–{b}" for a, b in q["bad_frame_seconds"]) + " 秒，均在伸腕前后）。",
        f"- 静息 RMS：CH1 {q['rest_rms_uv'][0]:.1f} µV，CH2 {q['rest_rms_uv'][1]:.1f} µV；CH1 有心电串扰，"
        f"心率约 {q['ecg']['heart_rate_bpm']:.0f} 次/分。",
        f"- UCI：{m['uci']['n_subjects']} 名真实受试者，只取 0° 与 135° 两个位置。" if m.get("uci") else "- UCI：未找到数据，跳过。",
        f"- 仿真：{len(m['cohort']['users']) - 1} 名 SIMxx，种子 {m['cohort']['seed']}，参数见 `simulate_users.py`。",
        "",
        "## 实测 S01",
        "",
        "| 动作 | 窗口数 | 召回率 |",
        "| --- | ---: | ---: |",
    ]
    for n in NAMES:
        lines.append(f"| {n} | {e['windows_per_class'][n]} | {b['recall'][n] * 100:.1f}% |")
    lines += ["", "| 对照（探索性） | 准确率 |", "| --- | ---: |"]
    for k, v in e["channels"].items():
        lines.append(f"| 通道：{k} | {v * 100:.1f}% |")
    for k, v in e["features"].items():
        lines.append(f"| 特征：{k} | {v * 100:.1f}% |")
    for k, v in e["models"].items():
        lines.append(f"| 模型：{k} | {v['accuracy'] * 100:.1f}% |")
    lines += ["", "![S01 实测信号](s01_signals.png)", "", "![S01 实测结果](s01_results.png)", "",
              "## 跨用户（UCI 真实 + 仿真）", "", "| 策略 | 说明 | UCI 平均 | 6 人平均（S01 + 5 名仿真） | S01 作为新用户 |",
              "| --- | --- | ---: | ---: | ---: |"]
    for k, (name, desc) in STRATEGIES.items():
        u = f"{m['uci']['strategies'][k]['mean'] * 100:.1f}%" if m.get("uci") and k in m["uci"]["strategies"] else "—"
        c = f"{m['cohort']['strategies'][k]['mean'] * 100:.1f}%" if k in m["cohort"]["strategies"] else "—"
        s1 = f"{m['cohort']['s01_as_new_user'][k] * 100:.1f}%" if k in m["cohort"]["s01_as_new_user"] else "—"
        lines.append(f"| {k} {name} | {desc} | {u} | {c} | {s1} |")
    chk = m["simulator_check"]
    lines += ["", f"仿真器校验：只用 S01 自身参数（人间差异为 0、接触同 S01）生成 {chk['n']} 次，留一轮准确率 "
                  f"{chk['mean'] * 100:.1f}% ± {chk['sd'] * 100:.1f}%，实测 {chk['real'] * 100:.1f}%。"]
    sens = m["sensitivity"]
    lines += ["", f"敏感性：同一批 {sens['n_users']} 名仿真用户，个人生理差异按 UCI 实测值的倍数放大（平均准确率）。", "",
              "| 倍数 | A 直接用 | A（所有人接触良好） | D 仅本人 1 轮 | E 共享协方差 |",
              "| ---: | ---: | ---: | ---: | ---: |"]
    for i, sp in enumerate(sens["spread"]):
        lines.append(f"| {sp:g} | {sens['A'][i]['mean'] * 100:.1f}% | {sens['A_good_contact'][i]['mean'] * 100:.1f}% | "
                     f"{sens['D'][i]['mean'] * 100:.1f}% | {sens['E'][i]['mean'] * 100:.1f}% |")
    lines += ["", "![跨用户](cohort.png)", ""]
    path.write_text("\n".join(lines), "utf-8")


# ----------------------------------------------------------------------------- main
def main() -> int:
    t0 = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    rec = load_recording(SU.S01)
    source = str(SU.S01.relative_to(REPO)).replace("\\", "/")
    profile = SU.estimate_profile(rec, source)
    m = {"s01": {"recording": source}}
    m["s01"]["quality"] = s01_quality(rec, profile)
    m["s01"]["experiments"] = s01_experiments(rec)
    print(f"S01 done ({time.time() - t0:.0f}s): acc {m['s01']['experiments']['baseline']['accuracy']:.4f}")
    m["profile"] = {"amp_uv": profile.amp.round(1).tolist(), "noise_rms_uv": profile.noise_rms.round(2).tolist(),
                    "round_sd": round(profile.round_sd, 3), "within_cv": round(profile.within_cv, 3),
                    "onset_s": np.round(profile.onset_s, 2).tolist(), "artefact_rate": profile.artefact_rate,
                    "sigma_gain": SU.SIGMA_GAIN, "sigma_pattern": SU.SIGMA_PATTERN,
                    "crosstalk_max": SU.CROSSTALK_MAX, "sigma_freq": SU.SIGMA_FREQ,
                    "contact": {k: {"p": v[0], "template": "S01 CH" + str(v[1] + 1), "scale": v[2]}
                                for k, v in SU.CONTACT.items()}}

    users_uci, levels = uci_users()
    if users_uci:
        st = strategies(users_uci, ("A", "B", "C", "D", "E"))
        m["uci"] = {"n_subjects": len(users_uci), "variability": uci_variability(levels),
                    "strategies": {k: summary(v) for k, v in st.items()},
                    "per_subject": {k: np.round(v, 4).tolist() for k, v in st.items()}}
        print(f"UCI done ({time.time() - t0:.0f}s): " + ", ".join(f"{k} {v['mean']:.3f}" for k, v in m["uci"]["strategies"].items()))

    # simulator check: S01's own parameters, no between-user spread
    like = {"contact": ["poor", "good"], "noise_scale": [1.0, 1.0]}
    chk = [GE.evaluate(SU.simulate_user(profile, "CHECK", 7000 + i, spread=0.0, fixed=like))["accuracy"] for i in range(10)]
    m["simulator_check"] = {"real": m["s01"]["experiments"]["baseline"]["accuracy"], "mean": float(np.mean(chk)),
                            "sd": float(np.std(chk, ddof=1)), "values": np.round(chk, 4).tolist(), "n": len(chk)}

    sims = SU.cohort(profile)
    people = [device_user(rec)] + [device_user(s) for s in sims]
    st = strategies(people)
    zh = {"good": "好", "fair": "中", "poor": "差"}
    users = [{"id": "S01", "synthetic": False, "contact_zh": ["差", "好"], "within_loro": st["F"][0]}]
    for s, acc in zip(sims, st["F"][1:]):
        u = s["meta"]["simulation"]["user"]
        users.append({"id": s["meta"]["subject_id"], "synthetic": True, "contact": u["contact"],
                      "contact_zh": [zh[c] for c in u["contact"]], "gain": u["gain"], "within_loro": acc})
    sim_only = {k: summary(v[1:]) for k, v in st.items()}
    same = [u for u in users[1:] if u["contact"] == ["poor", "good"]]
    example = (same or sorted(users[1:], key=lambda u: u["within_loro"]))[len(same or users[1:]) // 2]["id"]
    m["cohort"] = {"seed": SU.SEED, "users": users, "example_user": example,
                   "strategies": {k: summary(v) for k, v in st.items()},
                   "strategies_simulated_only": sim_only,
                   "s01_as_new_user": {k: v[0] for k, v in st.items()},
                   "per_user": {k: np.round(v, 4).tolist() for k, v in st.items()}}
    print(f"cohort done ({time.time() - t0:.0f}s): " + ", ".join(f"{k} {v['mean']:.3f}" for k, v in m["cohort"]["strategies"].items()))

    # same 20 simulated users at every level (common random numbers), only the spread changes
    sens = {"spread": [0.0, 0.5, 1.0, 1.5, 2.0], "n_users": 20, "seed": SU.SEED + 100}
    for contact, suffix in ((None, ""), (["good", "good"], "_good_contact")):
        for k in ("A", "D", "E"):
            sens[k + suffix] = []
        for spread in sens["spread"]:
            group = [device_user(s) for s in SU.cohort(profile, sens["n_users"], sens["seed"], spread, contact)]
            res = strategies(group, ("A", "D", "E"))
            for k in ("A", "D", "E"):
                sens[k + suffix].append(summary(res[k]))
    m["sensitivity"] = sens
    print(f"sensitivity done ({time.time() - t0:.0f}s)")

    plot_s01_signals(rec, m["s01"]["quality"], profile, OUT / "s01_signals.png")
    plot_s01_results(m["s01"]["experiments"], OUT / "s01_results.png")
    plot_cohort(rec, sims, m, OUT / "cohort.png")
    m["s01"]["experiments"].pop("scatter")
    write_report(m, OUT / "report.md")
    (OUT / "metrics.json").write_text(json.dumps(m, ensure_ascii=False, indent=1), "utf-8")
    print(f"written to {OUT.relative_to(REPO)} ({time.time() - t0:.0f}s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
