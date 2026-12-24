// File d'attente locale : un enregistrement survit à une coupure de réseau, un rechargement ou une batterie vide.
// Il est effacé du téléphone dès que le serveur confirme l'avoir reçu en entier.
import { api, Erreur, etat, get } from './api.js';

const BASE = 'hub-envois';
let base;

function ouvrir() {
  base ??= new Promise((ok, non) => {
    const r = indexedDB.open(BASE, 1);
    r.onupgradeneeded = () => {
      r.result.createObjectStore('envois', { keyPath: 'id' });
      r.result.createObjectStore('morceaux', { keyPath: ['id', 'n'] });
    };
    r.onsuccess = () => ok(r.result);
    r.onerror = () => non(new Erreur('stockage_refuse'));
  });
  base.catch(() => (base = undefined));
  return base;
}

async function operation(tables, mode, faire) {
  const b = await ouvrir();
  return new Promise((ok, non) => {
    const tr = b.transaction(tables, mode);
    const r = faire(...tables.map((x) => tr.objectStore(x)));
    tr.oncomplete = () => ok(r?.result);
    tr.onabort = tr.onerror = () =>
      non(new Erreur(tr.error?.name === 'QuotaExceededError' ? 'stockage_plein' : 'stockage_refuse'));
  });
}

// Une entrée en cours d'écriture appartient à son onglet : les autres n'y touchent pas. Le navigateur
// libère le verrou si l'onglet se ferme ou s'arrête.
const VERROU = 'hub-entree-';
const tenues = new Map();
const tenir = (id) =>
  navigator.locks &&
  new Promise((ok) => {
    void navigator.locks.request(VERROU + id, () => new Promise((lacher) => (tenues.set(id, lacher), ok())));
  });
const lacher = (id) => {
  tenues.get(id)?.();
  tenues.delete(id);
};
async function abandonnees() {
  const pris = new Set(((await navigator.locks?.query())?.held || []).map((v) => v.name));
  return (await lister()).filter((e) => !e.pret && !pris.has(VERROU + e.id));
}

const parId = (id) => IDBKeyRange.bound([id, 0], [id, Infinity]);
const changer = () => dispatchEvent(new CustomEvent('hub:envois'));

export async function lister() {
  const tous = (await operation(['envois'], 'readonly', (e) => e.getAll())) || [];
  // Un appareil partagé : chacun ne voit que ses envois
  return tous.filter((x) => x.personne === etat.session?.id);
}

/** Nouvelle entrée. Elle ne part qu'une fois complète (terminer), ou récupérée après une panne du micro. */
export async function creer(nom, genre, options, micro) {
  const e = { id: crypto.randomUUID(), personne: etat.session.id, espace: etat.espace.id, nom, genre, options, micro, pret: false, taille: 0, morceaux: 0, erreur: null, cree: Date.now() }; // prettier-ignore
  await tenir(e.id);
  await operation(['envois'], 'readwrite', (s) => s.put(e));
  // Demande au navigateur de ne pas faire de place en effaçant un enregistrement pas encore parti
  void navigator.storage?.persist?.().catch(() => {});
  return e;
}

export async function ajouter(e, blob) {
  // Lu en mémoire d'abord : WebKit garde mal les Blob venus d'un fichier ou d'un enregistreur
  const donnees = await blob.arrayBuffer();
  const n = e.morceaux++;
  e.taille += donnees.byteLength;
  await operation(['envois', 'morceaux'], 'readwrite', (s, m) => {
    m.put({ id: e.id, n, donnees });
    s.put(e);
  });
}

export async function deposer(fichier, genre, options) {
  const e = await creer(fichier.name, genre, options, false);
  const pas = 8 * 1024 * 1024;
  try {
    for (let i = 0; i < fichier.size; i += pas) await ajouter(e, fichier.slice(i, i + pas));
  } catch (x) {
    await supprimer(e);
    throw x;
  }
  await terminer(e);
}

export async function terminer(e, options) {
  if (options) e.options = { ...e.options, ...options };
  e.pret = true;
  e.erreur = null;
  await operation(['envois'], 'readwrite', (s) => s.put(e));
  lacher(e.id);
  changer();
  void envoyerTout();
}

async function effacer(id) {
  await operation(['envois', 'morceaux'], 'readwrite', (s, m) => {
    s.delete(id);
    m.delete(parId(id));
  });
  lacher(id);
  changer();
}

/** Ce que le serveur avait déjà reçu n'a plus de raison d'y rester. */
const oublierServeur = async (e) => e.envoi && api('DELETE', `/envois/${e.envoi}`).catch(() => {});

