# 设备上位机（PySide6）

实时观察 ADS1292 两路肌电波形，并按[采集指南](../../docs/采集指南-肱二头肌疲劳.md)的目录格式做无损录制，供后续机器学习使用。协议见[通信协议](../../docs/通信协议.md)。

## 安装与启动

在仓库根目录：

```powershell
.\.venv\Scripts\python -m pip install -e ".[hardware]"   # PySide6、pyqtgraph、pyserial
.\.venv\Scripts\python hardware\tools\viewer\viewer.py
```

1. 开发板烧录 `hardware/` 的固件，用 Type-C 线连接标“USB”的口，Windows 上会出现“USB 串行设备 (COMx)”。
2. 选择这个端口，点“连接”。上位机会读取设备信息，并自动开始原始码流。
3. 改采样率、量程、输入后点“应用参数”，设备会立即重新配置（录制期间锁定）。

## 界面

| 区域 | 内容 |
| --- | --- |
| 左侧 | CH1、CH2 波形，显示窗口 2/5/10 s；可在原始信号和“20–450 Hz 带通 + 50 Hz 陷波”之间切换（滤波器设计与 `emginsight.common.signal.bandpass` 相同，为因果滤波） |
| 右上 | 最近 1 s 的功率谱，虚线为中值频率 MDF |
| 右中 / 右下 | 每秒的 RMS 和 MDF 趋势，用来观察疲劳时 MDF 下降 |
| 底部 | 设备参数、导联脱落（红色为脱落）、链路质量（丢失样本、CRC 错误，以及设备端的漏读、坏帧、发送溢出），以及最近 1 s 的 RMS、MNF、MDF |

## 采集模式（录制只在这里进行）

连接设备、看到波形后，先在工具栏的下拉框里选模式，再点 **采集模式**。左侧出现对应面板，波形缩到右侧一栏，频谱和趋势图隐藏。进入后模式不能切换，退出后可以换。

| 模式 | 用途 | 参数 |
| --- | --- | --- |
| **普通录制** | 和以前一样：填编号和录音名，手动开始、停止；录制时 M 打标记，1 / 2 记录疲劳等级，Backspace 撤销 | 用设备当前设置，不自动修改 |
| **Zenodo 采集** | 与 Zenodo trial_5 / trial_6 对齐的固定协议（下表），质量检查按 Zenodo 实测范围判定 | 自动设为 2000 SPS、PGA 6、电极输入 |
| **MY 采集** | 自己的弯举方案：第一步“方案设置”可改参数，点“下一步”后保存，下次沿用；“恢复默认方案”一键还原。质量检查只报告与 Zenodo 的比较，不据此判定 | 同上 |

**MY 采集默认方案**（右臂一轮约 8–10 分钟，Zenodo 协议约 15–20 分钟）：

| 参数 | 默认 | 理由 |
| --- | --- | --- |
| 节拍 | 30 bpm（2 s 举起 + 2 s 放下） | 与 Zenodo 相同，4 s 分析窗口正好是一次重复，数据仍可与 Zenodo 比较 |
| 握法 | 反握（掌心朝上） | 标准肱二头肌弯举，激活比对握强，信号大、疲劳变化明显 |
| 负荷 | 3 kg 起 | 约 20–30 % MVC（Zenodo 约 15 %），2–4 分钟内疲劳；按质量检查里的 %MVC 调整 |
| 静息检查、MVC | 都做 | 静息检查只需 20 s，能拦住接触不良；MVC 用于 %MVC 归一化 |
| MVC 后休息 | 2 分钟 | MVC 只是 3 次 4 s 用力，2 分钟足够恢复 |
| 动作前静息 / 上限 | 10 s / 5 分钟 | 噪声基线；5 分钟是安全上限 |
| 疲劳评分 | 记录 | 0/1/2 标签是模型的学习目标 |
| 录音名 | `curl_R` / `curl_L` | — |

下面是 Zenodo 采集的步骤。MY 采集多一个第 0 步“方案设置”，并且会按方案省略关闭的步骤（例如关掉 MVC 后就没有 MVC 和休息两步）。

