# 大模型使用指南

个人用静态站点 / PWA：收录国内外大模型，API 与订阅价格同页对比，按权重排名，每周一 12:00（北京时间）自动更新并归档。

> **当前阶段：排名页面已上线，8 家厂商 API 价格已接入（第 6 步-扩展）。** `fetch_models.py` 从 8 家官方定价页 / 文档站抓取真实 API 价格与上下文：DeepSeek 2 个、Moonshot Kimi K3 系列 4 个、Google Gemini 6 个、OpenAI 4 个（gpt-6.3-astra / 6.2-sol / 6.1-terra / 6-luna）、Anthropic 6 个（Claude Opus 5.6 / 5.5、Sonnet 5.6 / 5.5 / 5、Haiku 5.5）、阿里云百炼 9 个（Qwen Max / Plus / Flash 系）、火山方舟 3 个（Doubao-Seed-2.0 pro / lite / mini）、智谱 3 个（GLM-5.4 / 5.3-Flash / 5.3-FlashX），共 37 个模型（2026-12-28）。37 个模型 `confidence` 均为 `medium`（价格/上下文来自官方页，其中新增 5 家 25 个模型的 `context_window` 已按官方模型文档补齐、`privacy` 按公开条款打分、`effect/speed/stability/ecosystem` 为 AI 初评待人工校准，其中 28 个匹配模型的 effect 已由 benchmark 对齐分驱动：26 个用 LMArena、缺 LMArena 的 2 个用 AA 兜底），`status` 均为 `pending`（四维待校准；benchmarks 为 LMArena / AA）。`scenarios.json` 的 `policy.exclude.confidence=[]`，37 个模型全量上榜，每条榜 `excluded` 为 0。六维分中 `cost` 由 API 价格公式派生（`price_index`，每周随价格自动重算并回写 `models.json`）；`effect` 对 26 个匹配 LMArena 的模型改用 `benchmarks.lmarena` 线性对齐后的分数，对缺 LMArena 但匹配 AA 的 2 个模型（qwen4-max、glm-5.4）改用 `benchmarks.aa_intelligence` 对齐分兜底（`ALGORITHM_VERSION` 1.6.0，合计 28/37），剩余 9 个模型与 `speed/stability/ecosystem/privacy` 仍为初评、未接实测基准（见「benchmarks（LMArena / AA 证据与 effect 对齐）」）。`ranking.py` 读取 `scenarios.json` 全量场景（10 个使用场景 + cost 场景）复算排名，`--verify` 可独立校验 `rankings.json` 自洽；`build_site.py` 校验 models / sources / subscriptions / guides / changelog 五份数据、调 ranking，并把 11 条榜单渲染进 `index.html` 与 `archive/YYYY-MM-DD.html`（含榜单/模型置信度、pending 状态与 MOCK 来源标注，每个场景面板附组合模型使用攻略（`guides.json`，AI 草稿待复核）与变更日志（`changelog.json`））；`sw.js` 已开预缓存（HTML 网络优先回退缓存，静态资源缓存优先，版本化清理旧缓存）；同时生成二级页 `guide.html`（选型建议、API 价格对比按固定汇率折 CNY、订阅对比、模型库、场景权重说明），Hero 与底部导航均有入口。包月订阅价单列 `data/subscriptions.json`（方案 A：5 家厂商 25 个个人套餐，人工按官方页核对），`guide.html` 新增「订阅对比」区；订阅额度单位（Credits / 积分 / AFP）与 API 按量计费互不换算，不参与排名。

## 目录

```
index.html                     由 build_site.py 生成的排名页面（11 条场景榜单 + 置信度说明，含 manifest/SW 注册）
main.html                      由 build_site.py 生成的站点导航主页：11 张板块图标卡 + 11 个场景直达 chips，各页 Hero / 归档索引有入口
sg/combo/ecommerce/picks/price/subs/models/weights/changelog.html  九个独立板块页（一页一个板块，main.html 卡片直达；hero 首位「← 返回板块导航」）
guide.html                     由 build_site.py 生成的使用指南二级页（选型建议 / API 价格对比 / 订阅对比 / 模型库 / 电商攻略 / 场景说明）
manifest.json                  PWA 清单
sw.js                          Service Worker（预缓存 main/guide/manifest/图标；HTML 网络优先回退缓存，静态资源缓存优先；版本化清理旧缓存）
icons/                         icon-v2.svg / icon-192-v2.png / icon-512-v2.png / icon-maskable-512-v2.png / apple-touch-icon-v2.png（180×180）/ favicon.ico + favicon-v2.ico（由 `scripts/make_icons.py` 生成）
assets/
  hero-city.jpg                夜城背景图（首页/归档快照 Hero 与归档索引背景；原图裁掉底部水印、425×694 / 87KB；sw.js 预缓存）
archive/                       YYYY-MM-DD.html 归档快照 + index.html 索引页（build 自动扫描生成）
robots.txt                     robots 规则（Allow / + Sitemap 绝对地址），build 时由 write_robots() 生成
sitemap.xml                    sitemap（index / main.html / guide.html / 9 个板块页 / archive/ / 各日期快照，15 条），build 时由 write_sitemap() 生成
data/
  models.json                  模型数据（37 个真实模型 / 8 家厂商：API 价格/上下文来自官方页；scores 中 cost 由价格派生、28 个匹配模型的 effect 由 LMArena / AA 对齐分派生（LMArena 26 + AA 兜底 2），其余四维初评，其中新增 25 个为 AI 初评待人工校准；benchmark_manual 人工补录 4 个模型 7 条，不驱动 effect）
  models.schema.json           模型数据契约（JSON Schema draft 2020-12）
  scenarios.json               全量场景（10 个使用场景 + cost）+ 权重覆盖 + policy
  rankings.json                ranking.py 产出（schema_version/updated_at + rankings[]）
  rankings.schema.json         榜单数据契约（JSON Schema draft 2020-12）
  sources.json                 抓取源清单（11 个源：8 个定价抓取源 + Gemini 模型文档 + LMArena benchmark + Artificial Analysis benchmark）
  sources.schema.json          抓取源清单契约（JSON Schema draft 2020-12）
  subscriptions.json           订阅套餐清单（5 家厂商 25 个个人套餐，人工按官方页核对；不参与 API 价格与排名）
  subscriptions.schema.json    订阅套餐清单契约（JSON Schema draft 2020-12）
  guides.json                  组合模型使用攻略（11 场景 × 7 类，AI 草稿待复核；成本为相对估算，含 cost_assumptions）
  guides.schema.json           攻略数据契约（JSON Schema draft 2020-12）
  scenario_guides.json         场景攻略（11 场景各一条，AI 草稿待复核；不参与排名与评分）
  scenario_guides.schema.json  场景攻略数据契约（JSON Schema draft 2020-12）
  changelog.json               变更日志（权重 / 模型 / 分数 / 数据源 四类）
  changelog.schema.json        变更日志契约（JSON Schema draft 2020-12）
scripts/
  ranking.py                   读 scenarios.json 全量场景复算综合分 → rankings.json；--verify 自洽校验
  build_site.py                校验 models/sources/subscriptions/guides/scenario_guides/changelog → ranking → 校验 rankings → 渲染 index / 归档 / guide.html / main.html / 9 个板块页 + sitemap.xml / robots.txt
  fetch_models.py              真实抓取：robots.txt → 限速/重试 → 解析 8 家定价页/文档 + LMArena / AA benchmark → 写回 models.json / sources.json
.github/workflows/weekly.yml   每周一 04:00 UTC（北京时间 12:00）触发
```

## 运行

```bash
pip install jsonschema                     # 本地需要（Actions 里自动装）
python scripts/ranking.py                  # 全量场景（11 条榜）
python scripts/ranking.py --only general   # 只生成指定场景（可空格/逗号分隔多个）
python scripts/ranking.py --only cost      # 只生成性价比场景
python scripts/ranking.py --verify         # 校验 rankings.json 自洽（weights_hash / weighted / total），不一致退出 1
python scripts/build_site.py               # 校验 → 排名 → 校验 → 渲染 index / 归档 / guide.html
python scripts/fetch_models.py             # 真实抓取 8 家官方定价页 → 更新 models.json / sources.json（本机需代理时加 HTTPS_PROXY=...；OpenAI/Anthropic 需可访问的网络出口）
```

## 场景清单（data/scenarios.json）

`rankings[]` 的顺序与 `scenarios.json` 的 `scenarios` 数组一致。表中权重为补齐 / 归一化后的最终权重，六列顺序固定为 **effect / cost / speed / stability / ecosystem / privacy**：

| 场景 id | 名称 | 最终权重（effect / cost / speed / stability / ecosystem / privacy） | 备注 |
| --- | --- | --- | --- |
| `general` | 综合 | 0.60 / 0.15 / 0.08 / 0.08 / 0.06 / 0.03 | 写全六维（原用默认 0.45/0.30） |
| `coding` | 编码 | 0.515 / 0.135 / 0.18 / 0.08 / 0.06 / 0.03 | 写全六维（原只写 3 维） |
| `writing` | 写作 | 0.59 / 0.11 / 0.08 / 0.10 / 0.08 / 0.04 | 写全六维 |
| `image` | 图像 | 0.64 / 0.12 / 0.10 / 0.07 / 0.05 / 0.02 | 写全六维 |
| `video` | 视频 | 0.64 / 0.14 / 0.09 / 0.06 / 0.04 / 0.03 | 写全六维 |
| `office` | 办公 | 0.475 / 0.125 / 0.10 / 0.15 / 0.12 / 0.03 | 写全六维 |
| `study` | 学习 | 0.55 / 0.15 / 0.06 / 0.10 / 0.08 / 0.06 | 写全六维 |
| `search` | 搜索 | 0.60 / 0.16 / 0.104 / 0.064 / 0.048 / 0.024 | 写全六维（原只写 3 维，补齐 1.25 → 归一化） |
| `agent` | 智能体 | 0.54 / 0.12 / 0.10 / 0.10 / 0.11 / 0.03 | 写全六维 |
| `multimodal` | 多模态 | 0.585 / 0.135 / 0.08 / 0.07 / 0.09 / 0.04 | 写全六维 |
| `cost` | 性价比 | 0.00 / 1.00 / 0.00 / 0.00 / 0.00 / 0.00 | 只看 cost 维度，写全六维 |

> 2026-12-28（路线 a）：上述 10 个使用场景的 `cost` 权重统一 ×0.5，减掉的份额并入 `effect`，其余四维不变；`cost` 榜保持纯 cost（`cost: 1.0`）未动。10 个场景同时改为显式写全六维（不再依赖默认权重补齐与 search 的归一化）；`DEFAULT_WEIGHTS` 保留为缺省兜底、当前无场景依赖它。

> 需求原话写「完整场景清单（10 个）」但列了 11 个名字：前 10 个是使用场景，`cost` 是性价比场景，一并放进 `scenarios.json`，共 11 条，全部由 `scenarios.json` 驱动生成，`ranking.py` 里没有任何硬编码的 cost 榜逻辑。

`data/scenarios.json` 顶层结构：`{ policy, scenarios[] }`。

- `scenarios[]` 每项：`id`（slug，必填，唯一）、`name`（必填）、`description`（可选）、`weights`（可选，可只写要覆盖的维度；不写或 `{}` 等于全用默认）
- `policy`：排除与降权配置，当前全空（`exclude.confidence=[]`）= 37 个模型全部上榜，详见下方「排除与降权（policy）」

## 评分与排名公式

六维维度：`effect`（效果）、`cost`（性价比）、`speed`（速度）、`stability`（稳定性）、`ecosystem`（生态）、`privacy`（隐私）。原始分 `raw[d]` ∈ [0, 100]，来自 `data/models.json` 的 `scores` 字段（六维必填）。其中 `cost` 不取文件里的人工值：`cost_method = price_index` 时由 `ranking.py` 的 `price_cost()` 按 API 价格公式派生，并回写 `scores.cost`（见「cost 维度口径说明」）；`effect` 若模型有 `benchmarks.lmarena`，由 `ranking.py` 的 `effective_effect()` 改用线性对齐后的 LMArena 分；缺 LMArena 但有 `benchmarks.aa_intelligence` 时改用对齐后的 AA 分兜底（不写回 `scores.effect`，见「benchmarks（LMArena / AA 证据与 effect 对齐）」）；其余四维为初评（未接实测基准；新增 5 家 25 个的 `effect/speed/stability/ecosystem` 为 AI 初评待人工校准，其中 28 个匹配模型 effect 已由 LMArena / AA 对齐覆盖）。

默认权重（`scripts/ranking.py` 的 `DEFAULT_WEIGHTS`）：

| 维度 d | effect | cost | speed | stability | ecosystem | privacy |
| --- | --- | --- | --- | --- | --- | --- |
| 默认权重 w[d] | 0.45 | 0.30 | 0.08 | 0.08 | 0.06 | 0.03 |

对每个场景、每个模型：

1. 加权分 `weighted[d] = round(raw[d] × w[d], 4)`（Decimal 计算，HALF_UP 四舍五入）
2. 基础总分 `base_total = round(Σ_d weighted[d], 1)`；若该模型命中降权系数 `f`，最终 `total = round(base_total × f, 1)`，未命中时 `f = 1` 即 `total = base_total`
3. 排名：按 `tie_breaker` 链逐级比较（见下），`rank` 从 1 连续编号
4. `computed_at`：本次计算时刻（北京时间 ISO 8601，同一次生成所有榜单共用）

### 权重补齐与归一化规则

1. 取默认权重，用场景 `weights` 里写出的维度覆盖对应项，**未写的维度沿用默认权重**（当前 11 个场景均显式写全六维，不再依赖默认权重）。
2. 校验：未知维度、负权重、六维合计 ≤ 0 直接报错、退出 1、不写文件。
3. 合并后用 Decimal 求六维合计 `S`：
   - `|S − 1| ≤ 1e-6`：直接使用，不写日志；
   - `|S − 1| > 1e-6`：每一项除以 `S` 做比例归一化，结果量化到 9 位小数（HALF_UP），并向 stderr 写日志：`[ranking] WARNING 场景 search 权重合计=1.25，与 1 相差超过 1e-6，已按比例归一化`。
4. 归一化后再断言 `sum(weights) == 1`（容差 1e-6），仍不满足则报错退出 1。
5. `weights_hash` 基于**补齐/归一化之后**的最终权重计算。

注意：`cost` 场景必须把六维写全（`cost: 1.0`，其余 `0.0`）。如果只写 `{"cost": 1.0}`，其余五维会被默认权重补齐，合计 1.45 再归一化后 `cost` 只剩约 0.69，不再是纯性价比榜。

例（`search`，历史写法，现已直接写归一化后的数值）：写 `{effect: 0.55, cost: 0.40, speed: 0.13}`，补齐默认的 stability 0.08 / ecosystem 0.06 / privacy 0.03，合计 1.25 → 各项 ÷ 1.25 → `0.44 / 0.32 / 0.104 / 0.064 / 0.048 / 0.024`；2026-12-28 cost 减半后为 `0.60 / 0.16 / 0.104 / 0.064 / 0.048 / 0.024`。

### tie_breaker 规则

`tie_breaker` 是并列时的排序键链，按顺序逐级比较，前一级分出胜负即停止。当前固定为：

```json
["total:desc", "cost:desc", "effect:desc", "id:asc"]
```

