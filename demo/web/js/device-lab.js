// 自制设备实验台：信号链路、引导采集、电极位置、首次实测、换人校准五个分步动画。
// 数字来自 assets/lab/device-lab.js（lab_export.py 汇总 results/hardware 等已提交结果）
// 与 assets/present/device-data.js（S01 每个窗口的两路 log RMS，不含原始波形）。
"use strict";
(() => {
  const D = window.DEVICE_LAB, W = window.DEVICE_WINDOWS;
  const stage = document.getElementById("stage");
  if (!D || !W) { stage.innerHTML = `<p class="demoDetail">${L("缺少设备数据，请运行", "Device data missing; run")} <code>python demo/web/export/lab_export.py</code>.</p>`; return; }
  const COL = ["#78909c", "#ff8f9b", "#8fd3ff", "#b3f690"];
  const G = L(["静息", "握拳", "屈腕", "伸腕"], ["Rest", "Fist", "Wrist flexion", "Wrist extension"]);
  const q = D.quality, s1 = D.s01, P = D.protocol, pl = D.placement, cal = D.calibration;
  const svgRoot = (host, h = 440) => svgEl("svg", {viewBox: `0 0 800 ${h}`, class: "ops", role: "img"}, host);
  const text = (p, x, y, s, cls = "", extra = {}) => { const t = svgEl("text", {x, y, class: cls, ...extra}, p); t.textContent = s; return t; };
  const show = (el, on) => el.classList.toggle("hide", !on);
  const fmt = n => n.toLocaleString("en-US");

  document.getElementById("kpis").innerHTML = [
    [L("2 路 · 24 位 · 2000 Hz", "2 ch · 24-bit · 2000 Hz"), "ADS1292R + ESP32-S3"],
    [`${q.lost_samples} / ${fmt(q.samples)}`, L("S01 记录丢失的采样 · CRC 错误 0", "samples lost in the S01 recording · 0 CRC errors")],
    [pct(s1.accuracy), L(`S01 留一轮准确率 · ${s1.windows} 个窗口`, `S01 leave-one-round-out accuracy · ${s1.windows} windows`)],
    [`${pct(cal.uci.A.mean)} → ${pct(cal.uci.D.mean)}`, L("UCI 新用户：不校准 → 12 s 校准", "UCI new user: no calibration → 12 s calibration")],
  ].map(([b, s]) => `<div><b>${b}</b><small>${s}</small></div>`).join("");

  // ------------------------------------------------------------ 1 · signal chain
  function chain(host) {
    const svg = svgRoot(host);
    const boxes = [[14, 124], [168, 130], [328, 190], [548, 100], [676, 112]].map(([x, w]) => {
      const g = svgEl("g", {}, svg); svgEl("rect", {x, y: 110, width: w, height: 160, rx: 12, class: "box"}, g); return g;
    });
    const wire = svgEl("path", {d: "M138 190 H168 M298 190 H328 M518 190 H548 M648 190 H676", class: "wire"}, svg);
    // electrodes
    svgEl("circle", {cx: 76, cy: 186, r: 34, fill: "#2a3140", stroke: "#4a5466"}, boxes[0]);
    svgEl("circle", {cx: 76, cy: 220, r: 6, fill: COL[2]}, boxes[0]); svgEl("circle", {cx: 76 - 24, cy: 186 - 24, r: 6, fill: COL[3]}, boxes[0]);
    text(boxes[0], 76, 134, L("前臂电极", "Forearm"), "title", {"text-anchor": "middle"});
    text(boxes[0], 76, 248, L("CH1 掌侧 · CH2 背侧", "CH1 palmar · CH2 dorsal"), "mono", {"text-anchor": "middle"});
    text(boxes[0], 76, 262, L("右腿驱动参考", "right-leg drive"), "mono", {"text-anchor": "middle"});
    const lines = (g, x, rows) => rows.forEach(([s, c], i) => text(g, x, 134 + i * 24 + (i ? 10 : 0), s, i ? c || "" : "title", {"text-anchor": "middle"}));
    lines(boxes[1], 233, [["ADS1292R"], [L("24 位 ΔΣ 模数转换", "24-bit ΔΣ ADC")], [L("2 通道 · 2000 次/秒", "2 ch · 2000 samples/s")], [L("导联脱落检测", "lead-off detection"), "muted"], ["SPI → ESP32", "mono"]]);
    text(boxes[2], 423, 134, "ESP32-S3", "title", {"text-anchor": "middle"});
    const core1 = svgEl("g", {}, boxes[2]), core0 = svgEl("g", {}, boxes[2]);
    svgEl("rect", {x: 340, y: 146, width: 166, height: 52, rx: 8, class: "box"}, core1);
    text(core1, 352, 166, L(`核 1 · 实时（优先级 ${D.firmware.acquisition_priority}）`, `Core 1 · real-time (priority ${D.firmware.acquisition_priority})`), "", {"font-size": 12});
    text(core1, 352, 186, L("DRDY 中断 → SPI 读数", "DRDY interrupt → SPI read"), "mono");
    svgEl("rect", {x: 340, y: 210, width: 166, height: 50, rx: 8, class: "box"}, core0);
    text(core0, 352, 230, L("核 0 · 服务", "Core 0 · services"), "", {"font-size": 12});
    text(core0, 352, 249, L("USB 发送 · 日志 · 屏幕", "USB send · logs · screen"), "mono");
    text(boxes[2], 423, 206, L("环形缓冲 ↓", "ring buffer ↓"), "mono", {"text-anchor": "middle"});
    text(boxes[3], 598, 134, L("USB 帧", "USB frame"), "title", {"text-anchor": "middle"});
    [L("序号", "seq"), "CH1", "CH2", "CRC"].forEach((s, i) => {
      svgEl("rect", {x: 566, y: 148 + i * 27, width: 64, height: 22, rx: 4, class: i % 3 ? "chip" : "chip on"}, boxes[3]);
      text(boxes[3], 598, 163 + i * 27, s, "mono", {"text-anchor": "middle"});
    });
    lines(boxes[4], 732, [[L("上位机", "Desktop app")], ["PySide6", "mono"], [L("校验 · 滤波", "check · filter")], [L("分窗 · LDA", "window · LDA")], [L("实时波形", "live waveform"), "muted"]]);
    // packets flowing along the chain
    const path = "M138 190 H676";
    for (let i = 0; i < 7; i++) {
      const c = svgEl("circle", {r: 4, fill: "var(--mint)"}, svg);
      svgEl("animateMotion", {dur: "2.8s", repeatCount: "indefinite", begin: `${-i * 0.4}s`, path}, c);
    }
    // bottom readouts per step
    const panels = [0, 1, 2, 3].map(() => svgEl("g", {class: "fade hide"}, svg));
    text(panels[0], 30, 330, L("每秒 2000 帧，每帧两路 24 位采样。导联脱落检测会在电极松动时报警。", "2000 frames per second, each with two 24-bit samples. Lead-off detection warns when an electrode comes loose."), "");
    text(panels[0], 30, 360, L("电极 → 模拟前端 → 数字：设备只采集和传输，特征和模型都在电脑上。", "Electrodes → analogue front end → digital: the device only samples and sends; features and models run on the computer."), "muted");
    const bar = (g, y, label, v, max, val, cls = "mint") => {
      text(g, 30, y + 12, label, "", {"font-size": 12});
      svgEl("rect", {x: 250, y, width: 400, height: 14, rx: 4, fill: "#232a36"}, g);
      const r = svgEl("rect", {x: 250, y, width: 400 * v / max, height: 14, rx: 4, class: "grow", style: "transform:scaleX(0)", fill: cls === "bad" ? "#ff8f9b" : "#b3f690"}, g);
      text(g, 660, y + 12, val, "mono");
      return r;
    };
    const fw = D.firmware;
    const growers = [];
    growers.push(bar(panels[1], 312, L("DRDY → 读完 · 平均", "DRDY → read done · mean"), fw.latency_us[0], 200, `${fw.latency_us[0]} µs`));
    growers.push(bar(panels[1], 340, L("DRDY → 读完 · 最大", "DRDY → read done · max"), fw.latency_us[1], 200, `${fw.latency_us[1]} µs`));
    growers.push(bar(panels[1], 368, L("核 1 占用（采集）", "Core 1 load (sampling)"), 14, 100, fw.core1_load));
    growers.push(bar(panels[1], 396, L("核 0 占用（发送等）", "Core 0 load (sending etc.)"), 2, 100, fw.core0_load));
    [[fmt(q.samples), L("个采样", "samples")], [q.lost_samples, L("个丢失（按序号）", "lost (by sequence number)")], [q.crc_errors, L("个 CRC 错误", "CRC errors")], [q.duration_s + " s", L("S01 记录时长", "S01 recording")]]
      .forEach(([v, l], i) => { text(panels[2], 40 + i * 190, 345, v, "big"); text(panels[2], 40 + i * 190, 370, l, "mono"); });
    text(panels[2], 40, 405, L(`坏帧占 ${pct(q.bad_frame_share)}，集中在 4 秒内；序号连续性用来判断有没有丢样。`, `Bad frames: ${pct(q.bad_frame_share)}, within 4 seconds; sequence numbers show whether samples were lost.`), "muted");
    growers.push(bar(panels[3], 318, L("核 0 占用 · 不画波形", "Core 0 load · no waveform"), 2, 100, fw.core0_load));
    growers.push(bar(panels[3], 346, L("核 0 占用 · LVGL 屏幕波形", "Core 0 load · LVGL waveform"), 66, 100, fw.lvgl_core0_load, "bad"));
    growers.push(bar(panels[3], 374, L("最大延迟 · LVGL 屏幕波形", "Max latency · LVGL waveform"), 190, 200, fw.lvgl_latency_us + " µs", "bad"));
    text(panels[3], 30, 412, L("所以设备屏只显示日志，波形交给电脑。", "So the device screen shows logs only and the computer draws the waveform."), "muted");
    const lit = [[0, 1], [2], [3, 4], [4]];
    return {show(s) {
      boxes.forEach((g, i) => { g.classList.toggle("on", lit[s].includes(i)); g.classList.toggle("dim", !lit[s].includes(i)); });
      panels.forEach((g, i) => show(g, i === s));
      core1.classList.toggle("on", s === 1);
      wire.classList.toggle("on", s >= 2);
      growers.forEach(r => { r.style.transform = "scaleX(0)"; });
      requestAnimationFrame(() => requestAnimationFrame(() => panels[s].querySelectorAll(".grow").forEach(r => { r.style.transform = "scaleX(1)"; })));
      if (s === 2) countUpSvg(panels[2]);
    }};
  }
  function countUpSvg(g) {
    const big = [...g.querySelectorAll(".big")], targets = big.map(t => t.textContent), t0 = performance.now();
    (function frame(t) {
      const p = Math.min(1, (t - t0) / 900);
      big.forEach((el, i) => { const n = parseFloat(targets[i].replace(/,/g, "")); el.textContent = targets[i].includes(",") ? fmt(Math.round(n * p)) : p < 1 ? (n * p).toFixed(targets[i].includes(".") ? 1 : 0) + (targets[i].endsWith("s") ? " s" : "") : targets[i]; });
      if (p < 1) requestAnimationFrame(frame);
    })(t0);
  }

  // ------------------------------------------------------------ 2 · guided recording
  function protocol(host) {
    const svg = svgRoot(host);
    const per = P.prep_s + P.hold_s + P.relax_s, roundS = per * 4, total = P.start_rest_s + roundS * P.rounds;
    const x0 = 110, w = 660, sx = w / roundS, rowY = r => 120 + r * 52;
    const chips = svgEl("g", {class: "fade"}, svg);
    L(["被测者信息", "贴电极", "设备与动作检查", "手势采集", "结果"], ["Subject", "Electrodes", "Device & signal check", "Gesture recording", "Result"]).forEach((s, i) => {
      const g = svgEl("g", {}, chips);
      svgEl("rect", {x: 20 + i * 156, y: 20, width: 146, height: 32, rx: 8, class: "chip"}, g);
      text(g, 93 + i * 156, 41, s, "", {"text-anchor": "middle", "font-size": 12});
    });
    const prompt = text(svg, 20, 88, "", "title"), clock = text(svg, 780, 88, "", "mono", {"text-anchor": "end"});
    const holds = [], bars = [];
    const tl = svgEl("g", {class: "fade"}, svg);
    for (let r = 0; r < P.rounds; r++) {
      text(tl, 20, rowY(r) + 22, L(`第 ${r + 1} 轮`, `Round ${r + 1}`), "mono");
      for (let g = 0; g < 4; g++) {
        const x = x0 + g * per * sx;
        svgEl("rect", {x, y: rowY(r), width: P.prep_s * sx - 2, height: 34, rx: 4, fill: "#2a3140"}, tl);
        const h = svgEl("rect", {x: x + P.prep_s * sx, y: rowY(r), width: P.hold_s * sx - 2, height: 34, rx: 4, fill: COL[g], opacity: .85}, tl);
        holds.push(h);
        svgEl("rect", {x: x + (P.prep_s + P.hold_s) * sx, y: rowY(r), width: P.relax_s * sx - 2, height: 34, rx: 4, fill: "#1f2530"}, tl);
        // per-round RMS of both channels inside the hold block
        const rms = D.quality.per_round_rms_uv[D.protocol.gestures[g]][r], max = 215;
        rms.forEach((v, c) => {
          const bh = 30 * v / max;
          bars.push(svgEl("rect", {x: x + P.prep_s * sx + 8 + c * 14, y: rowY(r) + 32 - bh, width: 10, height: bh, fill: c ? "#141922" : "#ffffff", opacity: .8, class: "growY", style: "transform:scaleY(0)"}, tl));
        });
      }
    }
    const legend = svgEl("g", {}, tl);
    [[L("准备", "Get ready"), "#2a3140"], [L("保持（打标签）", "Hold (labelled)"), COL[1]], [L("放松", "Relax"), "#1f2530"]].forEach(([s, c], i) => {
      svgEl("rect", {x: 110 + i * 170, y: 395, width: 14, height: 14, rx: 3, fill: c, stroke: "#4a5466"}, legend); text(legend, 130 + i * 170, 407, s, "mono");
    });
    const rmsLegend = svgEl("g", {class: "fade hide"}, svg);
    svgEl("rect", {x: 560, y: 395, width: 10, height: 14, fill: "#fff", opacity: .8}, rmsLegend); text(rmsLegend, 576, 407, "CH1", "mono");
    svgEl("rect", {x: 616, y: 395, width: 10, height: 14, fill: "#141922", stroke: "#8792a3"}, rmsLegend); text(rmsLegend, 632, 407, L("CH2 · 每轮 RMS", "CH2 · RMS per round"), "mono");
    const head = svgEl("line", {x1: x0, x2: x0, y1: 110, y2: 110, stroke: "#fff", "stroke-width": 2}, svg);
    const winText = svgEl("g", {class: "fade hide"}, svg);
    s1.per_class.forEach((n, g) => text(winText, x0 + (g * per + P.prep_s + P.hold_s / 2) * sx, 112, L(`${n} 窗`, `${n} win`), "mono", {"text-anchor": "middle"}));
    let raf = 0, t0 = 0, step = 0;
    const SPEED = 10;
    function frame(t) {
      const sec = ((t - t0) / 1000 * SPEED) % total, inRound = sec - P.start_rest_s;
      if (inRound < 0) { prompt.textContent = L(`开场静息 ${P.start_rest_s} s`, `Opening rest ${P.start_rest_s} s`); head.setAttribute("y2", 110); }
      else {
        const r = Math.floor(inRound / roundS), within = inRound - r * roundS, g = Math.floor(within / per), ph = within - g * per;
        const phase = ph < P.prep_s ? L("准备", "get ready") : ph < P.prep_s + P.hold_s ? L("保持", "hold") : L("放松", "relax");
        prompt.textContent = L(`第 ${r + 1} 轮 · ${G[g]} · ${phase}`, `Round ${r + 1} · ${G[g]} · ${phase}`);
        const x = x0 + within * sx;
        head.setAttribute("x1", x); head.setAttribute("x2", x); head.setAttribute("y1", rowY(r) - 4); head.setAttribute("y2", rowY(r) + 38);
      }
      clock.textContent = `${sec.toFixed(0)} / ${total} s · ×${SPEED}`;
      raf = requestAnimationFrame(frame);
    }
    return {
      show(s) {
        step = s;
        chips.querySelectorAll("rect").forEach((r, i) => r.classList.toggle("on", s === 0 ? i < 3 : i === 3));
        tl.classList.toggle("dim", s === 0);
        show(winText, s === 2); show(rmsLegend, s === 3);
        holds.forEach(h => h.setAttribute("opacity", s === 2 ? 1 : s === 3 ? .35 : .85));
        bars.forEach((b, i) => { b.style.transitionDelay = `${(i % 8) * 40}ms`; b.style.transform = s === 3 ? "scaleY(1)" : "scaleY(0)"; });
        cancelAnimationFrame(raf);
        if (s >= 1) { t0 = performance.now(); raf = requestAnimationFrame(frame); }
        else { prompt.textContent = L("录制前：信息、贴电极、信号检查", "Before recording: details, electrodes, signal check"); clock.textContent = ""; head.setAttribute("y2", 110); }
      },
      stop() { cancelAnimationFrame(raf); },
    };
  }

  // ------------------------------------------------------------ 3 · electrode placement
  const DEG = [0, 45, 90, 135, 180, -135, -90, -45];
  function placement(host) {
    const svg = svgRoot(host);
    const cx = 200, cy = 225, R = 96;
    const pos = (deg, r = R) => { const a = (90 + deg) * Math.PI / 180; return [cx + r * Math.cos(a), cy + r * Math.sin(a)]; };
    svgEl("circle", {cx, cy, r: R, fill: "#1d2430", stroke: "#4a5466", "stroke-width": 1.5}, svg);
    text(svg, 20, 420, L("↓ 0° 掌侧（屈肌）", "↓ 0° palmar (flexors)"), "mono");
    text(svg, 20, 64, L("↑ 180° 背侧（伸肌）", "↑ 180° dorsal (extensors)"), "mono");
    const chord = svgEl("line", {class: "fade hide", stroke: "var(--mint)", "stroke-width": 3, "stroke-linecap": "round"}, svg);
    const rays = DEG.map(d => {
      const g = svgEl("g", {transform: `translate(${cx},${cy}) rotate(${90 + d})`}, svg);
      return svgEl("rect", {x: R + 10, y: -6, width: 90, height: 12, rx: 3, fill: "#b3f690", opacity: .85, class: "grow", style: "transform:scaleX(0)"}, g);
    });
    const dots = DEG.map(d => {
      const [x, y] = pos(d);
      const g = svgEl("g", {}, svg);
      svgEl("circle", {cx: x, cy: y, r: 9, fill: "#2a3140", stroke: "#8792a3"}, g);
      const [lx, ly] = pos(d, R - 24);
      text(g, lx, ly + 4, d + "°", "mono", {"text-anchor": "middle"});
      return g;
    });
    const gName = text(svg, 20, 34, "", "title");
    const toggles = document.createElement("div"); toggles.className = "toggleRow"; host.append(toggles);
    const keys = ["fist", "flexion", "extension"], gIdx = [1, 2, 3];
    toggles.innerHTML = keys.map((k, i) => `<button type="button" data-g="${i}">${G[gIdx[i]]}</button>`).join("");
    let gesture = 0, cycle = 0, step = 0;
    function profile(i) {
      gesture = i;
      const v = pl.profile[keys[i]], max = Math.max(...keys.flatMap(k => pl.profile[k]));
      rays.forEach((r, j) => { r.style.transform = `scaleX(${v[j] / max})`; r.setAttribute("fill", COL[gIdx[i]]); });
      toggles.querySelectorAll("button").forEach((b, j) => b.setAttribute("aria-pressed", j === i));
      gName.textContent = L(`UCI ${pl.subjects} 人平均 · ${G[gIdx[i]]}时各位置的活动`, `Mean of ${pl.subjects} UCI people · activity per position in ${G[gIdx[i]].toLowerCase()}`);
    }
    toggles.onclick = e => { const b = e.target.closest("button"); if (b) { clearInterval(cycle); profile(+b.dataset.g); } };
    // ranked pairs
    const list = svgEl("g", {class: "fade"}, svg);
    const pairs = [...pl.pairs].sort((a, b) => b.mean - a.mean), lo = .7, hi = 1, bx = 520, bw = 230, x = v => bx + bw * (v - lo) / (hi - lo);
    text(list, 430, 34, L(`28 种两电极组合 · 同人校准 LDA`, `28 two-electrode pairs · LDA calibrated per person`), "title");
    const rows = pairs.map((p, i) => {
      const y = 52 + i * 13, g = svgEl("g", {style: "cursor:pointer"}, list);
      text(g, 430, y + 9, p.deg.map(d => String(d).replace("-", "−") + "°").join(" + "), "mono");
      const r = svgEl("rect", {x: bx, y, width: x(p.mean) - bx, height: 9, rx: 2, fill: i ? "#5d6b80" : "#b3f690", class: "grow", style: "transform:scaleX(0)"}, g);
      r.style.transitionDelay = `${i * 25}ms`;
      text(g, x(p.mean) + 6, y + 9, pct(p.mean), "mono");
      g.onmouseenter = () => pick(p);
      return r;
    });
    const all8 = svgEl("g", {class: "fade hide"}, list);
    svgEl("line", {x1: x(pl.all8), x2: x(pl.all8), y1: 44, y2: 420, stroke: "#ffcf7a", "stroke-dasharray": "4 4"}, all8);
    text(all8, x(pl.all8) - 4, 432, L(`8 路 ${pct(pl.all8)}`, `all 8: ${pct(pl.all8)}`), "mono", {"text-anchor": "end"});
    function pick(p) {
      const [a, b] = p.deg.map(d => pos(d));
      chord.setAttribute("x1", a[0]); chord.setAttribute("y1", a[1]); chord.setAttribute("x2", b[0]); chord.setAttribute("y2", b[1]);
      show(chord, true);
      dots.forEach((g, i) => g.querySelector("circle").setAttribute("fill", p.deg.includes(DEG[i]) ? "#b3f690" : "#2a3140"));
    }
    return {
      show(s) {
        step = s; clearInterval(cycle);
        rays.forEach(r => r.parentNode.classList.toggle("hide", s === 0 || s === 3));
        if (s === 1) { profile(0); cycle = setInterval(() => profile((gesture + 1) % 3), 1800); }
        else if (s === 2 || s === 3) profile(2);
        toggles.style.display = s === 1 || s === 2 ? "" : "none";
        list.classList.toggle("hide", s < 2);
        show(all8, s >= 2);
        rows.forEach(r => { r.style.transform = s >= 2 ? "scaleX(1)" : "scaleX(0)"; });
        if (s === 3) pick(pairs[0]); else if (s < 2) { show(chord, false); dots.forEach(g => g.querySelector("circle").setAttribute("fill", "#2a3140")); }
        if (s === 0) gName.textContent = L("每个 UCI 参与者按解剖位置对齐（屈腕时最活跃的电极记为 0°）", "Each UCI participant aligned by anatomy (most active electrode in wrist flexion = 0°)");
      },
      stop() { clearInterval(cycle); },
    };
  }

  // ------------------------------------------------------------ 4 · first real recording (S01)
  function s01(host) {
    const svg = svgRoot(host);
    const pts = W.windows, xs = pts.map(p => p[0]), ys = pts.map(p => p[1]);
    const ext = a => [Math.min(...a) - .05, Math.max(...a) + .05], [x0, x1] = ext(xs), [y0, y1] = ext(ys);
    const X = v => 60 + 360 * (v - x0) / (x1 - x0), Y = v => 390 - 340 * (v - y0) / (y1 - y0);
    svgEl("rect", {x: 60, y: 50, width: 360, height: 340, fill: "none", stroke: "#2c3340"}, svg);
    text(svg, 240, 420, L("CH1 掌侧 · log₁₀ RMS (µV)", "CH1 palmar · log₁₀ RMS (µV)"), "mono", {"text-anchor": "middle"});
    text(svg, 22, 220, L("CH2 背侧", "CH2 dorsal"), "mono", {transform: "rotate(-90 22 220)", "text-anchor": "middle"});
    [1, 1.5, 2, 2.5].forEach(v => { if (v > x0 && v < x1) text(svg, X(v), 406, String(v), "mono", {"text-anchor": "middle"}); if (v > y0 && v < y1) text(svg, 54, Y(v) + 4, String(v), "mono", {"text-anchor": "end"}); });
    const dots = pts.map(([a, b, lab]) => svgEl("circle", {cx: X(a), cy: Y(b), r: 2.8, fill: COL[lab], class: "move hide", opacity: .8}, svg));
    const legend = svgEl("g", {}, svg);
    G.forEach((n, i) => { svgEl("circle", {cx: 72 + i * 92, cy: 34, r: 5, fill: COL[i]}, legend); text(legend, 82 + i * 92, 38, n, "mono"); });
    const right = [0, 1, 2, 3].map(() => svgEl("g", {class: "fade hide"}, svg));
    // round readout
    const roundTitle = text(right[1], 450, 70, "", "title");
    const roundBars = s1.per_round.map((v, r) => {
      text(right[1], 450, 104 + r * 34, L(`留出第 ${r + 1} 轮`, `Round ${r + 1} held out`), "mono");
      svgEl("rect", {x: 560, y: 92 + r * 34, width: 150, height: 14, rx: 4, fill: "#232a36"}, right[1]);
      const b = svgEl("rect", {x: 560, y: 92 + r * 34, width: 150 * v, height: 14, rx: 4, fill: "#b3f690", class: "grow", style: "transform:scaleX(0)"}, right[1]);
      text(right[1], 766, 104 + r * 34, pct(v), "mono", {"text-anchor": "end"});
      return b;
    });
    text(right[1], 450, 290, L(`平均 ${pct(s1.accuracy)} · macro-F1 ${s1.macro_f1.toFixed(3)}`, `Mean ${pct(s1.accuracy)} · macro-F1 ${s1.macro_f1.toFixed(3)}`), "big", {"font-size": 20});
    text(right[1], 450, 318, L("前四轮训练、留出一轮测试，轮流五次", "Train on four rounds, test on the fifth, five times"), "mono");
    // confusion + recall
    text(right[2], 450, 70, L("混淆矩阵 · 行=真实 列=预测", "Confusion · rows true, columns predicted"), "title");
    const cm = s1.confusion, cmax = Math.max(...cm.flat());
    cm.forEach((row, i) => row.forEach((n, j) => {
      const c = svgEl("rect", {x: 520 + j * 58, y: 86 + i * 44, width: 54, height: 40, rx: 5, fill: i === j ? "#b3f690" : "#ff8f9b", opacity: .12 + .85 * n / cmax, class: "fade"}, right[2]);
      c.style.transitionDelay = `${(i * 4 + j) * 40}ms`;
      text(right[2], 547 + j * 58, 111 + i * 44, n, "mono", {"text-anchor": "middle", fill: n / cmax > .5 ? "#10131b" : "#c9d1dc"});
    }));
    G.forEach((n, i) => text(right[2], 512, 111 + i * 44, n, "mono", {"text-anchor": "end"}));
    s1.recall.forEach((v, i) => {
      text(right[2], 450, 290 + i * 28, L(`${G[i]} 召回`, `${G[i]} recall`), "mono");
      svgEl("rect", {x: 590, y: 280 + i * 28, width: 120 * v, height: 12, rx: 3, fill: v < .7 ? "#ff8f9b" : COL[i], class: "grow"}, right[2]);
      text(right[2], 766, 290 + i * 28, pct(v), "mono", {"text-anchor": "end"});
    });
    // bottleneck
    text(right[3], 450, 70, L("静息时的噪声 · 两路相差 18 倍", "Noise at rest · 18× apart"), "title");
    q.rest_rms_uv.forEach((v, c) => {
      text(right[3], 450, 102 + c * 28, c ? "CH2" : "CH1", "mono");
      svgEl("rect", {x: 500, y: 92 + c * 28, width: 190 * v / 60, height: 14, rx: 4, fill: c ? "#b3f690" : "#ff8f9b", class: "grow"}, right[3]);
      text(right[3], 766, 104 + c * 28, `${v} µV`, "mono", {"text-anchor": "end"});
    });
    text(right[3], 450, 170, L(`CH1 还叠加心电尖峰 · 约 ${Math.round(q.heart_rate_bpm)} 次/分`, `CH1 also carries ECG spikes · about ${Math.round(q.heart_rate_bpm)} bpm`), "mono");
    text(right[3], 450, 214, L("只用一路时", "One channel only"), "title");
    Object.entries(s1.channels).forEach(([k, v], i) => {
      const lab = L(k, {"仅 CH1（掌侧）": "CH1 only (palmar)", "仅 CH2（背侧）": "CH2 only (dorsal)", "两路": "Both"}[k] || k);
      text(right[3], 450, 246 + i * 28, lab, "mono");
      svgEl("rect", {x: 590, y: 236 + i * 28, width: 120 * v, height: 12, rx: 3, fill: "#8fd3ff", class: "grow"}, right[3]);
      text(right[3], 766, 246 + i * 28, pct(v), "mono", {"text-anchor": "end"});
    });
    text(right[3], 450, 350, L("干电极阻抗高且不平衡：瓶颈在电极，", "High, unbalanced dry-electrode impedance:"), "muted");
    text(right[3], 450, 370, L("不在模型（五种模型 78.9–86.9%）。", "the electrode is the bottleneck, not the model"), "muted");
    text(right[3], 450, 390, L("", `(five models 78.9–86.9%).`), "muted");
    let timer = 0;
    return {
      show(s) {
        clearInterval(timer);
        right.forEach((g, i) => show(g, i === s));
        dots.forEach((d, i) => { d.style.transitionDelay = s === 0 ? `${(i % 120) * 6}ms` : "0ms"; d.classList.remove("hide"); d.setAttribute("opacity", s >= 2 ? .35 : .8); });
        if (s === 1) {
          let r = 0;
          const tick = () => {
            roundTitle.textContent = L(`第 ${r + 1} 轮留作测试 · 其余四轮训练`, `Round ${r + 1} held out · the other four train`);
            dots.forEach((d, i) => d.setAttribute("opacity", pts[i][3] === r + 1 ? .95 : .12));
            roundBars.forEach((b, j) => { b.style.transform = j <= r ? "scaleX(1)" : "scaleX(0)"; });
            r = (r + 1) % 5;
          };
          roundBars.forEach(b => { b.style.transform = "scaleX(0)"; });
          tick(); timer = setInterval(tick, 1300);
        }
      },
      stop() { clearInterval(timer); },
    };
  }

  // ------------------------------------------------------------ 5 · calibration for a new person
  const STRAT = L({A: "别人的模型，不校准", B: "A 减去自己的静息", C: "别人 + 自己一轮（等权）", D: "只用自己一轮（12 s）", E: "共享协方差 + 自己的均值", F: "自己四轮"},
    {A: "Others' model, no calibration", B: "A minus own rest", C: "Others + own round, equal weight", D: "Own round only (12 s)", E: "Shared covariance + own means", F: "Own four rounds"});
  const SHORT = L({A: "不校准", B: "减去静息", C: "别人 + 一轮", D: "只用一轮", E: "共享协方差", F: "自己四轮"},
    {A: "no calibration", B: "minus rest", C: "others + round", D: "own round", E: "shared cov.", F: "own 4 rounds"});
  function calibration(host) {
    const svg = svgRoot(host);
    const strip = svgEl("g", {class: "fade"}, svg), lo = .3, X = v => 70 + 680 * (v - lo) / (1 - lo);
    [.4, .5, .6, .7, .8, .9, 1].forEach(v => { svgEl("line", {x1: X(v), x2: X(v), y1: 60, y2: 372, stroke: "#232a36"}, strip); text(strip, X(v), 392, pct(v, 0), "mono", {"text-anchor": "middle"}); });
    const A = cal.uci_per_subject.A, Dv = cal.uci_per_subject.D;
    const order = A.map((v, i) => i).sort((i, j) => A[i] - A[j]);
    const people = order.map((i, k) => {
      const y = 68 + k * 8.8, g = svgEl("g", {}, strip);
      const line = svgEl("line", {x1: X(A[i]), x2: X(A[i]), y1: y, y2: y, stroke: "#b3f690", "stroke-width": 1.5, opacity: .5}, g);
      const dot = svgEl("circle", {cx: X(A[i]), cy: y, r: 3.6, fill: "#ff8f9b", class: "move"}, g);
      return {i, line, dot};
    });
    const meanA = svgEl("g", {}, strip), meanD = svgEl("g", {class: "fade hide"}, strip);
    svgEl("line", {x1: X(cal.uci.A.mean), x2: X(cal.uci.A.mean), y1: 50, y2: 372, stroke: "#ff8f9b", "stroke-dasharray": "4 4"}, meanA);
    text(meanA, X(cal.uci.A.mean), 44, L(`不校准 平均 ${pct(cal.uci.A.mean)}`, `no calibration, mean ${pct(cal.uci.A.mean)}`), "mono", {"text-anchor": "middle"});
    svgEl("line", {x1: X(cal.uci.D.mean), x2: X(cal.uci.D.mean), y1: 50, y2: 372, stroke: "#b3f690", "stroke-dasharray": "4 4"}, meanD);
    text(meanD, X(cal.uci.D.mean), 30, L(`12 s 校准 平均 ${pct(cal.uci.D.mean)}`, `12 s calibration, mean ${pct(cal.uci.D.mean)}`), "mono", {"text-anchor": "middle", class: "mono mint"});
    text(strip, 70, 420, L(`UCI ${A.length} 名真实参与者，每行一人，两电极 0°+135°`, `${A.length} real UCI participants, one per row, electrodes 0°+135°`), "mono");
    // grouped bars A–F
    const bars = svgEl("g", {class: "fade hide"}, svg);
    const keys = ["A", "B", "C", "D", "E", "F"], series = [
      [L(`UCI · ${A.length} 名真实参与者`, `UCI · ${A.length} real participants`), "#8fd3ff", k => cal.uci[k]?.mean],
      [L("S01 + 5 名模拟用户（不是参与者）", "S01 + 5 simulated users (not participants)"), "#d5c8fc", k => cal.cohort[k]],
      [L("S01 作为新用户", "S01 as the new user"), "#b3f690", k => cal.s01_new_user[k]]];
    const Yb = v => 360 - 280 * v;
    [0, .25, .5, .75, 1].forEach(v => { svgEl("line", {x1: 60, x2: 780, y1: Yb(v), y2: Yb(v), stroke: "#232a36"}, bars); text(bars, 54, Yb(v) + 4, pct(v, 0), "mono", {"text-anchor": "end"}); });
    const grow = [];
    keys.forEach((k, i) => {
      const gx = 76 + i * 118;
      text(bars, gx + 50, 380, k, "title", {"text-anchor": "middle"});
      text(bars, gx + 50, 398, SHORT[k], "mono", {"text-anchor": "middle"});
      series.forEach(([, c, get], j) => {
        const v = get(k);
        if (v == null) { text(bars, gx + 8 + j * 32 + 13, 354, "—", "mono", {"text-anchor": "middle"}); return; }
        const r = svgEl("rect", {x: gx + 8 + j * 32, y: Yb(v), width: 26, height: 280 * v, rx: 3, fill: c, class: "growY", style: "transform:scaleY(0)"}, bars);
        r.style.transitionDelay = `${(i * 3 + j) * 50}ms`; grow.push(r);
      });
    });
    let lx = 70;
    series.forEach(([n, c]) => { svgEl("rect", {x: lx, y: 20, width: 12, height: 12, rx: 3, fill: c}, bars); const t = text(bars, lx + 18, 31, n, "mono"); lx += 18 + (t.getComputedTextLength() || n.length * 9) + 26; });
    // simulator check
    const sim = svgEl("g", {class: "fade hide"}, svg), sc = cal.simulator_check;
    text(sim, 60, 70, L("模拟器自检：用 S01 的参数生成 10 次，再走同一套流程", "Simulator check: 10 users generated from S01's parameters, same pipeline"), "title");
    [[L("S01 真实记录", "S01 real recording"), sc.real, "#b3f690"], [L(`模拟 · 平均 ± 标准差（n=10）`, "Simulated · mean ± SD (n=10)"), sc.mean, "#d5c8fc"]].forEach(([n, v, c], i) => {
      text(sim, 60, 120 + i * 50, n, "mono");
      const r = svgEl("rect", {x: 300, y: 106 + i * 50, width: 420 * v, height: 20, rx: 4, fill: c, class: "grow"}, sim); grow.push(r);
      text(sim, 300 + 420 * v + 8, 121 + i * 50, i ? `${pct(v)} ± ${pct(sc.sd)}` : pct(v), "mono");
    });
    text(sim, 60, 250, L("模拟用户只用来检验流程，不是参与者，也不代表任何真实的人。", "Simulated users only test the pipeline; they are not participants and do not represent real people."), "warn");
    text(sim, 60, 278, L("它们由 S01 生成：高斯肌电，人与人之间的差异取自 35 名 UCI 参与者。", "They are generated from S01: Gaussian EMG, with person-to-person spread taken from the 35 UCI participants."), "muted");
    text(sim, 60, 306, L("真实结论只看 UCI 的 35 人：12 s 校准把平均准确率从 78.4% 提到约 90%。", "Real conclusions rest on the 35 UCI people: 12 s of calibration lifts mean accuracy from 78.4% to about 90%."), "muted");
    return {show(s) {
      show(strip, s <= 1); show(bars, s === 2); show(sim, s === 3);
      show(meanD, s === 1);
      people.forEach(({i, line, dot}) => {
        const dx = s >= 1 ? X(Dv[i]) - X(A[i]) : 0;
        dot.style.transform = `translateX(${dx}px)`; dot.setAttribute("fill", s >= 1 ? "#b3f690" : "#ff8f9b");
        line.setAttribute("x2", X(A[i]) + (s >= 1 ? dx : 0));
      });
      grow.forEach(r => { r.style.transform = ""; });
      if (s !== 2) grow.forEach(r => { if (r.classList.contains("growY")) r.style.transform = "scaleY(0)"; });
      else requestAnimationFrame(() => requestAnimationFrame(() => grow.forEach(r => { r.style.transform = "scaleY(1)"; })));
    }};
  }

  const v = (zh, en) => L(zh, en);
  Stage([
    {id: "chain", tab: v("信号链路", "Signal chain"), eyebrow: "SIGNAL CHAIN · FIRMWARE", title: v("从电极到电脑：一帧数据怎么走", "From electrode to computer: the path of one frame"), build: chain, steps: [
      {title: v("两路电极进入模数转换", "Two electrodes into the ADC"), text: v("两片前臂电极接到 <b>ADS1292R</b>：24 位 ΔΣ 模数转换，每秒 2000 次，带右腿驱动和导联脱落检测。", "Two forearm electrodes feed the <b>ADS1292R</b>: a 24-bit ΔΣ converter at 2000 samples per second, with right-leg drive and lead-off detection."),
        facts: [["2 × 24 bit", v("两路采样", "two channels")], ["2000 Hz", v("采样率", "sampling rate")]]},
      {title: v("采样留在实时核", "Sampling stays on the real-time core"), text: v("ESP32-S3 有两个核。<b>核 1</b> 只做 DRDY 中断和 SPI 读数；USB 发送、日志和屏幕都在<b>核 0</b>。两核之间用环形缓冲，采集从不等待发送。", "The ESP32-S3 has two cores. <b>Core 1</b> only handles the DRDY interrupt and SPI reads; USB sending, logs and the screen run on <b>core 0</b>. A ring buffer sits between them, so sampling never waits for sending."),
        facts: [[`${D.firmware.latency_us[0]} / ${D.firmware.latency_us[1]} µs`, v("DRDY → 读完 平均 / 最大", "DRDY → read, mean / max")], [D.firmware.core1_load, v("核 1 占用", "core 1 load")]]},
      {title: v("每帧带序号和 CRC", "Every frame has a sequence number and CRC"), text: v(`每一帧都带递增序号和 CRC 校验，上位机据此发现丢样和传输错误。S01 的 ${q.duration_s} 秒记录里，<em>${fmt(q.samples)} 个采样只丢了 ${q.lost_samples} 个</em>，没有 CRC 错误。`, `Each frame carries a rising sequence number and a CRC, so the app can detect lost samples and link errors. In S01's ${q.duration_s} s recording, <em>${q.lost_samples} of ${fmt(q.samples)} samples were lost</em>, with no CRC errors.`),
        facts: [[String(q.lost_samples), v("丢失采样", "samples lost")], ["0", v("CRC 错误", "CRC errors")]]},
      {title: v("波形在电脑上显示", "The waveform is drawn on the computer"), text: v("曾在设备屏上用 LVGL 实时画波形，结果核 0 占用升到 51–66%，读数延迟最大到 130–190 µs。按“有影响就不加”的原则，设备屏只显示日志，波形交给上位机。", "Drawing a live waveform on the device screen with LVGL pushed core 0 to 51–66% load and the worst read latency to 130–190 µs. Rule: if it affects sampling, leave it out — the screen shows logs and the desktop app draws the waveform."),
        facts: [[D.firmware.lvgl_core0_load, v("LVGL 时核 0 占用", "core 0 load with LVGL")], [D.firmware.lvgl_latency_us + " µs", v("LVGL 时延迟 平均 / 最大", "latency with LVGL, mean / max")]]},
    ]},
    {id: "protocol", tab: v("引导采集", "Guided recording"), eyebrow: "GUIDED RECORDING · S01", title: v("上位机怎样带一次录制", "How the app guides a recording"), build: protocol, steps: [
      {title: v("贴电极与信号检查", "Electrodes and signal check"), text: v("录制前依次完成：被测者信息、按贴放图贴电极、设备与动作检查（看每路信号是否正常）。", "Before recording: subject details, electrodes placed from the guide, then a device and signal check for each channel.")},
      {title: v(`${P.rounds} 轮 × 4 个动作`, `${P.rounds} rounds × 4 gestures`), text: v(`开场静息 ${P.start_rest_s} s，然后每个动作：准备 ${P.prep_s} s、保持 ${P.hold_s} s、放松 ${P.relax_s} s，配提示音。全程 ${P.start_rest_s + P.rounds * 4 * (P.prep_s + P.hold_s + P.relax_s)} s（S01 实际 ${q.duration_s} s）。动画按 10 倍速播放。`, `An opening rest of ${P.start_rest_s} s, then for each gesture: ${P.prep_s} s get ready, ${P.hold_s} s hold, ${P.relax_s} s relax, with tones. ${P.start_rest_s + P.rounds * 4 * (P.prep_s + P.hold_s + P.relax_s)} s in all (S01: ${q.duration_s} s). The animation runs at 10×.`),
        facts: [[`${P.prep_s} / ${P.hold_s} / ${P.relax_s} s`, v("准备 / 保持 / 放松", "ready / hold / relax")], [String(P.rounds * 4), v("次动作", "gestures")]], ms: 9000},
      {title: v("标签来自提示时刻", "Labels come from the prompts"), text: v(`标签不用人工标注：程序记下每次“保持”开始和结束的采样序号，只有保持段进入数据集。200 ms 窗口、50 ms 步长，共 <b>${s1.windows}</b> 个窗口。`, `No hand labelling: the app records the sample index where each hold starts and ends, and only holds enter the dataset. 200 ms windows with a 50 ms step give <b>${s1.windows}</b> windows.`),
        facts: [[String(s1.windows), v("个窗口", "windows")], [s1.per_class.join(" / "), G.join(" / ")]]},
      {title: v("每轮的肌电强度", "EMG strength in each round"), text: v(`每个保持段里的两根柱是该轮两路 RMS。伸腕时背侧 CH2 最强（平均 ${q.rms_uv["伸腕"][1]} µV）；静息时掌侧 CH1 仍有 ${q.rest_rms_uv[0]} µV，背侧只有 ${q.rest_rms_uv[1]} µV——这是电极噪声，不是肌肉。`, `The two bars in each hold are that round's RMS on both channels. Wrist extension drives dorsal CH2 hardest (mean ${q.rms_uv["伸腕"][1]} µV); at rest palmar CH1 still reads ${q.rest_rms_uv[0]} µV against ${q.rest_rms_uv[1]} µV dorsal — electrode noise, not muscle.`),
        facts: [[`${q.rest_rms_uv[0]} µV`, v("静息 CH1", "CH1 at rest")], [`${q.rest_rms_uv[1]} µV`, v("静息 CH2", "CH2 at rest")]]},
    ]},
    {id: "placement", tab: v("电极位置", "Placement"), eyebrow: `UCI · ${pl.subjects} PEOPLE · 28 PAIRS`, title: v("两片电极贴在哪里", "Where do two electrodes go?"), build: placement, steps: [
      {title: v("按解剖位置对齐", "Align by anatomy"), text: v(`UCI 每人戴 8 个电极，但每个人戴的角度不同。先把每个人旋转对齐：屈腕时最活跃的电极记为 0°（掌侧屈肌），相邻电极相差 45°。`, `Each UCI participant wears 8 electrodes, rotated differently. Each person is first aligned: the most active electrode in wrist flexion is 0° (palmar flexors), neighbours 45° apart.`),
        facts: [[String(pl.subjects), v("名 UCI 参与者", "UCI participants")], ["8 × 45°", v("电极位置", "electrode positions")]]},
      {title: v("三种动作的活动分布", "Activity for three gestures"), text: v(`柱长是各位置的平均肌电强度。握拳到处都亮，屈腕集中在掌侧，伸腕集中在背侧：${pl.extension_peaks["135"]} / ${pl.subjects} 人的伸腕峰值落在 135°。`, `Bar length is mean EMG per position. A fist lights up everywhere, flexion the palmar side, extension the dorsal side: for ${pl.extension_peaks["135"]} of ${pl.subjects} people the extension peak is at 135°.`),
        facts: [[`${pl.extension_peaks["135"]} / ${pl.subjects}`, v("伸腕峰值在 135°", "extension peak at 135°")]], ms: 7000},
      {title: v("28 种两电极组合", "All 28 pairs"), text: v("对每一种两电极组合，在每个人自己的数据上训练和测试 LDA，再对人取平均。把鼠标移到某一行，左图连出这对电极。", "For every pair, LDA is trained and tested within each person, then averaged over people. Hover a row to draw that pair on the left."),
        facts: [[pct(pl.pairs[0].mean), v("最好的一对", "best pair")], [pct(Math.min(...pl.pairs.map(p => p.mean))), v("最差的一对", "worst pair")]]},
      {title: v("选定 0° + 135°", "Choose 0° + 135°"), text: v(`最好的是 <em>0°（掌侧屈肌）+ 135°（背侧伸肌）</em>：${pct(pl.pairs[0].mean)}。8 路全用是 ${pct(pl.all8)}，两片电极少了信息——所以换人时需要校准。`, `The best pair is <em>0° (palmar flexors) + 135° (dorsal extensors)</em>: ${pct(pl.pairs[0].mean)}. All 8 give ${pct(pl.all8)}; two electrodes lose information, which is why a new person needs calibration.`),
        facts: [[pct(pl.pairs[0].mean), "0° + 135°"], [pct(pl.all8), v("8 路全用", "all 8 channels")]]},
    ]},
    {id: "s01", tab: v("首次实测", "First recording"), eyebrow: `S01 · ${s1.windows} WINDOWS · LEAVE-ONE-ROUND-OUT`, title: v("第一次真实录制：S01", "The first real recording: S01"), build: s01, steps: [
      {title: v("每个窗口两个数", "Two numbers per window"), text: v("每个点是一个 200 ms 窗口，横轴是掌侧 CH1、纵轴是背侧 CH2 的 log RMS。静息和伸腕分得很开，握拳和屈腕挤在一起。", "Each dot is a 200 ms window: palmar CH1 log RMS across, dorsal CH2 up. Rest and extension separate well; fist and flexion overlap."),
        facts: [[String(s1.windows), v("个窗口", "windows")], [pct(+W.loro_2feature), v("只用这两个数", "with these two numbers only")]]},
      {title: v("留一轮交叉验证", "Leave one round out"), text: v("五轮动作轮流留出一轮作测试，其余四轮训练 LDA。同一轮的相邻窗口高度相似，所以不能随机拆窗口。最终用每路 RMS、MAV、WL 六个特征。", "Each of the five rounds is held out in turn while LDA trains on the other four. Neighbouring windows within a round are nearly identical, so windows are never split at random. The final model uses RMS, MAV and WL per channel (six features)."),
        facts: [[pct(s1.accuracy), v("平均准确率", "mean accuracy")], [s1.macro_f1.toFixed(3), "macro-F1"]], ms: 8000},
      {title: v("错在哪里", "Where it goes wrong"), text: v(`静息和伸腕几乎全对；<b>屈腕只有 ${pct(s1.recall[2])}</b>，常被判成握拳或伸腕——屈腕靠掌侧 CH1，而 CH1 噪声最大。`, `Rest and extension are almost always right; <b>flexion is only ${pct(s1.recall[2])}</b>, often called fist or extension — flexion relies on palmar CH1, the noisiest channel.`),
        facts: [[pct(s1.recall[2]), v("屈腕召回", "flexion recall")], [pct(s1.recall[0], 0), v("静息召回", "rest recall")]]},
      {title: v("瓶颈在电极", "The electrode is the bottleneck"), text: v(`静息时 CH1 有 ${q.rest_rms_uv[0]} µV，是 CH2 的 18 倍，还叠着约 ${Math.round(q.heart_rate_bpm)} 次/分的心电。只用 CH2 反而有 ${pct(s1.channels["仅 CH2（背侧）"])}。换模型（${Object.keys(s1.models).length} 种）只差几个百分点，改进方向是电极接触。`, `At rest CH1 reads ${q.rest_rms_uv[0]} µV, 18× CH2, plus ECG at about ${Math.round(q.heart_rate_bpm)} bpm. CH2 alone reaches ${pct(s1.channels["仅 CH2（背侧）"])}. Changing the model (${Object.keys(s1.models).length} tried) moves a few points; the fix is electrode contact.`),
        facts: [[pct(s1.channels["仅 CH2（背侧）"]), v("只用 CH2", "CH2 only")], [pct(s1.channels["仅 CH1（掌侧）"]), v("只用 CH1", "CH1 only")]]},
    ]},
    {id: "calibration", tab: v("换人校准", "Calibration"), eyebrow: "NEW USER · 12 s CALIBRATION", title: v("换一个人：12 秒校准", "A new person: 12 seconds of calibration"), build: calibration, steps: [
      {title: v("别人的模型直接用", "Use others' model as is"), text: v(`用其余 ${cal.uci_per_subject.A.length - 1} 人训练的两电极模型直接给新的人用：平均 ${pct(cal.uci.A.mean)}，最差的十分之一低于 ${pct(cal.uci.A.p10)}。这是跨人的域偏移。`, `A two-electrode model trained on the other ${cal.uci_per_subject.A.length - 1} people, used as is on a new person: mean ${pct(cal.uci.A.mean)}, and the worst tenth is below ${pct(cal.uci.A.p10)}. This is cross-person domain shift.`),
        facts: [[pct(cal.uci.A.mean), v("平均", "mean")], [pct(cal.uci.A.p10), v("最差十分之一", "worst tenth")]]},
      {title: v("录一轮 12 秒", "Record one 12 s round"), text: v(`新的人只录一轮（4 个动作 × 3 s），只用自己的数据训练：平均升到 <em>${pct(cal.uci.D.mean)}</em>，几乎每个人都往右移。`, `The new person records one round (4 gestures × 3 s) and trains on their own data only: the mean rises to <em>${pct(cal.uci.D.mean)}</em>, and almost everyone moves right.`),
        facts: [[pct(cal.uci.D.mean), v("12 s 校准后平均", "mean after 12 s")], [pct(cal.uci.D.p10), v("最差十分之一", "worst tenth")]]},
      {title: v("六种用法对比", "Six ways to use it"), text: v("A–F 六种用法在三组人上的平均准确率。共享协方差 + 自己的均值（E）在 UCI 上最好；紫色柱是模拟用户，只用来检验流程。", "Mean accuracy of uses A–F on three groups. Shared covariance + own means (E) is best on UCI; purple bars are simulated users, used only to test the pipeline.") +
          `<br><small>${"ABCDEF".split("").map(k => `<b>${k}</b> ${STRAT[k]}`).join(" · ")}</small>`,
        facts: [[pct(cal.uci.E.mean), v("UCI · E", "UCI · E")], [pct(cal.s01_new_user.D), v("S01 · 只用自己一轮", "S01 · own round only")]]},
      {title: v("模拟用户的边界", "What simulated users can show"), text: v("模拟用户由 S01 生成，人与人之间的差异取自 UCI。自检时模拟结果比真实记录高约 4 个百分点，所以它们只能检验流程，<b>不能替代真实参与者</b>。", "Simulated users are generated from S01 with person-to-person spread taken from UCI. In the check they score about 4 points above the real recording, so they can test the pipeline but <b>cannot replace real participants</b>."),
        facts: [[pct(cal.simulator_check.real), v("S01 真实", "S01 real")], [`${pct(cal.simulator_check.mean)} ± ${pct(cal.simulator_check.sd)}`, v("模拟（n=10）", "simulated (n=10)")]]},
    ]},
  ], {tabs: document.getElementById("views"), stage});
})();
