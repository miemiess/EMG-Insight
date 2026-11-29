"""Acquisition mode panels.

AcquisitionWizard: a step-by-step guide for the operator (collection guide sections 3-5),
driven by a protocol dict:
  - "zenodo": the fixed protocol that mirrors Zenodo trial_5 / trial_6 (30 bpm, MVC, ratings);
  - "my":     the operator's own curl protocol, set on the first page and remembered.
Every recording is timed by the program: events (rest_start, mvc_go_k, exercise_start, ...)
are written automatically, recordings stop by themselves, and "next" stays disabled until
the step's preconditions are met. The operator watches and presses buttons.

FreePanel: plain recording (start / stop, markers, ratings), as before acquisition mode existed.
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

import protocol as P
import quality as Q
from recording import load_recording, next_session_dir

STEP_NAMES = {
    "protocol": "方案设置", "subject": "被测者信息", "electrodes": "贴电极", "check": "设备与信号检查",
    "mvc": "MVC（最大用力）", "rest": "休息", "trial": "疲劳试验", "quality": "质量检查",
}
REST_RECORD_S = 20
MVC_TOTAL_S = 40
MVC_GO_S = (5, 19, 33)          # three 4 s contractions, 10 s apart
MVC_HOLD_S = 4
REST_BETWEEN_S = 300
TRIAL_REST_S = 10
TRIAL_AFTER_S = 5
TRIAL_LIMIT_S = 600
BEAT_MS = 2000                  # 30 bpm: one beat up, one beat down
STD_PARAMS = (4, 4, 0)          # 2000 SPS, PGA 6, electrodes
GRIPS = ["对握（拇指朝上）", "反握（掌心朝上）", "正握（掌心朝下）"]


def zenodo_protocol() -> dict:
    """Fixed protocol mirroring Zenodo trial_5 / trial_6 (read at call time so tests can shorten it)."""
    return dict(kind="zenodo", name="Zenodo 采集", bpm=30, grip=GRIPS[0], rest_check=True, mvc=True,
                rest_after_mvc_s=REST_BETWEEN_S, trial_rest_s=TRIAL_REST_S, trial_limit_s=TRIAL_LIMIT_S,
                ratings=True, prefix=None, load_kg=None, notes="")


# Default own protocol: short, clear fatigue, still comparable with Zenodo (same tempo and windows).
#   30 bpm          2 s up + 2 s down, as Zenodo: one repetition per 4 s analysis window
#   supinated grip  classic biceps curl, stronger biceps activation than the neutral grip
#   3 kg            heavier than Zenodo (~15 % MVC) -> about 20-30 % MVC, fatigue within 2-4 min
#   MVC + 2 min     MVC is three 4 s efforts; 2 min recovery is enough (Zenodo used 5 min)
#   5 min cap       safety limit; most people lose the tempo earlier with this load
#   ratings on      the 0/1/2 label is what the models learn
MY_DEFAULT = dict(kind="my", name="MY 弯举（30 bpm 反握）", bpm=30, grip=GRIPS[1], rest_check=True, mvc=True,
                  rest_after_mvc_s=120, trial_rest_s=10, trial_limit_s=300, ratings=True, prefix="curl",
                  load_kg=3.0, notes="30 bpm 反握弯举，3 kg 起（按 %MVC 20–30 % 调整），做到跟不上节拍为止")


def load_my_protocol() -> dict:
    raw = QtCore.QSettings("EMGInsight", "viewer").value("my_protocol", "")
    proto = dict(MY_DEFAULT)
    if raw:
        try:
            proto.update({k: v for k, v in json.loads(raw).items() if k in MY_DEFAULT})
        except (ValueError, TypeError):
            pass
    proto["kind"] = "my"
    return proto


def save_my_protocol(proto: dict) -> None:
    QtCore.QSettings("EMGInsight", "viewer").setValue("my_protocol", json.dumps(proto, ensure_ascii=False))

RATING_SCRIPT = (
    "“接下来你会跟着节拍器反复弯举这个哑铃，一直做到实在跟不上为止。整个过程中请留意手臂的感觉。<br>"
    "刚开始是 <b>0 级：没有疲劳</b>。<br>"
    "当你开始感到手臂发酸、发沉，但还能比较轻松地跟上节拍时，说 <b>‘1’</b>，这是 <b>1 级：开始疲劳</b>。<br>"
    "当你明显吃力、要很用力才能跟上节拍时，说 <b>‘2’</b>，这是 <b>2 级：疲劳</b>。<br>"
    "等级只能往上走，说出口就不能撤回。说了 2 之后<b>请继续做</b>，一直做到实在跟不上为止。"
    "中途感觉疼痛或不舒服，随时说‘停’。”"
)
END_REASONS = [
    ("cadence_lost", "连续 2 次跟不上节拍"),
    ("range_lost", "连续 2 次屈肘到不了顶"),
    ("subject_stop", "被测者主动说“停”"),
    ("discomfort", "疼痛、头晕等不适（安全终止）"),
]
STATUS_ICON = {Q.PASS: "✅", Q.WARN: "⚠️", Q.FAIL: "❌", Q.INFO: "ℹ️"}


# ----------------------------------------------------------------------------- sounds
class Beeper:
    """Short tones for the metronome and MVC prompts; silent if QtMultimedia is unavailable."""

    def __init__(self, parent: QtCore.QObject) -> None:
        self.effects = {}
        try:
            from PySide6.QtMultimedia import QSoundEffect
        except ImportError:
            return
        folder = Path(tempfile.gettempdir()) / "emginsight_viewer_tones"
        folder.mkdir(exist_ok=True)
        for name, freq, ms in (("up", 1320, 90), ("down", 880, 90), ("go", 1000, 350), ("relax", 600, 350)):
            path = folder / f"{name}.wav"
            if not path.exists():
                _write_tone(path, freq, ms)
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


def _write_tone(path: Path, freq: float, ms: int, rate: int = 22050) -> None:
    n = int(rate * ms / 1000)
    t = np.arange(n) / rate
    fade = np.minimum(1, np.minimum(t, t[::-1]) / 0.01)
    data = (0.6 * 32767 * np.sin(2 * math.pi * freq * t) * fade).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(data.tobytes())


# ----------------------------------------------------------------------------- helpers
def _big(text: str = "", size: int = 28, color: str = "#222") -> QtWidgets.QLabel:
    lab = QtWidgets.QLabel(text)
    lab.setAlignment(QtCore.Qt.AlignCenter)
    lab.setStyleSheet(f"font-size:{size}px; font-weight:bold; color:{color};")
    return lab


def _text(html: str) -> QtWidgets.QLabel:
    lab = QtWidgets.QLabel(html)
    lab.setWordWrap(True)
    lab.setTextFormat(QtCore.Qt.RichText)
    lab.setStyleSheet("font-size:15px;")
    return lab


def _check_table(checks: list[Q.Check]) -> QtWidgets.QTableWidget:
    t = QtWidgets.QTableWidget(len(checks), 4)
    t.setHorizontalHeaderLabels(["结果", "检查项", "数值", "标准"])
    t.verticalHeader().setVisible(False)
    t.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
    for r, c in enumerate(checks):
        for col, v in enumerate((STATUS_ICON[c.status], c.name, c.value, c.criterion)):
            t.setItem(r, col, QtWidgets.QTableWidgetItem(v))
    t.resizeColumnsToContents()
    t.horizontalHeader().setStretchLastSection(True)
    return t


def _fmt(sec: float) -> str:
    sec = max(0, int(sec))
    return f"{sec // 60:d}:{sec % 60:02d}"


# ----------------------------------------------------------------------------- wizard
class AcquisitionWizard(QtWidgets.QWidget):
    finished = QtCore.Signal()

    def __init__(self, viewer, kind: str = "zenodo") -> None:
        super().__init__()
        self.v = viewer
        self.kind = kind
        self.p = zenodo_protocol() if kind == "zenodo" else load_my_protocol()
        self.steps: list[str] = []
        self.beeper = Beeper(self)
        self.step = 0
        self.arm = "R"
        self.session_dir: Path | None = None
        self.session: dict = {}
        self.subject: dict = {}
        self.mvc_ref: list[float] | None = None
        self.phase = ""              # sub-state of the current step
        self.phase_t0 = 0.0
        self.last_trial_end = 0.0
        self.attempt: dict[str, int] = {}
        self._build()
        self.tick = QtCore.QTimer(self, interval=100, timeout=self._on_tick)
        self.metro = QtCore.QTimer(self, interval=BEAT_MS, timeout=self._on_beat)
        self.metro.setTimerType(QtCore.Qt.PreciseTimer)
        self.beat_up = True
        # Rating keys are enabled only while the subject is exercising (they would otherwise
        # swallow digits and Backspace typed into the subject form).
        self.shortcuts = []
        for key, fn in (("1", lambda: self._rate(1)), ("2", lambda: self._rate(2)),
                        ("Backspace", self._undo_rating)):
            sc = QtGui.QShortcut(QtGui.QKeySequence(key), self, activated=fn)
            sc.setContext(QtCore.Qt.WindowShortcut)
            sc.setEnabled(False)
            self.shortcuts.append(sc)

    # ------------------------------------------------------------------ frame
    def _build(self) -> None:
        lay = QtWidgets.QHBoxLayout(self)
        self.progress = QtWidgets.QListWidget()
        self.progress.setFixedWidth(170)
        self.progress.setFocusPolicy(QtCore.Qt.NoFocus)
        self.progress.setSelectionMode(QtWidgets.QAbstractItemView.NoSelection)
        lay.addWidget(self.progress)
        right = QtWidgets.QVBoxLayout()
        self.title = QtWidgets.QLabel()
        self.title.setStyleSheet("font-size:22px; font-weight:bold;")
        right.addWidget(self.title)
        self.page_host = QtWidgets.QWidget()
        self.page_layout = QtWidgets.QVBoxLayout(self.page_host)
        self.page_layout.setContentsMargins(0, 0, 0, 0)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.page_host)
        right.addWidget(scroll, 1)
        nav = QtWidgets.QHBoxLayout()
        self.back_btn = QtWidgets.QPushButton("◀ 上一步")
        self.back_btn.clicked.connect(self._back)
        self.next_btn = QtWidgets.QPushButton("下一步 ▶")
        self.next_btn.setStyleSheet("font-size:16px; padding:6px 18px;")
        self.next_btn.clicked.connect(self._next)
        self.exit_btn = QtWidgets.QPushButton("退出采集模式")
        self.exit_btn.clicked.connect(self._exit)
        nav.addWidget(self.back_btn)
        nav.addStretch(1)
        nav.addWidget(self.exit_btn)
        nav.addWidget(self.next_btn)
        right.addLayout(nav)
        lay.addLayout(right, 1)

    def _compute_steps(self) -> None:
        p = self.p
        self.steps = (["protocol"] if self.kind == "my" else []) + ["subject", "electrodes"] \
            + (["check"] if p["rest_check"] else []) + (["mvc"] if p["mvc"] else []) \
            + (["rest"] if p["mvc"] and p["rest_after_mvc_s"] > 0 else []) + ["trial", "quality"]
        self.metro.setInterval(int(60000 / p["bpm"]))

    def _key(self) -> str:
        return self.steps[self.step]

    def start(self) -> None:
        self.p = zenodo_protocol() if self.kind == "zenodo" else load_my_protocol()
        self.step, self.arm, self.mvc_ref = 0, "R", None
        self.session_dir, self.session, self.attempt = None, {}, {}
        self._compute_steps()
        self._show_step()
        self.tick.start()

    def stop(self) -> None:
        self.tick.stop()
        self.metro.stop()

    def _set_rating_keys(self, on: bool) -> None:
        for sc in self.shortcuts:
            sc.setEnabled(on)

    def _show_step(self) -> None:
        self.metro.stop()
        self._set_rating_keys(False)
        self.phase = ""
        key = self._key()
        arm_text = "" if key in ("protocol", "subject") else ("  ·  右臂" if self.arm == "R" else "  ·  左臂")
        self.title.setText(f"{self.p['name']}  ·  {self._title(key)}{arm_text}")
        self.progress.clear()
        for i, k in enumerate(self.steps):
            t = self._title(k, i)
            item = QtWidgets.QListWidgetItem(("✔ " if i < self.step else "▶ " if i == self.step else "   ") + t)
            if i == self.step:
                item.setBackground(QtGui.QColor("#d0e8ff"))
            self.progress.addItem(item)
        while self.page_layout.count():
            w = self.page_layout.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        self.page = QtWidgets.QWidget()
        self.page_layout.addWidget(self.page)
        getattr(self, f"_page_{key}")(QtWidgets.QVBoxLayout(self.page))
        self.back_btn.setVisible(self.step > 0 and key in ("subject", "electrodes", "check")
                                 and not (key == "electrodes" and self.arm == "L"))
        self.next_btn.setText("完成" if key == "quality" else "下一步 ▶")
        self._refresh_next()

    def _title(self, key: str, i: int | None = None) -> str:
        name = STEP_NAMES[key]
        if key == "trial" and self.kind == "my":
            name = "弯举测试"
        if key == "rest":
            name = f"休息 {_fmt(self.p['rest_after_mvc_s'])}"
        return name if i is None else f"{i + 1} {name}"

    def _refresh_next(self) -> None:
        self.next_btn.setEnabled(self._can_next())

    def _can_next(self) -> bool:
        key = self._key()
        if self.v.recorder is not None:
            return False
        if key == "electrodes":
            return all(cb.isChecked() for cb in self.checklist)
        if key == "check":
            return self.phase == "rest_done" and self.rest_ok and self.fist_cb.isChecked()
        if key == "mvc":
            return self.phase == "done" and self.mvc_ok
        if key == "rest":
            return self.phase in ("done", "skipped")
        if key == "trial":
            return False  # moves on automatically after the recording
        return True

    def _next(self) -> None:
        key = self._key()
        if key == "protocol" and not self._save_protocol():
            return
        if key == "subject" and not self._save_subject():
            return
        if key == "quality":
            self._finish_session()
            return
        self.step += 1
        self._show_step()

    def _back(self) -> None:
        if self.step > 0 and self.v.recorder is None:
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

    # ------------------------------------------------------------------ session files
    def _rec_name(self, kind: str) -> str:
        trial = ("trial_5" if self.arm == "R" else "trial_6") if self.kind == "zenodo" \
            else f"{self.p['prefix']}_{self.arm}"
        base = {"rest": f"rest_{self.arm}", "mvc": f"MVC_{self.arm}", "trial": trial}[kind]
        n = self.attempt.get(base, 0) + 1
        self.attempt[base] = n
        return base if n == 1 else f"{base}_{n}"

    def _save_session(self) -> None:
        if self.session_dir:
            self.session_dir.mkdir(parents=True, exist_ok=True)
            (self.session_dir / "session.json").write_text(
                json.dumps(self.session, ensure_ascii=False, indent=2), "utf-8")

    def _start_rec(self, kind: str, extra: dict | None = None) -> bool:
        if not self.v.ready_to_record():
            QtWidgets.QMessageBox.warning(self, "无法录制", "设备未连接或没有数据流。")
            return False
        name = self._rec_name(kind)
        meta = {
            "subject_id": self.subject["subject_id"],
            "recording": name,
            "protocol": self.p["kind"],
            "protocol_params": self.p,
            "zenodo_equivalent": ("trial_5" if self.arm == "R" else "trial_6")
            if kind == "trial" and self.kind == "zenodo" else None,
            "arm": self.arm,
            "load_kg": self.subject["load_kg"],
            "grip": self.p["grip"],
            "metronome_bpm": self.p["bpm"],
            "electrode": "vendor_3pad_gold",
            "contact_medium": self.subject["contact_medium"],
            "rld": self.subject["rld"],
            "placement": "SENIAM 1/3 fossa-acromion; CH1 long head, CH2 short head",
            "host_tool": "hardware/tools/viewer (acquisition mode)",
        }
        meta.update(extra or {})
        self.v.start_recording(self.session_dir / name, meta)
        self.session.setdefault("recordings", []).append({"name": name, "kind": kind, "arm": self.arm})
        self._save_session()
        return True

    def _stop_rec(self, extra: dict | None = None) -> Path:
        return self.v.stop_recording(extra or {})

    def _record_result(self, folder: Path, checks: list[Q.Check], summary: dict) -> None:
        verdict = Q.overall(checks)
        meta_path = folder / "meta.json"
        meta = json.loads(meta_path.read_text("utf-8"))
        meta["quality"] = verdict
        meta["quality_checks"] = [c.__dict__ for c in checks]
        meta["quality_summary"] = summary
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), "utf-8")
        for r in self.session.get("recordings", []):
            if r["name"] == folder.name:
                r.update(quality=verdict, summary=summary)
        self._save_session()

    # ------------------------------------------------------------------ step 0: protocol (MY)
    def _page_protocol(self, lay: QtWidgets.QVBoxLayout) -> None:
        p = self.p
        lay.addWidget(_text("设置你自己的弯举测试方案。点“下一步”时保存，下次进入 MY 采集会沿用。"
                            "方案参数会写进每段录音的 meta.json 和 session.json。"))
        reset = QtWidgets.QPushButton("恢复默认方案")
        reset.clicked.connect(self._reset_protocol)
        lay.addWidget(reset, 0, QtCore.Qt.AlignLeft)
        form = QtWidgets.QFormLayout()
        self.pf = {
            "name": QtWidgets.QLineEdit(p["name"]),
            "bpm": _spin(10, 90, p["bpm"]),
            "load_kg": _dspin(0.5, 20, p["load_kg"] or 2.0, 0.5),
            "grip": _combo(GRIPS, p["grip"]),
            "rest_check": _combo(["是", "否"], "是" if p["rest_check"] else "否"),
            "mvc": _combo(["是", "否"], "是" if p["mvc"] else "否"),
            "rest_after_mvc_s": _spin(0, 900, p["rest_after_mvc_s"]),
            "trial_rest_s": _spin(3, 60, p["trial_rest_s"]),
            "trial_limit_s": _spin(30, 1800, p["trial_limit_s"]),
            "ratings": _combo(["是", "否"], "是" if p["ratings"] else "否"),
            "prefix": QtWidgets.QLineEdit(p["prefix"]),
            "notes": QtWidgets.QLineEdit(p["notes"]),
        }
        labels = {
            "name": "方案名称", "bpm": "节拍 bpm（一拍举起、一拍放下）", "load_kg": "默认负荷 kg", "grip": "握法",
            "rest_check": "做静息信号检查", "mvc": "做 MVC（用于 %MVC 归一化）", "rest_after_mvc_s": "MVC 后休息 s（0 = 不休息）",
            "trial_rest_s": "动作前静息 s", "trial_limit_s": "最长时长 s", "ratings": "记录疲劳评分 0/1/2",
            "prefix": "录音名前缀（如 curl → curl_R）", "notes": "方案说明",
        }
        for k, w in self.pf.items():
            form.addRow(labels[k], w)
        box = QtWidgets.QWidget()
        box.setLayout(form)
        lay.addWidget(box)
        lay.addStretch(1)

    def _reset_protocol(self) -> None:
        self.p = dict(MY_DEFAULT)
        self._show_step()

    def _save_protocol(self) -> bool:
        vals = {k: _value(w) for k, w in self.pf.items()}
        prefix = str(vals["prefix"]).strip()
        if not prefix or any(ch in prefix for ch in " \\/:*?\"<>|"):
            QtWidgets.QMessageBox.warning(self, "方案设置", "录音名前缀不能为空，也不能含空格或 \\ / : * ? \" < > |。")
            return False
        for k in ("rest_check", "mvc", "ratings"):
            vals[k] = vals[k] == "是"
        vals["prefix"] = prefix
        vals["name"] = str(vals["name"]).strip() or MY_DEFAULT["name"]
        vals["kind"] = "my"
        self.p = vals
        save_my_protocol(vals)
        self._compute_steps()  # steps depend on the protocol (MVC / rest check on or off)
        return True

    # ------------------------------------------------------------------ step 1: subject
    def _page_subject(self, lay: QtWidgets.QVBoxLayout) -> None:
        lay.addWidget(_text("先确认被测者已签知情同意书、48 小时内没有做上肢力量训练、没有上肢伤病或当天不适。"
                            "编号不写姓名，对照表另行保管。"))
        form = QtWidgets.QFormLayout()
        s = self.subject
        self.f = {
            "subject_id": QtWidgets.QLineEdit(s.get("subject_id", "S01")),
            "sex": _combo(["男", "女"], s.get("sex")),
            # optional measurements: 0 shows "未填" and is saved as null, never as a made-up default
            "age": _optional(90, s.get("age"), decimals=0),
            "weight_kg": _optional(200, s.get("weight_kg")),
            "height_cm": _optional(230, s.get("height_cm")),
            "handedness": _combo(["右手", "左手"], s.get("handedness")),
            "exercise": _combo(["是", "否"], s.get("exercise")),
            "workouts_per_week": _spin(0, 14, s.get("workouts_per_week", 2)),
            "coffee_today": _combo(["否", "是"], s.get("coffee_today")),
            "upper_training_48h": _combo(["否", "是"], s.get("upper_training_48h")),
            "arm_circumference_cm": _optional(70, s.get("arm_circumference_cm")),
            "load_kg": _dspin(0.5, 20, s.get("load_kg", self.p.get("load_kg") or 2.0), 0.5),
            "contact_medium": _combo(["导电膏", "生理盐水", "无"], s.get("contact_medium")),
            "rld": _combo(["仅板 1 蓝线", "两块板蓝线并联"], s.get("rld")),
            "operator": QtWidgets.QLineEdit(s.get("operator", "")),
            "data_root": QtWidgets.QLineEdit(s.get("data_root", str(self.v.data_root))),
        }
        labels = {
            "subject_id": "被测者编号", "sex": "性别", "age": "年龄", "weight_kg": "体重 kg", "height_cm": "身高 cm",
            "handedness": "惯用手", "exercise": "规律运动", "workouts_per_week": "每周训练次数",
            "coffee_today": "今天喝咖啡", "upper_training_48h": "48 h 内上肢训练",
            "arm_circumference_cm": "上臂围 cm（可选，肘窝上 1/3）", "load_kg": "负荷 kg" + ("（预采集：女 1、男 2）" if self.kind == "zenodo" else ""),
            "contact_medium": "导电介质", "rld": "RLD 接法", "operator": "操作员（可空）", "data_root": "数据根目录",
        }
        for k, w in self.f.items():
            form.addRow(labels[k], w)
        box = QtWidgets.QWidget()
        box.setLayout(form)
        lay.addWidget(box)
        lay.addStretch(1)

    def _save_subject(self) -> bool:
        vals = {k: _value(w) for k, w in self.f.items()}
        sid = str(vals["subject_id"]).strip()
        if not sid or " " in sid:
            QtWidgets.QMessageBox.warning(self, "被测者信息", "请填写编号（不含空格），例如 S01。")
            return False
        if vals["upper_training_48h"] == "是" and QtWidgets.QMessageBox.question(
                self, "被测者信息", "48 小时内做过上肢训练，按指南应改天采集。仍要继续？") != QtWidgets.QMessageBox.Yes:
            return False
        missing = [n for k, n in (("age", "年龄"), ("weight_kg", "体重"), ("height_cm", "身高")) if vals[k] is None]
        if missing and QtWidgets.QMessageBox.question(
                self, "被测者信息", "未填：" + "、".join(missing) + "（Zenodo 也记录这些项，建议补上）。仍要继续？"
        ) != QtWidgets.QMessageBox.Yes:
            return False
        vals["subject_id"] = sid
        self.subject = vals
        self.v.data_root = Path(vals["data_root"])
        self.session_dir = next_session_dir(Path(vals["data_root"]), sid)
        self.session = {
            "subject": {k: v for k, v in vals.items() if k not in ("data_root",)},
            "created_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            "guide": "hardware/docs/采集指南-肱二头肌疲劳.md",
            "protocol": self.p,
            "recordings": [],
        }
        self._save_session()
        return True

    # ------------------------------------------------------------------ step 2: electrodes
    def _page_electrodes(self, lay: QtWidgets.QVBoxLayout) -> None:
        side = "右臂" if self.arm == "R" else "左臂（与右臂镜像）"
        if self.arm == "L":
            since = time.monotonic() - self.last_trial_end
            lay.addWidget(_text(f"右臂已完成。取下导联板、擦掉导电膏，贴到<b>左臂</b>。"
                                f"距右臂试验结束已 <b>{_fmt(since)}</b>，至少休息 5 分钟后才做 MVC_L。"))
        items = [
            f"在{side}定位：肩峰（内侧）到肘窝连线、从肘窝往上 1/3 处，按贴放示意图确定长头（外侧）、短头（内侧），用记号笔标记",
            "毛发多时剃掉；酒精棉片擦拭，等它完全挥发",
            "每块导联板的 3 个金属片上薄涂导电膏（与被测者信息里填的介质一致）",
            "长边顺着肌纤维，IN-P 朝肩、IN-N 朝肘；两块板方向一致，间隙 ≥ 1 cm",
            "弹力绷带压住两块板；导线用胶带固定，屈肘时不拉扯导联板",
            "接线：板 1 白→IN1P、红→IN1N、蓝→RLDOUT；板 2 白→IN2P、红→IN2N",
        ]
        self.checklist = []
        for t in items:
            cb = QtWidgets.QCheckBox(t)
            cb.setStyleSheet("font-size:15px;")
            cb.toggled.connect(self._refresh_next)
            self.checklist.append(cb)
            lay.addWidget(cb)
        lay.addWidget(_text("全部勾选后点“下一步”。"))
        lay.addStretch(1)

    # ------------------------------------------------------------------ step 3: check
    def _page_check(self, lay: QtWidgets.QVBoxLayout) -> None:
        self.rest_ok = False
        self.v.apply_standard_params(STD_PARAMS)
        lay.addWidget(_text("被测者站立，手臂自然下垂放松。贴好后先<b>静置 1–2 分钟</b>，等接触稳定。"
                            "下面三项都变成 ✅ 后，开始 20 s 静息录制，期间被测者保持不动。"))
        self.live = [QtWidgets.QLabel() for _ in range(4)]
        for lab in self.live:
            lab.setStyleSheet("font-size:16px;")
            lay.addWidget(lab)
        row = QtWidgets.QHBoxLayout()
        self.rest_btn = QtWidgets.QPushButton(f"开始 {REST_RECORD_S} s 静息录制")
        self.rest_btn.setStyleSheet("font-size:16px; padding:6px;")
        self.rest_btn.clicked.connect(self._start_rest)
        fix = QtWidgets.QPushButton("重新设置参数")
        fix.clicked.connect(lambda: self.v.apply_standard_params(STD_PARAMS))
        row.addWidget(self.rest_btn)
        row.addWidget(fix)
        row.addStretch(1)
        lay.addLayout(row)
        self.check_big = _big("", 24)
        lay.addWidget(self.check_big)
        self.check_result = QtWidgets.QVBoxLayout()
        lay.addLayout(self.check_result)
        self.fist_cb = QtWidgets.QCheckBox("静息录完后：让被测者握拳、屈肘 2–3 次，两路波形幅值明显增大，放松后回到基线")
        self.fist_cb.setStyleSheet("font-size:15px;")
        self.fist_cb.setEnabled(False)
        self.fist_cb.toggled.connect(self._refresh_next)
        lay.addWidget(self.fist_cb)
        lay.addWidget(_text("不通过时依次检查：导电膏是否足够、绷带是否压紧、RLD 是否接好、附近有没有充电器或金属桌面；处理后重新录制。"))
        lay.addStretch(1)

    def _live_checks(self) -> list[bool]:
        info = self.v.info
        ok_conn = self.v.ready_to_record()
        ok_par = bool(info and (info.rate_sps, info.pga_gain, info.input_idx) == (2000, 6, 0))
        enabled, recent = self.v.lead_off_recent(3)
        ok_lead = ok_par and enabled and recent == 0
        rms = self.v.recent_rms(1.0)
        marks = [ok_conn, ok_par, ok_lead]
        texts = [
            "设备已连接、原始码流正常",
            "参数：2000 SPS、PGA 6、电极输入" + ("" if ok_par else "（不对时点“重新设置参数”）"),
            "导联全部接触：最近 3 s 无脱落" + ("" if ok_lead or not ok_par else f"（脱落：{P.lead_off_text(recent)}）"),
        ]
        for lab, ok, t in zip(self.live, marks, texts):
            lab.setText(("✅ " if ok else "⬜ ") + t)
        self.live[3].setText("实时静息 RMS（最近 1 s，滤波后）：" + (
            f"CH1 {rms[0]:.1f} µV，CH2 {rms[1]:.1f} µV" if rms is not None else "—"))
        return marks

    def _start_rest(self) -> None:
        if not all(self._live_checks()):
            QtWidgets.QMessageBox.information(self, "静息录制", "前三项都通过后再开始。")
            return
        if self._start_rec("rest"):
            self.v.recorder.event("rest_start")
            self.phase, self.phase_t0 = "rest_rec", time.monotonic()
            self.rest_btn.setEnabled(False)
            self.fist_cb.setChecked(False)
            self.fist_cb.setEnabled(False)
            _clear(self.check_result)

    def _tick_check(self) -> None:
        self._live_checks()
        if self.phase == "rest_rec":
            left = REST_RECORD_S - (time.monotonic() - self.phase_t0)
            self.check_big.setText(f"静息录制中，保持不动  {math.ceil(left)} s")
            if left <= 0:
                folder = self._stop_rec()
                checks, summary = Q.rest_check(load_recording(folder))
                self._record_result(folder, checks, summary)
                self.rest_ok = Q.overall(checks) != Q.FAIL
                self.check_result.addWidget(_check_table(checks))
                self.check_big.setText("静息检查：" + ("通过" if Q.overall(checks) == Q.PASS else
                                                     "有警告，可继续" if self.rest_ok else "不通过，请处理后重录"))
                self.phase = "rest_done"
                self.rest_btn.setEnabled(True)
                self.rest_btn.setText("重新录制静息")
                self.fist_cb.setEnabled(self.rest_ok)
        self._refresh_next()

    # ------------------------------------------------------------------ step 4: MVC
    def _page_mvc(self, lay: QtWidgets.QVBoxLayout) -> None:
        self.mvc_ok = False
        if self.arm == "L" and time.monotonic() - self.last_trial_end < REST_BETWEEN_S:
            lay.addWidget(_big(f"距右臂试验结束不足 5 分钟（{_fmt(time.monotonic() - self.last_trial_end)}），请稍等",
                               18, "#c62828"))
        lay.addWidget(_text(
            "<b>姿势：</b>站立，上臂贴住体侧，肘关节 90°，前臂中立位（拇指朝上）。手腕套拉力带固定在门把手上，"
            "或由操作员双手按住手腕，保证肘关节完全不动。<br>"
            "<b>流程：</b>点“开始”后程序自动计时 40 s：第 5、19、33 s 出现红色“用力！”并响提示音，"
            "操作员同时大声喊“用力！用力！用力！”；4 s 后出现绿色“放松”。共 3 次，结束后自动停止。"))
        self.mvc_btn = QtWidgets.QPushButton("开始 MVC（40 s）")
        self.mvc_btn.setStyleSheet("font-size:16px; padding:6px;")
        self.mvc_btn.clicked.connect(self._start_mvc)
        lay.addWidget(self.mvc_btn)
        self.mvc_big = _big("", 44)
        self.mvc_big.setMinimumHeight(90)
        lay.addWidget(self.mvc_big)
        self.mvc_sub = _big("", 18, "#555")
        lay.addWidget(self.mvc_sub)
        self.mvc_result = QtWidgets.QVBoxLayout()
        lay.addLayout(self.mvc_result)
        lay.addStretch(1)

    def _start_mvc(self) -> None:
        if self.arm == "L" and time.monotonic() - self.last_trial_end < REST_BETWEEN_S:
            if QtWidgets.QMessageBox.question(self, "MVC", "休息不足 5 分钟，确定现在开始？") != QtWidgets.QMessageBox.Yes:
                return
        enabled, recent = self.v.lead_off_recent(3)
        if enabled and recent:
            QtWidgets.QMessageBox.warning(self, "MVC", f"导联脱落：{P.lead_off_text(recent)}，请先处理。")
            return
        if self._start_rec("mvc", {"mvc_protocol": "3 x 4 s maximal isometric elbow flexion at 90 deg, 10 s rest"}):
            self.phase, self.phase_t0, self.mvc_k, self._relaxed = "rec", time.monotonic(), 0, {}
            self.mvc_btn.setEnabled(False)
            _clear(self.mvc_result)

    def _tick_mvc(self) -> None:
        if self.phase != "rec":
            return
        t = time.monotonic() - self.phase_t0
        k = sum(1 for g in MVC_GO_S if t >= g)              # contractions started
        in_go = any(g <= t < g + MVC_HOLD_S for g in MVC_GO_S)
        if k > self.mvc_k and in_go:                         # a new contraction starts
            self.mvc_k = k
            self.v.recorder.event(f"mvc_go_{k}")
            self.beeper.play("go")
        if self.mvc_k and not in_go and not self._relaxed.get(self.mvc_k):
            self._relaxed[self.mvc_k] = True
            self.v.recorder.event(f"mvc_relax_{self.mvc_k}")
            self.beeper.play("relax")
        if in_go:
            g = max(g for g in MVC_GO_S if g <= t)
            self.mvc_big.setText(f"用力！用力！  {math.ceil(g + MVC_HOLD_S - t)}")
            self.mvc_big.setStyleSheet("font-size:44px; font-weight:bold; color:white; background:#d32f2f;")
        else:
            nxt = [g for g in MVC_GO_S if g > t]
            self.mvc_big.setText("放松" + (f"   下一次 {math.ceil(nxt[0] - t)} s" if nxt else ""))
            self.mvc_big.setStyleSheet("font-size:44px; font-weight:bold; color:white; background:#2e7d32;")
        self.mvc_sub.setText(f"第 {max(1, self.mvc_k)} / 3 次   总计 {math.ceil(MVC_TOTAL_S - t)} s")
        if t >= MVC_TOTAL_S:
            folder = self._stop_rec()
            checks, summary = Q.mvc_reference(load_recording(folder))
            self._record_result(folder, checks, summary)
            verdict = Q.overall(checks)
            self.mvc_ok = verdict != Q.FAIL
            if self.mvc_ok:
                self.mvc_ref = summary["mvc_ref_uv"]
                self.session.setdefault("mvc_used", {})[self.arm] = folder.name
                self._save_session()
            self.mvc_result.addWidget(_check_table(checks))
            self.mvc_big.setStyleSheet("font-size:28px; font-weight:bold;")
            self.mvc_big.setText("MVC 完成" if verdict == Q.PASS else
                                 "三次用力差别较大，建议重做" if self.mvc_ok else "MVC 不合格，请重做")
            self.mvc_sub.setText("")
            self.mvc_btn.setText("重做 MVC（保留本次）")
            self.mvc_btn.setEnabled(True)
            self.phase = "done"
            self._refresh_next()

    # ------------------------------------------------------------------ step 5: rest
    def _page_rest(self, lay: QtWidgets.QVBoxLayout) -> None:
        self.phase, self.phase_t0 = "count", time.monotonic()
        self.rest_big = _big("", 48)
        lay.addWidget(self.rest_big)
        lay.addWidget(_text(
            f"休息期间完成：<br>1. 确认哑铃 <b>{self.subject['load_kg']} kg</b>，{self.p['grip']}。<br>"
            f"2. 节拍器 {self.p['bpm']} bpm：一拍举起、一拍放下。点“试听节拍”，让被测者空手跟做 3 次（不录）。<br>"
            + ("3. 把下面的指导语<b>原文</b>读给被测者听，不要即兴解释：" if self.p["ratings"] else "")))
        if self.p["ratings"]:
            script = _text(RATING_SCRIPT)
            script.setStyleSheet("font-size:15px; background:#fff8e1; padding:8px;")
            lay.addWidget(script)
        row = QtWidgets.QHBoxLayout()
        self.preview_btn = QtWidgets.QPushButton("试听节拍")
        self.preview_btn.setCheckable(True)
        self.preview_btn.toggled.connect(lambda on: self.metro.start() if on else self.metro.stop())
        skip = QtWidgets.QPushButton("跳过剩余休息（不推荐）")
        skip.clicked.connect(self._skip_rest)
        row.addWidget(self.preview_btn)
        row.addWidget(skip)
        row.addStretch(1)
        lay.addLayout(row)
        self.beat_label = _big("", 30)
        lay.addWidget(self.beat_label)
        lay.addStretch(1)

    def _skip_rest(self) -> None:
        if QtWidgets.QMessageBox.question(self, "休息", "确定跳过剩余休息？MVC 后休息不足会影响疲劳试验。") \
                == QtWidgets.QMessageBox.Yes:
            self.phase = "skipped"
            self.session.setdefault("notes", []).append(f"{self.arm}: rest after MVC skipped")
            self._save_session()

    def _tick_rest(self) -> None:
        left = self.p["rest_after_mvc_s"] - (time.monotonic() - self.phase_t0)
        if self.phase == "count" and left <= 0:
            self.phase = "done"
        self.rest_big.setText(f"休息 {_fmt(left)}" if self.phase == "count" else "休息结束，点“下一步”")
        self._refresh_next()

    # ------------------------------------------------------------------ step 6: trial
    def _page_trial(self, lay: QtWidgets.QVBoxLayout) -> None:
        self.preview_btn = None
        lay.addWidget(_text(
            f"被测者站立，{'右' if self.arm == 'R' else '左'}手{self.p['grip'][:2]} <b>{self.subject['load_kg']} kg</b> 哑铃，"
            f"上臂贴住体侧，手臂伸直放松。点“开始试验”后：先 {self.p['trial_rest_s']} s 静息（不动）→ "
            f"提示音后跟 {self.p['bpm']} bpm 节拍弯举。<br>"
            + ("被测者说“1”“2”时立即按对应按钮（或键盘 1 / 2）；按错了按“撤销”（Backspace）。"
               "到 2 级后继续做，直到出现终止条件，再按“结束动作”。" if self.p["ratings"]
               else "出现终止条件时按“结束动作”。")))
        self.trial_btn = QtWidgets.QPushButton("开始试验")
        self.trial_btn.setStyleSheet("font-size:18px; padding:8px;")
        self.trial_btn.clicked.connect(self._start_trial)
        lay.addWidget(self.trial_btn)
        self.trial_big = _big("", 54)
        self.trial_big.setMinimumHeight(100)
        lay.addWidget(self.trial_big)
        self.trial_sub = _big("", 22, "#333")
        lay.addWidget(self.trial_sub)
        row = QtWidgets.QHBoxLayout()
        self.r1_btn = QtWidgets.QPushButton("评 1 级（键 1）")
        self.r2_btn = QtWidgets.QPushButton("评 2 级（键 2）")
        self.undo_btn = QtWidgets.QPushButton("撤销（Backspace）")
        self.end_btn = QtWidgets.QPushButton("结束动作…")
        for b, color in ((self.r1_btn, "#f9a825"), (self.r2_btn, "#ef6c00"), (self.undo_btn, "#757575"),
                         (self.end_btn, "#c62828")):
            b.setStyleSheet(f"font-size:18px; padding:10px; color:white; background:{color};")
            b.setEnabled(False)
            row.addWidget(b)
        if not self.p["ratings"]:
            for b in (self.r1_btn, self.r2_btn, self.undo_btn):
                b.hide()
        self.r1_btn.clicked.connect(lambda: self._rate(1))
        self.r2_btn.clicked.connect(lambda: self._rate(2))
        self.undo_btn.clicked.connect(self._undo_rating)
        self.end_btn.clicked.connect(self._end_trial)
        lay.addLayout(row)
        lay.addWidget(_text("终止条件：连续 2 次跟不上节拍或屈肘到不了顶；被测者喊“停”；出现不适；"
                            f"{_fmt(self.p['trial_limit_s'])} 时自动结束。"))
        lay.addStretch(1)

    def _start_trial(self) -> None:
        if self.p["mvc"] and self.mvc_ref is None and QtWidgets.QMessageBox.question(
                self, "疲劳试验", "没有合格的 MVC，%MVC 将无法计算。仍要开始？") != QtWidgets.QMessageBox.Yes:
            return
        enabled, recent = self.v.lead_off_recent(3)
        if enabled and recent:
            QtWidgets.QMessageBox.warning(self, "疲劳试验", f"导联脱落：{P.lead_off_text(recent)}，请先处理。")
            return
        if self._start_rec("trial", {"termination": None, "mvc_recording": self.session.get("mvc_used", {}).get(self.arm)}):
            self.v.recorder.event("rest_start")
            self.phase, self.phase_t0 = "rest", time.monotonic()
            self.trial_btn.setEnabled(False)
            self.trial_btn.setText("试验进行中")

    def _on_beat(self) -> None:
        self.beeper.play("up" if self.beat_up else "down")
        text = "举起 ↑" if self.beat_up else "放下 ↓"
        if self.preview_btn is not None and self._key() == "rest":
            self.beat_label.setText(text)
        elif self.phase == "ex":
            self.trial_big.setText(text)
            self.trial_big.setStyleSheet("font-size:54px; font-weight:bold; color:white; background:%s;"
                                         % ("#1565c0" if self.beat_up else "#5e35b1"))
        self.beat_up = not self.beat_up

    def _tick_trial(self) -> None:
        if self.phase == "rest":
            left = self.p["trial_rest_s"] - (time.monotonic() - self.phase_t0)
            self.trial_big.setStyleSheet("font-size:54px; font-weight:bold; color:#333;")
            self.trial_big.setText(f"保持不动  {math.ceil(left)}")
            if left <= 0:
                self.v.recorder.event("exercise_start")
                self.beeper.play("go")
                self.phase, self.phase_t0 = "ex", time.monotonic()
                self.beat_up = True
                self._on_beat()
                self.metro.start()
                self._set_rating_keys(self.p["ratings"])
                for b in (self.r1_btn, self.r2_btn, self.undo_btn, self.end_btn):
                    b.setEnabled(True)
        elif self.phase == "ex":
            t = time.monotonic() - self.phase_t0
            rec = self.v.recorder
            r = rec.rating if rec else 0
            self.trial_sub.setText(f"动作 {_fmt(t)}" + (f"    当前疲劳等级：{r}" if self.p["ratings"] else "")
                                   + f"    负荷 {self.subject['load_kg']} kg    {self.p['bpm']} bpm")
            self.r1_btn.setEnabled(r < 1)
            self.r2_btn.setEnabled(r < 2)
            self.undo_btn.setEnabled(bool(rec and rec.ratings))
            if t >= self.p["trial_limit_s"]:
                self._finish_exercise("time_limit")
        elif self.phase == "after":
            left = TRIAL_AFTER_S - (time.monotonic() - self.phase_t0)
            self.trial_big.setStyleSheet("font-size:40px; font-weight:bold; color:#333;")
            self.trial_big.setText(f"放下哑铃，保持不动  {math.ceil(left)}")
            if left <= 0:
                folder = self._stop_rec({"termination": self.end_reason})
                self.last_trial_end = time.monotonic()
                self.trial_folder = folder
                self.phase = "done"
                self.step += 1
                self._show_step()

    def _rate(self, label: int) -> None:
        if self._key() == "trial" and self.phase == "ex" and self.v.recorder:
            self.v.recorder.set_rating(label)

    def _undo_rating(self) -> None:
        if self._key() == "trial" and self.phase == "ex" and self.v.recorder:
            self.v.recorder.undo_rating()

    def _end_trial(self) -> None:
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle("结束原因")
        lay = QtWidgets.QVBoxLayout(dlg)
        group = QtWidgets.QButtonGroup(dlg)
        for i, (_, text) in enumerate(END_REASONS):
            rb = QtWidgets.QRadioButton(text)
            rb.setStyleSheet("font-size:16px;")
            group.addButton(rb, i)
            lay.addWidget(rb)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        lay.addWidget(buttons)
        if dlg.exec() != QtWidgets.QDialog.Accepted or group.checkedId() < 0:
            return
        reason = END_REASONS[group.checkedId()][0]
        rec = self.v.recorder
        if self.p["ratings"] and rec and rec.rating < 2 and reason != "discomfort":
            if QtWidgets.QMessageBox.question(self, "结束动作", "还没有评到 2 级，确定结束？") != QtWidgets.QMessageBox.Yes:
                return
        self._finish_exercise(reason)

    def _finish_exercise(self, reason: str) -> None:
        self.metro.stop()
        self._set_rating_keys(False)
        self.end_reason = reason
        if self.v.recorder:
            self.v.recorder.event("exercise_end")
            self.v.recorder.event(f"end_reason:{reason}")
        self.beeper.play("relax")
        for b in (self.r1_btn, self.r2_btn, self.undo_btn, self.end_btn):
            b.setEnabled(False)
        self.phase, self.phase_t0 = "after", time.monotonic()

    # ------------------------------------------------------------------ step 7: quality
    def _page_quality(self, lay: QtWidgets.QVBoxLayout) -> None:
        folder = self.trial_folder
        rec = load_recording(folder)
        checks, summary = Q.trial_check(rec, self.mvc_ref, expected_period_s=120 / self.p["bpm"],
                                        zenodo=self.kind == "zenodo", ratings_required=self.p["ratings"])
        self._record_result(folder, checks, summary)
        verdict = Q.overall(checks)
        lay.addWidget(_big({Q.PASS: "✅ 合格", Q.WARN: "⚠️ 有警告（可用，请在备注说明）",
                            Q.FAIL: "❌ 不合格（数据保留并标记，不进入分析）"}[verdict], 24))
        lay.addWidget(_check_table(checks))
        lay.addWidget(_text(f"数据位置：{folder}<br>评分和指标已写入 meta.json 的 quality 字段；"
                            "不合格的记录不要删除。"))
        self.notes = QtWidgets.QLineEdit()
        self.notes.setPlaceholderText("备注：导线脱落、被测者说错等级、中途暂停等（可空）")
        lay.addWidget(self.notes)
        row = QtWidgets.QHBoxLayout()
        open_btn = QtWidgets.QPushButton("打开数据文件夹")
        open_btn.clicked.connect(lambda: QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(folder.parent))))
        row.addWidget(open_btn)
        if self.arm == "R":
            left = QtWidgets.QPushButton("继续做左臂（" + ("trial_6" if self.kind == "zenodo" else f"{self.p['prefix']}_L") + "）")
            left.clicked.connect(self._start_left)
            row.addWidget(left)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addStretch(1)

    def _save_notes(self) -> None:
        if getattr(self, "notes", None) is not None and self.notes.text().strip():
            self.session.setdefault("notes", []).append(f"{self.arm}: {self.notes.text().strip()}")
            self._save_session()

    def _start_left(self) -> None:
        self._save_notes()
        self.arm, self.mvc_ref = "L", None
        self.step = self.steps.index("electrodes")
        self._show_step()

    def _finish_session(self) -> None:
        self._save_notes()
        self.session["finished_at"] = _dt.datetime.now().astimezone().isoformat(timespec="seconds")
        self._save_session()
        QtWidgets.QMessageBox.information(self, "采集完成", f"本次数据保存在：\n{self.session_dir}")
        self.stop()
        self.finished.emit()

    # ------------------------------------------------------------------ tick
    def _on_tick(self) -> None:
        key = self._key()
        fn = getattr(self, f"_tick_{key}", None)
        if fn:
            fn()
        if self.v.recorder is None and self.phase in ("rest_rec", "rec", "rest", "ex", "after"):
            # recording ended outside the wizard (disconnect, port error)
            self.metro.stop()
            self._set_rating_keys(False)
            self.phase = ""
            QtWidgets.QMessageBox.warning(self, "录制中断", "录制被中断（设备断开或串口错误），本段数据已保留。请重新连接后重做这一步。")
            self._show_step()


# ----------------------------------------------------------------------------- plain recording
class FreePanel(QtWidgets.QWidget):
    """Plain recording: the operator starts and stops; markers and ratings are optional."""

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
        lay.addWidget(_text("手动开始、停止，参数用当前设备设置（不会自动修改）。同一次运行中，同一被测者的录音放在同一个 "
                            "session 目录下。录制时可按 M 打标记，按 1 / 2 记录疲劳等级，按错按 Backspace 撤销。"))
        form = QtWidgets.QFormLayout()
        self.subject = QtWidgets.QLineEdit("S01")
        self.recording = QtWidgets.QComboBox()
        self.recording.setEditable(True)
        self.recording.addItems(["test", "rest", "trial_5", "MVC_R", "trial_6", "MVC_L"])
        self.arm = _combo(["R", "L"])
        self.load = _dspin(0, 20, 0, 0.5)
        self.notes = QtWidgets.QLineEdit()
        self.root = QtWidgets.QLineEdit(str(self.v.data_root))
        for label, w in (("被测者编号", self.subject), ("录音名称", self.recording), ("手臂", self.arm),
                         ("负荷 kg（0 = 无）", self.load), ("备注", self.notes), ("数据根目录", self.root)):
            form.addRow(label, w)
        box = QtWidgets.QWidget()
        box.setLayout(form)
        lay.addWidget(box)
        self.rec_btn = QtWidgets.QPushButton("开始录制")
        self.rec_btn.setStyleSheet("font-size:18px; padding:8px;")
        self.rec_btn.clicked.connect(self._toggle)
        lay.addWidget(self.rec_btn)
        self.big = _big("", 30)
        lay.addWidget(self.big)
        row = QtWidgets.QHBoxLayout()
        self.marker_btn = QtWidgets.QPushButton("标记（M）")
        self.r1_btn = QtWidgets.QPushButton("评 1 级（1）")
        self.r2_btn = QtWidgets.QPushButton("评 2 级（2）")
        self.undo_btn = QtWidgets.QPushButton("撤销评分（Backspace）")
        for b in (self.marker_btn, self.r1_btn, self.r2_btn, self.undo_btn):
            b.setStyleSheet("font-size:16px; padding:8px;")
            row.addWidget(b)
        lay.addLayout(row)
        self.marker_btn.clicked.connect(self._marker)
        self.r1_btn.clicked.connect(lambda: self._rate(1))
        self.r2_btn.clicked.connect(lambda: self._rate(2))
        self.undo_btn.clicked.connect(self._undo)
        lay.addStretch(1)
        exit_btn = QtWidgets.QPushButton("退出采集模式")
        exit_btn.clicked.connect(self._exit)
        nav = QtWidgets.QHBoxLayout()
        nav.addStretch(1)
        nav.addWidget(exit_btn)
        lay.addLayout(nav)
        self.shortcuts = []
        for key, fn in (("M", self._marker), ("1", lambda: self._rate(1)), ("2", lambda: self._rate(2)),
                        ("Backspace", self._undo)):
            sc = QtGui.QShortcut(QtGui.QKeySequence(key), self, activated=fn)
            sc.setContext(QtCore.Qt.WindowShortcut)
            sc.setEnabled(False)
            self.shortcuts.append(sc)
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
        for w in (self.subject, self.recording, self.arm, self.load, self.root):
            w.setEnabled(not rec)
        for b in (self.marker_btn, self.r1_btn, self.r2_btn, self.undo_btn):
            b.setEnabled(rec)
        for sc in self.shortcuts:
            sc.setEnabled(rec)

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
            "load_kg": self.load.value() or None, "notes": self.notes.text(), "protocol": "free",
            "host_tool": "hardware/tools/viewer (plain recording)",
        })
        self.t0 = time.monotonic()
        self._update()

    def _marker(self) -> None:
        if self._recording():
            self.v.recorder.event("marker")

    def _rate(self, label: int) -> None:
        if self._recording():
            self.v.recorder.set_rating(label)

    def _undo(self) -> None:
        if self._recording():
            self.v.recorder.undo_rating()

    def _on_tick(self) -> None:
        if self._recording():
            r = self.v.recorder
            self.big.setText(f"● 录制中 {_fmt(time.monotonic() - self.t0)}    疲劳 {r.rating}    丢失 {r.lost}")
        self._update()

    def _exit(self) -> None:
        if self._recording():
            if QtWidgets.QMessageBox.question(self, "退出采集模式", "正在录制，停止并保存？") != QtWidgets.QMessageBox.Yes:
                return
            self.v.stop_recording({"notes": self.notes.text()})
        self.stop()
        self.finished.emit()


# ----------------------------------------------------------------------------- form widgets
def _combo(items: list[str], current: str | None = None) -> QtWidgets.QComboBox:
    c = QtWidgets.QComboBox()
    c.addItems(items)
    if current in items:
        c.setCurrentText(current)
    return c


def _spin(lo: int, hi: int, v: int) -> QtWidgets.QSpinBox:
    s = QtWidgets.QSpinBox()
    s.setRange(lo, hi)
    s.setValue(int(v))
    return s


def _dspin(lo: float, hi: float, v: float, step: float = 1.0) -> QtWidgets.QDoubleSpinBox:
    s = QtWidgets.QDoubleSpinBox()
    s.setRange(lo, hi)
    s.setDecimals(1)
    s.setSingleStep(step)
    s.setValue(float(v))
    return s


def _optional(hi: float, v, decimals: int = 1) -> QtWidgets.QDoubleSpinBox:
    """Numeric field that may stay empty: the minimum (0) shows "未填" and reads back as None."""
    s = QtWidgets.QDoubleSpinBox()
    s.setRange(0, hi)
    s.setDecimals(decimals)
    s.setSpecialValueText("未填")
    s.setValue(float(v) if v else 0)
    return s


def _value(w: QtWidgets.QWidget):
    if isinstance(w, QtWidgets.QComboBox):
        return w.currentText()
    if isinstance(w, (QtWidgets.QSpinBox, QtWidgets.QDoubleSpinBox)):
        if w.specialValueText() and w.value() == w.minimum():
            return None
        v = w.value()
        return int(v) if isinstance(w, QtWidgets.QDoubleSpinBox) and w.decimals() == 0 else v
    return w.text()


def _clear(layout: QtWidgets.QLayout) -> None:
    while layout.count():
        w = layout.takeAt(0).widget()
        if w is not None:
            w.deleteLater()