- 先比 `total` 降序；相同则比 `cost` **原始分** 降序；再相同比 `effect` 原始分降序；最后按模型 `id` 字典序升序。
- 规则格式 `字段:方向`：字段可以是 `total`、`id` 或任一维度名（`effect` / `cost` / `speed` / `stability` / `ecosystem` / `privacy`，取该维度的 `raw` 原始分）；方向只能是 `asc` 或 `desc`。
- 实现：`ranking.py` 的 `sort_rows()` 从链尾往链头逐轮做稳定排序，等价于多关键字排序；非法规则（未知字段、缺方向、方向拼错）抛 `ValueError`。
- 适用范围：每一条榜单（含 `cost` 场景）都用同一条链。`cost` 场景 `total` 就等于 `cost` 原始分，实际较量为 `cost` 降序 → `effect` 降序 → `id` 升序。
- 每条榜单自带同名的 `tie_breaker` 字段（schema 约束为 `^(total|effect|cost|speed|stability|ecosystem|privacy|id):(asc|desc)$` 的非空去重数组）。改动并列规则时必须同步递增 `ALGORITHM_VERSION`。

### cost 维度口径说明

- **当前口径：`cost_method = "price_index"`（0.4.0 起）**——`cost` 原始分由 API 价格公式派生，不再人工打分。公式在 `scripts/ranking.py` 的 `price_cost()`：
  - 混合价 `p = 输入价 + 3 × 输出价`（`COST_OUTPUT_MULTIPLIER = 3`，假设输出 token 约为输入的 3 倍；`pricing` 单位已是「每百万 tokens」），`currency = USD` 时按固定汇率 `FX_USD_CNY = 7.2` 折人民币，`CNY` 不折。
  - `cost = 100 × (ln(500) − ln(p)) / (ln(500) − ln(2))`（`COST_PRICE_MIN_CNY = 2.0`、`COST_PRICE_MAX_CNY = 500.0`），HALF_UP 保留 1 位小数并截断在 `[0, 100]`：混合价 ≤2 元 → 100 分、≥500 元 → 0 分，中间区间对数等距（p 每翻一倍降约 11.56 分：`100 × ln2 / (ln500 − ln2)`）。
  - 与旧锚点公式（`1.3.0`：`100 − 12 × log2(p / 25)`）的差异：旧公式在 `p ≤ 25` 全部触顶 100，导致 9 个模型并列性价比 100；新公式改用固定上下界 P_MIN=2 / P_MAX=500 做对数归一化，只有 `p ≤ 2` 才触顶，不再截断堆叠。代价是高端段被压到接近 0（如 `gpt-6.3-astra` 混合价 921.6 元 → 0.0 分），中低价段区分度明显提升。旧常量 `COST_PRICE_ANCHOR_CNY` / `COST_POINTS_PER_DOUBLING` 已删除，代码里只保留一套公式。
  - 缺输入价或输出价（任一项为 `null`）直接报错退出 1，不估算、不沿用旧值。
- `ranking.py` 每次 `generate()` 先用 `price_cost()` 重算 `scores.cost` 并**写回 `data/models.json`**（其余五维不动；值有变化才写文件并刷新 `models.json` 的 `updated_at`），保证榜单里的 `raw.cost`、模型库展示的 `scores.cost`、公式三者一致。`build_site.py` 在 `ranking.generate()` 之后会重读一次 `models.json`。
- 每条榜单都用 `cost_method: "price_index"` 标注口径；性价比榜（`scenario = "cost"`）同样带此字段。
- 性价比榜 = `scenarios.json` 里的 `cost` 场景，`weights = {cost: 1.0, 其余 0.0}`，由 `scenarios.json` 驱动生成，`ranking.py` 不硬编码；排序仍是 `tie_breaker` 链（`total` 即 `cost` 分）。
- 历史口径 `manual_score`（人工打分，取 `models.json` 的 `scores.cost`）保留在 schema 枚举里以便追溯旧归档；改公式常量（混合比、P_MIN / P_MAX、汇率）同样算口径变更，需递增 `ALGORITHM_VERSION`（`cost_method` 枚举不变时 rankings `schema_version` 不递增）。

### privacy 维度评分口径（2026-12-28 定）

`privacy` 仍为人工评分，但不再拍脑袋，按三项可核查条款打分（各厂商同一口径，写死在 `models.json` 的 `scores.privacy`，`fetch_models.py` 不碰）：

| 项 | 满分 | 判分 |
| --- | --- | --- |
| 训练用途（API 输入输出是否用于训练/改进） | 40 | 条款明确「付费层不用于改进产品」= 40；条款写明用于训练/优化模型 = 0；未明确 = 10 |
| 存储地可预期性 | 30 | 明示境内存储 = 30；可选区域 = 30；仅声明「存于服务商设施所在任意国家」= 10 |
| 合规与合同 | 30 | 公开 DPA / SOC2 / ISO 等可签 = 30；仅适用本地个人信息保护法、未见公开 DPA = 15 |

当前结果与依据（页面抓取日期 2026-12-28）：

- **Google（Gemini API）80 = 40 + 10 + 30**：Gemini API 条款 Paid Services 明示「不会用你的 prompts 或 responses 改进产品」、按 Data Processing Addendum 处理（https://ai.google.dev/gemini-api/terms）；同一页写明月度用量日志为防违规有限期留存，且「可能存储于 Google 或其代理有设施的任意国家」，故存储地 10。
- **DeepSeek 45 = 0 + 30 + 15**：隐私政策写明为「train and improve our technology, such as our machine learning models and algorithms」使用个人数据，且「collect, process and store your Personal Data in People's Republic of China」（https://cdn.deepseek.com/policies/en-US/deepseek-privacy-policy.html）。
- **月之暗面 Kimi 45 = 0 + 30 + 15**：Kimi 开放平台隐私政策写明对话信息「有助于我们优化模型」，并「将您的个人信息存储于中华人民共和国境内」（https://platform.moonshot.cn/docs/agreement/userprivacy）。
- **OpenAI 100 = 40 + 30 + 30**：API 平台默认不使用组织数据（输入与输出）训练或改进模型（https://openai.com/business-data/）→ 40；同页写明 API 客户可通过受支持的 API 端点明确选择在美国或欧洲处理数据 → 30；公开 DPA、SOC 2 Type 2、ISO 27001/27017/27018/27701/42001（https://openai.com/zh-Hans-CN/security-and-privacy/）→ 30。
- **Anthropic 100 = 40 + 30 + 30**：Commercial Terms B 节「Anthropic may not train models on Customer Content」（https://www.anthropic.com/legal/commercial-terms）→ 40；隐私中心明示「数据存储在美国」，流量可路由至美国/欧洲/亚洲/澳洲指定国家（https://privacy.claude.com/zh-CN/articles/7996890）→ 30；Trust Center 公开 SOC 2 Type 2、ISO 27001/27018/27701/42001、HIPAA，DPA 自动并入商业条款（https://trust.anthropic.com/）→ 30。
- **阿里云百炼 100 = 40 + 30 + 30**：「绝不会将您的数据用于模型训练」（https://intl.aliyun.com/help/zh/model-studio/privacy-notice）；数据留存政策 5.2「未经您的授权，不会将您的业务数据（包括输入、输出及文件）用于训练微调或改进任何基础模型」（https://intl.aliyun.com/help/zh/model-studio/data-retention-policy）→ 40；百炼分地域开通、客户可选择新加坡/北京等区域且数据保存在所选地域（同留存政策 2.2 与 FAQ）→ 30；SOC 2 无保留意见、ISO 42001 等（privacy-notice）→ 30。
- **火山引擎 100 = 40 + 30 + 30**：《豆包大模型服务协议》4.1「除非您单独同意，本服务将不使用您提交给服务或使用服务输出的内容训练、重新训练或改进基础模型」（https://docs.volcengine.com/docs/ark/doubao-model-service-agreement），方舟平台专用条款 3.7.7 同口径 → 40；隐私政策三、1 中国大陆服务「存储于中华人民共和国大陆地区」、非大陆地区可选服务区域（https://docs.volcengine.com/docs/legal-agreements/volcano-engines-privacy-policy）→ 30；官网合规页列 ISO 27001/27701/27017/27018、ISO 42001、SOC 1/2/3、等保三级（https://www.volcengine.com/product/trust/compliance）→ 30。
- **智谱 85 = 40 + 30 + 15**：隐私政策「未经您的单独同意，大模型开放平台原则上不会将您的数据用于模型训练或优化」（https://docs.bigmodel.cn/cn/terms/privacy-policy）→ 40；同页「在中国境内运营中收集和产生的个人信息存储在中国境内」→ 30；未见公开 DPA/SOC2/ISO 可签页面（第三方 ESG 报道提及 ISO 27001/27701/42001，官方文档站未核实），合规按 15。

注意：三项判分依据是公开条款的定性表述，条款更新后需人工复评（`notes` 会被 `fetch_models.py` 覆盖，所以依据写在本节，不写进 `models.json`）；免费层/未绑定计费的 AI Studio 属于 Unpaid Services，Google 会用于改进产品并可能人工审核，不适用上面的 40 分。按本口径 4 家（OpenAI / Anthropic / 阿里云 / 火山引擎）同为 100 分，`privacy` 维度区分度有限（22 个模型并列 100、智谱 3 个 85），后续可再细化档位。

### effect / stability 校准依据（2026-12-28 B 步）

> 2026-12-28 更新：自 `ALGORITHM_VERSION` 1.5.0 起，本节标定的 AI 初评 `effect` 只用于未匹配 benchmark 的 9 个模型；匹配 LMArena 的 26 个模型用对齐后的 LMArena 分，缺 LMArena 但匹配 AA 的 2 个（qwen4-max、glm-5.4）自 1.6.0 起用对齐后的 AA 分（见「benchmarks（LMArena / AA 证据与 effect 对齐）」），`models.json` 仍保留本节的初评值。

- 原则：按模型定位（旗舰 / 中档 / 轻量）与公开档位打分，**不做「为解耦而打散」**，接受「旗舰贵、轻量便宜」的现实；只改 25 个新增模型的 `effect` 与 `stability`，`speed` / `ecosystem` / `privacy` 与 12 个既有模型分数不动；校准后仍为 AI 初评（`notes` 尾句保留，`confidence=medium`、`status=pending`）。
- `effect` 档位：旗舰 90–95 / 中档 82–88 / 轻量 70–82（与既有 12 个模型尺度对齐：Gemini Carbon 97 仍最高）；同档内按产品定位与代际微调。
- `stability` 拉宽到 77–90：按「厂商成熟度 + 发布时长 + 冗余设施」分档——OpenAI / Anthropic 最新旗舰 89–90、上代旗舰 88–90；阿里云旗舰 88、Plus 81–85、Flash 79–84；火山与智谱整体低一档（84 / 83 封顶）；轻量档与最年轻的 FlashX 最低（77–83）。
- 结果：`effect` 73–95（mean 83.8，σ 5.96），`stability` 77–90（mean 84.0，σ 3.70），`effect` 与输入价相关系数 **+0.77**（旗舰贵且效果高，属预期方向）。

| 模型 | 档位 | effect 旧→新 | stability 旧→新 | 依据 |
|---|---|---|---|---|
| Claude Opus 5.6 | 旗舰 | 96→95 | 85→89 | Opus 系顶配，最新小版本；Anthropic 成熟 API |
| GPT-6.3 Astra | 旗舰 | 96→94 | 85→89 | OpenAI 顶配（1.05M 上下文），价格最高档 |
| Claude Opus 5.5 | 旗舰 | 95→93 | 85→90 | 上代 Opus，发布更久、稳定性略高于 5.6 |
| Qwen4 Max | 旗舰 | 95→92 | 84→88 | 阿里云旗舰，生态与工具链完善 |
| GLM-5.4 | 旗舰 | 91→90 | 83→83 | 智谱旗舰，生态 79 偏弱，效果贴旗舰下沿 |
| Claude Sonnet 5.6 | 中档 | 93→88 | 84→87 | Sonnet 中档主力最新版 |
| GPT-6.2 Sol | 中档 | 92→87 | 85→88 | OpenAI 中档（230 元混合价），上代旗舰下放 |
| Qwen3.8 Max | 中档 | 93→86 | 83→86 | 阿里 Max 中档，低于 Qwen4 Max 一档 |
| Claude Sonnet 5.5 | 中档 | 92→86 | 84→88 | 上代 Sonnet，稳定性略高于 5.6 |
| GPT-6.1 Terra | 中档 | 89→85 | 84→87 | OpenAI 中档偏下，速度 84 更快 |
| Doubao-Seed-2.0 Pro | 中档 | 92→85 | 84→84 | 火山旗舰（生态 81 偏弱），稳定 84 封顶 |
| Claude Sonnet 5 | 中档 | 90→84 | 83→87 | 更早的 Sonnet 代际 |
| Qwen3.7 Plus | 中档 | 90→84 | 83→85 | 阿里 Plus 主力 |
| Qwen3.6 Plus | 中档 | 88→83 | 81→82 | 上代 Plus，稳定性低于 3.7 |
| Qwen Max | 中档 | 86→83 | 80→82 | 旧代 Max（上下文 32K），效果中档下沿 |
| Qwen Plus | 中档 | 86→82 | 80→81 | Plus 基准线，混合价 28.8 元 |
| Claude Haiku 5.5 | 轻量 | 84→82 | 82→82 | Haiku 轻量顶格（82 为轻量上限） |
| Qwen3.8 Flash | 轻量 | 87→80 | 82→84 | 阿里 Flash 最新版，稳定性接近 Plus |
| GPT-6 Luna | 轻量 | 84→79 | 83→83 | OpenAI 轻量档 |
| GLM-5.3-FlashX | 轻量 | 86→78 | 82→78 | 智谱高速档，发布最新、稳定性最低档 |
| GLM-5.3-Flash | 轻量 | 85→77 | 82→77 | 智谱轻量，生态 78 偏弱 |
| Qwen3.7 Flash | 轻量 | 84→77 | 81→81 | 阿里上代 Flash |
| Doubao-Seed-2.0 Lite | 轻量 | 86→76 | 83→81 | 火山轻量，生态 80 |
| Qwen Flash | 轻量 | 81→75 | 80→79 | 阿里最老代 Flash |
| Doubao-Seed-2.0 Mini | 轻量 | 80→73 | 82→79 | 火山 mini，最低价档（混合价 6.2 元） |

### 算法与可复现性字段

每条榜单（`rankings[]` 每项）自带以下字段，保证单条快照可独立自证：

- `algorithm_version`：算法版本，`scripts/ranking.py` 的 `ALGORITHM_VERSION`（当前 `1.6.0`）。加分、取整、并列、权重归一化、排除/降权、cost 与 effect 口径有任何变化时递增（`1.1.0`：并列改为 `tie_breaker` 链；`1.2.0`：权重改为补齐后归一化、`cost` 场景化、policy 默认不排除并支持降权；`1.3.0`：cost 改为 `price_index` 价格公式派生；`1.4.0`：cost 公式由锚点减分改为 log 归一化 P_MIN=2 / P_MAX=500；`1.5.0`：effect 对匹配 LMArena 的 26 个模型改用线性对齐后的 benchmark 分；`1.6.0`：缺 LMArena 但匹配 AA 的 2 个模型用 AA 对齐分兜底 effect，合计 28/37，剩余 9 个沿用初评）。
- `weights_hash`：权重指纹 `sha256:<hex>`，只取决于**最终六维权重**（补齐/归一化后）数值本身，与场景名、模型、时间无关。算法：

  1. 取该榜完整六维权重对象（缺失维度按 0 补），键按字典序、紧凑 JSON（无空格）、ASCII 输出
  2. 对 UTF-8 字节取 SHA-256，加前缀 `sha256:`
  3. 例（general 原默认权重）待哈希串为 `{"cost":0.3,"ecosystem":0.06,"effect":0.45,"privacy":0.03,"speed":0.08,"stability":0.08}` → 旧 `sha256:39f446e0f3ae72004b1933c43e0788721006f6ab002df2fcc61870dcd66ab5f7`；2026-12-28 cost 减半后为 `{"cost":0.15,"ecosystem":0.06,"effect":0.6,"privacy":0.03,"speed":0.08,"stability":0.08}` → `sha256:dced374efd77752da589892bf8c0754e8f3c6a81261c44513235ae57a8388110`（当前 `rankings.json` general 榜实际值，见 `data/rankings.json`）

  核对：`python -c "import hashlib,json;w=json.load(open('data/rankings.json',encoding='utf-8'))['rankings'][0]['weights'];print('sha256:'+hashlib.sha256(json.dumps(w,sort_keys=True,separators=(',',':')).encode()).hexdigest())"`

