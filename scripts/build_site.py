#!/usr/bin/env python3
"""站点构建入口（校验 models → 校验 sources → 排名 → 校验 rankings → 渲染 index 与归档快照）。

每次运行依次：
  1. 读 data/models.schema.json 校验 data/models.json，不通过直接退出 1；
  2. 读 data/sources.schema.json 校验 data/sources.json，不通过退出 1；
  3. 调用 scripts/ranking.py 复算排名并写入 data/rankings.json；
  4. 读 data/rankings.schema.json 校验刚生成的排名数据，不通过退出 1；
  5. 用 models.json + rankings.json 渲染 index.html 与 archive/YYYY-MM-DD.html（北京时间日期）：
     - 榜单头部写明「榜单置信度：low（含 N 个低置信模型）」并解释保守口径；
     - 每个模型卡片单独标出自己的 confidence 与 status（pending 标「待核实」）；
     - 来源 URL 命中 example.com 或 /mock/ 路径时标注「MOCK 占位」。
"""
from __future__ import annotations

import html
import json
import sys
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from string import Template
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_FILE = ROOT / "data" / "models.schema.json"
MODELS_FILE = ROOT / "data" / "models.json"
SOURCES_SCHEMA_FILE = ROOT / "data" / "sources.schema.json"
SOURCES_FILE = ROOT / "data" / "sources.json"
RANKINGS_SCHEMA_FILE = ROOT / "data" / "rankings.schema.json"
INDEX_FILE = ROOT / "index.html"
ARCHIVE_DIR = ROOT / "archive"

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ranking  # noqa: E402

DIM_LABELS = {
    "effect": "效果",
    "cost": "性价比",
    "speed": "速度",
    "stability": "稳定性",
    "ecosystem": "生态",
    "privacy": "隐私",
}
TYPE_LABELS = {"api": "API", "subscription": "订阅", "both": "API + 订阅"}
CONF_LABELS = {"high": "high", "medium": "medium", "low": "low"}
CURRENCY_SYMBOLS = {"USD": "$", "CNY": "¥", "EUR": "€"}

PAGE_TEMPLATE = Template(
    """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>$title</title>
<meta name="description" content="大模型使用指南：按场景查看模型排名、权重、置信度与来源。当前为 MOCK 占位数据。">
<meta name="theme-color" content="#05060d">
$head_links
<style>
$css
</style>
</head>
<body>
<div class="wrap">
$body
</div>
$script
</body>
</html>
"""
)

