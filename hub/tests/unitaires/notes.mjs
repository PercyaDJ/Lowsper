// Produit de vraies notes avec le code de Lowsper : format classique, modèle, liens, en français et en anglais.
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const bac = { console, setTimeout, clearTimeout, navigator: { language: 'fr-FR' } };
bac.localStorage = { getItem: () => null, setItem: () => {}, removeItem: () => {} };
bac.window = bac.self = bac;
vm.createContext(bac);
for (const f of [
  'i18n',
  'engine',
  'languages',
  'vocabularies',
  'vocabulary',
  'extract',
  'transcript',
  'speakers',
  'notes',
])
  vm.runInContext(readFileSync(new URL(`../../../app/js/${f}.js`, import.meta.url), 'utf8'), bac);
const L = bac.Lowsper;

function reunion(noteLang) {
  const t = new L.Transcript({
    title: 'Revue « budget » : T3',
    startedAt: new Date(2026, 9, 5, 17, 0).getTime(),
    endedAt: new Date(2026, 9, 5, 18, 1).getTime(),
    sources: ['me', 'others'],
    language: noteLang,
    noteLang,
  });
  t.addSegment(
    'me',
    { start: 0, end: 4, speech: 4 },
    { chunks: [{ from: 1, to: 4, text: 'On part sur la version deux.' }] }
  );
  t.addSegment(
    'others',
    { start: 5, end: 40, speech: 30 },
    {
      chunks: [
        { from: 0, to: 4, text: 'Bonjour.' },
        { from: 10, to: 14, text: 'Le budget : il tient, **promis**.' },
      ],
    },
    [
      { voice: 1, key: 'a' },
      { voice: 2, key: 'b' },
    ]
  );
  t.nameVoice(2, 'Claire Finance');
  return t;
}

const sortie = [];
for (const langue of ['fr', 'en']) {
  const profils = {
    classique: L.Notes.list()[0],
    modele: L.Notes.newProfile('Travail', []),
    liens: Object.assign(L.Notes.newProfile('Notes', []), { links: true }),
  };
  for (const [format, p] of Object.entries(profils))
    sortie.push({ langue, format, ...L.Notes.note(reunion(langue), p) });
}
process.stdout.write(JSON.stringify(sortie));
