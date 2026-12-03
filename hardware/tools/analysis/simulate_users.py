"""Simulated users for the two-channel forearm gesture protocol, derived from one real recording.

Why: so far only one volunteer (S01) has been recorded with the device. To see how the
pipeline behaves when people differ (a model trained on other people, a short personal
calibration) before more volunteers are recorded, users are resynthesised from S01.

The output is SIMULATED data. Every user is named SIMxx, meta.json and session.json carry
"synthetic": true and the generation parameters, and the files go to
data/interim/AD1292_simulated/, never next to the measured recordings in data/raw/AD1292/.
Report them as simulation, never as measured participants. No demographic data are invented.

Signal model (surface EMG as zero-mean Gaussian noise whose variance follows muscle
activation, Hogan & Mann 1980):

    raw_c(t) = g_c * sum_k M_ck * sum_gesture a_gk(t) n_gk(t)
               + noise_c(t) + artefacts + electrode offset + drift + mains hum

  n_gk      unit-variance Gaussian carrier with the EMG spectrum S01 showed for that gesture
            (rest spectrum subtracted, clean channel); frequency axis scaled per user
  a_gk(t)   S01 amplitude of gesture g at channel k (noise floor removed) x user pattern
            factor x round factor x hold envelope (reaction delay, ramps, slow fluctuation)
  M, g_c    electrode cross-talk and channel gain (skin, subcutaneous fat)
  noise_c   contact noise with S01's rest spectra after the analysis filter: good / fair
            contact shaped like S01 CH2 (3.3 uV), poor contact like S01 CH1 (59 uV, its ECG
            cross-talk included)
  artefacts motion transients at the start of wrist extension, as seen in 2 of S01's 5

Between-user spread of the pattern and the channel gain (log-normal SDs) was measured on the
35 real UCI subjects at the same two electrode positions (0 deg palmar flexors, 135 deg
dorsal-radial extensors; device_experiments.py recomputes it into results/hardware/metrics.json).
Within-user spread (round to round, within a hold, reaction times) comes from S01 itself.

Run from the repository root:
    .venv\\Scripts\\python hardware\\tools\\analysis\\simulate_users.py
Writes data/interim/AD1292_simulated/SIM01..SIM09/session_sim_1/{session.json, gestures_1/}
in the format of hardware/tools/viewer/recording.py (read with recording.load_recording).
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from scipy import signal

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "hardware" / "tools" / "viewer"))
import dsp  # noqa: E402
import gesture_eval as GE  # noqa: E402
from recording import load_recording  # noqa: E402

S01 = REPO / "data" / "raw" / "AD1292" / "S01" / "session_20261203_4" / "gestures_1"
OUT = REPO / "data" / "interim" / "AD1292_simulated"
SEED = 2026
N_USERS = 9

# Between-user spread, SD of the natural log, measured on UCI (35 subjects, 0 + 135 deg).
SIGMA_GAIN = 0.48        # channel gain: mean active level per channel
SIGMA_PATTERN = 0.47     # gesture x channel pattern after removing the channel gain
CROSSTALK_MAX = 0.25     # extra cross-talk from an electrode shift, uniform 0..max per direction
SIGMA_FREQ = 0.08        # EMG spectrum shift (conduction velocity, fat), log SD
CONTACT = {              # category: (probability, noise template channel, scale range vs S01)
    "good": (0.55, 1, (0.7, 1.8)),
    "fair": (0.30, 1, (2.5, 7.0)),
    "poor": (0.15, 0, (0.7, 1.2)),
}

# Protocol of the guided gesture mode (gesture_guide.py): start rest, then per round and
# gesture: prep 2 s -> hold -> relax.
START_S, PREP_S, HOLD_S, RELAX_S, ROUNDS = 3.0, 2.0, 3.0, 3.0, 5

KEYS = [key for _, key, _, _ in GE.GESTURES]            # rest, fist, flexion, extension
CLEAN = 1                                                # S01 CH2: good contact
BAND = (20.0, 450.0)


def _smoothstep(u: np.ndarray) -> np.ndarray:
    u = np.clip(u, 0.0, 1.0)
    return 0.5 - 0.5 * np.cos(np.pi * u)


def _holds(labels: np.ndarray, rounds: np.ndarray) -> list[tuple[int, int, int, int]]:
    """(gesture code, round, first sample, end sample) of every labelled hold."""
    change = np.flatnonzero(np.diff(np.r_[0, labels, 0]) != 0)
    return [(int(labels[a]), int(rounds[a]), int(a), int(b))
            for a, b in zip(change[:-1], change[1:]) if labels[a]]


def _clean_blocks(x: np.ndarray, a: int, b: int, fs: float, trim_s: float = 0.5,
                  block_s: float = 0.1, k: float = 4.0) -> tuple[np.ndarray, int]:
    """Samples of one hold without its ends and without artefact blocks.

    A 100 ms block is an artefact when its RMS on either channel exceeds k x the hold's median.
    Returns (n_samples x channels, number of artefact blocks)."""
    trim, n = int(trim_s * fs), int(block_s * fs)
    seg = x[a + trim:b - trim]
    m = len(seg) // n
    blocks = seg[:m * n].reshape(m, n, x.shape[1])
    r = np.sqrt((blocks ** 2).mean(axis=1))
    ok = np.all(r <= k * np.median(r, axis=0), axis=1)
    return blocks[ok].reshape(-1, x.shape[1]), int((~ok).sum())


@dataclass
class Profile:
    """What the simulation takes from the real recording."""
    fs: float
    meta: dict
    amp: np.ndarray            # (4 gestures, 2 ch) EMG RMS with the noise floor removed, uV
    noise_rms: np.ndarray      # (2,) rest RMS per channel, uV, analysis filter (20-450 Hz + notches)
    f: np.ndarray              # frequency grid of the spectra (analysis filter applied)
    emg_psd: np.ndarray        # (4, nf) EMG spectrum per gesture, clean channel, sums to 1
    noise_psd: np.ndarray      # (2, nf) rest spectrum per channel, sums to 1
    round_sd: float            # SD of log hold amplitude across rounds (clean channel)
    within_cv: float           # coefficient of variation of the 100 ms envelope within a hold
    onset_s: list = field(default_factory=list)   # reaction delays after the cue, s
    artefact_rate: float = 0.0  # share of wrist-extension holds that start with a transient
    source: str = ""


def estimate_profile(rec: dict, source: str = "") -> Profile:
    fs = rec["fs"]
    uv = np.nan_to_num(rec["uv"].astype(float))
    x = signal.sosfiltfilt(dsp.design_sos(fs), uv, axis=0)                    # analysis filter
    labels, rounds = GE.labels_from_events(rec)
    holds = _holds(labels, rounds)

    clean = {}
    psd = {}
    artefact_holds = {}
    for code, r, a, b in holds:
        seg, n_art = _clean_blocks(x, a, b, fs)
        clean[(code, r)] = seg
        artefact_holds[(code, r)] = n_art > 0
        f, p = signal.welch(seg, fs=fs, nperseg=512, axis=0)
        psd.setdefault(code, []).append(p)
    rest = np.vstack([v for (c, _), v in clean.items() if c == 1])
    noise_rms = dsp.rms(rest)

    amp = np.zeros((4, 2))
    logs = []
    for code in (2, 3, 4):
        per_round = np.array([dsp.rms(v) for (c, _), v in clean.items() if c == code])   # rounds x ch
        power = np.mean(per_round ** 2, axis=0) - noise_rms ** 2
        amp[code - 1] = np.sqrt(np.maximum(power, (0.05 * noise_rms) ** 2))
        emg_round = np.sqrt(np.maximum(per_round[:, CLEAN] ** 2 - noise_rms[CLEAN] ** 2, 1e-6))
        logs.append(np.log(emg_round) - np.log(emg_round).mean())
    round_sd = float(np.std(np.concatenate(logs), ddof=1))

    band = (f >= BAND[0]) & (f <= BAND[1])
    p_rest = np.mean(psd[1], axis=0)                                           # (nf, ch)
    emg_psd = np.zeros((4, len(f)))
    for code in (2, 3, 4):
        s = np.maximum(np.mean(psd[code], axis=0)[:, CLEAN] - p_rest[:, CLEAN], 0.0)
        s = np.convolve(s, np.ones(5) / 5, mode="same") * band
        emg_psd[code - 1] = s / s.sum()
    noise_psd = (p_rest * band[:, None]).T
    noise_psd /= noise_psd.sum(axis=1, keepdims=True)

    # within-hold fluctuation and reaction delay, clean channel
    n = int(0.1 * fs)
    cvs, onsets = [], []
    env = np.sqrt(np.convolve(x[:, CLEAN] ** 2, np.ones(n) / n, mode="same"))
    for code, r, a, b in holds:
        if code == 1:
            continue
        seg = clean[(code, r)][:, CLEAN]
        m = len(seg) // n
        blk = np.sqrt((seg[:m * n].reshape(m, n) ** 2).mean(axis=1))
        cvs.append(blk.std() / blk.mean())
        level = np.median(blk)
        thr = noise_rms[CLEAN] + 0.5 * (level - noise_rms[CLEAN])
        lo = max(0, a - int(1.0 * fs))
        above = np.flatnonzero(env[lo:a + int(1.5 * fs)] > thr)
        if len(above):
            onsets.append((lo + above[0] - a) / fs)
    ext = [v for (c, _), v in artefact_holds.items() if c == 4]
    return Profile(fs=fs, meta=rec["meta"], amp=amp, noise_rms=noise_rms, f=f, emg_psd=emg_psd, noise_psd=noise_psd, round_sd=round_sd,
                   within_cv=float(np.median(cvs)), onset_s=[float(v) for v in onsets],
                   artefact_rate=float(np.mean(ext)) if ext else 0.0, source=source)


def _colored(rng: np.random.Generator, n: int, fs: float, f: np.ndarray, psd: np.ndarray,
             fscale: float = 1.0) -> np.ndarray:
    """Unit-variance Gaussian noise with the given spectrum shape (frequency axis x fscale)."""
    spec = np.fft.rfft(rng.standard_normal(n))
    fr = np.fft.rfftfreq(n, 1.0 / fs)
    y = np.fft.irfft(spec * np.sqrt(np.interp(fr / fscale, f, psd, left=0.0, right=0.0)), n)
    return y / y.std()


def _slow(rng: np.random.Generator, n: int, fs: float, cutoff: float) -> np.ndarray:
    """Unit-variance Gaussian noise low-passed at cutoff Hz."""
    sos = signal.butter(2, cutoff, fs=fs, output="sos")
    y = signal.sosfiltfilt(sos, rng.standard_normal(n))
    return y / y.std()


def schedule(rng: np.random.Generator, rounds: int = ROUNDS) -> tuple[list[tuple[float, str]], float]:
    """Cue events (time s, name) like the guided mode writes them, with timer jitter."""
    def jit() -> float:
        return float(rng.uniform(-0.02, 0.02))

    t, ev = START_S + jit(), [(0.0, "record_start")]
    for r in range(1, rounds + 1):
        ev.append((t, f"round_start:{r}"))
        for key in KEYS:
            t += PREP_S + jit()
            ev.append((t, f"gesture_start:{key}"))
            t += HOLD_S + jit()
            ev.append((t, f"gesture_end:{key}"))
            t += RELAX_S
    ev.append((t, "record_stop"))
    return ev, t


def draw_user(rng: np.random.Generator, spread: float = 1.0, contact_override: list | None = None) -> dict:
    """Between-user parameters. spread scales the physiological spread (1 = as measured on UCI).

    contact_override fixes the contact category per channel (e.g. both "good" = gel electrodes)
    while every other draw stays identical, so conditions can be compared user by user."""
    contact, scale = [], []
    names = list(CONTACT)
    for c in range(2):
        name = str(rng.choice(names, p=[CONTACT[k][0] for k in names]))
        u = rng.random()
        if contact_override:
            name = contact_override[c]
        lo, hi = CONTACT[name][2]
        contact.append(name)
        scale.append(float(lo + (hi - lo) * u))
    return {
        "gain": np.exp(rng.normal(0, SIGMA_GAIN * spread, 2)).round(3).tolist(),
        "pattern": np.exp(rng.normal(0, SIGMA_PATTERN * spread, (3, 2))).round(3).tolist(),
        "crosstalk": rng.uniform(0, CROSSTALK_MAX * spread, 2).round(3).tolist(),
        "freq_scale": float(np.exp(rng.normal(0, SIGMA_FREQ * spread)).round(3)),
        "contact": contact,
        "noise_scale": [round(v, 3) for v in scale],
        "offset_mv": rng.uniform(-40, 40, 2).round(2).tolist(),
        "hum_uv": rng.uniform(2, 20, 2).round(2).tolist(),
    }


def simulate_user(profile: Profile, user_id: str, seed: int, spread: float = 1.0,
                  rounds: int = ROUNDS, fixed: dict | None = None, contact: list | None = None) -> dict:
    """One simulated recording, as a dict like recording.load_recording() returns.

    fixed overrides drawn user parameters (e.g. S01's own contact for the simulator check);
    contact fixes the contact categories only (see draw_user)."""
    rng = np.random.default_rng(seed)
    fs = profile.fs
    p = draw_user(rng, spread, contact)
    p.update(fixed or {})
    ev, dur = schedule(rng, rounds)
    n = int(np.ceil((dur + 0.5) * fs))
    t = np.arange(n) / fs

    # gesture envelopes per channel
    env = {code: np.zeros((n, 2)) for code in (2, 3, 4)}
    fluct = 1.0 + profile.within_cv * _slow(rng, n, fs, 2.0)
    starts = {}
    for (ts, name) in ev:
        if name.startswith("gesture_start:"):
            starts[name.split(":")[1]] = ts
        elif name.startswith("gesture_end:"):
            key = name.split(":")[1]
            code = GE.CODE[key]
            if code == 1:
                continue
            on = starts[key] + float(rng.choice(profile.onset_s)) + rng.normal(0, 0.05) if profile.onset_s \
                else starts[key] + rng.uniform(0.15, 0.45)
            off = ts + rng.uniform(0.1, 0.35)
            ramp = rng.uniform(0.15, 0.3)
            shape = _smoothstep((t - on) / ramp) * (1.0 - _smoothstep((t - off) / ramp))
            level = np.exp(rng.normal(0, profile.round_sd))
            amp = profile.amp[code - 1] * np.asarray(p["pattern"][code - 2]) * level
            env[code] += shape[:, None] * amp[None, :]

    src = np.zeros((n, 2))
    for code in (2, 3, 4):
        for c in range(2):
            carrier = _colored(rng, n, fs, profile.f, profile.emg_psd[code - 1], p["freq_scale"])
            src[:, c] += env[code][:, c] * np.clip(fluct, 0.2, None) * carrier
    b12, b21 = p["crosstalk"]
    emg = np.column_stack([src[:, 0] + b12 * src[:, 1], src[:, 1] + b21 * src[:, 0]]) * np.asarray(p["gain"])

    noise = np.zeros((n, 2))
    for c in range(2):
        tmpl = CONTACT[p["contact"][c]][1]
        level = profile.noise_rms[tmpl] * p["noise_scale"][c]
        noise[:, c] = level * _colored(rng, n, fs, profile.f, profile.noise_psd[tmpl])

    art = np.zeros((n, 2))
    artefacts = 0
    for (ts, name) in ev:
        if name == "gesture_start:extension" and rng.random() < profile.artefact_rate:
            artefacts += 1
            t0 = ts + rng.uniform(0.0, 0.15)
            m = (t >= t0) & (t < t0 + 0.6)
            decay = np.exp(-(t[m] - t0) / 0.08)
            burst = rng.uniform(1000, 5000) * decay[:, None] * rng.standard_normal((m.sum(), 2))
            step = rng.uniform(-3000, 3000, 2)[None, :] * np.exp(-(t[m] - t0) / 0.5)[:, None]
            art[m] += burst + step

    drift = 50.0 * np.column_stack([_slow(rng, n, fs, 0.5), _slow(rng, n, fs, 0.5)])
    hum = np.outer(np.sin(2 * np.pi * 50 * t + rng.uniform(0, 2 * np.pi)), p["hum_uv"])
    hum += np.outer(np.sin(2 * np.pi * 150 * t + rng.uniform(0, 2 * np.pi)), np.asarray(p["hum_uv"]) / 3)
    uv = emg + noise + art + drift + hum + np.asarray(p["offset_mv"])[None, :] * 1000.0

    upc = float(profile.meta["uv_per_code"])
    codes = np.clip(np.round(uv / upc), -8388608, 8388607).astype(np.int32)
    first = int(rng.integers(100_000, 900_000))
    idx = first + np.arange(n, dtype=np.int64)
    events = [{"sample_index": str(first + min(int(round(ts * fs)), n - 1)), "t_s": f"{ts:.4f}", "event": name}
              for ts, name in ev]
    meta = {k: profile.meta[k] for k in ("fs_sps", "pga_gain", "vref_uv", "input", "lead_off_detection", "rld",
                                         "chip_id", "device_info", "columns", "uv_per_code", "flags_bits",
                                         "format_version", "gestures", "label_events", "placement")
            if k in profile.meta}
    meta.update({
        "subject_id": user_id,
        "recording": "gestures_1",
        "synthetic": True,
        "simulation": {
            "derived_from": profile.source,
            "generator": "hardware/tools/analysis/simulate_users.py",
            "seed": seed,
            "spread": spread,
            "user": p,
            "artefacts": artefacts,
            "note": "SIMULATED data, not a measured participant. No demographics.",
        },
        "protocol": "guided_gestures (simulated)",
        "rounds": rounds, "hold_s": HOLD_S, "relax_s": RELAX_S, "prep_s": PREP_S,
        "first_sample_index": first, "last_sample_index": int(idx[-1]), "samples": n,
        "lost_samples": 0, "duration_s": n / fs,
    })
    return {"fs": fs, "sample_index": idx, "t_s": t, "codes": codes, "uv": codes * upc,
            "flags": np.zeros(n, dtype=np.uint8), "events": events, "meta": meta}


def cohort(profile: Profile, n_users: int = N_USERS, seed: int = SEED, spread: float = 1.0,
           contact: list | None = None) -> list[dict]:
    seeds = np.random.SeedSequence(seed).generate_state(n_users)
    return [simulate_user(profile, f"SIM{i + 1:02d}", int(s), spread, contact=contact) for i, s in enumerate(seeds)]


def write_user(sim: dict, root: Path = OUT) -> Path:
    """Write one simulated user in the recording format; returns the recording folder."""
    meta = sim["meta"]
    session = Path(root) / meta["subject_id"] / "session_sim_1"
    folder = session / meta["recording"]
    folder.mkdir(parents=True, exist_ok=True)
    table = np.column_stack([sim["sample_index"], sim["codes"], sim["flags"]])
    np.savetxt(folder / "emg.csv", table, fmt="%d", delimiter=",", header="sample_index,ch1_code,ch2_code,flags",
               comments="")
    with open(folder / "events.csv", "w", newline="", encoding="utf-8") as f:
        f.write("sample_index,t_s,event\n")
        for e in sim["events"]:
            f.write(f"{e['sample_index']},{e['t_s']},{e['event']}\n")
    (folder / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), "utf-8")
    (session / "session.json").write_text(json.dumps({
        "subject": {"subject_id": meta["subject_id"], "synthetic": True,
                    "contact": meta["simulation"]["user"]["contact"]},
        "task": "two-channel forearm gestures (rest / fist / flexion / extension), SIMULATED",
        "derived_from": meta["simulation"]["derived_from"],
        "recordings": [{"name": meta["recording"], "synthetic": True}],
    }, ensure_ascii=False, indent=2), "utf-8")
    return folder


README = """# 仿真用户（不是实测数据）

本目录由 `hardware/tools/analysis/simulate_users.py` 从实测记录 S01 生成，用于在招募更多志愿者之前检验
跨用户评估流程。每个 SIMxx 都是仿真结果，不是真实参与者，不能当作实测数据报告。
生成参数写在各自的 meta.json（"synthetic": true）里。删除后可用同一命令按固定种子重新生成。
"""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--source", type=Path, default=S01)
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--users", type=int, default=N_USERS)
    ap.add_argument("--seed", type=int, default=SEED)
    args = ap.parse_args()
    if not (args.source / "emg.csv").exists():
        print(f"real recording not found: {args.source}", file=sys.stderr)
        return 1
    profile = estimate_profile(load_recording(args.source), source=str(args.source.relative_to(REPO)).replace("\\", "/"))
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "README.md").write_text(README, "utf-8")
    for sim in cohort(profile, args.users, args.seed):
        folder = write_user(sim, args.out)
        u = sim["meta"]["simulation"]["user"]
        print(f"{sim['meta']['subject_id']}: contact {u['contact']}, gain {u['gain']}, -> {folder.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
