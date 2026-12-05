# EMGInsight

**61.501 Production Machine Learning · 第 12 组**

用传统机器学习分析表面肌电（sEMG），完成手势识别、手指力量估计和肌肉疲劳分类，为辅助交互、假肢与康复研究提供参考。项目只做离线研究，不用于临床。

成员：Ma Mingyang、Han Yuchen、Zhou Ying、Wei Xin、Gao Ruiyan、Li Ji。

**进度：** 公开数据上的 A 数据处理、B 公共特征与模型、C 手势、D 指力、E 疲劳，以及手势通道减少对比、G 自制两通道设备实测均已完成。最终报告见 [docs/最终报告-提交版.pdf](docs/最终报告-提交版.pdf)（源文件 [最终报告-提交版.md](docs/最终报告-提交版.md)）。剩余：第 13 周展示材料。

## 结果一览

所有成绩都在**训练时从没见过的用户**上测得：按用户划分训练、验证、测试集，测试集只在选定方案后评估一次。

| 任务 | 数据 | 获选模型 | 测试结果 | 对照 | 报告 |
| --- | --- | --- | --- | --- | --- |
| C 手势六分类 | UCI，8 通道，7 名测试用户 | RMS/MAV/WL + 随机森林 | macro-F1 0.773，准确率 77.6% | 多数类 0.049 | [报告](results/gesture/classification/report.md) |
| D 连续指力 | putEMG-Force，24 通道，9 名测试用户 | 静息校准 + 随机森林 + 五窗平滑 | 平均 RMSE 73.2，R² 0.24 | 均值 83.5 | [报告](results/force/regression/report.md) |
| D 力度三档 | 同上 | 类别平衡随机森林 | macro-F1 0.511 | 多数类 0.230；回归后分档 0.376 | [报告](results/force/levels/report.md) |
| D 两日力量变化 | 同上，跨日复测 | 十路预测 + 岭回归 | 变化 MAE 27.8，方向判对 14/18 | 始终报零 38.0 | [报告](results/force/change/report.md) |
| E 自感疲劳三级 | Zenodo，同侧四路，13 人四折 | 平滑与个人基线特征 + 逻辑回归 + 单调约束 | macro-F1 0.496（第一版 0.388） | 仅运动时长 0.526；多数类 0.215 | [报告](results/fatigue/full_dataset/report.md) |
| G 自制两通道设备 | ESP32-S3 + ADS1292R，前臂 2 通道，1 名组员实测（按轮留一） | RMS/MAV/WL + LDA | 四类手势准确率 85.8% | UCI 同两位置换人不校准 78.4%，本人 12 s 校准 89.8%；1 实测 + 5 仿真的 6 人队列：不校准 52.3%，校准后 90.5% | [报告](results/hardware/report.md) |

- **主要发现：** 跨用户泛化主要受训练人数影响（[学习曲线](results/learning_curve/report.md)）；用记录开头的静息段做个人校准是最有效的改进。
- **疲劳任务的结论：** 肌电模型改进后仍不如只看运动时长，现有数据不足以证明肌电比运动时长更能预测新用户的主观疲劳。
- **手势“未知”拒识：** 手势模型对低置信度窗口输出“未知”，被接受窗口的准确率升到 93.6%。
- **自制设备：** 两片电极贴在掌侧屈肌和背侧伸肌，就能现场区分四类手势；换人时先录约 12 秒校准。当前瓶颈是掌侧干电极的噪声，不是模型。G 的跨人分析在 1 名实测用户之外，另用由实测信号生成、明确标为仿真的 5 名用户（SIM01–SIM05），只用于检验流程。

## 手势通道减少实验

固定六类任务、用户划分及 100 棵随机森林，在验证集上前向选择嵌套的 1/2/4/8 通道。
四通道（2,4,5,8）测试 macro-F1 为 0.713，本次八通道基准为 0.770。
这是已有测试用户上的探索性补充；完整配置、逐用户指标和限制见[实验报告](results/gesture/channel_ablation/report.md)。

```bash
python -m emginsight.gesture.channel_ablation
```

## 快速开始

