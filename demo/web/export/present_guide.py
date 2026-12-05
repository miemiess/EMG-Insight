"""Speaker guide for the presentation mode: docs/PPT_guide.pdf.

One page per scene: final-step screenshot, speaker, key presses, planned time, transition,
what to say (Chinese key points) and the English script from the speaker notes in
js/present-deck.js. Screenshots come from present_pdf.py, so run that first.

Run from the repository root:
    .venv\\Scripts\\python demo\\web\\export\\present_pdf.py
    .venv\\Scripts\\python demo\\web\\export\\present_guide.py
"""
from __future__ import annotations

import html
import json
import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from present_pdf import OUT, ROOT, WEB, browser

PDF = ROOT / "docs" / "PPT_guide.pdf"

# Page numbers refer to HTML scenes. Timing includes all on-stage operations on each page.
SPEAKERS = {
    1: ("Zhou Ying", range(1, 7), "开场、社会价值、数据与流程", "数据清洗与按人划分", "#327453"),
    2: ("Gao Ruiyan", range(7, 11), "手势识别与网页回放", "手势读图、拒识与覆盖率", "#176491"),
    3: ("Wei Xin", range(11, 15), "指力估计、校准与误差", "力的单位、基线、峰值低估", "#95540e"),
    4: ("Li Ji", range(15, 19), "疲劳模型与时长基线", "按人交叉验证与过渡期错误", "#784793"),
    5: ("Ma Mingyang", range(19, 23), "核心展示 · 自制设备、实测与校准", "硬件、校准与实测边界", "#166e77"),
    6: ("Han Yuchen", range(23, 27), "轻量收尾 · 运行示例、总结与致谢", "引入问答并邀请对应讲者回答", "#965043"),
}
PAGE_SECONDS = [18, 24, 18, 28, 24, 28, 35, 35, 20, 45, 28, 21, 32, 34,
                30, 19, 29, 27, 35, 35, 45, 40, 40, 9, 14, 7]
HANDOVER = {
    6: "Ruiyan will show how we recognise a gesture.",
    10: "Xin will show how we estimate force.",
    14: "Ji will explain how we tested fatigue.",
    18: "Mingyang will show the device we built and what we measured.",
    22: "Yuchen will run one example and close with our findings.",
}
HANDOVER_SECONDS = 5
LIMIT_SECONDS = 13 * 60

SHORT = ["开场", "什么是 EMG", "肌肉与特征", "数据与按人划分", "社会价值", "流程与公共模块",
         "手势 · 森林怎样认出握拳", "手势 · 选择", "手势 · 冻结模型回放", "手势 · 留出用户结果",
         "指力 · 训练", "指力 · 四秒静息（选择）", "指力 · 一次按压与测试结果", "指力 · 误差分析与任务重构",
         "疲劳 · 训练", "疲劳 · 选择", "疲劳 · 测试结果", "疲劳 · 误差分析",
         "自制设备", "设备 · LDA 训练", "设备 · S01 实测", "换人校准", "复现一次预测", "目标（两项部分完成）", "三点结论", "结束与提问"]

# course rubric (presentation, 4 marks each) and the scenes that earn each item
RUBRIC = [
    ("Problem Understanding", "目标清楚，与 AI for social good 相关", [1, 2, 3, 5]),
    ("Dataset & Methodology", "数据、按人划分、特征、模型与选择过程", [4, 6, 7, 8, 11, 12, 15, 16, 20]),
    ("Evaluation & Results", "指标、基线与解读（含负面结果与误差分析）", [10, 13, 14, 17, 18, 21, 22, 24]),
    ("Model Demonstration", "可交互的 ML 系统：API / 应用 / 仪表盘 / 流水线", [9, 19, 23]),
    ("Team Effort & Originality", "分工均衡、原创、有创意", [19, 20, 21, 22, 25]),
]
# end-to-end ML project requirements from the course email: (item, status, where, note)
MLOPS = [
    ("a · 问题与用例", "1、5", "新用户第一次戴上设备进行握持训练。"),
    ("b · 数据与特征", "4、6、7、11、15", "剔除断点与混合标签窗，提取时域与频域特征。"),
    ("c · 开发与评估", "6、8、12、16、23", "固定划分、验证选型、留出用户评估、模型卡与文件哈希。"),
    ("d · 模型打包", "23", "FastAPI 接收原始文件；Dockerfile 固定推理环境。"),
    ("e · 模型部署", "23", "在 kind 测试集群部署双副本，经 Kubernetes Service 调用模型。"),
    ("f · CI/CD", "23", "GitHub Actions 跑测试、构建与冒烟测试、发布镜像、验证部署。"),
]

@dataclass(frozen=True)
class SlideText:
    detail: str
    english: str
    chinese: str


