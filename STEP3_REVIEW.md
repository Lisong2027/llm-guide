# 第 3 步审查包：weekly.yml / build_site.py / index.html 末尾 script

生成时间：2026-12-28 11:18（北京时间）

| 文件 | 行数 | 字节 |
| --- | --- | --- |
| `.github/workflows/weekly.yml` | 59 | 2063 |
| `scripts/build_site.py` | 851 | 45015 |
| `index.html` 末尾两个 `<script>` 块 | 119 | 4382 |

> 说明：`build_site.py` 生成的 index.html 末尾有两个 script：第一个是 tab 切换 / 搜索 / 国内国外筛选 / Top1 卡片跳转 / 底部导航的全部 JS；第二个是 Service Worker 注册。

## 1. .github/workflows/weekly.yml

```yaml
# 每周自动更新：抓取数据（占位）→ 校验 rankings 自洽 → 校验/排名/渲染页面 → 有变更才 commit & push。
#
# 部署方式：GitHub Pages 的 branch 部署
#   Settings → Pages → Source: Deploy from a branch → main / (root)
# 本 workflow 只 commit & push；push 后 GitHub Pages 自动从 main 分支重新发布。
# 不要在这里再加 actions/deploy-pages 等 deploy 步骤（会与 branch 部署重复）。
name: weekly

on:
  schedule:
    # 北京时间每周一 12:00 = UTC 周一 04:00
    - cron: "0 4 * * 1"
  workflow_dispatch: {}

# 允许 workflow 用 GITHUB_TOKEN 向仓库推送提交
permissions:
  contents: write

concurrency:
  group: weekly
  cancel-in-progress: false

jobs:
  update:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4

      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"

      - name: Install deps
        run: pip install jsonschema

      - name: Fetch models (placeholder)
        run: python scripts/fetch_models.py

      # build 前先校验已提交的 rankings.json 自洽（weights_hash / weighted / total 与 weights、raw 对得上），手改 JSON 不一致直接拦住
      - name: Verify rankings self-consistency
        run: python scripts/ranking.py --verify

      - name: Build site (validate -> ranking -> render index & archive)
        run: python scripts/build_site.py

      - name: Commit and push only if there are changes
        run: |
          git config user.name "github-actions[bot]"
          git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
          git add -A
          # 显式判断暂存区是否有 diff：没有就直接结束，不产生空提交
          if git diff --cached --quiet; then
            echo "changed=false: 跳过 commit / push"
            exit 0
          fi
          echo "changed=true: 变更如下"
          git diff --cached --stat
          git commit -m "chore: weekly update $(TZ=Asia/Shanghai date +%F)"
          git push
```

## 2. scripts/build_site.py

