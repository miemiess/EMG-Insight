"""Host side of the device link (hardware/docs/通信协议.md).

Framing follows the vendor protocol (ADS1292模块-通信协议 20251029.docx):

    host -> device   AA | len | cmd | addr | content | xor | BB      len = 3 + N
    device -> host   A5 | len | addr | len^addr | content | 5A      len = 2 + N

Pure functions and a byte-stream parser only, so it can be unit-tested without hardware.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass

import numpy as np

CMD_HEAD, CMD_TAIL = 0xAA, 0xBB
DATA_HEAD, DATA_TAIL = 0xA5, 0x5A
CMD_WRITE, CMD_READ = 0x80, 0x81

ADDR_HW_VERSION = 0x01
ADDR_SW_VERSION = 0x02
ADDR_SAMPLE_CONTROL = 0x11  # write: 0 stop / 1 vendor float stream / 2 raw stream
ADDR_SAMPLE_PAR = 0x12      # rate index, range index, input index
ADDR_RAW_SAMPLES = 0x13
ADDR_DEVICE_INFO = 0x14
ADDR_LINK_STATS = 0x15

STREAM_OFF, STREAM_FLOAT, STREAM_RAW = 0, 1, 2

# Vendor index tables for ADDR_SAMPLE_PAR
RATES_SPS = (125, 250, 500, 1000, 2000, 4000)
RANGES = ((1, "±2.4 V"), (2, "±1.2 V"), (3, "±800 mV"), (4, "±600 mV"),
          (6, "±400 mV"), (8, "±300 mV"), (12, "±200 mV"))  # (PGA gain, label)
INPUTS = ("电极", "输入短路", "测试信号")
INPUT_KEYS = ("electrode", "shorted", "test")

RAW_FLAG_BAD = 0x20
LEAD_OFF_NAMES = ("1P", "1N", "2P", "2N", "RLD")  # bits 0..4 of the raw-frame flags


def crc16(data: bytes) -> int:
    """CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF), same as the firmware."""
    crc = 0xFFFF
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def build_command(cmd: int, addr: int, content: bytes = b"") -> bytes:
    length = 3 + len(content)
    body = bytes([length, cmd, addr]) + content
    x = 0
    for b in body:
        x ^= b
    return bytes([CMD_HEAD]) + body + bytes([x, CMD_TAIL])


def cmd_stream(mode: int) -> bytes:
    return build_command(CMD_WRITE, ADDR_SAMPLE_CONTROL, bytes([mode]))


def cmd_set_params(rate_idx: int, range_idx: int, input_idx: int) -> bytes:
    return build_command(CMD_WRITE, ADDR_SAMPLE_PAR, bytes([rate_idx, range_idx, input_idx]))


def cmd_read(addr: int) -> bytes:
    return build_command(CMD_READ, addr)


def build_data_frame(addr: int, content: bytes) -> bytes:
    """Device->host frame (used by tests and simulators)."""
    length = 2 + len(content)
    return bytes([DATA_HEAD, length, addr, length ^ addr]) + content + bytes([DATA_TAIL])


class FrameParser:
    """Turns an arbitrary byte stream into (addr, content) frames, resynchronising on noise."""

    def __init__(self) -> None:
        self._buf = bytearray()
        self.framing_errors = 0

    def feed(self, data: bytes) -> list[tuple[int, bytes]]:
        self._buf += data
        out: list[tuple[int, bytes]] = []
        buf = self._buf
        i = 0
        while True:
            start = buf.find(DATA_HEAD, i)
            if start < 0:
                i = len(buf)
                break
            if len(buf) - start < 4:
                i = start
                break
            length, addr, hx = buf[start + 1], buf[start + 2], buf[start + 3]
            if length < 2 or (length ^ addr) != hx:
                self.framing_errors += 1
                i = start + 1
                continue
            end = start + length + 3  # index one past the tail
            if end > len(buf):
                i = start
                break
            if buf[end - 1] != DATA_TAIL:
                self.framing_errors += 1
                i = start + 1
                continue
            out.append((addr, bytes(buf[start + 4:end - 1])))
            i = end
        del buf[:i]
        return out


@dataclass
class RawBlock:
    seq: int              # sample index of the first sample (counts every DRDY)
    flags: int            # OR of lead-off bits (0..4) and RAW_FLAG_BAD over the block
    codes: np.ndarray     # shape (n, 2), int32 ADC codes


@dataclass
class DeviceInfo:
    chip_id: int
    rate_sps: int
    pga_gain: int
    range_idx: int
    input_idx: int
    lead_off: bool
    rld: bool
    vref_uv: int
    samples_per_frame: int

    def code_to_uv(self, codes: np.ndarray) -> np.ndarray:
        return codes.astype(np.float64) * (self.vref_uv / (self.pga_gain * 8388607.0))


@dataclass
class LinkStats:
    dropped_samples: int  # DRDY pulses the firmware missed
    bad_frames: int       # ADS1292 frames with a wrong status header
    tx_overflows: int     # link frames dropped because the device TX buffer was full
    rx_errors: int        # malformed command frames received by the device
    uptime_ms: int


class CrcError(ValueError):
    pass


def decode_raw(content: bytes) -> RawBlock:
    if len(content) < 8:
        raise ValueError("raw frame too short")
    n = content[4]
    body_len = 6 + 6 * n
    if len(content) != body_len + 2:
        raise ValueError("raw frame length mismatch")
    (crc,) = struct.unpack_from("<H", content, body_len)
    if crc16(content[:body_len]) != crc:
        raise CrcError("raw frame CRC mismatch")
    seq = struct.unpack_from("<I", content, 0)[0]
    b = np.frombuffer(content, dtype=np.uint8, count=6 * n, offset=6).reshape(n, 2, 3).astype(np.int32)
    codes = (b[..., 0] << 16) | (b[..., 1] << 8) | b[..., 2]
    codes = np.where(codes & 0x800000, codes - 0x1000000, codes).astype(np.int32)
    return RawBlock(seq=seq, flags=content[5], codes=codes)


def encode_raw(seq: int, codes: np.ndarray, flags: int = 0) -> bytes:
    """Inverse of decode_raw (for tests and simulators)."""
    codes = np.asarray(codes, dtype=np.int64).reshape(-1, 2)
    u = codes & 0xFFFFFF
    b = np.stack([(u >> 16) & 0xFF, (u >> 8) & 0xFF, u & 0xFF], axis=-1).astype(np.uint8)
    body = struct.pack("<IBB", seq, len(codes), flags) + b.tobytes()
    return body + struct.pack("<H", crc16(body))


def decode_float(content: bytes) -> np.ndarray:
    """Vendor stream (addr 0x11): n x (ch1, ch2) little-endian float32 in uV."""
    return np.frombuffer(content, dtype="<f4", count=len(content) // 4).reshape(-1, 2).astype(np.float64)


def decode_device_info(content: bytes) -> DeviceInfo:
    if len(content) < 14 or content[0] != 1:
        raise ValueError("unsupported device info")
    _, chip, rate, gain, rng, inp, loff, rld, vref, spf = struct.unpack_from("<BBHBBBBBIB", content)
    return DeviceInfo(chip, rate, gain, rng, inp, bool(loff), bool(rld), vref, spf)


def decode_link_stats(content: bytes) -> LinkStats:
    return LinkStats(*struct.unpack_from("<5I", content))


def lead_off_text(flags: int) -> str:
    return " ".join(name for bit, name in enumerate(LEAD_OFF_NAMES) if flags & (1 << bit))