PAGE_CSS = """
:root{color-scheme:dark;--bg:#05060d;--text:#eef2ff;--muted:#9aa5c3;--faint:#6b7594;--line:rgba(255,255,255,.10);--glass:linear-gradient(165deg,rgba(255,255,255,.075),rgba(255,255,255,.02));--cyan:#67e8f9;--indigo:#818cf8;--purple:#c084fc;--radius:18px;}
*{box-sizing:border-box;}
html,body{margin:0;background:var(--bg);color:var(--text);font-family:ui-sans-serif,system-ui,-apple-system,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;-webkit-font-smoothing:antialiased;}
body{min-height:100dvh;background-image:radial-gradient(620px 420px at 12% -6%,rgba(103,232,249,.11),transparent 62%),radial-gradient(720px 480px at 96% 0%,rgba(192,132,252,.11),transparent 62%);background-attachment:fixed;}
a{color:var(--cyan);}
.wrap{width:100%;max-width:900px;margin:0 auto;padding:18px 14px 36px;}
.glass{background:var(--glass);border:1px solid var(--line);border-radius:var(--radius);backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px);}
.hero{padding:6px 2px 2px;}
.eyebrow{display:flex;flex-wrap:wrap;gap:8px;align-items:center;}
.pill{display:inline-flex;align-items:center;padding:3px 9px;border-radius:999px;border:1px solid var(--line);background:rgba(255,255,255,.04);font-size:11.5px;line-height:1.5;color:var(--muted);letter-spacing:.02em;text-decoration:none;}
.pill.mock{color:#f0abfc;border-color:rgba(192,132,252,.45);border-style:dashed;background:rgba(192,132,252,.08);}
h1{margin:12px 0 8px;font-size:clamp(26px,7vw,38px);line-height:1.15;letter-spacing:-.02em;}
h1 .grad{background:linear-gradient(92deg,#67e8f9,#818cf8 46%,#c084fc);-webkit-background-clip:text;background-clip:text;color:transparent;}
.lead{margin:0;color:var(--muted);font-size:13.5px;line-height:1.75;}
.meta-row{display:flex;flex-wrap:wrap;gap:6px 14px;margin-top:12px;font-size:12px;line-height:1.6;color:var(--faint);}
.meta-row b{color:var(--muted);font-weight:600;}
.guide{padding:14px 16px;margin-top:14px;}
.guide h2{margin:0 0 8px;font-size:14px;letter-spacing:.01em;}
.guide ul{margin:0;padding-left:18px;color:var(--muted);font-size:12.5px;line-height:1.85;}
.guide li+li{margin-top:3px;}
.guide b{color:var(--text);font-weight:600;}
.tabs{position:sticky;top:0;z-index:20;display:flex;gap:8px;overflow-x:auto;padding:12px 2px;margin:10px -2px 0;background:linear-gradient(180deg,rgba(5,6,13,.97) 62%,rgba(5,6,13,0));backdrop-filter:blur(10px);-webkit-backdrop-filter:blur(10px);scrollbar-width:none;-webkit-overflow-scrolling:touch;}
.tabs::-webkit-scrollbar{display:none;}
.tab{flex:0 0 auto;appearance:none;cursor:pointer;padding:8px 13px;border-radius:999px;border:1px solid var(--line);background:rgba(255,255,255,.035);color:var(--muted);font:inherit;font-size:13px;line-height:1.4;white-space:nowrap;transition:color .15s,border-color .15s,background .15s;}
.tab:hover{color:var(--text);}
.tab[aria-selected="true"]{color:#06101c;background:linear-gradient(92deg,#67e8f9,#a5b4fc);border-color:transparent;font-weight:600;box-shadow:0 0 18px rgba(103,232,249,.25);}
.tab:focus-visible{outline:2px solid var(--cyan);outline-offset:2px;}
.panel{margin-top:6px;}
.panel[hidden]{display:none;}
.rank-head{padding:16px;}
.rank-head h2{margin:0;font-size:20px;line-height:1.3;display:flex;align-items:baseline;gap:8px;flex-wrap:wrap;}
.scenario-id{font-size:11px;color:var(--faint);font-family:ui-monospace,SFMono-Regular,Consolas,monospace;border:1px solid var(--line);padding:1px 6px;border-radius:6px;font-weight:400;}
.conf-line{margin:10px 0 0;font-size:14px;line-height:1.7;}
.conf-note{margin:4px 0 0;font-size:12px;color:var(--faint);line-height:1.7;}
.weights{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px;}
.chip{font-size:11px;line-height:1.5;color:var(--muted);padding:3px 8px;border-radius:8px;background:rgba(255,255,255,.04);border:1px solid rgba(255,255,255,.06);}
.chip.zero{color:var(--faint);opacity:.75;}
.badge{display:inline-flex;align-items:center;padding:2px 8px;border-radius:999px;font-size:11.5px;line-height:1.55;border:1px solid transparent;white-space:nowrap;vertical-align:baseline;}
.conf-high{color:#6ee7b7;background:rgba(52,211,153,.12);border-color:rgba(52,211,153,.35);}
.conf-medium{color:#a5b4fc;background:rgba(129,140,248,.14);border-color:rgba(129,140,248,.38);}
.conf-low{color:#fcd34d;background:rgba(251,191,36,.12);border-color:rgba(251,191,36,.38);}
.status-pending{color:#fdba74;background:rgba(251,146,60,.13);border-color:rgba(251,146,60,.4);}
.status-verified{color:#7dd3fc;background:rgba(56,189,248,.10);border-color:rgba(56,189,248,.3);}
.badge-mock{color:#f0abfc;background:rgba(192,132,252,.10);border-color:rgba(192,132,252,.45);border-style:dashed;}
.badge-down{color:#fda4af;background:rgba(251,113,133,.12);border-color:rgba(251,113,133,.4);}
details.tech{margin-top:10px;font-size:12px;color:var(--faint);}
details.tech summary{cursor:pointer;color:var(--muted);font-size:12px;width:fit-content;}
details.tech summary:focus-visible{outline:2px solid var(--cyan);outline-offset:2px;}
.tech-grid{margin-top:8px;display:grid;gap:4px;font-family:ui-monospace,SFMono-Regular,Consolas,monospace;font-size:11px;line-height:1.65;word-break:break-all;}
.tech-grid span{color:var(--faint);margin-right:6px;}
.cards{list-style:none;margin:12px 0 0;padding:0;display:grid;gap:12px;}
.model-card{padding:14px 16px;}
.card-top{display:flex;align-items:flex-start;gap:12px;}
.rank-no{flex:0 0 auto;width:38px;height:38px;border-radius:12px;display:grid;place-items:center;font-weight:700;font-size:15px;color:#06101c;background:linear-gradient(135deg,#67e8f9,#a5b4fc);box-shadow:0 0 16px rgba(103,232,249,.22);}
.rank-no.r2{background:linear-gradient(135deg,#a5b4fc,#c084fc);}
.rank-no.r3{background:linear-gradient(135deg,#c084fc,#f0abfc);}
.card-title{flex:1 1 auto;min-width:0;}
.card-title h3{margin:0;font-size:17px;line-height:1.35;}
.card-sub{margin:2px 0 0;font-size:12px;color:var(--faint);line-height:1.5;}
.total{flex:0 0 auto;text-align:right;}
.total b{display:block;font-size:24px;line-height:1.05;letter-spacing:-.02em;font-variant-numeric:tabular-nums;background:linear-gradient(92deg,#67e8f9,#c084fc);-webkit-background-clip:text;background-clip:text;color:transparent;}
.total span{font-size:10.5px;color:var(--faint);letter-spacing:.04em;}
.badges{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px;}
.dims{display:grid;gap:6px;margin-top:12px;}
.dim{display:grid;grid-template-columns:48px 1fr minmax(92px,auto);align-items:center;gap:8px;}
.dim-name{font-size:12px;color:var(--muted);white-space:nowrap;}
.dim-track{height:7px;border-radius:99px;background:rgba(255,255,255,.07);overflow:hidden;}
.dim-fill{height:100%;border-radius:99px;background:linear-gradient(90deg,#67e8f9,#818cf8 60%,#c084fc);opacity:.9;}
.dim.zero .dim-fill{opacity:.22;}
.dim-val{text-align:right;font-size:10.5px;color:var(--faint);line-height:1.4;white-space:nowrap;font-variant-numeric:tabular-nums;}
.dim-val b{display:block;font-size:12.5px;color:var(--text);font-weight:600;}
.pricing{margin:12px 0 0;padding-top:10px;border-top:1px dashed rgba(255,255,255,.09);font-size:12px;color:var(--muted);line-height:1.7;}
.model-note{margin:6px 0 0;font-size:12px;color:#fcd34d;line-height:1.65;}
.sources{margin-top:9px;font-size:12px;}
.sources-label{display:block;color:var(--faint);margin-bottom:4px;}
.sources ul{list-style:none;margin:0;padding:0;display:grid;gap:4px;}
.sources li{display:flex;flex-wrap:wrap;gap:6px;align-items:center;line-height:1.5;}
.sources a{word-break:break-all;text-decoration:none;border-bottom:1px solid rgba(103,232,249,.3);}
.muted{color:var(--faint);}
.excluded{margin:10px 2px 0;font-size:12px;color:var(--faint);line-height:1.7;}
.excluded b{color:var(--muted);}
.footer{margin-top:22px;padding-top:14px;border-top:1px solid rgba(255,255,255,.07);font-size:11.5px;line-height:1.8;color:var(--faint);}
.footer a{color:var(--muted);}
@media (min-width:720px){.wrap{padding:26px 20px 44px;}.rank-head{padding:18px 20px;}.model-card{padding:16px 20px;}}
@media (prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important;scroll-behavior:auto!important;}}
""".strip()

