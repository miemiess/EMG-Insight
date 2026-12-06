// Project explorer (project.html): overview of headline results, then every topic in PROJECT_TOPICS
// with figures, tables and links to slides, report, source files and the other labs.
"use strict";
(() => {
  const T = window.PROJECT_TOPICS, GC = window.PROJECT_GROUPS, GROUPS = Object.keys(GC);
  const GH = "https://github.com/miemiess/EMG-Insight/blob/main/";
  const FIG = "assets/project/";
  // presentation: steps per scene, so a slide link opens its final, complete state
  const STEPS = [1, 3, 2, 2, 2, 3, 3, 3, 1, 3, 2, 2, 3, 2, 3, 2, 2, 2, 2, 3, 3, 2, 2, 1, 3, 1];
  const ZH = window.I18N && I18N.lang === "en" ? {} : {"Project": "项目", "Data & method": "数据与方法", "Gesture": "手势", "Force": "指力", "Fatigue": "疲劳", "Device": "自制设备", "MLOps": "部署运维", "Limits": "局限与结论"};
  const $ = s => document.querySelector(s);
  const ext = (href, text) => `<a href="${href}" target="_blank" rel="noopener">${text}</a>`;
  const hay = t => [t.title, t.zh, t.lede, t.group, ZH[t.group], ...(t.points || []), ...(t.table ? t.table.rows.flat() : [])].join(" ").replace(/<[^>]+>/g, "").toLowerCase();
  let group = "", fig = 0;

  // headline numbers for the landing view (each opens its topic)
  const GLANCE = [
    ["Gesture", "g-test", "0.773", "macro-F1 on 7 held-out people", "majority class 0.049"],
    ["Force", "f-test", "73.2", "RMSE on 9 held-out people · 9 / 9 improved", "training mean 83.5"],
    ["Fatigue", "e-test", "0.496", "macro-F1 · 13 people, 4-fold CV", "elapsed time 0.526 — the clock wins"],
    ["Device", "d-s01", "85.8%", "one real user · 4 gestures · dry electrodes", "new person: 78.4% → 89.8% with 12 s"],
    ["MLOps", "m-cicd", "176", "tests on every push → Docker → Kubernetes", "FastAPI · 5 images · model cards"],
    ["Data & method", "protocol", "36 · 44 · 13", "people in the three public datasets", "split by person · seed 42"]];

  // ---------------------------------------------------------------- rail + list
  $("#groups").innerHTML = `<button data-g="" aria-pressed="true">全部 <small>${T.length}</small></button>` +
    GROUPS.map(g => `<button data-g="${g}" style="--c:${GC[g]}">${ZH[g] ? ZH[g] + " " : ""}<span>${g}</span> <small>${T.filter(t => t.group === g).length}</small></button>`).join("");
  $("#list").innerHTML = `<a href="#" data-id="" class="home">◎ 总览 · At a glance</a>` + GROUPS.map(g => `<p class="lg" data-lg="${g}" style="color:${GC[g]}">${ZH[g] ? ZH[g] + " · " : ""}${g}</p>` +
    T.filter(t => t.group === g).map(t => `<a href="#${t.id}" data-id="${t.id}" data-group="${g}"><i style="background:${GC[g]}"></i>${t.title}</a>`).join("")).join("");

  function filter() {
    const words = $("#find").value.toLowerCase().split(/\s+/).filter(Boolean);
    document.querySelectorAll("#list a[data-group]").forEach(a => {
      const t = T.find(x => x.id === a.dataset.id);
      a.hidden = (group && t.group !== group) || !words.every(w => hay(t).includes(w));
    });
    document.querySelectorAll("#list .lg").forEach(p => { p.hidden = ![...document.querySelectorAll(`#list a[data-group="${p.dataset.lg}"]`)].some(a => !a.hidden); });
    document.querySelectorAll("#groups button").forEach(b => b.setAttribute("aria-pressed", b.dataset.g === group));
  }
  $("#groups").addEventListener("click", e => { const b = e.target.closest("button"); if (!b) return; group = b.dataset.g; filter(); const first = document.querySelector("#list a[data-group]:not([hidden])"); if (group && first) location.hash = first.dataset.id; });
  $("#find").addEventListener("input", filter);
  $("#find").addEventListener("keydown", e => {
    if (e.key === "Enter") { const a = document.querySelector("#list a[data-group]:not([hidden])"); if (a) location.hash = a.dataset.id; }
    if (e.key === "Escape") { e.target.value = ""; filter(); e.target.blur(); }
  });
  $("#big").addEventListener("click", () => { document.body.classList.toggle("projBig"); $("#big").setAttribute("aria-pressed", document.body.classList.contains("projBig")); });

  // ---------------------------------------------------------------- views
  function overview() {
    $("#topic").innerHTML = `<p class="eyebrow">AT A GLANCE · 总览</p><h2>Can muscle signals reveal what a new user is doing?</h2>
      <p class="lede">Gestures, finger force and fatigue on people the model has never seen, plus a two-channel device we built. Pick a number to open the evidence.</p>
      <div class="glance">${GLANCE.map(([g, id, big, what, base]) => `<a href="#${id}" style="--c:${GC[g]}"><small>${ZH[g] ? ZH[g] + " · " : ""}${g}</small><b>${big}</b><span>${what}</span><em>${base}</em></a>`).join("")}</div>
      <h3 class="sub">All topics · 全部主题</h3>
      <div class="tiles">${GROUPS.map(g => `<section><h4 style="color:${GC[g]}">${ZH[g] ? ZH[g] + " · " : ""}${g}</h4>${T.filter(t => t.group === g).map(t => `<a href="#${t.id}">${t.title}</a>`).join("")}</section>`).join("")}</div>`;
    mark("");
  }

  function show(t, f = 0) {
    const i = T.indexOf(t), figs = t.figs || [];
    fig = Math.max(0, Math.min(f, figs.length - 1));
    const tbl = t.table ? `<div class="tblWrap"><table><thead><tr>${t.table.head.map(x => `<th>${x}</th>`).join("")}</tr></thead><tbody>${t.table.rows.map(r => `<tr>${r.map(x => `<td>${x}</td>`).join("")}</tr>`).join("")}</tbody></table></div>` : "";
    const slides = (t.slides || []).map(n => ext(`present.html#${n}.${STEPS[n - 1]}`, `演示第 ${n} 页`)).join("");
    const files = (t.files || []).map(p => ext(GH + encodeURI(p), `<code>${p.split("/").slice(-2).join("/")}</code>`)).join("");
    $("#topic").innerHTML = `<div class="tHead"><span class="badge" style="--c:${GC[t.group]}">${ZH[t.group]} · ${t.group}</span><span class="count">${i + 1} / ${T.length}</span>
        <span class="pager"><a href="#${T[(i - 1 + T.length) % T.length].id}" title="上一个 (←)">←</a><a href="#${T[(i + 1) % T.length].id}" title="下一个 (→)">→</a></span></div>
      <h2>${t.title}</h2><p class="lede">${t.lede}</p>
      <div class="tBody${figs.length ? "" : " noFig"}">
        <div class="tText">${t.points ? `<ul>${t.points.map(p => `<li>${p}</li>`).join("")}</ul>` : ""}${tbl}</div>
        ${figs.length ? `<figure><div class="figTabs">${figs.length > 1 ? figs.map((x, k) => `<button data-f="${k}" aria-pressed="${k === fig}">图 ${k + 1}</button>`).join("") : ""}</div>
          <img src="${FIG}${figs[fig][0]}" alt="${figs[fig][1]}" title="点击放大"><figcaption>${figs[fig][1]}</figcaption></figure>` : ""}
      </div>
      <div class="tLinks">
        ${slides ? `<span><small>演示</small>${slides}</span>` : ""}
        ${t.report ? `<span><small>报告</small>${ext(GH + encodeURI("docs/Final-Report.pdf"), "PDF · " + t.report)}</span>` : ""}
        ${t.lab ? `<span><small>实验台</small><a href="${t.lab}">打开对应视图 →</a></span>` : ""}
        ${files ? `<span><small>文件</small>${files}</span>` : ""}
        ${(t.links || []).length ? `<span><small>外部</small>${t.links.map(([x, u]) => ext(u, x)).join("")}</span>` : ""}
      </div>`;
    mark(t.id);
  }

  // highlight the list entry and the header tab (device / MLOps pages have their own header entries)
  function mark(id) {
    document.querySelectorAll("#list a").forEach(a => a.toggleAttribute("aria-current", a.dataset.id === id));
    const t = T.find(x => x.id === id), tab = t?.group === "Device" ? "device" : t?.group === "MLOps" ? "mlops" : "project";
    document.querySelectorAll(".labNav a").forEach(a => a.toggleAttribute("aria-current", a.dataset.lab === tab));
    const l = $("#list"), a = l.querySelector("a[aria-current]");   // scroll the list only, never the page
    if (a && (a.offsetTop < l.scrollTop || a.offsetTop + a.offsetHeight > l.scrollTop + l.clientHeight)) l.scrollTop = a.offsetTop - l.clientHeight / 3;
  }

  function route() {
    const id = decodeURIComponent(location.hash.slice(1));
    const t = T.find(x => x.id === id);
    if (t) show(t); else overview();
  }
  addEventListener("hashchange", route);

  // figures: tabs and lightbox
  const box = $("#lightbox");
  $("#topic").addEventListener("click", e => {
    const b = e.target.closest("[data-f]");
    if (b) { const t = T.find(x => x.id === location.hash.slice(1)); return show(t, +b.dataset.f); }
    if (e.target.tagName === "IMG") { box.querySelector("img").src = e.target.src; box.querySelector("p").textContent = e.target.alt; box.hidden = false; }
  });
  box.addEventListener("click", () => { box.hidden = true; });

  addEventListener("keydown", e => {
    if (e.target.closest("input") || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === "Escape") { box.hidden = true; return; }
    if (e.key === "/") { e.preventDefault(); $("#find").focus(); return; }
    const i = T.findIndex(x => x.id === location.hash.slice(1));
    if (e.key === "ArrowRight") location.hash = T[(i + 1) % T.length].id;
    else if (e.key === "ArrowLeft") location.hash = T[i <= 0 ? T.length - 1 : i - 1].id;
    else if ((e.key === "ArrowDown" || e.key === "ArrowUp") && i >= 0 && (T[i].figs || []).length > 1) {
      e.preventDefault(); const n = T[i].figs.length; show(T[i], (fig + (e.key === "ArrowDown" ? 1 : -1) + n) % n);
    }
  });

  filter();
  route();
})();
