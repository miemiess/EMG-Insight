"""Speaker guide for the presentation mode: docs/PPT_guide.pdf.

Two pages per scene. Content page: final-step screenshot, the eyebrow and title with a Chinese
translation, every on-screen element by position (exact on-screen text, what it is, where the
data comes from) and what appears at each key press. Speaking page: speaker, timing, how to
explain it, the machine-learning concepts it shows, and the English script with a
sentence-by-sentence Chinese translation.
Front pages: timing, course rubric, an assessment of the machine-learning content, and
on-stage operations. Scene order and titles come from js/present-deck.js; screenshots come
from present_pdf.py, so run that first.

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
    6: ("Han Yuchen", range(23, 27), "轻量收尾 · 复现一次预测、总结与致谢", "引入问答并邀请对应讲者回答", "#965043"),
}
PAGE_SECONDS = [18, 24, 18, 28, 24, 28, 35, 35, 20, 45, 28, 21, 32, 34,
                30, 19, 29, 27, 35, 35, 45, 40, 40, 9, 14, 7]
HANDOVER = {
    6: ("Ruiyan will show how we recognise a gesture.", "接下来请 Ruiyan 展示我们怎样识别手势。"),
    10: ("Xin will show how we estimate force.", "接下来请 Xin 介绍我们怎样估计指力。"),
    14: ("Ji will explain how we tested fatigue.", "接下来请 Ji 介绍我们怎样评估疲劳预测。"),
    18: ("Mingyang will show the device we built and what we measured.", "接下来请 Mingyang 展示自制设备和实测结果。"),
    22: ("Yuchen will show how to reproduce one prediction and close with our findings.", "最后请 Yuchen 演示怎样复现一次预测，并总结我们的发现。"),
}
HANDOVER_SECONDS = 5
LIMIT_SECONDS = 13 * 60
MAX_WPM = 150  # spoken English above this rate is hard to follow for a mixed audience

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
# end-to-end ML project requirements from the course email: (item, where, evidence)
MLOPS = [
    ("a · 问题与用例", "1、5", "新用户第一次戴上设备进行握持训练。"),
    ("b · 数据与特征", "4、6、7、11、15", "剔除断点与混合标签窗，提取时域与频域特征。"),
    ("c · 开发与评估", "6、8、12、16、23", "固定划分、验证选型、留出用户评估、模型卡与文件哈希。"),
    ("d · 模型打包", "23、26", "FastAPI 接收原始文件；Dockerfile 固定推理环境；镜像自带演示页 /demo。"),
    ("e · 模型部署", "23", "在 kind 测试集群部署双副本，经 Kubernetes Service 调用模型。"),
    ("f · CI/CD", "23", "GitHub Actions 跑测试、构建与冒烟测试、发布镜像、验证部署。"),
]

# machine-learning content of the talk: (concept, scenes, how it is shown, assessment)
ML_COVERAGE = [
    ("问题类型：分类 / 回归 / 等级", "3、11、14", "第 3 页把三个任务分别对应到分类、回归、三级评分", "已展示"),
    ("按人划分与数据泄漏", "4、6、7", "点阵图按人着色；标准化统计量只来自训练者", "已展示；讲稿补“随机拆窗为何泄漏”"),
    ("特征工程（时域 + 频域）", "7、11、15", "RMS / MAV / WL 逐通道计算；中位频率随疲劳下降", "已展示"),
    ("模型原理", "7、15、20", "随机森林逐树投票、逻辑回归输出概率、LDA 判别公式", "已展示；讲稿补“森林平均降低方差”“LDA 参数少适合小数据”"),
    ("超参数调优与验证选型", "8、12、16", "12 / 72 / 9 个候选只在验证者上比较", "原来只说候选数量 → 讲稿补具体超参数"),
    ("评估指标", "10、13、14、18", "macro-F1、RMSE、R²、召回率、混淆矩阵", "原来只报数值 → 讲稿各补一句定义"),
    ("基线对照", "10、13、17", "多数类、训练均值、运动时长三种基线", "已展示，是本组最强的一点"),
    ("交叉验证", "16、20", "嵌套 4 折（每人测一次）；设备留一轮", "已展示"),
    ("误差分析与任务重构", "10、14、18、21", "定位错误格子、逐传感器 R²、回归改三档分类、通道消融", "已展示"),
    ("拒识与覆盖率取舍", "8、10", "阈值扫描与 100 格图", "已展示"),
    ("域偏移与个人校准", "12、22、25", "静息归一化、12 秒校准", "已展示；讲稿点名“域偏移”"),
    ("学习曲线 / 数据量", "25", "1 → 22 名训练者的 macro-F1", "已展示（只在结论页口述）"),
    ("模型交付与监控", "23、26", "Docker、FastAPI、CI/CD、Kubernetes、/metrics；浏览器内用同一模型文件实时推理并与 API 逐窗比对", "已展示"),
]
# not on the slides; prepared one-line answers for questions (English, Chinese)
ML_QA = [
    ("为什么不用深度学习？",
     "With 22 training people, the learning curve shows that more people helps far more than a bigger model, and our models train in seconds and run in under a millisecond per window.",
     "只有 22 名训练者时，学习曲线显示增加人数远比换更大的模型有效；我们的模型几秒训练完，每窗推理不到一毫秒。"),
    ("有没有过拟合？",
     "We never chose anything on test people; the drop from 0.822 on validation to 0.773 on test is the honest cost of meeting new people.",
     "我们从不在测试者上做任何选择；从验证 0.822 到测试 0.773 的下降，就是遇到新人的真实代价。"),
    ("哪些特征最重要？",
     "We answered this per channel rather than per feature: greedy selection keeps most of the score with four channels and loses a lot with two.",
     "我们按通道而不是按单个特征回答：贪心选择显示 4 个通道保留了大部分分数，2 个通道明显下降。"),
    ("结果稳定吗？",
     "We report every held-out person separately, and for fatigue every person is tested once through cross-validation, so the spread is visible on the slides.",
     "每名留出者都单独报告；疲劳通过交叉验证让每人都被测试一次，所以幻灯片上能直接看到人与人的差异。"),
]


@dataclass(frozen=True)
class SlideText:
    detail: str   # how to explain the scene (Chinese, for the speaker)
    english: str  # what to say on stage
    chinese: str  # sentence-by-sentence translation of the English script


SLIDE_TEXT = [
    # 1
    SlideText(
        detail="标题里最重要的词是 new user。以初次佩戴辅助设备的人伸手握杯为例，让听众先判断研究是否关心换人后的表现。最后一句点明全场的评估原则：所有分数都来自模型没见过的人。",
        english="Imagine using an assistive hand to pick up a cup for the first time. Could it recognise your grip if it had only seen other people practise? That is our question, so every score we show comes from people the model never saw.",
        chinese="想象你第一次用辅助手拿起杯子。如果它之前只见过别人练习，它能认出你的抓握吗？这正是我们的问题，所以我们展示的每个分数都来自模型从未见过的人。",
    ),
    # 2
    SlideText(
        detail="从示意图沿神经、肌肉、电极读到右侧真实波形。让观众找出握拳开始时振幅增大的位置。这个例子说明皮肤表面能测到有用信息；同一幅度仍可能来自不同肌肉组合，所以后面要比较多个通道和特征。",
        english="Look at the trace on the right. The signal is small at rest, then rises in bursts as the hand closes. Electrodes on the skin pick up the summed electrical activity of nearby muscle fibres. Clenching makes it about eighteen times larger, and that change is what our models learn from.",
        chinese="看右边的波形。静息时信号很小，手握紧时出现一阵阵更大的波动。皮肤上的电极记录附近肌纤维电活动的总和。握紧时信号约大十八倍，模型正是从这种变化中学习。",
    ),
    # 3
    SlideText(
        detail="这页的波形是示意图。依次把动作、用力、疲劳与它们的标签配对，并说出对应的机器学习问题类型：类别 → 分类，数值 → 回归，自评等级 → 三级分类。低成本设备的卡片提出另一层问题：通道减少后，空间信息还剩多少。",
        english="A gesture is a category, so this is classification. Force is a number, so this is regression. Fatigue here is a rating the person gives, a three-level classification. Our device adds a fourth question: what can two electrodes still tell us?",
        chinese="手势是类别，所以是分类问题。指力是数值，所以是回归问题。这里的疲劳是本人给出的评分，是三级分类。自制设备再加一个问题：只用两个电极，还能告诉我们什么？",
    ),
    # 4
    SlideText(
        detail="先横读四张数据卡，再看按人分组的点阵。重点解释泄漏：手势相邻窗口重叠一半，随机拆窗会让训练和测试看到相同采样点，分数虚高。自制设备只采了一人，因此评估单位改为轮次。",
        english="We have gesture labels from 36 people, force readings from 44 and fatigue ratings from 13. Neighbouring windows share half their samples, so a random window split would leak the same person into training and test. We therefore split by person before cutting windows. For our device, we recorded one person and held out whole rounds.",
        chinese="手势数据有 36 人，指力数据有 44 人，疲劳评分有 13 人。相邻窗口共享一半采样点，按窗口随机划分会让同一个人同时出现在训练和测试中，造成数据泄漏。因此我们先按人划分，再切窗口。自制设备只记录了一人，我们按整轮留出做测试。",
    ),
    # 5
    SlideText(
        detail="从社会价值卡片选一个完整场景：居家练习握杯时，动作给出意图，力提供用力反馈。用这两个可测量的输出解释受益者为什么在意跨人泛化。研究对象、标签和观察期尚不能证明患者康复效果。",
        english="Think of someone practising a grip at home. Recognising the gesture could help an assistive hand respond. Estimating force could tell the user how hard they squeezed. We tested those signals; a patient study would still be needed to show a rehabilitation benefit.",
        chinese="想一想在家练习抓握的人。识别手势可以帮助辅助手作出响应。估计指力可以告诉使用者握得有多用力。我们检验的是这些信号；要证明康复效果，还需要患者研究。",
    ),
    # 6
    SlideText(
        detail="沿流程图先找输入质量检查，再看划分、特征、拟合、选型、评估与交付。用一个坏窗口解释为什么清洗会改变训练标签；强调标准化也是“拟合”，统计量只能来自训练者。下方模块复用图说明三项任务共享工程步骤。",
        english="Every task runs through the same seven steps. A window that starts as a fist and ends as another gesture has no single label, so we drop it. Scaling statistics are learned on training people only. We fit on training people, choose settings on validation people, and compare with a baseline on held-out people.",
        chinese="每个任务都经过同样的七个步骤。一个窗口如果从握拳开始、以另一个动作结束，就没有唯一标签，我们将其剔除。标准化所用的统计量只从训练者学习。我们在训练者上拟合，在验证者上选配置，最后在留出者上与基线比较。",
    ),
    # 7
    SlideText(
        detail="先让观众看懂输入表：八行是电极，三列是 RMS、MAV 和 WL，前两列描述幅度，第三列累计相邻采样点的变化。再沿高亮路径读树的阈值判断。点出随机森林的原理：每棵树用不同的随机样本训练，平均后方差更小；示例的高握拳分数只描述这个窗口。",
        english="Follow one window through the model. Eight electrodes give three features each: two measure signal size, the third measures how much the waveform changes. We standardise these 24 values with the mean and spread of the training people. Each tree splits on feature thresholds and is trained on a different random sample, so averaging a hundred trees reduces variance. Here 98 percent of the trees vote for a fist.",
        chinese="跟着一个窗口走一遍模型。八个电极各产生三个特征：两个衡量信号幅度，第三个衡量波形变化。我们用训练者的均值和离散度把这 24 个值标准化。每棵树按特征阈值分裂，并在不同的随机样本上训练，因此平均一百棵树能降低方差。这里 98% 的树投给了握拳。",
    ),
    # 8
    SlideText(
        detail="这是“超参数调优”评分点，要说出具体调了什么：逻辑回归的 L2 强度 0.001 / 0.01、kNN 的 5 / 15 个近邻、森林的 20 / 100 棵树，各配两组特征。左图每点一个候选；右上阈值扫描说明覆盖率与准确率的取舍；右下贪心选通道。0.82 是验证分数，下一页的 0.773 才是测试分数。",
        english="Here we tune hyperparameters on seven validation people only. We tried two regularisation strengths for logistic regression, five or fifteen neighbours for kNN, and twenty or a hundred trees, each with and without the waveform-length feature. All twelve scored between 0.785 and 0.822, and the hundred-tree forest won. On the same people we set the unknown threshold at 0.75 and ranked channels greedily.",
        chinese="这里只用七名验证者调超参数。我们试了逻辑回归的两种正则化强度、kNN 的 5 或 15 个近邻、森林的 20 或 100 棵树，每种都比较有无波形长度特征。十二个候选都在 0.785 到 0.822 之间，100 棵树的森林最好。我们还在同一批人上把“未知”阈值定为 0.75，并用贪心法给通道排序。",
    ),
    # 9
    SlideText(
        detail="两只手分别显示记录中的标签与冻结模型预测。沿时间轴看动作改变时两侧是否一致；每移动一窗，复用训练时确定的特征、缩放和模型参数。图中耗时只是计算时间，不含收齐一窗信号的 200 ms。单段回放解释预测怎样生成，全体测试者的统计见下一页。",
        english="Now the model is frozen and meets participant nine for the first time. One hand shows the recorded label, the other shows the prediction. Computing each prediction takes under a millisecond. The next page shows how often this works across users.",
        chinese="现在模型已冻结，第一次遇到参与者 09。一只手显示记录的标签，另一只显示预测。每次预测的计算不到一毫秒。下一页看它在不同用户上总体表现如何。",
    ),
    # 10
    SlideText(
        detail="先用一句话定义 macro-F1：每个手势分别算精确率和召回率的调和平均，再对六类取平均，所以少见手势与常见手势权重相同。读混淆矩阵时先找真实桡偏这一行，再找被预测为伸腕的 89 窗。最后用 100 格图说明总体分、可回答窗口的比例、接受后的正确率分别使用不同分母。",
        english="Macro-F1 balances precision and recall for each gesture and then averages the six, so rare gestures count as much as common ones. On seven unseen users we scored 0.773; always predicting rest scored 0.049. The highlighted cell shows 89 radial-deviation windows read as wrist extension, because these movements can activate similar forearm muscles. Now the grid: of every hundred known windows, we accept about 59. About 94 percent of those are correct; the rest get “unknown”, and the user can repeat the gesture.",
        chinese="宏平均 F1 对每个手势平衡精确率与召回率，再对六类取平均，因此少见手势和常见手势同样重要。在七名未见过的用户上得分 0.773，总猜静息只有 0.049。高亮格中有 89 个桡偏窗口被判成伸腕，因为这两个动作可能激活相似的前臂肌肉。再看方格：每一百个已知窗口约接受 59 个。被接受的窗口约 94% 判对；其余输出“未知”，用户可以重做动作。",
    ),
    # 11
    SlideText(
        detail="说明任务类型变了：同一时间窗对应十个连续目标，是多输出回归。输入是 24 路肌电的特征，参考答案是力传感器的实测读数。最初四秒建立个人静息参考；平滑只用当前和过去的窗口，避免用到未来信息。读图时把输入肌电与监督用的力区分开。",
        english="Now the target is a number for each of ten force sensors, so this is multi-output regression. One 200-millisecond window of 24 channels becomes 72 features, divided by the person's own rest level and log-scaled. A regression forest averages the force values stored in its leaves. We then average the last five windows, using only the past.",
        chinese="现在的目标是十个力传感器各一个数值，所以这是多输出回归。一个 200 毫秒、24 通道的窗口变成 72 个特征，先除以本人的静息水平再取对数。回归森林汇总叶节点中保存的力值。最后对最近五个窗口取平均，只用过去的数据。",
    ),
    # 12
    SlideText(
        detail="72 个候选包括岭回归（α = 1 / 10 / 100）和随机森林（100 棵树），并比较三种特征尺度和三种平滑。从误差最高的原尺度向静息校准、五窗平滑依次读，纵轴 RMSE 越低越好。按本人静息作参考能部分抵消不同人电极增益的差异，这是对“人与人差异”的第一种处理。",
        english="We compared 72 candidates on nine validation people, including ridge regression and forests. Four seconds of rest gave each person a reference level and cut the error from about 79 to 74. Averaging the last five predictions took it to about 72.",
        chinese="我们在九名验证者上比较了 72 个候选，包括岭回归和随机森林。四秒静息为每个人提供参考水平，把误差从约 79 降到 74。再平均最近五个预测，误差降到约 72。",
    ),
    # 13
    SlideText(
        detail="沿一次按压的横轴从起力读到峰顶，对比实测和预测曲线。一句话解释 RMSE：误差先平方再平均，大误差被放大。总体 RMSE 与训练均值基线同单位，可比较误差大小。峰值低估是失效形式，不能仅凭图形相似就说绝对力值准确。",
        english="Both curves rise when the person starts pressing, but the model undershoots the peak. RMSE squares each error, so large misses count more. Across nine held-out users, RMSE fell from 83.5 for always predicting the training mean to 73.2. All nine beat that baseline, so the model tracks timing better than size.",
        chinese="开始按压时两条曲线都上升，但模型低估了峰值。RMSE 先把误差平方，所以大误差影响更大。在九名留出用户上，RMSE 从总猜训练均值的 83.5 降到 73.2。九人都优于这个基线，说明模型抓时机比抓幅度更好。",
    ),
    # 14
    SlideText(
        detail="先定义 R²：被解释的方差比例，0 等于总猜均值。比较各传感器的 R²，看哪些目标能被跟踪；再看三档结果。回归会向均值收缩，小误差若落在阈值两侧也会错档；直接用静息、轻、重作标签并做类别平衡，改变了学习目标。分档评分和前页连续误差不能直接互比。",
        english="R squared is the share of each sensor's variation we explain; zero means no better than the mean. Sensors seven to ten reached about 0.4, while the others stayed below 0.2. Regression also shrinks towards the mean, so it rarely reaches heavy force. We reframed the task as three levels and trained a class-balanced forest directly: macro-F1 rose from 0.376 to 0.511.",
        chinese="R² 是每个传感器的变化中被解释的比例，0 表示不比总猜均值好。第七到第十路约为 0.4，其余低于 0.2。回归还会向均值收缩，所以很少预测到重力档。我们把任务改成三档，直接训练类别平衡的森林：宏平均 F1 从 0.376 升到 0.511。",
    ),
    # 15
    SlideText(
        detail="沿同一运动试验的时序图读：每点对应四秒窗，中位频率是把频谱功率分成两半的频率。四肌各提五个量，再描述近期水平、与起点的差值和变化趋势，共 60 个输入，全部只用过去的数据。三级标签来自本人自评；本协议只允许预测维持或上升，这是把领域知识写进模型的约束。",
        english="Each dot covers four seconds. Median frequency splits the signal's power in half, and it drops as muscle fibres tire. For four muscles we track recent levels, change from the first ten seconds, and the trend, giving 60 inputs. A class-balanced logistic regression turns them into three probabilities, and the predicted level is never allowed to go down.",
        chinese="每个点覆盖四秒。中位频率把信号功率分成两半，肌纤维疲劳时它会下降。对四块肌肉，我们跟踪近期水平、相对前十秒的变化和趋势，共 60 个输入。类别平衡的逻辑回归把它们变成三个概率，并且预测的等级不允许下降。",
    ),
    # 16
    SlideText(
        detail="区分两层选择：外层每折留出一组人做测试；内层在剩余者中再留三人比较配置，选好后用该折所有训练人重拟合，最后才预测外层留出者。这样测试者从不参与选型（避免选择偏差），四轮结束每人贡献一次外层预测，缓解固定测试只有两人的偶然性。",
        english="Only thirteen people took part, so one fixed test split would depend on luck. We used nested cross-validation: inside each fold, other people choose the model. Everyone is tested exactly once.",
        chinese="只有十三人参加，固定一次测试划分会受运气影响。我们用了嵌套交叉验证：每一折内部由其他人来选模型。每个人恰好被测试一次。",
    ),
    # 17
    SlideText(
        detail="先读跨 13 人四折合并的两个分数，再看单场时间线。即使某参与者的肌电模型比时长模型更接近自评，也不会推翻总体排序。仅输入时间是强基线，因为持续运动协议本身使疲劳随时间上升；只和多数类比，这个结果会被误判为成功。",
        english="Which would you trust to predict fatigue: four muscle signals or a clock? Across thirteen people, EMG scored 0.496 macro-F1. Elapsed time alone scored 0.526. In these non-stop exercise trials, time already predicts fatigue well, so we report this as a negative result.",
        chinese="预测疲劳，你会更相信四路肌电还是一个计时器？在十三人上，肌电的宏平均 F1 为 0.496。只看运动时长为 0.526。在这些不间断的运动试验中，时长本身就能较好地预测疲劳，所以我们把它作为负面结果如实报告。",
    ),
    # 18
    SlideText(
        detail="先定义召回率：真实为某类的窗口中被找出的比例。从真实处于过渡期的一行读，22% 意味着约五次只识别出一次；再指向过渡被判为已累的格子。模型按时间取累计最大等级，过早报累会持续。时间与疲劳同步上升是混杂因素，加入休息与不同负荷才能把两者分开。",
        english="Recall asks: of the windows that truly were the transition, how many did we catch? Only about one in five. We often called people tired too early. A better dataset would add rest and different loads, so that time and fatigue stop moving together.",
        chinese="召回率问的是：真正处于过渡期的窗口中，我们识别出了多少？只有约五分之一。模型常常过早判为疲劳。更好的数据应加入休息和不同负荷，让时长和疲劳不再同步变化。",
    ),
    # 19
    SlideText(
        detail="先用视频交代谁操作、怎样记录，再对照前臂电极位置图。设备以 2,000 Hz 采两路电压；贴放参考了公开数据的 28 种两位置组合，这相当于在硬件层面做“特征（传感器）选择”。国际公开数据选位置、自制设备重新采样这两件事要分别说明，才能讲清原创工作和证据来源。",
        english="Here is the recorder we built: an ESP32 board with a two-channel chip, sampling two thousand times a second. One electrode sits on the palm side of the forearm, the other on the back. We chose those positions by comparing all 28 pairs on public data. Watch the guided recording while a volunteer performs four gestures.",
        chinese="这是我们搭建的采集器：ESP32 主板加双通道芯片，每秒采样两千次。一个电极在前臂掌侧，另一个在背侧。这两个位置是比较公开数据中全部 28 对组合后选定的。请看引导采集：一名志愿者完成四种动作。",
    ),
    # 20
    SlideText(
        detail="散点是一窗，颜色是动作；沿点群中心、类内散布和分类边界依次读。LDA 假定各类共享协方差，估计每类中心后得到线性边界；参数少、偏差大一些但方差小，适合只有几分钟的个人数据。屏上演示一折、两维 log RMS；正式分数来自两路各三特征、五次完整留轮测试。",
        english="Each dot is one window. Linear discriminant analysis learns one centre per gesture and one shared spread. That gives straight boundaries with few parameters, which suits a small personal dataset. We draw two features so you can see the errors. The reported score uses six features and holds out each of the five rounds in turn.",
        chinese="每个点是一个窗口。线性判别分析为每个手势学习一个中心，并学习一个共同的散布。这样得到直线边界且参数很少，适合个人的小数据集。图中只画两个特征，方便看错分。正式分数使用六个特征，五轮依次各留出一次。",
    ),
    # 21
    SlideText(
        detail="先讲 85.8% 的分母是一人四动作的留轮窗口。对照两路静息波形，掌侧噪声更高；再比较通道消融，只用背侧为 86.9%；换成随机森林也只高约一个百分点。这些发现共同支持“改进接触”的假设；要确认因果，应在同一人上改变贴放或接触条件后复测。",
        english="Across held-out rounds, one volunteer reached 85.8 percent on four gestures. Wrist flexion was the hardest. The palm-side channel was about eighteen times noisier at rest and picked up heartbeat spikes. Using the back channel alone gave 86.9 percent, and a random forest gained only about one point over LDA. So the bottleneck is the electrode, not the model, and the next test is better contact on the same person.",
        chinese="在留出的轮次上，一名志愿者四个动作的准确率为 85.8%。屈腕最难识别。掌侧通道静息噪声约大十八倍，还混入了心跳尖峰。只用背侧通道为 86.9%，随机森林也只比 LDA 高约一个百分点。所以瓶颈在电极而不在模型，下一步是在同一人身上改善接触后复测。",
    ),
    # 22
    SlideText(
        detail="先读代表 35 名 UCI 真人的系列：直接迁移与仅用本人一轮带标签训练相差约 11 个百分点，这是人与人之间的域偏移；这 12 秒是四个动作各三秒的标注时间。再读设备系列和 S01 标记，交代一名实测、五个模拟样本，必须说 simulated。两组的平均值分别解读。",
        english="What happens when the person changes? For 35 public-data users, a model trained on other people averaged 78.4 percent. Training on one personal round reached 89.8 percent. That round is four gestures of three seconds each, twelve seconds in total. This gap is domain shift between people, and calibration is the cheapest fix. The device series is only a pipeline check: one measured user and five simulated profiles derived from that recording.",
        chinese="换一个人会怎样？在 35 名公开数据用户上，用他人数据训练的模型平均为 78.4%。只用本人一轮数据训练达到 89.8%。一轮是四个动作、每个三秒，共十二秒。这个差距是人与人之间的域偏移，而校准是最便宜的解决办法。设备系列只是流程检验：一名实测用户，加上从其记录生成的五个模拟样本。",
    ),
    # 23
    SlideText(
        detail="本页讲“怎样复现一次预测”：讲者点标题右侧的 Run（或按 R），不切换窗口，也不请评委操作。点下后浏览器现场运行训练好的随机森林：模型文件与 API（POST /gesture/predict-file，Docker 镜像里同一套代码）的 SHA-256 相同，对真实文件的 50 个窗口逐个算特征、标准化、过 100 棵树，并与导出时记录的接口返回逐窗比对，屏幕显示 50 / 50 一致；所以可以说 this browser runs our trained forest。说清两个分母：50 是全部窗口，31 是标签一致、可以评分的窗口；31/31 只是 5 秒短记录，总体跨人六类准确率是 77.61%。第 2 步用一句话带过流水线。模型演示页（FastAPI /demo）提前打开，留到问答。",
        english="This file is five seconds of raw EMG from test participant nine, resting then making a fist. Let me press Run. This browser now runs our trained forest on it, the same model file our API serves. Each window becomes 24 features, is standardised and goes through 100 trees; below 0.75 confidence it answers unknown. All 31 labelled windows are correct, and every window matches the API's answer. Behind it, every push runs our tests, smoke-tests the Docker image and deploys it to a test Kubernetes cluster.",
        chinese="这个文件是测试参与者 09 的五秒原始肌电，先静息再握拳。我来点 Run。现在由浏览器直接运行我们训练好的森林，和接口加载的是同一个模型文件。每个窗口变成 24 个特征，标准化后经过 100 棵树；置信度低于 0.75 时输出“未知”。31 个有标签的窗口全部判对，而且每个窗口都与接口的返回一致。在背后，每次推送都会运行测试、对 Docker 镜像做冒烟测试，并部署到 Kubernetes 测试集群。",
    ),
    # 24
    SlideText(
        detail="两张主卡各对应尚未完成的证据：疲劳模型未超越时间基线，设备还缺独立新使用者验证。把它们与下面四项已完成目标区别开。这页只有九秒，只报两项边界，具体数值留到问答。",
        english="Two limits remain: the clock wins on fatigue, and our device was tested on one person.",
        chinese="还有两项局限：疲劳上计时器更好，自制设备只在一人身上实测过。",
    ),
    # 25
    SlideText(
        detail="三条结论各对应一个机器学习教训：学习曲线（横轴训练人数，纵轴验证 macro-F1）说明数据量比调参重要；个人归一化与校准对应域偏移；时长基线说明评估要选对对照。少人时散点波动大，说明结论要按人看。",
        english="First, more training people beat more tuning. Second, per-person calibration is the cheapest gain. Third, always test against a meaningful baseline.",
        chinese="第一，增加训练人数比多调参更有效。第二，按人校准是最便宜的提升。第三，永远要和有意义的基线比较。",
    ),
    # 26
    SlideText(
        detail="结束页给出四个入口：GitHub 仓库、网页实验台（项目全览）、CI/CD 工作流（GitHub Actions 的 ci-cd.yml 运行记录）、模型演示页（model.html）。先停在 Questions，等评委说完问题再点相应链接。问算法或结果时从项目全览调图；问部署时打开 CI/CD 工作流；问“模型能不能用、怎么调用”时打开模型演示页：本机 Docker 服务在运行时它自动连上 FastAPI，点 Use example → Run inference，现场展示真实请求、逐窗结果、/metrics 监控和模型卡。七秒内完成致谢，给问答留足两分钟。",
        english="Thank you. What would you like to ask?",
        chinese="谢谢大家。各位有什么想问的吗？",
    ),
]

# what appears on screen at each key press (one entry per animation step of the scene)
SCREEN = {
    1: ["标题页：问题 Can muscle signals reveal what a new user is doing? 下方一行交代范围——经典机器学习、三类任务（手势、指力、疲劳）、只在模型没见过的人上评分，外加一台自制双通道设备；背景是一段滚动的真实肌电。成员姓名留在屏幕上，不逐一念。"],
    2: ["左侧示意图（大脑 → 运动神经元 → 肌纤维 → 皮肤电极 → 放大器）和第 1 条：大脑经运动神经元发出指令。",
        "第 2 条：肌纤维放电，微小电脉冲传到皮肤，电极记录的是总和；右上出现一个前臂电极的真实记录，握拳时变成一阵阵大幅波动。",
        "第 3 条与右下柱图：用力越大，参与的运动单位越多、放电越快；同一电极 RMS 放松 15 µV、握紧 267 µV，约 18 倍。结论句：EMG 反映肌肉用力程度。"],
    3: ["示意页（不是数据）：同一组肌肉在不同情境下留下不同“指纹”。先出现两张卡：哪个手势（不同前臂肌肉参与 → 分类）、多大力（信号随用力增大 → 回归）。",
        "再出现两张卡：多累（疲劳后频谱向低频移动 → 三级自评）、便宜设备（两个电极代替八个）。底部列出我们看的量：幅度、波形变化、频率。"],
    4: ["四张数据卡：UCI 手势 36 人、8 通道、6 类分类；putEMG-Force 44 人、24 通道、10 路回归；Zenodo 疲劳 13 人、4 块肌肉、3 级分类；自制设备 1 名志愿者、2 通道、4 类 LDA。每个点代表一个人。",
        "点按颜色分为训练 / 验证 / 测试：手势 22/7/7，指力 26/9/9，疲劳 8/3/2 后再做 4 折交叉验证（每人测一次），设备每次留出一轮。底部结论：先按人划分再切窗口，测试者从不参与训练和选型。"],
    5: ["社会价值卡片：中风后握持助力、免接触操控、低成本假手、居家康复、预防劳损，各自对应受益人群。",
        "用途标签亮起，底部强调：贡献是证据和开放工具——模型在新人身上还剩多少效果、低成本设备需要多少校准、任何人都能复现的代码——不是产品。"],
    6: ["七个阶段依次亮起：原始记录检查 → 按人划分（防泄漏）→ 只在一段记录内切窗口 → 逐通道 RMS/MAV/WL 特征 → 模型搜索（LR、kNN、RF、Ridge、ExtraTrees）→ 留出者对比基线 → 交付（模型卡、Docker）。",
        "同一流程做成 Python 包 src/emginsight：绿色是只写一次、多个任务共用的模块（划分、特征、标准化、分类器、基线、带 SHA-256 的模型保存），其余按数据集编写或直接用 scikit-learn。",
        "复用矩阵：● 共用模块、○ 自有代码——指力复用划分和特征，疲劳加入频域特征，设备复用手势代码。"],
    7: ["验证参与者 18 的一个握拳窗口：8 通道 × 200 个采样点的原始波形，同一幅度刻度，响的通道看起来就大。",
        "变成 24 个特征（每通道 RMS、MAV、WL），按 z = (x − μ训练) / σ训练 标准化；μ、σ 只来自 22 名训练者。颜色表示高于或低于训练均值。",
        "100 棵树中的一棵：沿高亮路径按特征阈值走到叶节点；全森林平均类别概率，握拳约 98%，与真实标签一致。"],
    8: ["左图：12 个候选 = 3 种模型 × 2 组超参数 × 2 组特征，纵轴验证 macro-F1，全部落在 0.785–0.822；100 棵树 + 24 个特征的森林最高。",
        "右上：“未知”阈值扫描——阈值越高，被回答的真实手势越少、被接受部分越准；按含“未知”的 macro-F1 选 0.75。",
        "右下：贪心通道选择——每次加入让验证分数提升最多的通道：2 路 0.58、4 路 0.76、8 路 0.82。到这里配置才冻结，测试者仍未使用。"],
    9: ["冻结模型首次处理留出参与者 09：左侧 8 通道肌电滚动，绿框是当前窗口；中间是 6 类概率条；右侧两只手——TRUE 跟随记录标签，PREDICTED 跟随模型。与网页实验台的回放一致，是“模型演示”评分项的主要证据。"],
    10: ["左：留出者混淆矩阵（行 = 真实动作），高亮格为 89 个桡偏窗口被判成伸腕；中上：测试 macro-F1 0.773 对多数类 0.049。",
         "中下：逐人哑铃图显示 7 人都高于基线，但人与人差距大。",
         "右：100 格图——阈值 0.75 下，每 100 个已知手势窗口约 55 个接受且正确、4 个接受但错、41 个回答“未知”；接受部分 93.6% 正确。"],
    11: ["参与者 46 的一个 200 ms 窗口（1024 个采样点）沿五步流水线：EMG 的 RMS/MAV/WL → 除以本人开头 4 秒静息并取对数 → 用训练者 μ、σ 标准化 → 随机森林（24 通道 × 3 = 72 个输入，100 棵树）→ 平滑。",
         "右侧：这一窗的 10 路力输出与实测对比；下方 FORCE_7 曲线对比森林原始输出与最近 5 窗平均——更稳，但峰值会被削弱。"],
    12: ["72 个候选 = 3 种尺度 × 2 组特征 × 4 个模型 × 3 种平滑，纵轴验证 RMSE（越低越好）；实线随机森林、虚线最佳岭回归，从原始尺度 → 对数 → 除以本人静息逐步下降。",
         "右侧阶梯：79.4 → 73.9（静息校准）→ 71.7（5 窗平均），以及冻结配置卡：除以前 4 秒静息并取对数、RMS + MAV + WL、100 棵树的随机森林、最近 5 窗平均。"],
    13: ["上方是整段测试记录缩略图，框出放大的一次按压；主图是测试参与者 46（9 人中位）的 FORCE_7：实测与预测起落时机一致，峰值约低 26%。",
         "测试 RMSE 73.2，对比总猜训练均值的 83.5（同为 putEMG 原始单位，不是牛顿）。",
         "逐人图：9 名留出者全部优于基线。要观众记住“时机跟得上，峰值偏低”。"],
    14: ["逐传感器测试 R²：FORCE_7–10 为 0.36–0.47（能跟踪），FORCE_1–6 低于 0.18（几乎跟不上）；训练均值基线约为 0。平均值掩盖了这种差异。",
         "任务重构：同样的特征改为静息 / 轻 / 重三档。回归后再分档 0.376（回归向均值收缩，漏掉“重”），直接训练类别平衡森林 0.511，多数类 0.230。"],
    15: ["参与者 10 第 11 次试验：每个点是一个 4 秒窗口（步长 2 秒）。每块肌肉 5 个特征：log RMS、log MAV、log WL、平均频率、中位频率；疲劳时功率向低频移动。",
         "个人基线（只用过去）：30 秒因果平均、减去本场前 10 秒、再加 30 秒趋势，5 × 3 × 4 = 60 个输入；本例后三角肌中位频率下降约 18 Hz。",
         "分类器：标准化 → 类别平衡逻辑回归 → 3 个概率 → 按时间取累计最大（这些试验里记录的自评从未下降）。"],
    16: ["固定划分 8/3/2 上的 9 个候选（3 种输入 × 3 个模型：逻辑回归、极端随机树叶节点 20 或 5），纵轴验证 macro-F1；四路肌电 + 逻辑回归最好。",
         "嵌套 4 折交叉验证示意：13 人每人恰好在外层测试一次；内层由剩余者中的 3 人验证选型，再用剩余全部人重拟合。"],
    17: ["总体对照（13 人、四折、macro-F1）：只看运动时长 0.526，四路肌电 0.496；第二版设计从 0.388 提到 0.496。没有时长基线，这本会被当成成功。",
         "单场时间条：参与者 10 第 11 次试验，三条带分别是自评、肌电模型、仅时长，每格一个 4 秒窗口——这一场肌电更贴近自评，但总体平均仍是时长更好。"],
    18: ["四路肌电的混淆矩阵（行 = 自评，23,010 个窗口），高亮“过渡被判为已累”的格子；过渡期召回率约 22%，约一半过渡窗已被判为疲劳。",
         "逐人哑铃图：灰点为仅时长、彩点为肌电模型，只有 4/13 人肌电胜过时长——疲劳与时间一起上升，难以分开。"],
    19: ["实物与视频（LIVE DEMO）：ESP32-S3 + ADS1292R，2 通道、每秒 2000 个采样、导联脱落检测，324,841 个采样只丢 2 个；握拳时两路同时爆发。上位机引导采集：贴放清单 → 信号检查 → 5 轮 × 4 个动作（语音提示）→ 当场评分。",
         "电极位置怎么选：UCI 上比较 28 种两电极组合——8 通道 98.5%，我们选的 0° + 135° 89.8%，相邻 0° + 45° 86.5%，最差 77.2%。"],
    20: ["S01 的散点：横轴 CH1 掌侧、纵轴 CH2 背侧的 log RMS（微伏，对数刻度），每点一个 200 ms 窗口，颜色是动作；前 4 轮用于训练。",
         "LDA 拟合：每类一个均值 + 所有类共享的协方差，判别函数 δk(x) 最大者胜，得到直线边界；毫秒级训练、需要的数据少。",
         "第 5 轮作测试，红圈是错判；2 个特征时约 70%，6 个特征、五轮轮流留出得到 85.8%。"],
    21: ["S01 四类混淆矩阵（留一轮交叉验证，734 个窗口），总体 85.8%，干电极；屈腕最难。",
         "静息噪声对比（对数刻度）：掌侧 CH1 58.7 µV、背侧 CH2 3.3 µV，约 18 倍，并混入约 76 次/分的心电尖峰，屈腕召回只有 59%；同时出现通道消融：两路 85.8%、只用背侧 86.9%、只用掌侧 62.5%。",
         "结论卡：瓶颈在电极而不在模型；下一步凝胶电极、皮肤处理、焊接线缆、更多志愿者。"],
    22: ["新用户准确率柱图（4 个动作、2 个电极位置），A–E 五种策略：A 他人模型不校准、B 加静息归一化、C 他人 + 本人 1 轮、D 只用本人 1 轮（12 秒）、E 共享协方差 + 本人均值。先读 UCI 35 名真人：不校准 78.4% → 只用本人 1 轮 89.8%（+11.4 个百分点）。",
         "设备系列：S01（真实用户，黄色菱形）+ 由 S01 生成的 5 个模拟用户（只作流程检验，不是参与者）：不校准约 52%、S01 45%；校准一轮后约 90%、84%。建议：先校准再使用。"],
    23: ["预设三张卡（① 输入文件 uci_p09_rest_fist.txt：测试参与者 09 的 5 秒 8 通道原始肌电，未参与训练，静息 → 握拳；② docker build / run / curl 命令；③ 预设 JSON），标题右侧是 ▶ Run（快捷键 R，点按钮不翻页）。点击后浏览器现场对 50 个窗口运行随机森林，三张卡换成真实过程：① 真实波形边扫描边绘制，白框为当前窗口，底部标签条为静息 / 未标注 / 握拳；② 当前窗口与时间、流程四步（200 × 8 采样 → 24 特征 → 标准化 → 100 棵树）、6 类概率条与 0.75 虚线、判定和标签对错，最后一行写明“在本浏览器计算、与 API 同一模型文件（SHA-256 99f0fff8…）”，结束时出现“✓ 与 API 返回 50 / 50 个窗口一致”；③ 50 格窗口方阵逐格点亮（颜色 = 预测，✓ = 有标签且判对，? = 拒识为 unknown，虚线框 = 不评分），rest / fist / unknown 占比条与 31/31 计数随之增长，底部一行 JSON。前 3 窗慢放、其余快进，约 7 秒定格为 50 个窗口、rest 0.52 / fist 0.30 / unknown 0.18、31/31，以及本机实测的每窗耗时（约 0.1 ms，随电脑而变）。",
         "底部流水线动画：GitHub push → GitHub Actions（176 项测试）→ Docker（构建、SHA-256 校验、冒烟测试）→ Kubernetes 测试集群（2 副本）→ 监控 /health、/metrics。"],
    24: ["目标对照：上排两张大卡是部分完成——O3 疲劳（柱图：时长 0.526 > 肌电 0.496 > 多数类 0.215）、O6 自制设备（单人实测 85.8%；UCI 35 人 78.4% → 89.8%；5 个模拟用户只作流程检验）。下排已完成目标仅作备查，不念。"],
    25: ["教训 1：多采人比多调参有效——分类器之间只差约 0.02 macro-F1，人与人差几十个百分点；手势 F1 从 1 名训练者 0.56 升到 22 名 0.82（学习曲线）。",
         "教训 2：按人归一化最便宜——4 秒静息让指力 9/9 人优于基线；12 秒手势校准让双通道 78% → 90%。",
         "教训 3：选对基线——对比多数类，疲劳像是解决了；对比运动时长则没有。我们如实报告负面结果。"],
    26: ["致谢与提问：2 × 2 四个可点击入口——GitHub 仓库、网页实验台（项目全览）、CI/CD 工作流（176 项测试 · Docker · Kubernetes）、模型演示页（FastAPI · 上传记录得到逐窗结果）。"],
}

# eyebrow and title of each scene in Chinese (the English originals are read from present-deck.js)
TITLE_ZH = {
    1: ("61.501 可投入生产的机器学习 · 第 12 组 · AI 向善", "肌肉信号能看出一个新用户在做什么吗？"),
    2: ("引言 · 表面肌电", "什么是肌电（EMG）？"),
    3: ("思路 · 同样的肌肉，不同的情境 · 示意图", "每种情境都留下自己的“指纹”"),
    4: ("数据", "三个公开数据集，加一台我们自己的设备"),
    5: ("AI 向善 · 这项工作为什么重要", "社会价值：自理、无障碍、康复"),
    6: ("流水线 · src/emginsight 代码包", "一条流水线，所有任务共用"),
    7: ("任务 C · 手势 · ① 训练 · 一个验证窗口 · 参与者 18", "随机森林怎样认出握拳"),
    8: ("任务 C · 手势 · ② 选择 · 只用 7 名验证者", "选择：模型、阈值、通道"),
    9: ("任务 C · 手势 · ③ 输出 · 冻结模型 · 留出参与者 09", "冻结的模型，一次处理一个窗口"),
    10: ("任务 C · 手势 · ③ 输出 · 留出参与者", "手势识别在 7 名留出用户上达到 0.773 宏平均 F1"),
    11: ("任务 D · 指力 · ① 训练 · 一个 200 ms 窗口怎样变成十路力 · 参与者 46", "输入一个窗口，输出十路力"),
    12: ("任务 D · 指力 · ② 选择 · 在 9 名验证者上比较 72 个候选", "四秒静息改善了指力估计"),
    13: ("任务 D · 指力 · ③ 输出 · 9 名留出参与者", "指力：时机对了，峰值偏低"),
    14: ("任务 D · 指力 · 误差分析 · 9 名留出者", "误差在哪里，以及一个更好的问题"),
    15: ("任务 E · 疲劳 · ① 训练 · 特征与模型 · 参与者 10 · 第 11 次试验 · 三角肌后束", "从频率漂移到疲劳等级"),
    16: ("任务 E · 疲劳 · ② 选择 · 先用验证者，再做嵌套交叉验证", "先选型，再让每个人都被测试一次"),
    17: ("任务 E · 疲劳 · ③ 输出 · 嵌套 4 折交叉验证 · 13 人", "如实报告的负面结果：计时器仍然更好"),
    18: ("任务 E · 疲劳 · 误差分析 · 嵌套 4 折 · 13 人", "失败在哪里：过渡期"),
    19: ("任务 G · 设备 · 硬件与电极位置", "我们做了一台双通道肌电设备"),
    20: ("任务 G · 设备 · 训练 · 设备模型怎样学习 · 留一轮验证", "LDA 怎样学习：各类均值 + 一个共享的形状"),
    21: ("任务 G · 设备 · 输出 · 第一次真实记录 · 一名组员", "干电极、四个动作，准确率 85.8%"),
    22: ("任务 G · 让模型适应一个新的人", "12 秒校准换来 11 个百分点"),
    23: ("MLOps · 一次预测，从头到尾", "怎样复现一次预测"),
    24: ("我们完成了吗？· 完整表格见报告", "两项目标部分完成"),
    25: ("我们学到了什么", "三条教训"),
    26: ("谢谢", "提问环节"),
}

# every on-screen element, top-left to bottom-right: (position · key press, exact on-screen text, what it is / data source)
LAYOUT = {
    1: [("上方小字", "61.501 PRODUCTION READY ML · GROUP 12 · AI FOR SOCIAL GOOD", "课程编号、组号、课程主题。"),
        ("中部大标题", "Can muscle signals reveal what a new user is doing?", "全场的研究问题；关键词是 new user。"),
        ("标题下一行", "Classic machine learning on surface EMG — gestures, finger force, fatigue — scored only on people the model has never seen, plus a two-channel device we built.", "研究范围：经典机器学习、三类任务、只在没见过的人上评分、自制双通道设备。"),
        ("下方一排名牌", "Ma Mingyang · Han Yuchen · Zhou Ying · Wei Xin · Gao Ruiyan · Li Ji", "六名成员；留在屏幕上，不逐一念。"),
        ("背景", "滚动的肌电波形", "装饰动画，不读数。")],
    2: [("左侧大卡 · 第 1 步", "brain → motor neuron → muscle fibres contract → skin electrodes → to amplifier", "示意图（非数据）：从神经指令到皮肤电极的信号路径。"),
        ("左卡下方编号 · 第 1–3 步", "1 The brain sends a command down a motor neuron / 2 Fibres fire: tiny electrical pulses reach the skin / 3 More effort: more units, faster firing, bigger signal", "每按一次多出一条：发令 → 放电 → 用力越大信号越大。"),
        ("右上卡 · 第 2 步", "REAL RECORDING · ONE FOREARM ELECTRODE · relaxed / clenched … µV RMS", "UCI 数据中一个前臂电极的真实波形；右上角读数随波形滚动实时变化。"),
        ("右下卡 · 第 3 步", "SAME ELECTRODE · RMS AMPLITUDE · Relaxed 15 µV · Clenched 267 µV", "同一电极放松与握紧的 RMS 对比柱图。"),
        ("右下卡结论句 · 第 3 步", "Clenching makes the signal ≈18× larger: EMG tells us how hard a muscle works.", "本页结论：幅度反映用力。")],
    3: [("第 1 卡（最左）· 第 1 步", "WHICH GESTURE? · Which muscles are working? · Make a fist / Bend the wrist up / Bend the wrist down", "示意图：不同动作用到前臂背侧或掌侧不同肌肉；看的是“哪些肌肉在工作”的模式 → 分类问题。"),
        ("第 2 卡 · 第 1 步", "HOW MUCH FORCE? · How hard are they working? · gentle squeeze / hard squeeze", "示意图：握得越紧信号越大；看信号大小 → 回归问题。"),
        ("第 3 卡 · 第 2 步", "HOW TIRED? · Are they getting tired? · fresh: fast wiggles / tired: slower", "示意图（肩部三角肌）：疲劳后放电变慢；看波形快慢（频率）→ 三级自评分类。"),
        ("第 4 卡（最右）· 第 2 步", "CAN IT LEAVE THE LAB? · Is a cheap device enough? · 2 sensors instead of 8", "示意图：自制板子只有两个传感器（背侧、掌侧）。"),
        ("每卡底部", "What we look at: …", "各任务实际使用的信号特性：模式、幅度、频率、两路信号。整页都是示意，不是数据。")],
    4: [("四张数据卡（从左到右）· 第 1 步", "UCI EMG for Gestures · 36 people · TRAIN 22 / VAL 7 / TEST 7 · 8 channels · 6-class classification", "手势数据集；卡顶标签沿用第 3 页的问题 WHICH GESTURE?；每个点是一个人。"),
        ("第 2 卡 · 第 1 步", "putEMG-Force · 44 people · TRAIN 26 / VAL 9 / TEST 9 · 24 channels · 10-target regression", "指力数据集。"),
        ("第 3 卡 · 第 1 步", "Zenodo fatigue v2 · 13 people · TRAIN 8 / VAL 3 / TEST 2 · 4 muscles · 3-class classification · then 4-fold CV: everyone tested once", "疲劳数据集；固定划分只用于选型，最终结果来自 4 折交叉验证。"),
        ("第 4 卡 · 第 1 步", "Our two-channel device · 2 channels · R1–R4 FIT · R5 TESTS · ×5 · 4-class LDA · ESP32-S3 + ADS1292R · 2000 Hz · 1 volunteer · 5 rounds", "自制设备：一名志愿者，5 轮，每轮轮流留出。"),
        ("卡片下方图例 · 第 2 步", "Train · fit the model / Validation · choose the model / Test · held-out participants, scored at the end", "点按训练 / 验证 / 测试上色。"),
        ("底部结论 · 第 2 步", "Split by person before cutting windows: a test person never appears in training or in model choice.", "防止数据泄漏的原则。")],
    5: [("五张卡（从左到右）· 第 1 步", "MUSCLE WEAKNESS · Independence in daily life", "中风或重症肌无力后，不靠护理者也能握杯、笔、门把；对应 D 指力、E 疲劳。"),
        ("第 2 卡", "LIMITED MOBILITY · Access without touch", "小手势开灯、控制轮椅或电脑；对应 C 手势、G 设备。"),
        ("第 3 卡", "LIMB LOSS · Affordable prosthetics", "轻量模型在便宜单片机上驱动肌电假手；对应 C、D。"),
        ("第 4 卡", "REHABILITATION · Recovery measured at home", "两次门诊之间在家测量进展，农村与低收入患者不被落下；对应 D、G。"),
        ("第 5 卡", "WORK & SPORT · Prevention before injury", "及早发现疲劳与错误姿势，预防劳损；对应 E、G。"),
        ("底部 · 第 2 步", "Our contribution is not a product but evidence and open tools: …", "本组贡献：证据与开放工具，不是产品。卡底字母：C 手势、D 指力、E 疲劳、G 设备。")],
    6: [("上排七个阶段 · 第 1 步", "01 Raw records → 02 Split by person → 03 Windows → 04 Features → 05 Model search → 06 Test → 07 Share", "端到端流程；每格下有一行小字（如 grouped · no leakage、RMS · MAV · WL per channel、LR · kNN · RF · Ridge · ExtraTrees、model card · Docker · web）。"),
        ("中排模块图 · 第 2 步", "reading.py · signal.bandpass · common.splitting · windowing.py · features · models (Standardizer · Logistic · KNN · Ridge) · scikit-learn (RandomForest · ExtraTrees) · Majority · Mean baseline · common.artifacts (save / load + SHA-256)", "每个阶段对应的代码模块，来自 src/emginsight。"),
        ("中排图例 · 第 2 步", "Shared module · written once, used by several tasks / Written per dataset, or taken from scikit-learn", "绿色 = 共用模块；灰色 = 各数据集自写或直接用 scikit-learn。"),
        ("下方矩阵卡 · 第 3 步", "HOW EACH TASK REUSED THE PIPELINE · ● SHARED MODULE · ○ OWN CODE · C gesture 5 / 7 · D force 6 / 7 · E fatigue 3 / 7 · G device 2 / 7", "每个任务在 7 个阶段里复用了几个共用模块。")],
    7: [("左卡 · 第 1 步", "1 · RAW WINDOW · 8 CHANNELS × 200 SAMPLES · CH1–CH8", "验证参与者 18 的一个真实握拳窗口，8 通道同一刻度。"),
        ("左卡底部公式", "RMS √(Σx²/N) energy · MAV Σ|x|/N amplitude · WL Σ|Δx| complexity", "三个时域特征的定义。"),
        ("中卡 · 第 2 步", "2 · 24 FEATURES · STANDARDISED Z · 8 行 × RMS / MAV / WL（如 CH7 1.51 / 1.53 / 1.67）", "这一窗的 24 个标准化特征，颜色表示高于或低于训练均值。"),
        ("中卡底部", "z = (x − μtrain) / σtrain · μ and σ come from training people", "标准化公式；μ、σ 只来自 22 名训练者。"),
        ("右卡 · 第 3 步", "3 · RANDOM FOREST · TRAINED ON 22 PEOPLE · 1 OF 100 TREES · CH8 RMS ≤ -0.83? z = -0.13 → right …", "100 棵树中的一棵，高亮这一窗走过的判断路径；全森林平均后握拳约 98%。")],
    8: [("左卡 · 第 1 步", "12 CANDIDATES = 3 MODELS × 2 SETTINGS × 2 FEATURE SETS · VALIDATION MACRO-F1 · selected: random forest · 0.822", "纵轴 0.76–0.84；三列 Logistic regression / kNN / Random forest，每点一个候选。数据来自 results/ 中的验证结果。"),
        ("右上卡 · 第 2 步", "\"UNKNOWN\" THRESHOLD · VALIDATION · 0.75 = best macro-F1", "横轴阈值 0.3–0.95；三条曲线：Accuracy of accepted、Real gestures answered、Macro-F1 incl. unknown。"),
        ("右下卡 · 第 3 步", "GREEDY CHANNEL SELECTION · VALIDATION MACRO-F1 · 1 channel 0.436 · 2 channels 0.578 · 4 channels 0.758 · 8 channels 0.822", "贪心逐个加入通道后的验证分数。")],
    9: [("左大卡", "8-CHANNEL FOREARM EMG · LIVE REPLAY", "留出参与者 09 的 8 通道真实肌电滚动，框出当前 200 点窗口。"),
        ("右卡上部", "RANDOM FOREST · 6 CLASS PROBABILITIES · Rest / Fist / Wrist flexion / Wrist extension / Radial deviation / Ulnar deviation", "当前窗口 6 类概率条。概率是导出时冻结模型逐窗算好的结果，本页按时间回放（实时计算见第 23 页）。"),
        ("右卡中部", "TRUE · label · PREDICTED · model", "两只 3D 手：左为记录的标签，右为模型预测。"),
        ("右卡底部", "200-sample window → 24 features → standardise → random forest → 6 probabilities", "每窗的推理步骤。")],
    10: [("左卡 · 第 1 步", "HELD-OUT CONFUSION · ROWS = TRUTH · 89 radial deviation windows read as wrist extension", "7 名留出者的 6×6 混淆矩阵（Rest 420 窗全对；桡偏行伸腕列 89 被高亮）。"),
         ("中上卡 · 第 1 步", "TEST MACRO-F1 · 7 UNSEEN PEOPLE · Random forest 0.773 · Majority class 0.049", "测试分数与多数类基线。"),
         ("中下卡 · 第 2 步", "PER PERSON · MODEL VS MAJORITY BASELINE · Person 02 / 03 / 09 / 12 / 14 / 15 / 35", "逐人哑铃图，横轴 0–1。"),
         ("右卡 · 第 3 步", "WITH THE 0.75 \"UNKNOWN\" THRESHOLD · 55 accepted and correct · 4 accepted but wrong · 41 answered “unknown” · Accepted ≈ 59 · of these, 93.6% correct", "100 格图：每 100 个已知手势窗口的去向。")],
    11: [("上排五步 · 第 1 步", "1 · EMG_1 WINDOW RMS 34.6 · MAV 27.6 · WL 2893 → 2 · ÷ OWN REST, LOG 0.88 · 0.88 · 0.65 → 3 · STANDARDISE z 2.64 · 2.71 · 1.93 → 4 · RANDOM FOREST FORCE_7 = 251 → 5 · SMOOTH FORCE_7 = 259 · measured 357", "参与者 46 一个 200 ms（1024 点）窗口第 1 通道的数值走完五步；静息参考 14.3 · 11.5 · 1507；24 ch × 3 = 72 inputs · 100 trees。"),
         ("右卡 · 第 1 步", "4 · FOREST OUTPUT FOR THIS WINDOW · 10 SENSORS · F1–F10 · bar = forest · line = measured", "这一窗 10 路力的预测（柱）与实测（线）。"),
         ("左下卡 · 第 2 步", "5 · FORCE_7 · RAW FOREST OUTPUT VS MEAN OF LAST 5 WINDOWS · Measured / Raw forest output / 5-window mean", "平滑效果：更稳，但峰值被削弱；“← these 5 windows are averaged”。")],
    12: [("左卡 · 第 1 步", "72 = 3 SCALES × 2 FEATURE SETS × 4 MODELS × 3 SMOOTHING · VALIDATION RMSE (LOWER IS BETTER) · selected · 71.7", "纵轴 70–86；横轴 no smoothing / mean of 3 / mean of 5；六条线 raw、log、log ÷ rest 各配 forest / ridge。"),
         ("右上卡 · 第 2 步", "VALIDATION RMSE · STEP BY STEP · Raw features 79.4 → + ÷ own rest 73.9 → + 5-window mean 71.7", "逐步改进阶梯。"),
         ("右中卡 · 第 2 步", "FROZEN CONFIGURATION · Features ÷ the first 4 s of rest, log · RMS + MAV + WL · random forest, 100 trees · mean of the last 5 windows", "冻结后用于测试的配置。")],
    13: [("左大卡 · 第 1 步", "ONE PRESS · TEST PARTICIPANT 46 (MEDIAN OF THE 9) · SENSOR FORCE_7 · PUTEMG UNITS · peak 26% too low", "上方整段测试记录缩略图（whole test recording · zoomed press →）；主图三条线 Training mean / Measured / Predicted，纵轴 0–300，横轴 1–7 s。"),
         ("右上卡 · 第 2 步", "TEST RMSE · 9 HELD-OUT PEOPLE · LOWER IS BETTER · 73.2 vs 83.5 for always predicting the training mean", "测试误差与训练均值基线，单位是 putEMG 原始单位（不是牛顿）。"),
         ("右下卡 · 第 3 步", "PER PERSON · 9 / 9 people improved over the baseline", "逐人对比。")],
    14: [("左卡 · 第 1 步", "TEST R² PER FORCE SENSOR · TRAINING-MEAN BASELINE ≈ 0 · F1 0.03 · F2 0.17 · F3 0.12 · F4 0.05 · F5 0.14 · F6 0.13 · F7 0.45 · F8 0.47 · F9 0.45 · F10 0.36", "逐传感器 R² 柱图，分组标注 FORCE_7–10 · tracked / FORCE_1–6 · barely tracked。"),
         ("右上卡 · 第 2 步", "SAME FEATURES, 3 LEVELS · REST · LIGHT · HEAVY · TEST MACRO-F1 · Classifier on levels 0.511 · Regression → levels 0.376 · Majority class 0.230", "任务重构后的三档分类结果。"),
         ("右下卡 · 第 2 步", "REFRAMING THE TASK · Regression shrinks towards the mean and misses “heavy”. … 0.376 → 0.511.", "为什么改成分类。")],
    15: [("左大卡（随步骤叠加）", "Median freq. Hz · one dot = 4 s · first 10 s = own baseline · -18 Hz", "参与者 10 第 11 次试验、三角肌后束的中位频率散点（50–70 Hz），Single window 与 30 s causal average 两种显示。"),
         ("左卡中下部", "Probability · logistic regression · Self-rating / Per window / Cumulative max · Not tired / Transition / Tired", "模型概率带与三条时间条（0–120 s）；注：one window flips back to “not tired”; the cumulative max keeps “tired”。"),
         ("右 1 · 第 1 步", "1 · FEATURES · 4 S WINDOWS, 2 S STEP · log RMS · log MAV · log WL · mean & median frequency", "每块肌肉 5 个特征；疲劳使功率移向低频。"),
         ("右 2 · 第 2 步", "2 · PER-PERSON BASELINE · PAST ONLY · 5 features × 3 versions × 4 muscles = 60", "30 s 因果平均、减去本场前 10 s、30 s 趋势。"),
         ("右 3 · 第 3 步", "3 · CLASSIFIER + TIME CONSTRAINT · Standardise → class-balanced logistic regression → 3 probabilities → cumulative max", "单调约束：这些试验里记录的自评从未下降。")],
    16: [("左卡 · 第 1 步", "9 CANDIDATES · FIXED SPLIT 8 / 3 / 2 · VALIDATION MACRO-F1", "三组输入 × 三个模型（Logistic regression / Extra trees · leaf 20 / leaf 5）：4 muscles · EMG only 0.474 / 0.466 / 0.457（→ our EMG model）；1 prime-mover muscle 0.492 / 0.470 / 0.449；4 muscles + elapsed time 0.545 / 0.520 / 0.512。"),
         ("右卡 · 第 2 步", "NESTED 4-FOLD CV · 13 PEOPLE · EACH TESTED EXACTLY ONCE · Fold 1–4 · inner pick: …", "四行 13 格：每折外层测试者、内层验证者与训练者；每行右侧写该折内层选出的模型。")],
    17: [("上卡 · 第 1 步", "ALL 13 PEOPLE · FOUR-FOLD CROSS-VALIDATION · MACRO-F1 · Elapsed time only 0.526 · 4-channel EMG 0.496 · Majority class 0.215", "总体对照。"),
         ("上卡右侧文字 · 第 1 步", "Second design: EMG 0.388 → 0.496. Without the time baseline, this would have looked like a success.", "改版前后的肌电模型分数。"),
         ("下卡 · 第 2 步", "ONE TRIAL CAN DIFFER · PARTICIPANT 10 · TRIAL 11 · ONE BAR = ONE 4-SECOND WINDOW · Self-rating / EMG model / Time only", "单场三条时间带，颜色 Not tired / Transition / Tired。")],
    18: [("左卡 · 第 1 步", "4-CHANNEL EMG · CONFUSION MATRIX · ROWS = SELF-RATING · 23,010 WINDOWS", "3×3 矩阵：Not tired 4434 / 1810 / 1443；Transition 2069 / 1786 / 4111；Tired 544 / 1192 / 5621。"),
         ("左卡底部", "Transition recall 22% · 52% of transition windows already called tired · Recall · not tired 58% …", "逐类召回率。"),
         ("右卡 · 第 2 步", "PER PERSON · MACRO-F1 · GREY = ELAPSED TIME ONLY · DOT = EMG MODEL · Participant 1–13", "逐人哑铃图，横轴 0.30–0.70；只有 4 / 13 人肌电胜过时长。")],
    19: [("左大框 · 第 1 步", "LIVE DEMO · Fist · both channels burst on the laptop", "预先录制的视频（demo-fist.mp4、demo-extension.mp4），不是现场采集。"),
         ("右上卡 · 第 1 步", "HARDWARE · 2 forearm electrodes → ADS1292R · 24-bit → ESP32-S3 · dual core → USB + CRC → PySide6 app", "硬件链路。"),
         ("右上卡下部", "2000 samples/s · lead-off detection · 2 of 324,841 samples lost · Guided recording: placement checklist → signal check → 5 rounds × 4 gestures with audio cues → instant score.", "采样率、导联脱落检测、丢包统计与上位机引导采集流程。"),
         ("右下卡 · 第 2 步", "WHERE DO TWO ELECTRODES GO? · UCI, 28 PAIRS · 8 channels 98.5% · 0° + 135° (ours) 89.8% · Adjacent 0° + 45° 86.5% · Worst pair 77.2%", "在 UCI 公开数据上比较 28 种两电极组合。")],
    20: [("左卡（随步骤变化）", "S01 · X: CH1 PALMAR · Y: CH2 DORSAL · RMS IN MICROVOLTS, LOG SCALE", "S01 窗口散点，四色 Rest / Fist / Wrist flexion / Wrist extension；第 2 步出现 μ 类中心与直线边界，第 3 步红圈标出 Misclassified。"),
         ("右 1 · 第 1 步", "1 · TRAIN · ROUNDS 1–4 · Each 200 ms window → 2 numbers: log RMS of each channel. 588 training windows.", "训练数据。"),
         ("右 2 · 第 2 步", "2 · FIT · MEANS + SHARED COVARIANCE · δk(x) = xᵀΣ⁻¹μk − ½ μkᵀΣ⁻¹μk + log πk · Largest δ wins → straight boundaries.", "LDA 判别函数。"),
         ("右 3 · 第 3 步", "3 · TEST · HELD-OUT ROUND 5 · Round 5, 2 features: 62.3% · All 5 rounds: 69.9% with 2 features → 85.8% with all 6.", "测试结果；正式分数用 6 个特征、五轮轮流留出。")],
    21: [("左卡 · 第 1 步", "LDA · LEAVE-ONE-ROUND-OUT CV · 734 WINDOWS", "4×4 混淆矩阵：Rest 185 全对；Fist 157 对、26 判成屈腕；Wrist flexion 109 对、36 判成握拳、39 判成伸腕；Wrist extension 179 对、3 判成握拳。"),
         ("右上卡 · 第 2 步", "RESTING NOISE · µV (LOG SCALE) · CH1 palmar 58.7 µV · CH2 dorsal 3.3 µV · Palmar channel: 18× noisier + ECG spikes at ~76 bpm → flexion recall only 59%.", "两路静息噪声对比。"),
         ("右中卡 · 第 2 步", "WHICH CHANNEL CARRIES THE SIGNAL? · Both channels 85.8% · Dorsal CH2 only 86.9% · Palmar CH1 only 62.5%", "通道消融。"),
         ("右下卡 · 第 3 步", "LESSON · The bottleneck is the electrode, not the model · Next: gel electrodes, skin preparation, soldered wiring, more volunteers.", "结论与下一步。")],
    22: [("整页柱图 · 第 1 步", "ACCURACY FOR A NEW PERSON · 4 GESTURES · 2 ELECTRODE POSITIONS · A Others' model, no calibration · B + rest normalisation · C Others + own round · D Own round only (12 s) · E Shared covariance + own means", "五种策略各三个值：UCI 35 人 / 设备 6 人平均 / S01 本人 —— A 78.4 / 52.3 / 45.5，B 73.2 / 48.8 / 48.9，C 86.1 / 70.6 / 72.4，D 89.8 / 90.5 / 83.7，E 90.6 / 85.3 / 79.1。"),
         ("柱图标注 · 第 1 步", "+11.4 points with ~12 s of the new person's data", "UCI 系列 A → D：78.4 → 89.8。"),
         ("图例 · 第 1–2 步", "UCI · 35 real people / Our device · S01 (real) + 5 simulated users from S01 (pipeline check only, not participants) / S01, the real user, as the new person", "第 2 步才出现设备系列（灰）与 S01 黄色菱形；必须说明 5 个是模拟用户。")],
    23: [("标题右侧按钮", "▶ Run  R", "点击或按 R 开始；点按钮不翻页；结束后变成 ↻ Run again。"),
         ("卡 ① 左 · Run 前", "1 · INPUT FILE · uci_p09_rest_fist.txt · 5 s of raw EMG · 8 channels · test participant 09, never used in training · rest → fist", "文件前几行预览（time ch1 … ch8 class），路径 deploy/api/examples/。"),
         ("卡 ① 左 · Run 后", "1 · INPUT · THE REAL FILE · 5,144 rows × 8 channels · label: rest · unlabelled · fist", "同一文件的真实波形逐窗扫描，白框为当前窗口，底部为标签条。"),
         ("卡 ② 中 · Run 前", "2 · RUN · Docker image + one request · docker build … / docker run -p 8000:8000 … / curl -F file=@uci_p09_rest_fist.txt localhost:8000/gesture/predict-file", "在自己电脑上复现的三条命令。"),
         ("卡 ② 中 · Run 后", "2 · RUN · LIVE IN THIS BROWSER · Window k / 50 · 200 × 8 samples → 24 features → standardise → 100 trees · 6 个概率条 · → rest / fist / unknown · confidence … · label: … ✓", "浏览器现场用随机森林逐窗计算（js/simulation.js 的 inferGesture，模型来自 data/simulator-data.js）；虚线是 0.75 拒识阈值。"),
         ("卡 ② 底部 · Run 后", "computed live in this browser · same model file as the API (SHA-256 99f0fff8…) · ✓ matches the API response in 50 / 50 windows", "浏览器结果与导出时记录的 API 返回逐窗比对（概率误差 < 1e-4、判定相同）。"),
         ("卡 ③ 右 · Run 前 / 后", "3 · OUTPUT · JSON → 3 · OUTPUT · JSON, AS THE API RETURNS IT · One answer per window · rest 52% · fist 30% · unknown 18% · 31 / 31 labelled correct · … ms / window", "Run 后为 50 格窗口方阵（颜色 = 预测，✓ = 判对，? = unknown，虚线框 = 不评分）、占比条和一行 JSON。"),
         ("底部流水线 · 第 2 步", "BEHIND EVERY PREDICTION · RUNS ON EACH PUSH · GitHub push to main → GitHub Actions 176 tests → Docker build · SHA-256 check · smoke test → Kubernetes test cluster · 2 replicas → Monitoring /health · /metrics", ".github/workflows/ci-cd.yml 每次推送执行的步骤。")],
    24: [("左上卡", "O3 · ◐ PARTIAL · Predict self-rated fatigue · Elapsed time only 0.526 · 4-channel EMG 0.496 · Majority class 0.215", "Beats the majority class, not the clock · 13 people, macro-F1。"),
         ("右上卡", "O6 · ◐ PARTIAL · Validate on our own two-channel device · 85.8%", "4 gestures, dry electrodes, one real user (S01)；REAL PEOPLE · UCI 35 people: 78.4% → 89.8% with 12 s calibration；SIMULATED USERS · 5 simulated users from S01: pipeline check only。"),
         ("底部条", "MET · FOR REFERENCE · ✓ O1 … ✓ O2 … ✓ O4 … ✓ O5 Deliver an open, reproducible pipeline · 176 tests · FastAPI + Docker · CI/CD to Kubernetes · web lab", "已完成的四项目标，仅作备查，不念。")],
    25: [("第 1 条 · 第 1 步", "1 More people beat more tuning · Classifiers differ by about 0.02 macro-F1; people differ by tens of points. Gesture F1 climbs from 0.56 with 1 training person to 0.82 with 22.", "右侧学习曲线：validation macro-F1 vs training people (log)，横轴 1–22。"),
         ("第 2 条 · 第 2 步", "2 Per-person normalisation is the cheapest gain · 4 s of rest: force beats the baseline for 9 / 9 people. 12 s of gestures: two-channel accuracy 78% → 90%.", "对应第 12、22 页。"),
         ("第 3 条 · 第 3 步", "3 Pick the right baseline · Against \"majority class\" fatigue looked solved; against \"elapsed time\" it is not. We report the negative result.", "对应第 17 页。")],
    26: [("上方小字与大标题", "THANK YOU · Questions?", "致谢与提问。"),
         ("链接 左上", "Code github.com/miemiess/EMG-Insight ↗", "GitHub 仓库。"),
         ("链接 右上", "Web lab miemiess.github.io/EMG-Insight ↗", "网页实验台的项目全览（project.html）。"),
         ("链接 左下", "CI/CD workflow 176 tests · Docker · Kubernetes ↗", "GitHub Actions 上 ci-cd.yml 的运行记录：测试、构建与冒烟测试镜像、部署到 kind 测试集群。"),
         ("链接 右下", "Model demo FastAPI · upload a recording ↗", "模型演示页 model.html（英文）：上传 UCI 记录或用示例，显示请求（curl / Python）、逐窗结果、原始 JSON、/metrics 监控与模型卡。本机 FastAPI 服务在运行时直接调用真实接口（同一页面也在 http://localhost:8000/demo）；没有服务时用同一模型文件在浏览器里计算，并在页面上标明。"),
         ("下方背景", "滚动的肌电波形", "装饰动画。")],
}

# machine-learning concepts each scene shows (chips on the page)
ML = {
    1: ["问题定义：跨用户泛化"], 2: ["信号来源：幅度 ↔ 用力"], 3: ["分类", "回归", "三级评分"],
    4: ["按人分组划分", "数据泄漏", "训练 / 验证 / 测试"], 5: ["问题与用例"],
    6: ["端到端流水线", "标准化只拟合训练集", "基线对照"],
    7: ["特征工程 RMS/MAV/WL", "z 标准化", "随机森林（Bagging 降方差）"],
    8: ["超参数搜索", "验证集选型", "拒识阈值", "贪心特征选择"],
    9: ["冻结模型推理", "推理延迟"],
    10: ["macro-F1", "精确率 / 召回率", "混淆矩阵", "多数类基线", "覆盖率–准确率取舍"],
    11: ["多输出回归", "个人归一化", "因果平滑（不用未来）"],
    12: ["岭回归 vs 随机森林", "RMSE 选型", "逐步改进"],
    13: ["RMSE", "训练均值基线", "逐人评估"],
    14: ["R²", "误差分析", "向均值收缩", "任务重构", "类别平衡"],
    15: ["频域特征", "时序特征", "逻辑回归", "单调约束"],
    16: ["嵌套交叉验证", "小样本评估"], 17: ["强基线", "负面结果"],
    18: ["召回率", "混淆矩阵", "混杂因素"], 19: ["传感器（特征）选择"],
    20: ["LDA", "共享协方差", "留一轮交叉验证", "偏差–方差"],
    21: ["通道消融", "模型对比", "误差来源分析"], 22: ["域偏移", "少量标注校准"],
    23: ["推理流程：特征 → 标准化 → 森林", "拒识阈值", "浏览器内实时推理", "与 API 一致性校验", "模型服务", "容器化", "CI/CD"], 24: ["目标与证据对照"],
    25: ["学习曲线", "基线选择"], 26: [],
}


def split_en(text: str) -> list[str]:
    return re.split(r"(?<=[.?!])\s+(?=[A-Z“\"])", text.strip())


def split_zh(text: str) -> list[str]:
    return re.findall(r"[^。？！]+[。？！]", text.strip())


# eyebrows that the deck fills in from data at run time (as rendered on screen)
EYEBROW_AT_RUNTIME = {
    7: "TASK C · GESTURES · 1 TRAIN · ONE VALIDATION WINDOW · PARTICIPANT 18",
    15: "TASK E · FATIGUE · 1 TRAIN · FEATURES AND MODEL · PARTICIPANT 10 · TRIAL 11 · DELTOID POSTERIOR",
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
        ey = re.search(r'<p class="eyebrow"[^>]*>(.*?)</p>', body, re.S)
        title = re.sub(r"<[^>]+>|\$\{[^}]*\}", "", re.sub(r"<br\s*/?>", " ", h1.group(1))) if h1 else m.group(1)
        out.append({"chapter": m.group(1), "steps": int(m.group(2)), "auto": [int(v) for v in m.group(3).split(",") if v.strip()],
                    "in": m.group(4) or "glide", "title": re.sub(r"\s+", " ", title).strip(), "notes": notes,
                    "eyebrow": EYEBROW_AT_RUNTIME.get(len(out) + 1) or
                    (re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", ey.group(1))).strip().upper() if ey else "")})
    return out


def speaker_of(n: int) -> int:
    return next(s for s, speaker in SPEAKERS.items() if n in speaker[1])


def mmss(sec: float) -> str:
    return f"{int(sec // 60)}:{int(round(sec % 60)):02d}"


def start_of(page: int) -> int:
    """Seconds from the start of the talk to the first word on `page`."""
    handovers = sum(1 for p in HANDOVER if p < page)
    return sum(PAGE_SECONDS[:page - 1]) + handovers * HANDOVER_SECONDS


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
    mlops = "".join(f"<tr><td>{item}</td><td>{where}</td><td>{evidence}</td></tr>" for item, where, evidence in MLOPS)
    coverage = "".join(f"<tr><td>{a}</td><td>{b}</td><td>{c}</td><td>{d}</td></tr>" for a, b, c, d in ML_COVERAGE)
    qa = "".join(f"<tr><td><b>{q}</b></td><td>{html.escape(en)}</td><td>{zh}</td></tr>" for q, en, zh in ML_QA)
    for n, sc in enumerate(scenes, 1):
        offset += sc["steps"]
        img = (OUT / f"step_{offset:02d}.png").as_uri()
        sp = speaker_of(n)
        name, _, _, _, color = SPEAKERS[sp]
        copy = SLIDE_TEXT[n - 1]
        screen = "".join(f"<li><span class='k'>第 {k} 步</span>{s}</li>" if len(SCREEN[n]) > 1 else f"<li>{s}</li>"
                         for k, s in enumerate(SCREEN[n], 1))
        chips = "".join(f"<span class='ml'>{c}</span>" for c in ML[n])
        lines = "".join(f"<tr><td>{html.escape(e)}</td><td>{z}</td></tr>" for e, z in zip(split_en(copy.english), split_zh(copy.chinese)))
        hand = (f"<div class='hand'><b>交接</b>　{HANDOVER[n][0]}<br>{HANDOVER[n][1]}</div>" if n in HANDOVER else "")
        nw = len(copy.english.split())
        tags = "".join(f"<span class='rb'>{m}</span>" for m in marks[n])
        trans = "开场" if n == 1 else TR.get(sc["in"], sc["in"])
        head = (f'<header><span class="no">第 {n} 页 · {SHORT[n - 1]}</span><span class="sp" style="background:{color}">{sp} 号 · {name}</span>'
                f'<span class="ch">{sc["chapter"]}</span><h2>{html.escape(sc["title"])}</h2></header>')
        ey_zh, ti_zh = TITLE_ZH[n]
        inventory = "".join(f"<tr><td>{w}</td><td class='en'>{html.escape(t)}</td><td>{m}</td></tr>" for w, t, m in LAYOUT[n])
        pages.append(f"""
        <section class="page">{head}
          <div class="inv">
            <div class="left"><img src="{img}"><p class="cap">最后一步的画面（演示网址 <code>present.html#{n}.{sc['steps']}</code>）</p>
              <h3>按键顺序：每按一次 → / 空格出现什么</h3><ul class="pts">{screen}</ul></div>
            <div class="right"><table class="ttl"><tr><th></th><th>屏幕原文</th><th>中文意思</th></tr>
                <tr><td>小标题</td><td class="en">{html.escape(sc['eyebrow'])}</td><td>{ey_zh}</td></tr>
                <tr><td>大标题</td><td class="en"><b>{html.escape(sc['title'])}</b></td><td><b>{ti_zh}</b></td></tr></table>
              <h3>屏幕上的每个部分（从左上到右下）</h3>
              <table class="lay"><tr><th style="width:17%">位置 · 出现时机</th><th style="width:47%">屏幕原文</th><th>是什么 / 数据从哪来</th></tr>{inventory}</table></div>
          </div>
        </section>
        <section class="page">{head}
          <div class="talk">
            <div><div class="meta">
              <span>开讲 <b>{mmss(start_of(n))}</b></span><span>按键 <b>{sc['steps']}</b> 次</span><span>排练时长 <b>{mmss(PAGE_SECONDS[n - 1])}</b></span>
              <span>讲稿 <b>{nw}</b> 词 · 约 <b>{round(nw / PAGE_SECONDS[n - 1] * 60)}</b> 词/分</span><span>进入方式 <b>{trans}</b></span></div>
              <div class='tags'>{tags}</div>
              <h3>机器学习知识点</h3><div class="chips">{chips or '<span class="muted">—</span>'}</div>{hand}</div>
            <div><h3>讲解思路</h3><p class="detail">{copy.detail}</p></div>
          </div>
          <table class="script"><tr><th>现场英文讲稿</th><th>中文对照</th></tr>{lines}</table>
        </section>""")
    css = """
    @page{size:A4 landscape;margin:11mm 12mm}
    body{font-family:"Microsoft YaHei","Segoe UI",sans-serif;color:#1f2933;margin:0;font-size:10pt}
    .page{break-after:page;height:186mm;display:flex;flex-direction:column;overflow:hidden}
    .cover h1{font-size:26pt;color:#0f766e;margin:3mm 0 2mm}.cover p{color:#475569}
    table{border-collapse:collapse;width:100%;margin:4mm 0;font-size:9.5pt}
    th,td{border:.6pt solid #cbd5e1;padding:2.2mm 3mm;text-align:left;vertical-align:top}th{background:#e6f2f1;color:#134e4a}
    .keys{display:grid;grid-template-columns:repeat(4,1fr);gap:3mm;margin-top:3mm}
    .keys div{border:.6pt solid #cbd5e1;border-radius:3mm;padding:2.5mm 3mm;font-size:9.5pt}.keys b{display:block;color:#0f766e;font-size:11pt}
    header{display:flex;align-items:center;gap:3mm;border-bottom:1.2pt solid #0f766e;padding-bottom:1.5mm;margin-bottom:2.5mm}
    header h2{font-size:13pt;margin:0 0 0 2mm}
    .no{font:700 13pt Georgia,"Microsoft YaHei";color:#0f766e}.sp{color:#fff;border-radius:2mm;padding:.8mm 3mm;font-weight:700;font-size:9.5pt}
    .ch{font:8.5pt Consolas,monospace;letter-spacing:.15em;color:#64748b}
    .body{display:grid;grid-template-columns:1.05fr 1fr;gap:5mm;min-height:0}
    .left img{width:100%;border-radius:2mm;border:.6pt solid #cbd5e1}
    .meta{display:flex;flex-wrap:wrap;gap:1mm 4mm;margin-top:1.5mm;font-size:8.6pt;color:#475569}.meta b{color:#0f172a}
    code{font:8pt Consolas,monospace;background:#f1f5f9;padding:0 1mm;border-radius:1mm}
    .hand{margin-top:2mm;padding:1.8mm 3mm;border-left:3pt solid #f59e0b;background:#fff7e6;font-size:8.8pt;line-height:1.45}
    h3{font-size:10pt;color:#134e4a;margin:0 0 1mm}
    .pts{margin:0 0 2.5mm;padding-left:4mm;font-size:8.7pt}.pts li{margin-bottom:1mm;line-height:1.45}
    .k{display:inline-block;font-weight:700;color:#0f766e;margin-right:1.5mm}
    .detail{margin:0 0 2.5mm;font-size:8.7pt;line-height:1.5;color:#334155}
    .chips{display:flex;flex-wrap:wrap;gap:1.2mm}.ml{font-size:8.2pt;background:#eef2ff;color:#3730a3;border:.6pt solid #c7d2fe;border-radius:2mm;padding:.3mm 2mm}
    .muted{color:#94a3b8}
    .inv{display:grid;grid-template-columns:118mm 1fr;gap:5mm;min-height:0}
    .cap{font-size:7.8pt;color:#64748b;margin:1mm 0 2.5mm}
    .ttl,.lay{margin:0 0 2.5mm;table-layout:fixed}.ttl td,.ttl th,.lay td,.lay th{padding:1.1mm 2mm;font-size:8.2pt;line-height:1.38}
    .ttl tr>*:first-child{width:12%;white-space:nowrap}.ttl tr>*:nth-child(2){width:50%}
    td.en{font-family:"Segoe UI",sans-serif;color:#0f172a}.lay td:first-child{color:#0f766e;font-weight:700}
    .talk{display:grid;grid-template-columns:1fr 1.35fr;gap:6mm}.talk .detail{font-size:9.2pt;line-height:1.6}
    .talk h3{margin-top:2mm}.talk .chips{margin-bottom:2mm}
    .script{margin:3mm 0 0;font-size:9.4pt;table-layout:fixed}.script td{padding:1.6mm 2.5mm;line-height:1.5}.script th{padding:1.2mm 2.5mm}
    .script td:first-child{color:#0f172a}.script td:last-child{color:#475569}
    .tags{margin-top:1.5mm}.rb{display:inline-block;font-size:8pt;background:#ecfdf5;color:#065f46;border:.6pt solid #a7f3d0;border-radius:2mm;padding:.3mm 2mm;margin:0 1.5mm 1.2mm 0}
    .doc h2{font-size:15pt;color:#0f766e;margin:0 0 2mm}.doc h3{margin-top:3mm}.doc td{padding:1.5mm 2.5mm;font-size:8.8pt}.doc ul{margin:0;padding-left:4mm}
    .doc p,.doc li{line-height:1.5;font-size:9.4pt}.nowrap td:nth-child(2){white-space:nowrap}
    .cover td{padding:1.5mm 3mm}.cover table{margin:3mm 0}.cover .keys{margin-top:2mm}.two{display:grid;grid-template-columns:1fr 1fr;gap:6mm}
    .doc .qa td,.doc .qa th{padding:1.1mm 2.5mm}
    .warn{border-left:3pt solid #b91c1c;background:#fef2f2;padding:2mm 3.5mm;font-size:9.2pt}
    .ok{border-left:3pt solid #0f766e;background:#ecfdf5;padding:2mm 3.5mm;font-size:9.2pt}
    """
    cover = f"""
    <section class="page cover"><h1>EMG-Insight · 六人演讲排练指南</h1>
      <p>26 个演示页面，按六个连续章节交接。5 号 Ma Mingyang 主讲原创设备、实测与校准；6 号 Han Yuchen 从第 23 页开始，点 Run 让浏览器现场跑一次真实预测并收尾。项目开发贡献见报告附录 B。</p>
      <table><tr><th>讲者</th><th>演示页</th><th>内容</th><th>上台时间</th><th>用时</th><th>问答优先接题</th></tr>{overview}</table>
      <p><b>总时长 {mmss(elapsed)}</b>　页面讲解 {mmss(sum(PAGE_SECONDS))}，5 次交接各 5 秒。距离 13:00 还留 {LIMIT_SECONDS - elapsed} 秒。之后另有 2:00 问答。</p>
      <div class="keys"><div><b>→ / 空格</b>推进当前页的动画</div><div><b>F</b>全屏</div><div><b>C</b>按实际页码跳转</div><div><b>手动播放</b>本指南给出现场节奏</div></div>
      <p>每个演示页占两页：<b>内容页</b>写明屏幕上到底有什么——截图、小标题与大标题的中英对照、从左上到右下每个部分的屏幕原文与含义、数据来源，以及每按一次键出现的内容；<b>讲法页</b>给出计时、讲解思路、<b>机器学习知识点</b>和<b>逐句对照的英文讲稿与中文翻译</b>。讲稿按不超过 {MAX_WPM} 词/分钟编写。翻到每段最后一页，读橙色交接句并递交翻页笔。</p>
    </section>"""
    course = f"""
    <section class="page doc"><h2>课程要求与展示证据</h2>
      <p>项目展示与 demo 共 13 分钟，问答 2 分钟。老师要求所有成员参与，本组安排六人各有发言。总评技术 50、展示 20、报告 30。</p>
      <div class="two"><div><h3>展示五项各 4 分</h3><table class="nowrap"><tr><th>评分项与判断依据</th><th>分</th><th>演示页</th></tr>{rubric}</table>
      <p>第 9 页让观众读懂测试者回放，第 19 页展示原创采集设备，第 23 页点 Run 让浏览器用与 API 同一个模型文件现场处理真实文件，并展示打包、部署与 CI/CD。介绍外部数据时说出数据集名称；第 21–22 页交代实测者和模拟样本的各自来源。</p></div>
      <div><h3>六项工程要求</h3><table class="nowrap"><tr><th>要求</th><th>位置</th><th>证据</th></tr>{mlops}</table></div></div></section>
    <section class="page doc"><h2>机器学习知识覆盖评估</h2>
      <div class="ok"><b>结论：</b>机器学习内容不缺页面，缺的是“讲出来”。完整流程（问题类型 → 按人划分 → 特征 → 模型 → 验证选型 → 留出测试 → 基线 → 误差分析 → 交付）都在幻灯片上；原讲稿常常只报数值，没有说出调了哪些超参数、指标是什么意思、为什么选这个模型。本版只改讲稿、不加页，因为全场只剩约 35 秒余量。</div>
      <table><tr><th style="width:20%">知识点</th><th style="width:10%">演示页</th><th>幻灯片上怎样呈现</th><th style="width:30%">评估与本版改动</th></tr>{coverage}</table>
</section>
    <section class="page doc"><h2>现场操作与排练</h2><div class="two"><div>
      <h3>第 23 页：在网页内点 Run，不切 Swagger</h3>
      <ul><li><b>为什么保留这一页：</b>它是课程“Serving / Deployment：FastAPI 轻量演示”和工程要求 d、e、f（打包、部署、CI/CD）在演示中唯一的出处。</li>
      <li><b>为什么不切 Swagger、不请评委操作：</b>退出全屏、等容器、请人上前都费时，一次卡顿就用掉全场约 35 秒余量。</li>
      <li><b>现在的做法：</b>点 Run（或按 R），浏览器用与 API 同一个模型文件（SHA-256 99f0fff8…）现场计算 uci_p09_rest_fist.txt 的 50 个窗口，并与记录的接口返回逐窗比对，屏幕显示 50 / 50 一致，约 7 秒结束。<code>present_api.py</code> 导出输入与接口返回，<code>test_api.py</code> 在 Python 中复算核对。</li>
      <li><b>排练：</b>网址加 <code>?run</code> 进入本页即运行；“↻ Run again”重跑。Run 不翻页，讲完按 → 进入流水线。</li></ul>
      <h3>开场前准备 · Ma Mingyang</h3><p>在项目根目录构建并启动服务，供问答时演示（最后一页的 Model demo 会自动连上它）：</p>
      <p><code>docker build -f deploy/api/Dockerfile -t emginsight-api .</code><br><code>docker run --rm -p 8000:8000 emginsight-api</code></p>
      <p>打开 <code>http://localhost:8000/demo</code>，状态栏应显示 Connected to the FastAPI service；点 Use example → Run inference 试一次，标签页放在演示页之后。Swagger 在 <code>/docs</code>。</p></div>
      <div><h3>三个计时点</h3><p>{mmss(start_of(11))} 开始指力，{mmss(start_of(19))} 进入原创设备，{mmss(start_of(23))} 进入复现一次预测。超时时，第 14 页只讲分档提升，第 20 页只讲按轮留出，第 25 页只保留最强基线的教训。</p>
      <h3>问答 2 分钟</h3><p>由首页“问答优先接题”对应的成员先答：一句结论、一条证据；其他成员按需要补充。Han Yuchen 引入问答。手势交 Gao Ruiyan，指力交 Wei Xin，疲劳交 Li Ji，硬件交 Ma Mingyang；复现与部署由 Li Ji 补充，必要时切到预开的模型演示页（localhost:8000/demo）点 Run inference。</p>
      <div class="warn">第 23 页的 31/31 只是一段 5 秒短记录；任何时候引用都要同时说出总体结果 77.61%（7 名留出者）。</div></div></div>
      <h3>机器学习追问：不在幻灯片上、提前准备的四个回答</h3>
      <table class="qa"><tr><th style="width:13%">问题</th><th>英文回答</th><th style="width:36%">中文对照</th></tr>{qa}</table></section>
    <section class="page doc"><h2>交接与现场提示</h2><table>
      <tr><th>时刻</th><th>交接页</th><th>谁交给谁</th><th>英文交接句</th><th>中文对照</th></tr>
      {"".join(f"<tr><td>{mmss(start_of(p + 1) - HANDOVER_SECONDS)}</td><td>第 {p} 页后</td><td>{SPEAKERS[i+1][0]} → {SPEAKERS[i+2][0]}</td><td>{en}</td><td>{zh}</td></tr>" for i, (p, (en, zh)) in enumerate(HANDOVER.items()))}</table>
      <h3>核心展示 · Ma Mingyang</h3><p>第 19–22 页展示实物、双电极、实测结果与校准。第 22 页讲完后交给 Han Yuchen。</p><h3>轻量结尾 · Han Yuchen</h3><p>第 23 页点 Run 让浏览器现场跑一次真实预测（不切 Swagger）；第 24–26 页简述局限、总结、致谢。四页共 {mmss(sum(PAGE_SECONDS[22:]))}。</p>
      <h3>结果的三个限定</h3><p>手势的 93.6% 只针对被接受的已知窗口；疲劳的 0.496 低于时长基线 0.526；自制硬件 85.8% 来自一名真实使用者跨轮测试，另外 5 个是由其记录生成的模拟用户。提到部署时说明已在 Kubernetes 的 kind 测试集群验证。</p>
    </section>"""
    return f"<!doctype html><html lang='zh-CN'><meta charset='utf-8'><title>EMG-Insight PPT guide</title><style>{css}</style><body>{cover}{course}{''.join(pages)}</body></html>"


def check(scenes) -> None:
    assert len(scenes) == len(SLIDE_TEXT) == len(PAGE_SECONDS) == len(SCREEN) == len(ML) == len(TITLE_ZH) == len(LAYOUT) == 26
    assert [n for _, numbers, _, _, _ in SPEAKERS.values() for n in numbers] == list(range(1, 27))
    assert sum(PAGE_SECONDS) + HANDOVER_SECONDS * len(HANDOVER) <= LIMIT_SECONDS
    for n, (sc, copy) in enumerate(zip(scenes, SLIDE_TEXT), 1):
        assert len(SCREEN[n]) == sc["steps"], f"page {n}: {len(SCREEN[n])} screen notes for {sc['steps']} steps"
        en, zh = split_en(copy.english), split_zh(copy.chinese)
        assert len(en) == len(zh), f"page {n}: {len(en)} English vs {len(zh)} Chinese sentences"
        wpm = len(copy.english.split()) / PAGE_SECONDS[n - 1] * 60
        assert wpm <= MAX_WPM, f"page {n}: {wpm:.0f} words per minute"


def main() -> int:
    scenes = deck()
    check(scenes)
    if len(list(OUT.glob("step_*.png"))) < sum(s["steps"] for s in scenes):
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
