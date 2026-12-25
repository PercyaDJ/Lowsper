// Savoir : fiches, recherche, et question à laquelle répondent des passages exacts, ou rien.
import { api, get, ici, peut } from '../api.js';
import { annoncer, h, icone, remplacer } from '../dom.js';
import { dateLongue, erreurLisible, t } from '../i18n.js';
import { rendre } from '../markdown.js';
import { agir, choixStatut, corriger, ELEMENTS, lienFiche as lien, retirer } from './fiche.js';

const TYPES = ['projet', 'personne', 'decision', 'terme', 'action', 'risque', 'question', 'compte_rendu', 'reporting'];

export async function montrer(zone, { suite, params }) {
  if (suite[0] === 'fiche') return fiche(zone, params.get('c'));
  const fiches = await get(ici('/fiches'));
  const presents = TYPES.filter((x) => fiches.some((f) => f.type === x));
  let type = params.get('t') || presents[0];
  const liste = h('div');
  const filtres = h('div', { class: 'filtres', role: 'group', 'aria-label': t('savoir.types') });
  const dessiner = () => {
    filtres.replaceChildren(...presents.map((x) => h('button', { type: 'button', 'aria-pressed': String(x === type), onclick: () => { type = x; dessiner(); } }, `${t(`types.${x}`)} (${fiches.filter((f) => f.type === x).length})`))); // prettier-ignore
    liste.replaceChildren(h('ul', { class: 'liste' }, fiches.filter((f) => f.type === type).map((f) => h('li', {}, h('a', { class: 'carte ligne', href: lien(f.chemin) }, h('div', {}, h('strong', {}, f.titre), h('p', { class: 'fin' }, [f.date && dateLongue(f.date), f.projet, f.responsable].filter(Boolean).join(' · ')))))))); // prettier-ignore
  };
  if (presents.length) dessiner();
  zone.append(
    h('h1', {}, t('savoir.titre')),
    chercher(),
    presents.length ? h('section', {}, h('h2', {}, t('savoir.fiches')), filtres, liste) : h('div', { class: 'vide' }, h('h2', {}, t('savoir.vide')), h('p', {}, t('savoir.videTexte'))),
  ); // prettier-ignore
  return undefined;
}

function chercher() {
  const sortie = h('div', { 'aria-live': 'polite' });
  const q = h('input', {
    type: 'search',
    name: 'q',
    'aria-label': t('savoir.question'),
    placeholder: t('savoir.exemple'),
    minlength: '2',
    maxlength: '200',
    required: true,
  });
  const lancer = async (question) => {
    if (!q.reportValidity()) return;
    sortie.replaceChildren(h('p', { class: 'chargement' }, t(question ? 'savoir.cherche' : 'chargement')));
    try {
      const d = question && q.value.trim().length > 2
        ? await api('POST', ici('/question'), { question: q.value })
        : { passages: await get(ici('/recherche'), { q: q.value }) }; // prettier-ignore
      sortie.replaceChildren(...resultats(d, question));
    } catch (e) {
      sortie.replaceChildren(h('p', { class: 'erreur', role: 'alert' }, erreurLisible(e.code)));
    }
  };
  return h('section', { class: 'carte' },
    h('form', { role: 'search', class: 'recherche', onsubmit: (e) => { e.preventDefault(); void lancer(q.value.trim().split(/\s+/).length > 2); } },
      q, h('div', { class: 'boutons' }, h('button', { class: 'btn principal', type: 'submit' }, t('savoir.chercher')))),
    h('p', { class: 'fin' }, t('savoir.aide')), sortie); // prettier-ignore
}

