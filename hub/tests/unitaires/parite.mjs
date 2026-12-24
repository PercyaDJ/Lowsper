// Lit des réunions en JSON sur l'entrée standard, rend ce que app/js/extract.js en retient.
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const bac = {};
bac.window = bac;
vm.createContext(bac);
vm.runInContext(readFileSync(new URL('../../../app/js/extract.js', import.meta.url), 'utf8'), bac);
const X = bac.Lowsper.Extract;
const rendu = JSON.parse(readFileSync(0, 'utf8')).map(({ items, langs }) => ({
  phrases: items.map((i) => X.sentences(i.text)),
  extrait: X.extract(items, langs ? { langs } : undefined),
}));
process.stdout.write(JSON.stringify(rendu));
