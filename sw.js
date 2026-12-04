const CACHE_NAME = "obaveze-laptop-v20261204-155";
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

// Version number of an index.html ("v150 · ..." -> 150); 0 if not found.
function versionOf(html) {
  const m = /const APP_VERSION="v(\d+)/.exec(html || "");
  return m ? Number(m[1]) : 0;
}
// Never go back to an older app: if the network (e.g. a company proxy that ignores
// query strings) returns an older index.html than the one already kept, keep the newer one.
async function newestIndex(response) {
  const html = await response.text();
  const kept = (await caches.match("./index.html")) || (await caches.match("./"));
  if (kept) {
    const keptHtml = await kept.clone().text();
    const nv = versionOf(html), kv = versionOf(keptHtml);
    if (nv && kv && nv < kv) return { html: keptHtml, fresh: false };
  }
  return { html, fresh: true };
}
function htmlResponse(html) {
  return new Response(html, { status: 200, headers: { "Content-Type": "text/html; charset=utf-8" } });
}

self.addEventListener("install", event => {
  self.skipWaiting();
  event.waitUntil(
    caches.open(CACHE_NAME).then(cache =>
      Promise.allSettled(CORE.map(url => fresh(url).then(async r => {
        if (!r.ok) return;
        if (url === "./" || url === "./index.html") {
          const best = await newestIndex(plain(r));
          return cache.put(url, htmlResponse(best.html));
        }
        return cache.put(url, plain(r));
      })))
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
  // Dijagnostika za „Provjeri ažuriranje“: šta daje mreža, a šta je sačuvano na računaru.
  if (event.data && event.data.type === "DIAG" && event.ports && event.ports[0]) {
    event.waitUntil((async () => {
      const out = { worker: self.location.pathname.split("/").pop(), cache: CACHE_NAME, network: "", kept: "" };
      try { const r = await fresh(new URL("./index.html", self.location.href).href); out.network = r.ok ? "v" + (versionOf(await r.text()) || "?") : "greška " + r.status; }
      catch (e) { out.network = "nedostupna"; }
      try { const k = (await caches.match("./index.html")) || (await caches.match("./")); out.kept = k ? "v" + (versionOf(await k.text()) || "?") : "nema"; } catch (e) { out.kept = "?"; }
      event.ports[0].postMessage(out);
    })());
  }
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
        .then(async response => {
          if (!response || !response.ok) return response;
          const best = await newestIndex(response);
          if (best.fresh) {
            const cache = await caches.open(CACHE_NAME);
            await cache.put("./index.html", htmlResponse(best.html));
          }
          return htmlResponse(best.html);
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
