"""Lossless recordings for the machine-learning side.

Layout (hardware/docs/采集指南-肱二头肌疲劳.md, section 7):

    <root>/<subject>/session_<YYYYMMDD>_<n>/<recording>/
        emg.csv      sample_index, ch1_code, ch2_code, flags
        events.csv   sample_index, t_s, event
        ratings.csv  sample_index, t_s, label          (fatigue level changes 1/2, written on close)
        meta.json    settings, versions, unit conversion, link quality

sample_index counts every ADC conversion since the device started acquiring (missed samples
leave a gap, never a duplicate); t_s = (sample_index - first recorded index) / fs, i.e. seconds
since the recording started. Values stay as raw ADC codes; convert with
uV = code * vref_uv / (pga_gain * 8388607), or use load_recording().
"""
from __future__ import annotations

import csv
import datetime as _dt
import json
from dataclasses import asdict
from pathlib import Path

import numpy as np

try:  # works both as a script directory and as an imported package
    from .protocol import INPUT_KEYS, DeviceInfo
except ImportError:  # pragma: no cover
    from protocol import INPUT_KEYS, DeviceInfo

FORMAT_VERSION = 1


def next_session_dir(root: Path, subject: str, date: _dt.date | None = None) -> Path:
    date = date or _dt.date.today()
    base = root / subject
    n = 1
    while (base / f"session_{date:%Y%m%d}_{n}").exists():
        n += 1
    return base / f"session_{date:%Y%m%d}_{n}"


class Recorder:
    def __init__(self, folder: Path, info: DeviceInfo, meta: dict) -> None:
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=False)
        self.info = info
        self.fs = float(info.rate_sps)
        self.meta = dict(meta)
        self.meta.update(
            format_version=FORMAT_VERSION,
            started_at=_dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            fs_sps=info.rate_sps,
            pga_gain=info.pga_gain,
            vref_uv=info.vref_uv,
            input=INPUT_KEYS[info.input_idx],
            lead_off_detection=info.lead_off,
            rld=info.rld,
            chip_id=f"0x{info.chip_id:02X}",
            device_info=asdict(info),
            columns={"emg.csv": ["sample_index", "ch1_code", "ch2_code", "flags"]},
            uv_per_code=info.vref_uv / (info.pga_gain * 8388607.0),
            flags_bits={"0": "IN1P off", "1": "IN1N off", "2": "IN2P off", "3": "IN2N off",
                        "4": "RLD off", "5": "bad ADC frame"},
        )
        self._emg = open(self.folder / "emg.csv", "w", newline="")
        self._emg.write("sample_index,ch1_code,ch2_code,flags\n")
        self._events_f = open(self.folder / "events.csv", "w", newline="")
        self._events = csv.writer(self._events_f)
        self._events.writerow(["sample_index", "t_s", "event"])
        self._ratings: list[tuple[int, int]] = []  # (sample_index, label); written on close (undo-able)
        self.first_index: int | None = None
        self.last_index: int | None = None
        self.samples = 0
        self.lost = 0
        self.rating = 0
        self._write_meta()

    # ------------------------------------------------------------------ data
    def add_block(self, seq: int, codes: np.ndarray, flags: int) -> None:
        n = len(codes)
        if n == 0:
            return
        if self.first_index is None:
            self.first_index = seq
        elif seq > self.last_index + 1:
            self.lost += seq - self.last_index - 1
        idx = np.arange(seq, seq + n, dtype=np.int64)
        table = np.column_stack([idx, codes[:, 0], codes[:, 1], np.full(n, flags)])
        np.savetxt(self._emg, table, fmt="%d", delimiter=",")
        self.last_index = seq + n - 1
        self.samples += n

    def _now_index(self) -> int:
        return self.last_index if self.last_index is not None else 0

    def _t(self, i: int) -> str:
        """Seconds since the first recorded sample (the stream's index keeps counting across recordings)."""
        base = self.first_index if self.first_index is not None else i
        return f"{(i - base) / self.fs:.4f}"

    def event(self, name: str, index: int | None = None) -> None:
        i = self._now_index() if index is None else index
        if self.first_index is None and name == "record_start":
            self.first_index = i
            self.last_index = i - 1
        self._events.writerow([i, self._t(i), name])

    def now_index(self) -> int:
        return self._now_index()

    def set_rating(self, label: int) -> None:
        """Record a change of the self-perceived fatigue level (only upwards)."""
        if label <= self.rating:
            return
        self.rating = label
        self._ratings.append((self._now_index(), label))

    def undo_rating(self) -> bool:
        """Remove the last rating change (operator pressed the wrong key)."""
        if not self._ratings:
            return False
        self._ratings.pop()
        self.rating = self._ratings[-1][1] if self._ratings else 0
        self.event("rating_undo")
        return True

    @property
    def ratings(self) -> list[tuple[int, int]]:
        return list(self._ratings)

    def update_meta(self, values: dict) -> None:
        self.meta.update(values)
        self._write_meta()

    # ------------------------------------------------------------------ end
    def close(self, extra: dict | None = None) -> Path:
        self.meta.update(
            stopped_at=_dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            first_sample_index=self.first_index,
            last_sample_index=self.last_index,
            samples=self.samples,
            lost_samples=self.lost,
            duration_s=(self.samples + self.lost) / self.fs if self.samples else 0.0,
        )
        if extra:
            self.meta.update(extra)
        with open(self.folder / "ratings.csv", "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["sample_index", "t_s", "label"])
            for i, label in self._ratings:
                w.writerow([i, self._t(i), label])
        for f in (self._emg, self._events_f):
            f.close()
        self._write_meta()
        return self.folder

    def _write_meta(self) -> None:
        (self.folder / "meta.json").write_text(json.dumps(self.meta, ensure_ascii=False, indent=2), "utf-8")


def load_recording(folder: str | Path) -> dict:
    """Read one recording. Returns fs, sample_index, t_s, codes, uv (n x 2), flags, events, ratings, meta."""
    folder = Path(folder)
    meta = json.loads((folder / "meta.json").read_text("utf-8"))
    emg = np.loadtxt(folder / "emg.csv", delimiter=",", skiprows=1, dtype=np.int64, ndmin=2)
    fs = float(meta["fs_sps"])
    out = {
        "fs": fs,
        "sample_index": emg[:, 0],
        "t_s": (emg[:, 0] - emg[0, 0]) / fs if len(emg) else np.empty(0),
        "codes": emg[:, 1:3].astype(np.int32),
        "uv": emg[:, 1:3] * float(meta["uv_per_code"]),
        "flags": emg[:, 3].astype(np.uint8),
        "meta": meta,
    }
    for name in ("events", "ratings"):
        with open(folder / f"{name}.csv", newline="") as f:
            out[name] = list(csv.DictReader(f))
    return out
