// À valider : une proposition à la fois sur téléphone, liste et détail sur ordinateur.
import { compter } from '../app.js';
import { api, etat, get, ici, peut } from '../api.js';
import { annoncer, champ, dialogue, h, icone } from '../dom.js';
import { dateLongue, erreurLisible, minutes, t } from '../i18n.js';
import { rendre } from '../markdown.js';

const ELEMENTS = ['decision', 'action', 'risque', 'question'];
export const MOTIFS = ['faux', 'incomplet', 'doublon', 'hors_sujet', 'mauvais_responsable', 'sensible', 'autre'];
const titreDe = (p) => p.contenu.texte || p.contenu.titre || p.contenu.objet || p.contenu.chemin;
const grave = (p) => Math.max(0, ...p.objections.map((o) => o.gravite));

export async function montrer(zone, { suite }) {
  let props = await charger();
  let rang = Math.max(
    0,
    props.findIndex((p) => p.id === suite[0])
  );
  const liste = h('ol', { class: 'file', 'aria-label': t('valider.liste') });
  const detail = h('section', { class: 'detail', tabindex: '-1', 'aria-label': t('valider.detail') });
  const compteur = h('p', { class: 'compteur', 'aria-live': 'polite' });
  const position = h('div', { class: 'position' },
    h('button', { class: 'rond', type: 'button', 'aria-label': t('precedente'), onclick: () => aller(rang - 1) }, icone('gauche')), compteur,
    h('button', { class: 'rond', type: 'button', 'aria-label': t('suivante'), onclick: () => aller(rang + 1) }, icone('droite'))); // prettier-ignore
  let detaillee = null;
  let demande = 0;
  let relire;
  let modification = false; // pendant une modification, ni raccourci ni balayage
  let fini = false;
  // Décision ou lecture en cours : modifier ou rejeter attend que la bonne proposition soit affichée
  let travail = Promise.resolve();
  const calme = async () => {
    let vu;
    do await (vu = travail).catch(() => {});
    while (vu !== travail);
  };
  const veiller = () => {
    clearTimeout(relire);
    if (!fini) relire = setTimeout(() => attendre().catch(veiller), 3000);
  };

  function dessinerListe() {
    liste.replaceChildren(...props.map((p, i) =>
      h('li', {}, h('button', { type: 'button', 'aria-current': i === rang ? 'true' : null, onclick: () => aller(i, true) },
        h('span', { class: `genre ${p.type}` }, t(`type.${p.type}`)), h('span', { class: 'extrait' }, titreDe(p)),
        grave(p) > 1 && h('span', { class: `signal g${grave(p)}` }, icone('alerte'), h('span', { class: 'invisible' }, t(`gravite.${grave(p)}`))))))); // prettier-ignore
    liste.querySelector('[aria-current]')?.scrollIntoView({ block: 'nearest' });
  }

  async function aller(i, focus) {
    // Les documents sont refaits après chaque décision : relire avant de dire que tout est fini
    if (!props.length) props = await charger();
    if (!props.length) {
      veiller();
      // Déjà affiché : le refaire toutes les trois secondes ferait perdre sa place au clavier
      if (!zone.querySelector('#rien')) zone.replaceChildren(h('h1', {}, t('valider.titre')), h('div', { class: 'vide', id: 'rien' }, h('h2', {}, t('valider.vide')), h('p', {}, t('valider.videTexte')), h('a', { class: 'btn', href: '#/' }, t('nav.accueil')))); // prettier-ignore
      return;
    }
    rang = Math.min(Math.max(0, i), props.length - 1);
    const moi = ++demande;
    if (!zone.contains(detail)) installer(); // une proposition a pu arriver entre deux lectures
    dessinerListe();
    compteur.textContent = t('valider.position', { i: rang + 1, n: props.length });
    try {
      const p = await (travail = get(`/propositions/${props[rang].id}`));
      if (moi !== demande) return;
      detaillee = p;
      modification = false;
      detail.replaceChildren(...carte(p, decider, modifier));
      if (focus) detail.focus({ preventScroll: true });
    } catch (e) {
      if (moi !== demande) return;
      detaillee = null;
      detail.replaceChildren(h('div', { class: 'vide', role: 'alert' }, h('p', {}, erreurLisible(e.code)), h('button', { class: 'btn', type: 'button', onclick: () => aller(rang) }, t('reessayer')))); // prettier-ignore
    }
  }

  let occupe = false;
  const decider = (corps) => (occupe || !detaillee ? travail : (travail = enregistrer(corps)));
  async function enregistrer(corps) {
    occupe = true;
    const p = detaillee;
    try {
      await api('POST', `/propositions/${p.id}/decision`, { ...corps, version: p.version });
      props = props.filter((x) => x.id !== p.id);
      const annuler = corps.decision === 'rejeter' && [t('annuler'), async () => {
        try {
          await api('POST', `/propositions/${p.id}/decision`, { decision: 'rouvrir' });
          props = await charger();
          if (zone.isConnected) location.hash = `#/valider/${p.id}`;
        } catch (e) {
          annoncer(erreurLisible(e.code));
        }
      }]; // prettier-ignore
      const telecharger = p.type === 'email' && corps.decision !== 'rejeter' && [
        t('telecharger.email'),
        () => h('a', { href: `/api/propositions/${p.id}/brouillon.eml`, download: '' }).click(),
      ]; // prettier-ignore
      annoncer(t(`fait.${corps.decision}`), annuler || telecharger);
      await aller(rang, true);
      void compter();
    } catch (e) {
      annoncer(erreurLisible(modification && e.code === 'contenu_change' ? 'change_en_ecrivant' : e.code));
      if (modification && e.statut === 409) {
        // Le texte en cours d'écriture n'est jamais effacé : la version du serveur est montrée à côté
        const n = await get(`/propositions/${p.id}`).catch(() => null);
        if (n) {
          detaillee = n;
          detail.querySelector('#nouvelle')?.remove();
          detail.prepend(h('div', { id: 'nouvelle', class: 'bandeau', role: 'alert' }, h('div', {}, h('strong', {}, erreurLisible(e.code === 'contenu_change' ? 'change_en_ecrivant' : e.code)), h('p', { class: 'texte' }, n.contenu.corps || n.contenu.texte)))); // prettier-ignore
        }
      } else if (e.statut === 409) {
        props = await charger();
        const ici = props.findIndex((x) => x.id === p.id);
        await aller(ici < 0 ? rang : ici, true);
      }
    } finally {
      occupe = false;
    }
  }

  async function modifier() {
    await calme();
    const p = detaillee;
    if (!p || modification || !modifiable(p) || !zone.contains(detail)) return;
    modification = true;
    detail.replaceChildren(
      formulaire(
        p,
        (contenu) => decider({ decision: 'modifier', contenu }),
        () => aller(rang, true)
      )
    );
    detail.querySelector('textarea, input').focus();
  }

  async function rejeter() {
    await calme();
    if (!detaillee || modification || !zone.contains(detail) || document.querySelector('dialog[open]')) return;
    const r = await demanderMotif();
    if (r) await decider({ decision: 'rejeter', motif: r.motif, commentaire: r.commentaire || '' });
  }
  detail.addEventListener('hub:rejeter', rejeter);

  // Raccourcis actifs seulement quand le détail a le focus : une lettre tapée ailleurs ne décide rien
  detail.addEventListener('keydown', (e) => {
    if (
      modification ||
      e.ctrlKey ||
      e.metaKey ||
      e.altKey ||
      e.repeat ||
      /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)
    )
      return;
    const f = { v: () => peut('membre') && decider({ decision: 'valider' }), m: () => peut('membre') && modifier(), r: () => peut('membre') && rejeter(), ArrowRight: () => aller(rang + 1, true), ArrowLeft: () => aller(rang - 1, true), n: () => aller(rang + 1, true), p: () => aller(rang - 1, true) }[e.key]; // prettier-ignore
    if (!f) return;
    e.preventDefault();
    void f();
  });
  balayage(detail, (sens) => modification || aller(rang + sens));

  const attendre = async () => {
    props = await charger();
    if (!zone.isConnected) return;
    await aller(0);
    void compter();
  };
  const installer = () => zone.replaceChildren(h('h1', {}, t('valider.titre')), h('div', { class: 'deux' }, h('div', { class: 'colonne' }, position, liste), h('div', {}, detail, h('p', { class: 'fin raccourcis' }, t('valider.raccourcis'))))); // prettier-ignore
  await aller(rang);
  return () => {
    fini = true;
    clearTimeout(relire);
  };
}

