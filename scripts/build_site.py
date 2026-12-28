#!/usr/bin/env python3
"""站点构建入口（校验 models → 校验 sources → 排名 → 校验 rankings → 归档占位 → 更新时间戳）。

每次运行依次：
  1. 读 data/models.schema.json 校验 data/models.json，不通过直接退出 1；
  2. 读 data/sources.schema.json 校验 data/sources.json，不通过退出 1；
  3. 调用 scripts/ranking.py 复算排名并写入 data/rankings.json；
  4. 读 data/rankings.schema.json 校验刚生成的排名数据，不通过退出 1；
  5. 生成 archive/YYYY-MM-DD.html 占位快照（北京时间日期）；
  6. 更新 index.html 的「最后成功更新」时间（<time id="last-updated">）。
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from string import Template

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

TIME_RE = re.compile(r'<time id="last-updated"[^>]*>[^<]*</time>')

ARCHIVE_TEMPLATE = Template(
    """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>归档快照 ${date} · 大模型使用指南</title>
<meta name="theme-color" content="#05060d">
<link rel="icon" href="../icons/icon.svg" type="image/svg+xml">
<style>
  :root { color-scheme: dark; }
  html, body { margin: 0; min-height: 100%; background: #05060d; color: #eef2ff; font-family: ui-sans-serif, system-ui, -apple-system, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif; }
  main { min-height: 100dvh; display: grid; place-items: center; padding: 24px; box-sizing: border-box; }
  .card { max-width: 560px; padding: 28px 24px; border-radius: 20px; background: linear-gradient(165deg, rgba(255,255,255,.07), rgba(255,255,255,.02)); border: 1px solid rgba(255,255,255,.1); }
  h1 { margin: 0 0 10px; font-size: clamp(22px, 5.6vw, 30px); letter-spacing: -.02em; line-height: 1.25; }
  h1 span { background: linear-gradient(92deg, #67e8f9, #818cf8 46%, #c084fc); -webkit-background-clip: text; background-clip: text; color: transparent; }
  p { margin: 8px 0 0; color: #a3adc9; font-size: 13.5px; line-height: 1.7; }
  ul { margin: 14px 0 0; padding-left: 18px; color: #a3adc9; font-size: 13px; line-height: 1.9; }
  code { color: #67e8f9; font-size: 12px; }
  a { color: #67e8f9; }
</style>
</head>
<body>
<main>
  <section class="card">
    <h1>大模型使用指南 <span>归档快照</span></h1>
    <p>${date} · 生成于 ${now_short}（北京时间）</p>
    <ul>
      <li>模型数：${model_count}</li>
      <li>上榜模型：${ranked_count}</li>
      <li>未上榜（excluded）：${excluded_count}</li>
      <li>综合榜首：${top}</li>
      <li>排名榜单数：${ranking_count}</li>
    </ul>
    <p>本文件是 archive/YYYY-MM-DD.html 占位快照，由 scripts/build_site.py 生成；完整页面内容待后续版本补全。</p>
    <p><a href="../index.html">← 返回首页</a></p>
  </section>
</main>
</body>
</html>
"""
)


def load_json(path: Path) -> dict:
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def validate(document: dict, schema: dict) -> list[str]:
    from jsonschema import Draft202012Validator, FormatChecker

    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    errors = sorted(validator.iter_errors(document), key=lambda e: [str(p) for p in e.absolute_path])
    return [f"{'/'.join(str(p) for p in e.absolute_path) or '<root>'}: {e.message}" for e in errors]


def build_archive_html(
    date_str: str, now_short: str, model_count: int, ranked_count: int, excluded_count: int, top: str, ranking_count: int
) -> str:
    return ARCHIVE_TEMPLATE.substitute(
        date=date_str,
        now_short=now_short,
        model_count=model_count,
        ranked_count=ranked_count,
        excluded_count=excluded_count,
        top=top,
        ranking_count=ranking_count,
    )


def update_index_timestamp(html: str, now_iso: str, now_short: str) -> str:
    replacement = f'<time id="last-updated" datetime="{now_iso}">{now_short}</time>'
    new_html, count = TIME_RE.subn(lambda _m: replacement, html)
    if count != 1:
        raise ValueError(f'index.html 中 <time id="last-updated"> 应恰好 1 处，实际 {count} 处')
    return new_html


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

    # 2) 归档占位
    now = ranking.now_bjt()
    date_str = now.strftime("%Y-%m-%d")
    now_iso = now.isoformat()
    now_short = now.strftime("%Y-%m-%d %H:%M")

    name_by_id = {m["id"]: m["name"] for m in models}
    top = "—"
    general = next((r for r in rankings_doc["rankings"] if r["scenario"] == "general"), None)
    if general and general["rank"]:
        top_id = next(iter(general["rank"]))
        top = f"{name_by_id.get(top_id, top_id)}（{general['scores'][top_id]['total']}）"

    ARCHIVE_DIR.mkdir(exist_ok=True)
    archive_file = ARCHIVE_DIR / f"{date_str}.html"
    excluded_count = len(rankings_doc["rankings"][0]["excluded"]) if rankings_doc["rankings"] else 0
    ranked_count = len(models) - excluded_count
    archive_file.write_text(
        build_archive_html(date_str, now_short, len(models), ranked_count, excluded_count, top, ranking_count),
        encoding="utf-8",
        newline="\n",
    )
    print(f"[build] 归档占位已生成：{archive_file.relative_to(ROOT)}")

    # 3) 更新 index.html 时间戳
    html = INDEX_FILE.read_text(encoding="utf-8")
    try:
        new_html = update_index_timestamp(html, now_iso, now_short)
    except ValueError as e:
        print(f"[build] {e}", file=sys.stderr)
        return 1
    INDEX_FILE.write_text(new_html, encoding="utf-8", newline="\n")
    print(f"[build] index.html 最后成功更新时间 -> {now_short} (+08:00)")

    print(f"[build] 完成：{len(models)} 个模型（上榜 {ranked_count} / 排除 {excluded_count}）· {ranking_count} 条榜单 · 归档 {date_str}.html")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
