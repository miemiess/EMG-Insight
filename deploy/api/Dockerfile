# EMGInsight 在线推理 API（FastAPI + uvicorn）。在项目根目录构建：
#   docker build -f deploy/api/Dockerfile -t emginsight-api .
#   docker run --rm -p 8000:8000 emginsight-api        # 打开 http://localhost:8000/demo 或 /docs
# 模型与模型卡来自 deploy/api/models/（受 Git 跟踪）；启动时核对 SHA-256 与 scikit-learn 版本。
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 MPLBACKEND=Agg PIP_DISABLE_PIP_VERSION_CHECK=1 \
    EMG_GESTURE_MODEL=/app/model/gesture_model.joblib EMG_GESTURE_CARD=/app/model/gesture_model_card.json \
    EMG_FATIGUE_MODEL=/app/model/fatigue_model.joblib EMG_FATIGUE_CARD=/app/model/fatigue_model_card.json \
    EMG_DEMO_PAGE=/app/demo/model.html EMG_EXAMPLE_FILE=/app/demo/uci_p09_rest_fist.txt
WORKDIR /app

COPY deploy/requirements.txt ./requirements.txt
COPY deploy/api/requirements.txt ./requirements-api.txt
RUN pip install --no-cache-dir -r requirements.txt -r requirements-api.txt

COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir --no-deps .

COPY deploy/api/models/ /app/model/
# 演示页（/demo）与它的示例文件
COPY demo/web/model.html deploy/api/examples/uci_p09_rest_fist.txt /app/demo/

RUN useradd --create-home --uid 1000 app
USER app
EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).status == 200 else 1)"

# 每个容器一个进程：监控计数在进程内；横向扩展交给 Kubernetes 副本数与 HPA。
CMD ["uvicorn", "emginsight.serving.app:app", "--host", "0.0.0.0", "--port", "8000"]
