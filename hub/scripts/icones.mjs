// Fabrique les icônes PNG de l'application à partir de hub.svg. À relancer seulement si le dessin change.
import { readFileSync, writeFileSync } from 'node:fs';
import { lancer } from './navigateur.mjs';

const dossier = new URL('../web/icones/', import.meta.url);
const svg = readFileSync(new URL('hub.svg', dossier), 'utf8');
// Icône « masquable » : fond plein jusqu'aux bords, dessin réduit dans la zone sûre
const masque = svg.replace('viewBox="0 0 32 32"', 'viewBox="-4 -4 40 40"').replace(/<rect width.*?\/>/, '<rect x="-4" y="-4" width="40" height="40" fill="#6f9a84"/>'); // prettier-ignore
const plein = svg.replace(' rx="8"', '');
const nav = await lancer();
for (const [nom, source, taille] of [
  ['hub-180', plein, 180],
  ['hub-192', svg, 192],
  ['hub-512', svg, 512],
  ['hub-masque-512', masque, 512],
]) {
  // prettier-ignore
  const p = await nav.newPage({ viewport: { width: taille, height: taille } });
  await p.setContent(`<style>body{margin:0}svg{display:block;width:${taille}px}</style>${source}`);
  writeFileSync(new URL(`${nom}.png`, dossier), await p.screenshot({ omitBackground: true }));
}
await nav.close();
