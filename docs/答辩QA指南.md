# EMGInsight｜项目答辩指南

第 12 组 · Production Ready ML · 2026 年 12 月 6 日核对版

**准备方法**　先读第一部分，做到能从一段原始肌电讲到一项可检验的结论。第二部分是 2 分钟问答用的题库，每题附可直接说的英文。最后一部分把问题对应到网页的 26 个演示页面；右下角的动画步数不参与页码计算。

## 第一部分　从原始信号到可交互的模型

### 1　项目究竟要回答什么

想象一个人回家后练习握杯。同样是握住杯子，治疗师可能想知道三个不同的问题：手做了什么动作？用了多大力？练了一会儿，本人觉得有多累？皮肤上的电极能记录附近许多肌纤维活动叠加而成的电压，即表面肌电（sEMG）。它提供了一种无需让手一直握着测力装置的观察方式。难点是两个人做相同动作，电压也会因贴片位置、接触、皮下组织和用力习惯而不同。因此本组把“换一个人还能不能用”放在模型评估的中心。

我们用三套带有不同真值的公开数据分别训练模型。UCI 用动作类别监督手势分类；putEMG-Force 用同步实测力监督十输出回归；Zenodo 用参与者自己上报的等级监督疲劳分类。另做了一台双通道采集器，检验缩减电极后、给同一使用者做少量校准的可行性。三项任务共用分窗、特征、基线、按人评估和结果交付的思路。三组人的记录并不配对，因此不能说一次戴上设备就已经同时验证了动作、力和疲劳。

**可以带走的结论**　手势在 7 名留出者上的六类 macro-F1 为 0.773；指力在全部 9 名留出者上的 RMSE 都低于训练均值基线；疲劳虽能超过多数类，却没有超过只看运动时长的模型。自制设备另有 1 名真人的同人跨轮结果。前两项支持继续研究低成本辅助控制或训练反馈，后三个限定词“自评”“同人”“跨轮”决定了我们能把这些数字用到哪里。项目没有患者结局、康复疗效或临床安全性的验证。

资料：[项目报告与分工](最终报告-提交版.md) · [数据来源和获取方式](datasets.md) · [工程入口](../README.md)。

### 2　开发怎样推进，以及为什么改变方案

**先审数据，再训练。** 十一月中旬先盘点记录单位、通道、采样率、人员、日期、动作或评分的时间戳。手势要分清未标注与静息，指力要分清机器发出的动作指令和传感器测到的力，疲劳要把低频评分与高频肌电对齐。三处若弄错，模型依然可能给出漂亮分数，却回答了另一个问题。团队把读取、修复或剔除的理由、分窗和按人划分写进程序，让后续模型用同一批可追溯样本。

**用小实验验证流程。** 团队先实现标准化、均值与多数类基线、岭回归、逻辑回归和 kNN 等公共模块。指力先做 3 人探索，测试 R² 约 −0.50，未显示优于基线；疲劳先选单个试验与主动力肌，macro-F1 约 0.391，时间基线约 0.416。这两次结果推动了方向调整：指力扩大到 44 人并处理个人静息差异；疲劳扩展到全部试验、增加同侧肌肉和时间特征，并始终保留时间基线。

**扩大样本，再问提升来自哪里。** 手势加入随机森林并在相同划分下比较十二个候选，然后研究拒识和删减通道；指力比较尺度、特征、模型与平滑，再分别研究粗粒度力量和两日变化；疲劳比较单肌、四肌、四肌加时长，并补做按人的外层验证。学习曲线固定模型，仅改变训练人数。这样每张图都回答一个不同问题：换算法有多少收益？少贴几个电极会损失多少？多收几个人是否值得？

**把实验变成可检查的交付。** 团队保存逐窗预测、逐人表、混淆矩阵、候选验证分数、模型卡和训练产物，做出交互网页与批处理镜像。十二月又把自制硬件的带标签实测放进同一研究问题中。当前仓库还提供 FastAPI、Docker、GitHub Actions 和 Kubernetes 清单，第三方可发一份文件并获得新的推理响应。这个顺序解释了为什么报告中有多版实验，也解释了某些测试用户已在早期探索中出现过。

资料：[开发日志](开发日志.md) · [共用模型](../src/emginsight/models/) · [学习曲线和抽样结果](../results/learning_curve/report.md)。

### 3　机器学习的共同语言：输入、标签、窗口与泄漏

**一行训练数据是什么？** 以手势为例，在一个时间段内从 8 路电极各取 200 个样点。对于每路，RMS 是平方后取均值再开方，突出大幅脉冲；MAV 是绝对值均值，描述典型幅度；WL 把相邻样点变化的绝对值累加，反映波形起伏。也就是说，8 × 200 个电压读数变成 8 × 3 个特征，再配上这一窗里一致的动作标签。疲劳代码用相邻差绝对值的**均值**，是平均波形长度；不同任务复现时要用各自实现。

**为什么要分窗与滤波？** 单个瞬时电压受噪声影响大，动作信息分布在一小段时间和多路肌肉上。短窗响应快，长窗能更稳定地估计频谱，却会模糊转换时刻。手势和指力用约 200 ms，疲劳用 4 s，因为主观状态变化慢于手势。带通滤波用于抑制低频漂移和高频噪声，陷波针对电源干扰。采样率决定了能观察的最高频率，各数据源的滤波和步长必须匹配。200 ms 是收齐一窗的时间；每窗计算耗时、网络往返和用户感知延迟是不同量。

**为什么先按人划分？** 若一窗第 1–200 点分到训练，第 101–300 点分到测试，两窗共享一半原始信号；即使窗口不重叠，模型也可能利用同一人的稳定电极特征。项目让同一人及其不同日期留在同组，再在组内处理记录。训练集拟合参数和标准化均值、方差，验证集选配置，测试集估计换人的表现。标准化把各特征转为相近尺度，对按距离找邻居、带正则项的模型尤其重要。允许新记录开头做静息校准属于明确的使用条件，与拿测试答案调模型是两件事。