export async function supprimer(e) {
  await effacer(e.id);
  await oublierServeur(e);
}

export async function assembler(e) {
  const m = await operation(['morceaux'], 'readonly', (s) => s.getAll(parId(e.id)));
  return new Blob(m.map((x) => x.donnees));
}

const hexa = async (donnees) =>
  [...new Uint8Array(await crypto.subtle.digest('SHA-256', donnees))]
    .map((o) => o.toString(16).padStart(2, '0'))
    .join('');

export const avancement = new Map();

/** Un fichier refusé par le serveur reste sur l'appareil, avec la raison. */
const conclure = (s) => {
  if (s.erreur) throw new Erreur(s.erreur);
};

async function envoyer(e) {
  const blob = await assembler(e);
  const taille = etat.session.limites.morceau;
  let recu = 0;
  if (e.envoi) {
    try {
      const s = await get(`/envois/${e.envoi}`);
      if (s.termine) return conclure(s);
      recu = s.recu;
    } catch (x) {
      // Envoi oublié par le serveur (délai dépassé) : on recommence depuis le début
      if (x.code !== 'introuvable') throw x;
      e.envoi = null;
    }
  }
  if (!e.envoi) {
    const r = await api('POST', `/espaces/${e.espace}/envois`, {
      nom: e.nom,
      genre: e.genre,
      taille: blob.size,
      options: e.options,
    });
    e.envoi = r.id;
    await operation(['envois'], 'readwrite', (s) => s.put(e));
  }
  let empreintes = '';
  for (let i = 0; i < blob.size; i += taille) {
    const morceau = await blob.slice(i, i + taille).arrayBuffer();
    const empreinte = await hexa(morceau);
    empreintes += empreinte;
    if (i >= recu)
      await api('PUT', `/envois/${e.envoi}/morceaux/${i}`, new Blob([morceau]), { 'X-Empreinte': empreinte });
    avancement.set(e.id, Math.min(1, (i + taille) / blob.size));
    changer();
  }
  conclure(
    await api('POST', `/envois/${e.envoi}/fin`, { empreinte: await hexa(new TextEncoder().encode(empreintes)) })
  );
}

let enCours = false;
let reprise;
let attente = 5000;
const PASSAGERES = ['hors_ligne', 'reessayer', 'erreur_interne', 'non_connecte'];

/** Envoie ce qui attend, un par un. Une coupure se retente seule, de plus en plus lentement. */
export async function envoyerTout() {
  if (enCours || !etat.session?.csrf) return;
  enCours = true;
  clearTimeout(reprise);
  let coupure = false;
  const vider = async () => {
    // Relue à chaque tour : un autre onglet a pu envoyer ou ajouter quelque chose
    for (let e; !coupure && (e = (await lister()).find((x) => x.pret && !x.erreur)); ) {
      try {
        if (e.taille) await envoyer(e);
        await effacer(e.id);
        attente = 5000;
        dispatchEvent(new CustomEvent('hub:recu'));
      } catch (x) {
        // Déconnexion pendant l'envoi : ce n'est pas la faute de l'enregistrement
        if (!etat.session || PASSAGERES.includes(x.code)) coupure = true;
        else {
          e.erreur = x.code || 'erreur_interne';
          await operation(['envois'], 'readwrite', (s) => s.put(e));
        }
      } finally {
        avancement.delete(e.id);
        changer();
      }
    }
  };
  try {
    // Un seul onglet envoie à la fois
    if (navigator.locks) await navigator.locks.request('hub-envoi', vider);
    else await vider();
  } catch {
    // Stockage local indisponible (navigation privée) : rien à envoyer
  } finally {
    enCours = false;
  }
  if (coupure) {
    reprise = setTimeout(envoyerTout, attente);
    attente = Math.min(attente * 2, 60000);
  }
}

/** Après un refus : nouvel essai depuis le début, avec un nouvel envoi. */
export async function retenter(e) {
  await oublierServeur(e);
  e.envoi = null;
  await terminer(e);
}

addEventListener('online', () => {
  attente = 5000;
  void envoyerTout();
});

/** Enregistrement interrompu par une panne ou une fermeture : ce qui a été capté est récupérable. */
export async function interrompus() {
  return (await abandonnees()).filter((e) => e.micro && e.taille > 0);
}

/** Dépôt de fichier coupé en pleine copie locale : inutilisable, et le fichier d'origine existe toujours. */
export async function nettoyer() {
  for (const e of await abandonnees()) if (!e.micro) await supprimer(e);
}
