// Langue de l'interface : celle choisie, sinon celle du navigateur.
import { EN, FR } from './textes.js';

const CATALOGUES = { fr: FR, en: EN };
let langue = 'fr';

export function reglerLangue(l) {
  langue = CATALOGUES[l] ? l : 'fr';
  document.documentElement.lang = langue;
  try {
    localStorage.setItem('hub.langue', langue);
  } catch {
    // Stockage interdit : la langue vaut pour cette page
  }
}

export function langueInitiale() {
  let l = null;
  try {
    l = localStorage.getItem('hub.langue');
  } catch {
    // Stockage interdit
  }
  langue = CATALOGUES[l] ? l : (navigator.language || 'fr').toLowerCase().startsWith('fr') ? 'fr' : 'en';
  document.documentElement.lang = langue;
}

export const langueActuelle = () => langue;

/** t(clé, { n: 2 }) : « {n} » est remplacé. Une clé au pluriel s'écrit « singulier|pluriel ». */
export function t(cle, vars = {}) {
  let s = CATALOGUES[langue][cle];
  if (s === undefined) return cle;
  if (s.includes('|') && 'n' in vars) s = s.split('|')[(langue === 'fr' ? vars.n < 2 : vars.n === 1) ? 0 : 1];
  return s.replace(/\{(\w+)\}/g, (m, k) => (k in vars ? String(vars[k]) : m));
}

/** Texte d'une erreur de l'API, ou un message général avec son code. */
export function erreurLisible(code) {
  const s = CATALOGUES[langue][`err.${code}`];
  return s || t('err.autre', { code });
}

export function dateLongue(d) {
  if (!d) return t('date.inconnue');
  return new Date(`${d}T12:00:00`).toLocaleDateString(langue === 'fr' ? 'fr-FR' : 'en-GB', { day: 'numeric', month: 'long', year: 'numeric' }); // prettier-ignore
}

export function instant(iso) {
  const d = typeof iso === 'number' ? new Date(iso * 1000) : new Date(iso);
  return d.toLocaleString(langue === 'fr' ? 'fr-FR' : 'en-GB', { dateStyle: 'medium', timeStyle: 'short' });
}

export function minutes(s) {
  const e = Math.max(0, Math.floor(s || 0));
  const p = (n) => String(n).padStart(2, '0');
  return (e >= 3600 ? `${Math.floor(e / 3600)}:` : '') + `${p(Math.floor(e / 60) % 60)}:${p(e % 60)}`;
}

export function duree(s) {
  if (s === null || s === undefined) return '';
  if (s < 90) return t('duree.s', { n: Math.round(s) });
  if (s < 5400) return t('duree.min', { n: Math.round(s / 60) });
  if (s < 172800) return t('duree.h', { n: Math.round(s / 3600) });
  return t('duree.j', { n: Math.round(s / 86400) });
}
