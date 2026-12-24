// 서비스 워커 — 화면 파일과 교육과정 자료를 캐시해 두고, 네트워크가 안 될 때 꺼내 쓴다.
// 항상 네트워크를 먼저 시도하므로(network-first) 새 버전이 바로 보인다.
const CACHE = 'sugang-v1';
const SHELL = ['/', '/static/app.js', '/static/transcript.js', '/static/style.css',
  '/static/manifest.webmanifest', '/static/icon-192.png', '/api/years'];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL)).then(() => self.skipWaiting()));
});
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener('fetch', e => {
  const req = e.request;
  if (req.method !== 'GET') return;  // 판정(POST)은 캐시하지 않는다
  e.respondWith(fetch(req).then(res => {
    if (res.ok || res.type === 'opaque') {
      const copy = res.clone();
      caches.open(CACHE).then(c => c.put(req, copy));
    }
    return res;
  }).catch(() => caches.match(req, { ignoreSearch: true }).then(hit => hit || caches.match('/'))));
});
