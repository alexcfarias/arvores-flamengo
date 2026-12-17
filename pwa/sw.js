/** sw.js — cache dos arquivos do app para abrir mesmo sem rede. Suba a versão a cada publicação. */
const CACHE = 'arvores-flamengo-v1';
const ASSETS = ['./', './index.html', './style.css', './app.js', './armazem.js', './guia.js', './pacote.js',
  './plantnet.js', './especies.json', './manifest.json', './icon.svg'];

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(CACHE).then((c) => c.addAll(ASSETS)));
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(caches.keys().then((nomes) => Promise.all(nomes.filter((n) => n !== CACHE).map((n) => caches.delete(n)))));
  self.clients.claim();
});

// Rede primeiro (pega a versão nova quando há internet), cache como reserva.
self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET' || new URL(req.url).origin !== self.location.origin) return;
  event.respondWith(
    fetch(req).then((r) => {
      const copia = r.clone();
      caches.open(CACHE).then((c) => c.put(req, copia));
      return r;
    }).catch(() => caches.match(req)),
  );
});
