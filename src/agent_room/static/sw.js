// Service worker: keeps the room's own static files (shell, styles, script, icons) for a fast
// start and offline launch. It NEVER stores anything from /api/: room data, tokens and the live
// stream always go straight to the network.
// v4: smooth crew strip (v3 was robot icons). A new name makes installed apps drop the old shell.
const CACHE = "agent-room-shell-v4";
const NEVER_CACHE = ["/api/"];
const SHELL = [
  "/", "/manifest.webmanifest",
  "/static/icons/robot-192-v1.png", "/static/icons/robot-512-v1.png",
  "/static/icons/robot-apple-touch-180-v1.png", "/static/icons/robot-v1.svg",
];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  const url = new URL(req.url);
  // Only same-origin GETs for static files. Everything else is left alone.
  if (req.method !== "GET" || url.origin !== self.location.origin) return;
  if (NEVER_CACHE.some((prefix) => url.pathname.startsWith(prefix))) return;
  if (req.headers.has("Authorization")) return;

  if (url.pathname.startsWith("/static/")) {
    // Versioned files (?v=hash): the cached copy is always right.
    event.respondWith(
      caches.match(req).then((hit) => hit || fetch(req).then((res) => {
        if (res.ok) caches.open(CACHE).then((cache) => cache.put(req, res.clone()));
        return res;
      }))
    );
    return;
  }

  if (req.mode === "navigate" || url.pathname === "/" || url.pathname === "/manifest.webmanifest") {
    // Shell: network first so updates land at once; cached copy only when offline.
    event.respondWith(
      fetch(req).then((res) => {
        if (res.ok) caches.open(CACHE).then((cache) => cache.put(url.pathname === "/" || req.mode === "navigate" ? "/" : req, res.clone()));
        return res;
      }).catch(() => caches.match(req.mode === "navigate" ? "/" : req))
    );
  }
});
