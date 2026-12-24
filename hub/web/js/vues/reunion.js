// Une réunion : son texte, ce qui en a été tiré et où, les noms des intervenants.
import { api, get, peut } from '../api.js';
import { annoncer, champ, dialogue, h, icone } from '../dom.js';
import { dateLongue, duree, erreurLisible, minutes, t } from '../i18n.js';
import { relancer } from './accueil.js';

const ELEMENTS = ['decision', 'action', 'risque', 'question'];
// Nom donné par la séparation des voix, tant que personne n'a dit qui parle
const PROVISOIRE = /^(Intervenant|Speaker) \d+$/;
const EN_COURS = ['attente', 'transcription', 'analyse'];

export async function montrer(zone, { suite: [id], params }) {
  let minuteur;
  let fini = false;
  let affiche;
  const suivre = () => {
    if (!fini) minuteur = setTimeout(() => dessiner(false).catch(suivre), 2500);
  };
  const dessiner = async (premier) => {
    clearTimeout(minuteur);
    const r = await get(`/reunions/${id}`);
    if (fini) return;
    if (JSON.stringify(r) !== affiche) zone.replaceChildren(...page(r, () => dessiner(false)));
    affiche = JSON.stringify(r);
    if (premier && params.has('r')) requestAnimationFrame(() => viser(params.get('r')));
    if (EN_COURS.includes(r.etat)) suivre();
  };
  await dessiner(true);
  return () => {
    fini = true;
    clearTimeout(minuteur);
  };
}

function viser(rang) {
  const e = document.getElementById(`r${rang}`);
  if (!e) return;
  e.scrollIntoView({ block: 'center' });
  e.tabIndex = -1;
  e.focus({ preventScroll: true });
  e.classList.add('visee');
}

function page(r, refaire) {
  const elements = r.propositions.filter((p) => ELEMENTS.includes(p.type) && p.etat !== 'rejetee' && !p.perimee);
  const parRang = Map.groupBy ? Map.groupBy(elements, (p) => p.rang) : elements.reduce((m, p) => m.set(p.rang, [...(m.get(p.rang) || []), p]), new Map()); // prettier-ignore
  const agir = (f) => async () => {
    try {
      if ((await f()) !== false) await refaire();
    } catch (e) {
      annoncer(erreurLisible(e.code));
    }
  };
  const libre = peut('membre');
  const attente = r.propositions.filter((p) => p.etat === 'controlee' && !p.perimee);
  return [
    h('a', { class: 'retour', href: '#/' }, icone('gauche'), t('nav.accueil')),
    h('h1', {}, r.titre),
    h('p', { class: 'fin' }, [dateLongue(r.date), r.heure, r.projet, r.duree && duree(r.duree), t(`source.${r.source}`)].filter(Boolean).join(' · ')),
    r.erreur && h('div', { class: 'avis', role: 'alert' }, icone('alerte'), h('div', {}, h('p', {}, h('strong', {}, t(r.etat === 'echec' ? 'etat.echec' : 'reunion.incomplete'))), h('p', {}, erreurLisible(r.erreur)), libre && r.etat === 'echec' && h('button', { class: 'btn', type: 'button', onclick: agir(() => relancer(r.id)) }, t('reunion.relancer')))),
    EN_COURS.includes(r.etat) && h('div', { class: 'carte', role: 'status' }, h('p', {}, t(`etat.${r.etat}`)), h('progress', { max: '1', value: r.etat === 'transcription' ? String(r.avancement) : null, 'aria-label': t(`etat.${r.etat}`) })),
    h('div', { class: 'boutons gauche' },
      attente.length > 0 && h('a', { class: 'btn principal', href: `#/valider/${attente[0].id}` }, t('etat.aValider', { n: attente.length })),
      r.propositions.filter((p) => p.type === 'email' && ['validee', 'modifiee', 'executee'].includes(p.etat)).slice(-1).map((p) => h('a', { class: 'btn', href: `/api/propositions/${p.id}/brouillon.eml`, download: '' }, t('telecharger.email'))),
      libre && h('button', { class: 'btn', type: 'button', onclick: agir(() => editer(r)) }, t('reunion.modifier')),
      libre && h('button', { class: 'btn', type: 'button', onclick: agir(() => supprimer(r)) }, t('supprimer'))),
    elements.length > 0 && h('section', { class: 'carte', 'aria-labelledby': 't-elements' }, h('h2', { id: 't-elements' }, t('reunion.elements')),
      h('ul', { class: 'puces' }, elements.map((p) => h('li', {}, h('span', { class: `genre ${p.type}` }, t(`type.${p.type}`)), ' ', p.contenu.texte, ' ',
        h('button', { class: 'lien', type: 'button', onclick: () => viser(p.rang) }, t('reunion.passage')), ' ',
        h('span', { class: 'fin' }, t(`etatp.${p.etat}`)))))),
    libre && !EN_COURS.includes(r.etat) && quiParle(r, (x) => agir(() => renommer(r, x))),
    r.notes && h('section', { class: 'carte' }, h('h2', {}, t('reunion.notes')), h('div', { class: 'brut' }, r.notes)),
    h('section', { class: 'transcript', 'aria-labelledby': 't-texte' }, h('h2', { id: 't-texte' }, t('reunion.texte')),
      r.repliques.length ? r.repliques.map((x) => replique(x, parRang.get(x.rang) || [], libre && agir(() => renommer(r, x)))) : h('p', { class: 'fin' }, t('reunion.sansTexte'))),
  ].filter(Boolean); // prettier-ignore
}