TABS_JS = """
(function () {
  var tabs = Array.prototype.slice.call(document.querySelectorAll('[role="tab"]'));
  var panels = Array.prototype.slice.call(document.querySelectorAll('[role="tabpanel"]'));
  if (!tabs.length) return;
  function activate(id) {
    tabs.forEach(function (t) {
      var on = t.getAttribute('data-scenario') === id;
      t.setAttribute('aria-selected', on ? 'true' : 'false');
      t.tabIndex = on ? 0 : -1;
      if (on && t.scrollIntoView) t.scrollIntoView({ block: 'nearest', inline: 'center' });
    });
    panels.forEach(function (p) {
      p.hidden = p.getAttribute('data-scenario') !== id;
    });
  }
  tabs.forEach(function (t, i) {
    t.addEventListener('click', function () { activate(t.getAttribute('data-scenario')); });
    t.addEventListener('keydown', function (e) {
      var next = null;
      if (e.key === 'ArrowRight') next = tabs[(i + 1) % tabs.length];
      else if (e.key === 'ArrowLeft') next = tabs[(i - 1 + tabs.length) % tabs.length];
      else if (e.key === 'Home') next = tabs[0];
      else if (e.key === 'End') next = tabs[tabs.length - 1];
      if (next) {
        e.preventDefault();
        next.focus();
        activate(next.getAttribute('data-scenario'));
      }
    });
  });
  var hash = (location.hash || '').slice(1);
  if (hash && tabs.some(function (t) { return t.getAttribute('data-scenario') === hash; })) activate(hash);
})();
""".strip()

