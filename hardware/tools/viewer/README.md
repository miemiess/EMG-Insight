# 设备上位机（PySide6）

实时观察 ADS1292 两路肌电波形，并做无损录制，供双通道手势识别使用。电极贴放见[贴放指引](../../docs/贴放指引-前臂双通道手势.md)，协议见[通信协议](../../docs/通信协议.md)。

## 安装与启动

在仓库根目录：

```powershell
.\.venv\Scripts\python -m pip install -e ".[hardware]"   # PySide6、pyqtgraph、pyserial
.\.venv\Scripts\python hardware\tools\viewer\viewer.py
```

1. 开发板烧录 `hardware/` 的固件，用 Type-C 线连接标“USB”的口，Windows 上会出现“USB 串行设备 (COMx)”。
2. 选择这个端口，点“连接”。上位机会读取设备信息，并自动开始原始码流。
3. 手势采集时输入选 **电极**（2000 SPS、PGA 6），改完点“应用参数”，设备会立即重新配置。录制期间参数锁定。

## 界面

| 区域 | 内容 |
| --- | --- |
| 左侧 | CH1、CH2 波形，显示窗口 2/5/10 s；可在原始信号和“20–450 Hz 带通 + 50 Hz 陷波”之间切换（滤波器设计与 `emginsight.common.signal.bandpass` 相同，为因果滤波） |
| 右上 | 最近 1 s 的功率谱，虚线为中值频率 MDF |
| 右下 | 每秒 RMS 趋势：做动作时对应通道升高 |
| 底部 | 设备参数、导联脱落（红色为脱落）、链路质量（丢失样本、CRC 错误，以及设备端的漏读、坏帧、发送溢出），以及最近 1 s 的 RMS、MNF、MDF |

## 采集模式（录制只在这里进行）

连接设备、看到波形后点工具栏的 **采集模式**：左侧出现录制面板，波形缩到右侧一栏，频谱和趋势图暂时隐藏。

- 填被测者编号和录音名称（例如 `gesture_test`），点“开始录制”，再点一次停止。
- 录制时按 **M**（或面板上的按钮）打标记，例如每换一个手势按一次。M 键只在录制时有效，填表时不会误触。
- 同一次运行中，同一被测者的录音放在同一个 session 目录下；名称重复时会提示更换。
- 录制中途设备断开时，已录部分会保留，并在 meta.json 里标记为中止。

带自动提示和标签的“手势校准 / 实时识别”也可以在模型服务的演示页里做：启动 API 后打开 `/demo`，选手势模型的 **Live device**（代码在 `live.py`）。校准得到的模型存在 `data/processed/device/gesture_live.joblib`（不入库），下次连接时自动加载，不校准就能直接预测；摘下电极重新佩戴后应重新校准。上位机和 API 不能同时打开同一个串口。

## 数据格式

```text
data/raw/AD1292/<被测者>/session_<日期>_<n>/<录音名称>/
  emg.csv      sample_index, ch1_code, ch2_code, flags     原始 24 位码，无损
  events.csv   sample_index, t_s, event                    record_start / marker / record_stop
  meta.json    采样率、PGA、uv_per_code、输入、手臂、贴放位置、固件版本、丢失样本数等
```

- `t_s` 为从录制开始算起的秒数；`sample_index` 是设备端的绝对样本序号，有跳跃就说明那里丢了样本。
- `flags` 的 bit 0–4 依次为 IN1P、IN1N、IN2P、IN2N、RLD 脱落，bit 5 为坏帧。

在分析代码中读取：

```python
import sys; sys.path.insert(0, "hardware/tools/viewer")
from recording import load_recording
rec = load_recording("data/raw/AD1292/S01/session_20261201_1/gesture_test")
rec["uv"]        # (n, 2) µV
rec["fs"]        # 采样率
rec["events"]    # [{'sample_index', 't_s', 'event'}, ...]
```

## 文件

| 文件 | 作用 |
| --- | --- |
| `protocol.py` | 帧编解码、CRC16、设备信息与链路统计解析（纯函数） |
| `dsp.py` | 分块因果滤波、功率谱、RMS、MNF/MDF |
| `recording.py` | `Recorder` 录制，`load_recording` 读取 |
| `acquisition.py` | 采集模式的录制面板 |
| `viewer.py` | 界面与串口线程 |
| `live.py` | 模型服务的实时设备（`/device/*`）：读串口、按样本数计时的校准、LDA 训练与每 50 ms 一次预测；不依赖 Qt，见 [deploy/api/README.md](../../../deploy/api/README.md) |

单元测试在 `tests/test_hardware_viewer.py`，不需要硬件：`.\.venv\Scripts\python -m pytest tests/test_hardware_viewer.py`。
