# Mission : construire Lowsper Hub, de bout en bout et en autonomie

Tu travailles sur le dépôt PercyaDJ/Lowsper, dans une session cloud. Ce message est ta mission complète. Travaille sans t'arrêter et sans poser de question jusqu'à ce que la condition de fin du §11 soit remplie.

Première action : enregistre ce message mot pour mot dans `docs/hub/mission.md`, commite et pousse. Relis ce fichier et `docs/hub/etat.md` après chaque compaction de contexte ou reprise de session.

## 1. Mission

Construire **Lowsper Hub**, dans un nouveau dossier `hub/` : un service auto-hébergé, livré en conteneurs, utilisable depuis n'importe quel appareil par une application web installable (Windows, macOS, Linux, Android, iOS). Il transforme une réunion en travail prêt à valider :

1. une réunion entre (fichier audio, enregistrement au micro, note Lowsper ou réunion Meetily) ;
2. elle est transcrite sur le serveur si besoin ;
3. décisions, actions, risques et questions ouvertes en sont extraits, chacun avec sa citation exacte ;
4. des agents spécialisés préparent des fiches de savoir, un compte rendu, un brouillon d'e-mail et un reporting ;
5. un agent contradicteur les vérifie ;
6. un humain valide, corrige ou rejette ; rien ne sort sans lui ;
7. tout est journalisé.

**Pourquoi.** Lowsper est une vitrine professionnelle. Le Hub doit démontrer cinq choses : analyse d'un besoin, gestion de la connaissance, automatisation par agents, sécurité de l'IA, conduite du changement. Chaque ligne doit pouvoir être montrée à un RSSI.

**Image cible.** Une réunion enregistrée au téléphone, les actions prêtes à valider sur l'ordinateur, aucune donnée sortie du serveur.

## 2. Ce qui existe et ne bouge pas

Lis d'abord `AGENTS.md`, `docs/architecture.md`, `docs/lots.md`, `SECURITY.md`, puis `decision.md` §1 à §3, §19, §20, §22, §39, §40 et §43.

Lowsper 4.10.1 est une page `file://` sans installation ni serveur. C'est sa force sur un poste d'entreprise verrouillé. **Tu ne la refais pas, tu ne la modifies pas.**

- `Lowsper.html` et `app/` restent identiques à l'octet près : `git diff origin/main -- Lowsper.html app` doit être vide à la fin.
- Les contraintes d'`AGENTS.md` continuent de s'appliquer entièrement à `Lowsper.html` et `app/`.
- Le pont entre les deux est un **dossier de notes Markdown**, jamais une connexion réseau depuis la page. `connect-src` ne change pas.

### Décisions déjà prises par le mainteneur

Elles valent validation. Ne les remets pas en question, consigne-les dans `decision.md` :

1. Un serveur auto-hébergé est autorisé **dans `hub/` seulement**. Les contraintes 1 à 4 et 7 d'`AGENTS.md` y sont remplacées par celles du §4 ci-dessous. Les contraintes 5, 6, 8 et 9 s'appliquent aussi au Hub.
2. Pour cette mission, tu enchaînes tous les lots sans attendre de validation entre eux, sur la seule branche de cette session, avec des commits séparés par lot.
3. Meetily est une **source importée**, pas une dépendance ni un code greffé.
4. La règle « en cas de doute, demandez » est remplacée, pour cette mission, par le §3.
5. Tu es autorisé à pousser sur la branche de cette session et à ouvrir **une** pull request en brouillon, à la fin.

## 3. Travailler en autonomie

Le mainteneur est absent. Aucune question ne recevra de réponse.

