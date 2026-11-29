# hardware：ESP32-S3 + ADS1292 肌电采集设备端

用 ESP32-S3 驱动 ADS1292 双通道生物电模块，采集表面肌电（sEMG）并上传到电脑。本目录是 [EMGInsight](../README.md) 的设备端：仓库根目录的机器学习部分目前只用公开数据集做离线实验，设备端的目标是让它能用上自己采集的数据。本目录原为独立仓库 `ML_ADS1292`，2026-11-23 并入。

> 只用于研究和教学，不用于临床诊断。

| 目录 | 内容 | 是否进 Git |
| --- | --- | --- |
| `docs/` | 实施计划、与机器学习部分的匹配分析、电极贴放示意图 | ✅ |
| `vendor/` | 厂商资料包（ADS1292 模块资料、DNESP32S3 开发板手册与例程，约 700 MB） | ❌ 只在本地；新成员需向组员拷贝，放到 `hardware/vendor/` 下 |

本文指向 `vendor/` 的链接只能在已放置资料包的本地打开。

## 当前状态

| 项目 | 状态 |
| --- | --- |
| 开发环境 | ✅ ESP-IDF **v6.1**，目标芯片 `esp32s3`，可以编译 |
| ADS1292 驱动 | 🟡 已上板（[components/ads1292/](components/ads1292/)）：2026-11-29 读到 ADS1292R（ID 0x73），寄存器回读一致，测试信号 2000 SPS、20 s 无漏读和坏帧；10 分钟长测和电极测试未做 |
| 固件 | ✅ [main/main.c](main/main.c)：采集、每秒统计（串口 + 板载屏幕）、响应上位机命令（运行时可改采样率、量程、输入） |
| 数据上传 | ✅ [components/emg_link/](components/emg_link/)：厂家帧格式 + 原始码扩展（序号、导联脱落、CRC16），默认走 USB 口，见 [通信协议](docs/通信协议.md)。2026-11-29 实测 2000 / 1000 SPS 无丢样、无 CRC 错 |
| 上位机 | ✅ [tools/viewer/](tools/viewer/)（PySide6）：实时波形、频谱、RMS/MDF 趋势、导联脱落、链路质量，无损录制 |
| 与 Zenodo 数据结合 | ⬜ 见 [实施计划](docs/实施计划-硬件与Zenodo数据结合.md) |

工程最初来自 IDF v6.1 官方示例 `spi_master/hd_eeprom`，示例的 EEPROM 驱动和入口文件已删除，只保留了组件化的结构。

**下一步：** 完成阶段 1 剩余项（10 分钟长测、输入短路噪声基线、贴电极看真实肌电），用上位机观察和录制；然后按[采集指南](docs/采集指南-肱二头肌疲劳.md)做预采集。

## 硬件

| 部件 | 说明 | 资料 |
| --- | --- | --- |
| 主控 | 正点原子 DNESP32S3 开发板（ESP32-S3） | [vendor/development board/](vendor/development%20board/) |
| 采集模块 | ADS1292 生物电采集模块 V1.1：2 路差分输入 + 右腿驱动（RLD），24 位 ADC | [vendor/ADS1292模块资料包/](vendor/ADS1292模块资料包/) |
| 电极 | **已有：** 厂家三片式镀金导联板 ×2（干电极，每块 IN-N / RLD / IN-P，导线末端为杜邦头，可直接插模块），够用，不需要另买 Ag/AgCl 凝胶电极。**建议配齐：** 酒精棉片、导电膏或生理盐水（降低接触阻抗）、弹力绷带或医用胶带（压紧导联板，减少运动伪迹）。**可选：** 1 片 Ag/AgCl 凝胶电极 + 1 根按扣导联线，贴肘部鹰嘴突作 RLD，阶段 1.6 噪声偏大时再买 | 见模块使用说明第 5 节、[肌电接线示意图](vendor/ADS1292模块资料包/肌电接线示意图.jpg)、[采集指南](docs/采集指南-肱二头肌疲劳.md) |

### 接线

ADS1292 单独使用 SPI3 总线，共 9 根杜邦线。下表是固件的默认引脚，可以在 `idf.py menuconfig` → **ADS1292 Configuration** 中修改。信号线全部在开发板 **P1 排针的 1–7 号针**上；**P1 上没有 3V3**，电源从右侧的 **VOUT1**（3.3V 输入/输出，2×3 排针）取。