SW_JS = """
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", function () {
      navigator.serviceWorker.register("./sw.js").catch(function () {});
    });
  }
""".strip()


def load_json(path: Path) -> dict:
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def validate(document: dict, schema: dict) -> list[str]:
    from jsonschema import Draft202012Validator, FormatChecker

    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    errors = sorted(validator.iter_errors(document), key=lambda e: [str(p) for p in e.absolute_path])
    return [f"{'/'.join(str(p) for p in e.absolute_path) or '<root>'}: {e.message}" for e in errors]


def esc(value) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def fmt_num(value) -> str:
    if value is None:
        return "?"
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else format(value, "g")
    return str(value)


def pct(weight) -> str:
    value = (Decimal(str(weight)) * 100).normalize()
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return f"{text or '0'}%"


def fmt_context(value) -> str:
    if value is None:
        return "待核实"
    if isinstance(value, int) and not isinstance(value, bool) and value >= 1000 and value % 1000 == 0:
        return f"{value // 1000}K"
    return f"{value:,}" if isinstance(value, int) and not isinstance(value, bool) else str(value)


def is_mock_url(url: str) -> bool:
    """占位来源判定：host 为 example.com（含子域）或路径含 /mock/。真实抓取替换 URL 后自动失效。"""
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    host = (parsed.hostname or "").lower()
    return host == "example.com" or host.endswith(".example.com") or "/mock/" in parsed.path


def pricing_text(model: dict) -> str:
    currency = model.get("currency") or ""
    sym = CURRENCY_SYMBOLS.get(currency, (currency + " ") if currency else "")
    pricing = model.get("pricing") or {}
    api = pricing.get("api") or {}
    sub = pricing.get("subscription") or {}
    parts = []
    if api.get("input_per_mtok") is not None or api.get("output_per_mtok") is not None:
        parts.append(
            f"API {sym}{fmt_num(api.get('input_per_mtok'))} / {sym}{fmt_num(api.get('output_per_mtok'))} 每百万 tokens（入 / 出）"
        )
    if sub.get("monthly") is not None:
        parts.append(f"订阅 {sym}{fmt_num(sub.get('monthly'))}/月")
    price = " · ".join(parts) if parts else "价格待核实"
    return f"定价：{price} · 上下文：{fmt_context(model.get('context_window'))}"


