"use strict";
// EMGInsight presentation engine: scenes on a 1920x1080 stage, one key press = one step.
// Keys: → / Space / PageDown next · ← / PageUp back · Home / End · F fullscreen · N notes · A autoplay
// Transitions between neighbouring scenes are chosen per scene (`in:` in present-deck.js), reversed when going back.
//       ` or C console (jump + debug) · H help
// URL: present.html#scene.step jumps to a step; ?still shows every animation in its final state (for PDF export).
(() => {
  const STILL = /[?&]still\b/.test(location.search) || matchMedia("(prefers-reduced-motion: reduce)").matches;
  const SVG = "http://www.w3.org/2000/svg";
  const scenes = [];
  let index = -1, step = 0, autoTimer = null, started = null, lastKey = "—";
  const errors = [];
  addEventListener("error", e => { errors.push(`${e.message} (${(e.filename || "").split("/").pop()}:${e.lineno})`); setTimeout(refreshConsole); });

  // ------------------------------------------------------------------ helpers for the deck
  const h = {
    STILL,
    loops: 0,
    $: (sel, root = document) => root.querySelector(sel),
    $$: (sel, root = document) => [...root.querySelectorAll(sel)],
    svg(tag, attrs = {}, parent) {
      const node = document.createElementNS(SVG, tag);
      for (const [k, v] of Object.entries(attrs)) {
        if (k === "text") node.textContent = v;
        else if (k === "style" && typeof v === "object") for (const [sk, sv] of Object.entries(v)) node.style.setProperty(sk, sv);
        else node.setAttribute(k, v);
      }
      if (parent) parent.appendChild(node);
      return node;
    },
    scale: (d0, d1, r0, r1) => v => r0 + (v - d0) / (d1 - d0 || 1) * (r1 - r0),
    path: pts => pts.map((p, i) => (i ? "L" : "M") + p[0].toFixed(1) + "," + p[1].toFixed(1)).join(""),
    // a path that draws itself: sets --len from its real length
    drawPath(parent, d, attrs = {}, t = "2.2s", delay = "0s") {
      const p = h.svg("path", {d, fill: "none", class: "draw", ...attrs}, parent);
      requestAnimationFrame(() => {
        const len = p.getTotalLength ? Math.ceil(p.getTotalLength()) + 2 : 3000;
        p.style.setProperty("--len", len); p.style.setProperty("--t", t); p.style.setProperty("--d", delay);
      });
      return p;
    },
    // count a number up to its value
    tick(el, to, {digits = 1, suffix = "", dur = 1400, from = 0} = {}) {
      if (!el) return;
      const fmt = v => v.toLocaleString("en-US", {minimumFractionDigits: digits, maximumFractionDigits: digits}) + suffix;
      if (el.dataset.done === String(to)) return;      // already counted up: later steps must not replay it
      el.dataset.done = String(to);
      if (STILL || h.instant) { el.textContent = fmt(to); return; }
      const t0 = performance.now();
      const run = now => {
        const k = Math.max(0, Math.min(1, (now - t0) / dur)), e = 1 - Math.pow(1 - k, 3);   // rAF time can precede t0
        el.textContent = fmt(from + (to - from) * e);
        if (k < 1) el._raf = requestAnimationFrame(run);
      };
      cancelAnimationFrame(el._raf); el._raf = requestAnimationFrame(run);
    },
    untick(el) { if (!el) return; cancelAnimationFrame(el._raf); el.textContent = ""; delete el.dataset.done; },
    loop(fn) {               // rAF loop owned by the active scene
      let id, last = performance.now(), alive = true;
      h.loops++;
      const run = now => { fn(now, now - last); last = now; id = requestAnimationFrame(run); };
      id = requestAnimationFrame(run);
      return () => { cancelAnimationFrame(id); if (alive) { alive = false; h.loops--; } };
    },
    instant: false,
    fxLog: [],
  };

  // ------------------------------------------------------------------ stage
  const stage = document.getElementById("stage");
  let scaleNow = 1;
  function fit() {
    scaleNow = Math.min(innerWidth / 1920, innerHeight / 1080);
    stage.style.transform = `translate(-50%,-50%) scale(${scaleNow})`;
    stage.style.transformOrigin = "50% 50%";
  }
  addEventListener("resize", fit); fit();
  if (STILL) document.documentElement.classList.add("still");

  // ambient light behind every scene; it drifts to a new place per chapter, so chapters flow into each other
  const ambient = document.createElement("div");
  ambient.id = "ambient";
  ambient.innerHTML = "<i class='a'></i><i class='b'></i>";
  stage.prepend(ambient);
  const AMBIENT = [[1250, -380, -520, 520], [900, -300, -300, 600], [1400, -200, -600, 380], [700, -420, -200, 640],
    [1200, 120, -500, -200], [1500, -300, 0, 560], [400, -380, -600, 300], [1100, -250, -350, 620]];

  const chrome = document.getElementById("chrome");
  chrome.innerHTML = `<div id="brand"><b>∿</b> EMGInsight</div><div id="chapter"></div>
    <div id="progress"><i></i></div><div id="counter"></div><div id="auto">● AUTOPLAY</div>`;
  const notes = document.createElement("aside"); notes.id = "notes"; document.body.appendChild(notes);
  const help = document.createElement("aside"); help.id = "help"; document.body.appendChild(help);
  help.innerHTML = "→ / Space / PageDown&nbsp; next<br>← / PageUp&nbsp; back<br>Home / End&nbsp; first / last<br>F&nbsp; fullscreen<br>N&nbsp; speaker notes<br>A&nbsp; autoplay (for recording)<br>` / C&nbsp; console: jump + debug<br>H&nbsp; this help";

  // ------------------------------------------------------------------ deck API
  function register(def) { scenes.push(def); }

  function build() {
    const chapters = [...new Set(scenes.map(s => s.chapter))];
    h.$("#chapter").innerHTML = chapters.map(c => `<span data-c="${c}">${c}</span>`).join("");
    h.chapters = chapters;
    for (const s of scenes) {
      s.el = document.createElement("section");
      s.el.className = "scene " + (s.className || "");
      s.el.innerHTML = s.html;
      stage.appendChild(s.el);
      s.setup && s.setup(s.el, h);
      const h1 = h.$("h1", s.el);
      s.title = (h1 ? h1.innerHTML.replace(/<br\s*\/?>/g, " ").replace(/<[^>]+>/g, "") : s.chapter).replace(/\s+/g, " ").trim();
    }
    const total = scenes.reduce((n, s) => n + s.steps, 0);
    scenes.forEach((s, i) => { s.offset = scenes.slice(0, i).reduce((n, x) => n + x.steps, 0); });
    h.total = total;
  }

  // Reveal a scene's content up to step k. "instant" only switches off the transitions of the scene's
  // children, never the scene's own cross-fade, so a jump still glides into place.
  function apply(s, k, instant) {
    h.instant = instant;
    if (instant) s.el.classList.add("instant");
    for (const node of h.$$("[data-at]", s.el)) node.classList.toggle("in", Number(node.dataset.at) <= k);
    for (const node of h.$$("[data-dim-at]", s.el)) node.classList.toggle("dimmed", Number(node.dataset.dimAt) <= k);
    s.show && s.show(s.el, k, h, instant);
    if (instant) { void s.el.offsetWidth; requestAnimationFrame(() => requestAnimationFrame(() => s.el.classList.remove("instant"))); }
    h.instant = false;
  }

  // ------------------------------------------------------------------ scene transitions
  // Each scene may declare `in: {type, ...}` = how it enters from the previous scene. Going back plays the
  // same transition in reverse. Types follow the layout relation between the two scenes:
  //   glide     vertical cross-fade (default)          pan       camera pans sideways inside a chapter
  //   morph     cards with the same data-morph key fly and reshape into their counterpart (container transform)
  //   dive      zoom into an element of the old scene (in.from = selector in the old scene)
  //   pullback  camera pulls back                      wipe      a chapter band sweeps across with the chapter name
  //   iris      the new scene opens as a circle from in.focus (selector in the new scene)
  const fx = document.createElement("div");
  fx.id = "fx";
  stage.appendChild(fx);
  const EASE = "cubic-bezier(.65,0,.35,1)", OUT = "cubic-bezier(.2,.8,.2,1)", IN = "cubic-bezier(.55,0,.75,.2)";
  let fxRun = null;

  function stageBox(el, dy = 0) {
    const r = el.getBoundingClientRect(), b = stage.getBoundingClientRect();
    return {x: (r.left - b.left) / scaleNow, y: (r.top - b.top) / scaleNow - dy, w: r.width / scaleNow, h: r.height / scaleNow};
  }
  const centre = el => { const r = stageBox(el); return {x: r.x + r.w / 2, y: r.y + r.h / 2}; };
  // an element waiting for its data-at reveal sits 26px lower; measure where it will land
  const pending = el => (el.matches("[data-at]:not(.in):not(.fade)") ? 26 : 0);

  function runFx(type, cfg, O, N, forward, chapter, k = 0, oldK = 0) {
    const A = [], ghosts = [], d = forward ? 1 : -1;
    const anim = (el, frames, opts) => { const a = el.animate(frames, {fill: "both", ...opts}); A.push(a); return a; };
    let reveal = 300;

    // both scenes leave CSS transitions to the Web Animations below
    O.style.transition = N.style.transition = "none";
    O.style.visibility = "visible";
    let pairs = [];
    if (type === "morph") {                    // measure in final layout before anything moves
      N.style.visibility = "visible"; N.style.transform = "none"; N.style.opacity = "0";
      const olds = new Map(h.$$("[data-morph]", O).map(e => [e.dataset.morph, e]));
      // only pair cards that are on screen on both sides: a card waiting for a later step must not fly in early
      const shown = (el, at) => { const a = el.closest("[data-at]"); return !a || Number(a.dataset.at) <= at; };
      pairs = h.$$("[data-morph]", N).filter(e => olds.has(e.dataset.morph) && shown(e, k) && shown(olds.get(e.dataset.morph), oldK))
        .map(e => ({o: olds.get(e.dataset.morph), n: e, a: stageBox(olds.get(e.dataset.morph)), b: stageBox(e, pending(e))}));
    }
    O.classList.remove("active"); O.classList.toggle("past", forward);
    N.classList.remove("past"); N.classList.add("active");
    N.style.visibility = "visible"; N.style.transform = "none"; N.style.opacity = "1";

    if (type === "pan") {
      anim(O, [{transform: "translateX(0)", opacity: 1}, {transform: `translateX(${-240 * d}px)`, opacity: 0}], {duration: 650, easing: "cubic-bezier(.4,0,.2,1)"});
      anim(N, [{transform: `translateX(${240 * d}px)`, opacity: 0}, {transform: "translateX(0)", opacity: 1}], {duration: 900, delay: 100, easing: OUT});
      reveal = 260;
    } else if (type === "dive" || type === "pullback") {
      const zoomIn = (type === "dive") === forward;          // a dive played backwards is a pull-back
      const target = forward ? O : N, sel = cfg.from && h.$(cfg.from, target);
      const p = sel ? centre(sel) : {x: 960, y: 540};
      const near = 1.75, far = .84;
      if (zoomIn) {
        O.style.transformOrigin = `${p.x}px ${p.y}px`;
        anim(O, [{transform: "scale(1)", opacity: 1}, {transform: `scale(${near})`, opacity: 0}], {duration: 750, easing: IN});
        anim(N, [{transform: `scale(${far})`, opacity: 0}, {transform: "scale(1)", opacity: 1}], {duration: 900, delay: 260, easing: OUT});
      } else {
        N.style.transformOrigin = `${p.x}px ${p.y}px`;
        anim(O, [{transform: "scale(1)", opacity: 1}, {transform: `scale(${far})`, opacity: 0}], {duration: 650, easing: IN});
        anim(N, [{transform: `scale(${near})`, opacity: 0}, {transform: "scale(1)", opacity: 1}], {duration: 950, delay: 180, easing: OUT});
      }
      reveal = 520;
    } else if (type === "wipe") {
      const n = h.chapters.indexOf(chapter) + 1;
      const band = document.createElement("div");
      band.className = "wipe-band";
      band.innerHTML = `<small>${String(n).padStart(2, "0")} / ${String(h.chapters.length).padStart(2, "0")}</small><b>${chapter}</b>`;
      fx.appendChild(band); ghosts.push(band);
      const T = 1300, S = .42;                                // swap scenes while the band covers the stage
      anim(band, [{transform: `translateX(${-102 * d}%)`, easing: "cubic-bezier(.7,0,.3,1)"}, {transform: "translateX(0)", offset: S},
        {transform: "translateX(0)", offset: S + .14, easing: "cubic-bezier(.7,0,.3,1)"}, {transform: `translateX(${102 * d}%)`}], {duration: T, easing: "linear"});
      anim(h.$("b", band), [{transform: `translateX(${160 * d}px)`, opacity: 0}, {transform: `translateX(${160 * d}px)`, opacity: 0, offset: .2},
        {transform: "translateX(0)", opacity: 1, offset: S + .02}, {transform: "translateX(0)", opacity: 1, offset: S + .14}, {transform: `translateX(${-160 * d}px)`, opacity: 0}],
        {duration: T, easing: "cubic-bezier(.3,0,.2,1)"});
      anim(O, [{opacity: 1}, {opacity: 1, offset: S}, {opacity: 0, offset: S + .001}, {opacity: 0}], {duration: T});
      anim(N, [{opacity: 0, transform: `translateX(${90 * d}px)`}, {opacity: 0, transform: `translateX(${90 * d}px)`, offset: S},
        {opacity: 1, transform: `translateX(${90 * d}px)`, offset: S + .001, easing: OUT}, {opacity: 1, transform: "translateX(0)"}], {duration: T});
      reveal = 760;
    } else if (type === "iris") {
      const opening = forward, top = opening ? N : O;        // the later scene is on top in the stage
      const sel = cfg.focus && h.$(cfg.focus, top);
      const p = sel ? centre(sel) : {x: 960, y: 540}, R = 2300;
      const small = `circle(0px at ${p.x}px ${p.y}px)`, big = `circle(${R}px at ${p.x}px ${p.y}px)`;
      anim(top, [{clipPath: opening ? small : big}, {clipPath: opening ? big : small}], {duration: 1050, easing: EASE});
      const under = opening ? O : N;
      anim(under, opening ? [{transform: "scale(1)", opacity: 1}, {transform: "scale(.95)", opacity: .2}]
        : [{transform: "scale(.95)", opacity: .2}, {transform: "scale(1)", opacity: 1}], {duration: 1050, easing: EASE});
      const ring = document.createElement("div");
      ring.className = "iris-ring"; ring.style.left = p.x + "px"; ring.style.top = p.y + "px";
      fx.appendChild(ring); ghosts.push(ring);
      anim(ring, [{width: (opening ? 0 : 2 * R) + "px", height: (opening ? 0 : 2 * R) + "px", opacity: 1},
        {width: (opening ? 2 * R : 0) + "px", height: (opening ? 2 * R : 0) + "px", opacity: .15}], {duration: 1050, easing: EASE});
      reveal = 420;
    } else if (type === "morph") {
      anim(O, [{opacity: 1}, {opacity: 0}], {duration: 320, easing: "ease-out"});
      anim(N, [{opacity: 0}, {opacity: 1}], {duration: 560, delay: 240, easing: OUT});
      for (const {o, n, a, b} of pairs) {
        const cs = getComputedStyle(o);
        const g = document.createElement("div");
        g.className = "morph-ghost";
        g.style.background = cs.backgroundImage !== "none" ? cs.backgroundImage : cs.backgroundColor;
        g.style.border = `1px solid ${cs.borderTopColor}`;
        fx.appendChild(g); ghosts.push(g);
        const rB = getComputedStyle(n).borderTopLeftRadius;
        anim(g, [{left: a.x + "px", top: a.y + "px", width: a.w + "px", height: a.h + "px", borderRadius: cs.borderTopLeftRadius, opacity: 1},
          {left: b.x + "px", top: b.y + "px", width: b.w + "px", height: b.h + "px", borderRadius: rB, opacity: 1, offset: .78},
          {left: b.x + "px", top: b.y + "px", width: b.w + "px", height: b.h + "px", borderRadius: rB, opacity: 0}], {duration: 1000, easing: EASE});
        anim(o, [{opacity: 0}, {opacity: 0}], {duration: 1});
        anim(n, [{opacity: 0}, {opacity: 0, offset: .72}, {opacity: 1}], {duration: 1000});
      }
      reveal = 430;
    }

    h.fxLog.push(`${index + 1}→${scenes.findIndex(x => x.el === N) + 1} ${type}${type === "morph" ? ` (${pairs.length} pairs)` : ""}`);
    const run = {ended: false};
    run.finish = () => {
      if (run.ended) return;
      run.ended = true;
      for (const a of A) { try { a.cancel(); } catch (e) { /* already gone */ } }
      ghosts.forEach(g => g.remove());
      for (const el of [O, N]) for (const p of ["visibility", "opacity", "transform", "clipPath", "transformOrigin"]) el.style[p] = "";
      void O.offsetWidth;
      O.style.transition = N.style.transition = "";
      if (fxRun === run) fxRun = null;
    };
    Promise.all(A.map(a => a.finished)).then(run.finish, () => {});
    fxRun = run;
    return reveal;
  }

  let revealTimer = null;
  // instant: content shows its final state at once · jump: not a neighbour move, use the plain glide
  function go(i, k, {instant = false, jump = false} = {}) {
    i = Math.max(0, Math.min(scenes.length - 1, i));
    const s = scenes[i];
    k = Math.max(0, Math.min(s.steps - 1, k));
    clearTimeout(revealTimer);
    fxRun && fxRun.finish();
    if (i !== index) {
      const forward = i > index, old = scenes[index];
      const boundary = old && (forward ? s : old);              // the later scene describes this boundary
      const type = !old || STILL ? "none" : jump || Math.abs(i - index) !== 1 ? "glide" : (boundary.in?.type || "glide");
      if (old) { old.stop && old.stop(); old.stop = null; old.leave && old.leave(old.el, h); }
      s.el.style.transition = "none";
      apply(s, -1, true);
      let delay = 260;
      if (type === "glide" || type === "none") {
        if (old) { old.el.classList.remove("active"); old.el.classList.toggle("past", forward); }
        s.el.classList.toggle("past", !forward && !!old);        // arrive from the side we are moving towards
        void s.el.offsetWidth;
        s.el.style.transition = "";
        s.el.classList.remove("past");
        s.el.classList.add("active");
      } else {
        delay = runFx(type, boundary.in || {}, old.el, s.el, forward, s.chapter, k, step);
      }
      index = i;
      s.enter && (s.stop = s.enter(s.el, h) || null);
      revealTimer = setTimeout(() => apply(s, k, instant || STILL), instant || STILL ? 0 : delay);
      const pos = AMBIENT[h.chapters.indexOf(s.chapter) % AMBIENT.length];
      ambient.style.setProperty("--ax", pos[0] + "px"); ambient.style.setProperty("--ay", pos[1] + "px");
      ambient.style.setProperty("--bx", pos[2] + "px"); ambient.style.setProperty("--by", pos[3] + "px");
    } else {
      apply(s, k, instant || STILL || k < step);
    }
    step = k;
    const flat = s.offset + k + 1;
    h.$("#progress i").style.width = (flat / h.total * 100) + "%";
    h.$("#counter").textContent = `${String(flat).padStart(2, "0")} / ${h.total}`;
    h.$$("#chapter span").forEach(e => e.classList.toggle("on", e.dataset.c === s.chapter));
    history.replaceState(null, "", location.pathname + location.search + `#${i + 1}.${k + 1}`);
    renderNotes(); refreshConsole();
  }

  const next = () => (step < scenes[index].steps - 1 ? go(index, step + 1) : index < scenes.length - 1 && go(index + 1, 0));
  const prev = () => (step > 0 ? go(index, step - 1) : index > 0 && go(index - 1, scenes[index - 1].steps - 1, {instant: true}));
  const flatTo = n => { const s = scenes.findLast(x => x.offset < n) || scenes[0]; go(scenes.indexOf(s), n - s.offset - 1, {instant: true, jump: true}); };
  const replay = () => {                                   // re-run the current step's animation
    const s = scenes[index], k = step;
    apply(s, k - 1, true);
    clearTimeout(revealTimer); revealTimer = setTimeout(() => apply(s, k, false), 60);
  };
  const clock = secs => `${String(Math.floor(secs / 60)).padStart(2, "0")}:${String(Math.round(secs % 60)).padStart(2, "0")}`;
  const autoSecs = (s, k) => (s.auto && (s.auto[k] ?? s.auto.at(-1))) || 9;

  function renderNotes() {
    if (index < 0) return;
    const s = scenes[index];
    const elapsed = started ? (Date.now() - started) / 1000 : 0;
    const text = (s.notes || [])[step] || (s.notes || []).join(" ");
    notes.innerHTML = `<header><span>SCENE ${index + 1} · STEP ${step + 1}/${s.steps} · ${s.chapter}</span><span>${clock(elapsed)} elapsed · target 10:00</span></header>${text}`;
  }
  setInterval(() => { notes.classList.contains("on") && renderNotes(); }, 1000);

  function toggleAuto() {
    if (autoTimer) { clearTimeout(autoTimer); autoTimer = null; h.$("#auto").classList.remove("on"); refreshConsole(); return; }
    h.$("#auto").classList.add("on");
    const tickAuto = () => {
      const s = scenes[index];
      autoTimer = setTimeout(() => {
        if (index === scenes.length - 1 && step === s.steps - 1) return toggleAuto();
        next(); tickAuto();
      }, autoSecs(s, step) * 1000);
    };
    tickAuto(); refreshConsole();
  }

  // ------------------------------------------------------------------ console (jump + debug)
  const con = document.createElement("aside");
  con.id = "console";
  con.innerHTML = `
    <header><b>∿ CONSOLE</b><span class="k">\` / C to close</span></header>
    <section class="pos"><div id="cPos"></div><div id="cTime"></div></section>
    <section class="ctl">
      <button data-a="first" title="First step (Home)">⏮</button><button data-a="prev" title="Back (←)">◀</button>
      <button data-a="next" title="Next (→)">▶</button><button data-a="last" title="Last step (End)">⏭</button>
      <button data-a="replay" title="Replay this step's animation">⟲ replay</button>
      <button data-a="auto" title="Autoplay (A)">⏯ auto</button>
      <button data-a="notes" title="Speaker notes (N)">✎ notes</button>
      <button data-a="full" title="Fullscreen (F)">⛶</button>
    </section>
    <section class="jump"><input id="cJump" placeholder="jump: 17 · 7.3 · gesture" autocomplete="off" spellcheck="false"><button data-a="jump">go</button></section>
    <section id="cList"></section>
    <section class="dbg"><h4>DEBUG</h4><div id="cDbg"></div>
      <div class="ctl"><button data-a="overflow">check overflow</button><button data-a="still">still mode</button><button data-a="copy">copy link</button><a class="lablink" href="index.html">open web lab ↗</a></div>
      <div id="cOut"></div></section>`;
  document.body.appendChild(con);

  function buildList() {
    h.$("#cList", con).innerHTML = scenes.map((s, i) => `
      <div class="row" data-i="${i}"><div class="t" data-i="${i}" data-k="0"><span>${String(i + 1).padStart(2, "0")}</span><em>${s.chapter}</em>${s.title}</div>
        <div class="steps">${Array.from({length: s.steps}, (_, k) => `<button data-i="${i}" data-k="${k}" title="${s.offset + k + 1} / ${h.total} · ${autoSecs(s, k)} s">${k + 1}</button>`).join("")}</div></div>`).join("");
  }

  let fps = 0, frames = 0, fpsAt = performance.now();
  (function meter(now) {
    frames++;
    if (now - fpsAt > 1000) { fps = Math.round(frames * 1000 / (now - fpsAt)); frames = 0; fpsAt = now; if (con.classList.contains("on")) refreshConsole(); }
    requestAnimationFrame(meter);
  })(performance.now());

  function refreshConsole() {
    if (!con.classList.contains("on") || index < 0) return;
    const s = scenes[index], flat = s.offset + step + 1;
    let left = 0;
    scenes.forEach((x, i) => { for (let k = 0; k < x.steps; k++) if (x.offset + k + 1 > flat) left += autoSecs(x, k); });
    const elapsed = started ? (Date.now() - started) / 1000 : 0;
    h.$("#cPos", con).innerHTML = `<b>${flat} / ${h.total}</b> · scene ${index + 1} · step ${step + 1}/${s.steps} · <span class="mint">${s.chapter}</span><br><small>${s.title}</small>`;
    h.$("#cTime", con).innerHTML = `elapsed <b>${clock(elapsed)}</b> · planned remaining <b>${clock(left)}</b> · this step ${autoSecs(s, step)} s`;
    h.$$("#cList .row", con).forEach((r, i) => r.classList.toggle("cur", i === index));
    h.$$("#cList .steps button", con).forEach(b => b.classList.toggle("cur", +b.dataset.i === index && +b.dataset.k === step));
    const data = {trainingData: !!window.trainingData, forceData: !!window.forceData, fullFatigue: !!window.fullFatigue, EMG_SESSION: !!window.EMG_SESSION};
    h.$("#cDbg", con).innerHTML = [
      `fps <b class="${fps < 40 ? "rose" : "mint"}">${fps}</b> · rAF loops <b>${h.loops}</b> · scale <b>${scaleNow.toFixed(3)}</b> · window ${innerWidth}×${innerHeight}`,
      `autoplay <b>${autoTimer ? "on" : "off"}</b> · still <b>${STILL ? "on" : "off"}</b> · last key <b>${lastKey}</b>`,
      `data ${Object.entries(data).map(([k, ok]) => `<span class="${ok ? "mint" : "rose"}">${ok ? "✓" : "✗"} ${k}</span>`).join(" ")}`,
      `hash <code>${location.hash}</code>`,
      (() => {
        const run = document.getAnimations().filter(a => a.playState === "running");
        return `scene opacity <b>${(+getComputedStyle(s.el).opacity).toFixed(2)}</b> · running transitions <b>${run.length}</b>` +
          (run.length ? ` <small>(${run.slice(0, 2).map(a => `${a.transitionProperty || a.animationName || "anim"} ${Math.round(a.currentTime)} ms`).join(", ")})</small>` : "");
      })(),
      errors.length ? `<span class="rose">errors (${errors.length}):</span><br>${errors.slice(-4).map(e => `<code class="rose">${e}</code>`).join("<br>")}` : `errors <b class="mint">none</b>`,
    ].join("<br>");
    const cur = h.$("#cList .row.cur", con);
    if (cur && !con.matches(":hover")) cur.scrollIntoView({block: "nearest"});
  }

  function checkOverflow() {
    const s = scenes[index], box = stage.getBoundingClientRect(), bad = [];
    h.$$("*", s.el).forEach(n => n.classList.remove("overflowing"));
    for (const n of h.$$("*", s.el)) {
      const r = n.getBoundingClientRect();
      if (!r.width || !r.height || getComputedStyle(n).visibility === "hidden") continue;
      if (r.right > box.right + 2 || r.bottom > box.bottom - 70 * scaleNow || r.left < box.left - 2) { n.classList.add("overflowing"); bad.push(n); }
    }
    const top = bad.filter(n => !bad.includes(n.parentElement));
    h.$("#cOut", con).innerHTML = top.length
      ? `<span class="rose">${top.length} element(s) leave the safe area (outlined in red):</span><br>` + top.slice(0, 6).map(n => `<code>${n.tagName.toLowerCase()}${n.className && typeof n.className === "string" ? "." + n.className.split(" ").join(".") : ""}</code>`).join("<br>")
      : `<span class="mint">no overflow on this scene</span>`;
    setTimeout(() => h.$$(".overflowing", s.el).forEach(n => n.classList.remove("overflowing")), 4000);
  }

  function jumpTo(q) {
    q = q.trim().toLowerCase();
    if (!q) return;
    let m;
    if ((m = q.match(/^(\d+)\.(\d+)$/))) return go(+m[1] - 1, +m[2] - 1, {instant: true, jump: true});
    if ((m = q.match(/^\d+$/))) return flatTo(Math.min(h.total, Math.max(1, +q)));
    const i = scenes.findIndex(s => s.chapter.toLowerCase().startsWith(q) || s.title.toLowerCase().includes(q));
    if (i >= 0) go(i, 0, {instant: true, jump: true});
  }

  con.addEventListener("click", e => {
    const b = e.target.closest("[data-a],[data-i]");
    if (!b) return;
    if (b.dataset.i !== undefined && b.dataset.a === undefined) return go(+b.dataset.i, +(b.dataset.k || 0), {instant: true, jump: true});
    ({first: () => go(0, 0, {instant: true, jump: true}), prev, next, last: () => go(scenes.length - 1, scenes.at(-1).steps - 1, {instant: true, jump: true}),
      replay, auto: toggleAuto, notes: () => { notes.classList.toggle("on"); renderNotes(); },
      full: () => (document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen()),
      jump: () => jumpTo(h.$("#cJump", con).value), overflow: checkOverflow,
      still: () => window.open(location.pathname + "?still" + location.hash, "_blank"),
      copy: () => navigator.clipboard?.writeText(location.href).then(() => { h.$("#cOut", con).innerHTML = '<span class="mint">link copied</span>'; }),
    })[b.dataset.a]?.();
  });
  h.$("#cJump", con).addEventListener("keydown", e => {
    if (e.key === "Enter") { jumpTo(e.target.value); e.target.select(); }
    if (e.key === "Escape") e.target.blur();
    e.stopPropagation();                                   // typing must not drive the slides
  });
  const toggleConsole = () => {
    con.classList.toggle("on");
    if (con.classList.contains("on")) { refreshConsole(); setTimeout(() => h.$("#cJump", con).focus(), 50); }
  };

  // ------------------------------------------------------------------ keys
  addEventListener("keydown", e => {
    if (e.ctrlKey || e.metaKey || e.altKey || e.target.closest?.("input")) return;
    started ??= Date.now();
    const k = e.key;
    lastKey = k === " " ? "Space" : k;
    if (["ArrowRight", " ", "PageDown", "Enter", "ArrowDown"].includes(k)) { e.preventDefault(); next(); }
    else if (["ArrowLeft", "PageUp", "Backspace", "ArrowUp"].includes(k)) { e.preventDefault(); prev(); }
    else if (k === "Home") go(0, 0, {instant: true, jump: true});
    else if (k === "End") go(scenes.length - 1, scenes.at(-1).steps - 1, {instant: true, jump: true});
    else if (k === "f" || k === "F") (document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen());
    else if (k === "n" || k === "N") { notes.classList.toggle("on"); renderNotes(); }
    else if (k === "a" || k === "A") toggleAuto();
    else if (k === "`" || k === "c" || k === "C") { e.preventDefault(); toggleConsole(); }
    else if (k === "Escape") { con.classList.remove("on"); help.classList.remove("on"); }
    else if (k === "h" || k === "H" || k === "?") help.classList.toggle("on");
    refreshConsole();
  });
  stage.addEventListener("click", e => { if (!e.target.closest("video,a,button")) next(); });

  window.Present = {register, h, start() {
    build();
    buildList();
    if (/[?&]console\b/.test(location.search)) { con.classList.add("on"); setTimeout(refreshConsole, 3000); }
    if (/[?&]selftest\b/.test(location.search)) {          // dev check: walk every step forward and back
      con.classList.add("on");
      let n = 0; const total = h.total * 2 - 2;
      const walk = () => {
        n < h.total - 1 ? next() : prev();
        if (++n < total) return setTimeout(walk, 70);
        const kinds = [...new Set(h.fxLog.map(x => x.split(" ")[1]))];
        h.$("#cOut", con).innerHTML = `selftest: ${h.fxLog.length} transitions (${kinds.join(", ")}), errors ${errors.length}, now at ${location.hash}<br>` +
          h.fxLog.filter(x => x.includes("pairs")).join("<br>");
        refreshConsole();
      };
      setTimeout(walk, 400);
    }
    const m = location.hash.match(/^#(\d+)(?:\.(\d+))?/);
    go(m ? Number(m[1]) - 1 : 0, m && m[2] ? Number(m[2]) - 1 : 0, {instant: !!m});
  }};
})();
