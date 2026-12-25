// Catalogues de l'interface : mêmes clés, mêmes variables, aucune clé absente ni inutile, aucun texte en dur évident.
import { readdirSync, readFileSync } from 'node:fs';

import { EN, FR } from '../../web/js/textes.js';

const racine = new URL('../../', import.meta.url);
const defauts = [];
const vars = (s) => [...new Set(s.match(/\{\w+\}/g) || [])].sort().join();
for (const k of new Set([...Object.keys(FR), ...Object.keys(EN)])) {
  if (!(k in FR) || !(k in EN)) defauts.push(`une seule langue : ${k}`);
  else if (vars(FR[k]) !== vars(EN[k]) || FR[k].includes('|') !== EN[k].includes('|'))
    defauts.push(`variables ou pluriel différents : ${k}`);
}
for (const [k, v] of Object.entries(FR)) if (v.includes('—')) defauts.push(`tiret long : ${k}`);

const js = ['web/js/', 'web/js/vues/'].flatMap((d) => readdirSync(new URL(d, racine)).filter((f) => f.endsWith('.js') && f !== 'textes.js').map((f) => readFileSync(new URL(d + f, racine), 'utf8'))).join('\n'); // prettier-ignore
for (const [, k] of js.matchAll(/\bt\('([\w.]+)'/g)) if (!(k in FR)) defauts.push(`clé utilisée, absente : ${k}`);
const prefixes = [...js.matchAll(/`([\w.]+\.)\$\{/g)].map((m) => m[1]);
for (const k of Object.keys(FR)) {
  const citee = new RegExp(`['"\`]${k.replaceAll('.', '\\.')}['"\`]`).test(js);
  if (!citee && !prefixes.some((p) => k.startsWith(p)) && !k.startsWith('err.')) defauts.push(`clé inutile : ${k}`);
}
// Tout code d'erreur que le serveur peut rendre a son texte
const internes = new Set(['note_ecartee', 'phrases']);
const py = readdirSync(new URL('lowsper_hub/', racine), { recursive: true }).filter((f) => f.endsWith('.py')).map((f) => readFileSync(new URL(`lowsper_hub/${f}`, racine), 'utf8')).join('\n'); // prettier-ignore
for (const [, code] of py.matchAll(/(?:Invalide|Conflit)\(\s*"(\w+)"/g))
  if (!internes.has(code) && !(`err.${code}` in FR)) defauts.push(`erreur sans texte : ${code}`);
for (const [, action] of py.matchAll(/noter\([^"]*?"(\w+)"/g))
  if (action !== 'serveur' && !(`jou.${action}` in FR)) defauts.push(`action du journal sans texte : ${action}`);
if (defauts.length) {
  console.error(defauts.join('\n'));
  process.exit(1);
}
console.log(`${Object.keys(FR).length} textes dans chaque langue`);
