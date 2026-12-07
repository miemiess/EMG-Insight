// 部署运维实验台：一次预测、CI/CD、Kubernetes、复现与监控四个分步动画。
// 数字来自 assets/lab/mlops-lab.js（lab_export.py 读取 ci-cd.yml、deploy/k8s、模型卡）
// 与 assets/present/api-demo.js（POST /gesture/predict-file 的真实响应）。扩容与滚动更新的动画是按配置规则的示意。
"use strict";
(() => {
  const M = window.MLOPS_LAB, A = window.API_DEMO;
  const stage = document.getElementById("stage");
  if (!M || !A) { stage.innerHTML = `<p class="demoDetail">${L("缺少运维数据，请运行", "MLOps data missing; run")} <code>python demo/web/export/lab_export.py</code>.</p>`; return; }
  const R = A.response, card = M.card, k8s = M.k8s;
  const svgRoot = host => svgEl("svg", {viewBox: "0 0 800 440", class: "ops", role: "img"}, host);
  const text = (p, x, y, s, cls = "", extra = {}) => { const t = svgEl("text", {x, y, class: cls, ...extra}, p); t.textContent = s; return t; };
  const show = (el, on) => el.classList.toggle("hide", !on);
  const later = [];          // timers of the current view
  const clearLater = () => { later.splice(0).forEach(t => (clearTimeout(t), clearInterval(t), cancelAnimationFrame(t))); };
  const CLS = {rest: "#78909c", fist: "#ff8f9b", unknown: "#ffb27a"};
  const GN = L({rest: "静息", fist: "握拳", unknown: "未知"}, {rest: "rest", fist: "fist", unknown: "unknown"});

  document.getElementById("kpis").innerHTML = [
    [L(`${M.tests} 项测试`, `${M.tests} tests`), L("每次推送都跑 · GitHub Actions", "on every push · GitHub Actions")],
    [L(`${M.images.length} 个 Docker 镜像`, `${M.images.length} Docker images`), L("4 个批量镜像 + 推理 API", "4 batch images + the inference API")],
    [L(`${k8s.hpa[0]}–${k8s.hpa[1]} 个副本`, `${k8s.hpa[0]}–${k8s.hpa[1]} replicas`), L(`Kubernetes · CPU ${k8s.hpa[2]}% 时扩容`, `Kubernetes · scale out at ${k8s.hpa[2]}% CPU`)],
    [`${R.evaluation.windows} / ${R.evaluation.windows} · ${R.ms_per_window.toFixed(2)} ms`, L("未见用户 09：标注窗口全对 · 每窗耗时", "unseen user 09: all labelled windows right · per window")],
  ].map(([b, s]) => `<div><b>${b}</b><small>${s}</small></div>`).join("");

  // ------------------------------------------------------------ 1 · one prediction
  function request(host) {
    const svg = svgRoot(host);
    const chips = L(["上传文件", "读取 · 校验", "模型卡 SHA-256", "分窗 200 / 100", "特征 RMS·MAV·WL", `随机森林 ${card.trees} 棵`, `拒识 < ${card.reject_threshold}`],
      ["Upload file", "Read · validate", "Model card SHA-256", "Window 200 / 100", "Features RMS·MAV·WL", `Forest · ${card.trees} trees`, `Reject < ${card.reject_threshold}`]);
    const chipEls = chips.map((s, i) => {
      const g = svgEl("g", {}, svg);
      svgEl("rect", {x: 16 + i * 112, y: 40, width: 104, height: 40, rx: 8, class: "chip"}, g);
      text(g, 68 + i * 112, 65, s, "", {"text-anchor": "middle", "font-size": 11.5});
      return g.querySelector("rect");
    });
    svgEl("path", {d: "M120 60 H128 M232 60 H240 M344 60 H352 M456 60 H464 M568 60 H576 M680 60 H688", class: "wire"}, svg);
    const packet = svgEl("circle", {r: 6, cx: 68, cy: 60, fill: "var(--mint)", class: "move"}, svg);
    const fileLine = text(svg, 16, 108, L(`${A.file} · ${A.rows} 行 × ${A.channels} 路 · UCI 测试用户 09（从未参与训练）`, `${A.file} · ${A.rows} rows × ${A.channels} channels · UCI test user 09 (never in training)`), "mono");
    // signal
    const n = A.signal_uv[0].length, X = i => 20 + 760 * i / (n - 1), top = 130, lane = 24;
    A.signal_uv.forEach((ch, c) => {
      const y0 = top + lane / 2 + c * lane;
      const d = ch.map((v, i) => `${i ? "L" : "M"}${X(i).toFixed(1)} ${(y0 - Math.max(-11, Math.min(11, v / 60))).toFixed(1)}`).join("");
      svgEl("path", {d, fill: "none", stroke: "#8fd3ff", "stroke-width": .8, opacity: .75}, svg);
    });
    const winRect = svgEl("rect", {x: 20, y: top, width: 760 * 200 / A.decimate / (n - 1), height: lane * 8, fill: "#b3f69022", stroke: "var(--mint)", class: "hide"}, svg);
    const bandY = top + lane * 8 + 14, cells = [], truthCells = [];
    text(svg, 20, bandY - 3, L("预测", "Predicted"), "mono"); text(svg, 20, bandY + 33, L("标注", "Label"), "mono");
    R.predictions.forEach((p, i) => {
      const x = X(p.start_sample / A.decimate), w = 760 * 100 / A.decimate / (n - 1) - 1;
      cells.push(svgEl("rect", {x, y: bandY, width: w, height: 16, fill: CLS[p.name], class: "fade hide"}, svg));
      const t = A.truth[i];
      truthCells.push(svgEl("rect", {x, y: bandY + 36, width: w, height: 8, fill: t ? (t === 1 ? CLS.rest : CLS.fist) : "#2a3140", class: "fade hide"}, svg));
    });
    const legend = svgEl("g", {}, svg);
    Object.entries(CLS).forEach(([k, c], i) => { svgEl("rect", {x: 500 + i * 90, y: bandY + 54, width: 12, height: 12, rx: 3, fill: c}, legend); text(legend, 516 + i * 90, bandY + 65, GN[k], "mono"); });
    text(legend, 20, bandY + 65, L("灰色 = 未标注，不参与计分", "dark = unlabelled, not scored"), "mono");
    const status = text(svg, 780, 108, "", "mono mint", {"text-anchor": "end"});
    const check = svgEl("g", {class: "fade hide"}, svg);
    svgEl("rect", {x: 240, y: 150, width: 520, height: 132, rx: 10, fill: "#10141bee", stroke: "#3a4352"}, check);
    [[L("形状、长度或数值不对（NaN、无穷）", "Wrong shape, length or values (NaN, infinity)"), "→ 422"],
     [L("比一个窗口还短、缺通道", "Shorter than one window, missing channels"), "→ 400"],
     [L(`模型文件 SHA-256 ≠ 模型卡（${card.sha256.slice(0, 12)}…）`, `Model file SHA-256 ≠ model card (${card.sha256.slice(0, 12)}…)`), L("→ 拒绝启动", "→ refuse to start")],
     [L(`scikit-learn 版本 ≠ ${card.sklearn}`, `scikit-learn version ≠ ${card.sklearn}`), L("→ 拒绝启动", "→ refuse to start")]]
      .forEach(([a, b], i) => { text(check, 260, 180 + i * 26, a); text(check, 740, 180 + i * 26, b, "mono bad", {"text-anchor": "end"}); });
    const json = document.createElement("pre"); json.className = "jsonView"; json.setAttribute("translate", "no"); json.style.opacity = 0; host.append(json);
    const p0 = R.predictions[0];
    json.innerHTML = [
      "{", `  <span class="k">"windows"</span>: ${R.windows},`, `  <span class="k">"majority"</span>: <span class="s">"${R.majority}"</span>,`,
      `  <span class="k">"ms_per_window"</span>: ${R.ms_per_window.toFixed(3)},`,
      `  <span class="k">"evaluation"</span>: {"windows": ${R.evaluation.windows}, "accuracy": ${R.evaluation.accuracy}},`,
      `  <span class="k">"monitoring"</span>: {"mean_confidence": ${R.monitoring.mean_confidence}, "low_confidence_share": ${R.monitoring.low_confidence_share}},`,
      `  <span class="k">"predictions"</span>: [{"time_ms": ${p0.time_ms}, "name": <span class="s">"${p0.name}"</span>, "confidence": ${p0.confidence}}, …]`, "}"].join("\n");
    const link = document.createElement("a"); link.className = "stageLink"; link.href = "model.html"; link.target = "_blank";
    link.textContent = L("在模型演示页现场运行 ↗", "Run it live on the model demo page ↗"); host.append(link);
    const lightChips = (from, to) => chipEls.forEach((c, i) => c.classList.toggle("on", i >= from && i <= to));
    return {
      show(s) {
        clearLater();
        show(winRect, s === 2); show(check, s === 1); json.style.opacity = s === 3 ? 1 : 0; link.style.display = s === 3 ? "" : "none";
        cells.forEach((c, i) => show(c, s === 3 || (s === 2 && false)));
        truthCells.forEach(c => show(c, s >= 2));
        if (s === 0) { lightChips(0, 0); packet.style.transform = "translateX(0)"; status.textContent = L("POST /gesture/predict-file", "POST /gesture/predict-file"); }
        if (s === 1) { lightChips(1, 2); packet.style.transform = `translateX(${2 * 112}px)`; status.textContent = L("校验通过 · 模型已加载", "checks passed · model loaded"); }
        if (s === 2) {
          lightChips(3, 6); packet.style.transform = `translateX(${6 * 112}px)`;
          let i = 0;
          const tick = () => {
            if (i >= R.predictions.length) { clearInterval(timer); status.textContent = L(`${R.windows} 个窗口完成`, `${R.windows} windows done`); return; }
            const p = R.predictions[i];
            winRect.setAttribute("x", X(p.start_sample / A.decimate));
            show(cells[i], true);
            status.textContent = L(`窗口 ${i + 1} / ${R.windows} · ${GN[p.name]} · 置信度 ${p.confidence.toFixed(2)}`, `window ${i + 1} / ${R.windows} · ${GN[p.name]} · confidence ${p.confidence.toFixed(2)}`);
            i++;
          };
          const timer = setInterval(tick, 110); later.push(timer); tick();
        }
        if (s === 3) { lightChips(0, 6); status.textContent = L(`200 OK · 标注窗口 ${R.evaluation.windows} / ${R.evaluation.windows} 正确`, `200 OK · ${R.evaluation.windows} / ${R.evaluation.windows} labelled windows right`); }
      },
      stop: clearLater,
    };
  }

  // ------------------------------------------------------------ 2 · CI/CD
  const STEP_ZH = {"actions/checkout": "检出代码", "actions/setup-python": "安装 Python 3.12", "Install pinned dependencies": "安装固定版本依赖", "Unit tests": `运行全部 ${M.tests} 项测试`,
    "docker/setup-buildx-action": "准备 Docker Buildx", "Build API image": "构建 API 镜像", "Smoke test the container": "启动容器 · 冒烟测试", "Container logs": "输出容器日志",
    "Publish to GitHub Container Registry": "发布到 GHCR（仅 main）", "Rebuild image from the build cache": "从构建缓存取镜像", "Create a kind cluster": "创建 kind 临时集群",
    "Deploy to Kubernetes": "kubectl apply · 等待滚动", "Smoke test through the Service": "经 Service 冒烟测试", "Cluster diagnostics": "失败时输出诊断",
    "Deploy to the configured cluster (optional)": "部署到外部集群（可选）"};
  const stepName = s => L(STEP_ZH[s] || s, s === "Unit tests" ? `Unit tests (${M.tests})` : s);
  function cicd(host) {
    const svg = svgRoot(host);
    const trig = svgEl("g", {}, svg);
    svgEl("rect", {x: 14, y: 150, width: 118, height: 120, rx: 10, class: "box"}, trig);
    text(trig, 73, 176, L("触发", "Trigger"), "title", {"text-anchor": "middle"});
    ["git push · main", "pull request", L("手动运行", "manual run")].forEach((s, i) => text(trig, 73, 204 + i * 22, s, "mono", {"text-anchor": "middle"}));
    const cols = M.workflow.map((job, j) => {
      const x = 156 + j * 214, g = svgEl("g", {}, svg);
      svgEl("rect", {x, y: 20, width: 200, height: 400, rx: 12, class: "box"}, g);
      text(g, x + 14, 46, job.id, "title"); text(g, x + 186, 46, job.needs ? L(`需要 ${job.needs}`, `needs ${job.needs}`) : "", "mono", {"text-anchor": "end"});
      const chips = job.steps.map((st, i) => {
        const y = 60 + i * 40, c = svgEl("g", {}, g), optional = /logs|diagnostics|optional/i.test(st);
        svgEl("rect", {x: x + 10, y, width: 180, height: 32, rx: 7, class: "chip", "stroke-dasharray": optional ? "4 3" : "0"}, c);
        text(c, x + 20, y + 20, stepName(st), optional ? "muted" : "", {"font-size": 11.5});
        const ok = text(c, x + 180, y + 20, "✓", "mint", {"text-anchor": "end", class: "mint tick", opacity: 0});
        return {rect: c.querySelector("rect"), ok};
      });
      return {g, chips};
    });
    svgEl("path", {d: "M132 210 H156 M356 210 H370 M570 210 H584", class: "wire"}, svg);
    const notes = [
      L(`${M.test_files} 个测试文件 · 依赖版本固定`, `${M.test_files} test files · pinned versions`),
      L("GHCR：latest + 7 位提交哈希", "GHCR: latest + 7-character commit hash"),
      L(`kind 集群 · ${k8s.replicas} 副本 · 冒烟测试`, `kind cluster · ${k8s.replicas} replicas · smoke test`)];
    const noteEls = notes.map((s, j) => text(svg, 170 + j * 214, 408, s, "mono mint", {class: "mono mint fade hide"}));
    return {
      show(s) {
        clearLater();
        trig.classList.toggle("on", s === 0);
        cols.forEach((c, j) => {
          const active = s === j + 1, done = s > j + 1;
          c.g.classList.toggle("dim", s > 0 && !active && !done);
          c.chips.forEach((ch, i) => { ch.rect.classList.toggle("on", done); ch.ok.setAttribute("opacity", done ? 1 : 0); });
          show(noteEls[j], done || active);
          if (active) c.chips.forEach((ch, i) => later.push(setTimeout(() => { ch.rect.classList.add("on"); ch.ok.setAttribute("opacity", 1); }, 250 + i * 420)));
        });
      },
      stop: clearLater,
    };
  }

  // ------------------------------------------------------------ 3 · Kubernetes
  function kube(host) {
    const svg = svgRoot(host);
    const client = svgEl("g", {}, svg);
    svgEl("rect", {x: 14, y: 180, width: 96, height: 60, rx: 10, class: "box"}, client);
    text(client, 62, 206, L("客户端", "Client"), "title", {"text-anchor": "middle"}); text(client, 62, 226, "HTTP", "mono", {"text-anchor": "middle"});
    const svc = svgEl("g", {}, svg);
    svgEl("rect", {x: 140, y: 160, width: 150, height: 100, rx: 10, class: "box on"}, svc);
    text(svc, 215, 186, "Service", "title", {"text-anchor": "middle"});
    text(svc, 215, 208, "ClusterIP", "mono", {"text-anchor": "middle"});
    text(svc, 215, 228, `:${k8s.service[0]} → :${k8s.service[1]}`, "mono", {"text-anchor": "middle"});
    const hpa = svgEl("g", {class: "fade hide"}, svg);
    svgEl("rect", {x: 140, y: 290, width: 150, height: 120, rx: 10, class: "box"}, hpa);
    text(hpa, 215, 314, "HPA", "title", {"text-anchor": "middle"});
    text(hpa, 215, 334, L(`${k8s.hpa[0]}–${k8s.hpa[1]} 副本 · 目标 ${k8s.hpa[2]}%`, `${k8s.hpa[0]}–${k8s.hpa[1]} replicas · target ${k8s.hpa[2]}%`), "mono", {"text-anchor": "middle"});
    svgEl("rect", {x: 160, y: 352, width: 110, height: 12, rx: 4, fill: "#232a36"}, hpa);
    const cpu = svgEl("rect", {x: 160, y: 352, width: 0, height: 12, rx: 4, fill: "#b3f690"}, hpa);
    svgEl("line", {x1: 160 + 110 * k8s.hpa[2] / 100, x2: 160 + 110 * k8s.hpa[2] / 100, y1: 346, y2: 370, stroke: "#ffcf7a"}, hpa);
    const cpuText = text(hpa, 215, 392, "", "mono", {"text-anchor": "middle"});
    const deployBox = svgEl("rect", {x: 318, y: 20, width: 466, height: 400, rx: 12, fill: "none", stroke: "#3a4352", "stroke-dasharray": "5 5"}, svg);
    text(svg, 332, 44, L(`Deployment · emginsight-api · 以用户 ${k8s.non_root_user} 运行（非 root）`, `Deployment · emginsight-api · runs as user ${k8s.non_root_user} (non-root)`), "mono");
    const slots = [[340, 70], [490, 70], [640, 70], [340, 230], [490, 230]];
    const pods = slots.map(([x, y]) => {
      const g = svgEl("g", {class: "fade hide"}, svg);
      svgEl("rect", {x, y, width: 134, height: 140, rx: 10, class: "box"}, g);
      const name = text(g, x + 12, y + 24, "api", "title");
      const tag = text(g, x + 12, y + 44, "", "mono");
      const ready = svgEl("circle", {cx: x + 116, cy: y + 20, r: 6, fill: "#5d6b80"}, g);
      const ring = svgEl("circle", {cx: x + 116, cy: y + 20, r: 6, fill: "none", stroke: "var(--mint)", opacity: 0, class: "pulse"}, g);
      const live = svgEl("circle", {cx: x + 116, cy: y + 20, r: 10, fill: "none", stroke: "#d5c8fc", opacity: 0}, g);
      const state = text(g, x + 12, y + 70, "", "mono");
      text(g, x + 12, y + 96, `CPU ${k8s.requests.match(/cpu: ([^,]+)/)[1]} – ${k8s.limits.match(/cpu: "?([^",]+)/)[1]}`, "mono");
      text(g, x + 12, y + 114, `RAM ${k8s.requests.match(/memory: (\S+)/)[1]} – ${k8s.limits.match(/memory: (\S+)/)[1]}`, "mono");
      return {g, x, y, tag, ready, ring, live, state, name, on: false, isReady: false, version: 1};
    });
    const note = text(svg, 332, 404, "", "mono warn");
    const dots = [];
    let rr = 0, raf = 0, last = 0, rate = 700, mode = 0, tNow = 0;
    function setPod(p, on, ready, version) {
      p.on = on; p.isReady = ready; p.version = version;
      show(p.g, on);
      p.ready.setAttribute("fill", ready ? "#b3f690" : "#5d6b80");
      p.tag.textContent = version === 1 ? "api:latest" : L("api:新提交", "api:new commit");
      p.tag.setAttribute("class", version === 1 ? "mono" : "mono mint");
      p.state.textContent = !on ? "" : ready ? L("就绪 · 接收流量", "ready · serving") : L("启动中 · 等待就绪探针", "starting · waiting for readiness");
    }
    function send() {
      const ready = pods.filter(p => p.on && p.isReady);
      if (!ready.length) return;
      const p = ready[rr++ % ready.length];
      const c = svgEl("circle", {r: 4, fill: "var(--mint)"}, svg);
      dots.push({c, t0: performance.now(), path: [[110, 210], [140, 210], [290, 210], [p.x, p.y + 70]]});
    }
    function frame(t) {
      tNow = t;
      if (t - last > rate) { send(); last = t; }
      for (let i = dots.length - 1; i >= 0; i--) {
        const d = dots[i], u = (t - d.t0) / 900;
        if (u >= 1) { d.c.remove(); dots.splice(i, 1); continue; }
        const seg = Math.min(2, Math.floor(u * 3)), f = u * 3 - seg, [a, b] = [d.path[seg], d.path[seg + 1]];
        d.c.setAttribute("cx", a[0] + (b[0] - a[0]) * f); d.c.setAttribute("cy", a[1] + (b[1] - a[1]) * f);
      }
      raf = requestAnimationFrame(frame);
    }
    const wait = (ms, fn) => later.push(setTimeout(fn, ms));
    return {
      show(s) {
        clearLater(); dots.splice(0).forEach(d => d.c.remove());
        mode = s; rate = 700; note.textContent = "";
        show(hpa, s === 2);
        pods.forEach((p, i) => setPod(p, i < k8s.replicas, i < k8s.replicas, 1));
        pods.forEach(p => { p.ring.style.animation = "none"; p.live.setAttribute("opacity", 0); });
        if (s === 1) {
          // readiness every periodSeconds, liveness every periodSeconds (real periods)
          pods.slice(0, k8s.replicas).forEach(p => { p.ring.style.animation = ""; p.ring.style.animationDuration = `${k8s.readiness[1]}s`; });
          const blink = () => pods.slice(0, k8s.replicas).forEach(p => { p.live.setAttribute("opacity", 1); later.push(setTimeout(() => p.live.setAttribute("opacity", 0), 600)); });
          later.push(setInterval(blink, k8s.liveness[1] * 1000)); blink();
          note.textContent = L(`绿色脉冲：就绪探针 GET /health，每 ${k8s.readiness[1]} s · 紫色圈：存活探针，每 ${k8s.liveness[1]} s（实时速度）`, `Green pulse: readiness GET /health every ${k8s.readiness[1]} s · purple ring: liveness every ${k8s.liveness[1]} s (real time)`);
        }
        if (s === 2) {
          note.textContent = L("示意：按 hpa.yaml 的规则演示扩容，CPU 数值不是实测", "Illustration of the hpa.yaml rule; CPU values are not measured");
          let util = 40, n = k8s.replicas;
          const step = () => {
            util = Math.min(95, util + 9); rate = Math.max(160, rate - 90);
            if (util > k8s.hpa[2] && n < k8s.hpa[1]) {
              const p = pods[n++]; setPod(p, true, false, 1);
              wait(k8s.readiness[0] * 300, () => setPod(p, true, true, 1));
              util = Math.round(util * (n - 1) / n);
            }
            cpu.setAttribute("width", 110 * util / 100);
            cpu.setAttribute("fill", util > k8s.hpa[2] ? "#ffb27a" : "#b3f690");
            cpuText.textContent = L(`CPU ${util}% · ${n} 副本`, `CPU ${util}% · ${n} replicas`);
          };
          step(); later.push(setInterval(step, 900));
        }
        if (s === 3) {
          note.textContent = L("示意：kubectl set image 之后逐个替换，新副本就绪后才下线旧副本", "Illustration: after kubectl set image, pods are replaced one at a time; old ones leave only after new ones are ready");
          const n = k8s.replicas;
          for (let i = 0; i < n; i++) {
            const fresh = pods[n + i], old = pods[i], t0 = 600 + i * 2600;
            wait(t0, () => setPod(fresh, true, false, 2));
            wait(t0 + 1300, () => setPod(fresh, true, true, 2));
            wait(t0 + 1900, () => setPod(old, false, false, 1));
          }
        }
        cancelAnimationFrame(raf); raf = requestAnimationFrame(frame);
      },
      stop() { clearLater(); cancelAnimationFrame(raf); },
    };
  }

  // ------------------------------------------------------------ 4 · reproducibility and monitoring
  const IMG = L({api: "推理 API · FastAPI", gesture: "手势 · 批量", force: "指力 · 批量", force_change: "两日变化 · 批量", fatigue: "疲劳 · 批量"},
    {api: "Inference API · FastAPI", gesture: "Gesture · batch", force: "Force · batch", force_change: "Two-day change · batch", fatigue: "Fatigue · batch"});
  function repro(host) {
    const svg = svgRoot(host);
    const cardG = svgEl("g", {}, svg);
    svgEl("rect", {x: 14, y: 20, width: 330, height: 400, rx: 12, class: "box"}, cardG);
    text(cardG, 30, 48, L("模型卡 · gesture_model_card.json", "Model card · gesture_model_card.json"), "title");
    const rows = [[L("模型", "Model"), `${card.model} · ${card.trees}`], [L("特征", "Features"), `${card.features} · 24`], [L("窗口 / 步长", "Window / step"), `${card.window[0]} / ${card.window[1]}`],
      [L("类别", "Classes"), String(card.classes)], [L("训练用户", "Training users"), String(card.train_subjects)], [L("拒识阈值", "Reject threshold"), String(card.reject_threshold)],
      ["scikit-learn", card.sklearn], [L("文件大小", "File size"), `${(card.bytes / 1e6).toFixed(2)} MB`], [L("测试 macro-F1", "Test macro-F1"), card.macro_f1.toFixed(4)]];
    rows.forEach(([a, b], i) => { text(cardG, 30, 80 + i * 26, a, "mono"); text(cardG, 328, 80 + i * 26, b, "", {"text-anchor": "end", "font-size": 12.5}); });
    text(cardG, 30, 330, "SHA-256", "mono");
    const hashA = text(cardG, 30, 352, "", "mono mint", {"font-size": 11}), hashB = text(cardG, 30, 368, "", "mono mint", {"font-size": 11});
    const setHash = h => { hashA.textContent = h.slice(0, 32); hashB.textContent = h.slice(32); };
    const verdict = text(cardG, 30, 390, "", "title");
    const right = [0, 1, 2, 3].map(() => svgEl("g", {class: "fade hide"}, svg));
    // 0 · load-time check
    [[L("启动时", "At start-up"), L("读取模型文件 → 计算 SHA-256", "read model file → compute SHA-256")], [L("对比", "Compare"), L("与模型卡一致才加载", "load only if it matches the card")],
      [L("否则", "Otherwise"), L("拒绝启动，/health 报告未就绪", "refuse to start; /health reports not ready")], [L("版本", "Version"), L(`scikit-learn 也必须是 ${card.sklearn}`, `scikit-learn must also be ${card.sklearn}`)]]
      .forEach(([a, b], i) => { svgEl("rect", {x: 370, y: 40 + i * 70, width: 410, height: 56, rx: 9, class: "chip"}, right[0]); text(right[0], 386, 64 + i * 70, a, "title"); text(right[0], 386, 84 + i * 70, b, "mono"); });
    // 1 · images
    M.images.forEach((im, i) => {
      const y = 36 + i * 74, g = svgEl("g", {}, right[1]);
      svgEl("rect", {x: 370, y, width: 410, height: 60, rx: 9, class: im === "api" ? "chip on" : "chip"}, g);
      text(g, 386, y + 24, `deploy/${im}/Dockerfile`, "mono"); text(g, 386, y + 44, IMG[im] || im, "title");
      text(g, 766, y + 36, im === "api" ? L("HTTP 服务", "HTTP service") : L("原始文件 → 逐窗预测 + 汇总 + 图", "raw files → per-window predictions + summary + figures"), "mono", {"text-anchor": "end"});
    });
    // 2 · two platforms (final report, appendix A)
    text(right[2], 370, 56, L("同一份代码与种子，在两台机器上重跑", "Same code and seeds, re-run on two machines"), "title");
    [["Windows · Python 3.12", .7728, "#8fd3ff"], ["macOS M2 · Python 3.11", .7703, "#d5c8fc"]].forEach(([n, v, c], i) => {
      text(right[2], 370, 104 + i * 56, n, "mono");
      svgEl("rect", {x: 370, y: 112 + i * 56, width: 330 * v, height: 18, rx: 4, fill: c, class: "grow"}, right[2]);
      text(right[2], 780, 126 + i * 56, v.toFixed(4), "mono", {"text-anchor": "end"});
    });
    text(right[2], 370, 240, L("手势森林 macro-F1 相差 0.0025：树分裂处的浮点差异。", "Gesture forest macro-F1 differs by 0.0025: floating-point differences at tree splits."), "muted");
    text(right[2], 370, 262, L("其余模型两台机器的结果逐位一致。", "All other models are bit-identical on both machines."), "muted");
    text(right[2], 370, 300, L("来源：最终报告附录 A", "Source: final report, Appendix A"), "mono");
    // 3 · monitoring (values from the recorded response)
    text(right[3], 370, 50, L("GET /metrics · 这次请求之后", "GET /metrics · after this request"), "title");
    const share = R.predicted_share;
    [[L("请求 / 失败", "requests / failures"), "1 / 0"], [L("窗口数", "windows"), String(R.windows)], [L("每窗耗时", "time per window"), `${R.ms_per_window.toFixed(3)} ms`],
      [L("“未知”占比", "share 'unknown'"), pct(share.unknown, 0)], [L("低置信度占比", "low-confidence share"), pct(R.monitoring.low_confidence_share, 0)], [L("平均置信度", "mean confidence"), R.monitoring.mean_confidence.toFixed(3)]]
      .forEach(([a, b], i) => { text(right[3], 370, 80 + i * 24, a, "mono"); text(right[3], 780, 80 + i * 24, b, "", {"text-anchor": "end"}); });
    text(right[3], 370, 248, L("上线后要盯的信号", "What to watch in service"), "title");
    L(["输入漂移：静息 log-RMS 偏离训练记录（≥ 6 路超 3 SD 报警）", "“未知”占比持续上升 → 换人或电极移位", "设备：导联脱落、坏帧、丢样、静息 RMS", "定期用带标注的回放复查各类召回"],
      ["Input drift: rest log-RMS vs training (alarm if ≥ 6 channels are > 3 SD away)", "Rising 'unknown' share → new user or shifted electrodes", "Device: lead-off, bad frames, lost samples, rest RMS", "Re-check per-class recall with labelled replays"])
      .forEach((s, i) => text(right[3], 370, 276 + i * 24, "· " + s, "muted", {"font-size": 12.5}));
    function compute() {
      const target = card.sha256, t0 = performance.now(); verdict.textContent = ""; verdict.setAttribute("class", "title");
      const f = t => {
        const p = Math.min(1, (t - t0) / 1400), k = Math.floor(target.length * p);
        setHash(target.slice(0, k) + [...Array(target.length - k)].map(() => "0123456789abcdef"[Math.random() * 16 | 0]).join(""));
        if (p < 1) later.push(requestAnimationFrame(f));
        else { verdict.textContent = L("✓ 与模型卡一致 · 已加载", "✓ matches the model card · loaded"); verdict.setAttribute("class", "title mint"); }
      };
      later.push(requestAnimationFrame(f));
    }
    return {
      show(s) {
        clearLater();
        right.forEach((g, i) => show(g, i === s));
        if (s === 0) compute(); else { setHash(card.sha256); verdict.textContent = L("✓ 与模型卡一致 · 已加载", "✓ matches the model card · loaded"); verdict.setAttribute("class", "title mint"); }
      },
      stop: clearLater,
    };
  }

  const v = L;
  Stage([
    {id: "request", tab: v("一次预测", "One prediction"), eyebrow: "POST /gesture/predict-file · RECORDED RESPONSE", title: v("一次预测，从上传到 JSON", "One prediction, from upload to JSON"), build: request, steps: [
      {title: v("上传一份原始记录", "Upload a raw recording"), text: v(`客户端把一份 UCI 原始记录（${A.rows} 行 × ${A.channels} 路）POST 到 FastAPI 服务。这是测试用户 09，从未参与训练或选型。`, `The client POSTs a raw UCI recording (${A.rows} rows × ${A.channels} channels) to the FastAPI service. This is test user 09, never used in training or selection.`),
        facts: [[String(A.rows), v("行 · 约 5 s", "rows · about 5 s")], ["09", v("未见用户", "unseen user")]]},
      {title: v("先校验，再推理", "Validate before inference"), text: v("坏输入在进模型前就被挡住：形状、长度或数值不对返回 422。服务启动时核对模型文件的 SHA-256 和 scikit-learn 版本，与模型卡不一致就拒绝启动。", "Bad input is stopped before the model: wrong shape, length or values return 422. At start-up the service checks the model file's SHA-256 and the scikit-learn version against the model card and refuses to start on a mismatch."),
        facts: [["422", v("输入不合法", "invalid input")], [card.sha256.slice(0, 8) + "…", "SHA-256"]]},
      {title: v("逐窗给出答案", "One answer per window"), text: v(`按 200 点窗口、100 点步长切分，每窗算 24 个特征，交给随机森林。最高概率低于 ${card.reject_threshold} 时报“未知”，而不是硬猜。下方条带是这次请求真实返回的逐窗结果。`, `Windows of 200 samples with a step of 100, 24 features each, into the random forest. If the top probability is below ${card.reject_threshold} the answer is "unknown" instead of a guess. The strip shows the per-window answers this request actually returned.`),
        facts: [[String(R.windows), v("个窗口", "windows")], [`${R.ms_per_window.toFixed(2)} ms`, v("每窗耗时", "per window")]], ms: 8000},
      {title: v("返回 JSON", "JSON comes back"), text: v(`响应里有逐窗预测、类别占比和监控字段。带标注的 ${R.evaluation.windows} 个窗口<em>全部正确</em>；CI 的冒烟测试用同一份文件，要求至少 90%。`, `The response holds per-window predictions, class shares and monitoring fields. All ${R.evaluation.windows} labelled windows are <em>correct</em>; the CI smoke test sends the same file and requires at least 90%.`),
        facts: [[`${R.evaluation.windows} / ${R.evaluation.windows}`, v("标注窗口正确", "labelled windows right")], [pct(R.predicted_share.unknown, 0), v("判为“未知”", "called unknown")]]},
    ]},
    {id: "cicd", tab: "CI/CD", eyebrow: "GITHUB ACTIONS · .github/workflows/ci-cd.yml", title: v("每次推送：测试 → 打包 → 部署", "Every push: test → package → deploy"), build: cicd, steps: [
      {title: v("推送就触发", "A push triggers it"), text: v("推送到 main、提交 pull request 或手动运行，都会跑同一条流水线。同一分支的新推送会取消旧的运行。没有任何一步靠手工部署。", "A push to main, a pull request or a manual run all start the same pipeline. A newer push to the same branch cancels the older run. Nothing is deployed by hand."),
        facts: [["3", v("个作业，前一个通过才继续", "jobs, each needs the previous")]]},
      {title: "test", text: v(`装上固定版本的依赖，跑全部 <b>${M.tests}</b> 项测试，包括 API 测试和“网页与真实响应一致”的检查。`, `Install pinned dependencies and run all <b>${M.tests}</b> tests, including the API tests and the checks that the web pages match the real responses.`),
        facts: [[String(M.tests), v("项测试", "tests")], [String(M.test_files), v("个测试文件", "test files")]]},
      {title: "package", text: v("构建 API 镜像，启动容器，用 UCI 09 的记录做冒烟测试。推送到 main 时把镜像发布到 GitHub Container Registry，标签是 latest 和提交哈希。", "Build the API image, start a container and smoke-test it with the UCI 09 recording. On pushes to main, publish the image to GitHub Container Registry tagged latest and with the commit hash."),
        facts: [["latest + sha", v("镜像标签", "image tags")], ["≥ 90%", v("冒烟测试门槛", "smoke-test bar")]]},
      {title: "deploy", text: v(`在临时 kind 集群里应用 deploy/k8s（${k8s.replicas} 副本、探针、Service、HPA），等滚动更新完成，再经 Service 做同样的冒烟测试。配置了 KUBE_CONFIG 密钥时，main 分支还会部署到真实集群（如 EKS）；我们没有常驻的云实例。`, `Apply deploy/k8s (${k8s.replicas} replicas, probes, Service, HPA) to a temporary kind cluster, wait for the rollout, then smoke-test through the Service. With a KUBE_CONFIG secret, main also deploys to a real cluster such as EKS; we run no long-lived cloud instance.`),
        facts: [[String(k8s.replicas), v("个副本", "replicas")], ["kind", v("临时集群", "temporary cluster")]]},
    ]},
    {id: "k8s", tab: "Kubernetes", eyebrow: "deploy/k8s · DEPLOYMENT · SERVICE · HPA", title: v("服务在集群里怎样运行", "How the service runs in the cluster"), build: kube, steps: [
      {title: v("两个副本在 Service 后面", "Two replicas behind a Service"), text: v(`Deployment 运行 ${k8s.replicas} 个相同的 API 容器，以非 root 用户运行。Service 给它们一个固定地址，把请求轮流分给已就绪的副本。`, `The Deployment runs ${k8s.replicas} identical API containers as a non-root user. The Service gives them one stable address and spreads requests over the ready replicas.`),
        facts: [[String(k8s.replicas), v("个副本", "replicas")], [`:${k8s.service[0]} → :${k8s.service[1]}`, "Service"]]},
      {title: v("探针决定接不接流量", "Probes decide who gets traffic"), text: v(`就绪探针每 ${k8s.readiness[1]} s 调一次 /health，模型没加载好就不分流量；存活探针每 ${k8s.liveness[1]} s 检查一次，卡死就重启。每个容器申请 ${k8s.requests}，上限 ${k8s.limits.replace(/"/g, "")}。`, `The readiness probe calls /health every ${k8s.readiness[1]} s, so no traffic arrives before the model is loaded; the liveness probe checks every ${k8s.liveness[1]} s and restarts a stuck container. Each container requests ${k8s.requests}, limit ${k8s.limits.replace(/"/g, "")}.`),
        facts: [[`${k8s.readiness[0]} / ${k8s.readiness[1]} s`, v("就绪：首次延迟 / 周期", "readiness: delay / period")], [`${k8s.liveness[0]} / ${k8s.liveness[1]} s`, v("存活：首次延迟 / 周期", "liveness: delay / period")]], ms: 9000},
      {title: v("负载高时自动扩容（示意）", "Scale out under load (illustration)"), text: v(`HPA 盯住平均 CPU：超过 ${k8s.hpa[2]}% 就加副本，最多 ${k8s.hpa[1]} 个，负载降下来再缩回 ${k8s.hpa[0]} 个。新副本要先通过就绪探针才接流量。<b>动画只演示规则，CPU 数值不是实测。</b>`, `The HPA watches mean CPU: above ${k8s.hpa[2]}% it adds replicas, up to ${k8s.hpa[1]}, and shrinks back to ${k8s.hpa[0]} when load drops. New replicas must pass readiness first. <b>The animation shows the rule; CPU values are not measured.</b>`),
        facts: [[`${k8s.hpa[0]}–${k8s.hpa[1]}`, v("副本范围", "replica range")], [`${k8s.hpa[2]}%`, v("CPU 目标", "CPU target")]], ms: 8000},
      {title: v("滚动更新（示意）", "Rolling update (illustration)"), text: v("发布新镜像时（kubectl set image），新副本先启动并通过就绪探针，旧副本才下线，服务不中断。CI 的 deploy 作业用 rollout status 等待这一过程完成。", "For a new image (kubectl set image), new replicas start and pass readiness before old ones leave, so the service never stops. The CI deploy job waits for this with rollout status."),
        facts: [["0", v("中断", "downtime")], ["rollout status", v("CI 等待完成", "CI waits for it")]], ms: 8000},
    ]},
    {id: "repro", tab: v("复现与监控", "Reproduce & monitor"), eyebrow: "MODEL CARD · DOCKER · /metrics", title: v("可复现，可监控", "Reproducible and observable"), build: repro, steps: [
      {title: v("模型卡把文件钉住", "The model card pins the file"), text: v("每个模型都有模型卡：SHA-256、库版本、超参数、训练划分和测试指标。服务和批量镜像加载前都会核对，文件被换过就拒绝。", "Every model has a card: SHA-256, library versions, hyper-parameters, training split and test metrics. The service and batch images check it before loading and refuse a changed file."),
        facts: [[`${(card.bytes / 1e6).toFixed(2)} MB`, v("手势模型", "gesture model")], [card.sklearn, "scikit-learn"]]},
      {title: v(`${M.images.length} 个镜像`, `${M.images.length} images`), text: v("4 个批量镜像：把原始文件放进去，得到逐窗预测、汇总和图。第 5 个是推理 API。每个实验一条命令就能重跑。", "Four batch images: put raw files in, get per-window predictions, summaries and figures. The fifth is the inference API. Each experiment re-runs with one command."),
        facts: [[String(M.images.length), v("个 Dockerfile", "Dockerfiles")]]},
      {title: v("换平台再跑一遍", "Re-run on another platform"), text: v("同一份代码和种子在 Windows 和 macOS M2 上重跑。手势森林只差 0.0025（树分裂处的浮点差异），其余模型逐位一致。", "The same code and seeds re-run on Windows and macOS M2. The gesture forest differs by 0.0025 (floating-point differences at tree splits); every other model is bit-identical."),
        facts: [["0.7728", "Windows"], ["0.7703", "macOS M2"]]},
      {title: v("上线后看什么", "What to watch in service"), text: v("/metrics 从启动起累计请求、失败、窗口数、每窗耗时、各类占比、“未知”和低置信度占比。右侧数值来自上面那次真实请求。持续上线时还要看输入漂移和设备状态。", "/metrics counts requests, failures, windows, time per window, class shares and the share of unknown and low-confidence windows since start-up. The values on the right come from the real request above. In continuous service, also watch input drift and device health."),
        facts: [[pct(R.predicted_share.unknown, 0), v("“未知”占比", "unknown share")], [R.monitoring.mean_confidence.toFixed(3), v("平均置信度", "mean confidence")]]},
    ]},
  ], {tabs: document.getElementById("views"), stage});
})();
