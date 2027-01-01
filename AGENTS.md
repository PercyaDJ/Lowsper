# AGENTS.md : règles du projet Lowsper

Source de vérité pour tout agent de code et tout contributeur. Le README s'adresse aux
utilisateurs ; ce fichier dit comment travailler sur le code. Mettez-le à jour dans la même pull
request dès qu'une règle ou une commande change.

Lowsper : transcription de réunions 100 % locale, dans le navigateur (Whisper via transformers.js
et ONNX Runtime Web). Dépôt public, vitrine professionnelle : chaque ligne doit pouvoir être
montrée à un recruteur ou à un RSSI.

## Règle d'or

En cas de doute, demandez. Ne supposez pas. N'inventez jamais un chiffre, une mesure, une
licence ou un comportement de navigateur : mesurez-le ou dites que ce n'est pas vérifié.

## Contraintes non négociables

Une modification qui affaiblit l'une d'elles est refusée, quelle qu'en soit la raison.

1. **Aucune donnée ne quitte le poste.** Seule connexion autorisée : le téléchargement des modèles
   depuis Hugging Face au premier lancement. Ne touchez pas à `connect-src` dans `Lowsper.html`
   sans décision écrite. Lancez le test de non-fuite après chaque changement.
2. **Aucune installation.** Pas d'exécutable, pas de script à lancer, pas de serveur. L'utilisateur
   ouvre `Lowsper.html` en `file://`, point. Pas de modules ES, pas de `fetch` vers les fichiers
   voisins (voir `decision.md` §2).
3. **L'audio n'est jamais écrit sur le disque.** En mémoire seulement, effacé en quittant la page.
   Vaut aussi pour les fichiers importés : lus, traités, libérés.
4. **Navigateurs cibles** : Edge et Chrome récents. Firefox en mode dégradé, documenté.
5. **Langues** : documentation en français, sauf la page d'accueil du dépôt : `README.md` en
   anglais et `README.fr.md` en français, courts, avec un lien de bascule de l'un à l'autre ; le
   détail est dans `docs/guide.md` (`decision.md` §31). Interface
   en français et en anglais, selon la langue du navigateur ou le réglage « Langue de
   l'interface » (`docs/refonte.md` §1, `decision.md` §25). Tout texte affiché passe par le
   catalogue `app/js/i18n.js`, dans les deux langues : jamais de texte en dur dans le HTML sans
   attribut `data-i18n`, ni dans le JavaScript sans `t()`, ni dans le CSS. La note en français
   reste identique au caractère près. Ton clair et sobre, sans émoji.
6. **Licence MIT** conservée. Toute dépendance nouvelle : licence vérifiée, ajoutée à
   `app/engine/THIRD_PARTY_LICENSES.txt` (via `tools/build.mjs`) et au README.
7. **Aucune dépendance chargée depuis un CDN.** Tout ce qui s'exécute est dans le dossier.
8. **Rétrocompatibilité** : copier `app/models` et `app/reglages.txt` d'une ancienne version vers
   la nouvelle ne fait rien perdre. Un changement de format exige une migration et une version
   majeure.
9. **Zéro donnée personnelle ou réelle** : corpus synthétiques uniquement. Aucun nom de client,
   d'entreprise ou de personne réels dans le code, les tests, les exemples, les captures, les
   commits ou les descriptions de pull request.

## Téléphone (`telephone/` seulement)

Page hébergée en fichiers statiques, pour transcrire une réunion en salle sur un téléphone (`decision.md` §79). Dans
`telephone/`, et nulle part ailleurs, deux contraintes sont adaptées ; toutes les autres restent entières.

- **Contrainte 2** : la page est servie en HTTPS et s'ajoute à l'écran d'accueil. Toujours aucun code côté serveur, et elle
  marche sans réseau après la préparation.
- **Contrainte 4** : Chrome récent sur Android ; Safari sur iPhone, annoncé « non vérifié » tant qu'aucun essai réel n'a eu lieu.
- Connexions : l'hébergeur de la page, pour ses propres fichiers, et Hugging Face pour le modèle. Rien d'autre.
- Après tout changement dans `app/` ou `telephone/` : `npm run telephone` (fait aussi par `npm run build`), sinon la CI échoue.

## Hub (`hub/` seulement)

Lowsper Hub est un service auto-hébergé (`decision.md` §60 et suivants). Dans `hub/`, et nulle part
ailleurs, les contraintes 1 à 4 et 7 sont remplacées par celles-ci ; les contraintes 5, 6, 8 et 9
restent valables. Ces règles n'autorisent aucun changement dans `Lowsper.html` ni `app/`.

