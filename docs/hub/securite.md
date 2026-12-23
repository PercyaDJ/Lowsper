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
| M2 | Mot de passe deviné ou volé | Argon2id, 12 caractères au moins, par quart d'heure cinq échecs par compte et par adresse, trente par compte toutes adresses confondues ; compte inexistant : même réponse, même calcul (la durée elle-même n'est pas mesurée) | `securite/test_comptes.py` |
| M3 | Session volée ou rejouée | Cookie `__Host-`, `HttpOnly`, `Secure`, `SameSite=Strict` ; seule l'empreinte de la session est en base ; révocation immédiate, expiration | `securite/test_comptes.py` |
| M4 | Requête forgée depuis un autre site (CSRF) | `SameSite=Strict`, jeton CSRF exigé pour toute écriture, contrôle de l'en-tête `Origin` | `securite/test_comptes.py` |
| M5 | Lecture d'un autre espace (IDOR) | Une seule couche d'accès (`acces/`), qui reçoit l'identité et refuse avant de lire ; même réponse « introuvable » que l'objet existe ou non | `securite/test_cloisonnement.py` |
| M6 | Fuite par la recherche ou par le contexte donné à l'IA | Un index plein texte par espace : la recherche n'ouvre que les index autorisés. Le travailleur agit avec une identité limitée à un seul espace | `securite/test_cloisonnement.py` |
| M7 | Instruction cachée dans une réunion (injection) | Les agents n'ont aucun outil et rendent une structure validée ; citation vérifiée par du code ; aucune exécution sans décision d'une personne, imposée aussi par la base | `securite/test_attaques.py` |
| M8 | Sortie de données par un lien ou une image dans une fiche | CSP stricte, aucun contenu distant, Markdown rendu sans HTML, liens limités et jamais chargés automatiquement ; réseau interne sans Internet | `securite/test_attaques.py`, `e2e/`, `scripts/non-fuite.sh` |
| M9 | Contenu actif dans l'interface (XSS) | CSP sans `unsafe-inline`, texte posé par `textContent` seulement | `securite/test_entetes.py`, `e2e/` |
| M10 | Audio hostile (décodeur) | ffmpeg réduit à sept formats, compilé sans réseau, lancé dans un sous-processus borné en temps, mémoire et taille ; conteneur non root, en lecture seule | `integration/test_audio.py` |
| M11 | Base Meetily hostile, ou contenant des clés d'API | Ouverture en lecture seule, liste blanche de tables par l'autorisateur SQLite, schéma contrôlé, copie supprimée après import | `integration/test_meetily.py` |
| M12 | Son conservé trop longtemps | Supprimé dès la transcription, au plus tard après le délai réglé, échec compris ; la purge passe avant tout autre entretien | `integration/test_audio.py`, `integration/test_robustesse.py` |
| M13 | Journal modifié après coup | Ajout seul (déclencheurs), chaînage par empreinte, commande de vérification | `unitaires/test_journal.py` |
| M14 | Contenu de réunion dans les journaux techniques | Les journaux ne reçoivent que des identifiants, des codes et des compteurs, jamais le message d'une exception | `securite/test_attaques.py`, `integration/test_robustesse.py` |
| M15 | Envoi vers une IA en ligne par erreur de réglage | Adresse hors réseau privé refusée, sauf réglage explicite, avec bandeau permanent | `securite/test_ia_locale.py` |
| M16 | Écriture hors du dossier prévu (traversée de chemin) | Noms de fichiers construits par le code, chemin résolu puis comparé à la racine, liens symboliques refusés | `unitaires/test_fiches.py` |
| M17 | Dépendance, image ou modèle altéré | Versions et empreintes figées, SBOM, audit, modèles vérifiés par SHA-256 | `scripts/verifier.sh`, `.github/workflows/hub.yml` |
| M18 | Saturation (fichiers énormes, requêtes en rafale) | Taille et durée maximales, morceaux bornés, limites de mémoire des conteneurs, deux calculs de mot de passe à la fois au plus | `integration/test_envois.py`, `integration/test_robustesse.py` |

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
- **Le disque n'est pas chiffré par le Hub.** Chiffrez le volume du serveur (LUKS, BitLocker, ZFS).
- **Une proposition peut être polluée par une réunion piégée.** Une phrase malveillante prononcée
  comme une vraie décision ressemble à une vraie décision. Le Hub garantit qu'elle est citée,
  signalée quand elle ressemble à une instruction, et jamais exécutée sans une personne. Le taux
  est dans [mesures.md](mesures.md).
- **L'administrateur de l'instance peut s'ajouter à un espace.** C'est journalisé, pas empêché.
- **Aucun audit externe** n'a été fait.

## Signaler une faille

Même procédure que Lowsper : signalement privé GitHub, voir [SECURITY.md](../../SECURITY.md).
