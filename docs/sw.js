/* A股情绪看板 PWA Service Worker：只缓存静态页面壳，不缓存行情数据；行情按需从 CNB/GitCode 或本地导入获取 */
const CACHE = 'stock-monitor-pages-static-v7';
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
  // 不缓存行情数据（CSV 等），由页面按数据源即时获取或本地缓存管理
  if (/\.(csv|json)$/i.test(url.pathname)) return;

  event.respondWith((async () => {
    const cache = await caches.open(CACHE);
    const isNav = req.mode === 'navigate';
    const isLocalNav = url.pathname.endsWith('/local.html');
    try {
      const resp = await fetch(isNav ? new Request(req, { cache: 'no-store' }) : req);
      if (resp && resp.ok) {
        try {
          if (isNav) await cache.put(isLocalNav ? './local.html' : './index.html', resp.clone());
          else if (url.pathname.endsWith('/index.html') || url.pathname.endsWith('/local.html') ||
                   url.pathname.endsWith('/manifest.webmanifest') || url.pathname.endsWith('/manifest.local.webmanifest') ||
                   url.pathname.includes('/icons/')) await cache.put(req, resp.clone());
        } catch (_) {}
      }
      return resp;
    } catch (_) {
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