SLIDE_TEXT = [
    # 1
    SlideText(
        detail="标题里最重要的词是 new user。以初次佩戴辅助设备的人伸手握杯为例，让听众先判断研究是否关心换人后的表现。标题下的三个公开数据集和一台原型分别提供不同证据，后面会回到这个问题。",
        english="Imagine using an assistive hand to pick up a cup for the first time. Could it recognise your grip if it had only seen other people practise? That is the question behind EMGInsight.",
        chinese="想象你第一次用辅助手拿起杯子。如果它之前只见过别人练习，它能认出你的抓握动作吗？这就是 EMGInsight 要回答的问题。",
    ),
    # 2
    SlideText(
        detail="从示意图沿神经、肌肉、电极读到右侧真实波形。让观众找出握拳开始时振幅增大的位置。这个例子说明皮肤表面能测到有用信息；同一幅度仍可能来自不同肌肉组合，所以后面要比较多个通道和特征。",
        english="Look at the trace on the right. The signal is small at rest, then rises in bursts as the hand closes. Electrodes on the skin pick up electrical activity from nearby muscles. That visible change gives our models something to learn from.",
        chinese="看右边的波形。静息时信号较小，手握紧时出现一阵阵更大的波动。皮肤上的电极记录附近肌肉的电活动。模型可以从这种看得见的变化中学习。",
    ),
    # 3
    SlideText(
        detail="这页的波形是示意图。依次把动作、用力、疲劳与它们的标签配对：动作类别、连续传感器读数、自评等级。低成本设备的卡片提出另一层问题：通道减少后，原来用于区分动作的空间信息还剩下多少？",
        english="A gesture is a category. Force is a number. Fatigue here is a rating the person gives us. Those three answers call for different models. Our device adds a fourth question: what can we still tell with just two electrodes?",
        chinese="手势对应一个类别，指力对应一个数值，这里的疲劳程度由本人评分。三种答案需要不同的模型。自制设备又提出第四个问题：只用两个电极，还能辨别什么？",
    ),
    # 4
    SlideText(
        detail="先横读四张数据卡，再看按人分组的图。公开数据各有自己的训练与评估对象，同一个人的不同窗口保持在同组。手势相邻窗口重叠一半；随机拆窗会让训练和测试看到相同采样点。自制设备只采了一人，因此评估单位改为轮次。",
        english="We have gesture labels from 36 people, force readings from 44, and fatigue ratings from 13. Neighbouring windows can share half their samples, so we keep each person in one group. For our device, we recorded one person and tested on a separate round.",
        chinese="手势数据有 36 人，指力数据有 44 人，疲劳评分有 13 人。相邻窗口可能共享一半采样点，所以同一人始终放在同一组。自制设备只记录了一人，我们用不同轮次做测试。",
    ),
    # 5
    SlideText(
        detail="从社会价值卡片选一个完整场景：居家练习握杯时，动作给出意图，力提供用力反馈。用这两个可测量的输出解释受益者为什么在意跨人泛化。研究对象、标签和观察期尚不能证明患者康复效果。",
        english="Think of someone practising a grip at home. Recognising the gesture could help an assistive hand respond. Estimating force could tell the user how hard they squeezed. We tested those signals; a patient study would be needed to establish a rehabilitation benefit.",
        chinese="想一想在家练习抓握的人。识别手势可以帮助辅助手响应，估计指力可以告诉使用者握得有多用力。我们检验了这些信号；要确认康复效果，还需要患者研究。",
    ),
    # 6
    SlideText(
        detail="沿流程图先找输入质量检查，再看划分、特征、拟合、选型、评估与交付。用一个坏窗口解释为什么清洗会改变训练标签。下方模块复用图说明三项任务共享工程步骤，但每个任务仍有自己的目标、模型和基线。",
        english="A window that starts with a fist and ends with a different gesture has no single clean label, so we leave it out of gesture training. Then we fit on training users, choose settings on validation users, and compare predictions with a baseline on held-out people.",
        chinese="如果一个窗口从握拳开始，以另一个动作结束，就无法赋予它一个明确标签，于是我们把它排除在手势训练之外。随后用训练用户拟合，用验证用户选配置，最后在留出用户上与基线比较。",
    ),
    # 7
    SlideText(
        detail="先让观众看懂输入表：八行是电极，三列是 RMS、MAV 和 WL，前两列描述幅度，第三列累计相邻采样点的变化。再沿高亮路径读树的阈值判断。模型把各树叶节点的类别概率取平均；示例的高握拳分数只描述这个窗口。",
        english="Follow this one window through the forest. Eight electrodes give us three features each: two measure signal size, and the third measures how much the waveform changes. We scale those 24 values using training data. Each tree tests feature thresholds, and averaging their class probabilities gives the highest score to a fist.",
        chinese="跟着这个窗口看随机森林怎样判断。八个电极各产生三个特征：两个衡量信号幅度，第三个衡量波形变化。我们用训练数据的统计量缩放这 24 个值。每棵树按特征阈值判断，汇总各树的类别概率后，握拳得分最高。",
    ),
    # 8
    SlideText(
        detail="左图每点是一套候选配置；横向对比逻辑回归、近邻与森林。右侧上图显示阈值升高时覆盖率与准确率的取舍，右下图是在验证人群中逐步选择电极。这里 0.82 左右是验证分数；下一张结果页的 0.773 来自留出测试。",
        english="Each dot is a candidate tested on the same seven validation users. Logistic regression draws linear boundaries, nearest neighbours uses similar examples, and the forest combines trees. The forest scored highest. We also chose when it should say “unknown”: raising the threshold makes it answer fewer windows.",
        chinese="每个点都是在同一组七名验证用户上比较的一套方案。逻辑回归学习线性边界，近邻法参考相似样本，森林综合多棵树。森林得分最高。我们还选择了何时输出“未知”：阈值越高，模型回答的窗口越少。",
    ),
    # 9
    SlideText(
        detail="两只手分别显示记录中的标签与冻结模型预测。沿时间轴看动作改变时两侧是否一致；每移动一窗，复用训练时确定的特征、缩放和模型参数。单段回放解释预测怎样生成，全体测试者的统计见下一页。",
        english="Watch the two hands as participant nine changes gesture. One follows the recorded label; the other follows the frozen model. This replay shows what a single prediction looks like. The next page shows how often it worked across users.",
        chinese="观察参与者 09 改变动作时的两只手。一只跟随记录标签，另一只跟随冻结模型。这段回放展示单次预测的样子，下一页看模型在不同用户上总体表现如何。",
    ),
    # 10
    SlideText(
        detail="读混淆矩阵时先找真实桡偏这一行，再沿行找到被预测为伸腕的 89 窗。逐人图展示个体差异。最后用 100 格图说明六类总体分、可回答窗口的比例、接受后的正确率分别使用不同分母。",
        english="Macro-F1 gives each gesture equal weight. On seven unseen users we scored 0.773; always predicting rest scored 0.049. Here are 89 windows where radial deviation was called wrist extension. Now look at the grid: of every hundred known windows, we accept about 59. Roughly 94 percent of those accepted are correct.",
        chinese="宏平均 F1 给每个手势相同权重。在七名留出用户上，模型得分为 0.773，总猜静息的基线为 0.049。看这里，有 89 个桡偏窗口被判成伸腕。再看方格：每一百个已知窗口约接受 59 个，在接受的窗口中约 94% 判对。",
    ),
    # 11
    SlideText(
        detail="同一时间窗对应十个连续目标。输入是 24 路肌电的特征，参考答案是力传感器的实测读数。最初四秒建立个人静息参考；此后森林回归给出十个预测，最近五窗的平均让输出更平滑。读图时把输入肌电与监督用的力区分开。",
        english="Now we want a number for each force sensor. We turn one window of 24 EMG channels into 72 features. A regression forest averages the force values learned in its leaves and produces ten estimates. We report them in the dataset’s sensor units.",
        chinese="现在要为每个力传感器预测一个数值。一个窗口的 24 路肌电变成 72 个特征。回归森林汇总叶节点学到的力值，输出十个估计。单位沿用数据集的传感器刻度。",
    ),
    # 12
    SlideText(
        detail="从误差最高的原尺度向静息校准、五窗平滑依次读，纵轴 RMSE 越低越好。按本人静息作参考能部分抵消不同人电极增益的差异。五窗平均只看当前及过去的预测，稳住输出的同时也可能削弱短时峰值。",
        english="Four seconds of rest gave each person a reference level. On validation users, that brought the forest’s error down from about 79 to 74. Averaging its five most recent predictions took it to about 72.",
        chinese="四秒静息为每个人建立了参考水平。在验证用户上，这使森林的误差从约 79 降到 74。再平均最近五个预测，误差降到约 72。",
    ),
    # 13
    SlideText(
        detail="沿一次按压的横轴从起力读到峰顶，对比实测和预测曲线。接着将这个例子与九人汇总分开：总体平均 RMSE 与训练均值基线同单位，可比较误差大小。峰值低估是失效形式，不能仅凭图形相似就说绝对力值准确。",
        english="Both curves rise when the person starts pressing, but look at the peak: the model undershoots it. RMSE penalises large misses more heavily. Across nine held-out users, average RMSE fell from 83.5 for the training-mean baseline to 73.2. All nine improved against that baseline.",
        chinese="两条曲线在开始按压时都上升，但看峰顶，模型低估了。RMSE 对大误差的惩罚更重。在九名留出用户上，平均 RMSE 从训练均值基线的 83.5 降到 73.2，九人都优于该基线。",
    ),
    # 14
    SlideText(
        detail="先比较各个传感器的 R²，看哪些目标的波动能被解释；再看三档结果。连续回归按数值误差拟合，小误差若落在阈值两侧也会错档。直接用静息、轻、重作标签可以改变学习目标。分档评分和前页连续误差不能直接互比。",
        english="Sensors seven to ten were easier to predict. Could we give useful feedback in three levels: rest, light and heavy? Turning our continuous estimates into levels gave a macro-F1 of 0.376. Training a classifier for those levels directly raised it to 0.511. Light force remained the hardest to recognise.",
        chinese="第七到第十路传感器较容易预测。能否用静息、轻、重三档给反馈？把连续预测换算成档位，宏平均 F1 是 0.376。直接针对这三个档位训练分类器，提高到 0.511。轻档仍最难识别。",
    ),
    # 15
    SlideText(
        detail="沿同一运动试验的时序图读：每点对应四秒窗，中位频率描述一半频谱功率位于哪一频率以下。四肌各提五个量，再描述近期水平、与起点的差值和变化趋势，共 60 个输入。三级标签来自本人自评；本协议只允许预测维持或上升。",
        english="Each dot covers four seconds. One feature is median frequency, the point that splits the signal’s spectral power in half. Across four muscles we track recent levels, changes from the start, and trends. A class-balanced logistic model uses these features to estimate the person’s three fatigue ratings.",
        chinese="每个点覆盖四秒。一个特征是中位频率，即把信号频谱功率分成两半的频率。对四块肌肉，我们跟踪近期水平、相对起点的变化和趋势。类别平衡的逻辑回归用这些特征估计参与者的三级疲劳自评。",
    ),
    # 16
    SlideText(
        detail="区分两层选择：先在每一外折的训练人群中留下三人比较配置，选好后用该折所有训练人重拟合，最后才预测外层留出者。四轮结束，每人贡献一次外层预测。这个设计缓解固定测试只选到两人的偶然性。",
        english="Only thirteen people took part, so we rotated who was held out. In each outer fold, other people handled model selection. We then refitted and predicted the held-out group. Everyone received one out-of-sample evaluation.",
        chinese="只有十三人参加，因此轮流留出不同的人。每一外折都用其他人的数据选模型，然后重新拟合并预测留出组。每个人都获得一次样本外评估。",
    ),
    # 17
    SlideText(
        detail="先读跨 13 人四折合并的两个分数，再看单场时间线。即使某参与者的肌电模型比时长模型更接近自评，也不会推翻总体排序。仅输入时间是强对照，因为持续运动协议本身使疲劳随时间上升。",
        english="Which would you trust to predict fatigue: four muscle signals or a clock? Across thirteen people, EMG scored 0.496 macro-F1. Elapsed time alone scored 0.526. In these uninterrupted exercise trials, knowing how long someone had exercised was already a strong predictor.",
        chinese="你觉得四路肌电和计时器哪个更能预测疲劳？在十三人上，肌电宏平均 F1 为 0.496，只看时长为 0.526。在这些持续运动的试验中，仅知道一个人运动了多久，就已经具有较强预测力。",
    ),
    # 18
    SlideText(
        detail="从真实处于过渡期的窗口出发读召回率，22% 意味着约五次只识别出一次。再指向过渡被判为已累的格子。模型按时间取累计最大等级，因此过早报累会持续；加入休息与不同负荷才能检验对恢复的适用性。",
        english="When someone reported starting to tire, we caught that transition only about one time in five. We often called them tired already. A better test would include rest and different loads, so two people at the same minute could feel quite different.",
        chinese="当参与者报告刚开始累时，我们大约五次只能识别出一次过渡，模型经常已经判为疲劳。更好的测试应加入休息和不同负荷，让运动到同一分钟的人也可能有不同感受。",
    ),
    # 19
    SlideText(
        detail="先用视频交代谁操作、怎样记录，再对照前臂电极位置图。设备以 2,000 Hz 采两路电压；贴放参考了公开数据的 28 种两位置组合。国际公开数据选位置、自制设备重新采样这两件事要分别说明，才能讲清原创工作和证据来源。",
        english="Here is the recorder we built. One electrode channel sits on the palm side of the forearm, the other on the back. We chose those positions after comparing 28 pairs on public data. Watch the guided recording: our device samples both channels while a volunteer performs four gestures.",
        chinese="这是我们搭建的采集器。一路电极在前臂掌侧，另一路在背侧。我们比较公开数据中的 28 对位置后选定了这两个位置。请看引导采集视频：一名志愿者完成四种动作时，设备同步记录两路信号。",
    ),
    # 20
    SlideText(
        detail="散点是一窗，颜色是动作；沿点群中心、类内散布和分类边界依次读。LDA 假定各类共享协方差，估计每类中心后得到线性边界。屏上演示一折、两维 log RMS；正式分数来自两路各三特征、五次完整留轮测试。",
        english="Each dot is one window. Linear discriminant analysis learns a centre for each gesture and a shared pattern of spread. Together they give us straight decision boundaries. We draw two features here so you can see the errors. The reported score uses six features and rotates the held-out round through all five rounds.",
        chinese="每个点是一个窗口。线性判别分析学习每种手势的中心，并估计共同的类内散布，由此得到直线决策边界。图中用两个特征，方便看错分。正式分数使用六个特征，五轮依次各留出一次。",
    ),
    # 21
    SlideText(
        detail="先讲 85.8% 的分母是一人四动作的留轮窗口。对照两路静息波形，掌侧噪声更高；再比较通道消融，去掉掌侧后为 86.9%。这些发现共同支持改进接触的实验假设。要确认因果，应在同一人上改变贴放或接触条件后复测。",
        english="We reached 85.8 percent accuracy across held-out rounds for one volunteer. Wrist flexion was the hardest gesture. The palm-side channel had about eighteen times the resting amplitude of the other channel. Using the back channel alone gave 86.9 percent. That points to a specific follow-up: improve electrode contact and repeat the same test.",
        chinese="在同一名志愿者的留出轮次上，准确率为 85.8%，屈腕最难识别。掌侧通道的静息幅度约为另一路的十八倍。只用背侧通道，准确率为 86.9%。据此可以做一个具体的后续实验：改善电极接触，再重复同样的测试。",
    ),
    # 22
    SlideText(
        detail="先读代表 35 名 UCI 真人的系列：直接迁移与仅用本人一轮带标签训练相差约 11 个百分点；这 12 秒是四个动作各三秒的标注时间。再读设备系列和 S01 标记，交代一名实测、五个模拟样本。两组的平均值分别解读。",
        english="What happens when the person changes? For 35 public-data users, a model trained on other people averaged 78.4 percent accuracy. Training on one personal round reached 89.8 percent. That round is four gestures, three seconds each. The device series is a separate check: one measured user and five simulated profiles derived from that recording.",
        chinese="换一个人会怎样？在 35 名公开数据用户上，用他人数据训练的模型平均准确率为 78.4%；只用本人一轮训练时达到 89.8%。一轮为四个动作、每个三秒。设备系列是单独的流程检验，包含一名实测者和从其记录生成的五个模拟样本。",
    ),
    # 23
    SlideText(
        detail="从自制双通道设备切换到 UCI 八通道 API，指明现场上传的是哪一种输入。先让评委点击 Execute，再解释 JSON：50 是所有窗口数，31 是能用一致的已知标签评分的窗口数。只报屏幕实际返回的结果；页底的流水线用来说明相同模型如何交付。",
        english="This is our eight-channel gesture API. Please press Execute. Here are the results: 50 windows processed, and all 31 labelled windows classified correctly on this short clip. We also tested the container through a Kubernetes Service.",
        chinese="这是八通道手势 API。请点击 Execute。结果出来了：处理了 50 个窗口，这段短记录中的 31 个可评分窗口都判对了。我们也通过 Kubernetes Service 测过这个容器。",
    ),
    # 24
    SlideText(
        detail="两张主卡各对应尚未完成的证据：疲劳模型未超越时间基线，设备还缺独立新使用者验证。把它们与下面四项已完成目标区别开。这页只有九秒，只报两项边界，具体数值留到问答。",
        english="Two limits remain: the clock wins on fatigue, and we have tested our device on one person.",
        chinese="还有两项局限：预测疲劳时计时器表现更好，自制设备目前只在一人身上做过实测。",
    ),
    # 25
    SlideText(
        detail="学习曲线横轴是训练人数，纵轴是固定验证人群的手势 macro-F1。多次抽不同训练者得到的散点显示少人时结果波动大。顺着三条总结从训练人群讲到个人校准，最后回到疲劳实验为什么需要时长基线。",
        english="The biggest early gain came from training on more people. Personal calibration helped with new users. And the clock taught us to test every result against a meaningful baseline.",
        chinese="训练初期最大的提升来自加入更多使用者。个人校准有助于适应新用户。计时器的结果也提醒我们，要给每项结果找一个有意义的对照。",
    ),
    # 26
    SlideText(
        detail="结束页给出仓库、项目全览和自动化记录三个入口。先停在 Questions，等评委说完问题再点相应链接。问算法或结果时从项目全览调图；问部署时打开 Actions 记录。七秒内完成致谢，给问答留足两分钟。",
        english="Thank you. What would you like to ask?",
        chinese="谢谢大家。各位有什么想问的吗？",
    ),
]

