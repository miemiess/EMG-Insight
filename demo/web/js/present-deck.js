"use strict";
// EMGInsight presentation deck (English, ~10 minutes, 40 key presses).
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
  function dumbbell(parent, rows, {w = 760, row = 44, lo, hi, better = "high", fmt = v => v.toFixed(2), name = "User"} = {}) {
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
  function confusion(parent, m, labels, {cell = 64, gap = 4, color = "179,246,144", highlight} = {}) {
    const n = m.length, pad = 150;
    const s = frame(parent, pad + n * (cell + gap) + 10, pad + n * (cell + gap) - 40);
    labels.forEach((l, i) => {
      svg("text", {x: pad - 14, y: 20 + i * (cell + gap) + cell / 2 + 6, "text-anchor": "end", "font-size": 16, fill: "#a4b0c1", text: l}, s);
      svg("text", {x: pad + i * (cell + gap) + cell / 2, y: 20 + n * (cell + gap) + 22, "text-anchor": "middle", "font-size": 14, fill: "#8792a3", text: l.split(" ").map(w => w[0]).join("")}, s);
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
  const segment = (clip, label) => {
    let a = clip.truth.indexOf(label), b = clip.truth.lastIndexOf(label);
    return a < 0 ? [0, clip.t.length] : [a, b + 1];
  };

  // ============================================================== 1 · Title
  register({chapter: "INTRO", steps: 1, auto: [10],
    notes: ["Hi, we are Group 12. Our project asks one question: when someone puts on a muscle sensor for the first time, can a model trained on other people tell what they are doing? We answer it on three public datasets and on a device we built ourselves."],
    html: `<canvas id="titleWave" width="1920" height="300"></canvas>
      <div style="margin-top:80px">
        <p class="eyebrow" data-at="0">61.501 Production Ready ML · Group 12 · AI for Social Good</p>
        <h1 class="title" style="font-size:96px;--d:.15s" data-at="0">Reading muscle signals<br><em>for someone the model<br>has never met</em></h1>
        <p class="lede" data-at="0" style="--d:.35s">Gesture recognition, finger-force estimation and fatigue classification from surface EMG — classic machine learning only, scored on unseen people, plus a two-channel device we built.</p>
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

  // ============================================================== 2 · Problem
  register({chapter: "INTRO", steps: 3, auto: [14, 14, 12], in: {type: "glide"},
    notes: [
      "Here is the same gesture, a fist, recorded from two different people with the same eight-channel armband. The patterns look very different. That is the core difficulty.",
      "Why does it matter? Prosthetic and assistive control, cheaper rehabilitation monitoring, and catching fatigue before injury. All of these are used by new people, not the ones we trained on.",
      "So our rule throughout the project: every score is measured on people the model has never seen. Split by person first, then cut windows."],
    html: `<p class="eyebrow">The problem</p>
      <h1 class="title">Same gesture, <em>different people</em>,<br>different signals</h1>
      <div class="grid" style="grid-template-columns:1.25fr 1fr;margin-top:30px;align-items:start">
        <div class="grid" style="grid-template-columns:1fr 1fr;gap:18px" data-at="0">
          <div class="card" style="padding:20px"><span class="tag">Fist · user 09</span><canvas class="cmp" width="420" height="500" style="width:100%"></canvas></div>
          <div class="card" style="padding:20px"><span class="tag">Fist · user 02</span><canvas class="cmp" width="420" height="500" style="width:100%"></canvas></div>
        </div>
        <div class="grid" style="gap:18px">
          <div class="card compact" data-at="1" data-morph="c0"><span class="tag">Why it matters</span><h3>Assistive control & rehab</h3><p>Prosthetic hands, wheelchairs and computer access; cheaper, more frequent monitoring between clinic visits.</p></div>
          <div class="card compact" data-at="1" data-morph="c1" style="--d:.2s"><span class="tag">Why it is hard</span><h3>Every person differs</h3><p>Electrode position, skin, fat and anatomy all reshape the signal. A model that is great on its training users can fail on the next one.</p></div>
          <div class="card compact glow" data-at="2" data-morph="c2"><span class="tag mint">Our rule</span><h3>Score only on unseen people</h3><p>Split by person first, then cut windows. The test users are touched once, after the model is frozen.</p></div>
        </div>
      </div>`,
    enter(el) {
      if (!S) return;
      const cvs = $$(".cmp", el), clips = [S.clips[2], S.clips[1]], t0 = performance.now();
      return loop(now => {
        const k = h.STILL ? 1 : Math.max(0, Math.min(1, (now - t0 - 500) / 3500));
        if (k >= 1 && cvs[0]._done) return;
        cvs[0]._done = k >= 1;
        cvs.forEach((cv, i) => {
          const [a, b] = segment(clips[i], 2);
          drawEMG(cv.getContext("2d"), clips[i], a, b, {w: 420, h: 500, upto: k, colors: i ? ["#d5c8fc"] : ["#8fd3ff"]});
        });
      });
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
    ["grip", "Muscle weakness", "Assisted grip", "A glove closes when the forearm tries to grip, for people with myasthenia or after stroke.", ["D force", "E fatigue"]],
    ["remote", "Wireless control", "Gesture commands", "Lights, wheelchairs and computers driven by hand gestures, no touch needed.", ["C gesture", "G device"]],
    ["prosthesis", "Limb loss", "Prosthetic hand", "Electrodes on the residual limb open and close a myoelectric hand.", ["C gesture", "D force"]],
    ["rehab", "Rehabilitation", "Recovery tracking", "Muscle activity measured at home between clinic visits, week by week.", ["D force", "G device"]],
    ["fitness", "Fitness", "Training quality", "Rep quality and rising fatigue during a workout, before injuries happen.", ["E fatigue", "G device"]],
  ];
  register({chapter: "INTRO", steps: 2, auto: [18, 12], in: {type: "pan"},
    notes: [
      "Who would use this? Five groups: people with muscle weakness who need help to grip, anyone who wants to control lights, a wheelchair or a computer with gestures, amputees driving a prosthetic hand, patients tracking rehabilitation at home, and athletes checking training quality and fatigue.",
      "Each of them needs one of the pieces we built: recognising gestures, estimating force, tracking fatigue, and a cheap two-channel device. And all of them are new users the model has never seen, which is why every score in this talk is measured on unseen people."],
    html: `<p class="eyebrow">AI for social good</p><h1 class="title">Who would use it? <em>Five everyday users</em></h1>
      <div class="grid" style="grid-template-columns:repeat(5,1fr);gap:20px;margin-top:30px">
        ${SOCIAL.map(([k, tag, name, text, uses], i) => `
          <div class="card social" data-at="0" data-morph="c${i}" style="--d:${i * .35}s;padding:24px 24px 26px">
            <span class="tag">${tag}</span>
            <svg viewBox="0 0 300 250" class="fig" style="--d:${i * .35}s">${FIG[k]}</svg>
            <h3 style="font-size:27px;margin-top:4px">${name}</h3><p style="font-size:19px">${text}</p>
            <div class="uses">${uses.map(u => `<span>${u}</span>`).join("")}</div>
          </div>`).join("")}
      </div>
      <p class="lede" data-at="1" style="margin-top:30px">Our project builds the pieces — <b class="mint">recognise gestures (C) · estimate force (D) · track fatigue (E) · a cheap two-channel device (G)</b> — and tests them on people the model has never seen.</p>`,
    show(el, k) { $$(".uses span", el).forEach(s => s.classList.toggle("lit", k >= 1)); }});

  // ============================================================== 3 · Data
  register({chapter: "METHOD", steps: 2, auto: [14, 12], in: {type: "morph"},
    notes: [
      "We used three public datasets, one per question: UCI gestures with 36 people and 8 channels, putEMG-Force with 44 people and synchronized finger-force sensors, and a Zenodo fatigue dataset with 13 people who rated their own tiredness.",
      "And to see whether this survives outside public data, we built a two-channel device. Going from eight channels to two is the big jump, so we return to it at the end."],
    html: `<p class="eyebrow">Data</p><h1 class="title">Three public datasets, <em>one device of our own</em></h1>
      <div class="grid" style="grid-template-columns:repeat(4,1fr);margin-top:40px">
        ${[["UCI EMG for Gestures", 36, "people", "8 channels · 6 gestures", "Which gesture?", "sky"],
           ["putEMG-Force", 44, "people", "24 channels · 10 force sensors", "How much force?", "amber"],
           ["Zenodo fatigue v2", 13, "people", "4 muscles · self-rated 0 / 1 / 2", "How tired?", "lav"]].map((c, i) => `
          <div class="card" data-at="0" data-morph="c${i}" style="--d:${i * .18}s;min-height:400px"><span class="tag">${c[4]}</span><h3>${c[0]}</h3>
            <div class="big ${c[5]}"><span class="num tickme" data-to="${c[1]}" data-digits="0"></span><small style="font-size:22px;color:#a4b0c1"> ${c[2]}</small></div><p>${c[3]}</p></div>`).join("")}
        <div class="card glow" data-at="1" data-morph="c3" style="min-height:400px"><span class="tag mint">Can it leave the lab?</span><h3>Our two-channel device</h3>
          <div class="big mint"><span class="num tickme" data-to="2" data-digits="0"></span><small style="font-size:22px;color:#a4b0c1"> channels</small></div><p>ESP32-S3 + ADS1292R · 2000 Hz · 24-bit · one group member recorded</p></div>
      </div>
      <p class="lede" data-at="1" style="margin-top:44px;--d:.4s">Same recipe everywhere: <b class="mint">split by person → window → RMS · MAV · WL → compare models → test once against a baseline.</b></p>`,
    show(el, k) { $$(".card", el).forEach((c, i) => runTicks(c, k >= (i < 3 ? 0 : 1))); }});

  // ============================================================== 4 · Pipeline + split
  const flowNodes = [["01", "Raw records", "check people, channels, timing"], ["02", "Split by person", "train / validation / test"],
    ["03", "Windows", "inside one recording only"], ["04", "Features", "RMS · MAV · WL per channel"], ["05", "Candidates", "choose on validation users"],
    ["06", "Test once", "against a simple baseline"], ["07", "Ship", "model card · Docker · web"]];
  register({chapter: "METHOD", steps: 3, auto: [12, 16, 14], in: {type: "morph"},
    notes: [
      "This is the pipeline shared by every task. Seven stages, from raw records to a shipped model.",
      "The most important stage is the second one: we split by person before cutting windows. Here are the 36 UCI users falling into train, validation and test. No test person ever leaks into training.",
      "Then features, model selection on validation users only, one look at the test set against a baseline, and finally a model card with a SHA-256 checksum, a Docker image and the web lab. 163 automated tests keep it reproducible."],
    html: `<p class="eyebrow">Pipeline</p><h1 class="title">One pipeline, <em>no leakage</em></h1>
      <div class="flow">${flowNodes.map((n, i) => `${i ? '<div class="arrow">→</div>' : ""}<div class="node" data-n="${i}"${i < 4 ? ` data-morph="c${i}"` : ""}><small>${n[0]}</small><b>${n[1]}</b><span>${n[2]}</span></div>`).join("")}</div>
      <div class="pool" data-at="1"></div>
      <div style="display:flex;gap:14px;margin-top:62px" data-at="2"><span class="pill"><b>163</b> automated tests</span><span class="pill"><b>4</b> Docker inference images</span><span class="pill">random seed <b>42</b></span><span class="pill">model card + <b>SHA-256</b></span></div>`,
    setup(el) {
      const pool = $(".pool", el), split = T.gesture?.split?.subjects;
      if (!split) return;
      const groups = [["train", split.train], ["validation", split.validation], ["test", split.test]];
      const all = groups.flatMap(([g, ids]) => ids.map(id => [g, id])).sort((a, b) => a[1].localeCompare(b[1]));
      const bx = {train: [0, 1010], validation: [1060, 330], test: [1430, 330]};
      for (const [g, [x, w]] of Object.entries(bx)) {
        const b = document.createElement("div"); b.className = "bucket"; b.style.left = x + "px"; b.style.width = w + "px";
        b.innerHTML = `<label>${g.toUpperCase()} · ${groups.find(q => q[0] === g)[1].length} people</label>`; pool.appendChild(b);
      }
      const count = {train: 0, validation: 0, test: 0};
      all.forEach(([g, id], i) => {
        const c = document.createElement("div"); c.className = "chip"; c.textContent = id;
        c.dataset.x0 = (i % 18) * 98; c.dataset.y0 = Math.floor(i / 18) * 52;
        const j = count[g]++, per = g === "train" ? 14 : 4;
        c.dataset.x1 = bx[g][0] + 18 + (j % per) * 70; c.dataset.y1 = 168 + Math.floor(j / per) * 52;
        c.dataset.g = g; c.style.setProperty("--d", (.6 + i * .03) + "s");
        c.style.left = c.dataset.x0 + "px"; c.style.top = c.dataset.y0 + "px";
        pool.appendChild(c);
      });
    },
    show(el, k) {
      $$(".node", el).forEach((n, i) => n.classList.toggle("lit", k >= 2 || (k >= 0 && i <= (k === 0 ? 0 : 1))));
      $$(".arrow", el).forEach((a, i) => a.classList.toggle("lit", k >= 2 || (k === 1 && i < 1)));
      $$(".chip", el).forEach(c => {
        const moved = k >= 1;
        c.style.left = (moved ? c.dataset.x1 : c.dataset.x0) + "px"; c.style.top = (moved ? c.dataset.y1 : c.dataset.y0) + "px";
        c.classList.toggle(c.dataset.g, moved);
      });
      if (k === 0) $$(".node", el).forEach((n, i) => { n.style.transitionDelay = (i * .25) + "s"; n.classList.add("lit"); });
      if (k !== 0) $$(".node", el).forEach(n => n.style.transitionDelay = "0s");
    }});

  // ============================================================== 5 · Gesture replay
  register({chapter: "GESTURE", steps: 2, auto: [16, 14], in: {type: "dive", from: '.node[data-n="3"]'},
    notes: [
      "Now gestures. This is a real held-out user, number 09, recorded with eight channels. The model sees one 200-sample window at a time, shown by the box. Watch the probabilities on the right: rest, then a fist.",
      "Under the hood each window becomes 24 numbers, RMS, MAV and waveform length per channel, which go into a random forest that outputs six probabilities. Simple, fast, and well under a millisecond per window."],
    html: `<p class="eyebrow">Task C · gestures · held-out user 09</p><h1 class="title">The model reads <em>one window at a time</em></h1>
      <div class="replay">
        <div class="card" data-morph="main" style="padding:22px"><span class="tag">8-channel forearm EMG · live replay</span><canvas id="gWave" width="1060" height="640"></canvas></div>
        <div class="card"><span class="tag">Random forest · 6 class probabilities</span>
          <div class="probs">${GESTURES.map((g, i) => `<div class="prob" data-i="${i}"><span>${g}</span><i style="--c:${GCOL[i]}"></i><output>0%</output></div>`).join("")}</div>
          <div class="verdict"><div><small>TRUE</small><b id="gTrue">—</b></div><div><small>PREDICTED</small><b id="gPred" class="mint">—</b></div></div>
          <div class="mini-flow" data-at="1">${["200-sample window", "24 features", "standardise", "random forest", "6 probabilities"].map((t, i) => `<span style="--d:${i * .25}s">${t}</span>`).join("")}</div>
        </div>
      </div>`,
    enter(el) {
      if (!S) return;
      const clip = S.clips[2], cv = $("#gWave", el), ctx = cv.getContext("2d"), W = 1060, H = 640;
      const t0 = clip.t[0], t1 = clip.t.at(-1), N = clip.t.length;
      const probs = $$(".prob", el), start = performance.now();
      return loop(now => {
        const cyc = ((now - start) / 1000) % 12;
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
        $("#gTrue", el).textContent = fr ? GESTURES[fr.label - 1] : "unlabelled";
        $("#gPred", el).textContent = fr ? GESTURES[fr.pred - 1] : "—";
        ctx.fillStyle = "#ffffff55"; ctx.fillRect(Math.min(1, k) * W, 0, 2, H - 40);
      });
    }});

  // ============================================================== 6 · Gesture model search
  register({chapter: "GESTURE", steps: 3, auto: [15, 12, 15], in: {type: "morph"},
    notes: [
      "We compared twelve candidates on the seven validation users: logistic regression, k-nearest neighbours and random forests, each with two feature sets. Every dot is one candidate; the step line is the best so far. They all land between 0.78 and 0.83, so the choice of classifier matters little.",
      "The selected random forest reaches a macro-F1 of 0.773 on seven unseen test users, against 0.049 for always guessing the majority class.",
      "But averages hide people. Per user, the forest always beats the baseline, yet scores range widely from user to user. The hard part is the person, not the model."],
    html: `<p class="eyebrow">Task C · gestures · model selection</p><h1 class="title">Model choice matters less <em>than the person</em></h1>
      <div class="grid" style="grid-template-columns:1.05fr 1fr;margin-top:26px;align-items:start">
        <div class="card" data-at="0" data-morph="main"><span class="tag">12 candidates · validation macro-F1</span><div id="cand"></div>
          <div class="legend" style="margin-top:6px"><span><i style="background:#d5c8fc"></i>Logistic regression</span><span><i style="background:#ffcf7a"></i>kNN</span><span><i style="background:#ff8f9b"></i>Random forest</span></div></div>
        <div class="grid" style="gap:22px">
          <div class="card" data-at="1"><span class="tag">7 unseen test users · macro-F1</span><div id="held"></div></div>
          <div class="card" data-at="2"><span class="tag">Per test user · model vs majority baseline</span><div id="peruser"></div></div>
        </div>
      </div>`,
    setup(el) {
      const g = T.gesture; if (!g) return;
      const W = 860, H = 520, s = frame($("#cand", el), W, H);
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
      hbars($("#held", el), [{label: "Random forest", value: g.heldout[0].value, color: "#b3f690"}, {label: "Majority class", value: g.heldout[1].value, color: "#6f7b8d", dim: true}], {w: 820, max: 1});
      dumbbell($("#peruser", el), g.per_user.rows, {w: 820, row: 38, lo: 0, hi: 1, fmt: v => v.toFixed(2)});
    },
    show(el, k) { runTicks($("#held", el), k >= 1); }});

  // ============================================================== 7 · Gesture errors, rejection, channels
  register({chapter: "GESTURE", steps: 3, auto: [14, 14, 14], in: {type: "pan"},
    notes: [
      "Where does it fail? Rest is perfect. Most errors sit in pairs of gestures that share forearm muscles, for example radial deviation read as wrist extension, 89 times.",
      "A wrong command is worse than no command, so we let the model say 'unknown' when its top probability is below 0.75, a threshold chosen on validation users. Accepted windows are now right 93.6% of the time, at the cost of answering only 59% of real gestures.",
      "How many electrodes do we need? Greedy channel selection on validation users: four channels keep most of the performance, two channels lose a lot. Remember that drop; it is exactly the problem our two-channel device has to solve."],
    html: `<p class="eyebrow">Task C · gestures · errors and trade-offs</p><h1 class="title">Know when to say <em>"I don't know"</em></h1>
      <div class="grid" style="grid-template-columns:640px 1fr 1fr;margin-top:24px;align-items:start;gap:26px">
        <div class="card" data-at="0" style="padding:22px 26px"><span class="tag">Held-out confusion · rows = truth</span><div id="gconf"></div></div>
        <div class="card" data-at="1"><span class="tag">Reject if top probability &lt; 0.75</span>
          <p style="font-size:20px;margin-top:6px">Accuracy of accepted gestures</p>
          <div class="big"><span class="num muted" id="acc0">77.6%</span> <span class="muted" style="font-size:40px">→</span> <span class="num mint" id="acc1"></span></div>
          <p style="font-size:20px">Real gestures still answered</p><div class="big amber"><span class="num" id="cov"></span></div>
          <p class="muted" style="font-size:18px">Confident answers, at the cost of coverage. The threshold was fixed on validation users.</p></div>
        <div class="card" data-at="2"><span class="tag">Fewer electrodes · test macro-F1</span><div id="chan"></div>
          <p class="muted" style="font-size:18px;margin-top:10px">4 of 8 channels keep most of the signal; 2 channels lose 0.22.</p></div>
      </div>`,
    setup(el) {
      if (S) confusion($("#gconf", el), S.matrix, GESTURES, {cell: 58, highlight: [4, 3]});
      hbars($("#chan", el), [["1 channel", .4458], ["2 channels", .5473], ["4 channels", .7129], ["8 channels", .7703]].map(([l, v], i) => ({label: l, value: v, color: i === 1 ? "#ffcf7a" : "#b3f690"})), {w: 560, label: 140, max: 1, row: 70});
    },
    show(el, k) {
      if (k >= 1) { tick($("#acc1", el), 93.6, {suffix: "%"}); tick($("#cov", el), 59.0, {suffix: "%"}); } else { untick($("#acc1", el)); untick($("#cov", el)); }
      runTicks($("#chan", el), k >= 2);
    }});

  // ============================================================== 8 · Force
  register({chapter: "FORCE", steps: 3, auto: [15, 15, 13], in: {type: "wipe"},
    notes: [
      "Task D: estimate finger force from 24 channels of EMG. This is held-out user 46, sensor FORCE_7. Grey is the measured force, green our prediction, dashed is the training-mean baseline. The timing of each press is tracked, the peaks are underestimated.",
      "The single most effective change was calibration: each recording starts with four seconds of rest, and we express every feature relative to that rest. Validation error drops from 79.4 to 73.9, smoothing over five windows brings it to 71.7. On the test users: 73.2 against 83.5 for the baseline.",
      "And this holds for every one of the nine unseen users: the model beats the baseline for all of them."],
    html: `<p class="eyebrow">Task D · finger force · held-out user 46</p><h1 class="title">Four seconds of rest <em>change everything</em></h1>
      <div class="card" data-at="0" style="margin-top:20px;padding:20px 26px"><span class="tag">FORCE_7 · measured vs predicted · putEMG raw units</span><div id="fcurve"></div>
        <div class="legend"><span><i style="background:#cfd6e0"></i>Measured</span><span><i style="background:#b3f690"></i>Predicted (calibrated random forest)</span><span><i style="background:#d5c8fc"></i>Training-mean baseline</span></div></div>
      <div class="grid" style="grid-template-columns:1fr 1fr;margin-top:22px">
        <div class="card" data-at="1"><span class="tag">Average RMSE · lower is better</span><div id="fcal"></div></div>
        <div class="card" data-at="2"><span class="tag">9 unseen users · RMSE model vs baseline</span><div id="fuser"></div></div>
      </div>`,
    setup(el) {
      if (!F) return;
      const W = 1740, H = 330, s = frame($("#fcurve", el), W, H);
      const tt = F.time, j = 6, x = scale(tt[0], tt.at(-1), 10, W - 10);
      const vals = F.truth.map(r => r[j]).concat(F.prediction.map(r => r[j]));
      const y = scale(Math.min(...vals), Math.max(...vals), H - 10, 10);
      const step = 2, pts = (arr) => arr.filter((_, i) => i % step === 0).map((r, i) => [x(tt[i * step]), y(r[j])]);
      drawPath(s, path(pts(F.truth)), {stroke: "#cfd6e0", "stroke-width": 1.4, opacity: .75}, "4.5s");
      drawPath(s, path(pts(F.prediction)), {stroke: "#b3f690", "stroke-width": 2.4}, "4.5s", ".6s");
      svg("path", {d: `M10,${y(F.base[j])}H${W - 10}`, stroke: "#d5c8fc", "stroke-width": 2, "stroke-dasharray": "8 8", fill: "none"}, s);
      hbars($("#fcal", el), [
        {label: "Raw features (val)", value: 79.37, color: "#6f7b8d", digits: 1},
        {label: "+ rest calibration", value: 73.86, color: "#8fd3ff", digits: 1},
        {label: "+ 5-window smoothing", value: 71.73, color: "#b3f690", digits: 1},
        {label: "Test · model", value: 73.21, color: "#b3f690", digits: 1},
        {label: "Test · baseline", value: 83.46, color: "#d5c8fc", digits: 1, dim: true}], {w: 820, row: 56, label: 270, max: 90});
      dumbbell($("#fuser", el), F.per_user.map(r => ({subject: r.subject, model: r.rmse_model, baseline: r.rmse_baseline})), {w: 820, row: 34, lo: 40, hi: 120, better: "low", fmt: v => v.toFixed(0)});
    },
    show(el, k) { runTicks($("#fcal", el), k >= 1); }});

  // ============================================================== 9 · Fatigue
  register({chapter: "FATIGUE", steps: 2, auto: [15, 16], in: {type: "wipe"},
    notes: [
      "Task E: can EMG predict how tired someone says they feel? Self-ratings only ever go up: not tired, transition, tired. Here is user 10, trial 11: top row is the self-rating, then our four-channel EMG model, then a model that only knows how many seconds have passed.",
      "After a second design with temporal smoothing and a monotone output, EMG reaches 0.496 macro-F1 in four-fold cross-validation over all 13 people. But elapsed time alone gets 0.526. We report this honestly: with this protocol, the muscle signal has not yet beaten the clock. Choosing the right baseline mattered as much as choosing the model."],
    html: `<p class="eyebrow">Task E · self-perceived fatigue · 13 people</p><h1 class="title">An honest negative: <em>the clock still wins</em></h1>
      <div class="card" data-at="0" style="margin-top:22px"><span class="tag">User 10 · trial 11 · one bar = one 4-second window</span><div id="fband"></div>
        <div class="legend" style="margin-top:6px">${FAT.map((f, i) => `<span><i style="background:${FATCOL[i]}"></i>${f}</span>`).join("")}</div></div>
      <div class="grid" style="grid-template-columns:1.2fr 1fr;margin-top:22px;align-items:center">
        <div class="card" data-at="1"><span class="tag">Four-fold cross-validation · macro-F1</span><div id="fbars"></div></div>
        <div data-at="1" style="--d:.6s"><p class="headline">EMG improved from <b>0.388 → 0.496</b>, but <span class="amber">elapsed time alone scores 0.526</span>.</p>
          <p class="lede" style="font-size:22px;margin-top:16px">Only 4 of 13 people are predicted better by EMG than by the clock. Without the time baseline, this would have looked like a success.</p></div>
      </div>`,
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
        {label: "4-channel EMG", value: G.four.macro_f1, color: "#b3f690"},
        {label: "EMG + time", value: G.four_time.macro_f1, color: "#8fd3ff"},
        {label: "Elapsed time only", value: G.elapsed.macro_f1, color: "#ffcf7a"},
        {label: "Majority class", value: G.majority.macro_f1, color: "#6f7b8d", dim: true}], {w: 900, row: 58, label: 240, max: .6});
    },
    show(el, k) { runTicks($("#fbars", el), k >= 1); }});

  // ============================================================== 10 · Device
  register({chapter: "DEVICE", steps: 2, auto: [16, 15], in: {type: "iris", focus: ".video-wrap"},
    notes: [
      "Can this leave the lab? We built our own device: an ESP32-S3 board with a two-channel ADS1292R front end at 2000 samples per second. Here it is live: when the wrist extends or the hand makes a fist, both channels burst on the laptop.",
      "Where to put only two electrodes? We searched all 28 pairs on the UCI data: palmar flexors plus dorsal-radial extensors is best at 89.8%, the worst pair only 77%. The desktop app then guides a recording: placement checklist, signal check, five rounds of four gestures with audio cues, labels written automatically."],
    html: `<p class="eyebrow">Task G · our own hardware</p><h1 class="title">We built a <em>two-channel</em> EMG device</h1>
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

  // ============================================================== 11 · Device result
  register({chapter: "DEVICE", steps: 3, auto: [14, 15, 13], in: {type: "morph"},
    notes: [
      "One group member, left forearm, dry electrodes, five rounds. Leave-one-round-out accuracy: 85.8% on four gestures. Rest and extension are nearly perfect, wrist flexion is the weak one.",
      "Why? The palmar channel had a resting noise of 58.7 microvolts, eighteen times the dorsal channel, plus heartbeat spikes at about 76 beats per minute: a sign of poor dry-electrode contact. Using only the dorsal channel even scores slightly higher, 86.9%.",
      "So on our device the bottleneck is the electrode, not the model. A more complex classifier did not help; better contact, gel electrodes and fixed cables will."],
    html: `<p class="eyebrow">Task G · first real recording · one group member</p><h1 class="title"><span class="num mint" id="s01acc">85.8%</span> on four gestures, <em>dry electrodes</em></h1>
      <div class="grid" style="grid-template-columns:760px 1fr;margin-top:24px;gap:26px;align-items:start">
        <div class="card" data-at="0" data-morph="main"><span class="tag">Leave-one-round-out · 734 windows</span><div id="s01conf"></div></div>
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

  // ============================================================== 12 · Calibration for a new user
  const STRAT = [["A", "Others' model, no calibration", 78.4, 56.0], ["B", "+ rest normalisation", 73.2, 54.7], ["C", "Others + own round", 86.1, 75.0],
    ["D", "Own round only (12 s)", 89.8, 91.6], ["E", "Shared covariance + own means", 90.6, 89.5]];
  register({chapter: "DEVICE", steps: 2, auto: [16, 16], in: {type: "pan"},
    notes: [
      "With one volunteer we cannot measure the device on new people directly. So we used the 35 real UCI users at exactly our two electrode positions. A model trained on everyone else gets 78.4% on a new person. If the new user records one round, about 12 seconds of gestures, accuracy jumps to about 90%.",
      "We also generated nine simulated users from our own recording, clearly marked as simulated and only used to test the pipeline. They tell the same story, even more strongly. Recommendation: with two channels, always calibrate on the new user first."],
    html: `<p class="eyebrow">Task G · a new user puts the device on</p><h1 class="title">12 s of calibration <em>buy 11 points</em></h1>
      <div class="card" style="margin-top:22px" data-at="0"><span class="tag">New-user accuracy · 4 gestures · 2 electrode positions</span><div id="strat"></div>
        <div class="legend" style="margin-top:8px"><span><i style="background:#b3f690"></i>UCI · 35 real people</span><span data-at="1" class="fade"><i style="background:#90a4ae"></i>Simulated users generated from S01 (pipeline check only, not participants)</span></div></div>`,
    setup(el) {
      const W = 1760, H = 560, s = frame($("#strat", el), W, H), y = scale(40, 112, H - 70, 10), gw = W / STRAT.length;
      for (const v of [40, 60, 80, 100]) { svg("line", {x1: 40, x2: W, y1: y(v), y2: y(v), class: "gridline"}, s); svg("text", {x: 0, y: y(v) + 5, class: "tick", text: v + "%"}, s); }
      STRAT.forEach(([key, name, uci, sim], i) => {
        const cx = gw * i + gw / 2 + 20;
        const g1 = svg("g", {}, s);
        svg("rect", {x: cx - 110, y: y(uci), width: 100, height: y(40) - y(uci), rx: 8, fill: i === 3 || i === 4 ? "#b3f690" : i === 0 ? "#ffcf7a" : "#8fd3ff", class: "bar v", style: {"--d": (i * .2) + "s"}}, g1);
        svg("text", {x: cx - 60, y: y(uci) - 12, "text-anchor": "middle", "font-size": 24, "font-weight": 700, class: "dot", style: {"--d": (i * .2 + .6) + "s"}, text: uci.toFixed(1)}, g1);
        const g2 = svg("g", {"data-at": 1, class: "fade"}, s);
        svg("rect", {x: cx + 4, y: y(sim), width: 100, height: y(40) - y(sim), rx: 8, fill: "#90a4ae", "fill-opacity": .45, stroke: "#cfd8dc", "stroke-dasharray": "6 5", "stroke-width": 2, class: "bar v", style: {"--d": (i * .2) + "s"}}, g2);
        svg("text", {x: cx + 54, y: y(sim) - 12, "text-anchor": "middle", "font-size": 20, fill: "#a4b0c1", class: "dot", style: {"--d": (i * .2 + .6) + "s"}, text: sim.toFixed(1)}, g2);
        svg("text", {x: cx - 6, y: H - 38, "text-anchor": "middle", "font-size": 26, "font-weight": 700, text: key, fill: "#e6ebf2"}, s);
        svg("text", {x: cx - 6, y: H - 10, "text-anchor": "middle", "font-size": 17, fill: "#a4b0c1", text: name}, s);
      });
      const ax = gw * 0 + gw / 2 - 40, bx = gw * 3 + gw / 2 - 40;
      drawPath(s, `M${ax},${y(78.4) - 52} C${ax + 300},${y(110)} ${bx - 300},${y(110)} ${bx},${y(89.8) - 52}`, {stroke: "#b3f690", "stroke-width": 3, "stroke-dasharray": ""}, "1.6s", "1.4s");
      svg("text", {x: (ax + bx) / 2, y: y(106), "text-anchor": "middle", "font-size": 28, "font-weight": 700, fill: "#b3f690", class: "dot", style: {"--d": "2.6s"}, text: "+11.4 points with ~12 s of the new user's data"}, s);
    }});

  // ============================================================== 13 · From experiment to product
  register({chapter: "SHIP", steps: 2, auto: [15, 15], in: {type: "wipe"},
    notes: [
      "This is a production-ready ML course, so every model ships. Each saved model has a model card with its hyper-parameters, training users and a SHA-256 checksum; loading refuses a file whose checksum or library version does not match. Four Docker images run batch prediction with input validation, the web lab replays real test users, and 163 automated tests plus pinned dependencies and seed 42 make every number reproducible.",
      "If deployed, we would monitor four things: latency, about half a millisecond per window for the force model; drift, where the rest segment of every new recording is compared with 50 training recordings and six channels beyond three standard deviations raise an alert; the share of 'unknown' gesture answers per user; and on our device, lead-off, bad frames, link CRC errors and the resting noise of each channel."],
    html: `<p class="eyebrow">Production ready</p><h1 class="title">From experiment <em>to product</em></h1>
      <div class="grid" style="grid-template-columns:repeat(4,1fr);margin-top:34px">
        ${[["Model card", "SHA-256 · hyper-parameters · training users. Loading refuses a mismatched file or library version.", "mint"],
           ["Docker batch inference", "4 images: gestures, force, two-day change, fatigue. Input validation, per-window CSV, summary.json.", "sky"],
           ["Interactive web lab", "Replays real test users; training and development views; this presentation runs on the same data.", "lav"],
           ["Reproducible", "163 automated tests · pinned dependencies · seed 42 · one command per figure.", "amber"]].map((c, i) => `
          <div class="card" data-at="0" data-morph="c${i}" style="--d:${i * .18}s;min-height:300px"><span class="tag ${c[2]}">0${i + 1}</span><h3>${c[0]}</h3><p>${c[1]}</p></div>`).join("")}
      </div>
      <div class="card glow" data-at="1" data-morph="c4" style="margin-top:28px"><span class="tag mint">If deployed, monitor</span>
        <div class="grid" style="grid-template-columns:repeat(4,1fr);gap:22px;margin-top:8px">
          ${[["Latency", "≈ 0.5 ms", "per window (force model)"], ["Input drift", "≥ 6 ch > 3 SD", "rest segment vs 50 training recordings"],
             ["Gesture 'unknown' rate", "per user", "rising rate = user far from training data"], ["Device health", "lead-off · CRC", "bad frames · resting noise per channel"]].map((m, i) => `
            <div data-at="1" style="--d:${.2 + i * .15}s"><p class="kicker">${m[0]}</p><div style="font-size:40px;font-weight:700;letter-spacing:-.03em;margin:6px 0" class="mint">${m[1]}</div><p style="font-size:20px">${m[2]}</p></div>`).join("")}
        </div></div>`});

  // ============================================================== 14 · Objectives
  const OBJ = [["O1", "Recognise 6 gestures on unseen users", "macro-F1 0.773 vs 0.049 majority", "done"],
    ["O2", "Estimate finger force on unseen users", "beats the mean baseline for 9 / 9 users; 3-level and two-day change also beat baselines", "done"],
    ["O3", "Predict self-rated fatigue", "beats majority class (0.496 vs 0.215) but not elapsed time (0.526)", "partial"],
    ["O4", "Measure the effect of channels and training size", "4 of 8 channels keep most signal; 1 → 4 users lifts gesture F1 0.56 → 0.79", "done"],
    ["O5", "Deliver a reproducible, deployable pipeline", "163 tests · 4 Docker images · model cards · web lab", "done"],
    ["O6", "Validate on our own two-channel device", "85.8% for one volunteer; cross-user evidence from UCI and simulation", "partial"]];
  register({chapter: "WRAP-UP", steps: 1, auto: [16], in: {type: "morph"},
    notes: ["Against the objectives we set in the proposal: four are fully met, two partially. Fatigue does not beat the time baseline, and the device has one real volunteer so far; both are stated as limits rather than hidden."],
    html: `<p class="eyebrow">Did we deliver?</p><h1 class="title">Objectives: <em>4 met</em>, 2 partial</h1>
      <div class="grid" style="gap:14px;margin-top:30px">
        ${OBJ.map((o, i) => `<div class="card" data-at="0" data-morph="c${i}" style="--d:${i * .22}s;padding:22px 30px;display:grid;grid-template-columns:80px 1fr 1.3fr 150px;gap:24px;align-items:center">
          <span style="font:700 30px Georgia" class="${o[3] === "done" ? "mint" : "amber"}">${o[0]}</span>
          <b style="font-size:25px">${o[1]}</b><span style="font-size:21px;color:#c3cbd7">${o[2]}</span>
          <span class="pill" style="justify-content:center;${o[3] === "done" ? "color:#d7f8ca;border-color:#5e8a55" : "color:#ffe3b0;border-color:#a8854a"}">${o[3] === "done" ? "✓ met" : "◐ partial"}</span></div>`).join("")}
      </div>`});

  // ============================================================== 15 · Takeaways
  register({chapter: "WRAP-UP", steps: 3, auto: [12, 12, 12], in: {type: "glide"},
    notes: [
      "Three lessons. First, the bottleneck is people, not models: classifiers differ by 0.02, users by tens of points.",
      "Second, calibration is cheap and effective: four seconds of rest for force, twelve seconds of gestures for a two-channel device.",
      "Third, the baseline changes the conclusion: without the elapsed-time baseline our fatigue model would have looked like a success."],
    html: `<p class="eyebrow">What we learned</p><h1 class="title">Three lessons</h1>
      <div class="points roomy">
        <div class="point" data-at="0"><span class="n">1</span><div><h3>The person matters more than the model</h3><p>Classifiers differ by about 0.02 macro-F1; users differ by tens of points. More people beat more tuning.</p></div></div>
        <div class="point" data-at="1"><span class="n">2</span><div><h3>Calibration is cheap and effective</h3><p>4 s of rest made force estimation beat the baseline for 9 / 9 users; 12 s of gestures lift two-channel accuracy from 78% to 90%.</p></div></div>
        <div class="point" data-at="2"><span class="n">3</span><div><h3>Pick the right baseline</h3><p>Against "majority class" fatigue looked solved; against "elapsed time" it is not. We report the negative result.</p></div></div>
      </div>`});

  // ============================================================== 16 · Recommendations & limits
  register({chapter: "WRAP-UP", steps: 2, auto: [14, 13], in: {type: "pan"},
    notes: [
      "Recommendations: calibrate every session, pair the gesture interface with rejection, treat force as a coarse indicator, and do not ship a fatigue feature until it beats the clock.",
      "Limits: small test groups, healthy adults only, offline evaluation, and one volunteer on our device. Next we want ten new volunteers with gel electrodes, recorded on two different days."],
    html: `<p class="eyebrow">So what?</p><h1 class="title">Recommendations <em>& limits</em></h1>
      <div class="grid" style="grid-template-columns:1fr 1fr;margin-top:34px;gap:26px">
        <div class="card" data-at="0" style="min-height:560px"><span class="tag mint">Recommendations</span>
          <div class="list" style="margin-top:16px">${["Calibrate every session: rest for force, one gesture round for two channels", "Pair gesture control with \"unknown\" rejection", "Use force as a coarse indicator, not a dynamometer", "No fatigue feature until EMG beats elapsed time"].map((t, i) => `<p style="font-size:22px;margin:0;--d:${i * .15}s" data-at="0">→ ${t}</p>`).join("")}</div></div>
        <div class="card" data-at="1" style="min-height:560px"><span class="tag amber">Limits & next steps</span>
          <div class="list" style="margin-top:16px">${["Test groups of 7–13 people; healthy adults only", "Offline evaluation; no clinical claims", "Device: one volunteer, dry electrodes", "Next: 10+ new volunteers, gel electrodes, two sessions on different days"].map(t => `<p style="font-size:22px;margin:0">→ ${t}</p>`).join("")}</div></div>
      </div>`});

  // ============================================================== 17 · Thanks
  register({chapter: "WRAP-UP", steps: 1, auto: [12], in: {type: "pullback"},
    notes: ["Everything is reproducible from our public repository: code, 163 tests, Docker images, the interactive web lab and pretrained models. Thank you, we are happy to take questions."],
    html: `<canvas id="titleWave" width="1920" height="300"></canvas>
      <div style="margin-top:110px">
        <p class="eyebrow" data-at="0">Thank you</p>
        <h1 class="title" style="font-size:110px" data-at="0">Questions?</h1>
        <div class="grid" style="grid-template-columns:repeat(3,auto);justify-content:start;gap:16px;margin-top:30px;--d:.3s" data-at="0">
          <span class="pill">Code <b>github.com/miemiess/ML_GruopWork</b></span>
          <span class="pill">Web lab <b>miemiess.github.io/ML_GruopWork</b></span>
          <span class="pill"><b>163</b> tests · <b>4</b> Docker images · models on Google Drive</span>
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
