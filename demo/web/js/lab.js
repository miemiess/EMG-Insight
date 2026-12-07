"use strict";
const labHeader = document.querySelector(".labHeader");
const currentLab = labHeader.dataset.lab;
const labRoutes = [
  ["project", "project.html", "项目全览", "M3 3h6v6H3zM13 3h6v6h-6zM3 13h6v6H3zM13 13h6v6h-6z"],
  ["gesture", "index.html", "手势信号", "M1 12h4l3-7 3 14 3-12 2 5h5"],
  ["force", "force.html", "指力预测", "M2 16h3v-4h3v-5h3v9h3V4h3v12h3"],
  ["fatigue", "fatigue.html", "肌肉疲劳", "M1 6l3 9 3-10 3 11 3-8 3 6 2-3h3"],
  ["device", "device.html", "自制设备", "M6 5h10v12H6zM9 2v3M13 2v3M9 17v3M13 17v3M3 9h3M3 13h3M16 9h3M16 13h3"],
  ["mlops", "mlops.html", "部署运维", "M4 15a4 4 0 0 1 1-7.9A5 5 0 0 1 14.6 6 4 4 0 1 1 16 15zM11 10v8M8 15l3 3 3-3"],
];
labHeader.innerHTML = '<div class="brand"><b>∿</b> EMGInsight</div><nav class="labNav" aria-label="切换实验台">' +
  labRoutes.map(([id, url, name, d]) => `<a href="${url}" data-lab="${id}" ${id === currentLab ? 'aria-current="page"' : ""}><svg viewBox="0 0 22 22" aria-hidden="true"><path d="${d}"/></svg>${name}</a>`).join("") +
  '</nav><a class="presentLink" href="present.html" title="English presentation · 13 min · press → to advance, ` for the console">▶ Presentation</a>' +
  `<button class="langSwitch" type="button" translate="no" title="中文 / English" aria-label="中文 / English"><span${I18N.lang === "zh" ? ' aria-current="true"' : ""}>中</span><span${I18N.lang === "en" ? ' aria-current="true"' : ""}>EN</span></button>` +
  '<small id="sourceMode">' + ({force:"putEMG / 离线回放",gesture:"UCI / 离线回放",fatigue:"Zenodo / 离线回放",project:"报告 + results / 全部内容",device:"S01 + UCI / 汇总结果",mlops:"FastAPI · Docker · Kubernetes"})[currentLab] + '</small>';
labHeader.querySelector(".langSwitch").addEventListener("click", () => I18N.set(I18N.lang === "en" ? "zh" : "en"));

// 保留原有 force.html#development 与空哈希入口，模型和视图均可分享。
function modelRoute() {
  const [key, view] = location.hash.slice(1).split("/");
  const model = currentLab === "fatigue" ? "fatigue" : ["levels","change"].includes(key) ? key : "continuous";
  const training = key === "training" || view === "training";
  return {model, training, development: !training && (key === "development" || view === "development"), view: training ? "training" : (key === "development" || view === "development") ? "development" : "replay"};
}
