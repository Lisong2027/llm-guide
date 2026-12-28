# 大模型使用指南

个人用静态站点 / PWA：收录国内外大模型，API 与订阅价格同页对比，按权重排名，每周一 12:00（北京时间）自动更新并归档。

> **当前阶段：骨架 + 第 2 步（排名计算）。** 数据仍是 3 条 MOCK 占位，无真实指南内容。`ranking.py` 已能按场景权重复算排名；`build_site.py` 会校验数据、调 ranking、生成归档占位并更新时间戳；`fetch_models.py` 仍是占位。

## 目录

```
index.html                     占位首页（含 manifest / theme-color / apple-touch-icon 与 SW 注册）
manifest.json                  PWA 清单
sw.js                          Service Worker 空壳（network-first 占位）
icons/                         icon.svg / icon-192.png / icon-512.png / apple-touch-icon.png（180×180）
archive/                       YYYY-MM-DD.html 归档（build_site.py 生成的占位快照）
data/
  models.json                  模型数据（3 条 MOCK，含六维 scores）
  models.schema.json           模型数据契约（JSON Schema draft 2020-12）
  scenarios.json               场景 + 权重（general 默认；coding 演示覆盖）
  rankings.json                ranking.py 产出（rankings = 场景综合榜；cost_board = 性价比榜；excluded = 未上榜）
  rankings.schema.json         榜单数据契约（JSON Schema draft 2020-12）
  sources.json                 抓取源清单（占位）
scripts/
  ranking.py                   按场景权重复算综合分 → rankings.json
  build_site.py                校验 models → ranking → 校验 rankings → 归档占位 → 更新时间戳
  fetch_models.py              抓取入口（占位；文件头写明 robots.txt 等契约）
.github/workflows/weekly.yml   每周一 04:00 UTC（北京时间 12:00）触发
```

## 运行

```bash
pip install jsonschema                     # 本地需要（Actions 里自动装）
python scripts/ranking.py                  # 全部：各场景综合榜 + cost_board
python scripts/ranking.py --only cost      # rankings 为空，只生成 cost_board（可空格/逗号分隔多个）
python scripts/build_site.py               # 校验 → 排名 → 归档占位 → 更新 index 时间戳
python scripts/fetch_models.py             # 占位：打印跳过，退出 0
```

## 评分与排名公式

六维维度：`effect`（效果）、`cost`（性价比）、`speed`（速度）、`stability`（稳定性）、`ecosystem`（生态）、`privacy`（隐私）。原始分 `raw[d]` ∈ [0, 100]，来自 `data/models.json` 的 `scores` 字段（六维必填）。

默认权重（`scripts/ranking.py` 的 `DEFAULT_WEIGHTS`）：

| 维度 d | effect | cost | speed | stability | ecosystem | privacy |
| --- | --- | --- | --- | --- | --- | --- |
| 默认权重 w[d] | 0.45 | 0.30 | 0.08 | 0.08 | 0.06 | 0.03 |

对每个场景、每个模型：

1. 加权分 `weighted[d] = round(raw[d] × w[d], 4)`（Decimal 计算，HALF_UP 四舍五入）
2. 综合分 `total = round(Σ_d weighted[d], 1)`（六维加权分求和后保留 1 位小数）
3. 排名：按 `tie_breaker` 链逐级比较——`total` 降序 → `cost` 原始分降序 → `effect` 原始分降序 → `id` 字典序升序；`rank` 从 1 连续编号
4. `computed_at`：本次计算时刻（北京时间 ISO 8601）

**算法与可复现性字段**（`rankings[]` 每条榜单自带；顶层 `cost_board` 不带这些字段，它固定权重 `{cost: 1.0}`，排序仍走同一条 `tie_breaker` 链）：

- `algorithm_version`：算法版本，`scripts/ranking.py` 的 `ALGORITHM_VERSION`（当前 `1.1.0`）。加权、取整、并列或排名规则有任何变化时递增（1.1.0：并列规则由「仅 id 升序」改为 `tie_breaker` 链）。
- `weights_hash`：权重指纹 `sha256:<hex>`，只取决于权重数值本身（与场景名、模型、时间无关），用于核对两条榜是否用了同一套权重、以及历史榜单权重是否被改过。算法：

  1. 取该榜完整六维权重对象（缺失维度按 0 补），键按字典序、紧凑 JSON（无空格）、ASCII 输出
  2. 对 UTF-8 字节取 SHA-256，加前缀 `sha256:`
  3. 例（general 默认权重）待哈希串为 `{"cost":0.3,"ecosystem":0.06,"effect":0.45,"privacy":0.03,"speed":0.08,"stability":0.08}`

  核对：`python -c "import hashlib,json;w=json.load(open('data/rankings.json',encoding='utf-8'))['rankings'][0]['weights'];print('sha256:'+hashlib.sha256(json.dumps(w,sort_keys=True,separators=(',',':')).encode()).hexdigest())"`

