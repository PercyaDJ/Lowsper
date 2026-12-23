// Suivi : actions par échéance ou par personne, reporting par projet, exports.
import { api, etat, get, ici, peut } from '../api.js';
import { annoncer, champ, choix, h } from '../dom.js';
import { dateLongue, erreurLisible, t } from '../i18n.js';

const STATUTS = ['ouverte', 'faite', 'abandonnee'];

export async function montrer(zone) {
  const [actions, fiches] = await Promise.all([get(ici('/actions')), get(ici('/fiches'))]);
  let par = 'echeance';
  let toutes = false;
  const liste = h('div');
  const dessiner = () => {
    boutons.replaceChildren(
      ...['echeance', 'responsable'].map((x) => h('button', { type: 'button', 'aria-pressed': String(x === par), onclick: () => { par = x; dessiner(); } }, t(`suivi.par.${x}`))),
      h('button', { type: 'button', 'aria-pressed': String(toutes), onclick: () => { toutes = !toutes; dessiner(); } }, t('suivi.toutes')),
    ); // prettier-ignore
    liste.replaceChildren(
      ...groupes(
        actions.filter((a) => toutes || a.statut === 'ouverte'),
        par,
        dessiner
      )
    );
  };
  const boutons = h('div', { class: 'filtres', role: 'group', 'aria-label': t('suivi.classer') });
  zone.append(h('h1', {}, t('suivi.titre')));
  if (actions.length) {
    dessiner();
    zone.append(boutons, liste, exports());
  } else zone.append(h('div', { class: 'vide' }, h('h2', {}, t('suivi.vide')), h('p', {}, t('suivi.videTexte'))));
  const projets = [...new Set(fiches.map((f) => f.projet).filter(Boolean))].sort();
  if (projets.length && peut('membre')) zone.append(reporting(projets));
  return undefined;
}

function groupes(actions, par, dessiner) {
  if (!actions.length) return [h('p', { class: 'vide' }, t('suivi.rien'))];
  const aujourdhui = new Date().toLocaleDateString('sv-SE');
  const semaine = new Date(Date.now() + 7 * 86400000).toLocaleDateString('sv-SE');
  const cle = par === 'responsable'
    ? (a) => a.responsable || t('nonPrecise')
    : (a) => t(!a.echeance ? 'suivi.sansDate' : a.echeance < aujourdhui ? 'suivi.retard' : a.echeance <= semaine ? 'suivi.semaine' : 'suivi.plusTard'); // prettier-ignore
  const ordre = [...actions].sort((a, b) => (a.echeance || '9').localeCompare(b.echeance || '9'));
  const m = new Map();
  for (const a of ordre) m.set(cle(a), [...(m.get(cle(a)) || []), a]);
  const noms = par === 'responsable' ? [...m.keys()].sort() : [...m.keys()];
  return noms.map((g) => h('section', {}, h('h2', {}, `${g} (${m.get(g).length})`), h('ul', { class: 'liste' }, m.get(g).map((a) =>
    h('li', { class: 'carte ligne' },
      h('div', {}, h('a', { href: `#/savoir/fiche?c=${encodeURIComponent(a.chemin)}` }, a.titre),
        h('p', { class: a.echeance && a.echeance < aujourdhui && a.statut === 'ouverte' ? 'erreur' : 'fin' }, [a.responsable || t('nonPrecise'), a.echeance ? dateLongue(a.echeance) : t('suivi.sansDate'), a.projet].filter(Boolean).join(' · '))),
      choix('statut', STATUTS.map((s) => [s, t(`statut.${s}`)]), a.statut, {
        'aria-label': t('suivi.statut', { titre: a.titre }), disabled: !peut('membre'),
        onchange: async (e) => {
          const avant = a.statut;
          try {
            await api('POST', ici('/statut'), { chemin: a.chemin, statut: e.target.value });
            a.statut = e.target.value;
            annoncer(t('suivi.fait'));
          } catch (x) {
            a.statut = avant;
            annoncer(erreurLisible(x.code));
          }
          dessiner();
        },
      })))))); // prettier-ignore
}

function exports() {
  const l = (suite, texte) =>
    h('a', { class: 'btn', href: `/api/espaces/${etat.espace.id}/${suite}`, download: '' }, texte);
  return h('section', { class: 'carte' }, h('h2', {}, t('suivi.exporter')), h('p', { class: 'fin' }, t('suivi.exporterTexte')),
    h('div', { class: 'boutons gauche' }, l('actions.csv', 'CSV'), l('actions.json', 'JSON'), l('echeances.ics', t('suivi.agenda')))); // prettier-ignore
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
