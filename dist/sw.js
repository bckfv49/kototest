// Bump CACHE whenever any precached file changes, so clients drop stale copies.
const CACHE = 'kototest-v3';
const ASSETS = [
  './',
  './index.html',
  './nunito.woff2',
  './manifest.webmanifest',
  './icon.svg',
  './icon-192.png',
  './icon-512.png',
  './OFL.txt',
];
// On a slow connection, give up on the network and serve the cached game.
const NAV_TIMEOUT_MS = 3000;
const scopePath = new URL(self.registration.scope).pathname;

self.addEventListener('install', event => {
  event.waitUntil(
    caches.open(CACHE)
      .then(cache => cache.addAll(ASSETS))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', event => {
  event.waitUntil(
    caches.keys()
      .then(keys => Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

function isGamePage(url) {
  return url.pathname === scopePath || url.pathname === scopePath + 'index.html';
}

function withTimeout(promise, ms) {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error('timeout')), ms);
    promise.then(
      value => { clearTimeout(timer); resolve(value); },
      error => { clearTimeout(timer); reject(error); }
    );
  });
}

async function handleGamePage(event) {
  const cache = await caches.open(CACHE);
  const network = fetch(event.request).then(res => {
    // Only the game page may refresh the cached shell.
    if (res.ok && res.type === 'basic') cache.put('./index.html', res.clone());
    return res;
  });
  // Keep the refresh alive even if the timeout wins the race.
  event.waitUntil(network.catch(() => {}));
  try {
    return await withTimeout(network, NAV_TIMEOUT_MS);
  } catch {
    const cached = await cache.match('./index.html');
    if (cached) return cached;
    return network;
  }
}

async function handleAsset(request) {
  const cached = await caches.match(request);
  if (cached) return cached;
  const res = await fetch(request);
  if (res.ok && res.type === 'basic') {
    const cache = await caches.open(CACHE);
    cache.put(request, res.clone());
  }
  return res;
}

self.addEventListener('fetch', event => {
  const req = event.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  if (req.mode === 'navigate' && isGamePage(url)) {
    event.respondWith(handleGamePage(event));
    return;
  }
  event.respondWith(handleAsset(req));
});