| ADS1292 模块引脚 | 方向 | 作用 | ESP32-S3 GPIO（默认） | 开发板针脚 |
| --- | --- | --- | --- | --- |
| SCLK | 主→从 | SPI 时钟（模式 1，默认 2 MHz） | 4 | **P1-1** |
| DIN | 主→从 | SPI MOSI | 5 | **P1-2** |
| DOUT | 从→主 | SPI MISO | 6 | **P1-3** |
| CS | 主→从 | 片选，低有效，由驱动手动控制 | 7 | **P1-4** |
| DRDY | 从→主 | 数据就绪，下降沿表示一帧新数据，接 GPIO 中断 | 15 | **P1-5** |
| START | 主→从 | 高电平开始转换；设为 -1 时改用 `START`/`STOP` 命令 | 16 | **P1-6** |
| PWDN | 主→从 | 低电平掉电/复位，固件上电后拉高；设为 -1 表示不接 | 17 | **P1-7** |
| 3V3 | 电源 | 模块供电 | — | **VOUT1** 标 3.3V 的一列 |
| GND | 电源 | 与开发板共地 | — | **VOUT1** 标 GND 的一列（或 P1-24） |
| CLKSEL | 主→从 | 低电平用 CLK 脚的外部时钟。模块上已用 10 kΩ 下拉，并在 CLK 上接了 2.048 MHz 晶振，所以默认 -1（不接） | 不接 | — |
| CLK、GPIO1、GPIO2 | — | 外部时钟、模块通用 IO | 不接 | — |

不接 CLK、CLKSEL 与厂家的 [STM32 接线图](vendor/ADS1292模块资料包/2%20嵌入式程序/stm32f103/STM32与ADS1292接线示意图.png) 一致。

```text
P1 排针（2×12，板子正面、丝印朝上）
 上排:  IO5  IO7  IO16 IO18 IO46 IO10 IO47 IO45 IO38 IO36 IO19 GND
        [2]  [4]  [6]  [8]  ...                            [24]
        DIN  CS   START (空)
 下排:  [1]  [3]  [5]  [7]  ...                            [23]
        IO4  IO6  IO15 IO17 IO3  IO9  IO14 IO48 IO39 IO35 IO37 IO20
        SCLK DOUT DRDY PWDN

VOUT1（2×3）: 3.3V → 模块 3V3     GND → 模块 GND
```

**接线要点：**
- 不要插 RGB 屏和摄像头（它们占用 IO4–7、15–17）；1.3 寸 SPI 屏、TF 卡、按键、LED 不冲突，可以照常用。
- 杜邦线不超过 15 cm，9 根扎成一束，GND 线夹在中间；3.3V 和 GND 都从 VOUT1 取，两根线并在一起走。
- 两个 Type-C 口分工：**UART 口**（CH340）用来烧录和看日志，P4 的两个跳线帽保持出厂接法（TXD↔U0RX、RXD↔U0TX）；**USB 口**（USB SLAVE，IO19/20，Windows 上显示为“USB 串行设备”）给上位机传数据。采集时两根线都接；只有一根线时，可在 menuconfig → EMG link 把数据口改为 UART0（串口日志随之关闭，只在屏幕上显示）。
- IO18（P1-8）留空，备用作事件标记按键或同步 LED。
- 第一次上电前，用万用表确认模块 3V3 与 GND 之间没有短路；上电后按实施计划阶段 1.1 读 ID（0x53 或 0x73）确认接线。

**为什么选这些引脚：** 按 [DNESP32S3 V1.0 硬件参考手册](vendor/development%20board/DNESP32S3%20V1.0%20硬件参考手册.pdf) 表 1.2.2.1，开发板上几乎没有完全独立的 GPIO：

| GPIO | 占用 | 能否给 ADS1292 用 |
| --- | --- | --- |
| 4–7、15–18 | RGB 屏接口和摄像头接口 | ✅ 不插 RGB 屏和摄像头时可以用（**默认选这组**） |
| 11、12、13 | 板载 SPI2（SPI 屏、TF 卡） | ⚠ 可以共用总线，但会和 TF 卡抢总线 |
| 35、36、37 | 模组内部 PSRAM | ❌ 手册标注“勿用” |
| 19、20 | USB SLAVE 口 | ❌ 留给数据上传 |
| 0、2、3、45、46 | BOOT 键 / TF 卡 CS / strapping 引脚 | ❌ |
| 1、41、42、38–40 | LED、I²C、触摸 | ❌ |

P1 的针脚顺序见手册图 2.1.2.1“引出 IO 口”；上面用到的 GPIO 都已引出到 P1，接线时仍请对照板上丝印核对一遍。

