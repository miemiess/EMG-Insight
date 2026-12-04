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

# which speaker presents which scenes (contiguous blocks, about three minutes each)
SPEAKERS = {1: range(1, 7), 2: range(7, 12), 3: range(12, 19)}
COLORS = {1: "#2e7d32", 2: "#1565c0", 3: "#8e24aa"}
HANDOVER = {6: "交给 Speaker 2：“Next, <i>[name]</i> will show how the models perform on new people.”",
            11: "交给 Speaker 3：“<i>[name]</i> will now show what happened when we used the device on a real person.”"}

SHORT = ["开场", "问题", "社会价值", "数据", "流程", "手势回放", "模型选择", "拒识与通道", "指力", "疲劳",
         "自制设备", "S01 实测", "换人校准", "交付与监控", "目标达成", "三点结论", "建议与局限", "结束与提问"]

# what to get across on each scene (Chinese key points for the speaker)
POINTS = {
    1: ["自我介绍：第 12 组，项目名 EMGInsight", "一句话问题：模型能否看懂一个从没见过的人在做什么", "范围：三个公开数据集 + 一台自制双通道设备"],
    2: ["同一个握拳，两个人的 8 路信号差别很大", "为什么重要：辅助控制、康复监测；为什么难：电极位置、皮肤、脂肪、解剖都不同", "核心规则：所有成绩只在“没见过的人”身上评分"],
    3: ["五类真实用户：肌无力手部助力、手势无线操控、断肢假手、居家康复、健身质量与疲劳", "第 2 步：每类用户对应本项目的部件——手势 C、指力 D、疲劳 E、自制设备 G", "他们都是新用户，所以我们坚持只在未见用户上评分"],
    4: ["UCI 手势 36 人 8 通道；putEMG-Force 44 人 24 通道；Zenodo 疲劳 13 人", "第 2 步：自制双通道设备，从 8 路到 2 路是最大的挑战", "所有任务同一套流程：按人划分 → 分窗 → RMS·MAV·WL → 比较模型 → 对照基线测一次"],
    5: ["七个阶段，从原始记录到可交付模型", "第 2 步：重点讲“先按人划分再分窗”，动画里 36 个用户落入训练 / 验证 / 测试", "第 3 步：可复现与交付——163 项测试、4 个 Docker 镜像、种子 42、模型卡 SHA-256"],
    6: ["测试用户 09 的真实 8 路信号回放，绿框是模型当前看的 200 点窗口", "右侧 6 类概率随窗口变化：先静息、后握拳", "第 2 步：每个窗口 → 24 个特征 → 标准化 → 随机森林 → 6 个概率，计算不到 1 毫秒"],
    7: ["12 个候选模型在验证用户上只差约 0.02，分类器选择影响很小", "第 2 步：7 名测试用户 macro-F1 0.773，多数类基线 0.049", "第 3 步：逐用户差异很大——难点在人，不在模型"],
    8: ["错误集中在用到相同肌肉的动作，例如桡偏被判为腕伸 89 次", "第 2 步：置信度低于 0.75 时回答“不知道”：被接受的准确率 93.6%，覆盖 59%", "第 3 步：通道数——4 路保留大部分效果，2 路损失大，引出自制设备要解决的问题"],
    9: ["用户 46 的 FORCE_7：起落时机跟得上，峰值偏低", "第 2 步：开头 4 秒静息校准是最有效的改进：79.4 → 73.9 → 71.7；测试 73.2 对基线 83.5", "第 3 步：9 名测试用户全部优于基线"],
    10: ["自评疲劳只升不降；三条色带：自评、肌电模型、只看时长", "第 2 步：肌电 0.496 没超过“只看时长”的 0.526——如实报告负面结果", "选对基线和选对模型一样重要"],
    11: ["自制设备：ESP32-S3 + ADS1292R，2000 Hz，32 万样本只丢 2 个；播放演示视频", "第 2 步：UCI 28 种两电极组合中 0° + 135° 最好（89.8%），最差 77.2%", "上位机引导采集：贴放检查 → 信号检查 → 5 轮 × 4 个动作 → 当场评分"],
    12: ["一名组员、干电极：四类手势 85.8%", "第 2 步：掌侧噪声是背侧的 18 倍并混入心电，只用背侧反而 86.9%", "第 3 步：结论——瓶颈在电极，不在模型；下一步用凝胶电极、焊接线"],
    13: ["只有一名实测者，所以用 UCI 35 名真实受试者的同两位置估计换人效果", "不校准 78.4% → 新用户录 12 秒校准 89.8%（+11.4）", "第 2 步：仿真用户由 S01 生成，只用于检验流程，必须说明“simulated”"],
    14: ["这门课叫 Production Ready ML：每个模型都能交付", "模型卡 + SHA-256、4 个 Docker 批量推理镜像、交互网页、163 项测试", "第 2 步：上线监控——延迟约 0.5 ms/窗、输入漂移告警、“未知”比例、设备健康"],
    15: ["对照提案目标 O1–O6：4 项达成，2 项部分达成", "疲劳未超过时长基线、设备只有一名实测者，作为局限明确说出"],
    16: ["一：难点在人，不在模型", "二：校准便宜又有效（4 秒静息、12 秒动作）", "三：选对基线会改变结论"],
    17: ["建议：每次使用先校准；手势配合拒识；指力只作粗略指示；疲劳暂不上线", "第 2 步：局限——测试人数少、只有健康成年人、离线评估、设备一人；下一步 10+ 名志愿者、凝胶电极、跨天两次"],
    18: ["代码、测试、Docker、网页和预训练模型都公开，可复现", "致谢并进入提问；网页实验台可现场演示"],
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
    for n, sc in enumerate(scenes, 1):
        totals[speaker_of(n)] += sum(sc["auto"])
    TR = {"glide": "上下滑入", "pan": "横移", "morph": "卡片形变", "dive": "镜头推近", "pullback": "镜头拉远", "wipe": "章节色带擦除", "iris": "圆形展开"}
    overview = "".join(
        f"<tr><td><b style='color:{COLORS[s]}'>Speaker {s}</b></td><td>第 {r.start}–{r.stop - 1} 页</td>"
        f"<td>{' → '.join(SHORT[i - 1] for i in r)}</td><td>{mmss(totals[s])}</td></tr>" for s, r in SPEAKERS.items())
    for n, sc in enumerate(scenes, 1):
        offset += sc["steps"]
        img = (OUT / f"step_{offset:02d}.png").as_uri()
        sp = speaker_of(n)
        notes = "".join(f"<li><span class='k'>第 {i + 1} 步</span>{html.escape(t)}</li>" for i, t in enumerate(sc["notes"]))
        points = "".join(f"<li>{p}</li>" for p in POINTS.get(n, []))
        hand = f"<div class='hand'>{HANDOVER[n]}</div>" if n in HANDOVER else ""
        trans = "开场" if n == 1 else TR.get(sc["in"], sc["in"])
        pages.append(f"""
        <section class="page">
          <header><span class="no">第 {n} 页 · {SHORT[n - 1]}</span><span class="sp" style="background:{COLORS[sp]}">Speaker {sp}</span>
            <span class="ch">{sc['chapter']}</span><h2>{html.escape(sc['title'])}</h2></header>
          <div class="body">
            <div class="left"><img src="{img}"><div class="meta">
              <span>按键 <b>{sc['steps']}</b> 次</span><span>建议时长 <b>{mmss(sum(sc['auto']))}</b></span><span>进入方式 <b>{trans}</b></span>
              <span>跳转 <code>present.html#{n}.1</code></span></div>{hand}</div>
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
    .notes li{margin-bottom:2mm}.notes .k{display:inline-block;font:8pt Consolas,monospace;color:#0f766e;margin-right:2mm}
    """
    cover = f"""
    <section class="page cover"><h1>EMGInsight · 演示讲解指南</h1>
      <p>英文演示 <code>demo/web/present.html</code>（公开地址 https://miemiess.github.io/ML_GruopWork/present.html），共 {len(scenes)} 页、{offset} 步，按预设节奏约 {mmss(sum(sum(s['auto']) for s in scenes))}，实际讲解控制在 10 分钟内。截图为每页最后一步的完整画面。</p>
      <table><tr><th>讲者</th><th>负责页码</th><th>内容</th><th>预设时长</th></tr>{overview}</table>
      <div class="keys">
        <div><b>→ / 空格 / 单击</b>下一步（翻页笔可用）</div><div><b>← / PageUp</b>上一步，转场反向播放</div>
        <div><b>F</b>全屏</div><div><b>N</b>讲者备注与计时（排练或副屏用）</div>
        <div><b>` 或 C</b>控制台：跳转任意页、重播当前步骤</div><div><b>A</b>自动播放（录备份视频）</div>
        <div><b>地址 #页.步</b>例如 present.html#9.2 直接打开</div><div><b>备份</b>本地双击 present.html 可离线播放；另备录屏视频</div>
      </div>
      <p style="margin-top:5mm">交接建议：每位讲者讲完最后一页后说一句交接语（见第 6、11 页），下一位接过翻页笔继续，无需切换窗口。</p></section>"""
    return f"<!doctype html><html lang='zh-CN'><meta charset='utf-8'><title>EMGInsight PPT guide</title><style>{css}</style><body>{cover}{''.join(pages)}</body></html>"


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
