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
from pathlib import Path

from present_pdf import OUT, ROOT, WEB, browser

PDF = ROOT / "docs" / "PPT_guide.pdf"

# which speaker presents which scenes: one speaker per part (intro, gestures, force, fatigue, device + wrap-up)
SPEAKERS = {1: range(1, 7), 2: range(7, 11), 3: range(11, 15), 4: range(15, 19), 5: range(19, 27)}
TARGET = {1: 180, 2: 180, 3: 120, 4: 120, 5: 180}          # seconds per speaker, as agreed (13:00 in total)
WPM = 140                                                  # speaking rate the auto times in present-deck.js assume
COLORS = {1: "#2e7d32", 2: "#1565c0", 3: "#ef6c00", 4: "#8e24aa", 5: "#00838f"}
HANDOVER = {6: "交给 Speaker 2：“<i>[name]</i> will now take this pipeline through its first task: gestures.”",
            10: "交给 Speaker 3：“<i>[name]</i> shows the same steps for finger force.”",
            14: "交给 Speaker 4：“<i>[name]</i> asks a harder question: can EMG tell how tired someone is?”",
            18: "交给 Speaker 5：“Finally, <i>[name]</i> shows the device we built and wraps up.”"}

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
    ("(a) 问题定义与用例", "有", "第 1、5 页；报告第 1 章", ""),
    ("(b) 特征工程与数据清洗", "有", "第 4、6、7、11、15 页", "带通滤波、按人划分、静息归一化、个人基线"),
    ("(c) 可复现的模型开发与评估", "有", "第 6、8、12、16、23 页", "固定种子 42、模型卡 + SHA-256、172 项测试、验证集选型、在留出参与者上评估"),
    ("(d) 打包：Docker 镜像 + API 封装（FastAPI/Flask）", "有", "第 23 页", "FastAPI 服务 <code>src/emginsight/serving</code>（手势、疲劳接口，/health、/metrics、/docs）；<code>deploy/api/Dockerfile</code>；另有 4 个批量推理镜像"),
    ("(e) 部署（SageMaker / EC2 / EKS / Kubernetes）", "有", "第 23 页", "<code>deploy/k8s/</code>（2 副本、探针、HPA）；CI 每次推送部署到 kind 集群并测试；配置 KUBE_CONFIG 密钥后同一流程部署到 EKS 等真实集群"),
    ("(f) CI/CD（GitHub Actions）", "有", "第 23 页", "<code>.github/workflows/ci-cd.yml</code>：测试 → 构建镜像与冒烟测试 → 发布 GHCR → Kubernetes 部署"),
]

