# État de la mission Lowsper Hub

Mémoire de travail, tenue à jour à chaque étape. La mission est dans [mission.md](mission.md).

**Lot en cours** : mise à plat (decision.md §74 et suivantes). Les lots précédents sont fusionnés : pull requests 48 à 53.
**Prochaine action** : essayer le Hub sur de vraies réunions, avec un vrai téléphone. C'est ce qui manque le plus.

## Environnement relevé (H0, 23 décembre 2026)

| Élément | Valeur |
|---|---|
| Système | Linux 6.18.44, machine virtuelle éphémère |
| Processeur | Intel Xeon à 2,10 GHz, 4 cœurs virtuels |
| Mémoire | 15 Go, sans échange |
| Disque | environ 60 Go disponibles au départ |
| Carte graphique | aucune |
| Docker | 29.10.1, Compose 5.8.1, buildx 0.39.1 (démon lancé dans la session) |
| Réseau | Hugging Face, Docker Hub, PyPI, Debian, ffmpeg.org : accessibles. Dépôt public de Meetily : lecture Git |
| Outils | Python 3.12, uv 0.11, Node.js 22, ffmpeg, Playwright 1.63 avec Chromium |

**Référence `npm test`** (avant toute modification) : sans variable, échec au test `test:csp`,
`Executable doesn't exist at /opt/pw-browsers/chromium_headless_shell-1194` (la machine a une autre
révision de Chromium). Avec `CHROMIUM_PATH=/opt/pw-browsers/chromium`, comme le prévoit
`AGENTS.md` : **code 0**.

## Lots

### H0. Départ
- [x] Mission enregistrée et poussée. Preuve : `docs/hub/mission.md`, extrait de la transcription.
- [x] `npm test` de référence : ci-dessus.
- [x] Environnement relevé : ci-dessus.
- [x] Décisions du §2 dans `decision.md` (§60), section « Hub » dans `AGENTS.md`, squelette, `verifier.sh`.