- `tie_breaker`：并列排序键链，当前固定为 `["total:desc","cost:desc","effect:desc","id:asc"]`（`ranking.py` 的 `TIE_BREAKER`）。规则形如 `字段:asc|desc`，字段可为 `total`、`id` 或任一维度（取 `raw` 原始分）；按顺序逐级比较，前一级分出胜负即止。
- `dimension_scale`：分值标尺，当前 `"0-100"`，表示 `raw`、`weighted`、`total` 都落在 0–100。
- `cost_method`：`cost` 维原始分的来源，当前 `"manual_score"`，即直接取 `models.json` 的 `scores.cost`（人工打分，mock 阶段为示例值），**不是**由 API/订阅价格公式换算出来的。

**场景权重覆盖**：`data/scenarios.json` 里场景的 `weights` 只写要覆盖的维度，未写的维度用默认权重补齐；合并后六维之和必须等于 1（容差 0.0001），否则报错、不写文件。未知维度、负权重同样报错。

**性价比榜（顶层 `cost_board`）**：不在 `rankings` 数组里，单独作为顶层块 `{rank, scores}`，等价于权重 `{cost: 1.0}`（其余维度 0）的加权榜，按 `cost` 原始分排序；`scores.<id>` 只保留 `{cost: cost 原始分, total: round(cost × 1.0, 1)}`。`cost` 是保留名，场景 id 不能取 `cost`（schema 也会拒绝 `rankings[].scenario = "cost"`）。

**排除规则（顶层 `excluded`）**：`confidence = low` 的模型**不进入任何榜**（场景榜与 `cost_board`），记入顶层 `excluded`，每项 `{ id, reason: "confidence=low", status }`（`status` 取模型自身状态 `verified` / `pending`）。`model_sources`、`confidence` 只汇总上榜模型；若全部模型都是 low，`ranking.py` 报错退出 1、不写文件。当前 mock 里 Kimi K2.5 是 low，因此榜上 2 个模型、`excluded` 1 条。

> 例（general 场景，DeepSeek-V4）：
> total = 91×0.45 + 95×0.30 + 74×0.08 + 82×0.08 + 80×0.06 + 70×0.03
> 　　 = 40.95 + 28.5 + 5.92 + 6.56 + 4.8 + 2.1 = 88.83 → **88.8**

## data/rankings.json 结构

```json
{
  "schema_version": "0.2.0",
  "updated_at": "2026-12-28T10:02:07+08:00",
  "rankings": [
    {
      "scenario": "general",
      "name": "综合",
      "weights": { "effect": 0.45, "cost": 0.3, "speed": 0.08, "stability": 0.08, "ecosystem": 0.06, "privacy": 0.03 },
      "weights_hash": "sha256:39f446e0f3ae72004b1933c43e0788721006f6ab002df2fcc61870dcd66ab5f7",
      "algorithm_version": "1.1.0",
      "tie_breaker": ["total:desc", "cost:desc", "effect:desc", "id:asc"],
      "dimension_scale": "0-100",
      "cost_method": "manual_score",
      "computed_at": "2026-12-28T10:02:07+08:00",
      "sources": ["data/models.json", "data/scenarios.json"],
      "model_sources": [
        "https://example.com/mock/openai-gpt-5-2/pricing",
        "https://example.com/mock/deepseek-v4/pricing"
      ],
      "confidence": "medium",
      "scores": {
        "deepseek-v4": {
          "raw": { "effect": 91, "cost": 95, "speed": 74, "stability": 82, "ecosystem": 80, "privacy": 70 },
          "weighted": { "effect": 40.95, "cost": 28.5, "speed": 5.92, "stability": 6.56, "ecosystem": 4.8, "privacy": 2.1 },
          "total": 88.8
        }
      },
      "rank": { "deepseek-v4": 1, "openai-gpt-5-2": 2 }
    }
  ],
  "cost_board": {
    "rank": { "deepseek-v4": 1, "openai-gpt-5-2": 2 },
    "scores": {
      "deepseek-v4": { "cost": 95, "total": 95.0 },
      "openai-gpt-5-2": { "cost": 70, "total": 70.0 }
    }
  },
  "excluded": [
    { "id": "moonshot-kimi-k2-5", "reason": "confidence=low", "status": "pending" }
  ]
}
```

顶层是 `{ schema_version, updated_at, rankings, cost_board, excluded }` 五个必填键。