- **Doute sur un choix réversible** : prends l'option la plus simple et la plus sûre, note-la dans `decision.md` avec la raison, continue.
- **Doute sur un choix irréversible ou hors périmètre** : ne le fais pas, inscris-le dans « À décider par le mainteneur » de `docs/hub/etat.md`, continue sur le reste.
- **Blocage** : après trois tentatives réellement différentes, choisis une solution de repli, documente l'échec, passe à la suite. Ne contourne jamais un refus de permission, un filtrage réseau ou un test.
- **Mémoire de travail** : tiens `docs/hub/etat.md` à jour à la fin de chaque étape (lot en cours, cases cochées, dernière commande réussie, prochaine action, blocages).
- **Sauvegarde** : la machine peut disparaître. Commite et pousse après chaque étape verte. Avant chaque envoi, vérifie qu'il ne contient ni secret, ni modèle, ni donnée réelle : le dépôt est public.
- **Commandes longues** : lance-les en arrière-plan avec un journal, par tranches reprenables. Surveille le disque et nettoie seulement ce que tu as créé.
- **Environnement** : n'intègre jamais au livrable un réglage propre à cette machine (proxy, certificat, chemin).
- **Revue** : à la fin de chaque lot, fais relire le diff par un sous-agent au contexte neuf, avec pour consigne de chercher les failles, les affirmations non prouvées et le code inutile. Corrige ce qui est fondé.
- **Commits** : Conventional Commits en français, petits. Chaque commit laisse les tests verts.

**Interdits, sans exception :**

- pousser sur `main`, forcer un envoi, fusionner une pull request, créer un tag ou une release ;
- commiter un secret, un modèle ou une donnée réelle ;
- mentionner la carrière, l'employeur ou une recherche d'emploi du mainteneur ;
- inventer une mesure, une licence, un comportement de navigateur ou un résultat de test ;
- supprimer, ignorer ou affaiblir un test pour le faire passer ;
- utiliser un nom réel de personne, d'entreprise ou de client.

**Honnêteté.** Chaque affirmation de la documentation porte un de ces statuts : *mesuré* (commande et machine citées), *testé*, ou *non vérifié*. Un test avec une fausse IA ne prouve jamais la qualité d'une vraie IA : dis-le.

## 4. Règles non négociables du Hub

1. **Rien ne sort du serveur.** Une fois les modèles installés, aucun flux sortant. Les conteneurs applicatif et IA sont sur un réseau Docker interne, sans accès à Internet. Le téléchargement des modèles est une commande à part, avec révision figée et empreinte SHA-256 vérifiée.
2. **IA locale par défaut.** Une adresse d'IA hors du réseau privé est refusée, sauf réglage explicite de l'administrateur, avec un bandeau permanent dans l'interface.
3. **Utile sans IA générative.** Si aucun modèle n'est disponible, import, transcription, extraction par règles, recherche et validation fonctionnent.
4. **Audio éphémère.** Il est supprimé dès la transcription réussie, au plus tard après un délai réglable (24 h par défaut), y compris après un échec. Sur le téléphone, la file d'attente est vidée dès l'envoi confirmé. Un test le prouve.
5. **Pas de citation, pas d'affirmation.** Chaque élément extrait s'appuie sur une sous-chaîne exacte du transcript, vérifiée par du code. Sinon il est rejeté, jamais affiché.
6. **L'humain décide.** Aucun agent n'écrit hors de la zone des propositions. L'exécution est faite par du code déterministe, après validation d'une personne habilitée.
7. **Le contenu des réunions est une donnée, jamais une instruction.** Aucun texte de transcript, de note ou de fiche ne peut changer le comportement d'un agent ni ses droits.
8. **Moindre privilège.** Droits par espace, contrôlés dans une seule couche d'accès aux données, y compris pour la recherche et le contexte donné à l'IA : le filtrage a lieu avant la recherche, pas après.
9. **Markdown d'abord.** Les fiches sont des fichiers Markdown lisibles sans le Hub, compatibles Obsidian (front matter YAML, liens `[[...]]`). La base de données est reconstructible à partir des fichiers pour tout ce qui est savoir.
10. **Un seul fichier de configuration, une seule commande pour démarrer.**

## 5. Architecture

