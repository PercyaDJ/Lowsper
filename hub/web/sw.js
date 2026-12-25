// Garde l'application (jamais une donnée de réunion) pour qu'elle s'ouvre sans réseau.
// Réseau d'abord : une mise à jour du Hub est visible tout de suite, le cache ne sert qu'en cas de panne.
const CACHE = 'hub-app-2';
const COQUILLE = [
  '/', '/css/hub.css', '/manifest.webmanifest', '/icones/hub.svg', '/icones/hub-192.png',
  ...['theme', 'app', 'dom', 'i18n', 'textes', 'api', 'markdown', 'envois', 'enregistreur'].map((f) => `/js/${f}.js`),
  ...['connexion', 'accueil', 'valider', 'reunion', 'savoir', 'suivi', 'admin', 'fiche', 'relecture', 'aujourdhui', 'preparer'].map((f) => `/js/vues/${f}.js`),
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

const secours = async (requete, defaut) =>
  (await caches.match(requete.mode === 'navigate' ? '/' : new URL(requete.url).pathname)) || defaut;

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
        // La façade répond, mais l'application redémarre : même secours que sans réseau
        return r.status >= 500 ? secours(e.request, r) : r;
      })
      .catch(() => secours(e.request, Response.error()))
  );
});