**什么算一个公平对照？** 分类先跟训练多数类比；连续力跟训练目标均值比；两日变化跟始终报零比；疲劳还要跟只看时长比。准确率按正确窗口的比例计，容易被大类主导。精确率问“报成此类时有多少是真的”，召回率问“真实此类中找到了多少”。F1 是两者调和平均，macro-F1 给每类同样权重。先合并所有窗口计算与先逐人计算再平均，回答的是“总体窗口如何”和“典型使用者如何”两个问题。高度重叠的数万窗不能当作数万名独立用户。

资料：[公共划分与信号代码](../src/emginsight/common/) · [时域特征](../src/emginsight/features/time_domain.py) · [手势分窗审计](../results/gesture/windowing_check.json)。

### 4　手势：从 24 个特征到一个会拒答的分类器

UCI 有 36 人、8 通道。按种子 42 分为 22 人训练、7 人验证、7 人测试，有效窗口为 7,769、2,860、2,457。每条记录独立切 200 点窗、移 100 点，遇超过 20 ms 的断点不跨过；只保留完整且标签一致的窗。类别 1–6 是静息、握拳、屈腕、伸腕、桡偏、尺偏。0 表示未标注；标签 7 在这次划分中只有训练组有合格窗口，主实验限定六类。用户 34 有一个文件末行缺列，剔除该文件，保留其另一份合格记录。

候选设计是两种特征集（16 或 24 维）乘三种分类器，每种两套超参数。多类逻辑回归给每一类算线性分数，经 softmax 得到分布，用交叉熵和 L2 惩罚拟合权重；本项目实现用 L-BFGS 迭代优化。kNN 看标准化特征空间里最近的 5 或 15 个训练窗，能表示弯曲边界但对尺度与局部样本密度敏感。随机森林汇总多棵树的类别概率，可表达不同电极之间的非线性组合。树数 20/100、邻居数和正则强度都是验证集选的超参数。最终 24 维、100 棵树在验证集 macro-F1 为 0.8219，留出测试为 0.7728，准确率 77.61%；多数类分别为 0.0487 和 17.09%。

错误也说明了模型读到了什么。420 个静息窗全部识别，但 415 个桡偏窗中有 89 个被判为伸腕。静息和运动的总幅度差通常清楚；不同前臂动作可能激活相邻肌群。后一条是合理解释，混淆矩阵本身只证明了错向。把最高类别分数低于 0.75 的窗标成 unknown 后，已知窗覆盖率约 59%，获接受部分的准确率为 93.59%；未知代理窗（未标注、混合标签或类 7）只有约 33.8% 被拒。覆盖率是便利性代价，这组代理样本也不能代表所有新动作。森林分数尚无概率校准验证。

在验证组逐步加入最有帮助的电极，随后用固定配置看测试结果：1、2、4、8 路的 macro-F1 约为 0.446、0.547、0.713、0.770。它提示四路保留多数辨别信息，不能保证任意四个位置都一样。固定森林改变训练人数，验证 macro-F1 中位数从 1 人的 0.563 到 4 人的 0.793，22 人时为 0.822。少人数时抽到谁影响很大；这些是几组抽样的范围，没有给出人群置信区间。消融与早先模型共享测试人，宜称探索性比较。

资料：[六类实验与拒识](../results/gesture/classification/report.md) · [通道消融](../results/gesture/channel_ablation/report.md) · [逻辑回归实现](../src/emginsight/models/logistic.py)。

### 5　指力：连续值、粗等级与跨日变化是三个问题

**先定义“力”。** putEMG-Force 的 44 人有 85 份可用的 repeats_long 记录，训练、验证、测试分别为 26、9、9 人。每条记录的 24 路肌电是输入，10 列 FORCE 传感器读数是目标，TRAJ 是指令。十路传感器不等于十根手指。模型拟合的是数据集原始刻度中的相对静息力，数据没有给出可直接使用的牛顿换算。部署给新记录时，前 4 s 先静息，以肌电建立个人幅值参考；训练和评估的参考力也用同段的实测力中位数调零。校准窗不计分，预测特征不含测力值。

**连续力如何预测？** 对每条 5,120 Hz 记录做因果 20–500 Hz 带通，以 1,024 点为窗、512 点为步。比较原特征、取对数、取对数再减本次静息的对数参考。最后一种变换可理解为看“比本人静息大了多少倍”，电极增益带来的成比例差异因此能部分抵消。24 路各取 RMS、MAV、WL 共 72 个输入。岭回归以平方误差加 L2 惩罚拟合线性关系；随机森林回归用多个叶节点的训练目标平均值合成非线性预测。再在同一条记录里平均最近 1、3 或 5 窗，平滑依赖过去，会使尖峰变矮或响应变慢。

三种尺度 × 两种特征组合 × 四种模型配置 × 三种平滑宽度，共 72 个候选；这个 72 与输入维数恰好相同。按验证集平均 RMSE 选型，森林从原尺度约 79.37，经静息归一化到 73.86，加五窗平滑到 71.73。测试 9 人共 63,215 窗，十目标平均 RMSE 为 73.21，对照 83.46；平均 MAE 为 53.42，对照 62.37；平均 R² 为 0.238，对照 −0.006。MAE 是典型绝对偏差，RMSE 给大错更高权重。R² 衡量相对于用评估样本自身均值的解释程度，可为负。9 人 RMSE 都改善仍有 2 人 R² 为负，因为两种比较的参照不同。传感器 7–10 的 R² 约 0.36–0.47，峰值和较弱通道是瓶颈。

**粗分档是否容易些？** 以个人最大随意收缩参考值 MVC 归一化，按 12.5% 和 37.5% 分为静息、轻、重。构造参考标签时用传感器滚动基线抑制漂移，用校正后的第二强读数降低单个失常传感器的影响。用于造标签的居中窗口可以看到未来；推理特征只读肌电。直接训练类别平衡森林的 macro-F1 为 0.511，回归后过阈值为 0.376，多数类为 0.230。直接分类对分档边界更有利，但轻档召回仅 0.202，不能说三档都可靠。

