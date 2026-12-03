"""Host-side protocol, DSP and recording of hardware/tools/viewer (no hardware needed)."""
import struct
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hardware" / "tools" / "viewer"))
import dsp  # noqa: E402
import protocol as P  # noqa: E402
from recording import Recorder, load_recording  # noqa: E402

INFO = P.DeviceInfo(chip_id=0x73, rate_sps=2000, pga_gain=6, range_idx=4, input_idx=2,
                    lead_off=False, rld=True, vref_uv=2420000, samples_per_frame=20)


def test_crc16_check_value():
    assert P.crc16(b"123456789") == 0x29B1  # CRC-16/CCITT-FALSE


def test_command_frame_matches_vendor_layout():
    f = P.cmd_stream(P.STREAM_FLOAT)
    # vendor example: AA 04 80 11 01 xor BB, xor over len..content
    assert f[:5] == bytes([0xAA, 0x04, 0x80, 0x11, 0x01])
    assert f[5] == 0x04 ^ 0x80 ^ 0x11 ^ 0x01
    assert f[6] == 0xBB
    assert P.cmd_set_params(4, 4, 2)[1] == 6  # len = 3 + 3 content bytes


def test_raw_roundtrip_including_negative_codes():
    codes = np.array([[0, -1], [8388607, -8388608], [123456, -654321]], dtype=np.int32)
    block = P.decode_raw(P.encode_raw(1234, codes, flags=0x05))
    assert block.seq == 1234 and block.flags == 0x05
    np.testing.assert_array_equal(block.codes, codes)


def test_raw_crc_error_is_detected():
    content = bytearray(P.encode_raw(0, np.zeros((4, 2), dtype=np.int32)))
    content[8] ^= 0x01
    with pytest.raises(P.CrcError):
        P.decode_raw(bytes(content))


def test_parser_handles_noise_and_split_chunks():
    frames = [P.build_data_frame(P.ADDR_RAW_SAMPLES, P.encode_raw(i * 3, np.full((3, 2), i))) for i in range(5)]
    stream = b"\x00\xa5\x01junk" + b"".join(frames[:2]) + b"\xa5\x10\x00" + b"".join(frames[2:])
    parser = P.FrameParser()
    out = []
    for i in range(0, len(stream), 7):  # arbitrary chunking
        out += parser.feed(stream[i:i + 7])
    seqs = [P.decode_raw(c).seq for a, c in out if a == P.ADDR_RAW_SAMPLES]
    assert seqs == [0, 3, 6, 9, 12]


def test_device_info_decoding_matches_firmware_layout():
    content = struct.pack("<BBHBBBBBIB", 1, 0x73, 2000, 6, 4, 0, 1, 1, 2420000, 20)
    info = P.decode_device_info(content)
    assert (info.rate_sps, info.pga_gain, info.lead_off, info.samples_per_frame) == (2000, 6, True, 20)
    assert info.code_to_uv(np.array([8388607]))[0] == pytest.approx(2420000 / 6)


def test_stream_filter_equals_one_shot_filter():
    fs = 2000.0
    rng = np.random.default_rng(0)
    x = rng.normal(size=(4000, 2))
    sos = dsp.design_sos(fs)
    whole = dsp.StreamFilter(sos, 2).process(x)
    sf = dsp.StreamFilter(sos, 2)
    parts = np.vstack([sf.process(x[i:i + 37]) for i in range(0, len(x), 37)])
    np.testing.assert_allclose(parts, whole, atol=1e-10)


def test_median_frequency_of_a_sine():
    fs = 2000.0
    t = np.arange(int(fs)) / fs
    x = np.column_stack([np.sin(2 * np.pi * 100 * t), np.sin(2 * np.pi * 200 * t)])
    f, p = dsp.spectrum(x, fs)
    _, mdf = dsp.mean_median_frequency(f, p)
    np.testing.assert_allclose(mdf, [100, 200], atol=f[1] - f[0])


