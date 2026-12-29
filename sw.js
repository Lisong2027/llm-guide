// Service Worker：预缓存壳资源 + 版本化清理；HTML 网络优先（回退缓存），静态资源缓存优先。
// 改 index/guide/manifest/图标 或发布新版时，递增 CACHE_VERSION（旧缓存会在 activate 时清掉）。
var CACHE_PREFIX = "llm-guide-";
var CACHE_VERSION = "v0.4.7-2026-12-29";
var CACHE_NAME = CACHE_PREFIX + CACHE_VERSION;

// 预缓存清单：archive/ 归档快照不预缓存（按需走网络）。
var PRECACHE = [
  "./main.html",
  "./sg.html",
  "./combo.html",
  "./ecommerce.html",
  "./picks.html",
  "./price.html",
  "./subs.html",
  "./models.html",
  "./weights.html",
  "./changelog.html",
  "./",
  "./index.html",
  "./guide.html",
  "./manifest.json",
  "./icons/icon.svg?v=26",
  "./icons/icon-192.png?v=26",
  "./icons/icon-512.png?v=26",
  "./icons/icon-maskable-512.png?v=26",
  "./favicon.ico?v=26",
  "./icons/apple-touch-icon.png?v=26",
  "./assets/hero-city.jpg"
];

self.addEventListener("install", function (e) {
  e.waitUntil(
    caches
      .open(CACHE_NAME)
      .then(function (cache) {
        return cache.addAll(
          PRECACHE.map(function (url) {
            return new Request(url, { cache: "reload" });
          })
        );
      })
      .then(function () {
        return self.skipWaiting();
      })
  );
});

self.addEventListener("activate", function (e) {
  e.waitUntil(
    caches
      .keys()
      .then(function (keys) {
        return Promise.all(
          keys.map(function (key) {
            if (key.indexOf(CACHE_PREFIX) === 0 && key !== CACHE_NAME) {
              return caches.delete(key);
            }
          })
        );
      })
      .then(function () {
        return self.clients.claim();
      })
  );
});

self.addEventListener("fetch", function (e) {
  var req = e.request;
  if (req.method !== "GET") return;
  var url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  var accept = req.headers.get("accept") || "";
  if (req.mode === "navigate" || accept.indexOf("text/html") !== -1) {
    e.respondWith(networkFirst(req));
  } else {
    e.respondWith(cacheFirst(req));
  }
});

// HTML：网络优先，失败时回退到本页缓存，再回退到预缓存的首页。
function networkFirst(req) {
  return fetch(req).catch(function () {
    return caches.match(req, { ignoreSearch: true }).then(function (hit) {
      return hit || caches.match("./index.html");
    });
  });
}

// 静态资源（图标 / manifest 等）：缓存优先，未命中走网络并写入当前版本缓存。
function cacheFirst(req) {
  return caches.match(req, { ignoreSearch: true }).then(function (hit) {
    if (hit) return hit;
    return fetch(req).then(function (res) {
      if (res && res.ok && res.type === "basic") {
        var copy = res.clone();
        caches.open(CACHE_NAME).then(function (cache) {
          cache.put(req, copy);
        });
      }
      return res;
    });
  });
}
