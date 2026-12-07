"""EMGInsight 在线推理 API（FastAPI）：项目的六个已训练模型。

本地运行（项目根目录，需 pip install -e .[api]）：
    uvicorn emginsight.serving.app:app --port 8000
然后打开 http://localhost:8000/demo（演示页：选择模型、上传文件、看逐窗结果、命令行视图与监控）或 /docs（Swagger）。
容器与 Kubernetes 部署见 deploy/api/README.md。

| 任务 | 接口 | 模型文件（未设环境变量时依次查找） |
| gesture        | POST /gesture/predict、/gesture/predict-file | deploy/api/models/、results/runs/gesture/ |
| force          | POST /force/predict-file（十路指力，另有三档力量）| results/runs/force/force_model.joblib |
| force_levels   | 随 /force/predict-file 一并返回                  | results/runs/force/force_level_model.joblib |
| force_change   | POST /force-change/predict-file（两日清单 + 记录）| results/runs/force/force_change_model.joblib |
| fatigue        | POST /fatigue/predict-file（单侧四路）           | deploy/api/models/、results/runs/fatigue/full_dataset/ |
| fatigue_single | POST /fatigue-single/predict-file（右肱二头肌）  | results/runs/fatigue/single_channel_biceps/model.npz |
手势与四路疲劳模型随仓库和镜像发布；其余四个文件较大或未入库，从最终报告附录 A.1 的 Google Drive 下载后放到上表路径。
环境变量 EMG_<任务>_MODEL / EMG_<任务>_CARD 可改路径（如 EMG_FORCE_MODEL）。
启动时核对每个模型的 SHA-256 与 scikit-learn 版本；某个模型缺失或不匹配时，其余接口照常可用，该任务返回 503。

每个响应带 X-Request-ID；上传文件的接口另带 X-Upload-SHA256 / X-Upload-Bytes（服务端对收到字节的校验值）和
Server-Timing（模型计算耗时）。GET /logs 返回最近的请求日志（同样打印到服务端终端），演示页的命令行视图读取它。
演示页与示例：EMG_DEMO_PAGE（默认 demo/web/model.html）、EMG_EXAMPLE_FILE（默认 deploy/api/examples/ 下的 UCI 示例），
以及 deploy/api/examples/make_local_examples.py 从本机原始数据裁出的其余任务示例（deploy/api/examples/local/）。
EMG_CORS_ORIGINS：允许跨源调用的来源，逗号分隔；默认是项目网站与本地文件（null），供静态演示页连接本机服务。

实时设备（/device/*，只在仓库克隆中、装了 pyserial 时可用）：服务读取本机 USB 口上的 ADS1292 双通道板
（hardware/tools/viewer/live.py），佩戴者先按提示校准，再由本次会话的 LDA 每 50 ms 给出一个手势；不使用 UCI 八路模型。
"""

from collections import deque
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime
import hashlib
import json
import logging
import os
from pathlib import Path
import shutil
import sys
import tempfile
import threading
import time
import uuid

import joblib
import numpy as np
import sklearn
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from pydantic import BaseModel, Field

from emginsight.common.artifacts import file_sha256
from emginsight.gesture.model import LABEL_NAMES_EN, UNKNOWN, load_gesture_model
from emginsight.gesture.predict import LOW_CONFIDENCE, read_input, window_starts

API_VERSION = "1.1.0"
CHANNELS = 8
MAX_SAMPLES = 600_000            # 约 10 分钟的 1 kHz 八路信号
MAX_UPLOAD_MB = float(os.environ.get("EMG_MAX_UPLOAD_MB", "60"))
FATIGUE_NAMES = {0: "not tired", 1: "transition", 2: "tired"}
TASKS = ("gesture", "force", "force_levels", "force_change", "fatigue", "fatigue_single")
# 单路疲劳模型没有单独的模型卡，校验值取自最终报告附录 A.1
SINGLE_FATIGUE_SHA256 = "76d42b6983dfb16418b7a57ba3003b0f98087773a51933faf676547bf1863870"
DOWNLOAD_HINT = "download it from the project's Google Drive (final report, Appendix A.1) or retrain, then restart the API"
# 只读推理接口、不带凭据：项目网站与本地打开的演示页（来源为 null）可以调用本机上运行的服务
CORS_ORIGINS = os.environ.get("EMG_CORS_ORIGINS", "https://miemiess.github.io,null")
TRACE_HEADERS = ["X-Request-ID", "X-Upload-SHA256", "X-Upload-Bytes", "Server-Timing"]
ROOT = Path(__file__).resolve().parents[3]
EXAMPLES = ROOT / "deploy" / "api" / "examples" / "local"
LOG = logging.getLogger("emginsight.api")
if not LOG.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("EMGInsight %(message)s"))
    LOG.addHandler(_handler)
    LOG.setLevel(logging.INFO)
    LOG.propagate = False


## @brief 按环境变量、候选路径的顺序找第一个存在的文件。
# @param env 环境变量名。
# @param candidates 相对项目根目录的候选路径。
# @return Path 或 None。
def _locate(env, *candidates):
    if os.environ.get(env):
        return Path(os.environ[env])
    return next((ROOT / c for c in candidates if (ROOT / c).exists()), None)


## @brief 读取 JSON 文件；不存在时返回 None。
def _json(path):
    return json.loads(Path(path).read_text(encoding="utf-8")) if path and Path(path).exists() else None