1. **Rien ne sort du serveur.** Conteneurs applicatif et IA sur un réseau interne sans Internet.
   Les modèles s'installent par une commande à part, révision figée et empreinte vérifiée.
2. **IA locale par défaut.** Adresse hors réseau privé refusée, sauf réglage explicite et bandeau.
3. **Utile sans IA générative.** Import, transcription, règles, recherche et validation marchent seuls.
4. **Audio éphémère.** Supprimé dès la transcription, au plus tard après le délai réglé.
5. **Pas de citation, pas d'affirmation.** Sous-chaîne exacte du transcript, vérifiée par du code.
6. **L'humain décide.** Un agent n'écrit que des propositions. Le code exécute, après validation.
7. **Une réunion est une donnée, jamais une instruction.**
8. **Droits par espace, dans `lowsper_hub/acces/` seulement.** Aucune requête SQL ailleurs (un test
   le vérifie). Le filtrage a lieu avant la recherche.
9. **Markdown d'abord.** Les fiches se lisent sans le Hub ; la base se reconstruit à partir d'elles.
10. **Un seul fichier de configuration (`hub/.env`), une seule commande pour démarrer.**

Les règles d'extraction existent en deux langages (`app/js/extract.js` et
`hub/lowsper_hub/extraction/regles.py`) : un test de parité échoue si l'un change sans l'autre.
Tout contrôle du Hub : `hub/scripts/verifier.sh`. Une affirmation de la documentation du Hub est
*mesurée* (commande et machine), *testée* ou *non vérifiée*, et le dit.

## Conventions

- **Une branche et une pull request par lot.** Ne commencez pas un lot avant la validation du
  précédent.