def test_recording_roundtrip(tmp_path):
    rec = Recorder(tmp_path / "S01" / "session_x" / "gesture_test", INFO, {"subject_id": "S01"})
    rec.add_block(100, np.array([[1, -1], [2, -2]], dtype=np.int32), flags=0)
    rec.event("marker")
    rec.add_block(105, np.array([[5, -5]], dtype=np.int32), flags=0x01)  # 3 samples lost
    folder = rec.close()
    data = load_recording(folder)
    np.testing.assert_array_equal(data["sample_index"], [100, 101, 105])
    np.testing.assert_array_equal(data["codes"][:, 1], [-1, -2, -5])
    assert data["meta"]["lost_samples"] == 3
    assert data["fs"] == 2000.0
    assert data["uv"][0, 0] == pytest.approx(2420000 / (6 * 8388607))
    assert data["flags"].tolist() == [0, 0, 1]
    assert data["events"][0]["event"] == "marker"
    assert float(data["events"][0]["t_s"]) == pytest.approx(1 / 2000)  # relative to the first sample
    assert data["t_s"][-1] == pytest.approx(5 / 2000)
    assert not (folder / "ratings.csv").exists()


# ----------------------------------------------------------------------------- guided gestures
import gesture_eval as GE  # noqa: E402

FS = 2000
# (CH1 rms, CH2 rms) per gesture: rest low, fist both, flexion CH1, extension CH2
LEVELS = {"rest": (5, 5), "fist": (60, 50), "flexion": (80, 12), "extension": (10, 70)}


def _fake_gesture_recording(rounds=3, hold=3.0, relax=2.0, seed=0):
    rng = np.random.default_rng(seed)
    from scipy import signal
    sos = signal.butter(4, (50, 150), "bandpass", fs=FS, output="sos")
    chunks, events, i = [], [], 0

    def emg(n, a, b):
        x = signal.sosfilt(sos, rng.normal(size=(n, 2)), axis=0)
        return x / x.std(axis=0) * np.array([a, b])

    for r in range(1, rounds + 1):
        events.append((i, f"round_start:{r}"))
        for key, (a, b) in LEVELS.items():
            n = int(hold * FS)
            events.append((i, f"gesture_start:{key}"))
            chunks.append(emg(n, a, b)); i += n
            events.append((i, f"gesture_end:{key}"))
            m = int(relax * FS)
            chunks.append(emg(m, 5, 5)); i += m
    uv = np.vstack(chunks)
    return {"fs": float(FS), "sample_index": np.arange(len(uv)) + 1000, "uv": uv,
            "flags": np.zeros(len(uv), dtype=np.uint8),
            "events": [{"sample_index": str(k + 1000), "event": e} for k, e in events], "meta": {}}


def test_gesture_labels_from_events_use_uci_codes():
    rec = _fake_gesture_recording(rounds=2)
    labels, rounds = GE.labels_from_events(rec)
    n = 3 * FS
    assert list(labels[:n]) == [1] * n                 # first hold: rest = UCI code 1
    assert labels[n] == 0                              # relax pause is unlabelled
    assert set(np.unique(labels)) == {0, 1, 2, 3, 4}
    assert set(np.unique(rounds[labels > 0])) == {1, 2}


def test_gesture_evaluate_leave_one_round_out():
    res = GE.evaluate(_fake_gesture_recording(rounds=3))
    assert res["rounds"] == [1, 2, 3]
    assert res["accuracy"] > 0.95
    assert res["activity_x_rest"]["屈腕"][0] > 10 and res["activity_x_rest"]["伸腕"][1] > 10
    assert GE.verdict(res)[0] == "pass"


def test_gesture_evaluate_needs_two_rounds():
    res = GE.evaluate(_fake_gesture_recording(rounds=1))
    assert "accuracy" not in res and GE.verdict(res)[0] == "fail"


def test_gesture_schedule_timing():
    import os
    pytest.importorskip("PySide6", reason="上位机依赖：pip install -e .[hardware]")
    pytest.importorskip("pyqtgraph", reason="上位机依赖：pip install -e .[hardware]")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    import gesture_guide as GG
    sched = GG.build_schedule(rounds=5, hold_s=3, relax_s=3)
    holds = [p for p in sched if p[0] == "hold"]
    assert len(holds) == 20 and [p[1] for p in holds[:4]] == ["rest", "fist", "flexion", "extension"]
    assert sum(p[2] for p in sched) == pytest.approx(GG.START_REST_S + 20 * (GG.PREP_S + 3 + 3))
