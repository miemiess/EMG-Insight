"""Labels and a quick evaluation for guided gesture recordings.

The guided gesture mode (gesture_guide.py) writes events
    round_start:<r>, gesture_start:<name>, gesture_end:<name>
around every held gesture. Gesture codes follow UCI EMG for Gestures:
    1 rest, 2 fist, 3 wrist flexion, 4 wrist extension (0 = not labelled: prompts, relax pauses)

evaluate() is the same pipeline as hardware/tools/placement/uci_two_channel_placement.py:
20-450 Hz band-pass + 50 Hz notch, 200 ms windows with 50 ms step, log RMS / MAV / WL per
channel, standardise + LDA. It uses leave-one-round-out cross-validation, so every test window
comes from a repetition the model has not seen.
"""
from __future__ import annotations

import numpy as np
from scipy import signal
from sklearn.discriminant_analysis import LinearDiscriminantAnalysis
from sklearn.metrics import confusion_matrix, f1_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

try:
    from . import dsp
except ImportError:  # pragma: no cover
    import dsp

GESTURES = [  # (code, key, Chinese name, instruction)
    (1, "rest", "静息", "手和前臂完全放松"),
    (2, "fist", "握拳", "用力握紧拳头，手腕不动"),
    (3, "flexion", "屈腕", "手掌向前臂内侧勾，手指放松"),
    (4, "extension", "伸腕", "手背向上翘，手指放松"),
]
CODE = {key: code for code, key, _, _ in GESTURES}
NAME = {code: name for code, _, name, _ in GESTURES}


def labels_from_events(rec: dict) -> tuple[np.ndarray, np.ndarray]:
    """Per-sample gesture code (0 = unlabelled) and round number (0 = none)."""
    idx = rec["sample_index"]
    labels = np.zeros(len(idx), dtype=np.int64)
    rounds = np.zeros(len(idx), dtype=np.int64)
    current_round, open_gesture = 0, None
    for e in rec["events"]:
        name, i = e["event"], int(e["sample_index"])
        pos = int(np.searchsorted(idx, i))
        if name.startswith("round_start:"):
            current_round = int(name.split(":")[1])
        elif name.startswith("gesture_start:"):
            open_gesture = (name.split(":")[1], pos)
        elif name.startswith("gesture_end:") and open_gesture and open_gesture[0] == name.split(":")[1]:
            code = CODE.get(open_gesture[0])
            if code:
                labels[open_gesture[1]:pos] = code
                rounds[open_gesture[1]:pos] = current_round
            open_gesture = None
    return labels, rounds


def _features(windows: np.ndarray) -> np.ndarray:
    rms = np.sqrt(np.mean(windows ** 2, axis=1))
    mav = np.mean(np.abs(windows), axis=1)
    wl = np.sum(np.abs(np.diff(windows, axis=1)), axis=1)
    return np.log(np.stack((rms, mav, wl), axis=2).reshape(len(windows), -1) + 1e-9)


def windows(rec: dict, window_s: float = 0.2, step_s: float = 0.05, trim_s: float = 0.5):
    """Feature matrix, labels and rounds of windows lying fully inside one held gesture.

    trim_s is dropped at both ends of each hold (reaction time and relaxing)."""
    fs = rec["fs"]
    x = signal.sosfiltfilt(dsp.design_sos(fs), np.nan_to_num(rec["uv"].astype(float)), axis=0)
    labels, rounds = labels_from_events(rec)
    w, step, trim = int(window_s * fs), int(step_s * fs), int(trim_s * fs)
    X, y, r = [], [], []
    change = np.flatnonzero(np.diff(np.r_[0, labels, 0]) != 0)
    for a, b in zip(change[:-1], change[1:]):
        if labels[a] == 0:
            continue
        a2, b2 = a + trim, b - trim
        for s in range(a2, b2 - w + 1, step):
            X.append(x[s:s + w])
            y.append(labels[a])
            r.append(rounds[a])
    if not X:
        return np.empty((0, 6)), np.empty(0, int), np.empty(0, int)
    return _features(np.array(X)), np.array(y), np.array(r)


def evaluate(rec: dict) -> dict:
    """Leave-one-round-out accuracy of the 4-gesture LDA, plus channel activity per gesture."""
    X, y, r = windows(rec)
    codes = [c for c, *_ in GESTURES]
    result = {"n_windows": int(len(y)), "rounds": sorted(set(int(v) for v in r))}
    fs = rec["fs"]
    x = signal.sosfiltfilt(dsp.design_sos(fs), np.nan_to_num(rec["uv"].astype(float)), axis=0)
    labels, _ = labels_from_events(rec)
    rest_rms = dsp.rms(x[labels == 1]) if np.any(labels == 1) else np.array([np.nan, np.nan])
    result["activity_x_rest"] = {NAME[c]: (dsp.rms(x[labels == c]) / rest_rms).round(1).tolist()
                                 for c in codes if np.any(labels == c)}
    result["rest_rms_uv"] = np.round(rest_rms, 1).tolist()
    if len(result["rounds"]) < 2 or set(y) != set(codes):
        result["error"] = "至少需要 2 轮、每轮包含全部 4 个手势"
        return result
    pred = np.zeros_like(y)
    for k in result["rounds"]:
        test = r == k
        model = make_pipeline(StandardScaler(), LinearDiscriminantAnalysis()).fit(X[~test], y[~test])
        pred[test] = model.predict(X[test])
    cm = confusion_matrix(y, pred, labels=codes)
    result.update(
        accuracy=float(np.mean(pred == y)),
        macro_f1=float(f1_score(y, pred, average="macro")),
        recall={NAME[c]: float(cm[i, i] / cm[i].sum()) for i, c in enumerate(codes)},
        confusion=cm.tolist(),
        labels=[NAME[c] for c in codes],
    )
    return result


def verdict(result: dict) -> tuple[str, str]:
    """(status, advice) with status pass / warn / fail."""
    if "accuracy" not in result:
        return "fail", result.get("error", "无法评估")
    acc = result["accuracy"]
    if acc >= 0.85:
        return "pass", "4 个手势分得开，可以进入演示。"
    worst = min(result["recall"], key=result["recall"].get)
    hint = {"握拳": "握拳时要求用力握紧；或把握拳换成更容易区分的动作",
            "屈腕": "CH1 往小指侧挪 1–2 cm，屈腕时幅度做足",
            "伸腕": "CH2 往拇指侧或背侧中线挪 1–2 cm，伸腕时幅度做足",
            "静息": "静息时彻底放松；检查导电膏和绷带，降低噪声"}[worst]
    if acc >= 0.70:
        return "warn", f"勉强可用，最弱的是“{worst}”（召回 {result['recall'][worst] * 100:.0f} %）：{hint}，然后再录一组。"
    return "fail", f"分不开，最弱的是“{worst}”：{hint}；也检查两块板是否贴反、导联是否全绿。"