- `schema_version`：`rankings.json` 数据契约版本（semver，当前 `0.2.0`，`ranking.py` 的 `RANKINGS_SCHEMA_VERSION`）；与 `models.json` 的 `schema_version` 各自独立演进，字段或结构有变时递增
- `updated_at`：整份榜单数据的生成时间（北京时间 ISO 8601，带时区），与本次生成所有榜单的 `computed_at` 相同
- `rankings[]` 顺序：`scenarios.json` 中的场景（保持原顺序）；**不再包含性价比榜**（已移到顶层 `cost_board`）
- `scores` 键按当前榜单名次顺序排列；每个模型含 `raw` 原始分、`weighted` 加权分、`total` 总分
- `weights` 始终输出完整六维（`cost_board` 没有 `weights` 字段，固定 `cost: 1.0`）
- `algorithm_version` / `weights_hash` / `tie_breaker` / `dimension_scale` / `cost_method` 每条榜单自带（见上方「算法与可复现性字段」），权重不同则 hash 不同（general / coding 各不相同）
- `rank` 键顺序与 `scores` 键顺序都按 `tie_breaker` 链排出的名次顺序
- `sources` 为输入文件路径（溯源到具体网页看 `model_sources`）
- `model_sources`：上榜模型在 `data/models.json` 里 `sources[].url` 的并集，去重、保持出现顺序；空数组表示上榜模型没有来源链接。schema 要求每项是 http(s) URL 且不重复
- `confidence`：榜单整体置信度 `high` | `medium` | `low`，取上榜模型 `confidence` 的**最低档**（high > medium > low，保守口径；当前上榜的是 GPT-5.2 high + DeepSeek-V4 medium，故为 `medium`；Kimi K2.5 是 low 已被排除，不参与汇总）
- `cost_board`：顶层性价比榜，`rank` 为模型 id → 名次，`scores` 为模型 id → `{cost, total}`（`cost` 原始分，`total = round(cost × 1.0, 1)`），键均按名次顺序；只有 `rank`、`scores` 两个键
- `excluded`：未上榜模型数组，每项 `{ id, reason, status }`——`id` 为模型 slug，`reason` 如 `"confidence=low"`，`status` 为模型自身状态（`verified` / `pending`）；无排除时为空数组，`id` 不重复

完整定义见 `data/rankings.schema.json`（`additionalProperties: false`；顶层 `schema_version` + `updated_at` + `rankings` + `cost_board` + `excluded` 均必填：`schema_version` 为 semver，`updated_at` 为带时区的 ISO 8601，`rankings` 与 `excluded` 可为空数组（`--only cost` / 无 low 模型）；`rankings[]` 每条榜单 14 个字段全部必填：`weights` 六维齐全且 0-1，`scores.<id>` 含 `raw`/`weighted`/`total` 均 0-100，`rank.<id>` 为 ≥1 整数，`weights_hash` 匹配 `^sha256:[0-9a-f]{64}$`，`algorithm_version` 为 semver，`tie_breaker` 为非空去重数组且每项匹配 `^(total|effect|cost|speed|stability|ecosystem|privacy|id):(asc|desc)$`，`dimension_scale` 固定 `"0-100"`，`cost_method` 为 `manual_score`，`computed_at` 为带时区的 ISO 8601，`scenario` 与模型 id 均为 slug `^[a-z0-9]+(-[a-z0-9]+)*$` 且 `scenario ≠ "cost"`，`model_sources` 为去重的 http(s) URL 数组，`confidence` 为 high/medium/low；`cost_board` 的 `rank`/`scores` 均非空，`scores.<id>` 只有 `cost`、`total` 且 0-100；`excluded[]` 每项 `id` 为 slug、`reason` 非空、`status` 为 verified/pending，全部必填）。

schema 表达不了、由 `ranking.py` 保证的一致性（schema 只校验单条记录的结构与取值）：

- `updated_at` 等于本次生成所有榜单的 `computed_at`；`schema_version` 等于 `ranking.py` 的 `RANKINGS_SCHEMA_VERSION`
- `weights` 六维之和 = 1（容差 0.0001）
- `weights_hash` 与 `weights` 实际匹配
- `rank` 的键集合与 `scores` 相同，名次从 1 连续编号，且严格按 `tie_breaker` 链排序：`total` 降序 → `cost` 原始分降序 → `effect` 原始分降序 → `id` 升序
- `total = round(Σ weighted, 1)`，`weighted[d] = round(raw[d] × w[d], 4)`
- `scores` 键顺序即名次顺序
- `tie_breaker` 等于 `ranking.py` 的 `TIE_BREAKER`，`dimension_scale` 等于 `"0-100"`，`cost_method` 等于 `"manual_score"`（三个是写入时常量，schema 只能校验格式，校验不了语义）
- `model_sources` 等于**上榜模型** `sources[].url` 的去重并集；`confidence` 等于上榜模型 `confidence` 的最低档
- `cost_board`：按 `cost` 原始分降序（同样走 `tie_breaker` 链，`total` 即 `cost` 分，并列时先比 `effect` 再比 `id`），`total = round(cost × 1.0, 1)`，`rank` 与 `scores` 键集合相同且键顺序即名次顺序
- `excluded` 恰为 `models.json` 中 `confidence=low` 的模型（`id` 不重复、`status` 取自模型）；其余模型全部出现在每条场景榜的 `scores`/`rank` 与 `cost_board` 中