**能否追踪同一人的两天？** 先冻结十输出模型，选相同第四指令组、20% 或 40% 当日 MVC 的稳定动作，为每次动作汇总十个预测，再用岭回归拟合参考力。用原验证组的 6 人拟合、3 人选型；在 9 名测试者的 18 个“人 × 强度”配对上比较复测日减基线日。变化 MAE 为 27.76，始终报零为 38.02，18 对中 14 对方向正确。单传感器对照 MAE 为 27.05，略优于融合方案；18 对只有 9 个人。这支持继续探索同任务相对变化，不能推断患者恢复或绝对握力。

资料：[连续指力](../results/force/regression/report.md) · [三档标签与错误](../results/force/levels/report.md) · [两日变化](../results/force/change/report.md)。

### 6　疲劳：为什么强基线改变了结论

13 名参与者每人做 12 场试验，共 156 场。每场记录同侧肱二头肌及三角肌前、中、后三束，肌电约 1,259 Hz，自评约 50 Hz。按人、场次、时间戳配对后，每 4 s 取一窗，每 2 s 移动，只给评分全窗一致的样本赋标签，得到 23,010 窗。预测目标是未累、过渡、已累的**主观报告**。同样幅度的肌电可能来自负荷增大、肌肉募集变化或电极接触改变，单靠幅度很难区分这些解释。

每路信号取得三个时域量的对数，再加两个频域量。实现将去均值信号乘 Hann 窗、做实数 FFT，在 20–450 Hz 频带内按功率求平均频率 MNF，并寻找将累计功率分成两半的中位频率 MDF。某些持续运动中疲劳伴随频谱下移，因此这两个量提供幅值以外的信息；观察到频率变化仍需与自评核对。第二版对五个量各取近 15 窗平滑值、相对于起始 5 窗基线的变化、相距 15 窗的趋势，因此四肌 × 五特征 × 三种表示共 60 维。起步时只用已有窗口，试验之间重置历史。

三种输入范围为主动力肌、四肌、四肌加已运动秒数；每种比较类别平衡逻辑回归及两种叶节点大小的极端随机树（ExtraTrees）。后者在分裂时引入随机阈值，以多树平均控制波动。类别平衡让少数类训练误差得到更高权重。冻结交付的四肌模型为逻辑回归。三类天然有序，本实现用一般分类损失，然后按时间取预测等级的累计最大值：例如 0、1、0、2 变成 0、1、1、2。全部 156 场的评分都单调不降，这个先验符合当前协议；一次过早报“已累”也会持续到该场结束，因此不能直接移用于含休息恢复的训练。

固定 8/3/2 人划分中，两名测试者上的四肌 macro-F1 为 0.485，超过时间模型的 0.442。为判断这个故事是否依赖挑到谁，另做四折按人嵌套验证：每折从外层训练者中留 3 人选配置，以该折全部训练人重拟合，再预测外层留出者，每人只贡献一次外层预测。合并窗口后四肌从 v1 的 0.388 提到 v2 的 0.496，多数类 0.215，而仅时长的 kNN 达 0.526；肌电加时长为 0.489。按人平均四肌 0.483、时长 0.517，只有 4/13 人由四肌获更高分。过渡级召回约 22%，常被提前报为已累。对下一轮实验最有区分力的改变，是让相同经过时间对应不同负荷与恢复状态，再看肌电能否增加信息。特征设计参考过固定划分的 11 名开发用户，跨折估计还值得在新队列重复。

资料：[全试验结果与两种汇总](../results/fatigue/full_dataset/report.md) · [信号特征实现](../src/emginsight/fatigue/single_channel.py) · [时间处理与嵌套验证](../src/emginsight/fatigue/full_dataset.py)。

### 7　自制双通道设备：把“换设备”和“换人”分开验证

ESP32-S3 从 ADS1292R 读取双路 24 位信号，本次以 2,000 Hz 记录。采集端和上位机保存序号、校验信息、波形及动作标记。团队先在 UCI 数据上比较 8 选 2 的 28 种位置组合，参考掌侧屈肌与背侧伸肌的位置布置干电极，再让一位组员 S01 用左前臂完成静息、握拳、屈腕、伸腕各 5 轮。162.4 s 录到 324,841 个样本，丢样 2、CRC 错误 0，仍有 1.94% 的样本被标成坏帧。链路校验正确不保证电极接触良好，这两类检查各有作用。

离线分析用 20–450 Hz 带通及 50 Hz 陷波，在动作段两端各去 0.5 s，取 200 ms 窗、50 ms 步长，得到 734 个窗。每路各取三个对数时域特征。标准化后训练线性判别分析 LDA：估计每类的均值和类别间共用的类内协方差，判断新窗口在这种波动尺度下更像哪一类。共用协方差给出线性边界，适合用较少的个人校准数据快速估参数。演示中的二维点图只画两路 log RMS；最终结果用六维和五次留一轮的合并预测。每次用本人四轮训练，余下一轮测试，轮换使五轮都被测到。离线零相位滤波会引用未来样本；这里的准确率应称同人跨轮离线评估。

S01 的准确率为 85.8%，macro-F1 为 0.852。静息召回 100%、伸腕 98.4%、屈腕仅 59.2%。静息时掌侧 RMS 为 58.7 µV，背侧为 3.3 µV，掌侧可见约每分钟 76 次的心电串扰；只用背侧为 86.9%，只用掌侧为 62.5%。这为先改固定与接触、再测屈腕提供了理由。森林在同一探索性比较也有 86.9%，RBF-SVM 为 83.7%；加入过零计数 ZC、斜率符号变化 SSC 或频率特征，双路得分仅小幅改变。SVM 的 RBF 核可表达非线性边界，但这场数据无法确立人群最佳模型。

