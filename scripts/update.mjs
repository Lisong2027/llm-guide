// 每周一北京时间 12:00 由 GitHub Actions 触发（cron: 0 4 * * 1，UTC 04:00 = 北京时间 12:00）。
// 当前阶段（meta.mode === "mock"）：不抓取任何外部数据，仅占位，退出码 0。
//
// 接入真实数据时必须遵守的契约：
//   1. 只抓取公开网页；请求前读取并遵守目标站点 robots.txt，被禁止的路径直接跳过；
//   2. 带明确 UA、限速、失败重试有限次；单个源失败不得清空已有数据；
//   3. 每个字段记录来源 URL、抓取时间、置信度（high / medium / low / unverified）；
//   4. 拿不到的价格或参数一律置 null，前端显示「待核实」，禁止估算或编造；
//   5. 更新完成后写回 meta.updatedAt（北京时间 ISO 字符串），由 scripts/build.mjs 重新生成站点。
import { readFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const DATA_FILE = path.join(ROOT, "data", "models.json");

const data = JSON.parse(await readFile(DATA_FILE, "utf8"));

if (data.meta?.mode === "mock") {
  console.log("[update] 当前为 mock 模式：跳过抓取，不修改数据。");
  console.log("[update] 接入真实数据源后，本脚本将按文件头契约抓取并写回 data/models.json。");
  process.exit(0);
}

console.error("[update] 真实数据抓取尚未实现。请实现后再把 meta.mode 改为 live。");
process.exit(1);