/** Du doigt : glisser à gauche ou à droite change de proposition. Jamais de décision par un geste. */
function balayage(zone, faire) {
  let x = 0;
  let y = 0;
  zone.addEventListener('touchstart', (e) => ([x, y] = [e.changedTouches[0].clientX, e.changedTouches[0].clientY]), {
    passive: true,
  });
  zone.addEventListener('touchend', (e) => {
    const dx = e.changedTouches[0].clientX - x;
    if (Math.abs(dx) > 80 && Math.abs(e.changedTouches[0].clientY - y) < 50 && !e.target.closest('.defile, textarea, input')) faire(dx < 0 ? 1 : -1); // prettier-ignore
  }, { passive: true }); // prettier-ignore
}

async function charger() {
  const p = await get(ici('/propositions'));
  // Les éléments d'abord : les documents en dépendent, et se refont quand un élément change
  return p.sort((a, b) => ELEMENTS.includes(b.type) - ELEMENTS.includes(a.type));
}

const modifiable = (p) => p.type !== 'conflit';

export function objections(p) {
  if (!p.objections.length) return h('p', { class: 'fin controle' }, t('valider.sansObjection'));
  return h('div', { class: 'objections' }, h('h3', {}, t('valider.objections')),
    h('ul', {}, p.objections.map((o) => h('li', { class: `g${o.gravite}` }, icone('alerte'), h('div', {},
      h('strong', {}, t(`gravite.${o.gravite}`)), h('p', {}, t(`obj.${o.code}`)), o.cible && o.code === 'trompeuse' && h('p', { class: 'fin' }, o.cible))))),
    h('p', { class: 'fin' }, t('valider.objectionsAide'))); // prettier-ignore
}

