// Opens TFS on a phone when the computer does not answer: from the saved copy if the phone has one, else with TFS's own page.
// This cache holds only that page and its styles, never the dashboard or any data.
const CACHE = "tfs-offline";
const OFFLINE = "/offline.html";
// index.html makes this cache in an installed phone app only. src/copy.ts keeps the last answers in it, and its limits.
const COPY = "tfs-copy";
// A sleeping computer never answers, so the page shows after this wait. A phone with a copy waits less.
const WAIT_MS = 10000;
const COPY_WAIT_MS = 4000;

const assetsIn = (text) => [...text.matchAll(/\/assets\/[^"'`()\s]+/g)].map((match) => match[0]);
const sentAt = (answer) => Date.parse(answer.headers.get("date"));

/** Keep a page with its scripts, styles, fonts and pictures. Skip the work when the page has not changed. */
async function keepPage(name, path) {
  const page = await fetch(path, { cache: "no-cache" });
  if (!page.ok) return;
  const cache = await caches.open(name);
  const html = await page.clone().text();
  const kept = await cache.match(path);
  if (kept && (await kept.text()) === html) return;
  const files = assetsIn(html);
  for (const file of files.filter((each) => /\.(css|js)$/.test(each))) {
    files.push(...assetsIn(await (await fetch(file)).text()));
  }
  await cache.addAll([...new Set(files)]);
  await cache.put(path, page.clone());
  for (const request of await cache.keys()) {
    const each = new URL(request.url).pathname;
    // Answers from before an update may not fit the new app.
    const fits = each.startsWith("/api/") && sentAt(await cache.match(request)) > sentAt(page) - 60000;
    if (each !== path && !files.includes(each) && !fits) await cache.delete(request);
  }
}

/** A kept page with a mark on it, so it knows why it shows. */
async function marked(page, mark) {
  const html = (await page.clone().text()).replace("<html", `<html ${mark}`);
  return new Response(html, { headers: { "Content-Type": "text/html; charset=utf-8" } });
}

/** Ask TFS first. Show a kept page when the network fails, Serve finds TFS stopped, or nothing answers. */
async function open(request) {
  const copy = new URL(request.url).pathname === "/" ? await caches.match("/", { cacheName: COPY }) : undefined;
  const page = copy ?? (await caches.match(OFFLINE));
  const show = (stopped) => (copy ? marked(copy, "data-copy") : stopped ? marked(page, "data-stopped") : page);
  const network = fetch(request).then(
    async (response) => {
      // The computer removed this phone.
      if (response.status === 401 || response.status === 403) await caches.delete(COPY);
      return page && response.status >= 502 && response.status <= 504 ? show(true) : response;
    },
    (error) => (page ? show() : Promise.reject(error)),
  );
  if (!page) return network;
  return Promise.race([network, new Promise((resolve) => setTimeout(() => resolve(show()), copy ? COPY_WAIT_MS : WAIT_MS))]);
}

self.addEventListener("install", (event) => {
  event.waitUntil(keepPage(CACHE, OFFLINE).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((names) => Promise.all(names.filter((name) => name !== CACHE && name !== COPY).map((name) => caches.delete(name))))
      .then(() => self.clients.claim()),
  );
});

// index.html asks for this each time the installed phone app opens.
self.addEventListener("message", (event) => {
  event.waitUntil(keepPage(COPY, "/").catch(() => undefined));
});

// Written by src/tfs/web/messages.py. Phones show every message they get, so this never skips one.
// The hash is the page to open. The morning message has none, because it opens its own sheet.
self.addEventListener("push", (event) => {
  const { title, body, hash } = event.data.json();
  event.waitUntil(self.registration.showNotification(title, { body, icon: "/icon-192.png", tag: hash ? title : "morning", data: hash }));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const hash = event.notification.data;
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then(async ([app]) => {
      if (!app) return self.clients.openWindow(hash ? `/${hash}` : "/?morning");
      await app.focus();
      app.postMessage(hash ?? "morning");
    }),
  );
});

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.mode === "navigate") {
    event.respondWith(open(request));
    // After an update the offline page may have changed, so each visit checks it.
    event.waitUntil(keepPage(CACHE, OFFLINE).catch(() => undefined));
  } else if (request.method === "GET" && new URL(request.url).pathname.startsWith("/assets/")) {
    // Built files have a content hash in their name, so a kept copy is never out of date.
    event.respondWith(caches.match(request).then((kept) => kept ?? fetch(request)));
  }
});