- `tie_breaker`：并列排序键链，当前 `["total:desc","cost:desc","effect:desc","id:asc"]`（见上方「tie_breaker 规则」）
- `dimension_scale`：分值标尺，固定 `"0-100"`，表示 `raw`、`weighted`、`total` 都落在 0–100
- `cost_method`：`cost` 维原始分口径，当前 `"price_index"`（见上方「cost 维度口径说明」；历史归档可能为 `"manual_score"`）

### 自洽校验（--verify）

`python scripts/ranking.py --verify` 只读 `data/rankings.json`，不读 `scenarios.json` / `models.json`，不做任何写操作：

1. 每条榜单：`weights_hash` 必须等于 `weights_hash(weights)`（按同一套规范化算法复算）；
2. 每个 `scores.<id>`：`raw` 六维必须是 0-100 的数字，`downweight`（缺省按 1）必须在 `(0, 1]`；`weighted[d]` 必须等于 `round(raw[d] × weights[d], 4)`；`total` 必须等于 `round(round(Σ weighted, 1) × downweight, 1)`；
3. 任何一项不一致：逐条列出 `场景 / 模型: 字段不一致（记录值，复算值）` 到 stderr，退出 1；全部一致：打印榜单数与计分条数，退出 0。`--verify` 不能与 `--only` 同时使用。

用途：`build_site.py` 每次都会从 `models.json` + `scenarios.json` 重算并覆盖 `rankings.json`，所以直接手改已提交的 `rankings.json`（改 `total`、`weights`、`weights_hash`、`raw`、`weighted` 等）而没同步改对应字段时，光靠 build 会被静默覆盖、CI 反而通过。`.github/workflows/weekly.yml` 在 `Build site` 的**前一步**执行 `python scripts/ranking.py --verify`，这类不一致会直接拦住 CI。

范围说明：`--verify` 是自洽性校验（`weights_hash` 与 `weights` 对得上、计分能从 `raw × weights` 复算），不是防篡改签名；它只读 `rankings.json`，不校验 `raw.cost` / `raw.effect` 是否等于重算值（分别由 `price_cost()` 与 LMArena / AA 对齐在每次 build 的 `generate()` 里重算覆盖），也不检查 `rank` 顺序、`excluded`、`model_sources` 是否与 `models.json` / `scenarios.json` 一致，这些由 `build_site.py` 完整重算保证。这是有意取舍（价格公式与对齐常量改动频繁，且 `sync_cost_scores()` 已在每次 `generate()` 时回写 `models.json`），通过时 `--verify` 会多打印一行 `verify 范围：只读 rankings.json，不复算 raw.cost / raw.effect（price_index 与 LMArena / AA 对齐 effect 在 generate 时重算覆盖）`。

### 排除与降权（policy）

`scenarios.json` 顶层 `policy` 控制是否把部分模型排除出榜或降权。**当前配置（2026-12-28 恢复全量上榜）**：

```json
"policy": {
  "exclude": { "status": [], "confidence": [] },
  "downweight": { "status": {}, "confidence": {} }
}
```

- **当前效果**：`exclude.confidence=[]`，37 个模型全部上榜，每条榜 37 条计分、`excluded` 为 0 条；11 条榜的榜单 `confidence` 均为 `medium`（37 个模型全为 `medium`）。
- **历史**：2026-12-28 曾短暂设为 `["low"]` 临时排除 25 个低置信占位模型（当时每条榜 12 个模型）。25 个模型补完 `context_window`、`privacy`、四维初评并升 `confidence=medium` 后已恢复 `[]`；「方案 1」的排除机制仍保留，需要时改回即可。

- **排除**：`exclude.status` 写 `verified` / `pending`，`exclude.confidence` 写 `high` / `medium` / `low`。模型命中任一条件即不进任何榜：不参与 `scores`/`rank`、不计入榜单的 `model_sources` 与 `confidence`，并在每条榜单自带的 `excluded` 数组里记一条 `{id, reason, status}`。`reason` 如 `"confidence=low"`、`"status=pending"`，同时命中多项写作 `"status=pending, confidence=low"`；`status` 取模型自身状态。
- **降权**：`downweight.status` / `downweight.confidence` 是「取值 → 系数」映射，系数范围 `(0, 1]`（>1、≤0、非数字都报错退出 1）。命中条件的模型把**总分**乘系数：`total = round(round(Σ weighted, 1) × 系数, 1)`，`raw`/`weighted` 保持原值；同时命中 status 与 confidence 时系数相乘。被降权且系数 < 1 时，该模型 `scores` 条目会多一个 `downweight` 字段（等于该系数）；系数 = 1 时不出该字段。
- 当前模型置信度分布：37 个均为 `medium`（价格来自官方页、`cost` 由公式派生；原 3 家 12 个的五维为人工初评，新增 5 家 25 个的 `context_window` 来自官方模型文档、`privacy` 按公开条款打分、`effect/speed/stability/ecosystem` 为 AI 初评待人工校准）；`status` 37 个均为 `pending`。榜单级 `confidence` 取未排除模型最低档，故 11 条榜均为 `medium`，括号显示「不含低置信模型」。榜单 JSON 里不保留单模型 confidence 字段，单模型置信度看 `data/models.json` 的 `confidence`（页面上模型卡片会直接显示）。
- 若全部模型都被排除，`ranking.py` 报错退出 1、不写文件。

配置示例（需要时改 `scenarios.json` 即可；当前配置为空配置）：

```jsonc
// 排除 confidence=low 的模型
"policy": { "exclude": { "status": [], "confidence": ["low"] }, "downweight": { "status": {}, "confidence": {} } }
// status=pending 的总分 ×0.9
"policy": { "exclude": { "status": [], "confidence": [] }, "downweight": { "status": { "pending": 0.9 }, "confidence": {} } }
```

> 例（general 场景，DeepSeek-V4；数值为历史示意，cost 现由价格公式派生，见「cost 维度口径说明」；权重为 cost 减半后的现行值）：
> total = 91×0.60 + 95×0.15 + 74×0.08 + 82×0.08 + 80×0.06 + 70×0.03
> 　　 = 54.6 + 14.25 + 5.92 + 6.56 + 4.8 + 2.1 = 88.23 → **88.2**

## data/rankings.json 结构

```json
{
  "schema_version": "0.4.0",
  "updated_at": "2026-12-28T10:48:00+08:00",
  "rankings": [
    {
      "scenario": "general",
      "name": "综合",
      "weights": { "effect": 0.6, "cost": 0.15, "speed": 0.08, "stability": 0.08, "ecosystem": 0.06, "privacy": 0.03 },
      "weights_hash": "sha256:dced374efd77752da589892bf8c0754e8f3c6a81261c44513235ae57a8388110",
      "algorithm_version": "1.6.0",
      "tie_breaker": ["total:desc", "cost:desc", "effect:desc", "id:asc"],
      "dimension_scale": "0-100",
      "cost_method": "price_index",
      "computed_at": "2026-12-28T10:48:00+08:00",
      "sources": ["data/models.json", "data/scenarios.json"],
      "model_sources": [
        "https://example.com/mock/openai-gpt-5-2/pricing",
        "https://example.com/mock/deepseek-v4/pricing",
        "https://example.com/mock/kimi-k2-5/membership"
      ],
      "confidence": "medium",
      "excluded": [],
      "scores": {
        "deepseek-v4": {
          "raw": { "effect": 91, "cost": 95, "speed": 74, "stability": 82, "ecosystem": 80, "privacy": 70 },
          "weighted": { "effect": 54.6, "cost": 14.25, "speed": 5.92, "stability": 6.56, "ecosystem": 4.8, "privacy": 2.1 },
          "total": 88.2
        }
      },
      "rank": { "deepseek-v4": 1, "openai-gpt-5-2": 2, "moonshot-kimi-k2-5": 3 }
    }
  ]
}
```

（示例 `scores.deepseek-v4` 为 1.4.0 时代示意，`effect` 为初评 91；1.5.0 起有 `benchmarks.lmarena` 的模型 `raw.effect` 改用对齐后的 benchmark 分，1.6.0 起缺 LMArena 但有 `benchmarks.aa_intelligence` 的模型改用 AA 对齐分兜底；例如 `general` 榜首 `glm-5.3-flash`：`scores.effect=77`、`benchmarks.lmarena=58.8` → `raw.effect=88.5`、`total=84.3`；`qwen4-max` 无 LMArena、`benchmarks.aa_intelligence=39.4` → `raw.effect=85.4`。）

顶层只有 `{ schema_version, updated_at, rankings }` 三个必填键（原顶层 `cost_board` 与顶层 `excluded` 已移除：cost 作为 scenarios 里的场景进 `rankings[]`，excluded 改为每条榜单自带）。

- `schema_version`：`rankings.json` 数据契约版本（semver，当前 `0.4.0`，`ranking.py` 的 `RANKINGS_SCHEMA_VERSION`）；与 `models.json` 的 `schema_version` 各自独立演进
- `updated_at`：整份榜单数据的生成时间（北京时间 ISO 8601，带时区），与本次生成所有榜单的 `computed_at` 相同
- `rankings[]`：11 条，顺序与 `scenarios.json` 一致（`general`、`coding`、`writing`、`image`、`video`、`office`、`study`、`search`、`agent`、`multimodal`、`cost`）；每条 15 个必填字段
- `weights`：最终完整六维权重（补齐 + 必要时归一化后），六项之和为 1；`cost` 场景固定 `cost: 1.0` 其余 `0.0`（schema 用 `if/then` 强制）
- `weights_hash` / `algorithm_version` / `tie_breaker` / `dimension_scale` / `cost_method`：每条榜单自带（见上方「算法与可复现性字段」），权重不同则 hash 不同
- `sources`：输入文件路径（溯源到具体网页看 `model_sources`）
- `model_sources`：未排除模型在 `data/models.json` 里 `sources[].url` 的并集，去重、保持出现顺序；空数组表示没有来源链接
- `confidence`：榜单整体置信度 `high` | `medium` | `low`，取未排除模型 `confidence` 的**最低档**（当前 37 个模型全为 `medium`，11 条榜均为 `medium`）
- `excluded`：被 policy 排除、未进入该榜的模型数组，每项 `{ id, reason, status }`；当前 `exclude.confidence=[]`，各榜 `excluded` 均为空数组（每条榜 37 条计分）
- `scores` 键按名次顺序排列；每个模型含 `raw` 原始分、`weighted` 加权分、`total` 总分，若命中降权且系数 <1 还含 `downweight` 系数
- `rank`：模型 id → 名次（从 1 连续编号），键顺序与 `scores` 相同

完整定义见 `data/rankings.schema.json`（`additionalProperties: false`；顶层 `schema_version` + `updated_at` + `rankings` 均必填，`schema_version` 为 semver，`updated_at` 为带时区 ISO 8601；`rankings[]` 每条 15 个字段全部必填：`weights` 六维齐全且 0-1，`scores.<id>` 含 `raw`/`weighted`/`total` 均 0-100、可选 `downweight` ∈ (0,1]，`rank.<id>` 为 ≥1 整数，`weights_hash` 匹配 `^sha256:[0-9a-f]{64}$`，`algorithm_version` 为 semver，`tie_breaker` 非空去重且每项匹配 `^(total|effect|cost|speed|stability|ecosystem|privacy|id):(asc|desc)$`，`dimension_scale` 固定 `"0-100"`，`cost_method` 为 `manual_score` 或 `price_index`（当前 `price_index`），`computed_at` 为带时区 ISO 8601，`scenario` 与模型 id 均为 slug，`model_sources` 为去重 http(s) URL 数组，`confidence` 为 high/medium/low，`excluded[]` 每项 `id` 为 slug、`reason` 非空、`status` 为 verified/pending；`scenario = "cost"` 时 `weights` 必须恰为 `cost:1` 其余 `0`）。

schema 表达不了、由 `ranking.py` 保证的一致性：

- `updated_at` 等于本次生成所有榜单的 `computed_at`；`schema_version` 等于 `RANKINGS_SCHEMA_VERSION`（当前 `0.4.0`）
- `weights` 是补齐后（必要时归一化）的六维权重，之和 = 1（容差 1e-6）
- `weights_hash` 与 `weights` 实际匹配（可用 `ranking.py --verify` 独立校验）
- `weighted[d] = round(raw[d] × w[d], 4)`、`total = round(round(Σ weighted, 1) × downweight, 1)` 可由 `raw` 与 `weights` 复算（可用 `ranking.py --verify` 独立校验）
- `rank` 键集合与 `scores` 相同，名次从 1 连续编号，且严格按 `tie_breaker` 链排序：`total` 降序 → `cost` 原始分降序 → `effect` 原始分降序 → `id` 升序
- `total = round(round(Σ weighted, 1) × downweight, 1)`，`downweight` 缺省为 1；`weighted[d] = round(raw[d] × w[d], 4)`；`downweight` 仅在系数 <1 时出现，且等于 policy 中命中系数的乘积
- `scores` 键顺序即名次顺序
- `tie_breaker` / `dimension_scale` / `cost_method` 等于 `ranking.py` 中的常量 `TIE_BREAKER` / `DIMENSION_SCALE` / `COST_METHOD`
- `model_sources` 等于未排除模型 `sources[].url` 去重并集；`confidence` 等于未排除模型 `confidence` 的最低档
- `excluded` 恰为按 policy 应排除的模型（`reason` 由命中的 `status=` / `confidence=` 条件组成，`status` 取自模型）；其余模型全部出现在每条榜的 `scores`/`rank` 中
- `rankings` 的场景集合与顺序等于 `scenarios.json` 的 `scenarios`（`--only` 时为其子集）
- `cost` 场景的权重来自 `scenarios.json` 中 `id = "cost"` 的条目，`ranking.py` 不硬编码

## data/models.json 字段契约

完整定义见 `data/models.schema.json`（`schema_version` 现为 `0.3.0`；`additionalProperties: false`，多写未声明字段会校验失败）。