# what to get across on each scene (Chinese key points for the speaker)
POINTS = {
    1: ["开口直接请大家想象第一次戴上传感器的人", "标题即问题：Can muscle signals reveal what a new user is doing?", "成员姓名留在屏幕上，不逐一念；范围：三个公开数据集 + 一台自制双通道设备"],
    2: ["大脑 → 运动神经元 → 肌纤维放电收缩", "第 2 步：每次放电是微小电脉冲，皮肤电极记录总和 = 表面肌电；右侧是真实前臂记录", "第 3 步：越用力信号越大，放松约 15 µV、握紧约 270 µV（约 18 倍）；用于假手、康复、手势控制"],
    3: ["概念页（示意，不是数据）：同一组肌肉在不同情况下表现不同", "哪个手势——用到的前臂肌肉不同；多大力——越用力信号越大", "第 2 步：多累——肩部疲劳后放电变慢；便宜设备——两个传感器代替八个"],
    4: ["四张卡变成四份数据：UCI 手势 36 人 8 通道；putEMG-Force 44 人；Zenodo 疲劳 13 人；自制设备 2 通道", "第 2 步：先按人划分，不按窗口：手势 22/7/7、指力 26/9/9；疲劳最终用交叉验证每人测一次；设备每次留出一轮"],
    5: ["社会价值：中风后握持助力、免接触操控、低成本假手、居家康复、预防劳损", "第 2 步：贡献是证据和开放工具，不是产品"],
    6: ["七个阶段：从原始记录到可复跑的模型", "第 2 步：做成一个 Python 包，绿色是公共模块（划分、特征、标准化、分类器、基线、带 SHA-256 的保存）", "第 3 步：后面的任务复用前面的：指力复用 6/7，疲劳加频率特征，设备复用手势代码"],
    7: ["标题 How the forest recognises a fist：沿着图讲验证参与者 18 的一个窗口——八路信号变成 24 个数（公式留在屏幕上，不念）", "第 2 步：每个数按 22 名训练者的均值和离散度缩放，防止泄漏", "第 3 步：100 棵树分别投票，98% 投给握拳 → 预测握拳"],
    8: ["手势·选择：只用 7 名验证者，12 个候选都在 0.78–0.83，模型差别小", "第 2 步：验证集定“未知”阈值 0.75", "第 3 步：贪心选通道：4 路 0.76、8 路 0.82、2 路 0.58；到这里才冻结"],
    9: ["冻结模型第一次见到测试者 09：逐窗口走同一条流水线，不到 1 毫秒", "两只手：真实动作与预测，与网页实验台一致——这是“模型演示”评分项"],
    10: ["7 名留出参与者：macro-F1 0.773 vs 多数类 0.049；先指高亮格：桡偏被判成伸腕 89 次（共用前臂肌肉）", "第 2 步：每人都优于基线，但差异大——难点在人", "第 3 步：方格图——每 100 个已知手势窗口约接受 59 个，接受部分 93.6% 正确，其余答“未知”请用户重做"],
    11: ["指力·训练：10 输出回归，26 人；特征除以本人开头 4 秒静息、取对数、标准化 → 72 个输入 → 随机森林", "第 2 步：最近 5 个窗口取平均"],
    12: ["标题即选择：Four seconds of rest improved force estimates；72 个候选只在副标题", "口播一个动作：每人先静息 4 秒，模型以本人静息信号为参照，验证误差 79.4 → 73.9", "第 2 步：再取最近 5 窗平均 71.7，冻结"],
    13: ["指力段第一张结果图：放大测试参与者 46（9 人中位）的一次按压；Measured / Predicted 直接标在线旁，圈出偏低的峰（约低 26%）", "第 2 步：测试 RMSE 73.2 vs 训练均值 83.5", "第 3 步：9 名测试者全部优于基线；要观众记住“跟得上时机，但峰值偏低”"],
    14: ["误差分析：逐传感器 R²——7–10 号 0.36–0.47，1–6 号低于 0.18；平均数掩盖了差异", "第 2 步：任务重构——静息/轻/重三档：回归后分档 0.376（回归向均值收缩），直接训练类别平衡森林 0.511，多数类 0.230"],
    15: ["疲劳·训练：3 类自评疲劳，四块肌肉，每 4 秒窗口 5 个特征；中位频率下降是疲劳信号", "第 2 步：减去本场开头 10 秒作个人基线 + 30 秒趋势 = 60 个输入；这里下降约 18 Hz", "第 3 步：类别平衡逻辑回归 → 3 个概率 → 按时间取累计最大（这些运动试验中记录的自评从未下降）"],
    16: ["疲劳·选择：8 训练 / 3 验证，9 个候选（3 种输入 × 3 个模型），四路肌电下逻辑回归最好", "第 2 步：嵌套 4 折交叉验证：每人测一次，每折内重做选型"],
    17: ["先亮总体对照（13 人，macro-F1）：只看运动时长 0.526 &gt; 四路肌电 0.496（第二版由 0.388 提升而来）——如实报告负面结果", "第 2 步：单场为何不同：参与者 10 后半场报告疲劳，肌电抓到了，计时模型始终没判出“疲劳”；平均下来仍是计时更好"],
    18: ["与第 17 页连讲。记住一个数：过渡期召回率 22%；指混淆矩阵：受试者报告“开始累”时，模型常已判为“累”（约一半）", "第 2 步：逐人只有 4/13 人肌电胜过时长，因为这些试验里疲劳随时间上升；下一轮加入休息与恢复阶段，让时长与疲劳分开"],
    19: ["自制设备：ESP32-S3 + ADS1292R，2 通道 2000 Hz；播放视频", "第 2 步：28 种两电极组合最好 89.8%、最差 77%；上位机引导采集"],
    20: ["5 轮 × 4 个动作，每点一个窗口，前 4 轮训练", "第 2 步：LDA：每类一个均值 + 共享协方差 → 直线边界，毫秒级训练", "第 3 步：第 5 轮测试，红圈是错判；2 特征 70%，6 特征 85.8%"],
    21: ["一名组员（唯一实测用户）、干电极、四类 85.8%", "第 2 步：掌侧噪声 18 倍并混入心电；只用背侧 86.9%", "第 3 步：瓶颈在电极，不在模型"],
    22: ["35 名 UCI 受试者同两位置：不校准 78.4% → 12 秒校准约 90%（域偏移）", "第 2 步：本设备 6 人队列 = 1 名实测（S01，黄色菱形）+ 5 名仿真（必须说 simulated）：不校准 52%、S01 45%；校准一轮后 90%、84%；建议：先校准"],
    23: ["课前启动容器，打开 /docs，展开 POST /gesture/predict-file，点击 Try it out，预选 uci_p09_rest_fist.txt。", "现场 0–10 秒打开已选好文件的 Swagger 并请评委点 Execute；10–30 秒解释 50 个窗和 31 个可评分窗；30–40 秒回到第 23 页点明部署。", "接口等待超过 10 秒时切到预开的网页实验台模拟，请评委从静息切至握拳，说明模板输入、浏览器推理；改报屏幕实际输出。"],
    24: ["上排两张大卡只讲两项部分完成——疲劳模型仍低于时间基线（柱图），设备目前完成单人实测 85.8%；下排四项已完成仅作备查，不念"],
    25: ["多采人比多调参有效", "按人归一化 / 校准最便宜", "选对基线会改变结论"],
    26: ["全部开放；致谢，进入提问", "三个胶囊可点击：GitHub 仓库、网页实验台（项目全览）、GitHub Actions；提问时打开「项目全览」，按主题或搜索关键词调出对应图表、报告章节与代码"],
}