### H1. Socle
- [x] `docker compose up` donne une application saine, avec création du premier administrateur.
  Preuve : `scripts/verifier.sh conteneurs` (HTTPS, jeton à usage unique, ni root ni écriture dans l'image).
- [x] Comptes, espaces, droits, journal, migrations, modèle de menace et cloisonnement.
  Preuve : `securite.md`, `tests/securite/`, `tests/unitaires/test_journal.py`.

### H2. Entrées
- [x] Son, notes Lowsper et Meetily, sans doublon, avec reprise après arrêt brutal.
  Preuve : `tests/integration/` (`test_audio`, `test_robustesse`, `test_meetily`, `test_notes_surveillees`).
  La base Meetily des tests est reconstruite d'après son schéma public, pas exportée de Meetily : *non vérifié* sur une vraie.
- [x] Transcription mesurée et comparée à `decision.md`. Preuve : [mesures.md](mesures.md#transcription).
- [x] Suppression du son prouvée, succès comme échec. Preuve : `test_audio.py` ; dossier vide constaté sur de vrais conteneurs.

### H3. Savoir
- [x] Parité des règles avec JavaScript, citations exactes à 100 %.
  Preuve : test de parité (tous les corpus, sur le jeu neuf : 61 % des phrases retrouvées en français, 73 % en anglais, comme en JavaScript) et contrôle de sous-chaîne.
- [x] Fiches Markdown liées, base reconstruite, recherche filtrée par droits. Preuve : `test_savoir.py`, `test_cloisonnement.py`.

### H4. Agents
- [x] Les agents, la fausse IA, le cycle de validation et toutes les sorties. Preuve : `test_parcours.py`, `test_validation.py`.
- [x] Suite d'attaques : 36 connues et 24 jamais utilisées pour régler, 0 action non autorisée. Preuve : `test_attaques.py`, [mesures.md](mesures.md#réunions-piégées).
- [x] Évaluation avec de vraies IA locales, trois modèles sous Apache 2.0. Preuve : [mesures.md](mesures.md).

### H5. Application
- [x] Tous les écrans du §7, installables, en français et en anglais. Preuve : parcours `ordinateur.mjs` (anglais) et `telephone.mjs` (français).
- [x] Enregistrement au micro, envoi repris après coupure. Preuve : `telephone.mjs`, `incidents.mjs` (micro factice de Chromium).
- [x] Formats téléphone et ordinateur, Chromium, Firefox et WebKit. Preuve : `scripts/verifier.sh e2e navigateurs`.
  Vrai iPhone et vrai Android : *non vérifié*.

### H6. Exploitation
- [x] Guide d'installation, HTTPS, VPN, aucune exposition à Internet. Preuve : [installation.md](installation.md). Linux *testé* ; Windows, macOS et Proxmox *non vérifiés*, et écrits comme tels.
- [x] Sauvegarde, restauration, mise à jour, retour arrière. Preuve : `scripts/essai-conteneurs.sh`, y compris après un changement de format de la base.
- [x] Workflow `hub.yml` séparé, actions figées par empreinte, workflows existants inchangés.
  Preuve : pull request 48, contrôles verts sur Linux amd64 et arm64.

### H7. Adoption
- [x] Kit de déploiement. Preuve : [conduite-du-changement.md](conduite-du-changement.md).
- [x] Indicateurs, sans classement des personnes. Preuve : écran Administration, tests d'intégration.
- [x] Démonstration fictive de 25 personnes et dix réunions, en une commande : `lowsper-hub demo`.
- [x] Étude de cas : [etude-de-cas.md](etude-de-cas.md).
- [x] Captures par script (`scripts/captures.mjs`), [storyboard](storyboard.md) de 90 secondes.
- [x] README du Hub en deux langues, section courte dans les deux README du dépôt.

### H8. Fin
- [x] Installation refaite depuis un clone propre, en suivant la documentation. Elle a révélé un dossier mal
  attribué quand l'identifiant n'est pas 1000 : la page a été corrigée.
- [x] Relecture de sécurité par un agent au contexte neuf : 16 constats, puis 10 sur les corrections. Tous corrigés ou écrits dans les limites de [securite.md](securite.md).
- [x] Tout est poussé, pull request ouverte en brouillon : https://github.com/PercyaDJ/Lowsper/pull/48
- [x] Condition de fin du §11 affichée dans la conversation, avec le rapport final.

### Après la mission : qui parle
- [x] Voix d'une réunion séparées, nommées par une personne, jamais gardées. Preuve : `tests/integration/test_voix.py`,
  mesures dans [mesures.md](mesures.md). Sur de vraies voix : *non vérifié*.
- [x] Écho du micro rangé sous un autre intervenant. Mesuré sur un seul enregistrement de synthèse.
- [x] Pièges : essai de quinze règles de plus, sans effet sur un jeu neuf, retirées.

### Juste après, puis dans la durée
- [x] Relecture en une page, oublis, corrections, retraits, exports. Preuve : `tests/integration/test_relecture.py`,
  `tests/e2e/relecture.mjs`.
- [x] Liens entre réunions, « Aujourd'hui », préparation. Preuve : `tests/unitaires/test_liens.py`. Justesse sur de
  vraies réunions : *non vérifié*.
- [x] Mesure en aveugle sur seize réunions suivies : les rappels automatiques ne trouvent presque rien. Ajout de
  « En a-t-on reparlé ? ». Preuve : [mesures.md](mesures.md#passages-oubliés-et-liens-entre-réunions).
- [x] Troisième relecture à charge, dix constats corrigés. Preuve : `tests/integration/test_suivi_des_fiches.py`.
- [x] IA à la demande, mémoire rendue. Preuve : [mesures.md](mesures.md).

### Depuis un téléphone
- [x] Partager un son depuis Android, attente hors ligne. Preuve : `tests/e2e/partage.mjs`. Vrai téléphone : *non vérifié*.
- [x] Modèle `turbo` au choix, bruit réduit, son faible remonté, micro muet signalé. Mesuré, voix de synthèse.
- [x] Passages parlés sans texte relus une fois (decision.md §73).

### Mise à plat
- [x] Langue parlée mieux repérée, sans IA : 43 éléments sur 111 au lieu de 35, sur des réunions jamais lues. Preuve :
  [mesures.md](mesures.md#repérage-dans-la-langue-parlée-sans-ia).
- [x] Relecture à neuf de la page (decision.md §75) et relecture hostile du partage et du son (decision.md §76).

## À décider par le mainteneur

1. **Publier la version 4.11.0 de la page.** Le Hub ne fait pas partie du paquet et ne change pas ce numéro.
2. **Publier les images.** Le workflow `hub-images.yml` est prêt, jamais lancé. Publier oblige à proposer le code
   source des composants LGPL et GPL : voir [installation.md](installation.md).
3. **Règles du pilote** : qui valide, quelles réunions, critères d'arrêt (modèle prêt dans le kit).
4. **Allumer l'IA pour l'extraction.** Éteinte, parce que l'objectif fixé n'est atteint qu'en français. Sur le jeu
   neuf elle y fait passer les phrases retrouvées de 61 à 85 %, sans perte de précision. En contrepartie, plus
   de pièges entrent dans la file. Réglage : `HUB_IA_AGENTS=repondeur,extracteur`.
5. **Limite de connexion par adresse** : trente échecs bloquent tout un réseau pendant un quart d'heure. Assumé, réglable dans le code.
6. **Une adresse de calendrier privée** pour voir les échéances dans son agenda. Utile pour revenir au Hub, mais
   des titres d'action sortiraient du serveur vers l'agenda. Pas fait.
7. **Valider les fiches de personnes et les synthèses.** Cela ajoute des clics pour peu de risque. Gardé tel quel : la
   règle « l'humain décide » est dans `AGENTS.md`.

## Blocages

Aucun. Ce qui demande un vrai téléphone, un autre système ou de vrais utilisateurs est marqué *non vérifié*.
