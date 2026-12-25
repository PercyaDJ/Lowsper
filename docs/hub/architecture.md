# Architecture de Lowsper Hub

Analogie : une rédaction de journal. Le **guichet** reçoit les bandes et les notes. Des
**journalistes** en tirent des brouillons, citations à l'appui. Un **relecteur** cherche la petite
bête. Le **rédacteur en chef**, une personne, décide de ce qui paraît. L'**imprimerie** publie sans
rien changer, et tout est consigné dans un registre qu'on ne peut pas raturer.

## Vue d'ensemble

```mermaid
flowchart LR
  T[Téléphone ou ordinateur] -- HTTPS --> F[Façade Caddy]
  subgraph interne [Réseau interne, sans Internet]
    F --> A[Application : API et pages]
    A --- B[(SQLite)]
    W[Travailleur : son, extraction, agents, fiches] --- B
    W -. facultatif .-> IA[Ollama]
    A -. questions .-> IA
  end
  N[Notes Lowsper, lecture seule] --> W
  W --> S[Fiches Markdown]
  A -- lecture --> S
```

La page `Lowsper.html` n'apparaît pas dans ce schéma, et c'est voulu : elle ne connaît pas le Hub.
Le seul pont est un dossier de notes Markdown.

| Conteneur | Rôle | Écrit | Réseau |
|---|---|---|---|
| `facade` | HTTPS, taille des requêtes | son certificat | public et interne |
| `app` | API REST, pages, droits | base, envois | interne seulement |
| `travailleur` | décodage, transcription, extraction, fiches, purge du son | base, fiches | interne seulement |
| `ia` (facultatif) | modèle de langage | rien | interne seulement |

Tous tournent sans root, avec un système de fichiers en lecture seule, sans aucune capacité Linux.

## Le trajet d'une réunion

1. **Entrée.** Un son arrive par morceaux de 4 Mio, chacun avec son empreinte ; après une coupure,
   l'envoi reprend au morceau manquant. Une note arrive par le même chemin ou par le dossier surveillé.
2. **Transcription** par morceaux de cinq minutes, chacun enregistré : après un arrêt brutal, on
   reprend au morceau suivant. Le son est supprimé aussitôt, au plus tard après 24 heures.
3. **Extraction.** Les règles de Lowsper d'abord, portées en Python avec un test de parité ; l'IA
   peut désigner des phrases qu'elles ont manquées, si on l'active pour ce rôle (éteinte par défaut).
4. **Contrôle.** Chaque citation doit être une sous-chaîne exacte du transcript, sinon l'élément
   n'existe pas. Le contradicteur ajoute ses objections.
5. **Décision.** Sur une seule page, une personne garde, modifie ou rejette avec un motif, corrige le texte et
   ajoute ce qui manque. Des phrases « peut-être oubliées » lui sont montrées.
6. **Exécution.** Du code ordinaire écrit la fiche. Une fiche modifiée à la main n'est jamais
   écrasée : la différence devient une nouvelle proposition.
7. **Dans la durée.** Des règles (`savoir/liens.py`) rapprochent les réunions d'un même projet : décision
   remplacée, promesse tenue, sujet qui revient. Chaque rapprochement est une question posée à la personne. Ces questions sont rares, parce
   que l'on redit peu les mêmes mots : « En a-t-on reparlé ? » cherche alors les passages les plus proches.

## Pourquoi l'IA ne peut pas inventer

Les agents n'écrivent presque rien. Ils **désignent** : un numéro de phrase, un code dans une liste
fermée. Le texte affiché est toujours recopié par du code depuis la réunion. C'est la différence
entre un assistant qui surligne un document et un assistant qui le réécrit.

| Agent | Ce qu'il rend | Ce que le code vérifie |
|---|---|---|
| Extracteur | numéros de phrases et catégorie | la phrase existe, la citation est exacte |
| Contradicteur | numéro et code de reproche | le reproche a un sens pour cette catégorie |
| Rédacteur, rapporteur | synthèse courte avec ses preuves | aucun nom, chiffre ou date absent des sources |
| Archiviste | définitions et sigles repérés | la définition est une phrase de la réunion |
| Répondeur | numéros de passages | passages de l'espace autorisé seulement |

Seule la synthèse du rédacteur et du rapporteur est rédigée ; elle est désactivée par défaut et
marquée quand elle est là. Le code rejette une phrase dont un nom, un chiffre ou une date manque à sa
source ; il ne peut pas voir un sens déformé avec les bons mots.

**Par défaut, l'IA ne sert qu'à répondre aux questions.** Pour l'extraction, elle retrouve
plus de phrases mais n'atteint pas l'objectif de précision en anglais ([mesures.md](mesures.md)). Les autres
rôles s'activent par `HUB_IA_AGENTS` dans `.env`.

## Les données

- **Savoir : les fichiers font foi.** `lowsper-hub reconstruire` refait la base à partir d'eux.
- **Le reste** (comptes, réunions, propositions, journal) est dans un seul fichier SQLite.
- **Un index de recherche par espace** : une recherche ne peut pas déborder, puisqu'elle n'ouvre
  pas l'index du voisin.
- **`acces/` est la seule porte vers la base.** Un test échoue si du SQL apparaît ailleurs.
- **Le journal** est en ajout seul, chaque ligne contient l'empreinte de la précédente.

## Où se trouve quoi

| Dossier de `hub/lowsper_hub/` | Contenu |
|---|---|
| `acces/` | base, migrations, comptes, droits, toutes les requêtes |
| `api/` | routes REST, contrats de données, en-têtes de sécurité |
| `ingestion/` | son, notes Lowsper, Meetily, dossier surveillé |
| `transcription/` | faster-whisper, reprise, filtres de répétitions, séparation des voix d'une réunion |
| `extraction/` | règles de Lowsper en Python, responsables et échéances |
| `agents/` | consignes, client compatible OpenAI, contrôles, chaîne |
| `savoir/` | fiches Markdown, liens, conflits |
| `execution/` | `.eml`, `.ics`, CSV, JSON |
| `journal/` | chaîne d'empreintes et sa vérification |

`hub/web/` contient l'application web, sans framework ni étape de construction : le code lu dans
le dépôt est celui qui s'exécute. Le contrat de l'API : `lowsper-hub openapi`.