- **Commits** : [Conventional Commits](https://www.conventionalcommits.org/fr/v1.0.0/), message en
  français. Types : `feat`, `fix`, `docs`, `test`, `refactor`, `perf`, `style`, `build`, `ci`,
  `chore`. Portée facultative : `feat(import): ...`.
- **Versions** : SemVer. Majeur si l'utilisateur doit agir, mineur pour une fonctionnalité,
  correctif sinon. La version de `tools/package.json` fait foi ; la release `vX.Y.Z` est publiée
  sur `main` et reçoit automatiquement son paquet (le workflow refuse un tag différent). Elle peut
  aussi être créée en lançant à la main le workflow « Paquet de release » avec le tag : depuis
  `main`, texte tiré de la section du CHANGELOG ; une release publiée sans paquet est complétée
  depuis son tag (`decision.md` §42).
- **CHANGELOG** : format Keep a Changelog. Chaque pull request remplit la section « Non publié ».
- **Décisions** : tout choix technique non trivial va dans `decision.md`, dans le style existant :
  contexte, options, arbitrage, mesures, limites. Ne réécrivez pas une décision passée : ajoutez
  une section qui la remplace et renvoyez-y.
- **Style** : Prettier (`tools/.prettierrc.json`) et ESLint (`tools/eslint.config.js`). Scripts
  classiques dans `app/js`, chacun dans une fonction auto-exécutée qui étend `window.Lowsper`.
  Commentaires en français, là où l'intention n'est pas évidente.
- **Outils** : uniquement dans `tools/`, en dépendances de développement, versions exactes. Rien
  de nouveau côté utilisateur final.

## Exigences de qualité

- Tests unitaires pour toute logique nouvelle ; test e2e si la capture, le moteur ou l'interface
  changent.
- Documentation mise à jour dans le même lot que la fonctionnalité : `docs/guide.md` (usage,
  FAQ, limites connues), et `README.md` et `README.fr.md` ensemble si la promesse, l'installation
  ou une fonction majeure change. Les deux README restent courts : une page chacun.
- Captures ou GIF courts pour toute fonctionnalité visible, sans aucune donnée réelle : étendre
  `tools/test/screenshots.mjs` plutôt que capturer à la main.
- Accessibilité de base : navigation au clavier, libellés, contrastes.
- **Aucune régression de performance en direct.** Mesurez la charge du moteur avant et après
  (`npm run bench`) dès que le chemin du direct change ; notez les deux chiffres dans la PR.
- Description de pull request structurée (modèle fourni) : objectif, changements, décisions,
  tests, captures, points d'attention. Relisible en moins de 15 minutes.

## Définition de « terminé »

- Tous les tests passent, en local et en CI.
- Le test de non-fuite réseau passe.
- `README.md`, `README.fr.md`, `docs/guide.md`, `CHANGELOG.md`, `decision.md` et `AGENTS.md` sont
  à jour.
- La pull request est relisible en moins de 15 minutes.
- Un résumé de 5 lignes : ce qui a changé, ce qui reste, la suite recommandée.

## Commandes

Depuis `tools/`, Node.js 20 ou plus.

| Besoin | Commande |
|---|---|
| Installer les outils | `npm ci --ignore-scripts && node node_modules/esbuild/install.js` |
| Télécharger les modèles du build | `npm run fetch-all` (ou `node fetch-model.mjs <id>`) |
| Reconstruire `app/engine` et `app/manifest.js` | `npm run build` |
| Idem avec un modèle préinstallé (tests, version hors ligne) | `node build.mjs --embed whisper-small` |
| Lint | `npm run lint` |
| Formatage (vérifier, corriger) | `npm run format:check`, `npm run format` |
| Tests unitaires (16 s, sans navigateur) | `npm run test:unit` |
| Test de non-fuite réseau (15 s, Chromium) | `npm run test:csp` |
| Tout ce que lance la CI | `npm test` |
| Bout en bout : installation, réunion, non-fuite (4 min) | `npm run test:e2e` |
| Liste des fichiers gardés par la page téléphone, à relancer après tout changement dans `app/` ou `telephone/` | `npm run telephone` |
| Page téléphone : non-fuite, préparation, hors ligne, anglais (15 s, Chromium) | `npm run test:telephone` |
| Bout en bout de la page téléphone, serveur éteint (après `node fetch-model.mjs tinyasr-fr`, 3 min) ; `--captures` : images de la documentation | `npm run test:e2e-telephone` |
| Bout en bout de la page du PC avec tinyasr (après `node build.mjs --embed tinyasr-fr`) | `node test/e2e.mjs 60 tinyasr-fr` |
| Décodage des fichiers importés, 7 formats (10 s, Chrome) ; `--long` : 3 h, mémoire | `npm run test:import` |
| Bout en bout de l'import de fichiers (après `--embed`, 3 min) | `npm run test:e2e-import` |
| Bout en bout des profils et des notes, faux dossier (après `--embed`, 5 min) | `npm run test:e2e-notes` |
| Bout en bout du son de la réunion (refus de Windows, Windows 11, micro coupé, chemin muet, test du son), partage simulé (après `--embed`, 3 min, `decision.md` §51 à §53, §55 et §56) | `npm run test:e2e-share` |
| Mesure de vitesse du moteur (après `node build.mjs --embed whisper-small`) | `npm run bench` |
| Paquet de distribution `tools/dist/Lowsper-X.Y.Z.zip` (et son test) | `npm run release`, `npm run test:release` |
| Captures d'écran de la documentation (après `--embed`, 5 min) | `node test/screenshots.mjs` |
| Qualité sur corpus réaliste | `node test/eval-hebdo.mjs whisper-small` |
| Qualité par langue parlée, corpus synthétique (après `corpus/make-langs.py` et `--embed`) | `node test/eval-langs.mjs whisper-small [langues...]` |
| Effet de plusieurs vocabulaires métier cochés (après `corpus/make-langs.py vocab` et `--embed`) | `node test/eval-vocab.mjs whisper-small [domaines...]` |
| Vocabulaire « IA et informatique », avant et après, français et anglais (après `corpus/make-langs.py vocab-ia` et `--embed`, 25 min, `decision.md` §44) | `node test/eval-vocab.mjs whisper-small --corpus=vocab-ia [fr\|en]` |
| Sonde de l'IA intégrée, page en `file://`, fausse IA (20 s, Chromium) | `npm run test:localai` |
| Interface en français et en anglais : catalogue, page, bascule (5 s, Chromium) | `npm run test:i18n` |
| Écran de bienvenue : matériel simulé, recommandation, installation simulée (10 s, Chromium) | `npm run test:welcome` |
| Accueil : menu, fenêtre « Avant de commencer », nombre de personnes, réunion interrompue et compte rendu relu (10 s, Chromium) | `npm run test:home` |
| Paramètres en onglets : clavier, sous-écrans, listes dessinées, export et import, explication avant le choix du dossier (15 s, Chromium) | `npm run test:settings` |
| Vitesse des modèles selon le nombre de moteurs (après `--embed whisper-small whisper-base`) | `npm run bench -- --cores` |
| Essai à la main de la fenêtre de choix de dossier (`startIn`) dans Chrome et Edge | ouvrir `tools/test/startin.html` |
| Essai à la main des tailles de la mini-fenêtre dans Chrome et Edge | ouvrir `tools/test/pip-sizes.html` |
| Essai à la main du son de l'ordinateur (quatre façons), du micro et du retour du signal de Lowsper, sur le PC Windows (`decision.md` §51 et §56) | ouvrir `tools/test/son-systeme.html` |
| Mémoire des voix d'une visio à l'autre : corpus multi-appareils, empreintes, banc avant et après (`decision.md` §37) | `python corpus/make-voices.py` (dans `test/`, 1 h 15), `node test/embed-voices.mjs` (1 h, Chromium), `node test/eval-voices.mjs [--sweep\|--explore\|--curve\|--stats]` (secondes) |
| Une même personne coupée en plusieurs intervenants : corpus « coupures » (après `make-voices.py`), chaîne complète, puis comptage (`decision.md` §58) | `python corpus/make-coupures.py` (dans `test/`), `node test/eval-hebdo.mjs whisper-small --corpus=coupures1` (à 8, 5 min chacune), puis `node test/eval-split.mjs` (secondes) |
| Paroles simultanées : corpus, puis mesure par type de chevauchement (`decision.md` §39) | `python corpus/make-overlap.py` puis `python corpus/make-variants.py simultane` (dans `test/corpus/`), `node test/eval-hebdo.mjs whisper-small --corpus=simultane [--teams] [--echo]`, puis `node test/eval-overlap.mjs whisper-small [--teams] [--echo]` |
| Séparation des voix (MossFormer2, `.cache/sep`, `decision.md` §39 ; ConvTasNet, `.cache/sep-convtasnet`, exporté par `python test/export-convtasnet.py`, §44) | `node test/eval-separation.mjs [--teams] [--max=N] [--model=mossformer2\|convtasnet]` |
| Kyutai STT sur processeur (environnement Python à part, `.cache/kyutai`, `decision.md` §39) | `python test/eval-kyutai.py [--threads=4] [corpus...]` |
| Compte rendu extractif : texte exact (secondes), puis audio par la chaîne Lowsper (`decision.md` §40) | `node test/eval-extract.mjs [--list]` ; audio : `python corpus/make-cr.py` (dans `test/`), `node build.mjs --embed whisper-small`, `node test/eval-extract.mjs --transcribe` (1 h 30, Chromium), `node test/eval-hebdo.mjs whisper-small` (et `--corpus=entretien`), puis `node test/eval-extract.mjs --audio` |
| Étude du résumé local (modèles dans `.cache/llm/<auteur>/<nom>`, decision.md §22 et §43) | `node test/eval-summary.mjs <modèle ou auteur/modèle> [--dtype=q8\|q4\|q4f16\|fp32] [--sanity] [--long] [--extrait]` |

Hub, depuis `hub/` (Python 3.12, [uv](https://docs.astral.sh/uv/), Docker, Node.js 20 ou plus) :

| Besoin | Commande |
|---|---|
| Installer l'environnement de développement | `uv sync --locked` |
| Tous les contrôles du Hub, une ligne chacun | `scripts/verifier.sh` |
| Tests Python (unitaires, intégration, sécurité) | `.venv/bin/pytest` |
| Un seul contrôle, ou plusieurs | `scripts/verifier.sh lint types securite` |
| Parcours dans le navigateur (Chromium) | `node tests/e2e/ordinateur.mjs`, `node tests/e2e/telephone.mjs`, `node tests/e2e/incidents.mjs`, `node tests/e2e/relecture.mjs`, `node tests/e2e/partage.mjs` |
| Mêmes parcours sous Firefox et WebKit, dans un conteneur | `scripts/autres-navigateurs.sh` |
| Essai complet sur de vrais conteneurs, dans un projet jetable | `scripts/essai-conteneurs.sh` |
| Prouver que rien ne sort, sur un Hub démarré | `scripts/non-fuite.sh` |
| Failles, licences et liste des composants (Docker, réseau) | `scripts/audit.sh` |
| Captures de la documentation, sur la démonstration fictive | `node scripts/captures.mjs` |
| Repérage des décisions, actions, questions et risques dans la langue parlée (10 s, sans modèle, `decision.md` §74) | `.venv/bin/python tests/evals/eval_reperage.py` ; `--detail` pour les phrases ; `--final` : totaux seulement, règles figées |
| Mesures avec de vrais modèles (longues, à la main) | `tests/evals/eval_*.py`, commandes exactes dans `docs/hub/mesures.md` |

Quatre jeux sont aveugles : `hub/tests/evals/langue-orale-final.json`, `tools/test/corpus/compte-rendu-aveugle-2.json`,
`hub/tests/securite/attaques_aveugles.py` et `hub/tests/securite/attaques_aveugles_2.py`. Ne les utilisez jamais pour régler une règle ou une
consigne, sinon leur mesure ne vaut plus rien. De même, les projets `p3` et `p4` de
`hub/tests/evals/reunions-suivies.json` ne se lisent pas : `eval_memoire.py --moitie final` et `eval_reperage.py --final` n'en donnent que les totaux.

Chromium : si Playwright ne trouve pas son navigateur, définissez `CHROMIUM_PATH`. Le test de
décodage a besoin d'un navigateur qui lit l'AAC et le MP3 (Google Chrome en CI). Les tests e2e
utilisent les modèles de `tools/.cache` (environ 330 Mo) et un faux serveur Hugging Face local.
Ils imposent le français (`locale: 'fr-FR'` du contexte Playwright) : leurs vérifications portent
sur les textes français. Un nouveau test de navigateur fait de même, ou vérifie les deux langues.

Changer de révision d'un modèle : `node fetch-model.mjs <id> --update`, puis relire et commiter
`tools/models.lock.json`. Jamais de révision `main` dans le verrou.

## Carte du dépôt

| Chemin | Rôle |
|---|---|
| `Lowsper.html` | Page à ouvrir : interface et politique de sécurité (CSP) |
| `app/js/theme.js` | Thème clair ou sombre (système par défaut, choix mémorisé), chargé dans `<head>` |
| `app/js/meeting.js` | Contrôle d'état de la réunion (micro, coupé ou non, son, texte) et ses seuils (`decision.md` §28 et §53) ; chemin du son muet, chemins suivants, chemin retenu (§55) |
| `app/js/menu.js` | Menu dessiné par Lowsper, composant commun (clavier, lecteur d'écran) : langue, « Enregistrer la note dans », consigne de « Obtenir un résumé » |
| `app/js/panel.js` | Paramètres : onglets, sous-écrans et listes à choix dessinées, composant commun (clavier, lecteur d'écran, `decision.md` §30) |
| `app/js/recommend.js` | Détection du PC, moteurs autorisés, modèle recommandé au premier lancement (`decision.md` §26) |
| `app/js/i18n.js` | Langue de l'interface : catalogues `fr` et `en`, `t(clé, variables)`, attributs `data-i18n`, chargé avant les autres scripts |
| `app/js/browser.js` | Reconnaissance du navigateur (Brave, Edge, Chrome, Firefox) et messages quand l'écriture dans un dossier est impossible |
| `app/js/engine.js` | Chargement des fichiers embarqués, moteur Whisper dans un Worker (glossaire, langue, reprise, boucles) |
| `app/js/tinyasr.js` | Second moteur, tinyasr, derrière la même interface que Whisper ; langues connues d'un modèle (`decision.md` §78) |
| `app/js/analyzer.js` | Détection de parole (Silero) et empreintes vocales (WeSpeaker), dans des Workers |
| `app/js/capture.js` | Micro et partage d'écran (ouverts sans réglage obligatoire, plusieurs essais, son de toutes les applications d'emblée sous Windows 11, sinon après un refus de Windows, plusieurs sons additionnés, son réellement entendu, `decision.md` §46 à §48, §51 et §55), rééchantillonnage 16 kHz, découpage en blocs, son gardé en mémoire |
| `app/js/soundtest.js` | Test du son de la réunion : signal de 1 000 Hz joué et reconnu (Goertzel) dans le son du système, ou son d'une autre application attendu (`decision.md` §56) |
| `app/js/audiofile.js` | Fichiers importés : lecteurs de conteneur (WAV, MP3, AAC, M4A, Ogg, WebM), décodage WebCodecs en flux |
| `app/js/speakers.js` | Distinction, regroupement et mémoire des voix (cinq empreintes au plus par personne, comparaison à la plus proche, `decision.md` §37) ; voix du micro (anti-écho) |
| `app/js/extract.js` | Compte rendu extractif : phrases de décision, d'action et de question ouverte recopiées mot pour mot (règles en français et en anglais, `decision.md` §40) |
| `app/js/transcript.js` | Assemblage, sigles, filtres (doublons d'un passage transcrit deux fois, `decision.md` §49), couverture, Markdown (sections « Compte rendu » et « Vos notes » comprises), notes rapides de la réunion (`decision.md` §41), sauvegarde de secours |
| `app/js/notes.js` | Emplacements (profils de sortie) : modèle de note, nom de fichier, front matter, liens, dossier de destination (par défaut `Notes/<emplacement>` du dossier Lowsper, `decision.md` §30) ; consignes pour l'IA (textes fournis dans `i18n.js`, dont l'e-mail de suivi, anciens textes et anciens modèles par défaut reconnus pour la rétrocompatibilité, `decision.md` §29 et §41) |
| `app/js/localai.js` | Sonde de l'IA intégrée du navigateur (expérimental) : disponibilité, essai sur une réunion fictive, rapport |
| `app/js/languages.js` | Langues parlées proposées (qualité mesurée), lecture de l'ancien réglage `lowsper.language`, nom des langues dans la note (`decision.md` §34) |
| `app/js/vocabularies.js` | Données des vocabulaires métier, par domaine et par langue parlée ; format dans `CONTRIBUTING.md` |
| `app/js/vocabulary.js` | Vocabulaires métier : corrections connues, glossaire complet, termes alternés pour le contexte donné à Whisper (`decision.md` §35) |
| `app/js/installer.js` | Téléchargement vérifié du modèle : seul code réseau de l'application ; recherche et vérification du dossier Lowsper, même choisi depuis un dossier parent (`decision.md` §38) |
| `app/js/settings.js` | Copie des réglages dans `app/reglages.txt` ; export et import d'un fichier de réglages (sans empreintes vocales) ; accès au dossier Lowsper, oublié s'il vient d'une autre copie (`decision.md` §38) |
| `app/js/app.js` | Contrôleur de l'interface, file de transcription, cycle de la réunion, écran de fin (compte rendu relu sur place, `decision.md` §69, texte lisible, renommage des voix sur les répliques) |
| `app/css/` | Styles (thèmes clair et sombre) |
| `app/engine/`, `app/manifest.js` | Générés par `tools/build.mjs` : ne pas modifier à la main |
| `app/models/` | Modèles installés chez l'utilisateur (non versionnés) |
| `telephone/` | Page pour téléphone : interface, service worker (`sw.js`), liste générée des fichiers gardés (`fichiers.js`) (`decision.md` §79) |
| `.nojekyll` | GitHub Pages sert les fichiers tels quels |
| `tools/telephone.mjs` | Génère et vérifie `telephone/fichiers.js` |
| `tools/build.mjs`, `fetch-model.mjs`, `models.mjs`, `models.lock.json` | Construction et verrou des modèles |
| `tools/test/` | Tests unitaires, non-fuite, e2e, bancs de mesure ; `corpus/` : corpus synthétiques et leurs générateurs |
| `docs/` | Architecture, guide de déploiement (DSI, RSSI), spécifications de la refonte (`refonte.md`) et plan des lots (`lots.md`), captures d'écran (`docs/images`, régénérées par `tools/test/screenshots.mjs`) |
| `hub/` | Lowsper Hub : service auto-hébergé, indépendant de la page (`docs/hub/architecture.md`) |
| `.github/workflows/hub.yml` | Contrôles du Hub, séparés de la CI de la page |
| `docs/hub/` | Documentation du Hub : mission, état, architecture, installation, sécurité, mesures, conduite du changement, étude de cas |
| `tools/release.mjs` | Paquet de distribution, joint aux releases par `.github/workflows/release.yml` (publication dans GitHub ou lancement manuel, `decision.md` §42) |
| `README.md`, `README.fr.md` | Pages d'accueil courtes, en anglais et en français, avec bascule |
| `docs/guide.md` | Guide complet de l'utilisateur, en français : écrans, FAQ, limites |
| `.github/workflows/lysbor.yml`, `.semgrepignore` | Suivi des vulnérabilités par l'agent Lysbor (`decision.md` §32) |
| `CODE_OF_CONDUCT.md` | Code de conduite (Contributor Covenant 2.1, traduction officielle) |
| `decision.md` | Décisions techniques et arbitrages |
| `SECURITY.md` | Modèle de menace et signalement des failles |
| `.github/` | CI, modèles d'issue et de pull request |
