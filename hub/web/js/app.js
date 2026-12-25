// Cadre de l'application : session, navigation, bandeaux, raccourcis de langue et de thème.
import { api, Erreur, etat, get } from './api.js';
import { annoncer, dialogue, h, icone } from './dom.js';
import { arreter, courant } from './enregistreur.js';
import * as envois from './envois.js';
import { erreurLisible, langueActuelle, langueInitiale, reglerLangue, t } from './i18n.js';
import * as accueil from './vues/accueil.js';
import * as admin from './vues/admin.js';
import * as connexion from './vues/connexion.js';
import * as preparer from './vues/preparer.js';
import * as reunion from './vues/reunion.js';
import * as savoir from './vues/savoir.js';
import * as suivi from './vues/suivi.js';
import * as valider from './vues/valider.js';

const VUES = { '': accueil, enregistrer: accueil, valider, reunion, savoir, suivi, preparer, admin };
const ONGLETS = [['', 'accueil'], ['valider', 'valider'], ['savoir', 'savoir'], ['suivi', 'suivi'], ['admin', 'admin']]; // prettier-ignore
const racine = document.getElementById('racine');
let vue; // élément où la page s'affiche
let nettoyer; // fin de vie de la page affichée
let passage = 0;

const memoire = {
  lire(k) {
    try {
      return localStorage.getItem(k);
    } catch {
      return null;
    }
  },
  ecrire(k, v) {
    try {
      if (v === null) localStorage.removeItem(k);
      else localStorage.setItem(k, v);
    } catch {
      // Stockage interdit : rien n'est mémorisé
    }
  },
};

// --- Session ---

export async function ouvrirSession() {
  try {
    etat.session = await get('/session');
    if (memoire.lire('hub.sortie')) {
      // Déconnexion demandée sans réseau : elle passe avant tout le reste
      await api('POST', '/deconnexion');
      memoire.ecrire('hub.sortie', null);
      etat.session = null;
      return false;
    }
    // De quoi enregistrer sans réseau la prochaine fois : ni jeton, ni contenu
    const { id, nom, admin: a, espaces, limites } = etat.session;
    memoire.ecrire('hub.derniere', JSON.stringify({ id, nom, admin: a, limites, espaces: espaces.map((e) => ({ id: e.id, nom: e.nom, role: e.role, langue: e.langue })) })); // prettier-ignore
  } catch (e) {
    if (e.code === 'non_connecte') {
      memoire.ecrire('hub.sortie', null);
      etat.session = null;
      return false;
    }
    const derniere = JSON.parse(memoire.lire('hub.derniere') || 'null');
    if (e.code !== 'hors_ligne' || !derniere) throw e;
    etat.session = { ...derniere, csrf: null, ia: { modele: null, agents: [], externe: false } };
  }
  const { espaces } = etat.session;
  etat.espace = espaces.find((e) => e.id === (etat.espace?.id || memoire.lire('hub.espace'))) || espaces[0] || null;
  return true;
}

async function quitter() {
  if (courant.actif || (await envois.lister().catch(() => [])).length) {
    const r = await dialogue(t('compte.attente'), h('p', {}, t('compte.attenteTexte')), [
      [t('annuler'), ''],
      [t('compte.quitter'), 'oui', 'danger'],
    ]);
    if (!r) return;
  }
  // Le micro ne survit pas à la personne qui l'a ouvert : ce qui est capté est gardé
  if (courant.actif) await arreter(true).catch(() => {});
  memoire.ecrire('hub.sortie', '1');
  await api('POST', '/deconnexion').then(() => memoire.ecrire('hub.sortie', null)).catch(() => {}); // prettier-ignore
  memoire.ecrire('hub.derniere', null);
  etat.session = etat.espace = null;
  await demarrer();
}

// --- Cadre ---

function basculerTheme() {
  const sombre = document.documentElement.dataset.theme
    ? document.documentElement.dataset.theme === 'dark'
    : matchMedia('(prefers-color-scheme: dark)').matches;
  document.documentElement.dataset.theme = sombre ? 'light' : 'dark';
  memoire.ecrire('hub.theme', document.documentElement.dataset.theme);
}

function basculerLangue() {
  reglerLangue(langueActuelle() === 'fr' ? 'en' : 'fr');
  dessiner();
}

const boutonsReglage = () => [
  h('button', { class: 'rond', type: 'button', onclick: basculerLangue, lang: langueActuelle() === 'fr' ? 'en' : 'fr', 'aria-label': langueActuelle() === 'fr' ? 'Switch to English' : 'Passer en français' }, langueActuelle() === 'fr' ? 'EN' : 'FR'),
  h('button', { class: 'rond', type: 'button', onclick: basculerTheme, 'aria-label': t('theme') }, icone('theme')),
]; // prettier-ignore

