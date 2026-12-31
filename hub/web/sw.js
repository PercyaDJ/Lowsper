// Garde l'application (jamais une donnée de réunion) pour qu'elle s'ouvre sans réseau.
// Réseau d'abord : une mise à jour du Hub est visible tout de suite, le cache ne sert qu'en cas de panne.
const CACHE = 'hub-app-3';
const COQUILLE = [
  '/', '/css/hub.css', '/manifest.webmanifest', '/icones/hub.svg', '/icones/hub-192.png',
  ...['theme', 'app', 'dom', 'i18n', 'textes', 'api', 'markdown', 'envois', 'partages', 'enregistreur'].map((f) => `/js/${f}.js`),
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

// Son partagé depuis une autre application du téléphone (« share_target » du manifeste). Il est rangé sur
// l'appareil, sans réseau ni session : la page demande ensuite quoi en faire (web/js/partages.js, même base).
const ranger = (fichiers) =>
  new Promise((ok, non) => {
    const r = indexedDB.open('hub-partages', 1);
    r.onupgradeneeded = () => r.result.createObjectStore('fichiers', { autoIncrement: true });
    r.onerror = () => non(r.error);
    r.onsuccess = () => {
      const tr = r.result.transaction('fichiers', 'readwrite');
      for (const f of fichiers) tr.objectStore('fichiers').add(f);
      tr.oncomplete = () => (r.result.close(), ok());
      tr.onabort = () => (r.result.close(), non(tr.error));
    };
  });
const partage = async (requete) => {
  let suite = '/#/partage';
  try {
    const d = await requete.formData();
    await ranger(d.getAll('fichiers').filter((f) => f instanceof File && f.name));
  } catch (x) {
    suite += x?.name === 'QuotaExceededError' ? '/plein' : '/refuse';
  }
  return Response.redirect(suite, 303);
};

// VPN éteint : une demande peut rester sans réponse très longtemps. Passé ce délai, la copie gardée s'ouvre, et sert
// aussitôt pour les fichiers suivants de la page, sinon chacun attendrait à son tour. Le choix se fait une fois, à
// l'ouverture : un fichier lent n'est jamais remplacé seul, sinon une mise à jour mêlerait deux versions.
const PATIENCE = 4000;
let muetJusqua = 0;
async function patienter(requete, demander) {
  const copie = await secours(requete, null);
  if (!copie) return demander();
  if (Date.now() < muetJusqua) return copie;
  if (requete.mode !== 'navigate') return demander();
  // Abandonnée, la demande rend sa connexion : le navigateur n'en ouvre que quelques-unes par serveur
  const fin = new AbortController();
  let delai;
  const tard = new Promise((ok) => {
    delai = setTimeout(() => {
      muetJusqua = Date.now() + 30000;
      ok(copie);
      fin.abort();
    }, PATIENCE);
  });
  return Promise.race([demander({ signal: fin.signal }), tard]).finally(() => clearTimeout(delai));
}

self.addEventListener('fetch', (e) => {
  const u = new URL(e.request.url);
  if (e.request.method === 'POST' && u.origin === location.origin && u.pathname === '/partage')
    return e.respondWith(partage(e.request));
  // L'API n'est jamais interceptée : ses réponses contiennent des réunions
  if (e.request.method !== 'GET' || u.origin !== location.origin || u.pathname.startsWith('/api/')) return;
  e.respondWith(
    patienter(e.request, (options) =>
      fetch(e.request, options)
        .then((r) => {
          if (r.ok && COQUILLE.includes(u.pathname)) {
            const copie = r.clone();
            e.waitUntil(caches.open(CACHE).then((c) => c.put(u.pathname, copie)));
          }
          // La façade répond, mais l'application redémarre, ou une passerelle n'accepte que le VPN (403, que le Hub
          // ne rend jamais pour ces fichiers) : même secours que sans réseau
          return r.status >= 500 || r.status === 403 ? secours(e.request, r) : r;
        })
        .catch(() => secours(e.request, Response.error()))
    )
  );
});
