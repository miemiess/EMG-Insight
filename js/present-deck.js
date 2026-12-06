"use strict";
// EMGInsight presentation deck (English, ~12 minutes; see the step count in the console).
// All numbers come from results/ (via the data snapshots in data/) or from the final report.
(() => {
  const {register, h} = window.Present;
  const {svg, scale, path, drawPath, tick, untick, loop, $, $$} = h;
  const T = window.trainingData || {};
  const F = window.forceData || null;
  const FF = window.fullFatigue || null;
  const S = window.EMG_SESSION || null;

  const GESTURES = ["Rest", "Fist", "Wrist flexion", "Wrist extension", "Radial deviation", "Ulnar deviation"];
  const GCOL = ["#78909c", "#ff8f9b", "#8fd3ff", "#b3f690", "#ffcf7a", "#d5c8fc"];
  const FAT = ["Not tired", "Transition", "Tired"], FATCOL = ["#4b5566", "#7ee0c3", "#b3f690"];

  // -------------------------------------------------------------- shared drawing helpers
  function frame(parent, w, h_) {
    const s = svg("svg", {viewBox: `0 0 ${w} ${h_}`, width: w, height: h_}, parent);
    const defs = svg("defs", {}, s);
    const pat = svg("pattern", {id: "hatch", width: 8, height: 8, patternUnits: "userSpaceOnUse", patternTransform: "rotate(45)"}, defs);
    svg("rect", {width: 8, height: 8, fill: "#90a4ae"}, pat);
    svg("line", {x1: 0, y1: 0, x2: 0, y2: 8, stroke: "#5d6b78", "stroke-width": 4}, pat);
    return s;
  }
  // horizontal bars; items: {label, value, color, text}
  function hbars(parent, items, {w = 760, row = 64, max, label = 230, digits = 3, suffix = "", delay = 0} = {}) {
    const s = frame(parent, w, items.length * row + 10);
    const x = scale(0, max ?? Math.max(...items.map(i => i.value)) * 1.08, label, w - 110);
    items.forEach((it, i) => {
      const y = i * row + 8;
      svg("text", {x: 0, y: y + row / 2 + 2, "font-size": 20, text: it.label, fill: it.dim ? "#8792a3" : "#e6ebf2"}, s);
      svg("rect", {x: label, y: y + 10, width: w - 110 - label, height: row - 28, rx: 8, fill: "#ffffff08"}, s);
      svg("rect", {x: label, y: y + 10, width: Math.max(2, x(it.value) - label), height: row - 28, rx: 8, fill: it.color || "#b3f690",
        class: "bar" + (it.hatch ? " hatch" : ""), style: {"--d": (delay + i * .15) + "s"}}, s);
      const t = svg("text", {x: x(it.value) + 12, y: y + row / 2 + 2, "font-size": 22, "font-weight": 700, class: "num",
        "data-to": it.value, "data-digits": it.digits ?? digits, "data-suffix": it.suffix ?? suffix, text: "0"}, s);
      t.classList.add("tickme");
    });
    return s;
  }
  function runTicks(root, on) {
    for (const t of $$(".tickme", root)) {
      if (on) tick(t, Number(t.dataset.to), {digits: Number(t.dataset.digits), suffix: t.dataset.suffix});
      else untick(t);
    }
  }
  // dumbbell: baseline dot fixed, model dot slides from the baseline to its value
  function dumbbell(parent, rows, {w = 760, row = 44, lo, hi, better = "high", fmt = v => v.toFixed(2), name = "Person"} = {}) {
    const s = frame(parent, w, rows.length * row + 50);
    const x = scale(lo, hi, 120, w - 30);
    for (let v = lo; v <= hi + 1e-9; v += (hi - lo) / 4) {
      svg("line", {x1: x(v), x2: x(v), y1: 0, y2: rows.length * row, class: "gridline"}, s);
      svg("text", {x: x(v), y: rows.length * row + 30, "text-anchor": "middle", class: "tick", text: fmt(v)}, s);
    }
    rows.forEach((r, i) => {
      const y = i * row + row / 2;
      const good = better === "high" ? r.model >= r.baseline : r.model <= r.baseline;
      svg("text", {x: 0, y: y + 6, "font-size": 18, fill: "#a4b0c1", text: `${name} ${r.subject}`}, s);
      const a = Math.min(x(r.baseline), x(r.model)), b = Math.max(x(r.baseline), x(r.model));
      svg("rect", {x: a, y: y - 3, width: Math.max(1, b - a), height: 6, rx: 3, fill: good ? "#b3f69055" : "#ff8f9b55", class: "bar",
        style: {"--d": (.4 + i * .08) + "s", "transform-origin": r.model >= r.baseline ? "left center" : "right center"}}, s);
      svg("circle", {cx: x(r.baseline), cy: y, r: 8, fill: "#6f7b8d"}, s);
      svg("circle", {cx: x(r.baseline), cy: y, r: 10, fill: good ? "#b3f690" : "#ff8f9b", class: "slide",
        style: {"--dx": (x(r.model) - x(r.baseline)) + "px", "--d": (.4 + i * .08) + "s"}}, s);
    });
    return s;
  }
  function confusion(parent, m, labels, {cell = 64, gap = 4, color = "179,246,144", highlight, short} = {}) {
    const n = m.length, pad = 150;
    const s = frame(parent, pad + n * (cell + gap) + 10, pad + n * (cell + gap) - 40);
    labels.forEach((l, i) => {
      svg("text", {x: pad - 14, y: 20 + i * (cell + gap) + cell / 2 + 6, "text-anchor": "end", "font-size": 16, fill: "#a4b0c1", text: l}, s);
      svg("text", {x: pad + i * (cell + gap) + cell / 2, y: 20 + n * (cell + gap) + 22, "text-anchor": "middle", "font-size": 14, fill: "#8792a3", text: short ? short[i] : l.split(" ").map(w => w[0]).join("")}, s);
    });
    m.forEach((r, i) => {
      const tot = r.reduce((a, b) => a + b, 0);
      r.forEach((v, j) => {
        const k = v / tot, x0 = pad + j * (cell + gap), y0 = 20 + i * (cell + gap);
        const diag = i === j, hot = highlight && highlight[0] === i && highlight[1] === j;
        svg("rect", {x: x0, y: y0, width: cell, height: cell, rx: 8, fill: diag ? `rgb(${color})` : hot ? "#ff8f9b" : "#d5c8fc", class: "cell",
          style: {"--o": Math.max(.06, diag ? k : Math.min(1, k * 2.2)), "--d": ((i + j) * .06) + "s"}}, s);
        svg("text", {x: x0 + cell / 2, y: y0 + cell / 2 + 6, "text-anchor": "middle", "font-size": 17, "font-weight": diag || hot ? 700 : 400,
          fill: diag && k > .5 ? "#10131b" : "#e6ebf2", class: "cell", style: {"--d": ((i + j) * .06 + .2) + "s"}, text: v}, s);
      });
    });
    return s;
  }
  // stacked multichannel EMG on a canvas
  function drawEMG(ctx, clip, i0, i1, {w, h: H, upto = 1, glow = true, colors} = {}) {
    const ch = clip.channels, n = ch.length, lane = H / n;
    ctx.clearRect(0, 0, w, H);
    for (let c = 0; c < n; c++) {
      let m = 1e-12;
      for (let i = i0; i < i1; i++) m = Math.max(m, Math.abs(ch[c][i]));
      const mid = lane * c + lane / 2, k = lane * .46 / m;
      const end = i0 + Math.floor((i1 - i0) * upto);
      ctx.strokeStyle = "#ffffff14"; ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(0, mid); ctx.lineTo(w, mid); ctx.stroke();
      ctx.strokeStyle = colors ? colors[c % colors.length] : "#8fd3ff"; ctx.lineWidth = 1.6;
      if (glow) { ctx.shadowColor = ctx.strokeStyle; ctx.shadowBlur = 6; }
      ctx.beginPath();
      for (let i = i0; i < end; i++) {
        const x = (i - i0) / (i1 - i0) * w, y = mid - ch[c][i] * k;
        i === i0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y);
      }
      ctx.stroke(); ctx.shadowBlur = 0;
    }
  }
  // virtual hand (js/hand.js, same poses as the web lab); tweens to the next pose in 260 ms
  const POSES = [null, [0, 0, .06], [0, 0, 1], [-1.1, 0, .08], [.95, 0, .05], [0, -.46, .06], [0, .56, .06], [0, 0, 0]];
  function handAnim(cv, hue) {
    let id = -1, pose = null, from = null, t0 = 0;
    return (next, now) => {
      if (!cv || typeof drawPose !== "function") return;
      if (next !== id) { id = next; from = pose; t0 = now; }
      const target = POSES[id] || POSES[1];
      if (pose === target) return;
      const k = from && !h.STILL ? Math.min(1, (now - t0) / 260) : 1, e = 1 - Math.pow(1 - k, 3);
      pose = k >= 1 ? target : from.map((v, i) => v + (target[i] - v) * e);
      drawPose(cv, pose, hue);
    };
  }
  const segment = (clip, label) => {
    let a = clip.truth.indexOf(label), b = clip.truth.lastIndexOf(label);
    return a < 0 ? [0, clip.t.length] : [a, b + 1];
  };

  // ============================================================== 1 · Title
  register({chapter: "INTRO", steps: 1, auto: [21],
    notes: [
      "Imagine putting on a muscle sensor for the very first time. Can a model that was trained on other people tell what you are doing? That is our question. We are Group 12, and we test it on three public datasets and on a device we built ourselves."],
    html: `<canvas id="titleWave" width="1920" height="300"></canvas>
      <div style="margin-top:80px">
        <p class="eyebrow" data-at="0">61.501 Production Ready ML · Group 12 · AI for Social Good</p>
        <h1 class="title" style="font-size:92px;--d:.15s;max-width:1600px" data-at="0">Can muscle signals reveal<br><em>what a new user is doing?</em></h1>
        <p class="lede" data-at="0" style="--d:.35s">Classic machine learning on surface EMG — gestures, finger force, fatigue — scored only on people the model has never seen, plus a two-channel device we built.</p>
        <div class="members" data-at="0" style="--d:.55s">${["Ma Mingyang", "Han Yuchen", "Zhou Ying", "Wei Xin", "Gao Ruiyan", "Li Ji"].map(n => `<span class="pill">${n}</span>`).join("")}</div>
      </div>`,
    enter(el) {
      const cv = $("#titleWave", el), ctx = cv.getContext("2d");
      if (!S) return;
      const clip = S.clips[2], [a0, a1] = segment(clip, 2), ch = clip.channels[3].slice(a0, a1), n = ch.length;
      let m = 1e-12; for (const v of ch) m = Math.max(m, Math.abs(v));
      if (h.STILL) { draw(0); return; }
      function draw(now) {
        ctx.clearRect(0, 0, 1920, 300);
        const off = Math.floor(now / 6) % n;
        for (const [shift, col, a] of [[0, "#b3f690", 1], [700, "#d5c8fc", .35]]) {
          ctx.strokeStyle = col; ctx.globalAlpha = a; ctx.lineWidth = 2; ctx.shadowColor = col; ctx.shadowBlur = 14;
          ctx.beginPath();
          for (let x = 0; x < 1920; x += 2) {
            const v = ch[(off + shift + Math.floor(x / 1.2)) % n];
            const y = 150 - v / m * 120 * Math.sin(Math.PI * x / 1920);
            x ? ctx.lineTo(x, y) : ctx.moveTo(x, y);
          }
          ctx.stroke();
        }
        ctx.globalAlpha = 1; ctx.shadowBlur = 0;
      }
      return loop(draw);
    }});

  // ============================================================== 2 · What is EMG? (schematic animation + one real channel)
  // schematic: brain -> motor neuron -> muscle fibres; skin electrodes; geometry in a 1000 x 640 viewBox
  const NERVE = "M150,150 C230,240 300,300 420,330 S560,372 600,404";
  const FIBRES = [412, 432, 452, 472, 492, 512];
  const JUNCT = [[600, 432], [690, 452], [780, 472], [870, 452]];
  register({chapter: "INTRO", steps: 3, auto: [11, 13, 14], in: {type: "glide"},
    notes: [
      "What is EMG? Every movement starts in the brain. A motor neuron carries the command to the muscle, and the muscle fibres fire and contract.",
      "Each firing makes a tiny electrical pulse. Electrodes on the skin pick up the sum of many pulses: surface electromyography, or EMG. On the right is a real forearm recording.",
      "Work harder and more motor units fire, faster, so the signal grows: about 15 microvolts relaxed, 270 when clenched, eighteen times more. That is why EMG drives prosthetic hands, rehabilitation and gesture control."],
    html: `<p class="eyebrow">Introduction · surface electromyography</p><h1 class="title">What is <em>EMG</em>?</h1>
      <div class="grid" style="grid-template-columns:1080px 1fr;gap:28px;margin-top:10px;align-items:start">
        <div class="card emgfig" data-at="0" style="padding:16px 22px">
          <svg viewBox="0 24 1000 586" class="emgsvg">
            <defs><radialGradient id="ripple"><stop offset="0" stop-color="#ffcf7a" stop-opacity=".0"/><stop offset=".7" stop-color="#ffcf7a" stop-opacity=".55"/><stop offset="1" stop-color="#ffcf7a" stop-opacity="0"/></radialGradient></defs>
            <!-- brain + spinal cord -->
            <path d="M60,120 C40,60 110,30 150,52 C190,30 250,58 236,110 C262,150 210,190 170,176 C150,200 90,196 86,170 C50,170 40,140 60,120Z" class="ink" pathLength="1" stroke="#d5c8fc" fill="#d5c8fc14"/>
            <path d="M110,82 q20,20 0,40 M160,70 q-18,26 6,52 M200,92 q-20,20 4,46" class="ink" pathLength="1" stroke="#d5c8fc" fill="none" style="--d:.3s"/>
            <text x="148" y="222" text-anchor="middle" class="fig-note">brain</text>
            <!-- motor neuron -->
            <path id="nerve" d="${NERVE}" class="ink" pathLength="1" stroke="#b3f690" stroke-width="4" fill="none" style="--d:.5s"/>
            ${JUNCT.slice(1).map(([x, y], i) => `<path d="M600,404 Q${(600 + x) / 2},${376 + i * 6} ${x},${y - 12}" class="ink" pathLength="1" stroke="#b3f690" stroke-width="2.5" fill="none" style="--d:${(1 + i * .15).toFixed(2)}s"/>`).join("")}
            <text x="330" y="270" class="fig-note" fill="#b3f690" transform="rotate(24 330 270)">motor neuron</text>
            ${[0, .55, 1.1].map(b => `<circle r="9" fill="#b3f690" class="npulse" visibility="hidden"><set attributeName="visibility" to="visible" begin="${b}s"/><animateMotion dur="1.65s" begin="${b}s" repeatCount="indefinite" path="${NERVE}"/></circle>`).join("")}
            <!-- skin + electrodes (step 1) -->
            <g data-at="1" class="fade">
              <rect x="330" y="322" width="650" height="26" rx="6" fill="#e8c4a83a" stroke="#e8c4a866"/>
              <text x="972" y="314" text-anchor="end" class="fig-note">skin</text>
              ${[[640, "#8fd3ff"], [760, "#8fd3ff"]].map(([x, c]) => `<rect x="${x - 26}" y="306" width="52" height="18" rx="6" fill="${c}"/><path d="M${x},306 C${x},230 ${x + 120},200 1000,${x === 640 ? 170 : 200}" stroke="${c}" stroke-width="3" fill="none" class="ink" pathLength="1" style="--d:.4s"/>`).join("")}
              <text x="600" y="298" text-anchor="end" class="fig-note" fill="#8fd3ff">electrodes →</text><text x="990" y="150" text-anchor="end" class="fig-note" fill="#8fd3ff">to amplifier</text>
            </g>
            <!-- muscle -->
            <path class="musc" d="M360,462 C470,372 870,372 980,462 C870,552 470,552 360,462Z" fill="#ff8f9b1e" stroke="#ff8f9b" stroke-width="2.5"/>
            ${FIBRES.map((y, i) => `<path d="M${400 + Math.abs(i - 2.5) * 22},${y} C560,${y - 6} 780,${y + 6} ${940 - Math.abs(i - 2.5) * 22},${y}" class="fibre" stroke="#ff8f9b" stroke-width="5" stroke-linecap="round" fill="none" style="--d:${(i * .09).toFixed(2)}s"/>`).join("")}
            <text x="670" y="590" text-anchor="middle" class="fig-note" fill="#ff8f9b">muscle fibres contract</text>
            ${JUNCT.map(([x, y]) => `<circle cx="${x}" cy="${y - 12}" r="7" fill="#b3f690"/>`).join("")}
            <!-- electrical pulses spreading to the skin (step 1) -->
            <g data-at="1" class="fade">${JUNCT.map(([x, y], i) => [0, .7].map(b => `<circle cx="${x}" cy="${y - 12}" r="10" fill="none" stroke="#ffcf7a" stroke-width="3" class="ripple" style="animation-delay:${(i * .2 + b).toFixed(2)}s"/>`).join("")).join("")}</g>
          </svg>
          <ol class="emgsteps">
            <li data-at="0" style="--d:.6s"><b>1</b>The brain sends a command down a motor neuron</li>
            <li data-at="1"><b>2</b>Fibres fire: tiny electrical pulses reach the skin</li>
            <li data-at="2"><b>3</b>More effort: more units, faster firing, bigger signal</li>
          </ol>
        </div>
        <div class="grid" style="gap:20px">
          <div class="card" data-at="1" style="padding:22px 26px"><span class="tag">Real recording · one forearm electrode</span>
            <canvas id="emgLive" width="640" height="300" style="width:100%;display:block"></canvas>
            <p class="emgnow"><span id="emgState">relaxed</span><b class="num" id="emgUv">0</b><small> µV RMS</small></p></div>
          <div class="card" data-at="2"><span class="tag">Same electrode · RMS amplitude</span><div id="emgBars"></div>
            <p style="margin-top:8px">Clenching makes the signal <b class="mint">≈18× larger</b>: EMG tells us how hard a muscle works.</p></div>
        </div>
      </div>`,
    setup(el) {
      if (!S) return;
      const clip = S.clips[2], x = clip.channels[0], tr = clip.truth;
      const rms = lab => { let a = 0, n = 0; tr.forEach((l, i) => { if (l === lab) { a += x[i] * x[i]; n++; } }); return Math.sqrt(a / n) * 1e6; };
      el._emg = {x, tr, rest: rms(1), fist: rms(2)};
      hbars($("#emgBars", el), [{label: "Relaxed", value: el._emg.rest, color: "#8fd3ff", digits: 0, suffix: " µV"}, {label: "Clenched", value: el._emg.fist, color: "#ffcf7a", digits: 0, suffix: " µV"}], {w: 640, label: 150, row: 58, max: el._emg.fist * 1.25});
    },
    show(el, k) { runTicks($("#emgBars", el), k >= 2); },
    enter(el) {
      const E = el._emg; if (!E) return;
      const cv = $("#emgLive", el), ctx = cv.getContext("2d"), W = 640, H = 300, N = E.x.length, span = 2400;
      const m = Math.max(...E.x.map(Math.abs)), t0 = performance.now();
      return loop(now => {
        const end = h.STILL ? 5400 : Math.floor(Math.max(0, now - t0)) % N;      // ~1000 samples per second, as recorded
        ctx.clearRect(0, 0, W, H);
        ctx.strokeStyle = "#ffffff14"; ctx.beginPath(); ctx.moveTo(0, H / 2); ctx.lineTo(W, H / 2); ctx.stroke();
        ctx.strokeStyle = "#8fd3ff"; ctx.lineWidth = 1.5; ctx.shadowColor = "#8fd3ff"; ctx.shadowBlur = 6; ctx.beginPath();
        for (let q = 0; q < span; q += 2) {
          const i = (end - span + q + N) % N, px = q / span * W, py = H / 2 - E.x[i] / m * H * .46;
          q ? ctx.lineTo(px, py) : ctx.moveTo(px, py);
        }
        ctx.stroke(); ctx.shadowBlur = 0;
        let a = 0; for (let q = 0; q < 200; q++) { const v = E.x[(end - q + N) % N]; a += v * v; }
        const uv = Math.sqrt(a / 200) * 1e6, lab = E.tr[end];
        $("#emgUv", el).textContent = uv.toFixed(0);
        $("#emgState", el).textContent = lab === 2 ? "clenched" : lab === 1 ? "relaxed" : "changing";
        $("#emgState", el).className = lab === 2 ? "amber" : "sky";
      });
    }});

  const DW = window.DEVICE_WINDOWS || null;
  const DCOL = ["#78909c", "#ff8f9b", "#8fd3ff", "#b3f690"];
  const FW = window.FATIGUE_WALK || null;
  // ============================================================== 2b · Same muscles, different situations: a concept page (cards morph into the datasets)
  // Illustrations only: the body drawings and squiggles are schematic, real data starts on the next page.
  const SKIN = "#e8c4a8", SKIN_F = "#e8c4a814";
  // a deterministic EMG-like squiggle: n points between x0 and x1 around y, amplitude envelope amp(t), wiggle rate rate(t)
  function squiggle(x0, x1, y, amp, rate = () => 1, n = 160, seed = 3) {
    let ph = 0, r = seed;
    const rnd = () => ((r = (r * 9301 + 49297) % 233280) / 233280) * 2 - 1;
    const pts = [];
    for (let q = 0; q <= n; q++) {
      const t = q / n; ph += .9 * rate(t);
      pts.push([x0 + (x1 - x0) * t, y - amp(t) * (Math.sin(ph) * .6 + rnd() * .55)]);
    }
    return "M" + pts.map(([a, b]) => a.toFixed(1) + "," + b.toFixed(1)).join("L");
  }
  // whole forearm seen from the thumb side: elbow left, hand right. Muscle bellies sit near the elbow and run into thin tendons at the wrist:
  // back of the forearm (extensors, top) and palm side (flexors, bottom)
  const FOREARM = `<path d="M6,62 C50,48 120,50 180,66 C230,78 270,84 300,86 L300,136 C268,138 228,146 180,152 C120,160 50,162 6,152Z" fill="${SKIN_F}" stroke="${SKIN}" stroke-width="2.5"/>`;
  const BELLY = (cls, d, tendon, c) => `<g class="${cls}"><path d="${d}" fill="${c}" fill-opacity=".9"/><path d="${tendon}" fill="none" stroke="${c}" stroke-width="4" stroke-linecap="round"/>
    ${[0, 1, 2].map(k => `<path d="${d}" fill="none" stroke="#10131b" stroke-opacity=".25" stroke-width="1.2" transform="translate(0,${(k - 1) * 4}) scale(1,1)"/>`).join("")}</g>`;
  const EXT = cls => BELLY(cls, "M20,68 C70,52 140,58 196,78 C150,92 80,94 22,88Z", "M196,78 C236,86 270,90 302,92", "#8fd3ff");
  const FLEX = cls => BELLY(cls, "M20,146 C80,164 150,160 200,142 C150,124 80,118 22,124Z", "M200,142 C240,138 272,134 302,132", "#ffcf7a");
  const PALM = `<path d="M300,86 C318,80 340,82 352,88 L352,136 C336,142 316,142 300,136Z" fill="${SKIN_F}" stroke="${SKIN}" stroke-width="2.5"/>`;
  const HAND_OPEN = `${[0, 1, 2, 3].map(k => `<rect x="346" y="${88 + k * 12}" width="${50 - k * 5}" height="11" rx="5.5" fill="#262b36" stroke="${SKIN}" stroke-width="2"/>`).join("")}${PALM}
    <path d="M312,86 C320,70 336,62 352,64 C358,66 357,73 350,75 C340,77 332,83 328,90" fill="#262b36" stroke="${SKIN}" stroke-width="2.2" stroke-linejoin="round"/>`;
  const HAND_FIST = `${PALM}<path d="M348,88 C372,84 382,94 382,112 C382,132 372,140 348,136Z" fill="#262b36" stroke="${SKIN}" stroke-width="2.5"/>
    <path d="M352,100 H374 M352,112 H378 M352,124 H374" stroke="${SKIN}" stroke-width="1.6" stroke-opacity=".7"/><path d="M314,88 C330,78 352,82 366,96" fill="none" stroke="${SKIN}" stroke-width="2.5" stroke-linecap="round"/>`;
  const MUSC_LABEL = (x, y, t, c, anchor = "start") => `<text x="${x}" y="${y}" text-anchor="${anchor}" font-size="16" font-family="Consolas,monospace" fill="${c}">${t}</text>`;

  const FIGS = [
    // 0 · gestures: fist uses both groups, wrist up the back, wrist down the palm side
    `<g mask="url(#armfade)">${FOREARM}${EXT("cx-ext")}${FLEX("cx-flex")}</g>
     <g class="cx-fist">${HAND_FIST}</g>
     <g class="cx-up" style="transform-origin:300px 111px">${HAND_OPEN}</g>
     <g class="cx-down" style="transform-origin:300px 111px">${HAND_OPEN}</g>
     ${MUSC_LABEL(20, 38, "back of the forearm", "#8fd3ff")}${MUSC_LABEL(20, 186, "palm side", "#ffcf7a")}
     <g font-size="23" font-weight="700" text-anchor="middle" fill="#e6ebf2"><text class="cx-t1" x="200" y="232">Make a fist</text><text class="cx-t2" x="200" y="232">Bend the wrist up</text><text class="cx-t3" x="200" y="232">Bend the wrist down</text></g>
     <g font-size="17" text-anchor="middle" fill="#8792a3"><text class="cx-t1" x="200" y="258">both sides work</text><text class="cx-t2" x="200" y="258">the back works</text><text class="cx-t3" x="200" y="258">the palm side works</text></g>`,
    // 1 · force: squeeze a ball, the palm-side muscles work harder, the squiggle grows
    `<g mask="url(#armfade)">${FOREARM}${EXT("dim")}${FLEX("cf-flex")}</g>
     <ellipse class="cf-ball" cx="378" cy="112" rx="26" ry="26" fill="#ff8f9b" style="transform-origin:378px 112px"/>${HAND_FIST}
     ${MUSC_LABEL(20, 186, "palm side: closes the fingers", "#ffcf7a")}
     <g class="cf-wave" style="transform-origin:200px 228px"><path d="${squiggle(10, 390, 228, t => 22 * (.35 + .65 * Math.sin(Math.PI * t) ** 2), () => 1.3)}" fill="none" stroke="#ffcf7a" stroke-width="2.2"/></g>
     <text x="10" y="268" font-size="16" fill="#8792a3">gentle squeeze</text><text x="390" y="268" text-anchor="end" font-size="16" fill="#8792a3">hard squeeze</text>`,
    // 2 · fatigue: arm held out to the side, the shoulder muscle (deltoid) tires, the squiggle slows down
    `<circle cx="70" cy="40" r="24" fill="${SKIN_F}" stroke="${SKIN}" stroke-width="2.5"/><path d="M62,63 L78,63 L80,74 L60,74Z" fill="${SKIN_F}" stroke="${SKIN}" stroke-width="2"/>
     <path d="M14,180 C16,128 22,98 40,84 C54,76 86,76 100,84 C112,100 114,136 110,180Z" fill="${SKIN_F}" stroke="${SKIN}" stroke-width="2.5"/>
     <g class="cg-arm" style="transform-origin:100px 92px"><path d="M94,80 C160,76 250,80 322,86 L322,102 C250,106 160,110 96,110Z" fill="${SKIN_F}" stroke="${SKIN}" stroke-width="2.5"/>
       <circle cx="334" cy="94" r="13" fill="${SKIN_F}" stroke="${SKIN}" stroke-width="2.5"/><rect x="344" y="78" width="12" height="32" rx="4" fill="#8792a3"/></g>
     <path class="cg-delt" d="M80,80 C94,64 126,66 140,82 C134,100 110,110 90,104 C80,96 76,88 80,80Z" fill="#d5c8fc"/>
     ${MUSC_LABEL(150, 56, "shoulder muscle (deltoid)", "#d5c8fc")}
     <g transform="translate(240,130)"><rect width="56" height="26" rx="5" fill="none" stroke="#8792a3" stroke-width="2"/><rect x="56" y="8" width="5" height="10" rx="2" fill="#8792a3"/><rect class="cg-fill" x="3" y="3" width="50" height="20" rx="3" fill="#b3f690" style="transform-origin:3px 13px"/></g>
     <text x="310" y="149" font-size="15" fill="#8792a3">energy</text>
     <path d="${squiggle(10, 390, 228, () => 20, t => 2.2 - 1.75 * t, 150, 7)}" fill="none" stroke="#d5c8fc" stroke-width="2.2"/>
     <text x="10" y="268" font-size="16" fill="#8792a3">fresh: fast wiggles</text><text x="390" y="268" text-anchor="end" font-size="16" fill="#8792a3">tired: slower</text>`,
    // 3 · our device: only two sensors on the forearm, one on each side
    `<g mask="url(#armfade)">${FOREARM}${EXT("cd-ext")}${FLEX("cd-flex")}</g>${HAND_OPEN}
     <rect x="104" y="44" width="36" height="14" rx="5" fill="#b3f690"/><rect x="104" y="155" width="36" height="14" rx="5" fill="#b3f690"/>
     <path d="M122,44 C122,20 180,14 262,14 M140,162 C200,178 250,190 262,190" fill="none" stroke="#b3f690" stroke-width="2.5"/>
     <rect x="262" y="0" width="92" height="30" rx="6" fill="#1c2a22" stroke="#b3f690" stroke-width="2"/><text x="308" y="20" text-anchor="middle" font-size="15" font-family="Consolas,monospace" fill="#b3f690">our board</text>
     <rect x="262" y="176" width="92" height="30" rx="6" fill="#1c2a22" stroke="#b3f690" stroke-width="2" opacity="0"/>
     ${MUSC_LABEL(8, 30, "sensor 1: back", "#b3f690")}${MUSC_LABEL(8, 192, "sensor 2: palm side", "#b3f690")}
     <text x="200" y="250" text-anchor="middle" font-size="22" font-weight="700" fill="#e6ebf2">2 sensors instead of 8</text>`];
  const FEATS = [
    ["Which gesture?", "Forearm", "Which muscles are working?", "Different movements use different muscles.", "the pattern: which muscles light up"],
    ["How much force?", "Forearm · palm side", "How hard are they working?", "Squeeze harder and the signal gets bigger.", "the size of the signal"],
    ["How tired?", "Shoulder", "Are they getting tired?", "A tiring muscle fires more slowly.", "how fast the signal wiggles"],
    ["Can it leave the lab?", "Forearm · two sensors", "Is a cheap device enough?", "Our own device listens with only two sensors.", "two signals instead of eight"]];
  register({chapter: "INTRO", steps: 2, auto: [12, 12], in: {type: "dive", from: ".emgsvg .musc"},
    notes: [
      "The same muscles tell us different things. Which gesture? Each movement uses a different set of forearm muscles. How much force? Squeeze harder and the signal gets bigger.",
      "How tired? A tiring shoulder muscle fires more slowly. And can a cheap device do it, with two sensors instead of eight? Each question needs real data."],
    html: `<p class="eyebrow">The idea · same muscles, different situations · illustration</p><h1 class="title">Each situation leaves <em>its own fingerprint</em></h1>
      <div class="grid" style="grid-template-columns:repeat(4,1fr);margin-top:30px">
        ${FEATS.map(([q, part, h3, txt, feat], i) => `
          <div class="card fcard" data-at="${i < 2 ? 0 : 1}" data-morph="c${i}" style="--d:${(i % 2) * .35}s"><span class="tag">${q}</span>
            <svg class="cfig cfig${i}" viewBox="0 0 400 275"><defs><linearGradient id="armfadeG"><stop offset="0" stop-color="#000"/><stop offset=".16" stop-color="#fff"/></linearGradient><mask id="armfade" maskUnits="userSpaceOnUse" x="0" y="0" width="400" height="275"><rect width="400" height="275" fill="url(#armfadeG)"/></mask></defs>${FIGS[i]}</svg>
            <h3>${h3}</h3><p>${txt}</p><p class="feat">What we look at: <b>${feat}</b></p></div>`).join("")}
      </div>`});

  // ============================================================== 3 · Data, then how each dataset is split by person
  const DSETS = [
    ["UCI EMG for Gestures", 36, "8 channels · 6-class classification", "Which gesture?", "sky", T.gesture?.split?.subjects],
    ["putEMG-Force", 44, "24 channels · 10-target regression", "How much force?", "amber", T.continuous?.split?.subjects],
    ["Zenodo fatigue v2", 13, "4 muscles · 3-class classification", "How tired?", "lav", T.fatigue_full?.split?.subjects]];
  const SPLITCOL = {train: "#7fbf6a", validation: "#a996f0", test: "#ffb86b"};
  register({chapter: "INTRO", steps: 2, auto: [15, 22], in: {type: "morph"},
    notes: [
      "So each card became a dataset: UCI gestures, 36 people and 8 channels; putEMG-Force, 44 people with finger-force sensors; a Zenodo fatigue set, 13 people who rated their own tiredness; and our own two-channel device.",
      "Before anything else, we split by person, never by window. Gestures 22, 7 and 7 for training, validation and test; force 26, 9 and 9. Fatigue has only 13 people, so its final numbers use cross-validation where everyone is tested once. The device holds out one recording round at a time."],
    html: `<p class="eyebrow">Data</p><h1 class="title">Three public datasets, <em>one device of our own</em></h1>
      <div class="grid" style="grid-template-columns:repeat(4,1fr);margin-top:34px">
        ${DSETS.map((c, i) => `
          <div class="card dcard" data-at="0" data-morph="c${i}" style="--d:${i * .18}s"><span class="tag">${c[3]}</span><h3>${c[0]}</h3>
            <div class="dstage"><div class="big ${c[4]}"><span class="num tickme" data-to="${c[1]}" data-digits="0"></span><small> people</small></div><div class="dots" data-i="${i}"></div></div>
            <p>${c[2]}</p><p class="dsplit" data-at="1"></p></div>`).join("")}
        <div class="card dcard glow" data-at="0" data-morph="c3" style="--d:.54s"><span class="tag mint">Can it leave the lab?</span><h3>Our two-channel device</h3>
          <div class="dstage"><div class="big mint"><span class="num tickme" data-to="2" data-digits="0"></span><small> channels</small></div><div class="dots" data-i="3"></div></div>
          <p>4-class LDA · ESP32-S3 + ADS1292R · 2000 Hz</p><p class="dsplit" data-at="1">1 volunteer · 5 rounds · each round held out once</p></div>
      </div>
      <div class="legend" data-at="1" style="margin-top:26px">${Object.entries(SPLITCOL).map(([k, c]) => `<span><i style="background:${c}"></i>${{train: "Train · fit the model", validation: "Validation · choose the model", test: "Test · held-out participants, scored at the end"}[k]}</span>`).join("")}</div>
      <p class="lede" data-at="1" style="margin-top:18px;--d:.3s">Split by person <b class="mint">before</b> cutting windows: a test person never appears in training or in model choice.</p>`,
    setup(el) {
      const P = 20, D = 15;     // dot pitch and size
      $$(".dots", el).forEach(box => {
        const i = Number(box.dataset.i), out = [];
        if (i < 3) {
          const sp = DSETS[i][5]; if (!sp) return;
          let x0 = 0;
          for (const g of ["train", "validation", "test"]) {
            const n = sp[g].length, cols = g === "train" ? Math.ceil(n / 4) : Math.min(3, n);
            sp[g].forEach((id, q) => out.push({x: x0 + (q % cols) * P, y: Math.floor(q / cols) * P, g, title: `${g} · ${id}`}));
            const lab = document.createElement("label"); lab.textContent = `${g === "validation" ? "VAL" : g.toUpperCase()} ${n}`; lab.style.left = x0 + "px"; box.appendChild(lab);
            x0 += Math.max(cols * P, 66) + 16;
          }
          const tr = sp.train.length, va = sp.validation.length, te = sp.test.length;
          $(".dsplit", box.closest(".card")).textContent = i === 2 ? `${tr} · ${va} · ${te}, then 4-fold CV: everyone tested once` : `fit on ${tr} · choose on ${va} · test on ${te} held-out`;
        } else {
          for (let r = 0; r < 5; r++) out.push({x: r * 54, y: 0, g: r === 4 ? "test" : "train", text: "R" + (r + 1), w: 46});
          const lab = document.createElement("label"); lab.textContent = "R1–R4 FIT · R5 TESTS · ×5"; lab.style.left = "0px"; lab.style.top = "60px"; box.appendChild(lab);
        }
        out.forEach((o, q) => {
          const d = document.createElement("i"); d.className = "pdot" + (o.w ? " round" : "");
          d.style.background = SPLITCOL[o.g]; d.title = o.title || "";
          if (o.text) d.textContent = o.text;
          d.dataset.x = o.x; d.dataset.y = o.y; d.style.setProperty("--d", (.15 + q * .025).toFixed(3) + "s");
          box.appendChild(d);
        });
      });
    },
    show(el, k) {
      $$(".card", el).forEach(c => { runTicks(c, k >= 0); c.classList.toggle("split", k >= 1); });
      $$(".pdot", el).forEach(d => { d.style.left = (k >= 1 ? d.dataset.x : 10) + "px"; d.style.top = (k >= 1 ? d.dataset.y : 20) + "px"; });
    }});

  // ============================================================== 3 · For social good (line figures)
  const ink = (d, extra = "") => `pathLength="1" class="ink" ${extra}`;
  const FIG = {
    // 1 · grip assistance for muscle weakness: glove closes around a cup when the forearm EMG fires
    grip: `
      <line x1="150" y1="226" x2="150" y2="150" ${ink()} stroke="#5b6577"/><line x1="96" y1="176" x2="152" y2="176" ${ink()} stroke="#5b6577"/>
      <circle cx="80" cy="58" r="17" ${ink()}/><line x1="80" y1="75" x2="84" y2="150" ${ink()}/>
      <path d="M84 150 L126 150 L128 214" ${ink()}/><path d="M82 96 L128 122 L176 112" ${ink()}/>
      <rect x="138" y="108" width="20" height="12" rx="3" ${ink()} stroke="#d5c8fc" style="--d:.5s"/>
      <path class="pulse" d="M136 98 l6 -8 l5 12 l5 -16 l5 12 l5 -4" stroke="#d5c8fc" fill="none"/>
      <rect x="226" y="88" width="34" height="46" rx="5" ${ink()} stroke="#ffcf7a" style="--d:.7s"/>
      <rect x="176" y="98" width="30" height="26" rx="9" ${ink()} stroke="#b3f690" style="--d:.6s"/>
      <g class="anim grip" style="transform-origin:204px 104px"><path d="M204 100 q18 -6 24 4 M204 110 q20 -2 24 6 M204 120 q18 2 22 8" stroke="#b3f690" fill="none"/></g>
      <text x="176" y="160" class="fig-note">assisted grip</text>`,
    // 2 · wireless gesture control: armband sends a command, the lamp switches on
    remote: `
      <circle cx="70" cy="56" r="17" ${ink()}/><line x1="70" y1="73" x2="70" y2="150" ${ink()}/>
      <path d="M70 150 L54 222 M70 150 L86 222" ${ink()}/><path d="M70 92 L102 84 L124 60" ${ink()}/><path d="M70 96 L56 132" ${ink()}/>
      <rect x="99" y="70" width="18" height="12" rx="3" transform="rotate(-40 108 76)" ${ink()} stroke="#d5c8fc" style="--d:.5s"/>
      <g class="anim arcs">${[14, 26, 38].map((r, i) => `<path d="M${128 + r * .7} ${58 - r * .7} A ${r} ${r} 0 0 1 ${128 + r * .7} ${58 + r * .7}" stroke="#d5c8fc" fill="none" style="animation-delay:${i * .25}s"/>`).join("")}</g>
      <line x1="250" y1="224" x2="250" y2="118" ${ink()} stroke="#5b6577" style="--d:.6s"/><path d="M226 118 L274 118 L258 86 L242 86 Z" ${ink()} stroke="#5b6577" style="--d:.7s"/>
      <circle cx="250" cy="128" r="9" class="anim bulb" fill="#ffcf7a" stroke="none"/>
      <text x="196" y="246" class="fig-note">gesture → light</text>`,
    // 3 · prosthetic hand driven by electrodes on the residual limb
    prosthesis: `
      <circle cx="76" cy="56" r="17" ${ink()}/><line x1="76" y1="73" x2="78" y2="150" ${ink()}/>
      <path d="M78 150 L62 222 M78 150 L94 222" ${ink()}/><path d="M76 94 L112 124 L138 138" ${ink()}/>
      <circle cx="124" cy="129" r="4" fill="#d5c8fc" class="pulse-dot"/><circle cx="132" cy="134" r="4" fill="#d5c8fc" class="pulse-dot" style="animation-delay:.4s"/>
      <rect x="138" y="128" width="46" height="20" rx="6" ${ink()} stroke="#b3f690" stroke-width="5" style="--d:.5s"/>
      <rect x="184" y="124" width="22" height="28" rx="5" ${ink()} stroke="#b3f690" style="--d:.6s"/>
      <g class="anim pgrip" style="transform-origin:206px 130px"><path d="M206 128 l14 -6 l10 6 M206 138 l16 0 l10 8 M206 148 l14 4 l8 9" stroke="#b3f690" fill="none"/>
        <circle cx="220" cy="122" r="2.5" fill="#b3f690"/><circle cx="222" cy="138" r="2.5" fill="#b3f690"/><circle cx="220" cy="152" r="2.5" fill="#b3f690"/></g>
      <circle cx="246" cy="140" r="12" ${ink()} stroke="#ffcf7a" style="--d:.8s"/>
      <text x="170" y="190" class="fig-note">myoelectric hand</text>`,
    // 4 · rehabilitation: elbow curls against a band, progress over weeks
    rehab: `
      <circle cx="70" cy="56" r="17" ${ink()}/><line x1="70" y1="73" x2="72" y2="150" ${ink()}/>
      <path d="M72 150 L58 222 M72 150 L86 222" ${ink()}/><line x1="70" y1="92" x2="72" y2="140" ${ink()}/>
      <rect x="62" y="104" width="16" height="11" rx="3" ${ink()} stroke="#d5c8fc" style="--d:.5s"/>
      <g class="anim curl" style="transform-origin:72px 140px"><line x1="72" y1="140" x2="114" y2="140" stroke="#e6ebf2"/><path d="M114 140 Q 100 190 86 222" stroke="#ffcf7a" stroke-dasharray="5 5" fill="none"/></g>
      ${[0, 1, 2, 3, 4].map(i => `<rect x="${170 + i * 24}" y="${200 - (30 + i * 22)}" width="16" height="${30 + i * 22}" rx="4" fill="#b3f690" fill-opacity="${.35 + i * .15}" class="bar v" style="--d:${.6 + i * .15}s"/>`).join("")}
      <line x1="164" y1="201" x2="290" y2="201" stroke="#5b6577"/><text x="170" y="222" class="fig-note">week 1 → 5</text>`,
    // 5 · fitness quality: curl with a dumbbell, fatigue gauge creeping towards red
    fitness: `
      <circle cx="70" cy="56" r="17" ${ink()}/><line x1="70" y1="73" x2="72" y2="150" ${ink()}/>
      <path d="M72 150 L58 222 M72 150 L86 222" ${ink()}/><line x1="70" y1="92" x2="72" y2="138" ${ink()}/>
      <rect x="62" y="102" width="16" height="11" rx="3" ${ink()} stroke="#d5c8fc" style="--d:.5s"/>
      <g class="anim lift" style="transform-origin:72px 138px"><line x1="72" y1="138" x2="114" y2="138" stroke="#e6ebf2"/>
        <line x1="114" y1="126" x2="114" y2="150" stroke="#ffcf7a" stroke-width="5"/><rect x="108" y="122" width="12" height="7" rx="2" fill="#ffcf7a"/><rect x="108" y="147" width="12" height="7" rx="2" fill="#ffcf7a"/></g>
      <path d="M176 176 A 56 56 0 0 1 204 128" stroke="#b3f690" stroke-width="9" fill="none" ${ink()} style="--d:.6s"/>
      <path d="M204 128 A 56 56 0 0 1 260 128" stroke="#ffcf7a" stroke-width="9" fill="none" ${ink()} style="--d:.75s"/>
      <path d="M260 128 A 56 56 0 0 1 288 176" stroke="#ff8f9b" stroke-width="9" fill="none" ${ink()} style="--d:.9s"/>
      <g class="anim needle" style="transform-origin:232px 176px"><line x1="232" y1="176" x2="232" y2="132" stroke="#e6ebf2" stroke-width="4"/></g><circle cx="232" cy="176" r="6" fill="#e6ebf2"/>
      <text x="186" y="206" class="fig-note">form ✓ · fatigue ↑</text>`,
  };
  const SOCIAL = [
    ["grip", "Muscle weakness", "Independence in daily life", "After a stroke or with myasthenia, people can hold a cup, a pen or a door handle again without a carer.", ["D force", "E fatigue"]],
    ["remote", "Limited mobility", "Access without touch", "Small gestures switch lights, steer a wheelchair or work a computer for people who cannot reach a switch.", ["C gesture", "G device"]],
    ["prosthesis", "Limb loss", "Affordable prosthetics", "Light models on a cheap microcontroller can drive a myoelectric hand at a fraction of today's cost.", ["C gesture", "D force"]],
    ["rehab", "Rehabilitation", "Recovery measured at home", "Progress is measured between clinic visits, so rural and low-income patients are not left behind.", ["D force", "G device"]],
    ["fitness", "Work & sport", "Prevention before injury", "Early signs of fatigue and poor form are caught before they turn into overuse injuries.", ["E fatigue", "G device"]],
  ];
  register({chapter: "INTRO", steps: 2, auto: [13, 11], in: {type: "pan"},
    notes: [
      "Why does this matter? Muscle signals can give people back independence: grip assistance after a stroke, hands-free control, affordable prosthetic hands, rehabilitation measured at home, and catching fatigue before an injury.",
      "Our contribution is evidence and open tools: which methods still work on unseen people, how much calibration a cheap device needs, and code anyone can rerun."],
    html: `<p class="eyebrow">AI for social good · why this work matters</p><h1 class="title" style="font-size:64px">The social value: <em>independence, access, recovery</em></h1>
      <div class="grid" style="grid-template-columns:repeat(5,1fr);gap:20px;margin-top:30px">
        ${SOCIAL.map(([k, tag, name, text, uses], i) => `
          <div class="card social" data-at="0" data-morph="c${i}" style="--d:${i * .35}s;padding:24px 24px 26px">
            <span class="tag">${tag}</span>
            <svg viewBox="0 0 300 250" class="fig" style="--d:${i * .35}s">${FIG[k]}</svg>
            <h3 style="font-size:26px;margin-top:2px">${name}</h3><p style="font-size:18px">${text}</p>
            <div class="uses">${uses.map(u => `<span>${u}</span>`).join("")}</div>
          </div>`).join("")}
      </div>
      <p class="lede" data-at="1" style="margin-top:26px;font-size:27px">Our contribution is not a product but <b class="mint">evidence and open tools</b>: what still works on people a model has never seen, how much calibration a low-cost device needs, and code anyone can reproduce.</p>`,
    show(el, k) { $$(".uses span", el).forEach(s => s.classList.toggle("lit", k >= 1)); }});

  // ============================================================== 4 · Pipeline + the shared modules every task is built on
  const flowNodes = [["01", "Raw records", "check people, channels, timing"], ["02", "Split by person", "grouped · no leakage"],
    ["03", "Windows", "inside one recording only"], ["04", "Features", "RMS · MAV · WL per channel"], ["05", "Model search", "LR · kNN · RF · Ridge · ExtraTrees"],
    ["06", "Test", "held-out people vs a baseline"], ["07", "Share", "model card · Docker · web"]];
  // what src/emginsight provides at each stage: [name, detail, shared?]
  const MODS = [[["reading.py", "per dataset", 0], ["signal.bandpass", "common", 1]], [["split_subject_ids", "common.splitting", 1]],
    [["windowing.py", "per dataset", 0]], [["extract_time_features", "features", 1]],
    [["Standardizer · Logistic · KNN · Ridge", "models", 1], ["RandomForest · ExtraTrees", "scikit-learn", 0]],
    [["Majority · Mean baseline", "models", 1]], [["save / load + SHA-256", "common.artifacts", 1], ["run_batch → Docker", "common.batch", 1]]];
  // which stages each task takes from the shared package (1), writes itself (0); read off the imports in src/ and hardware/tools/
  const REUSE = [["C gesture", [0, 1, 0, 1, 1, 1, 1]], ["D force", [1, 1, 0, 1, 1, 1, 1]], ["E fatigue", [1, 1, 0, 0, 0, 0, 1]], ["G device", [0, 0, 1, 1, 0, 0, 0]]];
  register({chapter: "METHOD", steps: 3, auto: [7, 13, 12], in: {type: "glide"},
    notes: [
      "Every task runs through one pipeline: seven stages from raw records to a model others can rerun.",
      "We built it once, as a Python package. The green modules are shared: the person split, the features, standardisation, the classifiers and baselines, and model saving with a SHA-256 checksum.",
      "So each task built on the last: gestures came first, force reused six of seven stages, fatigue added frequency features, and the device tools reused the gesture code."],
    html: `<p class="eyebrow">Pipeline · src/emginsight</p><h1 class="title">One pipeline, <em>shared by every task</em></h1>
      <div class="flow tight">${flowNodes.map((n, i) => `${i ? '<div class="arrow">→</div>' : ""}<div class="node" data-n="${i}"${i < 4 ? ` data-morph="c${i}"` : ""}><small>${n[0]}</small><b>${n[1]}</b><span>${n[2]}</span></div>`).join("")}</div>
      <div class="flow mods" data-at="1">${MODS.map((m, i) => `${i ? '<div class="arrow"></div>' : ""}<div class="modcol">${m.map(([a, b, sh], q) => `<code class="${sh ? "sh" : ""}" style="--d:${(i * .12 + q * .08).toFixed(2)}s"><b>${a}</b><small>${b}</small></code>`).join("")}</div>`).join("")}</div>
      <div class="legend" data-at="1" style="margin-top:10px;font-size:18px;--d:.8s"><span><i style="background:#b3f690"></i>Shared module · written once, used by several tasks</span><span><i style="background:#3b4656"></i>Written per dataset, or taken from scikit-learn</span></div>
      <div class="card reuse" data-at="2"><span class="tag">How each task reused the pipeline · ● shared module · ○ own code</span>
        <div class="rrow head"><b></b>${flowNodes.map(n => `<span>${n[0]}</span>`).join("")}<em></em></div>
        ${REUSE.map(([t, r], q) => `<div class="rrow" style="--d:${(q * .2).toFixed(1)}s"><b>${t}</b>${r.map((v, i) => `<span class="${v ? "on" : ""}">${v ? "●" : "○"}</span>`).join("")}<em>${r.filter(Boolean).length} / 7 shared</em></div>`).join("")}</div>`,
    show(el, k) {
      $$(".node", el).forEach((n, i) => n.classList.toggle("lit", k >= 1 || (k >= 0 && i <= 6)));
      $$(".flow:not(.mods) .arrow", el).forEach(a => a.classList.toggle("lit", k >= 1));
      if (k === 0) $$(".node", el).forEach((n, i) => { n.style.transitionDelay = (i * .25) + "s"; });
      if (k !== 0) $$(".node", el).forEach(n => n.style.transitionDelay = "0s");
    }});

  // ============================================================== 5 · Gesture 1 · train: how the model is built (algorithm walk-through)
  const D = window.EMG_DEVELOPMENT || null;
  const zcol = z => z < 0 ? `rgba(143,211,255,${(.1 + Math.min(1, -z / 1.6) * .6).toFixed(2)})` : `rgba(255,143,155,${(.1 + Math.min(1, z / 1.6) * .6).toFixed(2)})`;
  register({chapter: "GESTURE", steps: 3, auto: [16, 11, 14], in: {type: "wipe"},
    notes: [
      "How does the forest recognise a fist? Follow one 200-millisecond window from validation participant 18, eight signals on screen. From every signal we take three numbers: energy, amplitude and waveform length. Eight signals times three gives 24 numbers.",
      "Each number is rescaled with the average and spread of the 22 training people only, so blue means lower than usual and red means higher.",
      "Then a hundred trees each ask a few questions about these numbers. This tree follows the green path. Every tree votes, and 98 percent of the votes say fist, which is correct."],
    html: `<p class="eyebrow">Task C · gestures · 1 train · one validation window · participant ${D ? D.sample.subject : ""}</p><h1 class="title">How the forest <em>recognises a fist</em></h1>
      <div class="grid ipgrid">
        <div class="card fade" data-at="0" data-morph="main"><span class="tag">1 · Raw window · 8 channels × 200 samples</span><div id="ipWave"></div>
          <div class="fx3">${[["RMS", "√(Σx²/N)", "energy"], ["MAV", "Σ|x|/N", "amplitude"], ["WL", "Σ|Δx|", "complexity"]].map(([a, b, c], i) => `<div style="--d:${(1.2 + i * .3).toFixed(1)}s"><b>${a}</b><code>${b}</code><small>${c}</small></div>`).join("")}</div></div>
        <div class="card fade" data-at="0" style="--d:.2s"><span class="tag" id="ipTag">2 · 24 features · microvolts</span><div id="ipGrid"></div>
          <div class="ipnote" data-at="1"><code>z = (x − μ<sub>train</sub>) / σ<sub>train</sub></code><span>μ and σ come from training people only</span></div></div>
        <div class="card fade" data-at="2"><span class="tag">3 · Random forest · trained on 22 people · 1 of 100 trees</span><div id="ipTree"></div>
          <div id="ipVote"></div><p class="ipres">100 trees vote → <b class="mint">${D ? GESTURES[D.forest.prediction - 1] : ""}</b> · true label: <b>${D ? GESTURES[D.sample.label - 1] : ""}</b></p></div>
      </div>`,
    setup(el) {
      if (!D) return;
      // 1 · waveform, one lane per channel, common amplitude scale so loud channels look loud
      const wf = D.sample.waveform, W = 450, H = 400, s = frame($("#ipWave", el), W, H);
      const m = Math.max(...wf.flat().map(Math.abs)), lane = H / 8;
      wf.forEach((ch, c) => {
        const mid = lane * c + lane / 2, x = scale(0, ch.length - 1, 46, W - 4);
        svg("text", {x: 0, y: mid + 5, class: "tick", text: "CH" + (c + 1)}, s);
        drawPath(s, path(ch.map((v, i) => [x(i), mid - v / m * lane * .5])), {stroke: c % 2 ? "#b3f690" : "#8fd3ff", "stroke-width": 1.4}, "1.4s", (c * .1).toFixed(1) + "s");
      });
      // 2 · 8 × 3 feature grid (raw µV at step 0, z-scores from step 1)
      const f = D.sample.features, M = D.matrix, G = frame($("#ipGrid", el), 480, 384), cells = [];
      const onPath = new Set(D.forest.nodes.filter(n => n.path && n.feature).map(n => n.feature));
      ["RMS", "MAV", "WL"].forEach((t, j) => svg("text", {x: 70 + j * 136 + 64, y: 20, "text-anchor": "middle", class: "tick", text: t}, G));
      f.forEach((row, c) => {
        svg("text", {x: 0, y: 34 + c * 43 + 24, class: "tick", text: "CH" + (c + 1)}, G);
        row.forEach((v, j) => {
          const k = c * 3 + j, x0 = 70 + j * 136, y0 = 34 + c * 43;
          const r = svg("rect", {x: x0, y: y0, width: 128, height: 36, rx: 7, class: "zc", style: {"--d": (k * .025).toFixed(3) + "s"}}, G);
          const t = svg("text", {x: x0 + 64, y: y0 + 24, "text-anchor": "middle", "font-size": 17, fill: "#e6ebf2", class: "num"}, G);
          cells.push({r, t, raw: v * 1e6, z: (v - M.mean[k]) / M.scale[k], hot: onPath.has(M.columns[k])});
        });
      });
      el._ip = cells;
      // 3 · the top of one tree; slot numbering is heap order (children of s are 2s+1 "≤" and 2s+2 ">")
      const TW = 600, T3 = frame($("#ipTree", el), TW, 292);
      const pos = slot => { const d = Math.floor(Math.log2(slot + 1)), n = 2 ** d; return [(slot - n + 1 + .5) * TW / n, 8 + d * 92]; };
      const nodes = D.forest.nodes, bw = [230, 200, 140];
      nodes.filter(n => n.slot).sort((a, b) => a.slot - b.slot).forEach(n => {
        const [x, y] = pos(n.slot), [a, b] = pos(Math.floor((n.slot - 1) / 2));
        const d = Math.floor(Math.log2(n.slot + 1));
        drawPath(T3, `M${a},${b + 62}L${x},${y}`, {stroke: n.path ? "#b3f690" : "#3b4656", "stroke-width": n.path ? 3.5 : 1.5}, ".6s", (n.path ? .5 + d * .7 : .2) + "s");
        svg("text", {x: (a + x) / 2 + (n.slot % 2 ? -14 : 14), y: (b + 62 + y) / 2 + 4, "text-anchor": "middle", "font-size": 16, fill: n.path ? "#b3f690" : "#6f7b8d", text: n.slot % 2 ? "≤" : ">"}, T3);
      });
      nodes.forEach(n => {
        const [x, y] = pos(n.slot), d = Math.floor(Math.log2(n.slot + 1)), w = bw[d];
        const g = svg("g", {class: "dot", style: {"--d": (n.path ? .3 + d * .7 : .15 + d * .1).toFixed(2) + "s"}}, T3);
        svg("rect", {x: x - w / 2, y, width: w, height: 62, rx: 10, fill: n.path ? "#24402f" : "#1b2230", stroke: n.path ? "#b3f690" : "#2f3a4a", "stroke-width": n.path ? 2 : 1}, g);
        svg("text", {x, y: y + 24, "text-anchor": "middle", "font-size": d === 2 ? 15 : 17, "font-weight": 700, fill: n.path ? "#b3f690" : "#cfd6e0", text: `${n.feature} ≤ ${n.threshold.toFixed(2)}?`}, g);
        svg("text", {x, y: y + 48, "text-anchor": "middle", "font-size": d === 2 ? 14 : 16, fill: n.path ? "#e6ebf2" : "#6f7b8d", text: n.path ? `z = ${n.value.toFixed(2)} → ${n.value <= n.threshold ? "left" : "right"}` : `z = ${n.value.toFixed(2)}`}, g);
      });
      const [lx, ly] = pos(nodes.filter(n => n.path).sort((a, b) => b.slot - a.slot)[0].slot);
      svg("text", {x: lx - 70, y: ly + 88, "text-anchor": "middle", "font-size": 16, fill: "#b3f690", class: "dot", style: {"--d": "2.4s"}, text: `… ${D.forest.depth - 3} more levels → leaf: ${GESTURES[D.forest.single.indexOf(Math.max(...D.forest.single))]}`}, T3);
      hbars($("#ipVote", el), D.forest.probabilities.map((p, i) => ({label: GESTURES[i], value: p * 100, color: GCOL[i], dim: i !== D.forest.prediction - 1})),
        {w: 600, row: 34, label: 190, max: 100, digits: 0, suffix: "%", delay: 2.6});
    },
    show(el, k) {
      $("#ipTag", el).textContent = k >= 1 ? "2 · 24 features · standardised z" : "2 · 24 features · microvolts";
      for (const c of el._ip || []) {
        c.t.textContent = k >= 1 ? c.z.toFixed(2) : c.raw.toFixed(c.raw >= 1000 ? 0 : 1);
        c.r.style.fill = k >= 1 ? zcol(c.z) : "#1b2230";
        c.r.classList.toggle("hot", k >= 2 && c.hot);
      }
      runTicks($("#ipVote", el), k >= 2);
    }});

  // ============================================================== 6 · Gesture 2 · select: everything chosen on the 7 validation people
  // results/gesture/classification/rejection_validation.csv: threshold, 7-class macro-F1 (unknown counts), coverage, accepted accuracy
  const REJ = [[.3, .3882, .9983, .8214], [.35, .3938, .9920, .8255], [.4, .4041, .9738, .8327], [.45, .4181, .9392, .8459], [.5, .4328, .8902, .8692],
    [.55, .4477, .8437, .8860], [.6, .4572, .7944, .9027], [.65, .4621, .7476, .9139], [.7, .4675, .7126, .9190], [.75, .4703, .6654, .9312],
    [.8, .4625, .6080, .9413], [.85, .4473, .5423, .9491], [.9, .4100, .4451, .9654], [.95, .3484, .3367, .9792]];
  register({chapter: "GESTURE", steps: 3, auto: [19, 11, 12], in: {type: "pan"},
    notes: [
      "Step two: selection, using only the seven validation people. Twelve candidates: logistic regression, k-nearest neighbours and random forests, each with two settings and two feature sets. Every dot is one candidate. All land between 0.78 and 0.83: the forest wins, but the classifier matters little.",
      "The same people set the unknown threshold. A higher threshold makes accepted answers more accurate, but fewer real gestures are answered. 0.75 gives the best macro-F1.",
      "And the electrodes: greedy channel selection keeps four of eight channels with little loss, 0.76 against 0.82, while two channels drop to 0.58. Only now is the model frozen."],
    html: `<p class="eyebrow">Task C · gestures · 2 select · 7 validation people only</p><h1 class="title">Select: <em>model, threshold, channels</em></h1>
      <div class="grid" style="grid-template-columns:1.05fr 1fr;margin-top:22px;align-items:start">
        <div class="card" data-at="0" data-morph="main"><span class="tag">12 candidates = 3 models × 2 settings × 2 feature sets · validation macro-F1</span><div id="cand"></div>
          <div class="legend" style="margin-top:6px"><span><i style="background:#d5c8fc"></i>Logistic regression</span><span><i style="background:#ffcf7a"></i>kNN</span><span><i style="background:#ff8f9b"></i>Random forest</span></div></div>
        <div class="grid" style="gap:20px">
          <div class="card" data-at="1" style="padding:22px 28px"><span class="tag">"Unknown" threshold · validation</span><div id="rej"></div>
            <div class="legend"><span><i style="background:#b3f690"></i>Accuracy of accepted</span><span><i style="background:#ffcf7a"></i>Real gestures answered</span><span><i style="background:#d5c8fc"></i>Macro-F1 incl. unknown</span></div></div>
          <div class="card" data-at="2" style="padding:22px 28px"><span class="tag">Greedy channel selection · validation macro-F1</span><div id="chanv"></div></div>
        </div>
      </div>`,
    setup(el) {
      const g = T.gesture; if (!g) return;
      const W = 860, H = 560, s = frame($("#cand", el), W, H);
      const x = scale(0, g.candidates.length - 1, 70, W - 30), y = scale(.76, .84, H - 50, 20);
      const fam = {"逻辑回归": "#d5c8fc", "kNN": "#ffcf7a", "随机森林": "#ff8f9b"};
      for (const v of [.76, .78, .8, .82, .84]) { svg("line", {x1: 60, x2: W, y1: y(v), y2: y(v), class: "gridline"}, s); svg("text", {x: 0, y: y(v) + 5, class: "tick", text: v.toFixed(2)}, s); }
      let best = -1, pts = [];
      g.candidates.forEach((c, i) => {
        best = Math.max(best, c.score);
        pts.push([x(i), y(best)]); if (i < g.candidates.length - 1) pts.push([x(i + 1), y(best)]);
        svg("circle", {cx: x(i), cy: y(c.score), r: 11, fill: fam[c.family] || "#8fd3ff", class: "dot", style: {"--d": (.2 + i * .22) + "s"}}, s);
      });
      drawPath(s, path(pts), {stroke: "#b3f690", "stroke-width": 3}, "3s", ".3s");
      const bi = g.candidates.findIndex(c => c.score === best);
      svg("circle", {cx: x(bi), cy: y(best), r: 22, fill: "none", stroke: "#b3f690", "stroke-width": 3, class: "dot", style: {"--d": "3.2s"}}, s);
      svg("text", {x: x(bi) - 20, y: y(best) - 34, "text-anchor": "end", "font-size": 20, fill: "#b3f690", class: "dot", style: {"--d": "3.3s"}, text: `selected: random forest · ${best.toFixed(3)}`}, s);
      // threshold sweep
      const RW = 820, RH = 270, r = frame($("#rej", el), RW, RH), rx = scale(.3, .95, 50, RW - 20), ry = scale(.3, 1, RH - 30, 10);
      for (const v of [.4, .6, .8, 1]) { svg("line", {x1: 50, x2: RW - 20, y1: ry(v), y2: ry(v), class: "gridline"}, r); svg("text", {x: 0, y: ry(v) + 5, class: "tick", text: v.toFixed(1)}, r); }
      for (const v of [.3, .5, .75, .95]) svg("text", {x: rx(v), y: RH - 6, "text-anchor": "middle", class: "tick", text: v}, r);
      [[3, "#b3f690"], [2, "#ffcf7a"], [1, "#d5c8fc"]].forEach(([c, col], q) => drawPath(r, path(REJ.map(p => [rx(p[0]), ry(p[c])])), {stroke: col, "stroke-width": 3}, "1.6s", (.2 + q * .2) + "s"));
      svg("line", {x1: rx(.75), x2: rx(.75), y1: 10, y2: RH - 30, stroke: "#e6ebf2", "stroke-width": 2, "stroke-dasharray": "6 6"}, r);
      svg("text", {x: rx(.75) - 10, y: ry(.56), "text-anchor": "end", "font-size": 18, fill: "#e6ebf2", class: "dot", style: {"--d": "1.4s"}, text: "0.75 = best macro-F1 →"}, r);
      hbars($("#chanv", el), [["1 channel", .4361], ["2 channels", .5778], ["4 channels", .7581], ["8 channels", .8221]].map(([l, v], i) => ({label: l, value: v, color: i === 1 ? "#ffcf7a" : "#b3f690"})), {w: 820, label: 170, max: 1, row: 52});
    },
    show(el, k) { runTicks($("#chanv", el), k >= 2); }});

  // ============================================================== 7 · Gesture 3 · output: frozen model on a held-out person
  register({chapter: "GESTURE", steps: 1, auto: [22], in: {type: "pan"},
    notes: [
      "Step three: output. The frozen model meets participant 09, someone it has never seen. It reads one 200-sample window at a time through the same chain: features, standardisation, forest, six probabilities, in under a millisecond. The two hands show the true gesture and the prediction, exactly as in our interactive web lab."],
    html: `<p class="eyebrow">Task C · gestures · 3 output · frozen model · held-out participant 09</p><h1 class="title">Frozen model, <em>one window at a time</em></h1>
      <div class="replay">
        <div class="card" data-morph="main" style="padding:22px"><span class="tag">8-channel forearm EMG · live replay</span><canvas id="gWave" width="1060" height="640"></canvas></div>
        <div class="card"><span class="tag">Random forest · 6 class probabilities</span>
          <div class="probs">${GESTURES.map((g, i) => `<div class="prob" data-i="${i}"><span>${g}</span><i style="--c:${GCOL[i]}"></i><output>0%</output></div>`).join("")}</div>
          <div class="verdict hands"><div><canvas class="hand" id="hTrue"></canvas><span><small>TRUE · label</small><b id="gTrue">—</b></span></div><div><canvas class="hand" id="hPred"></canvas><span><small>PREDICTED · model</small><b id="gPred" class="mint">—</b></span></div></div>
          <div class="mini-flow" data-at="0" style="--d:.8s">${["200-sample window", "24 features", "standardise", "random forest", "6 probabilities"].map((t, i) => `<span style="--d:${i * .25}s">${t}</span>`).join("")}</div>
        </div>
      </div>`,
    enter(el) {
      if (!S) return;
      const clip = S.clips[2], cv = $("#gWave", el), ctx = cv.getContext("2d"), W = 1060, H = 640;
      const t0 = clip.t[0], t1 = clip.t.at(-1), N = clip.t.length;
      const probs = $$(".prob", el), start = performance.now();
      const hTrue = handAnim($("#hTrue", el), 162), hPred = handAnim($("#hPred", el), 253);
      return loop(now => {
        const cyc = (Math.max(0, now - start) / 1000) % 12;
        const k = h.STILL ? .74 : cyc / 10, tt = t0 + Math.min(1, k) * (t1 - t0);
        cv.style.opacity = h.STILL || cyc < 11.3 ? 1 : Math.max(0, 1 - (cyc - 11.3) / .6);
        const idx = Math.min(N - 1, Math.floor(Math.min(1, k) * N));
        drawEMG(ctx, clip, 0, N, {w: W, h: H - 40, upto: Math.min(1, k), colors: ["#8fd3ff", "#b3f690"]});
        // truth band
        for (let i = 0; i < idx; i += 6) {
          const lab = clip.truth[i]; if (!lab) continue;
          ctx.fillStyle = GCOL[lab - 1]; ctx.fillRect(i / N * W, H - 26, Math.ceil(6 / N * W) + 1, 10);
        }
        ctx.fillStyle = "#8792a3"; ctx.font = "15px Consolas"; ctx.fillText("label", 0, H - 4);
        const fr = [...clip.frames].reverse().find(f => f.a <= tt && f.b >= tt - 120);
        if (fr) {
          const xa = (fr.a - t0) / (t1 - t0) * W, xb = (fr.b - t0) / (t1 - t0) * W;
          ctx.strokeStyle = "#b3f690"; ctx.lineWidth = 2; ctx.fillStyle = "#b3f69018";
          ctx.fillRect(xa, 0, xb - xa, H - 40); ctx.strokeRect(xa, 0, xb - xa, H - 40);
        }
        probs.forEach((p, i) => {
          const v = fr ? fr.p[i] : 0;
          p.querySelector("i").style.setProperty("--p", (v * 100).toFixed(0) + "%");
          p.querySelector("output").textContent = (v * 100).toFixed(0) + "%";
          p.classList.toggle("top", fr && fr.pred === i + 1);
        });
        hTrue(fr ? fr.label : 1, now); hPred(fr ? fr.pred : 1, now);
        $("#gTrue", el).textContent = fr ? GESTURES[fr.label - 1] : "unlabelled";
        $("#gPred", el).textContent = fr ? GESTURES[fr.pred - 1] : "—";
        ctx.fillStyle = "#ffffff55"; ctx.fillRect(Math.min(1, k) * W, 0, 2, H - 40);
      });
    }});

  // ============================================================== 8 · Gesture 3 · output: seven held-out participants
  register({chapter: "GESTURE", steps: 3, auto: [18, 10, 17], in: {type: "pan"},
    notes: [
      "This is the result on seven people the model never saw: macro-F1 0.773, against 0.049 for always guessing the majority class. Look at this highlighted cell: radial deviation was read as wrist extension 89 times. Both movements use the same forearm muscles.",
      "Person by person, the forest always beats the baseline, but the scores spread widely. The hard part is the person, not the model.",
      "Finally, the model may also say unknown when it is unsure. Out of every 100 known-gesture windows, it accepts about 59, and 93.6 percent of the accepted answers are correct. The rest are left for the user to repeat."],
    html: `<p class="eyebrow">Task C · gestures · 3 output · held-out participants</p><h1 class="title" style="font-size:64px">Gesture recognition reached <em>0.773 macro-F1</em><br>on seven held-out users</h1>
      <div class="grid" style="grid-template-columns:590px 1fr 1fr;margin-top:22px;align-items:start;gap:22px">
        <div class="card" data-at="0" style="padding:22px 24px"><span class="tag">Held-out confusion · rows = truth</span><div id="gconf"></div>
          <p style="font-size:19px;margin-top:6px"><b class="rose">89</b> radial deviation windows read as wrist extension</p></div>
        <div class="grid" style="gap:20px">
          <div class="card" data-at="0" style="--d:.3s;padding:22px 26px"><span class="tag">Test macro-F1 · 7 unseen people</span><div id="held"></div></div>
          <div class="card" data-at="1" style="padding:22px 26px"><span class="tag">Per person · model vs majority baseline</span><div id="peruser"></div></div>
        </div>
        <div class="card" data-at="2" style="padding:22px 26px"><span class="tag">With the 0.75 "unknown" threshold</span>
          <p style="font-size:22px;margin:4px 0 12px">Every 100 known-gesture windows</p><div id="waffle" style="display:flex;justify-content:center"></div>
          <div class="legend" style="margin-top:12px;font-size:18px;flex-direction:column;align-items:flex-start;gap:4px">
            <span><i style="background:#b3f690"></i>55 accepted and correct</span><span><i style="background:#ff8f9b"></i>4 accepted but wrong</span><span><i style="background:#3b4656"></i>41 answered “unknown”</span></div>
          <p style="font-size:20px;margin-top:10px">Accepted ≈ <b class="amber num">59</b> · of these, <b class="mint num">93.6%</b> correct</p></div>
      </div>`,
    setup(el) {
      const g = T.gesture;
      if (S) confusion($("#gconf", el), S.matrix, GESTURES, {cell: 56, highlight: [4, 3]});
      if (g) {
        hbars($("#held", el), [{label: "Random forest", value: g.heldout[0].value, color: "#b3f690"}, {label: "Majority class", value: g.heldout[1].value, color: "#6f7b8d", dim: true}], {w: 560, label: 190, max: 1, row: 56});
        dumbbell($("#peruser", el), g.per_user.rows, {w: 560, row: 40, lo: 0, hi: 1, fmt: v => v.toFixed(2)});
      }
      // 100 known-gesture windows: test coverage 59.0 %, accepted accuracy 93.6 % (2457 windows, metrics.json)
      const W = svg("svg", {viewBox: "0 0 500 500", width: 330, height: 330, style: {width: "330px", height: "330px"}}, $("#waffle", el));
      for (let i = 0; i < 100; i++) {
        const c = i < 55 ? "#b3f690" : i < 59 ? "#ff8f9b" : "#3b4656";
        svg("rect", {x: (i % 10) * 50 + 3, y: Math.floor(i / 10) * 50 + 3, width: 44, height: 44, rx: 8, fill: c}, W);
      }
    },
    show(el, k) {
      runTicks($("#held", el), k >= 0);
    }});

  // ============================================================== 8a · Inside one force estimate
  const FI = F ? F.truth.reduce((b, r, i, a) => r[6] > a[b][6] ? i : b, 0) : 0;   // strongest FORCE_7 press
  register({chapter: "FORCE", steps: 2, auto: [21, 9], in: {type: "wipe"},
    notes: [
      "Task D, finger force: a regression with ten outputs, trained on 26 people. Follow one strong press of participant 46. Each feature is divided by the same feature from this person's first four seconds of rest, logged and standardised: 72 inputs, and one random forest predicts all ten finger sensors.",
      "Single windows are noisy, so the estimate is the mean of the last five outputs: green, against grey, the measured force."],
    html: `<p class="eyebrow">Task D · force · 1 train · how one 200 ms window becomes ten forces · participant 46</p><h1 class="title">One window in, <em>ten forces out</em></h1>
      <div class="fpipe" data-at="0" id="fpipe"></div>
      <div class="grid" style="grid-template-columns:1fr 640px;margin-top:22px;gap:24px;align-items:start">
        <div class="card fade" data-at="1" data-morph="main" style="padding:20px 26px"><span class="tag">5 · FORCE_7 · raw forest output vs mean of last 5 windows</span><div id="fsmooth"></div>
          <div class="legend"><span><i style="background:#cfd6e0"></i>Measured</span><span><i style="background:#d5c8fc"></i>Raw forest output</span><span><i style="background:#b3f690"></i>5-window mean</span></div></div>
        <div class="card fade" data-at="0" style="--d:1.6s;padding:20px 26px"><span class="tag">4 · Forest output for this window · 10 sensors</span><div id="f10"></div></div>
      </div>`,
    setup(el) {
      if (!F) return;
      const i = FI, j = 6, f = F.features[i], z = F.z[i], n1 = v => v.toFixed(1), n2 = v => v.toFixed(2);
      const steps = [
        ["1 · EMG_1 window", "1024 samples · 200 ms", `RMS ${n1(f[0])} · MAV ${n1(f[1])} · WL ${f[2].toFixed(0)}`],
        ["2 · ÷ own rest, log", `rest ${n1(F.rest[0])} · ${n1(F.rest[1])} · ${F.rest[2].toFixed(0)}`, f.map((v, k) => n2(Math.log(v / F.rest[k]))).join(" · ")],
        ["3 · Standardise", "μ, σ from training people", "z " + z.map(n2).join(" · ")],
        ["4 · Random forest", "24 ch × 3 = 72 inputs · 100 trees", `FORCE_7 = ${F.raw[i][j].toFixed(0)}`],
        ["5 · Smooth", "mean of last 5 windows", `FORCE_7 = ${F.prediction[i][j].toFixed(0)} · measured ${F.truth[i][j].toFixed(0)}`]];
      $("#fpipe", el).innerHTML = steps.map(([a, b, c], k) => `<div style="--d:${(k * .3).toFixed(1)}s"${k === 4 ? ' data-at="1" class="fade"' : ""}><small>${a}</small><b>${c}</b><span>${b}</span></div>`).join("");
      // 4 · ten outputs at once, measured force as a tick
      const W = 580, H = 300, s = frame($("#f10", el), W, H), mx = Math.max(...F.truth[i], ...F.raw[i]) * 1.08;
      const y = scale(0, mx, H - 34, 8), bw = (W - 40) / 10;
      F.raw[i].forEach((v, k) => {
        const x0 = 30 + k * bw;
        svg("rect", {x: x0 + 8, y: y(v), width: bw - 16, height: y(0) - y(v), rx: 6, fill: k === j ? "#b3f690" : "#d5c8fc", "fill-opacity": k === j ? 1 : .6, class: "bar v", style: {"--d": (1.8 + k * .08).toFixed(2) + "s"}}, s);
        svg("path", {d: `M${x0 + 2},${y(F.truth[i][k])}H${x0 + bw - 2}`, stroke: "#cfd6e0", "stroke-width": 3, class: "dot", style: {"--d": (2.4 + k * .05).toFixed(2) + "s"}}, s);
        svg("text", {x: x0 + bw / 2, y: H - 10, "text-anchor": "middle", class: "tick", text: "F" + (k + 1)}, s);
      });
      svg("text", {x: W - 4, y: 22, "text-anchor": "end", "font-size": 15, fill: "#8792a3", text: "bar = forest · line = measured"}, s);
      // 5 · smoothing around the press
      const a = Math.max(0, i - 70), b = Math.min(F.time.length - 1, i + 30), SW = 1000, SH = 300;
      const S2 = frame($("#fsmooth", el), SW, SH), tt = F.time.slice(a, b + 1);
      const seg = arr => arr.slice(a, b + 1).map(r => r[j]), vals = seg(F.truth).concat(seg(F.raw));
      const x = scale(tt[0], tt.at(-1), 10, SW - 10), yy = scale(Math.min(0, ...vals), Math.max(...vals) * 1.05, SH - 10, 10);
      svg("rect", {x: x(F.time[i - 4]) - 4, y: 6, width: x(F.time[i]) - x(F.time[i - 4]) + 8, height: SH - 12, rx: 8, fill: "#b3f69014", stroke: "#b3f69066"}, S2);
      drawPath(S2, path(seg(F.truth).map((v, k) => [x(tt[k]), yy(v)])), {stroke: "#cfd6e0", "stroke-width": 1.6, opacity: .7}, "2s");
      seg(F.raw).forEach((v, k) => svg("circle", {cx: x(tt[k]), cy: yy(v), r: 4, fill: "#d5c8fc", class: "dot", style: {"--d": (.3 + k * .012).toFixed(3) + "s"}}, S2));
      drawPath(S2, path(seg(F.prediction).map((v, k) => [x(tt[k]), yy(v)])), {stroke: "#b3f690", "stroke-width": 3}, "2s", "1.2s");
      svg("text", {x: x(F.time[i]) + 10, y: 26, "font-size": 15, fill: "#b3f690", text: "← these 5 windows are averaged"}, S2);
    }});

  // ============================================================== 9 · Force 2 · select: 72 candidates on the 9 validation people
  register({chapter: "FORCE", steps: 2, auto: [14, 7], in: {type: "pan"},
    notes: [
      "Step two, selection. The biggest gain: each person first rests for four seconds, and the model reads their signals relative to that rest. On nine validation people, error drops from 79.4 to 73.9.",
      "Averaging the last five windows brings it to 71.7. That configuration is frozen."],
    html: `<p class="eyebrow">Task D · force · 2 select · 72 candidates compared on 9 validation people</p><h1 class="title" style="font-size:74px;max-width:none">Four seconds of rest <em>improved force estimates</em></h1>
      <div class="grid" style="grid-template-columns:1.25fr 1fr;margin-top:22px;gap:24px;align-items:start">
        <div class="card" data-at="0" data-morph="main" style="padding:22px 26px"><span class="tag">72 = 3 scales × 2 feature sets × 4 models × 3 smoothing · validation RMSE (lower is better)</span><div id="fcand"></div>
          <div class="legend"><span><i style="background:#6f7b8d"></i>Raw</span><span><i style="background:#8fd3ff"></i>Log</span><span><i style="background:#b3f690"></i>Log ÷ own rest</span><span>solid = random forest · dashed = best ridge</span></div></div>
        <div class="grid" style="gap:20px">
          <div class="card" data-at="1"><span class="tag">Validation RMSE · step by step</span><div id="fcal"></div></div>
          <div class="card compact glow" data-at="1" style="--d:.5s"><span class="tag mint">Frozen configuration</span><p>Features ÷ the first 4 s of rest, log · RMS + MAV + WL · random forest, 100 trees · mean of the last 5 windows</p></div>
        </div>
      </div>`,
    setup(el) {
      const C = T.continuous?.candidates; if (!C) return;
      const W = 1040, H = 560, s = frame($("#fcand", el), W, H), L = 70;
      const sm = c => Number((c.label.match(/(\d+)\s*窗/) || [0, 1])[1]), forest = c => c.family === "随机森林";
      const x = scale(1, 5, L + 60, W - 200), y = scale(70, 86, H - 40, 14);
      for (const v of [70, 74, 78, 82, 86]) { svg("line", {x1: L, x2: W - 20, y1: y(v), y2: y(v), class: "gridline"}, s); svg("text", {x: 0, y: y(v) + 5, class: "tick", text: v}, s); }
      [1, 3, 5].forEach(v => svg("text", {x: x(v), y: H - 8, "text-anchor": "middle", class: "tick", text: v === 1 ? "no smoothing" : `mean of ${v} windows`}, s));
      const SC = {raw: "#6f7b8d", log: "#8fd3ff", log_rest: "#b3f690"};
      C.forEach((c, q) => svg("circle", {cx: x(sm(c)) + (q % 12 - 5.5) * 5, cy: y(c.score), r: 4.5, fill: SC[c.group], "fill-opacity": .45, class: "dot", style: {"--d": (.1 + q * .02).toFixed(2) + "s"}}, s));
      let k = 0;
      for (const g of ["raw", "log", "log_rest"]) for (const f of [true, false]) {
        const pts = [1, 3, 5].map(v => [x(v), y(Math.min(...C.filter(c => c.group === g && forest(c) === f && sm(c) === v).map(c => c.score)))]);
        drawPath(s, path(pts), {stroke: SC[g], "stroke-width": f ? 3.5 : 2.5, "stroke-dasharray": f ? "" : "8 7"}, "1.4s", (1.4 + k++ * .2).toFixed(1) + "s");
        svg("text", {x: pts[2][0] + 16, y: pts[2][1] + 6, "font-size": 15, fill: SC[g], class: "dot", style: {"--d": "2.8s"}, text: `${{raw: "raw", log: "log", log_rest: "log ÷ rest"}[g]} · ${f ? "forest" : "ridge"}`}, s);
      }
      const best = C.reduce((a, b) => b.score < a.score ? b : a);
      svg("circle", {cx: x(5), cy: y(best.score), r: 16, fill: "none", stroke: "#b3f690", "stroke-width": 3, class: "dot", style: {"--d": "3s"}}, s);
      svg("text", {x: x(5) - 24, y: y(best.score) + 34, "text-anchor": "end", "font-size": 19, fill: "#b3f690", class: "dot", style: {"--d": "3.1s"}, text: `selected · ${best.score.toFixed(2)}`}, s);
      hbars($("#fcal", el), [
        {label: "Raw features", value: 79.37, color: "#6f7b8d", digits: 1},
        {label: "+ ÷ own rest", value: 73.86, color: "#8fd3ff", digits: 1},
        {label: "+ 5-window mean", value: 71.73, color: "#b3f690", digits: 1}], {w: 760, row: 62, label: 230, max: 90});
    },
    show(el, k) { runTicks($("#fcal", el), k >= 1); }});

  // ============================================================== 8 · Force 3 · output: one representative press, then the test score
  register({chapter: "FORCE", steps: 3, auto: [18, 7, 7], in: {type: "morph"},
    notes: [
      "Step three, output. One press by a test person the model never saw: grey is measured, green predicted. Rise and release happen together, so the timing is right. But at the top, circled, the prediction is about a quarter too low.",
      "Across all nine test people, the error is 73.2, against 83.5 for always predicting the training average.",
      "And every one of the nine people improves over that baseline."],
    html: `<p class="eyebrow">Task D · force · 3 output · 9 held-out participants</p><h1 class="title">Force: <em>right timing</em>, peaks too low</h1>
      <div class="grid" style="grid-template-columns:1180px 1fr;margin-top:20px;gap:24px;align-items:start">
        <div class="card" data-at="0" data-morph="main" style="padding:20px 26px"><span class="tag">One press · test participant ${F ? F.metrics.curve_example.subject : ""} (median of the 9) · sensor FORCE_7 · putEMG units</span>
          <div id="fover" style="margin-top:8px"></div><div id="fcurve"></div></div>
        <div class="grid" style="gap:22px">
          <div class="card" data-at="1"><span class="tag">Test RMSE · 9 held-out people · lower is better</span>
            <div class="big mint" style="font-size:96px;margin-top:6px"><span class="num" id="frmse"></span></div>
            <p style="font-size:24px">vs <b class="lav">83.5</b> for always predicting the training mean</p></div>
          <div class="card" data-at="2"><span class="tag">Per person</span>
            <div class="big" style="font-size:96px;margin-top:6px"><span class="mint">9</span><span class="muted" style="font-size:56px"> / 9</span></div>
            <p style="font-size:24px">people improved over the baseline</p></div>
        </div>
      </div>`,
    setup(el) {
      if (!F) return;
      const j = 6, tt = F.time, t0 = 238.2, t1 = 245.4;
      // overview strip: the whole test recording, the zoomed press boxed
      const OW = 1128, OH = 70, o = frame($("#fover", el), OW, OH);
      const ox = scale(tt[0], tt.at(-1), 4, OW - 4), all = F.truth.map(r => r[j]).concat(F.prediction.map(r => r[j]));
      const oy = scale(Math.min(...all), Math.max(...all), OH - 4, 4), thin = arr => arr.filter((_, i) => i % 3 === 0).map((r, i) => [ox(tt[i * 3]), oy(r[j])]);
      drawPath(o, path(thin(F.truth)), {stroke: "#cfd6e0", "stroke-width": 1, opacity: .5}, "1.5s");
      drawPath(o, path(thin(F.prediction)), {stroke: "#b3f690", "stroke-width": 1.2, opacity: .7}, "1.5s", ".2s");
      svg("rect", {x: ox(t0), y: 1, width: ox(t1) - ox(t0), height: OH - 2, rx: 4, fill: "#ffcf7a22", stroke: "#ffcf7a", "stroke-width": 2}, o);
      svg("text", {x: ox(t0) - 8, y: 18, "text-anchor": "end", "font-size": 15, fill: "#ffcf7a", text: "whole test recording · zoomed press →"}, o);
      // the zoomed press
      const idx = tt.map((t, i) => i).filter(i => tt[i] >= t0 && tt[i] <= t1);
      const W = 1128, H = 500, L = 64, s = frame($("#fcurve", el), W, H);
      const x = scale(t0, t1, L, W - 150), y = scale(-80, 340, H - 40, 12);
      for (const v of [0, 100, 200, 300]) { svg("line", {x1: L, x2: W - 150, y1: y(v), y2: y(v), class: "gridline"}, s); svg("text", {x: 0, y: y(v) + 5, class: "tick", text: v}, s); }
      for (let t = 239; t <= 245; t += 2) svg("text", {x: x(t), y: H - 10, "text-anchor": "middle", class: "tick", text: (t - t0).toFixed(0) + " s"}, s);
      const pts = arr => idx.map(i => [x(tt[i]), y(arr[i][j])]);
      svg("path", {d: `M${L},${y(F.base[j])}H${W - 150}`, stroke: "#d5c8fc", "stroke-width": 2, "stroke-dasharray": "8 8", fill: "none"}, s);
      svg("text", {x: W - 140, y: y(F.base[j]) + 6, "font-size": 18, fill: "#d5c8fc", text: "Training mean"}, s);
      drawPath(s, path(pts(F.truth)), {stroke: "#cfd6e0", "stroke-width": 3.5}, "2s", ".3s");
      drawPath(s, path(pts(F.prediction)), {stroke: "#b3f690", "stroke-width": 4}, "2s", ".6s");
      const last = idx.at(-1);
      svg("text", {x: W - 140, y: y(F.truth[last][j]) + 6, "font-size": 22, "font-weight": 700, fill: "#cfd6e0", class: "dot", style: {"--d": "2.2s"}, text: "Measured"}, s);
      svg("text", {x: W - 140, y: y(F.prediction[last][j]) + 30, "font-size": 22, "font-weight": 700, fill: "#b3f690", class: "dot", style: {"--d": "2.4s"}, text: "Predicted"}, s);
      // circle the underestimated peak: largest prediction inside the press vs the measured plateau
      const press = idx.filter(i => F.truth[i][j] > 150), pk = press.reduce((b, i) => F.prediction[i][j] > F.prediction[b][j] ? i : b, press[0]);
      const top = Math.max(...press.map(i => F.truth[i][j])), low = F.prediction[pk][j], cx = x(tt[pk]);
      svg("ellipse", {cx, cy: (y(top) + y(low)) / 2, rx: 70, ry: (y(low) - y(top)) / 2 + 34, fill: "none", stroke: "#ffcf7a", "stroke-width": 3, class: "dot", style: {"--d": "2.8s"}}, s);
      svg("text", {x: cx + 84, y: (y(top) + y(low)) / 2 + 8, "font-size": 22, fill: "#ffcf7a", class: "dot", style: {"--d": "3s"}, text: `peak ${Math.round((1 - low / top) * 100)}% too low`}, s);
    },
    show(el, k) { if (k >= 1) tick($("#frmse", el), T.continuous?.heldout?.[0]?.value ?? 73.21, {digits: 1}); else untick($("#frmse", el)); }});

  // ============================================================== 8b · Force · error analysis: per sensor, and a different framing of the same task
  register({chapter: "FORCE", steps: 2, auto: [19, 18], in: {type: "pan"},
    notes: [
      "One average hides a lot, so we broke the error down by sensor. R squared is 0.36 to 0.47 for sensors 7 to 10, but below 0.18 for sensors 1 to 6: the average mixes sensors we can track with sensors we barely can.",
      "We also asked the question differently: rest, light or heavy. Regressing and then cutting into levels scores 0.376 macro-F1, because regression shrinks towards the mean. A class-balanced forest trained on the levels directly reaches 0.511. How we frame the task changes the result."],
    html: `<p class="eyebrow">Task D · force · error analysis · 9 held-out people</p><h1 class="title">Where the error is, <em>and a better question</em></h1>
      <div class="grid" style="grid-template-columns:1.12fr 1fr;margin-top:26px;gap:26px;align-items:start">
        <div class="card" data-at="0" style="padding:22px 26px"><span class="tag">Test R² per force sensor · training-mean baseline ≈ 0</span><div id="fr2"></div>
          <div class="legend"><span><i style="background:#b3f690"></i>FORCE_7–10 · tracked</span><span><i style="background:#d5c8fc"></i>FORCE_1–6 · barely tracked</span></div></div>
        <div class="grid" style="gap:20px">
          <div class="card" data-at="1" style="padding:22px 26px"><span class="tag">Same features, 3 levels · rest · light · heavy · test macro-F1</span><div id="flev"></div></div>
          <div class="card compact glow" data-at="1" style="--d:.6s"><span class="tag mint">Reframing the task</span><p>Regression shrinks towards the mean and misses “heavy”. A class-balanced forest trained on the levels directly: <b class="mint">0.376 → 0.511</b>.</p></div>
        </div>
      </div>`,
    setup(el) {
      if (F) {
        const P = F.per_target, W = 1000, H = 540, L = 64, s = frame($("#fr2", el), W, H), bw = (W - L) / P.length, y = scale(0, .5, H - 44, 24);
        for (const v of [0, .1, .2, .3, .4, .5]) { svg("line", {x1: L, x2: W, y1: y(v), y2: y(v), class: "gridline"}, s); svg("text", {x: 0, y: y(v) + 5, class: "tick", text: v.toFixed(1)}, s); }
        P.forEach((r, k) => {
          const x0 = L + k * bw, good = k >= 6, c = good ? "#b3f690" : "#d5c8fc";
          svg("rect", {x: x0 + 10, y: y(r.r2_model), width: bw - 20, height: y(0) - y(r.r2_model), rx: 6, fill: c, "fill-opacity": good ? 1 : .6, class: "bar v", style: {"--d": (.2 + k * .1).toFixed(2) + "s"}}, s);
          svg("text", {x: x0 + bw / 2, y: y(r.r2_model) - 10, "text-anchor": "middle", "font-size": 17, "font-weight": good ? 700 : 400, fill: good ? "#e6ebf2" : "#a4b0c1", class: "dot", style: {"--d": (.8 + k * .1).toFixed(2) + "s"}, text: r.r2_model.toFixed(2)}, s);
          svg("text", {x: x0 + bw / 2, y: H - 12, "text-anchor": "middle", class: "tick", text: "F" + (k + 1)}, s);
        });
      }
      const lev = T.levels?.heldout || [];
      hbars($("#flev", el), [
        {label: "Classifier on levels", value: lev[0]?.value ?? .511, color: "#b3f690"},
        {label: "Regression → levels", value: lev[1]?.value ?? .376, color: "#8fd3ff"},
        {label: "Majority class", value: lev[2]?.value ?? .230, color: "#6f7b8d", dim: true}], {w: 800, row: 66, label: 270, max: .6});
    },
    show(el, k) { runTicks($("#flev", el), k >= 1); }});

  // ============================================================== 9a · How the fatigue model decides (algorithm walk-through)
  register({chapter: "FATIGUE", steps: 3, auto: [16, 14, 11], in: {type: "wipe"},
    notes: [
      "Task E: predict self-rated fatigue, not tired, transition or tired, from four shoulder and arm muscles. Each four-second window gives five features per muscle. The clearest sign is the median frequency: tired fibres shift power to lower frequencies.",
      "People differ, so each feature is also measured as the change from the first ten seconds of the trial, plus a 30-second trend: 60 inputs. Here the frequency falls by 18 hertz.",
      "A class-balanced logistic regression gives three probabilities. In these exercise trials, the recorded ratings never went down, so we keep the running maximum over time."],
    html: `<p class="eyebrow">Task E · fatigue · 1 train · features and model · participant 10 · trial 11 · ${FW ? FW.muscle.toLowerCase() : ""}</p><h1 class="title">From frequency drift <em>to a fatigue level</em></h1>
      <div class="grid" style="grid-template-columns:1100px 1fr;margin-top:18px;gap:26px;align-items:start">
        <div class="card fade" data-at="0" data-morph="main" style="padding:18px 24px"><div id="fwalk"></div><div class="legend">${FAT.map((f, i) => `<span><i style="background:${FATCOL[i]}"></i>${f}</span>`).join("")}<span><i style="background:#d5c8fc"></i>Single window</span><span><i style="background:#b3f690"></i>30 s causal average</span></div></div>
        <div class="grid" style="gap:16px">
          <div class="card compact" data-at="0"><span class="tag">1 · Features · 4 s windows, 2 s step</span><p>Per muscle: log RMS · log MAV · log WL · <b class="mint">mean & median frequency</b>. Tired fibres shift power to lower frequencies.</p></div>
          <div class="card compact" data-at="1"><span class="tag">2 · Per-person baseline · past only</span><p>30 s causal average, <b class="mint">minus the trial's first 10 s</b>, plus a 30 s trend.</p><code class="eq">5 features × 3 versions × 4 muscles = ${FW ? FW.n_features : 60}</code></div>
          <div class="card compact glow" data-at="2"><span class="tag mint">3 · Classifier + time constraint</span><p>Standardise → class-balanced logistic regression → 3 probabilities → <b class="mint">cumulative max</b>: in these trials, recorded ratings never went down.</p></div>
        </div>
      </div>`,
    setup(el) {
      if (!FW) return;
      const W = 1050, H = 630, L = 196, R = W - 100, t = FW.seconds, n = t.length, s = frame($("#fwalk", el), W, H);
      const x = scale(0, t.at(-1) + 2, L, R);
      const lab = (y, a, b) => { svg("text", {x: 0, y, "font-size": 17, fill: "#e6ebf2", text: a}, s); if (b) svg("text", {x: 0, y: y + 22, class: "tick", text: b}, s); };
      // panel 1: median frequency, raw and causal smoothing; step 1 adds the first-10-s baseline and the drop
      const m = FW.mdf, lo = Math.min(...m.raw) - 2, hi = Math.max(...m.raw) + 2, y1 = scale(lo, hi, 210, 24);
      lab(40, "Median freq.", "Hz · one dot = 4 s");
      for (const v of [50, 60, 70]) if (v > lo && v < hi) { svg("line", {x1: L, x2: R, y1: y1(v), y2: y1(v), class: "gridline"}, s); svg("text", {x: L - 10, y: y1(v) + 5, "text-anchor": "end", class: "tick", text: v}, s); }
      const base = m.smooth[4];
      const g1 = svg("g", {"data-at": 1, class: "fade"}, s);
      svg("rect", {x: L, y: 18, width: x(t[4] + 2) - L, height: 198, rx: 6, fill: "#ffcf7a1c", stroke: "#ffcf7a66"}, g1);
      svg("text", {x: L, y: 12, "font-size": 15, fill: "#ffcf7a", text: "first 10 s = own baseline"}, g1);
      svg("path", {d: `M${L},${y1(base)}H${R}`, stroke: "#ffcf7a", "stroke-width": 1.5, "stroke-dasharray": "6 6", fill: "none"}, g1);
      m.raw.forEach((v, i) => svg("circle", {cx: x(t[i]), cy: y1(v), r: 4, fill: "#d5c8fc", "fill-opacity": .8, class: "dot", style: {"--d": (.2 + i * .012).toFixed(3) + "s"}}, s));
      drawPath(s, path(m.smooth.map((v, i) => [x(t[i]), y1(v)])), {stroke: "#b3f690", "stroke-width": 3}, "2.2s", ".6s");
      const last = m.smooth.at(-1);
      const g1b = svg("g", {"data-at": 1, class: "fade", style: {"--d": ".5s"}}, s);
      svg("path", {d: `M${R + 14},${y1(base)}V${y1(last)}`, stroke: "#ffcf7a", "stroke-width": 3, fill: "none", "marker-end": ""}, g1b);
      svg("text", {x: R + 20, y: (y1(base) + y1(last)) / 2 + 6, "font-size": 18, "font-weight": 700, fill: "#ffcf7a", text: `${m.delta.at(-1).toFixed(0)} Hz`}, g1b);
      // panel 2: class probabilities, stacked (step 2)
      const g2 = svg("g", {"data-at": 2, class: "fade"}, s), y2 = scale(0, 1, 396, 246);
      lab(292, "Probability", "logistic regression");
      let acc = t.map(() => 0);
      [2, 1, 0].forEach(c => {
        const top = acc.map((a, i) => a + FW.proba[i][c]);
        const pts = t.map((v, i) => [x(v), y2(top[i])]).concat(t.map((v, i) => [x(v), y2(acc[i])]).reverse());
        svg("path", {d: path(pts) + "Z", fill: FATCOL[c], "fill-opacity": c ? .85 : .9}, g2);
        acc = top;
      });
      // panel 3: rating vs per-window class vs cumulative max (step 2)
      const g3 = svg("g", {"data-at": 2, class: "fade", style: {"--d": ".5s"}}, s), bw = x(2) - x(0);
      [["Self-rating", FW.label], ["Per window", FW.raw_pred], ["Cumulative max", FW.pred]].forEach(([name, arr], r) => {
        const y = 416 + r * 52;
        svg("text", {x: 0, y: y + 23, "font-size": 17, fill: r === 2 ? "#b3f690" : "#e6ebf2", text: name}, g3);
        arr.forEach((v, i) => svg("rect", {x: x(t[i]) + .5, y, width: Math.max(1, bw - 1), height: 34, rx: 2, fill: FATCOL[v]}, g3));
      });
      const flip = FW.raw_pred.findIndex((v, i) => i && v < FW.raw_pred[i - 1]);
      if (flip > 0) {
        svg("rect", {x: x(t[flip]) - 3, y: 464, width: bw + 6, height: 42, rx: 6, fill: "none", stroke: "#ff5d6c", "stroke-width": 3}, g3);
        svg("text", {x: x(t[flip]) + bw / 2, y: 590, "text-anchor": "middle", "font-size": 15, fill: "#ff5d6c", text: "↑ one window flips back to “not tired”; the cumulative max keeps “tired”"}, g3);
      }
      [0, 60, 120].forEach(v => svg("text", {x: x(v), y: H - 4, "text-anchor": "middle", class: "tick", text: v + " s"}, s));
    }});

  // ============================================================== 11 · Fatigue 2 · select: 9 candidates, then nested 4-fold CV
  // outer folds and the inner pick for the EMG model: results/fatigue/full_dataset/grouped_predictions.csv
  const FOLDS = [[[7, 11, 13], "logistic regression"], [[2, 6, 8], "extra trees · leaf 20"], [[1, 5, 9], "logistic regression"], [[3, 4, 10, 12], "extra trees · leaf 20"]];
  register({chapter: "FATIGUE", steps: 2, auto: [12, 12], in: {type: "pan"},
    notes: [
      "Step two, selection: on eight training and three validation people, nine candidates, three input sets times three models. For the four-muscle EMG input, logistic regression is best.",
      "Thirteen people are too few for a single test split, so we use nested four-fold cross-validation: each person is tested once, and the selection is rerun inside every fold."],
    html: `<p class="eyebrow">Task E · fatigue · 2 select · validation people, then nested cross-validation</p><h1 class="title">Select, <em>then test everyone once</em></h1>
      <div class="grid" style="grid-template-columns:1fr 1fr;margin-top:24px;gap:26px;align-items:start">
        <div class="card" data-at="0" data-morph="main"><span class="tag">9 candidates · fixed split 8 / 3 / 2 · validation macro-F1</span><div id="fcands"></div>
          <div class="legend"><span><i style="background:#b3f690"></i>Logistic regression</span><span><i style="background:#8fd3ff"></i>Extra trees · leaf 20</span><span><i style="background:#d5c8fc"></i>Extra trees · leaf 5</span></div></div>
        <div class="card" data-at="1"><span class="tag">Nested 4-fold CV · 13 people · each tested exactly once</span><div id="folds"></div>
          <p class="muted" style="font-size:19px;margin-top:10px">Inner loop: 3 of the remaining people validate, the best candidate is refit on all remaining people.</p></div>
      </div>`,
    setup(el) {
      const C = T.fatigue_full?.candidates; if (!C) return;
      const scopes = [["四路肌电", "4 muscles · EMG only"], ["单路主动力肌", "1 prime-mover muscle"], ["四路肌电 + 时长", "4 muscles + elapsed time"]];
      const mcol = l => /逻辑/.test(l) ? "#b3f690" : /20/.test(l) ? "#8fd3ff" : "#d5c8fc";
      const W = 840, H = 520, s = frame($("#fcands", el), W, H), L = 60, gw = (W - L) / 3, y = scale(.4, .56, H - 70, 20);
      for (const v of [.4, .44, .48, .52, .56]) { svg("line", {x1: L, x2: W, y1: y(v), y2: y(v), class: "gridline"}, s); svg("text", {x: 0, y: y(v) + 5, class: "tick", text: v.toFixed(2)}, s); }
      scopes.forEach(([key, name], gi) => {
        const cs = C.filter(c => c.family === key), top = Math.max(...cs.map(c => c.score));
        cs.forEach((c, q) => {
          const bx = L + gi * gw + 22 + q * (gw - 44) / 3, bw = (gw - 44) / 3 - 12;
          svg("rect", {x: bx, y: y(c.score), width: bw, height: y(.4) - y(c.score), rx: 6, fill: mcol(c.label), "fill-opacity": c.score === top ? 1 : .45, class: "bar v", style: {"--d": (gi * .4 + q * .12).toFixed(2) + "s"}}, s);
          svg("text", {x: bx + bw / 2, y: y(c.score) - 8, "text-anchor": "middle", "font-size": 15, fill: c.score === top ? "#e6ebf2" : "#8792a3", class: "dot", style: {"--d": (gi * .4 + .6).toFixed(1) + "s"}, text: c.score.toFixed(3)}, s);
        });
        svg("text", {x: L + gi * gw + gw / 2, y: H - 38, "text-anchor": "middle", "font-size": 17, fill: gi === 0 ? "#b3f690" : "#cfd6e0", text: name}, s);
        if (gi === 0) svg("text", {x: L + gi * gw + gw / 2, y: H - 12, "text-anchor": "middle", "font-size": 15, fill: "#b3f690", text: "→ our EMG model"}, s);
      });
      const F = $("#folds", el);
      F.innerHTML = FOLDS.map(([ids, pick], f) => `<div class="fold" style="--d:${(f * .3).toFixed(1)}s"><b>Fold ${f + 1}</b><span class="ppl">${Array.from({length: 13}, (_, q) => q + 1).map(p => `<i class="${ids.includes(p) ? "te" : ""}">${p}</i>`).join("")}</span><em>inner pick: ${pick}</em></div>`).join("");
    }});

  // ============================================================== 9 · Fatigue 3 · output: the overall comparison first, then one trial
  register({chapter: "FATIGUE", steps: 2, auto: [13, 12], in: {type: "morph"},
    notes: [
      "Step three, output, over all thirteen people. Elapsed time alone scores 0.526 macro-F1; our four-channel EMG model, after two designs, scores 0.496. The muscle signal has not yet beaten the clock.",
      "One trial can look different. Here participant 10 reported tired for the last half; EMG caught it, the time-only model never did. Averaged over everyone, the clock still wins."],
    html: `<p class="eyebrow">Task E · fatigue · 3 output · nested 4-fold CV · 13 people</p><h1 class="title">An honest negative: <em>the clock still wins</em></h1>
      <div class="grid" style="grid-template-columns:1.2fr 1fr;margin-top:22px;align-items:center">
        <div class="card" data-at="0" data-morph="main"><span class="tag">All 13 people · four-fold cross-validation · macro-F1</span><div id="fbars"></div></div>
        <div data-at="0" style="--d:.6s"><p class="headline"><span class="amber">Elapsed time 0.526</span> vs <b>4-channel EMG 0.496</b></p>
          <p class="lede" style="font-size:22px;margin-top:16px">Second design: EMG 0.388 → 0.496. Without the time baseline, this would have looked like a success.</p></div>
      </div>
      <div class="card" data-at="1" style="margin-top:22px"><span class="tag">One trial can differ · participant 10 · trial 11 · one bar = one 4-second window</span><div id="fband"></div>
        <div class="legend" style="margin-top:6px">${FAT.map((f, i) => `<span><i style="background:${FATCOL[i]}"></i>${f}</span>`).join("")}</div></div>`,
    setup(el) {
      if (!FF) return;
      const rows = FF.test_predictions.filter(r => r.subject === 10 && r.trial === 11);
      const W = 1740, lane = 46, s = frame($("#fband", el), W, lane * 3 + 20);
      const x = scale(0, rows.length, 230, W);
      [["Self-rating", "label"], ["EMG model", "four"], ["Time only", "elapsed"]].forEach(([name, key], li) => {
        const y = li * lane + 6;
        svg("text", {x: 0, y: y + 28, "font-size": 19, text: name, fill: li ? "#a4b0c1" : "#e6ebf2"}, s);
        rows.forEach((r, i) => svg("rect", {x: x(i) + 1, y, width: x(1) - x(0) - 2, height: lane - 12, rx: 3, fill: FATCOL[r[key]]}, s));
        svg("rect", {x: 230, y: y - 2, width: W - 230, height: lane - 8, fill: "#191e29", class: "wipe", style: {"--d": (li * .5) + "s"}}, s);
      });
      const G = FF.metrics.grouped_cv;
      hbars($("#fbars", el), [
        {label: "Elapsed time only", value: G.elapsed.macro_f1, color: "#ffcf7a"},
        {label: "4-channel EMG", value: G.four.macro_f1, color: "#b3f690"},
        {label: "Majority class", value: G.majority.macro_f1, color: "#6f7b8d", dim: true}], {w: 900, row: 64, label: 240, max: .6});
    },
    show(el, k) { runTicks($("#fbars", el), k >= 0); }});

  // ============================================================== 9b · Fatigue · error analysis: the middle class, and person by person
  register({chapter: "FATIGUE", steps: 2, auto: [14, 14], in: {type: "pan"},
    notes: [
      "Where does it fail? In the transition phase: recall is only 22 percent. Look at this cell: when participants report they are starting to tire, the model has often already said tired.",
      "EMG beats the clock for only four of thirteen people, because here fatigue rises with time. Our next experiment should add rest and recovery phases, so time and fatigue can come apart."],
    html: `<p class="eyebrow">Task E · fatigue · error analysis · nested 4-fold CV · 13 people</p><h1 class="title">Where it fails: <em>the transition phase</em></h1>
      <div class="grid" style="grid-template-columns:1fr 1fr;margin-top:24px;gap:26px;align-items:start">
        <div class="card" data-at="0" style="padding:22px 26px"><span class="tag">4-channel EMG · confusion matrix · rows = self-rating · 23,010 windows</span><div id="fconf" style="max-width:600px;margin:8px auto 0"></div>
          <p id="frec" class="muted" style="font-size:20px;margin-top:6px;text-align:center"></p></div>
        <div class="card" data-at="1" style="padding:22px 26px"><span class="tag">Per person · macro-F1 · grey = elapsed time only · dot = EMG model</span><div id="fppl"></div></div>
      </div>`,
    setup(el) {
      if (!FF) return;
      const G = FF.metrics.grouped_cv.four;
      confusion($("#fconf", el), G.confusion_matrix, FAT, {cell: 124, highlight: [1, 2], short: ["Not tired", "Trans.", "Tired"]});
      const tr = G.confusion_matrix[1], toTired = tr[2] / tr.reduce((a, b) => a + b, 0);
      $("#frec", el).innerHTML = `Transition recall <b class="amber" style="font-size:30px">${Math.round(G.per_class[1].recall * 100)}%</b> · ${Math.round(toTired * 100)}% of transition windows already called tired<br>`
        + "Recall · " + G.per_class.map((c, i) => `${FAT[i].toLowerCase()} ${Math.round(c.recall * 100)}%`).join(" · ");
      const rows = FF.per_subject.map(r => ({subject: String(r.subject), model: r.four, baseline: r.elapsed})).sort((a, b) => a.subject - b.subject);
      dumbbell($("#fppl", el), rows, {w: 820, row: 38, lo: .3, hi: .7, better: "high", name: "Participant"});
    }});

  // ============================================================== 10 · Device
  register({chapter: "DEVICE", steps: 2, auto: [11, 15], in: {type: "iris", focus: ".video-wrap"},
    notes: [
      "Can this leave the lab? We built a device: an ESP32-S3 with a two-channel ADS1292R front end at 2000 samples per second. Here it is live.",
      "Where to put two electrodes? On UCI data the best of 28 pairs reaches 89.8 percent, the worst 77. A desktop app guides each recording: placement check, signal check, five rounds of four gestures."],
    html: `<p class="eyebrow">Task G · device · hardware and electrode placement</p><h1 class="title">We built a <em>two-channel</em> EMG device</h1>
      <div class="grid" style="grid-template-columns:1.15fr 1fr;margin-top:24px;gap:26px">
        <div class="video-wrap" data-at="0" data-morph="main" style="height:700px"><video class="vid" data-v="0" muted loop playsinline preload="auto" src="assets/present/demo-fist.mp4"></video><video class="vid" data-v="1" muted loop playsinline preload="auto" src="assets/present/demo-extension.mp4" style="position:absolute;inset:0;opacity:0"></video><span class="rec">LIVE DEMO</span><span class="caption">Fist · both channels burst on the laptop</span></div>
        <div class="grid" style="gap:18px;align-content:start">
          <div class="card" data-at="0" style="--d:.3s"><span class="tag">Hardware</span>
            <div class="mini-flow in" style="margin-top:4px">${["2 forearm electrodes", "ADS1292R · 24-bit", "ESP32-S3 · dual core", "USB + CRC", "PySide6 app"].map(t => `<span>${t}</span>`).join("")}</div>
            <p style="margin-top:14px">2000 samples/s · lead-off detection · <b class="mint">2 of 324,841 samples lost</b></p>
            <p class="muted" style="margin-top:10px;font-size:20px">Guided recording: placement checklist → signal check → 5 rounds × 4 gestures with audio cues → instant score.</p></div>
          <div class="card" data-at="1"><span class="tag">Where do two electrodes go? · UCI, 28 pairs</span><div id="pairs"></div></div>
        </div>
      </div>`,
    setup(el) {
      hbars($("#pairs", el), [
        {label: "8 channels", value: 98.5, color: "#6f7b8d", digits: 1, suffix: "%"},
        {label: "0° + 135° (ours)", value: 89.8, color: "#b3f690", digits: 1, suffix: "%"},
        {label: "Adjacent 0° + 45°", value: 86.5, color: "#ffcf7a", digits: 1, suffix: "%"},
        {label: "Worst pair", value: 77.2, color: "#ff8f9b", digits: 1, suffix: "%"}], {w: 760, row: 52, label: 230, max: 100});
    },
    enter(el) {
      const vids = $$(".vid", el);
      vids.forEach(v => { v.currentTime = 0; v.style.transition = "opacity .9s ease"; });
      vids[0].play().catch(() => {});
      return () => vids.forEach(v => v.pause());
    },
    show(el, k) {
      runTicks($("#pairs", el), k >= 1);
      const vids = $$(".vid", el), on = k >= 1 ? 1 : 0;
      vids.forEach((v, i) => {
        if (i === 1) v.style.opacity = on ? 1 : 0;
        clearTimeout(v._pause);
        if (i === on && k >= 0) { if (v.paused) { v.currentTime = 0; v.play().catch(() => {}); } }
        else v._pause = setTimeout(() => v.pause(), 950);   // after the cross-fade
      });
      $(".caption", el).textContent = k >= 1 ? "Wrist extension · dorsal channel lights up" : "Fist · both channels burst on the laptop";
    }});

  // ============================================================== 10b · Fitting LDA on the device recording (algorithm walk-through)
  register({chapter: "DEVICE", steps: 3, auto: [12, 9, 8], in: {type: "pan"},
    notes: [
      "We recorded five rounds of four gestures. Each dot is one window, placed by the amplitude of the two channels; rounds one to four train the model.",
      "Linear discriminant analysis fits one mean per gesture and one shared covariance: straight boundaries, trained in milliseconds, little data needed.",
      "Round five is held out; red rings are mistakes. Two features give 70 percent; six features give 85.8."],
    html: `<p class="eyebrow">Task G · device · train · how the device model learns · leave-one-round-out</p><h1 class="title">How LDA learns: <em>means + one shared shape</em></h1>
      <div class="grid" style="grid-template-columns:1060px 1fr;margin-top:20px;gap:26px;align-items:start">
        <div class="card fade" data-at="0" data-morph="main" style="padding:20px 24px"><span class="tag">S01 · x: CH1 palmar · y: CH2 dorsal · RMS in microvolts, log scale</span><div id="ldaPlot"></div>
          <div class="legend">${DW ? DW.labels.map((l, i) => `<span><i style="background:${DCOL[i]}"></i>${l}</span>`).join("") : ""}<span data-at="2" class="fade"><i style="background:none;border:3px solid #ff5d6c;border-radius:50%"></i>Misclassified</span></div></div>
        <div class="grid" style="gap:18px">
          <div class="card compact" data-at="0"><span class="tag">1 · Train · rounds 1–4</span><p>Each 200 ms window → 2 numbers: log RMS of each channel. <b id="ldaN"></b></p></div>
          <div class="card compact" data-at="1"><span class="tag">2 · Fit · means + shared covariance</span><code class="eq">δ<sub>k</sub>(x) = xᵀΣ⁻¹μ<sub>k</sub> − ½ μ<sub>k</sub>ᵀΣ⁻¹μ<sub>k</sub> + log π<sub>k</sub></code><p>Largest δ wins → straight boundaries. Fits in milliseconds, needs little data.</p></div>
          <div class="card compact glow" data-at="2"><span class="tag mint">3 · Test · held-out round 5</span><p>Round 5, 2 features: <b class="num mint" id="ldaAcc"></b></p><p class="muted">All 5 rounds: ${DW ? (DW.loro_2feature * 100).toFixed(1) : ""}% with 2 features → <b class="mint">85.8%</b> with all 6.</p></div>
        </div>
      </div>`,
    setup(el) {
      if (!DW) return;
      const P = DW.windows, TEST = 5, K = 4;
      const tr = P.filter(p => p[3] !== TEST), te = P.filter(p => p[3] === TEST);
      const xs = P.map(p => p[0]), ys = P.map(p => p[1]);
      const x0 = Math.min(...xs) - .08, x1 = Math.max(...xs) + .08, y0 = Math.min(...ys) - .08, y1 = Math.max(...ys) + .08;
      const W = 1010, H = 540, L = 64, B = 40, R = W - 10, Tp = 10;
      const x = scale(x0, x1, L, R), y = scale(y0, y1, H - B, Tp);
      const s = frame($("#ldaPlot", el), W, H);
      // fit LDA in the browser: class means, pooled covariance, priors
      const mu = [], n = [];
      for (let k = 0; k < K; k++) {
        const a = tr.filter(p => p[2] === k); n.push(a.length);
        mu.push([a.reduce((q, p) => q + p[0], 0) / a.length, a.reduce((q, p) => q + p[1], 0) / a.length]);
      }
      let sxx = 0, sxy = 0, syy = 0;
      for (const p of tr) { const m = mu[p[2]], dx = p[0] - m[0], dy = p[1] - m[1]; sxx += dx * dx; sxy += dx * dy; syy += dy * dy; }
      const dof = tr.length - K; sxx /= dof; sxy /= dof; syy /= dof;
      const det = sxx * syy - sxy * sxy, i00 = syy / det, i01 = -sxy / det, i11 = sxx / det;
      const coef = mu.map((m, k) => { const a = i00 * m[0] + i01 * m[1], b = i01 * m[0] + i11 * m[1]; return [a, b, -.5 * (m[0] * a + m[1] * b) + Math.log(n[k] / tr.length)]; });
      const cls = (px, py) => { let best = 0, bv = -Infinity; coef.forEach(([a, b, c], k) => { const v = a * px + b * py + c; if (v > bv) { bv = v; best = k; } }); return best; };
      // decision regions + boundaries, rasterised once
      const cw = R - L, chh = H - B - Tp, cv = document.createElement("canvas"); cv.width = cw; cv.height = chh;
      const g = cv.getContext("2d"), grid = [];
      for (let jy = 0; jy < chh; jy++) for (let ix = 0; ix < cw; ix++) grid.push(cls(x0 + (ix + .5) / cw * (x1 - x0), y1 - (jy + .5) / chh * (y1 - y0)));
      const rgb = DCOL.map(c => [1, 3, 5].map(o => parseInt(c.slice(o, o + 2), 16)));
      const img = g.createImageData(cw, chh);
      grid.forEach((k, q) => {
        const ix = q % cw, edge = (ix + 1 < cw && grid[q + 1] !== k) || (q + cw < grid.length && grid[q + cw] !== k);
        img.data.set(edge ? [230, 235, 242, 200] : [...rgb[k], 46], q * 4);
      });
      g.putImageData(img, 0, 0);
      const reg = svg("g", {"data-at": 1, class: "fade"}, s);
      svg("image", {href: cv.toDataURL(), x: x(x0), y: y(y1), width: x(x1) - x(x0), height: y(y0) - y(y1), preserveAspectRatio: "none"}, reg);
      // axes in µV on a log scale
      for (const v of [2, 5, 10, 20, 50, 100, 200, 500, 1000]) {
        const lv = Math.log10(v);
        if (lv > x0 && lv < x1) { svg("line", {x1: x(lv), x2: x(lv), y1: Tp, y2: H - B, class: "gridline"}, s); svg("text", {x: x(lv), y: H - 12, "text-anchor": "middle", class: "tick", text: v}, s); }
        if (lv > y0 && lv < y1) { svg("line", {x1: L, x2: R, y1: y(lv), y2: y(lv), class: "gridline"}, s); svg("text", {x: L - 10, y: y(lv) + 5, "text-anchor": "end", class: "tick", text: v}, s); }
      }
      const trg = svg("g", {class: "lda-train"}, s);
      tr.forEach((p, q) => svg("circle", {cx: x(p[0]), cy: y(p[1]), r: 4.5, fill: DCOL[p[2]], "fill-opacity": .75, class: "dot", style: {"--d": (.2 + q * .0018).toFixed(3) + "s"}}, trg));
      // shared covariance: the same 2σ ellipse at every class mean (in pixel space)
      const sx = (R - L) / (x1 - x0), sy = (H - B - Tp) / (y1 - y0);
      const a = sxx * sx * sx, b = -sxy * sx * sy, c = syy * sy * sy, hh = Math.sqrt(((a - c) / 2) ** 2 + b * b);
      const l1 = (a + c) / 2 + hh, l2 = (a + c) / 2 - hh, ang = .5 * Math.atan2(2 * b, a - c) * 180 / Math.PI;
      mu.forEach((m, k) => {
        const gg = svg("g", {transform: `translate(${x(m[0]).toFixed(1)},${y(m[1]).toFixed(1)})`}, svg("g", {"data-at": 1, class: "fade", style: {"--d": (.3 + k * .25).toFixed(2) + "s"}}, s));
        svg("ellipse", {rx: 2 * Math.sqrt(l1), ry: 2 * Math.sqrt(l2), transform: `rotate(${ang.toFixed(1)})`, fill: "none", stroke: DCOL[k], "stroke-width": 2.5, "stroke-dasharray": "7 6"}, gg);
        svg("circle", {r: 11, fill: DCOL[k], stroke: "#10131b", "stroke-width": 3}, gg);
        const [lx, ly, an] = [[18, 34, "start"], [18, -16, "start"], [-18, 36, "end"], [-18, -16, "end"]][k];
        svg("text", {x: lx, y: ly, "text-anchor": an, "font-size": 19, "font-weight": 700, fill: DCOL[k], stroke: "#10131b", "stroke-width": 5, "paint-order": "stroke", text: "μ " + DW.labels[k]}, gg);
      });
      // 3 · held-out round
      let ok = 0;
      const teg = svg("g", {"data-at": 2, class: "fade"}, s);
      te.forEach((p, q) => {
        const hit = cls(p[0], p[1]) === p[2]; ok += hit;
        svg("circle", {cx: x(p[0]), cy: y(p[1]), r: hit ? 6 : 9, fill: hit ? DCOL[p[2]] : "none", stroke: hit ? "#10131b" : "#ff5d6c", "stroke-width": hit ? 1.5 : 3, class: "dot", style: {"--d": (.3 + q * .012).toFixed(3) + "s"}}, teg);
      });
      el._lda = 100 * ok / te.length;
      $("#ldaN", el).textContent = `${tr.length} training windows.`;
    },
    show(el, k) {
      $(".lda-train", el)?.classList.toggle("dim", k >= 2);
      if (k >= 2 && el._lda != null) tick($("#ldaAcc", el), el._lda, {suffix: "%"}); else untick($("#ldaAcc", el));
    }});

  // ============================================================== 11 · Device result
  register({chapter: "DEVICE", steps: 3, auto: [7, 8, 7], in: {type: "morph"},
    notes: [
      "So: one group member, dry electrodes, 85.8 percent on four gestures.",
      "The palm-side channel is eighteen times noisier and picks up the heartbeat. The dorsal channel alone even scores 86.9.",
      "So the bottleneck is the electrode, not the model: gel electrodes and fixed cables come next."],
    html: `<p class="eyebrow">Task G · device · output · first real recording · one group member</p><h1 class="title"><span class="num mint" id="s01acc">85.8%</span> on four gestures, <em>dry electrodes</em></h1>
      <div class="grid" style="grid-template-columns:760px 1fr;margin-top:24px;gap:26px;align-items:start">
        <div class="card" data-at="0" data-morph="main"><span class="tag">LDA · leave-one-round-out CV · 734 windows</span><div id="s01conf"></div></div>
        <div class="grid" style="gap:20px">
          <div class="card compact" data-at="1"><span class="tag">Resting noise · µV (log scale)</span><div id="noise"></div>
            <p style="margin-top:6px">Palmar channel: <b class="rose">18× noisier</b> + ECG spikes at ~76 bpm → flexion recall only 59%.</p></div>
          <div class="card compact" data-at="1" style="--d:.3s"><span class="tag">Which channel carries the signal?</span><div id="chonly"></div></div>
          <div class="card compact glow" data-at="2"><span class="tag mint">Lesson</span><h3>The bottleneck is the electrode, not the model</h3><p>Next: gel electrodes, skin preparation, soldered wiring, more volunteers.</p></div>
        </div>
      </div>`,
    setup(el) {
      confusion($("#s01conf", el), [[185, 0, 0, 0], [0, 157, 26, 0], [0, 36, 109, 39], [0, 3, 0, 179]], ["Rest", "Fist", "Wrist flexion", "Wrist extension"], {cell: 96, highlight: [2, 3]});
      const s = frame($("#noise", el), 900, 120), x = v => 200 + Math.log10(v) / 2 * 620;
      [["CH1 palmar", 58.7, "#ff8f9b"], ["CH2 dorsal", 3.3, "#b3f690"]].forEach(([l, v, c], i) => {
        svg("text", {x: 0, y: 36 + i * 52, "font-size": 20, text: l}, s);
        svg("rect", {x: 200, y: 14 + i * 52, width: x(v) - 200, height: 30, rx: 8, fill: c, class: "bar", style: {"--d": (i * .2) + "s"}}, s);
        svg("text", {x: x(v) + 12, y: 37 + i * 52, "font-size": 22, "font-weight": 700, text: v + " µV"}, s);
      });
      hbars($("#chonly", el), [{label: "Both channels", value: 85.8, color: "#8fd3ff", digits: 1, suffix: "%"}, {label: "Dorsal CH2 only", value: 86.9, color: "#b3f690", digits: 1, suffix: "%"}, {label: "Palmar CH1 only", value: 62.5, color: "#ff8f9b", digits: 1, suffix: "%"}], {w: 900, row: 50, label: 240, max: 100});
    },
    show(el, k) { if (k >= 0) tick($("#s01acc", el), 85.8, {suffix: "%"}); else untick($("#s01acc", el)); runTicks($("#chonly", el), k >= 1); }});

  // ============================================================== 12 · Calibration for a new person
  // UCI mean · 6-person cohort mean (S01 + SIM01–SIM05) · S01 as the new person (results/hardware/metrics.json)
  const STRAT = [["A", "Others' model, no calibration", 78.4, 52.3, 45.5], ["B", "+ rest normalisation", 73.2, 48.8, 48.9], ["C", "Others + own round", 86.1, 70.6, 72.4],
    ["D", "Own round only (12 s)", 89.8, 90.5, 83.7], ["E", "Shared covariance + own means", 90.6, 85.3, 79.1]];
  register({chapter: "DEVICE", steps: 2, auto: [13, 19], in: {type: "pan"},
    notes: [
      "For new people we used 35 UCI participants at our two positions. Without calibration: 78.4 percent. With twelve seconds of the new person's gestures: about 90. A classic domain shift.",
      "On our device we have one real user plus five simulated users generated from that recording, clearly marked as simulated. Without calibration they reach 52 percent, our real user 45; after one calibration round, 90 and 84. So with two channels, always calibrate first."],
    html: `<p class="eyebrow">Task G · adapting the model to a new person</p><h1 class="title">12 s of calibration <em>buy 11 points</em></h1>
      <div class="card" style="margin-top:22px" data-at="0"><span class="tag">Accuracy for a new person · 4 gestures · 2 electrode positions</span><div id="strat"></div>
        <div class="legend" style="margin-top:8px"><span><i style="background:#b3f690"></i>UCI · 35 real people</span><span data-at="1" class="fade"><i style="background:#90a4ae"></i>Our device · S01 (real) + 5 simulated users from S01 (pipeline check only, not participants)</span><span data-at="1" class="fade"><i style="background:#ffcf7a;transform:rotate(45deg);border-radius:2px"></i>S01, the real user, as the new person</span></div></div>`,
    setup(el) {
      const W = 1760, H = 560, s = frame($("#strat", el), W, H), y = scale(40, 112, H - 70, 10), gw = W / STRAT.length;
      for (const v of [40, 60, 80, 100]) { svg("line", {x1: 40, x2: W, y1: y(v), y2: y(v), class: "gridline"}, s); svg("text", {x: 0, y: y(v) + 5, class: "tick", text: v + "%"}, s); }
      STRAT.forEach(([key, name, uci, sim, s01], i) => {
        const cx = gw * i + gw / 2 + 20;
        const g1 = svg("g", {}, s);
        svg("rect", {x: cx - 110, y: y(uci), width: 100, height: y(40) - y(uci), rx: 8, fill: i === 3 || i === 4 ? "#b3f690" : i === 0 ? "#ffcf7a" : "#8fd3ff", class: "bar v", style: {"--d": (i * .2) + "s"}}, g1);
        svg("text", {x: cx - 60, y: y(uci) - 12, "text-anchor": "middle", "font-size": 24, "font-weight": 700, class: "dot", style: {"--d": (i * .2 + .6) + "s"}, text: uci.toFixed(1)}, g1);
        const g2 = svg("g", {"data-at": 1, class: "fade"}, s);
        svg("rect", {x: cx + 4, y: y(sim), width: 100, height: y(40) - y(sim), rx: 8, fill: "#90a4ae", "fill-opacity": .45, stroke: "#cfd8dc", "stroke-dasharray": "6 5", "stroke-width": 2, class: "bar v", style: {"--d": (i * .2) + "s"}}, g2);
        svg("text", {x: cx + 54, y: y(Math.max(sim, s01)) - 18, "text-anchor": "middle", "font-size": 20, fill: "#a4b0c1", class: "dot", style: {"--d": (i * .2 + .6) + "s"}, text: sim.toFixed(1)}, g2);
        svg("polygon", {points: `${cx + 54},${y(s01) - 15} ${cx + 69},${y(s01)} ${cx + 54},${y(s01) + 15} ${cx + 39},${y(s01)}`, fill: "#ffcf7a", stroke: "#0b0f15", "stroke-width": 2, class: "dot", style: {"--d": (i * .2 + .9) + "s"}}, g2);
        svg("text", {x: cx + 120, y: y(s01) + 7, "font-size": 18, fill: "#ffcf7a", class: "dot", style: {"--d": (i * .2 + .9) + "s"}, text: s01.toFixed(1)}, g2);
        svg("text", {x: cx - 6, y: H - 38, "text-anchor": "middle", "font-size": 26, "font-weight": 700, text: key, fill: "#e6ebf2"}, s);
        svg("text", {x: cx - 6, y: H - 10, "text-anchor": "middle", "font-size": 17, fill: "#a4b0c1", text: name}, s);
      });
      const ax = gw * 0 + gw / 2 - 40, bx = gw * 3 + gw / 2 - 40;
      drawPath(s, `M${ax},${y(78.4) - 52} C${ax + 300},${y(110)} ${bx - 300},${y(110)} ${bx},${y(89.8) - 52}`, {stroke: "#b3f690", "stroke-width": 3, "stroke-dasharray": ""}, "1.6s", "1.4s");
      svg("text", {x: (ax + bx) / 2, y: y(106), "text-anchor": "middle", "font-size": 28, "font-weight": 700, fill: "#b3f690", class: "dot", style: {"--d": "2.6s"}, text: "+11.4 points with ~12 s of the new person's data"}, s);
    }});

  // ============================================================== 13 · Reproduce one prediction (MLOps)
  // output below is the real response of deploy/api for deploy/api/examples/uci_p09_rest_fist.txt (tests/serving/test_api.py)
  // continuous pipeline: packets travel GitHub → Actions → Docker → Kubernetes → monitoring; each icon pulses as a packet passes
  const PIPE = (() => {
    const X = i => 150 + i * 360, Y = 62, D = 5;
    const ic = [
      // GitHub mark (octicon, MIT)
      `<path transform="translate(-30 -30) scale(3.75)" fill="#e6ebf2" d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0016 8c0-4.42-3.58-8-8-8z"/>`,
      // Actions: workflow ring with a check
      `<circle r="26" fill="none" stroke="#8fd3ff" stroke-width="5"/><circle r="26" fill="none" stroke="#b3f690" stroke-width="5" stroke-dasharray="40 124" class="spin"/><path d="M-12 1l8 8 15-17" fill="none" stroke="#b3f690" stroke-width="6" stroke-linecap="round" stroke-linejoin="round"/>`,
      // Docker: whale carrying containers
      `<g fill="#8fd3ff">${[[-22, -6], [-10, -6], [2, -6], [14, -6], [-10, -18], [2, -18], [2, -30]].map(([x, y]) => `<rect x="${x}" y="${y}" width="10" height="10" rx="1.5"/>`).join("")}</g><path d="M-32 6h62c4-2 6-7 10-8 2 3 1 6-1 8-4 14-20 22-38 22-20 0-31-10-33-22z" fill="#8fd3ff"/><circle cx="-14" cy="14" r="2.4" fill="#141922"/><path d="M-2 22c6 1 14-1 18-5" fill="none" stroke="#141922" stroke-width="2"/>`,
      // Kubernetes: heptagon helm
      `<polygon points="${Array.from({length: 7}, (_, k) => { const a = -Math.PI / 2 + k * 2 * Math.PI / 7; return `${(31 * Math.cos(a)).toFixed(1)},${(31 * Math.sin(a)).toFixed(1)}`; }).join(" ")}" fill="#4f7fd9" stroke="#8fb3ff" stroke-width="2" stroke-linejoin="round"/><g class="spin">${Array.from({length: 7}, (_, k) => { const a = -Math.PI / 2 + k * 2 * Math.PI / 7; return `<line x1="0" y1="0" x2="${(19 * Math.cos(a)).toFixed(1)}" y2="${(19 * Math.sin(a)).toFixed(1)}" stroke="#fff" stroke-width="3.5" stroke-linecap="round"/>`; }).join("")}<circle r="12" fill="none" stroke="#fff" stroke-width="3.5"/><circle r="4" fill="#fff"/></g>`,
      // monitoring: live trace
      `<rect x="-32" y="-26" width="64" height="52" rx="9" fill="none" stroke="#ffcf7a" stroke-width="4"/><polyline class="trace" points="-24,4 -12,4 -6,-12 2,16 8,-4 13,4 24,4" fill="none" stroke="#ffcf7a" stroke-width="4" stroke-linejoin="round" stroke-linecap="round"/>`];
    const names = [["GitHub", "push to main"], ["GitHub Actions", "175 tests"], ["Docker", "build · SHA-256 check · smoke test"], ["Kubernetes", "test cluster · 2 replicas"], ["Monitoring", "/health · /metrics"]];
    const line = `M${X(0)},${Y}H${X(4)}`;
    return `<svg viewBox="0 0 1740 172" style="width:100%;height:auto;display:block">
      <path d="${line}" stroke="#2f3a4a" stroke-width="4" fill="none"/><path d="${line}" class="flow" stroke="#b3f690" stroke-width="4" fill="none" stroke-dasharray="8 16" opacity=".55"/>
      ${[0, 1].map(k => `<circle class="pkt" r="8" fill="#b3f690" filter="drop-shadow(0 0 8px #b3f690)"><animateMotion dur="${D}s" begin="${-k * D / 2}s" repeatCount="indefinite" path="${line}"/></circle>`).join("")}
      ${ic.map((g, i) => `<g transform="translate(${X(i)} ${Y})">
        <circle r="44" fill="#141922" stroke="#2f3a4a" stroke-width="2"/>
        <circle r="44" class="ring" fill="none" stroke="#b3f690" stroke-width="3" style="animation-delay:${(i * D / 4).toFixed(2)}s"/>
        <circle r="44" class="ring" fill="none" stroke="#b3f690" stroke-width="3" style="animation-delay:${(i * D / 4 + D / 2).toFixed(2)}s"/>
        <g class="ico" style="animation-delay:${(i * D / 4).toFixed(2)}s">${g}</g>
        <text y="76" text-anchor="middle" font-size="20" font-weight="700" fill="#e6ebf2">${names[i][0]}</text>
        <text y="98" text-anchor="middle" font-size="16" fill="#a4b0c1">${names[i][1]}</text></g>`).join("")}
    </svg>`;
  })();
  const PRE = "font:19px/1.55 Consolas,monospace;background:#141922;border:1px solid var(--line);border-radius:12px;padding:14px 18px;margin-top:12px;white-space:pre-wrap;color:#cfd6e0";
  // Run: replays the real response of POST /gesture/predict-file for this file (assets/present/api-demo.js,
  // exported by export/present_api.py and checked against the live API in tests/serving/test_api.py)
  const A = window.API_DEMO || null;
  // live inference: the exported forest (data/simulator-data.js, same SHA-256 as the API model) runs in this
  // browser on every window of the real file (js/simulation.js inferGesture: RMS/MAV/WL → standardise → 100 trees)
  const SIMM = window.EMG_SIMULATOR || null;
  const ROWS = A && A.signal_i5 ? A.signal_i5.map(r => r.map(v => v / 1e5)) : null;
  function apiLive() {
    const REC = A.response.predictions, size = A.response.window_size, thr = A.response.reject_threshold;
    const t1 = performance.now();
    const out = REC.map(r => {
      const {p} = inferGesture(ROWS.slice(r.start_sample, r.start_sample + size), SIMM);
      const probabilities = {};
      SIMM.classes.forEach((c, k) => { probabilities[API_NAMES[c - 1]] = p[k]; });
      const confidence = Math.max(...p), top = SIMM.classes[p.indexOf(confidence)];
      return {start_sample: r.start_sample, time_ms: r.time_ms, probabilities, confidence,
              name: confidence < thr ? "unknown" : API_NAMES[top - 1]};
    });
    const ms = (performance.now() - t1) / out.length;
    // compare with the API's response for the same file (its probabilities are rounded to 4 decimals)
    const same = out.filter((w, j) => w.name === REC[j].name &&
      API_NAMES.every(k => Math.abs(w.probabilities[k] - REC[j].probabilities[k]) < 1e-4)).length;
    return {P: out, ms, same};
  }
  const API_NAMES = ["rest", "fist", "wrist flexion", "wrist extension", "radial deviation", "ulnar deviation"];
  const API_COL = {"rest": GCOL[0], "fist": GCOL[1], "unknown": "#2b3240"};
  const apiShare = (n, total) => (total ? n / total : 0).toFixed(2);
  const apiJson = (n, c, scored, correct) => `"windows": ${n}, "evaluation": {"windows": ${scored}, "accuracy": ${scored ? (correct === scored ? "1.0" : (correct / scored).toFixed(2)) : "null"}}`;
  // time → windows processed: the first three windows slowly (each step of the pipeline visible), the rest fast
  const SLOW = 3, T_SLOW = 1.1, T_FAST = .075;
  const apiProgress = t => t < SLOW * T_SLOW ? t / T_SLOW : SLOW + (t - SLOW * T_SLOW) / T_FAST;
  function apiWave(cv, upto, win) {
    const ctx = cv.getContext("2d"), W = cv.width, H = cv.height, strip = 22, top = 6, lane = (H - strip - top - 14) / 8;
    const n = A.labels.length, X = i => i / (n - 1) * W, end = Math.max(0, Math.min(n, Math.round(upto * n)));
    ctx.clearRect(0, 0, W, H);
    for (let i = 0; i < n - 1; i++) {      // label strip: faint ahead of the scan, bright behind it
      ctx.globalAlpha = i < end ? 1 : .22;
      ctx.fillStyle = A.labels[i] === 1 ? GCOL[0] : A.labels[i] === 2 ? GCOL[1] : "#2f3a4a";
      ctx.fillRect(X(i), H - strip, X(i + 1) - X(i) + .6, strip);
    }
    ctx.globalAlpha = 1; ctx.lineWidth = 1.3;
    A.signal_uv.forEach((ch, c) => {
      const m = cv._max[c], mid = top + lane * c + lane / 2;
      ctx.strokeStyle = c % 2 ? "#b3f690" : "#8fd3ff"; ctx.beginPath();
      for (let i = 0; i < end; i++) { const y = mid - ch[i] / m * lane * .48; i ? ctx.lineTo(X(i), y) : ctx.moveTo(X(i), y); }
      ctx.stroke();
    });
    if (win) {
      const xa = X(win.start_sample / A.decimate), xb = X((win.start_sample + A.response.window_size) / A.decimate);
      ctx.fillStyle = "#ffffff16"; ctx.fillRect(xa, 0, xb - xa, H);
      ctx.strokeStyle = "#ffffff"; ctx.lineWidth = 2.5; ctx.strokeRect(xa, 1, xb - xa, H - 2);
    }
  }
  register({chapter: "OPEN", steps: 2, auto: [20, 11], in: {type: "wipe"},
    notes: [
      "This file is five seconds of raw EMG from test participant 9, resting then making a fist. Press Run: this browser now runs our trained forest on it, the same model file our API serves. Each 200-sample window becomes 24 features, is standardised and passes through 100 trees. Below 0.75 confidence the answer is unknown. All 31 labelled windows are correct, and every window matches the API's answer.",
      "Behind it, the model checksum is checked at start-up, and every push runs 175 tests, smoke-tests the image and deploys it to a test Kubernetes cluster."],
    html: `<p class="eyebrow">MLOps · one prediction, end to end</p>
      <div class="apiHead"><h1 class="title">How to <em>reproduce a prediction</em></h1>
        <button class="runBtn" id="apiRun" type="button"><span>▶ Run</span><kbd>R</kbd></button></div>
      <div class="grid" style="grid-template-columns:1fr 1.25fr 1fr;margin-top:26px;gap:22px;align-items:stretch">
        <div class="card" data-at="0" data-morph="c0" style="--d:0s"><div class="swap">
          <div class="preset"><span class="tag mint">1 · Input file</span><h3>uci_p09_rest_fist.txt</h3>
            <p>5 s of raw EMG · 8 channels · test participant 09, never used in training · rest → fist</p>
            <pre style="${PRE}">time ch1 … ch8 class
1223 -3e-05 … -2e-05 1</pre><p class="muted" style="font-size:18px;margin-top:8px">deploy/api/examples/</p></div>
          <div class="live"><span class="tag mint">1 · Input · the real file</span><h3>uci_p09_rest_fist.txt</h3>
            <canvas id="apiWave" width="900" height="470" style="width:100%;height:auto;display:block;margin-top:4px"></canvas>
            <p style="font-size:17px;margin-top:8px;color:#a4b0c1">${A ? A.rows.toLocaleString("en-US") : ""} rows × 8 channels · label:
              <b style="color:${GCOL[0]}">rest</b> · <b style="color:#5b6678">unlabelled</b> · <b style="color:${GCOL[1]}">fist</b></p></div></div></div>
        <div class="card" data-at="0" data-morph="c1" style="--d:.25s"><div class="swap">
          <div class="preset"><span class="tag sky">2 · Run</span><h3>Docker image + one request</h3>
            <pre style="${PRE};font-size:17px">docker build -f deploy/api/Dockerfile -t emginsight-api .

docker run -p 8000:8000 emginsight-api

curl -F file=@uci_p09_rest_fist.txt localhost:8000/gesture/predict-file</pre></div>
          <div class="live"><span class="tag sky">2 · Run · live in this browser</span><h3 id="apiWin">Window — / 50</h3>
            <div class="apiFlow" id="apiFlow"><span>200 × 8 samples</span><i>→</i><span>24 features</span><i>→</i><span>standardise</span><i>→</i><span>100 trees</span></div>
            <div id="apiProbs">${API_NAMES.map(k => `<div class="apiP"><span>${k}</span><div class="bar"><b style="background:${GCOL[API_NAMES.indexOf(k)]}"></b><u></u></div><output>0.00</output></div>`).join("")}</div>
            <p id="apiVerdict" style="font-size:21px;margin-top:10px;min-height:66px">&nbsp;</p>
            <p class="apiCheck" id="apiCheck">&nbsp;</p></div></div></div>
        <div class="card glow" data-at="0" data-morph="c2" style="--d:.5s"><div class="swap">
          <div class="preset"><span class="tag lav">3 · Output · JSON</span><h3>One answer per window</h3>
            <pre style="${PRE}">"windows": 50,
"predicted_share": {
  "rest": 0.52, "fist": 0.30,
  "unknown": 0.18 },
"evaluation": {
  "windows": 31, "accuracy": 1.0 }</pre>
            <p style="font-size:20px;margin-top:10px"><b class="mint">31 / 31</b> labelled windows correct · ~0.1 ms per window</p></div>
          <div class="live"><span class="tag lav">3 · Output · JSON, as the API returns it</span><h3>One answer per window</h3>
            <div class="apiGrid" id="apiGrid">${A ? A.response.predictions.map(() => "<i></i>").join("") : ""}</div>
            <div class="apiLegend"><span><i style="background:${GCOL[0]}"></i>rest</span><span><i style="background:${GCOL[1]}"></i>fist</span><span><i style="background:#2b3240;border:1.5px solid #6f7b8d"></i>unknown</span><span><i class="dash"></i>not scored</span><span>✓ correct</span></div>
            <div class="apiShare" id="apiShare"><b style="background:${GCOL[0]}"></b><b style="background:${GCOL[1]}"></b><b style="background:#4a5466"></b></div>
            <div class="apiShareLab" id="apiShareLab">&nbsp;</div>
            <p class="apiDone" id="apiDone"><b class="mint" id="apiAcc">0 / 0</b> labelled correct<span id="apiMs"></span></p>
            <code class="apiMini" id="apiJson"></code></div></div></div>
      </div>
      <div class="card pipe" data-at="1" style="margin-top:20px;padding:14px 24px 8px"><span class="tag">Behind every prediction · runs on each push</span>${PIPE}</div>`,
    setup(el) {
      if (!A) { $("#apiRun", el).style.display = "none"; return; }
      const cv = $("#apiWave", el);
      cv._max = A.signal_uv.map(ch => Math.max(1e-9, ...ch.map(Math.abs)));
      $$("#apiGrid i", el).forEach((cell, j) => cell.classList.toggle("sc", A.truth[j] != null));   // dashed = not scored
    },
    enter(el) {
      const btn = $("#apiRun", el), cv = $("#apiWave", el);
      let P = A ? A.response.predictions : [], live = null;
      const rows = $$(".apiP", el), chips = $$("#apiFlow span", el), cells = $$("#apiGrid i", el), shares = $$("#apiShare b", el);
      let stopLoop = null;
      const reset = () => {
        stopLoop && stopLoop(); stopLoop = null;
        el.classList.remove("ran"); btn.disabled = false; btn.firstElementChild.textContent = "▶ Run";
        $("#apiDone", el).classList.remove("fin"); $("#apiMs", el).textContent = "";
      };
      const show = (f, done) => {             // f = windows processed so far (fractional)
        const i = Math.min(P.length - 1, Math.floor(f)), n = done ? P.length : i + 1, w = P[i];
        const c = {rest: 0, fist: 0, unknown: 0};
        let scored = 0, correct = 0;
        const ok = [];
        for (let j = 0; j < n; j++) {
          c[P[j].name] = (c[P[j].name] || 0) + 1;
          if (A.truth[j] != null) {
            const probs = API_NAMES.map(k => P[j].probabilities[k]);
            ok[j] = probs.indexOf(Math.max(...probs)) + 1 === A.truth[j];
            scored++; correct += ok[j];
          }
        }
        apiWave(cv, done ? 1 : (w.start_sample + A.response.window_size) / A.rows, done ? null : w);
        const mid = (w.time_ms - A.t0_ms) / 1000;
        $("#apiWin", el).textContent = `Window ${i + 1} / ${P.length} · ${Math.max(0, mid - .1).toFixed(1)}–${(mid + .1).toFixed(1)} s`;
        const phase = f < SLOW ? f - Math.floor(f) : 1;      // slow windows light the pipeline step by step
        chips.forEach((s, k) => s.classList.toggle("hit", done ? false : f < SLOW ? phase >= k * .22 : true));
        const top = Math.max(...API_NAMES.map(k => w.probabilities[k]));
        rows.forEach((r, k) => {
          const v = w.probabilities[API_NAMES[k]];
          r.querySelector("b").style.width = (v * 100).toFixed(1) + "%";
          r.querySelector("output").textContent = v.toFixed(2);
          r.classList.toggle("top", v === top && v > 0);
        });
        const t = A.truth[i], lab = t ? API_NAMES[t - 1] : null;
        const raw = API_NAMES[API_NAMES.map(k => w.probabilities[k]).indexOf(top)];   // scored on the top class, as in the API
        $("#apiVerdict", el).innerHTML = `→ <b style="color:${w.name === "unknown" ? "#a4b0c1" : API_COL[w.name] || "#fff"}">${w.name}</b> · confidence ${w.confidence.toFixed(2)} ${w.confidence >= A.response.reject_threshold ? "≥" : "<"} 0.75` +
          `<br><span style="color:#a4b0c1;font-size:18px">label: ${lab ? `${lab} ${raw === lab ? "✓" : "✗"}${w.name === "unknown" ? ` (top class: ${raw})` : ""}` : "mixed / unlabelled · not scored"}</span>`;
        // output card: each processed window drops into its cell, the shares and the score grow with it
        cells.forEach((cell, j) => {
          const on = j < n;
          cell.classList.toggle("on", on); cell.classList.toggle("cur", on && !done && j === i);
          cell.classList.toggle("ok", on && ok[j] === true);
          cell.classList.toggle("unk", on && P[j].name === "unknown");
          cell.style.background = on ? (API_COL[P[j].name] || "#fff") : "";
        });
        ["rest", "fist", "unknown"].forEach((k, j) => { shares[j].style.width = (c[k] / n * 100).toFixed(1) + "%"; });
        $("#apiShareLab", el).innerHTML = ["rest", "fist", "unknown"].map(k => `<span>${k} <b>${Math.round(c[k] / n * 100)}%</b></span>`).join("");
        $("#apiAcc", el).textContent = `${correct} / ${scored}`;
        $("#apiJson", el).textContent = apiJson(n, c, scored, correct);
        if (done) {
          $("#apiMs", el).textContent = ` · ${(live ? live.ms : A.response.ms_per_window).toFixed(2)} ms / window`;
          $("#apiDone", el).classList.add("fin");
        }
        $("#apiCheck", el).innerHTML = !live ? "replay of the API's recorded response"
          : `computed live in this browser · same model file as the API (SHA-256 ${A.model_sha256.slice(0, 8)}…)` +
            (done ? `<br><b class="${live.same === P.length ? "mint" : "rose"}">${live.same === P.length ? "✓" : "✗"} matches the API response in ${live.same} / ${P.length} windows</b>` : "");
      };
      const run = () => {
        if (!A || btn.disabled) return;
        reset(); el.classList.add("ran"); btn.disabled = true;
        // run the model now; fall back to the recorded response only if the browser model is missing
        live = SIMM && ROWS && typeof inferGesture === "function" ? apiLive() : null;
        P = live ? live.P : A.response.predictions;
        show(0, false);
        if (h.STILL) { show(P.length, true); btn.disabled = false; btn.firstElementChild.textContent = "↻ Run again"; return; }
        const t0 = performance.now() + 600;           // let the cards swap first
        stopLoop = loop(now => {
          const f = apiProgress(Math.max(0, now - t0) / 1000);
          if (f >= P.length) {
            show(P.length, true); stopLoop(); stopLoop = null;
            btn.disabled = false; btn.firstElementChild.textContent = "↻ Run again";
          } else show(f, false);
        });
      };
      const onKey = e => { if ((e.key === "r" || e.key === "R") && !e.ctrlKey && !e.metaKey && !e.altKey) run(); };
      reset();
      btn.onclick = e => { e.stopPropagation(); run(); };
      addEventListener("keydown", onKey);
      if (/[?&]run\b/.test(location.search)) setTimeout(run, 0);     // ?run starts it on entry (screenshots, rehearsal)
      return () => { stopLoop && stopLoop(); removeEventListener("keydown", onKey); btn.onclick = null; };
    }});

  // ============================================================== 14 · Objectives
  const OBJ = [["O1", "Recognise 6 gestures on unseen people", "macro-F1 0.773 vs 0.049 majority", "done"],
    ["O2", "Estimate finger force on unseen people", "beats the mean baseline for 9 / 9 people; 3-level and two-day change also beat baselines", "done"],
    ["O3", "Predict self-rated fatigue", "beats majority class (0.496 vs 0.215) but not elapsed time (0.526)", "partial"],
    ["O4", "Measure the effect of channels and training size", "4 of 8 channels keep most signal; 1 → 4 training people lift gesture F1 0.56 → 0.79", "done"],
    ["O5", "Deliver an open, reproducible pipeline", "175 tests · FastAPI + Docker · CI/CD to Kubernetes · web lab", "done"],
    ["O6", "Validate on our own two-channel device", "85.8% for one real user; cross-person evidence from UCI (35 people) and 5 simulated users", "partial"]];
  register({chapter: "WRAP-UP", steps: 1, auto: [9], in: {type: "morph"},
    notes: [
      "Two objectives are partly met: fatigue is still below the time baseline, and the device has one real user so far."],
    html: `<p class="eyebrow">Did we deliver? · full table in the report</p><h1 class="title">Two objectives <em>partly met</em></h1>
      <div class="grid" style="grid-template-columns:1fr 1fr;gap:24px;margin-top:26px;align-items:stretch">
        <div class="card" data-at="0" data-morph="c0" style="padding:26px 32px"><span class="tag amber">O3 · ◐ partial</span><h3 style="font-size:32px">Predict self-rated fatigue</h3>
          <div id="o3bars" style="margin-top:14px"></div>
          <p style="font-size:22px;margin-top:10px">Beats the majority class, <b class="amber">not the clock</b> · 13 people, macro-F1</p></div>
        <div class="card" data-at="0" data-morph="c1" style="--d:.25s;padding:26px 32px"><span class="tag amber">O6 · ◐ partial</span><h3 style="font-size:32px">Validate on our own two-channel device</h3>
          <div style="display:grid;grid-template-columns:auto 1fr;gap:28px;align-items:center;margin-top:14px">
            <div class="big mint" style="font-size:92px"><span class="num" id="o6acc">85.8%</span></div>
            <p style="font-size:22px">4 gestures, dry electrodes,<br><b>one real user</b> (S01)</p></div>
          <div style="display:grid;grid-template-columns:1fr 1fr;gap:16px;margin-top:16px">
            <div class="card compact"><p class="kicker">Real people · UCI</p><p style="font-size:20px">35 people: 78.4% → 89.8% with 12 s calibration</p></div>
            <div class="card compact"><p class="kicker">Simulated users</p><p style="font-size:20px">5 simulated users from S01: pipeline check only</p></div>
          </div></div>
      </div>
      <div class="card" data-at="0" data-morph="c2" style="--d:.5s;margin-top:24px;padding:20px 30px"><span class="tag mint">Met · for reference</span>
        <div class="grid" style="grid-template-columns:repeat(4,1fr);gap:24px;margin-top:10px">
          ${OBJ.filter(o => o[3] === "done").map(o => `<div><p style="font-size:21px"><b class="mint">✓ ${o[0]}</b> ${o[1]}</p><p class="muted" style="font-size:18px;margin-top:4px">${o[2]}</p></div>`).join("")}
        </div></div>`,
    setup(el) {
      const G = FF?.metrics?.grouped_cv;
      hbars($("#o3bars", el), [
        {label: "Elapsed time only", value: G ? G.elapsed.macro_f1 : .526, color: "#ffcf7a"},
        {label: "4-channel EMG", value: G ? G.four.macro_f1 : .496, color: "#b3f690"},
        {label: "Majority class", value: G ? G.majority.macro_f1 : .215, color: "#6f7b8d", dim: true}], {w: 800, row: 62, label: 230, max: .6});
    },
    show(el, k) { runTicks($("#o3bars", el), k >= 0); }});

  // ============================================================== 15 · Takeaways
  register({chapter: "WRAP-UP", steps: 3, auto: [8, 7, 7], in: {type: "glide"},
    setup(el) {
      const L = T.gesture?.learning; if (!L) return;
      const W = 560, H = 170, sv = frame($("#lcurve", el), W, H);
      const xs = [...new Set(L.map(r => r.users))].sort((a, b) => a - b);
      const x = v => 50 + Math.log2(v) / Math.log2(xs.at(-1)) * (W - 80), y = scale(.45, .85, H - 30, 26);
      for (const v of [.5, .6, .7, .8]) { svg("line", {x1: 50, x2: W - 20, y1: y(v), y2: y(v), class: "gridline"}, sv); svg("text", {x: 4, y: y(v) + 5, class: "tick", text: v.toFixed(1)}, sv); }
      xs.forEach(v => svg("text", {x: x(v), y: H - 6, "text-anchor": "middle", class: "tick", text: v}, sv));
      L.forEach((r, i) => svg("circle", {cx: x(r.users), cy: y(r.score), r: 5, fill: "#8fd3ff", "fill-opacity": .55, class: "dot", style: {"--d": (.3 + i * .03) + "s"}}, sv));
      const med = xs.map(v => { const a = L.filter(r => r.users === v).map(r => r.score).sort((p, q) => p - q); return [x(v), y(a[Math.floor(a.length / 2)])]; });
      drawPath(sv, path(med), {stroke: "#b3f690", "stroke-width": 3.5}, "1.8s", ".5s");
      svg("text", {x: W - 20, y: 14, "text-anchor": "end", "font-size": 15, fill: "#8792a3", text: "validation macro-F1 vs training people (log)"}, sv);
    },
    notes: [
      "Three lessons. First, more people beat more tuning: classifiers differ by a few hundredths, people by tens of points.",
      "Second, per-person normalisation is the cheapest gain: four seconds of rest, twelve seconds of gestures.",
      "Third, the right baseline can change the conclusion, as fatigue showed."],
    html: `<p class="eyebrow">What we learned</p><h1 class="title">Three lessons</h1>
      <div class="points roomy">
        <div class="point" data-at="0" style="grid-template-columns:90px 1fr 560px;align-items:center"><span class="n">1</span><div><h3>More people beat more tuning</h3><p>Classifiers differ by about 0.02 macro-F1; people differ by tens of points. Gesture F1 climbs from 0.56 with 1 training person to 0.82 with 22.</p></div><div id="lcurve"></div></div>
        <div class="point" data-at="1"><span class="n">2</span><div><h3>Per-person normalisation is the cheapest gain</h3><p>4 s of rest: force beats the baseline for 9 / 9 people. 12 s of gestures: two-channel accuracy 78% → 90%.</p></div></div>
        <div class="point" data-at="2"><span class="n">3</span><div><h3>Pick the right baseline</h3><p>Against "majority class" fatigue looked solved; against "elapsed time" it is not. We report the negative result.</p></div></div>
      </div>`});

  // ============================================================== 17 · Thanks
  register({chapter: "WRAP-UP", steps: 1, auto: [9], in: {type: "pullback"},
    notes: [
      "Everything is open: code, tests, Docker images, the web lab and the models. Thank you, we are happy to take questions."],
    html: `<canvas id="titleWave" width="1920" height="300"></canvas>
      <div style="margin-top:110px">
        <p class="eyebrow" data-at="0">Thank you</p>
        <h1 class="title" style="font-size:110px" data-at="0">Questions?</h1>
        <div class="grid" style="grid-template-columns:repeat(2,auto);justify-content:start;gap:16px;margin-top:30px;--d:.3s" data-at="0">
          <a class="pill golink" href="https://github.com/miemiess/EMG-Insight" target="_blank" rel="noopener">Code <b>github.com/miemiess/EMG-Insight</b> ↗</a>
          <a class="pill golink" href="project.html" target="_blank" rel="noopener">Web lab <b>miemiess.github.io/EMG-Insight</b> ↗</a>
          <a class="pill golink" href="https://github.com/miemiess/EMG-Insight/actions/workflows/ci-cd.yml" target="_blank" rel="noopener">CI/CD workflow <b>175 tests · Docker · Kubernetes</b> ↗</a>
          <a class="pill golink" href="index.html#simulation" target="_blank" rel="noopener">Run the model <b>live in the browser</b> ↗</a>
        </div>
      </div>`,
    enter(el) {
      const cv = $("#titleWave", el), ctx = cv.getContext("2d");
      if (!S) return;
      const c8 = S.clips[8], [a0, a1] = segment(c8, 3), ch = c8.channels[2].slice(a0, a1), n = ch.length; let m = 1e-12; for (const v of ch) m = Math.max(m, Math.abs(v));
      return loop(now => { if (h.STILL) now = 0;
        ctx.clearRect(0, 0, 1920, 300); const off = Math.floor(now / 7) % n;
        ctx.strokeStyle = "#d5c8fc"; ctx.lineWidth = 2; ctx.shadowColor = "#d5c8fc"; ctx.shadowBlur = 14; ctx.beginPath();
        for (let x = 0; x < 1920; x += 2) { const y = 150 - ch[(off + Math.floor(x / 1.2)) % n] / m * 110 * Math.sin(Math.PI * x / 1920); x ? ctx.lineTo(x, y) : ctx.moveTo(x, y); }
        ctx.stroke(); ctx.shadowBlur = 0;
      });
    }});

  window.Present.start();
})();
