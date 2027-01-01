# Lot T1, essai sur téléphone : plan de réalisation

> **Abandonné.** Remplacé par la vraie page `telephone/`, qui mesure elle-même la vitesse (`decision.md` §79). Gardé pour mémoire.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**But :** une page jetable qui dit, sur le téléphone Android du mainteneur, si tinyasr traite 30 min de réunion en moins de 30 min et si une vraie voix posée sur la table reste lisible.

**Architecture :** une page statique dans `tools/test/telephone/`, servie en HTTPS. Elle réutilise sans les modifier `capture.js` (découpage), `analyzer.js` (parole, empreintes) et `speakers.js` (voix), et y branche tinyasr dans un Worker. Elle affiche un rapport à copier, sans aucun texte transcrit.

**Outils :** scripts classiques, WebAssembly de tinyasr, Node.js et `playwright-core` déjà présents. Aucune dépendance npm nouvelle.

**Conception :** `docs/superpowers/specs/2027-01-01-tinyasr-pc-telephone-design.md` (§4, §7, §9)

## Contraintes communes

- Aucun changement dans `Lowsper.html`, `app/` ni `hub/`. Le paquet de release reste identique.
- Le son reste en mémoire : jamais écrit, jamais envoyé. Le rapport ne contient ni son ni texte transcrit.
- Connexions permises : l'hébergeur de la page et Hugging Face.
- Textes de la page en français seulement : outil d'essai, comme `tools/test/son-systeme.html`. Sans émoji ni tiret cadratin.
- Scripts classiques en fonction auto-exécutée. Prettier et ESLint verts.
- Versions figées :

| Fichier | Origine | Taille | SHA-256 |
|---|---|---|---|
| `tinyasr-relaxed.wasm` | dépôt dkaraush/tinyasr `82df8aaa266baacd80f54f80459028dd24e55b31`, `web/` (construit le 23 déc.) | 881201 | `02f5b68c069a71596817992adfdfeb1657e979b39fdb9463c48ecbef7acf1e1d` |
| `tinyasr.wasm` | même révision | 885977 | `feaf674f85b66ff80243397f3c10f103d5eef92ffae277490601ea45af2eb0e7` |
| `models/fr-de.tzf.gz` | Hugging Face `TelegramMessenger/TinyASR`, `688bb321efd4609a4ff1378647faba0a6ce4e48e` | 32274593 | `bad824503ae2250abab9004e36e863746e540209e01200a2294314e185a6b226` |
| `models/silero_vad.onnx.gz` | même révision | 1936861 | `4f4fd094f7d05a852d037c5c190c91fd2c0b87047f4f788da63ad7322e7fbc13` |

## Points à surveiller

1. **Écran verrouillé ou onglet quitté pendant la mesure :** le chiffre est faux. Le rapport porte « mesure interrompue » et le verdict devient « à refaire ». (Tâche 2)
2. **Android ferme la page faute de mémoire :** à la réouverture, le dernier avancement chiffré est affiché. (Tâche 3)
3. **Téléchargement coupé ou fichier altéré :** message clair et bouton « Réessayer », jamais de moteur chargé avec un fichier douteux. (Tâche 1)
4. **Téléphone qui chauffe :** la vitesse des cinq dernières minutes est donnée à part de la moyenne. (Tâche 2)
5. **Écran impossible à garder allumé, ou micro refusé :** la page le dit, sans rester bloquée. (Tâche 3)

## Fichiers

| Chemin | Rôle |
|---|---|
| `tools/test/telephone/index.html` | Page et politique de sécurité |
| `tools/test/telephone/essai.css` | Mise en forme, lisible à 360 px |
| `tools/test/telephone/tiny-engine.js` | tinyasr dans un Worker, téléchargement vérifié |
| `tools/test/telephone/mesure.js` | Calculs purs : vitesse, verdict, trous, rapport |
| `tools/test/telephone/essai.js` | Écran, enchaînement, micro |
| `tools/test/telephone/tinyasr*.wasm`, `LICENCE-tinyasr.txt` | Fichiers figés et leur licence Apache 2.0 |
| `tools/test/telephone.mjs` | Test automatique, Chromium en format téléphone |
| `.nojekyll` | GitHub Pages sert les fichiers tels quels |

---

### Tâche 1 : tinyasr dans la page

**Fichiers :** créer `tiny-engine.js`, les deux `.wasm`, `LICENCE-tinyasr.txt`, une `index.html` minimale, `tools/test/telephone.mjs` ; modifier `tools/eslint.config.js`, `tools/package.json`.

