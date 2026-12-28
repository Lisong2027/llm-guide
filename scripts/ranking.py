#!/usr/bin/env python3
"""按场景权重复算综合分，输出 data/rankings.json。

读取：data/models.json（每条含六维 scores）、data/scenarios.json（场景清单 + 可选权重覆盖 + policy）
输出：data/rankings.json（schema_version/updated_at 信封 + rankings = scenarios.json 全量场景榜；cost 场景同样由 scenarios.json 驱动）
      另：cost_method=price_index 时，cost 维由 API 价格公式派生（price_cost），并把这些分数写回 data/models.json 的 scores.cost
      effect 维：模型有 benchmarks.lmarena 时用与初评同量纲对齐后的 benchmark 分（aligned_effect）；
                缺 LMArena 但有 benchmarks.aa_intelligence 时用对齐后的 AA 分（aligned_aa_effect）；都没有则沿用 scores.effect。
                models.json 的 scores.effect 保留 AI 初评不覆盖（派生值只进 rankings）

用法：
  python scripts/ranking.py                  # 全部场景
  python scripts/ranking.py --only general   # 只生成指定场景（可空格/逗号分隔多个）
  python scripts/ranking.py --verify         # 校验 data/rankings.json：复算 weights_hash / weighted / total，不一致退出 1
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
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
SOURCES = ["data/models.json", "data/scenarios.json"]
RANKINGS_SCHEMA_VERSION = "0.4.0"  # rankings.json 数据契约版本（与 models.json 的 schema_version 各自独立）
ALGORITHM_VERSION = "1.6.0"  # 加权/取整/并列/权重归一化/降权/cost 与 effect 口径有变时递增
TIE_BREAKER = ["total:desc", "cost:desc", "effect:desc", "id:asc"]  # 并列时按此链逐级比较
DIMENSION_SCALE = "0-100"  # 原始分/加权分/总分的取值标尺
COST_METHOD = "price_index"  # cost 维原始分来源：由 API 价格按固定公式派生（见 price_cost），不再取人工打分
FX_USD_CNY = 7.2  # 固定汇率：1 USD = 7.2 CNY（写死不联网，与 build_site.py 共用）
COST_OUTPUT_MULTIPLIER = 3  # 混合价 = 输入价 + 3 × 输出价（假设输出 token 用量约为输入的 3 倍）
COST_PRICE_MIN_CNY = 2.0  # 混合价 ≤2 元/百万 tokens 对应 cost = 100
COST_PRICE_MAX_CNY = 500.0  # 混合价 ≥500 元/百万 tokens 对应 cost = 0
# effect 口径：有 benchmarks.lmarena 的模型用对齐分；缺 LMArena 的模型若 benchmarks.aa_intelligence 有分用 AA 对齐分兜底；都没有才用 scores.effect
EFFECT_BENCH_KEY = "lmarena"
EFFECT_AA_KEY = "aa_intelligence"
EFFECT_ALIGN_MEAN = 87.9  # 对齐基准 = 匹配 LMArena 的 26 个模型（2026-12-28）的 scores.effect 均值（实算 87.92）
EFFECT_ALIGN_BENCH_MEAN = 58.2  # 同组 benchmarks.lmarena 均值（实算 58.20）
EFFECT_ALIGN_SLOPE = 1.036  # 同组 初评标准差 / benchmark 标准差（5.20 / 5.02 ≈ 1.0363）
# AA 对齐常量（只在缺 LMArena 时兜底）= 匹配 AA 的 17 个模型（2026-12-28）标定
EFFECT_AA_ALIGN_MEAN = 88.8  # 同组 scores.effect 均值（实算 88.82）
EFFECT_AA_ALIGN_BENCH_MEAN = 46.8  # 同组 benchmarks.aa_intelligence 均值（实算 46.79，AA Intelligence Index v5.1.1）
EFFECT_AA_ALIGN_SLOPE = 0.464  # 同组 初评标准差 / AA 标准差（5.51 / 11.88 ≈ 0.4640）
CONFIDENCE_ORDER = {"low": 0, "medium": 1, "high": 2}  # 榜单置信度取最低档（保守口径）
STATUSES = ("verified", "pending")

Q_WEIGHTED = Decimal("0.0001")
Q_TOTAL = Decimal("0.1")
Q_WEIGHT = Decimal("0.000000001")
WEIGHT_SUM_TOLERANCE = Decimal("0.000001")  # 1e-6

logger = logging.getLogger("ranking")
if not logger.handlers:
    _handler = logging.StreamHandler(sys.stderr)
    _handler.setFormatter(logging.Formatter("[ranking] %(levelname)s %(message)s"))
    logger.addHandler(_handler)
logger.setLevel(logging.INFO)
logger.propagate = False


def load_json(path: Path) -> dict:
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def now_bjt() -> datetime:
    return datetime.now(BJT).replace(microsecond=0)


def resolve_weights(scenario_id: str, override: dict | None) -> dict[str, float]:
    """权重补齐 + 归一化：未写维度沿用默认权重；合计与 1 相差超过 1e-6 时按比例归一化并写日志。"""
    override = override or {}
    unknown = sorted(set(override) - set(DIMS))
    if unknown:
        raise ValueError(f"场景 {scenario_id} 含未知维度: {', '.join(unknown)}（允许: {', '.join(DIMS)}）")
    merged = {d: Decimal(str(override.get(d, DEFAULT_WEIGHTS[d]))) for d in DIMS}
    if any(v < 0 for v in merged.values()):
        raise ValueError(f"场景 {scenario_id} 的权重不能为负数")
    total = sum(merged.values(), Decimal("0"))
    if total <= 0:
        raise ValueError(f"场景 {scenario_id} 的权重合计必须大于 0")

    if abs(total - Decimal("1")) > WEIGHT_SUM_TOLERANCE:
        logger.warning("场景 %s 权重合计=%s，与 1 相差超过 1e-6，已按比例归一化", scenario_id, total)
        merged = {d: (merged[d] / total).quantize(Q_WEIGHT, ROUND_HALF_UP) for d in DIMS}

    out = {d: float(merged[d]) for d in DIMS}
    check = sum(Decimal(str(v)) for v in out.values())
    if abs(check - Decimal("1")) > WEIGHT_SUM_TOLERANCE:
        raise ValueError(f"场景 {scenario_id} 归一化后权重合计={check}，断言 sum(weights)==1 失败")
    return out


def parse_policy(raw: dict | None) -> dict:
    """校验 scenarios.json 顶层 policy；缺省 = 不排除、不降权。

    结构：{"exclude": {"status": [...], "confidence": [...]},
           "downweight": {"status": {status: 系数}, "confidence": {confidence: 系数}}}
    降权系数作用于总分（total × 系数），取值范围 (0, 1]。
    """
    raw = raw or {}
    if not isinstance(raw, dict):
        raise ValueError("scenarios.json 的 policy 必须是对象")
    unknown = sorted(set(raw) - {"exclude", "downweight"})
    if unknown:
        raise ValueError(f"policy 含未知字段: {', '.join(unknown)}")
    exclude_raw = raw.get("exclude") or {}
    downweight_raw = raw.get("downweight") or {}
    if not isinstance(exclude_raw, dict) or not isinstance(downweight_raw, dict):
        raise ValueError("policy.exclude 与 policy.downweight 必须是对象")
    for key, val in (("exclude", exclude_raw), ("downweight", downweight_raw)):
        extra = sorted(set(val) - {"status", "confidence"})
        if extra:
            raise ValueError(f"policy.{key} 含未知字段: {', '.join(extra)}")

    exc_status = list(exclude_raw.get("status") or [])
    exc_conf = list(exclude_raw.get("confidence") or [])
    for s in exc_status:
        if s not in STATUSES:
            raise ValueError(f"policy.exclude.status 含非法值: {s!r}（允许: {', '.join(STATUSES)}）")
    for c in exc_conf:
        if c not in CONFIDENCE_ORDER:
            raise ValueError(f"policy.exclude.confidence 含非法值: {c!r}（允许: high/medium/low）")

    def parse_factors(kind: str, allowed: tuple[str, ...]) -> dict[str, Decimal]:
        src = downweight_raw.get(kind) or {}
        if not isinstance(src, dict):
            raise ValueError(f"policy.downweight.{kind} 必须是对象")
        out: dict[str, Decimal] = {}
        for k, v in src.items():
            if k not in allowed:
                raise ValueError(f"policy.downweight.{kind} 含非法键: {k!r}")
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise ValueError(f"policy.downweight.{kind}.{k} 必须是数字")
            f = Decimal(str(v))
            if not (Decimal("0") < f <= Decimal("1")):
                raise ValueError(f"policy.downweight.{kind}.{k}={v} 超出范围，降权系数必须在 (0, 1]")
            out[k] = f
        return out

    return {
        "exclude": {"status": tuple(dict.fromkeys(exc_status)), "confidence": tuple(dict.fromkeys(exc_conf))},
        "downweight": {
            "status": parse_factors("status", STATUSES),
            "confidence": parse_factors("confidence", ("high", "medium", "low")),
        },
    }


def apply_policy(models: list[dict], policy: dict) -> tuple[list[dict], list[dict], dict[str, Decimal]]:
    """按 policy 把模型拆成（上榜模型, excluded 列表, 降权系数 {模型 id: Decimal}）。"""
    eligible: list[dict] = []
    excluded: list[dict] = []
    factors: dict[str, Decimal] = {}
    for m in models:
        status, confidence = m.get("status"), m.get("confidence")
        reasons = []
        if status in policy["exclude"]["status"]:
            reasons.append(f"status={status}")
        if confidence in policy["exclude"]["confidence"]:
            reasons.append(f"confidence={confidence}")
        if reasons:
            excluded.append({"id": m["id"], "reason": ", ".join(reasons), "status": status})
            continue
        factor = Decimal("1")
        if status in policy["downweight"]["status"]:
            factor *= policy["downweight"]["status"][status]
        if confidence in policy["downweight"]["confidence"]:
            factor *= policy["downweight"]["confidence"][confidence]
        eligible.append(m)
        factors[m["id"]] = factor
    if not eligible:
        raise ValueError("没有可参与排名的模型：全部模型都被 policy 排除")
    return eligible, excluded, factors


def price_cost(model: dict) -> float:
    """cost 维 price_index 口径：由 API 价格派生的 0-100 分，越高越便宜。

    混合价 p = 输入价 + 3 × 输出价（USD 按 FX_USD_CNY 折算，单位 元/百万 tokens）；
    cost = 100 × (ln(P_MAX) − ln(p)) / (ln(P_MAX) − ln(P_MIN))，其中 P_MIN = 2、P_MAX = 500，
    保留 1 位小数并截断在 [0, 100]。固定上下界做 log 归一化：p ≤ 2 触顶 100、p ≥ 500 归零，
    中间区间近似对数等距，不再像旧锚点公式（100 − 12 × log2(p / 25)）那样 p ≤ 25 全部顶格并列。
    """
    api = ((model.get("pricing") or {}).get("api")) or {}
    inp, out = api.get("input_per_mtok"), api.get("output_per_mtok")
    if inp is None or out is None:
        raise ValueError(f"模型 {model.get('id')} 缺少 API 输入/输出价，无法按 price_index 计算 cost")
    currency = model.get("currency")
    if currency == "USD":
        fx = Decimal(str(FX_USD_CNY))
    elif currency == "CNY":
        fx = Decimal("1")
    else:
        raise ValueError(f"模型 {model.get('id')} 的 currency 不支持 price_index 口径: {currency!r}")
    blended = (Decimal(str(inp)) + Decimal(str(COST_OUTPUT_MULTIPLIER)) * Decimal(str(out))) * fx
    if blended <= 0:
        raise ValueError(f"模型 {model.get('id')} 的价格必须大于 0，实际混合价 {blended}")
    p_min = Decimal(str(COST_PRICE_MIN_CNY))
    p_max = Decimal(str(COST_PRICE_MAX_CNY))
    span = p_max.ln() - p_min.ln()
    score = (Decimal("100") * (p_max.ln() - blended.ln()) / span).quantize(
        Decimal("0.1"), ROUND_HALF_UP
    )
    return float(min(Decimal("100"), max(Decimal("0"), score)))


def aligned_effect(benchmark: float) -> float:
    """benchmarks.lmarena（0-100 归一化分）→ 与 AI 初评同量纲的 effect（线性对齐，1 位小数，截断 [0,100]）。

    对齐公式：effect = 87.9 + (benchmark − 58.2) × 1.036（常量取 2026-12-28 匹配 LMArena 的 26 个模型标定：
    初评均值 87.9 / benchmark 均值 58.2 / 标准差比 5.20:5.02）。直接替换会因量纲差约 30 分让未匹配模型通吃，故先对齐。
    """
    value = Decimal(str(EFFECT_ALIGN_MEAN)) + (
        Decimal(str(benchmark)) - Decimal(str(EFFECT_ALIGN_BENCH_MEAN))
    ) * Decimal(str(EFFECT_ALIGN_SLOPE))
    score = value.quantize(Q_TOTAL, ROUND_HALF_UP)
    return float(min(Decimal("100"), max(Decimal("0"), score)))


def aligned_aa_effect(benchmark: float) -> float:
    """benchmarks.aa_intelligence（AA Intelligence Index，0-100）→ 与 AI 初评同量纲的 effect（线性对齐，1 位小数，截断 [0,100]）。

    对齐公式：effect = 88.8 + (benchmark − 46.8) × 0.464（常量取 2026-12-28 匹配 AA 的 17 个模型标定：
    初评均值 88.8 / AA 均值 46.8 / 标准差比 5.51:11.88 ≈ 0.464）。缺 LMArena 时才用 AA 兜底。
    """
    value = Decimal(str(EFFECT_AA_ALIGN_MEAN)) + (
        Decimal(str(benchmark)) - Decimal(str(EFFECT_AA_ALIGN_BENCH_MEAN))
    ) * Decimal(str(EFFECT_AA_ALIGN_SLOPE))
    score = value.quantize(Q_TOTAL, ROUND_HALF_UP)
    return float(min(Decimal("100"), max(Decimal("0"), score)))


def effective_effect(model: dict) -> float | None:
    """参与排名的 effect：LMArena 优先，缺 LMArena 用 AA 对齐分兜底，都没有取 scores.effect（AI 初评）。"""
    benches = model.get("benchmarks") or {}
    for key, align in ((EFFECT_BENCH_KEY, aligned_effect), (EFFECT_AA_KEY, aligned_aa_effect)):
        raw = benches.get(key)
        if isinstance(raw, bool) or not isinstance(raw, (int, float)) or not (0 <= raw <= 100):
            continue
        return align(raw)
    return (model.get("scores") or {}).get("effect")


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
    out["effect"] = effective_effect(model)
    if COST_METHOD == "price_index":
        out["cost"] = price_cost(model)
    return out


def weights_hash(weights: dict[str, float]) -> str:
    """权重指纹：展开为六维固定顺序 → 紧凑 JSON（无空格、键排序）→ UTF-8 → sha256。

    只取决于权重数值（补齐/归一化后的结果），与场景名、模型、时间无关。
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


