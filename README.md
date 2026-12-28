# 大模型使用指南

个人用的静态站点 / PWA：收录国内外主流大模型，API 与订阅价格同页对比，按固定权重自动排名，每周一自动更新并归档。零依赖，纯 Node 脚本构建，直接跑在 GitHub Pages。

> **当前阶段：框架 + mock 数据。** `data/models.json` 里 `meta.mode = "mock"`，页面顶部有演示横幅，所有卡片带 MOCK 标记。没有任何真实抓取。

## 规则（已写进代码）

| 项 | 规则 |
| --- | --- |
| 收录范围 | 国内 + 国外模型都收（`region: "cn" \| "global"`） |
| 价格 | API（输入/输出，每百万 tokens）与订阅（月费）都要标，拿不到 → `null` → 显示「待核实」 |
| 排名权重 | 效果 45% · 性价比 30% · 速度 8% · 稳定性 8% · 生态 6% · 隐私 3%（`scripts/score.mjs` 唯一事实源） |
| 自动更新 | GitHub Actions `cron: 0 4 * * 1`（北京时间周一 12:00） |
| 归档 | 每次更新把当日快照写到 `archive/YYYY-MM-DD.html`（自包含，可离线打开） |
| 数据来源 | 只抓公开网页，遵守 robots.txt；每条记录带 `source` + `confidence`；拿不到标 `待核实` |

## 目录

```
data/models.json            模型数据（mock；未来由 update.mjs 写入）
scripts/score.mjs           六维权重 + 加权总分（build 与前端规则同源）
scripts/template.mjs        HTML 模板（骨架 + 静态文案）
scripts/build.mjs           构建：index.html / archive/YYYY-MM-DD.html / archive/index.html / sw.js
scripts/update.mjs          每周更新入口（mock 模式下空跑；文件头是真实抓取的契约）
scripts/serve.mjs           本地预览服务器
scripts/make-icons.py       重新生成 PWA 图标 PNG（Pillow）
assets/css/style.css        深空黑 + 青蓝紫霓虹 + 玻璃拟态，移动优先
assets/js/app.js            读内嵌 JSON → 筛选 / 排序 / 渲染卡片 / 注册 SW
manifest.webmanifest        PWA 清单
index.html / archive/ / sw.js   构建产物（提交进仓库，供 Pages 直接托管）
```

## 本地

```bash
node scripts/build.mjs        # 生成站点（幂等；同一天重复构建覆盖当天归档）
node scripts/serve.mjs        # http://127.0.0.1:4173/
node scripts/update.mjs       # mock 模式下只打印提示，不改数据
```

## 部署到 GitHub Pages

1. 仓库推到 GitHub，`Settings → Pages → Source` 选 `Deploy from a branch`，分支 `main`，目录 `/ (root)`。
2. 站点地址为 `https://<user>.github.io/<repo>/`，所有路径都是相对路径，子路径部署直接可用。
3. `weekly-update` workflow 默认就有 `contents: write` 权限（本文件已声明）；若仓库要求 PR 流程，在 `Settings → Actions → General` 允许 Actions 创建提交。
4. 也可以手动触发：`Actions → weekly-update → Run workflow`。

## 接真实数据时

1. 在 `scripts/update.mjs` 里按文件头契约实现抓取（robots.txt → 限速 → 解析 → 写 `data/models.json` → 更新 `meta.updatedAt`）。
2. 把 `meta.mode` 改为 `"live"`，页面演示横幅自动消失。
3. 跑 `node scripts/build.mjs`，检查 `archive/` 是否生成新快照。
4. 字段缺失/拿不到一律 `null`，`confidence` 标 `unverified`，前端自动显示「待核实」——不要估算。