| 步骤 | 操作员做什么 | 程序做什么 | 什么时候能点“下一步” |
| --- | --- | --- | --- |
| 1 被测者信息 | 填表：编号、性别、年龄、体重、身高、惯用手、运动习惯、咖啡、上臂围、负荷、导电介质、RLD 接法 | 新建 `session_<日期>_<n>/`，写 `session.json`；48 h 内做过上肢训练时提醒改天 | 编号合法 |
| 2 贴电极 | 按清单逐项操作并勾选 | — | 6 项全部勾选 |
| 3 设备与信号检查 | 让被测者放松静置 1–2 分钟；三项变 ✅ 后点“开始 20 s 静息录制”；录完让被测者握拳、屈肘几次并勾选确认 | 自动设参数；实时检查连接、参数、最近 3 s 无导联脱落；录 `rest_R`，算静息噪声和工频占比 | 静息不是“不通过”，且已勾选握拳确认 |
| 4 MVC | 摆好姿势，点“开始 MVC”；看到红色“用力！”时大声喊口令 | 40 s 自动计时：第 5、19、33 s 响提示音，各用力 4 s；自动打 `mvc_go_k` / `mvc_relax_k` 事件；录 `MVC_R` 并算 MVC 参考值 | MVC 不是“不通过”（三次差别大会提示重做） |
| 5 休息 5 分钟 | 确认负荷；“试听节拍”让被测者空手跟做 3 次；**原文**朗读指导语 | 倒计时 | 倒计时结束（可确认后跳过） |
| 6 疲劳试验 | 点“开始试验”；被测者说“1”“2”时按大按钮或键盘 1 / 2，按错按“撤销”（Backspace）；出现终止条件时点“结束动作”并选原因 | 10 s 静息 → 提示音 → 节拍器 30 bpm（“举起 ↑ / 放下 ↓”交替）；自动打 `rest_start`、`exercise_start`、`exercise_end` 事件；10 分钟自动结束；结束后再录 5 s | 录完自动进入第 7 步 |
| 7 质量检查 | 看结果表，填备注；可选“继续做左臂” | 按采集指南第 5 节逐项判定（节奏、%MVC、时长、评分、MDF、导联、丢样），写入 `meta.json` 的 `quality` 和 `session.json` | — |

“继续做左臂”从第 2 步开始重复，录音名为 `rest_L`、`MVC_L`、`trial_6`。距右臂试验结束不足 5 分钟时，MVC 前会提醒。重做的录音不会覆盖原来的，而是命名为 `MVC_R_2` 这样的新目录；`session.json` 的 `mvc_used` 记录试验用的是哪一次 MVC。

评分键 1 / 2 / Backspace 只在试验的动作阶段有效，填表时不会误触。录制中途断开设备时，已录部分会保留并标记为中止。

## 数据格式

```text
data/raw/AD1292/<被测者>/session_<日期>_<n>/
  session.json   被测者信息、每段录音的名称和质量结论、mvc_used、备注
  rest_R/ MVC_R/ trial_5/ （rest_L/ MVC_L/ trial_6/）
    emg.csv      sample_index, ch1_code, ch2_code, flags     原始 24 位码，无损
    events.csv   sample_index, t_s, event                    见上表
    ratings.csv  sample_index, t_s, label                    疲劳等级变化（只升不降，撤销的不写入）
    meta.json    采样率、PGA、uv_per_code、负荷、导电介质、终止原因、quality、quality_checks 等
```

- `t_s` 为从录制开始算起的秒数；`sample_index` 是设备端的绝对样本序号，有跳跃就说明那里丢了样本。
- `flags` 的 bit 0–4 依次为 IN1P、IN1N、IN2P、IN2N、RLD 脱落，bit 5 为坏帧。

在分析代码中读取：

```python
import sys; sys.path.insert(0, "hardware/tools/viewer")
from recording import load_recording
rec = load_recording("data/raw/AD1292/S01/session_20261201_1/trial_5")
rec["uv"]        # (n, 2) µV
rec["fs"]        # 采样率
rec["ratings"]   # [{'sample_index', 't_s', 'label'}, ...]
```

## 文件

| 文件 | 作用 |
| --- | --- |
| `protocol.py` | 帧编解码、CRC16、设备信息与链路统计解析（纯函数） |
| `dsp.py` | 分块因果滤波、功率谱、RMS、MNF/MDF |
| `recording.py` | `Recorder` 录制（评分可撤销），`load_recording` 读取 |
| `quality.py` | 采集后质量检查：静息、MVC 参考值、疲劳试验（阈值取自采集指南第 5 节和 Zenodo 实测范围） |
| `wizard.py` | 采集模式的分步向导、节拍器和提示音 |
| `viewer.py` | 界面与串口线程 |

单元测试在 `tests/test_hardware_viewer.py`，不需要硬件：`.\.venv\Scripts\python -m pytest tests/test_hardware_viewer.py`。
