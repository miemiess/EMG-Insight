"""Acquisition-mode panels.

FreePanel: plain recording. The operator fills in subject and recording name, starts and
stops by hand, and can add markers (key M) while recording. Device settings are not changed.
A guided gesture-calibration panel is planned (hardware/docs/实施计划-双通道手势识别.md, stage 2).
"""
from __future__ import annotations

import time
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

from recording import next_session_dir

RECORDING_NAMES = ["gesture_test", "rest", "calibration", "test"]


def _fmt(sec: float) -> str:
    sec = max(0, int(sec))
    return f"{sec // 60:d}:{sec % 60:02d}"


class FreePanel(QtWidgets.QWidget):
    """Plain recording: the operator starts and stops; markers are optional."""

    finished = QtCore.Signal()

    def __init__(self, viewer) -> None:
        super().__init__()
        self.v = viewer
        self.sessions: dict[tuple[str, str], Path] = {}
        self.t0 = 0.0
        lay = QtWidgets.QVBoxLayout(self)
        title = QtWidgets.QLabel("普通录制")
        title.setStyleSheet("font-size:22px; font-weight:bold;")
        lay.addWidget(title)
        hint = QtWidgets.QLabel(
            "手动开始、停止，参数用当前设备设置（不会自动修改）。同一次运行中，同一被测者的录音放在同一个 "
            "session 目录下。录制时按 M（或下面的按钮）打标记，例如每换一个手势按一次。"
            "电极贴放见 hardware/docs/贴放指引-前臂双通道手势.md。")
        hint.setWordWrap(True)
        hint.setStyleSheet("font-size:15px;")
        lay.addWidget(hint)
        form = QtWidgets.QFormLayout()
        self.subject = QtWidgets.QLineEdit("S01")
        self.recording = QtWidgets.QComboBox()
        self.recording.setEditable(True)
        self.recording.addItems(RECORDING_NAMES)
        self.arm = QtWidgets.QComboBox()
        self.arm.addItems(["R", "L"])
        self.notes = QtWidgets.QLineEdit()
        self.root = QtWidgets.QLineEdit(str(self.v.data_root))
        for label, w in (("被测者编号", self.subject), ("录音名称", self.recording), ("手臂", self.arm),
                         ("备注", self.notes), ("数据根目录", self.root)):
            form.addRow(label, w)
        box = QtWidgets.QWidget()
        box.setLayout(form)
        lay.addWidget(box)
        self.rec_btn = QtWidgets.QPushButton("开始录制")
        self.rec_btn.clicked.connect(self._toggle)
        lay.addWidget(self.rec_btn)
        self.big = QtWidgets.QLabel("")
        self.big.setAlignment(QtCore.Qt.AlignCenter)
        self.big.setStyleSheet("font-size:28px; font-weight:bold;")
        lay.addWidget(self.big)
        self.marker_btn = QtWidgets.QPushButton("标记（M）")
        self.marker_btn.setStyleSheet("font-size:16px; padding:8px;")
        self.marker_btn.clicked.connect(self._marker)
        lay.addWidget(self.marker_btn)
        lay.addStretch(1)
        exit_btn = QtWidgets.QPushButton("退出采集模式")
        exit_btn.clicked.connect(self._exit)
        nav = QtWidgets.QHBoxLayout()
        nav.addStretch(1)
        nav.addWidget(exit_btn)
        lay.addLayout(nav)
        # the marker key is enabled only while recording (it would otherwise swallow typing)
        self.marker_key = QtGui.QShortcut(QtGui.QKeySequence("M"), self, activated=self._marker)
        self.marker_key.setContext(QtCore.Qt.WindowShortcut)
        self.tick = QtCore.QTimer(self, interval=200, timeout=self._on_tick)
        self._update()

    def start(self) -> None:
        self.root.setText(str(self.v.data_root))
        self.tick.start()
        self._update()

    def stop(self) -> None:
        self.tick.stop()

    def _recording(self) -> bool:
        return self.v.recorder is not None

    def _update(self) -> None:
        rec = self._recording()
        self.rec_btn.setText("停止录制" if rec else "开始录制")
        self.rec_btn.setStyleSheet("font-size:18px; padding:8px;" + ("color:white; background:#c62828;" if rec else ""))
        for w in (self.subject, self.recording, self.arm, self.root):
            w.setEnabled(not rec)
        self.marker_btn.setEnabled(rec)
        self.marker_key.setEnabled(rec)

    def _toggle(self) -> None:
        if self._recording():
            self.v.stop_recording({"notes": self.notes.text()})
            self.big.setText("已保存")
            self._update()
            return
        subject = self.subject.text().strip()
        name = self.recording.currentText().strip()
        if not subject or not name or " " in subject + name:
            QtWidgets.QMessageBox.warning(self, "普通录制", "请填写被测者编号和录音名称（不含空格）。")
            return
        if not self.v.ready_to_record():
            QtWidgets.QMessageBox.warning(self, "普通录制", "设备未连接或没有数据流。")
            return
        root = Path(self.root.text())
        self.v.data_root = root
        key = (str(root), subject)
        if key not in self.sessions:
            self.sessions[key] = next_session_dir(root, subject)
        folder = self.sessions[key] / name
        if folder.exists():
            QtWidgets.QMessageBox.warning(self, "普通录制", f"{folder} 已存在，请换一个录音名称。")
            return
        self.v.start_recording(folder, {
            "subject_id": subject, "recording": name, "arm": self.arm.currentText(),
            "notes": self.notes.text(), "protocol": "free",
            "placement": "forearm: CH1 palmar flexor centre, CH2 dorsal-radial wrist extensors",
            "host_tool": "hardware/tools/viewer (plain recording)",
        })
        self.t0 = time.monotonic()
        self.markers = 0
        self._update()

    def _marker(self) -> None:
        if self._recording():
            self.v.recorder.event("marker")
            self.markers += 1

    def _on_tick(self) -> None:
        if self._recording():
            r = self.v.recorder
            self.big.setText(f"● 录制中 {_fmt(time.monotonic() - self.t0)}    标记 {self.markers}    丢失 {r.lost}")
        self._update()

    def _exit(self) -> None:
        if self._recording():
            if QtWidgets.QMessageBox.question(self, "退出采集模式", "正在录制，停止并保存？") != QtWidgets.QMessageBox.Yes:
                return
            self.v.stop_recording({"notes": self.notes.text()})
        self.stop()
        self.finished.emit()
