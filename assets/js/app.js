// 前端渲染：读取页面内嵌 JSON，负责筛选、排序、卡片渲染与 SW 注册。零依赖。
(() => {
  "use strict";

  const dataEl = document.getElementById("app-data");
  if (!dataEl) return;
  const DATA = JSON.parse(dataEl.textContent);
  const models = DATA.models || [];
  const dims = DATA.dims || [];

  const dom = {
    list: document.getElementById("list"),
    count: document.getElementById("count"),
    q: document.getElementById("q"),
    region: document.getElementById("region"),
    sort: document.getElementById("sort"),
  };
  if (!dom.list) return;

  const state = { q: "", region: "all", sort: "total" };

  const SORTS = {
    total: (a, b) => b.total - a.total,
    effect: (a, b) => b.scores.effect - a.scores.effect,
    cost: (a, b) => b.scores.cost - a.scores.cost,
    speed: (a, b) => b.scores.speed - a.scores.speed,
  };
  const SORT_LABEL = { total: "综合排名", effect: "效果", cost: "性价比", speed: "速度" };
  const REGION_LABEL = { cn: "国内", global: "国外" };
  const CONF_LABEL = {
    high: "置信度 高",
    medium: "置信度 中",
    low: "置信度 低",
    unverified: "待核实",
    mock: "MOCK 示例",
  };

  const esc = (s) =>
    String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  function money(n, cur) {
    const v = Number(n);
    const num = Number.isFinite(v) ? (Number.isInteger(v) ? String(v) : String(+v.toFixed(2))) : "?";
    return (cur === "CNY" ? "¥" : "$") + num;
  }

  const fmtCtx = (n) => (n == null ? "—" : n >= 1e6 ? `${+(n / 1e6).toFixed(1)}M` : `${Math.round(n / 1000)}K`);

  function ring(total) {
    const r = 15.5;
    const c = +(2 * Math.PI * r).toFixed(2);
    const off = +(c * (1 - Math.max(0, Math.min(100, total)) / 100)).toFixed(2);
    return `<svg class="ring" viewBox="0 0 40 40" aria-hidden="true"><circle class="ring-bg" cx="20" cy="20" r="${r}"/><circle class="ring-fg" cx="20" cy="20" r="${r}" stroke-dasharray="${c}" stroke-dashoffset="${off}" transform="rotate(-90 20 20)"/></svg>`;
  }

  function apiPrice(p) {
    if (!p) return `<span class="tbd">待核实</span>`;
    return `${money(p.input, p.currency)} 入 / ${money(p.output, p.currency)} 出`;
  }

  function subPrice(s) {
    if (!s) return `<span class="tbd">待核实</span>`;
    return `${esc(s.name)} · ${money(s.monthly, s.currency)}<small>/月</small>`;
  }

  function card(m, i) {
    const dimsHtml = dims
      .map((d) => {
        const v = Math.max(0, Math.min(100, Number(m.scores?.[d.key] ?? 0)));
        return `<li><span class="dl">${esc(d.label)}</span><span class="dt"><i style="width:${v}%;background:${d.color}"></i></span><span class="dv">${v}</span></li>`;
      })
      .join("");

    const conf = m.confidence in CONF_LABEL ? m.confidence : "unverified";
    const src = m.source || {};
    const srcText = src.url
      ? `<a href="${esc(src.url)}" target="_blank" rel="noopener noreferrer nofollow">${esc(src.label || src.url)}</a>`
      : esc(src.label || "未标注");

    return `<article class="card glass" style="--i:${Math.min(i, 8)}">
  <div class="card-top">
    <span class="rank${i < 3 ? " top" : ""}">${i + 1}</span>
    <div class="id">
      <h3 class="name">${esc(m.name)}</h3>
      <p class="vendor">${esc(m.vendor)} · 上下文 ${fmtCtx(m.context)}</p>
    </div>
    <div class="ring-wrap" role="img" aria-label="综合得分 ${Number(m.total).toFixed(1)}">${ring(m.total)}<span class="score">${Number(m.total).toFixed(1)}</span></div>
  </div>
  <div class="badges">
    <span class="tag ${esc(m.region)}">${REGION_LABEL[m.region] || esc(m.region)}</span>
    <span class="tag ${conf === "mock" ? "mock" : "conf-" + conf}">${CONF_LABEL[conf]}</span>
  </div>
  <ul class="dims">${dimsHtml}</ul>
  <div class="price-row">
    <div class="price"><span class="pl">API · 每百万 tokens</span><span class="pv">${apiPrice(m.pricing?.api)}</span></div>
    <div class="price"><span class="pl">订阅</span><span class="pv">${subPrice(m.pricing?.subscription)}</span></div>
  </div>
  ${m.notes ? `<p class="notes">${esc(m.notes)}</p>` : ""}
  <p class="src">来源：${srcText}${src.fetchedAt ? ` · 抓取于 ${esc(src.fetchedAt)}` : ""}</p>
</article>`;
  }

  function render() {
    const q = state.q.trim().toLowerCase();
    const list = models
      .filter((m) => state.region === "all" || m.region === state.region)
      .filter((m) => !q || `${m.name} ${m.vendor}`.toLowerCase().includes(q))
      .sort(SORTS[state.sort] || SORTS.total);

    dom.list.innerHTML = list.length
      ? list.map(card).join("")
      : `<div class="empty-card">没有匹配的模型。换个关键词或筛选条件试试。</div>`;
    if (dom.count) dom.count.innerHTML = `显示 <b>${list.length}</b> / ${models.length} 个模型 · 按${SORT_LABEL[state.sort]}排序`;
  }

  function bindChips(group, key) {
    if (!group) return;
    group.addEventListener("click", (e) => {
      const btn = e.target.closest(".chip");
      if (!btn) return;
      state[key] = btn.dataset.v;
      group.querySelectorAll(".chip").forEach((c) => {
        const on = c === btn;
        c.classList.toggle("on", on);
        c.setAttribute("aria-pressed", String(on));
      });
      render();
    });
  }

  bindChips(dom.region, "region");
  bindChips(dom.sort, "sort");
  dom.q?.addEventListener("input", () => {
    state.q = dom.q.value;
    render();
  });

  render();

  // PWA：以脚本自身位置推导站点根，兼容 index 与 archive/*.html
  const self = document.currentScript;
  if ("serviceWorker" in navigator && self && /^https?:$/.test(location.protocol)) {
    const swUrl = new URL("../../sw.js", self.src).href;
    navigator.serviceWorker.register(swUrl).catch(() => {});
  }
})();
