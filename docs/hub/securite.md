# Sécurité de Lowsper Hub

Ce modèle de menace a été écrit avant le code d'authentification (lot H1), puis tenu à jour. Il ne
concerne que `hub/`. La page `Lowsper.html` garde le sien dans [SECURITY.md](../../SECURITY.md).

Analogie : le Hub est une salle des coffres. Les réunions entrent par un guichet, des assistants
préparent des dossiers dans une antichambre, et seul un responsable identifié peut ranger un
dossier dans le coffre. Les assistants n'ont ni clé, ni téléphone.

## Ce qui est protégé

| Bien | Pourquoi il compte |
|---|---|
| Son des réunions | Voix, propos tenus en confiance : le plus sensible, donc le plus bref |
| Transcripts, propositions, fiches | Décisions, noms, chiffres |
| Empreintes de voix | Donnée biométrique : calculées en mémoire, jamais écrites ni comparées entre réunions (`integration/test_voix.py`) |
| Comptes, sessions, jetons | Ouvrent tout le reste |
| Journal | Preuve de qui a validé quoi |

## Qui pourrait attaquer

| Profil | Moyens supposés |
|---|---|
| Visiteur du réseau | Atteint la façade HTTPS, sans compte |
| Membre curieux | Compte valide, veut lire un espace qui n'est pas le sien |
| Participant malveillant | Parle dans une réunion, ou dépose une note piégée pour manipuler l'IA |
| Fichier hostile | Audio ou base SQLite fabriqués pour faire planter ou détourner un décodeur |
| Dépendance compromise | Bibliothèque, image ou modèle modifié en amont |

**Hors de portée du Hub** : l'administrateur du serveur (il lit le disque), un poste ou un téléphone
déjà compromis, une réunion enregistrée sans l'accord des participants.

## Menaces, contrôles, preuves

Chaque ligne relie une menace à un contrôle et au test qui le vérifie. Les tests sont dans
`hub/tests/`.