**Interfaces produites**, sur `window.Essai` :
- `FICHIERS: { modele, vad, wasm, wasmSimple }`, chacun `{ url, size, sha256 }`
- `telecharger(fichier, onOctets, signal): Promise<Uint8Array>`, erreur avec `code` `'RESEAU'`, `'TAILLE'` ou `'EMPREINTE'`
- `class Moteur { constructor({ wasm, modele, vad, largeur }); ready: Promise<{ ms, memoire }>; transcribe(audio, langue, contexte): Promise<{ text, chunks: [{ from, to, text }], ms, memoire }>; dispose() }`. `modele` et `vad` sont décompressés, `memoire` est en octets.
- `enPhrases(mots: [{ text, start, end, join }]): [{ from, to, text }]`

- [ ] **Étape 1 : copier les fichiers figés**, contrôler leurs empreintes avec `sha256sum`, recopier la `LICENSE` de tinyasr.
- [ ] **Étape 2 : écrire le test.** `telephone.mjs` sert la racine du dépôt sur `127.0.0.1`, ouvre la page avec `devices['Pixel 7']` et `locale: 'fr-FR'`, et répond lui-même aux adresses Hugging Face avec `tools/.cache/telephone/` (téléchargé au premier lancement, empreintes vérifiées). Il refuse et compte toute autre requête sortante.

```js
assert.deepEqual(await page.evaluate(() => Essai.enPhrases([
  { text: 'Oui,', start: 1, end: 1.2 }, { text: 'mardi.', start: 1.3, end: 1.8 }, { text: 'Merci', start: 3, end: 3.4 },
])), [{ from: 1, to: 1.8, text: 'Oui, mardi.' }, { from: 3, to: 3.4, text: 'Merci' }]);
assert.match(texteReunion, /RSSI/);            // corpus/meeting-fr.wav, sans contexte
assert.ok(tauxErreur(reference, texteReunion) < 0.12); // 7,6 % mesurés à l'étude
assert.equal(codeSiOctetModifie, 'EMPREINTE');
assert.equal(codeSiCoupure, 'RESEAU');
assert.equal(requetesInattendues.length, 0);
```

- [ ] **Étape 3 : lancer** `node test/telephone.mjs`. Attendu : échec, `Essai is not defined`.
- [ ] **Étape 4 : écrire `tiny-engine.js`.** API C de `include/tinyasr.h` : `tinyasr_load`, puis par passage `tinyasr_file_new`, `_set_context` (glossaire dans `title`), `_push` par 10 s, `_next` jusqu'à `NULL`, `_finish`, `_next`, `_free`. Import attendu par le module : `env.now()` en secondes. Relire `memory.buffer` après chaque appel, car la mémoire peut grandir. Choisir `wasm` si `WebAssembly.validate` l'accepte, sinon `wasmSimple`. Décompresser avec `DecompressionStream('gzip')` après le contrôle de l'empreinte. Une phrase finit sur `.`, `?`, `!` ou `…`.
- [ ] **Étape 5 : outillage.** ESLint : `tools/test/telephone/**/*.js` en `sourceType: 'script'` avec les variables globales du navigateur et de Lowsper. Script npm `test:telephone`. Ajouter `test/telephone/*.js` aux commandes `format` et `format:check`.
- [ ] **Étape 6 : relancer** le test, `npm run lint`, `npm run format:check`. Attendu : tout vert.
- [ ] **Étape 7 : commit** `test(telephone): moteur tinyasr dans une page d'essai`

### Tâche 2 : mesurer 30 minutes de réunion

**Fichiers :** créer `mesure.js` ; modifier `index.html`, `telephone.mjs`, `tools/test/unit.mjs`.

**Interfaces**
- Utilise : `Essai.Moteur` ; `Lowsper.Segmenter`, `Lowsper.Analyzer`, `Lowsper.SpeakerTracker`.
- Produit, pur et testé sans navigateur : `Essai.bilan(passages: [{ son, calcul, voix }], { interrompu, dureeVisee }): { son, calcul, voix, rapport, rapportFin, verdict }`. Durées en secondes. `son` est la durée de réunion avancée par le passage, silences compris. `rapport` = (calcul + voix) / son ; `rapportFin` porte sur les 300 dernières secondes de son. `verdict` : `'cible'`, `'suffisant'`, `'trop lent'` ou `'à refaire'`.
- Produit : `Essai.mesurer({ minutes, moteur, analyseur, signal, onAvance }): Promise<bilan et { mots, repliquesRetrouvees, memoire }>`