`schema_version` 是数据契约版本，与 schema 文件演进独立：`models.schema.json` 补充约束（例如 `benchmarks` 值限定 0-100、`sources[]` 增加可选的 `type` / `fetched_at` / `confidence`）但数据结构不变时，数据里的 `schema_version` 可以继续沿用；只有数据结构发生不兼容变化时才递增（`0.3.0`：`scores.cost` 改为由 ranking 的 `price_index` 派生并回写，字段本身不变）。`rankings.json` 的 `schema_version` 同理，两者各自独立演进。

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | string | 唯一 slug，`^[a-z0-9]+([.-][a-z0-9]+)*$`（允许 `.` 保留官方模型 id，如 `kimi-k3.2-flash`） |
| `name` / `vendor` | string | 模型名 / 厂商 |
| `country` | string | ISO 3166-1 alpha-2，`CN` 为国内，其余为国外 |
| `type` | `api` \| `subscription` \| `both` | 计费形态；schema 用 if/then 约束 `pricing` 对应部分必须存在、其余为 `null` |
| `pricing.api.input_per_mtok` / `output_per_mtok` | number \| null | 每百万 tokens 输入/输出价，≥0 |
| `pricing.subscription.monthly` | number \| null | 订阅月费 |
| `currency` | string | ISO 4217，作用于该模型 pricing 内全部金额（USD/CNY…） |
| `context_window` | integer \| null | 上下文窗口（tokens） |
| `scores` | object | 六维原始分 0-100，六维全部必填：`effect` `cost` `speed` `stability` `ecosystem` `privacy`。`cost` 由 ranking 按价格公式回写，其余五维初评（`privacy` 按「privacy 维度评分口径」；新增 5 家 25 个的 `effect/speed/stability/ecosystem` 为 AI 初评，待人工校准）。`models.json` 的 `scores.effect` 保留 AI 初评；有 `benchmarks.lmarena` 的模型由 ranking 用对齐后的 LMArena 分替代，缺 LMArena 但有 `benchmarks.aa_intelligence` 的模型用 AA 对齐分兜底（`effective_effect()`，见「benchmarks（LMArena / AA 证据与 effect 对齐）」），派生值只进 `rankings.json`、不写回 |
| `benchmarks` | object | `{基准名: 分数\|null}`，分数范围 **0-100**（schema 有 minimum/maximum），可为空对象 `{}`。当前有 `lmarena`（LMArena text 主榜 Elo 按 `(elo−1000)/8` 归一到 0-100，26/37）与 `aa_intelligence`（Artificial Analysis Intelligence Index 原值 0-100，1 位小数，17/37），见「benchmarks（LMArena / AA 证据与 effect 对齐）」；未匹配模型保持 `{}` |
| `benchmark_manual` | array（可选） | 人工补录的 benchmark 证据，每条 = 一个 benchmark × 一个来源（同一 benchmark 多来源即多条）：`{benchmark, score, source, url, fetched_at, source_type, vendor_self_reported, scope, confidence}`，9 个字段全部必填；`source_type` ∈ `official` / `third_party` / `aggregator`。只作证据展示，不写 `benchmarks`、不驱动 effect、不改 `confidence` / `status`；无数据时省略该键，见「benchmark_manual（补 9 个模型）」 |
| `sources` | array | `[{url, title?, type?, fetched_at?, confidence?}]`：`url` 必填且为 http(s)；`title`、`type`、`fetched_at`、`confidence` 可选 |
| `fetched_at` | date-time \| null | 抓取时间，ISO 8601 带时区 |
| `confidence` | `high` \| `medium` \| `low` | 整体数据置信度（覆盖价格/上下文 + 六维评分依据）：`high` = 关键字段来自官方页且六维评分有实测基准；`medium` = 价格/上下文来自官方页、speed/stability/ecosystem/privacy 为初评未接实测基准（effect 有 LMArena / AA 时已对齐）；`low` = 评分为占位值或来源不可核/字段缺失。当前 37 个模型全为 `medium`（28 个有 LMArena / AA benchmark，但只覆盖 effect 一维，其余五维与剩余 9 个模型仍为初评，未达 high 门槛；`status` 仍为 `pending`） |
| `status` | `verified` \| `pending` | `pending` = 存在待核实字段（四维评分待人工校准，或 9/37 的 `benchmarks` 为空——其中 4 个有 `benchmark_manual` 证据、5 个无任何 benchmark，对应「待核实」）；`verified` = 关键字段均已人工核实。当前 37 个模型均为 `pending` |
| `notes` | string（可选） | 备注 |

`sources[]` 每项的可选字段：`type` ∈ `official` / `pricing` / `docs` / `benchmark` / `news` / `other`；`fetched_at` 为 ISO 8601 带时区或 `null`；`confidence` ∈ `high` / `medium` / `low`（均可不写）。

顶层结构：`{ schema_version, updated_at, models[] }`。

已知取舍：`currency` 是模型级单一币种；以后若同一模型 API 与订阅币种不同，需要把 `currency` 下移到 `pricing` 各分支（改 schema 的版本号即可）。

## data/sources.json 与 data/sources.schema.json

抓取源清单，由 `fetch_models.py` 读写。当前登记 11 个源：8 个定价抓取源（`deepseek-pricing`、`moonshot-pricing`、`gemini-pricing`、`openai-pricing`、`anthropic-pricing`、`qwen-pricing`、`volcengine-pricing`、`zhipu-pricing`，type=pricing）、`gemini-models-docs`（type=docs，补 Gemini 的 context window）、`lmarena-leaderboard`（type=benchmark，LMArena HuggingFace 数据集，`confidence=medium`）与 `artificial-analysis`（type=benchmark，AA Intelligence Index（官方 API 优先 / 排行榜页回退），`confidence=medium`）。

完整定义见 `data/sources.schema.json`（`additionalProperties: false`；顶层 `sources` + `updated_at` 必填）。`sources[]` 每项 7 个字段全部必填：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | string | 源唯一 slug，`^[a-z0-9]+(-[a-z0-9]+)*$`（唯一性由 `fetch_models.py` 保证） |
| `name` | string | 抓取源名称 |
| `url` | string | 抓取入口 URL，http(s) |
| `type` | string | `official` / `pricing` / `docs` / `benchmark` / `news` / `other` |
| `robots_ok` | boolean \| null | 最近一次 robots.txt 检查是否允许抓取；`null` = 尚未检查 |
| `last_fetched_at` | date-time \| null | 最近一次成功抓取时间（带时区）；未抓取为 `null` |
| `confidence` | `high` \| `medium` \| `low` \| null | 该源整体置信度；尚未评估为 `null` |

顶层 `updated_at`：清单最近更新时间（带时区）或 `null`。

## data/guides.json 与 data/guides.schema.json（组合模型使用攻略）

- 定位：每个场景的「七类组合用法」草稿，页面固定标 `AI 草稿 · 待复核`；只给用法，不改排名、不改评分。
- 顶层字段：`schema_version`（当前 `0.1.0`）/ `updated_at` / `disclaimer`（须写明 AI 草稿待复核）/ `cost_assumptions[]` / `categories[]`（固定 7 类：`routing` 路由分发、`refine` 串联精修、`vote` 并行投票、`judge` 评审模型、`fallback` 失败降级、`budget` 成本控制、`compress` 上下文压缩）/ `guides[]`。
- `guides[]` 每项 `{scenario, items[]}`：`scenario` 对应 `scenarios.json` 场景 id；`items[]` 每条 `{category, title, fit, models, how, cost}`——`category` ∈ `categories[].id`，`models` 为 1–3 个 `models.json` 里的模型 id（页面显示模型名，`title` 为 id）。
- 覆盖约束（schema 管不了，由 `build_site.py` 的 `validate_guides_coverage()` 强制，不过退出 1）：11 场景各一条；每场景七类每类 1–3 条；`models` 必须存在于 `models.json`。另有**攻略专属板块白名单**（`ecommerce`）：只做组合攻略、不进场景榜，跳过「不在 scenarios.json」检查，其余校验照常。当前 **11 场景 × 7 类（88 条）+ 电商板块 14 条 = 共 102 条**（每场景 8 条：routing 2 条，其余 6 类各 1 条；电商 14 条按业务模块分工：routing 3、refine 3、judge 3、vote 2、fallback 1、budget 1、compress 1，标题前缀点名模块——素材理解 / 获客客服 / 选品数据 / 出图链 / 出视频链 / 商品文案 / 标题交叉 / 素材合规 / 方案评审 / 口播裁判 / 选品终审 / 降级链 / 预算 / 评价压缩）。
- 成本口径：全是**相对基线的倍数估算**，不是报价，页面折叠在「成本估算假设」里。基线 = `Qwen3.8 Flash`（混合价 1.08 + 3×3.38 ≈ 11.2 元/百万 tokens，参考量，非当前榜首）单次调用；token 假设 3k 输入 + 1k 输出；档次：便宜档 0.2–1× / 中档 3–8× / 强档 8–20× / 顶配（Opus 5.6 / Gemini Carbon / Neon / GPT-6.3 Astra）30–80×；未计入缓存折扣、批量折扣、重试与人工复核。价格周更后倍数只是量级，需人工复核。
- 页面渲染：`render_strategy_block()` 按当前面板场景取对应 guides 条目，按 `categories` 顺序分组输出；无条目的类别不渲染；`disclaimer` 做成 `AI 草稿 · 待复核` 徽章 + 正文提示。
- 维护：改 `guides.json` → `python scripts/build_site.py`（不触碰 ranking）。

## data/scenario_guides.json 与 data/scenario_guides.schema.json（场景攻略）

- 定位：每场景一份整体攻略（AI 草稿，待复核，页面固定标 `AI 草稿 · 待复核`），与组合攻略（7 类多模型编排）分工不同：场景攻略给「这个场景怎么整体选型、按什么流程」，只定主力与备选；组合攻略给「多个模型怎么编排」。不参与排名与评分。
- 顶层字段：`schema_version`（当前 `0.1.0`）/ `updated_at`（带时区）/ `disclaimer`（须写明「AI 草稿，待复核」，与 `guides.json` 的 disclaimer 同口径）/ `guides[]`（11 条，minItems 11 / maxItems 11）。
- `guides[]` 每项 6 必填 + 1 可选：`scenario`（对应 `scenarios.json` 场景 id）/ `task_fit`（适合什么任务，适合与不适合都写）/ `model_pick`（怎么选模型，可引用当前榜首或维度权重逻辑，定性不写死具体分数）/ `flow[]`（推荐流程 2–5 步，每步一句话）/ `pitfalls[]`（常见坑 2–4 条）/ `vs_combo`（与组合攻略的分工：场景攻略给整体选型，组合攻略给多模型编排七类模式）/ 可选 `models[]`（1–3 个 `models.json` 里的模型 id）。
- 覆盖约束（schema 管不了，由 `build_site.py` 的 `validate_scenario_guides_coverage()` 强制，不过退出 1）：11 场景各一条且 `scenario` 不重复；`models`（若有）每个 id 必须存在于 `models.json`。
- 页面渲染：`render_scenario_guide_block()` 按当前面板场景取条目（无条目不渲染），结构为 h3「场景攻略」+ `AI 草稿 · 待复核` 徽章 + `disclaimer` 原文 + 适合任务 / 怎么选两行 + 推荐流程 `<ol>` + 常见坑 `<ul>` + 与组合攻略 + 模型徽章（复用 `.gd-model`，`title` 为模型 id）；`index.html` 场景面板 extras 的第一块（在组合攻略之前，顺序：场景攻略 → 组合攻略 → 变更日志 → 归档入口），每个面板都有自己的 `id="sg-<sid>"`；`#strategy` / `#archive` 只在首个面板。`guide.html` 场景卡的「看场景攻略 →」链接到 `./index.html#sg-<sid>`，`TABS_JS` 识别 `#sg-` 前缀：取去掉前缀的 sid，命中 tab 则先切到该场景并滚到该面板的场景攻略块。
- 维护：改 `scenario_guides.json` → `python scripts/build_site.py`（不触碰 ranking）。

## data/changelog.json 与 data/changelog.schema.json（变更日志）

- 顶层 `{schema_version（0.1.0）, updated_at, entries[]}`；每条 `{date（YYYY-MM-DD）, version（对应 rankings schema 版本）, type（权重 | 模型 | 分数 | 数据源）, summary（≤80 字）, detail}`。
- 渲染：`render_changelog_block()` 按 `date` 倒序，同日按原始顺序倒序（新在前），每个场景面板附同一份全局日志。
- 当前 30 条（2026-12-28 ~ 2026-12-29 / `v0.4.0`）：①分数：cost 改 price_index 公式派生；②数据源：抓取源扩至 8 家、模型 37 个；③模型：方案 1 临时排除 25 个 low 占位；④模型：25 个模型补齐并升 medium、policy 恢复 `[]`；⑤分数：cost 公式改为 log 归一化（P_MIN=2 / P_MAX=500），消除截断并列；⑥分数：25 个模型 effect/stability 按定位重新校准；⑦权重：10 个使用场景 cost 权重减半、份额并入 effect（路线 a）；⑧数据源：接入 LMArena benchmark（证据层，26/37）；⑨分数：effect 对匹配 LMArena 的 26 个模型改用线性对齐后的 benchmark 分（`ALGORITHM_VERSION` 1.5.0）；⑩数据源：接入 Artificial Analysis Intelligence Index（网页抓取，17/37），缺 LMArena 的 2 个模型（qwen4-max、glm-5.4）用 AA 对齐分兜底 effect（`ALGORITHM_VERSION` 1.6.0，合计 28/37）；⑪数据源：补 9 个模型 `benchmark_manual` 证据（4 个模型 7 条，不驱动 effect；5 个留空并在 notes 加 `SKU 说明`）；⑫数据源：AA 接入官方 API（有 key 优先，无 key 或 API 失败回退网页）；⑬数据源：AA API 改用免费层端点 `/api/v2/language/models/free` 并完成真实 key 实测（免费层 key 调 `/models` 返回 403；API 为整数分 vs 网页 1 位小数）；⑭模型：新增 11 场景场景攻略（AI 草稿，`scenario_guides.json`）；⑮数据源：SEO / OG 元数据 + sitemap + robots；⑯模型：无障碍：skip link / aria-live 筛选计数 / table caption；⑰模型：融入夜城视觉：暖金主题 + Hero 背景图；⑱模型：移除模型 status 徽章展示；⑲模型：新增电商组合攻略板块（`guides.json`，仅攻略不进榜）；⑳模型：电商板块重写为业务模块分工口径（14 条：素材理解 / 获客客服 / 选品 / 出图 / 出视频 / 合规 / 预算等模块分工）；㉑模型：新增站点导航主页 main.html（11 张板块图标卡 + 11 个场景直达 chips，sw.js CACHE_VERSION 递增 v0.4.1）；㉒模型：板块页拆分——新增 9 个独立板块页（sg / combo / ecommerce / picks / price / subs / models / weights / changelog.html），main.html 卡片改指独立页，底部导航全模式加「主页」，sw.js 递增 v0.4.2；㉓模型：黑金换肤（近黑底 + 金色主导，参考黑金 VIP 风）+ 版式切换——顶栏「手机版/电脑版」按钮，localStorage 记住选择，默认按屏幕自动，sw.js 递增 v0.4.3；㉔模型：重设计黑金「金榜」应用图标（icon.svg / 192 / 512 / maskable / apple-touch / favicon.ico，`scripts/make_icons.py` 一键生成），manifest start_url 改指 main.html，补 guide.html 版式切换按钮、修 picks.html 两个失效锚点，sw.js 递增 v0.4.4；㉕模型：应用图标加「模型指南」四字（三柱星芒缩 0.8 上移 + 下方 84 号金色渐变粗体四字；带字版用于 icon / apple-touch / favicon，maskable 此版仍纯图形），sw.js 递增 v0.4.5；㉖模型：三套图标统一为安全圆内带字构图（图形 0.58 + 四字 76 号，落点都在 r=204.8 的 80% 安全圆内，Android 圆形/圆角方形裁切不切字；修上版 maskable 无字导致 Android 桌面只剩三柱），sw.js 递增 v0.4.6；㉗模型：图标 URL 统一加 `?v=26` 版本参数（全站 head / manifest / sw 预缓存三处），强制浏览器与桌面快捷方式重新抓取新图标，sw.js 递增 v0.4.7；㉘模型：图标文件改名 v2（icon-v2.svg / icon-192-v2.png / icon-512-v2.png / icon-maskable-512-v2.png / apple-touch-icon-v2.png / favicon-v2.ico），去掉 `?v=26`，og:image 改指 icon-512-v2.png，sw.js 递增 v0.4.8；㉙模型：变更日志同日条目改为新在前（原同日按文件顺序旧在前，当天新增被压到末尾看不到），sw.js 递增 v0.4.9；㉚模型：新增安卓 APK（`android/` 极简 WebView 壳工程 + `.github/workflows/android.yml` 云端打包，产物发布到 `download/llm-guide.apk`，桌面图标不再带浏览器白底与蓝标），sw.js 递增 v0.4.10。
- 维护规则：改动 `scenarios.json`（权重）/ `models.json`（模型增删与评分）/ 公式 / 数据源时，同步追加一条；schema 或枚举不过 build 直接失败。

## 页面展示口径（置信度 / 状态 / MOCK）

页面由 `build_site.py` 用 `models.json` + `rankings.json` + `scenario_guides.json` + `guides.json` + `changelog.json` 静态渲染，`index.html` 与 `archive/YYYY-MM-DD.html` 内容同源：