def deck():
    """Scenes in order: (chapter, steps, auto seconds, transition, title, English notes)."""
    js = (WEB / "js" / "present-deck.js").read_text("utf-8")
    out = []
    for m in re.finditer(r'register\(\{chapter: "([^"]+)", steps: (\d+), auto: \[([^\]]*)\],(?: in: \{type: "(\w+)")?', js):
        body = js[m.end():]
        notes_m = re.search(r"notes: \[(.*?)\],\s*\n\s*html:", body, re.S)
        notes = [json.loads('"' + n + '"') for n in re.findall(r'"((?:[^"\\]|\\.)*)"', notes_m.group(1))] if notes_m else []
        h1 = re.search(r"<h1[^>]*>(.*?)</h1>", body, re.S)
        title = re.sub(r"<[^>]+>|\$\{[^}]*\}", " ", h1.group(1)) if h1 else m.group(1)
        out.append({"chapter": m.group(1), "steps": int(m.group(2)), "auto": [int(v) for v in m.group(3).split(",") if v.strip()],
                    "in": m.group(4) or "glide", "title": re.sub(r"\s+", " ", title).strip(), "notes": notes})
    return out


def speaker_of(n: int) -> int:
    return next(s for s, speaker in SPEAKERS.items() if n in speaker[1])