export function citation(p) {
  if (!p.contexte?.length) return null;
  return h('figure', { class: 'citation' }, h('figcaption', {}, t('valider.citation')),
    p.contexte.map((r) => {
      const i = r.rang === p.rang && p.citation ? r.texte.indexOf(p.citation) : -1;
      return h('p', { class: r.rang === p.rang ? 'source' : 'autour' }, h('span', { class: 'temps' }, minutes(r.debut)), h('strong', {}, `${r.nom} : `),
        i < 0 ? r.texte : [r.texte.slice(0, i), h('mark', {}, p.citation), r.texte.slice(i + p.citation.length)]);
    }),
    h('a', { href: `#/reunion/${p.reunion_id}?r=${p.rang}` }, t('valider.voirReunion'))); // prettier-ignore
}

export function details(p) {
  const c = p.contenu;
  const non = h('em', {}, t('nonPrecise'));
  const l = (nom, v) => h('div', {}, h('dt', {}, nom), h('dd', {}, v || non));
  if (p.type === 'action')
    return h('dl', {}, l(t('responsable'), c.responsable), l(t('echeance'), c.echeance ? `${dateLongue(c.echeance)}${c.echeance_dite ? ` (${c.echeance_dite})` : ''}` : c.echeance_dite), l(t('projet'), c.projet)); // prettier-ignore
  if (ELEMENTS.includes(p.type)) return h('dl', {}, l(t('projet'), c.projet));
  return null;
}

