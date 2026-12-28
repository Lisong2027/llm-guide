// 构建：data/models.json -> index.html / archive/YYYY-MM-DD.html / archive/index.html / sw.js
// 零依赖，Node >= 18。
import { readFile, writeFile, mkdir, readdir } from "node:fs/promises";
import { createHash } from "node:crypto";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { DIMENSIONS, totalScore } from "./score.mjs";
import { renderPage, renderArchiveList } from "./template.mjs";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const DATA_FILE = path.join(ROOT, "data", "models.json");
const ARCHIVE_DIR = path.join(ROOT, "archive");

const REQUIRED = ["id", "name", "vendor", "region", "scores", "pricing", "source", "confidence"];

function beijingDate(iso) {
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Shanghai",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date(iso));
}

function validate(data) {
  if (!data?.meta?.updatedAt) throw new Error("data/models.json 缺少 meta.updatedAt");
  if (!Array.isArray(data.models) || data.models.length === 0) throw new Error("data/models.json 缺少 models");
  const seen = new Set();
  for (const m of data.models) {
    for (const k of REQUIRED) if (m[k] === undefined) throw new Error(`模型 ${m.id || m.name || "?"} 缺少字段 ${k}`);
    if (seen.has(m.id)) throw new Error(`模型 id 重复: ${m.id}`);
    seen.add(m.id);
    if (!["cn", "global"].includes(m.region)) throw new Error(`模型 ${m.id} 的 region 只能是 cn / global`);
    for (const d of DIMENSIONS) {
      const v = m.scores[d.key];
      if (!Number.isFinite(v) || v < 0 || v > 100) throw new Error(`模型 ${m.id} 的 ${d.key} 分数须为 0-100 数字`);
    }
  }
}

function swSource(version, precache) {
  return `// 由 scripts/build.mjs 生成，请勿手改。版本随每次构建内容变化。
const VERSION = ${JSON.stringify(version)};
const PRECACHE = ${JSON.stringify(precache, null, 2)};

self.addEventListener("install", (e) => {
  e.waitUntil(
    caches.open(VERSION)
      .then((c) => c.addAll(PRECACHE))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== VERSION).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;
  if (new URL(req.url).origin !== self.location.origin) return;

  // 页面导航：网络优先，失败回退缓存（保证离线可开）
  if (req.mode === "navigate") {
    e.respondWith(
      fetch(req)
        .then((res) => {
          const copy = res.clone();
          caches.open(VERSION).then((c) => c.put(req, copy));
          return res;
        })
        .catch(async () => {
          return (
            (await caches.match(req, { ignoreSearch: true })) ||
            (await caches.match("./index.html")) ||
            Response.error()
          );
        })
    );
    return;
  }

  // 静态资源：缓存优先
  e.respondWith(
    caches.match(req).then(
      (cached) =>
        cached ||
        fetch(req).then((res) => {
          if (res.ok) {
            const copy = res.clone();
            caches.open(VERSION).then((c) => c.put(req, copy));
          }
          return res;
        })
    )
  );
});
`;
}

async function main() {
  const data = JSON.parse(await readFile(DATA_FILE, "utf8"));
  validate(data);

  const date = beijingDate(data.meta.updatedAt);
  const models = data.models
    .map((m) => ({ ...m, total: totalScore(m.scores) }))
    .sort((a, b) => b.total - a.total);

  const payload = { meta: data.meta, date, dims: DIMENSIONS, models };
  const stampBase = JSON.stringify(payload) + date;
  const stamp = `${date}-${createHash("sha1").update(stampBase).digest("hex").slice(0, 6)}`;

  // 1. 首页
  await writeFile(path.join(ROOT, "index.html"), renderPage({ payload, root: "./", date, stamp }), "utf8");

  // 2. 当日归档快照（同一天重复构建会覆盖为最新内容）
  await mkdir(ARCHIVE_DIR, { recursive: true });
  await writeFile(
    path.join(ARCHIVE_DIR, `${date}.html`),
    renderPage({ payload, root: "../", archived: date, date, stamp }),
    "utf8"
  );

  // 3. 归档索引
  const dates = (await readdir(ARCHIVE_DIR))
    .filter((f) => /^\d{4}-\d{2}-\d{2}\.html$/.test(f))
    .map((f) => f.replace(/\.html$/, ""))
    .sort()
    .reverse();
  await writeFile(path.join(ARCHIVE_DIR, "index.html"), renderArchiveList(dates), "utf8");

  // 4. Service Worker
  const precache = [
    "./",
    "./index.html",
    "./assets/css/style.css",
    "./assets/js/app.js",
    "./manifest.webmanifest",
    "./assets/icons/icon.svg",
    "./assets/icons/icon-192.png",
    `./archive/${date}.html`,
  ];
  await writeFile(path.join(ROOT, "sw.js"), swSource(stamp, precache), "utf8");

  console.log(`[build] 版本 ${stamp}`);
  console.log(`[build] 模型 ${models.length} 个（国内 ${models.filter((m) => m.region === "cn").length} / 国外 ${models.filter((m) => m.region === "global").length}）`);
  console.log(`[build] 输出 index.html, archive/${date}.html, archive/index.html, sw.js（归档共 ${dates.length} 个）`);
  console.log(`[build] Top3: ${models.slice(0, 3).map((m) => `${m.name} ${m.total.toFixed(1)}`).join(" | ")}`);
}

main().catch((err) => {
  console.error("[build] 失败:", err.message);
  process.exit(1);
});
