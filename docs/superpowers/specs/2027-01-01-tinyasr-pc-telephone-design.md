# Moteur tinyasr sur PC et Lowsper sur téléphone : conception

État : validé, puis réalisé en une seule pull request à la demande du mainteneur. Ce qui a changé par rapport à ce texte :
pas de page d'essai jetable (la vraie page mesure la vitesse), page téléphone livrée sans attendre les critères du §4,
tinyasr en option sur PC et non par défaut. Résultats et limites : `decision.md` §78 et §79.

Repères : **[décidé]** vient du mainteneur, **[proposé]** est un choix de rédaction à corriger si besoin.

## 1. But

Transcrire une réunion entièrement sur l'appareil, sans serveur, sur un PC et sur un téléphone.
Whisper small est trop lourd pour cela : 252 Mo, 25 s de démarrage sur la machine de mesure, et un
calcul plus long que la parole. [tinyasr](https://github.com/dkaraush/tinyasr) pèse 32 Mo et calcule
plusieurs fois plus vite, avec moins d'erreurs sur nos corpus.

Usage visé sur téléphone **[décidé]** : une réunion en salle, appareil posé sur la table, sur Android
et sur iPhone. Réunions en français avec des mots anglais isolés.

## 2. Objectifs et limites

**Objectifs**
- tinyasr proposé dans Lowsper sur PC, puis par défaut si les critères du §4 sont remplis.
- Une page pour téléphone, installable, utilisable hors ligne après le premier chargement.
- Deux chemins sur téléphone **[décidé]** : micro direct avec l'écran allumé, ou import d'un
  enregistrement du dictaphone.

**Hors périmètre**
- Applications Android ou iPhone. Enregistrement écran verrouillé par la page.
- Son d'une visio sur téléphone.
- Réunions en anglais ou en langues mélangées avec tinyasr. Whisper reste là pour cela sur PC.
- Le Hub : aucun changement.

**Ce qui serait un échec, même si tout fonctionne**
- Un utilisateur actuel perd son modèle, ses réglages ou son moteur sans l'avoir demandé.
- Le son ou le texte quitte l'appareil.
- Une réunion d'une heure est perdue parce que le téléphone s'est verrouillé sans avertissement.

## 3. Ce que l'étude a mesuré (1er janvier 2027)

Machine : conteneur 4 cœurs, Xeon 2,80 GHz, Chromium. Corpus fictifs de `tools/test/corpus`, voix de
synthèse. Whisper retrouve les 41,0 % et 34,6 % de `decision.md` §39 sur l'hebdo. Sur l'entretien, il donne
51,4 % contre 49,4 % à l'époque : écart non expliqué, à rejouer avant toute comparaison (lot T2).

| Chaîne Lowsper complète, avec glossaire | Whisper small | tinyasr du 23 déc. | tinyasr du 1er janv. |
|---|---|---|---|
| Erreurs, participants, hebdo | 41,0 % | 21,7 % | 22,7 % |
| Erreurs, participants, hebdo en son de visio | 34,6 % | 24,4 % | 25,9 % |
| Erreurs, participants, entretien | 51,4 % | 39,5 % | 45,8 % |
| Répliques mal captées, hebdo / visio / entretien | 7/20, 6/20, 9/26 | 6/20, 6/20, 9/26 | 6/20, 6/20, 9/26 |
| Sigles et noms, hebdo / visio / entretien | 9/19, 10/19, 6/35 | 11/19, 9/19, 5/35 | 11/19, 9/19, 5/35 |

« 23 déc. » est le WebAssembly livré dans le dépôt de tinyasr. « 1er janv. » est compilé depuis la
source, révision `82df8aaa266baacd80f54f80459028dd24e55b31`.

Petite réunion de 55 s, moteur seul sur la machine : 10,9 s de calcul contre 73,0 s, et 4,5 % d'erreurs
contre 13,6 %. Pour cette ligne, tinyasr reçoit le son en continu et Whisper les blocs de Lowsper.

Vérifié aussi : ouverture en `file://` avec la politique de sécurité de `Lowsper.html`, aucune requête
réseau, 90 à 134 Mo de mémoire WebAssembly.

**Non vérifié** : vraies voix, téléphone réel, micro éloigné, réunion de plus de trois minutes, allemand,
mélange de langues. `decision.md` §72 montre que le bruit et la distance peuvent rendre faux jusqu'à deux
mots sur trois avec Whisper small. C'est le premier risque d'un téléphone posé sur une table.

## 4. Critères pour garder tinyasr

Les trois sujets sont **[décidés]**, les seuils sont **[proposés]**.

| Critère | Seuil | Aujourd'hui |
|---|---|---|
| Répliques perdues | 3/20 au plus sur hebdo et hebdo visio, 5/26 au plus sur entretien | Non rempli |
| Sigles et noms | Au moins autant que Whisper sur chaque corpus | Non rempli sur visio (9 contre 10) et entretien (5 contre 6) |
| Vitesse sur téléphone | 30 min de réunion traitées en moins de 30 min, distinction des voix comprise, sur le téléphone Android du mainteneur. Cible : moins de 15 min | Non mesuré |

- Les deux premiers critères décident du **moteur par défaut sur PC**.
- La **page pour téléphone** attend les trois **[décidé]** : elle n'a pas de Whisper de secours.
- tinyasr doit atteindre ces seuils **seul**. Le rattrapage par Whisper ne compte pas **[décidé]**.
- Une partie des répliques perdues tombe quand deux personnes parlent en même temps. Le banc donne donc
  aussi le compte sans ces passages, à titre d'information.
- Si un seuil n'est pas atteint après les pistes du §6, tinyasr reste une option sur PC, et le mainteneur
  décide avec les chiffres. On ne déplace pas un seuil en silence.

## 5. Approches

**Forme sur téléphone**

| Approche | Pour | Contre |
|---|---|---|
| **Page web installable [décidé]** | Un seul code, Android et iPhone, pas de magasin d'applications | Écran à garder allumé, hébergement de fichiers nécessaire |
| Applications natives | Enregistrement écran verrouillé, calcul sans doute plus rapide | Deux codes de plus, signature, publication |
| Fichier ouvert sur le téléphone | Même règle que le PC | Pas de façon fiable de l'ouvrir |

**Place de Whisper** : gardé en option **[décidé]**. Le retirer allégerait le code, mais ôterait le repli et
les autres langues.

**Branchement du moteur [proposé]** : un second moteur derrière l'interface actuelle de
`Lowsper.Transcriber`. Découpage, file, voix, assemblage et compte rendu restent communs. Donner à tinyasr
le son en continu a été essayé : pas moins de répliques perdues, et l'assemblage serait à refaire.

## 6. Le moteur sur PC

**Fichiers**
- Le WebAssembly de tinyasr (0,9 Mo), à une révision figée et avec empreinte vérifiée, est intégré à
  `app/engine` par `tools/build.mjs`. Variante rapide (« relaxed SIMD ») si le navigateur l'accepte,
  sinon variante simple.
- Le modèle `fr-de` est téléchargé depuis Hugging Face (`TelegramMessenger/TinyASR`), comme les autres :
  révision et empreinte dans `models.lock.json`. `connect-src` ne change pas.
- tinyasr lit Silero VAD sous une autre forme que le fichier déjà livré (noms de poids différents, lu dans
  `src/vad.rs`). On livre donc le sien en plus : 1,9 Mo compressé.
- Point de départ : la version du 23 décembre, meilleure sur nos corpus. Toute autre version passe par
  le même banc avant d'être adoptée.

**Fonctionnement**
- Le catalogue gagne un champ « moteur ». Absent, il vaut Whisper : les installations existantes restent
  lisibles sans migration.
- `transcribe(audio, langue, contexte, morceaux)` renvoie la même forme de résultat. Les mots horodatés
  sont regroupés en phrases sur la ponctuation de fin.
- Contexte : tinyasr retient au plus 32 expressions et les classe lui-même. Il accepte trois textes, de poids
  2,0, 1,3 et 1,0. Dans l'ordre : glossaire et noms de l'utilisateur, titre de la réunion, vocabulaires
  métier. Le texte de liaison prévu pour Whisper ne lui est pas donné.
- Il ignore les termes de moins de 3 caractères (« SI ») ou de plus de 2 chiffres (« 27001 »). Le recollage
  des sigles déjà présent dans Lowsper reste donc actif.
- Les reprises propres à Whisper (boucles, jetons) ne s'appliquent pas.
- Langue : tinyasr n'est proposé que pour le français. Si une autre langue est cochée, Lowsper le dit avant
  la réunion et propose d'utiliser ou d'installer Whisper. Il ne change jamais de moteur sans le dire.

**Pistes pour les répliques perdues, dans cet ordre, chacune mesurée seule**
1. Marge de silence autour des blocs et entre les prises de parole.
2. Passage où notre détection entend de la parole mais où aucun mot n'est revenu : le transcrire de
   nouveau, seul.
3. Seuils de détection de parole de tinyasr.
4. En bonus, si Whisper est déjà installé, lui confier seulement ces passages **[décidé]**. Jamais installé
   d'office, et la note dit quels passages il a repris.

**Passage par défaut**
- Nouvelle installation : tinyasr recommandé quand les critères du §4 sont remplis.
- Installation existante : rien ne change. Une ligne dans les réglages signale le nouveau moteur.

## 7. La page pour téléphone

Ce que voit l'utilisateur **[proposé]** :

```
+--------------------------+   +--------------------------+   +--------------------------+
| Lowsper                  |   | 00:12:41       En cours  |   | Réunion terminée         |
|                          |   |                          |   |                          |
| Rien ne quitte ce        |   | [niveau du micro]        |   | Décisions, actions,      |
| téléphone.               |   |                          |   | questions                |
|                          |   | On démarre mardi avec    |   |                          |
| [ Enregistrer ]          |   | la migration...          |   | Transcription            |
|   écran allumé           |   |                          |   | Voix 1 : ...             |
|                          |   | Gardez l'écran allumé.   |   | Voix 2 : ...             |
| [ Importer un son ]      |   | Branchez le téléphone.   |   |                          |
|   longue réunion         |   |                          |   | [ Partager ]             |
|                          |   | [ Terminer ]             |   | [ Enregistrer la note ]  |
| Sigles et noms           |   |                          |   |                          |
+--------------------------+   +--------------------------+   +--------------------------+
```

- **Page à part**, qui charge les scripts de `app/js` : moteur, analyse, découpage, import, voix,
  vocabulaires, assemblage, compte rendu. `Lowsper.html` et sa politique de sécurité ne changent pas.
- **File de transcription et import** sont aujourd'hui dans `app.js`, liés à l'écran du PC. Le lot T4
  commence par les en extraire, sans changement visible, dans une pull request à part.
- **Premier lancement** : taille totale annoncée et avancement. Au modèle (32 Mo) s'ajoutent les fichiers de la
  distinction des voix, environ 30 Mo avant compression. Ensuite, tout marche sans réseau. Le modèle est gardé dans le stockage du navigateur ; s'il l'efface, la page le dit et le
  télécharge de nouveau.
- **Enregistrer** : écran gardé allumé par la page. Si l'écran se verrouille ou si le micro est coupé, le
  temps perdu est affiché au retour et noté dans la transcription. Le texte déjà obtenu est conservé
  sur l'appareil et proposé à la réouverture.
- **Importer** : choix d'un fichier. Sur iPhone, il faut iOS 26 ou plus pour lire un long fichier au fil de
  l'eau ; avant, la limite est de 25 Mo et la page le dit. L'écran reste allumé pendant le calcul, avec le temps restant.
- **Voix** : toutes distinguées, sans « Vous », comme un fichier importé sur PC.
- **Résultat** : même note Markdown que le PC, à partager ou à enregistrer.
- **Textes** en français et en anglais, par le catalogue existant.

**Confidentialité**
- Le son reste en mémoire et n'est jamais écrit, ce qui vaut aussi pour l'import. Pour cette raison, le
  menu « Partager vers Lowsper » d'Android n'est pas repris : il obligerait à stocker le fichier.
- Les seules connexions sont l'hébergeur de la page et Hugging Face pour le modèle. Tous deux voient
  l'adresse IP, comme tout site. La page le dit.
- Une politique de sécurité propre à cette page interdit le reste. Le test de non-fuite est étendu : après
  installation, réseau coupé, un import complet doit réussir sans aucune requête.

**Hébergement [proposé]** : GitHub Pages, publié depuis `main` à chaque release, sans compte ni mesure
d'audience.

## 8. Règles du projet à changer

L'accord porte sur le téléphone seulement **[décidé]**. Une section « Téléphone » d'`AGENTS.md` précisera :
- la contrainte 2 (aucun serveur, `file://`) ne s'applique pas à cette page, servie en fichiers statiques ;
- les contraintes 1, 3, 5, 6, 7, 8 et 9 restent entières, l'hébergeur étant ajouté aux connexions permises ;
- la contrainte 4 devient : Chrome récent sur Android, Safari sur iPhone à partir d'iOS 26. L'iPhone est
  annoncé « non vérifié » tant qu'aucun essai réel n'a eu lieu **[décidé : essai sur Android seulement]**.

`decision.md` reçoit une section qui complète les §1, §4 et §5. Apache 2.0 (tinyasr) et CC BY 3.0
(données YODAS d'entraînement) sont cités dans `THIRD_PARTY_LICENSES.txt` et les README.

## 9. Lots

Un lot, une branche, une pull request. Le suivant attend la validation du précédent.

| Lot | Contenu | Ce qui le termine |
|---|---|---|
| T1. Essai sur téléphone | Page jetable : vitesse sur 30 min de son fictif, distinction des voix, micro, écran allumé, rapport à copier | Chiffres relevés sur le téléphone Android du mainteneur ; décision sur la suite du téléphone |
| T2. Moteur sur PC, en option | §6 sans le passage par défaut | Tests existants verts avec les deux moteurs, non-fuite verte, mesures avant et après |
| T3. Qualité et défaut | Pistes du §6, comparaison avec Whisper sur chaque corpus | Critères atteints et tinyasr recommandé, ou chiffres remis au mainteneur |
| T4. Page pour téléphone | §7 et §8 | Parcours automatiques verts, puis une vraie réunion en salle par chemin |

T1 vient d'abord, car c'est le moins cher et le seul à pouvoir annuler T4. Le mainteneur y juge aussi la
lisibilité d'une minute de vraie voix, téléphone sur la table ; ce son reste sur son téléphone. C'est un
avis, pas un seuil chiffré : « utilisable » ou « pas utilisable » avec ses mots.
T2 et T3 gardent leur intérêt même si T1 échoue. T4 attend T1 **et** T3.

## 10. Laissé au réalisateur

- Noms des fichiers, découpage du code, stockage exact du modèle sur téléphone.
- Calcul sur un ou plusieurs fils sur téléphone. Un seul d'abord, plusieurs si la vitesse l'exige.
- Largeur de recherche de tinyasr (1 ou 4), choisie par mesure.
- Détail visuel de la page, dans l'identité actuelle de Lowsper.