- **榜单头部**：固定文案 `榜单置信度：<level>（含 N 个低置信模型）`。`level` 取榜单的 `confidence`（上榜模型最低档，保守口径）；`N` 是该榜 `scores` 里模型自身 `confidence = low` 的个数（被排除的模型不算）。N 为 0 时括号写「不含低置信模型」。下一行小字点名是哪几个模型把榜单压到 low，并提示去看卡片上的模型置信度徽章。当前 37 个模型全为 `medium`，11 条榜均为「榜单置信度：medium（不含低置信模型）」，各榜 37 条计分。`policy` 排除数为 0 时面板底部不渲染 `excluded` 折叠块；需要排除时（>5 个）用 `<details class="excluded">` 折叠列出「已排除 N 个…」明细（≤5 个全文平铺），每条格式「模型名（confidence=low，status=pending）」。
- **模型卡片**：每张卡片单独显示 `<模型名> · 模型置信度：high|medium|low` 徽章（取 `models.json` 该模型自己的 `confidence`，不随榜单变）和状态徽章：`pending` 显示 `status=pending · 待核实`，`verified` 显示 `status=verified`。当前 37 个模型均为 `pending` + `medium`：原 3 家 12 个 notes 尾句为「价格/上下文来自官方页，cost 由价格公式派生；其余五维人工初评待校准（effect 有 benchmark 时榜单改用对齐分，不写回）」，新增 5 家 25 个 notes 尾句为「scores.effect/speed/stability/ecosystem 为 AI 初评（effect 有 benchmark 时榜单改用对齐分，不写回），待人工校准」（`fetch_models.py` 的 `AI_NOTE` 会在周更时保留这条标注，不被通用尾注覆盖）。`benchmarks.lmarena` / `aa_intelligence` 有值时卡片多一行 `benchmarks：LMArena <b>68.4</b>（Elo 1546.8，归一化） · AA <b>61</b>（Intelligence Index v5.1，Max effort）`（两个都有用 ` · ` 连接，只有 AA 时只显示 `benchmarks：AA <b>39</b>（API）`；`.bench` 小字 `var(--faint)`，无数据不渲染）；有 `benchmark_manual` 时再追加 `manual MMLU_Pro <b>87.25</b>（TokenHub PR #10） · GPQA-Diamond <b>88.55</b>（TokenHub PR #10）`（只有 manual 时前缀 `manual `，与 LMArena / AA 同时存在时前缀 `manual：`，条目间用 ` · ` 连接；只影响展示，不影响分数）；`guide.html` 模型库同款；模型卡片六维条与选型建议 / 模型库的「效果」分同样取对齐后的 effect（`effective_effect()`），其余四维与未匹配模型仍为初评；Hero 与榜单表结构未动。
- **来源 MOCK 占位**：`build_site.py` 的 `is_mock_url()` 判定——URL host 为 `example.com` 或 `*.example.com`，或路径含 `/mock/`。命中的来源行加「MOCK 占位」徽章，所在模型卡片再加「来源：MOCK 占位」徽章（原 Hero 区「MOCK 数据」标签已随真实数据接入移除）；真实抓取把 `sources[].url` 换成真实网址后，这些标注自动消失，无需改模板。当前 37 个模型来源均为真实 URL，页面已无 MOCK 徽章。
- **顶部 sticky bar**：版本号（`v{rankings.json 的 schema_version}`，当前 `v0.4.0`，悬停提示含算法版本）、最后成功更新时间（`<time id="last-updated">`，取 `rankings.json` 的 `updated_at`，不是 build 时间）、搜索框（按模型名 / 厂商过滤**当前场景**卡片，忽略大小写与首尾空格）、国家/地区筛选（全部 / 国内 `country=CN` / 国外 = 其余）。筛选状态在切换场景 tab 后保留并作用于新场景；无匹配时显示「当前筛选下没有匹配的模型」。
- **Hero 区**：综合榜 Top1 与性价比榜 Top1 两张推荐卡，分别取 `rankings.json` 里 `general` 和 `cost` 场景 `rank` 第 1 名，显示模型名、厂商、总分、模型置信度 / 状态徽章；点击卡片会切到对应场景 tab 并滚到榜单区。
- **每个场景面板的附加区**（排名与 excluded 下方，由数据渲染，共四块：场景攻略 / 组合攻略 / 变更日志 / 归档入口）：
  - `场景攻略`：读 `data/scenario_guides.json`，按当前场景渲染整体选型攻略（适合任务 / 怎么选 / 推荐流程 `<ol>` / 常见坑 `<ul>` / 与组合攻略的分工 / 可选模型徽章）；头部固定 `AI 草稿 · 待复核` 徽章 + `disclaimer` 原文；排在 extras 第一块（组合攻略之前）。`guide.html` 场景卡有「看场景攻略 →」入口（`./index.html#sg-<sid>`）。
  - `组合模型使用攻略`：读 `data/guides.json`，按当前场景渲染七类（路由分发 `routing` / 串联精修 `refine` / 并行投票 `vote` / 评审模型 `judge` / 失败降级 `fallback` / 成本控制 `budget` / 上下文压缩 `compress`），每条显示标题、模型徽章（`models.json` 里的模型名，`title` 为模型 id）、适合任务 / 用法 / 成本；头部固定 `AI 草稿 · 待复核` 徽章 + `disclaimer` 原文 + 可折叠的「成本估算假设」（`cost_assumptions`）。当前每场景 7 类共 8 条，11 场景共 88 条。`guide.html` 另有独立「电商组合攻略」板块（`scenario=ecommerce`，同结构同徽章，插在模型库与场景说明之间）：电商不在场景榜里，只出攻略。
  - `变更日志`：读 `data/changelog.json`，按 `date` 倒序（同日新在前）渲染 `date / type / version / summary / detail`；当前 30 条（price_index 口径、8 家扩展、方案 1 临时排除、恢复全量并补全 25 模型、cost log 归一化、25 模型 effect/stability 重校准、cost 权重减半、接入 LMArena benchmark 证据层、effect 改为 LMArena 对齐分驱动、接入 Artificial Analysis Intelligence Index 并兜底 effect、补 9 个模型 benchmark_manual 证据、AA 接入官方 API（有 key 优先，无 key 回退网页）、AA API 改用免费层端点 `/models/free` 并完成真实 key 实测、新增 11 场景场景攻略、SEO / OG 元数据 + sitemap + robots、无障碍三项（skip link / aria-live 筛选计数 / table caption）、融入夜城视觉（暖金主题 + Hero 背景图）、移除模型 status 徽章展示、新增电商组合攻略板块（guides.json，仅攻略不进榜）、电商板块重写为业务模块分工口径（14 条）、新增站点导航主页 main.html（11 张板块卡 + 场景直达 chips）、板块页拆分（9 个独立板块页 + 底部导航加主页）、黑金换肤 + 手机版/电脑版版式切换、黑金「金榜」图标重设计 + 图标生成脚本、图标加「模型指南」四字、三套图标统一安全圆内带字构图、图标 URL 加 ?v=26 版本参数、图标文件改名 v2、变更日志同日改为新在前、安卓 APK 云端打包）。
  - `归档入口`：链接到相对路径 `./archive/`，归档页为 `../archive/`。
- **底部固定导航（首项「主页」）**：榜单（`#rankings`）/ 攻略（当前面板的攻略块）/ 指南（`./guide.html`，归档页为 `../guide.html`）/ 归档（当前面板的归档入口）/ 关于（`#about`）；攻略/归档由 JS 滚到当前激活面板的对应块，无 JS 时退回 `#strategy` / `#archive` 锚点（落在综合榜面板）。
- **其他**：11 个场景 tab（`#general` / `#cost` 等 hash 可直达，左右方向键切换）、六维条形图（条长=原始分，右侧=加权分 + `原始 x · 权重 y%`）、价格与上下文、备注、可折叠技术字段；移动优先，夜城主题：夜蓝底 `#060a14` + 暖金 `#f2cd8b` 主导 + 珍珠白正文，冷霓虹（indigo / purple）降级为点缀（第 2/3 名徽章、conf-medium、模型徽章、MOCK/todo 徽章、六维条尾端）；首页与归档快照 Hero、归档索引用 `assets/hero-city.jpg` 作背景（暗化渐变叠加保证可读），`guide.html` 只换色不放图。`prefers-reduced-motion` 下禁用过渡动画。无障碍：skip link（跳到主要内容）、搜索/筛选结果 aria-live 计数、数据表格 sr-only caption。
- **单模型通吃说明（2026-12-28，AA 兜底 effect 后更新）**：effect 对 28 个模型由 benchmark 对齐分驱动（匹配 LMArena 的 26 个 + 缺 LMArena 但匹配 AA 的 2 个：qwen4-max、glm-5.4；剩余 9 个沿用 AI 初评，`ALGORITHM_VERSION` 1.6.0）后，**11 榜 top1 仍为 2 个模型**：`glm-5.3-flash` 10 榜（`general` 84.3、`coding` 84.4、`writing` 84.5、`image` 85.0、`video` 84.9、`office` 83.2、`study` 83.8、`search` 84.4、`agent` 84.0、`multimodal` 84.3），`qwen3.7-flash` 1 榜（`cost` 92.5）。`glm-5.3-flash` 的 LMArena 对齐 effect 88.5（初评 77）叠加低价的 cost 72.4，在 10 个使用场景同时占优；10 个使用场景前 2 分差 0.4–2.8 分（`writing` 0.4 最小、`search` 2.8 最大），比路线 a 时期的 0.1–0.6 大，但仍是单一模型主导。AA 对齐分把 `qwen4-max` 的 effect 从初评 92 降到 85.4（`general` 第 4→26）、`glm-5.4` 从 90 降到 84.3（16→30），10 个使用场景排名随之变化、`cost` 榜不变。若不做量纲对齐直接替换，未匹配的模型会因 benchmark 与初评量纲差约 30 分而通吃 11 榜（实跑：qwen3.7-flash 8 榜 + qwen4-max 3 榜），所以采用对齐公式。页面「置信度与来源怎么看」面板在 11 榜 top1 不全相同时显示「维度口径提示」。

## 构建流程（build_site.py）

1. 读 `data/models.schema.json` 校验 `data/models.json`，不过直接退出 1（此时不写任何文件）
2. 读 `data/sources.schema.json` 校验 `data/sources.json`，不过退出 1
3. 读 `data/subscriptions.schema.json` 校验 `data/subscriptions.json`，不过退出 1
4. 读 `data/guides.schema.json` 校验 `data/guides.json`，再跑 `validate_guides_coverage()`（11 场景各一条、攻略专属白名单 `ecommerce` 放行、七类每类 1–3 条、`models[].id` 必须存在于 `models.json`），不过退出 1；再读 `data/scenario_guides.schema.json` 校验 `data/scenario_guides.json` 并跑 `validate_scenario_guides_coverage()`（11 场景各一条、`scenario` 不重复、`models` 存在），不过退出 1
5. 读 `data/changelog.schema.json` 校验 `data/changelog.json`，不过退出 1
6. 调用 `ranking.py` 复算并写入 `data/rankings.json`（权重归一化日志输出到 stderr）
7. 读 `data/rankings.schema.json` 校验刚生成的排名数据，不通过退出 1（不生成任何页面）
8. 以 `rankings.json` 的 `updated_at` 作为构建时刻，用 `models.json` + `rankings.json` + `scenario_guides.json` + `guides.json` + `changelog.json` 渲染 `index.html` 与 `archive/YYYY-MM-DD.html`，并扫描 `archive/` 生成 `archive/index.html` 索引页（北京日期；原占位模板已移除）：
   - 顶部 sticky bar（版本号 / 最后成功更新时间 / 搜索框 / 国内国外筛选）——时间取 `rankings.json` 的 `updated_at`
   - Hero 区：综合榜 Top1 与性价比榜 Top1 推荐卡（`general` / `cost` 第 1 名）
   - 「置信度与来源怎么看」说明面板
   - 场景 tabs + 11 个场景面板（头部文案、权重、技术字段、模型卡片、excluded、场景攻略 / 组合攻略 / 变更日志 / 归档四个附加区）
   - 「关于」区块与底部固定导航（榜单 / 攻略 / 指南 / 归档 / 关于）
9. 渲染 `guide.html`（二级页，位于仓库根，`base="./"`）：选型建议、API 价格对比、订阅对比、模型库、场景与权重说明；纯静态不加 JS，`archive/` 不生成指南副本，归档页/首页的「指南」入口都指向这份当前版本
10. 归档页用 `../` 相对路径且不注册 SW；首页底部链接到当日归档；第 8 步会生成 `archive/index.html`（扫描 `archive/` 下 `YYYY-MM-DD.html` 按日期倒序，最新标「最新」，无快照时显示空态，同样用 `../` 相对路径且不注册 SW）；随后生成 `sitemap.xml`（`write_sitemap()`：index / guide.html / archive/ / 全部日期快照，URL 用 `SITE_URL` 拼绝对地址，lastmod 取快照日期）与 `robots.txt`（`write_robots()`：`Allow: /` + `Sitemap` 绝对地址）

## 使用指南页（guide.html）

由 `build_site.py` 的 `render_guide_page()` 生成，数据全部来自 `models.json` + `rankings.json` + `scenarios.json` + `subscriptions.json`（电商板块另读 `guides.json`），不手写模型数据；入口：Hero 区「使用指南 →」pill、底部导航「指南」、场景说明卡「看榜 →」/ 选型卡跳回 `index.html#<场景>`。

五块内容：

1. **选型建议**（`#picks`）：8 张自动计算卡——效果最强（取对齐后的 effect，`effective_effect()`） / 性价比最高（取六维单维最高分）/ 输入价最低（折算人民币后最小）/ 上下文最长 / 速度最快 / 稳定性最好 / 生态最好 / 隐私最佳；只在榜模型里选（取 `general` 榜 `scores` 键集合过滤，当前 policy 不排除、37 个全为榜内模型；若启用排除则只取未排除模型）；并列时全部列出（2 个写 `A / B`，3 个以上写 `A 等 N 个`）。下方「按场景推荐的榜首」表取每条榜单 `rank` 第 1 名。
2. **API 价格对比**（`#price-table`）：按折算后输入价升序；列：模型 / 输入价 ¥/百万 tokens（USD 模型下方小字标原价 $）/ 输出价 ¥（同）/ 输出÷输入 / 上下文 / 置信度。金额为每百万 tokens，`¥` 为折算人民币。
3. **订阅对比**（`#subscriptions`）：按 `subscriptions.json` 原始顺序（厂商 → 产品线 → 套餐档位）；列：厂商 / 产品 / 套餐 / 月费（原币，USD 下方标折合 ¥）/ 额度与备注 / 官方定价页 + 单条置信度。说明注明「订阅与 API 按量计费是两套体系，额度单位不换算、不参与排名」。
4. **模型库**（`#models`）：按厂商分组（声明顺序），每个模型列 id、置信度、类型与上下文、原币价格（USD 模型附折算 ¥）、六维评分（effect 取对齐后的值）、备注、来源链接；`id="model-<id>"` 供价格表跳转。
5. **场景与权重说明**（`#scenarios`）：11 个场景各一张卡——说明文案（`SCENARIO_GUIDE_TEXT`，只写定性，权重百分比实时取自 `rankings.json` 的 `weights`）、权重 chips、当前榜首与总分、`看榜 →` 跳 `index.html#<场景>`。

**固定汇率**：`scripts/ranking.py` 顶部 `FX_USD_CNY = 7.2`（1 USD = 7.2 CNY），`build_site.py` 直接引用同一常量（`FX_USD_CNY = ranking.FX_USD_CNY`），写死不联网；Hero 元信息、价格表注释、USD 模型卡片的价格行都写明「固定汇率」。改汇率：改 `ranking.py` 的常量后重跑 `python scripts/build_site.py`（会同时影响 cost 折算价与价格表）。

