// Service Worker 空壳：不拦截请求、不缓存 HTML/JSON，避免旧页面卡缓存。
// 后续再接预缓存清单、离线回退与版本化清理。
self.addEventListener("install", function (e) {
  self.skipWaiting();
});

self.addEventListener("activate", function (e) {
  e.waitUntil(self.clients.claim());
});

self.addEventListener("fetch", function (e) {
  /* 空壳：不拦截，交给网络 */
});