| 目标 | 入口 |
| --- | --- |
| 看网页 | [GitHub Pages](https://miemiess.github.io/ML_GruopWork/)，或本地打开 `demo/web/index.html`（先按[网页说明](demo/web/README.md)导出快照）。每个实验台有观察案例、训练过程动画和开发过程三种视图。 |
| 在线 API | `pip install -e .[api]` 后运行 `uvicorn emginsight.serving.app:app`，打开 `/docs`；或 `docker build -f deploy/api/Dockerfile -t emginsight-api .` 后 `docker run -p 8000:8000 emginsight-api`。手势与疲劳接口、健康检查、监控计数，见[API 说明](deploy/api/README.md)。 |
| 用 Docker 预测自己的文件 | [部署说明](deploy/README.md)：把数据放进对应的 `input/`，对 Compose 文件执行 **Compose Up**。手势、指力、两日变化、疲劳各一个镜像。 |
| 复现实验 | `python -m emginsight.gesture.experiment` · `python -m emginsight.gesture.channel_ablation`<br>`python -m emginsight.force.regression` · `python -m emginsight.force.levels` · `python -m emginsight.force.change_experiment`<br>`python -m emginsight.fatigue.full_dataset` · `python -m emginsight.learning_curve`<br>G：`python hardware/tools/analysis/device_experiments.py`（需自采数据，见最终报告附录 A） |
| 跑测试 | `python -m pytest`；推送后 GitHub Actions 自动运行测试 → 构建 API 镜像并冒烟测试 → 部署到 Kubernetes（[工作流](.github/workflows/ci-cd.yml)） |
| 设备端（ESP32-S3 + ADS1292R 采集前臂双通道肌电） | [设备端说明](hardware/README.md)：ESP-IDF v6.1，在 `hardware/` 中执行 `idf.py build`；上位机先 `pip install -e .[hardware]`，再按[上位机说明](hardware/tools/viewer/README.md)运行。目标与步骤见[实施计划](hardware/docs/实施计划-双通道手势识别.md)，电极贴放见[贴放指引](hardware/docs/贴放指引-前臂双通道手势.md)。 |

复现前把公开数据解压到 `data/raw/` 下的对应目录，见[数据准备说明](docs/datasets.md)。模型文件较大，不上传 Git，由各实验命令生成到 `results/runs/`；只有在线 API 用的手势与疲劳模型复制在 `deploy/api/models/`。

## 代码结构

```text
src/emginsight/
  common/      公共层：按用户划分、带通滤波、模型文件校验、批量预测、作图设置
  features/    公共特征：RMS、MAV、WL
  models/      公共模型：kNN、逻辑回归、岭回归、基线与标准化
  gesture/     C 手势：读取 → 分窗 → 实验 → 模型 → 预测
  force/       D 指力：同上，另有三档分类与跨日变化
  fatigue/     E 疲劳：同上，含单路与全试验两套实验
  learning_curve.py  跨任务：训练用户数对效果的影响
  serving/     在线推理 API（FastAPI）

tests/         与 src 同构
results/       各任务报告与结果表（含 hardware/ 设备实验）；模型和缓存在 runs/（不上传）
demo/web/      网页：页面、css/、js/，export/ 导出快照并打包到 build/pages
deploy/        四个 Docker 批量推理镜像；api/ 在线推理镜像；k8s/ Kubernetes 清单
.github/       CI/CD 工作流（GitHub Actions）
docs/          最终报告（md + PDF，build_report_pdf.py 生成）、数据说明、开发日志、课程说明与提案
data/          本地原始数据（不上传）
hardware/      设备端：ESP32-S3 + ADS1292R 固件（ESP-IDF 工程）、PySide6 上位机（tools/viewer）、
               电极位置分析（tools/placement）、设备实验与仿真用户（tools/analysis）；厂商资料在 vendor/（不上传）
```

与数据集无关、多个任务共用的代码放在 `common/`、`features/`、`models/`；只属于某个数据集的读取、标签和实验流程放在对应任务包里，任务包之间不互相引用。详见[代码说明](src/emginsight/README.md)。

## 数据集

| 任务 | 数据来源 | 注意 |
| --- | --- | --- |
| 手势 | [UCI EMG Data for Gestures](https://archive.ics.uci.edu/dataset/481/emg+data)，8 通道 | 0 是未标注，1 是静息；不是每人都有第 7 类手势。 |
| 力量 | [putEMG-Force](https://biolab.put.poznan.pl/putemg-dataset/)，24 通道 | 预测实测 `FORCE_*`，不把指令轨迹 `TRAJ_*` 当真值；力量单位为设备原始刻度，不是牛顿。 |
| 疲劳 | [Zenodo 自感疲劳数据](https://zenodo.org/records/14182446)，8 块肌肉 | 肌电与评分采样率不同，按时间对齐；评分为 0/1/2。 |

## 实验原则

1. 只用 scikit-learn 等传统机器学习方法，不用深度学习；记录库版本、参数和种子。
2. **先按用户划分，再分窗。** 同一用户不跨训练、验证和测试集。
3. 标准化只在训练集拟合，调参用验证集，方案确定后才看测试结果。
4. 每个模型都与简单基线比较；效果不好也如实记录。实验记录可复制[模板](docs/experiment_template.md)。

## 环境安装

使用 Python 3.11 或更新版本：

```bash
git clone https://github.com/miemiess/ML_GruopWork.git
cd ML_GruopWork
python -m venv .venv
```

激活环境（Windows PowerShell：`.venv\Scripts\Activate.ps1`；macOS/Linux：`source .venv/bin/activate`），然后：

```bash
python -m pip install -r requirements.txt
python -m pytest
```

要运行设备上位机，再装 `python -m pip install -e ".[hardware]"`（PySide6、pyqtgraph、pyserial）。没装时，依赖 PySide6 的 1 项测试会自动跳过。

PowerShell 无法激活时，可用 `.venv\Scripts\python.exe` 代替 `python`。协作流程见[贡献指南](CONTRIBUTING.md)，开发记录见[开发日志](docs/开发日志.md)，背景见[项目提案](docs/Group_12_EMGInsight_Visual_Proposal_Revised.pdf)。
