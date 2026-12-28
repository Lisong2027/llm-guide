#!/usr/bin/env python3
"""站点构建（骨架占位，未实现生成逻辑）。

当前只做一件事：读取 data/models.schema.json，按 schema 校验 data/models.json。
生成 index.html 与 archive/YYYY-MM-DD.html 的逻辑留待后续实现。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_FILE = ROOT / "data" / "models.schema.json"
MODELS_FILE = ROOT / "data" / "models.json"


def load_json(path: Path) -> dict:
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def validate(document: dict, schema: dict) -> list[str]:
    from jsonschema import Draft202012Validator, FormatChecker

    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    errors = sorted(validator.iter_errors(document), key=lambda e: [str(p) for p in e.absolute_path])
    return [f"{'/'.join(str(p) for p in e.absolute_path) or '<root>'}: {e.message}" for e in errors]


def main() -> int:
    schema = load_json(SCHEMA_FILE)
    document = load_json(MODELS_FILE)

    messages = validate(document, schema)
    if messages:
        print(f"[build] data/models.json 未通过 schema 校验（{len(messages)} 处）：", file=sys.stderr)
        for line in messages[:20]:
            print("  -", line, file=sys.stderr)
        return 1

    print(f"[build] schema 已读取：{SCHEMA_FILE.relative_to(ROOT)}")
    print(f"[build] data/models.json 校验通过：{len(document.get('models', []))} 个模型")
    print("[build] TODO: 生成 index.html 与 archive/YYYY-MM-DD.html（骨架阶段未实现）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