### 采集注意事项（摘自厂家说明）

- **用不会休眠的充电宝供电。** 只靠电脑 USB 或手机充电器供电时，电源噪声会让波形满屏。调试串口需要连电脑时，优先考虑无线上传或隔离。
- **必须接 RLD**，不接时信号质量会严重变差。用单独的贴片电极时贴在骨骼突出处（如肘部鹰嘴突）；用厂家的三片式导联板时，RLD 是中间那片，压在肌肉上也能工作。
- 电极沿肌纤维方向贴在肌腹上，两电极间距 2–3 cm，正负极在同一块肌肉上；贴之前用酒精擦拭皮肤。
- 设备放在腿上或木桌上，远离金属桌面、充电器和变压器，以减少 50 Hz 工频干扰；固定好电极线，避免晃动。
- 厂家建议肌电采样率用 500 Hz 或 1000 Hz，量程从 ±200 mV 开始调。**做疲劳分析时采样率用 2000 SPS**：中值频率（MDF）是主要的疲劳指标，EMGInsight 按 20–450 Hz 计算。ADS1292 数字滤波器的 −3 dB 带宽约为 0.262 × 采样率（按芯片手册，请核对），1000 SPS 时只有约 262 Hz，频谱不完整，MDF 会偏低；2000 SPS 时约 524 Hz，够用。

#### 肱二头肌疲劳测试的贴放方法

适用于厂家的两块三片式导联板（每块从左到右为 IN-N、RLD、IN-P，导线为红、蓝、白）。

![肱二头肌双通道贴放与接线示意图](docs/肱二头肌双通道贴放示意图.svg)

- **位置：** 两块板的中心都放在“肩峰到肘窝连线、从肘窝往上 1/3”处（参照 SENIAM 规范）。板 1 贴长头（外侧），接 CH1；板 2 贴短头（内侧），接 CH2。避开肌腹中部的神经支配区，电极跨在那里时幅值会偏小、频谱会失真。
- **方向：** 板的长边顺着肌纤维（上下方向），IN-P 朝肩、IN-N 朝肘，两块板方向一致，这样两路信号可以直接对比。
- **接线：** 板 1 白→IN1P、红→IN1N、蓝→RLDOUT；板 2 白→IN2P、红→IN2N，蓝线默认悬空。板 2 的蓝线也可以并联到 RLDOUT 来加大参考接触面积，但没有实测过，两种接法各录一段静息、对比 50 Hz 噪声后再决定。
- **尺寸：** 两块板并排时左右至少留 1 cm 间隙。放不下时，让短头那块稍微往下（往肘窝方向）错开，不要往上挪到神经支配区。
- **测试动作：** 开头先录 10 s 静息，作为个人基线。然后按用途二选一：
  - **要和 EMGInsight 的 Zenodo 数据比较（默认）：** 站姿对握屈肘，节拍器 30 bpm（2 s 举起 + 2 s 放下），轻负荷（约 15% MVC），做到跟不上节拍为止，与数据集 trial_5 / trial_6 一致。完整步骤见 [采集指南](docs/采集指南-肱二头肌疲劳.md)。
  - **只建自己的数据集：** 用等长收缩，肘关节固定在 90°，手持 30–50% 最大力量（MVC）的重物保持到力竭。肌肉不会在电极下滑动，频谱变化更能反映疲劳，但和 Zenodo 数据不可直接比较。
- **跨天重复测试**时，用记号笔标出导联板的位置，否则位置偏差会改变 MDF 的基线。

## 开发环境

电脑上通过 EIM 安装了两个 ESP-IDF 版本，**本项目使用 v6.1**，与 VS Code ESP-IDF 插件的选择一致（[.vscode/settings.json](.vscode/settings.json)）。

| 项目 | 路径 |
| --- | --- |
| ESP-IDF v6.1 | `E:\Espressif\.espressif\v6.1\esp-idf` |
| 工具链 | `C:\Espressif\tools`（xtensa-esp-elf GCC 15.2） |
| 终端激活脚本 | `C:\Espressif\tools\Microsoft.v6.1.PowerShell_profile.ps1` |

在 PowerShell 中进入 `hardware/` 目录再编译、烧录：

```powershell
. C:\Espressif\tools\Microsoft.v6.1.PowerShell_profile.ps1
cd hardware
idf.py build                   # sdkconfig 已进 Git，目标芯片为 esp32s3
idf.py -p COMx flash monitor   # COMx 换成开发板的串口号
```

