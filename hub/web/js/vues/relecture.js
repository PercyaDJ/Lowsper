// Juste après la réunion : tout trier sur une page, puis un compte rendu prêt à copier.
import { compter as compterAttente } from '../app.js';
import { api, etat, get, peut } from '../api.js';
import { annoncer, champ, choix, dialogue, h, icone } from '../dom.js';
import { dateLongue, erreurLisible, instant, t } from '../i18n.js';
import { rendre } from '../markdown.js';
import { agir, copier, ELEMENTS } from './fiche.js';
import { MOTIFS } from './valider.js';

// Une date déjà passée ne met pas en doute ce qui a été dit : elle est signalée, sans retenir l'élément
const grave = (p) => Math.max(0, ...p.objections.filter((o) => o.code !== 'echeance_passee').map((o) => o.gravite)); // prettier-ignore

/** Choix gardés entre deux affichages : la page se redessine dès qu'un nom ou une phrase change. */
export function relecture(r, choisis, viser, refaire) {
  const attente = r.propositions.filter((p) => p.etat === 'controlee' && !p.perimee && ELEMENTS.includes(p.type));
  if (!attente.length || !peut('membre')) return null;
  const valeur = (p) => choisis.get(p.id) ?? (grave(p) > 1 ? 'attendre' : 'valider');
  const b = h('button', { class: 'btn principal', type: 'button' });
  const compter = () => {
    const n = (f) => attente.filter((p) => f(valeur(p))).length;
    const [garde, attend] = [n((v) => v === 'valider'), n((v) => v === 'attendre')];
    const ecarte = attente.length - garde - attend;
    b.textContent = [garde > 0 && t('relire.garder', { n: garde }), ecarte > 0 && t('relire.ecarter', { n: ecarte })].filter(Boolean).join(', ') || t('relire.rien'); // prettier-ignore
    b.disabled = !garde && !ecarte;
  };
  b.addEventListener('click', async () => {
    // Un bouton désactivé perd le clavier : le titre le garde jusqu'au nouvel affichage
    const titre = b.closest('section').querySelector('h2');
    titre.tabIndex = -1;
    titre.focus({ preventScroll: true });
    b.disabled = true;
    const decisions = attente.filter((p) => valeur(p) !== 'attendre').map((p) => {
      const v = valeur(p);
      return { id: p.id, version: p.version, decision: v === 'valider' ? v : 'rejeter', motif: v === 'valider' ? null : v };
    }); // prettier-ignore
    try {
      const d = await api('POST', `/reunions/${r.id}/relecture`, { decisions });
      annoncer(t('relire.fait', { n: d.decisions }));
      choisis.clear();
      void compterAttente();
    } catch (e) {
      annoncer(erreurLisible(e.code));
    }
    await refaire();
  });
  compter();
  const options = [['valider', t('relire.oui')], ['attendre', t('relire.attendre')], ...MOTIFS.map((m) => [m, `${t('rejeter')} : ${t(`motif.${m}`)}`])]; // prettier-ignore
  return h('section', { class: 'carte', 'aria-labelledby': 't-relire' }, h('h2', { id: 't-relire' }, t('relire.titre')),
    h('p', { class: 'fin' }, t('relire.texte')),
    h('ul', { class: 'liste' }, attente.map((p) => h('li', { class: 'ligne' },
      h('div', {}, h('p', {}, h('span', { class: `genre ${p.type}` }, t(`type.${p.type}`)), ' ', p.contenu.texte),
        p.type === 'action' && h('p', { class: 'fin' }, [p.contenu.responsable || t('nonPrecise'), p.contenu.echeance ? dateLongue(p.contenu.echeance) : t('suivi.sansDate')].join(' · ')),
        p.objections.filter((o) => o.gravite > 1).map((o) => h('p', { class: 'doute' }, icone('alerte'), t(`obj.${o.code}`))),
        h('button', { class: 'lien', type: 'button', onclick: () => viser(p.rang) }, t('reunion.passage')), ' ',
        h('a', { class: 'lien', href: `#/valider/${p.id}` }, t('modifier'))),
      choix('decision', options, valeur(p), { 'aria-label': t('relire.choix', { texte: p.contenu.texte }), onchange: (e) => { choisis.set(p.id, e.target.value); compter(); } })))),
    h('div', { class: 'boutons gauche' }, b)); // prettier-ignore
}

/** Passages que les règles n'ont pas retenus, mais qui ressemblent à un engagement ou une question. */
export function oublies(r, viser, refaire) {
  if (!r.oublies.length || !peut('membre')) return null;
  return h('section', { class: 'carte', 'aria-labelledby': 't-oubli' }, h('h2', { id: 't-oubli' }, t('oubli.titre')),
    h('p', { class: 'fin' }, t('oubli.texte')),
    h('ul', { class: 'liste' }, r.oublies.map((o) => h('li', { class: 'ligne' },
      h('div', {}, h('p', {}, `« ${o.texte} »`), h('button', { class: 'lien', type: 'button', onclick: () => viser(o.rang) }, t('reunion.passage'))),
      h('button', { class: 'btn', type: 'button', 'aria-label': `${t('oubli.retenir')} : ${o.texte}`, onclick: agir(() => retenir(r.id, o.rang, [o.texte]), refaire) }, t('oubli.retenir')))))); // prettier-ignore
}

