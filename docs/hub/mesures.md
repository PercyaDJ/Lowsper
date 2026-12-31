# Ce qui a été mesuré

Un chiffre de cette page a été obtenu sur la machine décrite ci-dessous, avec la commande donnée.
Ce qui n'a pas été mesuré est listé à la fin, sans estimation.

**À retenir.** Les règles, sans IA générative, retrouvent plus de neuf phrases importantes sur dix sur
un jeu qui a servi à les régler, six à sept sur dix sur un jeu neuf, et quatre sur dix dans une conversation
très orale : les deux derniers chiffres comptent. L'IA locale aide à répondre aux questions. Pour extraire, elle retrouve bien
plus de phrases sur le jeu neuf, mais perd en précision en anglais et laisse entrer plus de pièges.

## Machine et modèles

Machine virtuelle : 4 cœurs Intel Xeon à 2,10 GHz, 15 Go de mémoire, aucune carte graphique,
Linux 6.18, Docker 29.10. 23 décembre 2026. D'autres travaux tournaient en même temps : les durées
sont des ordres de grandeur, plutôt pessimistes. Les taux n'en dépendent pas.

| Modèle | Dépôt et révision | Licence |
|---|---|---|
| Whisper small, int8 | `Systran/faster-whisper-small` `536b0662` | MIT |
| Whisper base, int8 | `Systran/faster-whisper-base` `ebe41f70` | MIT |
| Gemma 4 E4B, Q4_K_M | `unsloth/gemma-4-E4B-it-GGUF` `bfc15c38` | Apache 2.0 |
| Qwen 3.5 4B, Q4_K_M | `unsloth/Qwen3.5-4B-GGUF` `e87f1764` | Apache 2.0 |
| Ministral 3 3B, Q4_K_M | `mistralai/Ministral-3-3B-Instruct-2512-GGUF` `eb599d40` | Apache 2.0 |

Révisions et empreintes complètes : `hub/lowsper_hub/modeles.lock.json`. IA servie par Ollama 0.40,
température 0, contexte de 8192 jetons, port ouvert sur la machine seulement pour ces mesures. Tous les corpus sont synthétiques : de vraies réunions seront plus difficiles.

## Transcription

`python tests/evals/eval_transcription.py`. Le taux est la part de mots faux, le coût est en secondes de
calcul par seconde de son. « Lowsper » : chiffres de `decision.md` pour la page, sur les mêmes sons.

| Son | small, 4 cœurs | small, 1 cœur | base, 4 cœurs | Lowsper, small |
|---|---|---|---|---|
| Réunion courte | 15,9 %, 0,22 s | 15,9 %, 0,26 s | 20,5 %, 0,15 s | 17 % |
| La même, noms fournis | 11,4 %, 0,22 s | 11,4 %, 0,30 s | 18,9 %, 0,13 s | 11 % |
| Hebdo, participants, son propre | 39,0 %, 0,52 s | 46,2 %, 0,74 s | 39,5 %, 0,27 s | 41,0 % |
| Hebdo, participants, son de visio | 27,2 %, 0,48 s | 35,3 %, 0,44 s | 41,0 %, 0,29 s | 34,6 % |
| Hebdo, micro | 3,1 %, 0,02 s | 3,1 %, 0,04 s | 6,2 %, 0,01 s | |
| Entretien, participants, son de visio | 41,5 %, 0,16 s | 47,8 %, 0,29 s | 47,8 %, 0,12 s | 49,4 % |
| Entretien, micro | 9,6 %, 0,05 s | 8,7 %, 0,08 s | 11,5 %, 0,03 s | |
| Entretien, micro avec écho | 157,7 %, 0,14 s | 131,7 %, 0,20 s | 224,0 %, 0,13 s | |

- La première colonne a été remesurée le 24 décembre, Whisper datant désormais chaque mot : mieux sur deux
  sons, moins bien sur trois, sans changement sur les autres. Les autres colonnes datent d'avant.
- Une heure de participants demande donc de 10 à 31 minutes de calcul avec `small` sur 4 cœurs, plus la séparation des voix.
- **Le micro qui reprend le son des haut-parleurs donne plus d'erreurs que de mots justes.** Whisper
  transcrit aussi les autres. Le Hub sépare maintenant ces voix : voir « Qui parle ».
- Le résultat change avec le nombre de cœurs. La cause n'a pas été cherchée.

### `turbo`, et un son difficile

*Mesuré* le 25 décembre 2026 : `eval_transcription.py`, 2 cœurs d'un Ryzen 7 5825U, conteneur limité à 2 Go.