def render_tech_details(r: dict) -> str:
    rows = [
        ("algorithm_version", r.get("algorithm_version")),
        ("computed_at", r.get("computed_at")),
        ("cost_method", r.get("cost_method")),
        ("dimension_scale", r.get("dimension_scale")),
        ("tie_breaker", " → ".join(str(x) for x in (r.get("tie_breaker") or []))),
        ("weights_hash", r.get("weights_hash")),
        ("sources", "、".join(str(x) for x in (r.get("sources") or []))),
    ]
    inner = "".join(f"<div><span>{esc(k)}</span>{esc(v)}</div>" for k, v in rows)
    return (
        '<details class="tech"><summary>技术字段（可复现性自证）</summary>'
        f'<div class="tech-grid">{inner}</div></details>'
    )


def render_model_card(rank_no: int, mid: str, entry: dict, model: dict, weights: dict) -> str:
    name = model.get("name") or mid
    vendor = model.get("vendor") or "—"
    country = model.get("country") or "—"
    mtype = TYPE_LABELS.get(model.get("type"), model.get("type") or "—")
    conf = model.get("confidence") if model.get("confidence") in CONF_LABELS else "low"
    status = model.get("status") or "pending"
    sources = [s for s in (model.get("sources") or []) if isinstance(s, dict)]
    any_mock = any(is_mock_url(str(s.get("url") or "")) for s in sources)

    badges = [f'<span class="badge conf-{conf}">模型置信度：{conf}</span>']
    if status == "pending":
        badges.append('<span class="badge status-pending">status=pending · 待核实</span>')
    else:
        badges.append(f'<span class="badge status-verified">status={esc(status)}</span>')
    if any_mock:
        badges.append('<span class="badge badge-mock">来源：MOCK 占位</span>')
    if "downweight" in entry:
        badges.append(f'<span class="badge badge-down">总分降权 ×{esc(fmt_num(entry["downweight"]))}</span>')

    raw_map = entry.get("raw") or {}
    weighted_map = entry.get("weighted") or {}
    dim_rows = []
    for d in ranking.DIMS:
        raw = raw_map.get(d, 0)
        w = weights.get(d, 0)
        weighted = weighted_map.get(d, 0)
        try:
            width = max(0.0, min(100.0, float(raw)))
        except (TypeError, ValueError):
            width = 0.0
        zero_cls = " zero" if not w else ""
        dim_rows.append(
            f'<div class="dim{zero_cls}"><span class="dim-name">{DIM_LABELS[d]}</span>'
            f'<div class="dim-track" aria-hidden="true"><div class="dim-fill" style="width:{width:g}%"></div></div>'
            f'<div class="dim-val"><b>{esc(fmt_num(weighted))}</b><span>原始 {esc(fmt_num(raw))} · 权重 {pct(w)}</span></div></div>'
        )

    if sources:
        src_items = []
        for s in sources:
            url = str(s.get("url") or "")
            title = s.get("title") or url or "未命名来源"
            mock_badge = '<span class="badge badge-mock">MOCK 占位</span>' if is_mock_url(url) else ""
            if url.startswith(("http://", "https://")):
                link = f'<a href="{esc(url)}" target="_blank" rel="noopener noreferrer" title="{esc(url)}">{esc(title)}</a>'
            else:
                link = f"<span>{esc(title)}</span>"
            src_items.append(f"<li>{link}{mock_badge}</li>")
        sources_html = f'<div class="sources"><span class="sources-label">来源</span><ul>{"".join(src_items)}</ul></div>'
    else:
        sources_html = '<div class="sources"><span class="sources-label">来源</span><span class="muted">待补充</span></div>'

    notes = model.get("notes")
    notes_html = f'<p class="model-note">备注：{esc(notes)}</p>' if notes else ""
    total_text = f"{float(entry.get('total', 0)):.1f}"
    rank_cls = " r2" if rank_no == 2 else (" r3" if rank_no == 3 else "")

    return f"""
<li class="model-card glass">
  <div class="card-top">
    <span class="rank-no{rank_cls}" aria-label="第 {rank_no} 名">#{rank_no}</span>
    <div class="card-title">
      <h3>{esc(name)}</h3>
      <p class="card-sub">{esc(vendor)} · {esc(country)} · {esc(mtype)}</p>
    </div>
    <div class="total"><b>{esc(total_text)}</b><span>总分</span></div>
  </div>
  <div class="badges">{''.join(badges)}</div>
  <div class="dims">{''.join(dim_rows)}</div>
  <p class="pricing">{esc(pricing_text(model))}</p>
  {notes_html}
  {sources_html}
</li>"""