def mmss(sec: float) -> str:
    return f"{int(sec // 60)}:{int(round(sec % 60)):02d}"


def build_html(scenes) -> str:
    offset, pages = 0, []
    elapsed = 0
    rows = []
    for key, (name, numbers, role, questions, color) in SPEAKERS.items():
        seconds = sum(PAGE_SECONDS[n - 1] for n in numbers)
        rows.append(f"<tr><td><b style='color:{color}'>{key} 号 · {name}</b></td><td>{numbers.start}–{numbers.stop - 1}</td>"
                    f"<td>{role}</td><td>{mmss(elapsed)}–{mmss(elapsed + seconds)}</td><td>{mmss(seconds)}</td>"
                    f"<td>{questions}</td></tr>")
        elapsed += seconds + (HANDOVER_SECONDS if key < len(SPEAKERS) else 0)
    overview = "".join(rows)
    marks = {n: [r[0] for r in RUBRIC if n in r[2]] for n in range(1, len(scenes) + 1)}
    TR = {"glide": "上下滑入", "pan": "横移", "morph": "卡片形变", "dive": "镜头推近", "pullback": "镜头拉远", "wipe": "章节色带擦除", "iris": "圆形展开"}
    rubric = "".join(f"<tr><td><b>{a}</b><br><small>{b}</small></td><td>4</td><td>{'、'.join(map(str, c))}</td></tr>" for a, b, c in RUBRIC)
    mlops = "".join(f"<tr><td>{item}</td><td>{pages}</td><td>{evidence}</td></tr>" for item, pages, evidence in MLOPS)
    for n, sc in enumerate(scenes, 1):
        offset += sc["steps"]
        img = (OUT / f"step_{offset:02d}.png").as_uri()
        sp = speaker_of(n)
        name, _, _, _, color = SPEAKERS[sp]
        notes = f"<li>{html.escape(SCRIPT[n - 1])}</li>"
        points = "".join(f"<li>{p}</li>" for p in POINTS.get(n, []))
        hand = f"<div class='hand'>交接 · {HANDOVER[n]}</div>" if n in HANDOVER else ""
        nw = len(SCRIPT[n - 1].split())
        tags = "".join(f"<span class='rb'>{m}</span>" for m in marks[n])
        trans = "开场" if n == 1 else TR.get(sc["in"], sc["in"])
        pages.append(f"""
        <section class="page">
          <header><span class="no">第 {n} 页 · {SHORT[n - 1]}</span><span class="sp" style="background:{color}">{sp} 号 · {name}</span>
            <span class="ch">{sc['chapter']}</span><h2>{html.escape(sc['title'])}</h2></header>
          <div class="body">
            <div class="left"><img src="{img}"><div class="meta">
              <span>按键 <b>{sc['steps']}</b> 次</span><span>排练时长 <b>{mmss(PAGE_SECONDS[n - 1])}</b></span><span>讲稿 <b>{nw}</b> 词</span><span>进入方式 <b>{trans}</b></span>
              <span>跳转 <code>present.html#{n}.1</code></span></div><div class='tags'>{tags}</div>{hand}</div>
            <div class="right"><h3>看图提示（按需选讲）</h3><ul class="pts">{points}</ul>
              <h3>现场英文讲稿</h3><ol class="notes">{notes}</ol></div>
          </div>
        </section>""")
    css = """
    @page{size:A4 landscape;margin:12mm 13mm}
    body{font-family:"Microsoft YaHei","Segoe UI",sans-serif;color:#1f2933;margin:0;font-size:10.5pt}
    .page{break-after:page;height:183mm;display:flex;flex-direction:column}
    .cover h1{font-size:28pt;color:#0f766e;margin:4mm 0 2mm}.cover p{color:#475569}
    table{border-collapse:collapse;width:100%;margin:5mm 0;font-size:10pt}
    th,td{border:.6pt solid #cbd5e1;padding:3mm 3.5mm;text-align:left;vertical-align:top}th{background:#e6f2f1;color:#134e4a}
    .keys{display:grid;grid-template-columns:repeat(4,1fr);gap:3mm;margin-top:4mm}
    .keys div{border:.6pt solid #cbd5e1;border-radius:3mm;padding:2.5mm 3mm;font-size:9.5pt}.keys b{display:block;color:#0f766e;font-size:11pt}
    header{display:flex;align-items:center;gap:3mm;border-bottom:1.2pt solid #0f766e;padding-bottom:2mm;margin-bottom:3mm}
    header h2{font-size:15pt;margin:0 0 0 2mm}
    .no{font:700 14pt Georgia;color:#0f766e}.sp{color:#fff;border-radius:2mm;padding:1mm 3mm;font-weight:700;font-size:10pt}
    .ch{font:9pt Consolas,monospace;letter-spacing:.15em;color:#64748b}
    .body{display:grid;grid-template-columns:1.6fr 1fr;gap:6mm;flex:1;min-height:0}
    .left img{width:100%;border-radius:2mm;border:.6pt solid #cbd5e1}
    .meta{display:flex;flex-wrap:wrap;gap:2mm 5mm;margin-top:2.5mm;font-size:9.5pt;color:#475569}.meta b{color:#0f172a}
    code{font:8.5pt Consolas,monospace;background:#f1f5f9;padding:0 1mm;border-radius:1mm}
    .hand{margin-top:3mm;padding:2.5mm 3.5mm;border-left:3pt solid #f59e0b;background:#fff7e6;font-size:10pt}
    h3{font-size:11pt;color:#134e4a;margin:0 0 1.5mm}
    .pts{margin:0 0 4mm;padding-left:5mm}.pts li{margin-bottom:1.5mm;line-height:1.5}
    .notes{margin:0;padding-left:0;list-style:none;font-size:8.8pt;color:#334155;line-height:1.45}
    .notes li{margin-bottom:2mm}
    .tags{margin-top:2mm}.rb{display:inline-block;font-size:8.5pt;background:#ecfdf5;color:#065f46;border:.6pt solid #a7f3d0;border-radius:2mm;padding:.4mm 2mm;margin:0 1.5mm 1.5mm 0}
    .doc h2{font-size:16pt;color:#0f766e;margin:0 0 2mm}.doc h3{margin-top:3mm}.doc td{padding:1.8mm 2.5mm;font-size:9.2pt}.doc ul{margin:0;padding-left:4mm}
    .doc p,.doc li{line-height:1.5}.doc td:nth-child(2){white-space:nowrap}.brief td:nth-child(2){white-space:normal;line-height:1.6}
    .cover td{padding:1.6mm 3mm}.cover table{margin:3mm 0}.cover .keys{margin-top:2mm}.two{display:grid;grid-template-columns:1fr 1fr;gap:6mm}.warn{border-left:3pt solid #b91c1c;background:#fef2f2;padding:2mm 3.5mm;font-size:9.5pt}.notes .k{display:inline-block;font:8pt Consolas,monospace;color:#0f766e;margin-right:2mm}
    """
    cover = f"""
    <section class="page cover"><h1>EMGInsight · 六人演讲排练指南</h1>
      <p>26 个演示页面，按六个连续章节交接。5 号 Ma Mingyang 主讲原创设备、实测与校准；6 号 Han Yuchen 从第 23 页开始，用 70 秒带评委运行示例并收尾。项目开发贡献见报告附录 B。</p>
      <table><tr><th>讲者</th><th>演示页</th><th>内容</th><th>上台时间</th><th>用时</th><th>问答优先接题</th></tr>{overview}</table>
      <p><b>总时长 {mmss(elapsed)}</b>　页面讲解与操作 {mmss(sum(PAGE_SECONDS))}（含第 23 页的 40 秒），5 次交接各 5 秒。距离 13:00 还留 {LIMIT_SECONDS - elapsed} 秒。之后另有 2:00 问答。</p>
      <div class="keys"><div><b>→ / 空格</b>推进当前页的动画</div><div><b>F</b>全屏</div><div><b>C</b>按实际页码跳转</div><div><b>手动播放</b>本指南给出现场节奏</div></div>
      <p>右下角计数包含动画步数。逐页讲稿以“第 1–26 页”为准。按 N 可查看网页的扩展备注；本指南另附较短的现场英文稿。翻到每段最后一页，读橙色交接句并递交翻页笔。</p>
    </section>"""
    course = f"""
    <section class="page doc"><h2>课程要求与展示证据</h2>
      <p>项目展示与 demo 共 13 分钟，问答 2 分钟。老师要求所有成员参与，本组安排六人各有发言。总评技术 50、展示 20、报告 30。报告 12 月 7 日 23:59 前每组提交一份。</p>
      <div class="two"><div><h3>展示五项各 4 分</h3><table><tr><th>评分项与判断依据</th><th>分</th><th>演示页</th></tr>{rubric}</table>
      <p>第 9 页让观众读懂测试者回放，第 19 页展示原创采集设备，第 23 页请评委实际触发推理。介绍外部数据时说出数据集名称；第 21–22 页交代实测者和模拟样本的各自来源。</p></div>
      <div><h3>六项工程要求</h3><table><tr><th>要求</th><th>位置</th><th>证据</th></tr>{mlops}</table></div></div></section>
    <section class="page doc"><h2>现场操作与排练</h2><div class="two"><div>
      <h3>开场前准备 · Ma Mingyang；台上操作 · Han Yuchen</h3><p>在项目根目录提前构建并启动服务。浏览器分别打开演示页、Swagger 和网页实验台的“模拟”视图。</p>
      <p><code>docker build -f deploy/api/Dockerfile -t emginsight-api .</code></p>
      <p><code>docker run --rm -p 8000:8000 emginsight-api</code></p>
      <p>访问 <code>http://localhost:8000/docs</code>，检查 <code>/health</code> 中 gesture 与 fatigue 均为 true。展开 <code>POST /gesture/predict-file</code>，选 Try it out，预选 <code>deploy/api/examples/uci_p09_rest_fist.txt</code>。</p>
      <h3>第 23 页 · Han Yuchen · 40 秒含操作</h3><p>邀请评委点击 Execute。先指出服务刚返回 50 个窗口，再指出其中 31 个可评分窗的六类预测均正确。整套跨人六类准确率为 77.61%。说清测试样例与总体结果的分母。</p></div>
      <div><h3>切换备用演示</h3><p>等待响应超过 10 秒即切换到预开的模拟页，请评委选择握拳。说：“Please choose a gesture. The browser creates a template signal and runs the trained forest on it.” 指出当下的预测。第 23 页的示例 JSON 只用于讲解。</p>
      <h3>三个计时点</h3><p>4:45 开始指力，8:35 进入原创设备，11:15 切到现场推理。超时时，第 14 页只讲分档提升，第 20 页只讲按轮留出，第 25 页只保留最强基线的教训。</p>
      <h3>问答 2 分钟</h3><p>由首页“问答优先接题”对应的成员先答：一句结论、一条证据；其他成员按需要补充。Han Yuchen 引入问答。手势交 Gao Ruiyan，指力交 Wei Xin，疲劳交 Li Ji，硬件交 Ma Mingyang，复现与部署可由 Li Ji 补充。</p></div></div></section>
    <section class="page doc"><h2>交接与现场提示</h2><table>
      <tr><th>时刻</th><th>交接页</th><th>谁交给谁</th><th>英文交接句</th></tr>
      {"".join(f"<tr><td>{mmss(sum(PAGE_SECONDS[:p]) + i * HANDOVER_SECONDS)}</td><td>第 {p} 页后</td><td>{SPEAKERS[i+1][0]} → {SPEAKERS[i+2][0]}</td><td>{cue}</td></tr>" for i, (p, cue) in enumerate(HANDOVER.items()))}</table>
      <h3>核心展示 · Ma Mingyang</h3><p>第 19–22 页展示实物、双电极、实测结果与校准。第 22 页讲完后交给 Han Yuchen。</p><h3>轻量结尾 · Han Yuchen</h3><p>第 23 页请评委点击 Execute，指出本次的预测结果；第 24–26 页简述局限、总结、致谢。四页共 70 秒。</p>
      <h3>结果的三个限定</h3><p>手势的 93.6% 只针对被接受的已知窗口；疲劳的 0.496 低于时长基线 0.526；自制硬件 85.8% 来自一名真实使用者跨轮测试。提到部署时说明已在 Kubernetes 的 kind 测试集群验证。</p>
    </section>"""
    return f"<!doctype html><html lang='zh-CN'><meta charset='utf-8'><title>EMGInsight PPT guide</title><style>{css}</style><body>{cover}{course}{''.join(pages)}</body></html>"