口径边界：选型建议与场景说明都由数据自动生成，页面标注「cost 由 API 价格公式派生，effect 有 LMArena / AA 时用对齐分、其余四维为人工初评（未接实测基准），不构成购买建议」；`guide.html` 只保留当前版本，不随归档快照留存。

## SEO / OG

- `SITE_URL = "https://lisong2027.github.io/llm-guide/"`（`build_site.py` 顶部常量，由 `git remote` 推断：`https://github.com/Lisong2027/llm-guide.git`，带尾斜杠）。canonical / og:url / og:image / sitemap / robots 全部基于它拼绝对 URL；页面内资源引用（manifest、图标、页面链接等）仍是相对路径，未改。
- 由 `render_seo_head()` 统一输出到 `index.html`、`guide.html`、`archive/YYYY-MM-DD.html`、`archive/index.html` 的 `<head>`（`meta description` 之后、manifest 之前），共 11 行：`canonical`、`og:type`、`og:site_name`、`og:title`、`og:description`、`og:url`、`og:image`、`twitter:card`、`twitter:title`、`twitter:description`、`twitter:image`。
  - `canonical` = `og:url`：index 为 `SITE_URL`，guide 为 `SITE_URL + "guide.html"`，归档索引为 `SITE_URL + "archive/"`，归档快照为 `SITE_URL + "archive/YYYY-MM-DD.html"`。`og:type`：index / guide / 归档索引 `website`，归档快照 `article`。
  - `og:site_name` = 大模型使用指南；`og:title` / `twitter:title` 与 `og:description` / `twitter:description` 复用各页原有 `<title>` / `meta description` 文案（未重写，只在原标签后追加）。
  - `twitter:card` = `summary_large_image`；`og:image` = `twitter:image` = `SITE_URL + "icons/icon-512.png"`。
- og:image 暂用 `icons/icon-512.png`（512×512，非 1200×630 分享大图，可接受），后续可换：换 1200×630 图时改 `OG_IMAGE_URL`（或直接替换 `icons/icon-512.png` 后重跑 build）。
- `sitemap.xml`（`write_sitemap()`，每次 build 重写）：`SITE_URL`（index，priority 1.0）/ `SITE_URL + "main.html"`（0.9）/ `SITE_URL + "guide.html"`（0.8）/ 9 个板块页（0.6）/ `SITE_URL + "archive/"`（0.5）/ 每个 `archive/YYYY-MM-DD.html`（0.4，lastmod = 快照日期；其余 lastmod = 构建日期）。新归档快照会在下次 build 自动进 sitemap。
- `robots.txt`（`write_robots()`，每次 build 重写）：`User-agent: *` / `Allow: /` / `Sitemap: {SITE_URL}sitemap.xml`。
- 换站点 URL（改仓库名 / 用户名 / 自定义域名）：改 `SITE_URL` 常量 → `python scripts/build_site.py`，四页 head、`sitemap.xml`、`robots.txt` 一起刷新（`OG_IMAGE_URL` 自动跟随）。

## 抓取流程（fetch_models.py）

8 家官方定价页 / 文档站 + LMArena / AA benchmark（零第三方依赖，仅写回校验用 jsonschema）；网页抓取每次请求前查 robots.txt，遵守才抓（AA 官方 API 不适用 robots，仅无 key / API 失败回退网页时查）；固定 UA、同源请求间隔 ≥1s、失败重试 2 次：

| 源 id | 页面 | 抓到的模型 | 口径 |
| --- | --- | --- | --- |
| deepseek-pricing | api-docs.deepseek.com/quick_start/pricing | deepseek-flash、deepseek-v4-pro | 取 PEAK 标准价（cache miss），OFF-PEAK 半价写 notes；context 取 CONTEXT LENGTH（1M） |
| moonshot-pricing | platform.moonshot.cn/docs/pricing/chat | K3 系列 4 个：kimi-k3.2-flash / kimi-k3.1-pro / kimi-k3.1-pro-highspeed / kimi-k3 | 标准输入/输出价（CNY）；K2 系列官方公告 2026 年底下线，不纳入；context 1,048,576 |
| gemini-pricing | ai.google.dev/gemini-api/docs/pricing?hl=en | Gemini Carbon / Neon / Helium / Hydrogen / 3.8 Flash / 3.5 Flash-Lite | Standard · Paid Tier 价（USD）；context 另抓各模型 docs 页（1,048,576） |
| openai-pricing | developers.openai.com/api/docs/pricing（抓 `.md` 版） | 4 个旗舰文本模型：gpt-6.3-astra / gpt-6.2-sol / gpt-6.1-terra / gpt-6-luna | Flagship models 的 Standard 表 Short context 价（USD/百万 tokens）；Long context（>272K 输入）价与缓存命中写 notes，不混入主价；context 未取，写 null |
| anthropic-pricing | platform.claude.com/docs/zh-CN/about-claude/pricing（抓 `.md` 版） | 6 个在售文本模型：Claude Opus 5.6 / 5.5、Sonnet 5.6 / 5.5 / 5、Haiku 5.5 | 「模型定价」表 Base input / Output（USD/MTok）；5m/1h cache writes、cache hits 写 notes 不混入主价；Haiku 5.5 取 ≤100K prompts 档（>100K 档写 notes）；retired 模型不抓；context 写 null |
| qwen-pricing | alibabacloud.com/help/zh/model-studio/model-pricing | 9 个：qwen4-max / qwen3.8-max / qwen-max / qwen3.7-plus / qwen3.6-plus / qwen-plus / qwen3.8-flash / qwen3.7-flash / qwen-flash | 只取 服务部署范围=国际（新加坡地域）行，USD/百万 tokens；输入/输出不含缓存折扣；阶梯计费取第一档（写 notes）；context 价格页未给，写 null |
| volcengine-pricing | docs.volcengine.com/docs/82379/1544106（跳 docs.ark/model-pricing） | doubao-seed-2.0-pro / 2.0-lite / 2.0-mini | 在线推理（常规）表，CNY/百万 tokens，输入为非音频文本价；分段计费取第一档（输入长度 [0, 32]K，写 notes）；缓存命中不混入主价；页面已无 Doubao-Seed-1.8 / 1.6-flash，不抓；context 写 null |
| zhipu-pricing | open.bigmodel.cn/pricing（抓页面数据接口 `/api/biz/operation/query?ids=1160,1161`） | glm-5.4 / glm-5.3-flash / glm-5.3-flashx | 智谱 BigModel 开放平台 CNY/百万 tokens；缓存命中/缓存存储写 notes 不混入主价；context 取页面「1M」= 1,000,000；docs.z.ai 的 USD 价仅交叉参考不混用 |

- 合并规则：同 id 只更新价格 / 上下文 / 来源 / `fetched_at` / `notes`（notes = 价格口径说明 + 尾注：已标 AI 初评的 25 个模型保留「scores.effect/speed/stability/ecosystem 为 AI 初评（effect 有 benchmark 时榜单改用对齐分，不写回），待人工校准」，其余用固定尾注「价格/上下文来自官方页，cost 由价格公式派生；其余五维人工初评待校准（effect 有 benchmark 时榜单改用对齐分，不写回）」；已有的 `LMArena Elo … → 归一化 …` 与 `AA Intelligence Index …（v…，… effort）`（或 API 单一分的 `（API）`）尾注保留，不被价格抓取覆盖；人工写在 notes 里的 `SKU 说明：…` 段（`SKU_NOTE_RE`）同样保留）；`confidence` / `status` 由人工维护，抓取不改动已有模型的这两项，仅在价格或上下文缺失时把 `status` 置 `pending`；`scores` 等人工字段及 `benchmark_manual` 不动（`scores.cost` 随后由 `ranking.py` 按 `price_index` 重算并回写）；抓取页出现的新模型六维先以 50 占位、`confidence=low`、`status=pending`（待人工评分，`cost` 同次会被公式覆盖）。
- 第 9 步 LMArena benchmark（`lmarena-leaderboard`）：在 8 家定价源之后执行，与定价互不影响；只写 `benchmarks.lmarena`、`sources[]`（type=benchmark）与 `notes` 尾句 `LMArena Elo 1547.5 → 归一化 68.4`，不改 `scores` / `confidence` / `status`；未匹配模型不写；抓取失败保留旧值。详见「benchmarks（LMArena / AA 证据与 effect 对齐）」。
- 第 10 步 Artificial Analysis（`artificial-analysis`）：在第 9 步之后执行；**优先官方 REST API**（`GET /api/v2/language/models/free`，环境变量 `AA_API_KEY`，GitHub secret 同名；未配置或 API 失败自动回退网页抓取）；两种方式写回字段相同：只写 `benchmarks.aa_intelligence`、`sources[]`（type=benchmark）与 `notes` 尾句（API 多 effort `AA Intelligence Index 61.0（v5.1，Max effort）`、单一聚合分 `AA Intelligence Index 39.0（API）`；网页 `AA Intelligence Index 61.5（v5.1.1，Max effort）`），不改 `scores` / `confidence` / `status`；未匹配模型不写；API 与网页都失败保留旧值。详见「benchmarks（LMArena / AA 证据与 effect 对齐）」。
- 抓取入口：OpenAI / Anthropic 抓文档站的 markdown 版（页面 URL 加 `.md`）；智谱抓 `open.bigmodel.cn/pricing` 背后的数据接口（页面为 SPA）。OpenAI / Anthropic 在部分国内网络出口不可达（本机实测：`developers.openai.com` TLS 握手失败、`platform.claude.com` 重定向到区域不可用页），此时按「单源失败保留旧数据」处理，并在 `sources.json` 记 `robots_ok` / `last_fetched_at` 状态；GitHub Actions 上 8 个源实测均可抓（2026-12-28，`openai-pricing` / `anthropic-pricing` 均 `robots_ok=true`）。
- 缺失写 `null` + `pending`，不估算；单个源失败保留旧数据；全部源失败退出 1 且不写文件；写回前校验 `models.schema.json` 与 `sources.schema.json`。
- 新增 25 个模型（OpenAI 4 / Anthropic 6 / 阿里云 9 / 火山 3 / 智谱 3）已于 2026-12-28 补齐：`context_window` 按官方模型文档手填（OpenAI 1,050,000 / Anthropic 1,000,000 / 阿里云 1,000,000（`qwen-max` 32,000）/ 火山 256,000 / 智谱 1,000,000），`privacy` 按公开条款打分（见「privacy 维度评分口径」），`effect/speed/stability/ecosystem` 为 AI 初评待人工校准（notes 带 `AI_NOTE` 尾句，`fetch_models.py` 周更时保留），`confidence` 升 `medium`、`status` 仍 `pending`。新增文档页仅作人工核对来源，未另加抓取源。
- 促销价按抓取当日页面价记：Gemini 3.8 Flash 当前为 $0.75 / $3.75（截至 2026-12-31，2027-01-01 起 $1.50 / $7.50）。
- 订阅价不在抓取范围内：`fetch_models.py` 只把 `data/subscriptions.json` 当作校验入口（按 `subscriptions.schema.json` 校验，不改写、不估算），订阅价由人工维护，口径见下节。

## benchmarks（LMArena / AA 证据与 effect 对齐）