- [ ] **Étape 1 : tests unitaires**

```js
const p = (n, calcul, voix) => Array.from({ length: n }, () => ({ son: 60, calcul, voix }));
assert.equal(bilan(p(30, 20, 5), { dureeVisee: 1800 }).verdict, 'cible');      // 12,5 min, moins de 15
assert.equal(bilan(p(30, 40, 10), { dureeVisee: 1800 }).verdict, 'suffisant'); // 25 min
assert.equal(bilan(p(30, 55, 10), { dureeVisee: 1800 }).verdict, 'trop lent'); // 32,5 min
assert.equal(bilan(p(30, 20, 5), { dureeVisee: 1800, interrompu: true }).verdict, 'à refaire');
assert.equal(bilan(p(3, 20, 5), { dureeVisee: 1800 }).verdict, 'à refaire');   // mesure incomplète
assert.equal(bilan([...p(25, 20, 5), ...p(5, 50, 10)], { dureeVisee: 1800 }).rapportFin, 1); // chauffe
assert.equal(bilan([], { dureeVisee: 1800 }).verdict, 'à refaire');
```

- [ ] **Étape 2 : lancer** `npm run test:unit`. Attendu : échec, `bilan` absent.
- [ ] **Étape 3 : écrire `bilan`.** La mesure de 3 min utilise `dureeVisee: 180` et les mêmes rapports : cible sous 0,5, suffisant sous 1.
- [ ] **Étape 4 : écrire `mesurer`.** Son : `hebdo-me.wav` et `hebdo-others.wav` additionnés (un seul micro dans une salle), répétés jusqu'à la durée voulue et fournis tour par tour, jamais 30 min en mémoire. Chaîne de l'import : `Segmenter` avec Silero et `vadTimeout: null`, puis `transcribe`, puis `SpeakerTracker.label`. Un passage après l'autre. Le temps de détection de parole compte dans `calcul`. Les fichiers d'analyse viennent de `app/engine` par balises `<script>`, selon `app/manifest.js`. Contexte : glossaire de `hebdo-fr.json`. `repliquesRetrouvees` : au premier tour, part des répliques de `hebdo.truth.json` dont au moins 70 % des mots sont retrouvés à 2,5 s près, comme `eval-hebdo.mjs`.
- [ ] **Étape 5 : test navigateur**, mesure de 3 min

```js
assert.ok(r.son >= 180 && r.calcul > 0 && r.voix > 0 && r.mots > 300);
assert.ok(r.repliquesRetrouvees >= 0.5); // contrôle que la chaîne marche, pas un critère de qualité
assert.ok(r.memoire < 400e6);
```

- [ ] **Étape 6 : lancer** `npm run test:unit` et `npm run test:telephone`. Attendu : vert.
- [ ] **Étape 7 : commit** `test(telephone): mesure de vitesse sur une réunion fictive`

### Tâche 3 : micro, écran et rapport

**Fichiers :** créer `essai.js`, `essai.css` ; compléter `index.html`, `mesure.js`, `telephone.mjs`, `unit.mjs`.

**Interfaces**
- Produit : `Essai.trous(arrivees: [{ t, duree }], tolerance = 0.5): [{ de, a }]`, en secondes ; `Essai.rapport(donnees): string`.

Ce que voit le mainteneur, de haut en bas :

```
Essai de Lowsper sur téléphone
Rien de ce que vous dites ne quitte ce téléphone.
1. Préparer          [ Télécharger, 35 Mo ]
2. Vitesse           [ Essai de 3 min ]  [ Essai de 30 min ]
3. Micro             [ Parler une minute ]     texte affiché ici seulement
4. Votre avis        ( ) utilisable  ( ) pas utilisable
5. Rapport           [ Copier le rapport ]
```

- [ ] **Étape 1 : tests unitaires**

```js
assert.deepEqual(trous([{ t: 0, duree: 1 }, { t: 1, duree: 1 }, { t: 9, duree: 1 }]), [{ de: 2, a: 9 }]);
assert.deepEqual(trous([{ t: 0, duree: 1 }, { t: 1.3, duree: 1 }]), []);
assert.ok(!rapport({ ...donnees, texte: 'phrase secrète' }).includes('secrète'));
```

