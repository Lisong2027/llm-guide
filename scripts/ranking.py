#!/usr/bin/env python3
"""按场景权重复算综合分，输出 data/rankings.json。

读取：data/models.json（每条含六维 scores）、data/scenarios.json（每场景可覆盖权重）
输出：data/rankings.json（schema_version/updated_at + rankings = 各场景综合榜；cost_board = 顶层性价比榜；excluded = 因 confidence=low 未上榜的模型）

用法：
  python scripts/ranking.py                  # 全部：所有场景综合榜 + cost_board
  python scripts/ranking.py --only general   # rankings 只保留指定场景（cost_board 始终生成）
  python scripts/ranking.py --only cost      # rankings 为空数组，只生成 cost_board
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODELS_FILE = ROOT / "data" / "models.json"
SCENARIOS_FILE = ROOT / "data" / "scenarios.json"
RANKINGS_FILE = ROOT / "data" / "rankings.json"

BJT = timezone(timedelta(hours=8))  # 北京时间（固定 UTC+8，不依赖 tzdata）
DIMS = ("effect", "cost", "speed", "stability", "ecosystem", "privacy")
DEFAULT_WEIGHTS = {
    "effect": 0.45,
    "cost": 0.30,
    "speed": 0.08,
    "stability": 0.08,
    "ecosystem": 0.06,
    "privacy": 0.03,
}
COST_RANKING_ID = "cost"  # 保留名：性价比榜顶层块 cost_board；场景 id 不能取 cost
SOURCES = ["data/models.json", "data/scenarios.json"]
RANKINGS_SCHEMA_VERSION = "0.2.0"  # rankings.json 数据契约版本（与 models.json 的 schema_version 各自独立）
ALGORITHM_VERSION = "1.1.0"  # 加权/取整/并列规则有变时递增（1.1.0：并列改为 tie_breaker 链）
TIE_BREAKER = ["total:desc", "cost:desc", "effect:desc", "id:asc"]  # 并列时按此链逐级比较
DIMENSION_SCALE = "0-100"  # 原始分/加权分/总分的取值标尺
COST_METHOD = "manual_score"  # cost 维原始分来源：人工打分（models.json 的 scores.cost），非按价格换算
CONFIDENCE_ORDER = {"low": 0, "medium": 1, "high": 2}  # 榜单置信度取最低档（保守口径）

Q_WEIGHTED = Decimal("0.0001")
Q_TOTAL = Decimal("0.1")
WEIGHT_SUM_TOLERANCE = Decimal("0.0001")


def load_json(path: Path) -> dict:
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def now_bjt() -> datetime:
    return datetime.now(BJT).replace(microsecond=0)


def resolve_weights(scenario_id: str, override: dict | None) -> dict[str, float]:
    """场景权重覆盖默认权重：给出某维即覆盖该维，未给的用默认；合并后合计必须为 1。"""
    override = override or {}
    unknown = sorted(set(override) - set(DIMS))
    if unknown:
        raise ValueError(f"场景 {scenario_id} 含未知维度: {', '.join(unknown)}（允许: {', '.join(DIMS)}）")
    merged = {**DEFAULT_WEIGHTS, **override}
    if any(Decimal(str(v)) < 0 for v in merged.values()):
        raise ValueError(f"场景 {scenario_id} 的权重不能为负数")
    total = sum(Decimal(str(v)) for v in merged.values())
    if abs(total - Decimal("1")) > WEIGHT_SUM_TOLERANCE:
        raise ValueError(f"场景 {scenario_id} 的权重合计为 {total}，必须等于 1")
    return {d: float(merged[d]) for d in DIMS}


def read_scores(model: dict) -> dict[str, float]:
    scores = model.get("scores")
    if not isinstance(scores, dict):
        raise ValueError(f"模型 {model.get('id')} 缺少 scores")
    out: dict[str, float] = {}
    for d in DIMS:
        v = scores.get(d)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not (0 <= v <= 100):
            raise ValueError(f"模型 {model.get('id')} 的 scores.{d} 必须是 0-100 的数字")
        out[d] = v
    return out


def weights_hash(weights: dict[str, float]) -> str:
    """权重指纹：展开为六维固定顺序 → 紧凑 JSON（无空格、键排序）→ UTF-8 → sha256。

    只取决于权重数值，与场景名、模型、时间无关；同样的权重必得同样的 hash。
    """
    canonical = {d: float(weights.get(d, 0)) for d in DIMS}
    payload = json.dumps(canonical, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return "sha256:" + hashlib.sha256(payload.encode("utf-8")).hexdigest()


def summarize_model_evidence(models: list[dict]) -> tuple[list[str], str]:
    """汇总榜单的证据：model_sources = 上榜模型 sources[].url 去重（保持出现顺序）；
    confidence = 模型 confidence 的最低档（high > medium > low，保守取最弱一环）。
    """
    urls: list[str] = []
    seen: set[str] = set()
    levels: list[str] = []
    for m in models:
        for s in m.get("sources") or []:
            url = s.get("url") if isinstance(s, dict) else None
            if isinstance(url, str) and url and url not in seen:
                seen.add(url)
                urls.append(url)
        c = m.get("confidence")
        if c not in CONFIDENCE_ORDER:
            raise ValueError(f"模型 {m.get('id')} 的 confidence 非法: {c!r}（允许: high/medium/low）")
        levels.append(c)
    confidence = min(levels, key=lambda c: CONFIDENCE_ORDER[c]) if levels else "low"
    return urls, confidence


def sort_rows(rows: list[dict], tie_breaker: list[str] | None = None) -> list[dict]:
    """按 tie_breaker 链排序：规则形如 "字段:asc|desc"。

    从最后一个键起逐轮稳定排序，等价于多关键字排序；字段可为 total、id 或任一维度（取 raw 原始分）。
    """
    rules = TIE_BREAKER if tie_breaker is None else tie_breaker
    ordered = list(rows)
    for rule in reversed(rules):
        field, sep, direction = rule.partition(":")
        if not sep or direction not in ("asc", "desc"):
            raise ValueError(f"tie_breaker 规则非法: {rule!r}（应形如 total:desc）")
        if field in ("total", "id"):
            getter = lambda r, f=field: r[f]
        elif field in DIMS:
            getter = lambda r, f=field: r["raw"][f]
        else:
            raise ValueError(f"tie_breaker 含未知排序键: {field!r}")
        ordered.sort(key=getter, reverse=(direction == "desc"))
    return ordered


def compute_ranking(
    models: list[dict],
    scenario: str,
    name: str,
    weights: dict[str, float],
    computed_at: str,
) -> dict:
    """单条榜单：raw 原始分 → weighted 加权分 → total 总分（四舍五入到 0.1）→ rank。"""
    w = {d: float(weights.get(d, 0)) for d in DIMS}
    rows = []
    for m in models:
        raw = read_scores(m)
        weighted = {
            d: float((Decimal(str(raw[d])) * Decimal(str(w[d]))).quantize(Q_WEIGHTED, ROUND_HALF_UP))
            for d in DIMS
        }
        total = sum(Decimal(str(weighted[d])) for d in DIMS).quantize(Q_TOTAL, ROUND_HALF_UP)
        rows.append({"id": m["id"], "raw": raw, "weighted": weighted, "total": total})

    # 按 tie_breaker 链排序（total 降序 → cost 降序 → effect 降序 → id 升序），名次从 1 连续编号
    rows = sort_rows(rows)

    scores_out = {}
    rank_out = {}
    for i, r in enumerate(rows, start=1):
        scores_out[r["id"]] = {"raw": r["raw"], "weighted": r["weighted"], "total": float(r["total"])}
        rank_out[r["id"]] = i

    model_sources, confidence = summarize_model_evidence(models)

    return {
        "scenario": scenario,
        "name": name,
        "weights": w,
        "weights_hash": weights_hash(w),
        "algorithm_version": ALGORITHM_VERSION,
        "tie_breaker": list(TIE_BREAKER),
        "dimension_scale": DIMENSION_SCALE,
        "cost_method": COST_METHOD,
        "computed_at": computed_at,
        "sources": list(SOURCES),
        "model_sources": model_sources,
        "confidence": confidence,
        "scores": scores_out,
        "rank": rank_out,
    }


def split_excluded(models: list[dict]) -> tuple[list[dict], list[dict]]:
    """排除规则：confidence=low 的模型不进入任何榜（场景榜与 cost_board），记入 excluded。

    excluded 每项为 {id, reason: "confidence=low", status: 模型自身 status}。
    返回 (可参与排名的模型, excluded 列表)。
    """
    eligible: list[dict] = []
    excluded: list[dict] = []
    for m in models:
        if m.get("confidence") == "low":
            excluded.append({"id": m["id"], "reason": "confidence=low", "status": m.get("status")})
        else:
            eligible.append(m)
    return eligible, excluded


def compute_cost_board(models: list[dict], computed_at: str) -> dict:
    """性价比榜（顶层 cost_board）：等价于权重 {cost: 1.0}，输出紧致结构 {rank, scores}。

    scores 每项只有 {cost: cost 原始分, total: 该榜总分}。
    """
    full = compute_ranking(models, COST_RANKING_ID, "性价比榜", {"cost": 1.0}, computed_at)
    return {
        "rank": full["rank"],
        "scores": {
            mid: {"cost": full["scores"][mid]["raw"]["cost"], "total": full["scores"][mid]["total"]}
            for mid in full["scores"]
        },
    }


def load_scenarios() -> list[dict]:
    doc = load_json(SCENARIOS_FILE)
    scenarios = doc.get("scenarios")
    if not isinstance(scenarios, list) or not scenarios:
        raise ValueError("data/scenarios.json 缺少 scenarios 数组")
    seen = set()
    for s in scenarios:
        sid = s.get("id")
        if not isinstance(sid, str) or not sid:
            raise ValueError("scenarios.json 中存在缺少 id 的场景")
        if sid == COST_RANKING_ID:
            raise ValueError(f'场景 id "{COST_RANKING_ID}" 是保留名，请改名')
        if sid in seen:
            raise ValueError(f"场景 id 重复: {sid}")
        seen.add(sid)
    return scenarios


def generate(only: list[str] | None = None) -> dict:
    """计算并写入 data/rankings.json，返回写入的文档。

    only 为场景 id 列表（可含 cost：表示只生成 cost_board，rankings 为空数组），None 表示全部场景。
    cost_board 始终生成，与 only 无关。
    """
    models_doc = load_json(MODELS_FILE)
    models = models_doc.get("models")
    if not isinstance(models, list) or not models:
        raise ValueError("data/models.json 缺少 models 数组")
    eligible, excluded = split_excluded(models)
    if not eligible:
        raise ValueError("没有可参与排名的模型：所有模型的 confidence 均为 low")
    scenarios = load_scenarios()

    computed_at = now_bjt().isoformat()
    available = [s["id"] for s in scenarios] + [COST_RANKING_ID]

    if only:
        unknown = [x for x in only if x not in available]
        if unknown:
            raise ValueError(f"未知的榜单: {', '.join(unknown)}（可选: {', '.join(available)}）")
        wanted = set(only)
    else:
        wanted = set(available)

    rankings = []
    for s in scenarios:
        if s["id"] not in wanted:
            continue
        weights = resolve_weights(s["id"], s.get("weights"))
        rankings.append(compute_ranking(eligible, s["id"], s.get("name", s["id"]), weights, computed_at))

    doc = {
        "schema_version": RANKINGS_SCHEMA_VERSION,
        "updated_at": computed_at,
        "rankings": rankings,
        "cost_board": compute_cost_board(eligible, computed_at),
        "excluded": excluded,
    }
    with RANKINGS_FILE.open("w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return doc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="按场景权重复算综合分并输出 data/rankings.json")
    parser.add_argument(
        "--only",
        nargs="+",
        metavar="ID",
        help="rankings 只保留指定场景 id（可含 cost 表示只生成 cost_board），可空格或逗号分隔多个；不传则生成全部场景",
    )
    args = parser.parse_args(argv)
    only = None
    if args.only:
        only = []
        for item in args.only:
            only.extend(x.strip() for x in item.split(",") if x.strip())

    try:
        doc = generate(only)
    except (ValueError, OSError, json.JSONDecodeError) as e:
        print(f"[ranking] 失败: {e}", file=sys.stderr)
        return 1

    print(
        f"[ranking] 写入 {RANKINGS_FILE.relative_to(ROOT)}：{len(doc['rankings'])} 条场景榜 + cost_board + excluded {len(doc['excluded'])} 个"
    )
    for r in doc["rankings"]:
        top_id = next(iter(r["rank"]), None)
        if top_id:
            print(f"  - {r['scenario']:<8} {r['name']}：{len(r['scores'])} 个模型，第 1 名 {top_id} ({r['scores'][top_id]['total']})")
        else:
            print(f"  - {r['scenario']:<8} {r['name']}：空")
    cb = doc["cost_board"]
    top_id = next(iter(cb["rank"]), None)
    if top_id:
        print(f"  - cost_board 性价比榜：{len(cb['scores'])} 个模型，第 1 名 {top_id} ({cb['scores'][top_id]['total']})")
    else:
        print("  - cost_board 性价比榜：空")
    for e in doc["excluded"]:
        print(f"  - excluded {e['id']}：{e['reason']}（status={e['status']}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
