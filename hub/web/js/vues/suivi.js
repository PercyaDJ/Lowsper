// Suivi : actions par échéance ou par personne, reporting par projet, exports.
import { api, etat, get, ici, peut } from '../api.js';
import { annoncer, champ, choix, h, icone, remplacer } from '../dom.js';
import { dateLongue, erreurLisible, t } from '../i18n.js';
import { agir, aujourdhui, choixStatut, corriger, dansSeptJours, lienFiche } from './fiche.js';

export async function montrer(zone) {
  let [actions, fiches] = await Promise.all([get(ici('/actions')), get(ici('/fiches'))]);
  const relire = async () => {
    actions = await get(ici('/actions'));
    dessiner();
  };
  let par = 'echeance';
  let toutes = false;
  const liste = h('div');
  const dessiner = () => {
    remplacer(boutons,
      ...['echeance', 'responsable'].map((x) => h('button', { type: 'button', 'aria-pressed': String(x === par), onclick: () => { par = x; dessiner(); } }, t(`suivi.par.${x}`))),
      h('button', { type: 'button', 'aria-pressed': String(toutes), onclick: () => { toutes = !toutes; dessiner(); } }, t('suivi.toutes')),
    ); // prettier-ignore
    remplacer(
      liste,
      ...groupes(
        actions.filter((a) => toutes || a.statut === 'ouverte'),
        par,
        dessiner,
        relire
      )
    );
  };
  const boutons = h('div', { class: 'filtres', role: 'group', 'aria-label': t('suivi.classer') });
  zone.append(h('h1', {}, t('suivi.titre')));
  if (fiches.length)
    zone.append(h('p', {}, h('a', { class: 'btn', href: '#/preparer' }, icone('suivi'), t('prep.ouvrir'))));
  if (actions.length) {
    dessiner();
    zone.append(boutons, liste, exports());
  } else {
    zone.append(h('div', { class: 'vide' }, h('h2', {}, t('suivi.vide')), h('p', {}, t('suivi.videTexte'))));
    if (fiches.length) zone.append(exports());
  }
  const projets = [...new Set(fiches.map((f) => f.projet).filter(Boolean))].sort();
  if (projets.length && peut('membre')) zone.append(reporting(projets));
  return undefined;
}

function groupes(actions, par, dessiner, relire) {
  if (!actions.length) return [h('p', { class: 'vide' }, t('suivi.rien'))];
  const [jour, semaine] = [aujourdhui(), dansSeptJours()];
  const cle = par === 'responsable'
    ? (a) => a.responsable || t('nonPrecise')
    : (a) => t(!a.echeance ? 'suivi.sansDate' : a.echeance < jour ? 'suivi.retard' : a.echeance <= semaine ? 'suivi.semaine' : 'suivi.plusTard'); // prettier-ignore
  const ordre = [...actions].sort((a, b) => (a.echeance || '9').localeCompare(b.echeance || '9'));
  const m = new Map();
  for (const a of ordre) m.set(cle(a), [...(m.get(cle(a)) || []), a]);
  const noms = par === 'responsable' ? [...m.keys()].sort() : [...m.keys()];
  return noms.map((g) => h('section', {}, h('h2', {}, `${g} (${m.get(g).length})`), h('ul', { class: 'liste' }, m.get(g).map((a) =>
    h('li', { class: 'carte ligne' },
      h('div', {}, h('a', { href: lienFiche(a.chemin) }, a.titre),
        h('p', { class: a.echeance && a.echeance < jour && a.statut === 'ouverte' ? 'erreur' : 'fin' }, [a.responsable || t('nonPrecise'), a.echeance ? dateLongue(a.echeance) : t('suivi.sansDate'), a.reports > 0 && t('suivi.reports', { n: a.reports }), a.projet].filter(Boolean).join(' · ')),
        a.erreur && h('p', { class: 'doute' }, icone('alerte'), t('fiche.erreur'))),
      h('div', { class: 'boutons' }, peut('membre') && h('button', { class: 'btn', type: 'button', 'aria-label': `${t('modifier')} : ${a.titre}`, onclick: agir(() => corriger(a), relire) }, t('modifier')),
        choixStatut(a, dessiner, peut('membre')))))))); // prettier-ignore
}

function exports() {
  const l = (suite, texte) =>
    h('a', { class: 'btn', href: `/api/espaces/${etat.espace.id}/${suite}`, download: '' }, texte);
  return h('section', { class: 'carte' }, h('h2', {}, t('suivi.exporter')), h('p', { class: 'fin' }, t('suivi.exporterTexte')),
    h('div', { class: 'boutons gauche' }, l('actions.csv', 'CSV'), l('actions.json', 'JSON'), l('echeances.ics', t('suivi.agenda')), l('archive.zip', t('suivi.archive')))); // prettier-ignore
}

function reporting(projets) {
  const b = h('button', { class: 'btn principal', type: 'submit' }, t('suivi.preparer'));
  return h('form', {
    class: 'carte',
    onsubmit: async (e) => {
      e.preventDefault();
      b.disabled = true;
      try {
        await api('POST', ici('/reporting'), { projet: new FormData(e.target).get('projet') });
        annoncer(t('suivi.demande'));
      } catch (x) {
        annoncer(erreurLisible(x.code));
      }
      b.disabled = false;
    },
  }, h('h2', {}, t('suivi.reporting')), h('p', { class: 'fin' }, t('suivi.reportingTexte')), champ(t('projet'), choix('projet', projets.map((p) => [p, p]), projets[0])), b); // prettier-ignore
}
