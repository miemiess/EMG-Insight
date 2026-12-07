"""部署后的冒烟测试，只用 Python 标准库：python deploy/api/smoke_test.py http://localhost:8000

检查 /health 中手势与四路疲劳两个模型已加载（其余四个模型的文件在 Google Drive 上，不进镜像）；用 UCI 测试者 09 的示例（静息 → 握拳）调用手势接口并核对准确率；
用合成的四路同侧 CSV 调用疲劳接口，只检查流程与返回结构（合成信号没有真实疲劳含义）；检查 /demo 演示页随镜像发布。
"""
import io
import json
import math
import random
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000").rstrip("/")
EXAMPLE = Path(__file__).with_name("examples") / "uci_p09_rest_fist.txt"


def call(path, body=None, headers=None):
    request = urllib.request.Request(BASE + path, data=body, headers=headers or {})
    with urllib.request.urlopen(request, timeout=120) as response:
        return json.loads(response.read())


def multipart(name, filename, content):
    boundary = "----emginsight%d" % random.randrange(10**12)
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"; filename=\"{filename}\"\r\n"
            f"Content-Type: text/csv\r\n\r\n").encode() + content + f"\r\n--{boundary}--\r\n".encode()
    return body, {"Content-Type": f"multipart/form-data; boundary={boundary}"}


def synthetic_fatigue_csv(seconds=40, fs=1259.0):
    """四路右侧肌电：每路前一列为秒时间 X [s]，列名格式与 Zenodo 原始文件一致。"""
    muscles = ["R BICEPS BRACHII: EMG 1 [V]", "R DELTOID ANTERIOR: EMG 2 [V]", "R DELTOID MEDIUS: EMG 6 [V]", "R DELTOID POSTERIOR: EMG 7 [V]"]
    rng = random.Random(42)
    out = io.StringIO()
    out.write(",".join(f"X [s]{'' if i == 0 else '.' + str(i)},{m}" for i, m in enumerate(muscles)) + "\n")
    for k in range(int(seconds * fs)):
        t = k / fs
        amp = 4e-5 * (1 + t / seconds)
        out.write(",".join(f"{t:.6f},{amp * rng.gauss(0, 1) * (1 + 0.3 * math.sin(2 * math.pi * 0.5 * t)):.4e}" for _ in muscles) + "\n")
    return out.getvalue().encode()


def main():
    for attempt in range(60):                     # 等待容器或 Pod 就绪
        try:
            health = call("/health")
            break
        except (urllib.error.URLError, ConnectionError, OSError):
            time.sleep(2)
    else:
        raise SystemExit(f"{BASE}/health 无响应")
    # 镜像只带仓库内的手势与四路疲劳模型；力度与单路疲劳模型在 Google Drive 上，镜像中显示为未加载
    assert health["models"]["gesture"] and health["models"]["fatigue"], health
    print("health", health)

    rows = [line.split() for line in EXAMPLE.read_text(encoding="utf-8").splitlines()[1:]]
    payload = {"time_ms": [float(r[0]) for r in rows], "signal": [[float(v) for v in r[1:9]] for r in rows],
               "labels": [int(r[9]) for r in rows], "include_windows": False}
    gesture = call("/gesture/predict", json.dumps(payload).encode(), {"Content-Type": "application/json"})
    print("gesture", {k: gesture[k] for k in ("windows", "majority", "evaluation", "ms_per_window")})
    assert gesture["evaluation"]["windows"] >= 20 and gesture["evaluation"]["accuracy"] >= 0.9, gesture["evaluation"]
    assert gesture["predicted_share"]["fist"] > 0.2

    body, headers = multipart("file", EXAMPLE.name, EXAMPLE.read_bytes())
    upload = call("/gesture/predict-file", body, headers)
    assert upload["windows"] == gesture["windows"], upload

    body, headers = multipart("file", "synthetic_trial.csv", synthetic_fatigue_csv())
    fatigue = call("/fatigue/predict-file?include_windows=false", body, headers)
    print("fatigue", {k: fatigue[k] for k in ("windows", "predicted_share", "final_level", "ms_per_window")})
    assert fatigue["windows"] > 5 and abs(sum(fatigue["predicted_share"].values()) - 1) < 1e-6

    with urllib.request.urlopen(BASE + "/demo", timeout=30) as response:        # 演示页随镜像发布
        page = response.read().decode("utf-8")
    assert "Connect to the" in page and "/gesture/predict-file" in page, "demo page"
    with urllib.request.urlopen(BASE + "/demo/example.txt", timeout=30) as response:
        assert response.read() == EXAMPLE.read_bytes(), "demo example file"

    metrics = call("/metrics")
    assert metrics["gesture"]["requests"] >= 1 and metrics["fatigue"]["requests"] >= 1, metrics   # 计数按进程统计
    print("smoke test passed:", BASE)


if __name__ == "__main__":
    main()