> 注意：`scenario` 是 slug，所以 `data/scenarios.json` 里的场景 `id` 必须用小写字母/数字/连字符（如 `general`、`coding`），不能含大写或下划线——否则 `build_site.py` 的 rankings 校验会直接拦下。

## data/models.json 字段契约

完整定义见 `data/models.schema.json`（`schema_version` 现为 `0.2.0`；`additionalProperties: false`，多写未声明字段会校验失败）。

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | string | 唯一 slug，`^[a-z0-9]+(-[a-z0-9]+)*$` |
| `name` / `vendor` | string | 模型名 / 厂商 |
| `country` | string | ISO 3166-1 alpha-2，`CN` 为国内，其余为国外 |
| `type` | `api` \| `subscription` \| `both` | 计费形态；schema 用 if/then 约束 `pricing` 对应部分必须存在、其余为 `null` |
| `pricing.api.input_per_mtok` / `output_per_mtok` | number \| null | 每百万 tokens 输入/输出价，≥0 |
| `pricing.subscription.monthly` | number \| null | 订阅月费 |
| `currency` | string | ISO 4217，作用于该模型 pricing 内全部金额（USD/CNY…） |
| `context_window` | integer \| null | 上下文窗口（tokens） |
| `scores` | object | 六维原始分 0-100，六维全部必填：`effect` `cost` `speed` `stability` `ecosystem` `privacy` |
| `benchmarks` | object | `{基准名: 分数\|null}`，可为空对象 `{}` |
| `sources` | array | `[{url, title?}]`，`url` 必填且为 http(s) |
| `fetched_at` | date-time \| null | 抓取时间，ISO 8601 带时区 |
| `confidence` | `high` \| `medium` \| `low` | 置信度 |
| `status` | `verified` \| `pending` | `pending` = 存在待核实字段（对应「待核实」） |
| `notes` | string（可选） | 备注 |

顶层结构：`{ schema_version, updated_at, models[] }`。

已知取舍：`currency` 是模型级单一币种；以后若同一模型 API 与订阅币种不同，需要把 `currency` 下移到 `pricing` 各分支（改 schema 的版本号即可）。

## data/sources.json

抓取源清单，`fetch_models.py` 实现后读写此文件。当前占位：`{ "sources": [], "updated_at": null }`。

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `sources` | array | 源列表；每项约定 `{ id, name, url, kind, enabled, last_fetched_at }`，可选 `notes`。`kind` ∈ `official` / `pricing` / `docs` / `news`；`enabled=false` 的源不抓；`last_fetched_at` 为 ISO 8601 或 null |
| `updated_at` | date-time \| null | 清单最近更新时间；未更新为 `null` |

## 构建流程（build_site.py）

1. 读 `data/models.schema.json` 校验 `data/models.json`，不过直接退出 1（此时不写任何文件）
2. 调用 `ranking.py` 复算并写入 `data/rankings.json`
3. 读 `data/rankings.schema.json` 校验刚生成的排名数据，不通过直接退出 1（不生成归档、不改 index 时间戳）
4. 生成 `archive/YYYY-MM-DD.html` 占位快照（北京日期；摘要含模型数、综合榜首、榜单数）
5. 更新 `index.html` 里的 `<time id="last-updated">`（「最后成功更新」时间，北京时间）

## 自动更新与部署

`.github/workflows/weekly.yml`：`cron: 0 4 * * 1` + 手动触发 → 装 `jsonschema` → `fetch_models.py`（占位）→ `build_site.py` → **显式判断暂存区 diff**，有变更才 `git commit` + `git push`（`permissions: contents: write`，bot 身份已 git config）。

部署方式是 **GitHub Pages 的 branch 部署**（仓库 `Settings → Pages → Deploy from a branch: main / (root)`）：push 后 Pages 自动发布。workflow 只 commit/push，不做 deploy，不调用 `actions/deploy-pages`。

## 下一步（待实现）

1. `fetch_models.py`：按文件头契约抓取公开页面（robots.txt、限速、来源、置信度、缺失→`pending`），写回 `models.json`、更新 `sources.json`
2. `build_site.py`：把归档占位替换为真正指南页面（读 `rankings.json` 渲染 index / 归档快照）
3. `sw.js`：在 network-first 基础上补预缓存清单与版本清理