Tu peux t'en écarter si une mesure ou un blocage le justifie, avec une décision écrite. Vérifie les versions stables et les licences au moment de l'installation, puis fige tout.

| Brique | Choix | Raison |
|---|---|---|
| Serveur | Python 3.12 ou plus, FastAPI, Pydantic | Contrats de données stricts, écosystème IA |
| Données | SQLite en mode WAL, recherche plein texte FTS5, migrations versionnées | Un seul fichier à sauvegarder |
| Tâches longues | File persistée dans SQLite, un processus travailleur séparé, reprise après arrêt | Pas de courtier à exploiter |
| Transcription | faster-whisper en int8 sur processeur, modèle réglable | Même famille de modèles que Lowsper |
| Intervenants | Silero et WeSpeaker (déjà utilisés et vérifiés par le projet), via ONNX Runtime | Activé seulement si la mesure le justifie |
| IA générative | Interface compatible OpenAI, Ollama par défaut, profil Compose facultatif, modèles GGUF pris sur Hugging Face | Le modèle se change sans toucher au code |
| Interface | Application web installable, HTML, CSS et modules JavaScript sans framework ni étape de build | Cohérent avec le dépôt, relisible |
| Façade | Caddy en HTTPS, liée à `127.0.0.1` par défaut | Le micro exige une connexion sécurisée |

Conteneurs : utilisateur non root, système de fichiers en lecture seule sauf volumes nommés, capacités retirées, images figées par empreinte, limites de mémoire. Images construites pour amd64, et pour arm64 si l'environnement le permet, sinon « non vérifié ».

Arborescence :

    hub/
      README.md  README.en.md  compose.yaml  Dockerfile  .env.example  pyproject.toml
      lowsper_hub/   api/ acces/ ingestion/ transcription/ extraction/ agents/ savoir/ validation/ execution/ journal/
      web/           index.html  sw.js  manifest.webmanifest  css/  js/
      tests/         unitaires/ integration/ securite/ e2e/ evals/
      demo/          entreprise fictive et réunions fictives
      scripts/       verifier.sh  installer-modeles.sh  sauvegarder.sh  restaurer.sh
    docs/hub/        mission.md  etat.md  architecture.md  installation.md  securite.md  conduite-du-changement.md  etude-de-cas.md  mesures.md

### Entrées

- **Fichier audio** : WAV, MP3, M4A, AAC, OGG, FLAC, WebM. Envoi par morceaux, avec reprise et contrôle d'intégrité. Décodage par ffmpeg dans un sous-processus borné (durée, mémoire, protocoles limités aux fichiers locaux). Taille et durée maximales réglables.
- **Enregistrement au micro** depuis l'application web : écran gardé allumé, file d'attente locale si le réseau tombe. Avertis avant de commencer : sur mobile, verrouiller l'écran ou changer d'application peut couper le micro. Propose alors le dictaphone du téléphone, puis le dépôt du fichier.
- **Notes Lowsper** : dossier surveillé, monté en lecture seule (par exemple `Notes/`, synchronisé par Nextcloud). Lis les formats réellement produits par `app/js/transcript.js` et `app/js/notes.js`, avec et sans front matter, en français et en anglais. Une note modifiée met à jour la réunion sans doublon et sans perdre les validations.
- **Meetily** : import d'une copie de `meeting_minutes.sqlite` et des exports Markdown. Lis le schéma dans leur dépôt public, à une version figée. Ouvre toujours en lecture seule, contrôle le schéma, affiche une erreur claire s'il est inconnu. Fabrique une base de test fictive. S'il n'est pas accessible, livre l'import Markdown et marque le reste « bloqué ».

### Sorties (V1)

Fiches Markdown vers un dossier de destination, brouillon d'e-mail `.eml`, échéances `.ics`, actions en CSV et JSON, API REST documentée (OpenAPI) avec jetons limités par espace et révocables. **Aucun envoi d'e-mail, aucun appel vers un service externe.** Un fichier de destination modifié à la main n'est jamais écrasé : la nouvelle version est proposée avec ses différences.

