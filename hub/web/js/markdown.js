// Rend le sous-ensemble de Markdown des fiches. Aucun HTML n'est interprété, aucun lien extérieur créé.
import { h } from './dom.js';

function enLigne(texte, liens) {
  const morceaux = [];
  const motif = /\*\*(.+?)\*\*|\[\[([^\]|]+)(?:\|([^\]]+))?\]\]|_([^_]+)_/g;
  let fin = 0;
  for (const m of texte.matchAll(motif)) {
    morceaux.push(texte.slice(fin, m.index));
    if (m[1]) morceaux.push(h('strong', {}, m[1]));
    else if (m[2]) {
      const chemin = liens[m[2]];
      morceaux.push(
        chemin ? h('a', { href: `#/savoir/fiche?c=${encodeURIComponent(chemin)}` }, m[3] || m[2]) : m[3] || m[2]
      );
    } else morceaux.push(h('em', {}, m[4]));
    fin = m.index + m[0].length;
  }
  morceaux.push(texte.slice(fin));
  return morceaux;
}

/** niveau : premier niveau de titre utilisé, pour ne pas casser l'ordre des titres de la page. */
export function rendre(source, liens = {}, niveau = 2) {
  const sortie = [];
  let liste = null;
  let citation = null;
  let tableau = null;
  const fermer = () => (liste = citation = tableau = null);
  for (const ligne of source.split('\n')) {
    const titre = /^(#{1,6}) (.*)/.exec(ligne);
    const puce = /^[-*] (.*)/.exec(ligne);
    if (!ligne.trim()) {
      fermer();
    } else if (titre) {
      fermer();
      sortie.push(h(`h${Math.min(6, titre[1].length - 1 + niveau)}`, {}, enLigne(titre[2], liens)));
    } else if (puce) {
      if (!liste) sortie.push((liste = h('ul')));
      liste.append(h('li', {}, enLigne(puce[1], liens)));
    } else if (ligne.startsWith('>')) {
      if (!citation) sortie.push((citation = h('blockquote')));
      citation.append(h('p', {}, enLigne(ligne.replace(/^> ?/, ''), liens)));
    } else if (ligne.startsWith('|')) {
      const cellules = ligne.replace(/^\||\|$/g, '').split('|').map((x) => x.trim()); // prettier-ignore
      if (cellules.every((x) => /^:?-+:?$/.test(x))) continue;
      const tete = !tableau;
      if (tete) sortie.push(h('div', { class: 'defile', tabindex: '0', role: 'group' }, (tableau = h('table'))));
      tableau.append(
        h(
          'tr',
          {},
          cellules.map((x) => h(tete ? 'th' : 'td', {}, enLigne(x, liens)))
        )
      );
    } else {
      fermer();
      sortie.push(h('p', {}, enLigne(ligne, liens)));
    }
  }
  return h('div', { class: 'texte' }, sortie);
}
