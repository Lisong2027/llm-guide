#!/usr/bin/env python3
"""站点构建入口（校验 models → 校验 sources → 排名 → 校验 rankings → 渲染 index / 归档 / guide）。

每次运行依次：
  1. 读 data/models.schema.json 校验 data/models.json，不通过直接退出 1；
  2. 读 data/sources.schema.json 校验 data/sources.json，不通过退出 1；
  3. 读 data/sources.schema.json 校验 data/sources.json，不过退出 1；
  4. 读 data/guides.schema.json / data/changelog.schema.json 校验 data/guides.json / data/changelog.json，
     并校验攻略覆盖（11 场景 × 7 类、每类 1-3 条、模型 id 必须存在于 models.json），不过退出 1；
  5. 调用 scripts/ranking.py 复算排名并写入 data/rankings.json；
  6. 读 data/rankings.schema.json 校验刚生成的排名数据，不通过退出 1；
  7. 用 models.json + rankings.json 渲染 index.html 与 archive/YYYY-MM-DD.html（北京时间日期），
     并扫描 archive/ 里的 YYYY-MM-DD.html 生成 archive/index.html 索引页（日期倒序、最新标「最新」）：
     - 顶部 sticky bar：版本号、最后成功更新时间（取 rankings.json 的 updated_at）、搜索框、国内/国外筛选；
     - Hero 区：综合榜 Top1 与性价比榜 Top1 推荐卡（取 general / cost 场景第 1 名）；
     - 榜单头部写明「榜单置信度：low（含 N 个低置信模型）」并解释保守口径；
     - 每个模型卡片单独标出自己的 confidence 与 status（pending 标「待核实」）；
     - 来源 URL 命中 example.com 或 /mock/ 路径时标注「MOCK 占位」；
     - 每个场景面板在排名下方有「组合模型使用攻略」（读 guides.json，标「AI 草稿 · 待复核」）、
       「变更日志」（读 changelog.json）、「归档入口」三块；
     - 底部导航：榜单 / 攻略 / 指南（guide.html）/ 归档 / 关于；
  8. 渲染 guide.html（二级页）：选型建议、API 价格对比（USD 按固定汇率折 CNY）、模型库、场景权重说明。
"""
from __future__ import annotations

import html
import json
import re
import sys
from collections import Counter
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
SUBSCRIPTIONS_SCHEMA_FILE = ROOT / "data" / "subscriptions.schema.json"
SUBSCRIPTIONS_FILE = ROOT / "data" / "subscriptions.json"
RANKINGS_SCHEMA_FILE = ROOT / "data" / "rankings.schema.json"
GUIDES_SCHEMA_FILE = ROOT / "data" / "guides.schema.json"
GUIDES_FILE = ROOT / "data" / "guides.json"
SCENARIO_GUIDES_SCHEMA_FILE = ROOT / "data" / "scenario_guides.schema.json"
SCENARIO_GUIDES_FILE = ROOT / "data" / "scenario_guides.json"
CHANGELOG_SCHEMA_FILE = ROOT / "data" / "changelog.schema.json"
CHANGELOG_FILE = ROOT / "data" / "changelog.json"
INDEX_FILE = ROOT / "index.html"
GUIDE_FILE = ROOT / "guide.html"
MAIN_FILE = ROOT / "main.html"
ARCHIVE_DIR = ROOT / "archive"
ARCHIVE_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# 站点绝对 URL（由 git remote 推断：https://github.com/Lisong2027/llm-guide.git），带尾斜杠。
# 只用于 canonical / og:url / og:image / sitemap / robots；页面内资源引用仍是相对路径。
SITE_URL = "https://lisong2027.github.io/llm-guide/"
OG_IMAGE_URL = SITE_URL + "icons/icon-512-v2.png"
SITEMAP_FILE = ROOT / "sitemap.xml"
ROBOTS_FILE = ROOT / "robots.txt"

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
FX_USD_CNY = ranking.FX_USD_CNY  # 固定汇率：1 USD = 7.2 CNY（与 ranking.py 同一常量，不随行情更新）
SCENARIOS_FILE = ROOT / "data" / "scenarios.json"

# 场景 id → 中文短名（主页场景直达 chips 用；与 scenarios.json 的 name 一致）
SCENARIO_LABELS = {
    "general": "综合",
    "coding": "编码",
    "writing": "写作",
    "image": "图像",
    "video": "视频",
    "office": "办公",
    "study": "学习",
    "search": "搜索",
    "agent": "智能体",
    "multimodal": "多模态",
    "cost": "性价比",
}

# 指南页的场景说明文案（只看定性描述；权重百分比始终从 scenarios.json 实时计算）
SCENARIO_GUIDE_TEXT = {
    "general": "不针对特定用途的默认榜单，完全沿用默认权重。",
    "coding": "写代码、改代码：效果优先，同时比综合榜更看重响应速度。",
    "writing": "长文与文案写作：效果与稳定性优先。",
    "image": "图像生成与理解：效果权重最高，其次是性价比。",
    "video": "视频生成：效果与成本优先。",
    "office": "日常办公：稳定性与生态（文档 / 插件 / 集成）更重要。",
    "study": "学习答疑：效果、性价比与隐私并重。",
    "search": "搜索 / 检索问答：速度优先（只写了 3 个维度，其余按默认补齐后再归一化，具体权重见下方百分比）。",
    "agent": "Agent / 工具调用：效果、生态与稳定性优先。",
    "multimodal": "多模态理解：效果与生态优先。",
    "cost": "只看性价比维度，不掺效果、速度等因素。",
}

