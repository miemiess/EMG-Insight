"""在线推理 API：用仓库内的已训练模型（deploy/api/models/）检查接口、输入校验与监控计数。"""

import importlib.util
import json
from pathlib import Path
import sys

import numpy as np
import pytest

pytest.importorskip("fastapi", reason="API 依赖：pip install -e .[api]")
pytest.importorskip("httpx", reason="TestClient 需要 httpx")
from fastapi.testclient import TestClient  # noqa: E402

from emginsight.serving.app import create_app  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
MODELS = ROOT / "deploy" / "api" / "models"
EXAMPLE = ROOT / "deploy" / "api" / "examples" / "uci_p09_rest_fist.txt"
PATHS = dict(gesture_model=MODELS / "gesture_model.joblib", gesture_card=MODELS / "gesture_model_card.json",
             fatigue_model=MODELS / "fatigue_model.joblib", fatigue_card=MODELS / "fatigue_model_card.json")


def _smoke():
    spec = importlib.util.spec_from_file_location("smoke_test", ROOT / "deploy" / "api" / "smoke_test.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def client():
    with TestClient(create_app(**PATHS)) as c:
        health = c.get("/health").json()
        if not all(health["models"].values()):
            pytest.skip(f"模型未能加载（scikit-learn 版本需与模型卡一致）：{health['errors']}")
        yield c


def _example():
    rows = [line.split() for line in EXAMPLE.read_text(encoding="utf-8").splitlines()[1:]]
    return (np.array([[float(v) for v in r[1:9]] for r in rows]), [float(r[0]) for r in rows], [int(r[9]) for r in rows])


def test_model_cards_match_tracked_results():
    """deploy/api/models/ 中的模型卡必须与 results/ 中正式结果的模型卡一致，避免部署旧模型。"""
    for name, source in (("gesture_model_card.json", "results/gesture/classification/model_card.json"),
                         ("fatigue_model_card.json", "results/fatigue/full_dataset/model_card.json")):
        deployed = json.loads((MODELS / name).read_text(encoding="utf-8"))
        official = json.loads((ROOT / source).read_text(encoding="utf-8"))
        assert deployed["sha256"] == official["sha256"]


def test_health_models_and_docs(client):
    assert client.get("/health").json()["status"] == "ok"
    cards = client.get("/models").json()
    assert set(cards) == {"gesture", "fatigue"} and cards["gesture"]["reject_threshold"] == pytest.approx(0.75)
    assert client.get("/docs").status_code == 200
    assert client.get("/", follow_redirects=False).status_code in (302, 307)


def test_demo_page_and_cors(client):
    """/demo 是课程要求的轻量演示：页面调用本服务；项目网站与本地文件可跨源调用，其他来源不行。"""
    page = client.get("/demo")
    assert page.status_code == 200 and page.headers["content-type"].startswith("text/html")
    assert "Recognise gestures" in page.text and "/gesture/predict-file" in page.text
    assert client.get("/demo/example.txt").content == EXAMPLE.read_bytes()
    for origin, allowed in [("https://miemiess.github.io", True), ("null", True), ("https://example.com", False)]:
        r = client.options("/gesture/predict-file", headers={"Origin": origin, "Access-Control-Request-Method": "POST"})
        assert (r.headers.get("access-control-allow-origin") == origin) is allowed, (origin, dict(r.headers))


def test_gesture_json_on_unseen_participant(client):
    signal, time_ms, labels = _example()
    r = client.post("/gesture/predict", json={"signal": signal.tolist(), "time_ms": time_ms, "labels": labels})
    assert r.status_code == 200
    body = r.json()
    assert body["windows"] == len(body["predictions"]) == 1 + (len(signal) - body["window_size"]) // body["step_size"]
    assert body["evaluation"]["accuracy"] >= 0.9
    first = body["predictions"][0]
    assert sum(first["probabilities"].values()) == pytest.approx(1, abs=1e-3)
    assert {p["name"] for p in body["predictions"]} <= {"unknown", "rest", "fist"}


def test_gesture_file_upload_matches_json(client):
    with EXAMPLE.open("rb") as handle:
        r = client.post("/gesture/predict-file", files={"file": (EXAMPLE.name, handle, "text/plain")})
    assert r.status_code == 200 and r.json()["evaluation"]["accuracy"] >= 0.9 and "predictions" not in r.json()


def test_presentation_replays_the_real_response(client):
    """演示第 23 页回放的 JSON（demo/web/assets/present/api-demo.js）必须与接口当前的返回一致；不一致时重跑 present_api.py。"""
    text = (ROOT / "demo" / "web" / "assets" / "present" / "api-demo.js").read_text(encoding="utf-8")
    saved = json.loads(text[text.index("=") + 1:].rstrip().rstrip(";"))
    with EXAMPLE.open("rb") as handle:
        live = client.post("/gesture/predict-file?include_windows=true", files={"file": (EXAMPLE.name, handle, "text/plain")}).json()
    for body in (saved["response"], live):
        body.pop("ms_per_window")          # timing depends on the machine
    assert saved["response"] == live
    signal, _, labels = _example()
    assert saved["rows"] == len(signal) and len(saved["truth"]) == live["windows"]
    assert sum(t is not None for t in saved["truth"]) == live["evaluation"]["windows"]


def _js_object(path):
    text = path.read_text(encoding="utf-8")
    return json.loads(text[text.index("=", text.index("window.")) + 1:].rstrip().rstrip(";"))


def _browser_model(card):
    """浏览器加载的森林：本地有 data/simulator-data.js（prepare.py 生成、不入库）就用它，否则按同样格式从 API 模型导出。"""
    path = ROOT / "demo" / "web" / "data" / "simulator-data.js"
    if path.exists():
        assert f'"model_sha256":"{card["sha256"]}"' in path.read_text(encoding="utf-8")[:400]
        return _js_object(path)
    from emginsight.gesture.model import load_gesture_model
    gesture = load_gesture_model(MODELS / "gesture_model.joblib", card["sha256"])
    trees = []
    for estimator in gesture.model.estimators_:
        t = estimator.tree_
        trees.append([(t.value[i, 0] / t.value[i, 0].sum()).tolist() if left < 0 else
                      [int(left), int(t.children_right[i]), int(t.feature[i]), float(t.threshold[i])]
                      for i, left in enumerate(t.children_left)])
    return dict(trees=trees, classes=[int(c) for c in gesture.classes], columns=list(gesture.columns),
                mean=gesture.scaler.mean_.tolist(), scale=gesture.scaler.scale_.tolist())


def test_browser_forest_matches_api(client):
    """演示第 23 页在浏览器里用 simulator-data.js 的森林现场推理：按 js/simulation.js 的同样步骤在 Python 里复算，必须与接口一致。"""
    demo = _js_object(ROOT / "demo" / "web" / "assets" / "present" / "api-demo.js")
    card = json.loads((MODELS / "gesture_model_card.json").read_text(encoding="utf-8"))
    assert demo["model_sha256"] == card["sha256"]
    model = _browser_model(card)
    signal = np.asarray(demo["signal_i5"]) / 1e5
    with EXAMPLE.open("rb") as handle:
        api = client.post("/gesture/predict-file?include_windows=true", files={"file": (EXAMPLE.name, handle, "text/plain")}).json()
    size = api["window_size"]
    for pred in api["predictions"]:
        w = signal[pred["start_sample"]:pred["start_sample"] + size]
        feats = np.stack([np.sqrt(np.mean(w ** 2, axis=0)), np.mean(np.abs(w), axis=0),
                          np.sum(np.abs(np.diff(w, axis=0)), axis=0)], axis=1).reshape(-1)
        x = ((feats[model["columns"]] - np.asarray(model["mean"])) / np.asarray(model["scale"])).astype(np.float32).astype(float)
        p = np.zeros(len(model["classes"]))
        for nodes in model["trees"]:
            node = nodes[0]
            while len(node) == 4:
                node = nodes[node[0] if x[node[2]] <= node[3] else node[1]]
            p += node
        p /= len(model["trees"])
        expected = [pred["probabilities"][name] for name in ("rest", "fist", "wrist flexion", "wrist extension", "radial deviation", "ulnar deviation")]
        assert np.allclose(p, expected, atol=1e-4)


@pytest.mark.parametrize("payload, status", [
    ({"signal": [[0.0] * 7] * 300}, 422),                         # 通道数不对
    ({"signal": [[0.0] * 8] * 50}, 400),                          # 不足一个窗口
    ({"signal": [[0.0] * 8] * 300, "time_ms": [0.0] * 10}, 422),  # 时间戳长度不符
    ({"signals": []}, 422),                                       # 缺少字段
])
def test_gesture_rejects_bad_input(client, payload, status):
    assert client.post("/gesture/predict", json=payload).status_code == status


def test_fatigue_upload_and_monitoring(client):
    csv = _smoke().synthetic_fatigue_csv(seconds=30)
    r = client.post("/fatigue/predict-file", files={"file": ("trial.csv", csv, "text/csv")})
    assert r.status_code == 200
    body = r.json()
    assert body["windows"] == len(body["predictions"]) > 0
    assert sum(body["predicted_share"].values()) == pytest.approx(1)
    bad = client.post("/fatigue/predict-file", files={"file": ("bad.csv", b"a,b\n1,2\n", "text/csv")})
    assert bad.status_code == 400
    stats = client.get("/metrics").json()
    assert stats["fatigue"]["requests"] >= 2 and stats["fatigue"]["errors"] >= 1


def test_missing_model_returns_503(tmp_path):
    with TestClient(create_app(gesture_model=tmp_path / "none.joblib", gesture_card=PATHS["gesture_card"],
                               fatigue_model=PATHS["fatigue_model"], fatigue_card=PATHS["fatigue_card"])) as c:
        assert c.get("/health").json()["models"]["gesture"] is False
        assert c.post("/gesture/predict", json={"signal": [[0.0] * 8] * 300}).status_code == 503