- 不要在同一个 `build/` 里混用 v5.5.6 和 v6.1；切换版本时删掉 `hardware/build/` 再编译。
- `sdkconfig` 已设为 16 MB Flash（开发板实际容量），修改配置后连同 `sdkconfig` 一起提交。
- **VS Code：** 做固件开发时，用 **文件 → 将文件夹添加到工作区** 把 `hardware/` 加进来（或单独打开 `hardware/`），ESP-IDF 插件需要以 `hardware/` 作为工程目录。仓库忽略所有 `.vscode/`，所以 `hardware/.vscode/`（ESP-IDF 版本选择、IntelliSense 配置）只在本地。新环境中编辑器提示“无法打开源文件”时，在 `hardware/.vscode/c_cpp_properties.json` 中把 `compileCommands` 指向 `${workspaceFolder}/build/compile_commands.json`，先编译一次，再执行 **C/C++: Reset IntelliSense Database**。

## 目录结构

```text
hardware/
  CMakeLists.txt        ESP-IDF 工程入口，项目名 emginsight_hardware
  sdkconfig             工程配置（esp32s3、16 MB Flash、ADS1292 选项）
  main/
    main.c              采集任务、上位机命令处理、数据帧打包、每秒统计（串口 + 屏幕）
    status_display.c/h  板载屏幕调试界面：上半屏为状态仪表盘，下半屏滚动显示 ESP_LOG 日志
    Kconfig.projbuild   menuconfig 中的 “ADS1292 Configuration”（引脚、采样率、增益、输入、导联检测）
  components/ads1292/   ADS1292 驱动：寄存器读写与回读校验、启动/停止、DRDY 中断、导联脱落、原始码转 µV
  components/emg_link/  上位机链路：帧收发、命令解析、CRC16；USB Serial/JTAG 或 UART0（menuconfig → EMG link）
  components/dnesp32s3_lcd/  板载 ST7789 屏（SPI2 + XL9555 背光/复位）驱动、文字绘制、屏幕日志
  tools/viewer/         PySide6 上位机：波形、频谱、趋势、录制（见其 README）
  docs/
    实施计划-硬件与Zenodo数据结合.md
    采集指南-肱二头肌疲劳.md
    通信协议.md
    zenodo_protocol/          Zenodo protocol.xlsx 中的动作示意图（CC BY 4.0）
    EMGInsight项目概览与硬件匹配.md
    肱二头肌双通道贴放示意图.svg
  vendor/               （本地，不进 Git）
    ADS1292模块资料包/    芯片手册、模块原理图、通信协议、STM32/Arduino 参考程序、上位机与 APP
    development board/   DNESP32S3 硬件手册、使用指南、厂家 IDF 例程
  .vscode/              （本地，不进 Git）ESP-IDF 插件与 IntelliSense 配置
```

## 固件开发指南

### 1. ADS1292 驱动要点

驱动在 [components/ads1292/](components/ads1292/)，接口见 [ads1292.h](components/ads1292/include/ads1292.h)。以芯片手册为准（[ads1292 芯片手册.pdf](vendor/ADS1292模块资料包/5%20电子硬件/ads1292%20芯片手册.pdf)），以下是驱动里处理过的要点，改代码时注意不要破坏：

