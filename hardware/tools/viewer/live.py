"""Live two-channel gesture recognition from the ADS1292 board, used by the model service (/device/*).

The serial link, framing and filter are the viewer's (protocol.py, dsp.py, DTR/RTS kept low so the
ESP32-S3 is not reset). Recognition follows report section 7, strategy D/F: the person wearing the
electrodes first holds rest, fist, wrist flexion and wrist extension for 3 s each (1-3 rounds); a
StandardScaler + LDA on log RMS / MAV / WL per channel (gesture_eval._features, 200 ms windows,
50 ms step, 0.5 s trimmed at both ends of each hold) is fitted on those windows; afterwards one
prediction is made every 50 ms on the latest 200 ms.

Phase boundaries of the calibration are counted in received samples, not wall-clock time, so the
labels match the signal exactly whatever the HTTP or thread latency. Calibration and live windows
pass through the same causal filter. With two or more rounds the accuracy is leave-one-round-out.

Given `store` (the service passes data/processed/device/gesture_live.joblib, ignored by git), the
fitted model is saved after each calibration and loaded again when a later connection reports the
same rate, gain and input, so prediction starts without calibrating. That model belongs to the
person and electrode placement of its calibration; it has not been checked on a later wearing (only
one guided recording exists), so the page says how old it is. The raw calibration signal is never
written. A model trained on other people (UCI, strategy A) is not offered: on the S01 recording it
was right 28 % of the time, 50 % after centring on 3 s of rest, against 91 % after one own round.
"""
from __future__ import annotations

import threading
import time
import warnings
from collections import deque
from datetime import datetime
from pathlib import Path

import joblib
import numpy as np
from sklearn.discriminant_analysis import LinearDiscriminantAnalysis
from sklearn.metrics import confusion_matrix
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

try:
    from . import dsp, gesture_eval as GE, protocol as P
except ImportError:  # run from hardware/tools/viewer on sys.path
    import dsp
    import gesture_eval as GE
    import protocol as P

STD_PARAMS = (4, 4, 0)                       # 2000 SPS, PGA 6, electrodes (same as the guided recording)
WINDOW_S, STEP_S, TRIM_S = 0.2, 0.05, 0.5
START_S, PREP_S, HOLD_S, RELAX_S = 3.0, 2.0, 3.0, 3.0
KEYS = [key for _, key, _, _ in GE.GESTURES]  # rest, fist, flexion, extension (UCI codes 1-4)
CODE = {key: code for code, key, _, _ in GE.GESTURES}
LABEL = {"rest": "rest", "fist": "fist", "flexion": "wrist flexion", "extension": "wrist extension"}
BUFFER_S = 30
DECIMATE = 8                                 # waveform sent to the page as min/max per 8 samples (250 per second at 2000 SPS)
WAVE_S = 10                                  # longest display window, as in the viewer
TREND_POINTS = 600                           # per-second RMS trend, as in the viewer


def schedule(rounds: int) -> list[tuple[str, str | None, float, int]]:
    """Phases (kind, gesture, seconds, round): start rest, then per round and gesture prep, hold, relax."""
    phases = [("start", None, START_S, 0)]
    for r in range(1, rounds + 1):
        for key in KEYS:
            phases += [("prep", key, PREP_S, r), ("hold", key, HOLD_S, r), ("relax", key, RELAX_S, r)]
    return phases


def open_serial(port: str, baud: int = 921600):
    """Open the board's USB port without touching DTR/RTS (they reset the ESP32-S3)."""
    import serial
    s = serial.Serial()
    s.port, s.baudrate, s.timeout = port, baud, 0.02
    s.dtr = False
    s.rts = False
    s.open()
    return s


def list_ports() -> list[dict]:
    """Serial ports with their role on the DNESP32S3 board: the ESP32-S3 USB port (VID 0x303A) carries the data
    by default; the CH340 UART port (VID 0x1A86) only does when the firmware is built with EMG link = UART0."""
    from serial.tools import list_ports as lp
    role = {0x303A: "board USB port (data)", 0x1A86: "CH340 UART port (flashing and log)"}
    return [{"device": p.device, "description": p.description, "role": role.get(p.vid, "")}
            for p in sorted(lp.comports(), key=lambda p: p.device)]


def _clean(v):
    return None if v is None or not np.isfinite(v) else round(float(v), 3)


def _r1(v):
    return None if not np.isfinite(v) else round(float(v), 1)


