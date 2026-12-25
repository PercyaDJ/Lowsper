// Gestes sur une fiche déjà validée : corriger, reporter, changer d'état, retirer.
import { api, ici } from '../api.js';
import { annoncer, champ, choix, dialogue, h } from '../dom.js';
import { erreurLisible, t } from '../i18n.js';

export const ELEMENTS = ['decision', 'action', 'risque', 'question'];
export const STATUTS = ['ouverte', 'faite', 'abandonnee'];
export const lienFiche = (chemin) => `#/savoir/fiche?c=${encodeURIComponent(chemin)}`;
export const aujourdhui = () => new Date().toLocaleDateString('sv-SE');
export const dansSeptJours = () => new Date(Date.now() + 7 * 86400000).toLocaleDateString('sv-SE');

/** Fait f, puis refaire. Une erreur est dite, jamais avalée. f rend false quand la personne a renoncé. */
export const agir = (f, refaire) => async () => {
  try {
    if ((await f()) !== false) await refaire();
  } catch (e) {
    annoncer(erreurLisible(e.code || 'erreur_interne'));
  }
};

export async function corriger(f) {
  const action = f.type === 'action';
  const texte = (nom, max, autres = {}) => h('input', { name: nom, type: 'text', maxlength: max, value: f[nom], ...autres }); // prettier-ignore
  const d = await dialogue(t('fiche.corriger'), h('div', {},
    champ(t('texte'), h('textarea', { name: 'titre', rows: '3', maxlength: '300', required: true, value: f.titre }), t('fiche.corrigerAide')),
    action && champ(t('responsable'), texte('responsable', '80')),
    action && champ(t('echeance'), h('input', { name: 'echeance', type: 'date', value: f.echeance })),
    champ(t('projet'), texte('projet', '80'))),
    [[t('annuler'), ''], [t('enregistrer'), 'oui', 'principal']]); // prettier-ignore
  if (!d) return false;
  // Seuls les champs changés partent, avec leur valeur affichée : une autre personne a pu modifier la fiche
  const changes = ['titre', 'projet', ...(action ? ['responsable', 'echeance'] : [])].filter(
    (k) => d[k].trim() !== f[k]
  );
  if (!changes.length) return false;
  const de = (x) => Object.fromEntries(changes.map((k) => [k, x[k]]));
  try {
    await api('PATCH', ici('/fiche'), { chemin: f.chemin, ...de(d), lu: de(f) });
  } catch (e) {
    if (e.code !== 'contenu_change') throw e;
    annoncer(t('err.contenu_change'));
    return true;
  }
  annoncer(t('enregistre'));
  return true;
}

export async function retirer(f, espace = ici('')) {
  const sur = (texte) => dialogue(t('fiche.retirer'), h('p', {}, t(texte)), [[t('annuler'), ''], [t('fiche.retirerOui'), 'oui', 'danger']]); // prettier-ignore
  const effacer = (suite) => api('DELETE', `${espace}/fiche?chemin=${encodeURIComponent(f.chemin)}${suite}`);
  if (!(await sur('fiche.retirerTexte'))) return false;
  try {
    await effacer('');
  } catch (e) {
    if (e.code !== 'fiche_retouchee') throw e;
    if (!(await sur('fiche.retirerRetouchee'))) return false;
    await effacer('&retouchee=true');
  }
  annoncer(t('fiche.retiree'));
  return true;
}

export const reglerStatut = (chemin, statut) => api('POST', ici('/statut'), { chemin, statut });

export const choixStatut = (f, refaire, libre) =>
  choix('statut', STATUTS.map((s) => [s, t(`statut.${s}`)]), f.statut, {
    'aria-label': t('suivi.statut', { titre: f.titre }),
    disabled: !libre,
    onchange: async (e) => {
      try {
        await reglerStatut(f.chemin, e.target.value);
        f.statut = e.target.value;
        annoncer(t('suivi.fait'));
      } catch (x) {
        annoncer(erreurLisible(x.code));
      }
      refaire();
    },
  }); // prettier-ignore

/** Dans le presse-papiers. Sans permission du navigateur, le texte est montré, prêt à sélectionner. */
export async function copier(texte) {
  try {
    await navigator.clipboard.writeText(texte);
    annoncer(t('copie'));
  } catch {
    await dialogue(t('copier'), h('textarea', { rows: '12', readonly: true, value: texte, 'aria-label': t('texte') }), [[t('fermer'), 'oui', 'principal']]); // prettier-ignore
  }
}
