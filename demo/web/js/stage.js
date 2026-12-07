// Scene player shared by the device and MLOps labs: view tabs, steps, auto-play, keyboard and address (#view/step).
// A view is {id, tab, eyebrow, title, steps: [{title, text, facts: [[value, label], ...]}], build(host) -> {show(step), stop?}}.
"use strict";
window.L = (zh, en) => (window.I18N && I18N.lang === "en" ? en : zh);
window.svgEl = (tag, attrs = {}, parent) => {
  const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  if (parent) parent.append(el);
  return el;
};
window.pct = (v, d = 1) => (100 * v).toFixed(d) + "%";

window.Stage = function Stage(views, {tabs, stage, autoMs = 5200}) {
  const $ = s => stage.querySelector(s);
  stage.innerHTML = `
    <div class="stageHead"><div><p class="eyebrow" data-k="eyebrow"></p><h2 data-k="title"></h2></div>
      <button type="button" data-k="replay">${L("↻ 重播动画", "↻ Replay")}</button></div>
    <div class="stageBody">
      <div class="stageCopy"><ol class="stageSteps" data-k="steps"></ol><p class="stageText" data-k="text"></p><div class="facts" data-k="facts"></div></div>
      <div class="stageVisual" data-k="visual"></div>
    </div>
    <div class="sceneControls"><button type="button" data-k="prev">${L("← 上一步", "← Back")}</button>
      <span class="stageMid"><output data-k="count"></output><button type="button" data-k="play" aria-pressed="false">${L("▶ 自动播放", "▶ Auto-play")}</button></span>
      <button type="button" data-k="next">${L("下一步 →", "Next →")}</button></div>`;
  const k = name => $(`[data-k="${name}"]`);
  tabs.innerHTML = views.map(v => `<a href="#${v.id}" data-view="${v.id}">${v.tab}</a>`).join("");
  let view = null, scene = null, step = 0, timer = 0;

  function route() {
    const [id, s] = location.hash.slice(1).split("/");
    return {v: views.find(x => x.id === id) || views[0], s: Math.max(0, parseInt(s, 10) - 1 || 0)};
  }
  function open(v, s = 0, rebuild = false) {
    if (v !== view || rebuild) {
      scene?.stop?.();
      view = v;
      tabs.querySelectorAll("a").forEach(a => a.toggleAttribute("aria-current", a.dataset.view === v.id));
      k("eyebrow").textContent = v.eyebrow; k("title").textContent = v.title;
      k("steps").innerHTML = v.steps.map((x, i) => `<li><button type="button" data-step="${i}"><b>${String(i + 1).padStart(2, "0")}</b>${x.title}</button></li>`).join("");
      const host = k("visual"); host.innerHTML = "";
      scene = v.build(host);
      step = -1;
    }
    go(s, false);
  }
  function go(s, user = true) {
    s = Math.max(0, Math.min(view.steps.length - 1, s));
    if (s === step) return;
    step = s;
    const x = view.steps[s];
    k("steps").querySelectorAll("button").forEach((b, i) => { b.toggleAttribute("aria-current", i === s); b.classList.toggle("done", i < s); });
    k("text").innerHTML = x.text;
    k("facts").innerHTML = (x.facts || []).map(([v, l]) => `<div><b>${v}</b><small>${l}</small></div>`).join("");
    k("count").textContent = `${s + 1} / ${view.steps.length}`;
    k("prev").disabled = s === 0; k("next").disabled = s === view.steps.length - 1;
    scene.show(s);
    const hash = `#${view.id}/${s + 1}`;
    if (location.hash !== hash) history.replaceState(null, "", hash);
    if (user) stopAuto();
  }
  function stopAuto() { clearTimeout(timer); timer = 0; k("play").setAttribute("aria-pressed", "false"); k("play").textContent = L("▶ 自动播放", "▶ Auto-play"); }
  function auto() {
    k("play").setAttribute("aria-pressed", "true"); k("play").textContent = L("Ⅱ 暂停", "Ⅱ Pause");
    timer = setTimeout(function tick() {
      if (step < view.steps.length - 1) { go(step + 1, false); timer = setTimeout(tick, view.steps[step].ms || autoMs); }
      else stopAuto();
    }, view.steps[step].ms || autoMs);
  }
  k("prev").onclick = () => go(step - 1);
  k("next").onclick = () => go(step + 1);
  k("play").onclick = () => (timer ? stopAuto() : (step === view.steps.length - 1 && go(0), auto()));
  k("replay").onclick = () => { stopAuto(); open(view, step, true); };
  k("steps").onclick = e => { const b = e.target.closest("button[data-step]"); if (b) go(+b.dataset.step); };
  addEventListener("hashchange", () => { const r = route(); stopAuto(); open(r.v, r.s); });
  addEventListener("keydown", e => {
    if (e.target.closest("input,select,textarea") || e.altKey || e.ctrlKey || e.metaKey) return;
    if (e.key === "ArrowRight") go(step + 1); else if (e.key === "ArrowLeft") go(step - 1);
  });
  const r = route();
  open(r.v, r.s);
};

// Number that counts up when it becomes visible (data-to, data-digits, data-suffix).
window.countUp = (root, ms = 900) => root.querySelectorAll("[data-to]").forEach(el => {
  const to = +el.dataset.to, d = +(el.dataset.digits || 0), suf = el.dataset.suffix || "", t0 = performance.now();
  const fmt = v => (d ? v.toFixed(d) : Math.round(v).toLocaleString("en-US")) + suf;
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) { el.textContent = fmt(to); return; }
  (function frame(t) { const p = Math.min(1, (t - t0) / ms); el.textContent = fmt(to * (1 - (1 - p) ** 3)); if (p < 1) requestAnimationFrame(frame); })(t0);
});
