// Avant la réunion : ce qui reste dû, ce qui n'a pas de réponse, ce qui a été décidé. Rien n'est inventé ni enregistré.
import { get, ici } from '../api.js';
import { champ, choix, h, icone } from '../dom.js';
import { dateLongue, t } from '../i18n.js';
import { aujourdhui, copier, lienFiche } from './fiche.js';

const DECISIONS = 8;

export async function montrer(zone, { params }) {
  const fiches = await get(ici('/fiches'));
  const projets = [...new Set(fiches.map((f) => f.projet).filter(Boolean))].sort();
  let projet = projets.includes(params.get('projet')) ? params.get('projet') : '';
  const corps = h('div');
  const dessiner = () => corps.replaceChildren(...page(rubriques(fiches, projet), projet));
  zone.append(
    h('a', { class: 'retour', href: '#/suivi' }, icone('gauche'), t('nav.suivi')),
    h('h1', {}, t('prep.titre')),
    h('p', { class: 'fin' }, t('prep.texte'))
  );
  if (projets.length)
    zone.append(champ(t('projet'), choix('projet', [['', t('prep.tous')], ...projets.map((p) => [p, p])], projet, { onchange: (e) => { projet = e.target.value; dessiner(); } }))); // prettier-ignore
  dessiner();
  zone.append(corps);
  return undefined;
}

/** [clé, fiches] : seulement les rubriques qui ont quelque chose à dire. */
export function rubriques(fiches, projet) {
  const jour = aujourdhui();
  const du = fiches.filter((f) => !projet || f.projet === projet);
  const ouvertes = (type) => du.filter((f) => f.type === type && f.statut === 'ouverte');
  const actions = ouvertes('action').sort((a, b) => (a.echeance || '9').localeCompare(b.echeance || '9'));
  const enRetard = (a) => a.echeance && a.echeance < jour;
  return [
    ['prep.retard', actions.filter(enRetard)],
    ['prep.actions', actions.filter((a) => !enRetard(a))],
    ['prep.questions', ouvertes('question')],
    ['prep.risques', ouvertes('risque')],
    ['prep.decisions', du.filter((f) => f.type === 'decision' && f.statut !== 'remplacee').sort((a, b) => b.date.localeCompare(a.date)).slice(0, DECISIONS)],
  ].filter(([, l]) => l.length); // prettier-ignore
}

const detail = (f) =>
  f.type === 'action'
    ? [f.responsable || t('nonPrecise'), f.echeance ? dateLongue(f.echeance) : t('suivi.sansDate'), f.reports > 0 && t('suivi.reports', { n: f.reports })].filter(Boolean).join(' · ') // prettier-ignore
    : f.date && dateLongue(f.date);

function page(liste, projet) {
  if (!liste.length) return [h('div', { class: 'vide' }, h('h2', {}, t('prep.vide')), h('p', {}, t('prep.videTexte')))];
  const texte = () =>
    [`# ${t('prep.titre')}${projet ? ` : ${projet}` : ''}`, ...liste.flatMap(([k, l]) => [`\n## ${t(k)}\n`, ...l.map((f) => `- ${f.titre} (${detail(f)})`)])].join('\n'); // prettier-ignore
  return [
    h('div', { class: 'boutons gauche' }, h('button', { class: 'btn principal', type: 'button', onclick: () => copier(`${texte()}\n`) }, t('prep.copier'))),
    ...liste.map(([k, l]) => h('section', { class: 'carte' }, h('h2', {}, `${t(k)} (${l.length})`),
      h('ul', { class: 'puces' }, l.map((f) => h('li', {}, h('a', { href: lienFiche(f.chemin) }, f.titre), ' ', h('span', { class: 'fin' }, detail(f))))))),
  ]; // prettier-ignore
}