@dataclass
class Stats:
    """进程内的简单监控计数：请求数、失败数、窗口数、推理耗时、未知与低置信度窗口数。"""

    requests: int = 0
    errors: int = 0
    windows: int = 0
    seconds: float = 0.0
    unknown: int = 0
    low_confidence: int = 0
    labels: dict = field(default_factory=dict)

    def as_dict(self):
        out = {"requests": self.requests, "errors": self.errors, "windows": self.windows,
               "ms_per_window": 1000 * self.seconds / self.windows if self.windows else None,
               # 分母是标签总数：跨日变化每次请求只有一个方向标签，但有多个保持段
               "predicted_share": {k: v / sum(self.labels.values()) for k, v in sorted(self.labels.items())}}
        if self.unknown or self.low_confidence:
            out["unknown_share"] = self.unknown / self.windows
            out["low_confidence_share"] = self.low_confidence / self.windows
        return out


class Registry:
    """启动时读取并校验模型；保存每个任务的模型、模型卡、加载错误、监控计数和请求日志。"""

    def __init__(self, gesture_model=None, gesture_card=None, fatigue_model=None, fatigue_card=None,
                 force_model=None, force_card=None, level_model=None, level_card=None,
                 change_model=None, change_card=None, single_model=None):
        self.lock = threading.Lock()
        self.started = time.time()
        self.stats = {task: Stats() for task in ("gesture", "force", "force_change", "fatigue", "fatigue_single")}
        self.log, self.seq = deque(maxlen=300), 0
        self.gesture = self.fatigue = self.force = self.force_levels = self.force_change = self.fatigue_single = None
        self.force_reference = None
        self.cards, self.errors = {}, {}
        paths = dict(
            gesture=(gesture_model or _locate("EMG_GESTURE_MODEL", "deploy/api/models/gesture_model.joblib", "results/runs/gesture/gesture_model.joblib"),
                     gesture_card or _locate("EMG_GESTURE_CARD", "deploy/api/models/gesture_model_card.json", "results/gesture/classification/model_card.json")),
            fatigue=(fatigue_model or _locate("EMG_FATIGUE_MODEL", "deploy/api/models/fatigue_model.joblib", "results/runs/fatigue/full_dataset/fatigue_model.joblib"),
                     fatigue_card or _locate("EMG_FATIGUE_CARD", "deploy/api/models/fatigue_model_card.json", "results/fatigue/full_dataset/model_card.json")),
            force=(force_model or _locate("EMG_FORCE_MODEL", "results/runs/force/force_model.joblib"),
                   force_card or _locate("EMG_FORCE_CARD", "results/force/regression/model_card.json")),
            force_levels=(level_model or _locate("EMG_FORCE_LEVELS_MODEL", "results/runs/force/force_level_model.joblib"),
                          level_card or _locate("EMG_FORCE_LEVELS_CARD", "results/force/levels/model_card.json")),
            force_change=(change_model or _locate("EMG_FORCE_CHANGE_MODEL", "results/runs/force/force_change_model.joblib"),
                          change_card or _locate("EMG_FORCE_CHANGE_CARD", "results/force/change/model_card.json")),
            fatigue_single=(single_model or _locate("EMG_FATIGUE_SINGLE_MODEL", "results/runs/fatigue/single_channel_biceps/model.npz"), None),
        )
        for task in TASKS:   # 顺序有依赖：三档与跨日模型都要先有十路力量模型
            model_path, card_path = paths[task]
            try:
                if not model_path or not Path(model_path).exists():
                    raise FileNotFoundError(f"model file not found; {DOWNLOAD_HINT}")
                if task != "fatigue_single" and (not card_path or not Path(card_path).exists()):
                    raise FileNotFoundError("model card not found")
                getattr(self, f"_load_{task}")(Path(model_path), card_path and Path(card_path))
            except Exception as error:  # noqa: BLE001  启动不因单个模型失败而中断
                self.errors[task] = str(error)

    def _load_gesture(self, path, card_path):
        card = _json(card_path)
        self.gesture = load_gesture_model(path, card["sha256"])
        self.cards["gesture"] = {"sha256": card["sha256"], "file": path.name}

    def _load_fatigue(self, path, card_path):
        card = _json(card_path)
        if file_sha256(path) != card["sha256"]:
            raise ValueError("疲劳模型的 SHA-256 与模型卡不一致")
        if card.get("sklearn") != sklearn.__version__:
            raise ValueError(f"疲劳模型由 scikit-learn {card.get('sklearn')} 训练，当前为 {sklearn.__version__}")
        self.fatigue = joblib.load(path)
        metrics = _json(ROOT / "results/fatigue/full_dataset/metrics.json")
        self.cards["fatigue"] = {"sha256": card["sha256"], "file": path.name, "selected": card.get("selected"),
                                 "groups": card.get("groups"), "channels": card.get("channels"), "fs_hz": card.get("fs_hz"),
                                 "window": card.get("window"), "step": card.get("step"),
                                 "test": metrics and {k: metrics["test"]["four"][k] for k in ("accuracy", "macro_f1")}}

    def _load_force(self, path, card_path):
        from emginsight.force.model import load_force_model
        card = _json(card_path)
        self.force = load_force_model(path, card["sha256"])
        self.force_reference = _json(card_path.parent / "monitoring_reference.json")
        self.cards["force"] = {"sha256": card["sha256"], "file": path.name, "model_class": card["model_class"],
                               "features": card["features"], "scale": card["scale"], "smoothing": card["smoothing"],
                               "targets": card["targets"], "preprocessing": card["preprocessing"],
                               "train_subjects": len(card["train_subjects"]), "metrics": card["metrics"],
                               "drift_reference": self.force_reference is not None}

    def _load_force_levels(self, path, card_path):
        from emginsight.force.model import LEVEL_NAMES_EN, load_level_model
        if self.force is None:
            raise ValueError("needs the ten-finger force model, which is not loaded")
        card = _json(card_path)
        model = load_level_model(path, card["sha256"])
        keys = ("window_size", "step_size", "calibration_seconds")
        if any(model.preprocessing[k] != self.force.preprocessing[k] for k in keys):
            raise ValueError("三档模型与回归模型的窗口或校准设置不一致")
        self.force_levels = model
        self.cards["force_levels"] = {"sha256": card["sha256"], "file": path.name, "model_class": card["model_class"],
                                      "classes": {str(c): LEVEL_NAMES_EN[c] for c in card["classes"]},
                                      "thresholds_mvc": card["thresholds"], "smoothing": card["smoothing"],
                                      "train_subjects": len(card["train_subjects"]), "metrics": card["metrics"]}

    def _load_force_change(self, path, card_path):
        from emginsight.force.change import load_change_model
        model = load_change_model(path, card_path)
        if self.force is None or self.cards["force"]["sha256"] != model.stage1_sha256:
            raise ValueError("needs the ten-finger force model it was fitted on (stage-1 SHA-256 must match)")
        card, metrics = _json(card_path), _json(card_path.parent / "metrics.json")
        self.force_change = model
        self.cards["force_change"] = {"sha256": card["sha256"], "file": path.name, "estimator": card["estimator"],
                                      "alpha": card["alpha"], "protocols": card["protocols"], "target": card["target"],
                                      "stage1_sha256": card["stage1_sha256"], "unit": "putEMG raw force units",
                                      "subjects": {k: len(v) for k, v in card["subjects"].items()},
                                      "test": metrics and metrics["test"]}

    def _load_fatigue_single(self, path, _card):
        from emginsight.fatigue.single_channel import FS, STEP, WINDOW, NumpyFatigueClassifier
        digest = file_sha256(path)
        if digest != SINGLE_FATIGUE_SHA256:
            raise ValueError("单路疲劳模型的 SHA-256 与最终报告附录 A.1 不一致")
        self.fatigue_single = NumpyFatigueClassifier.load(path)
        metrics = _json(ROOT / "results/fatigue/single_channel_biceps/metrics.json") or {}
        self.cards["fatigue_single"] = {"sha256": digest, "file": path.name, "fs_hz": FS, "window": WINDOW, "step": STEP,
                                        "muscle": "R BICEPS BRACHII", "selected": metrics.get("selected_model"),
                                        "groups": metrics.get("subject_groups"),
                                        "test": metrics.get("test") and {k: metrics["test"][k] for k in ("accuracy", "macro_f1")},
                                        "elapsed_time_baseline": metrics.get("elapsed_time_baseline") and
                                        {k: metrics["elapsed_time_baseline"][k] for k in ("accuracy", "macro_f1")}}

    ## @brief 记录一次请求的结果。
    def record(self, task, windows=0, seconds=0.0, labels=None, unknown=0, low=0, error=False):
        with self.lock:
            s = self.stats[task]
            s.requests += 1
            s.errors += int(error)
            s.windows += windows
            s.seconds += seconds
            s.unknown += unknown
            s.low_confidence += low
            for name in labels or []:
                s.labels[name] = s.labels.get(name, 0) + 1

    ## @brief 追加一行请求日志，同时打印到服务端终端。
    def trace(self, entry):
        with self.lock:
            self.seq += 1
            entry["seq"] = self.seq
            self.log.append(entry)
        LOG.info(entry["text"])


