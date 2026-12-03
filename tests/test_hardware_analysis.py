"""Simulated users and calibration strategies of hardware/tools/analysis (no hardware, no UCI data)."""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hardware" / "tools" / "analysis"))
import device_experiments as DE  # noqa: E402
import gesture_eval as GE  # noqa: E402  (on sys.path via simulate_users)
import simulate_users as SU  # noqa: E402
from recording import load_recording  # noqa: E402

FS = 2000
UPC = 2420000 / (6 * 8388607)
LEVELS = {"rest": (0, 0), "fist": (60, 50), "flexion": (80, 12), "extension": (10, 70)}


def _real_like_recording(rounds=3, seed=0):
    """A recording in load_recording() form: noise floor + band-limited bursts per gesture."""
    from scipy import signal
    rng = np.random.default_rng(seed)
    sos = signal.butter(4, (50, 150), "bandpass", fs=FS, output="sos")
    chunks, events, i = [], [], 0

    def burst(n, a, b):
        x = signal.sosfilt(sos, rng.normal(size=(n, 2)), axis=0)
        return x / x.std(axis=0) * np.array([a, b]) + rng.normal(size=(n, 2)) * np.array([5.0, 3.0])

    for r in range(1, rounds + 1):
        events.append((i, f"round_start:{r}"))
        for key, (a, b) in LEVELS.items():
            n = 3 * FS
            events.append((i, f"gesture_start:{key}"))
            chunks.append(burst(n, a, b))
            i += n
            events.append((i, f"gesture_end:{key}"))
            chunks.append(burst(2 * FS, 0, 0))
            i += 2 * FS
    uv = np.vstack(chunks)
    codes = np.round(uv / UPC).astype(np.int32)
    meta = {"fs_sps": FS, "pga_gain": 6, "vref_uv": 2420000, "uv_per_code": UPC, "format_version": 1}
    return {"fs": float(FS), "sample_index": np.arange(len(uv)) + 500, "uv": codes * UPC, "codes": codes,
            "flags": np.zeros(len(uv), dtype=np.uint8), "meta": meta,
            "events": [{"sample_index": str(k + 500), "event": e} for k, e in events]}


def _profile():
    return SU.estimate_profile(_real_like_recording(), source="test")


def test_profile_reads_amplitudes_and_noise_from_the_recording():
    p = _profile()
    assert p.noise_rms[0] > p.noise_rms[1]                       # CH1 was given more noise
    assert p.amp[2, 0] > 4 * p.amp[2, 1]                         # flexion lives on CH1
    assert p.amp[3, 1] > 4 * p.amp[3, 0]                         # extension lives on CH2
    assert np.allclose(p.emg_psd[1:].sum(axis=1), 1.0)
    assert 0 < p.round_sd < 1 and 0 < p.within_cv < 1


def test_simulated_user_is_marked_synthetic_and_round_trips(tmp_path):
    sim = SU.simulate_user(_profile(), "SIM99", seed=1, rounds=3)
    folder = SU.write_user(sim, tmp_path)
    back = load_recording(folder)
    np.testing.assert_array_equal(back["codes"], sim["codes"])
    assert back["meta"]["synthetic"] is True and back["meta"]["simulation"]["derived_from"] == "test"
    assert [e["event"] for e in back["events"]] == [e["event"] for e in sim["events"]]
    session = json.loads((folder.parent / "session.json").read_text("utf-8"))
    assert session["subject"]["synthetic"] is True
    labels, rounds = GE.labels_from_events(back)
    assert set(np.unique(labels)) == {0, 1, 2, 3, 4} and set(np.unique(rounds[labels > 0])) == {1, 2, 3}


def test_simulation_is_deterministic_per_seed():
    p = _profile()
    a = SU.simulate_user(p, "A", seed=3, rounds=2)
    b = SU.simulate_user(p, "B", seed=3, rounds=2)
    c = SU.simulate_user(p, "C", seed=4, rounds=2)
    np.testing.assert_array_equal(a["codes"], b["codes"])
    assert not np.array_equal(a["codes"][:1000], c["codes"][:1000])


def test_contact_override_keeps_every_other_draw():
    free = SU.draw_user(np.random.default_rng(5))
    gel = SU.draw_user(np.random.default_rng(5), contact_override=["good", "good"])
    for k in ("gain", "pattern", "crosstalk", "freq_scale", "offset_mv", "hum_uv"):
        assert free[k] == gel[k]
    lo, hi = SU.CONTACT["good"][2]
    assert gel["contact"] == ["good", "good"] and all(lo <= s <= hi for s in gel["noise_scale"])


def test_simulated_gestures_stay_separable_within_a_user():
    res = GE.evaluate(SU.simulate_user(_profile(), "SIM98", seed=2, spread=0.0, rounds=3))
    assert res["accuracy"] > 0.8


def test_shared_covariance_lda_takes_class_means_from_the_new_user():
    rng = np.random.default_rng(0)
    means = {1: (0, 0), 2: (3, 0), 3: (0, 3), 4: (3, 3)}

    def person(shift, n=60):
        X = np.vstack([rng.normal(means[c], 0.5, (n, 2)) + shift for c in DE.CODES])
        return X, np.repeat(DE.CODES, n)

    others = [person(np.zeros(2)) for _ in range(4)]
    Xc, yc = person(np.array([4.0, -4.0]), n=20)                  # new user: same shape, shifted
    Xt, yt = person(np.array([4.0, -4.0]))
    pooled = DE.lda().fit(np.vstack([X for X, _ in others]), np.concatenate([y for _, y in others]))
    adapted = DE.SharedCovLDA().fit(others, Xc, yc)
    assert np.mean(adapted.predict(Xt) == yt) > 0.95
    assert np.mean(pooled.predict(Xt) == yt) < 0.6


def test_strategies_return_one_accuracy_per_user():
    rng = np.random.default_rng(1)
    users = []
    for u in range(4):
        X, y, r = [], [], []
        for rnd in (1, 2, 3):
            for c in DE.CODES:
                X.append(rng.normal((c + u * 0.2, -c), 0.4, (15, 2)))
                y += [c] * 15
                r += [rnd] * 15
        users.append({"X": np.vstack(X), "y": np.array(y), "r": np.array(r)})
    res = DE.strategies(users)
    assert set(res) == set("ABCDEF")
    assert all(len(v) == 4 and all(0.0 <= a <= 1.0 for a in v) for v in res.values())
    assert np.mean(res["D"]) > 0.9