- **数据源**：LMArena 排行榜 HuggingFace 数据集 [`lmarena-ai/leaderboard-dataset`](https://huggingface.co/datasets/lmarena-ai/leaderboard-dataset)（CC-BY-4.0；Attribution：LMArena Leaderboard Dataset, lmarena-ai）。只取 `text` 主榜 `category=overall`（不取 vision / webdev 等子榜），走 HF 公开 datasets-server JSON API 的 `filter?dataset=lmarena-ai/leaderboard-dataset&config=text&split=latest&where="category"='overall'` 分页读取（每页 100 条，5 页）；请求前查 `huggingface.co/robots.txt`（允许抓取），零新增依赖。
- **写入字段**：每个匹配模型 `benchmarks.lmarena` = 归一化分（0–100，1 位小数）；原始 Elo 不单独设字段（`models.schema.json` 未改），溯源写在 `notes` 尾句 `LMArena Elo 1547.5 → 归一化 68.4`，并把数据集 URL 以 `type=benchmark` 追加到该模型 `sources[]`（`confidence=medium`）；价格周更时这两处均保留。
- **归一化公式**：`elo_norm = round(max(0, min(100, (elo − 1000) / 8)), 1)`。算例：Elo 1580 → (1580−1000)/8 = **72.5**；当前榜首 GPT-6.3 Astra (Max) Elo 1547.5 → **68.4**；Elo ≤1000 记 0，≥1800 记 100。
- **别名映射**：`fetch_models.py` 的 `LMARENA_ALIASES` 人工逐个核对（不做模糊匹配），共 26 个：如 `claude-opus-5.5 → Claude Opus 5.5 (High)`、`doubao-seed-2.0-pro → Dola Seed 2.0 Pro`（同源海外名 Dola-Seed-2.0-Pro）、`deepseek-flash → DeepSeek-V4-Flash`（与 deepseek-v4-pro 同代 Flash 档）。
- **覆盖度（2026-12-28，37 个模型）**：匹配 **26** 个 / 未匹配 **11** 个。未匹配清单：`kimi-k3.1-pro-highspeed`、`qwen4-max`、`qwen-max`、`qwen-plus`、`qwen3.8-flash`、`qwen3.7-flash`、`qwen-flash`、`doubao-seed-2.0-lite`、`doubao-seed-2.0-mini`、`glm-5.4`、`glm-5.3-flashx`（榜单无对应条目；`qwen-max` / `qwen-plus` 榜单只有带日期后缀的旧快照 `Qwen-Max (0919)` / `Qwen-Plus (0125)`，不能确认即当前别名，按未匹配处理）。未匹配 LMArena 的模型不写 `lmarena` 键、不补 null（第二轮 AA 接入后，其中 `qwen4-max`、`glm-5.4` 有 `benchmarks.aa_intelligence`，其余保持 `{}`）。
- **effect 驱动口径（`ALGORITHM_VERSION` 1.5.0 起）**：匹配 LMArena 的模型不再用 `scores.effect` 的 AI 初评参与排名，`raw.effect = round(clamp(87.9 + (lmarena − 58.2) × 1.036, 0, 100), 1)`（`ranking.py` 的 `aligned_effect()`；缺 LMArena 时 1.6.0 起走 AA 兜底，都没有才走 `scores.effect`；统一入口 `effective_effect()`）。对齐常量由当前 26 个匹配模型标定：初评均值 87.9（实算 87.92）、benchmark 均值 58.2、斜率 = 初评标准差 5.20 / benchmark 标准差 5.02 ≈ 1.036；**先对齐量纲再替换**，否则未匹配的 11 个模型会因 benchmark（48.5–68.4）与初评（73–97）差约 30 分而自带优势、通吃 11 榜（实跑：qwen3.7-flash 8 榜 + qwen4-max 3 榜）。`models.json` 的 `scores.effect` 保留 AI 初评不覆盖（例：`gpt-6.3-astra` 存 94，`benchmarks.lmarena` 68.4 → 榜单 `raw.effect` 98.5；`glm-5.3-flash` 存 77，58.8 → 88.5），可回溯、可改常量重算；派生值只进 `rankings.json`，页面模型卡 / 选型建议 / 模型库的「效果」分同样用 `effective_effect()` 展示；`benchmarks：LMArena …` 那一行照旧渲染。**结果**：11 榜 top1 变为 `glm-5.3-flash` 10 榜 + `qwen3.7-flash` 1 榜（`cost`），详见「页面展示口径」的单模型通吃说明。
- **失败策略**：robots 不允许、请求失败或榜单为空时跳过，保留旧 `benchmarks` 不清空；单个定价源失败不影响 benchmark，反之亦然；写回前仍过 `models.schema.json` / `sources.schema.json` 校验。
- **来源登记**：`sources.json` 已有 `lmarena-leaderboard`（type=benchmark，url 为数据集地址，`confidence=medium`）；`artificial-analysis`（type=benchmark，url 保持排行榜页（API 优先 / 网页回退同记此地址），`confidence=medium`，`robots_ok=true` 保留网页抓取记录）。

### Artificial Analysis（Intelligence Index，第 10 步 / effect 兜底）

- **数据源**：优先官方 REST API（`GET /api/v2/language/models/free`，`x-api-key`，Free tier 100 req/日）；无 key 或 API 失败回退网页抓取 <https://artificialanalysis.ai/leaderboards/models>（页面标注 Intelligence Index v5.1.1；robots.txt 为 `Allow: /`）。**免费层 key 调 `/api/v2/language/models` 会 403**（官方文档：403 = 当前套餐不覆盖该端点；2026-12-29 CI 实测确认），`/free` 端点按文档接受任意有效 key（Free / Pro / Commercial，Pro 也返回 Free 形状），用到的 `slug` / `name` / `evaluations.artificial_analysis_intelligence_index` / `intelligence_index_version` / `pagination` 都在。key 只走环境变量 `AA_API_KEY`（本地）或 GitHub Actions secret `AA_API_KEY`（weekly workflow 的 env 注入），不写进代码 / 数据 / 日志，也不进 git；API 失败日志只打印状态码或简短原因（异常文本若含 key 会脱敏为 `***`）。
- **API 响应与重新解析（`fetch_aa_api()`）**：API 结构与网页不同，返回 `{tier, intelligence_index_version, pagination, data[]}`，逐项取 `slug`、`name`、`evaluations.artificial_analysis_intelligence_index`；按 `pagination.has_more` 用 `?page=N` 翻完所有页（上限 20 页），再按 `slug` 聚合（`AA_ALIASES` 17 个映射不变）。`name` 末尾的 effort 后缀 `(max)/(xhigh)/(high)/(medium)/(low)` 作为 effort 标签，同一 slug 多 effort 变体**取最高分**，`notes` 尾句 `AA Intelligence Index X（v5.1，Max effort）`（API 的 `intelligence_index_version` 只到 major.minor）；若 API 只返回单一聚合分（无 effort 后缀），尾句改为 `AA Intelligence Index X（API）`。API 返回的 slug 一个都匹配不上 `AA_ALIASES` 时视为 API 失败并回退网页；两种方式写回的字段集合一致（`benchmarks.aa_intelligence`、`sources[]`、notes 尾句），但 API 的分数是**整数**、网页是 **1 位小数**（见下「API vs 网页实测」）。
- **真实 key 实测（2026-12-29，GitHub Actions `weekly` run 5 / 6）**：secret 已配（日志 `AA_API_KEY: ***`，未泄露明文）。run 5 用 `/api/v2/language/models` 拿到 **403**（`[fetch] artificial-analysis API 不可用，回退网页抓取：HTTP 403`）→ 自动回退网页、17 个模型照常写回；改为 `/free` 后 run 6 输出 `[fetch] artificial-analysis：官方 API 可用（118 个 slug），不回退网页` + `Intelligence Index v5.1（官方 API），匹配 17 个模型，未匹配 20 个`，10 个源全成功，CI 提交 `90d64f0`。
- **API vs 网页实测（17 个模型）**：API 返回的 `artificial_analysis_intelligence_index` 是取整后的整数（`61` vs 网页 `61.5`、`55` vs `55.3`、`39` vs `39.4`），17/17 全部有差、差值 ≤0.4、方向为取整；以 API 值写回后 `notes` 尾句从 `（v5.1.1，Max effort）` 变为 `（v5.1，Max effort）`（API 的 `intelligence_index_version` 只到 major.minor），无 effort 后缀的条目（`qwen4-max`、`claude-opus-5.6` 等）记 `（API）`。对排名影响：只有 `qwen4-max` 的 effect 85.4 → 85.2（`general` 仍第 26）、`glm-5.4` 仍 84.3；8 个榜各有 2 个名次 ±1 互换，**11 榜 top1 不变**（`glm-5.3-flash` 10 榜 + `qwen3.7-flash` 1 榜 `cost`）。
- **网页回退（`fetch_aa_webpage()`，逻辑不变）**：无 key 或 API 失败时抓排行榜页；Next.js RSC 流把模型对象转义成 JSON，反转义后按 `{"id":"<uuid>","release":{` 起点做括号平衡截取并 `json.loads`，按 `release.slug` 聚合；回退前照旧查 robots.txt。
- **robots / sources 口径**：官方 REST API 不适用 robots.txt，走 API 时不查 robots；回退网页抓取时才查 robots.txt（不允许则按失败跳过）。`sources.json` 的 `artificial-analysis` 仍保留 `robots_ok=true` 记录（源自网页抓取通过）、`url` 保持排行榜页、`confidence` 仍 `medium`，`last_fetched_at` 按实际抓取刷新。
- **取值口径**：`benchmarks.aa_intelligence = round(Intelligence Index, 1)`（AA 原值 0–100，不归一化）；同一 slug 有多个 effort 变体（Max / Xhigh / High / Medium / Low 等）时**取最高分**，`notes` 尾句记录实际取到的 effort（网页 `AA Intelligence Index 65.2（v5.1.1，Max effort）`；API 多 effort `（v5.1，Max effort）`；API 单一分 `（API）`）；排行榜页 URL（`AA_LEADERBOARD_URL`，API 与网页两种方式统一记这个 url）以 `type=benchmark` 追加到模型 `sources[]`（`confidence=medium`）。
- **别名映射**：`fetch_models.py` 的 `AA_ALIASES` 人工逐个核对 17 个（不做模糊匹配）：`deepseek-flash → deepseek-v4-1-flash`（榜单名 DeepSeek V4.1 Flash 1214，输入/输出 $0.3 / $1.2 与本站一致）、`kimi-k3.2-flash → kimi-k3-2-flash`、`kimi-k3.1-pro → kimi-k3-1-pro`、`gemini-4-carbon / 4-neon / helium / 4-hydrogen`、`glm-5.3-flash → glm-5-3-flash`、`glm-5.4 → glm-5-4`、`gpt-6.3-astra / 6.2-sol / 6.1-terra / 6-luna`、`claude-opus-5.6 / sonnet-5.6 / haiku-5.5`、`qwen4-max`。
- **覆盖度（2026-12-28，37 个模型）**：AA 有分 **17** 个（均与已匹配 LMArena 的 15 个重叠 + 缺 LMArena 的 `qwen4-max`、`glm-5.4`），未写入 20 个。AA 页面有条目但 Intelligence Index 为空（null）：`Qwen3.7 Plus`、`DeepSeek V4 Pro 0813`、`Gemini 3.5 Flash-Lite` 等；其余（豆包 3 个、`qwen-max` / `qwen-plus` / `qwen-flash`、`qwen3.8-max` / `qwen3.8-flash` / `qwen3.7-flash`、`glm-5.3-flashx`、`kimi-k3` / `kimi-k3.1-pro-highspeed`、`gemini-3.8-flash`、`claude-opus-5.5` / `sonnet-5.5` / `sonnet-5` 等）AA 无对应条目或无可确认条目。与 LMArena 合并后：**28/37** 个模型有 benchmark 分；缺 LMArena 的 11 个里 AA 只补上 2 个（`qwen4-max`、`glm-5.4`），剩下 9 个（`kimi-k3.1-pro-highspeed`、`qwen-max`、`qwen-plus`、`qwen3.8-flash`、`qwen3.7-flash`、`qwen-flash`、`doubao-seed-2.0-lite`、`doubao-seed-2.0-mini`、`glm-5.3-flashx`）仍沿用 AI 初评。
- **effect 驱动口径（`ALGORITHM_VERSION` 1.6.0 起）**：`effective_effect()` 优先级 = `benchmarks.lmarena` 对齐分 → 缺 LMArena 时 `benchmarks.aa_intelligence` 对齐分 → `scores.effect`。AA 对齐公式：`raw.effect = round(clamp(88.8 + (aa − 46.8) × 0.464, 0, 100), 1)`（`aligned_aa_effect()`）；常量由匹配 AA 的 17 个模型标定：初评均值 88.8（实算 88.82）、AA 均值 46.8（实算 46.79）、斜率 = 初评标准差 5.51 / AA 标准差 11.88 ≈ 0.464。结果：`qwen4-max` effect 92 → 85.4（`general` 第 4 → 26）、`glm-5.4` 90 → 84.3（16 → 30）；10 个使用场景排名随之变化、`cost` 榜不变，11 榜 top1 仍 `glm-5.3-flash` 10 榜 + `qwen3.7-flash` 1 榜。（AA 改用 API 整数分写回后：`qwen4-max` 39.4 → 39.0，effect 85.4 → 85.2、`general` 仍第 26；`glm-5.4` 37.2 → 37.0，对齐后仍 84.3；11 榜 top1 不变。）
- **跨源一致性（2026-12-29 复核）**：15 个 LMArena / AA 双覆盖模型按各自公式对齐后分差均值 +1.3、标准差 5.3、范围 −9.4（`glm-5.3-flash` 88.5 vs 79.1）到 +10.9（`gpt-6.2-sol` 81.1 vs 92.0）、相关系数仅 0.61，两套基准不可互换；因此维持 LMArena 优先、AA 只对缺 LMArena 的 2 个模型（`qwen4-max`、`glm-5.4`）兜底，其 effect 约 ±5 不确定度；`glm-5.3-flash` 的 10 榜第一依赖 LMArena 这把尺。
- **已知限制**：免费层 key 只能调 `/free` 端点（`/api/v2/language/models` 对免费层 403，实测后已改用 `/free`，Pro key 走 `/free` 也返回 Free 形状、字段足够本站用）；API 的 `artificial_analysis_intelligence_index` 是整数（headline index 取整），网页 JSON 的 `intelligenceIndex` 是 1 位小数，实测 17/17 有 ≤0.4 的取整差（`61.5 → 61`、`55.3 → 55`、`39.4 → 39`），只影响靠 AA 兜底的 2 个模型（`qwen4-max` effect 85.4 → 85.2；`glm-5.4` 不变）；API 部分条目名无 effort 后缀（`qwen4-max`、`claude-opus-5.6` 等），按单一聚合分记 `（API）`。key 失效 / 超限（401 / 403 / 429）或字段结构不符时会自动回退网页并保留可用数据，key 过期需轮换 GitHub secret `AA_API_KEY`。key 只在 GitHub Actions 实跑过（本机 2026-12-29 下午到 artificialanalysis.ai 的代理出口 502，本地无法直连）。网页抓取依赖 AA 页面内嵌 JSON 的结构（改版即可能解析为空 → 按失败策略保留旧值）；AA 的 effort 变体与 LMArena 别名所取 effort 不一定一致（例：`claude-opus-5.6` LMArena 取 Medium、AA 取 Max），交叉对照时注意。

## benchmark_manual（补 9 个模型）

2026-12-29 为 9 个未匹配 LMArena / AA 的模型补的**人工 benchmark 证据层**。定位与边界：只作证据展示，不写 `benchmarks`（不占用 `lmarena` / `aa_intelligence` 键），不参与 `ranking.py` 的 `effective_effect()` 与 effect 驱动，不改对齐公式 / `ALGORITHM_VERSION` / 权重 / scenarios，`rankings.json` 与 11 榜零变化；是否用 `benchmark_manual` 驱动 effect 留待另一次变更。

- **字段**：模型上新增可选键 `benchmark_manual`（数组；`models.schema.json` 补了定义，`schema_version` 仍 `0.3.0`）。数组 = 一个模型可放多条 benchmark，同一 benchmark 不同来源也各存一条（`doubao-seed-2.0-lite` 的 GPQA Diamond 就存了官方与 Epoch 两条）。每条必填 9 个字段：
  `{ "benchmark": "MMLU_Pro", "score": 87.25, "source": "TokenHub PR #10", "url": "https://github.com/Tencent/TokenHub-Vendor-Verifier/pull/10", "fetched_at": "2026-12-29T11:13:00+08:00", "source_type": "third_party", "vendor_self_reported": true, "scope": "完全对应：原厂基线表列 glm-5.3-flashx…", "confidence": "medium" }`
  `benchmark` 保留原表写法（`MMLU_Pro` / `GPQA-Diamond` / `GPQA Diamond`）；`score` 0–100；`source` 为页面展示短名；`source_type` ∈ `official` / `third_party` / `aggregator`；`vendor_self_reported` 区分厂商自报与独立复现；`scope` 写清 SKU 对应程度；`confidence` ∈ high / medium / low。不写入 `sources[]`、不登记 `sources.json`，溯源在条目内 `url` / `scope`。
- **写入（4 个模型 7 条）**：

| 模型 id | benchmark | 分数 | source / url | source_type · vendor_self_reported | scope | confidence |
| --- | --- | --- | --- | --- | --- | --- |
| glm-5.3-flashx | MMLU_Pro | 87.25 | TokenHub PR #10 · github.com/Tencent/TokenHub-Vendor-Verifier/pull/10 | third_party · true | 完全对应：原厂基线表列 glm-5.3-flashx（接入点 open.bigmodel.cn，模型名 glm-5.3-flashx） | medium |
| glm-5.3-flashx | GPQA-Diamond | 88.55 | 同上 | third_party · true | 同上 | medium |
| kimi-k3.1-pro-highspeed | MMLU_Pro | 90.42 | TokenHub PR #10 · 同上 URL | third_party · true | 标准版 kimi-k3.1-pro 列（接入点 api.moonshot.cn，模型名 kimi-k3.1-pro）原厂基线；官方声明 Highspeed 与 K3.1 Pro 同智能（kimi.com/ai-models/kimi-k3-1-pro） | medium |
| kimi-k3.1-pro-highspeed | GPQA-Diamond | 93.43 | 同上 | third_party · true | 同上 | medium |
| doubao-seed-2.0-lite | GPQA Diamond | 88.4 | Seed2.0 官方 · seed.bytedance.com/seed2 | official · true | 对应 Seed2.0 Lite（0428）列；本站 SKU 0.6/3.6 与方舟现役常规价一致 | medium |
| doubao-seed-2.0-lite | GPQA Diamond | 88.0 | Epoch AI · epoch.ai/models/doubao-seed-2-0-lite-apr-2026 | third_party · false | Doubao Seed 2.0 Lite (Apr 2026) 即 0428，完全对应；独立复现，与官方 88.4 吻合 | medium |
| qwen3.7-flash | GPQA Diamond | 82 | Epoch AI · epoch.ai/models/qwen3-7-flash | third_party · false | Qwen3.7 Flash（2026-07-27，closed）完全对应；页面取整 82%（二手引 82.3%） | medium |

- **留空（5 个模型，`benchmarks={}` 且无 `benchmark_manual`，notes 末尾加 `SKU 说明：…`）**：
  - `qwen-flash`：阿里云官方文档确认 = 快照 `qwen-flash-2025-07-28`（Qwen3 系列 Flash），非 Qwen3.5 Flash → 无对应 benchmark。
  - `qwen-max`：= 快照 `qwen-max-2025-01-25`（千问 2.5 系列），非 Qwen3-Max / Thinking → 无对应 benchmark。
  - `qwen-plus`：= 快照 `qwen-plus-2025-12-01`（Qwen3 系列 Plus），非 Qwen3.6-Plus / 3.7-Plus（那两个另有独立条目）→ 无对应 benchmark。
  - `qwen3.8-flash`：可查的 GPQA Diamond 91.7 属 Qwen3.8-Flash-Next 模型卡（vendor 自报、同架构非同端点），不写入。
  - `doubao-seed-2.0-mini`：官方评测为 Seed2.0 Mini（0215），本站 SKU 为方舟现役 260428 LTS（价格 0.2/2.0，260215 已于 2026-10-22 下线），版本不一致，不写入。
- **核对结论（2026-12-29）**：
  - 采用：TokenHub-Vendor-Verifier PR #10 原厂基线（2026-12-20 更新，2026-12-21 合并；vendor 自报经第三方仓库复核，误差 ±2–4%，含独立 `glm-5.3-flashx` 与 `kimi-k3.1-pro` 列）、Kimi 官方页「Highspeed 与 K3.1 Pro 拥有完全相同的智能与能力」、Seed2.0 官方评测表（Seed2.0 Lite（0428）GPQA Diamond 88.4%）、Epoch AI 独立复现（Qwen3.7 Flash GPQA Diamond 82%、Doubao Seed 2.0 Lite (Apr 2026) 88%，CC BY 4.0）。
  - 不采用：`qwen3.8-flash` 的「AA/Vals MMLU-Pro 90.2」（AA 无该条分数、Vals MMLU-Pro 榜无 Qwen3.8 / 3.7 Flash，90.2% 实为 Gemini 3.8 Flash）；`qwen3.7-flash` 的「lmmarketcap MMLU-Pro 87 / GPQA 88.5」（页面 403 无法验证，且 88.5 与 Epoch 独立复现 82 矛盾）；智谱官方 6 项（表头只标 GLM-5.3-Flash，FlashX 无独立列，仅参证）。
- **周更保留**：`fetch_models.py` 的 `apply_parsed()` 不改 `benchmark_manual`；notes 重构时用 `SKU_NOTE_RE = r"SKU 说明：[^；]+"` 保留 `SKU 说明：…` 段（位置在 LMArena / AA 尾注之后）。
- **页面**：`bench_html()` 扩展后，有 `benchmark_manual` 的模型在 `.bench` 行显示 `benchmarks：manual MMLU_Pro 87.25（TokenHub PR #10） · GPQA-Diamond 88.55（TokenHub PR #10）`（模型卡与 `guide.html` 模型库共用；只展示，不影响任何分数）。

## 订阅价口径（data/subscriptions.json）

**方案 A（已采用）**：订阅价独立成 `data/subscriptions.json`，不塞进 `models.json` 的 `pricing.subscription` 字段。原因：订阅是「厂商 × 产品线 × 套餐档位」的维度（ChatGPT / Claude / 百炼 Token Plan / 千问办公 / 方舟 Agent Plan / 方舟 Coding Plan / GLM Coding Plan 各有 3-4 档），一个模型对不上一个套餐，且额度单位（Credits / 积分 / AFP / 用量窗口）互不通用。

字段契约（`data/subscriptions.schema.json`，draft 2020-12）：顶层 `{schema_version, updated_at, subscriptions[]}`；每条必填 `id`（slug）/ `vendor` / `product` / `plan` / `price`（number 或 null）/ `currency`（CNY | USD）/ `period`（month | quarter | year）/ `credits`（额度原文或 null）/ `notes` / `source_url` / `fetched_at`（带时区 ISO 8601）/ `confidence`（high | medium | low）/ `status`（verified | pending）。

维护规则：

- **人工核对，非自动抓取**：这些定价页多为 JS 渲染 / 按访问地区切币种 / 带登录态，自动抓容易错价；每条必须带官方 `source_url` 与 `fetched_at`，可回溯核对时间。`fetch_models.py` 与 `build_site.py` 都只做 schema 校验。
- **价格取官网月付标准价**（`period=month`）：新客首购、双 11、连续包月/季/年折扣只写 `notes`，不写进 `price`；`price` 查不到写 `null`、`status=pending`（不允许估算）。
- **范围**：只收个人版付费档（Free 档、团队版、企业版不进）；同一厂商多产品线（阿里云：百炼 Token Plan / 千问办公；火山引擎：Agent Plan / Coding Plan；智谱：国内站 / Z.AI 国际站）各自成条，`product` 字段区分。
- **不参与排名与 cost**：订阅额度不能换算成 token，不折算进 API 价格，页面只做「订阅对比」并注记与 API 是两套体系；USD 仅在展示时按 `FX_USD_CNY` 折人民币参考。
- **单条可信度**：`high`=官方页直接读到原币种数值；`medium`=官方页结构确认但存在地区币种 / 档位口径差异（如 OpenAI 页面按访问地区显示 SGD/SAR，USD 档位本次未直读；Z.AI 国际站页面与第三方对比页存在口径差）；`low`=仅第三方来源（当前无）。

2026-12-28 首版覆盖（25 条 / 5 家厂商）：

| 厂商 | 产品线 | 套餐（月付标准价） | 核对来源 |
| --- | --- | --- | --- |
| OpenAI | ChatGPT | Go $8、Plus $20、Pro $100 起（100 / 200 / 500 三档，含每月 $100 / $200 / $500 API credits）；`confidence=medium` | chatgpt.com/pricing |
| Anthropic | Claude | Pro $20（年付折合 $17/月）、Max $100（5× Pro）、Ultra $200（10× Pro、无 5 小时限制） | claude.com/pricing |
| 阿里云 | 百炼 Token Plan | Lite ¥39、Essential ¥79、Standard ¥139、Pro ¥312；首购首月 ¥19.5 / ¥39.5（截止 2026-12-31，写 notes）；Credits 20,000 / 45,000 / 80,000 / 200,000 | aliyun.com/benefit/scene/tokenplan |
| 阿里云 | 千问办公 | 个人基础版 ¥28、个人标准版 ¥98、个人高级版 ¥198；积分 500 / 2,000 / 4,000 每月 | help.aliyun.com/zh/qwenwork/personal-benefits |
| 火山引擎 | 方舟 Agent Plan | Small ¥40、Medium ¥200、Large ¥500、Max ¥1000；AFP 月额度 20,000 / 100,000 / 250,000 / 500,000 | volcengine.com/docs/82379/2366394 |
| 火山引擎 | 方舟 Coding Plan | Lite ¥40、Pro ¥200（刊例价；首购特惠 9.9 / 49.9 已于 2026-03-17 暂停）；官网未列固定积分额度，`credits=null` | docs.volcengine.com/docs/ark/coding-plan-personal-new-user-promotion |
| 智谱 | GLM Coding Plan | Lite ¥118、Pro ¥538、Max ¥1078（连续包月价；连包季 8 折、连包年 7 折写 notes）；每周积分 10,000 / 60,000 / 140,000 | bigmodel.cn/glm-coding/ |
| 智谱 | GLM Coding Plan（Z.AI 国际站） | Lite $18、Pro $72、Max $160（年付 7 折写 notes）；`confidence=medium` | z.ai/subscribe |

- 页面渲染：`guide.html` 的「订阅对比」区由 `render_subscription_table()` 生成，表格列 = 厂商 / 产品、套餐、月费（原币）、折合 ¥、额度与备注、官方定价页 + 单条置信度；不排序（按清单原始顺序），不改写数据。
- 更新方式：改 `data/subscriptions.json` 对应条目 + 刷新 `updated_at` → `python scripts/build_site.py`。

## 自动更新与部署

`.github/workflows/weekly.yml`：`cron: 0 4 * * 1` + 手动触发 → 装 `jsonschema` → `fetch_models.py`（真实抓取 8 家官方定价页 + LMArena / AA benchmark；AA 注入 secret `AA_API_KEY`，有 key 走官方 API、未配置或失败回退网页）→ **`ranking.py --verify`（校验已提交 rankings.json 自洽，不一致直接失败）** → `build_site.py`（校验/重算/校验/渲染 index 与归档）→ **显式判断暂存区 diff**，有变更才 `git commit` + `git push`（`permissions: contents: write`，bot 身份已 git config）。

部署方式是 **GitHub Pages 的 branch 部署**（仓库 `Settings → Pages → Deploy from a branch: main / (root)`）：push 后 Pages 自动发布。workflow 只 commit/push，不做 deploy，不调用 `actions/deploy-pages`。

## PWA 与手机桌面

站点是纯静态 PWA（`manifest.json` + `sw.js` + 图标），部署在 GitHub Pages（HTTPS），可直接添加到手机桌面。`manifest.json` 的 `start_url` 是 `./main.html`，从主屏图标打开直接进板块导航页。

### 添加到主屏幕

- **iOS Safari**：打开站点 → 底部「分享」→「添加到主屏幕」。桌面图标取自 `<link rel="apple-touch-icon" sizes="180x180" href="./icons/apple-touch-icon-v2.png">`，名称取页面 `<title>`。
- **Android Chrome**：右上角菜单 →「安装应用」或「添加到主屏幕」。需要 HTTPS（GitHub Pages 默认满足）且已注册 Service Worker；图标与名称取自 `manifest.json` 的 `icons` 与 `name` / `short_name`。

### 安卓 APK（可选，图标无白底蓝标）

- 华为等无 GMS 机型用浏览器「添加到桌面」会套白底 + 蓝标外壳；想要纯黑金图标可装 `download/llm-guide.apk`。
- 下载地址：`https://lisong2027.github.io/llm-guide/download/llm-guide.apk`（debug 签名，安装时需允许未知来源）。
- 工程在 `android/`（纯 Java WebView 壳，零依赖，包名 `io.github.lisong2027.llmguide`，打开 `main.html`，返回键走网页历史，站外链接跳系统浏览器）；启动图标由 `icons/icon-maskable-512-v2.png` 生成自适应图标（背景 `#0a0a0d`）。
- 构建：`.github/workflows/android.yml`（改 `android/**` 或手动触发）→ GitHub Actions 跑 `gradle assembleDebug` → 上传 artifact 并把 APK 复制到 `download/llm-guide.apk` 提交回 `main`，随 Pages 发布。
- 站点内容更新不用重装 APK；只有改 `android/` 里的图标、名称、启动地址才需重跑 workflow 并把新 APK 装一遍。

### 修改图标

1. 改设计：改 `scripts/make_icons.py` 里的 SVG（`SVG_ROUNDED` 圆角版 / `SVG_BLEED` 全出血版，maskable / apple-touch / favicon 共用，`ART_STACK` 与 `TEXT` 是共用构图），然后跑 `python scripts/make_icons.py`，一键重生成 `icons/icon-v2.svg`、`icon-192-v2.png`、`icon-512-v2.png`、`icon-maskable-512-v2.png`、`apple-touch-icon-v2.png`（180×180）与根目录 `favicon.ico` + `favicon-v2.ico`（16–256 多尺寸）。
2. 引用位置：`manifest.json` 的 `icons[]` 与 `start_url`；`scripts/build_site.py` 的 `head_links`（`rel="icon"` svg + ico、`rel="apple-touch-icon"`）。改完重跑 `python scripts/build_site.py`，并递增 `sw.js` 的 `CACHE_VERSION`。当前图标为黑金「模型指南」：近黑底 + 三根上升金柱 + 顶部星芒 + 金色渐变「模型指南」四字；图文整体收在以画布中心为心、r=204.8（80%）的安全圆内，Android maskable 圆形 / 圆角方形裁切都不切字。
3. 重新部署：push 到 `main` 后 GitHub Pages 自动发布。
4. 删除手机桌面上的旧图标，再按上面步骤重新添加。iOS 可能缓存旧图标：删旧图标重加；不生效就等缓存过期（或删掉 PWA 重装）。

### 本地打开

```bash
python -m http.server 8000          # 在仓库根目录执行
# 浏览器访问 http://localhost:8000
```

- 不要直接双击 `index.html`（`file://` 下 Service Worker 与 manifest 不生效，`http://localhost` 才被视为安全上下文）。
- 部署在 GitHub Pages 子路径（如 `https://<user>.github.io/<repo>/`）时，所有资源用相对路径（`./icons/...`、`./archive/...`），不要以 `/` 开头；归档页在 `archive/` 下用 `../` 回退。

### 自动更新

- 每周一北京时间 12:00（UTC `cron: 0 4 * * 1`）由 GitHub Actions 自动运行：`fetch_models.py`（真实抓取 8 家官方定价页 + LMArena / AA benchmark；`AA_API_KEY` 有则走官方 API、无则回退网页）→ `ranking.py --verify` → `build_site.py` → 有 diff 才 commit / push。
- 手动触发：GitHub 仓库 Actions 页 → weekly →「Run workflow」（`workflow_dispatch`）。
- 每次更新都会生成当日快照 `archive/YYYY-MM-DD.html`，首页底部有入口。
- `sw.js` 已开预缓存：`CACHE_VERSION = "v0.4.10-2026-12-29"`，预缓存 `./`、`./index.html`、`./main.html`、`./guide.html` 与 9 个板块页、`./manifest.json` 与 4 个图标（`archive/` 不预缓存）；activate 时删除同前缀旧缓存。HTML 导航网络优先、失败回退缓存（再回退 `./index.html`）；静态资源缓存优先。首页注册处监听 `controllerchange`，检测到新版本时弹出「有新版本，点此刷新」按钮（不自动刷新）。
- 发版或改静态资源时**必须递增 `sw.js` 的 `CACHE_VERSION`**，否则手机端会继续用旧缓存；`index.html`/`guide.html` 本身是网络优先，更新后刷新即可看到新版。
- 本地验证（Edge + Playwright，2026-12-28）：`python -m http.server 8123` 下加载首页→预缓存 8 项齐全（`caches.keys()` 仅 `llm-guide-v0.4.0-2026-12-28`）；断网 reload 首页与 `guide.html` 均从缓存渲染（Hero、攻略 7 类×11 面板、变更日志都在）；伪造 `llm-guide-v0.0.1-old` 后重装 SW，旧缓存被清、`other-app-cache` 等其他前缀缓存保留。

## 下一步（待实现）

1. 其余四维（速度 / 稳定性 / 生态 / 隐私）仍为初评，待接实测基准；`effect` 已由 benchmark 对齐分驱动 28/37 模型（LMArena 26 + AA 兜底 2），剩 9 个（`kimi-k3.1-pro-highspeed`、`qwen-max`、`qwen-plus`、`qwen3.8-flash`、`qwen3.7-flash`、`qwen-flash`、`doubao-seed-2.0-lite`、`doubao-seed-2.0-mini`、`glm-5.3-flashx`）沿用初评。Artificial Analysis 已接入（官方 API 优先 / 网页回退，17/37；AA 页面无豆包、qwen 泛称／3.7-flash／3.8-flash 等条目，覆盖到顶了），豆包系仍缺 benchmark；两套对齐常量（LMArena 87.9 / 58.2 / 1.036；AA 88.8 / 46.8 / 0.464）都由匹配模型一次性标定，覆盖变化或 benchmark 更新后应复核。
2. `fetch_models.py`：8 家 API 抓取源已接入（OpenAI / Anthropic / 阿里通义 / 火山方舟 / 智谱已补）；订阅价已独立为 `data/subscriptions.json`（方案 A，5 家 25 个套餐，人工核对，`guide.html` 已有「订阅对比」区）；25 个模型的 `context_window` 与 `privacy` 已补（见上节）；剩余：订阅价定期人工复核（或对稳定来源接自动抓取）、更多厂商、四维人工校准、AA 官方 API 已接入并实测（免费层端点 `/api/v2/language/models/free`，GitHub secret `AA_API_KEY` 已配置、Actions 实跑走 API 不走网页；key 到期需轮换）
3. `scenario_guides.json`（11 条）、`guides.json`（102 条，AI 草稿）与 `changelog.json`（30 条）待人工复核；`sw.js` 预缓存已上线，后续改静态资源记得递增 `CACHE_VERSION`。
4. 单模型通吃风险：路线 a（10 场景 cost 权重减半）曾把 11 榜 top1 分散到 4 个模型，effect 换 LMArena 对齐后变为 `glm-5.3-flash` 10 榜 + `qwen3.7-flash` 1 榜（cost），`glm-5.3-flash` 对齐 effect 88.5 + cost 72.4 双高。AA 兜底后 top1 格局未变。剩余可选：复核对齐常量，或调 `COST_PRICE_MAX_CNY` 让旗舰段在 cost 维也有区分度。