function carte(p, decider, modifier) {
  const c = p.contenu;
  const envoyer = (nom) => () => document.querySelector('.detail').dispatchEvent(new CustomEvent(nom));
  let corps;
  if (p.type === 'conflit')
    corps = [h('p', {}, t('valider.conflit')), h('pre', { class: 'defile differences', tabindex: '0' }, c.differences.split('\n').map((x) => h('span', { class: x.startsWith('+') ? 'plus' : x.startsWith('-') ? 'moins' : '' }, `${x}\n`)))]; // prettier-ignore
  else if (p.type === 'email')
    corps = [h('p', { class: 'fin' }, t('valider.email')), h('p', {}, h('strong', {}, `${t('objet')} : ${c.objet}`)), h('div', { class: 'brut' }, c.corps)]; // prettier-ignore
  else if (c.corps) corps = rendre(c.corps.replace(/^# .*\n/, ''), {}, 3);
  return [
    h('p', { class: 'chapeau' }, h('span', { class: `genre ${p.type}` }, t(`type.${p.type}`)), h('span', { class: 'fin' }, [p.reunion, p.reunion_date && dateLongue(p.reunion_date)].filter(Boolean).join(' · '))), // prettier-ignore
    h('h2', {}, titreDe(p)),
    corps,
    details(p),
    objections(p),
    citation(p),
    h('p', { class: 'fin' }, t(`origine.${p.origine}`, { modele: etat.session.ia.modele || t('ia') })),
    peut('membre')
      ? h('div', { class: 'barre' },
          h('button', { class: 'btn danger', type: 'button', onclick: envoyer('hub:rejeter') }, t('rejeter')),
          modifiable(p) && h('button', { class: 'btn', type: 'button', onclick: modifier }, t('modifier')),
          h('button', { class: 'btn principal', type: 'button', onclick: () => decider({ decision: 'valider' }) }, t(p.type === 'conflit' ? 'remplacer' : 'valider')))
      : h('p', { class: 'fin' }, t('valider.lecteur')),
  ].filter(Boolean); // prettier-ignore
}

export async function demanderMotif() {
  return dialogue(t('rejet.titre'), h('div', {},
    h('fieldset', {}, h('legend', {}, t('rejet.pourquoi')), MOTIFS.map((m) => h('label', { class: 'option' }, h('input', { type: 'radio', name: 'motif', value: m, required: true }), t(`motif.${m}`)))),
    champ(t('rejet.commentaire'), h('input', { name: 'commentaire', type: 'text', maxlength: '500' }))),
    [[t('annuler'), ''], [t('rejeter'), 'oui', 'danger']]); // prettier-ignore
}

function formulaire(p, enregistrer, annuler) {
  const c = p.contenu;
  const texte = (nom, v, lignes) => h('textarea', { name: nom, rows: String(lignes), required: true, value: v });
  const ligne = (nom, v, autres = {}) =>
    h('input', { name: nom, type: 'text', maxlength: '200', value: v || '', ...autres });
  let champs;
  if (ELEMENTS.includes(p.type)) {
    champs = [champ(t('texte'), texte('texte', c.texte, 4))];
    if (p.type === 'action') champs.push(champ(t('responsable'), ligne('responsable', c.responsable)), champ(t('echeance'), h('input', { name: 'echeance', type: 'date', value: c.echeance }))); // prettier-ignore
    champs.push(champ(t('projet'), ligne('projet', c.projet)));
  } else {
    const nom = p.type === 'email' ? 'objet' : 'titre';
    champs = [
      champ(t(nom === 'objet' ? 'objet' : 'titre'), ligne(nom, c[nom], { required: true })),
      champ(t('texte'), texte('corps', c.corps, 16)),
    ];
  }
  return h('form', {
    onsubmit: (e) => {
      e.preventDefault();
      void enregistrer({ ...c, ...Object.fromEntries(new FormData(e.target)) });
    },
  }, h('h2', {}, t('modifier.titre')), champs, citation(p),
    h('div', { class: 'barre' }, h('button', { class: 'btn', type: 'button', onclick: annuler }, t('annuler')), h('button', { class: 'btn principal', type: 'submit' }, t('modifier.valider')))); // prettier-ignore
}
