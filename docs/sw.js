/* A股情绪看板 PWA Service Worker：网络优先，断网回退最近一次缓存（同源，适配 /stock_monitor/ 子路径） */
const CACHE = 'stock-monitor-pages-v2-20261230-v4';
const CORE = [
  './',
  './index.html',
  './local.html',
  './manifest.webmanifest',
  './manifest.local.webmanifest',
  './icons/icon-192.png',
  './icons/icon-512.png',
  './icons/icon-maskable-512.png',
  './icons/apple-touch-icon.png',
  './icons/favicon-32.png'
];

self.addEventListener('install', event => {
  event.waitUntil((async () => {
    const cache = await caches.open(CACHE);
    await cache.addAll(CORE);
    try {
      const r = await fetch('./daily_sentiment_trend.csv', { cache: 'no-store' });
      if (r && r.ok) await cache.put('./daily_sentiment_trend.csv', r.clone());
    } catch (_) {}
    await self.skipWaiting();
  })());
});

self.addEventListener('activate', event => {
  event.waitUntil((async () => {
    const keys = await caches.keys();
    await Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k)));
    await self.clients.claim();
  })());
});

self.addEventListener('fetch', event => {
  const req = event.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  event.respondWith((async () => {
    const cache = await caches.open(CACHE);
    const isData = url.pathname.endsWith('/daily_sentiment_trend.csv');
    const isNav = req.mode === 'navigate';
    const isLocalNav = url.pathname.endsWith('/local.html');
    try {
      const resp = await fetch((isData || isNav) ? new Request(req, { cache: 'no-store' }) : req);
      if (resp && resp.ok) {
        if (isData) {
          await cache.put('./daily_sentiment_trend.csv', resp.clone());
        } else if (isNav) {
          await cache.put(isLocalNav ? './local.html' : './index.html', resp.clone());
        } else if (url.pathname.endsWith('/index.html') || url.pathname.endsWith('/local.html') || url.pathname.endsWith('/manifest.webmanifest') || url.pathname.endsWith('/manifest.local.webmanifest') || url.pathname.includes('/icons/')) {
          await cache.put(req, resp.clone());
        }
      }
      return resp;
    } catch (_) {
      if (isData) {
        const c = await cache.match('./daily_sentiment_trend.csv');
        if (c) return c;
      }
      if (isNav) {
        const c = (await cache.match(isLocalNav ? './local.html' : './index.html')) || (await cache.match('./'));
        if (c) return c;
      }
      const c = await cache.match(req, { ignoreSearch: true });
      if (c) return c;
      return Response.error();
    }
  })());
});