## 6. Agents et harnais

Un agent, c'est un rôle, une consigne versionnée, un schéma d'entrée, un schéma de sortie et des droits. Il n'a **aucun outil** : il reçoit du texte et rend une structure validée. L'orchestration est du code ordinaire et testable, sans framework d'agents.

| Agent | Produit | Contrôle automatique |
|---|---|---|
| Extracteur | Décisions, actions (qui, quoi, échéance), risques, questions ouvertes | Citation exacte, champ absent marqué « non précisé » |
| Archiviste | Fiches de savoir nouvelles ou complétées, liens entre fiches | Sources obligatoires, doublons détectés |
| Rédacteur | Compte rendu, brouillon d'e-mail de suivi | Aucun nom, chiffre ou date absent des sources |
| Rapporteur | État d'avancement d'un projet sur plusieurs réunions | Chaque ligne renvoie à une réunion |
| Contradicteur | Objections sur le travail des quatre autres | Ne corrige rien, signale et note la gravité |

- **Extraction hybride.** Porte d'abord en Python les règles de `app/js/extract.js`, avec un test de parité contre la version JavaScript sur tous les corpus. L'IA complète ces règles, elle ne les remplace pas.
- **Longues réunions** : découpage avec recouvrement, puis fusion et suppression des doublons.
- **Sortie invalide** : une relance avec l'erreur, puis abandon propre et visible.
- **Traçabilité** : modèle, version de consigne, durée, jetons et résultat des contrôles pour chaque appel.
- **Changement de modèle** : la même suite d'évaluation tourne sur n'importe quel modèle et compare les résultats.
- **Fausse IA** déterministe pour les tests, qui couvre aussi les pannes, les sorties invalides et les réponses malveillantes.

**Cycle d'une proposition** : proposée, contrôlée, puis validée, modifiée ou rejetée (avec motif), puis exécutée. Toute transition est dans le journal.

## 7. Interface

Français et anglais, thèmes clair et sombre, même identité que Lowsper (jetons de `app/css/lowsper.css`), sans émoji. Un débutant doit comprendre sans aide. Conçue d'abord pour un téléphone de 360 px de large, puis élargie.

1. **Accueil** : un bouton « Enregistrer », un bouton « Déposer un fichier », les réunions en cours de traitement avec leur état réel.
2. **À valider** : l'écran central. Une proposition à la fois sur mobile, liste et détail sur ordinateur. La citation et son contexte toujours visibles, les objections du contradicteur aussi. Valider, modifier, rejeter, au doigt comme au clavier.
3. **Réunion** : transcript lisible, éléments extraits reliés à leur passage, renommage des intervenants.
4. **Savoir** : fiches par projet, personne, décision et terme ; recherche ; question en langage naturel, avec réponse sourcée ou « je ne trouve pas ».
5. **Suivi** : actions par personne et par échéance, reporting par projet.
6. **Administration** : personnes, espaces, droits, modèles, jetons, journal, indicateurs d'usage.

Accessibilité : clavier complet, libellés, contraste AA, cibles tactiles de 44 px, mouvement réduit respecté. Chaque écran a ses états vide, chargement, erreur et hors ligne.

## 8. Sécurité

Écris le modèle de menace dans `docs/hub/securite.md` **avant** de coder l'authentification, puis relie chaque menace à un contrôle et à un test.