# what each speaker must get across, and which marks it earns
BRIEF = {
    1: ("Problem Understanding · Dataset & Methodology · MLOps (a)(b)(c)",
        ["开口请大家想象第一次戴上传感器的人：模型能否读懂从没见过的人", "EMG 是什么（动画 + 真实信号 18 倍）", "四个问题 → 四份数据", "<b>按人划分</b>，测试者不进入训练和选型（防泄漏）", "社会价值：独立、可及、康复", "一条公共流水线，后面每个任务复用"]),
    2: ("Dataset & Methodology · Evaluation & Results · Model Demonstration",
        ["训练：窗口 → 24 个特征 → 只用训练统计标准化 → 随机森林", "选择：只用 7 名验证者，12 个候选差距小", "阈值与通道也在验证集上定，然后冻结", "<b>冻结模型回放 = 模型演示</b>，与网页实验台一致", "留出用户：0.773 vs 0.049；先指一个误判（桡偏 → 伸腕 89 次）；每 100 个窗口接受约 59 个，其中 93.6% 正确"]),
    3: ("Dataset & Methodology · Evaluation & Results",
        ["回归 10 个输出，72 个输入", "选择：每人先静息 4 秒，用本人静息作参照，验证误差 79.4 → 73.9 → 71.7（72 个候选只作副标题）", "一次按压：时机跟得上、峰值偏低约四分之一；测试 73.2 vs 83.5，9/9 人优于基线", "<b>误差分析</b>：逐传感器 R²，7–10 号能跟、1–6 号很弱", "<b>任务重构</b>：直接分三档 0.511 vs 回归后分档 0.376"]),
    4: ("Dataset & Methodology · Evaluation & Results",
        ["中位频率下降 = 疲劳信号；个人基线；60 个输入", "<b>嵌套 4 折交叉验证</b>：13 人每人测一次，选型在每折内重做", "先亮总体对照：时长 0.526 &gt; 四路肌电 0.496（macro-F1），再讲单场为何不同", "第 17、18 页连讲：<b>过渡期召回率 22%</b>——受试者报告“开始累”时模型常已判为“累”；下一轮加入休息与恢复阶段"]),
    5: ("Model Demonstration · Team Effort & Originality · MLOps (c)(d)",
        ["自制设备（原创）+ 视频演示", "LDA 一句话原理；85.8%；瓶颈在电极", "换人校准 12 秒 +11 个百分点；设备队列 = 1 名实测 + 5 名仿真（仿真要说 simulated）", "复现一次预测：输入文件 → docker run + curl → JSON 输出 31/31；模型卡、172 项测试、Kubernetes 作旁证", "目标只讲两项部分完成；三点结论、提问——每页一两句即可"]),
}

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
    23: ["标题 How to reproduce a prediction：选一条实际路径讲清——输入 uci_p09_rest_fist.txt（测试参与者 09，静息 → 握拳）", "运行：docker build / docker run，再 curl 上传到 /gesture/predict-file；输出 JSON：50 个窗口，静息 52%、握拳 30%、未知 18%，有标注的 31 窗全对", "第 2 步：底部动态流水线作旁证（数据包持续流过 GitHub → Actions 172 项测试 → Docker 构建、SHA-256 校验与冒烟测试 → Kubernetes 2 副本 → /health、/metrics 监控），指着流动的线讲一句即可"],
    24: ["上排两张大卡只讲两项部分完成——疲劳模型仍低于时间基线（柱图），设备目前完成单人实测 85.8%；下排四项已完成仅作备查，不念"],
    25: ["多采人比多调参有效", "按人归一化 / 校准最便宜", "选对基线会改变结论"],
    26: ["全部开放；致谢，进入提问；可现场打开网页实验台演示"],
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
    return next(s for s, r in SPEAKERS.items() if n in r)


def mmss(sec: float) -> str:
    return f"{int(sec // 60)}:{int(round(sec % 60)):02d}"