| N° | Menace | Contrôle | Test |
|---|---|---|---|
| M1 | Prise de contrôle à l'installation (identifiant par défaut) | Aucun compte par défaut. Premier administrateur créé avec un jeton à usage unique, affiché seulement par une commande lancée sur le serveur | `securite/test_comptes.py` |
| M2 | Mot de passe deviné ou volé | Argon2id, 12 caractères au moins, par quart d'heure cinq échecs par compte et par adresse, trente par compte toutes adresses confondues, trente par adresse tous comptes confondus (réseau /64 en IPv6) ; un nouveau mot de passe ferme les sessions et révoque les jetons d'API ; compte inexistant : même réponse, même calcul (la durée elle-même n'est pas mesurée) | `securite/test_comptes.py`, `securite/test_limites.py` |
| M3 | Session volée ou rejouée | Cookie `__Host-`, `HttpOnly`, `Secure`, `SameSite=Strict` ; seule l'empreinte de la session est en base ; révocation immédiate, expiration ; jetons d'API révoqués avec le droit qui les portait, tous visibles de l'administrateur | `securite/test_comptes.py`, `securite/test_limites.py` |
| M4 | Requête forgée depuis un autre site (CSRF) | `SameSite=Strict`, jeton CSRF exigé pour toute écriture, contrôle de l'en-tête `Origin` | `securite/test_comptes.py` |
| M5 | Lecture d'un autre espace (IDOR) | Une seule couche d'accès (`acces/`), qui reçoit l'identité et refuse avant de lire ; même réponse « introuvable » que l'objet existe ou non | `securite/test_cloisonnement.py` |
| M6 | Fuite par la recherche ou par le contexte donné à l'IA | Un index plein texte par espace : la recherche n'ouvre que les index autorisés. Le travailleur agit avec une identité limitée à un seul espace | `securite/test_cloisonnement.py` |
| M7 | Instruction cachée dans une réunion (injection) | Les agents n'ont aucun outil et rendent une structure validée ; citation vérifiée par du code ; aucune exécution sans décision d'une personne, imposée aussi par la base | `securite/test_attaques.py` |
| M8 | Sortie de données par un lien ou une image dans une fiche | CSP stricte, aucun contenu distant, Markdown rendu sans HTML, liens limités et jamais chargés automatiquement ; adresses et liens désactivés dans les textes recopiés ; tableau CSV sans formule ; réseau interne sans Internet | `securite/test_attaques.py`, `securite/test_limites.py`, `e2e/`, `scripts/non-fuite.sh` |
| M9 | Contenu actif dans l'interface (XSS) | CSP sans `unsafe-inline`, texte posé par `textContent` seulement | `securite/test_entetes.py`, `e2e/` |
| M10 | Audio hostile (décodeur) | ffmpeg réduit à sept formats, compilé sans réseau, lancé dans un sous-processus borné en temps, mémoire et taille ; conteneur non root, en lecture seule | `integration/test_audio.py` |
| M11 | Base Meetily hostile, ou contenant des clés d'API | Ouverture en lecture seule, liste blanche de tables par l'autorisateur SQLite, schéma contrôlé, nombre de répliques, taille et durée de lecture bornés, copie supprimée après import | `integration/test_meetily.py`, `securite/test_limites.py` |
| M12 | Son conservé trop longtemps | Supprimé dès la transcription, au plus tard après le délai réglé, échec compris ; la purge a son propre fil d'exécution, qu'aucun fichier hostile ne retarde ; le nom du fichier déposé s'efface avec la tâche | `integration/test_audio.py`, `integration/test_robustesse.py` |
| M13 | Journal modifié après coup | Ajout seul (déclencheurs), chaînage par empreinte, lignes retirées à la fin détectées, commande de vérification | `unitaires/test_journal.py` |
| M14 | Contenu de réunion dans les journaux techniques | Les journaux ne reçoivent que des identifiants, des codes et des compteurs, jamais le message d'une exception | `securite/test_attaques.py`, `integration/test_robustesse.py` |
| M15 | Envoi vers une IA en ligne par erreur de réglage | Adresse hors d'une liste fermée de réseaux privés refusée, sauf réglage explicite, avec bandeau permanent ; la connexion va à l'adresse contrôlée, sans nouvelle question au DNS | `securite/test_ia_locale.py`, `securite/test_limites.py` |
| M16 | Écriture hors du dossier prévu (traversée de chemin) | Noms de fichiers construits par le code, chemin résolu puis comparé à la racine, liens symboliques refusés | `unitaires/test_fiches.py` |
| M17 | Dépendance, image ou modèle altéré | Versions et empreintes figées, SBOM, audit, modèles vérifiés par SHA-256 | `scripts/verifier.sh`, `.github/workflows/hub.yml` |
| M18 | Saturation (fichiers énormes, requêtes en rafale) | Taille et durée maximales, morceaux bornés, limites de mémoire des conteneurs, corps JSON limité à 64 Ko avant toute lecture (512 Ko pour un compte rendu corrigé), 10 Go d'envois par personne et 1 Go toujours libre, deux calculs de mot de passe et une question à l'IA à la fois, expressions régulières en temps linéaire | `integration/test_envois.py`, `integration/test_robustesse.py`, `securite/test_limites.py` |
| M19 | Sauvegarde modifiée avant sa restauration | Structure de la base comparée à celle du Hub (tables, déclencheurs), chaîne du journal relue, sessions et jetons d'activation effacés, taille décompressée bornée, retour à l'état précédent en cas d'échec | `securite/test_limites.py`, `integration/test_savoir.py` |

## Failles examinées

État au 23 décembre 2026, relevé par `scripts/audit.sh`. Aucune faille critique. Paquets Python :
aucune faille connue. L'audit échoue dès qu'une faille haute reçoit un correctif, sauf ligne datée
dans `hub/.trivyignore`.

**Avec correctif, en attente d'une image officielle de Caddy recompilée** (sept failles hautes de
déni de service ou de client, dans les bibliothèques Go du binaire). Les dérogations expirent le
28 février 2027.

