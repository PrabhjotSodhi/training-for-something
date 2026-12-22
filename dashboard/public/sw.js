// Shows TFS's own page when a phone cannot reach the computer.
// The cache holds only that page and its styles, never the dashboard or any data.
const CACHE = "tfs-offline";
const OFFLINE = "/offline.html";
// A sleeping computer never answers, so the page shows after this wait.
const WAIT_MS = 10000;

const assetsIn = (text) => [...text.matchAll(/\/assets\/[^"'()\s]+/g)].map((match) => match[0]);

/** Keep the current offline page, its styles and fonts. Skip the work when the page has not changed. */
async function keepOfflinePage() {
  const cache = await caches.open(CACHE);
  const page = await fetch(OFFLINE, { cache: "no-cache" });
  if (!page.ok) return;
  const html = await page.clone().text();
  const kept = await cache.match(OFFLINE);
  if (kept && (await kept.text()) === html) return;
  const files = assetsIn(html);
  for (const style of files.filter((file) => file.endsWith(".css"))) {
    files.push(...assetsIn(await (await fetch(style)).text()));
  }
  await cache.addAll(files);
  await cache.put(OFFLINE, page);
  for (const request of await cache.keys()) {
    const path = new URL(request.url).pathname;
    if (path !== OFFLINE && !files.includes(path)) await cache.delete(request);
  }
}

/** The offline page, marked so it says TFS is stopped. */
async function stopped(page) {
  const html = (await page.text()).replace("<html", "<html data-stopped");
  return new Response(html, { headers: { "Content-Type": "text/html; charset=utf-8" } });
}

/** Ask TFS first. Show the offline page when the network fails, Serve finds TFS stopped, or nothing answers. */
async function open(request) {
  const page = await caches.match(OFFLINE);
  const network = fetch(request).then(
    (response) => (page && response.status >= 502 && response.status <= 504 ? stopped(page) : response),
    (error) => page ?? Promise.reject(error),
  );
  if (!page) return network;
  return Promise.race([network, new Promise((resolve) => setTimeout(() => resolve(page), WAIT_MS))]);
}

self.addEventListener("install", (event) => {
  event.waitUntil(keepOfflinePage().then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((names) => Promise.all(names.filter((name) => name !== CACHE).map((name) => caches.delete(name))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.mode === "navigate") {
    event.respondWith(open(request));
    // After an update the offline page may have changed, so each visit checks it.
    event.waitUntil(keepOfflinePage().catch(() => undefined));
  } else if (request.method === "GET" && new URL(request.url).pathname.startsWith("/assets/")) {
    // Built files have a content hash in their name, so a kept copy is never out of date.
    event.respondWith(caches.match(request).then((kept) => kept ?? fetch(request)));
  }
});
