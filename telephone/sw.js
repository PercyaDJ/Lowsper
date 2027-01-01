/*
 * Lowsper sur téléphone : fichiers de la page gardés sur le téléphone, pour s'ouvrir sans réseau.
 *
 * fichiers.js (écrit par tools/telephone.mjs) donne la liste des fichiers, leur empreinte, et une
 * version calculée sur leur contenu. Une nouvelle version se télécharge en entier à côté de l'ancienne, et sert au
 * démarrage suivant : une réunion en cours ne change jamais de version. Aucune requête vers un
 * autre site ne passe par ici, et rien de ce que dit une réunion n'est gardé.
 */
'use strict';

importScripts('fichiers.js');
const { version, files } = self.LOWSPER_TELEPHONE;
const PREFIX = 'lowsper-page-';
const CACHE = PREFIX + version;

async function keep(cache, path, sha256) {
  const res = await fetch(path, { cache: 'reload' });
  if (!res.ok) throw new Error(`${path} : ${res.status}`);
  const hash = await crypto.subtle.digest('SHA-256', await res.clone().arrayBuffer());
  const hex = Array.from(new Uint8Array(hash), (b) => b.toString(16).padStart(2, '0')).join('');
  if (hex !== sha256) throw new Error(`${path} : empreinte inattendue`);
  await cache.put(path, res);
}

self.addEventListener('install', (e) => {
  e.waitUntil(
    caches
      .open(CACHE)
      .then((cache) => Promise.all(Object.entries(files).map(([path, sha256]) => keep(cache, path, sha256))))
      // Téléchargement interrompu ou fichier d'une autre version : rien n'est gardé, l'ancienne page
      // continue de servir, et le prochain démarrage recommence
      .catch((err) => caches.delete(CACHE).then(() => Promise.reject(err)))
  );
});

self.addEventListener('activate', (e) => {
  e.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => k.startsWith(PREFIX) && k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== 'GET' || url.origin !== self.location.origin) return;
  e.respondWith(
    caches
      .open(CACHE)
      .then((cache) => cache.match(e.request.mode === 'navigate' ? './' : e.request, { ignoreSearch: true }))
      .then((hit) => hit || fetch(e.request))
  );
});