def main() -> int:
    scenes = deck()
    assert len(scenes) == len(POINTS), f"{len(scenes)} scenes but {len(POINTS)} key-point entries"
    assert len(scenes) == len(SCRIPT) == len(PAGE_SECONDS) == 26
    assert [n for _, numbers, _, _, _ in SPEAKERS.values() for n in numbers] == list(range(1, 27))
    assert sum(PAGE_SECONDS) + HANDOVER_SECONDS * len(HANDOVER) <= LIMIT_SECONDS
    missing = [p for p in OUT.glob("step_*.png")]
    if len(missing) < sum(s["steps"] for s in scenes):
        raise SystemExit("run present_pdf.py first (screenshots missing)")
    tmp = Path(tempfile.mkdtemp(prefix="guide_"))
    try:
        src = tmp / "guide.html"
        src.write_text(build_html(scenes), "utf-8")
        out = tmp / "guide.pdf"
        subprocess.run([browser(), "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={tmp / 'p'}",
                        "--no-pdf-header-footer", "--virtual-time-budget=5000", f"--print-to-pdf={out}", src.as_uri()],
                       check=True, capture_output=True, timeout=180)
        end, last = time.time() + 120, -1
        while time.time() < end:
            size = out.stat().st_size if out.exists() else -1
            if size > 0 and size == last:
                break
            last = size
            time.sleep(0.8)
        shutil.copyfile(out, PDF)
    finally:
        time.sleep(1)
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"{PDF.relative_to(ROOT)} ({PDF.stat().st_size / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