- **SPI 模式 1**（CPOL=0，CPHA=1）。和厂家代码一样分两档速度：命令和寄存器用 2 MHz（`ADS1292_SPI_CLOCK_KHZ`），每次 DRDY 后读 9 字节数据用 8 MHz（`ADS1292_SPI_DATA_CLOCK_KHZ`，芯片上限 20 MHz）；出现坏帧时先降低数据时钟。
- **硬件复位：** 初始化时先把 PWDN 拉低 50 ms 再拉高，等 150 ms 后发 `RESET`、`SDATAC`、`STOP`（参照厂家代码）。芯片停在上一次运行的连续采集状态时，也能可靠地重新初始化。
- **导联脱落检测：** 输入选“Electrodes”时默认开启（`ADS1292_LEAD_OFF`），寄存器取厂家的值（CONFIG2 0xE0、LOFF 0xF0、LOFF_SENS 0x0F、RLD_SENS 0x3F）。每个样本状态字的 bit 19–15 是 RLD、IN2N、IN2P、IN1N、IN1P 的脱落标志；串口每秒输出 `loff 0x..`，屏幕显示 `LEAD OFF 1P 1N ...`。不贴电极时为 `0x1F`，CH1 顶到满量程。
- **采集任务里不打印、不画屏：** 每秒一行约 150 字符，在 115200 波特率下会超出 UART 的 128 字节硬件缓冲，`printf` 会阻塞几毫秒，在 2000 SPS 下丢样本（实测每秒丢 3 个）。采集任务只把统计快照放进队列，由低优先级的 `report` 任务打印和刷屏。
- **多字节命令的每个字节之间要间隔 4 tCLK**（内部 512 kHz 时钟下约 7.8 µs），所以 CS 由驱动手动控制，逐字节发送并延时 8 µs。
- **上电默认是连续读数（RDATAC）模式，读写寄存器前必须先发 `SDATAC`（0x11）。**
- **时钟：** 模块 V1.1 的 CLKSEL 由 10 kΩ 下拉，CLK 上接了 2.048 MHz 有源晶振（SiT8008，见模块原理图）。这时必须把 `LOFF_STAT`（0x08）的 CLK_DIV 位置 1（写 0x40，与厂家代码一致），否则所有采样率都会变成设定值的 4 倍：设 2000 SPS 实际是 8000 SPS，表现为漏读和坏帧不断增加。驱动按 CLKSEL 是否由 GPIO 控制自动选择 CLK_DIV，并在配置后回读校验。
- 常用命令：`RESET` 0x06、`START` 0x08、`STOP` 0x0A、`RDATAC` 0x10、`SDATAC` 0x11、`RREG` 0x20|addr、`WREG` 0x40|addr。
- 关键寄存器：`ID` 0x00（先读它验证接线）、`CONFIG1` 0x01（采样率）、`CONFIG2` 0x02（参考电压、测试信号）、`CH1SET`/`CH2SET` 0x04/0x05（PGA 增益、输入选择）、`RLD_SENS` 0x06（右腿驱动）。
- 每次 `DRDY` 下降沿读 9 字节：3 字节状态 + CH1 24 位 + CH2 24 位，都是有符号补码，高字节在前。
- 换算成微伏：`µV = code × VREF / (PGA × (2^23 − 1)) × 1e6`，VREF 默认 2.42 V。
- 调通顺序参考厂家说明：先读出寄存器值、确认和配置一致，再用内部短路或测试信号输入（`CHnSET` 输入选择）检查数据通路，最后接电极。

厂家 STM32 参考程序在 `vendor/ADS1292模块资料包/2 嵌入式程序/stm32f103/`（rar 压缩包），寄存器初始化顺序可以照着移植。

### 屏幕调试界面

板载 1.3 寸 ST7789 屏（SPI2：IO11/12/13，CS 21，DC 40；背光和复位走 I²C 扩展芯片 XL9555），与 ADS1292 的 SPI3 不冲突。不接电脑也能看采集状态：

| 区域 | 内容 |
| --- | --- |
| 标题栏 | 芯片型号和 ID（如 `ADS1292R 0x73`） |
| 配置行 | 采样率、PGA、输入模式（TEST / SHORT / ELEC）、RLD 开关 |
| 状态行 | 绿色 `OK`；黄色 `DROP / BAD FRAME`（这一秒有漏读或坏帧）；橙色 `SATURATED`（接近满量程，常见于电极脱落）；红色 `NO DRDY`（没有数据就绪信号）或 `ADS1292 not found`（接线问题，每 2 s 自动重试）；右侧为运行秒数 |
| 计数行 | 每秒样本数、累计漏读、坏帧、DRDY 超时次数 |
| CH1 / CH2 | 最近 1 秒的最小值、最大值、均值、峰峰值（µV） |
| 下半屏 | 最近 8 条 ESP_LOG 日志，警告为黄色、错误为红色 |

每秒的统计行用 `printf` 只输出到串口，不进屏幕日志区，以免把警告刷掉。刷屏任务在核 0 上以低优先级运行，采集任务只交给它一份数据快照，屏幕刷新不会影响采样。屏幕初始化失败时固件照常运行，只输出串口日志。

### 2. 采集与上传

