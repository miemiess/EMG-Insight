# 在线推理 API（FastAPI）

把手势识别与自感疲劳两个已训练模型封装成 HTTP 服务。代码在 [`src/emginsight/serving/app.py`](../../src/emginsight/serving/app.py)，镜像由本目录的 [Dockerfile](Dockerfile) 构建，Kubernetes 清单在 [`deploy/k8s/`](../k8s/)，持续集成与部署见 [`.github/workflows/ci-cd.yml`](../../.github/workflows/ci-cd.yml)。

## 接口

| 方法与路径 | 作用 |
| --- | --- |
| `GET /docs` | Swagger 交互页面，可直接上传文件试用 |
| `GET /health` | 两个模型是否已加载，用于容器健康检查和 Kubernetes 探针 |
| `GET /models` | 模型卡摘要：SHA-256、类别、特征、拒识阈值、训练人数与测试指标 |
| `GET /metrics` | 启动以来的请求数、失败数、窗口数、每窗耗时、各类占比、“未知”与低置信度比例 |
| `POST /gesture/predict` | JSON：`signal` 为 N × 8 的 UCI 原始肌电（约 1 kHz），可选 `time_ms`、`labels`；返回逐窗手势、六类概率与汇总 |
| `POST /gesture/predict-file` | 上传 UCI `.txt` / `.csv` 记录，读取规则与批处理镜像相同 |
| `POST /fatigue/predict-file` | 上传 Zenodo 单侧四路原始试验 CSV，返回逐窗自感疲劳等级与概率 |

输入不符合要求时返回 422（形状、长度、非有限值）或 400（不足一个窗口、缺少通道等），文件上限默认 60 MB（环境变量 `EMG_MAX_UPLOAD_MB`）。疲劳模型在四折交叉验证中没有超过“只看运动时长”的基线（0.496 对 0.526），响应中的 `note` 字段注明了这一点。

## 模型文件

[`models/`](models/) 中的两个模型文件由 `results/runs/` 复制而来，是仓库里唯一受 Git 跟踪的模型文件（手势 2.4 MB、疲劳 4 KB），以便 CI 构建镜像。服务启动时核对 SHA-256 与 scikit-learn 版本，测试 `tests/serving/test_api.py` 还检查这里的模型卡与 `results/` 中的正式模型卡一致。重新训练后执行：

```powershell
Copy-Item results/runs/gesture/gesture_model.joblib, results/runs/fatigue/full_dataset/fatigue_model.joblib deploy/api/models/
Copy-Item results/gesture/classification/model_card.json deploy/api/models/gesture_model_card.json
Copy-Item results/fatigue/full_dataset/model_card.json deploy/api/models/fatigue_model_card.json
```

## 本地运行

```powershell
pip install -e ".[api]"
uvicorn emginsight.serving.app:app --port 8000     # 打开 http://localhost:8000/docs
```

或者用 Docker（在项目根目录）：

```powershell
docker build -f deploy/api/Dockerfile -t emginsight-api .
docker run --rm -p 8000:8000 emginsight-api
python deploy/api/smoke_test.py http://localhost:8000
```

[`examples/uci_p09_rest_fist.txt`](examples/uci_p09_rest_fist.txt) 截取自 UCI 公开数据集中测试用户 09 的一段记录（约 5 秒，静息 → 握拳，带标注）。该用户从未参与训练或选型。冒烟测试用它调用手势接口，并要求有标注窗口的准确率不低于 0.9（当前为 31/31）。疲劳接口用合成的四路 CSV 只检查流程。

## Kubernetes

```powershell
kubectl apply -k deploy/k8s                       # Deployment（2 副本，/health 探针）、Service、HPA
kubectl set image deployment/emginsight-api api=ghcr.io/<owner>/emginsight-api:<tag>
kubectl port-forward service/emginsight-api 8080:80
```

每个容器只运行一个 uvicorn 进程，`/metrics` 的计数按进程统计；扩容由副本数和 HPA（CPU 70%）完成。

## CI/CD

每次推送和拉取请求都会运行 GitHub Actions：

1. **test**：安装 `deploy/requirements.txt` 与 `deploy/api/requirements.txt` 中的固定依赖，运行全部测试。
2. **package**：构建 API 镜像，启动容器后运行冒烟测试；推送到 `main` 时把镜像以 `latest` 和提交号发布到 GitHub Container Registry。
3. **deploy**：在 kind 临时集群中应用 `deploy/k8s/`，等待滚动更新完成，再通过 Service 运行同一冒烟测试。如果仓库设置了 `KUBE_CONFIG` 密钥（base64 编码的 kubeconfig，例如 EKS 集群），`main` 分支还会用同一份清单和 GHCR 镜像部署到该集群；镜像为私有时，集群需配置拉取凭据。
