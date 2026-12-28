#!/usr/bin/env python3
"""抓取模型数据（真实抓取；零第三方依赖，仅写回校验用 jsonschema）。

抓取源（公开定价页；抓取前先读 robots.txt）：
  - DeepSeek 官方定价页   https://api-docs.deepseek.com/quick_start/pricing
  - Moonshot Kimi 定价页  https://platform.moonshot.cn/docs/pricing/chat
  - Google Gemini 定价页  https://ai.google.dev/gemini-api/docs/pricing?hl=en
    （Gemini 的 context window 另抓 https://ai.google.dev/gemini-api/docs/models/<model>）

规则：
  1. 只抓取公开网页；抓取前读取并遵守目标站点的 robots.txt，被禁止的路径直接跳过；
  2. 带明确 User-Agent、同源请求间隔 >= 1 秒、失败重试 2 次；单个来源失败不得清空已有数据；
  3. 每条记录写入 sources[]、fetched_at；confidence/status 由人工维护（抓取只代表价格/上下文来自官方页，
     不改动已有模型的 confidence，仅在价格或上下文缺失时把 status 置 pending）；
  4. 拿不到的价格或参数写 null，status 置为 "pending"（页面显示「待核实」），禁止估算或编造；
  5. 写回前必须通过 data/models.schema.json 与 data/sources.schema.json 校验；
  6. scores 六维是人工评分，不由本脚本生成：已有模型保留原值，新模型以 50 占位并置 pending（confidence=low）。
"""
import json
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
NOTE_CAVEAT = "价格/上下文来自官方页，cost 由价格公式派生；其余五维人工初评待校准；benchmarks 待补"


def now_iso():
    return datetime.now(TZ_CN).replace(microsecond=0).isoformat()


_last_request = 0.0


def http_get(url, *, retries=RETRIES):
    """带 UA / 限速 / 重试的 GET，返回 UTF-8 文本。4xx 直接抛 HTTPError。"""
    global _last_request
    gap = MIN_GAP - (time.time() - _last_request)
    if gap > 0:
        time.sleep(gap)
    err = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"}
            )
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
    model["sources"] = source_refs(parsed, src, now)
    model["fetched_at"] = now
    complete = (
        parsed["input"] is not None
        and parsed["output"] is not None
        and model.get("context_window") is not None
    )
    if not complete:
        model["status"] = "pending"
    model["notes"] = f"{parsed['notes']}；{NOTE_CAVEAT}"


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
        if not robots_allows(src["url"]):
            print(f"[fetch] robots.txt 不允许或无法确认，跳过：{src['id']}")
            upsert_source(sources_doc, src, False, False, now)
            fail_sources.append(src["id"])
            continue
        try:
            html = http_get(src["url"])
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

    models_doc["updated_at"] = now
    if sources_doc.get("sources"):
        sources_doc["updated_at"] = now

    # 写回前 schema 校验
    try:
        import jsonschema
    except ImportError:
        print("[fetch] 缺少依赖 jsonschema，请先 pip install jsonschema", file=sys.stderr)
        return 1
    for doc, schema_name in (
        (models_doc, "models.schema.json"),
        (sources_doc, "sources.schema.json"),
    ):
        schema = load_json(DATA / schema_name)
        errors = sorted(jsonschema.Draft202012Validator(schema).iter_errors(doc), key=lambda e: list(e.path))
        if errors:
            print(f"[fetch] 写回前校验失败：{schema_name}（未写入）", file=sys.stderr)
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
    return 0


if __name__ == "__main__":
    sys.exit(main())