// Voix que personne n'a encore nommées, avec la phrase la plus longue pour les reconnaître
function quiParle(r, nommer) {
  const voix = new Map();
  for (const x of r.repliques)
    if (PROVISOIRE.test(x.nom) && x.texte.length > (voix.get(x.cle)?.texte.length || 0)) voix.set(x.cle, x);
  return voix.size > 0 && h('section', { class: 'carte', 'aria-labelledby': 't-voix' }, h('h2', { id: 't-voix' }, t('reunion.quiParle')),
    h('p', { class: 'fin' }, t('reunion.quiParleTexte')),
    h('ul', { class: 'liste' }, [...voix.values()].map((x) => h('li', { class: 'voix' },
      h('div', {}, h('strong', {}, x.nom), h('p', {}, `« ${x.texte.length > 160 ? `${x.texte.slice(0, 160)}…` : x.texte} »`)),
      h('button', { class: 'btn', type: 'button', onclick: nommer(x), 'aria-label': `${t('reunion.nommer')} ${x.nom}` }, t('reunion.nommer')))))); // prettier-ignore
}

function replique(x, elements, renommer) {
  // Passages surlignés, dans l'ordre du texte
  const marques = elements.map((p) => [x.texte.indexOf(p.citation), p]).filter(([i]) => i >= 0).sort((a, b) => a[0] - b[0]); // prettier-ignore
  const morceaux = [];
  let fin = 0;
  for (const [i, p] of marques) {
    if (i < fin) continue;
    const lien =
      p.etat === 'controlee'
        ? h('a', { href: `#/valider/${p.id}`, title: t(`type.${p.type}`) }, p.citation)
        : p.citation;
    morceaux.push(x.texte.slice(fin, i), h('mark', { class: p.type }, lien));
    fin = i + p.citation.length;
  }
  morceaux.push(x.texte.slice(fin));
  return h('div', { class: 'replique', id: `r${x.rang}` }, h('span', { class: 'temps' }, minutes(x.debut)), h('div', {},
    renommer ? h('button', { class: 'qui', type: 'button', onclick: renommer, title: t('reunion.renommer') }, x.nom) : h('strong', { class: 'qui' }, x.nom),
    h('p', {}, morceaux))); // prettier-ignore
}

async function renommer(r, x) {
  const d = await dialogue(t('reunion.renommer'), h('div', {}, h('p', {}, t('reunion.renommerTexte', { nom: x.nom })), champ(t('nom'), h('input', { name: 'nom', type: 'text', maxlength: '80', required: true, value: PROVISOIRE.test(x.nom) ? '' : x.nom }))), [[t('annuler'), ''], [t('enregistrer'), 'oui', 'principal']]); // prettier-ignore
  if (!d) return false;
  return api('PUT', `/reunions/${r.id}/intervenants`, { cle: x.cle, nom: d.nom });
}

async function editer(r) {
  const d = await dialogue(t('reunion.modifier'), h('div', {},
    champ(t('titre'), h('input', { name: 'titre', type: 'text', maxlength: '200', required: true, value: r.titre })),
    champ(t('date'), h('input', { name: 'date', type: 'date', value: r.date || '' })),
    champ(t('projet'), h('input', { name: 'projet', type: 'text', maxlength: '80', value: r.projet }))),
    [[t('annuler'), ''], [t('enregistrer'), 'oui', 'principal']]); // prettier-ignore
  if (!d) return false;
  return api('PATCH', `/reunions/${r.id}`, { titre: d.titre, date: d.date || null, projet: d.projet });
}

async function supprimer(r) {
  const d = await dialogue(t('reunion.supprimer'), h('p', {}, t('reunion.supprimerTexte')), [[t('annuler'), ''], [t('supprimer'), 'oui', 'danger']]); // prettier-ignore
  if (!d) return false;
  await api('DELETE', `/reunions/${r.id}`);
  location.hash = '#/';
  return false;
}
