"""Guided gesture acquisition (acquisition mode "手势采集（引导）").

Steps: subject -> electrodes -> check -> collect -> result.
  check:   device settings are set automatically; with all leads on, the program prompts
           rest / wrist flexion / wrist extension for 3 s each and checks that flexion raises
           CH1 and extension raises CH2 (catches swapped boards and poor placement).
  collect: fully timed. Every round prompts rest, fist, flexion, extension; each gesture is
           "get ready -> hold -> relax" with large prompts and tones. Events
           round_start:<r>, gesture_start:<key>, gesture_end:<key> become the labels
           (gesture_eval.labels_from_events; UCI codes 1-4).
  result:  leave-one-round-out accuracy, confusion matrix and channel activity on the spot,
           written to meta.json ("quick_eval").
Placement guide: hardware/docs/贴放指引-前臂双通道手势.md
"""
from __future__ import annotations

import datetime as _dt
import json
import math
import tempfile
import time
import wave
from pathlib import Path

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets

import gesture_eval as GE
import protocol as P
from recording import load_recording, next_session_dir

STEPS = [("subject", "被测者信息"), ("electrodes", "贴电极"), ("check", "设备与动作检查"),
         ("collect", "手势采集"), ("result", "结果")]
STD_PARAMS = (4, 4, 0)                 # 2000 SPS, PGA 6, electrodes
CHECK_PHASE_S = 3.0
START_REST_S = 3.0
PREP_S = 2.0
COLORS = {"rest": "#607d8b", "fist": "#c62828", "flexion": "#1565c0", "extension": "#2e7d32"}
PLACEMENT_SVG = Path(__file__).resolve().parents[2] / "docs" / "前臂双通道贴放示意图.svg"
CHECKLIST = [
    "高度：量肘横纹到腕横纹，在从肘横纹往下 1/3（约 4 横指）处画线",
    "CH1：用力屈腕，在掌侧鼓起最明显处（中线略偏小指侧）画 ×",
    "CH2：用力伸腕，在背侧鼓起最明显处（偏拇指侧）画 ×",
    "酒精擦拭待干；金属片薄涂导电膏",
    "导联板中心对准 ×，长边顺着前臂，IN-P 朝肘；弹力绷带压紧，导线朝肘部固定",
    "接线：板 1（掌侧）白→IN1P、红→IN1N、蓝→RLDOUT；板 2（背侧）白→IN2P、红→IN2N",
]


# ----------------------------------------------------------------------------- sounds
class Beeper:
    """Short prompt tones; falls back to the system beep if QtMultimedia is unavailable."""

    def __init__(self, parent: QtCore.QObject) -> None:
        self.effects = {}
        try:
            from PySide6.QtMultimedia import QSoundEffect
        except ImportError:
            return
        folder = Path(tempfile.gettempdir()) / "emginsight_viewer_tones"
        folder.mkdir(exist_ok=True)
        for name, freq, ms in (("go", 1000, 250), ("relax", 600, 250), ("tick", 1500, 60)):
            path = folder / f"{name}.wav"
            if not path.exists():
                n = int(22050 * ms / 1000)
                t = np.arange(n) / 22050
                fade = np.minimum(1, np.minimum(t, t[::-1]) / 0.01)
                data = (0.6 * 32767 * np.sin(2 * math.pi * freq * t) * fade).astype("<i2")
                with wave.open(str(path), "wb") as w:
                    w.setnchannels(1)
                    w.setsampwidth(2)
                    w.setframerate(22050)
                    w.writeframes(data.tobytes())
            eff = QSoundEffect(parent)
            eff.setSource(QtCore.QUrl.fromLocalFile(str(path)))
            eff.setVolume(0.8)
            self.effects[name] = eff

    def play(self, name: str) -> None:
        eff = self.effects.get(name)
        if eff is not None:
            eff.play()
        else:
            QtWidgets.QApplication.beep()