def build_html(scenes) -> str:
    offset, pages = 0, []
    totals = {s: 0 for s in SPEAKERS}
    words = {s: 0 for s in SPEAKERS}
    for n, sc in enumerate(scenes, 1):
        totals[speaker_of(n)] += sum(sc["auto"])
        words[speaker_of(n)] += sum(len(t.split()) for t in sc["notes"])
    marks = {n: [r[0] for r in RUBRIC if n in r[2]] for n in range(1, len(scenes) + 1)}
    TR = {"glide": "上下滑入", "pan": "横移", "morph": "卡片形变", "dive": "镜头推近", "pullback": "镜头拉远", "wipe": "章节色带擦除", "iris": "圆形展开"}
    overview = "".join(
        f"<tr><td><b style='color:{COLORS[s]}'>Speaker {s}</b></td><td>第 {r.start}–{r.stop - 1} 页</td>"
        f"<td>{' → '.join(SHORT[i - 1] for i in r)}</td><td><b>{mmss(TARGET[s])}</b></td><td>{mmss(totals[s])}</td>"
        f"<td>{words[s]} / {TARGET[s] * WPM // 60}</td></tr>" for s, r in SPEAKERS.items())
    rubric = "".join(f"<tr><td><b>{a}</b><br><small>{b}</small></td><td>4</td><td>{'、'.join(map(str, c))}</td></tr>" for a, b, c in RUBRIC)
    stc = {"有": "#15803d", "部分": "#b45309", "缺": "#b91c1c"}
    mlops = "".join(f"<tr><td>{a}</td><td><b style='color:{stc[b]}'>{b}</b></td><td>{c}</td><td>{d}</td></tr>" for a, b, c, d in MLOPS)
    brief = "".join(
        f"<tr><td><b style='color:{COLORS[k]}'>Speaker {k}</b><br>{mmss(TARGET[k])} · 约 {TARGET[k] * WPM // 60} 词</td>"
        f"<td>{'；'.join(v[1])}</td><td><small>{v[0]}</small></td><td>{words[k]} 词 · {mmss(totals[k])}</td></tr>" for k, v in BRIEF.items())
    for n, sc in enumerate(scenes, 1):
        offset += sc["steps"]
        img = (OUT / f"step_{offset:02d}.png").as_uri()
        sp = speaker_of(n)
        notes = "".join(f"<li><span class='k'>第 {i + 1} 步</span>{html.escape(t)}</li>" for i, t in enumerate(sc["notes"]))
        points = "".join(f"<li>{p}</li>" for p in POINTS.get(n, []))
        hand = f"<div class='hand'>{HANDOVER[n]}</div>" if n in HANDOVER else ""
        nw = sum(len(t.split()) for t in sc["notes"])
        tags = "".join(f"<span class='rb'>{m}</span>" for m in marks[n])
        trans = "开场" if n == 1 else TR.get(sc["in"], sc["in"])
        pages.append(f"""
        <section class="page">
          <header><span class="no">第 {n} 页 · {SHORT[n - 1]}</span><span class="sp" style="background:{COLORS[sp]}">Speaker {sp}</span>
            <span class="ch">{sc['chapter']}</span><h2>{html.escape(sc['title'])}</h2></header>
          <div class="body">
            <div class="left"><img src="{img}"><div class="meta">
              <span>按键 <b>{sc['steps']}</b> 次</span><span>建议时长 <b>{mmss(sum(sc['auto']))}</b></span><span>讲稿 <b>{nw}</b> 词</span><span>进入方式 <b>{trans}</b></span>
              <span>跳转 <code>present.html#{n}.1</code></span></div><div class='tags'>{tags}</div>{hand}</div>
            <div class="right"><h3>讲什么</h3><ul class="pts">{points}</ul>
              <h3>英文讲稿（按 N 可在演示中查看）</h3><ol class="notes">{notes}</ol></div>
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
    <section class="page cover"><h1>EMGInsight · 演示讲解指南</h1>
      <p>英文演示 <code>demo/web/present.html</code>（公开地址 https://miemiess.github.io/ML_GruopWork/present.html），共 {len(scenes)} 页、{offset} 步，按预设节奏约 {mmss(sum(sum(s['auto']) for s in scenes))}（每步的自动播放时长之和，实际讲解时长以排练计时为准，另加约 5 秒 × 交接次数）。截图为每页最后一步的完整画面。</p>
      <table><tr><th>讲者</th><th>负责页码</th><th>内容</th><th>分配</th><th>预设时长</th><th>讲稿词数 / 预算</th></tr>{overview}</table>
      <div class="keys">
        <div><b>→ / 空格 / 单击</b>下一步（翻页笔可用）</div><div><b>← / PageUp</b>上一步，转场反向播放</div>
        <div><b>F</b>全屏</div><div><b>N</b>讲者备注与计时（排练或副屏用）</div>
        <div><b>` 或 C</b>控制台：跳转任意页、重播当前步骤</div><div><b>A</b>自动播放（录备份视频）</div>
        <div><b>地址 #页.步</b>例如 present.html#9.2 直接打开</div><div><b>备份</b>本地双击 present.html 可离线播放；另备录屏视频</div>
      </div>
      <p style="margin-top:5mm">交接建议：每位讲者讲完最后一页后说一句交接语（见第 {"、".join(map(str, HANDOVER))} 页），下一位接过翻页笔继续，无需切换窗口。</p></section>"""
    course = f"""
    <section class="page doc"><h2>一 · 对照课程要求</h2>
      <p>每组 15 分钟 = <b>13 分钟讲解与演示</b> + 2 分钟问答；所有组员都要参与展示。总分：技术 50、展示 20、报告 30（报告 12 月 7 日 23:59 截止，每组一份）。</p>
      <div class="two"><div><h3>展示评分（每项 4 分）→ 拿分的页</h3>
        <table><tr><th>评分项</th><th>分</th><th>页码</th></tr>{rubric}</table>
        <p><small>“Model Demonstration” 要求一个可以测试或交互的系统。第 9 页回放与网页实验台一致；建议问答时现场打开网页实验台，让老师自己选一名测试者。</small></p></div>
      <div><h3>端到端 ML 项目六项要求（邮件）</h3>
        <table><tr><th>要求</th><th>现状</th><th>在哪里讲</th><th>说明</th></tr>{mlops}</table>
        <div class="warn">讲 (e) 时说清楚：每次推送都自动部署到 CI 里的 Kubernetes 测试集群；没有长期运行的公有云实例。问答时可现场运行 <code>docker run -p 8000:8000</code> 后打开 /docs 演示接口。</div></div></div>
    </section>
    <section class="page doc"><h2>二 · 讲稿编写指南</h2>
      <div class="two"><div>
        <h3>时长与字数</h3><ul>
          <li>演示里的自动时长按 <b>{WPM} 词/分钟</b> 由讲稿字数换算；英文讲解舒适语速 130–150 词/分钟。</li>
          <li>每位讲者的预算 = 分配时长 × {WPM} 词，留出约 5 秒交接；超出预算就删例子，不要加快语速。</li>
          <li>每页先记住 <b>一个数字 + 一个结论</b>，讲稿是参考，不要逐字念。</li></ul>
        <h3>每页的结构</h3><ul>
          <li><b>结论先行</b>：标题就是结论，第一句把它说出来。</li>
          <li><b>指着图讲证据</b>：每个数字都要带对照——基线、验证集还是测试集（留出参与者）。</li>
          <li><b>一句过渡</b>引出下一页。</li></ul>
        <h3>每个任务讲同样四步</h3><ul>
          <li>训练（数据如何变成特征和模型）→ 选择（只用验证者）→ 产出（测试集一次）→ 误差分析（哪里失败、为什么）。</li>
          <li>这四步分别对应 Dataset &amp; Methodology 与 Evaluation &amp; Results 两项评分。</li></ul>
      </div><div>
        <h3>用词与诚实</h3><ul>
          <li>说 “people the model has never seen”；macro-F1、accuracy、RMSE 不混用。</li>
          <li>负面结果（疲劳不如时长）和局限（设备只有一人）要主动说；仿真数据一定说 “simulated”。</li>
          <li>不说没做的事：部署是 CI 中的 Kubernetes 测试集群，不要说成长期在线的云服务。</li></ul>
        <h3>排练与问答</h3><ul>
          <li>按 N 打开讲者备注与计时；全组至少两次完整计时排练，总时长不超过 13:00。</li>
          <li>每人负责回答自己章节的问题；6 人组只有 5 位讲者时，请第 6 位成员负责现场演示网页实验台和控制翻页，确保“所有组员参与”。</li></ul>
        <h3>交接语</h3><ul><li>一句、5 秒以内：点名下一位并预告他讲什么（各讲者最后一页有示例）。</li></ul>
      </div></div>
    </section>
    <section class="page doc"><h2>三 · 每位讲者必须讲到</h2>
      <table class="brief"><tr><th style="width:16%">讲者 · 分配 · 词数预算</th><th>要点（按顺序）</th><th style="width:20%">对应评分</th><th style="width:11%">当前讲稿</th></tr>{brief}</table>
    </section>"""
    return f"<!doctype html><html lang='zh-CN'><meta charset='utf-8'><title>EMGInsight PPT guide</title><style>{css}</style><body>{cover}{course}{''.join(pages)}</body></html>"


def main() -> int:
    scenes = deck()
    assert len(scenes) == len(POINTS), f"{len(scenes)} scenes but {len(POINTS)} key-point entries"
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
