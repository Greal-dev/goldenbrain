// Service worker : l'interface s'ouvre sans l'ordinateur. Aucune donnée ici, jamais `/api/`.
const CACHE = 'gb-interface';
const PARTAGE = 'gb-partage';
const FICHIERS = [
  '/', '/app.css', '/mobile.css', '/demarrage.js', '/core.js', '/detail.js', '/lists.js', '/glisser.js', '/links.js',
  '/mobile.js', '/mobile-base.js', '/mobile-saisie.js', '/mobile-ecrans.js', '/mobile-fichiers.js', '/mobile-appareil.js',
  '/manifest.webmanifest', '/icone-192.png',
];
const DELAI = 4000;
let muetJusqua = 0; // l'ordinateur vient de se taire : les fichiers suivants n'attendent pas à leur tour

self.addEventListener('install', (ev) => {
  ev.waitUntil(caches.open(CACHE).then((c) => c.addAll(FICHIERS.map((f) => new Request(f, { cache: 'reload' })))).then(() => self.skipWaiting()));
});
self.addEventListener('activate', (ev) => { ev.waitUntil(self.clients.claim()); });

async function reseauDabord(requete, chemin) {
  const cache = await caches.open(CACHE);
  const garde = await cache.match(chemin);
  if (garde && Date.now() < muetJusqua) return garde;
  try {
    const signal = garde ? AbortSignal.timeout(DELAI) : undefined;
    const r = await fetch(requete.url, { signal, credentials: 'same-origin', cache: 'no-cache' });
    if ([502, 503, 504].includes(r.status)) throw new Error('relais sans ordinateur');
    if (r.ok) await cache.put(chemin, r.clone()); // un refus (401) passe tel quel et ne se garde pas
    return r;
  } catch (e) {
    if (!garde) throw e;
    muetJusqua = Date.now() + 10000;
    return garde;
  }
}

// Partage : gardé le temps que l'application s'ouvre, puis effacé par elle.
async function garderPartage(requete) {
  await caches.delete(PARTAGE);
  try {
    const d = await requete.formData();
    const boite = await caches.open(PARTAGE);
    const texte = ['titre', 'texte', 'adresse'].map((k) => d.get(k)).filter((x, i, t) => x && t.indexOf(x) === i).join('\n');
    if (texte) await boite.put('/partage/texte', new Response(texte));
    let n = 0;
    for (const f of d.getAll('fichiers')) {
      await boite.put('/partage/' + n++, new Response(f, {
        headers: { 'X-Nom': encodeURIComponent(f.name), 'Content-Type': f.type || 'application/octet-stream' },
      }));
    }
  } catch { /* partage illisible : l'application s'ouvre quand même */ }
  return Response.redirect('/#/partage', 303);
}

self.addEventListener('fetch', (ev) => {
  const url = new URL(ev.request.url);
  if (url.origin !== location.origin || url.pathname.startsWith('/api/')) return;
  if (ev.request.method === 'POST' && url.pathname === '/partage') { ev.respondWith(garderPartage(ev.request)); return; }
  if (ev.request.method === 'GET' && FICHIERS.includes(url.pathname)) ev.respondWith(reseauDabord(ev.request, url.pathname));
});

// La notification arrive vide : le téléphone ne dit que cela.
self.addEventListener('push', (ev) => {
  ev.waitUntil(self.registration.showNotification('GoldenBrain', {
    body: 'Une tâche vous attend', tag: 'gb-attente', renotify: true, icon: '/icone-192.png', lang: 'fr',
  }));
});
self.addEventListener('notificationclick', (ev) => {
  ev.notification.close();
  ev.waitUntil((async () => {
    const [ouverte] = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
    if (!ouverte) { await self.clients.openWindow('/#/a-traiter'); return; }
    await ouverte.focus();
    ouverte.postMessage({ aller: 'a-traiter' });
  })());
});
