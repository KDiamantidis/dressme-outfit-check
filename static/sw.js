// dressme service worker: makes the page installable and opens the last copy when offline.
// Network first, so a new version is always used when online. API calls are never cached.
const CACHE = "dressme-shell-v10";
const SHELL = ["/", "/about", "/static/about.js", "/static/style.css", "/static/conflict.js", "/static/app.js", "/static/fonts/cormorant-garamond.woff2", "/static/fonts/cormorant-garamond-italic.woff2", "/static/fonts/jost.woff2"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin || url.pathname.startsWith("/api/")) return;
  e.respondWith(
    fetch(e.request, { cache: "no-cache" }) // always ask the server (cheap 304 when unchanged)
      .then((res) => {
        if (res.ok && SHELL.includes(url.pathname)) {
          const copy = res.clone();
          caches.open(CACHE).then((c) => c.put(e.request, copy));
        }
        return res;
      })
      .catch(() => caches.match(e.request).then((hit) => hit || (e.request.mode === "navigate" ? caches.match("/") : Response.error()))),
  );
});