def render_panel(r: dict, model_by_id: dict, is_first: bool) -> str:
    sid = r["scenario"]
    name = r.get("name") or sid
    weights = r.get("weights") or {}
    rank_map = r.get("rank") or {}
    scores = r.get("scores") or {}
    ordered_ids = [mid for mid in sorted(rank_map, key=lambda mid: rank_map[mid]) if mid in scores]

    ranked_models = [model_by_id.get(mid) or {"name": mid} for mid in ordered_ids]
    low_names = [
        (m.get("name") or mid)
        for mid, m in zip(ordered_ids, ranked_models)
        if (m.get("confidence") if m.get("confidence") in CONF_LABELS else "low") == "low"
    ]
    conf = r.get("confidence") if r.get("confidence") in CONF_LABELS else "low"
    if low_names:
        conf_suffix = f"（含 {len(low_names)} 个低置信模型）"
        conf_note = (
            "保守口径：榜单置信度取上榜模型置信度的最低档；"
            f"把榜单压到 low 的是 {esc('、'.join(low_names))}，各模型自己的置信度见下方卡片徽章。"
        )
    else:
        conf_suffix = "（不含低置信模型）"
        conf_note = "保守口径：榜单置信度取上榜模型置信度的最低档；本榜上榜模型里没有 low，各模型自己的置信度见下方卡片徽章。"

    chips = []
    for d in ranking.DIMS:
        w = weights.get(d, 0)
        chips.append(f'<span class="chip{" zero" if not w else ""}">{DIM_LABELS[d]} {pct(w)}</span>')

    cards = "".join(
        render_model_card(int(rank_map[mid]), mid, scores[mid], model_by_id.get(mid) or {"name": mid}, weights)
        for mid in ordered_ids
    )

    excluded = r.get("excluded") or []
    if excluded:
        ex_items = []
        for e in excluded:
            ex_model = model_by_id.get(e.get("id")) or {}
            ex_name = ex_model.get("name") or e.get("id")
            ex_items.append(f"{esc(ex_name)}（{esc(e.get('reason'))}，status={esc(e.get('status'))}）")
        excluded_html = f'<p class="excluded"><b>未上榜（excluded）</b>：{"；".join(ex_items)}</p>'
    else:
        excluded_html = '<p class="excluded"><b>未上榜（excluded）</b>：无</p>'

    hidden_attr = "" if is_first else " hidden"
    return f"""
<section class="panel" role="tabpanel" id="panel-{esc(sid)}" data-scenario="{esc(sid)}" aria-labelledby="tab-{esc(sid)}"{hidden_attr}>
  <header class="rank-head glass">
    <h2>{esc(name)} <span class="scenario-id">{esc(sid)}</span></h2>
    <p class="conf-line">榜单置信度：<span class="badge conf-{conf}">{conf}</span>{conf_suffix}</p>
    <p class="conf-note">{conf_note}</p>
    <div class="weights">{''.join(chips)}</div>
    {render_tech_details(r)}
  </header>
  <ol class="cards">{cards}
  </ol>
  {excluded_html}
</section>"""


