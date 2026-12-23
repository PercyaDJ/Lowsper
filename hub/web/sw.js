// Garde l'application (jamais une donnée de réunion) pour qu'elle s'ouvre sans réseau.
// Réseau d'abord : une mise à jour du Hub est visible tout de suite, le cache ne sert qu'en cas de panne.
const CACHE = 'hub-app-1';
const COQUILLE = [
  '/', '/css/hub.css', '/manifest.webmanifest', '/icones/hub.svg', '/icones/hub-192.png',
  ...['theme', 'app', 'dom', 'i18n', 'textes', 'api', 'markdown', 'envois', 'enregistreur'].map((f) => `/js/${f}.js`),
  ...['connexion', 'accueil', 'valider', 'reunion', 'savoir', 'suivi', 'admin'].map((f) => `/js/vues/${f}.js`),
]; // prettier-ignore

self.addEventListener('install', (e) => {
  e.waitUntil(
    caches
      .open(CACHE)
      .then((c) => c.addAll(COQUILLE))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (e) => {
  e.waitUntil(
    caches
      .keys()
      .then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (e) => {
  const u = new URL(e.request.url);
  // L'API n'est jamais interceptée : ses réponses contiennent des réunions
  if (e.request.method !== 'GET' || u.origin !== location.origin || u.pathname.startsWith('/api/')) return;
  e.respondWith(
    fetch(e.request)
      .then((r) => {
        if (r.ok && COQUILLE.includes(u.pathname)) {
          const copie = r.clone();
          e.waitUntil(caches.open(CACHE).then((c) => c.put(u.pathname, copie)));
        }
        return r;
      })
      .catch(async () => (await caches.match(e.request.mode === 'navigate' ? '/' : u.pathname)) || Response.error())
  );
});