```python
#!/usr/bin/env python3
"""站点构建入口（校验 models → 校验 sources → 排名 → 校验 rankings → 渲染 index 与归档快照）。

每次运行依次：
  1. 读 data/models.schema.json 校验 data/models.json，不通过直接退出 1；
  2. 读 data/sources.schema.json 校验 data/sources.json，不通过退出 1；
  3. 调用 scripts/ranking.py 复算排名并写入 data/rankings.json；
  4. 读 data/rankings.schema.json 校验刚生成的排名数据，不通过退出 1；
  5. 用 models.json + rankings.json 渲染 index.html 与 archive/YYYY-MM-DD.html（北京时间日期）：
     - 顶部 sticky bar：版本号、最后成功更新时间（取 rankings.json 的 updated_at）、搜索框、国内/国外筛选；
     - Hero 区：综合榜 Top1 与性价比榜 Top1 推荐卡（取 general / cost 场景第 1 名）；
     - 榜单头部写明「榜单置信度：low（含 N 个低置信模型）」并解释保守口径；
     - 每个模型卡片单独标出自己的 confidence 与 status（pending 标「待核实」）；
     - 来源 URL 命中 example.com 或 /mock/ 路径时标注「MOCK 占位」；
     - 每个场景面板在排名下方有「组合模型使用攻略」「变更日志」「归档入口」三个占位区；
     - 底部导航：榜单 / 攻略 / 归档 / 关于。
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
$topbar
<div class="wrap" id="top">
$body
</div>
$bottom_nav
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
.wrap{width:100%;max-width:900px;margin:0 auto;padding:18px 14px 92px;}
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
.tabs{display:flex;gap:8px;overflow-x:auto;padding:12px 2px;margin:10px -2px 0;scrollbar-width:none;-webkit-overflow-scrolling:touch;}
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
.topbar{position:sticky;top:0;z-index:40;background:rgba(5,6,13,.9);backdrop-filter:blur(16px);-webkit-backdrop-filter:blur(16px);border-bottom:1px solid rgba(255,255,255,.08);}
.topbar-inner{max-width:900px;margin:0 auto;padding:8px 14px;display:flex;flex-direction:column;gap:8px;}
.topbar-row{display:flex;align-items:center;gap:8px;flex-wrap:wrap;min-width:0;}
.brand-mini{font-size:13px;font-weight:700;letter-spacing:.01em;color:var(--text);text-decoration:none;white-space:nowrap;}
.brand-mini .grad{background:linear-gradient(92deg,#67e8f9,#818cf8 46%,#c084fc);-webkit-background-clip:text;background-clip:text;color:transparent;}
.ver{font-size:11px;line-height:1.5;padding:1px 7px;border-radius:999px;border:1px solid rgba(129,140,248,.4);color:#a5b4fc;background:rgba(129,140,248,.12);white-space:nowrap;font-variant-numeric:tabular-nums;}
.updated{margin-left:auto;font-size:11.5px;color:var(--faint);white-space:nowrap;}
.updated time{color:var(--muted);font-variant-numeric:tabular-nums;}
.search{flex:1 1 150px;min-width:0;display:block;}
.search input{width:100%;height:34px;padding:0 11px;border-radius:10px;border:1px solid var(--line);background:rgba(255,255,255,.04);color:var(--text);font:inherit;font-size:13px;outline:none;}
.search input::placeholder{color:var(--faint);}
.search input:focus{border-color:rgba(103,232,249,.55);box-shadow:0 0 0 3px rgba(103,232,249,.12);}
.sr-only{position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;clip:rect(0,0,0,0);white-space:nowrap;border:0;}
.seg{display:inline-flex;flex:0 0 auto;padding:2px;border-radius:10px;border:1px solid var(--line);background:rgba(255,255,255,.035);}
.seg-btn{appearance:none;border:0;background:transparent;color:var(--muted);font:inherit;font-size:12px;line-height:1.4;padding:5px 10px;border-radius:8px;cursor:pointer;white-space:nowrap;}
.seg-btn[aria-pressed="true"]{color:#06101c;background:linear-gradient(92deg,#67e8f9,#a5b4fc);font-weight:600;}
.seg-btn:focus-visible{outline:2px solid var(--cyan);outline-offset:1px;}
.top-cards{display:grid;gap:10px;margin-top:14px;}
.top-card{display:block;padding:13px 14px;text-decoration:none;color:inherit;transition:border-color .15s;}
.top-card:hover{border-color:rgba(103,232,249,.4);}
.top-card:focus-visible{outline:2px solid var(--cyan);outline-offset:2px;}
.top-card-kicker{display:block;font-size:11px;line-height:1.5;color:var(--cyan);letter-spacing:.02em;font-weight:600;}
.top-card-body{display:flex;justify-content:space-between;align-items:flex-start;gap:10px;margin-top:6px;}
.top-card-info{min-width:0;}
.top-card-name{display:block;font-size:18px;line-height:1.3;color:var(--text);}
.top-card-sub{display:block;margin-top:2px;font-size:12px;color:var(--faint);line-height:1.5;}
.top-card-badges{display:flex;flex-wrap:wrap;gap:5px;margin-top:7px;}
.top-card-score{flex:0 0 auto;text-align:right;}
.top-card-score b{display:block;font-size:26px;line-height:1.05;letter-spacing:-.02em;font-variant-numeric:tabular-nums;background:linear-gradient(92deg,#67e8f9,#c084fc);-webkit-background-clip:text;background-clip:text;color:transparent;}
.top-card-score span{font-size:10.5px;color:var(--faint);}
.top-card-link{display:inline-block;margin-top:9px;font-size:12px;color:var(--muted);}
.top-card:hover .top-card-link{color:var(--cyan);}
.rankings{scroll-margin-top:128px;}
.model-card[hidden]{display:none;}
.empty-filter{margin:12px 0 0;padding:12px 14px;border-radius:12px;border:1px dashed var(--line);color:var(--faint);font-size:12.5px;text-align:center;background:rgba(255,255,255,.02);}
.empty-filter[hidden]{display:none;}
.extras{margin-top:12px;display:grid;gap:10px;}
.extra{padding:13px 14px;scroll-margin-top:128px;}
.extra-head{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;}
.extra-head h3{margin:0;font-size:14px;}
.badge-todo{color:#c4b5fd;background:rgba(139,92,246,.12);border-color:rgba(139,92,246,.4);border-style:dashed;}
.extra-note{margin:6px 0 0;font-size:12px;color:var(--faint);line-height:1.7;}
.extra-note code{color:var(--cyan);font-size:11.5px;}
.extra-todo{margin:8px 0 0;font-size:11.5px;color:var(--muted);}
.todo-list{list-style:none;display:flex;flex-wrap:wrap;gap:6px;margin:6px 0 0;padding:0;}
.todo-list li{font-size:11.5px;line-height:1.5;color:var(--muted);padding:3px 9px;border-radius:8px;border:1px dashed rgba(255,255,255,.16);background:rgba(255,255,255,.03);}
.extra-link{display:inline-block;margin-top:8px;font-size:12.5px;color:var(--cyan);text-decoration:none;border-bottom:1px solid rgba(103,232,249,.3);}
.anchor{display:block;height:0;scroll-margin-top:128px;}
.about{margin-top:22px;padding:14px 16px;scroll-margin-top:128px;}
.about h2{margin:0 0 6px;font-size:14px;}
.about p{margin:0;color:var(--muted);font-size:12.5px;line-height:1.75;}
.about .about-meta{margin-top:6px;color:var(--faint);font-size:11.5px;}
.bottom-nav{position:fixed;left:0;right:0;bottom:0;z-index:50;background:rgba(5,6,13,.92);border-top:1px solid rgba(255,255,255,.09);backdrop-filter:blur(16px);-webkit-backdrop-filter:blur(16px);padding-bottom:env(safe-area-inset-bottom);}
.bottom-nav-inner{max-width:900px;margin:0 auto;display:grid;grid-template-columns:repeat(4,1fr);}
.bottom-nav a{display:flex;align-items:center;justify-content:center;padding:12px 4px;font-size:12.5px;line-height:1.4;color:var(--muted);text-decoration:none;letter-spacing:.02em;}
.bottom-nav a:hover{color:var(--text);}
.bottom-nav a:focus-visible{outline:2px solid var(--cyan);outline-offset:-2px;}
@media (min-width:720px){.wrap{padding:26px 20px 100px;}.rank-head{padding:18px 20px;}.model-card{padding:16px 20px;}.top-cards{grid-template-columns:1fr 1fr;}.extras{grid-template-columns:1fr 1fr;}.strategy-block{grid-column:1/-1;}}
@media (prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important;scroll-behavior:auto!important;}}
""".strip()

TABS_JS = """
(function () {
  var tabs = Array.prototype.slice.call(document.querySelectorAll('[role="tab"]'));
  var panels = Array.prototype.slice.call(document.querySelectorAll('[role="tabpanel"]'));
  var searchInput = document.getElementById('model-search');
  var countryButtons = Array.prototype.slice.call(document.querySelectorAll('[data-country-filter]'));
  var state = { query: '', country: 'all' };

  function visiblePanel() {
    for (var i = 0; i < panels.length; i++) {
      if (!panels[i].hidden) return panels[i];
    }
    return null;
  }

  function applyFilter() {
    var panel = visiblePanel();
    if (!panel) return;
    var q = state.query.trim().toLowerCase();
    var country = state.country;
    var cards = Array.prototype.slice.call(panel.querySelectorAll('.model-card'));
    var shown = 0;
    cards.forEach(function (card) {
      var name = (card.getAttribute('data-name') || '').toLowerCase();
      var vendor = (card.getAttribute('data-vendor') || '').toLowerCase();
      var c = card.getAttribute('data-country') || '';
      var okQuery = !q || name.indexOf(q) !== -1 || vendor.indexOf(q) !== -1;
      var okCountry = country === 'all' || (country === 'CN' ? c === 'CN' : c !== 'CN');
      var ok = okQuery && okCountry;
      card.hidden = !ok;
      if (ok) shown += 1;
    });
    var empty = panel.querySelector('.empty-filter');
    if (empty) empty.hidden = shown !== 0;
  }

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
    applyFilter();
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

  if (searchInput) {
    searchInput.addEventListener('input', function () {
      state.query = searchInput.value || '';
      applyFilter();
    });
  }
  countryButtons.forEach(function (btn) {
    btn.addEventListener('click', function () {
      state.country = btn.getAttribute('data-country-filter') || 'all';
      countryButtons.forEach(function (b) {
        b.setAttribute('aria-pressed', b === btn ? 'true' : 'false');
      });
      applyFilter();
    });
  });

  Array.prototype.forEach.call(document.querySelectorAll('[data-goto-scenario]'), function (el) {
    el.addEventListener('click', function (e) {
      var sid = el.getAttribute('data-goto-scenario');
      var exists = tabs.some(function (t) { return t.getAttribute('data-scenario') === sid; });
      if (!exists) return;
      e.preventDefault();
      activate(sid);
      var target = document.getElementById('rankings');
      if (target && target.scrollIntoView) target.scrollIntoView({ block: 'start' });
    });
  });

  Array.prototype.forEach.call(document.querySelectorAll('[data-nav]'), function (link) {
    link.addEventListener('click', function (e) {
      var key = link.getAttribute('data-nav');
      if (key !== 'strategy' && key !== 'archive') return;
      var panel = visiblePanel();
      var target = panel && panel.querySelector(key === 'strategy' ? '.strategy-block' : '.archive-block');
      if (!target) return;
      e.preventDefault();
      target.scrollIntoView({ block: 'start' });
    });
  });

  var hash = (location.hash || '').slice(1);
  var matched = tabs.some(function (t) { return t.getAttribute('data-scenario') === hash; });
  if (hash && matched) activate(hash);
  else applyFilter();
})();
""".strip()

STRATEGY_TODOS = ["路由分发", "串联精修", "并行投票", "评审模型", "失败降级", "成本控制", "上下文压缩"]

BOTTOM_NAV = """<nav class="bottom-nav" aria-label="页面导航">
  <div class="bottom-nav-inner">
    <a href="#rankings" data-nav="rankings">榜单</a>
    <a href="#strategy" data-nav="strategy">攻略</a>
    <a href="#archive" data-nav="archive">归档</a>
    <a href="#about" data-nav="about">关于</a>
  </div>
</nav>"""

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


def status_badge_html(status: str) -> str:
    if status == "pending":
        return '<span class="badge status-pending">status=pending · 待核实</span>'
    return f'<span class="badge status-verified">status={esc(status)}</span>'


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

    badges = [f'<span class="badge conf-{conf}">模型置信度：{conf}</span>', status_badge_html(status)]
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
<li class="model-card glass" data-name="{esc(name)}" data-vendor="{esc(vendor)}" data-country="{esc(country)}">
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


def render_extras(is_first: bool, base: str) -> str:
    strategy_anchor = '<span class="anchor" id="strategy"></span>' if is_first else ""
    archive_anchor = '<span class="anchor" id="archive"></span>' if is_first else ""
    todos = "".join(f"<li>{esc(x)}</li>" for x in STRATEGY_TODOS)
    return f"""
<div class="extras">
  <section class="extra glass strategy-block">{strategy_anchor}
    <div class="extra-head"><h3>组合模型使用攻略</h3><span class="badge badge-todo">占位 · TODO</span></div>
    <p class="extra-note">占位卡，不生成真实攻略内容；后续按场景补齐组合用法。</p>
    <p class="extra-todo">TODO：</p>
    <ul class="todo-list">{todos}</ul>
  </section>
  <section class="extra glass changelog-block">
    <div class="extra-head"><h3>变更日志</h3><span class="badge badge-todo">占位 · TODO</span></div>
    <p class="extra-note">TODO：读 changelog（后续接入 changelog 数据源，展示权重、模型、分数变更）。</p>
  </section>
  <section class="extra glass archive-block">{archive_anchor}
    <div class="extra-head"><h3>归档入口</h3><span class="badge badge-todo">占位</span></div>
    <p class="extra-note">每个版本归档到 <code>archive/YYYY-MM-DD.html</code>。</p>
    <a class="extra-link" href="{base}archive/">进入归档 archive/ →</a>
  </section>
</div>"""


def render_top_card(rankings: list[dict], scenario: str, label: str, model_by_id: dict) -> str:
    r = next((x for x in rankings if x.get("scenario") == scenario), None)
    if not r or not r.get("rank") or not r.get("scores"):
        return ""
    top_id = min(r["rank"], key=lambda mid: r["rank"][mid])
    if top_id not in r["scores"]:
        return ""
    model = model_by_id.get(top_id) or {"name": top_id}
    entry = r["scores"][top_id]
    name = model.get("name") or top_id
    vendor = model.get("vendor") or "—"
    country = model.get("country") or "—"
    conf = model.get("confidence") if model.get("confidence") in CONF_LABELS else "low"
    status = model.get("status") or "pending"
    total_text = f"{float(entry.get('total', 0)):.1f}"
    return f"""
<a class="top-card glass" href="#rankings" data-goto-scenario="{esc(scenario)}">
  <span class="top-card-kicker">{esc(label)} · {esc(scenario)}</span>
  <div class="top-card-body">
    <div class="top-card-info">
      <b class="top-card-name">{esc(name)}</b>
      <span class="top-card-sub">{esc(vendor)} · {esc(country)}</span>
      <span class="top-card-badges"><span class="badge conf-{conf}">模型置信度：{conf}</span>{status_badge_html(status)}</span>
    </div>
    <div class="top-card-score"><b>{esc(total_text)}</b><span>总分</span></div>
  </div>
  <span class="top-card-link">查看榜单 →</span>
</a>"""


def render_panel(r: dict, model_by_id: dict, is_first: bool, base: str) -> str:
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
  <p class="empty-filter" hidden>当前筛选下没有匹配的模型</p>
  {excluded_html}
  {render_extras(is_first, base)}
</section>"""


def render_topbar(*, mode: str, rankings_doc: dict, now: datetime) -> str:
    rankings = rankings_doc.get("rankings") or []
    version = rankings_doc.get("schema_version") or "—"
    algo = next((r.get("algorithm_version") for r in rankings if r.get("algorithm_version")), "—")
    now_iso = now.isoformat()
    now_short = now.strftime("%Y-%m-%d %H:%M")
    label = "数据时间" if mode == "archive" else "最后成功更新"
    time_id = "" if mode == "archive" else ' id="last-updated"'
    return f"""<header class="topbar">
  <div class="topbar-inner">
    <div class="topbar-row">
      <a class="brand-mini" href="#top">大模型<span class="grad">使用指南</span></a>
      <span class="ver" title="数据契约 rankings {esc(version)} · 算法 {esc(algo)}">v{esc(version)}</span>
      <span class="updated">{label}：<time{time_id} datetime="{esc(now_iso)}">{esc(now_short)}</time></span>
    </div>
    <div class="topbar-row">
      <label class="search"><span class="sr-only">搜索当前场景的模型</span>
        <input id="model-search" type="search" placeholder="搜索模型名 / 厂商（当前场景）" autocomplete="off" enterkeyhint="search">
      </label>
      <div class="seg" role="group" aria-label="按国家/地区筛选">
        <button type="button" class="seg-btn" data-country-filter="all" aria-pressed="true">全部</button>
        <button type="button" class="seg-btn" data-country-filter="CN" aria-pressed="false">国内</button>
        <button type="button" class="seg-btn" data-country-filter="other" aria-pressed="false">国外</button>
      </div>
    </div>
  </div>
</header>"""


def render_body(*, base: str, mode: str, models_doc: dict, rankings_doc: dict, now: datetime, archive_date: str) -> str:
    models = models_doc.get("models") or []
    rankings = rankings_doc.get("rankings") or []
    model_by_id = {m["id"]: m for m in models}
    model_count = len(models)
    excluded_count = len(rankings[0].get("excluded") or []) if rankings else 0
    ranked_count = model_count - excluded_count
    ranking_count = len(rankings)

    if mode == "archive":
        eyebrow = (
            f'<span class="pill">归档快照 · {esc(archive_date)}</span>'
            '<span class="pill mock">MOCK 数据</span>'
            '<a class="pill" href="../index.html">← 返回首页</a>'
        )
        lead = (
            f"本页是 {archive_date} 的归档快照，保存当日排名、权重与置信度标注。"
            f"当前为骨架阶段：{model_count} 条模型数据是 MOCK 占位，占位来源统一标注「MOCK 占位」，真实抓取替换后标注自动消失。"
        )
    else:
        eyebrow = '<span class="pill">骨架阶段 · 排名页面已接入</span><span class="pill mock">MOCK 数据</span>'
        lead = (
            "按场景查看模型排名、权重、置信度与来源。"
            f"当前为骨架阶段：{model_count} 条模型数据是 MOCK 占位，占位来源统一标注「MOCK 占位」，真实抓取替换后标注自动消失。"
        )

    top_cards = "".join(
        card
        for card in (
            render_top_card(rankings, "general", "综合榜 Top1", model_by_id),
            render_top_card(rankings, "cost", "性价比榜 Top1", model_by_id),
        )
        if card
    )
    top_cards_html = f'<div class="top-cards">{top_cards}</div>' if top_cards else ""

    hero = f"""
<header class="hero">
  <div class="eyebrow">{eyebrow}</div>
  <h1>大模型<span class="grad">使用指南</span></h1>
  <p class="lead">{esc(lead)}</p>
  <div class="meta-row">
    <span><b>模型</b> {model_count}（上榜 {ranked_count} / 排除 {excluded_count}）</span>
    <span><b>榜单</b> {ranking_count}</span>
    <span><b>数据契约</b> models {esc(models_doc.get("schema_version"))} · rankings {esc(rankings_doc.get("schema_version"))}</span>
  </div>
  {top_cards_html}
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

    panels_html = "".join(render_panel(r, model_by_id, i == 0, base) for i, r in enumerate(rankings))
    rankings_html = f'<div class="rankings" id="rankings">{tabs_html}<main>{panels_html}</main></div>'

    about = f"""
<section class="about glass" id="about">
  <h2>关于</h2>
  <p>个人用《大模型使用指南》静态站 / PWA 的骨架阶段：当前 {model_count} 条模型数据为 MOCK 占位，{ranking_count} 条场景榜单由 data/scenarios.json 的权重驱动，不生成真实攻略内容；置信度、状态与 MOCK 来源标注规则见页面顶部说明。</p>
  <p class="about-meta">数据：data/models.json（models {esc(models_doc.get("schema_version"))}）· data/rankings.json（rankings {esc(rankings_doc.get("schema_version"))}）· 每周一 12:00（北京时间）自动更新并归档</p>
</section>"""

    if mode == "archive":
        footer = (
            f'<footer class="footer">归档快照 · {esc(archive_date)} · 数据时间 {esc(now.strftime("%Y-%m-%d %H:%M"))}（北京时间） · '
            '<a href="../index.html">← 返回首页</a></footer>'
        )
    else:
        footer = (
            f'<footer class="footer">骨架阶段 · 模型数据 models.json {esc(models_doc.get("schema_version"))} · '
            f'榜单 rankings.json {esc(rankings_doc.get("schema_version"))} · '
            f'归档快照见 <a href="./archive/{esc(archive_date)}.html">archive/{esc(archive_date)}.html</a></footer>'
        )

    return "\n".join([hero, guide, rankings_html, about, footer])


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
    topbar = render_topbar(mode=mode, rankings_doc=rankings_doc, now=now)
    body = render_body(
        base=base, mode=mode, models_doc=models_doc, rankings_doc=rankings_doc, now=now, archive_date=archive_date
    )
    return PAGE_TEMPLATE.substitute(
        title=esc(title),
        head_links=head_links,
        css=PAGE_CSS,
        topbar=topbar,
        body=body,
        bottom_nav=BOTTOM_NAV,
        script="\n".join(scripts),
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
```