def render_body(*, mode: str, models_doc: dict, rankings_doc: dict, now: datetime, archive_date: str) -> str:
    models = models_doc.get("models") or []
    rankings = rankings_doc.get("rankings") or []
    model_by_id = {m["id"]: m for m in models}
    model_count = len(models)
    excluded_count = len(rankings[0].get("excluded") or []) if rankings else 0
    ranked_count = model_count - excluded_count
    ranking_count = len(rankings)
    now_iso = now.isoformat()
    now_short = now.strftime("%Y-%m-%d %H:%M")

    if mode == "archive":
        eyebrow = (
            f'<span class="pill">归档快照 · {esc(archive_date)}</span>'
            '<span class="pill mock">MOCK 数据</span>'
            '<a class="pill" href="../index.html">← 返回首页</a>'
        )
        time_html = f'<span><b>快照生成于</b>：<time datetime="{esc(now_iso)}">{esc(now_short)}</time></span>'
        lead = (
            f"本页是 {archive_date} 的归档快照，保存当日排名、权重与置信度标注。"
            f"当前为骨架阶段：{model_count} 条模型数据是 MOCK 占位，占位来源统一标注「MOCK 占位」，真实抓取替换后标注自动消失。"
        )
    else:
        eyebrow = '<span class="pill">骨架阶段 · 排名页面已接入</span><span class="pill mock">MOCK 数据</span>'
        time_html = f'<span><b>最后成功更新</b>：<time id="last-updated" datetime="{esc(now_iso)}">{esc(now_short)}</time></span>'
        lead = (
            "按场景查看模型排名、权重、置信度与来源。"
            f"当前为骨架阶段：{model_count} 条模型数据是 MOCK 占位，占位来源统一标注「MOCK 占位」，真实抓取替换后标注自动消失。"
        )

    hero = f"""
<header class="hero">
  <div class="eyebrow">{eyebrow}</div>
  <h1>大模型<span class="grad">使用指南</span></h1>
  <p class="lead">{esc(lead)}</p>
  <div class="meta-row">
    {time_html}
    <span><b>模型</b> {model_count}（上榜 {ranked_count} / 排除 {excluded_count}）</span>
    <span><b>榜单</b> {ranking_count}</span>
    <span><b>数据契约</b> models {esc(models_doc.get("schema_version"))} · rankings {esc(rankings_doc.get("schema_version"))}</span>
  </div>
</header>"""

    guide = """
<section class="guide glass" aria-label="置信度与来源说明">
  <h2>置信度与来源怎么看</h2>
  <ul>
    <li><b>榜单置信度</b>是保守口径：取该榜上榜模型置信度的最低档。榜里只要有 1 个 low 模型，整条榜单就是 low；括号里直接写明有几个低置信模型。</li>
    <li><b>模型置信度</b>（high / medium / low）是模型自己的，标在每张模型卡片上，不随榜单一起变。</li>
    <li><b>模型状态</b>：<span class="badge status-pending">status=pending · 待核实</span> 表示还有字段待核实；<span class="badge status-verified">status=verified</span> 表示已核实。</li>
    <li><b>来源 MOCK 占位</b>：来源 URL 指向 example.com 或 /mock/ 占位地址，不是真实网页；真实抓取替换后该标注自动消失。</li>
  </ul>
</section>"""

    tab_buttons = []
    for i, r in enumerate(rankings):
        sid = r["scenario"]
        selected = "true" if i == 0 else "false"
        tabindex = "0" if i == 0 else "-1"
        tab_buttons.append(
            f'<button class="tab" type="button" role="tab" id="tab-{esc(sid)}" data-scenario="{esc(sid)}" '
            f'aria-controls="panel-{esc(sid)}" aria-selected="{selected}" tabindex="{tabindex}">'
            f'{esc(r.get("name") or sid)}</button>'
        )
    tabs_html = f'<nav class="tabs" role="tablist" aria-label="场景榜单">{"".join(tab_buttons)}</nav>'

    panels_html = "".join(render_panel(r, model_by_id, i == 0) for i, r in enumerate(rankings))

    if mode == "archive":
        footer = (
            f'<footer class="footer">归档快照 · {esc(archive_date)} · 生成于 {esc(now_short)}（北京时间） · '
            '<a href="../index.html">← 返回首页</a></footer>'
        )
    else:
        footer = (
            f'<footer class="footer">骨架阶段 · 模型数据 models.json {esc(models_doc.get("schema_version"))} · '
            f'榜单 rankings.json {esc(rankings_doc.get("schema_version"))} · '
            f'归档快照见 <a href="./archive/{esc(archive_date)}.html">archive/{esc(archive_date)}.html</a></footer>'
        )

    return "\n".join([hero, guide, tabs_html, "<main>", panels_html, "</main>", footer])