PAGE_TEMPLATE = Template(
    """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>$title</title>
<meta name="description" content="$meta_desc">
<meta name="theme-color" content="#0a0a0d">
$seo
$head_links
<style>
$css
</style>
</head>
<body class="$body_cls">
<a class="skip-link" href="#top">跳到主要内容</a>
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
/* 主题：黑金（近黑底 + 金色主导）；--cyan 为历史强调色变量名，值是金色 */
:root{color-scheme:dark;--bg:#0a0a0d;--text:#f2efe6;--muted:#b1ab9c;--faint:#857d6c;--line:rgba(250,240,222,.11);--glass:linear-gradient(165deg,rgba(255,244,226,.08),rgba(255,255,255,.02));--cyan:#f5c451;--indigo:#a5b4fc;--purple:#c084fc;--radius:18px;}
*{box-sizing:border-box;}
html,body{margin:0;background:var(--bg);color:var(--text);font-family:ui-sans-serif,system-ui,-apple-system,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;-webkit-font-smoothing:antialiased;}
body{min-height:100dvh;background-image:radial-gradient(620px 420px at 12% -6%,rgba(245,196,81,.10),transparent 62%),radial-gradient(720px 480px at 96% 0%,rgba(245,196,81,.07),transparent 62%);background-attachment:fixed;}
a{color:var(--cyan);}
.wrap{width:100%;max-width:900px;margin:0 auto;padding:18px 14px 92px;}
.glass{background:var(--glass);border:1px solid var(--line);border-radius:var(--radius);backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px);}
.hero{padding:6px 2px 2px;}
$hero_css
.eyebrow{display:flex;flex-wrap:wrap;gap:8px;align-items:center;}
.pill{display:inline-flex;align-items:center;padding:3px 9px;border-radius:999px;border:1px solid var(--line);background:rgba(255,255,255,.04);font-size:11.5px;line-height:1.5;color:var(--muted);letter-spacing:.02em;text-decoration:none;}
.pill.mock{color:#f0abfc;border-color:rgba(192,132,252,.45);border-style:dashed;background:rgba(192,132,252,.08);}
h1{margin:12px 0 8px;font-size:clamp(26px,7vw,38px);line-height:1.15;letter-spacing:-.02em;}
h1 .grad{background:linear-gradient(100deg,#fffef2 6%,#f5c451 52%,#d9a441);-webkit-background-clip:text;background-clip:text;color:transparent;}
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
.tab[aria-selected="true"]{color:#201703;background:linear-gradient(92deg,#f5c451,#ffdd87);border-color:transparent;font-weight:600;box-shadow:0 0 18px rgba(245,196,81,.28);}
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
.rank-no{flex:0 0 auto;width:38px;height:38px;border-radius:12px;display:grid;place-items:center;font-weight:700;font-size:15px;color:#201703;background:linear-gradient(135deg,#f5c451,#ffdd87);box-shadow:0 0 16px rgba(245,196,81,.25);}
.rank-no.r2{background:linear-gradient(135deg,#a5b4fc,#c084fc);}
.rank-no.r3{background:linear-gradient(135deg,#c084fc,#f0abfc);}
.card-title{flex:1 1 auto;min-width:0;}
.card-title h3{margin:0;font-size:17px;line-height:1.35;}
.card-sub{margin:2px 0 0;font-size:12px;color:var(--faint);line-height:1.5;}
.total{flex:0 0 auto;text-align:right;}
.total b{display:block;font-size:24px;line-height:1.05;letter-spacing:-.02em;font-variant-numeric:tabular-nums;background:linear-gradient(92deg,#f5c451,#ffe9a8);-webkit-background-clip:text;background-clip:text;color:transparent;}
.total span{font-size:10.5px;color:var(--faint);letter-spacing:.04em;}
.badges{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px;}
.dims{display:grid;gap:6px;margin-top:12px;}
.dim{display:grid;grid-template-columns:48px 1fr minmax(92px,auto);align-items:center;gap:8px;}
.dim-name{font-size:12px;color:var(--muted);white-space:nowrap;}
.dim-track{height:7px;border-radius:99px;background:rgba(255,255,255,.07);overflow:hidden;}
.dim-fill{height:100%;border-radius:99px;background:linear-gradient(90deg,#f5c451,#f3dd9e 58%,#a5b4fc);opacity:.9;}
.dim.zero .dim-fill{opacity:.22;}
.dim-val{text-align:right;font-size:10.5px;color:var(--faint);line-height:1.4;white-space:nowrap;font-variant-numeric:tabular-nums;}
.dim-val b{display:block;font-size:12.5px;color:var(--text);font-weight:600;}
.pricing{margin:12px 0 0;padding-top:10px;border-top:1px dashed rgba(255,255,255,.09);font-size:12px;color:var(--muted);line-height:1.7;}
.model-note{margin:6px 0 0;font-size:12px;color:#fcd34d;line-height:1.65;}
.bench{margin:6px 0 0;font-size:11.5px;color:var(--faint);line-height:1.6;}
.bench b{color:var(--muted);font-weight:600;}
.sources{margin-top:9px;font-size:12px;}
.sources-label{display:block;color:var(--faint);margin-bottom:4px;}
.sources ul{list-style:none;margin:0;padding:0;display:grid;gap:4px;}
.sources li{display:flex;flex-wrap:wrap;gap:6px;align-items:center;line-height:1.5;}
.sources a{word-break:break-all;text-decoration:none;border-bottom:1px solid rgba(245,196,81,.3);}
.muted{color:var(--faint);}
.excluded{margin:10px 2px 0;font-size:12px;color:var(--faint);line-height:1.7;}
.excluded b{color:var(--muted);}
.excluded summary{cursor:pointer;color:var(--muted);}
.excluded ul{margin:4px 0 0;padding-left:18px;}
.footer{margin-top:22px;padding-top:14px;border-top:1px solid rgba(255,255,255,.07);font-size:11.5px;line-height:1.8;color:var(--faint);}
.footer a{color:var(--muted);}
.topbar{position:sticky;top:0;z-index:40;background:rgba(10,10,13,.9);backdrop-filter:blur(16px);-webkit-backdrop-filter:blur(16px);border-bottom:1px solid rgba(255,255,255,.08);}
.topbar-inner{max-width:900px;margin:0 auto;padding:8px 14px;display:flex;flex-direction:column;gap:8px;}
.topbar-row{display:flex;align-items:center;gap:8px;flex-wrap:wrap;min-width:0;}
.brand-mini{font-size:13px;font-weight:700;letter-spacing:.01em;color:var(--text);text-decoration:none;white-space:nowrap;}
.brand-mini .grad{background:linear-gradient(100deg,#fffef2 6%,#f5c451 52%,#d9a441);-webkit-background-clip:text;background-clip:text;color:transparent;}
.ver{font-size:11px;line-height:1.5;padding:1px 7px;border-radius:999px;border:1px solid rgba(129,140,248,.4);color:#a5b4fc;background:rgba(129,140,248,.12);white-space:nowrap;font-variant-numeric:tabular-nums;}
.updated{margin-left:auto;font-size:11.5px;color:var(--faint);white-space:nowrap;}
.updated time{color:var(--muted);font-variant-numeric:tabular-nums;}
.search{flex:1 1 150px;min-width:0;display:block;}
.search input{width:100%;height:34px;padding:0 11px;border-radius:10px;border:1px solid var(--line);background:rgba(255,255,255,.04);color:var(--text);font:inherit;font-size:13px;outline:none;}
.search input::placeholder{color:var(--faint);}
.search input:focus{border-color:rgba(245,196,81,.55);box-shadow:0 0 0 3px rgba(245,196,81,.12);}
.sr-only{position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;clip:rect(0,0,0,0);white-space:nowrap;border:0;}
.seg{display:inline-flex;flex:0 0 auto;padding:2px;border-radius:10px;border:1px solid var(--line);background:rgba(255,255,255,.035);}
.seg-btn{appearance:none;border:0;background:transparent;color:var(--muted);font:inherit;font-size:12px;line-height:1.4;padding:5px 10px;border-radius:8px;cursor:pointer;white-space:nowrap;}
.seg-btn[aria-pressed="true"]{color:#201703;background:linear-gradient(92deg,#f5c451,#ffdd87);font-weight:600;}
.seg-btn:focus-visible{outline:2px solid var(--cyan);outline-offset:1px;}
.top-cards{display:grid;gap:10px;margin-top:14px;}
.top-card{display:block;padding:13px 14px;text-decoration:none;color:inherit;transition:border-color .15s;}
.top-card:hover{border-color:rgba(245,196,81,.4);}
.top-card:focus-visible{outline:2px solid var(--cyan);outline-offset:2px;}
.top-card-kicker{display:block;font-size:11px;line-height:1.5;color:var(--cyan);letter-spacing:.02em;font-weight:600;}
.top-card-body{display:flex;justify-content:space-between;align-items:flex-start;gap:10px;margin-top:6px;}
.top-card-info{min-width:0;}
.top-card-name{display:block;font-size:18px;line-height:1.3;color:var(--text);}
.top-card-sub{display:block;margin-top:2px;font-size:12px;color:var(--faint);line-height:1.5;}
.top-card-badges{display:flex;flex-wrap:wrap;gap:5px;margin-top:7px;}
.top-card-score{flex:0 0 auto;text-align:right;}
.top-card-score b{display:block;font-size:26px;line-height:1.05;letter-spacing:-.02em;font-variant-numeric:tabular-nums;background:linear-gradient(92deg,#f5c451,#ffe9a8);-webkit-background-clip:text;background-clip:text;color:transparent;}
.top-card-score span{font-size:10.5px;color:var(--faint);}
.top-card-link{display:inline-block;margin-top:9px;font-size:12px;color:var(--muted);}
.top-card:hover .top-card-link{color:var(--cyan);}
.rankings{scroll-margin-top:128px;}
.model-card[hidden]{display:none;}
.empty-filter{margin:12px 0 0;padding:12px 14px;border-radius:12px;border:1px dashed var(--line);color:var(--faint);font-size:12.5px;text-align:center;background:rgba(255,255,255,.02);}
.empty-filter[hidden]{display:none;}
.extras{margin-top:12px;display:grid;gap:10px;}.extras>*{min-width:0;}
.extra{padding:13px 14px;scroll-margin-top:128px;overflow-wrap:anywhere;}
.extra-head{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;}
.extra-head h3{margin:0;font-size:14px;}
.badge-todo{color:#c4b5fd;background:rgba(139,92,246,.12);border-color:rgba(139,92,246,.4);border-style:dashed;}
.extra-note{margin:6px 0 0;font-size:12px;color:var(--faint);line-height:1.7;}
.extra-note code{color:var(--cyan);font-size:11.5px;}
.extra-todo{margin:8px 0 0;font-size:11.5px;color:var(--muted);}
.todo-list{list-style:none;display:flex;flex-wrap:wrap;gap:6px;margin:6px 0 0;padding:0;}
.todo-list li{font-size:11.5px;line-height:1.5;color:var(--muted);padding:3px 9px;border-radius:8px;border:1px dashed rgba(255,255,255,.16);background:rgba(255,255,255,.03);}
.extra-link{display:inline-block;margin-top:8px;font-size:12.5px;color:var(--cyan);text-decoration:none;border-bottom:1px solid rgba(245,196,81,.3);}
.badge-ai{color:#7dd3fc;background:rgba(56,189,248,.12);border-color:rgba(56,189,248,.4);}
.gd-cats{margin-top:8px;display:grid;gap:10px;}
.gd-cat h4{margin:0;font-size:12.5px;color:var(--cyan);letter-spacing:.02em;}
.gd-desc{margin:2px 0 0;font-size:11.5px;color:var(--faint);line-height:1.6;}
.gd-items{list-style:none;margin:6px 0 0;padding:0;display:grid;gap:8px;}
.gd-item{padding:9px 10px;border-radius:12px;border:1px solid var(--line);background:rgba(255,255,255,.03);}
.gd-title{display:block;font-size:12.5px;line-height:1.5;}
.gd-models{display:flex;flex-wrap:wrap;gap:4px;margin-top:5px;}
.gd-model{font-size:10.5px;line-height:1.5;padding:1px 7px;border-radius:999px;color:#a5b4fc;background:rgba(129,140,248,.12);border:1px solid rgba(129,140,248,.3);}
.gd-line{margin:5px 0 0;font-size:11.5px;color:var(--muted);line-height:1.65;}
.gd-k{display:inline-block;margin-right:5px;font-size:10.5px;color:var(--faint);border:1px solid var(--line);border-radius:6px;padding:0 4px;}
.gd-cost{color:#fcd34d;}
.gd-assume{margin-top:8px;font-size:11px;color:var(--faint);line-height:1.65;}
.gd-assume summary{cursor:pointer;color:var(--muted);}
.gd-assume ul{margin:5px 0 0;padding-left:16px;}
.sg-line{margin:6px 0 0;font-size:12.5px;color:var(--muted);line-height:1.7}
.sg-k{display:inline-block;margin-right:6px;font-size:11px;color:var(--faint);border:1px solid var(--line);border-radius:6px;padding:0 5px}
.sg-list{margin:6px 0 0;padding-left:18px;color:var(--muted);font-size:12px;line-height:1.75}
.sg-list li+li{margin-top:3px}
.sg-models{display:flex;flex-wrap:wrap;gap:4px;margin-top:6px}
.cl-list{list-style:none;margin:8px 0 0;padding:0;display:grid;gap:8px;}
.cl-item{padding:9px 10px;border-radius:12px;border:1px solid var(--line);background:rgba(255,255,255,.03);}
.cl-head{display:flex;flex-wrap:wrap;gap:6px;align-items:center;font-size:11px;color:var(--faint);}
.cl-type{font-size:10.5px;padding:1px 7px;border-radius:999px;border:1px solid var(--line);color:var(--muted);}
.cl-sum{display:block;margin-top:4px;font-size:12.5px;line-height:1.5;}
.cl-detail{margin:4px 0 0;font-size:11.5px;color:var(--muted);line-height:1.65;overflow-wrap:anywhere;}
.anchor{display:block;height:0;scroll-margin-top:128px;}
.about{margin-top:22px;padding:14px 16px;scroll-margin-top:128px;}
.about h2{margin:0 0 6px;font-size:14px;}
.about p{margin:0;color:var(--muted);font-size:12.5px;line-height:1.75;}
.about .about-meta{margin-top:6px;color:var(--faint);font-size:11.5px;}
.bottom-nav{position:fixed;left:0;right:0;bottom:0;z-index:50;background:rgba(10,10,13,.92);border-top:1px solid rgba(255,255,255,.09);backdrop-filter:blur(16px);-webkit-backdrop-filter:blur(16px);padding-bottom:env(safe-area-inset-bottom);}
.bottom-nav-inner{max-width:900px;margin:0 auto;display:grid;grid-template-columns:repeat(6,1fr);}
.bottom-nav a{display:flex;align-items:center;justify-content:center;padding:12px 4px;font-size:12.5px;line-height:1.4;color:var(--muted);text-decoration:none;letter-spacing:.02em;}
.bottom-nav a:hover{color:var(--text);}
.bottom-nav a:focus-visible{outline:2px solid var(--cyan);outline-offset:-2px;}
.g-sec{margin-top:16px;padding:16px;}
.g-sec h2{margin:0 0 4px;font-size:17px;line-height:1.35;}
.g-sec h3{margin:18px 0 8px;font-size:14px;line-height:1.4;}
.g-note{margin:0;font-size:12px;color:var(--faint);line-height:1.7;}
.g-sub{font-size:12px;color:var(--faint);font-weight:400;margin-left:6px;}
.g-foot{margin:8px 0 0;font-size:11.5px;color:var(--faint);line-height:1.7;}
.rec-grid{display:grid;gap:10px;margin-top:12px;}
.rec-card{display:flex;flex-direction:column;gap:3px;padding:12px 13px;border-radius:14px;border:1px solid var(--line);background:rgba(255,255,255,.03);text-decoration:none;color:inherit;transition:border-color .15s;}
.rec-card:hover{border-color:rgba(245,196,81,.45);}
.rec-card:focus-visible{outline:2px solid var(--cyan);outline-offset:2px;}
.rec-kicker{font-size:11px;color:var(--cyan);font-weight:600;letter-spacing:.02em;}
.rec-name{font-size:15px;line-height:1.4;}
.rec-val{font-size:12px;color:var(--muted);font-variant-numeric:tabular-nums;}
.rec-link{margin-top:4px;font-size:12px;color:var(--faint);}
.rec-card:hover .rec-link{color:var(--cyan);}
.table-wrap{margin-top:10px;overflow-x:auto;border:1px solid var(--line);border-radius:12px;-webkit-overflow-scrolling:touch;}
.g-table{border-collapse:collapse;width:100%;min-width:560px;font-size:12.5px;line-height:1.55;}
.g-table th{text-align:left;font-size:11.5px;font-weight:600;color:var(--faint);padding:8px 10px;border-bottom:1px solid var(--line);white-space:nowrap;background:rgba(255,255,255,.03);}
.g-table td{padding:8px 10px;border-bottom:1px solid rgba(255,255,255,.06);vertical-align:top;white-space:nowrap;}
.g-table tbody tr:last-child td{border-bottom:0;}
.g-table th.num,.g-table td.num{text-align:right;font-variant-numeric:tabular-nums;}
.g-table td b{font-weight:600;}
.g-table a{text-decoration:none;color:var(--text);}
.g-table a:hover{color:var(--cyan);}
.td-sub{display:block;font-size:11px;color:var(--faint);line-height:1.5;}
.g-table td.wrap{white-space:normal;min-width:220px;}
.lib-vendor{margin:16px 0 0;font-size:13.5px;}
.lib-vendor .muted{font-weight:400;font-size:12px;margin-left:6px;}
.lib-grid{display:grid;gap:10px;margin-top:8px;}
.lib-card{padding:12px 13px;border-radius:14px;border:1px solid var(--line);background:rgba(255,255,255,.03);scroll-margin-top:128px;}
.lib-head{display:flex;align-items:center;gap:6px;flex-wrap:wrap;}
.lib-head b{font-size:15px;line-height:1.4;}
.lib-id{font-size:11px;color:var(--faint);font-family:ui-monospace,SFMono-Regular,Consolas,monospace;}
.lib-sub{margin:4px 0 0;font-size:12px;color:var(--faint);line-height:1.6;}
.lib-price{margin:6px 0 0;font-size:12.5px;color:var(--muted);line-height:1.65;}
.lib-dims{margin:6px 0 0;font-size:12px;color:var(--muted);line-height:1.65;}
.lib-note{margin:6px 0 0;font-size:11.5px;color:#fcd34d;line-height:1.6;}
.bench{margin:6px 0 0;font-size:11.5px;color:var(--faint);line-height:1.6;}
.bench b{color:var(--muted);font-weight:600;}
.lib-src{margin:6px 0 0;font-size:11.5px;color:var(--faint);line-height:1.6;}
.lib-src a{word-break:break-all;}
.sc-grid{display:grid;gap:10px;margin-top:12px;}
.sc-card{padding:12px 13px;border-radius:14px;border:1px solid var(--line);background:rgba(255,255,255,.03);}
.sc-head{display:flex;align-items:baseline;justify-content:space-between;gap:8px;}
.sc-head h3{margin:0;font-size:14px;}
.sc-head .extra-link{margin-top:0;}
.sc-links{display:inline-flex;flex-wrap:wrap;gap:8px;justify-content:flex-end;}
.sc-desc{margin:6px 0 0;font-size:12.5px;color:var(--muted);line-height:1.65;}
.sc-top{margin:8px 0 0;font-size:12px;color:var(--faint);line-height:1.6;}
.sc-top b{color:var(--text);}
@media (min-width:720px){.wrap{padding:26px 20px 100px;}.rank-head{padding:18px 20px;}.model-card{padding:16px 20px;}.top-cards{grid-template-columns:1fr 1fr;}.extras{grid-template-columns:1fr 1fr;}.strategy-block{grid-column:1/-1;}.rec-grid{grid-template-columns:1fr 1fr;}.lib-grid{grid-template-columns:1fr 1fr;}.sc-grid{grid-template-columns:1fr 1fr;}}
@media (prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important;scroll-behavior:auto!important;}}
.skip-link{position:absolute;left:8px;top:-44px;z-index:100;padding:8px 12px;border-radius:8px;background:#141009;color:#f5c451;font-size:12.5px;line-height:1.4;text-decoration:none;border:1px solid rgba(245,196,81,.5);}
.skip-link:focus{top:8px;outline:2px solid var(--cyan);outline-offset:2px;}

/* ---- 版式切换（手机版/电脑版手动覆盖；不选时按屏幕宽度自动） ---- */
html.fmt-m .wrap{max-width:620px;}
html.fmt-m .top-cards,html.fmt-m .extras,html.fmt-m .rec-grid,html.fmt-m .lib-grid,html.fmt-m .sc-grid{grid-template-columns:1fr;}
html.fmt-m .hub-grid{grid-template-columns:repeat(2,1fr);}
html.fmt-d .wrap,html.fmt-d .topbar-inner,html.fmt-d .bottom-nav-inner{max-width:1180px;}
html.fmt-d .top-cards,html.fmt-d .extras{grid-template-columns:1fr 1fr;}
html.fmt-d .strategy-block{grid-column:1/-1;}
html.fmt-d .rec-grid,html.fmt-d .lib-grid,html.fmt-d .sc-grid{grid-template-columns:1fr 1fr;}
html.fmt-d .hub-grid{grid-template-columns:repeat(4,1fr);}
.fmt-seg{display:inline-flex;flex:0 0 auto;margin-left:auto;border:1px solid var(--line);border-radius:999px;overflow:hidden;}
.fmt-btn{appearance:none;border:0;background:transparent;color:var(--muted);font:inherit;font-size:11.5px;line-height:1.5;padding:3px 10px;cursor:pointer;}
.fmt-btn+.fmt-btn{border-left:1px solid var(--line);}
.fmt-btn[aria-pressed="true"]{background:linear-gradient(92deg,#f5c451,#ffdd87);color:#221a06;font-weight:600;}
/* ---- 黑金：板块标题金色竖条 ---- */
.g-sec h2,.guide h2,.hub-sec h2,.extra-head h3{padding-left:9px;border-left:3px solid #f5c451;}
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
    var fc = document.getElementById('filter-count');
    if (fc) fc.textContent = shown === 0 ? '当前筛选下没有匹配的模型' : ('当前场景显示 ' + shown + ' 个模型');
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
  var sgFromHash = hash.indexOf('sg-') === 0;
  if (sgFromHash) hash = hash.slice(3);
  var matched = tabs.some(function (t) { return t.getAttribute('data-scenario') === hash; });
  if (hash && matched) activate(hash);
  else applyFilter();
  if (sgFromHash && matched) {
    var sgAnchor = document.getElementById('sg-' + hash) || (visiblePanel() && visiblePanel().querySelector('.scenario-guide-block'));
    if (sgAnchor && sgAnchor.scrollIntoView) sgAnchor.scrollIntoView({ block: 'start' });
  }
})();
""".strip()

MAIN_CSS = """
/* --- 主页（main.html）板块导航 --- */
.hub-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(160px,1fr));gap:12px;margin-top:16px}
.hub-card{display:flex;flex-direction:column;gap:8px;padding:16px 14px;border-radius:16px;border:1px solid var(--line);background:var(--glass);color:var(--text);text-decoration:none;transition:transform .15s ease,border-color .15s ease}
.hub-card:hover{transform:translateY(-3px);border-color:rgba(245,196,81,.45)}
.hub-icon{width:30px;height:30px;color:var(--cyan)}
.hub-icon svg{width:100%;height:100%;fill:none;stroke:currentColor;stroke-width:1.6;stroke-linecap:round;stroke-linejoin:round}
.hub-t{font-size:14px;font-weight:700;line-height:1.4}
.hub-d{font-size:11.5px;color:var(--muted);line-height:1.6}
.hub-chips{display:flex;flex-wrap:wrap;gap:8px;margin-top:14px}
.hub-chips a{font-size:12.5px;color:var(--text);text-decoration:none;border:1px solid var(--line);border-radius:999px;padding:6px 14px;background:var(--glass);transition:border-color .15s ease}
.hub-chips a:hover{border-color:rgba(245,196,81,.45)}
.hub-sec{margin-top:26px}
.hub-sec h2{font-size:16px;margin:0 0 4px}
.hub-sec .hub-sub{font-size:12px;color:var(--faint);margin:0}
"""


def render_main_page(*, base: str, rankings_doc: dict, models_doc: dict, guides_doc: dict, scenario_guides_doc: dict, subscriptions_doc: dict, changelog_doc: dict, now: datetime) -> str:
    """主页（main.html）：站点板块导航，每板块一张图标卡片，点进去直达对应内容。"""
    models = models_doc.get("models") or []
    rankings = rankings_doc.get("rankings") or []
    scenario_n = len(rankings)
    guides_items = sum(len(g.get("items") or []) for g in (guides_doc.get("guides") or []) if g.get("scenario") != "ecommerce")
    ecom_n = sum(len(g.get("items") or []) for g in (guides_doc.get("guides") or []) if g.get("scenario") == "ecommerce")
    sg_n = len(scenario_guides_doc.get("guides") or [])
    subs_n = len((subscriptions_doc.get("subscriptions") or []))
    cl_n = len(changelog_doc.get("entries") or [])
    archive_n = len([p for p in ARCHIVE_DIR.glob("*.html") if ARCHIVE_DATE_RE.match(p.stem)])
    icon = {
        "rank": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 20V10M10 20V4M16 20v-7M21 20H3"/></svg>',
        "sg": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 4 3 6v14l6-2 6 2 6-2V4l-6 2-6-2Zm0 0v14m6-12v14"/></svg>',
        "combo": '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="3" width="8" height="8" rx="1.5"/><rect x="13" y="3" width="8" height="8" rx="1.5"/><rect x="3" y="13" width="8" height="8" rx="1.5"/><rect x="13" y="13" width="8" height="8" rx="1.5"/></svg>',
        "ecom": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 4h2l2.6 12h11l2.4-8H6"/><circle cx="9.5" cy="20" r="1.4"/><circle cx="17.5" cy="20" r="1.4"/></svg>',
        "picks": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m12 3 2.7 5.8 6.3.7-4.7 4.4 1.3 6.1L12 17l-5.6 3 1.3-6.1L3 9.5l6.3-.7L12 3Z"/></svg>',
        "price": '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M8.5 7.5 12 12.5l3.5-5M12 12.5V18M9 14.5h6M9 17h6"/></svg>',
        "subs": '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="5" width="18" height="14" rx="2.5"/><path d="M3 10h18M6.5 15h4"/></svg>',
        "lib": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v16H6.5A2.5 2.5 0 0 0 4 21.5v-16ZM4 19h16"/></svg>',
        "weights": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16"/><circle cx="9" cy="7" r="2"/><circle cx="15" cy="12" r="2"/><circle cx="7.5" cy="17" r="2"/></svg>',
        "archive": '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.5 2"/></svg>',
    }
    cards = [
        ("rank", "排行榜单", f"{scenario_n} 条场景榜 · 每周一更新", "./index.html#rankings"),
        ("sg", "场景攻略", f"{sg_n} 个场景怎么整体选模型", "./sg.html"),
        ("combo", "组合攻略", f"{guides_items} 条多模型编排 · 7 类模式", "./combo.html"),
        ("ecom", "电商攻略", f"{ecom_n} 条模块分工 · 素材 / 选品 / 获客", "./ecommerce.html"),
        ("picks", "选型建议", "8 张自动计算的推荐卡", "./picks.html"),
        ("price", "API 价格对比", f"{len(models)} 个模型 · 折算人民币", "./price.html"),
        ("subs", "订阅对比", f"{subs_n} 个套餐 · 月付标准价", "./subs.html"),
        ("lib", "模型库", f"{len(models)} 个模型档案与评分", "./models.html"),
        ("weights", "场景与权重", f"{scenario_n} 个场景的六维权重", "./weights.html"),
        ("archive", "归档快照", f"{archive_n} 份历史版本", "./archive/"),
        ("cl", "变更日志", f"{cl_n} 条数据与口径变更", "./changelog.html"),
    ]
    icon["cl"] = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 4h11l3 3v13H5V4Zm3 6h8M8 14h8M8 17h5"/></svg>'
    cards_html = "".join(
        f'<a class="hub-card" href="{href}">'
        f'<span class="hub-icon">{icon[key]}</span>'
        f'<span class="hub-t">{esc(title)}</span>'
        f'<span class="hub-d">{esc(desc)}</span></a>'
        for key, title, desc, href in cards
    )
    chips = "".join(
        f'<a href="./index.html#{esc(r.get("scenario"))}">{esc(SCENARIO_LABELS.get(r.get("scenario"), r.get("scenario")))}</a>'
        for r in rankings if r.get("scenario")
    )
    now_short = now.strftime("%Y-%m-%d %H:%M")
    body = f"""
<header class="hero">
  <div class="eyebrow"><span class="pill">站点导航</span><a class="pill" href="./index.html">← 排行榜单</a></div>
  <h1>大模型<span class="grad">使用指南</span></h1>
  <p class="lead">每个板块一张卡片，点进去直达对应内容；不用再翻页面找。</p>
  <div class="meta-row">
    <span><b>模型</b> {len(models)}</span>
    <span><b>榜单</b> {scenario_n}</span>
    <span><b>攻略</b> {guides_items + ecom_n} 条</span>
    <span><b>数据更新</b> {esc(now_short)}</span>
  </div>
</header>
<section class="hub-sec" aria-label="板块导航">
  <h2>全部板块</h2>
  <p class="hub-sub">按用途点卡片；灰金色边框为悬停反馈，移动端两列起自适应。</p>
  <div class="hub-grid">{cards_html}</div>
</section>
<section class="hub-sec" aria-label="场景直达">
  <h2>直达某个场景榜</h2>
  <p class="hub-sub">点击自动切到榜单页对应场景 tab。</p>
  <div class="hub-chips">{chips}</div>
</section>"""
    footer = f'<footer class="footer">站点导航 · 数据更新 {esc(now_short)}（北京时间） · <a href="./index.html">排行榜单</a> · <a href="./guide.html">使用指南</a> · <a href="./archive/">归档</a></footer>'
    meta_desc = "大模型使用指南站点导航：排行榜单、场景攻略、组合攻略、电商攻略、选型建议、价格对比、订阅对比、模型库、归档，一页直达。"
    return PAGE_TEMPLATE.substitute(
        title="站点导航 · 大模型使用指南",
        meta_desc=esc(meta_desc),
        seo=render_seo_head(canonical=SITE_URL + "main.html", og_type="website", title="站点导航 · 大模型使用指南", desc=meta_desc),
        head_links=(
            f'<link rel="manifest" href="{base}manifest.json">\n'
            f'<link rel="icon" href="{base}icons/icon-v2.svg" type="image/svg+xml">\n'
            f'<link rel="icon" href="{base}favicon-v2.ico" sizes="any">\n'
            f'<link rel="apple-touch-icon" sizes="180x180" href="{base}icons/apple-touch-icon-v2.png">'
        ),
        body_cls="",
        css=PAGE_CSS.replace("$hero_css", "") + MAIN_CSS,
        topbar=render_topbar(mode="main", rankings_doc=rankings_doc, now=now),
        body=body,
        bottom_nav=render_bottom_nav(base, "main"),
        script=FMT_JS_HTML,
    )


def render_bottom_nav(base: str, mode: str) -> str:
    """底部固定导航。首项恒为「主页」（main.html），保证任何页面一键返回导航。"""
    items_common = [
        (f"{base}main.html", "主页", ""),
        (f"{base}index.html#rankings", "榜单", ""),
        (f"{base}index.html#strategy", "攻略", ""),
        (f"{base}guide.html", "指南", ""),
        (f"{base}archive/", "归档", ""),
        (f"{base}index.html#about", "关于", ""),
    ]
    if mode == "guide":
        items = [(h, l, ' aria-current="page"' if h.endswith("guide.html") else e) for h, l, e in items_common]
    elif mode == "main":
        items = items_common
    else:
        items = [
            (f"{base}main.html", "主页", ""),
            ("#rankings", "榜单", ' data-nav="rankings"'),
            ("#strategy", "攻略", ' data-nav="strategy"'),
            (f"{base}guide.html", "指南", ""),
            ("#archive", "归档", ' data-nav="archive"'),
            ("#about", "关于", ""),
        ]
    links = "".join(f'<a href="{href}"{extra}>{label}</a>' for href, label, extra in items)
    return f'<nav class="bottom-nav" aria-label="页面导航"><div class="bottom-nav-inner">{links}</div></nav>'


SW_JS = """
  if ("serviceWorker" in navigator) {
    var hadController = !!navigator.serviceWorker.controller;
    function showReloadHint() {
      if (document.getElementById("sw-update")) return;
      var btn = document.createElement("button");
      btn.id = "sw-update";
      btn.type = "button";
      btn.textContent = "有新版本，点此刷新";
      btn.setAttribute("style", "position:fixed;right:12px;bottom:76px;z-index:60;padding:8px 12px;border-radius:999px;border:1px solid rgba(245,196,81,.45);background:rgba(10,10,13,.92);color:#f5c451;font:inherit;font-size:12px;line-height:1.4;cursor:pointer;");
      btn.addEventListener("click", function () { window.location.reload(); });
      document.body.appendChild(btn);
    }
    navigator.serviceWorker.addEventListener("controllerchange", function () {
      if (hadController) showReloadHint();
    });
    window.addEventListener("load", function () {
      navigator.serviceWorker.register("./sw.js").catch(function () {});
    });
  }
""".strip()


FMT_JS = """
  (function () {
    var KEY = "fmt";
    function saved() { try { return localStorage.getItem(KEY); } catch (e) { return null; } }
    var cur = saved() || (window.matchMedia && window.matchMedia("(max-width:719px)").matches ? "m" : "d");
    function apply(fmt) {
      var r = document.documentElement;
      r.classList.toggle("fmt-m", fmt === "m");
      r.classList.toggle("fmt-d", fmt === "d");
      var b = document.querySelectorAll(".fmt-btn");
      for (var i = 0; i < b.length; i++) {
        b[i].setAttribute("aria-pressed", b[i].getAttribute("data-fmt") === fmt ? "true" : "false");
      }
    }
    apply(cur);
    document.addEventListener("click", function (ev) {
      var t = ev.target && ev.target.closest ? ev.target.closest(".fmt-btn") : null;
      if (!t) return;
      cur = t.getAttribute("data-fmt");
      try { localStorage.setItem(KEY, cur); } catch (e) {}
      apply(cur);
    });
  })();
""".strip()

FMT_JS_HTML = f"<script>\n{FMT_JS}\n</script>"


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
    if isinstance(value, int) and not isinstance(value, bool):
        if value >= 1_000_000 and value % 1_000_000 == 0:
            return f"{value // 1_000_000}M"
        if value >= 1000 and value % 1000 == 0:
            return f"{value // 1000}K"
        return f"{value:,}"
    return str(value)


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


def fmt_money_orig(value, currency: str) -> str:
    if value is None:
        return "—"
    sym = CURRENCY_SYMBOLS.get(currency, (currency + " ") if currency else "")
    return f"{sym}{fmt_num(value)}"


def fmt_cny(value) -> str:
    if value is None:
        return "—"
    text = f"{float(value):.2f}".rstrip("0").rstrip(".")
    return f"¥{text or '0'}"


def model_cny_price(model: dict) -> tuple:
    """返回 (输入价, 输出价)，单位人民币元 / 百万 tokens；USD 按 FX_USD_CNY 折算，无法换算返回 None。"""
    api = ((model.get("pricing") or {}).get("api")) or {}
    currency = model.get("currency") or ""

    def conv(value):
        if value is None:
            return None
        if currency == "USD":
            return float(value) * FX_USD_CNY
        if currency == "CNY":
            return float(value)
        return None

    return conv(api.get("input_per_mtok")), conv(api.get("output_per_mtok"))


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


_LMARENA_NOTE_RE = re.compile(r"LMArena Elo ([\d.]+) → 归一化 ([\d.]+)")
_AA_NOTE_RE = re.compile(r"AA Intelligence Index ([\d.]+)（([^）]+)）")


def bench_html(model: dict) -> str:
    """benchmarks 行（证据层：LMArena 归一化分 / AA Intelligence Index / benchmark_manual 人工补录；无数据不渲染）。原始值取自 notes 里的溯源标注。"""
    benches = model.get("benchmarks") or {}
    notes = model.get("notes") or ""
    parts = []
    lm_val = benches.get("lmarena")
    if isinstance(lm_val, (int, float)) and not isinstance(lm_val, bool):
        m = _LMARENA_NOTE_RE.search(notes)
        raw = f"Elo {esc(m.group(1))}，" if m else ""
        parts.append(f"LMArena <b>{esc(fmt_num(lm_val))}</b>（{raw}归一化）")
    aa_val = benches.get("aa_intelligence")
    if isinstance(aa_val, (int, float)) and not isinstance(aa_val, bool):
        m = _AA_NOTE_RE.search(notes)
        if m:
            raw = f"Intelligence Index {esc(m.group(2))}" if m.group(2).startswith("v") else esc(m.group(2))
        else:
            raw = "Intelligence Index"
        parts.append(f"AA <b>{esc(fmt_num(aa_val))}</b>（{raw}）")
    manual_parts = []
    for item in model.get("benchmark_manual") or []:
        if not isinstance(item, dict):
            continue
        name, score = item.get("benchmark"), item.get("score")
        if not name or not isinstance(score, (int, float)) or isinstance(score, bool):
            continue
        src = item.get("source") or ""
        suffix = f"（{esc(src)}）" if src else ""
        manual_parts.append(f"{esc(name)} <b>{esc(fmt_num(score))}</b>{suffix}")
    if manual_parts:
        prefix = "manual：" if parts else "manual "
        parts.append(prefix + " · ".join(manual_parts))
    if not parts:
        return ""
    return f'\n  <p class="bench">benchmarks：{" · ".join(parts)}</p>'


def render_model_card(rank_no: int, mid: str, entry: dict, model: dict, weights: dict) -> str:
    name = model.get("name") or mid
    vendor = model.get("vendor") or "—"
    country = model.get("country") or "—"
    mtype = TYPE_LABELS.get(model.get("type"), model.get("type") or "—")
    conf = model.get("confidence") if model.get("confidence") in CONF_LABELS else "low"
    badges = [f'<span class="badge conf-{conf}">模型置信度：{conf}</span>']
    sources = [s for s in (model.get("sources") or []) if isinstance(s, dict)]
    any_mock = any(is_mock_url(str(s.get("url") or "")) for s in sources)
    if any_mock:
        badges.append('<span class="badge badge-mock">来源：MOCK 占位</span>')
    if entry.get("downweight") is not None:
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
    bench = bench_html(model)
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
  {notes_html}{bench}
  {sources_html}
</li>"""


def validate_guides_coverage(guides_doc: dict, scenarios: list[dict], models: list[dict]) -> list[str]:
    """schema 表达不了的约束：11 场景各一条、七类每类 1-3 条、models 必须存在于 models.json。

    GUIDE_ONLY_SCENARIOS：只做组合攻略板块、不进场景榜的 scenario（如 ecommerce），
    放行「不在 scenarios.json」检查，其余校验（七类 1-3 条、models 存在）照常执行。
    """
    guide_only = {"ecommerce"}
    problems: list[str] = []
    scenario_ids = [s.get("id") for s in scenarios]
    model_ids = {m.get("id") for m in models}
    category_ids = [c.get("id") for c in guides_doc.get("categories") or []]
    if len(set(category_ids)) != len(category_ids):
        problems.append("categories 存在重复 id")
    seen: set = set()
    for g in guides_doc.get("guides") or []:
        sid = g.get("scenario")
        if sid not in scenario_ids and sid not in guide_only:
            problems.append(f"guides.scenario={sid} 不在 scenarios.json 中")
            continue
        if sid in seen:
            problems.append(f"guides.scenario={sid} 重复出现")
        seen.add(sid)
        per_cat = {cid: 0 for cid in category_ids}
        for it in g.get("items") or []:
            cid = it.get("category")
            if cid not in per_cat:
                problems.append(f"{sid}: 未知 category={cid}")
                continue
            per_cat[cid] += 1
            for mid in it.get("models") or []:
                if mid not in model_ids:
                    problems.append(f"{sid}/{cid}: 模型 id 不存在于 models.json：{mid}")
        for cid, n in per_cat.items():
            if not 1 <= n <= 3:
                problems.append(f"{sid}/{cid}: 条目数={n}，要求 1-3 条")
    for sid in scenario_ids:
        if sid not in seen:
            problems.append(f"缺少场景 {sid} 的攻略")
    return problems


def validate_scenario_guides_coverage(guides_doc: dict, scenarios: list[dict], models: list[dict]) -> list[str]:
    """schema 表达不了的约束：11 场景各一条、scenario 不重复、models 必须存在于 models.json。"""
    problems: list[str] = []
    scenario_ids = [s.get("id") for s in scenarios]
    model_ids = {m.get("id") for m in models}
    seen: set = set()
    for g in guides_doc.get("guides") or []:
        sid = g.get("scenario")
        if sid not in scenario_ids:
            problems.append(f"scenario_guides.scenario={sid} 不在 scenarios.json 中")
            continue
        if sid in seen:
            problems.append(f"scenario_guides.scenario={sid} 重复出现")
        seen.add(sid)
        for mid in g.get("models") or []:
            if mid not in model_ids:
                problems.append(f"{sid}: 模型 id 不存在于 models.json：{mid}")
    for sid in scenario_ids:
        if sid not in seen:
            problems.append(f"缺少场景 {sid} 的场景攻略")
    return problems


def render_scenario_guide_block(scenario: str, scenario_guides_doc: dict, model_by_id: dict, anchor: str) -> str:
    """读 scenario_guides.json 渲染当前场景的整体攻略；标「AI 草稿 · 待复核」。无条目返回空串。"""
    guide = next((g for g in scenario_guides_doc.get("guides") or [] if g.get("scenario") == scenario), None)
    if not guide:
        return ""
    flow = "".join(f"<li>{esc(x)}</li>" for x in guide.get("flow") or [])
    pitfalls = "".join(f"<li>{esc(x)}</li>" for x in guide.get("pitfalls") or [])
    model_badges = []
    for mid in guide.get("models") or []:
        m = model_by_id.get(mid) or {}
        model_badges.append(f'<span class="gd-model" title="{esc(mid)}">{esc(m.get("name") or mid)}</span>')
    models_html = f'\n    <div class="sg-models">{"".join(model_badges)}</div>' if model_badges else ""
    return f"""
  <section class="extra glass scenario-guide-block">{anchor}
    <div class="extra-head"><h3>场景攻略</h3><span class="badge badge-ai">AI 草稿 · 待复核</span></div>
    <p class="extra-note">{esc(scenario_guides_doc.get("disclaimer"))}</p>
    <p class="sg-line"><span class="sg-k">适合任务</span>{esc(guide.get("task_fit"))}</p>
    <p class="sg-line"><span class="sg-k">怎么选</span>{esc(guide.get("model_pick"))}</p>
    <p class="sg-line"><span class="sg-k">推荐流程</span></p>
    <ol class="sg-list">{flow}</ol>
    <p class="sg-line"><span class="sg-k">常见坑</span></p>
    <ul class="sg-list">{pitfalls}</ul>
    <p class="sg-line"><span class="sg-k">与组合攻略</span>{esc(guide.get("vs_combo"))}</p>{models_html}
  </section>"""


def render_strategy_block(guides_doc: dict, scenario: str, model_by_id: dict, anchor: str, title: str = "组合模型使用攻略") -> str:
    """读 guides.json 渲染当前场景的七类组合用法；标「AI 草稿 · 待复核」。"""
    categories = guides_doc.get("categories") or []
    guide = next((g for g in guides_doc.get("guides") or [] if g.get("scenario") == scenario), None)
    by_cat: dict = {}
    for it in (guide or {}).get("items") or []:
        by_cat.setdefault(it.get("category"), []).append(it)

    groups = []
    for c in categories:
        items = by_cat.get(c.get("id")) or []
        if not items:
            continue
        cards = []
        for it in items:
            names = []
            for mid in it.get("models") or []:
                m = model_by_id.get(mid) or {}
                names.append(f'<span class="gd-model" title="{esc(mid)}">{esc(m.get("name") or mid)}</span>')
            cards.append(
                f'<li class="gd-item"><b class="gd-title">{esc(it.get("title"))}</b>'
                f'<span class="gd-models">{"".join(names)}</span>'
                f'<p class="gd-line"><span class="gd-k">适合</span>{esc(it.get("fit"))}</p>'
                f'<p class="gd-line"><span class="gd-k">用法</span>{esc(it.get("how"))}</p>'
                f'<p class="gd-line gd-cost"><span class="gd-k">成本</span>{esc(it.get("cost"))}</p></li>'
            )
        groups.append(
            f'<div class="gd-cat"><h4>{esc(c.get("name"))} <span class="scenario-id">{esc(c.get("id"))}</span></h4>'
            f'<p class="gd-desc">{esc(c.get("desc"))}</p>'
            f'<ul class="gd-items">{"".join(cards)}</ul></div>'
        )

    assumptions = "".join(f"<li>{esc(x)}</li>" for x in guides_doc.get("cost_assumptions") or [])
    assumption_note = (
        f'<details class="gd-assume"><summary>成本估算假设（{len(guides_doc.get("cost_assumptions") or [])} 条）</summary>'
        f'<ul>{assumptions}</ul></details>'
        if assumptions
        else ""
    )
    return f"""
  <section class="extra glass strategy-block">{anchor}
    <div class="extra-head"><h3>{esc(title)}</h3><span class="badge badge-ai">AI 草稿 · 待复核</span></div>
    <p class="extra-note">{esc(guides_doc.get("disclaimer"))}</p>
    <div class="gd-cats">{"".join(groups)}</div>
    {assumption_note}
  </section>"""


def render_changelog_block(changelog_doc: dict) -> str:
    """读 changelog.json 渲染变更日志（date 倒序，同日新在前）。"""
    indexed = list(enumerate(changelog_doc.get("entries") or []))
    indexed.sort(key=lambda t: (t[1].get("date") or "", t[0]), reverse=True)
    entries = [e for _, e in indexed]
    items = "".join(
        f'<li class="cl-item"><div class="cl-head"><span class="cl-date">{esc(e.get("date"))}</span>'
        f'<span class="cl-type">{esc(e.get("type"))}</span>'
        f'<span class="cl-ver">v{esc(e.get("version"))}</span></div>'
        f'<b class="cl-sum">{esc(e.get("summary"))}</b>'
        f'<p class="cl-detail">{esc(e.get("detail"))}</p></li>'
        for e in entries
    )
    return f"""
  <section class="extra glass changelog-block">
    <div class="extra-head"><h3>变更日志</h3><span class="badge badge-ai">数据源 data/changelog.json</span></div>
    <ul class="cl-list">{items}</ul>
  </section>"""


def render_extras(
    is_first: bool,
    base: str,
    *,
    scenario_guides_doc: dict,
    guides_doc: dict,
    changelog_doc: dict,
    scenario: str,
    model_by_id: dict,
) -> str:
    sg_anchor = f'<span class="anchor" id="sg-{esc(scenario)}"></span>'
    strategy_anchor = '<span class="anchor" id="strategy"></span>' if is_first else ""
    archive_anchor = '<span class="anchor" id="archive"></span>' if is_first else ""
    return f"""
<div class="extras">{render_scenario_guide_block(scenario, scenario_guides_doc, model_by_id, sg_anchor)}{render_strategy_block(guides_doc, scenario, model_by_id, strategy_anchor)}{render_changelog_block(changelog_doc)}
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
    total_text = f"{float(entry.get('total', 0)):.1f}"
    return f"""
<a class="top-card glass" href="#rankings" data-goto-scenario="{esc(scenario)}">
  <span class="top-card-kicker">{esc(label)} · {esc(scenario)}</span>
  <div class="top-card-body">
    <div class="top-card-info">
      <b class="top-card-name">{esc(name)}</b>
      <span class="top-card-sub">{esc(vendor)} · {esc(country)}</span>
      <span class="top-card-badges"><span class="badge conf-{conf}">模型置信度：{conf}</span></span>
    </div>
    <div class="top-card-score"><b>{esc(total_text)}</b><span>总分</span></div>
  </div>
  <span class="top-card-link">查看榜单 →</span>
</a>"""


def render_panel(
    r: dict,
    model_by_id: dict,
    is_first: bool,
    base: str,
    *,
    scenario_guides_doc: dict,
    guides_doc: dict,
    changelog_doc: dict,
) -> str:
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
        if len(excluded) > 5:
            excluded_html = (
                f'<details class="excluded"><summary>已排除 {len(excluded)} 个低置信模型（confidence=low，待人工评分）</summary>'
                f'<ul><li>{"</li><li>".join(ex_items)}</li></ul></details>'
            )
        else:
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
    <p class="conf-note">维度原始分：cost 由 API 价格公式派生（price_index）；effect 有 LMArena 时用线性对齐后的 LMArena 分、缺 LMArena 有 AA 时用对齐后的 AA Intelligence Index（合计匹配 28/37），其余模型与其余四维为人工初评（未接实测基准），不是统一基准的实测分。</p>
    <div class="weights">{''.join(chips)}</div>
    {render_tech_details(r)}
  </header>
  <ol class="cards">{cards}
  </ol>
  <p class="empty-filter" hidden>当前筛选下没有匹配的模型</p>
  {excluded_html}
  {render_extras(is_first, base, scenario_guides_doc=scenario_guides_doc, guides_doc=guides_doc, changelog_doc=changelog_doc, scenario=sid, model_by_id=model_by_id)}
</section>"""


def render_topbar(*, mode: str, rankings_doc: dict, now: datetime) -> str:
    rankings = rankings_doc.get("rankings") or []
    version = rankings_doc.get("schema_version") or "—"
    algo = next((r.get("algorithm_version") for r in rankings if r.get("algorithm_version")), "—")
    now_iso = now.isoformat()
    now_short = now.strftime("%Y-%m-%d %H:%M")
    label = "数据时间" if mode == "archive" else "最后成功更新"
    time_id = "" if mode == "archive" else ' id="last-updated"'
    # main.html 是纯导航页，没有搜索脚本，不渲染搜索框与国家筛选
    search_row = "" if mode == "main" else f"""
    <div class="topbar-row">
      <label class="search"><span class="sr-only">搜索当前场景的模型</span>
        <input id="model-search" type="search" placeholder="搜索模型名 / 厂商（当前场景）" autocomplete="off" enterkeyhint="search">
      </label>
      <div class="seg" role="group" aria-label="按国家/地区筛选">
        <button type="button" class="seg-btn" data-country-filter="all" aria-pressed="true">全部</button>
        <button type="button" class="seg-btn" data-country-filter="CN" aria-pressed="false">国内</button>
        <button type="button" class="seg-btn" data-country-filter="other" aria-pressed="false">国外</button>
      </div>
    </div>"""
    return f"""<header class="topbar">
  <div class="topbar-inner">
    <div class="topbar-row">
      <a class="brand-mini" href="#top">大模型<span class="grad">使用指南</span></a>
      <span class="ver" title="数据契约 rankings {esc(version)} · 算法 {esc(algo)}">v{esc(version)}</span>
      <span class="updated">{label}：<time{time_id} datetime="{esc(now_iso)}">{esc(now_short)}</time></span>
      <div class="fmt-seg" role="group" aria-label="版式切换">
        <button type="button" class="fmt-btn" data-fmt="m">手机版</button>
        <button type="button" class="fmt-btn" data-fmt="d">电脑版</button>
      </div>
    </div>{search_row}
  </div>
</header>"""


def count_excluded(rankings: list[dict]) -> int:
    """所有榜单 excluded 的模型 id 并集计数（不只看第一条榜）。"""
    ids = set()
    for r in rankings:
        for e in r.get("excluded") or []:
            if isinstance(e, dict) and e.get("id"):
                ids.add(e["id"])
    return len(ids)


def _pick_extreme(models: list[dict], value_fn, pick=max):
    """在 models 中按 value_fn 取极值模型列表（并列全部返回）；忽略 None。"""
    best = None
    winners = []
    for m in models:
        v = value_fn(m)
        if v is None:
            continue
        if best is None or (v > best if pick is max else v < best):
            best = v
            winners = [m]
        elif v == best:
            winners.append(m)
    return best, winners


def _rec_card(kicker: str, names: list[str], val_text: str, href: str, link_label: str) -> str:
    if not names:
        return ""
    if len(names) == 1:
        label = names[0]
    elif len(names) == 2:
        label = f"{names[0]} / {names[1]}"
    else:
        label = f"{names[0]} 等 {len(names)} 个"
    return (
        f'<a class="rec-card" href="{esc(href)}">'
        f'<span class="rec-kicker">{esc(kicker)}</span>'
        f'<b class="rec-name">{esc(label)}</b>'
        f'<span class="rec-val">{esc(val_text)}</span>'
        f'<span class="rec-link">{esc(link_label)}</span></a>'
    )


def render_rec_cards(models: list[dict], ranked_ids: set[str] | None = None) -> str:
    """选型建议卡：全部由当前六维评分 / 价格 / 上下文自动计算，并列时全部列出。

    ranked_ids 为榜单上榜模型 id 集合；传入时只在榜模型里选，避免低置信占位模型霸榜。
    """
    if ranked_ids:
        models = [m for m in models if m.get("id") in ranked_ids]

    def score(m, dim):
        if dim == "effect":
            return ranking.effective_effect(m)
        return (m.get("scores") or {}).get(dim)

    def names(winners):
        return [m.get("name") or m.get("id") for m in winners]

    cards = []
    best, ws = _pick_extreme(models, lambda m: score(m, "effect"))
    cards.append(_rec_card("效果最强", names(ws), f"效果 {fmt_num(best)} 分", "./index.html#general", "看综合榜 →"))
    best, ws = _pick_extreme(models, lambda m: score(m, "cost"))
    cards.append(_rec_card("性价比最高", names(ws), f"性价比 {fmt_num(best)} 分", "./index.html#cost", "看性价比榜 →"))
    best, ws = _pick_extreme(models, lambda m: model_cny_price(m)[0], pick=min)
    cards.append(_rec_card("输入价最低", names(ws), f"{fmt_cny(best)} / 百万 tokens", "#price-table", "看价格对比 ↓"))
    best, ws = _pick_extreme(models, lambda m: m.get("context_window"))
    val = f"{best:,} tokens" if isinstance(best, int) and not isinstance(best, bool) else str(best)
    cards.append(_rec_card("上下文最长", names(ws), val, "#models", "看模型库 ↓"))
    for dim, kicker, sid, link_label in (
        ("speed", "速度最快", "search", "看搜索榜 →"),
        ("stability", "稳定性最好", "writing", "看写作榜 →"),
        ("ecosystem", "生态最好", "agent", "看智能体榜 →"),
        ("privacy", "隐私最佳", "study", "看学习榜 →"),
    ):
        best, ws = _pick_extreme(models, lambda m, d=dim: score(m, d))
        cards.append(_rec_card(kicker, names(ws), f"{DIM_LABELS[dim]} {fmt_num(best)} 分", f"./index.html#{sid}", link_label))
    return "".join(c for c in cards if c)


def render_scene_table(rankings: list[dict], model_by_id: dict) -> str:
    rows = []
    for r in rankings:
        sid = r["scenario"]
        rank = r.get("rank") or {}
        scores = r.get("scores") or {}
        if not rank:
            continue
        top_id = min(rank, key=lambda k: rank[k])
        model = model_by_id.get(top_id) or {"name": top_id}
        total = f"{float((scores.get(top_id) or {}).get('total', 0)):.1f}"
        rows.append(
            f'<tr><td><a href="./index.html#{esc(sid)}">{esc(r.get("name") or sid)}</a>'
            f'<span class="td-sub">{esc(sid)}</span></td>'
            f'<td>{esc(model.get("name") or top_id)}</td>'
            f'<td class="num">{esc(total)}</td></tr>'
        )
    return (
        '<div class="table-wrap"><table class="g-table">'
        '<caption class="sr-only">按场景推荐的榜首</caption>'
        '<thead><tr><th>场景（点击看榜）</th><th>榜首模型</th><th class="num">总分</th></tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table></div>'
    )


def render_price_table(models: list[dict]) -> str:
    ordered = []
    for m in models:
        cny_in, cny_out = model_cny_price(m)
        ordered.append((cny_in if cny_in is not None else float("inf"), m.get("id") or "", m, cny_in, cny_out))
    ordered.sort(key=lambda x: (x[0], x[1]))
    rows = []
    for _, mid, m, cny_in, cny_out in ordered:
        api = ((m.get("pricing") or {}).get("api")) or {}
        cur = m.get("currency") or ""
        orig_in = fmt_money_orig(api.get("input_per_mtok"), cur)
        orig_out = fmt_money_orig(api.get("output_per_mtok"), cur)
        ratio = "—"
        if api.get("input_per_mtok") and api.get("output_per_mtok"):
            ratio = f"{float(api['output_per_mtok']) / float(api['input_per_mtok']):.1f}×"
        conf = m.get("confidence") if m.get("confidence") in CONF_LABELS else "low"
        # 人民币定价与折算价相同，不再重复标注原始价
        orig_in_sub = "" if cur == "CNY" else f'<span class="td-sub">{esc(orig_in)}</span>'
        orig_out_sub = "" if cur == "CNY" else f'<span class="td-sub">{esc(orig_out)}</span>'
        rows.append(
            f'<tr><td><a href="#model-{esc(mid)}"><b>{esc(m.get("name") or mid)}</b></a>'
            f'<span class="td-sub">{esc(m.get("vendor") or "—")} · {esc(m.get("country") or "—")}</span></td>'
            f'<td class="num"><b>{esc(fmt_cny(cny_in))}</b>{orig_in_sub}</td>'
            f'<td class="num"><b>{esc(fmt_cny(cny_out))}</b>{orig_out_sub}</td>'
            f'<td class="num">{esc(ratio)}</td>'
            f'<td class="num">{esc(fmt_context(m.get("context_window")))}</td>'
            f'<td><span class="badge conf-{conf}">{conf}</span></td></tr>'
        )
    return (
        '<div class="table-wrap"><table class="g-table">'
        '<caption class="sr-only">API 价格对比：按折算后输入价升序</caption>'
        '<thead><tr><th>模型</th><th class="num">输入价（¥/百万 tokens）</th><th class="num">输出价（¥/百万 tokens）</th>'
        '<th class="num">输出÷输入</th><th class="num">上下文</th><th>置信度</th></tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table></div>'
    )


SUB_PERIOD_LABELS = {"month": "月", "quarter": "季", "year": "年"}


def subscription_cny(price, currency: str):
    """订阅月费折人民币（仅展示用）：CNY 原值，USD 按 FX_USD_CNY 折算，其余返回 None。"""
    if price is None:
        return None
    if currency == "CNY":
        return float(price)
    if currency == "USD":
        return float(price) * FX_USD_CNY
    return None


def render_subscription_table(subscriptions: list[dict]) -> str:
    rows = []
    for s in subscriptions:
        cur = s.get("currency") or ""
        price = s.get("price")
        cny = subscription_cny(price, cur)
        period = SUB_PERIOD_LABELS.get(s.get("period"), s.get("period") or "")
        price_html = (
            f'<b>{esc(fmt_money_orig(price, cur))}</b><span class="td-sub">/{esc(period)}</span>'
            if price is not None
            else '<b>待核实</b>'
        )
        conf = s.get("confidence") if s.get("confidence") in CONF_LABELS else "low"
        src = str(s.get("source_url") or "")
        src_link = (
            f'<a href="{esc(src)}" target="_blank" rel="noopener noreferrer">官方定价页</a>'
            if src.startswith(("http://", "https://"))
            else "—"
        )
        note_bits = []
        if s.get("credits"):
            note_bits.append(esc(s["credits"]))
        if s.get("notes"):
            note_bits.append(f'<span class="td-sub">{esc(s["notes"])}</span>')
        message = "<br>".join(note_bits) if note_bits else "—"
        rows.append(
            f'<tr><td><b>{esc(s.get("vendor") or "—")}</b>'
            f'<span class="td-sub">{esc(s.get("product") or "—")}</span></td>'
            f'<td>{esc(s.get("plan") or "—")}</td>'
            f'<td class="num">{price_html}</td>'
            f'<td class="num">{esc(fmt_cny(cny))}</td>'
            f'<td class="wrap">{message}</td>'
            f'<td class="wrap">{src_link}<span class="td-sub"><span class="badge conf-{conf}">{conf}</span>'
            f'</span></td></tr>'
        )
    return (
        '<div class="table-wrap"><table class="g-table">'
        '<caption class="sr-only">订阅套餐对比：按清单原始顺序</caption>'
        '<thead><tr><th>厂商 / 产品</th><th>套餐</th><th class="num">月费（原币）</th><th class="num">折合 ¥</th>'
        '<th>额度与备注</th><th>来源与状态</th></tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table></div>'
    )


def render_lib_card(m: dict) -> str:
    mid = m.get("id") or ""
    name = m.get("name") or mid
    vendor = m.get("vendor") or "—"
    country = m.get("country") or "—"
    mtype = TYPE_LABELS.get(m.get("type"), m.get("type") or "—")
    conf = m.get("confidence") if m.get("confidence") in CONF_LABELS else "low"
    cur = m.get("currency") or ""
    api = ((m.get("pricing") or {}).get("api")) or {}
    sub = (m.get("pricing") or {}).get("subscription")
    price_bits = []
    if api.get("input_per_mtok") is not None or api.get("output_per_mtok") is not None:
        price_bits.append(
            f"API {fmt_money_orig(api.get('input_per_mtok'), cur)} / {fmt_money_orig(api.get('output_per_mtok'), cur)} 每百万 tokens（入 / 出）"
        )
    if isinstance(sub, dict) and sub.get("monthly") is not None:
        price_bits.append(f"订阅 {fmt_money_orig(sub.get('monthly'), cur)}/月")
    cny_in, cny_out = model_cny_price(m)
    if cur != "CNY" and (cny_in is not None or cny_out is not None):
        price_bits.append(f"≈ {fmt_cny(cny_in)} / {fmt_cny(cny_out)}（固定汇率折算）")
    price_line = " · ".join(price_bits) if price_bits else "价格待核实"
    scores = m.get("scores") or {}
    display_scores = {d: (ranking.effective_effect(m) if d == "effect" else scores.get(d)) for d in ranking.DIMS}
    dims = " · ".join(
        f"{DIM_LABELS[d]} {esc(fmt_num(display_scores.get(d)))}" for d in ranking.DIMS if display_scores.get(d) is not None
    )
    notes = m.get("notes")
    notes_html = f'<p class="lib-note">备注：{esc(notes)}</p>' if notes else ""
    bench = bench_html(m)
    src_links = []
    for s in m.get("sources") or []:
        if not isinstance(s, dict):
            continue
        url = str(s.get("url") or "")
        title = s.get("title") or url or "来源"
        if url.startswith(("http://", "https://")):
            src_links.append(f'<a href="{esc(url)}" target="_blank" rel="noopener noreferrer">{esc(title)}</a>')
        else:
            src_links.append(esc(title))
    src_html = "、".join(src_links) if src_links else "待补充"
    return f"""
<article class="lib-card" id="model-{esc(mid)}">
  <div class="lib-head"><b>{esc(name)}</b><span class="lib-id">{esc(mid)}</span><span class="badge conf-{conf}">模型置信度：{conf}</span></div>
  <p class="lib-sub">{esc(vendor)} · {esc(country)} · {esc(mtype)} · 上下文 {esc(fmt_context(m.get('context_window')))}</p>
  <p class="lib-price">{esc(price_line)}</p>
  <p class="lib-dims">{dims}</p>
  {notes_html}{bench}
  <p class="lib-src">来源：{src_html}</p>
</article>"""


def render_lib_groups(models: list[dict]) -> str:
    groups: dict[str, list[dict]] = {}
    for m in models:
        groups.setdefault(m.get("vendor") or "未分组", []).append(m)
    parts = []
    for vendor, items in groups.items():
        cards = "".join(render_lib_card(m) for m in items)
        parts.append(
            f'<h3 class="lib-vendor">{esc(vendor)}<span class="muted">{len(items)} 个</span></h3>'
            f'<div class="lib-grid">{cards}</div>'
        )
    return "".join(parts)


def render_scenario_cards(rankings: list[dict], scenarios: list[dict], model_by_id: dict) -> str:
    sc_by_id = {s.get("id"): s for s in scenarios if isinstance(s, dict)}
    cards = []
    for r in rankings:
        sid = r["scenario"]
        sname = r.get("name") or sid
        weights = r.get("weights") or {}
        desc = SCENARIO_GUIDE_TEXT.get(sid) or (sc_by_id.get(sid) or {}).get("description") or ""
        chips = "".join(
            f'<span class="chip{" zero" if not weights.get(d, 0) else ""}">{DIM_LABELS[d]} {pct(weights.get(d, 0))}</span>'
            for d in ranking.DIMS
        )
        rank = r.get("rank") or {}
        scores = r.get("scores") or {}
        top_html = ""
        if rank:
            top_id = min(rank, key=lambda k: rank[k])
            m = model_by_id.get(top_id) or {"name": top_id}
            total = f"{float((scores.get(top_id) or {}).get('total', 0)):.1f}"
            top_html = f'<p class="sc-top">当前榜首：<b>{esc(m.get("name") or top_id)}</b> · 总分 {esc(total)}</p>'
        cards.append(
            f"""
<article class="sc-card">
  <div class="sc-head"><h3>{esc(sname)} <span class="scenario-id">{esc(sid)}</span></h3><span class="sc-links"><a class="extra-link" href="./index.html#{esc(sid)}">看榜 →</a><a class="extra-link" href="./index.html#sg-{esc(sid)}">看场景攻略 →</a></span></div>
  <p class="sc-desc">{esc(desc)}</p>
  <div class="weights">{chips}</div>
  {top_html}
</article>"""
        )
    return "".join(cards)


def render_guide_topbar(*, rankings_doc: dict, now: datetime) -> str:
    rankings = rankings_doc.get("rankings") or []
    version = rankings_doc.get("schema_version") or "—"
    algo = next((r.get("algorithm_version") for r in rankings if r.get("algorithm_version")), "—")
    return f"""<header class="topbar">
  <div class="topbar-inner">
    <div class="topbar-row">
      <a class="brand-mini" href="./index.html">大模型<span class="grad">使用指南</span></a>
      <span class="ver" title="数据契约 rankings {esc(version)} · 算法 {esc(algo)}">v{esc(version)}</span>
      <span class="updated">数据更新：<time datetime="{esc(now.isoformat())}">{esc(now.strftime("%Y-%m-%d %H:%M"))}</time></span>
      <div class="fmt-seg" role="group" aria-label="版式切换">
        <button type="button" class="fmt-btn" data-fmt="m">手机版</button>
        <button type="button" class="fmt-btn" data-fmt="d">电脑版</button>
      </div>
    </div>
  </div>
</header>"""


def render_guide_sections(*, models_doc: dict, rankings_doc: dict, scenarios: list[dict], subscriptions_doc: dict, guides_doc: dict) -> dict[str, str]:
    """渲染 guide.html 的六个板块（picks / price / subs / library / ecommerce / scenes），供整页与独立板块页共用。"""
    models = models_doc.get("models") or []
    rankings = rankings_doc.get("rankings") or []
    model_by_id = {m["id"]: m for m in models}
    subs = (subscriptions_doc or {}).get("subscriptions") or []
    subs_vendors = sorted({s.get("vendor") for s in subs if s.get("vendor")})
    subs_updated = str((subscriptions_doc or {}).get("updated_at") or "")[:10] or "—"
    general = next((r for r in rankings if r.get("scenario") == "general"), None)
    ranked_ids = set((general or {}).get("scores") or {})

    picks = f"""
<section class="g-sec glass" id="picks">
  <h2>选型建议</h2>
  <p class="g-note">由当前上榜模型的六维评分与官方价格自动计算（只取榜单内模型，被 policy 排除的不参与）；并列时全部列出。cost 为价格派生分，effect 有 LMArena 时用对齐后的 LMArena 分、缺 LMArena 有 AA 时用对齐后的 AA 分（合计 28/37），其余四维为人工初评（未接实测基准），仅作参考。</p>
  <div class="rec-grid">{render_rec_cards(models, ranked_ids)}</div>
  <h3>按场景推荐的榜首</h3>
  {render_scene_table(rankings, model_by_id)}
</section>"""

    price = f"""
<section class="g-sec glass" id="price-table">
  <h2>API 价格对比<span class="g-sub">每百万 tokens · 按折算后输入价升序</span></h2>
  <p class="g-note">原始价来自各厂商官方定价页；USD 按固定汇率 1 USD = {FX_USD_CNY:g} CNY 折算（写死在 build_site.py，不随行情更新），仅用于横向对比，实际结算以官方为准。</p>
  {render_price_table(models)}
  <p class="g-foot">输出÷输入 = 输出价 ÷ 输入价，越接近 1 说明输出越便宜；点击模型名跳到模型库对应条目。</p>
</section>"""

    subs_html = f"""
<section class="g-sec glass" id="subscriptions">
  <h2>订阅对比<span class="g-sub">{len(subs_vendors)} 家厂商 · {len(subs)} 个套餐 · 月付标准价</span></h2>
  <p class="g-note">厂商面向个人用户的包月订阅（对话 / 编程 / 办公套餐），与按量计费的 API 是两套体系：额度单位各不相同（Credits / 积分 / AFP / 用量窗口），不能换算成 token，也不参与排名。价格取官网月付标准价（人工核对，非自动抓取），促销价与年付折扣写在备注里；官方未列明固定额度的写「—」；USD 按固定汇率 1 USD = {FX_USD_CNY:g} CNY 折算，仅作横向参考，实际以官方结算页为准。</p>
  {render_subscription_table(subs)}
  <p class="g-foot">订阅价核对更新于 {esc(subs_updated)}；每条附官方定价页链接与核对时间；未核实项标 pending。</p>
</section>"""

    library = f"""
<section class="g-sec glass" id="models">
  <h2>模型库<span class="g-sub">{len(models)} 个模型</span></h2>
  <p class="g-note">六维分 0–100：cost 由 API 价格公式派生（price_index：混合价 = 输入价 + 3 × 输出价，折人民币后取对数，越便宜分越高）；effect 有 LMArena 时用线性对齐后的 LMArena 分、缺 LMArena 有 AA 时用对齐后的 AA Intelligence Index（合计匹配 28/37）、其余四维为人工初评（未接实测基准）；隐私分按「训练用途 40 + 存储地 30 + 合规合同 30」口径打分（见 README）。价格与上下文为抓取到的官方数值。</p>
  {render_lib_groups(models)}
</section>"""

    ecommerce_html = ""
    if guides_doc and any(g.get("scenario") == "ecommerce" for g in guides_doc.get("guides") or []):
        ecommerce_html = render_strategy_block(guides_doc, "ecommerce", model_by_id, '<span id="ecommerce"></span>', title="电商组合攻略")

    scenes = f"""
<section class="g-sec glass" id="scenarios">
  <h2>场景与权重说明<span class="g-sub">{len(rankings)} 个场景</span></h2>
  <p class="g-note">每个榜单按该场景的六维权重加权求和；权重显示为归一化后的百分比，未列出的维度沿用默认权重补齐。</p>
  <div class="sc-grid">{render_scenario_cards(rankings, scenarios, model_by_id)}</div>
</section>"""

    return {"picks": picks, "price": price, "subs": subs_html, "library": library, "ecommerce": ecommerce_html, "scenes": scenes}


def render_guide_body(*, models_doc: dict, rankings_doc: dict, scenarios: list[dict], subscriptions_doc: dict, now: datetime, guides_doc: dict | None = None) -> str:
    models = models_doc.get("models") or []
    rankings = rankings_doc.get("rankings") or []
    now_short = now.strftime("%Y-%m-%d %H:%M")
    subs = (subscriptions_doc or {}).get("subscriptions") or []
    secs = render_guide_sections(models_doc=models_doc, rankings_doc=rankings_doc, scenarios=scenarios, subscriptions_doc=subscriptions_doc, guides_doc=guides_doc or {"guides": []})

    hero = f"""
<header class="hero">
  <div class="eyebrow"><span class="pill">使用指南</span><a class="pill" href="./index.html">← 排行榜单</a><a class="pill" href="./main.html">板块导航 →</a></div>
  <h1>大模型<span class="grad">选型指南</span></h1>
  <p class="lead">先看选型建议，再比价格，最后对照模型库与场景权重自己判断。价格与上下文由官方定价页自动抓取（每周一更新）；包月订阅套餐（ChatGPT / Claude / Coding Plan 等）单列「订阅对比」，为人工按官方页核对。六维分中 cost 由 API 价格公式派生（price_index），effect 有 LMArena 时用对齐后的 LMArena 分、缺 LMArena 有 AA 时用对齐后的 AA 分（合计 28/37）、其余四维为人工初评（未接实测基准）；建议由数据自动生成，不构成购买建议。</p>
  <div class="meta-row">
    <span><b>模型</b> {len(models)}</span>
    <span><b>榜单</b> {len(rankings)}</span>
    <span><b>订阅套餐</b> {len(subs)}</span>
    <span><b>数据更新</b> {esc(now_short)}</span>
    <span><b>固定汇率</b> 1 USD = {FX_USD_CNY:g} CNY</span>
  </div>
</header>"""

    footer = (
        f'<footer class="footer">使用指南 · 数据更新 {esc(now_short)}（北京时间） · '
        '<a href="./index.html">← 返回榜单</a> · <a href="./archive/">归档</a></footer>'
    )
    return "\n".join([hero, secs["picks"], secs["price"], secs["subs"], secs["library"], secs["ecommerce"], secs["scenes"], footer])


def render_seo_head(*, canonical: str, og_type: str, title: str, desc: str) -> str:
    """SEO / Open Graph / Twitter Card 标签；URL 一律用 SITE_URL 拼绝对地址。title / desc 传原文，这里统一转义。"""
    return "\n".join(
        [
            f'<link rel="canonical" href="{esc(canonical)}">',
            f'<meta property="og:type" content="{esc(og_type)}">',
            '<meta property="og:site_name" content="大模型使用指南">',
            f'<meta property="og:title" content="{esc(title)}">',
            f'<meta property="og:description" content="{esc(desc)}">',
            f'<meta property="og:url" content="{esc(canonical)}">',
            f'<meta property="og:image" content="{esc(OG_IMAGE_URL)}">',
            '<meta name="twitter:card" content="summary_large_image">',
            f'<meta name="twitter:title" content="{esc(title)}">',
            f'<meta name="twitter:description" content="{esc(desc)}">',
            f'<meta name="twitter:image" content="{esc(OG_IMAGE_URL)}">',
        ]
    )


def render_guide_page(*, base: str, models_doc: dict, rankings_doc: dict, scenarios: list[dict], subscriptions_doc: dict, now: datetime, guides_doc: dict | None = None) -> str:
    title = "使用指南 · 大模型使用指南"
    meta_desc = "大模型使用指南：选型建议、API 价格对比（按固定汇率折算人民币）、订阅套餐对比、模型库与场景权重说明。"
    head_links = (
        f'<link rel="manifest" href="{base}manifest.json">\n'
        f'<link rel="icon" href="{base}icons/icon-v2.svg" type="image/svg+xml">\n'
            f'<link rel="icon" href="{base}favicon-v2.ico" sizes="any">\n'
        f'<link rel="apple-touch-icon" sizes="180x180" href="{base}icons/apple-touch-icon-v2.png">'
    )
    return PAGE_TEMPLATE.substitute(
        title=esc(title),
        meta_desc=esc(meta_desc),
        seo=render_seo_head(canonical=SITE_URL + "guide.html", og_type="website", title=title, desc=meta_desc),
        head_links=head_links,
        body_cls="",
        css=PAGE_CSS.replace("$hero_css", ""),
        topbar=render_guide_topbar(rankings_doc=rankings_doc, now=now),
        body=render_guide_body(models_doc=models_doc, rankings_doc=rankings_doc, scenarios=scenarios, subscriptions_doc=subscriptions_doc, now=now, guides_doc=guides_doc),
        bottom_nav=render_bottom_nav(base, "guide"),
        script=FMT_JS_HTML,
    )


def render_section_page(*, base: str, filename: str, title: str, lead: str, body_html: str, now: datetime, rankings_doc: dict) -> str:
    """独立板块页：一页只放一个板块，hero 首位放「← 返回板块导航」。供 main.html 卡片直达。"""
    now_short = now.strftime("%Y-%m-%d %H:%M")
    meta_desc = lead[:150]
    hero = f"""
<header class="hero">
  <div class="eyebrow"><a class="pill" href="{base}main.html">← 返回板块导航</a><span class="pill">板块页</span></div>
  <h1>{esc(title)}</h1>
  <p class="lead">{esc(lead)}</p>
  <div class="meta-row"><span><b>数据更新</b> {esc(now_short)}</span></div>
</header>"""
    footer = f'<footer class="footer">{esc(title)} · 数据更新 {esc(now_short)}（北京时间） · <a href="{base}main.html">← 板块导航</a></footer>'
    hero_css = (
        "body.has-hero .hero{position:relative;overflow:hidden;margin-top:12px;padding:18px 16px;border-radius:var(--radius);border:1px solid var(--line);"
        f"background-image:linear-gradient(180deg,rgba(10,10,13,.55),rgba(10,10,13,.86) 72%,rgba(10,10,13,.94)),url('{base}assets/hero-city.jpg');"
        "background-size:cover;background-position:center 26%;}\n"
        "body.has-hero .hero>*{position:relative;z-index:1;}\n"
        "@media (min-width:720px){body.has-hero .hero{padding:26px 22px;}}"
    )
    return PAGE_TEMPLATE.substitute(
        title=esc(f"{title} · 大模型使用指南"),
        meta_desc=esc(meta_desc),
        seo=render_seo_head(canonical=SITE_URL + filename, og_type="website", title=f"{title} · 大模型使用指南", desc=meta_desc),
        head_links=(
            f'<link rel="manifest" href="{base}manifest.json">\n'
            f'<link rel="icon" href="{base}icons/icon-v2.svg" type="image/svg+xml">\n'
            f'<link rel="icon" href="{base}favicon-v2.ico" sizes="any">\n'
            f'<link rel="apple-touch-icon" sizes="180x180" href="{base}icons/apple-touch-icon-v2.png">'
        ),
        body_cls="has-hero",
        css=PAGE_CSS.replace("$hero_css", hero_css),
        topbar=render_topbar(mode="main", rankings_doc=rankings_doc, now=now),
        body=hero + body_html + footer,
        bottom_nav=render_bottom_nav(base, "main"),
        script=FMT_JS_HTML,
    )


def render_body(
    *,
    base: str,
    mode: str,
    models_doc: dict,
    rankings_doc: dict,
    now: datetime,
    archive_date: str,
    scenario_guides_doc: dict,
    guides_doc: dict,
    changelog_doc: dict,
) -> str:
    models = models_doc.get("models") or []
    rankings = rankings_doc.get("rankings") or []
    model_by_id = {m["id"]: m for m in models}
    model_count = len(models)
    excluded_count = count_excluded(rankings)
    ranked_count = model_count - excluded_count
    ranking_count = len(rankings)

    if mode == "archive":
        eyebrow = (
            f'<span class="pill">归档快照 · {esc(archive_date)}</span>'
            f'<a class="pill" href="{base}index.html">← 返回首页</a>'
            f'<a class="pill" href="{base}guide.html">使用指南 →</a>'
        )
        lead = (
            f"本页是 {archive_date} 的归档快照，保存当日排名、权重与置信度标注；"
            "价格与上下文由官方定价页抓取，cost 由价格公式派生，effect 有 LMArena 时用对齐后的 LMArena 分、缺 LMArena 有 AA 时用对齐后的 AA 分（合计 28/37），其余四维为人工初评（未接实测基准）。"
        )
    else:
        eyebrow = f'<span class="pill">每周一 12:00 自动更新</span><a class="pill" href="{base}main.html">板块导航 →</a><a class="pill" href="{base}guide.html">使用指南 →</a>'
        lead = (
            "按场景查看模型排名、权重、置信度与来源。"
            f"{model_count} 个模型的价格与上下文由官方定价页自动抓取，cost 由 API 价格公式派生，effect 有 LMArena 时用对齐后的 LMArena 分、缺 LMArena 有 AA 时用对齐后的 AA 分（合计 28/37），其余四维为人工初评（未接实测基准）；"
            "选型建议与 API 价格对比见使用指南。"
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
    <span><b>模型</b> {model_count}（上榜 {ranked_count} / <span title="占位待评模型（confidence=low）临时不进榜">排除 {excluded_count}</span>）</span>
    <span><b>榜单</b> {ranking_count}</span>
    <span><b>数据契约</b> models {esc(models_doc.get("schema_version"))} · rankings {esc(rankings_doc.get("schema_version"))}</span>
  </div>
  {top_cards_html}
</header>"""

    conf_counts = Counter(m.get("confidence") for m in models)
    conf_summary = " / ".join(
        f"{k} {conf_counts[k]} 个" for k in ("high", "medium", "low") if conf_counts.get(k)
    ) or "—"
    top1_ids = [next(iter(r.get("rank") or {})) for r in rankings if r.get("rank")]
    if top1_ids and len(set(top1_ids)) == 1:
        only_id = top1_ids[0]
        only_name = (model_by_id.get(only_id) or {}).get("name") or only_id
        sweep_li = (
            f'<li><b>单模型通吃提示</b>：当前 {len(top1_ids)} 条榜单 top1 均为 {esc(only_name)}——'
            "effect 已按 LMArena / AA 对齐（合计匹配 28/37 模型），其余四维为人工初评、与 price_index 低价共线，默认权重 effect 0.45 + cost 0.30 主导排序；"
            "不代表真实效果差距。</li>"
        )
    else:
        sweep_li = (
            '<li><b>维度口径提示</b>：各场景 top1 不全相同；effect 已按 LMArena / AA 对齐（合计匹配 28/37 模型），'
            "speed / stability / ecosystem / privacy 仍为人工初评（未接实测基准），榜首不代表真实效果差距。</li>"
        )
    guide = f"""
<section class="guide glass" aria-label="置信度与来源说明">
  <h2>置信度与来源怎么看</h2>
  <ul>
    <li><b>榜单置信度</b>是保守口径：取该榜上榜模型置信度的最低档。榜里只要有 1 个 low 模型，整条榜单就是 low；括号里直接写明有几个低置信模型。</li>
    <li><b>模型置信度</b>（high / medium / low）是模型自己的，标在每张模型卡片上，反映整体数据可信度：价格/上下文来自官方页、cost 可由公式复算，但 speed / stability / ecosystem / privacy 仍为人工初评且未接实测基准（benchmarks 为 LMArena / AA，28/37）时最高只到 medium；当前 {conf_summary}。</li>
    {sweep_li}
    <li><b>来源 MOCK 占位</b>：来源 URL 指向 example.com 或 /mock/ 占位地址，不是真实网页；真实抓取替换后该标注自动消失。</li>
    <li><b>维度原始分</b>：cost 由 API 价格公式派生（price_index：混合价 = 输入价 + 3 × 输出价，折人民币后取对数，越便宜分越高，可复算）；effect 有 benchmarks.lmarena 时用线性对齐后的 LMArena 分、缺 LMArena 有 benchmarks.aa_intelligence 时用对齐后的 AA 分（合计匹配 28/37），其余模型与 speed / stability / ecosystem / privacy 为人工初评，未接实测基准。</li>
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

    panels_html = "".join(
        render_panel(r, model_by_id, i == 0, base, scenario_guides_doc=scenario_guides_doc, guides_doc=guides_doc, changelog_doc=changelog_doc)
        for i, r in enumerate(rankings)
    )
    rankings_html = (
        f'<div class="rankings" id="rankings">'
        f'<p id="filter-count" class="sr-only" aria-live="polite"></p>'
        f'{tabs_html}<main>{panels_html}</main></div>'
    )

    about = f"""
<section class="about glass" id="about">
  <h2>关于</h2>
  <p>个人用《大模型使用指南》静态站 / PWA：{model_count} 个模型的价格与上下文由官方定价页自动抓取（每周一 12:00 北京时间更新），{ranking_count} 条场景榜单由 data/scenarios.json 的权重驱动；六维分中 cost 由 API 价格公式派生，其余五维为人工初评（未接实测基准），不构成购买建议。选型建议与 API 价格对比见 <a href="{base}guide.html">使用指南</a>。</p>
  <p class="about-meta">数据：data/models.json（models {esc(models_doc.get("schema_version"))}）· data/rankings.json（rankings {esc(rankings_doc.get("schema_version"))}）· 每周一 12:00（北京时间）自动更新并归档</p>
</section>"""

    if mode == "archive":
        footer = (
            f'<footer class="footer">归档快照 · {esc(archive_date)} · 数据时间 {esc(now.strftime("%Y-%m-%d %H:%M"))}（北京时间） · '
            '<a href="../index.html">← 返回首页</a></footer>'
        )
    else:
        footer = (
            f'<footer class="footer">每周一 12:00 自动更新 · 模型数据 models.json {esc(models_doc.get("schema_version"))} · '
            f'榜单 rankings.json {esc(rankings_doc.get("schema_version"))} · '
            f'<a href="{base}guide.html">使用指南</a> · '
            f'归档快照见 <a href="./archive/{esc(archive_date)}.html">archive/{esc(archive_date)}.html</a></footer>'
        )

    return "\n".join([hero, guide, rankings_html, about, footer])


def render_page(
    *,
    base: str,
    mode: str,
    models_doc: dict,
    rankings_doc: dict,
    now: datetime,
    archive_date: str,
    scenario_guides_doc: dict,
    guides_doc: dict,
    changelog_doc: dict,
) -> str:
    if mode == "archive":
        title = f"归档快照 {archive_date} · 大模型使用指南"
        meta_desc = f"大模型使用指南 {archive_date} 归档快照：场景榜单、权重与置信度标注。"
        canonical, og_type = f"{SITE_URL}archive/{archive_date}.html", "article"
    else:
        title = "大模型使用指南"
        meta_desc = "大模型使用指南：按场景查看大模型排名、权重、置信度与来源，附 API 价格对比与选型建议。"
        canonical, og_type = SITE_URL, "website"
    head_links = (
        f'<link rel="manifest" href="{base}manifest.json">\n'
        f'<link rel="icon" href="{base}icons/icon-v2.svg" type="image/svg+xml">\n'
            f'<link rel="icon" href="{base}favicon-v2.ico" sizes="any">\n'
        f'<link rel="apple-touch-icon" sizes="180x180" href="{base}icons/apple-touch-icon-v2.png">'
    )
    scripts = [f"<script>\n{TABS_JS}\n</script>", FMT_JS_HTML]
    if mode == "index":
        scripts.append(f"<script>\n{SW_JS}\n</script>")
    topbar = render_topbar(mode=mode, rankings_doc=rankings_doc, now=now)
    body = render_body(
        base=base,
        mode=mode,
        models_doc=models_doc,
        rankings_doc=rankings_doc,
        now=now,
        archive_date=archive_date,
        scenario_guides_doc=scenario_guides_doc,
        guides_doc=guides_doc,
        changelog_doc=changelog_doc,
    )
    hero_css = (
        "body.has-hero .hero{position:relative;overflow:hidden;margin-top:12px;padding:18px 16px;border-radius:var(--radius);border:1px solid var(--line);"
        f"background-image:linear-gradient(180deg,rgba(10,10,13,.55),rgba(10,10,13,.86) 72%,rgba(10,10,13,.94)),url('{base}assets/hero-city.jpg');"
        "background-size:cover;background-position:center 26%;}\n"
        "body.has-hero .hero>*{position:relative;z-index:1;}\n"
        "@media (min-width:720px){body.has-hero .hero{padding:26px 22px;}}"
    )
    return PAGE_TEMPLATE.substitute(
        title=esc(title),
        meta_desc=esc(meta_desc),
        seo=render_seo_head(canonical=canonical, og_type=og_type, title=title, desc=meta_desc),
        head_links=head_links,
        body_cls="has-hero",
        css=PAGE_CSS.replace("$hero_css", hero_css),
        topbar=topbar,
        body=body,
        bottom_nav=render_bottom_nav(base, mode),
        script="\n".join(scripts),
    )


ARCHIVE_INDEX_CSS = """
/* 主题：黑金（近黑底 + 金色主导）；--cyan 为历史强调色变量名，值是金色 */
:root{color-scheme:dark;--bg:#0a0a0d;--text:#f2efe6;--muted:#b1ab9c;--faint:#857d6c;--line:rgba(250,240,222,.11);--glass:linear-gradient(165deg,rgba(255,244,226,.08),rgba(255,255,255,.02));--cyan:#f5c451;--indigo:#a5b4fc;--purple:#c084fc;--radius:18px;}
*{box-sizing:border-box;}
html,body{margin:0;background:var(--bg);color:var(--text);font-family:ui-sans-serif,system-ui,-apple-system,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;-webkit-font-smoothing:antialiased;}
body{min-height:100dvh;background-color:#0a0a0d;background-image:linear-gradient(180deg,rgba(10,10,13,.62),rgba(10,10,13,.9) 62%,rgba(10,10,13,.94)),url('../assets/hero-city.jpg');background-size:cover;background-position:center top;background-attachment:fixed;}
a{color:var(--cyan);}
.wrap{width:100%;max-width:900px;margin:0 auto;padding:18px 14px 60px;}
.glass{background:var(--glass);border:1px solid var(--line);border-radius:var(--radius);backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px);}
.top{display:flex;flex-wrap:wrap;gap:8px;align-items:center;padding:6px 2px 2px;}
.pill{display:inline-flex;align-items:center;padding:5px 11px;border-radius:999px;border:1px solid var(--line);background:rgba(255,255,255,.04);font-size:12px;line-height:1.5;color:var(--muted);text-decoration:none;letter-spacing:.02em;}
.pill:hover{color:var(--text);border-color:rgba(245,196,81,.45);}
h1{margin:16px 0 6px;font-size:clamp(24px,6vw,34px);line-height:1.2;letter-spacing:-.02em;}
/* ---- 版式切换 ---- */
html.fmt-m .wrap{max-width:620px;}
html.fmt-d .wrap{max-width:1180px;}
.fmt-seg{display:inline-flex;flex:0 0 auto;margin-left:auto;border:1px solid var(--line);border-radius:999px;overflow:hidden;}
.fmt-btn{appearance:none;border:0;background:transparent;color:var(--muted);font:inherit;font-size:12px;line-height:1.5;padding:5px 11px;cursor:pointer;}
.fmt-btn+.fmt-btn{border-left:1px solid var(--line);}
.fmt-btn[aria-pressed="true"]{background:linear-gradient(92deg,#f5c451,#ffdd87);color:#221a06;font-weight:600;}
h1 .grad{background:linear-gradient(100deg,#fffef2 6%,#f5c451 52%,#d9a441);-webkit-background-clip:text;background-clip:text;color:transparent;}
.lead{margin:0;color:var(--muted);font-size:13.5px;line-height:1.75;}
.list{list-style:none;margin:16px 0 0;padding:0;display:flex;flex-direction:column;gap:10px;}
.item{display:flex;align-items:center;gap:10px;padding:14px 16px;color:var(--text);text-decoration:none;transition:border-color .15s;}
.item:hover{border-color:rgba(245,196,81,.45);}
.date{font-size:16px;font-weight:600;font-variant-numeric:tabular-nums;letter-spacing:.01em;}
.latest{display:inline-flex;align-items:center;padding:2px 8px;border-radius:999px;font-size:11px;line-height:1.5;color:#6ee7b7;background:rgba(52,211,153,.12);border:1px solid rgba(52,211,153,.35);}
.go{margin-left:auto;font-size:12.5px;color:var(--cyan);}
.empty{margin:16px 0 0;padding:22px 16px;color:var(--muted);font-size:13px;text-align:center;}
.skip-link{position:absolute;left:8px;top:-44px;z-index:100;padding:8px 12px;border-radius:8px;background:#141009;color:#f5c451;font-size:12.5px;line-height:1.4;text-decoration:none;border:1px solid rgba(245,196,81,.5);}
.skip-link:focus{top:8px;outline:2px solid var(--cyan);outline-offset:2px;}
""".strip()

ARCHIVE_INDEX_TEMPLATE = Template("""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>归档 · 大模型使用指南</title>
<meta name="description" content="大模型使用指南归档索引：按日期查看历史快照。">
<meta name="theme-color" content="#0a0a0d">
$seo
<link rel="manifest" href="../manifest.json">
<link rel="icon" href="../icons/icon-v2.svg" type="image/svg+xml">
<link rel="icon" href="../favicon-v2.ico" sizes="any">
<link rel="apple-touch-icon" sizes="180x180" href="../icons/apple-touch-icon-v2.png">
<style>
$css
</style>
</head>
<body>
<a class="skip-link" href="#main">跳到主要内容</a>
<main class="wrap" id="main">
  <nav class="top"><a class="pill" href="../index.html">← 返回榜单</a><a class="pill" href="../main.html">板块导航 →</a><div class="fmt-seg" role="group" aria-label="版式切换"><button type="button" class="fmt-btn" data-fmt="m">手机版</button><button type="button" class="fmt-btn" data-fmt="d">电脑版</button></div></nav>
  <h1>归档 <span class="grad">archive/</span></h1>
  <p class="lead">$lead</p>
$body
</main>
$fmt_js
</body>
</html>
""")


def render_archive_index(dates: list[str]) -> str:
    """archive/ 索引页（纯静态，相对路径，不注册 SW）。dates 已按日期倒序排好。"""
    if dates:
        items = []
        for i, d in enumerate(dates):
            badge = '\n      <span class="latest">最新</span>' if i == 0 else ""
            items.append(
                f'    <li><a class="item glass" href="{esc(d)}.html">'
                f'<span class="date">{esc(d)}</span>{badge}'
                f'<span class="go">查看快照 →</span></a></li>'
            )
        body = '  <ul class="list">\n' + "\n".join(items) + "\n  </ul>"
        lead = f"共 {len(dates)} 份快照，按日期倒序排列；点日期查看当日榜单快照。"
    else:
        body = '  <p class="empty glass">暂无归档</p>'
        lead = "暂无归档：尚未生成任何日期快照。"
    seo = render_seo_head(
        canonical=SITE_URL + "archive/",
        og_type="website",
        title="归档 · 大模型使用指南",
        desc="大模型使用指南归档索引：按日期查看历史快照。",
    )
    return ARCHIVE_INDEX_TEMPLATE.substitute(css=ARCHIVE_INDEX_CSS, seo=seo, lead=esc(lead), body=body, fmt_js=FMT_JS_HTML)


def write_archive_index() -> tuple[Path, int]:
    """扫描 archive/ 里的 YYYY-MM-DD.html 生成 archive/index.html，返回 (路径, 快照数)。"""
    dates = sorted(
        (p.stem for p in ARCHIVE_DIR.glob("*.html") if ARCHIVE_DATE_RE.match(p.stem)),
        reverse=True,
    )
    out = ARCHIVE_DIR / "index.html"
    out.write_text(render_archive_index(dates), encoding="utf-8", newline="\n")
    return out, len(dates)


def write_sitemap(today: str) -> tuple[Path, int]:
    """生成 sitemap.xml：index / guide / archive/ / 每个日期快照，URL 用 SITE_URL 拼绝对地址。"""
    dates = sorted(
        (p.stem for p in ARCHIVE_DIR.glob("*.html") if ARCHIVE_DATE_RE.match(p.stem)),
        reverse=True,
    )
    urls = [
        (SITE_URL, today, "1.0"),
        (SITE_URL + "main.html", today, "0.9"),
        (SITE_URL + "guide.html", today, "0.8"),
    ] + [(SITE_URL + f, today, "0.6") for f in ("sg.html", "combo.html", "ecommerce.html", "picks.html", "price.html", "subs.html", "models.html", "weights.html", "changelog.html")] + [
        (SITE_URL + "archive/", today, "0.5"),
    ]
    urls += [(f"{SITE_URL}archive/{d}.html", d, "0.4") for d in dates]
    rows = "\n".join(
        f"  <url><loc>{esc(loc)}</loc><lastmod>{lastmod}</lastmod><priority>{prio}</priority></url>"
        for loc, lastmod, prio in urls
    )
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{rows}\n"
        "</urlset>\n"
    )
    SITEMAP_FILE.write_text(xml, encoding="utf-8", newline="\n")
    return SITEMAP_FILE, len(urls)


def write_robots() -> Path:
    """生成 robots.txt；Sitemap 行用 SITE_URL 拼绝对地址。"""
    ROBOTS_FILE.write_text(f"User-agent: *\nAllow: /\nSitemap: {SITE_URL}sitemap.xml\n", encoding="utf-8", newline="\n")
    return ROBOTS_FILE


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

    subscriptions_doc = load_json(SUBSCRIPTIONS_FILE)
    messages = validate(subscriptions_doc, load_json(SUBSCRIPTIONS_SCHEMA_FILE))
    if messages:
        print(f"[build] data/subscriptions.json 未通过 schema 校验（{len(messages)} 处）：", file=sys.stderr)
        for line in messages[:20]:
            print("  -", line, file=sys.stderr)
        return 1
    print(f"[build] subscriptions schema 校验通过：{len(subscriptions_doc['subscriptions'])} 个套餐")

    guides_doc = load_json(GUIDES_FILE)
    messages = validate(guides_doc, load_json(GUIDES_SCHEMA_FILE))
    if messages:
        print(f"[build] data/guides.json 未通过 schema 校验（{len(messages)} 处）：", file=sys.stderr)
        for line in messages[:20]:
            print("  -", line, file=sys.stderr)
        return 1
    scenarios_doc = load_json(SCENARIOS_FILE)
    problems = validate_guides_coverage(guides_doc, scenarios_doc.get("scenarios") or [], models)
    if problems:
        print(f"[build] data/guides.json 未通过覆盖校验（{len(problems)} 处）：", file=sys.stderr)
        for line in problems[:20]:
            print("  -", line, file=sys.stderr)
        return 1
    print(
        f"[build] guides schema 校验通过：{len(guides_doc['guides'])} 个场景 × {len(guides_doc['categories'])} 类，"
        f"共 {sum(len(g['items']) for g in guides_doc['guides'])} 条用法"
    )

    scenario_guides_doc = load_json(SCENARIO_GUIDES_FILE)
    messages = validate(scenario_guides_doc, load_json(SCENARIO_GUIDES_SCHEMA_FILE))
    if messages:
        print(f"[build] data/scenario_guides.json 未通过 schema 校验（{len(messages)} 处）：", file=sys.stderr)
        for line in messages[:20]:
            print("  -", line, file=sys.stderr)
        return 1
    problems = validate_scenario_guides_coverage(scenario_guides_doc, scenarios_doc.get("scenarios") or [], models)
    if problems:
        print(f"[build] data/scenario_guides.json 未通过覆盖校验（{len(problems)} 处）：", file=sys.stderr)
        for line in problems[:20]:
            print("  -", line, file=sys.stderr)
        return 1
    print(f"[build] scenario_guides schema 校验通过：{len(scenario_guides_doc['guides'])} 个场景")

    changelog_doc = load_json(CHANGELOG_FILE)
    messages = validate(changelog_doc, load_json(CHANGELOG_SCHEMA_FILE))
    if messages:
        print(f"[build] data/changelog.json 未通过 schema 校验（{len(messages)} 处）：", file=sys.stderr)
        for line in messages[:20]:
            print("  -", line, file=sys.stderr)
        return 1
    print(f"[build] changelog schema 校验通过：{len(changelog_doc['entries'])} 条变更")

    # 1) 复算排名（内部写入 data/rankings.json）
    try:
        rankings_doc = ranking.generate()
    except (ValueError, OSError, json.JSONDecodeError) as e:
        print(f"[build] ranking 失败: {e}", file=sys.stderr)
        return 1
    ranking_count = len(rankings_doc["rankings"])
    print(f"[build] data/rankings.json 已更新：{ranking_count} 条榜单")

    # ranking.generate() 会把 price_index 派生的 scores.cost 写回 models.json，这里重读保证页面用的是回写后的值
    document = load_json(MODELS_FILE)
    models = document["models"]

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

    page_kwargs = dict(
        models_doc=document,
        rankings_doc=rankings_doc,
        now=now,
        archive_date=date_str,
        scenario_guides_doc=scenario_guides_doc,
        guides_doc=guides_doc,
        changelog_doc=changelog_doc,
    )

    ARCHIVE_DIR.mkdir(exist_ok=True)
    archive_file = ARCHIVE_DIR / f"{date_str}.html"
    archive_html = render_page(base="../", mode="archive", **page_kwargs)
    archive_file.write_text(archive_html, encoding="utf-8", newline="\n")
    print(f"[build] 归档快照已生成：{archive_file.relative_to(ROOT)}")
    archive_index, archive_count = write_archive_index()
    print(f"[build] 归档索引已生成：{archive_index.relative_to(ROOT)}（{archive_count} 份快照）")
    sitemap_file, sitemap_count = write_sitemap(date_str)
    print(f"[build] sitemap.xml 已生成：{sitemap_count} 条 URL")
    write_robots()
    print("[build] robots.txt 已生成：Allow / + Sitemap 指向 sitemap.xml")

    index_html = render_page(base="./", mode="index", **page_kwargs)
    INDEX_FILE.write_text(index_html, encoding="utf-8", newline="\n")
    print(f"[build] index.html 已生成：排名面板已渲染，时间戳 -> {now_short} (+08:00)")

    guide_html = render_guide_page(
        base="./",
        models_doc=document,
        rankings_doc=rankings_doc,
        scenarios=scenarios_doc.get("scenarios") or [],
        subscriptions_doc=subscriptions_doc,
        now=now,
        guides_doc=guides_doc,
    )
    GUIDE_FILE.write_text(guide_html, encoding="utf-8", newline="\n")
    print(f"[build] guide.html 已生成：{len(document['models'])} 个模型 · 选型建议 / API 价格对比 / 订阅对比 / 模型库 / 电商攻略 / 场景说明")

    main_html = render_main_page(
        base="./",
        rankings_doc=rankings_doc,
        models_doc=document,
        guides_doc=guides_doc,
        scenario_guides_doc=scenario_guides_doc,
        subscriptions_doc=subscriptions_doc,
        changelog_doc=changelog_doc,
        now=now,
    )
    MAIN_FILE.write_text(main_html, encoding="utf-8", newline="\n")
    print("[build] main.html 已生成：站点板块导航（11 张板块卡 + 11 个场景直达 chips）")

    # 9 个独立板块页：一页一个板块，main.html 卡片直达；hero 首位带「← 返回板块导航」
    model_by_id = {m["id"]: m for m in models}
    scen_order = [r["scenario"] for r in rankings_doc["rankings"] if r.get("scenario")]
    scen_name = {r["scenario"]: (r.get("name") or r["scenario"]) for r in rankings_doc["rankings"]}
    secs = render_guide_sections(models_doc=document, rankings_doc=rankings_doc, scenarios=scenarios_doc.get("scenarios") or [], subscriptions_doc=subscriptions_doc, guides_doc=guides_doc)

    def jump_chips(pairs: list[tuple[str, str]]) -> str:
        return '<div class="eyebrow" aria-label="本页板块跳转">' + "".join(f'<a class="pill" href="#{esc(a)}">{esc(b)}</a>' for a, b in pairs) + "</div>"

    sg_blocks = "".join(
        render_scenario_guide_block(sid, scenario_guides_doc, model_by_id, f'<span class="anchor" id="sg-{esc(sid)}"></span>')
        for sid in scen_order
    )
    combo_blocks = "".join(
        render_strategy_block(guides_doc, sid, model_by_id, f'<span class="anchor" id="combo-{esc(sid)}"></span>', title=f"组合攻略 · {scen_name[sid]}")
        for sid in scen_order
        if sid != "ecommerce"
    )
    assert secs["ecommerce"], "guides.json 缺 ecommerce 板块，无法生成 ecommerce.html"
    section_pages = [
        ("sg.html", "场景攻略", f"{len(scenario_guides_doc.get('guides') or [])} 个场景的整体选型打法：适合任务、怎么选、推荐流程与常见坑。",
         jump_chips([(f"sg-{s}", scen_name[s]) for s in scen_order]) + f'<div class="extras">{sg_blocks}</div>'),
        ("combo.html", "组合攻略", "11 个场景的多模型编排攻略（7 类模式：路由分发 / 串联精修 / 并行投票 / 评审模型 / 失败降级 / 成本控制 / 上下文压缩）。",
         jump_chips([(f"combo-{s}", scen_name[s]) for s in scen_order if s != "ecommerce"]) + f'<div class="extras">{combo_blocks}</div>'),
        ("ecommerce.html", "电商组合攻略", "电商业务模块分工：素材理解 / 获客客服 / 选品数据 / 出图链 / 出视频链 / 商品文案 / 合规 / 预算，每步写明调用哪个模型、跑完输出什么。",
         secs["ecommerce"]),
        ("picks.html", "选型建议", "由当前上榜模型的六维评分与官方价格自动计算的推荐卡与分场景榜首。",
         secs["picks"].replace('href="#model-', 'href="./models.html#model-').replace('href="#price-table"', 'href="./price.html"').replace('href="#models"', 'href="./models.html"')),
        ("price.html", "API 价格对比", f"{len(models)} 个模型的 API 价格对比（每百万 tokens，USD 折算人民币）。",
         secs["price"].replace('href="#model-', 'href="./models.html#model-')),
        ("subs.html", "订阅对比", "厂商面向个人用户的包月订阅套餐对比（月付标准价，人工核对）。",
         secs["subs"]),
        ("models.html", "模型库", f"{len(models)} 个模型的档案：类型 / 上下文 / 价格 / 六维评分 / 备注 / 来源。",
         secs["library"]),
        ("weights.html", "场景与权重说明", f"{len(scen_order)} 个场景的六维权重与榜首对照。",
         secs["scenes"]),
        ("changelog.html", "变更日志", "数据与口径的全部变更记录。",
         f'<div class="extras">{render_changelog_block(changelog_doc)}</div>'),
    ]
    for fname, stitle, lead, body_html in section_pages:
        (ROOT / fname).write_text(
            render_section_page(base="./", filename=fname, title=stitle, lead=lead, body_html=body_html, now=now, rankings_doc=rankings_doc),
            encoding="utf-8",
            newline="\n",
        )
    print(f"[build] 板块页已生成：{' / '.join(f for f, *_ in section_pages)}")

    excluded_count = count_excluded(rankings_doc["rankings"])
    ranked_count = len(models) - excluded_count
    print(f"[build] 完成：{len(models)} 个模型（上榜 {ranked_count} / 排除 {excluded_count}）· {ranking_count} 条榜单 · 归档 {date_str}.html")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