function marque() {
  return h(
    'a',
    { class: 'marque', href: '#/', 'aria-label': 'Lowsper Hub' },
    h('img', { src: '/icones/hub.svg', alt: '', width: '30', height: '30' }),
    h('span', {}, 'Lowsper Hub')
  );
}

function cadre() {
  const { session } = etat;
  if (!session) {
    vue = h('main', { id: 'vue', class: 'etroit', tabindex: '-1' });
    racine.replaceChildren(
      h('header', { class: 'haut' }, marque(), h('div', { class: 'droite' }, boutonsReglage())),
      h('div', { id: 'bandeaux' }),
      vue
    );
    bandeaux();
    return;
  }
  const espaces = h(
    'select',
    {
      class: 'espaces',
      'aria-label': t('espace.choisir'),
      onchange: (e) => {
        etat.espace = session.espaces.find((x) => x.id === e.target.value);
        memoire.ecrire('hub.espace', etat.espace.id);
        if (location.hash === '#/' || !location.hash) void afficher();
        else location.hash = '#/';
      },
    },
    session.espaces.map((e) => h('option', { value: e.id, selected: e.id === etat.espace?.id }, e.nom))
  );
  vue = h('main', { id: 'vue', tabindex: '-1' });
  racine.replaceChildren(
    h('a', { class: 'evitement', href: '#vue', onclick: (e) => { e.preventDefault(); vue.focus(); } }, t('evitement')),
    h('header', { class: 'haut' }, marque(), session.espaces.length > 0 && espaces,
      h('div', { class: 'droite' }, boutonsReglage(),
        h('details', { class: 'compte' }, h('summary', { class: 'rond', 'aria-label': t('compte') }, icone('compte')),
          h('div', { class: 'volet' }, h('p', {}, h('strong', {}, session.nom)),
            h('button', { class: 'btn', type: 'button', onclick: quitter }, t('compte.quitter')))))),
    h('div', { id: 'bandeaux' }),
    h('nav', { class: 'onglets', 'aria-label': t('nav') },
      ONGLETS.map(([route, nom]) => h('a', { href: `#/${route}`, 'data-route': route }, icone(nom), h('span', {}, t(`nav.${nom}`)), nom === 'valider' && h('span', { class: 'pastille', id: 'pastille', hidden: true })))),
    vue,
  ); // prettier-ignore
  bandeaux();
}

function bandeaux() {
  const zone = document.getElementById('bandeaux');
  if (!zone) return;
  if (!etat.session) {
    // Session expirée pendant un enregistrement : le micro reste visible, et peut être arrêté
    const fin = h('button', { class: 'btn', type: 'button', onclick: () => arreter(true).catch(() => {}) }, t('micro.terminer')); // prettier-ignore
    zone.replaceChildren(...(courant.actif ? [h('div', { class: 'bandeau rouge', role: 'alert' }, icone('micro'), h('span', {}, t('micro.enCours')), fin)] : [])); // prettier-ignore
    return;
  }
  const horsLigne = !navigator.onLine || etat.session?.csrf === null;
  zone.replaceChildren(
    ...[
      etat.session?.ia.externe && h('p', { class: 'bandeau danger', role: 'alert' }, icone('alerte'), t('bandeau.externe')),
      horsLigne && h('p', { class: 'bandeau' }, icone('alerte'), t('bandeau.horsLigne')),
      courant.actif && !location.hash.startsWith('#/enregistrer') && h('a', { class: 'bandeau rouge', href: '#/enregistrer' }, icone('micro'), t('bandeau.micro')),
    ].filter(Boolean),
  ); // prettier-ignore
}

export async function compter() {
  const p = document.getElementById('pastille');
  if (!p || !etat.espace || !etat.session?.csrf) return;
  try {
    const n = (await get(`/espaces/${etat.espace.id}/propositions`)).length;
    p.hidden = !n;
    p.textContent = n > 99 ? '99+' : n;
    p.setAttribute('aria-label', t('nav.attente', { n }));
  } catch {
    // Le compteur est un confort : la page affichée dira elle-même ce qui ne va pas
  }
}

// --- Navigation ---

