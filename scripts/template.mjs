// HTML 模板：只负责骨架与静态文案，列表由 assets/js/app.js 依据内嵌数据渲染。
const esc = (s) =>
  String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const head = ({ root, stamp, title, desc }) => `<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover" />
<title>${esc(title)}</title>
<meta name="description" content="${esc(desc)}" />
<meta name="theme-color" content="#05060d" />
<meta name="color-scheme" content="dark" />
<meta name="mobile-web-app-capable" content="yes" />
<meta name="apple-mobile-web-app-capable" content="yes" />
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent" />
<meta name="apple-mobile-web-app-title" content="模型指南" />
<link rel="manifest" href="${root}manifest.webmanifest" />
<link rel="icon" href="${root}assets/icons/icon.svg" type="image/svg+xml" />
<link rel="apple-touch-icon" href="${root}assets/icons/icon-192.png" />
<link rel="stylesheet" href="${root}assets/css/style.css?v=${stamp}" />
</head>`;

const weightPanel = (dims) => `
<section class="panel glass" aria-labelledby="w-title">
  <div class="panel-head">
    <h2 id="w-title">排名权重</h2>
    <span class="panel-note">综合得分 = 六维加权 · 满分 100</span>
  </div>
  <div class="wbar" role="img" aria-label="权重占比：${dims.map((d) => `${d.label} ${Math.round(d.weight * 100)}%`).join("、")}">
    ${dims.map((d) => `<i style="width:${(d.weight * 100).toFixed(0)}%;background:${d.color}" title="${d.label} ${Math.round(d.weight * 100)}%"></i>`).join("")}
  </div>
  <ul class="wlegend">
    ${dims
      .map(
        (d) =>
          `<li><span class="dot" style="background:${d.color}"></span><b>${d.label}</b><em>${Math.round(d.weight * 100)}%</em><small>${d.hint}</small></li>`
      )
      .join("")}
  </ul>
</section>`;

const stat = (value, label) => `<div class="stat"><b>${value}</b><span>${label}</span></div>`;

