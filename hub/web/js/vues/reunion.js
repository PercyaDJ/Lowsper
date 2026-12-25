// Une réunion : son texte, ce qui en a été tiré et où, les noms des intervenants.
import { api, get, peut } from '../api.js';
import { champ, dialogue, h, icone, remplacer } from '../dom.js';
import { dateLongue, duree, erreurLisible, minutes, t } from '../i18n.js';
import { relancer } from './accueil.js';
import { agir as geste, ELEMENTS, retirer } from './fiche.js';
import { compteRendu, corrigerTexte, lectureIA, oublies, phrases, relecture, retenir, supprimer } from './relecture.js'; // prettier-ignore

// Nom donné par la séparation des voix, tant que personne n'a dit qui parle
const PROVISOIRE = /^(Intervenant|Speaker) \d+$/;
const EN_COURS = ['attente', 'transcription', 'analyse'];
const SUITES_MS = 15000; // après un geste, le compte rendu se refait en quelques secondes

export async function montrer(zone, { suite: [id], params }) {
  let minuteur;
  let fini = false;
  let affiche;
  let jusqua = 0;
  const choisis = new Map();
  const refaire = () => {
    jusqua = Date.now() + SUITES_MS;
    return dessiner(false);
  };
  const suivre = () => {
    if (!fini) minuteur = setTimeout(() => dessiner(false).catch(suivre), 2500);
  };
  const dessiner = async (premier) => {
    clearTimeout(minuteur);
    const r = await get(`/reunions/${id}`);
    if (fini) return;
    if (JSON.stringify(r) !== affiche) remplacer(zone, ...page(r, choisis, refaire));
    affiche = JSON.stringify(r);
    if (premier && params.has('r')) requestAnimationFrame(() => viser(params.get('r')));
    if (EN_COURS.includes(r.etat) || r.documents_en_cours || Date.now() < jusqua) suivre();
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

function page(r, choisis, refaire) {
  const elements = r.propositions.filter((p) => ELEMENTS.includes(p.type) && p.etat !== 'rejetee' && !p.perimee);
  const parRang = Map.groupBy ? Map.groupBy(elements, (p) => p.rang) : elements.reduce((m, p) => m.set(p.rang, [...(m.get(p.rang) || []), p]), new Map()); // prettier-ignore
  const agir = (f) => geste(f, refaire);
  const libre = peut('membre');
  // Validés, puis leur phrase a disparu d'une correction : la fiche reste, il faut pouvoir la retirer
  const perdus = r.propositions.filter((p) => ELEMENTS.includes(p.type) && p.etat === 'executee' && p.perimee && p.chemin); // prettier-ignore
  const decides = elements.filter((p) => p.etat !== 'controlee');
  const gestes = libre && !EN_COURS.includes(r.etat) && { corriger: (x) => agir(() => corrigerTexte(r.id, x)), retenir: (x) => agir(() => retenir(r.id, x.rang, phrases(x.texte))) }; // prettier-ignore
  return [
    h('a', { class: 'retour', href: '#/' }, icone('gauche'), t('nav.accueil')),
    h('h1', {}, r.titre),
    h('p', { class: 'fin' }, [dateLongue(r.date), r.heure, r.projet, r.duree && duree(r.duree), t(`source.${r.source}`)].filter(Boolean).join(' · ')),
    r.erreur && h('div', { class: 'avis', role: 'alert' }, icone('alerte'), h('div', {}, h('p', {}, h('strong', {}, t(r.etat === 'echec' ? 'etat.echec' : 'reunion.incomplete'))), h('p', {}, erreurLisible(r.erreur)), libre && r.etat === 'echec' && h('button', { class: 'btn', type: 'button', onclick: agir(() => relancer(r.id)) }, t('reunion.relancer')))),
    EN_COURS.includes(r.etat) && h('div', { class: 'carte', role: 'status' }, h('p', {}, t(`etat.${r.etat}`)), h('progress', { max: '1', value: r.etat === 'transcription' ? String(r.avancement) : null, 'aria-label': t(`etat.${r.etat}`) })),
    h('div', { class: 'boutons gauche' },
      r.propositions.filter((p) => p.type === 'email' && ['validee', 'modifiee', 'executee'].includes(p.etat)).slice(-1).map((p) => h('a', { class: 'btn', href: `/api/propositions/${p.id}/brouillon.eml`, download: '' }, t('telecharger.email'))),
      libre && h('button', { class: 'btn', type: 'button', onclick: agir(() => editer(r)) }, t('reunion.modifier')),
      r.repliques.length > 0 && h('a', { class: 'btn', href: `/api/reunions/${r.id}/reunion.md`, download: '' }, t('cr.telecharger')),
      libre && h('button', { class: 'btn', type: 'button', onclick: agir(() => supprimer(r)) }, t('supprimer'))),
    relecture(r, choisis, viser, refaire),
    oublies(r, viser, refaire),
    compteRendu(r, refaire),
    decides.length + perdus.length > 0 && h('section', { class: 'carte', 'aria-labelledby': 't-elements' }, h('h2', { id: 't-elements' }, t('reunion.elements')),
      h('ul', { class: 'puces' }, decides.map((p) => h('li', {}, h('span', { class: `genre ${p.type}` }, t(`type.${p.type}`)), ' ', p.contenu.texte, ' ',
        h('button', { class: 'lien', type: 'button', onclick: () => viser(p.rang) }, t('reunion.passage')), ' ',
        h('span', { class: 'fin' }, t(`etatp.${p.etat}`)))),
        perdus.map((p) => h('li', {}, h('span', { class: `genre ${p.type}` }, t(`type.${p.type}`)), ' ', p.contenu.texte, ' ',
          h('span', { class: 'doute' }, icone('alerte'), t('reunion.perdue')), ' ',
          libre && h('button', { class: 'lien', type: 'button', 'aria-label': `${t('fiche.retirerOui')} : ${p.contenu.texte}`, onclick: agir(() => retirer(p, `/espaces/${r.espace_id}`)) }, t('fiche.retirerOui')))))),
    libre && !EN_COURS.includes(r.etat) && quiParle(r, (x) => agir(() => renommer(r, x))),
    lectureIA(r, refaire),
    r.notes && h('section', { class: 'carte' }, h('h2', {}, t('reunion.notes')), h('div', { class: 'brut' }, r.notes.split('\n').map((x) => ligneDeNote(x, r.repliques)))),
    h('section', { class: 'transcript', 'aria-labelledby': 't-texte' }, h('h2', { id: 't-texte' }, t('reunion.texte')),
      r.repliques.length ? r.repliques.map((x) => replique(x, parRang.get(x.rang) || [], libre && agir(() => renommer(r, x)), gestes)) : h('p', { class: 'fin' }, t('reunion.sansTexte'))),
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

// Une ligne qui porte une heure (moment marqué, note prise) mène au passage dit à ce moment
function ligneDeNote(ligne, repliques) {
  const m = /\b(\d{1,2}):(\d\d):(\d\d)\b/.exec(ligne);
  const quand = m && Number(m[1]) * 3600 + Number(m[2]) * 60 + Number(m[3]);
  const x = m && repliques.filter((y) => y.debut <= quand).at(-1);
  return x ? h('div', {}, h('button', { class: 'lien', type: 'button', onclick: () => viser(x.rang) }, ligne)) : `${ligne}\n`; // prettier-ignore
}

function replique(x, elements, renommer, gestes) {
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
    gestes && h('span', { class: 'gestes' },
      h('button', { class: 'rond', type: 'button', onclick: gestes.retenir(x), 'aria-label': t('oubli.retenirA', { t: minutes(x.debut) }), title: t('oubli.retenir') }, icone('plus')),
      h('button', { class: 'rond', type: 'button', onclick: gestes.corriger(x), 'aria-label': t('corriger.a', { t: minutes(x.debut) }), title: t('corriger.titre') }, icone('crayon'))),
    h('p', {}, morceaux),
    x.origine && h('details', { class: 'fin' }, h('summary', {}, t('corriger.corrige')), h('p', {}, x.origine)))); // prettier-ignore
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
  const lu = { titre: r.titre, date: r.date || '', projet: r.projet };
  return api('PATCH', `/reunions/${r.id}`, { titre: d.titre, date: d.date || null, projet: d.projet, lu });
}
