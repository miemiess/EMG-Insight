"""EMGInsight 在线推理 API（FastAPI）：手势识别与自感疲劳两个已训练模型。

本地运行（项目根目录，需 pip install -e .[api]）：
    uvicorn emginsight.serving.app:app --port 8000
然后打开 http://localhost:8000/demo（演示页：上传文件、看逐窗结果与监控）或 /docs（Swagger）。
容器与 Kubernetes 部署见 deploy/api/README.md。

模型路径由环境变量指定，未设置时依次查找 deploy/api/models/ 与 results/runs/：
    EMG_GESTURE_MODEL / EMG_GESTURE_CARD     手势模型文件与模型卡（含 SHA-256）
    EMG_FATIGUE_MODEL / EMG_FATIGUE_CARD     疲劳模型文件与模型卡
启动时核对 SHA-256 与 scikit-learn 版本；某个模型缺失或不匹配时，其余接口照常可用，该任务返回 503。
演示页与示例文件：EMG_DEMO_PAGE（默认 demo/web/model.html）、EMG_EXAMPLE_FILE（默认 deploy/api/examples/ 下的 UCI 示例）。
EMG_CORS_ORIGINS：允许跨源调用的来源，逗号分隔；默认是项目网站与本地文件（null），供静态演示页连接本机服务。
"""

from contextlib import asynccontextmanager
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import tempfile
import threading
import time

import joblib
import numpy as np
import sklearn
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from pydantic import BaseModel, Field

from emginsight.common.artifacts import file_sha256
from emginsight.gesture.model import LABEL_NAMES_EN, UNKNOWN, load_gesture_model
from emginsight.gesture.predict import LOW_CONFIDENCE, read_input, window_starts

API_VERSION = "1.0.0"
CHANNELS = 8
MAX_SAMPLES = 600_000            # 约 10 分钟的 1 kHz 八路信号
MAX_UPLOAD_MB = float(os.environ.get("EMG_MAX_UPLOAD_MB", "60"))
FATIGUE_NAMES = {0: "not tired", 1: "transition", 2: "tired"}
# 只读推理接口、不带凭据：项目网站与本地打开的演示页（来源为 null）可以调用本机上运行的服务
CORS_ORIGINS = os.environ.get("EMG_CORS_ORIGINS", "https://miemiess.github.io,null")
ROOT = Path(__file__).resolve().parents[3]


## @brief 按环境变量、deploy/api/models/、results/ 的顺序找第一个存在的文件。
# @param env 环境变量名。
# @param candidates 相对项目根目录的候选路径。
# @return Path 或 None。
def _locate(env, *candidates):
    if os.environ.get(env):
        return Path(os.environ[env])
    return next((ROOT / c for c in candidates if (ROOT / c).exists()), None)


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
               "predicted_share": {k: v / self.windows for k, v in sorted(self.labels.items())} if self.windows else {}}
        if self.unknown or self.low_confidence:
            out["unknown_share"] = self.unknown / self.windows
            out["low_confidence_share"] = self.low_confidence / self.windows
        return out