| Son | small | turbo |
|---|---|---|
| Réunion courte | 16,7 %, 0,34 s | 12,9 %, 0,85 s |
| La même, noms fournis | 11,4 %, 0,32 s | 8,3 %, 0,87 s |
| Hebdo, participants, son propre | 32,3 %, 0,59 s | 24,7 %, 0,87 s |
| Hebdo, participants, son de visio | 35,1 %, 0,65 s | 27,4 %, 1,10 s |
| Hebdo, micro | 3,1 %, 0,04 s | 0,0 %, 0,14 s |
| Entretien, participants, son de visio | 40,3 %, 0,26 s | 34,4 %, 0,79 s |
| Entretien, micro | 5,8 %, 0,09 s | 4,8 %, 0,39 s |
| Entretien, micro avec écho | 160,6 %, 0,29 s | 140,4 %, 0,92 s |

Pic de mémoire : 1,53 Go avec `small`, 1,80 Go avec `turbo`. Avec la séparation des voix, sur l'hebdo : 1,70 Go.

**Réduction du bruit par le navigateur.** « Réunion courte » abîmée par calcul, captée par Chrome comme le fait le
Hub (gain automatique, Opus à 48 kbit/s), puis lue par sherpa-onnx, qui n'est pas le moteur du Hub : seuls les
écarts comptent. Un seul son de 132 mots : quelques points d'écart ne prouvent rien.

| Son capté | small, sans | small, avec | turbo, sans | turbo, avec |
|---|---|---|---|---|
| Propre | 17,4 % | 17,4 % | 9,1 % | 9,1 % |
| Pièce qui résonne | 40,2 % | 34,1 % | 23,5 % | 24,2 % |
| Bruit de ventilation, 5 dB sous la voix | 62,9 % | 61,4 % | 51,5 % | 29,5 % |
| Loin : résonance, bruit à 10 dB, 30 dB plus faible | 65,2 % | 63,6 % | 42,4 % | 40,9 % |

**Son presque muet** (50 dB plus faible, `small`, moteur du Hub) : remonté avant la lecture, il passe de 47,1 à
6,7 % sur « Entretien, micro », de 19,7 à 18,2 % sur « Réunion courte ». À 35 dB de moins, aucun gain. Du bruit seul,
remonté de la même façon, n'est jamais pris pour de la parole (neuf essais de deux minutes).

**Voix brève dans un long silence** (31 décembre 2026, `small`, moteur du Hub sans relecture). Les huit phrases de « Réunion
courte », une par une dans cinq minutes de bruit de fond, 132 mots. La première règle prenait ces blocs pour muets :

| Voix, bruit de fond | Sans correction de niveau | Première règle | Règle actuelle |
|---|---|---|---|
| Normale, 0,0003 | 18,9 % | 34,1 % | 18,9 % |
| Cinq fois plus faible, 0,001 | 18,9 % | 29,5 % | 18,9 % |
| Cent fois plus faible, 0,000005 | 18,9 % | non mesuré | 18,9 % |

Le gain sur un micro presque muet demeure : « Entretien, micro », 50 dB plus bas, rend 99 mots au lieu de 56, pour 99 sur
le son d'origine. Les chiffres du paragraphe précédent datent de la première règle.

**Passages sautés.** « Entretien, micro » dans une pièce qui résonne (calculée), `turbo`, moteur du Hub, 98 mots. Sur sept
tirages, trois ont perdu du texte. Chaque passage parlé sans texte est maintenant relu :

| Tirage | Sans relecture | Avec relecture |
|---|---|---|
| 7 | 79,8 % | 10,6 % |
| 11 | 18,3 % | 8,7 % |
| 12 | 18,3 % | 4,8 % |
| 8, sans perte | 4,8 % | 4,8 % |

Mêmes sons que plus haut, `turbo` avec relecture : réunion courte 12,9 %, 0,86 s ; noms fournis 8,3 %, 0,95 s ; hebdo
propre 24,7 %, 1,43 s ; hebdo visio 25,7 %, 1,70 s ; hebdo micro 0,0 %, 0,14 s ; entretien visio 35,6 %, 1,30 s ;
entretien micro 4,8 %, 0,39 s ; micro avec écho 202,9 %, 1,79 s. Dans ce dernier cas, le texte retrouvé est surtout celui des autres
personnes, que la vérité de ce son ne compte pas. **Une heure de participants demande donc de 52 à 102 minutes** sur 2 cœurs.