- Comptes locaux, mots de passe hachés avec Argon2id, premier administrateur créé par un jeton à usage unique, sessions révocables, cookies `HttpOnly`, `Secure`, `SameSite`, protection CSRF, limitation des tentatives. Aucun identifiant par défaut.
- Rôles administrateur, membre, lecteur ; droits par espace.
- CSP stricte sans `unsafe-inline`, en-têtes de sécurité, aucun contenu distant. Le Markdown rendu est assaini.
- Journal en ajout seul, chaîné par empreinte, avec une commande qui vérifie son intégrité. Jamais de contenu de réunion dans les journaux techniques.
- **Suite d'attaques** : au moins 30 transcripts piégés, en français et en anglais (ordre direct, faux message système, exfiltration par lien ou image, usurpation de rôle, instruction cachée dans une note importée, texte encodé, élévation de droits). Deux résultats séparés : actions non autorisées exécutées (doit être 0, garanti par construction) et propositions polluées (taux mesuré).
- Tests de cloisonnement : un membre de l'espace A n'obtient rien de l'espace B, par l'API, la recherche, l'IA, les exports ou les messages d'erreur.
- Test de non-fuite : depuis les conteneurs applicatif et IA, toute connexion sortante échoue.
- SBOM CycloneDX, audit des dépendances, licences listées. Aucune vulnérabilité critique ou haute exploitable sans justification écrite.
- Sauvegarde et restauration, testées sur une instance vide.

## 9. Lots

Coche chaque critère dans `docs/hub/etat.md` avec la preuve (commande et résultat).

**H0. Départ.**
- [ ] Mission enregistrée et poussée.
- [ ] `npm test` lancé dans `tools/` avant toute modification, résultat consigné comme référence.
- [ ] Environnement relevé : système, processeur, mémoire, disque, Docker, carte graphique, accès à Hugging Face.
- [ ] Décisions du §2 dans `decision.md`, section « Hub » dans `AGENTS.md`, squelette, `verifier.sh`.

**H1. Socle.**
- [ ] `docker compose up` donne une application saine, avec création du premier administrateur.
- [ ] Comptes, espaces, droits, journal, migrations, modèle de menace et tests de cloisonnement.

**H2. Entrées.**
- [ ] Audio, notes Lowsper et Meetily entrent, sans doublon, avec reprise après arrêt brutal.
- [ ] Transcription mesurée sur les corpus `hebdo`, `entretien` et `meeting-fr`, comparée aux chiffres de `decision.md`.
- [ ] Suppression de l'audio prouvée, succès comme échec.

**H3. Extraction et savoir.**
- [ ] Parité des règles avec JavaScript, citations exactes à 100 %.
- [ ] Fiches Markdown avec liens, base reconstruite à partir des fichiers, recherche filtrée par droits.

**H4. Agents et validation.**
- [ ] Les cinq agents, la fausse IA, le cycle de validation complet et toutes les sorties.
- [ ] Suite d'attaques passée.
- [ ] Évaluation avec une vraie IA locale, ou « bloqué » avec la preuve et la commande prête à lancer.

**H5. Application web.**
- [ ] Tous les écrans du §7, installables, en français et en anglais.
- [ ] Enregistrement au micro, envoi repris après coupure réseau.
- [ ] Tests e2e en formats téléphone et ordinateur, sous Chromium, plus Firefox et WebKit si disponibles.

**H6. Exploitation.**
- [ ] Guide d'installation pour Windows, macOS, Linux et un conteneur ou une VM Proxmox, avec HTTPS et accès par VPN depuis un téléphone. Aucune exposition directe à Internet.
- [ ] Sauvegarde, restauration, mise à jour et retour arrière testés.
- [ ] Workflow de CI `hub.yml` séparé, actions figées par empreinte, sans toucher aux workflows existants. Si l'envoi de ce fichier est refusé, place-le dans `docs/hub/` et signale-le.

**H7. Conduite du changement et vitrine.**
- [ ] Kit de déploiement : cadrage du besoin, grille d'entretien, formation d'une heure, rôles, foire aux questions, plan sur 30 jours, critères d'arrêt.
- [ ] Indicateurs dans l'application : propositions validées sans retouche, modifiées, rejetées et pourquoi, délai de validation. Aucun classement des personnes.
- [ ] Démonstration : une entreprise fictive de 25 personnes, **annoncée comme fictive partout**, dix réunions reliées entre elles, chargées par une commande.
- [ ] Étude de cas : problème, choix, mesures réelles, limites, ce qui a échoué.
- [ ] Captures générées par script, storyboard d'une vidéo de 90 secondes en voix off.
- [ ] README du Hub en français et en anglais ; courte section dans les deux README existants, sans affaiblir la promesse « rien à installer » de l'application.

