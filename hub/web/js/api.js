// Seul endroit qui parle au serveur. Aucune autre adresse que celle de la page.

export class Erreur extends Error {
  constructor(code, statut = 0) {
    super(code);
    this.code = code;
    this.statut = statut;
  }
}

export const etat = { session: null, espace: null };

/** Une session rouverte dans un autre onglet change le jeton de cette page : on relit le bon, une fois. */
async function jetonRelu() {
  const r = await fetch('/api/session', { credentials: 'same-origin', cache: 'no-store' }).catch(() => null);
  const s = r?.ok ? await r.json().catch(() => null) : null;
  if (!s || !etat.session || s.id !== etat.session.id || s.csrf === etat.session.csrf) return false;
  etat.session.csrf = s.csrf;
  return true;
}

export async function api(methode, chemin, corps, entetes = {}, encore = true) {
  const o = { method: methode, headers: { ...entetes }, credentials: 'same-origin', cache: 'no-store' };
  // Serveur muet (VPN éteint) : ces lectures décident si l'on passe hors ligne, elles n'attendent pas indéfiniment
  if (methode === 'GET' && (chemin === '/session' || etat.session?.csrf === null)) o.signal = AbortSignal.timeout(5000);
  if (etat.session?.csrf) o.headers['X-CSRF'] = etat.session.csrf;
  if (corps instanceof Blob) o.body = corps;
  else if (corps !== undefined) {
    o.body = JSON.stringify(corps);
    o.headers['Content-Type'] = 'application/json';
  }
  let r;
  try {
    r = await fetch(`/api${chemin}`, o);
  } catch {
    throw new Erreur('hors_ligne');
  }
  if (r.status === 204) return null;
  const json = (r.headers.get('content-type') || '').includes('json');
  const d = json ? await r.json().catch(() => null) : null;
  if (r.ok && json) return d;
  if (r.status === 403 && encore && methode !== 'GET' && etat.session?.csrf && (await jetonRelu()))
    return api(methode, chemin, corps, entetes, false);
  if (r.status === 401 && etat.session && chemin !== '/session') {
    etat.session = null;
    dispatchEvent(new CustomEvent('hub:deconnecte'));
  }
  // Sans JSON, ce n'est pas le Hub qui répond : façade pendant un redémarrage, ou passerelle qui n'accepte que le VPN
  const ailleurs = r.status >= 502 || (r.status === 403 && !json);
  throw new Erreur(d?.erreur || (ailleurs ? 'hors_ligne' : 'erreur_interne'), r.status);
}

export const get = (chemin, params) => api('GET', chemin + (params ? `?${new URLSearchParams(params)}` : ''));

const NIVEAUX = { lecteur: 0, membre: 1, administrateur: 2 };
export const peut = (role) => NIVEAUX[etat.espace?.role] >= NIVEAUX[role];
export const ici = (suite) => `/espaces/${etat.espace.id}${suite}`;
