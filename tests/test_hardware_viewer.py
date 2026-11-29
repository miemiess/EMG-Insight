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
    rec = Recorder(tmp_path / "S01" / "session_x" / "trial_5", INFO, {"subject_id": "S01"})
    rec.add_block(100, np.array([[1, -1], [2, -2]], dtype=np.int32), flags=0)
    rec.set_rating(1)
    rec.add_block(105, np.array([[5, -5]], dtype=np.int32), flags=0x01)  # 3 samples lost
    rec.event("marker")
    folder = rec.close()
    data = load_recording(folder)
    np.testing.assert_array_equal(data["sample_index"], [100, 101, 105])
    np.testing.assert_array_equal(data["codes"][:, 1], [-1, -2, -5])
    assert data["meta"]["lost_samples"] == 3
    assert data["fs"] == 2000.0
    assert data["uv"][0, 0] == pytest.approx(2420000 / (6 * 8388607))
    assert data["flags"].tolist() == [0, 0, 1]
    assert data["ratings"][0]["label"] == "1"
    assert float(data["ratings"][0]["t_s"]) == pytest.approx(1 / 2000)  # relative to the first sample
    assert data["t_s"][-1] == pytest.approx(5 / 2000)
    assert data["events"][0]["event"] == "marker"
