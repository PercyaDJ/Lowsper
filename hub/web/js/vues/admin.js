// Administration : espaces, personnes, jetons, modèles, journal, indicateurs.
import { afficher, dessiner, ouvrirSession } from '../app.js';
import { api, etat, get, ici, peut } from '../api.js';
import { annoncer, champ, choix, dialogue, h } from '../dom.js';
import { duree, erreurLisible, instant, t } from '../i18n.js';

const ROLES = ['lecteur', 'membre', 'administrateur'];

const SECTIONS = {
  indicateurs: [() => !!etat.espace, indicateurs],
  espaces: [() => etat.session.admin || peut('administrateur'), espaces],
  personnes: [() => etat.session.admin, personnes],
  jetons: [() => !!etat.espace, jetons],
  modeles: [() => true, modeles],
  journal: [() => etat.session.admin || peut('administrateur'), journal],
};

export async function montrer(zone, { suite }) {
  const permises = Object.keys(SECTIONS).filter((s) => SECTIONS[s][0]());
  const section = permises.includes(suite[0]) ? suite[0] : permises[0];
  const corps = h('div');
  zone.append(
    h('h1', {}, t('admin.titre')),
    h('nav', { class: 'filtres', 'aria-label': t('admin.sections') }, permises.map((s) => h('a', { href: `#/admin/${s}`, 'aria-current': s === section ? 'page' : null }, t(`admin.${s}`)))),
    corps,
  ); // prettier-ignore
  const refaire = async () => corps.replaceChildren(...(await SECTIONS[section][1](refaire)).filter(Boolean));
  await refaire();
  return undefined;
}

/** Action d'un bouton ou d'un formulaire : erreur affichée, page relue. */
const agir = (f, refaire) => async (e) => {
  e?.preventDefault?.();
  try {
    if ((await f(e?.target instanceof HTMLFormElement ? Object.fromEntries(new FormData(e.target)) : e)) !== false)
      await refaire();
  } catch (x) {
    annoncer(erreurLisible(x.code || 'erreur_interne'));
    if (!(e?.target instanceof HTMLFormElement)) await refaire().catch(() => {});
  }
};
const ligne = (name, autres = {}) => h('input', { name, type: 'text', maxlength: '200', ...autres });
const tableau = (tetes, lignes) => h('div', { class: 'defile', tabindex: '0', role: 'group', 'aria-label': tetes[0] }, h('table', {}, h('thead', {}, h('tr', {}, tetes.map((x) => h('th', { scope: 'col' }, x)))), h('tbody', {}, lignes.map((l) => h('tr', {}, l.map((x) => h('td', {}, x))))))); // prettier-ignore

/** Secret montré une seule fois. */
const montrerSecret = (titre, texte, secret) =>
  dialogue(titre, h('div', {}, h('p', {}, texte), h('input', { class: 'secret', type: 'text', readonly: true, value: secret, 'aria-label': titre, onfocus: (e) => e.target.select() })), [[t('compris'), 'oui', 'principal']]); // prettier-ignore

// --- Indicateurs ---

async function indicateurs() {
  const d = await get(ici('/indicateurs'));
  if (!d.decisions) return [h('div', { class: 'vide' }, h('h2', {}, t('ind.vide')), h('p', {}, t('ind.videTexte')))];
  const total = (k) => Object.values(d.par_type).reduce((s, x) => s + x[k], 0);
  const v = total('validee'), m = total('modifiee'), r = total('rejetee'); // prettier-ignore
  const pct = (n) => `${Math.round((100 * n) / (v + m + r))} %`;
  const tuile = (n, texte) => h('div', { class: 'tuile' }, h('strong', {}, n), h('span', {}, texte));
  return [
    h('p', { class: 'fin' }, t('ind.texte')),
    h('div', { class: 'tuiles' }, tuile(pct(v), t('ind.validees')), tuile(pct(m), t('ind.modifiees')), tuile(pct(r), t('ind.rejetees')), tuile(duree(d.delai_median_s), t('ind.delai')), tuile(String(total('controlee')), t('ind.attente'))),
    h('h2', {}, t('ind.parType')),
    tableau([t('ind.type'), t('ind.validees'), t('ind.modifiees'), t('ind.rejetees'), t('ind.attente')], Object.entries(d.par_type).map(([k, x]) => [t(`type.${k}`), x.validee, x.modifiee, x.rejetee, x.controlee].map(String))),
    Object.keys(d.motifs).length > 0 && h('h2', {}, t('ind.motifs')),
    Object.keys(d.motifs).length > 0 && tableau([t('ind.motif'), t('ind.nombre')], Object.entries(d.motifs).sort((a, b) => b[1] - a[1]).map(([k, n]) => [t(`motif.${k}`), String(n)])),
  ]; // prettier-ignore
}