class LiveSession:
    """One serial connection: reader thread, ring buffer of filtered µV, calibration, model and predictions."""

    def __init__(self, opener=open_serial, on_event=None, store=None):
        self.opener = opener
        self.on_event = on_event or (lambda text: None)
        self.lock = threading.RLock()
        self.ser = None
        self.thread = None
        self._stop = threading.Event()
        self.model = None
        self.training = None
        self.store = Path(store) if store else None
        self.saved = self._read_saved()
        self._reset_link()

    # ------------------------------------------------------------------ connection
    def _reset_link(self):
        self.port, self.info, self.versions, self.error = None, None, {}, None
        self.parser = P.FrameParser()
        self.next_seq, self.lost, self.crc_errors, self.decode_errors = None, 0, 0, 0
        self.frames, self.link, self.params, self.streaming = 0, None, None, False
        self.rx = deque(maxlen=400)          # (monotonic time, total samples) for the received rate
        self._reset_stream(2000.0)

    def _reset_stream(self, fs: float):
        self.fs = float(fs)
        self.cap = int(BUFFER_S * self.fs)
        self.buf = np.full((self.cap, 2), np.nan)      # filtered µV (what the model sees)
        self.raw = np.full((self.cap, 2), np.nan)      # µV before filtering
        self.flags = np.zeros(self.cap, dtype=np.uint8)
        self.trend = deque(maxlen=TREND_POINTS)        # (t, rms CH1, rms CH2, lead-off bits) once per second
        self._sec_sq, self._sec_n, self._sec_loff = np.zeros(2), np.zeros(2), 0
        self.total = 0                       # samples appended since the stream (re)started, gaps included
        self.filter = dsp.StreamFilter(dsp.design_sos(self.fs), 2)
        self.window, self.step = int(WINDOW_S * self.fs), int(STEP_S * self.fs)
        self.since_pred = 0
        self.preds = deque(maxlen=600)       # 30 s of predictions
        self.calib = None
        self.segments = {}

    @property
    def connected(self) -> bool:
        return self.ser is not None

    def connect(self, port: str, baud: int = 921600) -> None:
        with self.lock:
            if self.ser is not None:
                raise RuntimeError(f"already connected to {self.port}")
            self._reset_link()
            self.ser = self.opener(port, baud)
            self.port = port
        self._stop.clear()
        self.thread = threading.Thread(target=self._run, name="emg-device", daemon=True)
        self.thread.start()
        self.on_event(f"device connected on {port}")

    def _write(self, data: bytes) -> None:
        with self.lock:
            if self.ser is not None:
                self.ser.write(data)

    def disconnect(self) -> None:
        if self.ser is None:
            return
        try:
            self._write(P.cmd_stream(P.STREAM_OFF))
            time.sleep(0.05)
        except Exception:  # noqa: BLE001  (port may already be gone)
            pass
        self._stop.set()
        if self.thread and self.thread is not threading.current_thread():
            self.thread.join(1.0)
        self._close()
        self.on_event(f"device disconnected from {self.port}")

    def _close(self) -> None:
        with self.lock:
            if self.ser is not None:
                try:
                    self.ser.close()
                except Exception:  # noqa: BLE001
                    pass
            self.ser = None

    def _run(self) -> None:
        time.sleep(0.3)                      # same pause as the viewer before the handshake
        try:
            for addr in (P.ADDR_HW_VERSION, P.ADDR_SW_VERSION):
                self._write(P.cmd_read(addr))
            self._write(P.cmd_set_params(*STD_PARAMS))
            self._write(P.cmd_read(P.ADDR_DEVICE_INFO))
            self._write(P.cmd_stream(P.STREAM_RAW))
            self.streaming = True
            while not self._stop.is_set():
                ser = self.ser
                if ser is None:
                    break
                data = ser.read(max(1, ser.in_waiting or 1))
                if ser.in_waiting:
                    data += ser.read(ser.in_waiting)
                if data:
                    self.feed(data)
        except Exception as e:  # noqa: BLE001  (serial errors end the session, the page shows the reason)
            with self.lock:
                self.error = f"{type(e).__name__}: {e}"
            self.on_event(f"device error: {self.error}")
            self._close()

    # ------------------------------------------------------------------ incoming data
    def feed(self, data: bytes) -> None:
        """Parse bytes from the board (also used by tests with encoded frames)."""
        with self.lock:
            for addr, content in self.parser.feed(data):
                self.frames += 1
                try:
                    if addr == P.ADDR_RAW_SAMPLES:
                        self._on_raw(P.decode_raw(content))
                    elif addr == P.ADDR_DEVICE_INFO:
                        info = P.decode_device_info(content)
                        first = self.info is None
                        if self.info is None or (info.rate_sps, info.pga_gain, info.input_idx) != (
                                self.info.rate_sps, self.info.pga_gain, self.info.input_idx):
                            self._reset_stream(info.rate_sps)
                            self.next_seq = None
                            if self.model is not None and info.rate_sps != getattr(self, "_model_fs", info.rate_sps):
                                self.model, self.training = None, None
                        self.info = info
                        if first and self.model is None and self.saved and self._matches(self.saved):
                            self.load_saved()
                    elif addr == P.ADDR_LINK_STATS:
                        self.link = P.decode_link_stats(content)
                    elif addr == P.ADDR_SAMPLE_PAR and len(content) >= 3:
                        self.params = tuple(content[:3])
                    elif addr == P.ADDR_HW_VERSION:
                        self.versions["hardware"] = content.decode(errors="replace")
                    elif addr == P.ADDR_SW_VERSION:
                        self.versions["firmware"] = content.decode(errors="replace")
                except P.CrcError:
                    self.crc_errors += 1
                except ValueError:
                    self.decode_errors += 1
            self.rx.append((time.monotonic(), self.total))

    def _on_raw(self, block: P.RawBlock) -> None:
        if self.info is None:
            return                           # wait for DEVICE_INFO, sent when the stream starts
        gap = 0
        if self.next_seq is not None:
            gap = max(0, block.seq - self.next_seq)
        self.next_seq = block.seq + len(block.codes)
        if gap:
            self.lost += gap
            gapfill = np.full((min(gap, self.cap), 2), np.nan)
            self._append(gapfill, 0, gapfill)
            self.filter.reset()
        uv = self.info.code_to_uv(block.codes)
        self._append(self.filter.process(uv), block.flags, uv)

    def _append(self, y: np.ndarray, flags: int, raw: np.ndarray) -> None:
        n = len(y)
        idx = (self.total + np.arange(n)) % self.cap
        self.buf[idx] = y
        self.raw[idx] = raw
        self.flags[idx] = flags
        ok = np.isfinite(y)
        self._sec_sq += np.square(np.where(ok, y, 0.0)).sum(axis=0)
        self._sec_n += ok.sum(axis=0)
        self._sec_loff |= flags & 0x1F
        if (self.total + n) // int(self.fs) > self.total // int(self.fs):     # a second boundary was crossed
            with np.errstate(invalid="ignore", divide="ignore"):
                r = np.sqrt(self._sec_sq / self._sec_n)
            self.trend.append((round((self.total + n) / self.fs, 2), _clean(r[0]), _clean(r[1]), int(self._sec_loff)))
            self._sec_sq, self._sec_n, self._sec_loff = np.zeros(2), np.zeros(2), 0
        start = self.total
        self.total += n
        if self.calib and not self.calib["done"]:
            self._advance_calibration(y, start)
        self.since_pred += n
        if self.model is not None and self.since_pred >= self.step and self.total >= self.window:
            self.since_pred %= self.step
            self._predict()

    def recent(self, n: int, raw: bool = False) -> tuple[np.ndarray, np.ndarray]:
        n = min(n, self.total, self.cap)
        idx = (self.total - n + np.arange(n)) % self.cap
        return (self.raw if raw else self.buf)[idx], self.flags[idx]

    # ------------------------------------------------------------------ device settings (same controls as the viewer)
    def set_params(self, rate_idx: int, range_idx: int, input_idx: int) -> None:
        with self.lock:
            if self.ser is None:
                raise RuntimeError("connect the device first")
            if self.calib and not self.calib["done"]:
                raise RuntimeError("settings are locked during calibration")
        self._write(P.cmd_set_params(rate_idx, range_idx, input_idx))
        self._write(P.cmd_read(P.ADDR_DEVICE_INFO))
        self.on_event(f"settings: {P.RATES_SPS[rate_idx]} SPS, PGA {P.RANGES[range_idx][0]} ({P.RANGES[range_idx][1]}), "
                      f"input {P.INPUT_KEYS[input_idx]}")

    def set_stream(self, on: bool) -> None:
        with self.lock:
            if self.ser is None:
                raise RuntimeError("connect the device first")
            if not on and self.calib and not self.calib["done"]:
                raise RuntimeError("cancel the calibration before stopping the stream")
        self._write(P.cmd_stream(P.STREAM_RAW if on else P.STREAM_OFF))
        self.streaming = on
        self.on_event("stream started" if on else "stream stopped")

    # ------------------------------------------------------------------ calibration and model
    def start_calibration(self, rounds: int) -> None:
        with self.lock:
            if self.info is None:
                raise RuntimeError("no data from the device yet")
            phases = schedule(rounds)
            self.calib = {"rounds": rounds, "phases": phases, "i": 0, "left": int(phases[0][2] * self.fs),
                          "done": False, "began": self.total, "length": sum(int(p[2] * self.fs) for p in phases)}
            self.segments = {}
        self.on_event(f"calibration started: {rounds} round(s), {sum(p[2] for p in schedule(rounds)):.0f} s")

    def cancel_calibration(self) -> None:
        with self.lock:
            self.calib, self.segments = None, {}

    def _advance_calibration(self, y: np.ndarray, start: int) -> None:
        c, pos = self.calib, 0
        while pos < len(y) and not c["done"]:
            kind, key, _, r = c["phases"][c["i"]]
            take = min(c["left"], len(y) - pos)
            if kind == "hold":
                self.segments.setdefault((key, r), []).append(y[pos:pos + take].copy())
            pos += take
            c["left"] -= take
            if c["left"] == 0:
                c["i"] += 1
                if c["i"] == len(c["phases"]):
                    c["done"] = True
                else:
                    c["left"] = int(c["phases"][c["i"]][2] * self.fs)
        if c["done"]:
            self._train()

    def _calibration_windows(self):
        w, step, trim = self.window, self.step, int(TRIM_S * self.fs)
        X, y, r = [], [], []
        for (key, rnd), parts in self.segments.items():
            x = np.vstack(parts)[trim:-trim or None]
            for s in range(0, len(x) - w + 1, step):
                win = x[s:s + w]
                if np.isfinite(win).all():
                    X.append(win)
                    y.append(CODE[key])
                    r.append(rnd)
        if not X:
            return np.empty((0, 6)), np.empty(0, int), np.empty(0, int)
        return GE._features(np.array(X)), np.array(y), np.array(r)

    def _train(self) -> None:
        began = time.perf_counter()
        X, y, r = self._calibration_windows()
        codes = [CODE[k] for k in KEYS]
        result = {"windows": int(len(y)), "rounds": sorted({int(v) for v in r}),
                  "per_gesture": {LABEL[k]: int(np.sum(y == CODE[k])) for k in KEYS}}
        rest = np.vstack(self.segments.get(("rest", 1), [np.full((1, 2), np.nan)]))
        rest_rms = dsp.rms(rest)
        result["rest_rms_uv"] = [_clean(v) for v in rest_rms]
        result["activity_x_rest"] = {LABEL[k]: [_clean(v) for v in dsp.rms(np.vstack(p)) / rest_rms]
                                     for (k, rnd), p in self.segments.items() if rnd == 1}
        if set(y) != set(codes):
            result["error"] = "every gesture needs windows without gaps; check the leads and calibrate again"
            self.model, self.training = None, result
            self.on_event(f"calibration failed: {result['error']}")
            return
        if len(result["rounds"]) >= 2:
            pred = np.zeros_like(y)
            for k in result["rounds"]:
                test = r == k
                pred[test] = make_pipeline(StandardScaler(), LinearDiscriminantAnalysis()).fit(X[~test], y[~test]).predict(X[test])
            cm = confusion_matrix(y, pred, labels=codes)
            result.update(accuracy=float(np.mean(pred == y)), confusion=cm.tolist(),
                          recall={LABEL[k]: float(cm[i, i] / max(1, cm[i].sum())) for i, k in enumerate(KEYS)})
        self.model = make_pipeline(StandardScaler(), LinearDiscriminantAnalysis()).fit(X, y)
        self._model_fs = self.fs
        result["seconds"] = round(time.perf_counter() - began, 3)
        result["classes"] = [LABEL[k] for k in KEYS]
        result["source"] = "calibration"
        result["trained_at"] = datetime.now().isoformat(timespec="seconds")
        self.training = result
        self.preds.clear()
        acc = result.get("accuracy")
        self.on_event(f"model trained: {result['windows']} windows from {len(result['rounds'])} round(s)"
                      + (f", leave-one-round-out accuracy {acc:.3f}" if acc is not None else ", no held-out round"))
        self._save()

    # ------------------------------------------------------------------ saved calibration
    def _setting(self) -> dict:
        i = self.info
        return {"rate_sps": i.rate_sps, "pga_gain": i.pga_gain, "input_idx": i.input_idx} if i else {}

    def _matches(self, saved: dict) -> bool:
        return all(saved["setting"].get(k) == v for k, v in self._setting().items())

    def _read_saved(self) -> dict | None:
        if self.store is None or not self.store.exists():
            return None
        try:
            d = joblib.load(self.store)
            return {"setting": d["setting"], "training": d["training"], "model": d["model"]}
        except Exception as e:  # noqa: BLE001  (a file from another version of the code)
            self.on_event(f"saved calibration unreadable ({e}); calibrate again")
            return None

    def _save(self) -> None:
        if self.store is None:
            return
        self.saved = {"setting": self._setting(), "training": self.training, "model": self.model}
        try:
            self.store.parent.mkdir(parents=True, exist_ok=True)
            joblib.dump(self.saved, self.store)
            self.on_event(f"calibration saved to {self.store.name}")
        except OSError as e:
            self.on_event(f"calibration not saved: {e}")

    def load_saved(self) -> None:
        """Predict with the model of the last calibration (same rate, gain and input) without calibrating."""
        with self.lock:
            if not self.saved:
                raise RuntimeError("no saved calibration; calibrate first")
            if self.info is None:
                raise RuntimeError("no data from the device yet")
            if not self._matches(self.saved):
                raise RuntimeError(f"the saved calibration was made at {self.saved['setting']}; the device is at {self._setting()}")
            if self.calib and not self.calib["done"]:
                raise RuntimeError("calibration running")
            self.model = self.saved["model"]
            self._model_fs = float(self.saved["setting"]["rate_sps"])
            self.training = dict(self.saved["training"], source="saved", loaded_at=datetime.now().isoformat(timespec="seconds"))
            self.preds.clear()
        self.on_event(f"saved calibration from {self.training.get('trained_at')} loaded; predicting without calibrating")

    def forget_saved(self) -> None:
        """Delete the saved calibration; a model loaded from it stops predicting."""
        with self.lock:
            if self.store is not None and self.store.exists():
                self.store.unlink()
            self.saved = None
            if self.training and self.training.get("source") == "saved":
                self.model, self.training = None, None
        self.on_event("saved calibration deleted")

    def _predict(self) -> None:
        x, flags = self.recent(self.window)
        if len(x) < self.window or not np.isfinite(x).all():
            return
        began = time.perf_counter()
        p = self.model.predict_proba(GE._features(x[None]))[0]
        classes = list(self.model.classes_)
        probs = {LABEL[KEYS[c - 1]]: round(float(p[classes.index(c)]), 4) for c in classes}
        k = int(np.argmax(p))
        self.preds.append({"index": self.total, "t": round(self.total / self.fs, 3), "name": LABEL[KEYS[classes[k] - 1]],
                           "confidence": round(float(p[k]), 4), "probabilities": probs,
                           "lead_off": P.lead_off_text(int(np.bitwise_or.reduce(flags)) & 0x1F) or None,
                           "ms": round(1000 * (time.perf_counter() - began), 3)})

    # ------------------------------------------------------------------ state for the page
    def snapshot(self, after: int = 0, detail: bool = False) -> dict:
        """State since sample `after`; with detail also the per-second RMS trend and the spectrum of the last second."""
        with self.lock:
            out = {"connected": self.connected, "port": self.port, "error": self.error, "versions": dict(self.versions),
                   "samples": self.total, "fs": self.fs, "lost_samples": self.lost, "crc_errors": self.crc_errors,
                   "framing_errors": self.parser.framing_errors, "decode_errors": self.decode_errors}
            if self.info:
                i = self.info
                out["device"] = {"chip_id": hex(i.chip_id), "rate_sps": i.rate_sps, "pga_gain": i.pga_gain,
                                 "range": P.RANGES[i.range_idx][1] if i.range_idx < len(P.RANGES) else None,
                                 "range_idx": i.range_idx, "rate_idx": P.RATES_SPS.index(i.rate_sps) if i.rate_sps in P.RATES_SPS else None,
                                 "input": P.INPUT_KEYS[i.input_idx] if i.input_idx < 3 else i.input_idx, "input_idx": i.input_idx,
                                 "lead_off_detection": i.lead_off, "rld": i.rld, "vref_uv": i.vref_uv, "samples_per_frame": i.samples_per_frame}
            out["streaming"] = self.streaming
            out["frames"] = self.frames
            if self.link:
                out["link"] = {"dropped_samples": self.link.dropped_samples, "bad_frames": self.link.bad_frames,
                               "tx_overflows": self.link.tx_overflows, "rx_errors": self.link.rx_errors,
                               "uptime_s": round(self.link.uptime_ms / 1000, 1)}
            now = time.monotonic()
            old = next(((t, n) for t, n in self.rx if now - t <= 3.0), None)
            out["received_sps"] = round((self.total - old[1]) / (now - old[0]), 1) if old and now - old[0] > 0.5 else None
            recent, flags = self.recent(int(0.5 * self.fs))
            bits = int(np.bitwise_or.reduce(flags)) & 0x1F if len(flags) else 0
            out["lead_off"] = P.lead_off_text(bits)
            out["leads"] = {name: not bits & (1 << b) for b, name in enumerate(P.LEAD_OFF_NAMES)}
            last = recent[-self.window:] if len(recent) else recent
            out["rms_uv"] = [_clean(v) for v in (dsp.rms(last) if len(last) else [np.nan, np.nan])]
            # waveform: min and max of every DECIMATE samples, filtered and raw, on a fixed grid of absolute indices
            first = max(after, self.total - min(self.cap, int(WAVE_S * self.fs)))
            first += (-first) % DECIMATE
            blocks = max(0, (self.total - first) // DECIMATE)
            out["wave"] = {"from": first, "next": first + blocks * DECIMATE, "step": DECIMATE, "filtered": [], "raw": []}
            if blocks:
                idx = (first + np.arange(blocks * DECIMATE)) % self.cap
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", RuntimeWarning)
                    for key, src in (("filtered", self.buf), ("raw", self.raw)):
                        x = src[idx].reshape(blocks, DECIMATE, 2)
                        lo, hi = np.nanmin(x, axis=1), np.nanmax(x, axis=1)
                        out["wave"][key] = [[_r1(lo[k, 0]), _r1(hi[k, 0]), _r1(lo[k, 1]), _r1(hi[k, 1])] for k in range(blocks)]
            if detail:
                out["trend"] = list(self.trend)
                sec, _ = self.recent(int(self.fs))
                if len(sec) >= int(self.fs) and np.isfinite(sec).all():
                    f, pw = dsp.spectrum(sec, self.fs)
                    mnf, mdf = dsp.mean_median_frequency(f, pw)
                    keep = (f > 0) & (f <= min(500, self.fs / 2))
                    out["spectrum"] = {"f": [round(float(v), 1) for v in f[keep]],
                                       "ch1": [_r1(10 * np.log10(v + 1e-12)) for v in pw[keep, 0]],
                                       "ch2": [_r1(10 * np.log10(v + 1e-12)) for v in pw[keep, 1]],
                                       "mnf": [_clean(v) for v in mnf], "mdf": [_clean(v) for v in mdf],
                                       "rms": [_clean(v) for v in dsp.rms(sec)]}
            if self.calib:
                c = self.calib
                done_samples = self.total - c["began"]
                if c["done"]:
                    out["calibration"] = {"done": True, "rounds": c["rounds"]}
                else:
                    kind, key, secs, r = c["phases"][c["i"]]
                    out["calibration"] = {"done": False, "rounds": c["rounds"], "round": r, "phase": kind,
                                          "gesture": LABEL[key] if key else None, "phase_s": secs,
                                          "left_s": round(c["left"] / self.fs, 2), "progress": round(done_samples / c["length"], 4),
                                          "next": next((LABEL[g] for k, g, _, _ in c["phases"][c["i"] + 1:] if k == "prep"), None)}
            out["model"] = self.training
            s = self.saved
            out["saved_model"] = s and {"trained_at": s["training"].get("trained_at"), "windows": s["training"]["windows"],
                                        "rounds": s["training"]["rounds"], "accuracy": s["training"].get("accuracy"),
                                        **s["setting"], "matches": self._matches(s)}
            out["predictions"] = [p for p in self.preds if p["index"] > after][-200:]
            out["prediction"] = self.preds[-1] if self.preds else None
            return out