class Registry:
    """启动时读取并校验模型；保存每个任务的模型、模型卡、加载错误和监控计数。"""

    def __init__(self, gesture_model=None, gesture_card=None, fatigue_model=None, fatigue_card=None):
        self.lock = threading.Lock()
        self.started = time.time()
        self.stats = {"gesture": Stats(), "fatigue": Stats()}
        self.gesture = self.fatigue = None
        self.cards, self.errors = {}, {}
        gm = gesture_model or _locate("EMG_GESTURE_MODEL", "deploy/api/models/gesture_model.joblib", "results/runs/gesture/gesture_model.joblib")
        gc = gesture_card or _locate("EMG_GESTURE_CARD", "deploy/api/models/gesture_model_card.json", "results/gesture/classification/model_card.json")
        fm = fatigue_model or _locate("EMG_FATIGUE_MODEL", "deploy/api/models/fatigue_model.joblib", "results/runs/fatigue/full_dataset/fatigue_model.joblib")
        fc = fatigue_card or _locate("EMG_FATIGUE_CARD", "deploy/api/models/fatigue_model_card.json", "results/fatigue/full_dataset/model_card.json")
        try:
            if not gm or not gc:
                raise FileNotFoundError("未找到手势模型或模型卡")
            card = json.loads(Path(gc).read_text(encoding="utf-8"))
            self.gesture = load_gesture_model(gm, card["sha256"])
            self.cards["gesture"] = {"sha256": card["sha256"], "file": Path(gm).name}
        except Exception as error:  # noqa: BLE001  启动不因单个模型失败而中断
            self.errors["gesture"] = str(error)
        try:
            if not fm or not fc:
                raise FileNotFoundError("未找到疲劳模型或模型卡")
            card = json.loads(Path(fc).read_text(encoding="utf-8"))
            if file_sha256(fm) != card["sha256"]:
                raise ValueError("疲劳模型的 SHA-256 与模型卡不一致")
            if card.get("sklearn") != sklearn.__version__:
                raise ValueError(f"疲劳模型由 scikit-learn {card.get('sklearn')} 训练，当前为 {sklearn.__version__}")
            self.fatigue = joblib.load(fm)
            self.cards["fatigue"] = {"sha256": card["sha256"], "file": Path(fm).name, "selected": card.get("selected"),
                                     "groups": card.get("groups")}
        except Exception as error:  # noqa: BLE001
            self.errors["fatigue"] = str(error)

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


## @brief 把上传文件写入临时文件（读取函数需要路径），超过大小上限时报错。
# @param upload FastAPI UploadFile。
# @param suffix 临时文件后缀。
# @return Path 临时文件路径，调用方负责删除。
async def _spool(upload, suffix):
    data = await upload.read()
    if len(data) > MAX_UPLOAD_MB * 1e6:
        raise HTTPException(413, f"文件超过 {MAX_UPLOAD_MB:g} MB 上限")
    handle = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
    handle.write(data)
    handle.close()
    return Path(handle.name)


