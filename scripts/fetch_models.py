#!/usr/bin/env python3
"""抓取模型数据（真实抓取；零第三方依赖，仅写回校验用 jsonschema）。

抓取源（公开定价页；抓取前先读 robots.txt）：
  - DeepSeek 官方定价页   https://api-docs.deepseek.com/quick_start/pricing
  - Moonshot Kimi 定价页  https://platform.moonshot.cn/docs/pricing/chat
  - Google Gemini 定价页  https://ai.google.dev/gemini-api/docs/pricing?hl=en
    （Gemini 的 context window 另抓 https://ai.google.dev/gemini-api/docs/models/<model>）
  - OpenAI 定价页（文档站 .md 版）        https://developers.openai.com/api/docs/pricing
  - Anthropic Claude 定价页（中文页 .md）  https://platform.claude.com/docs/zh-CN/about-claude/pricing
  - 阿里云百炼模型价格页（国际/新加坡地域）  https://www.alibabacloud.com/help/zh/model-studio/model-pricing
  - 火山方舟模型价格页（在线推理常规）      https://docs.volcengine.com/docs/82379/1544106
  - 智谱 BigModel 价格页（页面数据接口）    https://open.bigmodel.cn/pricing
  - LMArena 排行榜（HuggingFace 数据集 text overall 主榜，仅写 benchmarks.lmarena，不改评分与排名）
    https://huggingface.co/datasets/lmarena-ai/leaderboard-dataset
  - Artificial Analysis 官方 API（优先；x-api-key 取环境变量 AA_API_KEY，不落代码/日志；写 Intelligence Index 到 benchmarks.aa_intelligence，作缺 LMArena 时的 effect 兜底）
    https://artificialanalysis.ai/api/v2/language/models/free
    （Free 层端点：官方文档写明接受任意有效 key（Free / Pro / Commercial）；免费 key 调 /api/v2/language/models 会 403）
  - Artificial Analysis 排行榜页（无 AA_API_KEY 或 API 失败时回退：页面内嵌模型数据，同写 benchmarks.aa_intelligence）
    https://artificialanalysis.ai/leaderboards/models

规则：
  1. 只抓取公开网页；抓取前读取并遵守目标站点的 robots.txt，被禁止的路径直接跳过；
  2. 带明确 User-Agent、同源请求间隔 >= 1 秒、失败重试 2 次；单个来源失败不得清空已有数据；
  3. 每条记录写入 sources[]、fetched_at；confidence/status 由人工维护（抓取只代表价格/上下文来自官方页，
     不改动已有模型的 confidence，仅在价格或上下文缺失时把 status 置 pending）；
  4. 拿不到的价格或参数写 null，status 置为 "pending"（页面显示「待核实」），禁止估算或编造；
  5. 写回前必须通过 data/models.schema.json 与 data/sources.schema.json 校验；
  6. scores 六维是人工评分，不由本脚本生成：已有模型保留原值，新模型以 50 占位并置 pending（confidence=low）；
  7. 订阅价清单 data/subscriptions.json 为人工维护（官方页人工核对），本脚本只做 schema 校验入口，不抓取也不改写；
  8. LMArena benchmark 只作证据层：写 benchmarks.lmarena 与 sources[]，不改 scores / confidence / status，失败保留旧值。
  9. Artificial Analysis 只作证据层（缺 LMArena 时由 ranking.py 用作 effect 兜底）：优先官方 REST API（环境变量 AA_API_KEY，
     不落代码/数据/日志），无 key 或 API 失败回退网页抓取；写 benchmarks.aa_intelligence 与 sources[]，
     不改 scores / confidence / status，失败保留旧值。
 10. benchmark_manual 为人工补录的 benchmark 证据（数组，不抓取、不改写、不参与 effect 驱动）；notes 中的
     「SKU 说明：…」段（型号/版本与留空原因）周更时保留，不被价格抓取覆盖。
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from datetime import datetime, timedelta, timezone
from html import unescape
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
UA = "Mozilla/5.0 (compatible; llm-guide-fetch/0.1; +https://lisong2027.github.io/llm-guide/)"
TIMEOUT = 30
RETRIES = 2
MIN_GAP = 1.0  # 相邻请求最小间隔（秒）
TZ_CN = timezone(timedelta(hours=8))
NOTE_CAVEAT = "价格/上下文来自官方页，cost 由价格公式派生；其余五维人工初评待校准（effect 有 benchmark 时榜单改用对齐分，不写回）"
AI_NOTE = "scores.effect/speed/stability/ecosystem 为 AI 初评（effect 有 benchmark 时榜单改用对齐分，不写回），待人工校准"

# LMArena（HuggingFace 数据集 lmarena-ai/leaderboard-dataset，CC-BY-4.0）：只用 text 主榜 overall
LMARENA_DATASET_URL = "https://huggingface.co/datasets/lmarena-ai/leaderboard-dataset"
LMARENA_ROWS_API = (
    "https://datasets-server.huggingface.co/filter?dataset=lmarena-ai%2Fleaderboard-dataset"
    "&config=text&split=latest&where=%22category%22%3D%27overall%27&offset={offset}&length=100"
)
LMARENA_SOURCE = {
    "id": "lmarena-leaderboard",
    "name": "LMArena 排行榜（HuggingFace 数据集）",
    "url": LMARENA_DATASET_URL,
    "type": "benchmark",
}
# 人工核对过的别名映射（model_id -> 榜单 model_name）；未列出的模型不写 benchmarks.lmarena
LMARENA_ALIASES = {
    "deepseek-flash": "DeepSeek-V4-Flash",  # 与 deepseek-v4-pro 同代 Flash 档；榜单无泛称 DeepSeek-Flash
    "deepseek-v4-pro": "DeepSeek-V4-Pro",
    "kimi-k3.2-flash": "Kimi K3.2 Flash (Max)",
    "kimi-k3.1-pro": "Kimi K3.1 Pro (Max)",
    "kimi-k3": "Kimi K3 (Max)",
    "gemini-4-carbon": "Gemini 4 Carbon (High)",
    "gemini-4-neon": "Gemini 4 Neon (xHigh)",
    "gemini-helium": "Gemini Helium (xHigh)",
    "gemini-4-hydrogen": "Gemini 4 Hydrogen (xHigh)",
    "gemini-3.8-flash": "Gemini 3.8 Flash (High)",
    "gemini-3.5-flash-lite": "Gemini 3.5 Flash-Lite",
    "gpt-6.3-astra": "GPT-6.3 Astra (Max)",
    "gpt-6.2-sol": "GPT-6.2 Sol (Max)",
    "gpt-6.1-terra": "GPT-6.1 Terra (Max)",
    "gpt-6-luna": "GPT-6 Luna (Max)",
    "claude-opus-5.6": "Claude Opus 5.6 (Medium)",
    "claude-opus-5.5": "Claude Opus 5.5 (High)",
    "claude-sonnet-5.6": "Claude Sonnet 5.6 (Medium)",
    "claude-sonnet-5.5": "Claude Sonnet 5.5 (xHigh)",
    "claude-sonnet-5": "Claude Sonnet 5 (High)",
    "claude-haiku-5.5": "Claude Haiku 5.5 (High)",
    "qwen3.8-max": "Qwen3.8-Max",
    "qwen3.7-plus": "Qwen3.7-Plus",
    "qwen3.6-plus": "Qwen3.6-Plus",
    "doubao-seed-2.0-pro": "Dola Seed 2.0 Pro",  # 同源海外名 Dola-Seed-2.0-Pro
    "glm-5.3-flash": "GLM-5.3-Flash",
}
LMARENA_NOTE_RE = re.compile(r"LMArena Elo [\d.]+ → 归一化 [\d.]+")

# Artificial Analysis（优先官方 REST API，无 key / API 失败回退排行榜页）：Intelligence Index 0-100，只写 benchmarks.aa_intelligence
# Free 层端点：官方文档写明接受任意有效 key（Free / Pro / Commercial）；免费 key 调 /api/v2/language/models 返回 403（tier 不覆盖）
AA_API_URL = "https://artificialanalysis.ai/api/v2/language/models/free"
AA_API_MAX_PAGES = 20
AA_LEADERBOARD_URL = "https://artificialanalysis.ai/leaderboards/models"
AA_SOURCE = {
    "id": "artificial-analysis",
    "name": "Artificial Analysis 排行榜（Intelligence Index）",
    "url": AA_LEADERBOARD_URL,
    "type": "benchmark",
}
# 人工核对过的别名映射（model_id -> AA release slug）；同 slug 多个 effort 变体时取最高分；未列出的模型不写 benchmarks.aa_intelligence
AA_ALIASES = {
    "deepseek-flash": "deepseek-v4-1-flash",  # 榜单名 DeepSeek V4.1 Flash 1214：输入/输出 $0.3/$1.2 与本站一致
    "kimi-k3.2-flash": "kimi-k3-2-flash",
    "kimi-k3.1-pro": "kimi-k3-1-pro",
    "gemini-4-carbon": "gemini-4-carbon",
    "gemini-4-neon": "gemini-4-neon",
    "gemini-helium": "gemini-helium",
    "gemini-4-hydrogen": "gemini-4-hydrogen",
    "glm-5.3-flash": "glm-5-3-flash",
    "glm-5.4": "glm-5-4",
    "gpt-6.3-astra": "gpt-6-3-astra",
    "gpt-6.2-sol": "gpt-6-2-sol",
    "gpt-6.1-terra": "gpt-6-1-terra",
    "gpt-6-luna": "gpt-6-luna",
    "claude-opus-5.6": "claude-opus-5-6",
    "claude-sonnet-5.6": "claude-sonnet-5-6",
    "claude-haiku-5.5": "claude-haiku-5-5",
    "qwen4-max": "qwen4-max",
}
AA_NOTE_RE = re.compile(r"AA Intelligence Index [\d.]+（(?:v[\d.]+[^）]*|API)）")
# 人工维护的型号/版本说明段（如 benchmark_manual 留空原因），周更时保留
SKU_NOTE_RE = re.compile(r"SKU 说明：[^；]+")
_AA_OBJ_START_RE = re.compile(r'\{"id":"[0-9a-f-]{36}","release":\{')
_AA_EFFORT_MAP = {"max": "Max", "xhigh": "Xhigh", "high": "High", "medium": "Medium", "low": "Low"}
_AA_EFFORT_RE = re.compile(r"\((max|xhigh|high|medium|low)\)\s*$", re.I)


def now_iso():
    return datetime.now(TZ_CN).replace(microsecond=0).isoformat()


_last_request = 0.0


def http_get(url, *, retries=RETRIES, headers=None):
    """带 UA / 限速 / 重试的 GET，返回 UTF-8 文本。4xx 直接抛 HTTPError。headers 用于追加请求头（如 API 的 x-api-key，不打印）。"""
    global _last_request
    gap = MIN_GAP - (time.time() - _last_request)
    if gap > 0:
        time.sleep(gap)
    hdr = {"User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"}
    if headers:
        hdr.update(headers)
    err = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers=hdr)
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                body = resp.read()
            _last_request = time.time()
            return body.decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code in (400, 401, 403, 404, 410):
                _last_request = time.time()
                raise
            err = e
        except Exception as e:  # 网络错误 / 超时等
            err = e
        time.sleep(1 + attempt)
    raise RuntimeError(f"GET {url} 失败：{err}")


def robots_allows(url):
    """按 robots.txt 判断能否抓取 url；robots.txt 读不到时保守返回 False。"""
    parts = urllib.parse.urlsplit(url)
    robots_url = f"{parts.scheme}://{parts.netloc}/robots.txt"
    try:
        body = http_get(robots_url, retries=0)
    except urllib.error.HTTPError as e:
        return e.code in (404, 410)  # 无 robots.txt 视为允许
    except Exception as e:
        print(f"[fetch] robots.txt 读取失败（{e}），按保守策略跳过：{robots_url}")
        return False
    rp = urllib.robotparser.RobotFileParser()
    rp.parse(body.splitlines())
    return rp.can_fetch(UA, url)


def lmarena_norm(elo):
    """Elo -> 0-100 归一化：(elo - 1000) / 8，截断 [0, 100]，保留 1 位小数。"""
    return round(max(0.0, min(100.0, (float(elo) - 1000.0) / 8.0)), 1)


def fetch_lmarena():
    """读 datasets-server 的 text overall 主榜（分页），返回 {榜单 model_name: Elo}。"""
    rows, offset = {}, 0
    while True:
        data = json.loads(http_get(LMARENA_ROWS_API.format(offset=offset)))
        items = data.get("rows") or []
        for item in items:
            row = item.get("row") or {}
            name, rating = row.get("model_name"), row.get("rating")
            # 榜单按名次升序，同名条目保留首次出现（名次更高）的那条
            if name and rating is not None and name not in rows:
                rows[name] = float(rating)
        offset += len(items)
        total = int(data.get("num_rows_total") or 0)
        if not items or offset >= total:
            return rows


class AARobotsDenied(Exception):
    """回退网页抓取时 robots.txt 不允许或无法确认。"""


def _aa_err_reason(e):
    """失败原因短文本：HTTP 只留状态码，其他用异常类型 + 消息（不含请求头 / key）。"""
    if isinstance(e, urllib.error.HTTPError):
        return f"HTTP {e.code}"
    return f"{type(e).__name__}: {e}"


def _aa_effort(name):
    """从 API 模型名末尾的 effort 后缀（如 "Claude Opus 5.5 (max)"）取 effort 标签；无后缀返回空串。"""
    m = _AA_EFFORT_RE.search(name or "")
    return _AA_EFFORT_MAP[m.group(1).lower()] if m else ""


def fetch_aa_api(key):
    """官方 REST API（GET /api/v2/language/models/free，x-api-key）→ ({slug: {"score", "effort", "api"}}, 指数版本)。

    响应结构与网页不同：外层 {tier, intelligence_index_version, pagination, data[]}，
    每项取 slug / name / evaluations.artificial_analysis_intelligence_index；
    按 pagination.has_more 用 ?page=N 翻页，同 slug 多 effort 变体取最高分；无 effort 后缀则记为单一聚合分。
    """
    rows, version, page = {}, "", 1
    while page <= AA_API_MAX_PAGES:
        url = AA_API_URL if page == 1 else f"{AA_API_URL}?page={page}"
        payload = json.loads(
            http_get(url, headers={"Accept": "application/json", "x-api-key": key})
        )
        if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
            raise ValueError("响应结构不符（缺少 data 数组）")
        ver = payload.get("intelligence_index_version")
        if not version and isinstance(ver, (int, float)) and not isinstance(ver, bool):
            version = str(ver)
        data = payload["data"]
        for item in data:
            if not isinstance(item, dict):
                continue
            evals = item.get("evaluations")
            ii = evals.get("artificial_analysis_intelligence_index") if isinstance(evals, dict) else None
            slug = item.get("slug")
            if not isinstance(slug, str) or not slug or isinstance(ii, bool) or not isinstance(ii, (int, float)):
                continue
            effort = _aa_effort(item.get("name"))
            cur = rows.get(slug)
            if cur is None or ii > cur["score"]:
                rows[slug] = {"score": float(ii), "effort": effort, "api": True}
        pagination = payload.get("pagination") if isinstance(payload.get("pagination"), dict) else {}
        has_more = pagination.get("has_more")
        if has_more is None:
            total_pages = pagination.get("total_pages")
            has_more = isinstance(total_pages, int) and page < total_pages
        if not has_more or not data:
            break
        page += 1
    if not rows:
        raise ValueError("响应中无可用分数")
    return rows, version


def fetch_aa_webpage():
    """抓排行榜页内嵌的模型数据，返回 ({slug: {"score": float, "effort": str}}, 指数版本)。

    页面是 Next.js RSC 流，模型对象被转义成 JSON 字符串；反转义后按起点做括号平衡截取，
    每个 slug 取 intelligenceIndex 最高的 effort 变体（通常为 Max）。
    """
    if not robots_allows(AA_LEADERBOARD_URL):
        raise AARobotsDenied("robots.txt 不允许或无法确认")
    html = http_get(AA_LEADERBOARD_URL)
    m = re.search(r"Intelligence Index v([\d.]+)", html)
    version = m.group(1) if m else ""
    text = html.replace('\\"', '"')
    rows = {}
    for start in _AA_OBJ_START_RE.finditer(text):
        i = start.start()
        depth, in_str, esc, j = 0, False, False, i
        while j < len(text):
            c = text[j]
            if in_str:
                if esc:
                    esc = False
                elif c == "\\":
                    esc = True
                elif c == '"':
                    in_str = False
            elif c == '"':
                in_str = True
            elif c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    break
            j += 1
        try:
            obj = json.loads(text[i : j + 1])
        except (json.JSONDecodeError, ValueError):
            continue
        ii = obj.get("intelligenceIndex")
        slug = (obj.get("release") or {}).get("slug")
        if not slug or isinstance(ii, bool) or not isinstance(ii, (int, float)):
            continue
        cur = rows.get(slug)
        if cur is None or ii > cur["score"]:
            rows[slug] = {
                "score": float(ii),
                "effort": (obj.get("suffix") or "").split(",")[0].strip(),
            }
    return rows, version


def fetch_aa():
    """优先官方 API（环境变量 AA_API_KEY 非空）；无 key 或 API 失败回退网页抓取。

    返回 (rows, version, method)，method ∈ {"api", "webpage"}；两种方式 rows 结构一致（score / effort），
    API 行额外带 api=True 供 notes 尾句区分「（API）」。
    """
    key = os.environ.get("AA_API_KEY", "").strip()
    if key:
        try:
            rows, version = fetch_aa_api(key)
            if not any(slug in AA_ALIASES.values() for slug in rows):
                raise ValueError(f"返回 {len(rows)} 个 slug，未匹配任何 AA_ALIASES")
            print(f"[fetch] artificial-analysis：官方 API 可用（{len(rows)} 个 slug），不回退网页")
            return rows, version, "api"
        except Exception as e:
            reason = _aa_err_reason(e).replace(key, "***")
            print(f"[fetch] artificial-analysis API 不可用，回退网页抓取：{reason}")
    rows, version = fetch_aa_webpage()
    return rows, version, "webpage"


def money(text):
    """'$0.30 xxx' / '¥13.00 / MTok' -> float；取第一个金额。"""
    m = re.search(r"[$¥]\s*([\d.]+)", text or "")
    return float(m.group(1)) if m else None


def size_tokens(text):
    """'1M' -> 1000000；'1,048,576' -> 1048576。"""
    m = re.search(r"(\d+(?:\.\d+)?)\s*([KkMm]?)", (text or "").replace(",", ""))
    if not m:
        return None
    value = float(m.group(1))
    unit = m.group(2).upper()
    if unit == "K":
        value *= 1000
    elif unit == "M":
        value *= 1000000
    return int(value)


class _TableRows(HTMLParser):
    """把 HTML 里的 <tr> 收集成「单元格文本列表」（script/style 内忽略）。"""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows = []
        self._row = None
        self._cell = None
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript"):
            self._skip += 1
        elif tag == "tr":
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []
        elif tag == "br" and self._cell is not None:
            self._cell.append(" ")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript"):
            self._skip = max(0, self._skip - 1)
        elif tag in ("td", "th") and self._cell is not None and self._row is not None:
            self._row.append(re.sub(r"\s+", " ", "".join(self._cell)).strip())
            self._cell = None
        elif tag == "tr" and self._row is not None:
            self.rows.append(self._row)
            self._row = None

    def handle_data(self, data):
        if self._skip:
            return
        if self._cell is not None:
            self._cell.append(data)


DEEPSEEK_NAMES = {
    "deepseek-flash": "DeepSeek-Flash",
    "deepseek-v4-pro": "DeepSeek-V4-Pro",
}


def parse_deepseek(html):
    """DeepSeek 定价页：模型详情表里一行 MODEL、一行 CONTEXT LENGTH、PRICING 行按 OFF-PEAK/PEAK 列出价格。

    取 PEAK（cache miss 的标准价）作为 input/output；OFF-PEAK 时段约半价，写进 notes。
    """
    tp = _TableRows()
    tp.feed(html)
    models, context, peak_in, peak_out = [], None, {}, {}
    mode = None
    for row in tp.rows:
        if not row:
            continue
        joined = " ".join(row)
        if row[0].strip().upper() == "MODEL":
            models = [re.sub(r"\(\d+\)$", "", c).strip() for c in row[1:] if c.strip()]
            continue
        if row[0].strip().upper() == "CONTEXT LENGTH" and len(row) > 1:
            context = size_tokens(row[1])
            continue
        if "CACHE MISS" in joined:
            mode = "in"
            continue
        if "1M OUTPUT" in joined:
            mode = "out"
            continue
        # 标准价 = PEAK 行（含 OFF-PEAK 的行是折扣价，跳过）
        if mode and "OFF-PEAK" not in joined and any(c.strip() == "PEAK" for c in row):
            values = [money(c) for c in row if c.strip().startswith("$")]
            if len(values) == len(models):
                (peak_in if mode == "in" else peak_out).update(dict(zip(models, values)))
    out = []
    for m in models:
        out.append(
            {
                "id": m,
                "name": DEEPSEEK_NAMES.get(m, m),
                "vendor": "DeepSeek",
                "country": "CN",
                "currency": "USD",
                "input": peak_in.get(m),
                "output": peak_out.get(m),
                "context": context,
                "confidence": "high",
                "notes": "PEAK 标准价（输入为 cache miss 价）；OFF-PEAK 时段约为半价",
            }
        )
    return out


def kimi_display(slug):
    parts = slug.split("-")[1:]  # 去掉 kimi 前缀
    return "Kimi " + " ".join(p[:1].upper() + p[1:] for p in parts)


def parse_moonshot(html):
    """Moonshot 定价页：价格表在 Mintlify 的内联组件数据里，行格式为
    children:`kimi-k3.2-flash`}),`¥2.00 / MTok`,`¥8.00 / MTok`,`¥0.04 / MTok`,...
    前两个价格 = 输入 / 输出（标准价，非缓存）。

    只纳入 K3 系列：K2 系列官方公告 2026 年 12 月底下线，不纳入。
    """
    out = []
    ctx = None
    m = re.search(r"K3 系列模型均支持\s*([\d,]+)\s*tokens 上下文窗口", html)
    if m:
        ctx = int(m.group(1).replace(",", ""))
    seen = set()
    pat = re.compile(r"children:`(kimi-[a-z0-9.\-]+)`\}\),((?:`[^`]+`,?)+)")
    for slug, blob in pat.findall(html):
        if not slug.startswith("kimi-k3") or slug in seen:
            continue
        seen.add(slug)
        cells = re.findall(r"`([^`]+)`", blob)
        prices = [p for p in (money(c) for c in cells) if p is not None]
        if len(prices) < 2:
            continue
        out.append(
            {
                "id": slug,
                "name": kimi_display(slug),
                "vendor": "月之暗面",
                "country": "CN",
                "currency": "CNY",
                "input": prices[0],
                "output": prices[1],
                "context": ctx,
                "confidence": "high",
                "notes": "Moonshot Kimi API 按量计费（无订阅）；输入/输出为缓存未命中的标准价",
            }
        )
    return out


# Gemini 定价页里的通用对话模型（排除 Live / TTS / 图像 / 音频 / Embedding / Robotics / Lyria / Gemma 等专用模型）
GEMINI_KEEP = (
    "gemini-4-carbon",
    "gemini-4-neon",
    "gemini-helium",
    "gemini-4-hydrogen",
    "gemini-3.8-flash",
    "gemini-3.5-flash-lite",
)
GEMINI_DOC_URL = "https://ai.google.dev/gemini-api/docs/models/{slug}"


def parse_gemini(html):
    """Gemini 定价页：页面数据以 markdown 形式嵌在 HTML 里（含 HTML 转义的表格）。

    每节 `## 模型名 {#锚点}` → 模型 id → Standard 表格的 Paid Tier 列（Input / Output price）。
    context window 定价页不给，由 main() 另抓 docs 页补。
    """
    text = unescape(html)
    start = text.find("# Gemini Developer API pricing")
    end = text.find("## Pricing for tools", start if start != -1 else 0)
    md = text[start:end] if start != -1 and end != -1 else text
    out = []
    for part in re.split(r"\n## ", md)[1:]:
        title = re.sub(r"\s*\{#[^}]*\}\s*$", "", part.split("\n", 1)[0].strip())
        mid = re.search(r"\*\[`([^`]+)`\]\(/docs/models/", part)
        if not mid or mid.group(1) not in GEMINI_KEEP:
            continue
        slug = mid.group(1)
        ti = part.find("<table>")
        te = part.find("</table>", ti)
        if ti == -1 or te == -1:
            continue
        inp = out_price = None
        for raw_row in re.findall(r"<tr>(.*?)</tr>", part[ti:te], re.S):
            cells = [
                re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", c)).strip()
                for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", raw_row, re.S)
            ]
            if len(cells) < 3:
                continue
            label = cells[0].lower()
            if label.startswith("input price"):
                inp = money(cells[-1])
            elif label.startswith("output price"):
                out_price = money(cells[-1])
        out.append(
            {
                "id": slug,
                "name": title,
                "vendor": "Google",
                "country": "US",
                "currency": "USD",
                "input": inp,
                "output": out_price,
                "context": None,  # 由 main() 抓 docs 页补
                "doc_url": GEMINI_DOC_URL.format(slug=slug),
                "confidence": "high",
                "notes": "Gemini API 标准价（Standard / Paid Tier，每百万 tokens，USD）",
            }
        )
    return out


def gemini_context(slug):
    """从 Gemini 模型文档页读 context window（tokens）；读不到返回 None。"""
    text = http_get(GEMINI_DOC_URL.format(slug=slug))
    plain = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", unescape(text)))
    m = re.search(r"(?:Context window[^0-9]{0,60}|Input token limit\*{0,2}\s*)([\d,]{4,})", plain)
    return int(m.group(1).replace(",", "")) if m else None


def _num(text):
    """'3.20' / '8元 / M' -> float（取第一个数字）。"""
    m = re.search(r"(\d+(?:\.\d+)?)", text or "")
    return float(m.group(1)) if m else None


def _plain(fragment):
    """HTML 片段 → 单行纯文本。"""
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", fragment))).replace("\u200b", "").strip()


def _md_rows(text, header_key):
    """从 markdown 文本里找含 header_key 的表格，返回数据行（每行是单元格字符串列表）。"""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.lstrip().startswith("|") and header_key in line:
            rows = []
            for raw in lines[i + 2:]:
                s = raw.strip()
                if not s.startswith("|"):
                    break
                rows.append([c.strip() for c in s.strip("|").split("|")])
            return rows
    return []


OPENAI_KEEP = {
    "gpt-6.3-astra": "GPT-6.3 Astra",
    "gpt-6.2-sol": "GPT-6.2 Sol",
    "gpt-6.1-terra": "GPT-6.1 Terra",
    "gpt-6-luna": "GPT-6 Luna",
}


def parse_openai(md):
    """OpenAI 定价页 markdown（文档站 URL 后加 .md）：取 Flagship models 的 Standard 表。

    只抓 4 个旗舰文本模型；Short context（≤272K 输入 tokens）为 input/output 主价，
    Long context 价写进 notes 不混入。
    """
    out = []
    for cells in _md_rows(md, "Short context input"):
        if len(cells) < 8:
            continue
        mid = _plain(cells[0]).split(" ")[0]
        if mid not in OPENAI_KEEP:
            continue
        vals = [money(c) for c in cells]
        inp, out_p, cached, long_in, long_out = vals[1], vals[2], vals[3], vals[6], vals[7]
        if inp is None or out_p is None:
            continue
        long_note = (
            f"Long context（>272K 输入）${long_in:g}/输出 ${long_out:g} 不混入主价"
            if long_in is not None and long_out is not None
            else "Long context 价未取到"
        )
        cache_note = f"；缓存命中 ${cached:g}" if cached is not None else ""
        out.append(
            {
                "id": mid,
                "name": OPENAI_KEEP[mid],
                "vendor": "OpenAI",
                "country": "US",
                "currency": "USD",
                "input": inp,
                "output": out_p,
                "context": None,
                "confidence": "high",
                "notes": f"OpenAI API Standard 档（Short context 价，USD/百万 tokens）{cache_note}；{long_note}",
            }
        )
    return out


ANTHROPIC_KEEP = {
    "Claude Opus 5.6": ("claude-opus-5.6", "Claude Opus 5.6"),
    "Claude Opus 5.5": ("claude-opus-5.5", "Claude Opus 5.5"),
    "Claude Sonnet 5.6": ("claude-sonnet-5.6", "Claude Sonnet 5.6"),
    "Claude Sonnet 5.5": ("claude-sonnet-5.5", "Claude Sonnet 5.5"),
    "Claude Sonnet 5": ("claude-sonnet-5", "Claude Sonnet 5"),
    "Claude Haiku 5.5 (for prompts up to 100,000 tokens)": ("claude-haiku-5.5", "Claude Haiku 5.5"),
}


def parse_anthropic(md):
    """Anthropic 定价页 markdown（中文页 + .md）：取「模型定价」表。

    只抓在售文本模型；Base input / Output 为主价（跳过 5m/1h cache writes 与 cache hits 列）。
    """
    out = []
    for cells in _md_rows(md, "Base input tokens"):
        if len(cells) < 6:
            continue
        raw_name = _plain(cells[0])
        hit = next((k for k in ANTHROPIC_KEEP if raw_name == k or raw_name.startswith(k + " ")), None)
        if hit is None:
            continue
        mid, name = ANTHROPIC_KEEP[hit]
        vals = [money(c) for c in cells]
        inp, w5, w1, cache_hit, out_p = vals[1], vals[2], vals[3], vals[4], vals[5]
        if inp is None or out_p is None:
            continue
        extra = "；≤100K prompts 档，>100K prompts 为 $0.50 / $2.50" if mid == "claude-haiku-5.5" else ""
        out.append(
            {
                "id": mid,
                "name": name,
                "vendor": "Anthropic",
                "country": "US",
                "currency": "USD",
                "input": inp,
                "output": out_p,
                "context": None,
                "confidence": "high",
                "notes": (
                    "Anthropic API 标准价（USD/MTok，Base input / Output）；"
                    f"5m 缓存写入 ${w5:g}、1h 缓存写入 ${w1:g}、缓存命中 ${cache_hit:g} 不混入主价{extra}"
                ),
            }
        )
    return out


QWEN_KEEP = {
    "qwen4-max": "Qwen4 Max",
    "qwen3.8-max": "Qwen3.8 Max",
    "qwen-max": "Qwen Max",
    "qwen3.7-plus": "Qwen3.7 Plus",
    "qwen3.6-plus": "Qwen3.6 Plus",
    "qwen-plus": "Qwen Plus",
    "qwen3.8-flash": "Qwen3.8 Flash",
    "qwen3.7-flash": "Qwen3.7 Flash",
    "qwen-flash": "Qwen Flash",
}


def parse_qwen(html):
    """阿里云百炼「模型调用价格」页：只取 服务部署范围=国际（新加坡地域）的行，USD。

    表列：模型 ID / 服务部署范围 / [模式] / 单次请求输入 Token 数（阶梯） / 输入单价 / 输出单价 / [免费额度]；
    阶梯计费只取第一档，notes 写明阶梯与地域。
    """
    out = []
    seen = set()
    for table in re.findall(r"<table.*?</table>", html, re.S):
        grid = [
            [_plain(c) for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.S)]
            for tr in re.findall(r"<tr.*?</tr>", table, re.S)
        ]
        if not grid:
            continue
        hdr = grid[0]
        if not any("服务部署范围" in h for h in hdr) or not any("输入单价" in h for h in hdr):
            continue
        try:
            in_idx = next(i for i, h in enumerate(hdr) if "输入单价" in h)
            out_idx = next(i for i, h in enumerate(hdr) if "输出单价" in h)
        except StopIteration:
            continue
        tier_idx = next((i for i, h in enumerate(hdr) if "单次请求的输入Token" in h), None)
        for row in grid[1:]:
            if len(row) <= max(in_idx, out_idx) or len(row) < 2:
                continue
            mid = row[0].split(" ")[0].strip()
            if mid not in QWEN_KEEP or mid in seen or row[1] != "国际":
                continue
            inp, out_p = money(row[in_idx]), money(row[out_idx])
            if inp is None or out_p is None:
                continue
            tier = row[tier_idx] if tier_idx is not None and tier_idx < len(row) else ""
            seen.add(mid)
            out.append(
                {
                    "id": mid,
                    "name": QWEN_KEEP[mid],
                    "vendor": "阿里云",
                    "country": "CN",
                    "currency": "USD",
                    "input": inp,
                    "output": out_p,
                    "context": None,
                    "confidence": "high",
                    "notes": (
                        "阿里云百炼 国际站（新加坡/国际地域）标准价，USD/百万 tokens；"
                        f"输入/输出不含缓存折扣；阶梯计费取第一档（{tier or '无阶梯计价'}）"
                    ),
                }
            )
    return out


VOLC_KEEP = {
    "Doubao-Seed-2.0-pro": ("doubao-seed-2.0-pro", "Doubao-Seed-2.0-pro"),
    "Doubao-Seed-2.0-lite": ("doubao-seed-2.0-lite", "Doubao-Seed-2.0-lite"),
    "Doubao-Seed-2.0-mini": ("doubao-seed-2.0-mini", "Doubao-Seed-2.0-mini"),
}


def parse_volcengine(html):
    """火山方舟「模型价格」页：取「在线推理（常规）」表（该标题后第 1 个数据表）。

    表列：模型名称 / 条件（K token）/ 输入非音频 / 输入音频 / 缓存命中非音频 / 缓存命中音频 / 输出 / 缓存存储；
    分段计费只取第一档（最小输入区间），notes 写明分段。
    """
    pos = html.find("在线推理（常规）")
    if pos < 0:
        return []
    target = None
    for m in re.finditer(r"<table.*?</table>", html[pos:], re.S):
        if "Doubao-Seed-2.0-pro" in m.group(0):
            target = m.group(0)
            break
        if m.start() > 200000:
            break
    if target is None:
        return []
    out = []
    seen = set()
    for tr in re.findall(r"<tr.*?</tr>", target, re.S):
        row = [_plain(c) for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.S)]
        if len(row) < 7 or not row[0]:
            continue
        hit = VOLC_KEEP.get(row[0])
        if hit is None or hit[0] in seen:
            continue
        mid, name = hit
        inp, out_p = _num(row[2]), _num(row[6])
        if inp is None or out_p is None:
            continue
        seen.add(mid)
        cache = _num(row[4])
        out.append(
            {
                "id": mid,
                "name": name,
                "vendor": "火山引擎",
                "country": "CN",
                "currency": "CNY",
                "input": inp,
                "output": out_p,
                "context": None,
                "confidence": "high",
                "notes": (
                    "火山方舟 在线推理（常规）价，CNY/百万 tokens；输入为非音频文本价；"
                    f"分段计费取第一档（{row[1]}）" + (f"；缓存命中 ¥{cache:g} 不混入主价" if cache is not None else "")
                ),
            }
        )
    return out


ZHIPU_KEEP = {
    "GLM-5.4": ("glm-5.4", "GLM-5.4"),
    "GLM-5.3-Flash": ("glm-5.3-flash", "GLM-5.3-Flash"),
    "GLM-5.3-FlashX": ("glm-5.3-flashx", "GLM-5.3-FlashX"),
}


def parse_zhipu(text):
    """智谱 BigModel 价格页（open.bigmodel.cn/pricing）背后的数据接口 JSON。

    ids=1160（旗舰模型：table.modelList）+ 1161（其它模型：tabs[].cards[].fieldList）；CNY 价为主，
    缓存命中/缓存存储写 notes 不混入主价。
    """
    doc = json.loads(text)
    cards = []
    for item in doc.get("data") or []:
        content = json.loads(item.get("content") or "{}")
        for card in content.get("list") or []:
            fields = {}
            for row in (card.get("table") or {}).get("modelList") or []:
                vals = [v.get("value") for v in row.values() if isinstance(v, dict) and "value" in v]
                if len(vals) >= 2:
                    fields[str(vals[0])] = str(vals[1])
            cards.append((card.get("title") or "", fields))
        for tab in content.get("tabs") or []:
            for card in tab.get("cards") or []:
                fields = {
                    str(f.get("label")): " ".join(f.get("values") or [])
                    for f in card.get("fieldList") or []
                }
                cards.append((card.get("title") or "", fields))
    out = []
    seen = set()
    for title, fields in cards:
        hit = ZHIPU_KEEP.get(title.strip())
        if hit is None or hit[0] in seen:
            continue
        mid, name = hit
        inp, out_p = _num(fields.get("输入单价", "")), _num(fields.get("输出单价", ""))
        if inp is None or out_p is None:
            continue
        ctx_txt = fields.get("上下文", "").strip()
        ctx = size_tokens(ctx_txt) if ctx_txt else None
        seen.add(mid)
        out.append(
            {
                "id": mid,
                "name": name,
                "vendor": "智谱",
                "country": "CN",
                "currency": "CNY",
                "input": inp,
                "output": out_p,
                "context": ctx,
                "confidence": "high",
                "notes": (
                    "智谱 BigModel 开放平台（open.bigmodel.cn/pricing）CNY/百万 tokens；"
                    f"缓存命中 {fields.get('缓存命中') or '未标注'}、缓存存储 {fields.get('缓存存储') or '未标注'} 不混入主价"
                ),
            }
        )
    return out


SOURCES = (
    {
        "id": "deepseek-pricing",
        "name": "DeepSeek 官方定价页",
        "url": "https://api-docs.deepseek.com/quick_start/pricing",
        "type": "pricing",
        "parser": parse_deepseek,
    },
    {
        "id": "moonshot-pricing",
        "name": "Moonshot Kimi 官方定价页",
        "url": "https://platform.moonshot.cn/docs/pricing/chat",
        "type": "pricing",
        "parser": parse_moonshot,
    },
    {
        "id": "gemini-pricing",
        "name": "Google Gemini API 定价页",
        "url": "https://ai.google.dev/gemini-api/docs/pricing?hl=en",
        "type": "pricing",
        "parser": parse_gemini,
    },
    {
        "id": "openai-pricing",
        "name": "OpenAI API 定价页",
        "url": "https://developers.openai.com/api/docs/pricing",
        "fetch_url": "https://developers.openai.com/api/docs/pricing.md",
        "type": "pricing",
        "parser": parse_openai,
    },
    {
        "id": "anthropic-pricing",
        "name": "Anthropic Claude 定价页",
        "url": "https://platform.claude.com/docs/zh-CN/about-claude/pricing",
        "fetch_url": "https://platform.claude.com/docs/zh-CN/about-claude/pricing.md",
        "type": "pricing",
        "parser": parse_anthropic,
    },
    {
        "id": "qwen-pricing",
        "name": "阿里云百炼模型价格页",
        "url": "https://www.alibabacloud.com/help/zh/model-studio/model-pricing",
        "type": "pricing",
        "parser": parse_qwen,
    },
    {
        "id": "volcengine-pricing",
        "name": "火山方舟模型价格页",
        "url": "https://docs.volcengine.com/docs/82379/1544106",
        "type": "pricing",
        "parser": parse_volcengine,
    },
    {
        "id": "zhipu-pricing",
        "name": "智谱 BigModel 价格页",
        "url": "https://open.bigmodel.cn/pricing",
        "fetch_url": "https://open.bigmodel.cn/api/biz/operation/query?ids=1160,1161",
        "type": "pricing",
        "parser": parse_zhipu,
    },
)
GEMINI_DOCS_SOURCE = {
    "id": "gemini-models-docs",
    "name": "Gemini API 模型文档",
    "url": "https://ai.google.dev/gemini-api/docs/models",
    "type": "docs",
}


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def dump_json(path, obj):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def source_refs(parsed, src, now):
    refs = [
        {
            "url": src["url"],
            "title": src["name"],
            "type": src["type"],
            "fetched_at": now,
            "confidence": parsed["confidence"],
        }
    ]
    if parsed.get("doc_ok"):
        refs.append(
            {
                "url": parsed["doc_url"],
                "title": GEMINI_DOCS_SOURCE["name"],
                "type": GEMINI_DOCS_SOURCE["type"],
                "fetched_at": now,
                "confidence": parsed["confidence"],
            }
        )
    return refs


def apply_parsed(model, parsed, src, now):
    """用抓取结果更新已有模型（scores / name / vendor 等人工字段不动）。"""
    model["pricing"] = {
        "api": {
            "input_per_mtok": parsed["input"],
            "output_per_mtok": parsed["output"],
        },
        "subscription": (model.get("pricing") or {}).get("subscription"),
    }
    if parsed.get("context") is not None:
        model["context_window"] = parsed["context"]
    model["currency"] = parsed["currency"]
    # 保留已有的 benchmark 来源（LMArena 抓取失败时不清掉溯源）
    keep_sources = [s for s in (model.get("sources") or []) if s.get("type") == "benchmark"]
    model["sources"] = source_refs(parsed, src, now) + keep_sources
    model["fetched_at"] = now
    complete = (
        parsed["input"] is not None
        and parsed["output"] is not None
        and model.get("context_window") is not None
    )
    if not complete:
        model["status"] = "pending"
    # 已标注 AI 初评的模型保留该标注，避免每周抓取把 notes 覆盖成通用口径
    caveat = AI_NOTE if AI_NOTE in (model.get("notes") or "") else NOTE_CAVEAT
    keep_bench = LMARENA_NOTE_RE.search(model.get("notes") or "")
    keep_aa = AA_NOTE_RE.search(model.get("notes") or "")
    keep_sku = SKU_NOTE_RE.search(model.get("notes") or "")
    model["notes"] = (
        f"{parsed['notes']}；{caveat}"
        + (f"；{keep_bench.group(0)}" if keep_bench else "")
        + (f"；{keep_aa.group(0)}" if keep_aa else "")
        + (f"；{keep_sku.group(0)}" if keep_sku else "")
    )


def new_model(parsed, src, now):
    """抓取页出现、models.json 里还没有的模型：scores 以 50 占位并置 pending，等人工评分。"""
    return {
        "id": parsed["id"],
        "name": parsed["name"],
        "vendor": parsed["vendor"],
        "country": parsed["country"],
        "type": "api",
        "pricing": {
            "api": {
                "input_per_mtok": parsed["input"],
                "output_per_mtok": parsed["output"],
            },
            "subscription": None,
        },
        "currency": parsed["currency"],
        "context_window": parsed["context"],
        "scores": {
            "effect": 50,
            "cost": 50,
            "speed": 50,
            "stability": 50,
            "ecosystem": 50,
            "privacy": 50,
        },
        "benchmarks": {},
        "sources": source_refs(parsed, src, now),
        "fetched_at": now,
        "confidence": "low",  # scores 全 50 占位，整体置信度取 low
        "status": "pending",  # scores 占位待人工评分
        "notes": "scores 为占位 50，待人工评分；benchmarks 待补；" + parsed["notes"],
    }


def upsert_source(sources_doc, meta, robots_ok, fetched, now, confidence=None):
    """更新 sources.json 里某个源的记录。"""
    items = sources_doc.setdefault("sources", [])
    entry = next((s for s in items if s.get("id") == meta["id"]), None)
    if entry is None:
        entry = {
            "id": meta["id"],
            "name": meta["name"],
            "url": meta["url"],
            "type": meta["type"],
            "robots_ok": robots_ok,
            "last_fetched_at": None,
            "confidence": None,
        }
        items.append(entry)
    entry["robots_ok"] = robots_ok
    entry["name"] = meta["name"]
    entry["url"] = meta["url"]
    entry["type"] = meta["type"]
    if fetched:
        entry["last_fetched_at"] = now
        entry["confidence"] = confidence


def main():
    models_path = DATA / "models.json"
    sources_path = DATA / "sources.json"
    models_doc = load_json(models_path)
    sources_doc = load_json(sources_path)
    by_id = {m["id"]: m for m in models_doc.get("models", [])}
    now = now_iso()

    ok_sources, fail_sources = [], []
    added, updated = [], []

    for src in SOURCES:
        fetch_url = src.get("fetch_url") or src["url"]
        if not robots_allows(fetch_url):
            print(f"[fetch] robots.txt 不允许或无法确认，跳过：{src['id']}")
            upsert_source(sources_doc, src, False, False, now)
            fail_sources.append(src["id"])
            continue
        try:
            html = http_get(fetch_url)
            parsed = src["parser"](html)
        except Exception as e:
            print(f"[fetch] 抓取/解析失败，保留旧数据：{src['id']}（{e}）")
            upsert_source(sources_doc, src, True, False, now)
            fail_sources.append(src["id"])
            continue
        if not parsed:
            print(f"[fetch] 解析结果为空，保留旧数据：{src['id']}")
            upsert_source(sources_doc, src, True, False, now)
            fail_sources.append(src["id"])
            continue

        # Gemini: context window 去 docs 页补
        docs_ok = 0
        if src["parser"] is parse_gemini:
            for p in parsed:
                try:
                    ctx = gemini_context(p["id"])
                    if ctx:
                        p["context"] = ctx
                        p["doc_ok"] = True
                        docs_ok += 1
                except Exception as e:
                    print(f"[fetch] Gemini 文档页失败（context 留空）：{p['id']}（{e}）")

        for p in parsed:
            model = by_id.get(p["id"])
            if model is None:
                model = new_model(p, src, now)
                models_doc["models"].append(model)
                by_id[p["id"]] = model
                added.append(p["id"])
            else:
                apply_parsed(model, p, src, now)
                updated.append(p["id"])

        upsert_source(sources_doc, src, True, True, now, "high")
        if src["parser"] is parse_gemini:
            upsert_source(sources_doc, GEMINI_DOCS_SOURCE, True, docs_ok > 0, now, "high")
        ok_sources.append(src["id"])
        print(f"[fetch] {src['id']}：解析到 {len(parsed)} 个模型" + (f"（补到 context {docs_ok} 个）" if src["parser"] is parse_gemini else ""))

    if not ok_sources:
        print("[fetch] 所有来源均失败，未写入任何文件（保留原数据）。", file=sys.stderr)
        return 1

    # 第九步：LMArena benchmark（证据层；只写 benchmarks.lmarena / sources[] / notes 溯源，不改 scores / confidence / status）
    if not robots_allows(LMARENA_DATASET_URL):
        print("[fetch] robots.txt 不允许或无法确认，跳过：lmarena-leaderboard")
        upsert_source(sources_doc, LMARENA_SOURCE, False, False, now)
        fail_sources.append(LMARENA_SOURCE["id"])
    else:
        try:
            larena_rows = fetch_lmarena()
        except Exception as e:
            print(f"[fetch] LMArena 抓取失败，保留旧 benchmarks：{e}")
            larena_rows = None
        if not larena_rows:
            if larena_rows is not None:
                print("[fetch] LMArena 榜单为空，保留旧 benchmarks：lmarena-leaderboard")
            upsert_source(sources_doc, LMARENA_SOURCE, True, False, now)
            fail_sources.append(LMARENA_SOURCE["id"])
        else:
            bench_written, bench_unmatched = 0, []
            for model in models_doc["models"]:
                lm_name = LMARENA_ALIASES.get(model["id"])
                elo = larena_rows.get(lm_name) if lm_name else None
                if elo is None:
                    bench_unmatched.append(model["id"])
                    continue
                norm = lmarena_norm(elo)
                model.setdefault("benchmarks", {})["lmarena"] = norm
                token = f"LMArena Elo {elo:.1f} → 归一化 {norm}"
                notes = model.get("notes") or ""
                if LMARENA_NOTE_RE.search(notes):
                    model["notes"] = LMARENA_NOTE_RE.sub(token, notes, count=1)
                else:
                    model["notes"] = f"{notes}；{token}" if notes else token
                src_ref = {
                    "url": LMARENA_DATASET_URL,
                    "title": LMARENA_SOURCE["name"],
                    "type": "benchmark",
                    "fetched_at": now,
                    "confidence": "medium",
                }
                model["sources"] = [s for s in (model.get("sources") or []) if s.get("type") != "benchmark"] + [src_ref]
                bench_written += 1
            upsert_source(sources_doc, LMARENA_SOURCE, True, True, now, "medium")
            ok_sources.append(LMARENA_SOURCE["id"])
            print(f"[fetch] lmarena-leaderboard：text overall 榜 {len(larena_rows)} 条，匹配 {bench_written} 个模型，未匹配 {len(bench_unmatched)} 个")
            if bench_unmatched:
                print(f"[fetch] LMArena 未匹配（不写 benchmarks.lmarena）：{', '.join(bench_unmatched)}")

    # 第十步：Artificial Analysis（优先官方 API；无 key 或 API 失败回退网页；写 benchmarks.aa_intelligence / sources[] / notes 溯源，失败保留旧值）
    try:
        aa_rows, aa_ver, aa_method = fetch_aa()
    except AARobotsDenied:
        print("[fetch] robots.txt 不允许或无法确认，跳过：artificial-analysis")
        upsert_source(sources_doc, AA_SOURCE, False, False, now)
        fail_sources.append(AA_SOURCE["id"])
        aa_rows = None
    except Exception as e:
        print(f"[fetch] Artificial Analysis 抓取失败，保留旧 benchmarks：{_aa_err_reason(e)}")
        upsert_source(sources_doc, AA_SOURCE, True, False, now)
        fail_sources.append(AA_SOURCE["id"])
        aa_rows = None
    else:
        if not aa_rows:
            print("[fetch] Artificial Analysis 数据为空，保留旧 benchmarks：artificial-analysis")
            upsert_source(sources_doc, AA_SOURCE, True, False, now)
            fail_sources.append(AA_SOURCE["id"])
        else:
            aa_written, aa_unmatched = 0, []
            for model in models_doc["models"]:
                slug = AA_ALIASES.get(model["id"])
                row = aa_rows.get(slug) if slug else None
                if row is None:
                    aa_unmatched.append(model["id"])
                    continue
                val = round(row["score"], 1)
                model.setdefault("benchmarks", {})["aa_intelligence"] = val
                if row.get("api") and not row.get("effort"):
                    token = f"AA Intelligence Index {val}（API）"
                else:
                    token = f"AA Intelligence Index {val}（v{aa_ver}" + (
                        f"，{row['effort']} effort" if row.get("effort") else ""
                    ) + "）"
                notes = model.get("notes") or ""
                if AA_NOTE_RE.search(notes):
                    model["notes"] = AA_NOTE_RE.sub(token, notes, count=1)
                else:
                    model["notes"] = f"{notes}；{token}" if notes else token
                src_ref = {
                    "url": AA_LEADERBOARD_URL,
                    "title": AA_SOURCE["name"],
                    "type": "benchmark",
                    "fetched_at": now,
                    "confidence": "medium",
                }
                model["sources"] = [
                    s
                    for s in (model.get("sources") or [])
                    if not (s.get("type") == "benchmark" and s.get("url") == AA_LEADERBOARD_URL)
                ] + [src_ref]
                aa_written += 1
            upsert_source(sources_doc, AA_SOURCE, True, True, now, "medium")
            ok_sources.append(AA_SOURCE["id"])
            mode_label = "官方 API" if aa_method == "api" else "网页抓取"
            print(f"[fetch] artificial-analysis：Intelligence Index v{aa_ver}（{mode_label}），匹配 {aa_written} 个模型，未匹配 {len(aa_unmatched)} 个")
            if aa_unmatched:
                print(f"[fetch] AA 未匹配（不写 benchmarks.aa_intelligence）：{', '.join(aa_unmatched)}")

    models_doc["updated_at"] = now
    if sources_doc.get("sources"):
        sources_doc["updated_at"] = now

    # 写回前 schema 校验（含人工维护的订阅价清单）
    try:
        import jsonschema
    except ImportError:
        print("[fetch] 缺少依赖 jsonschema，请先 pip install jsonschema", file=sys.stderr)
        return 1
    subs_doc = load_json(DATA / "subscriptions.json")
    for doc, schema_name in (
        (models_doc, "models.schema.json"),
        (sources_doc, "sources.schema.json"),
        (subs_doc, "subscriptions.schema.json"),
    ):
        schema = load_json(DATA / schema_name)
        errors = sorted(jsonschema.Draft202012Validator(schema).iter_errors(doc), key=lambda e: list(e.path))
        if errors:
            print(f"[fetch] 校验失败（未写入任何文件）：{schema_name}", file=sys.stderr)
            for e in errors[:10]:
                print(f"  - {list(e.path)}: {e.message}", file=sys.stderr)
            return 1

    dump_json(models_path, models_doc)
    dump_json(sources_path, sources_doc)

    print(
        f"[fetch] 完成：{len(ok_sources)} 个源成功"
        + (f" / {len(fail_sources)} 个源失败：{', '.join(fail_sources)}" if fail_sources else "")
        + f" · 更新 {len(updated)} 个模型 · 新增 {len(added)} 个模型"
    )
    print(f"[fetch] models.json 已写入：{len(models_doc['models'])} 个模型；sources.json 已写入：{len(sources_doc['sources'])} 个源")
    print(f"[fetch] 订阅价清单校验通过：{len(subs_doc['subscriptions'])} 个套餐（人工维护，未改写）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
