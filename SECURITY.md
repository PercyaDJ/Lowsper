# Sécurité de Lowsper

Lowsper transcrit des réunions sur le poste de l'utilisateur, dans le navigateur. Ce document dit
ce que Lowsper protège, ce qu'il ne protège pas, et comment signaler une faille.

## Versions suivies

Seule la dernière version publiée (voir `CHANGELOG.md`) reçoit des correctifs de sécurité.

## Ce que Lowsper protège

| Bien | Protection | Comment c'est vérifié |
|---|---|---|
| Le son de la réunion | Traité en mémoire, jamais écrit sur le disque, effacé en quittant la page. | Revue de code : aucune écriture de son (`app/js/capture.js`, `Recorder`). |
| Le texte du transcript | Reste sur le poste : téléchargé par l'utilisateur, copie de secours dans le stockage local du navigateur, effacée à la réunion suivante. | Revue de code (`app/js/transcript.js`). |
| La confidentialité réseau | La politique de sécurité de `Lowsper.html` interdit toute connexion, sauf vers Hugging Face pour télécharger le modèle. Une fois le modèle installé, aucune requête. | `tools/test/csp.mjs` (en CI) et `tools/test/e2e.mjs`. |
| L'intégrité du modèle téléchargé | Révision figée, empreinte SHA-256 de chaque fichier contrôlée avant écriture. Un fichier modifié est refusé. | `app/js/installer.js`, `tools/models.lock.json`. |
| L'intégrité du code livré | Aucun CDN, aucune police ni ressource distante. Moteur reconstruit à l'identique depuis le verrou. Paquet de chaque version publié avec son empreinte SHA-256, reconstructible à l'identique. | `tools/test/csp.mjs`, `node build.mjs`, `tools/test/release.mjs`. |
| Les empreintes vocales | Désactivées par défaut. Si activées : des suites de nombres (pas d'audio, cinq au plus par personne), sur le poste, chacune effacée automatiquement après 1, 3 ou 6 mois. | `app/js/speakers.js` (`VoiceMemory`). |

**Page pour téléphone** (`telephone/`, decision.md §78). Mêmes protections : même liste de connexions dans sa politique de
sécurité, son en mémoire seulement, modèle vérifié par son empreinte. Trois différences :
- la page vient d'un hébergeur (GitHub Pages), qui voit l'adresse IP comme tout site, et dont dépend l'intégrité du code servi ;
- un service worker garde les fichiers de la page et ne demande qu'eux, à ce même site (`tools/test/telephone.mjs` lit son code) ;
- le texte de la dernière réunion reste dans le navigateur du téléphone tant que la note n'est ni partagée, ni copiée, ni effacée (même téléchargée).

## Ce que Lowsper ne protège pas

- **Un poste compromis.** Un logiciel malveillant sur l'ordinateur, une extension de navigateur
  malveillante ou un administrateur du poste peuvent lire l'écran, le micro, la mémoire et les
  fichiers. Lowsper n'y peut rien.
- **Les fichiers produits.** Le transcript écrit dans `Notes/<emplacement>` du dossier Lowsper,
  dans le dossier d'un emplacement (choisi par l'utilisateur, par exemple une base de notes
  synchronisée par un autre outil) ou téléchargé, la copie des réglages (`app/reglages.txt`),
  l'export des réglages (sans empreinte vocale)
  et le journal technique sont des fichiers ordinaires, non chiffrés. Leur protection relève du
  poste (chiffrement du disque, droits d'accès).
- **La synchronisation du dossier de notes.** Si le dossier d'un emplacement est synchronisé
  par un autre outil (stockage en ligne, synchronisation d'une base de notes), la note quitte le
  poste par cet outil. Lowsper ne fait qu'écrire un fichier local ; choisir un dossier synchronisé
  est une décision de l'utilisateur.
- **Le stockage du navigateur.** La sauvegarde de secours du transcript et les empreintes vocales
  mémorisées y sont lisibles par toute personne ayant accès à la session.
- **Ce que l'utilisateur fait du texte.** « Obtenir un résumé » et « Copier le texte » mettent le
  transcript dans le presse-papiers, « Copier le compte rendu » les phrases retenues. S'il est collé dans un service en ligne, il quitte le poste, par choix de
  l'utilisateur.
- **Le modèle de langage du navigateur.** La sonde « IA intégrée » (expérimental) ne lit qu'une
  réunion fictive. Si l'utilisateur lance l'essai, le navigateur peut télécharger son propre
  modèle : ce téléchargement et ce modèle relèvent du navigateur et de sa stratégie, pas de
  Lowsper.
- **Le consentement des participants.** Lowsper rappelle de prévenir les participants. Le recueil
  de leur accord reste de la responsabilité de l'utilisateur.
- **Le premier téléchargement.** Il dépend de Hugging Face et du réseau. Les empreintes garantissent
  que le fichier reçu est le bon, pas que le service est disponible.

## Choix assumés de la politique de sécurité

- `script-src` accepte `blob:` et `data:`. Le moteur tourne dans un Worker créé depuis la mémoire,
  et Chrome refuse l'AudioWorklet chargé depuis `blob:` en `file://` (decision.md §2). Aucune
  donnée externe n'entre dans ces scripts : ils sont construits par Lowsper à partir de ses propres
  fichiers.
- `'wasm-unsafe-eval'` est nécessaire pour exécuter le moteur WebAssembly. `'unsafe-eval'` et
  `'unsafe-inline'` restent interdits.
- La politique est déclarée dans la page (balise `meta`), seul moyen disponible en `file://`.

## Suivi des vulnérabilités du code

Les dépendances de Lowsper (celles de `tools/`, dont transformers.js et ONNX Runtime Web,
empaquetés dans `app/engine`) sont suivies par l'agent Lysbor (`.github/workflows/lysbor.yml`) :
inventaire Syft, analyse Semgrep et Trivy, envoyés chaque mois et à chaque changement des
dépendances. Lysbor alerte dès qu'une vulnérabilité publiée les touche. Ce flux part de la CI de
GitHub, pas de l'application : il ne contient que des informations sur ce dépôt public
(`decision.md` §32).

## Signaler une faille

N'ouvrez pas d'issue publique. Utilisez le signalement privé de GitHub :
**Security, Report a vulnerability** sur la page du dépôt.

Indiquez la version, le navigateur, les étapes pour reproduire et l'impact. Ne joignez aucun
enregistrement ni transcript réel. Une première réponse est donnée sous 7 jours ; le correctif et
sa publication sont coordonnés avec vous.
