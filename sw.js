const CACHE_NAME = "obaveze-laptop-v20261203-150";
const CORE = [
  "./",
  "./index.html",
  "./manifest.json",
  "./icon-192.png",
  "./icon-512.png",
  "./logo-grawe-2021.png",
  "./fonts/SourceSans3-Regular.woff2",
  "./fonts/SourceSans3-It.woff2",
  "./fonts/SourceSans3-Medium.woff2",
  "./fonts/SourceSans3-Semibold.woff2",
  "./fonts/SourceSans3-Bold.woff2"
];

// Fresh copy from the server, past any cache on the way (a company proxy can keep an old index.html):
// a unique query string plus a revalidating request; the response is stored under the clean URL.
function fresh(url) {
  const u = new URL(url, self.location.href);
  u.searchParams.set("_fresh", Date.now().toString(36));
  return fetch(u.href, { cache: "reload", credentials: "same-origin" });
}
// A navigation must not be answered with a redirected response.
function plain(response) {
  return response.redirected
    ? new Response(response.body, { status: response.status, statusText: response.statusText, headers: response.headers })
    : response;
}

self.addEventListener("install", event => {
  self.skipWaiting();
  event.waitUntil(
    caches.open(CACHE_NAME).then(cache =>
      Promise.allSettled(CORE.map(url => fresh(url).then(r => { if (r.ok) return cache.put(url, plain(r)); })))
    )
  );
});

self.addEventListener("activate", event => {
  event.waitUntil(
    (async () => {
      const keys = await caches.keys();
      await Promise.all(
        keys
          // Samo stare verzije ove (laptop) aplikacije; keš drugih aplikacija na istom domenu ostaje.
          .filter(key => key.startsWith("obaveze-laptop-") && key !== CACHE_NAME)
          .map(key => caches.delete(key))
      );
      await self.clients.claim();
    })()
  );
});

self.addEventListener("message", event => {
  if (event.data === "SKIP_WAITING") self.skipWaiting();
});

self.addEventListener("fetch", event => {
  const req = event.request;
  if (req.method !== "GET") return;

  const url = new URL(req.url);

  // Never try to cache third-party resources here.
  if (url.origin !== self.location.origin) return;

  // For page navigation and index.html:
  // network first, cache only as an offline fallback.
  if (req.mode === "navigate" || url.pathname.endsWith("/index.html") || url.pathname.endsWith("/")) {
    event.respondWith(
      fresh(url.pathname.endsWith("/index.html") ? req.url : new URL("./index.html", self.location.href).href)
        .then(plain)
        .then(response => {
          if (response && response.ok) {
            const copy = response.clone();
            caches.open(CACHE_NAME).then(cache => cache.put("./index.html", copy));
          }
          return response;
        })
        .catch(async () => {
          return (await caches.match("./index.html")) || (await caches.match("./"));
        })
    );
    return;
  }

  // For local static files:
  // use cache, but refresh it from the network when available.
  event.respondWith(
    caches.match(req).then(cached => {
      const network = fetch(req, { cache: "no-cache" })
        .then(response => {
          if (response && response.ok) {
            const copy = response.clone();
            caches.open(CACHE_NAME).then(cache => cache.put(req, copy));
          }
          return response;
        })
        .catch(() => cached);

      return cached || network;
    })
  );
});