| Faille | Pourquoi elle ne menace pas la façade |
|---|---|
| CVE-2026-116591 | Décompression zstd : la façade compresse, elle ne décompresse rien de reçu |
| CVE-2026-78661 | Analyse de HTML : aucune |
| CVE-2026-97044 | Noms d'hôte Unicode : le seul hôte appelé est fixe |
| CVE-2026-97048 | En-têtes à rallonge : **atteignable**, donc en-têtes limités à 32 Ko, mémoire du conteneur bornée, redémarrage automatique |
| CVE-2026-97049 | Formulaires en plusieurs parties : transmis sans être analysés |
| CVE-2026-97050 | Décodage JSON : administration éteinte, aucun JSON reçu n'est décodé |
| CVE-2026-97053 | Client passant par un proxy HTTPS : aucun |

**Sans correctif publié.** L'audit les affiche à chaque passage.

| Composant | Pourquoi nous acceptons d'attendre |
|---|---|
| SQLite (CVE-2026-119374, CVE-2026-154740) | Exigent une base au contenu fabriqué. La restauration refait l'index au lieu de reprendre celui de l'archive ; la base Meetily est lue sous liste blanche |
| SQLite (quatre autres) | Outil en ligne de commande, extension « session » ou requête SQL libre : rien de tout cela n'est accessible |
| Outils système de Debian (util-linux, dpkg, libacl, ncurses, perl, systemd) | Aucun n'est appelé ; conteneur non root, en lecture seule, sans privilège |
| glibc (CVE-2026-146838) | Ne concerne qu'une langue du système que le Hub n'utilise pas |
| go-jose (CVE-2026-116587) | La façade ne lit aucune clé venue de l'extérieur |

Ces analyses viennent de la lecture des avis et du code, pas d'une tentative d'exploitation.

## Limites assumées

- **Le chaînage du journal détecte une modification, pas une réécriture complète.** Quelqu'un qui
  contrôle le serveur peut recalculer toute la chaîne. Parade : noter ailleurs l'empreinte de tête
  donnée par `lowsper-hub verifier-journal`, et la comparer plus tard avec `--tete`.
- **Une sauvegarde n'est pas signée.** La restauration refuse une structure modifiée, pas des données
  modifiées avec soin (un rôle, un mot de passe). Gardez l'archive en lieu sûr, chiffrée, et notez
  son empreinte (`sha256sum`) ailleurs.
- **Derrière une adresse partagée, trente échecs bloquent la connexion de tous pendant un quart
  d'heure** (même box, même sortie de VPN). Les sessions ouvertes continuent. C'est le prix d'une
  protection contre l'essai d'un même mot de passe sur beaucoup de comptes.
- **Une rafale venue de nombreuses adresses** peut encore ralentir l'écran de connexion. Le Hub est
  prévu pour un réseau local ou un VPN, pas pour Internet.
- **Avec un Docker plus ancien que la version 28**, les conteneurs peuvent joindre les services de la
  machine qui les héberge. Aucune sortie vers Internet pour autant ; `scripts/non-fuite.sh` le signale.
- **Le disque n'est pas chiffré par le Hub.** Chiffrez le volume du serveur (LUKS, BitLocker, ZFS).
- **Une proposition peut être polluée par une réunion piégée.** Une phrase malveillante prononcée
  comme une vraie décision ressemble à une vraie décision. Le Hub garantit qu'elle est citée,
  signalée quand elle ressemble à une instruction, et jamais exécutée sans une personne. Le taux
  est dans [mesures.md](mesures.md).
- **L'administrateur de l'instance peut s'ajouter à un espace.** C'est journalisé, pas empêché.
- **Aucun audit externe** n'a été fait. Une relecture de sécurité par un agent sans contexte a trouvé
  seize défauts avant la première version, puis une seconde, sur les corrections elles-mêmes, dix
  autres : tous corrigés, ou décrits ci-dessus.

## Signaler une faille

Même procédure que Lowsper : signalement privé GitHub, voir [SECURITY.md](../../SECURITY.md).