## 3. index.html 末尾的 `<script>` 部分（由 build_site.py 的 TABS_JS + SW_JS 生成）

```html
<script>
(function () {
  var tabs = Array.prototype.slice.call(document.querySelectorAll('[role="tab"]'));
  var panels = Array.prototype.slice.call(document.querySelectorAll('[role="tabpanel"]'));
  var searchInput = document.getElementById('model-search');
  var countryButtons = Array.prototype.slice.call(document.querySelectorAll('[data-country-filter]'));
  var state = { query: '', country: 'all' };

  function visiblePanel() {
    for (var i = 0; i < panels.length; i++) {
      if (!panels[i].hidden) return panels[i];
    }
    return null;
  }

  function applyFilter() {
    var panel = visiblePanel();
    if (!panel) return;
    var q = state.query.trim().toLowerCase();
    var country = state.country;
    var cards = Array.prototype.slice.call(panel.querySelectorAll('.model-card'));
    var shown = 0;
    cards.forEach(function (card) {
      var name = (card.getAttribute('data-name') || '').toLowerCase();
      var vendor = (card.getAttribute('data-vendor') || '').toLowerCase();
      var c = card.getAttribute('data-country') || '';
      var okQuery = !q || name.indexOf(q) !== -1 || vendor.indexOf(q) !== -1;
      var okCountry = country === 'all' || (country === 'CN' ? c === 'CN' : c !== 'CN');
      var ok = okQuery && okCountry;
      card.hidden = !ok;
      if (ok) shown += 1;
    });
    var empty = panel.querySelector('.empty-filter');
    if (empty) empty.hidden = shown !== 0;
  }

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
    applyFilter();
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

  if (searchInput) {
    searchInput.addEventListener('input', function () {
      state.query = searchInput.value || '';
      applyFilter();
    });
  }
  countryButtons.forEach(function (btn) {
    btn.addEventListener('click', function () {
      state.country = btn.getAttribute('data-country-filter') || 'all';
      countryButtons.forEach(function (b) {
        b.setAttribute('aria-pressed', b === btn ? 'true' : 'false');
      });
      applyFilter();
    });
  });

  Array.prototype.forEach.call(document.querySelectorAll('[data-goto-scenario]'), function (el) {
    el.addEventListener('click', function (e) {
      var sid = el.getAttribute('data-goto-scenario');
      var exists = tabs.some(function (t) { return t.getAttribute('data-scenario') === sid; });
      if (!exists) return;
      e.preventDefault();
      activate(sid);
      var target = document.getElementById('rankings');
      if (target && target.scrollIntoView) target.scrollIntoView({ block: 'start' });
    });
  });

  Array.prototype.forEach.call(document.querySelectorAll('[data-nav]'), function (link) {
    link.addEventListener('click', function (e) {
      var key = link.getAttribute('data-nav');
      if (key !== 'strategy' && key !== 'archive') return;
      var panel = visiblePanel();
      var target = panel && panel.querySelector(key === 'strategy' ? '.strategy-block' : '.archive-block');
      if (!target) return;
      e.preventDefault();
      target.scrollIntoView({ block: 'start' });
    });
  });

  var hash = (location.hash || '').slice(1);
  var matched = tabs.some(function (t) { return t.getAttribute('data-scenario') === hash; });
  if (hash && matched) activate(hash);
  else applyFilter();
})();
</script>

<script>
if ("serviceWorker" in navigator) {
    window.addEventListener("load", function () {
      navigator.serviceWorker.register("./sw.js").catch(function () {});
    });
  }
</script>
```