export async function afficher() {
  if (!vue) return; // adresse changée avant la première réponse du serveur : demarrer() affichera
  const moi = ++passage;
  nettoyer?.();
  nettoyer = null;
  const lien = location.hash.startsWith('#/activation');
  if (!etat.session || lien) {
    try {
      await connexion.montrer(vue, demarrer);
    } catch (e) {
      if (moi === passage) injoignable(e);
    }
    return;
  }
  const [chemin, requete] = location.hash.replace(/^#\/?/, '').split('?');
  const [route, ...suite] = chemin.split('/').map(decodeURIComponent);
  const page = VUES[route] || accueil;
  for (const a of document.querySelectorAll('.onglets a')) {
    const actif =
      a.dataset.route === route ||
      (page === accueil && a.dataset.route === '') ||
      (page === preparer && a.dataset.route === 'suivi');
    if (actif) a.setAttribute('aria-current', 'page');
    else a.removeAttribute('aria-current');
  }
  bandeaux();
  const zone = h('div', { class: 'page' });
  vue.replaceChildren(h('p', { class: 'chargement', role: 'status' }, t('chargement')));
  try {
    if (!etat.espace && page !== admin) {
      zone.append(h('div', { class: 'vide' }, h('h1', {}, t('espace.aucun')), h('p', {}, t(etat.session.admin ? 'espace.aucunAdmin' : 'espace.aucunMembre')), etat.session.admin && h('a', { class: 'btn principal', href: '#/admin/espaces' }, t('espace.creer')))); // prettier-ignore
    } else {
      const fin = await page.montrer(zone, { route, suite, params: new URLSearchParams(requete) });
      if (moi !== passage) {
        fin?.();
        return;
      }
      nettoyer = fin;
    }
  } catch (e) {
    if (moi !== passage) return;
    if (!etat.session) return;
    if (!(e instanceof Erreur)) console.error(e);
    zone.replaceChildren(h('div', { class: 'vide', role: 'alert' }, h('h1', {}, t(e.code === 'hors_ligne' ? 'horsLigne.titre' : 'erreur.titre')), h('p', {}, erreurLisible(e.code || 'erreur_interne')), h('button', { class: 'btn', type: 'button', onclick: reessayer }, t('reessayer')))); // prettier-ignore
  }
  vue.replaceChildren(zone);
  const titre = zone.querySelector('h1');
  zone.querySelector('.filtres [aria-current]')?.scrollIntoView({ block: 'nearest', inline: 'center' });
  document.title = titre ? `${titre.textContent} · Lowsper Hub` : 'Lowsper Hub';
  // Au changement de page, un lecteur d'écran repart du titre
  if (titre && moi > 1) {
    titre.tabIndex = -1;
    titre.focus({ preventScroll: true });
  }
  void compter();
}

async function reessayer() {
  await ouvrirSession().catch(() => {});
  dessiner();
}

export function dessiner() {
  cadre();
  void afficher();
}

const injoignable = (e) => vue.replaceChildren(h('div', { class: 'vide', role: 'alert' }, h('h1', {}, t('horsLigne.titre')), h('p', {}, erreurLisible(e.code || 'erreur_interne')), h('button', { class: 'btn', type: 'button', onclick: demarrer }, t('reessayer')))); // prettier-ignore

/** Ouverte sans serveur (VPN pas encore actif) : aucun événement ne dira qu'il est revenu, on redemande. */
let guet;
let delaiGuet = 3000;
function guetter() {
  clearTimeout(guet);
  if (etat.session?.csrf !== null) return;
  guet = setTimeout(async () => {
    await ouvrirSession().catch(() => {});
    delaiGuet = Math.min(delaiGuet * 1.5, 30000);
    if (etat.session?.csrf === null) return guetter();
    delaiGuet = 3000;
    // Jamais pendant qu'une personne écrit ou enregistre
    if (location.hash.startsWith('#/enregistrer') && etat.session) bandeaux();
    else dessiner();
    void envois.envoyerTout();
  }, delaiGuet);
}

async function demarrer() {
  try {
    await ouvrirSession();
  } catch (e) {
    etat.session = null;
    cadre();
    injoignable(e);
    return;
  }
  dessiner();
  if (etat.session) {
    await envois.nettoyer().catch(() => {});
    void envois.envoyerTout();
    guetter();
  }
}

addEventListener('hashchange', () => {
  scrollTo(0, 0);
  void afficher();
});
addEventListener('hub:deconnecte', () => {
  annoncer(erreurLisible('non_connecte'));
  dessiner();
});
addEventListener('hub:micro', bandeaux);
let limiteLe = 0;
addEventListener('hub:limite', () => {
  limiteLe = Date.now();
  annoncer(t('micro.limite'));
});
// « Reçu » suit de près : il ne doit pas effacer la raison de l'arrêt
addEventListener('hub:recu', () => Date.now() - limiteLe > 6000 && annoncer(t('envoi.recu')));
addEventListener('visibilitychange', () => {
  if (document.visibilityState !== 'visible') return;
  delaiGuet = 3000;
  guetter();
});
addEventListener('offline', bandeaux);
addEventListener('online', async () => {
  if (etat.session && etat.session.csrf === null) await reessayer();
  bandeaux();
  void envois.envoyerTout();
});

langueInitiale();
if ('serviceWorker' in navigator && isSecureContext) {
  // La CSP exige une adresse de script approuvée : celle-ci, et aucune autre
  const regle = window.trustedTypes?.createPolicy('hub', {
    createScriptURL: (u) => {
      if (u !== '/sw.js') throw new TypeError(u);
      return u;
    },
  });
  navigator.serviceWorker.register(regle ? regle.createScriptURL('/sw.js') : '/sw.js').catch(() => {});
}
void demarrer();