# ----------------------------------------------------------------------------- helpers
def _text(html: str, size: int = 15) -> QtWidgets.QLabel:
    lab = QtWidgets.QLabel(html)
    lab.setWordWrap(True)
    lab.setTextFormat(QtCore.Qt.RichText)
    lab.setStyleSheet(f"font-size:{size}px;")
    return lab


def _big(text: str = "", size: int = 30) -> QtWidgets.QLabel:
    lab = QtWidgets.QLabel(text)
    lab.setAlignment(QtCore.Qt.AlignCenter)
    lab.setWordWrap(True)
    lab.setStyleSheet(f"font-size:{size}px; font-weight:bold;")
    return lab


def _clear(layout: QtWidgets.QLayout) -> None:
    while layout.count():
        w = layout.takeAt(0).widget()
        if w is not None:
            w.hide()          # deleteLater() only runs later; hide now so pages never overlap
            w.deleteLater()


def build_schedule(rounds: int, hold_s: float, relax_s: float) -> list[tuple[str, str | None, float, int]]:
    """Phases (kind, gesture key, duration, round): start rest, then per round and gesture
    prep -> hold -> relax."""
    phases = [("start", None, START_REST_S, 0)]
    for r in range(1, rounds + 1):
        for _, key, _, _ in GE.GESTURES:
            phases += [("prep", key, PREP_S, r), ("hold", key, hold_s, r), ("relax", key, relax_s, r)]
    return phases