class GestureRequest(BaseModel):
    """一段连续的 UCI 八路原始肌电，按模型的窗长与步长切窗。"""

    signal: list[list[float]] = Field(..., description="N × 8 原始肌电，单位伏特，约 1000 Hz（UCI 格式）")
    time_ms: list[float] | None = Field(None, description="可选的毫秒时间戳，长度 N；缺省按 1 ms 递增")
    labels: list[int] | None = Field(None, description="可选的逐点标注（UCI 0–7），提供时返回对照准确率")
    include_windows: bool = Field(True, description="是否返回逐窗结果")


## @brief 手势推理：分窗、特征、标准化、随机森林、拒识，返回汇总与逐窗结果。
# @param model 已读取的 GestureModel。
# @param signal (N, 8) 原始信号。
# @param timestamps (N,) 毫秒时间。
# @param labels 可选的逐点标注。
# @param include_windows 是否附逐窗结果。
# @return dict JSON 响应。
# @exception ValueError 信号不足一个窗口等可读的输入错误。
def predict_gesture(model, signal, timestamps, labels=None, include_windows=True):
    size, step = model.preprocessing["window_size"], model.preprocessing["step_size"]
    starts = window_starts(signal, timestamps, size, step, model.preprocessing["max_gap_ms"])
    if not len(starts):
        raise ValueError(f"信号不足一个 {size} 点的完整窗口（或窗口内有时间断点）。")
    began = time.perf_counter()
    prediction, raw, proba = model.predict_with_unknown(signal[starts[:, None] + np.arange(size)])
    seconds = time.perf_counter() - began
    classes = [int(c) for c in model.classes]
    names = [LABEL_NAMES_EN[int(c)] for c in prediction]
    confidence = proba.max(axis=1)
    counts = {LABEL_NAMES_EN[c]: int(np.sum(prediction == c)) for c in (UNKNOWN, *classes)}
    out = {
        "task": "gesture", "windows": len(starts), "window_size": size, "step_size": step,
        "majority": max(counts, key=counts.get),
        "predicted_share": {k: v / len(starts) for k, v in counts.items()},
        "reject_threshold": model.reject_threshold,
        "ms_per_window": 1000 * seconds / len(starts),
        "monitoring": {"mean_confidence": float(confidence.mean()), "low_confidence_share": float(np.mean(confidence < LOW_CONFIDENCE))},
    }
    if labels is not None:
        # 与实验口径一致：只评估窗内标签统一且属于六类的窗口，按六类预测计算准确率。
        rows = starts[:, None] + np.arange(size)
        uniform = (labels[rows] == labels[starts][:, None]).all(axis=1)
        truth = np.where(uniform, labels[starts], -1)
        keep = np.isin(truth, classes)
        out["evaluation"] = {"windows": int(keep.sum()),
                             "accuracy": float(np.mean(raw[keep] == truth[keep])) if keep.any() else None}
    if include_windows:
        out["predictions"] = [
            {"start_sample": int(s), "time_ms": float(timestamps[s + size // 2]), "label": int(p), "name": n,
             "confidence": round(float(c), 4), "probabilities": {LABEL_NAMES_EN[k]: round(float(v), 4) for k, v in zip(classes, row)}}
            for s, p, n, c, row in zip(starts, prediction, names, confidence, proba)]
    out["_names"], out["_seconds"] = names, seconds
    out["_unknown"], out["_low"] = int(np.sum(prediction == UNKNOWN)), int(np.sum(confidence < LOW_CONFIDENCE))
    return out


## @brief 把上传文件写入临时文件（读取函数需要路径），记录收到的字节数与 SHA-256，超过大小上限时报错。
# @param request 当前请求，用于在响应头里回报校验值。
# @param upload FastAPI UploadFile。
# @param suffix 临时文件后缀。
# @param folder 写入的目录；None 时用系统临时文件。
# @return Path 文件路径，调用方负责删除。
async def _spool(request, upload, suffix, folder=None):
    data = await upload.read()
    if len(data) > MAX_UPLOAD_MB * 1e6:
        raise HTTPException(413, f"文件超过 {MAX_UPLOAD_MB:g} MB 上限")
    request.state.uploads.append((upload.filename, len(data), hashlib.sha256(data).hexdigest()))
    if folder is not None:
        path = Path(folder) / Path(upload.filename or "upload").name
        path.write_bytes(data)
        return path
    handle = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
    handle.write(data)
    handle.close()
    return Path(handle.name)


## @brief 演示示例清单：仓库内的手势示例，加上本机生成的其余任务示例（文件都在才列出）。
# @param gesture_file 手势示例路径。
# @return dict 文件名 → 路径，list 示例说明。
def _examples(gesture_file):
    files, items = {}, []
    if gesture_file and Path(gesture_file).is_file():
        files["uci_p09_rest_fist.txt"] = Path(gesture_file)
        items.append({"name": "uci_p09_rest_fist.txt", "task": "gesture", "files": ["uci_p09_rest_fist.txt"],
                      "bytes": Path(gesture_file).stat().st_size,
                      "description": "UCI test participant 09 (never used for training): rest, then a fist (5 s).",
                      "source": "deploy/api/examples/uci_p09_rest_fist.txt (tracked in the repository)"})
    for item in _json(EXAMPLES / "examples.json") or []:
        paths = [EXAMPLES / name for name in item["files"]]
        if all(p.is_file() for p in paths):
            files.update({p.name: p for p in paths})
            items.append(item)
    return files, items


## @brief 创建应用；测试可传入模型路径，部署时从环境变量或默认位置读取。
# @return FastAPI 应用。
def create_app(**paths):
    @asynccontextmanager
    async def lifespan(app):
        app.state.registry = Registry(**paths)
        r = app.state.registry
        LOG.info("models loaded: " + ", ".join(f"{t}={'yes' if t in r.cards else 'no'}" for t in TASKS))
        yield
        live = getattr(app.state, "live", None)
        if live is not None:
            live.disconnect()

    app = FastAPI(title="EMGInsight inference API", version=API_VERSION, lifespan=lifespan,
                  description="Six trained surface-EMG models: gesture recognition (UCI, 8 channels), ten-finger force and "
                              "three force levels (putEMG-Force, 24 channels), two-day force change, and self-rated fatigue "
                              "from four muscles or the biceps alone (Zenodo). Models are loaded once, checked against their "
                              "SHA-256, and served with input validation, request tracing and simple monitoring counters.")

    app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in CORS_ORIGINS.split(",") if o.strip()],
                       allow_methods=["GET", "POST"], allow_headers=["*"], expose_headers=TRACE_HEADERS)
    demo_page = _locate("EMG_DEMO_PAGE", "demo/web/model.html")
    example_file = _locate("EMG_EXAMPLE_FILE", "deploy/api/examples/uci_p09_rest_fist.txt")
    quiet = ("/logs", "/demo", "/docs", "/openapi.json", "/favicon.ico", "/device/live")

    def registry():
        return app.state.registry

    @app.middleware("http")
    async def trace(request: Request, call_next):
        """每个请求一个编号；回报上传字节的 SHA-256 与模型耗时；写入 /logs 并打印到服务端终端。"""
        request.state.rid = uuid.uuid4().hex[:8]
        request.state.uploads, request.state.detail = [], {}
        began = time.perf_counter()
        response = await call_next(request)
        total = 1000 * (time.perf_counter() - began)
        response.headers["X-Request-ID"] = request.state.rid
        uploads, detail = request.state.uploads, request.state.detail
        if uploads:
            response.headers["X-Upload-SHA256"] = ",".join(u[2] for u in uploads)
            response.headers["X-Upload-Bytes"] = ",".join(str(u[1]) for u in uploads)
        timing = [f"total;dur={total:.1f}"] + ([f"model;dur={detail['model_ms']:.1f}"] if "model_ms" in detail else [])
        response.headers["Server-Timing"] = ", ".join(timing)
        path = request.url.path
        if request.method != "OPTIONS" and not path.startswith(quiet):
            parts = [f"{u[0]} {u[1] / 1e3:,.1f} kB sha256={u[2][:12]}" for u in uploads]
            parts += [f"{k}={v:.1f}" if isinstance(v, float) else f"{k}={v}" for k, v in detail.items()]
            stamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]
            text = f"{stamp} {request.state.rid} {request.method} {path} {response.status_code} {total:.0f} ms" + \
                   ("  " + "  ".join(parts) if parts else "")
            registry().trace({"time": stamp, "id": request.state.rid, "method": request.method, "path": path,
                              "status": response.status_code, "ms": round(total, 1), "uploads": len(uploads), "text": text})
        return response

    @app.get("/", include_in_schema=False)
    def root():
        return RedirectResponse("/docs")

    @app.get("/demo", include_in_schema=False)
    def demo():
        """演示页：选择模型、上传文件调用本服务，显示结果、原始请求与响应、/models、/metrics 与 /logs。"""
        if not demo_page or not Path(demo_page).is_file():
            raise HTTPException(404, "demo page not packaged (EMG_DEMO_PAGE)")
        return FileResponse(demo_page, media_type="text/html")

    @app.get("/demo/example.txt", include_in_schema=False)
    def demo_example():
        """手势示例：UCI 测试者 09，先静息后握拳，未参与训练。"""
        if not example_file or not Path(example_file).is_file():
            raise HTTPException(404, "example file not packaged (EMG_EXAMPLE_FILE)")
        return FileResponse(example_file, media_type="text/plain", filename="uci_p09_rest_fist.txt")

    @app.get("/demo/examples", summary="Example inputs available on this server, one or more per task")
    def demo_examples():
        _, items = _examples(example_file)
        return items

    @app.get("/demo/examples/{name}", include_in_schema=False)
    def demo_example_file(name: str):
        files, _ = _examples(example_file)
        if name not in files:
            raise HTTPException(404, "unknown example file")
        return FileResponse(files[name], filename=name)

    @app.get("/health", summary="Liveness/readiness: which models are loaded")
    def health():
        r = registry()
        loaded = {task: task in r.cards for task in TASKS}
        body = {"status": "ok" if any(loaded.values()) else "unavailable", "version": API_VERSION,
                "sklearn": sklearn.__version__, "uptime_s": round(time.time() - r.started, 1),
                "models": loaded, "errors": r.errors}
        if not any(loaded.values()):
            raise HTTPException(503, body)
        return body

    @app.get("/models", summary="Model cards: what each model is, how it was trained and tested")
    def models():
        r = registry()
        out = {}
        if r.gesture is not None:
            info = r.gesture.describe()
            out["gesture"] = {**r.cards["gesture"], "classes": {str(c): LABEL_NAMES_EN[c] for c in r.gesture.classes},
                              "features": info["features"], "model_class": info["model_class"],
                              "preprocessing": info["preprocessing"], "reject_threshold": info["reject_threshold"],
                              "train_subjects": len(info["train_subjects"]), "metrics": info["metrics"]}
        if r.fatigue is not None:
            out["fatigue"] = {**r.cards["fatigue"], "classes": {str(k): v for k, v in FATIGUE_NAMES.items()},
                              "inputs": len(r.fatigue["columns"])}
        for task in ("force", "force_levels", "force_change"):
            if task in r.cards:
                out[task] = r.cards[task]
        if "fatigue_single" in r.cards:
            out["fatigue_single"] = {**r.cards["fatigue_single"], "classes": {str(k): v for k, v in FATIGUE_NAMES.items()}}
        return out

    @app.get("/metrics", summary="Monitoring counters since start-up")
    def metrics():
        r = registry()
        return {task: s.as_dict() for task, s in r.stats.items()}

    @app.get("/logs", summary="Recent request log lines (the same lines the server prints)")
    def logs(after: int = 0):
        r = registry()
        with r.lock:
            lines = [e for e in r.log if e["seq"] > after]
        return {"last": r.seq, "lines": lines}

    # ------------------------------------------------------------ live device: the two-channel ADS1292 board
    # 读串口、校准与逐 50 ms 预测在 hardware/tools/viewer/live.py；只在仓库克隆中、装了 pyserial 时可用。
    # 实时识别不用 UCI 八路模型（通道数不同），而是报告第 7 节的做法：本人先校准，再用 LDA。
    # 校准得到的模型存在 data/processed/device/（不入库），下次连接时自动加载，可以不校准直接预测。
    def note(text):
        stamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        registry().trace({"time": stamp, "id": "device", "method": "-", "path": "/device", "status": 0, "ms": 0,
                          "uploads": 0, "text": f"{stamp} device   {text}"})

    def device():
        session = getattr(app.state, "live", None)
        if session is not None:
            return session
        viewer = ROOT / "hardware" / "tools" / "viewer"
        if not (viewer / "live.py").exists():
            raise HTTPException(503, "live device support needs a clone of the repository (hardware/tools/viewer/live.py)")
        try:
            import serial  # noqa: F401
        except ImportError:
            raise HTTPException(503, 'pyserial is not installed: pip install -e ".[hardware]" (or pip install pyserial)') from None
        if str(viewer) not in sys.path:
            sys.path.insert(0, str(viewer))
        import live as live_module
        app.state.live = live_module.LiveSession(on_event=note, store=ROOT / "data" / "processed" / "device" / "gesture_live.joblib")
        return app.state.live

    @app.get("/device/ports", summary="Serial ports on this computer (the board's USB port shows as a USB serial device)")
    def device_ports():
        device()
        import live as live_module
        return {"ports": live_module.list_ports()}

    @app.post("/device/connect", summary="Open the board's serial port, set 2000 SPS / PGA 6 / electrodes and start the raw stream")
    def device_connect(request: Request, port: str, baud: int = 921600):
        session = device()
        request.state.detail["port"] = port
        try:
            session.connect(port, baud)
        except RuntimeError as e:
            raise HTTPException(409, str(e)) from None
        except Exception as e:  # noqa: BLE001  (serial.SerialException and OS errors: wrong port, port busy)
            raise HTTPException(400, f"cannot open {port}: {e}") from None
        return {"connected": True, "port": port}

    @app.post("/device/disconnect", summary="Stop the stream and close the serial port")
    def device_disconnect():
        session = getattr(app.state, "live", None)
        if session is not None:
            session.disconnect()
        return {"connected": False}

    @app.post("/device/calibrate", summary="Start the guided calibration: rest, fist, wrist flexion, wrist extension, 3 s each per round")
    def device_calibrate(request: Request, rounds: int = 2):
        session = device()
        if not 1 <= rounds <= 3:
            raise HTTPException(422, "rounds must be 1, 2 or 3")
        if not session.connected:
            raise HTTPException(409, "connect the device first")
        request.state.detail["rounds"] = rounds
        try:
            session.start_calibration(rounds)
        except RuntimeError as e:
            raise HTTPException(409, str(e)) from None
        import live as live_module
        phases = live_module.schedule(rounds)
        return {"rounds": rounds, "seconds": sum(p[2] for p in phases),
                "phases": [{"phase": k, "gesture": live_module.LABEL[g] if g else None, "seconds": d, "round": r} for k, g, d, r in phases]}

    @app.post("/device/calibrate/cancel", summary="Abandon a running calibration")
    def device_calibrate_cancel():
        device().cancel_calibration()
        return {"cancelled": True}

    @app.post("/device/model/load", summary="Predict with the saved model of the last calibration (same rate, gain and input), without calibrating")
    def device_model_load():
        session = device()
        try:
            session.load_saved()
        except RuntimeError as e:
            raise HTTPException(409, str(e)) from None
        return {"model": session.training}

    @app.post("/device/model/forget", summary="Delete the saved calibration")
    def device_model_forget():
        device().forget_saved()
        return {"saved_model": None}

    @app.post("/device/params", summary="Sampling rate, range and input, with the viewer's index tables (rate 4 = 2000 SPS, range 4 = PGA 6, input 0 = electrodes)")
    def device_params(request: Request, rate: int = 4, range: int = 4, input: int = 0):  # noqa: A002  (names of the device fields)
        session = device()
        if not (0 <= rate <= 5 and 0 <= range <= 6 and 0 <= input <= 2):
            raise HTTPException(422, "rate 0-5, range 0-6, input 0-2 (hardware/docs/通信协议.md, address 0x12)")
        request.state.detail.update(rate=rate, range=range, input=input)
        try:
            session.set_params(rate, range, input)
        except RuntimeError as e:
            raise HTTPException(409, str(e)) from None
        return {"rate": rate, "range": range, "input": input}

    @app.post("/device/stream", summary="Start or stop the raw stream (the viewer's start/stop button)")
    def device_stream(on: bool = True):
        try:
            device().set_stream(on)
        except RuntimeError as e:
            raise HTTPException(409, str(e)) from None
        return {"streaming": on}

    @app.get("/device/live", summary="Device state since sample `after`: waveform (min/max per 8 samples, filtered and raw), sampling, lead-off, link, calibration, model and predictions; detail=true adds the RMS trend and the spectrum of the last second")
    def device_live(after: int = 0, detail: bool = False):
        return device().snapshot(after, detail)

    def need(task):
        r = registry()
        model = getattr(r, task)
        if model is None:
            raise HTTPException(503, f"{task} model unavailable: {r.errors.get(task)}")
        return model

    def finish(request, task, result):
        request.state.detail.update(windows=result["windows"], model_ms=1000 * result["_seconds"])
        registry().record(task, result["windows"], result.pop("_seconds"), result.pop("_names"),
                          result.pop("_unknown", 0), result.pop("_low", 0))
        return result

    def failed(request, task, status, error):
        registry().record(task, error=True)
        request.state.detail["error"] = str(error)[:80]
        raise HTTPException(status, str(error)) from (error if isinstance(error, Exception) else None)

    @app.post("/gesture/predict", summary="Recognise gestures in a JSON signal (N × 8, ~1 kHz)")
    def gesture_predict(request: Request, body: GestureRequest):
        model = need("gesture")
        signal = np.asarray(body.signal, dtype=float)
        if signal.ndim != 2 or signal.shape[1] != CHANNELS:
            failed(request, "gesture", 422, f"signal 必须是 N × {CHANNELS} 的二维数组")
        if len(signal) > MAX_SAMPLES or not np.isfinite(signal).all():
            failed(request, "gesture", 422, f"signal 最多 {MAX_SAMPLES} 行，且只能包含有限数值")
        n = len(signal)
        timestamps = np.asarray(body.time_ms if body.time_ms is not None else np.arange(n), dtype=float)
        labels = None if body.labels is None else np.asarray(body.labels, dtype=int)
        if len(timestamps) != n or (labels is not None and len(labels) != n) or np.any(np.diff(timestamps) < 0):
            failed(request, "gesture", 422, "time_ms 与 labels 的长度必须等于 signal 行数，时间不能倒退")
        try:
            return finish(request, "gesture", predict_gesture(model, signal, timestamps, labels, body.include_windows))
        except ValueError as error:
            failed(request, "gesture", 400, error)

    @app.post("/gesture/predict-file", summary="Recognise gestures in an uploaded UCI .txt/.csv recording")
    async def gesture_predict_file(request: Request, file: UploadFile = File(...), include_windows: bool = False):
        model = need("gesture")
        path = await _spool(request, file, Path(file.filename or "x.txt").suffix or ".txt")
        try:
            signal, timestamps, labels = read_input(path)
            result = predict_gesture(model, signal, timestamps, labels, include_windows)
            return finish(request, "gesture", {"file": file.filename, **result})
        except ValueError as error:
            failed(request, "gesture", 400, error)
        finally:
            path.unlink(missing_ok=True)

    @app.post("/force/predict-file", summary="Ten finger forces (and three force levels) from an uploaded putEMG-Force CSV (24 channels, 5120 Hz)")
    async def force_predict_file(request: Request, file: UploadFile = File(...), include_windows: bool = True):
        from emginsight.force.predict import infer_file
        r = registry()
        model = need("force")
        path = await _spool(request, file, ".csv")
        try:
            frame, summary = infer_file(path, model, r.force_reference, r.force_levels)
        except (ValueError, KeyError) as error:
            failed(request, "force", 400, error)
        finally:
            path.unlink(missing_ok=True)
        seconds = summary["seconds"]["features_and_predict"]
        targets = list(model.targets)
        out = {"task": "force", "file": file.filename, "windows": summary["windows"],
               "window_size": model.preprocessing["window_size"], "step_size": model.preprocessing["step_size"],
               "duration_s": summary["duration_s"], "ms_per_window": summary["ms_per_window"], "targets": targets,
               "unit": "putEMG raw force units relative to the 4 s rest calibration (not newtons)",
               "calibration_s": model.preprocessing["calibration_seconds"], "notes": summary["notes"],
               "drift": summary["drift"]}
        for key in ("evaluation", "level_share", "level_evaluation"):
            if key in summary:
                out[key] = summary[key]
        if include_windows:
            rows = []
            for row in frame.itertuples(index=False):
                d = row._asdict()
                item = {"time_s": round(float(d["time_s"]), 3), "force": [round(float(d[f"{t}_pred"]), 2) for t in targets]}
                if f"{targets[0]}_true" in d:
                    item["measured"] = [round(float(d[f"{t}_true"]), 2) for t in targets]
                if "level_name" in d:
                    item["level"] = d["level_name"]
                    item["level_probabilities"] = {k[len("level_prob_"):]: round(float(v), 4) for k, v in d.items() if k.startswith("level_prob_")}
                    if "level_true" in d:
                        item["level_measured"] = {0: "rest", 1: "light", 2: "heavy"}[int(d["level_true"])]
                rows.append(item)
            out["predictions"] = rows
        names = list(frame["level_name"]) if "level_name" in frame else []
        request.state.detail.update(windows=summary["windows"], model_ms=1000 * seconds)
        r.record("force", summary["windows"], seconds, names)
        return out

    @app.post("/force-change/predict-file", summary="Force change between two visits: a visits.csv list plus the recordings it names")
    async def force_change_predict_file(request: Request, visits: UploadFile = File(...),
                                        recordings: list[UploadFile] = File(...)):
        from emginsight.force.change_predict import infer
        r = registry()
        model = need("force_change")
        folder = Path(tempfile.mkdtemp(prefix="emg-change-"))
        try:
            list_path = await _spool(request, visits, ".csv", folder)
            for upload in recordings:
                await _spool(request, upload, ".csv", folder)
            began = time.perf_counter()
            details, daily, delta = infer(list_path, r.force, model)
            seconds = time.perf_counter() - began
        except (ValueError, KeyError, FileNotFoundError) as error:
            failed(request, "force_change", 400, error)
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        out = {"task": "force_change", "patient": str(details.patient.iloc[0]), "protocol": str(details.protocol.iloc[0]),
               "baseline": str(daily.index[0]), "followup": str(daily.index[1]), "change": delta,
               "unit": "putEMG raw force units", "direction": "stronger" if delta > 0 else "weaker",
               "trials": [{"date": str(row.date), "record": str(row.record), "start_s": round(float(row.start_s), 3),
                           "end_s": round(float(row.end_s), 3), "estimate": round(float(row.estimate), 3),
                           "finger_medians": [round(float(getattr(row, f"FORCE_{i}_pred")), 2) for i in range(1, 11)]}
                          for row in details.itertuples(index=False)],
               "daily": [{"date": str(d), "median": float(v["median"]), "count": int(v["count"])} for d, v in daily.iterrows()],
               "stage1_sha256": model.stage1_sha256, "seconds": seconds,
               "note": "Each hold gives the median of the ten finger predictions; a ridge model fuses them into one force, "
                       "and the change is the follow-up median minus the baseline median."}
        request.state.detail.update(trials=len(details), change=round(delta, 3), model_ms=1000 * seconds)
        r.record("force_change", len(details), seconds, [out["direction"]])
        return out

    @app.post("/fatigue/predict-file", summary="Estimate self-rated fatigue over an uploaded Zenodo trial CSV (4 muscles, one side)")
    async def fatigue_predict_file(request: Request, file: UploadFile = File(...), include_windows: bool = True):
        r = registry()
        model = need("fatigue")
        from emginsight.fatigue.full_dataset import predict_record  # 延迟导入：仅疲劳接口需要
        path = await _spool(request, file, ".csv")
        try:
            began = time.perf_counter()
            frame = predict_record(path, model)
            seconds = time.perf_counter() - began
        except (ValueError, KeyError) as error:
            failed(request, "fatigue", 400, error)
        finally:
            path.unlink(missing_ok=True)
        labels = frame.predicted_label.astype(int).to_numpy()
        names = [FATIGUE_NAMES[int(v)] for v in labels]
        counts = {n: int(np.sum(labels == k)) for k, n in FATIGUE_NAMES.items()}
        first_tired = next((float(s) for s, v in zip(frame.start_seconds, labels) if v == 2), None)
        out = {"task": "fatigue", "file": file.filename, "windows": len(frame), "predicted_share": {k: v / len(frame) for k, v in counts.items()},
               "final_level": names[-1], "first_tired_s": first_tired, "ms_per_window": 1000 * seconds / len(frame),
               "note": "Estimated self-rated fatigue; in 4-fold CV it did not beat an elapsed-time baseline (0.496 vs 0.526 macro-F1)."}
        if include_windows:
            prob = [c for c in frame.columns if c.startswith("prob_")]
            out["predictions"] = [{"start_s": round(float(row.start_seconds), 3), "end_s": round(float(row.end_seconds), 3),
                                   "label": int(row.predicted_label), "name": FATIGUE_NAMES[int(row.predicted_label)],
                                   "probabilities": {FATIGUE_NAMES[int(c.split("_")[1])]: round(float(getattr(row, c)), 4) for c in prob}}
                                  for row in frame.itertuples()]
        request.state.detail.update(windows=len(frame), model_ms=1000 * seconds)
        r.record("fatigue", len(frame), seconds, names)
        return out

    @app.post("/fatigue-single/predict-file", summary="Estimate self-rated fatigue from the right biceps alone (Zenodo trial CSV, 1259 Hz)")
    async def fatigue_single_predict_file(request: Request, file: UploadFile = File(...), include_windows: bool = True):
        from emginsight.fatigue.single_channel import predict_fatigue_signal, read_biceps_csv
        r = registry()
        model = need("fatigue_single")
        path = await _spool(request, file, ".csv")
        try:
            began = time.perf_counter()
            signal, seconds_axis = read_biceps_csv(path)
            frame = predict_fatigue_signal(signal, seconds_axis, model)
            seconds = time.perf_counter() - began
        except (ValueError, KeyError) as error:
            failed(request, "fatigue_single", 400, error)
        finally:
            path.unlink(missing_ok=True)
        labels = frame.predicted_label.astype(int).to_numpy()
        names = [FATIGUE_NAMES[int(v)] for v in labels]
        counts = {n: int(np.sum(labels == k)) for k, n in FATIGUE_NAMES.items()}
        out = {"task": "fatigue_single", "file": file.filename, "windows": len(frame),
               "predicted_share": {k: v / len(frame) for k, v in counts.items()}, "final_level": names[-1],
               "first_tired_s": next((float(s) for s, v in zip(frame.start_seconds, labels) if v == 2), None),
               "ms_per_window": 1000 * seconds / len(frame),
               "note": "Estimated self-rated fatigue from one channel; offline evaluation on two held-out people, not a diagnosis."}
        if include_windows:
            out["predictions"] = [{"start_s": round(float(row.start_seconds), 3), "end_s": round(float(row.end_seconds), 3),
                                   "label": int(row.predicted_label), "name": FATIGUE_NAMES[int(row.predicted_label)]}
                                  for row in frame.itertuples()]
        request.state.detail.update(windows=len(frame), model_ms=1000 * seconds)
        r.record("fatigue_single", len(frame), seconds, names)
        return out

    return app


app = create_app()
