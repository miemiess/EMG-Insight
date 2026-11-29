"""EMGInsight device viewer (PySide6 + pyqtgraph).

Run from the repository root:

    .venv\\Scripts\\python hardware\\tools\\viewer\\viewer.py

Shows both channels live (raw or 20-450 Hz + 50 Hz notch, the same causal filter design as
the analysis code), the spectrum with MNF/MDF, per-second RMS and MDF trends, lead-off status
and link quality. Records lossless raw ADC codes in the layout of the collection guide.
Protocol: hardware/docs/通信协议.md.
"""
from __future__ import annotations

import sys
import threading
import time
from collections import deque
from pathlib import Path

import numpy as np
import pyqtgraph as pg
import serial
from serial.tools import list_ports
from PySide6 import QtCore, QtGui, QtWidgets

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dsp  # noqa: E402
import protocol as P  # noqa: E402
from recording import Recorder, next_session_dir  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DATA_ROOT = REPO_ROOT / "data" / "raw" / "AD1292"
MAX_WINDOW_S = 10
TREND_POINTS = 600
CH_COLORS = ("#4fc3f7", "#ffb74d")


# ----------------------------------------------------------------------------- serial thread
class SerialReader(QtCore.QThread):
    frames = QtCore.Signal(list)       # list[(addr, content)]
    failed = QtCore.Signal(str)

    def __init__(self, port: str, baud: int) -> None:
        super().__init__()
        self.port, self.baud = port, baud
        self.parser = P.FrameParser()
        self._ser: serial.Serial | None = None
        self._lock = threading.Lock()
        self._stop = False

    def run(self) -> None:
        try:
            # Keep DTR/RTS deasserted: on the ESP32-S3 USB Serial/JTAG port these lines are the
            # reset/boot controls, and pyserial's default open/close resets the board each time.
            ser = serial.Serial()
            ser.port, ser.baudrate, ser.timeout = self.port, self.baud, 0.02
            ser.dtr = False
            ser.rts = False
            ser.open()
            self._ser = ser
        except serial.SerialException as e:
            self.failed.emit(str(e))
            return
        while not self._stop:
            try:
                data = self._ser.read(max(1, self._ser.in_waiting or 1))
                if self._ser.in_waiting:
                    data += self._ser.read(self._ser.in_waiting)
            except serial.SerialException as e:
                self.failed.emit(str(e))
                break
            if data:
                out = self.parser.feed(data)
                if out:
                    self.frames.emit(out)
        with self._lock:
            if self._ser:
                self._ser.close()
                self._ser = None

    def write(self, data: bytes) -> None:
        with self._lock:
            if self._ser and self._ser.is_open:
                self._ser.write(data)

    def stop(self) -> None:
        self._stop = True
        self.wait(1000)