**跨用户的证据由两组提供。** UCI 的双位置子实验含 35 名有合格数据的真人，新用户直接使用他人模型平均 78.4%，仅用本人一轮带标签样本训练为 89.8%，跨人共享协方差、用本人类别均值为 90.6%。一轮指四个动作各 3 s，约 12 s 有标签动作时间，另需贴电极、提示与切换。另一组用 S01 加 5 个模拟用户压力测试流程：直接用他人模型 52.3%，本人一轮 90.5%。模拟信号源于 S01，不能增加独立真人样本量。当前自制硬件上能证实的是“为一名真实用户运行并做跨轮评估”，多人跨设备泛化仍待重新招募和跨日贴戴验证。

资料：[S01、UCI 与模拟队列结果](../results/hardware/report.md) · [设备结构与采集流程](../hardware/README.md) · [实验代码](../hardware/tools/analysis/device_experiments.py)。

### 8　MLOps：一个评委拿到文件之后会发生什么

报告里的预测图说明过去跑出了什么；交互推理要让评委交一份输入，收到模型刚计算的输出。FastAPI 封装手势与疲劳两个模型，指力及两日变化另有批处理镜像。以手势上传为例，服务解析 UCI 文件，检查通道与数值，按保存的规则切窗、提特征，用冻结的模型输出每窗类别、分数和整段汇总。标签是可选的，只在有标签时核对得分。模型卡记录版本、特征、类别与哈希；服务启动时核对模型文件和 scikit-learn 版本，避免悄悄使用另一份权重。哈希能验证文件一致性，不能证明模型对新人准确。

GitHub Actions 将自动化分成测试、打包和部署。主分支推送触发的已查运行中，单元测试、容器构建与冒烟、发布到 GHCR、创建临时 kind 集群、部署及通过 Kubernetes Service 再跑冒烟都成功。清单含 2 个副本、探针和按 CPU 扩缩配置。远端集群是另一个可选分支，未配置凭据时可以成功退出。现有证据支持“已在 Kubernetes 测试部署并经服务验证”；要向评委承诺会后可随时远程调用，还需一个从教室网络实际访问过的常驻地址。GitHub Pages 提供静态网页，打开网页与提交任意原始文件给服务是两条不同演示路径。