def render_page(*, base: str, mode: str, models_doc: dict, rankings_doc: dict, now: datetime, archive_date: str) -> str:
    title = f"归档快照 {archive_date} · 大模型使用指南" if mode == "archive" else "大模型使用指南"
    head_links = (
        f'<link rel="manifest" href="{base}manifest.json">\n'
        f'<link rel="icon" href="{base}icons/icon.svg" type="image/svg+xml">\n'
        f'<link rel="apple-touch-icon" sizes="180x180" href="{base}icons/apple-touch-icon.png">'
    )
    scripts = [f"<script>\n{TABS_JS}\n</script>"]
    if mode == "index":
        scripts.append(f"<script>\n{SW_JS}\n</script>")
    body = render_body(mode=mode, models_doc=models_doc, rankings_doc=rankings_doc, now=now, archive_date=archive_date)
    return PAGE_TEMPLATE.substitute(
        title=esc(title), head_links=head_links, css=PAGE_CSS, body=body, script="\n".join(scripts)
    )


def main() -> int:
    schema = load_json(SCHEMA_FILE)
    document = load_json(MODELS_FILE)

    messages = validate(document, schema)
    if messages:
        print(f"[build] data/models.json 未通过 schema 校验（{len(messages)} 处）：", file=sys.stderr)
        for line in messages[:20]:
            print("  -", line, file=sys.stderr)
        return 1
    models = document["models"]
    print(f"[build] schema 校验通过：{len(models)} 个模型")

    sources_doc = load_json(SOURCES_FILE)
    messages = validate(sources_doc, load_json(SOURCES_SCHEMA_FILE))
    if messages:
        print(f"[build] data/sources.json 未通过 schema 校验（{len(messages)} 处）：", file=sys.stderr)
        for line in messages[:20]:
            print("  -", line, file=sys.stderr)
        return 1
    print(f"[build] sources schema 校验通过：{len(sources_doc['sources'])} 个源")

    # 1) 复算排名（内部写入 data/rankings.json）
    try:
        rankings_doc = ranking.generate()
    except (ValueError, OSError, json.JSONDecodeError) as e:
        print(f"[build] ranking 失败: {e}", file=sys.stderr)
        return 1
    ranking_count = len(rankings_doc["rankings"])
    print(f"[build] data/rankings.json 已更新：{ranking_count} 条榜单")

    messages = validate(rankings_doc, load_json(RANKINGS_SCHEMA_FILE))
    if messages:
        print(f"[build] data/rankings.json 未通过 schema 校验（{len(messages)} 处）：", file=sys.stderr)
        for line in messages[:20]:
            print("  -", line, file=sys.stderr)
        return 1
    print(f"[build] rankings schema 校验通过：{ranking_count} 条榜单")

    # 2) 以 rankings.json 的 updated_at 作为本次构建时刻，保证页面时间与数据时间一致
    now = datetime.fromisoformat(rankings_doc["updated_at"])
    date_str = now.strftime("%Y-%m-%d")
    now_short = now.strftime("%Y-%m-%d %H:%M")

    page_kwargs = dict(models_doc=document, rankings_doc=rankings_doc, now=now, archive_date=date_str)

    ARCHIVE_DIR.mkdir(exist_ok=True)
    archive_file = ARCHIVE_DIR / f"{date_str}.html"
    archive_html = render_page(base="../", mode="archive", **page_kwargs)
    archive_file.write_text(archive_html, encoding="utf-8", newline="\n")
    print(f"[build] 归档快照已生成：{archive_file.relative_to(ROOT)}")

    index_html = render_page(base="./", mode="index", **page_kwargs)
    INDEX_FILE.write_text(index_html, encoding="utf-8", newline="\n")
    print(f"[build] index.html 已生成：排名面板已渲染，时间戳 -> {now_short} (+08:00)")

    excluded_count = len(rankings_doc["rankings"][0].get("excluded") or []) if rankings_doc["rankings"] else 0
    ranked_count = len(models) - excluded_count
    print(f"[build] 完成：{len(models)} 个模型（上榜 {ranked_count} / 排除 {excluded_count}）· {ranking_count} 条榜单 · 归档 {date_str}.html")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