def score_model(
    raw: dict[str, float], weights: dict[str, float], factor: Decimal = Decimal("1")
) -> tuple[dict[str, float], Decimal]:
    """单模型计分：weighted[d] = round(raw[d] × w[d], 4)；total = round(round(Σ weighted, 1) × 降权系数, 1)。"""
    weighted = {
        d: float((Decimal(str(raw[d])) * Decimal(str(weights.get(d, 0)))).quantize(Q_WEIGHTED, ROUND_HALF_UP))
        for d in DIMS
    }
    base_total = sum((Decimal(str(weighted[d])) for d in DIMS), Decimal("0")).quantize(Q_TOTAL, ROUND_HALF_UP)
    total = (base_total * factor).quantize(Q_TOTAL, ROUND_HALF_UP) if factor != Decimal("1") else base_total
    return weighted, total


def compute_ranking(
    models: list[dict],
    scenario: str,
    name: str,
    weights: dict[str, float],
    computed_at: str,
    excluded: list[dict] | None = None,
    factors: dict[str, Decimal] | None = None,
) -> dict:
    """单条榜单：raw → weighted → total（四舍五入到 0.1，必要时乘降权系数）→ rank。"""
    w = {d: float(weights.get(d, 0)) for d in DIMS}
    factors = factors or {}
    rows = []
    for m in models:
        raw = read_scores(m)
        factor = factors.get(m["id"], Decimal("1"))
        weighted, total = score_model(raw, w, factor)
        rows.append({"id": m["id"], "raw": raw, "weighted": weighted, "total": total, "downweight": factor})

    # 按 tie_breaker 链排序（total 降序 → cost 降序 → effect 降序 → id 升序），名次从 1 连续编号
    rows = sort_rows(rows)

    scores_out = {}
    rank_out = {}
    for i, r in enumerate(rows, start=1):
        entry = {"raw": r["raw"], "weighted": r["weighted"], "total": float(r["total"])}
        if r["downweight"] != Decimal("1"):
            entry["downweight"] = float(r["downweight"])
        scores_out[r["id"]] = entry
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
        "excluded": [dict(e) for e in (excluded or [])],
        "scores": scores_out,
        "rank": rank_out,
    }