// --- Espaces et droits ---

async function espaces() {
  const { admin } = etat.session;
  const liste = admin
    ? await get('/espaces', { tous: true })
    : etat.session.espaces.filter((e) => e.role === 'administrateur');
  const relire = async () => {
    await ouvrirSession();
    // Le sélecteur d'espace de l'en-tête change aussi
    dessiner();
  };
  const cartes = await Promise.all(liste.map(async (e) => {
    const { membres, annuaire } = await get(`/espaces/${e.id}/membres`);
    const absents = annuaire.filter((u) => !membres.some((m) => m.id === u.id));
    const droit = (uid, role) => api('PUT', `/espaces/${e.id}/membres/${uid}`, { role });
    return h('details', { class: 'carte', open: liste.length === 1 }, h('summary', {}, h('strong', {}, e.nom), h('span', { class: 'fin' }, ` ${t('esp.membres', { n: membres.length })}`)),
      h('h3', {}, t('esp.droits')),
      h('ul', { class: 'liste' }, membres.map((m) => h('li', { class: 'ligne' }, h('span', {}, m.nom), h('div', { class: 'boutons' },
        choix('role', ROLES.map((r) => [r, t(`role.${r}`)]), m.role, { 'aria-label': t('esp.droitDe', { nom: m.nom }), onchange: agir((x) => droit(m.id, x.target.value), relire) }),
        h('button', { class: 'btn', type: 'button', 'aria-label': t('esp.retirerNom', { nom: m.nom }), onclick: agir(() => droit(m.id, null), relire) }, t('esp.retirer')))))),
      absents.length > 0 && h('form', { class: 'enligne', onsubmit: agir((d) => droit(d.uid, d.role), relire) },
        champ(t('esp.ajouter'), choix('uid', absents.map((u) => [u.id, u.nom]), absents[0].id)), champ(t('role'), choix('role', ROLES.map((r) => [r, t(`role.${r}`)]), 'membre')), h('button', { class: 'btn', type: 'submit' }, t('ajouter'))),
      e.role === 'administrateur' && h('form', { onsubmit: agir(async (d) => {
        await api('PUT', `/espaces/${e.id}/reglages`, { vocabulaire: d.vocabulaire, dossier_notes: d.dossier_notes ?? e.dossier_notes });
        annoncer(t('enregistre'));
      }, relire) }, h('h3', {}, t('esp.reglages')),
        champ(t('esp.vocabulaire'), h('textarea', { name: 'vocabulaire', rows: '3', maxlength: '600', value: e.vocabulaire || '' }), t('esp.vocabulaireAide')),
        admin && champ(t('esp.notes'), ligne('dossier_notes', { value: e.dossier_notes || '' }), t('esp.notesAide')),
        h('button', { class: 'btn', type: 'submit' }, t('enregistrer'))));
  })); // prettier-ignore
  return [
    h('p', { class: 'fin' }, t('esp.texte')),
    ...cartes,
    admin && h('form', { class: 'carte', onsubmit: agir((d) => api('POST', '/espaces', d), relire) }, h('h2', {}, t('espace.creer')),
      champ(t('nom'), ligne('nom', { required: true, maxlength: '60' }), t('esp.nomAide')), champ(t('esp.langue'), choix('langue', [['fr', 'Français'], ['en', 'English']], 'fr')),
      h('button', { class: 'btn principal', type: 'submit' }, t('creer'))),
  ]; // prettier-ignore
}