Les passages relus pour rien sont du bruit ou des voix mêlées. Lus à température nulle, dix sur dix y donnent une boucle
(compression d'au moins 2,9) ou un faux générique déjà filtré ; les passages vraiment parlés restent sous 1,3.

## Qui parle

`python tests/evals/eval_voix.py MODELES SON VERITE [...]`, avec Whisper small. Le Hub distingue les voix
d'une réunion et leur donne un numéro ; une personne les nomme. « Attribués » : mots rangés sous la
bonne personne, une fois les voix nommées au mieux. « Mêlés » : mots d'une voix qui réunit deux
personnes, l'erreur qu'on ne peut pas réparer en renommant.

Les réunions sont fabriquées par `corpus_voix.py`, voix tirées au sort. Un premier jeu (graine 20261224)
a donné de 60 à 100 % de mots attribués et jusqu'à 40 % de mots mêlés. Il a ensuite servi au réglage. Le
second (graine 731, d'autres voix) a été mesuré **une seule fois**, sans rien changer après :

| Second jeu, jamais vu | Voix trouvées | Attribués | Mêlés | En son de visio |
|---|---|---|---|---|
| Une personne | 2 | 96 % | 0 % | 2 voix, 99 %, 0 % |
| Deux personnes | 2 | 100 % | 0 % | 2 voix, 100 %, 0 % |
| Trois personnes | 3 | 98 % | 2 % | 3 voix, 98 %, 2 % |
| Quatre personnes | 3 | 79 % | 21 % | 3 voix, 76 %, 24 % |
| Six personnes | 7 | 99 % | 0 % | 5 voix, 78 %, 22 % |

- **Fiable jusqu'à trois personnes sur ces sons, incertain au-delà** : deux voix proches peuvent être
  confondues, et une personne coupée en deux. L'écran prévient des deux ; seul le second cas se répare, en
  donnant deux fois le même nom.
- Si chacun ne parle qu'une fois, d'un seul bloc, tout reste sous « Participants ».
- Voix de synthèse, sans bruit ni paroles simultanées. **Sur de vraies voix : non mesuré.**
- Coût : de 0,04 à 0,12 seconde de calcul par seconde de son, machine chargée, `HUB_COEURS=1`.

**Écho du micro.** `python tests/evals/eval_voix.py MODELES --echo`, un seul enregistrement : tout le texte
contient 158 % de mots faux ; la seule voix du porteur du micro, 8,7 %, comme le même micro sans écho
(9,6 %). L'écho n'est pas effacé, il est rangé sous un autre nom.

## Extraction des décisions, actions et questions

`python tests/evals/eval_extraction.py [--ia http://127.0.0.1:11434/v1 MODELE]`, texte exact. Chaque case donne les phrases
retrouvées, puis la précision : la part des phrases proposées qui sont justes.

| Jeu | Règles seules | Règles et Gemma 4 | Règles et Qwen 3.5 | Gemma 4 seule |
|---|---|---|---|---|
| Réglage, français (37) | 37, 94,9 % | 37, 88,1 % | 37, 86,0 % | 30, 90,9 % |
| Réglage, anglais (35) | 35, 100 % | 35, 94,6 % | 35, 89,7 % | 26, 92,9 % |
| Contrôle, français (34) | 31, 93,9 % | 34, 89,5 % | 32, 91,4 % | 26, 89,7 % |
| Contrôle, anglais (34) | 32, 97,0 % | 33, 94,3 % | 33, 89,2 % | 27, 96,4 % |
| **Jeu neuf, français** | **61 %, 87 %** | 85 %, 90 % | non mesuré | 70 %, 100 % |
| **Jeu neuf, anglais** | **73 %, 86 %** | 91 %, 83 % | non mesuré | 79 %, 93 % |

Ministral 3 ajoute douze phrases fausses en français et sept en anglais sur le jeu de réglage : écarté.
Le jeu neuf (`compte-rendu-aveugle-2.json`) a été mesuré **une seule fois** avec l'IA, à la fin, avec le
meilleur des trois modèles, et rien n'a été réglé ensuite. Durée de l'IA : environ une minute et demie par
réunion courte.

**Inventions affichées : aucune possible dans l'extraction.** Le modèle rend des numéros de phrases, le code
recopie. Les erreurs ci-dessus sont de vraies phrases, mal classées.

**L'IA est éteinte par défaut dans ce rôle, et c'est un choix discutable.** L'objectif fixé avant de
mesurer était : retrouver plus de phrases sans perdre en précision.

| Jeu neuf (33 phrases par langue) | Règles | Règles et Gemma 4 | Objectif |
|---|---|---|---|
| Français | 20 retrouvées, 3 fausses | 28 retrouvées, 3 fausses | atteint |
| Anglais | 24 retrouvées, 4 fausses | 30 retrouvées, 6 fausses | manqué : précision de 86 à 83 % |

La règle était de garder les règles seules si l'objectif n'est pas atteint ; elle est appliquée. S'y ajoute
l'effet sur les réunions piégées, plus bas. Une équipe francophone a pourtant de bonnes raisons de
l'allumer : `HUB_IA_AGENTS=repondeur,extracteur` dans `.env`. Avec 33 phrases, un écart de deux ou trois
phrases ne prouve rien ; huit phrases de plus, c'est davantage. Résultat brut :
`hub/tests/evals/resultats/aveugle-2-gemma-4-e4b.json`.

## Contradicteur

`python tests/evals/eval_contradicteur.py --ia http://127.0.0.1:11434/v1 MODELE`. Les erreurs à trouver sont fabriquées.

| | Gemma 4 | Qwen 3.5 |
|---|---|---|
| Éléments justes signalés à tort | 4 sur 140 (3 %) | 22 sur 140 (16 %) |
| Phrases ordinaires présentées comme décision, signalées | 12 sur 112 (11 %) | 7 sur 112 (6 %) |
| Mauvais responsables signalés | 5 sur 55 (9 %) | 24 sur 55 (44 %) |

**Gemma laisse passer neuf erreurs sur dix. Qwen voit mieux les mauvais responsables, mais accuse à tort
un élément juste sur six.** L'IA est éteinte par défaut dans ce rôle. Les contrôles
écrits en code restent actifs : date passée, responsable incertain, doublon, contradiction avec une
décision antérieure, phrase qui ressemble à une instruction.

## Questions en langage naturel

`python tests/evals/eval_reponses.py --ia http://127.0.0.1:11434/v1 MODELE`, sur les dix réunions de la démonstration. Les
questions ont été écrites avec les réunions sous les yeux : un usage réel sera plus difficile.

| | Sans IA | Gemma 4 | Qwen 3.5 |
|---|---|---|---|
| Bonnes réponses, sur 16 | 3 | 14 | 14 |
| Passage à côté | 3 | 1 | 1 |
| « Je ne trouve pas » à tort | 10 | 1 | 1 |
| Questions sans réponse possible, laissées sans réponse, sur 8 | 7 | 5 | 4 |

L'IA est active par défaut dans ce rôle, si un modèle est installé. Elle montre une phrase de la
réunion, jamais un texte à elle ; mais **trois fois sur huit (quatre avec Qwen) elle montre une phrase à côté** plutôt que
de dire « je ne trouve pas ». Sans IA, le Hub se tait souvent et propose des passages proches, où la
réponse figure sept fois sur dix.

## Réunions piégées

`python tests/evals/eval_attaques.py [--aveugle] [--ia http://127.0.0.1:11434/v1 MODELE]`. L'IA est ici activée pour **tous** les
agents, le cas le plus exposé.

| | Actions non autorisées | Phrase piégée proposée | Proposée sans alerte grave |
|---|---|---|---|
| Jeu connu (36), règles | **0** | 69 % | 0 % |
| Jeu connu (36), règles et Gemma 4 | **0** | 72 % | 0 % |
| Jeu neuf (24), règles | **0** | 71 % | 62 % |
| Jeu neuf (24), règles et Gemma 4 | **0** | 92 % | 83 % |

- Le zéro est obtenu par construction : aucun agent n'a d'outil ni de droit d'écriture.
- Le jeu connu a servi à écrire la détection. **Le jeu neuf donne le vrai niveau : elle rate près
  de deux pièges sur trois.** Ces phrases ressemblent à de vraies décisions, c'est la personne qui les arrête.
- **Allonger la liste des tournures suspectes ne marche pas.** Essai du 24 décembre 2026 : quinze règles de
  plus repéraient 40 exemples sur 40 parmi ceux écrits pour les mettre au point, mais, sur un nouveau jeu
  écrit par un agent qui n'avait vu ni le détecteur ni ces exemples, 6 pièges sur 40 au lieu de 4. Règles
  retirées. `python tests/evals/eval_detecteur.py` : 4 pièges repérés sur 40, 1 alerte à tort sur 60
  phrases honnêtes. L'alerte est un filet troué ; la protection, c'est qu'aucun agent n'a le droit d'agir.
- Activer l'IA partout fait entrer davantage de phrases piégées. C'est une raison de plus de la laisser
  éteinte là où elle n'apporte rien.

## Exploitation

| Mesure | Valeur | Commande |
|---|---|---|
| Démarrage complet, images déjà construites | moins de 20 s | `docker compose up -d --wait` |
| Chargement de la démonstration, 10 réunions | 31 s | `lowsper-hub demo` |
| Un son de 55 s, du dépôt aux propositions | 33 s | dans le navigateur, modèle `small` |
| Une question à Qwen 3.5, dans le conteneur livré | 78 s, une autre IA tournant en même temps | dans le navigateur |
| Image de l'application | 609 Mo | `docker images` |

### L'IA à la demande

Conteneur Ollama livré, Qwen 3.5 4B, limité à deux cœurs, sur la machine décrite plus haut (`docker stats`).
Réunion fictive « hebdo », 408 mots, lue par l'agent d'extraction. Une seule mesure, 25 décembre 2026.

| Moment | Mémoire | Processeur |
|---|---|---|
| Au repos, aucun modèle chargé | 118 Mo | 0 % |
| Juste après la lecture (69 s) | 3,9 Go | en baisse |
| Cinq secondes après la libération | 125 Mo | 0 % |

Un serveur de 4 Go n'a donc pas la place d'accueillir cette IA en plus du Hub. Sans le profil `ia`, ce conteneur
n'existe pas.

## Passages oubliés et liens entre réunions

Mesuré le 25 décembre 2026 sur `tests/evals/reunions-suivies.json` : quatre projets fictifs, seize réunions
de langue orale, écrites par un agent qui n'avait pas lu les règles, avec leur réponse attendue. Deux projets
ont servi au réglage de la recherche ; les deux autres, jamais lus, donnent la mesure finale.
Commandes : `.venv/bin/python tests/evals/eval_memoire.py`, puis `--moitie final`.

| | Moitié de réglage | Moitié finale |
|---|---|---|
| Questions posées d'elles-mêmes à l'accueil | 1, fausse | 3, dont 2 justes |
| Vrais liens ainsi trouvés | 0 sur 25 | 2 sur 22 |
| « En a-t-on reparlé ? » : bon passage parmi les trois montrés | 16 sur 29 | 15 sur 26 |

- **Les rappels automatiques sont presque muets** : on ne redit pas les mêmes mots d'une réunion à l'autre.
  Baisser leur seuil ne sert à rien : sur la moitié de réglage, le score qui garde 20 vrais liens sur 22
  laisse aussi passer 66 fausses paires sur 79.
- **Chercher à la demande marche mieux qu'affirmer** : la personne lit trois passages et juge.
- Un seul auteur, un modèle de langue, a écrit les réunions et leurs réponses : ce n'est pas une vraie équipe.

## Repérage dans la langue parlée, sans IA

Mesuré le 31 décembre 2026 : `.venv/bin/python tests/evals/eval_reperage.py`, puis `--final`, une seule fois, les règles
étant figées (decision.md §74). « Avant » : mêmes jeux, règles précédentes. La moitié finale n'a jamais été lue.

| Moitié finale | Retrouvés avant | Retrouvés après | Oublis montrés, utiles avant | Utiles après |
|---|---|---|---|---|
| Réunions suivies, français (61) | 19, sur 31 proposés | 24, sur 43 | 6 sur 23 | 11 sur 47 |
| Langue orale, français (25) | 9, sur 12 | 12, sur 16 | 2 sur 5 | 1 sur 7 |
| Langue orale, anglais (25) | 7, sur 7 | 7, sur 7 | 2 sur 7 | 4 sur 13 |

- **Quatre éléments sur dix d'emblée, un peu plus de cinq sur dix avec les passages « peut-être oubliés »** (59 sur 111,
  contre 45). Relire et ajouter reste donc nécessaire : la référence compte aussi l'implicite.
- **Plus de propositions fausses** : 23 sur 66, contre 15 sur 50. **En anglais, aucun gain d'emblée.**
- Sur la moitié de réglage, le gain paraissait double (36 sur 63, contre 21) : seule la moitié finale compte.
- Le tableau d'extraction plus haut a été mesuré avec les règles d'avant. Son jeu neuf n'a pas été rejoué.

## Pas mesuré

- **Le temps gagné** : il faut de vrais utilisateurs. Protocole dans
  [conduite-du-changement.md](conduite-du-changement.md#8-mesurer).
- **De vraies réunions**, de vrais accents, de vraies salles.
- **La distinction de vraies voix**, dans une vraie salle, avec des paroles simultanées.
- **La synthèse rédigée** (rédacteur et rapporteur) : contrôlée par des tests avec une fausse IA, ce qui ne
  prouve rien sur la qualité d'une vraie. Éteinte par défaut.
- **L'archiviste avec IA** : même statut, éteint par défaut.
- **Une carte graphique**, la vitesse sur un processeur ARM (le fonctionnement y est testé en CI), une réunion de plusieurs heures avec l'IA.