def load_scenarios() -> tuple[list[dict], dict]:
    doc = load_json(SCENARIOS_FILE)
    scenarios = doc.get("scenarios")
    if not isinstance(scenarios, list) or not scenarios:
        raise ValueError("data/scenarios.json 缺少 scenarios 数组")
    seen = set()
    for s in scenarios:
        sid = s.get("id")
        if not isinstance(sid, str) or not sid:
            raise ValueError("scenarios.json 中存在缺少 id 的场景")
        if sid in seen:
            raise ValueError(f"场景 id 重复: {sid}")
        seen.add(sid)
    return scenarios, parse_policy(doc.get("policy"))


def content_without_times(doc: dict) -> dict:
    """去掉时间字段（computed_at / updated_at）的内容快照，用于判断数据是否有实质变化。"""
    rankings = doc.get("rankings") if isinstance(doc.get("rankings"), list) else []
    return {
        "schema_version": doc.get("schema_version"),
        "rankings": [
            {k: v for k, v in r.items() if k != "computed_at"} if isinstance(r, dict) else r
            for r in rankings
        ],
    }


def sync_cost_scores(models_doc: dict) -> bool:
    """price_index 口径下把派生的 cost 写回 models.json 的 scores.cost（其余五维人工分不动）。

    只在数值变化时写文件并刷新 models.json 的 updated_at；返回是否改写。
    """
    if COST_METHOD != "price_index":
        return False
    changed = False
    for m in models_doc.get("models", []):
        cost = price_cost(m)
        scores = m.get("scores")
        if isinstance(scores, dict) and scores.get("cost") != cost:
            scores["cost"] = cost
            changed = True
    if changed:
        models_doc["updated_at"] = now_bjt().isoformat()
        with MODELS_FILE.open("w", encoding="utf-8", newline="\n") as f:
            json.dump(models_doc, f, ensure_ascii=False, indent=2)
            f.write("\n")
        logger.info("models.json 的 scores.cost 已按 price_index 重算并写回")
    return changed