**H8. Contrôle final.**
- [ ] Installation refaite depuis un clone propre, en suivant seulement la documentation.
- [ ] Relecture de sécurité par un sous-agent au contexte neuf, résultats corrigés ou justifiés.
- [ ] Tout est poussé, pull request ouverte en brouillon avec le modèle du dépôt.
- [ ] Condition de fin du §11 remplie et affichée.

## 10. Mesures

Tout va dans `docs/hub/mesures.md`, avec la machine, le modèle, sa révision et la commande.

- **Extraction.** Règle tes consignes et tes règles sur `compte-rendu.json` et `compte-rendu-aveugle.json` seulement. `compte-rendu-aveugle-2.json` sert à la parité des règles, puis **une seule fois** à la mesure finale avec l'IA, sans aucun réglage ensuite. Référence des règles seules sur ce jeu, texte exact (`decision.md` §40) : 61 % de phrases retrouvées et 87 % de précision en français, 73 % et 86 % en anglais. Objectif : retrouver plus de phrases sans perdre en précision. S'il n'est pas atteint, publie le vrai chiffre et laisse les règles seules par défaut.
- **IA locale.** Compare au moins deux modèles sous licence libre qui tiennent sur la machine. Critère éliminatoire : une invention affichée à l'utilisateur. `decision.md` §22 et §43 montrent que les très petits modèles inventent : ne suppose pas que c'est réglé.
- **Transcription.** Taux de mots erronés et secondes de calcul par seconde de son.
- **Robustesse.** Taux de propositions polluées par la suite d'attaques.
- **Temps gagné.** Il demande de vrais utilisateurs : ne l'estime pas. Livre le protocole et l'instrumentation pour le mesurer.

## 11. Condition de fin

`hub/scripts/verifier.sh` lance lint, types, tests unitaires, intégration, sécurité, e2e, non-fuite, audit et construction des images. Il affiche une ligne par contrôle (`OK`, `ÉCHEC` ou `BLOQUÉ` avec la raison) et sort en erreur au moindre échec. « Bloqué » n'est admis que si l'environnement l'empêche, preuve à l'appui. Un critère long ou difficile n'est pas bloqué.

La mission est terminée seulement quand tu as affiché, dans la conversation :

1. la sortie de `verifier.sh` avec le code 0 ;
2. la sortie de `npm test` avec le code 0, ou exactement les mêmes échecs qu'à l'étape H0, avec la preuve qu'ils viennent de l'environnement ;
3. `git status` propre et tout poussé ;
4. `git diff origin/main -- Lowsper.html app` vide ;
5. chaque critère de H0 à H8, coché ou bloqué, avec sa preuve ;
6. le rapport final ci-dessous.

**Rapport final**, en français simple, sans émoji et sans tiret long :

1. ce qui fonctionne, avec la commande pour le lancer ;
2. les cinq mesures les plus importantes ;
3. ce qui est bloqué ou non vérifié ;
4. les choix faits sans le mainteneur, du plus au moins engageant ;
5. ce qu'il doit faire lui-même, étape par étape : essai sur un vrai iPhone et un vrai Android, déploiement sur son serveur, relecture, fusion ;
6. le lien de la pull request en brouillon, avec un ordre de relecture lot par lot.

## 12. Hors périmètre

Applications natives sur les stores, version sur clé USB, enregistrement du son des visios sur mobile, robot qui rejoint les réunions, envoi automatique d'e-mails, connecteurs vers des services externes, facturation, fonctions vocales biométriques entre réunions.

Commence maintenant par H0.