- `DRDY` 中断只计数并释放信号量，由采集任务（核 1，高优先级）读 SPI。采集任务在样本之间处理上位机命令，并把样本打包成帧放进发送环形缓冲（不等待），由 `link_tx` 任务（核 0）发出。缓冲满时丢弃整帧并计数，采集本身不受影响。
- 数据量：2000 SPS 原始码流约 14 KB/s，USB 口和 921600 波特率的 UART0 都足够。
- **协议**沿用厂家的帧格式和地址（0x01、0x02、0x11、0x12），所以厂家的 float 数据流（`0x11=01`）仍然可用。另外扩展了原始码流（`0x11=02`，地址 0x13）：带样本序号、导联脱落标志和 CRC16，上位机能发现丢失样本，录下的数据是无损的。完整说明见 [docs/通信协议.md](docs/通信协议.md)。
- 厂家协议文档与 STM32 实现不一致的地方，以实现为准：采样参数的地址是 0x12（文档正文写 0x10）；float 数据逐样本交错（CH1、CH2）、小端；STM32 不校验指令帧的异或值（我们的固件校验）。

## 与 EMGInsight 对接

> 详细分析见 [docs/EMGInsight项目概览与硬件匹配.md](docs/EMGInsight项目概览与硬件匹配.md)：EMGInsight 各任务能否用本硬件的数据、Zenodo 疲劳数据集逐项对比、推荐的采集协议和保存格式。**简短结论：现有模型中只有 E 任务的单路肱二头肌模型能对接，而且需要把 2000 SPS 数据重采样到 1259.26 Hz。** 目前的方案是不沿用现有模型、重新建立流程（按秒和 Hz 定义处理参数，不重采样），见 [实施计划](docs/实施计划-硬件与Zenodo数据结合.md)。

EMGInsight 的流程是：读取 → 按用户划分 → 分窗 → 提取特征（RMS/MAV/WL）→ scikit-learn 模型。接自采数据前，需要先解决以下差异：

| 问题 | 说明 | 建议 |
| --- | --- | --- |
| 通道数不同 | ADS1292 只有 2 路，现有模型分别用 8 路（手势）、24 路（指力）、4 路（疲劳）训练 | 现有模型**不能直接用**。可以用自采的 2 路数据重新训练，或参考 EMGInsight 计划中的“通道减少对比”，先在公开数据上评估只用 2 路时效果会下降多少 |
| 采样率 | 各公开数据集的采样率不同（例如 Zenodo 疲劳数据为 1259 Hz），分窗长度按采样点数计算 | 在元数据中记录实际采样率；按时间长度（毫秒）而不是点数设置窗口，或者重采样到目标数据集的采样率 |
| 单位与前端滤波 | 厂家协议输出的是 µV，公开数据集的单位和硬件滤波各不相同 | 统一在电脑端用 EMGInsight 的 `common.signal.bandpass` 滤波；保存原始值，不在固件里做不可逆的处理 |
| 用户划分 | EMGInsight 要求先按用户划分再分窗，同一用户不能同时出现在训练集和测试集 | 每次采集都必须记录 `subject_id` |
| 个人校准 | EMGInsight 发现用记录开头的静息段做个人校准是最有效的改进 | 每次采集开头先录 5–10 s 静息 |

上位机把每段录音保存到 `data/raw/AD1292/<被测者>/session_<日期>_<n>/<录音名称>/`（`emg.csv` 原始码、`events.csv`、`ratings.csv`、`meta.json`），分析代码用 `tools/viewer/recording.py` 的 `load_recording()` 读取，得到 µV、采样率、评分和事件，格式见 [上位机 README](tools/viewer/README.md)。新任务包（暂定 `emginsight.biceps_fatigue`）的读取层可以直接包装这个函数；目录名和标签含义请和 EMGInsight 组员确认。

## 待办

完整计划见 [实施计划](docs/实施计划-硬件与Zenodo数据结合.md)，这里只列近期事项。

- [x] 编写 `components/ads1292` 和上电自检固件
- [x] 删除示例的 EEPROM 驱动和入口文件
- [x] 对照开发板手册确认默认引脚已引出到 P1 的 1–7 号针（3V3 从 VOUT1 取）
- [x] 按接线表接线
- [x] 阶段 1.1 读 ID、寄存器回读；修正 CLK_DIV（外部 2.048 MHz 时钟）
- [x] Flash 大小改为 16 MB
- [x] 并入 EMGInsight 仓库的 `hardware/`
- [ ] 阶段 1 硬件验证：ID → 测试信号 → 输入短路 → 电极
- [x] 阶段 2 上传链路 `components/emg_link`（USB 口，厂家帧格式 + 原始码扩展）
- [x] 阶段 3 上位机 `tools/viewer/`：波形、频谱、趋势、录制（评分按键 1/2、标记 M）
- [ ] 上位机补充：节拍器、MVC 口令、采集后合格检查（采集指南第 4–5 节）
- [ ] 和组员确认新任务包的名称和 Zenodo 读取代码是否移到 `common/`