export function renderPage({ payload, root = "./", archived = null, date, stamp }) {
  const { meta, models, dims } = payload;
  const cn = models.filter((m) => m.region === "cn").length;
  const global = models.length - cn;
  const isArchive = Boolean(archived);

  const json = JSON.stringify(payload).replace(/</g, "\\u003c");

  return `${head({
    root,
    stamp,
    title: isArchive ? `大模型使用指南 · 归档 ${date}` : "大模型使用指南",
    desc: "国内外主流大模型的效果、性价比、价格与订阅对比，按 45/30/8/8/6/3 权重自动排名，每周一 12:00 更新。",
  })}
<body>
<div class="aurora" aria-hidden="true"></div>
<svg class="defs" aria-hidden="true" focusable="false"><defs>
  <linearGradient id="ringGrad" x1="0" y1="0" x2="1" y2="1">
    <stop offset="0" stop-color="#22d3ee" /><stop offset=".5" stop-color="#4f7cff" /><stop offset="1" stop-color="#a855f7" />
  </linearGradient>
</defs></svg>

<header class="topbar">
  <a class="brand" href="${root}index.html"><span class="brand-dot"></span>大模型使用指南</a>
  <span class="ver">v${esc(meta.version)} · ${esc(date)}</span>
</header>

<main class="wrap">
  ${isArchive ? `<div class="banner arch">正在查看归档版本 <b>${esc(date)}</b><a href="${root}index.html">返回最新版 →</a></div>` : ""}
  ${meta.mode === "mock" ? `<div class="banner mock"><b>框架演示版</b>当前数据为 MOCK 示例，非真实报价与评测，请勿作为选型依据。</div>` : ""}

  <section class="hero">
    <p class="eyebrow">LLM GUIDE · 每周一 12:00 更新</p>
    <h1>国内外大模型<br /><span class="grad">效果 · 性价比 · 价格</span></h1>
    <p class="lede">收录国内与海外主流模型，API 与订阅价格同页对比，按固定权重自动排名。</p>
    <div class="stats">
      ${stat(models.length, "收录模型")}
      ${stat(`${cn} / ${global}`, "国内 / 国外")}
      ${stat(esc(date), "数据日期")}
      ${stat("周一 12:00", "下次更新（北京时间）")}
    </div>
  </section>

  ${weightPanel(dims)}

  <section class="controls" aria-label="筛选与排序">
    <label class="search">
      <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="7" /><path d="m20 20-3.6-3.6" /></svg>
      <input id="q" type="search" placeholder="搜索模型 / 厂商" autocomplete="off" enterkeyhint="search" />
    </label>
    <div class="filter-row">
      <div class="chips" id="region" role="group" aria-label="地区">
        <button class="chip on" data-v="all" aria-pressed="true">全部</button>
        <button class="chip" data-v="cn" aria-pressed="false">国内</button>
        <button class="chip" data-v="global" aria-pressed="false">国外</button>
      </div>
      <div class="chips" id="sort" role="group" aria-label="排序">
        <button class="chip on" data-v="total" aria-pressed="true">综合排名</button>
        <button class="chip" data-v="effect" aria-pressed="false">效果</button>
        <button class="chip" data-v="cost" aria-pressed="false">性价比</button>
        <button class="chip" data-v="speed" aria-pressed="false">速度</button>
      </div>
    </div>
  </section>

  <p class="count" id="count" aria-live="polite"></p>
  <section class="grid" id="list"></section>

  <section class="panel glass method" aria-labelledby="m-title">
    <div class="panel-head"><h2 id="m-title">方法与规则</h2></div>
    <ul>
      <li><b>综合得分</b>：六维评分按 45 / 30 / 8 / 8 / 6 / 3 加权，满分 100，build 时计算并冻结。</li>
      <li><b>数据来源</b>：仅抓取公开网页，遵守 robots.txt；每条记录标注来源与置信度。</li>
      <li><b>待核实</b>：拿不到的价格或参数留空显示「待核实」，不估算、不编造。</li>
      <li><b>更新节奏</b>：每周一 12:00（北京时间）自动更新，旧版本归档到 archive/。</li>
    </ul>
  </section>
</main>

<footer class="foot">
  <p>大模型使用指南 · 个人项目</p>
  <p><a href="${root}archive/index.html">历史归档</a><span>·</span><span>当前版本 ${esc(date)}</span></p>
</footer>

<noscript><p class="banner mock">需要启用 JavaScript 才能显示模型列表。</p></noscript>

<script id="app-data" type="application/json">${json}</script>
<script src="${root}assets/js/app.js?v=${stamp}" defer></script>
</body>
</html>
`;
}

export function renderArchiveList(dates, { root = "../" } = {}) {
  const items = dates
    .map((d) => `<li><a href="./${esc(d)}.html"><b>${esc(d)}</b><span>查看快照 →</span></a></li>`)
    .join("");
  return `${head({
    root,
    stamp: "arch",
    title: "历史归档 · 大模型使用指南",
    desc: "大模型使用指南历史版本归档。",
  })}
<body>
<div class="aurora" aria-hidden="true"></div>
<header class="topbar">
  <a class="brand" href="../index.html"><span class="brand-dot"></span>大模型使用指南</a>
  <span class="ver">归档</span>
</header>
<main class="wrap">
  <section class="hero">
    <p class="eyebrow">ARCHIVE</p>
    <h1>历史<span class="grad">归档</span></h1>
    <p class="lede">每周一更新后各版本快照，自包含可离线打开。</p>
  </section>
  <ul class="archive-list glass">${items || "<li class='empty'>暂无归档</li>"}</ul>
</main>
<footer class="foot">
  <p><a href="../index.html">← 返回最新版</a></p>
</footer>
</body>
</html>
`;
}