## @brief 创建应用；测试可传入模型路径，部署时从环境变量读取。
# @return FastAPI 应用。
def create_app(**paths):
    @asynccontextmanager
    async def lifespan(app):
        app.state.registry = Registry(**paths)
        yield

    app = FastAPI(title="EMGInsight inference API", version=API_VERSION, lifespan=lifespan,
                  description="Gesture recognition (UCI, 8 channels) and self-rated fatigue (Zenodo, 4 muscles) "
                              "from surface EMG. Models are loaded once, checked against their SHA-256 model cards, "
                              "and served with input validation and simple monitoring counters.")

    app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in CORS_ORIGINS.split(",") if o.strip()],
                       allow_methods=["GET", "POST"], allow_headers=["*"])
    demo_page = _locate("EMG_DEMO_PAGE", "demo/web/model.html")
    example_file = _locate("EMG_EXAMPLE_FILE", "deploy/api/examples/uci_p09_rest_fist.txt")

    def registry():
        return app.state.registry

    @app.get("/", include_in_schema=False)
    def root():
        return RedirectResponse("/docs")

    @app.get("/demo", include_in_schema=False)
    def demo():
        """演示页：在浏览器里上传文件调用本服务，显示逐窗结果、/models 与 /metrics。"""
        if not demo_page or not Path(demo_page).is_file():
            raise HTTPException(404, "demo page not packaged (EMG_DEMO_PAGE)")
        return FileResponse(demo_page, media_type="text/html")

    @app.get("/demo/example.txt", include_in_schema=False)
    def demo_example():
        """演示页的示例：UCI 测试者 09，先静息后握拳，未参与训练。"""
        if not example_file or not Path(example_file).is_file():
            raise HTTPException(404, "example file not packaged (EMG_EXAMPLE_FILE)")
        return FileResponse(example_file, media_type="text/plain", filename="uci_p09_rest_fist.txt")

    @app.get("/health", summary="Liveness/readiness: which models are loaded")
    def health():
        r = registry()
        ok = r.gesture is not None or r.fatigue is not None
        body = {"status": "ok" if ok else "unavailable", "version": API_VERSION, "sklearn": sklearn.__version__,
                "uptime_s": round(time.time() - r.started, 1),
                "models": {"gesture": r.gesture is not None, "fatigue": r.fatigue is not None}, "errors": r.errors}
        if not ok:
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
        return out

    @app.get("/metrics", summary="Monitoring counters since start-up")
    def metrics():
        r = registry()
        return {task: s.as_dict() for task, s in r.stats.items()}

    def gesture_model():
        r = registry()
        if r.gesture is None:
            raise HTTPException(503, f"gesture model unavailable: {r.errors.get('gesture')}")
        return r.gesture

    def finish(task, result):
        registry().record(task, result["windows"], result.pop("_seconds"), result.pop("_names"),
                          result.pop("_unknown", 0), result.pop("_low", 0))
        return result

    @app.post("/gesture/predict", summary="Recognise gestures in a JSON signal (N × 8, ~1 kHz)")
    def gesture_predict(request: GestureRequest):
        model = gesture_model()
        signal = np.asarray(request.signal, dtype=float)
        if signal.ndim != 2 or signal.shape[1] != CHANNELS:
            registry().record("gesture", error=True)
            raise HTTPException(422, f"signal 必须是 N × {CHANNELS} 的二维数组")
        if len(signal) > MAX_SAMPLES or not np.isfinite(signal).all():
            registry().record("gesture", error=True)
            raise HTTPException(422, f"signal 最多 {MAX_SAMPLES} 行，且只能包含有限数值")
        n = len(signal)
        timestamps = np.asarray(request.time_ms if request.time_ms is not None else np.arange(n), dtype=float)
        labels = None if request.labels is None else np.asarray(request.labels, dtype=int)
        if len(timestamps) != n or (labels is not None and len(labels) != n) or np.any(np.diff(timestamps) < 0):
            registry().record("gesture", error=True)
            raise HTTPException(422, "time_ms 与 labels 的长度必须等于 signal 行数，时间不能倒退")
        try:
            return finish("gesture", predict_gesture(model, signal, timestamps, labels, request.include_windows))
        except ValueError as error:
            registry().record("gesture", error=True)
            raise HTTPException(400, str(error)) from error

    @app.post("/gesture/predict-file", summary="Recognise gestures in an uploaded UCI .txt/.csv recording")
    async def gesture_predict_file(file: UploadFile = File(...), include_windows: bool = False):
        model = gesture_model()
        path = await _spool(file, Path(file.filename or "x.txt").suffix or ".txt")
        try:
            signal, timestamps, labels = read_input(path)
            result = predict_gesture(model, signal, timestamps, labels, include_windows)
            return finish("gesture", {"file": file.filename, **result})
        except ValueError as error:
            registry().record("gesture", error=True)
            raise HTTPException(400, str(error)) from error
        finally:
            path.unlink(missing_ok=True)

    @app.post("/fatigue/predict-file", summary="Estimate self-rated fatigue over an uploaded Zenodo trial CSV (4 muscles, one side)")
    async def fatigue_predict_file(file: UploadFile = File(...), include_windows: bool = True):
        r = registry()
        if r.fatigue is None:
            raise HTTPException(503, f"fatigue model unavailable: {r.errors.get('fatigue')}")
        from emginsight.fatigue.full_dataset import predict_record  # 延迟导入：仅疲劳接口需要
        path = await _spool(file, ".csv")
        try:
            began = time.perf_counter()
            frame = predict_record(path, r.fatigue)
            seconds = time.perf_counter() - began
        except (ValueError, KeyError) as error:
            r.record("fatigue", error=True)
            raise HTTPException(400, str(error)) from error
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
        r.record("fatigue", len(frame), seconds, names)
        return out

    return app


app = create_app()