- [ ] **Étape 2 : lancer** `npm run test:unit`. Attendu : échec. Écrire ensuite `trous` et `rapport`.
- [ ] **Étape 3 : écrire la page.** Politique de sécurité : celle de `Lowsper.html`, avec `'self'` ajouté à `connect-src`. Micro : `getUserMedia({ audio: { echoCancellation: false, noiseSuppression: true, autoGainControl: true } })`, conversion par `Lowsper.Resampler`, son gardé en mémoire puis libéré après transcription. Écran : `navigator.wakeLock`, redemandé au retour sur la page. `visibilitychange` pendant une mesure la marque interrompue. L'avancement chiffré va dans `localStorage`, clé `essai-telephone`, toutes les 10 s, sans texte.
- [ ] **Étape 4 : contenu du rapport**, une ligne par valeur : date, navigateur, cœurs, mémoire annoncée, variante WebAssembly, temps de chargement, pour chaque mesure (durée, calcul, voix, rapport moyen, rapport des 5 dernières minutes, mémoire, répliques retrouvées, interruption, verdict), micro (durée reçue, trous, écran gardé allumé ou non), avis.
- [ ] **Étape 5 : tests navigateur**, micro simulé par Chromium (`--use-fake-device-for-media-stream`, `--use-fake-ui-for-media-stream`, `--use-file-for-fake-audio-capture` avec `fixtures/mic-fr.wav`)
  - « texte du micro affiché, absent du rapport et de `localStorage` »
  - « micro refusé : message “Le micro est refusé”, boutons de nouveau actifs »
  - « `wakeLock` absent : la page dit “Gardez l'écran allumé vous-même” et continue »
  - « page quittée pendant la mesure : verdict “à refaire” »
  - « page rechargée en pleine mesure : dernier avancement affiché »
  - « coupure pendant le téléchargement : bouton “Réessayer”, puis succès »
  - « 360 px de large : aucun défilement horizontal »
  - « réseau coupé après la préparation : mesure et micro fonctionnent, aucune requête sortante »
- [ ] **Étape 6 : lancer** `npm run test:telephone`, puis `npm test`. Attendu : vert. Regarder une capture à 360 px.
- [ ] **Étape 7 : commit** `test(telephone): micro, écran allumé et rapport à copier`

### Tâche 4 : mise en ligne et mode d'emploi

**Fichiers :** créer `.nojekyll`, `tools/test/telephone/LISEZMOI.md` ; modifier `AGENTS.md` (commandes, carte du dépôt), `CHANGELOG.md` (« Non publié »), `docs/lots.md` (lots T1 à T4).

- [ ] **Étape 1 : écrire `LISEZMOI.md`**, lisible en deux minutes :
  1. GitHub, Settings, Pages, « Deploy from a branch », branche `aurorai/vibrant-hypatia-a50tkc`, dossier `/ (root)`.
  2. Ouvrir `https://percyadj.github.io/Lowsper/tools/test/telephone/` dans Chrome sur le téléphone, en Wi-Fi.
  3. Essai de 3 min, puis de 30 min, téléphone débranché, écran allumé. Noter la batterie avant et après.
  4. Une minute de vraie voix, téléphone au milieu d'une table, deux personnes si possible. Puis une minute en verrouillant l'écran au milieu.
  5. Copier le rapport, puis couper Pages.

  Préciser que tout le dépôt, déjà public, devient consultable à cette adresse pendant l'essai.
- [ ] **Étape 2 : vérifier** que le contenu du paquet ne change pas : `npm run test:release`. Attendu : vert.
- [ ] **Étape 3 : contrôles complets** : `npm test` et `npm run test:telephone`. Attendu : vert.
- [ ] **Étape 4 : commit** `docs(telephone): mode d'emploi de l'essai`, puis push.
- [ ] **Étape 5 : s'arrêter.** L'activation de Pages et l'essai reviennent au mainteneur.

### Tâche 5 : conclure, après l'essai

**Fichiers :** modifier `decision.md` (nouvelle section), `docs/lots.md`.

- [ ] **Étape 1 :** reporter tels quels les chiffres du téléphone et l'avis, avec le modèle de l'appareil si le mainteneur l'accepte.
- [ ] **Étape 2 :** appliquer le critère : 30 min traitées en moins de 30 min et avis « utilisable », T4 reste prévu. Sinon, T4 est suspendu et le mainteneur tranche. T2 et T3 continuent dans les deux cas.
- [ ] **Étape 3 : commit** `docs(decision): résultat de l'essai sur téléphone`

La page d'essai est supprimée au début du lot T4.
