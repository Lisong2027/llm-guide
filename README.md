# 大模型使用指南

个人用静态站点 / PWA：收录国内外大模型，API 与订阅价格同页对比，按权重排名，每周一 12:00（北京时间）自动更新并归档。

> **当前阶段：仓库骨架。** 只有目录、占位文件、数据契约（JSON Schema）与 3 条 mock 数据，没有业务逻辑。`scripts/fetch_models.py` 与 `scripts/build_site.py` 只做占位/校验。

## 目录

```
index.html                     占位首页（后续由 build_site.py 生成）
manifest.json                  PWA 清单
icons/                         占位图标（icon.svg / icon-192.png / icon-512.png）
archive/                       历史版本快照，命名 archive/YYYY-MM-DD.html（当前仅 .gitkeep）
data/
  models.json                  模型数据（3 条 MOCK 占位）
  models.schema.json           模型数据契约（JSON Schema draft 2020-12）
  rankings.json                排名占位（scenario / weights / scores / rank / computed_at / sources）
  scenarios.json               场景占位（general 默认场景 + 默认权重）
scripts/
  fetch_models.py              抓取入口（占位；文件头写明 robots.txt / 来源 / 置信度等契约）
  build_site.py                构建入口（占位；目前只做 schema 校验）
.github/workflows/weekly.yml   每周一 04:00 UTC（北京时间 12:00）触发
```

## 校验与运行

```bash
pip install jsonschema                  # 本地需要（GitHub Actions 里已自动安装）
python scripts/build_site.py            # 读 schema 校验 models.json，通过则退出 0
python scripts/fetch_models.py          # 占位：打印跳过，退出 0
```

## data/models.json 字段契约

完整定义见 `data/models.schema.json`（`additionalProperties: false`，多写未声明字段会校验失败）。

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
| `benchmarks` | object | `{基准名: 分数\|null}`，可为空对象 `{}` |
| `sources` | array | `[{url, title?}]`，`url` 必填且为 http(s) |
| `fetched_at` | date-time \| null | 抓取时间，ISO 8601 带时区 |
| `confidence` | `high` \| `medium` \| `low` | 置信度 |
| `status` | `verified` \| `pending` | `pending` = 存在待核实字段（对应「待核实」） |
| `notes` | string（可选） | 备注 |

顶层结构：`{ schema_version, updated_at, models[] }`。

已知取舍：`currency` 是模型级单一币种；以后若同一模型 API 与订阅币种不同，需要把 `currency` 下移到 `pricing` 各分支（改 schema 的版本号即可）。

## rankings.json 约定（占位）

`{ rankings: [{ scenario, weights{}, scores{model_id: 分数}, rank{model_id: 名次}, computed_at, sources[] }] }`。
当前只有一条 `scenario = "general"` 的空占位；`scenarios.json` 里的 `general` 带默认权重（效果 0.45 / 性价比 0.30 / 速度 0.08 / 稳定性 0.08 / 生态 0.06 / 隐私 0.03）。

## 自动更新

`.github/workflows/weekly.yml`：`cron: 0 4 * * 1` + 手动触发 → 装 `jsonschema` → 跑 `fetch_models.py` → 跑 `build_site.py` → 有变更才 commit & push。部署走 GitHub Pages（`main` 分支根目录）。

## 下一步（待实现）

1. `fetch_models.py`：按文件头契约抓取公开页面（robots.txt、限速、来源、置信度、缺失→`pending`）并写回 `data/models.json`。
2. `build_site.py`：生成 `index.html` 与当日 `archive/YYYY-MM-DD.html` 快照。
3. 评分与排名：读 `scenarios.json` / `models.json` 计算并写入 `rankings.json`。