function resultats({ passages, proches = [], methode, sans_ia: sansIA }, question) {
  const occupee = sansIA && h('p', { class: 'bandeau', role: 'status' }, t('savoir.sansIA'));
  if (!passages.length)
    return [
      occupee,
      h('p', { class: 'vide' }, t(question ? 'savoir.rien' : 'savoir.aucun')),
      proches.length && h('p', { class: 'fin' }, t('savoir.proches')),
      proches.length && liste(proches),
    ].filter(Boolean);
  return [occupee, question && h('p', { class: 'fin' }, t(methode === 'ia' ? 'savoir.parIA' : 'savoir.parMots')), liste(passages)].filter(Boolean); // prettier-ignore
}

function liste(passages) {
  return h('ul', { class: 'liste' }, passages.map((p) => h('li', {}, h('a', { class: 'carte', href: p.genre === 'reunion' ? `#/reunion/${p.objet}?r=${p.rang}` : lien(p.objet) },
    h('p', {}, `« ${p.texte} »`), h('p', { class: 'fin' }, [t(p.genre === 'reunion' ? 'savoir.deReunion' : 'savoir.deFiche'), p.titre, p.date && dateLongue(p.date)].filter(Boolean).join(' · ')))))); // prettier-ignore
}

async function fiche(zone, chemin) {
  const f = await get(ici('/fiche'), { chemin });
  const refaire = () => setTimeout(() => zone.isConnected && fiche(zone, chemin).catch(() => {}), 1500); // le fichier s'écrit
  const retablir = async () => {
    await api('POST', ici('/memoire/remplacer'), { ancienne: chemin, nouvelle: null });
    annoncer(t('enregistre'));
  };
  const suite = h('div', { 'aria-live': 'polite' });
  const reparle = agir(
    async () => {
      const lus = await get(`${ici('/suite')}?chemin=${encodeURIComponent(f.chemin)}`);
      suite.replaceChildren(h('p', { class: 'fin' }, t(lus.length ? 'fiche.suiteAide' : 'fiche.suiteVide')),
      h('ul', { class: 'liste' }, lus.map((x) => h('li', { class: 'carte' },
        h('a', { href: `#/reunion/${x.reunion_id}?r=${x.rang}` }, `« ${x.texte} »`), ' ',
        h('span', { class: 'fin' }, `${x.reunion}, ${dateLongue(x.date)}`))))); // prettier-ignore
    },
    () => {}
  );
  remplacer(zone, ...[
    h('a', { class: 'retour', href: `#/savoir?t=${f.type}` }, icone('gauche'), t('nav.savoir')),
    h('p', {}, h('span', { class: `genre ${f.type}` }, t(`type.${f.type}`))),
    h('h1', {}, f.titre),
    ELEMENTS.includes(f.type) && peut('membre') && h('div', { class: 'boutons gauche' }, f.statut && f.statut !== 'remplacee' && choixStatut(f, () => {}, true),
      h('button', { class: 'btn', type: 'button', onclick: agir(() => corriger(f), refaire) }, t('modifier')),
      h('button', { class: 'btn', type: 'button', onclick: agir(() => retirer(f), () => (location.hash = `#/savoir?t=${f.type}`)) }, t('fiche.retirerOui'))),
    f.erreur && h('div', { class: 'avis', role: 'alert' }, h('div', {}, h('p', {}, h('strong', {}, t('fiche.erreur'))), h('p', {}, erreurLisible(f.erreur)))),
    f.statut === 'remplacee' && h('div', { class: 'avis' }, h('div', {}, h('p', {}, t('fiche.remplacee')),
      peut('membre') && h('button', { class: 'btn', type: 'button', onclick: agir(retablir, refaire) }, t('fiche.retablir')))),
    h('div', { class: 'carte' }, rendre(f.corps.replace(/^\s*# .*\n/, ''), f.liens)),
    ELEMENTS.includes(f.type) && h('button', { class: 'btn', type: 'button', onclick: reparle }, t('fiche.suite')),
    ELEMENTS.includes(f.type) && suite,
    h('p', { class: 'fin' }, t('savoir.fichier', { chemin: f.chemin })),
  ].filter(Boolean)); // prettier-ignore
  return undefined;
}
