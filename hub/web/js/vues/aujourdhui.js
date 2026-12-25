// Ce qui attend la personne, et ce que les réunions disent ensemble. Lu une fois à l'ouverture, jamais en boucle.
import { api, get, ici, peut } from '../api.js';
import { h, remplacer } from '../dom.js';
import { dateLongue, t } from '../i18n.js';
import { agir, aujourdhui, dansSeptJours, lienFiche, reglerStatut } from './fiche.js';

const MAXIMUM = 5;

export async function dessiner(zone) {
  const [actions, memoire] = await Promise.all([get(ici('/actions')), get(ici('/memoire'))]);
  const refaire = () => dessiner(zone);
  const parts = [...urgences(actions), ...rapprochements(memoire, refaire)];
  remplacer(zone, ...(parts.length ? [h('h2', { id: 't-jour' }, t('jour.titre')), ...parts] : []));
}

function urgences(actions) {
  const [jour, limite] = [aujourdhui(), dansSeptJours()];
  const a = actions.filter((x) => x.statut === 'ouverte' && x.echeance && x.echeance <= limite).sort((x, y) => x.echeance.localeCompare(y.echeance)); // prettier-ignore
  if (!a.length) return [];
  return [
    h('div', { class: 'carte' },
      h('ul', { class: 'puces' }, a.slice(0, MAXIMUM).map((x) => h('li', {}, h('a', { href: lienFiche(x.chemin) }, x.titre), ' ',
        h('span', { class: x.echeance < jour ? 'erreur' : 'fin' }, [t(x.echeance < jour ? 'suivi.retard' : 'suivi.semaine'), x.responsable, dateLongue(x.echeance), x.reports > 0 && t('suivi.reports', { n: x.reports })].filter(Boolean).join(' · '))))),
      h('a', { class: 'btn', href: '#/suivi' }, t('jour.suivi', { n: a.length }))),
  ]; // prettier-ignore
}

function rapprochements({ remplace, tenues, revient }, refaire) {
  const libre = peut('membre');
  const ecarter = (cle) => agir(() => api('POST', ici('/memoire/ecarter'), { cle }), refaire);
  const carte = (question, contenu, oui, cle, non = 'non') =>
    h('li', { class: 'carte memoire' }, h('h3', {}, question), contenu,
      libre && h('div', { class: 'boutons gauche' }, oui, h('button', { class: 'btn', type: 'button', onclick: ecarter(cle) }, t(non)))); // prettier-ignore
  const bouton = (texte, f) =>
    h('button', { class: 'btn principal', type: 'button', onclick: agir(f, refaire) }, texte);
  const passage = (href, texte, suite) => h('p', {}, h('a', { href }, texte), ' ', h('span', { class: 'fin' }, suite));
  const dite = (f) => passage(lienFiche(f.chemin), f.titre, dateLongue(f.date));
  const lignes = [
    ...remplace.map((r) => carte(t('jour.remplace'), [dite(r.ancienne), dite(r.nouvelle)],
      bouton(t('jour.remplaceOui'), () => api('POST', ici('/memoire/remplacer'), { ancienne: r.ancienne.chemin, nouvelle: r.nouvelle.chemin })), r.cle)),
    ...tenues.map((r) => carte(t(r.action.type === 'question' ? 'jour.repondue' : 'jour.tenue'),
      [dite(r.action), passage(`#/reunion/${r.passage.reunion_id}?r=${r.passage.rang}`, `« ${r.passage.texte} »`, dateLongue(r.passage.date))],
      bouton(t(r.action.type === 'question' ? 'jour.repondueOui' : 'jour.tenueOui'), () => reglerStatut(r.action.chemin, 'faite')), r.cle)),
    ...revient.map((r) => carte(t('jour.revient', { n: r.fiches.length }), r.fiches.map(dite), null, r.cle, 'jour.vu')),
  ]; // prettier-ignore
  return lignes.length ? [h('p', { class: 'fin' }, t('jour.memoire')), h('ul', { class: 'liste' }, lignes)] : [];
}