# ----------------------------------------------------------------------------- panel
class GestureGuide(QtWidgets.QWidget):
    finished = QtCore.Signal()

    def __init__(self, viewer) -> None:
        super().__init__()
        self.v = viewer
        self.beeper = Beeper(self)
        self.step = 0
        self.phase = ""
        self.subject: dict = {}
        self.session_dir: Path | None = None
        self.session: dict = {}
        self.attempt = 0
        self.last_folder: Path | None = None
        lay = QtWidgets.QHBoxLayout(self)
        self.progress = QtWidgets.QListWidget()
        self.progress.setFixedWidth(150)
        self.progress.setFocusPolicy(QtCore.Qt.NoFocus)
        self.progress.setSelectionMode(QtWidgets.QAbstractItemView.NoSelection)
        lay.addWidget(self.progress)
        right = QtWidgets.QVBoxLayout()
        self.title = QtWidgets.QLabel()
        self.title.setStyleSheet("font-size:22px; font-weight:bold;")
        right.addWidget(self.title)
        host = QtWidgets.QWidget()
        self.page_layout = QtWidgets.QVBoxLayout(host)
        self.page_layout.setContentsMargins(0, 0, 0, 0)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(host)
        right.addWidget(scroll, 1)
        nav = QtWidgets.QHBoxLayout()
        self.back_btn = QtWidgets.QPushButton("← 上一步")
        self.back_btn.clicked.connect(self._back)
        self.exit_btn = QtWidgets.QPushButton("退出采集模式")
        self.exit_btn.clicked.connect(self._exit)
        self.next_btn = QtWidgets.QPushButton("下一步 →")
        self.next_btn.setStyleSheet("font-size:16px; padding:6px 18px;")
        self.next_btn.clicked.connect(self._next)
        nav.addWidget(self.back_btn)
        nav.addStretch(1)
        nav.addWidget(self.exit_btn)
        nav.addWidget(self.next_btn)
        right.addLayout(nav)
        lay.addLayout(right, 1)
        self.tick = QtCore.QTimer(self, interval=50, timeout=self._on_tick)

    # ------------------------------------------------------------------ frame
    def start(self) -> None:
        self.step, self.phase, self.attempt = 0, "", 0
        self.session_dir, self.session = None, {}
        self._show_step()
        self.tick.start()

    def stop(self) -> None:
        self.tick.stop()

    def _key(self) -> str:
        return STEPS[self.step][0]

    def _show_step(self) -> None:
        self.phase = ""
        key = self._key()
        self.title.setText(f"手势采集  ·  {STEPS[self.step][1]}")
        self.progress.clear()
        for i, (_, name) in enumerate(STEPS):
            item = QtWidgets.QListWidgetItem(("√ " if i < self.step else "→ " if i == self.step else "   ") + f"{i + 1} {name}")
            if i == self.step:
                item.setBackground(QtGui.QColor("#d0e8ff"))
            self.progress.addItem(item)
        _clear(self.page_layout)
        page = QtWidgets.QWidget()
        self.page_layout.addWidget(page)
        getattr(self, f"_page_{key}")(QtWidgets.QVBoxLayout(page))
        self.back_btn.setVisible(key in ("electrodes", "check"))
        self.next_btn.setText("完成" if key == "result" else "下一步 →")
        self._refresh_next()

    def _refresh_next(self) -> None:
        key = self._key()
        ok = self.v.recorder is None and self.phase not in ("checking",)
        if key == "electrodes":
            ok = ok and all(cb.isChecked() for cb in self.checklist)
        elif key == "check":
            ok = ok and self.check_ok
        elif key == "collect":
            ok = False  # moves on by itself after the recording
        self.next_btn.setEnabled(ok)

    def _next(self) -> None:
        key = self._key()
        if key == "subject" and not self._save_subject():
            return
        if key == "result":
            self._finish()
            return
        self.step += 1
        self._show_step()

    def _back(self) -> None:
        if self.v.recorder is None and self.step > 0:
            self.step -= 1
            self._show_step()

    def _exit(self) -> None:
        if self.v.recorder is not None:
            if QtWidgets.QMessageBox.question(self, "退出采集模式", "正在录制，确定中止？已录部分会保留并标记为中止。") \
                    != QtWidgets.QMessageBox.Yes:
                return
            self.v.recorder.event("aborted")
            self.v.stop_recording({"aborted": True})
        self.stop()
        self.finished.emit()

    def _save_session(self) -> None:
        if self.session_dir:
            self.session_dir.mkdir(parents=True, exist_ok=True)
            (self.session_dir / "session.json").write_text(json.dumps(self.session, ensure_ascii=False, indent=2), "utf-8")

    # ------------------------------------------------------------------ 1 subject
    def _page_subject(self, lay: QtWidgets.QVBoxLayout) -> None:
        lay.addWidget(_text("编号不写姓名。演示时用谁的手臂，就用谁的数据校准。"))
        s = self.subject
        form = QtWidgets.QFormLayout()
        self.f_id = QtWidgets.QLineEdit(s.get("subject_id", "S01"))
        self.f_arm = QtWidgets.QComboBox()
        self.f_arm.addItems(["右臂", "左臂"])
        self.f_arm.setCurrentText(s.get("arm_text", "右臂"))
        self.f_hand = QtWidgets.QComboBox()
        self.f_hand.addItems(["右手", "左手"])
        self.f_hand.setCurrentText(s.get("handedness", "右手"))
        self.f_medium = QtWidgets.QComboBox()
        self.f_medium.addItems(["导电膏", "生理盐水", "无"])
        self.f_medium.setCurrentText(s.get("contact_medium", "导电膏"))
        self.f_root = QtWidgets.QLineEdit(s.get("data_root", str(self.v.data_root)))
        self.f_notes = QtWidgets.QLineEdit(s.get("notes", ""))
        for label, w in (("被测者编号", self.f_id), ("测试手臂", self.f_arm), ("惯用手", self.f_hand),
                         ("导电介质", self.f_medium), ("数据根目录", self.f_root), ("备注（可空）", self.f_notes)):
            form.addRow(label, w)
        box = QtWidgets.QWidget()
        box.setLayout(form)
        lay.addWidget(box)
        lay.addStretch(1)

    def _save_subject(self) -> bool:
        sid = self.f_id.text().strip()
        if not sid or " " in sid:
            QtWidgets.QMessageBox.warning(self, "被测者信息", "请填写编号（不含空格），例如 S01。")
            return False
        self.subject = {"subject_id": sid, "arm": "R" if self.f_arm.currentText() == "右臂" else "L",
                        "arm_text": self.f_arm.currentText(), "handedness": self.f_hand.currentText(),
                        "contact_medium": self.f_medium.currentText(), "data_root": self.f_root.text(),
                        "notes": self.f_notes.text()}
        self.v.data_root = Path(self.f_root.text())
        self.session_dir = next_session_dir(Path(self.f_root.text()), sid)
        self.session = {"subject": {k: v for k, v in self.subject.items() if k != "data_root"},
                        "created_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
                        "task": "two-channel forearm gestures (rest / fist / flexion / extension)",
                        "placement_guide": "hardware/docs/贴放指引-前臂双通道手势.md", "recordings": []}
        self._save_session()
        return True

    # ------------------------------------------------------------------ 2 electrodes
    def _page_electrodes(self, lay: QtWidgets.QVBoxLayout) -> None:
        lay.addWidget(_text(f"<b>{self.subject.get('arm_text', '右臂')}</b>，被测者坐着，前臂平放、手心朝上。"
                            "按图贴好后逐项勾选（左臂与图镜像）。"))
        try:
            from PySide6.QtSvgWidgets import QSvgWidget
            if PLACEMENT_SVG.exists():
                svg = QSvgWidget(str(PLACEMENT_SVG))
                svg.setMinimumHeight(420)
                ratio = svg.renderer().defaultSize()
                svg.setFixedHeight(int(560 * ratio.height() / max(1, ratio.width())) if ratio.width() else 460)
                svg.setMaximumWidth(560)
                lay.addWidget(svg)
        except ImportError:
            lay.addWidget(_text(f"贴放示意图：{PLACEMENT_SVG}"))
        self.checklist = []
        for t in CHECKLIST:
            cb = QtWidgets.QCheckBox(t)
            cb.setStyleSheet("font-size:15px;")
            cb.toggled.connect(self._refresh_next)
            self.checklist.append(cb)
            lay.addWidget(cb)
        lay.addStretch(1)

    # ------------------------------------------------------------------ 3 check
    def _page_check(self, lay: QtWidgets.QVBoxLayout) -> None:
        self.check_ok = False
        self.v.apply_standard_params(STD_PARAMS)
        lay.addWidget(_text("被测者放松，贴好后先静置 1 分钟。下面三项变成 ✅ 后点“开始动作检查”："
                            "程序会依次提示 <b>静息 → 屈腕 → 伸腕</b>，各 3 秒，自动判断两路信号是否正确。"))
        self.live = [QtWidgets.QLabel() for _ in range(4)]
        for lab in self.live:
            lab.setStyleSheet("font-size:16px;")
            lay.addWidget(lab)
        row = QtWidgets.QHBoxLayout()
        self.check_btn = QtWidgets.QPushButton("开始动作检查")
        self.check_btn.setStyleSheet("font-size:16px; padding:6px;")
        self.check_btn.clicked.connect(self._start_check)
        fix = QtWidgets.QPushButton("重新设置参数")
        fix.clicked.connect(lambda: self.v.apply_standard_params(STD_PARAMS))
        row.addWidget(self.check_btn)
        row.addWidget(fix)
        row.addStretch(1)
        lay.addLayout(row)
        self.check_big = _big("", 40)
        self.check_big.setMinimumHeight(90)
        lay.addWidget(self.check_big)
        self.check_result = _text("", 15)
        lay.addWidget(self.check_result)
        lay.addStretch(1)

    def _live_checks(self) -> list[bool]:
        info = self.v.info
        ok_conn = self.v.ready_to_record()
        ok_par = bool(info and (info.rate_sps, info.pga_gain, info.input_idx) == (2000, 6, 0))
        enabled, recent = self.v.lead_off_recent(3)
        ok_lead = ok_par and enabled and recent == 0
        rms = self.v.recent_rms(1.0)
        texts = ["设备已连接、原始码流正常",
                 "参数：2000 SPS、PGA 6、电极输入" + ("" if ok_par else "（不对时点“重新设置参数”）"),
                 "导联全部接触：最近 3 s 无脱落" + ("" if ok_lead or not ok_par else f"（脱落：{P.lead_off_text(recent)}）")]
        for lab, ok, t in zip(self.live, (ok_conn, ok_par, ok_lead), texts):
            lab.setText(("✅ " if ok else "⬜ ") + t)
        self.live[3].setText("实时 RMS（最近 1 s）：" + (f"CH1 {rms[0]:.1f} µV，CH2 {rms[1]:.1f} µV" if rms is not None else "—"))
        return [ok_conn, ok_par, ok_lead]

    def _start_check(self) -> None:
        if not all(self._live_checks()):
            QtWidgets.QMessageBox.information(self, "动作检查", "前三项都通过后再开始。")
            return
        self.check_ok = False
        self.check_plan = [("rest", "静息：完全放松"), ("flexion", "屈腕：手掌向内勾"), ("extension", "伸腕：手背上翘")]
        self.check_k, self.check_rms = 0, {}
        self.phase, self.phase_t0 = "checking", time.monotonic()
        self.check_btn.setEnabled(False)
        self.check_result.setText("")
        self.beeper.play("go")

    def _tick_check(self) -> None:
        self._live_checks()
        if self.phase != "checking":
            self._refresh_next()
            return
        key, prompt = self.check_plan[self.check_k]
        left = CHECK_PHASE_S - (time.monotonic() - self.phase_t0)
        self.check_big.setText(f"{prompt}  {math.ceil(left)}")
        self.check_big.setStyleSheet(f"font-size:40px; font-weight:bold; color:white; background:{COLORS[key]};")
        if left <= 0:
            rms = self.v.recent_rms(2.0)   # last 2 s of the 3 s phase (skip the reaction time)
            self.check_rms[key] = rms
            self.check_k += 1
            if self.check_k < len(self.check_plan):
                self.phase_t0 = time.monotonic()
                self.beeper.play("go")
            else:
                self.beeper.play("relax")
                self.phase = "checked"
                self._judge_check()
        self._refresh_next()

    def _judge_check(self) -> None:
        r = self.check_rms
        self.check_big.setStyleSheet("font-size:26px; font-weight:bold;")
        self.check_btn.setEnabled(True)
        self.check_btn.setText("重新检查")
        if any(v is None for v in r.values()):
            self.check_big.setText("检查期间有丢样或断线，请重做")
            return
        rest, flex, ext = r["rest"], r["flexion"], r["extension"]
        gain_flex, gain_ext = flex / rest, ext / rest
        lines = [f"静息 RMS：CH1 {rest[0]:.1f}，CH2 {rest[1]:.1f} µV",
                 f"屈腕 / 静息：CH1 {gain_flex[0]:.1f} 倍，CH2 {gain_flex[1]:.1f} 倍",
                 f"伸腕 / 静息：CH1 {gain_ext[0]:.1f} 倍，CH2 {gain_ext[1]:.1f} 倍"]
        flex_ok = gain_flex[0] >= 3 and flex[0] / max(rest[0], 1e-9) > flex[1] / max(rest[1], 1e-9)
        ext_ok = gain_ext[1] >= 3 and ext[1] / max(rest[1], 1e-9) > ext[0] / max(rest[0], 1e-9)
        if flex_ok and ext_ok:
            self.check_ok = True
            verdict = "✅ 通过：屈腕时 CH1 升高、伸腕时 CH2 升高"
        elif gain_flex[1] > gain_flex[0] and gain_ext[0] > gain_ext[1]:
            verdict = "❌ 两块板像是贴反了：屈腕时 CH2 更高、伸腕时 CH1 更高。交换两块板的位置（或交换接线）后重新检查"
        else:
            tips = []
            if not flex_ok:
                tips.append("屈腕时 CH1 升高不明显：CH1 往小指侧挪 1–2 cm，屈腕做足")
            if not ext_ok:
                tips.append("伸腕时 CH2 升高不明显：CH2 往拇指侧或背侧中线挪 1–2 cm，伸腕做足")
            if max(rest) > 30:
                tips.append("静息噪声偏大：补导电膏、压紧绷带、远离充电器")
            verdict = "❌ 未通过。" + "；".join(tips)
        self.check_big.setText(verdict)
        self.check_result.setText("<br>".join(lines))
        if not self.check_ok:
            skip = QtWidgets.QMessageBox.question(
                self, "动作检查", verdict + "\n\n建议调整后重新检查。仍要跳过检查继续吗？")
            if skip == QtWidgets.QMessageBox.Yes:
                self.check_ok = True
                self.session.setdefault("notes", []).append("action check skipped: " + verdict)
                self._save_session()
        self._refresh_next()

    # ------------------------------------------------------------------ 4 collect
    def _page_collect(self, lay: QtWidgets.QVBoxLayout) -> None:
        lay.addWidget(_text(
            "被测者前臂平放在桌上、手心朝上，眼睛看屏幕。每一轮依次做 <b>静息、握拳、屈腕、伸腕</b>：屏幕先提示"
            "“准备”，<b>提示音一响就做动作并保持</b>，再响一声后放松。动作幅度每次尽量一致。操作员只需观察，"
            "动作做错时点“中止”，重新开始即可。"))
        form = QtWidgets.QFormLayout()
        self.f_rounds = QtWidgets.QSpinBox()
        self.f_rounds.setRange(2, 10)
        self.f_rounds.setValue(5)
        self.f_hold = QtWidgets.QDoubleSpinBox()
        self.f_hold.setRange(2, 8)
        self.f_hold.setValue(3)
        self.f_relax = QtWidgets.QDoubleSpinBox()
        self.f_relax.setRange(2, 8)
        self.f_relax.setValue(3)
        form.addRow("轮数", self.f_rounds)
        form.addRow("每个动作保持 s", self.f_hold)
        form.addRow("动作之间放松 s", self.f_relax)
        box = QtWidgets.QWidget()
        box.setLayout(form)
        lay.addWidget(box)
        self.total_label = _text("")
        lay.addWidget(self.total_label)
        for w in (self.f_rounds, self.f_hold, self.f_relax):
            w.valueChanged.connect(self._update_total)
        self._update_total()
        row = QtWidgets.QHBoxLayout()
        self.collect_btn = QtWidgets.QPushButton("开始采集")
        self.collect_btn.setStyleSheet("font-size:18px; padding:8px;")
        self.collect_btn.clicked.connect(self._start_collect)
        self.abort_btn = QtWidgets.QPushButton("中止")
        self.abort_btn.setEnabled(False)
        self.abort_btn.clicked.connect(self._abort_collect)
        row.addWidget(self.collect_btn)
        row.addWidget(self.abort_btn)
        row.addStretch(1)
        lay.addLayout(row)
        self.prompt = _big("", 64)
        self.prompt.setMinimumHeight(150)
        lay.addWidget(self.prompt)
        self.bar = QtWidgets.QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setMaximumHeight(14)
        lay.addWidget(self.bar)
        self.sub = _big("", 20)
        lay.addWidget(self.sub)
        lay.addStretch(1)

    def _update_total(self) -> None:
        sched = build_schedule(self.f_rounds.value(), self.f_hold.value(), self.f_relax.value())
        total = sum(p[2] for p in sched)
        self.total_label.setText(f"全程约 <b>{total / 60:.1f} 分钟</b>，共 {self.f_rounds.value() * 4} 次动作。")

    def _start_collect(self) -> None:
        enabled, recent = self.v.lead_off_recent(3)
        if enabled and recent:
            QtWidgets.QMessageBox.warning(self, "手势采集", f"导联脱落：{P.lead_off_text(recent)}，请先处理。")
            return
        if not self.v.ready_to_record():
            QtWidgets.QMessageBox.warning(self, "手势采集", "设备未连接或没有数据流。")
            return
        self.attempt += 1
        name = f"gestures_{self.attempt}"
        while (self.session_dir / name).exists():
            self.attempt += 1
            name = f"gestures_{self.attempt}"
        self.schedule = build_schedule(self.f_rounds.value(), self.f_hold.value(), self.f_relax.value())
        self.v.start_recording(self.session_dir / name, {
            "subject_id": self.subject["subject_id"], "recording": name, "arm": self.subject["arm"],
            "contact_medium": self.subject["contact_medium"], "protocol": "guided_gestures",
            "gestures": {key: code for code, key, _, _ in GE.GESTURES},
            "rounds": self.f_rounds.value(), "hold_s": self.f_hold.value(), "relax_s": self.f_relax.value(),
            "prep_s": PREP_S, "label_events": "round_start:<r>, gesture_start:<key>, gesture_end:<key>",
            "placement": "forearm: CH1 palmar flexor centre, CH2 dorsal-radial wrist extensors",
            "host_tool": "hardware/tools/viewer (guided gestures)",
        })
        self.session["recordings"].append({"name": name})
        self._save_session()
        self.k, self.phase, self.phase_t0 = -1, "collecting", time.monotonic()
        self.total_s = sum(p[2] for p in self.schedule)
        self.collect_t0 = time.monotonic()
        for w in (self.f_rounds, self.f_hold, self.f_relax, self.collect_btn):
            w.setEnabled(False)
        self.abort_btn.setEnabled(True)
        self.back_btn.setEnabled(False)
        self._enter_phase(0)

    def _enter_phase(self, k: int) -> None:
        rec = self.v.recorder
        prev = self.schedule[self.k] if self.k >= 0 else None
        if prev and prev[0] == "hold":
            rec.event(f"gesture_end:{prev[1]}")
            self.beeper.play("relax")
        self.k = k
        self.phase_t0 = time.monotonic()
        kind, key, _, r = self.schedule[k]
        if kind == "prep" and key == GE.GESTURES[0][1]:
            rec.event(f"round_start:{r}")
        if kind == "hold":
            rec.event(f"gesture_start:{key}")
            self.beeper.play("go")

    def _tick_collect(self) -> None:
        if self.phase != "collecting":
            self._refresh_next()
            return
        kind, key, dur, r = self.schedule[self.k]
        left = dur - (time.monotonic() - self.phase_t0)
        names = {k: (n, ins) for _, k, n, ins in GE.GESTURES}
        if kind == "start":
            self._show_prompt("准备开始，手放松", "#455a64", f"{math.ceil(left)}")
        elif kind == "prep":
            self._show_prompt(f"准备：{names[key][0]}", "#9e9e9e", f"{names[key][1]}    {math.ceil(left)}")
        elif kind == "hold":
            self._show_prompt(f"{names[key][0]}  保持", COLORS[key], f"{names[key][1]}    {math.ceil(left)}")
        else:
            nxt = next((p for p in self.schedule[self.k + 1:] if p[0] == "hold"), None)
            self._show_prompt("放松", "#eceff1", f"下一个：{names[nxt[1]][0]}" if nxt else "最后一个", dark=True)
        done = time.monotonic() - self.collect_t0
        self.bar.setValue(int(100 * done / self.total_s))
        self.sub.setText(f"第 {max(1, r)} / {self.f_rounds.value()} 轮    已用 {int(done)} s / 约 {int(self.total_s)} s")
        if left <= 0:
            if self.k + 1 < len(self.schedule):
                self._enter_phase(self.k + 1)
            else:
                self._finish_collect()

    def _show_prompt(self, text: str, color: str, sub: str, dark: bool = False) -> None:
        self.prompt.setText(f"{text}<br><span style='font-size:22px'>{sub}</span>")
        self.prompt.setTextFormat(QtCore.Qt.RichText)
        self.prompt.setStyleSheet(f"font-size:56px; font-weight:bold; color:{'#333' if dark else 'white'}; "
                                  f"background:{color}; border-radius:8px;")

    def _finish_collect(self) -> None:
        kind, key, _, _ = self.schedule[self.k]
        if kind == "hold":
            self.v.recorder.event(f"gesture_end:{key}")
        self.last_folder = self.v.stop_recording({})
        self.phase = "done"
        self.beeper.play("relax")
        self.step += 1
        self._show_step()

    def _abort_collect(self) -> None:
        if self.v.recorder is not None:
            self.v.recorder.event("aborted")
            self.v.stop_recording({"aborted": True})
        self.phase = ""
        self._show_step()   # same step again: settings unlocked, ready to restart

    # ------------------------------------------------------------------ 5 result
    def _page_result(self, lay: QtWidgets.QVBoxLayout) -> None:
        folder = self.last_folder
        res = GE.evaluate(load_recording(folder))
        status, advice = GE.verdict(res)
        meta_path = folder / "meta.json"
        meta = json.loads(meta_path.read_text("utf-8"))
        meta["quick_eval"] = {**res, "status": status, "advice": advice}
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), "utf-8")
        for r in self.session["recordings"]:
            if r["name"] == folder.name:
                r.update(status=status, accuracy=res.get("accuracy"))
        self._save_session()
        head = {"pass": "✅", "warn": "⚠️", "fail": "❌"}[status]
        acc = f"{res['accuracy'] * 100:.1f} %" if "accuracy" in res else "—"
        lay.addWidget(_big(f"{head} 4 类准确率 {acc}", 30))
        lay.addWidget(_text(advice, 16))
        if "confusion" in res:
            t = QtWidgets.QTableWidget(4, 5)
            t.setHorizontalHeaderLabels(res["labels"] + ["召回"])
            t.setVerticalHeaderLabels([f"实际 {n}" for n in res["labels"]])
            t.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
            for i, row in enumerate(res["confusion"]):
                for j, v in enumerate(row):
                    t.setItem(i, j, QtWidgets.QTableWidgetItem(str(v)))
                t.setItem(i, 4, QtWidgets.QTableWidgetItem(f"{res['recall'][res['labels'][i]] * 100:.0f} %"))
            t.resizeColumnsToContents()
            t.setMaximumHeight(170)
            lay.addWidget(_text("混淆矩阵（行 = 实际动作，列 = 识别结果；留一轮交叉验证，每 50 ms 一个窗）："))
            lay.addWidget(t)
        act = res.get("activity_x_rest", {})
        if act:
            lay.addWidget(_text("各动作的信号强度（相对静息的倍数）：" + "；".join(
                f"{n} CH1 {v[0]:.1f}、CH2 {v[1]:.1f}" for n, v in act.items())
                + f"<br>静息 RMS：CH1 {res['rest_rms_uv'][0]:.1f} µV，CH2 {res['rest_rms_uv'][1]:.1f} µV"))
        lay.addWidget(_text(f"数据：{folder}<br>结果已写入 meta.json 的 quick_eval。"))
        row = QtWidgets.QHBoxLayout()
        again = QtWidgets.QPushButton("再录一组")
        again.clicked.connect(self._again)
        open_btn = QtWidgets.QPushButton("打开数据文件夹")
        open_btn.clicked.connect(lambda: QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(folder.parent))))
        row.addWidget(again)
        row.addWidget(open_btn)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addStretch(1)

    def _again(self) -> None:
        self.step = [k for k, _ in STEPS].index("collect")
        self._show_step()

    def _finish(self) -> None:
        self.session["finished_at"] = _dt.datetime.now().astimezone().isoformat(timespec="seconds")
        self._save_session()
        self.stop()
        self.finished.emit()

    # ------------------------------------------------------------------ tick
    def _on_tick(self) -> None:
        fn = getattr(self, f"_tick_{self._key()}", None)
        if fn:
            fn()
        if self.phase == "collecting" and self.v.recorder is None:
            self.phase = ""
            QtWidgets.QMessageBox.warning(self, "录制中断", "录制被中断（设备断开或串口错误），已录部分保留。重新连接后再录一组。")
            self._show_step()