export async function retenir(rid, rang, phrases) {
  const types = h('fieldset', {}, h('legend', {}, t('oubli.quoi')), ELEMENTS.map((x) => h('label', { class: 'option' }, h('input', { type: 'radio', name: 'type', value: x, required: true }), t(`type.${x}`)))); // prettier-ignore
  const d = await dialogue(t('oubli.retenir'), h('div', {},
    phrases.length > 1 ? champ(t('oubli.phrase'), choix('texte', phrases.map((p) => [p, p.length > 90 ? `${p.slice(0, 90)}…` : p]), phrases[0])) : h('p', {}, `« ${phrases[0]} »`),
    types), [[t('annuler'), ''], [t('oubli.retenir'), 'oui', 'principal']]); // prettier-ignore
  if (!d) return false;
  await api('POST', `/reunions/${rid}/elements`, { rang, texte: d.texte || phrases[0], type: d.type });
  annoncer(t('oubli.fait'));
  return true;
}

/** Une phrase par ligne de choix. Le serveur vérifie de toute façon qu'elle est dans le texte. */
export const phrases = (texte) => texte.split(/(?<=[.!?…])\s+/).filter((x) => x.trim());

export async function corrigerTexte(rid, x) {
  const d = await dialogue(t('corriger.titre'), h('div', {}, h('p', { class: 'fin' }, t('corriger.texte')),
    champ(t('texte'), h('textarea', { name: 'texte', rows: '6', required: true, value: x.texte }))),
    [[t('annuler'), ''], [t('enregistrer'), 'oui', 'principal']]); // prettier-ignore
  if (!d) return false;
  await api('PUT', `/reunions/${rid}/repliques/${x.rang}`, { texte: d.texte, lu: x.texte });
  annoncer(t('enregistre'));
  return true;
}

/** Montré une fois tout trié et refait : avant, il contient encore des éléments que personne n'a gardés. */
export function compteRendu(r, refaire) {
  const elements = r.propositions.filter((p) => ELEMENTS.includes(p.type) && !p.perimee);
  const doc = r.propositions.filter((p) => p.type === 'compte_rendu' && p.etat !== 'rejetee').at(-1);
  if (!elements.some((p) => ['validee', 'modifiee', 'executee'].includes(p.etat))) return null;
  const carte = (texte, ...suite) =>
    h('section', { class: 'carte', 'aria-labelledby': 't-cr' }, h('h2', { id: 't-cr' }, t('type.compte_rendu')), h('p', { class: 'fin' }, t(texte)), suite); // prettier-ignore
  if (elements.some((p) => p.etat === 'controlee')) return carte('cr.attente');
  if (r.documents_en_cours) return carte('cr.refait');
  if (!doc) return null;
  const valider = () => api('POST', `/propositions/${doc.id}/decision`, { decision: 'valider', version: doc.version });
  return carte('cr.complet', rendre(doc.contenu.corps.replace(/^# .*\n/, ''), {}, 3),
    h('div', { class: 'boutons gauche' },
      h('button', { class: 'btn principal', type: 'button', onclick: () => copier(doc.contenu.corps) }, t('cr.copier')),
      doc.etat === 'controlee' && peut('membre') && h('button', { class: 'btn', type: 'button', onclick: agir(valider, refaire) }, t('cr.valider')))); // prettier-ignore
}

export function lectureIA(r, refaire) {
  const { modele, externe } = etat.session.ia;
  if (!modele || !peut('membre') || r.etat !== 'prete') return null;
  const l = r.lecture_ia;
  return h('section', { class: 'carte ligne' }, h('div', {}, h('h2', {}, t('ialire.titre')), h('p', { class: 'fin' }, t(externe ? 'ialire.externe' : 'ialire.texte', { modele })),
    l && h('p', { class: 'fin' }, t(l.resultat === 'ok' ? 'ialire.faite' : 'ialire.echec', { quand: instant(l.quand) }))),
    h('button', { class: 'btn', type: 'button', onclick: agir(() => api('POST', `/reunions/${r.id}/ia`), refaire) }, t('ialire.bouton'))); // prettier-ignore
}

export async function supprimer(r) {
  const fichiers = await get(`/reunions/${r.id}/fichiers`);
  const d = await dialogue(t('reunion.supprimer'), h('div', {}, h('p', {}, t('reunion.supprimerTexte')),
    fichiers.length > 0 && h('label', { class: 'option' }, h('input', { type: 'checkbox', name: 'fiches', value: '1' }), t('reunion.supprimerFiches', { n: fichiers.length })),
    fichiers.length > 0 && h('details', {}, h('summary', {}, t('reunion.lesFiches')), h('ul', { class: 'puces' }, fichiers.map((f) => h('li', {}, f))), h('p', { class: 'fin' }, t('reunion.fichesPartagees')))),
    [[t('annuler'), ''], [t('supprimer'), 'oui', 'danger']]); // prettier-ignore
  if (!d) return false;
  await api('DELETE', `/reunions/${r.id}?fiches=${d.fiches ? 'true' : 'false'}`);
  location.hash = '#/';
  return false;
}
