// Sons partagés depuis une autre application du téléphone, rangés par sw.js (même base) en attendant une réponse.
// Un autre site peut aussi provoquer ce rangement : rien ne part sans l'accord de la personne.
let base;

function ouvrir() {
  base ??= new Promise((ok, non) => {
    const r = indexedDB.open('hub-partages', 1);
    r.onupgradeneeded = () => r.result.createObjectStore('fichiers', { autoIncrement: true });
    r.onsuccess = () => ok(r.result);
    r.onerror = () => non(r.error);
  });
  base.catch(() => (base = undefined));
  return base;
}

async function operation(mode, faire) {
  const b = await ouvrir();
  return new Promise((ok, non) => {
    const tr = b.transaction('fichiers', mode);
    const r = faire(tr.objectStore('fichiers'));
    tr.oncomplete = () => ok(r.result);
    tr.onabort = () => non(tr.error);
  });
}

/** Ce qui attend : la clé de rangement et le fichier. */
export async function lister() {
  const cles = await operation('readonly', (s) => s.getAllKeys());
  const fichiers = await operation('readonly', (s) => s.getAll());
  return cles.map((cle, i) => ({ cle, fichier: fichiers[i] })).filter((x) => x.fichier);
}

export const oublier = (cle) => operation('readwrite', (s) => s.delete(cle));