**现场操作（含切换和解释共 40 秒）**　开场前在仓库根目录执行 `docker build -f deploy/api/Dockerfile -t emginsight-api .`，再执行 `docker run --rm -p 8000:8000 emginsight-api`。提前打开 [Swagger 交互页面](http://localhost:8000/docs)。课前先看 `GET /health` 中两个模型均为 true，提前展开 `POST /gesture/predict-file` → Try it out → 选择随仓库提供的 [UCI 09 静息到握拳记录](../deploy/api/examples/uci_p09_rest_fist.txt)；上台由 Han Yuchen 请老师点击 Execute。指给老师看三个字段：总共 50 窗，预测占比静息 52%、握拳 30%、未知 18%；31 个可评分窗口全部答对。其中占比按拒识后输出统计，31/31 按拒识前的六类预测统计。最后报整套六类测试 77.61%，解释短输入只覆盖两个已知类别。要换输入，可再传一份同格式记录；若只想浏览不同人的已有结果，用网页实验台选择测试者即可。

**本次核实到哪一层**　当前工作区完整测试 173 项通过，附 1 条依赖弃用提示。用 FastAPI 测试客户端实际上传上述文件，返回 HTTP 200 和 31/31；另传 40 s 合成四肌数据，疲劳接口返回 HTTP 200 和 19 窗，只验证服务链路。GitHub Actions 上同一套测试为 172 项通过、1 项跳过（该项需要本地数据），网页第 23 页的 172 项即指 CI 上每次推送运行通过的数量。这些本地核对与 GitHub 上已提交版本的成功运行分别有证据。监控还可看请求数、失败数、耗时、未知率、低置信度比例；真实上线后只有回收标注，才能知道准确率是否下降。

资料：[API 全部输入与输出](../deploy/api/README.md) · [容器冒烟脚本](../deploy/api/smoke_test.py) · [CI/CD 配置](../.github/workflows/ci-cd.yml) · [已核对的 Actions 运行](https://github.com/miemiess/ML_GruopWork/actions/runs/47552354499) · [Kubernetes 清单](../deploy/k8s/)。

## 第二部分　可能的 Q&A 与英文现场回答

两分钟通常只够深入一两题。每题优先说结论，再给一个有分母或基线的数字，停下来等追问。下面的英文可独立使用；中文用于组内追问和换人接答。优先合练 Q01、Q04、Q08、Q13、Q18、Q22、Q26 和 Q28。

### Q01　这个项目最重要的问题与社会价值是什么？

以居家握持训练为例说明动作、力和疲劳的区别，随后落到新用户能否受益。项目交付的是可测试的基础方法，社会受益人群是潜在使用者。

**English**　Can a low-cost muscle signal tell us what a new user is doing? Gesture and force beat their baselines on held-out people. That makes them worth studying for assistive interfaces. A patient study would be needed to establish a rehabilitation benefit.

### Q02　为什么做三个任务？能在同一台设备上同时运行吗？

任务展示同一类信号与三种真值的关系。六类手势需要 UCI 八路输入，疲劳需要对应部位四肌，原型采集两路并验证四动作。通道、采样率和标注不匹配，不能直接互换模型。

**English**　The tasks share a signal type and evaluation approach. Each has its own dataset, input layout and ground truth. Our two-channel prototype was evaluated on four gestures. Simultaneous three-task prediction would require matched recordings and a new evaluation.

### Q03　为什么选传统机器学习？为什么不用深度学习？

课程项目说明明确排除深度学习；独立人员规模也让可解释、可比较的传统方法有吸引力。先设透明基线，再用非线性模型检验多通道关系。许多重叠窗口不能替代更多独立的人，也没有神经网络对照能证明两类方法孰优。

**English**　The course brief required classical ML. With 13 to 44 independent participants per public dataset, feature-based models let us test specific choices, such as channel count or personal normalization, and inspect where the predictions fail.

### Q04　你们如何避免数据泄漏？测试集真的只用过一次吗？

按人分组、训练统计量只在训练人拟合、验证组选参数。须补充研究过程：手势迭代与通道消融复用原测试者，跨日指力复用探索过的人，疲劳特征设计用过后续外折中的开发者。最严格的下一步是预先冻结全部流程，再收独立新队列。

**English**　We grouped records by person before splitting, fitted scaling on training users and selected settings on validation users. Some exploratory iterations reused earlier test cohorts. We report those comparisons explicitly and would confirm them on a fresh cohort.

### Q05　为什么用 RMS、MAV、WL？它们相关还值得一起用吗？

RMS 强调大幅值，MAV 表示典型绝对幅值，WL 对快速变化敏感。用相同验证人群比较增量价值；手势森林加 WL，验证 macro-F1 从 0.8201 到 0.8219，收益小，应如实说明。

**English**　RMS and MAV capture amplitude in different ways, while waveform length captures changes between samples. We tested the incremental value. For the gesture forest, adding waveform length moved validation macro-F1 from 0.8201 to 0.8219.

### Q06　为什么看 macro-F1？为什么不把全部结果报成准确率？

分类关心小类，macro-F1 对每类一票；指力是连续量，“完全相等”不适合衡量误差，应用 MAE、RMSE、R²。不同指标不可横向作百分制排名。

**English**　Macro-F1 gives every class equal weight, so poor recognition of a smaller class stays visible. Force is continuous, so we report error magnitude and explained variance. The fatigue and force numbers measure different things.

### Q07　分类器为什么选森林？更复杂一定更好吗？

答验证集选型，不凭模型名称。手势十二候选中 24 维、100 棵树最好，逻辑回归已接近。设备同人少量样本更看重易于校准的 LDA；疲劳冻结的是逻辑回归。

**English**　We compared twelve gesture configurations on the same seven validation users. A 100-tree forest with 24 features scored highest at 0.822 macro-F1. The linear model was close, and other tasks selected different models.

### Q08　手势到底是 77.6%、93.6% 还是 100%？

三种分母：完整六类测试的全部 2,457 个合格窗；拒识后留下的约 59% 已知窗；演示文件内 31 个可评分窗。演示者 09 在完整记录中也属容易的测试者，宜主动报总体数字。

**English**　Across all 2,457 six-class test windows, accuracy was 77.61%. With rejection, accepted known windows reached 93.59% at about 59% coverage. The 31 out of 31 result is from one short rest-to-fist demonstration.

### Q09　拒识阈值为何选 0.75？未知动作能安全地拦住吗？

把未标注、混合标签及类 7 的窗口作为未知代理，在验证集按七类 macro-F1 选阈值。回答时区分已知窗覆盖率与未知窗拒绝率。

**English**　We selected 0.75 on validation data using a seven-class objective with a proxy unknown class, including unlabeled and mixed windows. Only about a third of the proxy unknown windows were rejected. Novel gestures need a separate test.

### Q10　为什么动作会互相误认？少几个电极有什么后果？

给一个错向和一个消融数字。桡偏有 89 窗错为伸腕；在固定消融流程中，测试 macro-F1 从八路 0.770 减至四路 0.713、两路 0.547。低通道硬件必须重新考虑贴放、动作集合和个人校准。

**English**　Radial deviation was often confused with wrist extension. Spatial information matters: four selected channels retained a macro-F1 of 0.713, while two fell to 0.547 on the six-class cross-user task.

### Q11　为什么不直接对比六类手势的 77.6% 和自制设备的 85.8%？

数据源、标签数和评估单位都变了。前者是八路、六类、跨人，后者为两路、四类、同一人跨轮。比较电极数应回到相同划分下的通道消融。

**English**　The public benchmark tests six classes on unseen people. The device tests four classes on another round from the same person. To isolate channel count, we use the ablation that holds the dataset, classes and split fixed.

### Q12　指力的十个输出是什么？现场必须带测力计吗？

是十个传感器相对开头静息零点的读数。训练和验证需要同步力作真值，推理使用 24 路肌电及静息参考。报告物理牛顿或验证新设备绝对误差需同步标定。

**English**　The ten outputs are sensor readings relative to the starting rest level. We need measured force as ground truth during training and evaluation. Inference uses EMG. Converting these dataset units to newtons would require physical calibration.

### Q13　RMSE 为 73.21 算好吗？为什么九个人进步，R² 还会为负？

用同单位、同留出者的 83.46 作参照，解释降低约 12%。人群训练均值基线与计算 R² 时使用的评估均值不同。还应说明目标间差异与峰值低估。

**English**　Mean RMSE fell from 83.46 to 73.21 in dataset units, and all nine held-out users improved against the training-mean baseline. Two still had negative R-squared because their own evaluation mean provides a stronger reference.

### Q14　四秒静息会泄漏测试者的信息吗？平滑会不会预知未来？

预测时可取得的个人无动作肌电是事先约定的校准输入；实测力用于构造和核对目标。连续力的滤波和五窗平滑只用当前和过去，付出的代价是时间滞后和峰值收缩。

**English**　The first four seconds are an explicit calibration requirement and those windows are excluded from scoring. Force prediction uses resting EMG and current or past signal windows. Sensor force is used to define ground truth.

### Q15　既然能回归，为什么还要另训轻重分类？

连续回归优化平均数值误差，接近阈值的小误差可能使类别翻转。类别平衡森林的优化目标更接近分档应用，但轻档召回率 20.2% 是实际限制。

**English**　A numerically small regression error can cross a class boundary. Training directly for rest, light and heavy improved macro-F1 from 0.376 to 0.511. Light-force recall was only 20.2%, so that distinction remains difficult.

### Q16　两日变化可以作为康复进展指标吗？

目前只验证健康参与者、相同指令组和两个相对 MVC 档位。18 对中 14 对方向正确，融合未优于单传感器。需要绝对标定、患者纵向随访及临床定义的有意义变化。

**English**　We recovered the direction in 14 of 18 paired conditions from nine healthy users. A single-sensor comparator was slightly better on MAE. We can report change in this protocol, but clinical recovery requires a longitudinal patient study.

### Q17　疲劳标签可信吗？你们测的是生理疲劳还是感受？

标签是参与者随时间给出的三级自评。按时间戳对齐，保留全窗评分一致的样本。评分时机、个人尺度、过渡边界模糊都会影响可达到的分数。

**English**　Our target is the participant’s reported fatigue level. We align ratings to the EMG timestamps and score windows with a consistent label. Differences in perception and reporting time are part of the uncertainty.

### Q18　如果计时器表现更好，疲劳模型有什么价值？

这是最值得练的一题。承认对当前人群和协议，肌电没有显示额外预测优势。能识别一个更便宜的有效基线、定位过渡期错误，并据此设计更有区分力的实验，本身就是研究结果。

**English**　The clock wins on this protocol: 0.526 versus 0.496 macro-F1. Our result limits the claim we can make about EMG. A follow-up should vary load and include recovery so the same elapsed time can correspond to different fatigue levels.

### Q19　为什么要四折嵌套验证？只给出固定测试的分数不行吗？

固定测试仅两人，恰好得到相反排序。外层留人估计泛化，内层从其他人选超参数，避免用外层人的答案选择模型。四折合并仍只有 13 名参与者。

**English**　On the two-person fixed test, EMG actually beat time. In grouped outer folds, every participant received a prediction from a model fitted on other people. The pooled result reversed the ranking, which shows why the broader comparison matters.

### Q20　用时长和累计最大值是不是作弊？患者休息后怎么办？

时长是可用的输入，也可能成为试验协议的捷径。累计最大值只用历史预测；它固化了单调假设，真实恢复时会错。可设计允许回落的时序模型，并在含恢复的独立试验上评估。

**English**　Elapsed time is available at prediction time and is a meaningful baseline. Cumulative maximum also uses only past predictions, but it prevents recovery. We would remove that constraint and evaluate new trials containing rest periods.

### Q21　为什么换成 LDA？图上有两个轴，为什么说六个特征？

每通道三个特征，两路六维。二维图只投影了两路幅值，方便解释均值、协方差和边界。六维 LDA 的 85.8% 汇总五个留出轮次，不能读作图上某一轮二维分类的分数。

**English**　LDA estimates class means and a shared covariance, which is practical with a short personal calibration. We plot two log-RMS features for visibility. The reported 85.8% uses all six features across five held-out rounds.

### Q22　自制设备究竟测了几个人？12 秒校准和约 90% 来自哪里？

自制设备实测 1 人 S01。35 人属于 UCI 真实数据的双位置分析；5 个模拟用户用于流程压力测试。UCI 上他人直接迁移 78.4%，只用本人一轮 89.8%；不能将 UCI 结果当成硬件多人验证。

**English**　One real person used our device. The cross-person numbers come from 35 public-data participants: 78.4% without calibration and 89.8% using one personal round. Twelve seconds means four labeled actions of three seconds each, excluding setup.

### Q23　模拟用户怎么帮助你们？为什么不能把模拟算作招募人数？

改变幅度、噪声和个体差异，检查校准策略是否随条件改变。S01 参数生成的十次模拟平均约 89.6% ± 2.2%，真人为 85.8%，说明模拟仍有偏差且继承同一源记录结构。

**English**　Simulation lets us vary contact and user differences to stress-test the calibration workflow. All simulated profiles derive from one real recording. They provide sensitivity evidence, while independent hardware validation still requires new people.

### Q24　两路为什么还不如背侧一路？你们怎样知道是电极问题？

掌侧静息 RMS 约为背侧的 18 倍且可见心电串扰，单通道消融与此一致。机制尚未通过单独操纵接触条件来验证。下一次可同人配对比较干、湿电极和固定方式，重点看屈腕召回。

**English**　Dorsal-only accuracy reached 86.9%, versus 85.8% for both channels. The palm channel showed much higher resting amplitude and cardiac contamination. A paired repeat with improved contact would test that explanation directly.

### Q25　能否声称“实时识别”？延迟怎么算？

从采集开始算，等满一窗、移窗节奏、滤波与平滑、推理、传输及显示都计入端到端延迟。API 每窗运算时间与实际控制响应不同；设备当前零相位离线分析尤其需要转换为因果处理并重新评价。

**English**　We can run inference interactively. End-to-end latency includes acquiring a full window, filtering, inference, transport and display. The device evaluation used offline zero-phase filtering, so a live control claim needs a causal pipeline and measured latency.

### Q26　老师现在能自己测试模型吗？网页上的动画是否算推理？

让老师现场操作 Swagger 上传文件。另可在网页选择测试者查看冻结模型结果；翻过一段预设动画不能证明服务器收到了新输入。选课堂电脑本地服务时，说清访问地址只在该电脑可用。

**English**　Yes. On this machine you can upload a UCI recording in Swagger and receive newly computed window predictions. The web replay lets you inspect saved examples. Here is the upload response and the matching input file.

### Q27　如何保证演示使用的模型和报告一致？怎样发现模型表现变坏？

返回模型卡、固定依赖、核对 SHA-256；检查同输入重新加载后输出一致。监控请求错误、推理耗时、类别分布与拒识率，再抽样获取真实标签计算逐人指标。这些运行代理量不能单独证明准确率退化。

**English**　The model card records the file hash, features and library version, and startup checks the artifact. We can monitor errors, latency and unknown rates. Measuring a real accuracy change requires labeled outcomes from the deployment population.

### Q28　部署究竟做到哪一步？服务是在 AWS 上长期运行吗？

给出一次真实运行证据：GitHub Actions 测试、打镜像、推 GHCR、在 kind 创建 Kubernetes 部署、通过 Service 调用模型。常驻云端域名需要单独核实；工作流的可选远端步骤可以在未配置凭据时成功退出。

**English**　Our recorded Actions run built and published the image, deployed it to a Kubernetes kind cluster and passed inference smoke tests through the Service. That verifies the deployment path. We have not verified a persistent public inference endpoint.

### Q29　你们的 CI/CD 有没有自动重训？如果某个模型加载失败呢？

当前自动化重点是测试和交付冻结模型；训练由可复现的实验入口触发。健康响应应检查 gesture、fatigue 两个标志。至少一个模型可用时服务仍可启动，要求使用缺失模型的请求会失败；冒烟测试明确要求两个都可用。

**English**　The workflow validates and deploys versioned model artifacts. Training has separate reproducible entry points. Our smoke test requires both models to load and exercises actual predictions, so a partially available service will fail that test.

### Q30　项目哪些是你们做的？怎样给原作者适当归功？

原始数据、参考仓库、第三方算法实现各自注明出处。团队贡献包括将异构记录整理成按人评估流程、设计强基线和消融、采集 S01、开发实验台，以及把冻结模型交付为可验证服务。引用相关手势示例时直接指向实验报告里的原项目链接。

**English**　We credit the dataset authors, reference projects and libraries. Our contributions include the subject-level comparisons, ablations, calibrated device experiment, web lab and reproducible inference service. The report links the sources and names each member’s contribution.

### Q31　你们能证明差异有统计显著性或对所有人公平吗？

不能用重叠窗口数量冒充独立样本量。当前提供逐人结果和学习曲线抽样波动；不同电极条件、硬件、患者和人口分组的覆盖有限。后续可在更多人上按人做配对比较或重采样估计区间。

**English**　We report person-level variation. Gesture accuracy ranged from about 63% to 99% across seven test users. Overlapping windows are correlated, so population-level uncertainty and subgroup fairness require more independent participants.

### Q32　如果只能再做一个实验，最值得做什么？

明确这是建议。若主线是低成本设备，优先做新用户跨日重贴：预注册四类与校准时长，比较零校准和一轮校准，按人报告差值、屈腕错误和端到端延迟。若老师专问疲劳，改答 Q18 的恢复协议。

**English**　For the device, I would recruit new users for two sessions with fresh electrode placement. I would freeze the model choices, compare zero calibration with one labeled round, and report paired per-user results and live latency.

## 第三部分　13 分钟演示与 2 分钟问答怎么配合

**课程安排**　每组提交一份报告，12 月 7 日 23:59 截止。展示为 12 月 8 日周二 19:00–21:30、12 月 9 日周三 10:30–13:00，本组顺序以分组表为准。每组 15 分钟，其中展示与 demo 共 13 分钟，Q&A 2 分钟。总评技术 50、展示 20、报告 30。展示中五项各占 4 分：问题与社会价值、数据与方法、结果与解释、可互动模型、团队贡献与原创性。

**按实际页面找证据**　网页共有 26 页，可在演示控制台按页跳转。讲到下列问题时，翻到对应页面即可，无需逐步重放动画。

| 实际页 | 评委要看到什么 | 首选问题 |
| --- | --- | --- |
| 1–5 | 一项可理解的社会用例、三种真值、三套公开数据和一台原型。第 4 页给划分，第 5 页回到受益者。 | Q01、Q02、Q04 |
| 6–10 | 公共流程、六类手势如何训练和选型、回放与测试。第 9 页看案例，第 10 页看全体与拒识。 | Q05–Q11 |
| 11–14 | 第 11 页看校准输入，第 12 页看选型，第 13 页看留出误差，第 14 页看传感器差异与粗分档。 | Q12–Q16 |
| 15–18 | 第 15 页解释 60 维，第 16 页讲按人嵌套验证，第 17–18 页展示计时基线与过渡期错误。 | Q17–Q20 |
| 19–22 | 第 19 页看实物，第 20 页看 LDA，第 21 页看一名真人，第 22 页看公开数据与模拟的独立对照。 | Q21–Q25 |
| 23 | 把静态讲解切到真实文件上传，展示输入、响应、镜像和 Kubernetes 成功记录。 | Q26–Q29 |
| 24–26 | 两个部分达成的目标、学习曲线与结论、项目入口。可在致谢时标出成员各自负责的工作。 | Q18、Q22、Q30–Q32 |

**六人排练方案**　1 号 Zhou Ying 开场至手势前（1–6 页，2:20）；2 号 Gao Ruiyan 讲手势（7–10 页，2:15）；3 号 Wei Xin 讲指力（11–14 页，1:55）；4 号 Li Ji 讲疲劳（15–18 页，1:45）；5 号 Ma Mingyang 主讲自制设备、实测与校准（19–22 页，2:35）；6 号 Han Yuchen 运行预选示例并做简短结尾（23–26 页，1:10）。含五次交接，目标 12:25，余 35 秒缓冲，随后另有 2 分钟问答。

**六项技术要求的证据入口**　问题与用例见报告第 1 章和网页第 1–5 页；数据清洗与特征工程见第 4、7、11、15 页；可复现的开发与评估见第 6–18 页及每项实验的模型卡；Docker 与 FastAPI、Kubernetes 部署、GitHub Actions 自动化三项集中在第 23 页。优先给评委看一次输入产生一次预测，再用成功运行记录回答工程细节。[演示源码](../demo/web/js/present-deck.js) · [按页讲稿索引](../demo/web/export/present_guide.py) · [总体部署说明](../deploy/README.md)。

**上台前统一四组数字**　① 0.773 是手势六类跨人 macro-F1，93.59% 是接受样本准确率。② 73.21 是十目标平均 RMSE，单位为数据集刻度。③ 疲劳先说 0.496 对时长 0.526，再解释仅两人的固定测试。④ 自制设备 1 名真人、5 个模拟用户，UCI 双位置研究另有 35 名真人。提交版 PDF 与当前 Markdown 的硬件人数一致。网页写的 172 项是 GitHub Actions 每次推送通过的测试数；本地带数据运行为 173 项，多出的 1 项在 CI 上因缺少本地数据而跳过。

## 附录 A　当前展示能否满足老师的邮件要求？

**结论**　邮件没有限定幻灯片文件格式，HTML 可以继续使用。按本地演示的 26 个实际页面审阅，前三项展示评分已有直接证据。模型交互和全员贡献取决于现场安排。六项端到端工程要求在仓库均有对应实现；讲者还需要把清洗规则、真实推理和部署环境讲给评委听。以下是对邮件所列标准的审阅，分数由老师按课程细则判定。

| 评分项 | 当前页面给出的证据 | 判定 |
| --- | --- | --- |
| 问题理解（4） | 第 1 页问模型能否读懂新用户，第 4 页解释怎么测试，第 5 页联系辅助控制与康复。开场沿用一个“第一次戴上设备做握持训练”的例子，即可把使用者和技术难点连起来。 | 内容满足 |
| 数据与方法（4） | 第 4、6–8、11–12、15–16 页交代数据、按人划分、特征与选型。第 6 页加一句真实清洗决策：“手势窗口跨越采样断点或包含混合标签时，从六类训练中剔除。” | 内容满足；清洗可更具体 |
| 评估与结果（4） | 第 10 页有跨人六类结果与混淆，第 13–14 页有力的基线和峰值误差，第 17–18 页给出疲劳输给计时器的结果，第 21–22 页交代硬件样本量。保留这些对照比多念一个算法名更有价值。 | 内容满足 |
| 模型演示（4） | 第 9 页是预设测试者的回放，第 19 页是设备视频，第 23 页是写入页面的输入、命令和 JSON。项目另有可用的文件上传 API，也有浏览器端交互推理。单独播放 26 页，评委没有亲自改变输入的机会。 | 系统已具备；现场有条件满足 |
| 团队与原创（4） | 第 19–22 页用实物、信号和自采实验证明团队做了哪些工作；报告附录 B 有六人分工。六位讲者各负责一个连续章节；Ma Mingyang 讲设备实测与校准，Han Yuchen 负责演示一次预测并收尾。 | 原创有证据；六人均已安排发言 |

**第 23 页怎样拿出最直接的证据**　提前开好容器和 Swagger，由 Han Yuchen 请评委点击 Execute，或按评委选择上传一份格式匹配的记录。报出新响应中的窗口数与预测类别，解释短片的 31/31 与全体六类测试的区别。若课堂不便上传，也可打开实验台的“模拟”，让评委从静息切到握拳：浏览器生成模板信号，用导出的森林重新计算类别。说清合成输入与真实记录的区别。两条路径选一条占用展示时间，优先展示真实文件。

资料：[展示页](../demo/web/present.html) · [浏览器端推理实现](../demo/web/js/simulation.js) · [可上传的样例](../deploy/api/examples/uci_p09_rest_fist.txt) · [API 操作说明](../deploy/api/README.md)。

## 附录 B　工程证据与现场时间

| 邮件要求 | 仓库与展示中的对应证据 | 课堂怎么交代 |
| --- | --- | --- |
| a 问题与用例 | 第 1、5 页给出新用户和辅助控制的场景。 | 说清谁使用、在什么情境使用。 |
| b 特征与清洗 | 第 4、6、7、11、15 页覆盖分组、分窗、特征及静息参考，读取代码和实验报告保留异常处理规则。 | 第 6 页举一个剔除窗口的例子。 |
| c 可复现开发与评估 | 第 6–18 页有按人划分、验证选型、留出评估和基线。第 23 页有冻结模型、版本与哈希。 | 用一个相同输入复算输出，说明选型依据。 |
| d 模型打包 | 第 23 页给出 Docker 构建和 API 调用，仓库有 Dockerfile、FastAPI 与模型文件。 | 开场前启动容器，台上直接预测。 |
| e 模型部署 | 第 23 页及已核对的 Actions 运行证明应用部署到 Kubernetes 的 kind 测试集群，并经 Service 完成冒烟测试。 | 明说是测试集群；常驻公网推理地址尚未验证。 |
| f GitHub Actions | 第 23 页结合运行记录可证实自动测试、构建镜像、发布到 GHCR、Kubernetes 部署及接口测试。 | 用一句话讲清镜像发布后还实际调用了模型。 |

**13 分钟是否够用？** 按页手动推进，讲解和操作共 12:00，已含第 23 页的 40 秒推理演示。五次交接按每次 5 秒计，总计 12:25。建议 8:35 交给 Ma Mingyang，11:15 交给 Han Yuchen 进入 API，11:55 回到目标与总结。实际用时以合排为准。

**最小调整**　保留第 23 页的操作，在第 2–3 页合并解释肌电原理，在第 8、12 页各只讲一个选型决定，第 24–25 页只留两个部分达成的目标与一句结论，合计争取省出 35–45 秒。建议在 12:30 前结束展示，完整保留后面的 2 分钟问答。排练时确认六人各自的展示任务已完成、一次由观众触发的预测已返回、结束页出现时仍有余量。

**网址核对范围**　公开演示入口本次返回 HTTP 200。第 26 页的三个胶囊可直接点击，分别打开 GitHub 仓库、网页实验台的「项目全览」和 GitHub Actions 运行记录。问答时可在「项目全览」按主题或关键词调出对应图表、报告章节与代码。12 月 6 日已把当前版本发布到 gh-pages，线上页面与本地一致。报告截止和组别顺序属于另行提交、查表事项，不能从展示文件判断完成状态。

资料：[演示时序与内容](../demo/web/js/present-deck.js) · [讲者分段](../demo/web/export/present_guide.py) · [已成功的部署运行](https://github.com/miemiess/ML_GruopWork/actions/runs/47552354499) · [公开演示入口](https://miemiess.github.io/ML_GruopWork/present.html)。