# ----------------------------------------------------------------------------- record dialog
class RecordDialog(QtWidgets.QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("开始录制")
        form = QtWidgets.QFormLayout(self)
        self.subject = QtWidgets.QLineEdit("S01")
        self.recording = QtWidgets.QComboBox()
        self.recording.setEditable(True)
        self.recording.addItems(["trial_5", "MVC_R", "trial_6", "MVC_L", "rest", "test"])
        self.root = QtWidgets.QLineEdit(str(DEFAULT_DATA_ROOT))
        browse = QtWidgets.QPushButton("…")
        browse.clicked.connect(self._browse)
        root_row = QtWidgets.QHBoxLayout()
        root_row.addWidget(self.root)
        root_row.addWidget(browse)
        self.load_kg = QtWidgets.QLineEdit()
        self.arm = QtWidgets.QComboBox()
        self.arm.addItems(["R", "L"])
        self.notes = QtWidgets.QLineEdit()
        form.addRow("被测者编号", self.subject)
        form.addRow("录音名称", self.recording)
        form.addRow("数据根目录", root_row)
        form.addRow("手臂", self.arm)
        form.addRow("负荷 kg", self.load_kg)
        form.addRow("备注", self.notes)
        form.addRow(QtWidgets.QLabel("同一次运行内，同一被测者的录音放在同一个 session 目录下。"))
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def _browse(self) -> None:
        d = QtWidgets.QFileDialog.getExistingDirectory(self, "数据根目录", self.root.text())
        if d:
            self.root.setText(d)


# ----------------------------------------------------------------------------- main window
class Viewer(QtWidgets.QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("EMGInsight 设备上位机")
        self.resize(1400, 860)
        self.reader: SerialReader | None = None
        self.info: P.DeviceInfo | None = None
        self.versions = {"hw": "", "sw": ""}
        self.recorder: Recorder | None = None
        self.sessions: dict[tuple[str, str], Path] = {}
        self._reset_stream_state(4000)
        self.counters = dict(lost=0, crc=0, decode=0, frames=0)
        self.link_stats: P.LinkStats | None = None
        self._rx_count, self._rx_t0, self.rx_sps = 0, time.monotonic(), 0.0
        self._build_ui()
        self._refresh_ports()
        self.timer = QtCore.QTimer(self, interval=33, timeout=self._redraw)
        self.timer.start()

    # ------------------------------------------------------------------ state
    def _reset_stream_state(self, fs: float) -> None:
        self.fs = float(fs)
        self.cap = int(MAX_WINDOW_S * self.fs)
        self.raw = np.full((self.cap, 2), np.nan)
        self.filt = np.full((self.cap, 2), np.nan)
        self.filter = dsp.StreamFilter(dsp.design_sos(self.fs), 2)
        self.next_seq: int | None = None
        self.since_trend = 0
        self.total_samples = 0
        self.trend_t: deque = deque(maxlen=TREND_POINTS)
        self.trend_rms: deque = deque(maxlen=TREND_POINTS)
        self.trend_mdf: deque = deque(maxlen=TREND_POINTS)
        self.loff_second = 0
        self.loff_shown = 0
        self.dirty = True

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        pg.setConfigOptions(antialias=False)
        central = QtWidgets.QWidget()
        root = QtWidgets.QVBoxLayout(central)

        # row 1: connection and device settings
        row1 = QtWidgets.QHBoxLayout()
        self.port_box = QtWidgets.QComboBox()
        self.port_box.setMinimumWidth(260)
        refresh = QtWidgets.QPushButton("刷新")
        refresh.clicked.connect(self._refresh_ports)
        self.baud_box = QtWidgets.QComboBox()
        self.baud_box.addItems(["921600", "256000", "115200"])
        self.baud_box.setToolTip("USB 口（USB Serial/JTAG）忽略波特率；数据走 UART0 时需与固件一致")
        self.connect_btn = QtWidgets.QPushButton("连接")
        self.connect_btn.clicked.connect(self._toggle_connect)
        self.rate_box = QtWidgets.QComboBox()
        self.rate_box.addItems([f"{r} SPS" for r in P.RATES_SPS])
        self.rate_box.setCurrentIndex(4)
        self.range_box = QtWidgets.QComboBox()
        self.range_box.addItems([f"PGA {g}  {lbl}" for g, lbl in P.RANGES])
        self.range_box.setCurrentIndex(4)
        self.input_box = QtWidgets.QComboBox()
        self.input_box.addItems(P.INPUTS)
        self.apply_btn = QtWidgets.QPushButton("应用参数")
        self.apply_btn.clicked.connect(self._apply_params)
        self.stream_btn = QtWidgets.QPushButton("开始采集")
        self.stream_btn.clicked.connect(self._toggle_stream)
        for w in (QtWidgets.QLabel("端口"), self.port_box, refresh, self.baud_box, self.connect_btn,
                  _vline(), QtWidgets.QLabel("采样率"), self.rate_box, QtWidgets.QLabel("量程"),
                  self.range_box, QtWidgets.QLabel("输入"), self.input_box, self.apply_btn, _vline(),
                  self.stream_btn):
            row1.addWidget(w)
        row1.addStretch(1)
        root.addLayout(row1)

        # row 2: view and recording
        row2 = QtWidgets.QHBoxLayout()
        self.window_box = QtWidgets.QComboBox()
        self.window_box.addItems(["2 s", "5 s", "10 s"])
        self.window_box.setCurrentIndex(1)
        self.window_box.currentIndexChanged.connect(lambda: setattr(self, "dirty", True))
        self.filter_chk = QtWidgets.QCheckBox("滤波 20–450 Hz + 50 Hz 陷波")
        self.filter_chk.setChecked(True)
        self.filter_chk.toggled.connect(lambda: setattr(self, "dirty", True))
        self.record_btn = QtWidgets.QPushButton("开始录制…")
        self.record_btn.clicked.connect(self._toggle_record)
        self.marker_btn = QtWidgets.QPushButton("标记 (M)")
        self.marker_btn.clicked.connect(self._marker)
        self.rate1_btn = QtWidgets.QPushButton("疲劳 1 (1)")
        self.rate1_btn.clicked.connect(lambda: self._rating(1))
        self.rate2_btn = QtWidgets.QPushButton("疲劳 2 (2)")
        self.rate2_btn.clicked.connect(lambda: self._rating(2))
        self.record_label = QtWidgets.QLabel("未录制")
        for w in (QtWidgets.QLabel("显示窗口"), self.window_box, self.filter_chk, _vline(), self.record_btn,
                  self.marker_btn, self.rate1_btn, self.rate2_btn, self.record_label):
            row2.addWidget(w)
        row2.addStretch(1)
        root.addLayout(row2)

        # plots
        split = QtWidgets.QSplitter()
        self.time_plots = pg.GraphicsLayoutWidget()
        self.curves = []
        self.time_items = []
        for c in range(2):
            p = self.time_plots.addPlot(row=c, col=0)
            p.setLabel("left", f"CH{c + 1}", units="µV")
            p.showGrid(x=True, y=True, alpha=0.25)
            p.setClipToView(True)
            p.setDownsampling(auto=True, mode="peak")
            if c:
                p.setXLink(self.time_items[0])
                p.setLabel("bottom", "时间", units="s")
            curve = p.plot(pen=pg.mkPen(CH_COLORS[c], width=1), connect="finite")
            self.curves.append(curve)
            self.time_items.append(p)
        side = pg.GraphicsLayoutWidget()
        self.spec_plot = side.addPlot(row=0, col=0, title="频谱（最近 1 s）")
        self.spec_plot.setLogMode(y=True)
        self.spec_plot.setLabel("bottom", "频率", units="Hz")
        self.spec_plot.addLegend(offset=(-10, 10))
        self.spec_curves = [self.spec_plot.plot(pen=pg.mkPen(CH_COLORS[c]), name=f"CH{c + 1}") for c in range(2)]
        self.mdf_lines = [pg.InfiniteLine(angle=90, pen=pg.mkPen(CH_COLORS[c], style=QtCore.Qt.DashLine))
                          for c in range(2)]
        for ln in self.mdf_lines:
            self.spec_plot.addItem(ln)
        self.rms_plot = side.addPlot(row=1, col=0, title="RMS 趋势（每秒）")
        self.rms_plot.setLabel("left", "RMS", units="µV")
        self.rms_curves = [self.rms_plot.plot(pen=pg.mkPen(CH_COLORS[c])) for c in range(2)]
        self.mdf_plot = side.addPlot(row=2, col=0, title="MDF 趋势（每秒）")
        self.mdf_plot.setLabel("left", "MDF", units="Hz")
        self.mdf_plot.setLabel("bottom", "采集时间", units="s")
        self.mdf_plot.setXLink(self.rms_plot)
        self.mdf_curves = [self.mdf_plot.plot(pen=pg.mkPen(CH_COLORS[c])) for c in range(2)]
        split.addWidget(self.time_plots)
        split.addWidget(side)
        split.setSizes([900, 500])
        root.addWidget(split, 1)

        # status
        status = QtWidgets.QGridLayout()
        self.dev_label = QtWidgets.QLabel("设备：未连接")
        self.link_label = QtWidgets.QLabel("链路：—")
        self.metric_label = QtWidgets.QLabel("指标：—")
        self.loff_labels = {}
        loff_row = QtWidgets.QHBoxLayout()
        loff_row.addWidget(QtWidgets.QLabel("导联脱落"))
        for name in P.LEAD_OFF_NAMES:
            lab = QtWidgets.QLabel(name)
            lab.setAlignment(QtCore.Qt.AlignCenter)
            lab.setMinimumWidth(40)
            self.loff_labels[name] = lab
            loff_row.addWidget(lab)
        loff_row.addStretch(1)
        status.addWidget(self.dev_label, 0, 0)
        status.addLayout(loff_row, 0, 1)
        status.addWidget(self.link_label, 1, 0)
        status.addWidget(self.metric_label, 1, 1)
        root.addLayout(status)
        self.setCentralWidget(central)

        for key, fn in (("M", self._marker), ("1", lambda: self._rating(1)), ("2", lambda: self._rating(2))):
            QtGui.QShortcut(QtGui.QKeySequence(key), self, activated=fn)
        self._set_connected(False)
        self._paint_lead_off(0, False)

    def _set_connected(self, on: bool) -> None:
        self.connect_btn.setText("断开" if on else "连接")
        for w in (self.apply_btn, self.stream_btn, self.record_btn):
            w.setEnabled(on)
        self.port_box.setEnabled(not on)
        self.baud_box.setEnabled(not on)
        self._update_record_controls()

    def _update_record_controls(self) -> None:
        rec = self.recorder is not None
        self.record_btn.setText("停止录制" if rec else "开始录制…")
        for w in (self.marker_btn, self.rate1_btn, self.rate2_btn):
            w.setEnabled(rec)
        for w in (self.apply_btn, self.rate_box, self.range_box, self.input_box):
            w.setEnabled(not rec and self.reader is not None)

    # ------------------------------------------------------------------ connection
    def _refresh_ports(self) -> None:
        self.port_box.clear()
        for p in sorted(list_ports.comports(), key=lambda p: p.device):
            self.port_box.addItem(f"{p.device}  {p.description}", p.device)

    def _toggle_connect(self) -> None:
        if self.reader:
            self._disconnect()
            return
        port = self.port_box.currentData()
        if not port:
            return
        self.reader = SerialReader(port, int(self.baud_box.currentText()))
        self.reader.frames.connect(self._on_frames)
        self.reader.failed.connect(self._on_failed)
        self.reader.start()
        self._set_connected(True)
        QtCore.QTimer.singleShot(300, self._handshake)

    def _handshake(self) -> None:
        if not self.reader:
            return
        for addr in (P.ADDR_HW_VERSION, P.ADDR_SW_VERSION, P.ADDR_SAMPLE_PAR, P.ADDR_DEVICE_INFO):
            self.reader.write(P.cmd_read(addr))
        self._start_stream()

    def _disconnect(self) -> None:
        if self.recorder:
            self._stop_record()
        if self.reader:
            self.reader.write(P.cmd_stream(P.STREAM_OFF))
            time.sleep(0.05)
            self.reader.stop()
            self.reader = None
        self.streaming = False
        self.stream_btn.setText("开始采集")
        self._set_connected(False)
        self.dev_label.setText("设备：未连接")

    def _on_failed(self, msg: str) -> None:
        QtWidgets.QMessageBox.warning(self, "串口错误", msg)
        if self.reader:
            self.reader.stop()
            self.reader = None
        self._set_connected(False)

    def _apply_params(self) -> None:
        if self.reader:
            self.reader.write(P.cmd_set_params(self.rate_box.currentIndex(), self.range_box.currentIndex(),
                                               self.input_box.currentIndex()))

    streaming = False

    def _start_stream(self) -> None:
        if self.reader:
            self.reader.write(P.cmd_stream(P.STREAM_RAW))
            self.streaming = True
            self.stream_btn.setText("停止采集")

    def _toggle_stream(self) -> None:
        if not self.reader:
            return
        if self.streaming:
            if self.recorder:
                self._stop_record()
            self.reader.write(P.cmd_stream(P.STREAM_OFF))
            self.streaming = False
            self.stream_btn.setText("开始采集")
        else:
            self._start_stream()

    # ------------------------------------------------------------------ incoming data
    def _on_frames(self, frames: list) -> None:
        for addr, content in frames:
            self.counters["frames"] += 1
            try:
                if addr == P.ADDR_RAW_SAMPLES:
                    self._on_raw(P.decode_raw(content))
                elif addr == P.ADDR_SAMPLE_CONTROL:
                    uv = P.decode_float(content)  # vendor float stream: no sequence numbers
                    self._append(uv, gap=0, flags=0)
                elif addr == P.ADDR_DEVICE_INFO:
                    self._on_info(P.decode_device_info(content))
                elif addr == P.ADDR_LINK_STATS:
                    self.link_stats = P.decode_link_stats(content)
                elif addr == P.ADDR_SAMPLE_PAR and len(content) >= 3:
                    for box, v in zip((self.rate_box, self.range_box, self.input_box), content[:3]):
                        box.setCurrentIndex(v)
                elif addr == P.ADDR_HW_VERSION:
                    self.versions["hw"] = content.decode(errors="replace")
                elif addr == P.ADDR_SW_VERSION:
                    self.versions["sw"] = content.decode(errors="replace")
            except P.CrcError:
                self.counters["crc"] += 1
            except ValueError:
                self.counters["decode"] += 1
        self._update_device_label()

    def _on_info(self, info: P.DeviceInfo) -> None:
        changed = self.info is None or (info.rate_sps, info.pga_gain, info.input_idx) != (
            self.info.rate_sps, self.info.pga_gain, self.info.input_idx)
        self.info = info
        if changed:
            self._reset_stream_state(info.rate_sps)
            if self.recorder:  # settings are locked while recording; this should not happen
                self.recorder.event("settings_changed")

    def _on_raw(self, block: P.RawBlock) -> None:
        if self.info is None:
            return  # wait for DEVICE_INFO (sent when the stream starts)
        gap = 0
        if self.next_seq is not None:
            gap = block.seq - self.next_seq
            if gap < 0:  # device restarted the stream
                gap = 0
        self.counters["lost"] += gap
        self.next_seq = block.seq + len(block.codes)
        if self.recorder:
            self.recorder.add_block(block.seq, block.codes, block.flags)
        self._append(self.info.code_to_uv(block.codes), gap, block.flags)

    def _append(self, uv: np.ndarray, gap: int, flags: int) -> None:
        if gap:
            g = min(gap, self.cap)
            self._push(np.full((g, 2), np.nan), np.full((g, 2), np.nan))
            self.filter.reset()
        self._push(uv, self.filter.process(uv))
        self.loff_second |= flags & 0x1F
        n = len(uv)
        self.total_samples += n
        self._rx_count += n
        self.since_trend += n
        if self.since_trend >= self.fs:
            self.since_trend = 0
            self._trend_point()
        self.dirty = True

    def _push(self, raw: np.ndarray, filt: np.ndarray) -> None:
        n = len(raw)
        if n >= self.cap:
            self.raw[:] = raw[-self.cap:]
            self.filt[:] = filt[-self.cap:]
            return
        self.raw = np.roll(self.raw, -n, axis=0)
        self.filt = np.roll(self.filt, -n, axis=0)
        self.raw[-n:] = raw
        self.filt[-n:] = filt

    def _trend_point(self) -> None:
        last = self.filt[-int(self.fs):]
        self.trend_t.append(self.total_samples / self.fs)
        self.trend_rms.append(dsp.rms(last))
        if np.isfinite(last).all():
            f, p = dsp.spectrum(last, self.fs)
            self.trend_mdf.append(dsp.mean_median_frequency(f, p)[1])
        else:
            self.trend_mdf.append(np.array([np.nan, np.nan]))
        self.loff_shown = self.loff_second
        self.loff_second = 0

    # ------------------------------------------------------------------ recording
    def _toggle_record(self) -> None:
        if self.recorder:
            self._stop_record()
            return
        if self.info is None or not self.streaming:
            QtWidgets.QMessageBox.information(self, "录制", "请先连接设备并开始采集。")
            return
        dlg = RecordDialog(self)
        if dlg.exec() != QtWidgets.QDialog.Accepted:
            return
        subject = dlg.subject.text().strip() or "S00"
        root = Path(dlg.root.text())
        key = (str(root), subject)
        if key not in self.sessions:
            self.sessions[key] = next_session_dir(root, subject)
        folder = self.sessions[key] / dlg.recording.currentText().strip()
        if folder.exists():
            QtWidgets.QMessageBox.warning(self, "录制", f"{folder} 已存在，请换一个录音名称。")
            return
        meta = {
            "subject_id": subject,
            "recording": dlg.recording.currentText().strip(),
            "arm": dlg.arm.currentText(),
            "load_kg": float(dlg.load_kg.text()) if dlg.load_kg.text().strip() else None,
            "notes": dlg.notes.text(),
            "hardware_version": self.versions["hw"],
            "firmware_version": self.versions["sw"],
            "port": self.reader.port if self.reader else "",
            "host_tool": "hardware/tools/viewer",
        }
        self.recorder = Recorder(folder, self.info, meta)
        self.recorder.event("record_start", self.next_seq or 0)
        self._update_record_controls()

    def _stop_record(self) -> None:
        rec, self.recorder = self.recorder, None
        rec.event("record_stop")
        extra = {"link_crc_errors": self.counters["crc"]}
        if self.link_stats:
            extra.update(device_dropped_samples=self.link_stats.dropped_samples,
                         device_tx_overflows=self.link_stats.tx_overflows)
        folder = rec.close(extra)
        self.record_label.setText(f"已保存：{folder}")
        self._update_record_controls()

    def _marker(self) -> None:
        if self.recorder:
            self.recorder.event("marker")

    def _rating(self, label: int) -> None:
        if self.recorder and label > self.recorder.rating:
            self.recorder.set_rating(label)

    # ------------------------------------------------------------------ drawing
    def _redraw(self) -> None:
        now = time.monotonic()
        if now - self._rx_t0 >= 1.0:
            self.rx_sps = self._rx_count / (now - self._rx_t0)
            self._rx_count, self._rx_t0 = 0, now
            self._update_link_label()
            self._paint_lead_off(self.loff_shown, bool(self.info and self.info.lead_off))
            if self.recorder:
                r = self.recorder
                self.record_label.setText(
                    f"录制中 {r.samples / self.fs:6.1f} s  疲劳 {r.rating}  丢失 {r.lost}  → {r.folder}")
        if not self.dirty:
            return
        self.dirty = False
        win = int(float(self.window_box.currentText().split()[0]) * self.fs)
        data = (self.filt if self.filter_chk.isChecked() else self.raw)[-win:]
        x = np.arange(-len(data) + 1, 1) / self.fs
        for c in range(2):
            self.curves[c].setData(x, data[:, c])
        self.time_items[0].setXRange(x[0], 0, padding=0)

        last = self.filt[-int(self.fs):]
        if np.isfinite(last).all():
            f, p = dsp.spectrum(last, self.fs)
            m = (f > 0) & (f <= min(500, self.fs / 2))
            mnf, mdf = dsp.mean_median_frequency(f, p)
            for c in range(2):
                self.spec_curves[c].setData(f[m], p[m, c])
                if np.isfinite(mdf[c]):
                    self.mdf_lines[c].setPos(mdf[c])
            r = dsp.rms(last)
            self.metric_label.setText(
                "指标（最近 1 s，滤波后）："
                + "   ".join(f"CH{c + 1} RMS {r[c]:7.1f} µV  MNF {mnf[c]:5.1f} Hz  MDF {mdf[c]:5.1f} Hz"
                             for c in range(2)))
        if self.trend_t:
            t = np.array(self.trend_t)
            rms_arr, mdf_arr = np.array(self.trend_rms), np.array(self.trend_mdf)
            for c in range(2):
                self.rms_curves[c].setData(t, rms_arr[:, c])
                self.mdf_curves[c].setData(t, mdf_arr[:, c], connect="finite")

    def _update_device_label(self) -> None:
        if not self.info:
            self.dev_label.setText(f"设备：{self.versions['hw'] or '已连接'}，等待设备信息…")
            return
        i = self.info
        self.dev_label.setText(
            f"设备：{self.versions['hw']}  固件 {self.versions['sw']}  |  {i.rate_sps} SPS  PGA {i.pga_gain}  "
            f"输入 {P.INPUTS[i.input_idx]}  RLD {'开' if i.rld else '关'}  导联检测 {'开' if i.lead_off else '关'}")

    def _update_link_label(self) -> None:
        c = self.counters
        dev = ""
        if self.link_stats:
            s = self.link_stats
            dev = f"  |  设备端：漏读 {s.dropped_samples}  坏帧 {s.bad_frames}  发送溢出 {s.tx_overflows}  命令错误 {s.rx_errors}"
        self.link_label.setText(
            f"链路：接收 {self.rx_sps:6.0f} 样本/s  帧 {c['frames']}  丢失样本 {c['lost']}  CRC 错 {c['crc']}  "
            f"解析错 {c['decode']}  帧同步错 {self.reader.parser.framing_errors if self.reader else 0}{dev}")

    def _paint_lead_off(self, flags: int, enabled: bool) -> None:
        for bit, name in enumerate(P.LEAD_OFF_NAMES):
            lab = self.loff_labels[name]
            if not enabled:
                color = "#9e9e9e"
            elif flags & (1 << bit):
                color = "#e53935"
            else:
                color = "#43a047"
            lab.setStyleSheet(f"background:{color}; color:white; border-radius:3px; padding:2px;")

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        self._disconnect()
        super().closeEvent(event)


def _vline() -> QtWidgets.QFrame:
    f = QtWidgets.QFrame()
    f.setFrameShape(QtWidgets.QFrame.VLine)
    f.setFrameShadow(QtWidgets.QFrame.Sunken)
    return f


def main() -> int:
    app = QtWidgets.QApplication(sys.argv)
    w = Viewer()
    w.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