def generate(only: list[str] | None = None) -> dict:
    """计算并写入 data/rankings.json，返回写入（或沿用）的文档。

    数据无实质变化（schema_version 与各榜内容除 computed_at 外完全相同）时不重写文件、
    保持原 updated_at / computed_at，避免每次运行都产生无意义的 diff 提交。
    cost_method=price_index 时先把派生的 scores.cost 写回 data/models.json（同步函数见上）。
    only 为场景 id 列表，None 表示全部场景。
    """
    models_doc = load_json(MODELS_FILE)
    models = models_doc.get("models")
    if not isinstance(models, list) or not models:
        raise ValueError("data/models.json 缺少 models 数组")
    sync_cost_scores(models_doc)
    scenarios, policy = load_scenarios()
    eligible, excluded, factors = apply_policy(models, policy)

    computed_at = now_bjt().isoformat()
    available = [s["id"] for s in scenarios]
    if only:
        unknown = [x for x in only if x not in available]
        if unknown:
            raise ValueError(f"未知的场景 id: {', '.join(unknown)}（可选: {', '.join(available)}）")
        wanted = set(only)
    else:
        wanted = set(available)

    rankings = []
    for s in scenarios:
        if s["id"] not in wanted:
            continue
        weights = resolve_weights(s["id"], s.get("weights"))
        rankings.append(
            compute_ranking(eligible, s["id"], s.get("name", s["id"]), weights, computed_at, excluded, factors)
        )
    if not rankings:
        raise ValueError("没有生成任何榜单")

    doc = {
        "schema_version": RANKINGS_SCHEMA_VERSION,
        "updated_at": computed_at,
        "rankings": rankings,
    }
    existing = None
    if RANKINGS_FILE.exists():
        try:
            existing = load_json(RANKINGS_FILE)
        except (OSError, json.JSONDecodeError):
            existing = None
    if isinstance(existing, dict) and content_without_times(existing) == content_without_times(doc):
        return existing
    with RANKINGS_FILE.open("w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return doc


def verify(path: Path = RANKINGS_FILE) -> tuple[list[str], int, int]:
    """自证一致性校验：weights_hash 必须与 weights 匹配；每个模型 weighted/total 必须能由 raw × weights（× downweight）复算。

    返回 (errors, 榜单数, 模型计分条目数)；errors 为空表示通过。
    """
    doc = load_json(path)
    rankings = doc.get("rankings") if isinstance(doc, dict) else None
    if not isinstance(rankings, list) or not rankings:
        return ["rankings 缺失或为空"], 0, 0

    errors: list[str] = []
    checked = 0
    for idx, r in enumerate(rankings):
        if not isinstance(r, dict):
            errors.append(f"rankings[{idx}] 不是对象")
            continue
        sid = r.get("scenario") or f"rankings[{idx}]"
        weights = r.get("weights")
        if not isinstance(weights, dict):
            errors.append(f"{sid}: 缺少 weights 对象")
            continue
        try:
            expected_hash = weights_hash(weights)
            w = {d: float(weights.get(d, 0)) for d in DIMS}
        except (TypeError, ValueError) as e:
            errors.append(f"{sid}: weights 非法（{e}）")
            continue
        if r.get("weights_hash") != expected_hash:
            errors.append(f"{sid}: weights_hash 不匹配（记录 {r.get('weights_hash')!r}，复算 {expected_hash}）")

        scores = r.get("scores")
        if not isinstance(scores, dict) or not scores:
            errors.append(f"{sid}: 缺少 scores 或为空")
            continue
        for mid, entry in scores.items():
            checked += 1
            if not isinstance(entry, dict):
                errors.append(f"{sid} / {mid}: scores 条目不是对象")
                continue
            raw = entry.get("raw")
            if not isinstance(raw, dict):
                errors.append(f"{sid} / {mid}: 缺少 raw")
                continue
            try:
                raw_vals: dict[str, float] = {}
                for d in DIMS:
                    v = raw.get(d)
                    if isinstance(v, bool) or not isinstance(v, (int, float)) or not (0 <= v <= 100):
                        raise ValueError(f"raw.{d} 必须是 0-100 的数字，实际 {v!r}")
                    raw_vals[d] = v
                factor_raw = entry.get("downweight", 1)
                if isinstance(factor_raw, bool) or not isinstance(factor_raw, (int, float)):
                    raise ValueError(f"downweight 必须是数字，实际 {factor_raw!r}")
                factor = Decimal(str(factor_raw))
                if not (Decimal("0") < factor <= Decimal("1")):
                    raise ValueError(f"downweight 超出 (0, 1]，实际 {factor_raw!r}")
                weighted, total = score_model(raw_vals, w, factor)
            except (ValueError, TypeError, ArithmeticError) as e:
                errors.append(f"{sid} / {mid}: {e}")
                continue

            stored_weighted = entry.get("weighted")
            if not isinstance(stored_weighted, dict):
                errors.append(f"{sid} / {mid}: 缺少 weighted")
            else:
                for d in DIMS:
                    sv = stored_weighted.get(d)
                    ok = (
                        not isinstance(sv, bool)
                        and isinstance(sv, (int, float))
                        and Decimal(str(sv)) == Decimal(str(weighted[d]))
                    )
                    if not ok:
                        errors.append(f"{sid} / {mid}: weighted.{d} 不一致（记录 {sv!r}，复算 {weighted[d]}）")
            stored_total = entry.get("total")
            ok = (
                not isinstance(stored_total, bool)
                and isinstance(stored_total, (int, float))
                and Decimal(str(stored_total)) == total
            )
            if not ok:
                errors.append(f"{sid} / {mid}: total 不一致（记录 {stored_total!r}，复算 {float(total)}）")
    return errors, len(rankings), checked


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="按场景权重复算综合分并输出 data/rankings.json")
    parser.add_argument(
        "--only",
        nargs="+",
        metavar="ID",
        help="只生成指定场景 id，可空格或逗号分隔多个；不传则生成全部场景",
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help="只校验 data/rankings.json 的自证一致性（weights_hash 与每条 weighted/total），不一致退出 1",
    )
    args = parser.parse_args(argv)

    if args.verify:
        if args.only:
            print("[ranking] 失败: --verify 不能与 --only 同时使用", file=sys.stderr)
            return 1
        try:
            errors, ranking_count, checked = verify()
        except (OSError, json.JSONDecodeError) as e:
            print(f"[ranking] verify 失败: 无法读取 {RANKINGS_FILE.relative_to(ROOT)}: {e}", file=sys.stderr)
            return 1
        if errors:
            print(f"[ranking] verify 失败：{len(errors)} 处不一致", file=sys.stderr)
            for line in errors[:30]:
                print("  -", line, file=sys.stderr)
            if len(errors) > 30:
                print(f"  ... 其余 {len(errors) - 30} 处省略", file=sys.stderr)
            return 1
        print(
            f"[ranking] verify 通过：{ranking_count} 条榜单 / {checked} 条模型计分，"
            "weights_hash 与 weighted/total 全部一致"
        )
        print(
            "[ranking] verify 范围：只读 rankings.json，不复算 raw.cost / raw.effect"
            "（price_index 与 LMArena / AA 对齐 effect 在 generate 时重算覆盖）"
        )
        return 0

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

    excluded = doc["rankings"][0]["excluded"] if doc["rankings"] else []
    print(
        f"[ranking] {RANKINGS_FILE.relative_to(ROOT)} 就绪（内容无变化时不重写）：{len(doc['rankings'])} 条榜单"
        f"（schema_version {doc['schema_version']}，excluded {len(excluded)} 个模型）"
    )
    for r in doc["rankings"]:
        top_id = next(iter(r["rank"]), None)
        if top_id:
            print(f"  - {r['scenario']:<10} {r['name']}：{len(r['scores'])} 个模型，第 1 名 {top_id} ({r['scores'][top_id]['total']})")
        else:
            print(f"  - {r['scenario']:<10} {r['name']}：空")
    for e in excluded:
        print(f"  - excluded {e['id']}：{e['reason']}（status={e['status']}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
