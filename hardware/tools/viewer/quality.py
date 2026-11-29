"""Post-recording quality checks (collection guide section 5; Zenodo reference values from
hardware/docs/实施计划-硬件与Zenodo数据结合.md, "Zenodo 官方信息核对" and 5.3).

All functions take the dict returned by recording.load_recording(). CH1 (long head) is the
channel that corresponds to the single Zenodo biceps channel, so pass/fail uses CH1; CH2 is
reported for information.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import signal

try:
    from . import dsp
except ImportError:  # pragma: no cover
    import dsp

PASS, WARN, FAIL, INFO = "pass", "warn", "fail", "info"


@dataclass
class Check:
    name: str
    value: str
    status: str
    criterion: str


def _bandpass(rec: dict) -> np.ndarray:
    x = np.nan_to_num(rec["uv"].astype(float))
    return signal.sosfiltfilt(dsp.design_sos(rec["fs"], notch=True), x, axis=0) if len(x) > 30 else x


def _event_index(rec: dict, name: str) -> int | None:
    """Position (row in emg arrays) of the first event with this name."""
    for e in rec["events"]:
        if e["event"] == name:
            idx = int(e["sample_index"])
            return int(np.searchsorted(rec["sample_index"], idx))
    return None


def moving_rms(x: np.ndarray, fs: float, win_s: float = 0.5) -> np.ndarray:
    w = max(1, int(win_s * fs))
    k = np.ones(w) / w
    return np.sqrt(np.column_stack([np.convolve(x[:, c] ** 2, k, mode="same") for c in range(x.shape[1])]))


# ----------------------------------------------------------------------------- rest
def rest_check(rec: dict) -> tuple[list[Check], dict]:
    fs = rec["fs"]
    y = _bandpass(rec)
    n = len(y)
    y = y[int(min(2 * fs, n // 4)):]  # skip the filter start-up
    rms = dsp.rms(y)
    # mains share on the high-passed (not notched) signal
    hp = signal.sosfiltfilt(signal.butter(4, 20, "highpass", fs=fs, output="sos"), np.nan_to_num(rec["uv"]), axis=0)
    f, p = signal.welch(hp, fs=fs, nperseg=min(len(hp), 2048), axis=0)
    band = (f >= 20) & (f <= 450)
    mains = (f >= 48) & (f <= 52)
    ratio = p[mains].sum(axis=0) / p[band].sum(axis=0)
    checks = [
        Check("静息噪声 CH1", f"{rms[0]:.1f} µV（CH2 {rms[1]:.1f}）",
              PASS if rms[0] < 15 else WARN if rms[0] < 30 else FAIL, "< 15 µV 合格；15–30 µV 偏大"),
        Check("工频 50 Hz 占比 CH1", f"{ratio[0] * 100:.1f} %（CH2 {ratio[1] * 100:.1f} %）",
              PASS if ratio[0] <= 0.10 else WARN if ratio[0] <= 0.30 else FAIL, "≤ 10 %"),
        _lead_off_check(rec["flags"]),
    ]
    return checks, {"rest_rms_uv": rms.tolist(), "rest_mains_ratio": ratio.tolist()}


# ----------------------------------------------------------------------------- MVC
def mvc_reference(rec: dict) -> tuple[list[Check], dict]:
    """MVC reference = largest 0.5 s moving RMS (20-450 Hz) during the three 'go' windows."""
    fs = rec["fs"]
    r = moving_rms(_bandpass(rec), fs)
    peaks = []
    for k in (1, 2, 3):
        a, b = _event_index(rec, f"mvc_go_{k}"), _event_index(rec, f"mvc_relax_{k}")
        if a is not None and b is not None and b > a:
            peaks.append(r[a:b].max(axis=0))
    if not peaks:  # no events: whole recording
        peaks = [r.max(axis=0)]
    peaks = np.array(peaks)
    ref = peaks.max(axis=0)
    spread = peaks[:, 0].min() / peaks[:, 0].max() if len(peaks) > 1 else 1.0
    checks = [
        Check("MVC 参考值 CH1", f"{ref[0]:.0f} µV（CH2 {ref[1]:.0f}）", PASS if ref[0] > 50 else FAIL,
              "> 50 µV（过小说明电极接触差或没用力）"),
        Check("三次 MVC 一致性", " / ".join(f"{v:.0f}" for v in peaks[:, 0]) + " µV",
              PASS if spread >= 0.8 else WARN, "最小值 ≥ 最大值的 80 %（否则建议重做）"),
        _lead_off_check(rec["flags"]),
    ]
    return checks, {"mvc_ref_uv": ref.tolist(), "mvc_peaks_uv": peaks.tolist()}


# ----------------------------------------------------------------------------- trial
def rep_period(y: np.ndarray, fs: float) -> float:
    """Dominant repetition period (s) from the autocorrelation of the EMG envelope."""
    env = signal.sosfiltfilt(signal.butter(2, 3, fs=fs, output="sos"), np.abs(y))
    step = max(1, int(fs // 100))
    e = env[::step] - env[::step].mean()
    ac = np.correlate(e, e, "full")[len(e) - 1:]
    lag = np.arange(len(ac)) * step / fs
    m = (lag > 1) & (lag < 8)
    return float(lag[m][np.argmax(ac[m])]) if m.any() else float("nan")


def mdf(y: np.ndarray, fs: float) -> np.ndarray:
    f, p = dsp.spectrum(y, fs)
    return dsp.mean_median_frequency(f, p)[1]


def trial_check(rec: dict, mvc_ref_uv: list[float] | None, expected_period_s: float = 4.0,
                zenodo: bool = True, ratings_required: bool = True) -> tuple[list[Check], dict]:
    """zenodo=False (own protocols): Zenodo ranges are reported as info only; the repetition
    period is checked against expected_period_s (two metronome beats) +/- 10 %."""
    fs = rec["fs"]
    ref = PASS if zenodo else INFO  # status used when a Zenodo-range check passes
    y = _bandpass(rec)
    a = _event_index(rec, "exercise_start")
    b = _event_index(rec, "exercise_end")
    checks: list[Check] = []
    if a is None or b is None or b - a < 30 * fs:
        return [Check("动作段", "缺少 exercise_start / exercise_end 或不足 30 s", FAIL, "完整的动作段")], {}
    ex = y[a:b]
    dur = (b - a) / fs
    t_start = int(rec["sample_index"][a])
    ratings = [(int(r["sample_index"]), int(r["label"])) for r in rec["ratings"]]
    t1 = next(((i - t_start) / fs for i, lab in ratings if lab >= 1), None)
    t2 = next(((i - t_start) / fs for i, lab in ratings if lab >= 2), None)
    labels = [lab for _, lab in ratings]
    period = rep_period(ex[: int(60 * fs), 0], fs)
    w12 = int(12 * fs)
    mdf0, mdf1 = mdf(ex[:w12], fs), mdf(ex[-w12:], fs)
    rms30 = dsp.rms(ex[: int(30 * fs)])
    lost = int(rec["meta"].get("lost_samples", 0))

    checks.append(Check("丢失样本", str(lost), PASS if lost == 0 else WARN if lost <= 10 else FAIL, "0"))
    checks.append(_lead_off_check(rec["flags"][a:b]))
    checks.append(Check("动作时长", f"{dur:.0f} s", (PASS if 180 <= dur <= 480 else WARN) if zenodo else INFO,
                        "180–480 s（Zenodo 177–491 s）"))
    if ratings_required:
        ok_labels = labels == sorted(labels) and 2 in labels
        checks.append(Check("疲劳评分", " → ".join(["0"] + [str(v) for v in labels]),
                            PASS if ok_labels and 1 in labels else WARN if ok_labels else FAIL,
                            "只升不降，出现过 1 和 2"))
    if t1 is not None:
        checks.append(Check("首次评 1 / 总时长", f"{t1 / dur:.2f}（{t1:.0f} s）",
                            ref if 0.24 <= t1 / dur <= 0.40 else INFO, "Zenodo 四分位距 0.24–0.40"))
    if t2 is not None:
        checks.append(Check("首次评 2 / 总时长", f"{t2 / dur:.2f}（{t2:.0f} s）",
                            ref if 0.48 <= t2 / dur <= 0.68 else INFO, "Zenodo 四分位距 0.48–0.68"))
        checks.append(Check("评 2 之后的时长", f"{dur - t2:.0f} s", PASS if dur - t2 >= 20 else WARN,
                            "≥ 20 s（Zenodo 中位数 94 s）"))
    lo, hi = 0.9 * expected_period_s, 1.1 * expected_period_s
    checks.append(Check("重复周期 CH1", f"{period:.2f} s", PASS if lo <= period <= hi else WARN,
                        f"{lo:.1f}–{hi:.1f} s（节拍 {120 / expected_period_s:.0f} bpm"
                        + ("，Zenodo 3.9–4.0 s）" if zenodo else "）")))
    pct = None
    if mvc_ref_uv:
        pct = rms30 / np.asarray(mvc_ref_uv) * 100
        checks.append(Check("负荷：前 30 s RMS / MVC（CH1）", f"{pct[0]:.0f} %（CH2 {pct[1]:.0f} %）",
                            (PASS if 10 <= pct[0] <= 25 else WARN if 5 <= pct[0] <= 50 else FAIL) if zenodo else INFO,
                            "10–25 % 最好；5–50 % 可接受（Zenodo 中位数约 15 %）"))
    else:
        checks.append(Check("负荷 %MVC", "没有 MVC 参考值", WARN if zenodo else INFO, "先做 MVC"))
    checks.append(Check("起始 MDF CH1", f"{mdf0[0]:.0f} Hz（CH2 {mdf0[1]:.0f}）",
                        PASS if 50 <= mdf0[0] <= 120 else WARN, "50–120 Hz（Zenodo 50–111 Hz）"))
    drop = (mdf1[0] - mdf0[0]) / mdf0[0] * 100
    checks.append(Check("MDF 变化（末 12 s vs 前 12 s）", f"{drop:+.0f} %（CH2 {(mdf1[1] - mdf0[1]) / mdf0[1] * 100:+.0f} %）",
                        INFO, "Zenodo 中位数约 −15 %"))
    summary = {
        "exercise_s": dur, "first_rating1_s": t1, "first_rating2_s": t2, "rep_period_s": period,
        "pct_mvc_first30s": None if pct is None else pct.tolist(), "mdf_start_hz": mdf0.tolist(),
        "mdf_end_hz": mdf1.tolist(), "lost_samples": lost,
    }
    return checks, summary


def _lead_off_check(flags: np.ndarray) -> Check:
    off = int(np.count_nonzero(np.asarray(flags) & 0x1F))
    share = off / max(1, len(flags)) * 100
    return Check("导联脱落", f"{share:.1f} % 的样本", PASS if off == 0 else WARN if share < 1 else FAIL, "0")


def overall(checks: list[Check]) -> str:
    states = {c.status for c in checks}
    return FAIL if FAIL in states else WARN if WARN in states else PASS
