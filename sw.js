// Minimal service worker so Android Chrome detects the site as installable.
// No caching — this is a static Jekyll site served by GitHub Pages.
self.addEventListener("install", function (event) {
  self.skipWaiting();
});

self.addEventListener("activate", function (event) {
  event.waitUntil(self.clients.claim());
});

self.addEventListener("fetch", function (event) {
  // Always fetch pages from the network so recipe tag changes show at once.
  if (event.request.mode === "navigate") {
    event.respondWith(fetch(event.request, { cache: "no-store" }));
    return;
  }
  // Pass through — let the browser/network handle everything else.
  event.respondWith(fetch(event.request));
});