"use strict";
// EMGInsight presentation engine: scenes on a 1920x1080 stage, one key press = one step.
// Keys: → / Space / PageDown next · ← / PageUp back · Home / End · F fullscreen · N notes · A autoplay · H help
// URL: present.html#scene.step jumps to a step; ?still shows every animation in its final state (for PDF export).
(() => {
  const STILL = /[?&]still\b/.test(location.search) || matchMedia("(prefers-reduced-motion: reduce)").matches;
  const SVG = "http://www.w3.org/2000/svg";
  const scenes = [];
  let index = -1, step = 0, autoTimer = null, started = null;

  // ------------------------------------------------------------------ helpers for the deck
  const h = {
    STILL,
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
      if (STILL || h.instant) { el.textContent = fmt(to); return; }
      const t0 = performance.now();
      const run = now => {
        const k = Math.min(1, (now - t0) / dur), e = 1 - Math.pow(1 - k, 3);
        el.textContent = fmt(from + (to - from) * e);
        if (k < 1) el._raf = requestAnimationFrame(run);
      };
      cancelAnimationFrame(el._raf); el._raf = requestAnimationFrame(run);
    },
    loop(fn) {               // rAF loop owned by the active scene
      let id, last = performance.now();
      const run = now => { fn(now, now - last); last = now; id = requestAnimationFrame(run); };
      id = requestAnimationFrame(run);
      return () => cancelAnimationFrame(id);
    },
    instant: false,
  };

  // ------------------------------------------------------------------ stage
  const stage = document.getElementById("stage");
  function fit() {
    const s = Math.min(innerWidth / 1920, innerHeight / 1080);
    stage.style.transform = `translate(-50%,-50%) scale(${s})`;
    stage.style.transformOrigin = "50% 50%";
  }
  addEventListener("resize", fit); fit();
  if (STILL) document.documentElement.classList.add("still");

  const chrome = document.getElementById("chrome");
  chrome.innerHTML = `<div id="brand"><b>∿</b> EMGInsight</div><div id="chapter"></div>
    <div id="progress"><i></i></div><div id="counter"></div><div id="auto">● AUTOPLAY</div>`;
  const notes = document.createElement("aside"); notes.id = "notes"; document.body.appendChild(notes);
  const help = document.createElement("aside"); help.id = "help"; document.body.appendChild(help);
  help.innerHTML = "→ / Space / PageDown&nbsp; next<br>← / PageUp&nbsp; back<br>Home / End&nbsp; first / last<br>F&nbsp; fullscreen<br>N&nbsp; speaker notes<br>A&nbsp; autoplay (for recording)<br>H&nbsp; this help";

  // ------------------------------------------------------------------ deck API
  function register(def) { scenes.push(def); }

  function build() {
    const chapters = [...new Set(scenes.map(s => s.chapter))];
    h.$("#chapter").innerHTML = chapters.map(c => `<span data-c="${c}">${c}</span>`).join("");
    for (const s of scenes) {
      s.el = document.createElement("section");
      s.el.className = "scene " + (s.className || "");
      s.el.innerHTML = s.html;
      stage.appendChild(s.el);
      s.setup && s.setup(s.el, h);
    }
    const total = scenes.reduce((n, s) => n + s.steps, 0);
    scenes.forEach((s, i) => { s.offset = scenes.slice(0, i).reduce((n, x) => n + x.steps, 0); });
    h.total = total;
  }

  function apply(s, k, instant) {
    h.instant = instant;
    if (instant) stage.classList.add("instant");
    for (const node of h.$$("[data-at]", s.el)) node.classList.toggle("in", Number(node.dataset.at) <= k);
    for (const node of h.$$("[data-dim-at]", s.el)) node.classList.toggle("dimmed", Number(node.dataset.dimAt) <= k);
    s.show && s.show(s.el, k, h, instant);
    if (instant) { void stage.offsetWidth; requestAnimationFrame(() => stage.classList.remove("instant")); }
    h.instant = false;
  }

  function go(i, k, {instant = false} = {}) {
    i = Math.max(0, Math.min(scenes.length - 1, i));
    const s = scenes[i];
    k = Math.max(0, Math.min(s.steps - 1, k));
    if (i !== index) {
      const old = scenes[index];
      if (old) {
        old.el.classList.remove("active");
        old.el.classList.toggle("past", i > index);
        old.stop && old.stop(); old.stop = null;
        old.leave && old.leave(old.el, h);
      }
      s.el.classList.remove("past");
      // reset the new scene to step -1, then reveal up to k
      apply(s, -1, true);
      s.el.classList.add("active");
      index = i;
      s.enter && (s.stop = s.enter(s.el, h) || null);
      const delay = instant || STILL ? 0 : 450;
      setTimeout(() => apply(s, k, instant || STILL), delay);
    } else {
      apply(s, k, instant || STILL || k < step);
    }
    step = k;
    const flat = s.offset + k + 1;
    h.$("#progress i").style.width = (flat / h.total * 100) + "%";
    h.$("#counter").textContent = `${String(flat).padStart(2, "0")} / ${h.total}`;
    h.$$("#chapter span").forEach(e => e.classList.toggle("on", e.dataset.c === s.chapter));
    history.replaceState(null, "", `#${i + 1}.${k + 1}${""}`);
    renderNotes();
  }

  const next = () => (step < scenes[index].steps - 1 ? go(index, step + 1) : index < scenes.length - 1 && go(index + 1, 0));
  const prev = () => (step > 0 ? go(index, step - 1) : index > 0 && go(index - 1, scenes[index - 1].steps - 1, {instant: true}));

  function renderNotes() {
    const s = scenes[index];
    const elapsed = started ? Math.round((Date.now() - started) / 1000) : 0;
    const text = (s.notes || [])[step] || (s.notes || []).join(" ");
    notes.innerHTML = `<header><span>SCENE ${index + 1} · STEP ${step + 1}/${s.steps} · ${s.chapter}</span><span>${String(Math.floor(elapsed / 60)).padStart(2, "0")}:${String(elapsed % 60).padStart(2, "0")} elapsed · target 10:00</span></header>${text}`;
  }
  setInterval(() => notes.classList.contains("on") && renderNotes(), 1000);

  function toggleAuto() {
    if (autoTimer) { clearTimeout(autoTimer); autoTimer = null; h.$("#auto").classList.remove("on"); return; }
    h.$("#auto").classList.add("on");
    const tickAuto = () => {
      const s = scenes[index];
      const secs = (s.auto && (s.auto[step] ?? s.auto.at(-1))) || 9;
      autoTimer = setTimeout(() => {
        if (index === scenes.length - 1 && step === s.steps - 1) return toggleAuto();
        next(); tickAuto();
      }, secs * 1000);
    };
    tickAuto();
  }

  addEventListener("keydown", e => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    started ??= Date.now();
    const k = e.key;
    if (["ArrowRight", " ", "PageDown", "Enter", "ArrowDown"].includes(k)) { e.preventDefault(); next(); }
    else if (["ArrowLeft", "PageUp", "Backspace", "ArrowUp"].includes(k)) { e.preventDefault(); prev(); }
    else if (k === "Home") go(0, 0, {instant: true});
    else if (k === "End") go(scenes.length - 1, scenes.at(-1).steps - 1, {instant: true});
    else if (k === "f" || k === "F") (document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen());
    else if (k === "n" || k === "N") { notes.classList.toggle("on"); renderNotes(); }
    else if (k === "a" || k === "A") toggleAuto();
    else if (k === "h" || k === "H" || k === "?") help.classList.toggle("on");
  });
  stage.addEventListener("click", e => { if (!e.target.closest("video,a,button")) next(); });

  window.Present = {register, h, start() {
    build();
    const m = location.hash.match(/^#(\d+)(?:\.(\d+))?/);
    go(m ? Number(m[1]) - 1 : 0, m && m[2] ? Number(m[2]) - 1 : 0, {instant: !!m});
  }};
})();
