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

## 录制

“开始录制…”会询问被测者编号、录音名称（`trial_5`、`MVC_R` 等）、手臂和负荷，然后写入：

```text
data/raw/AD1292/<被测者>/session_<日期>_<n>/<录音名称>/
  emg.csv      sample_index, ch1_code, ch2_code, flags     原始 24 位码，无损
  events.csv   sample_index, t_s, event                    record_start / marker / record_stop
  ratings.csv  sample_index, t_s, label                    疲劳等级变化（只升不降）
  meta.json    采样率、PGA、参考电压、uv_per_code、输入、固件版本、丢失样本数等
```

- 录制时按 **M** 打标记，按 **1** / **2** 记录疲劳等级升到 1 / 2。
- `t_s` 为从录制开始算起的秒数；`sample_index` 是设备端的绝对样本序号，有跳跃就说明那里丢了样本。
- `flags` 的 bit 0–4 依次为 IN1P、IN1N、IN2P、IN2N、RLD 脱落，bit 5 为坏帧。
- 同一次运行中，同一被测者的录音放在同一个 session 目录下。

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
| `recording.py` | `Recorder` 录制，`load_recording` 读取 |
| `viewer.py` | 界面与串口线程 |

单元测试在 `tests/test_hardware_viewer.py`，不需要硬件：`.\.venv\Scripts\python -m pytest tests/test_hardware_viewer.py`。