// --- Personnes ---

async function personnes(refaire) {
  const gens = await get('/utilisateurs');
  const lien = (jeton) =>
    montrerSecret(t('per.lien'), t('per.lienTexte'), `${location.origin}/#/activation?jeton=${jeton}`);
  const nouveau = async (u) => lien((await api('POST', `/utilisateurs/${u.id}/jeton`)).jeton);
  return [
    h('ul', { class: 'liste' }, gens.map((u) => h('li', { class: 'carte ligne' },
      h('div', {}, h('strong', {}, u.nom), h('p', { class: 'fin' }, [u.identifiant, u.admin && t('per.admin'), !u.actif ? t('per.desactive') : !u.active && t('per.attente')].filter(Boolean).join(' · '))),
      h('div', { class: 'boutons' },
        h('button', { class: 'btn', type: 'button', onclick: agir(() => nouveau(u), refaire) }, t('per.nouveauLien')),
        h('button', { class: 'btn', type: 'button', onclick: agir(() => api('PATCH', `/utilisateurs/${u.id}`, { actif: u.actif, admin: !u.admin }), refaire) }, t(u.admin ? 'per.retirerAdmin' : 'per.donnerAdmin')),
        h('button', { class: 'btn', type: 'button', onclick: agir(() => api('PATCH', `/utilisateurs/${u.id}`, { actif: !u.actif, admin: u.admin }), refaire) }, t(u.actif ? 'per.desactiver' : 'per.reactiver')))))),
    h('form', { class: 'carte', onsubmit: agir(async (d) => lien((await api('POST', '/utilisateurs', { identifiant: d.identifiant, nom: d.nom, admin: !!d.admin })).jeton), refaire) },
      h('h2', {}, t('per.ajouter')), champ(t('nom'), ligne('nom', { required: true, autocomplete: 'off' })), champ(t('cx.identifiant'), ligne('identifiant', { required: true, autocapitalize: 'none', autocomplete: 'off' }), t('cx.identifiantAide')),
      h('label', { class: 'option' }, h('input', { type: 'checkbox', name: 'admin', value: '1' }), t('per.adminCase')),
      h('button', { class: 'btn principal', type: 'submit' }, t('per.creer'))),
  ]; // prettier-ignore
}

// --- Jetons d'API ---

async function jetons(refaire) {
  const liste = await get('/jetons');
  const permis = ROLES.slice(0, 1 + Math.min(1, ROLES.indexOf(etat.espace.role)));
  return [
    h('p', { class: 'fin' }, t('jet.texte')),
    liste.length > 0 && h('ul', { class: 'liste' }, liste.map((j) => h('li', { class: 'carte ligne' },
      h('div', {}, h('strong', {}, j.nom), h('p', { class: 'fin' }, [etat.session.espaces.find((e) => e.id === j.espace_id)?.nom, t(`role.${j.role}`), t('jet.expire', { date: instant(j.expire_le) })].filter(Boolean).join(' · '))),
      h('button', { class: 'btn danger', type: 'button', onclick: agir(() => api('DELETE', `/jetons/${j.id}`), refaire) }, t('jet.revoquer'))))),
    h('form', { class: 'carte', onsubmit: agir(async (d) => {
      const r = await api('POST', '/jetons', { espace_id: etat.espace.id, nom: d.nom, role: d.role, jours: Number(d.jours) });
      await montrerSecret(t('jet.nouveau'), t('jet.une'), r.jeton);
    }, refaire) }, h('h2', {}, t('jet.creer', { espace: etat.espace.nom })), champ(t('jet.usage'), ligne('nom', { required: true })), champ(t('role'), choix('role', permis.map((r) => [r, t(`role.${r}`)]), 'lecteur')),
      champ(t('jet.duree'), choix('jours', [['30', t('duree.j', { n: 30 })], ['90', t('duree.j', { n: 90 })], ['365', t('duree.j', { n: 365 })]], '90')), h('button', { class: 'btn principal', type: 'submit' }, t('creer'))),
    h('section', { class: 'carte' }, h('h2', {}, t('jet.sessions')), h('p', {}, t('jet.sessionsTexte')), h('button', { class: 'btn', type: 'button', onclick: async () => {
      await api('POST', '/sessions/fermer').catch(() => {});
      await ouvrirSession().catch(() => {});
      if (!etat.session) location.reload();
      else await afficher();
    } }, t('jet.fermer'))),
  ]; // prettier-ignore
}

// --- Modèles ---

async function modeles() {
  const { ia, limites } = etat.session;
  const appels = etat.espace && peut('administrateur') ? await get(ici('/appels-ia')) : [];
  return [
    h('section', { class: 'carte' }, h('h2', {}, t('mod.ia')), h('p', {}, ia.modele ? t(ia.externe ? 'mod.externe' : 'mod.locale', { modele: ia.modele }) : t('mod.sans')),
      ia.agents.length > 0 && h('p', {}, `${t('mod.agents')} ${ia.agents.map((a) => t(`agent.${a}`)).join(', ')}.`), h('p', { class: 'fin' }, t('mod.regler'))),
    h('section', { class: 'carte' }, h('h2', {}, t('mod.son')), h('p', {}, t('mod.sonTexte', { h: limites.audio_heures, mo: limites.audio_mo, min: limites.audio_min }))),
    appels.length > 0 && h('h2', {}, t('mod.appels')),
    appels.length > 0 && tableau([t('jou.quand'), t('mod.agent'), t('mod.modele'), t('mod.consigne'), t('mod.duree'), t('mod.jetons'), t('mod.resultat')], appels.map((a) => [instant(a.quand), t(`agent.${a.agent}`), a.modele, a.consigne, `${(a.duree_ms / 1000).toFixed(1)} s`, `${a.jetons_entree ?? '?'} / ${a.jetons_sortie ?? '?'}`, a.resultat])),
  ]; // prettier-ignore
}

// --- Journal ---

async function journal() {
  const { admin } = etat.session;
  const filtre = admin ? {} : { espace: etat.espace.id };
  const corps = h('div');
  let lignes = await get('/journal', filtre);
  const dessiner = () => corps.replaceChildren(tableau([t('jou.quand'), t('jou.qui'), t('jou.quoi'), t('jou.espace'), t('jou.details')], lignes.map((l) => [instant(l.quand), /^(systeme:|serveur)/.test(l.acteur) ? t('jou.hub') : l.acteur, t(`jou.${l.action}`), l.espace || '', Object.entries(l.details).map(([k, v]) => `${k} : ${v}`).join(', ')]))); // prettier-ignore
  dessiner();
  const etatJ = h('p', { role: 'status' });
  return [
    h('p', { class: 'fin' }, t('jou.texte')),
    admin && h('div', { class: 'carte ligne' }, etatJ, h('button', { class: 'btn', type: 'button', onclick: async () => {
      const v = await get('/journal/verification').catch(() => null);
      etatJ.textContent = v ? t(v.intact ? 'jou.intact' : 'jou.altere', { n: v.lignes, i: v.premiere_erreur }) : t('erreur.titre');
    } }, t('jou.verifier'))),
    corps,
    lignes.length === 100 && h('button', { class: 'btn', type: 'button', onclick: async (e) => {
      const suite = await get('/journal', { ...filtre, avant: lignes.at(-1).id }).catch(() => []);
      lignes = [...lignes, ...suite];
      e.target.hidden = suite.length < 100;
      dessiner();
    } }, t('jou.plus')),
  ]; // prettier-ignore
}
