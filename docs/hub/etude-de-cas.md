# Étude de cas : Lowsper Hub

Comment faire confiance à une machine qui se trompe ? En ne lui demandant jamais d'être crue.

## Le problème

Après une réunion, trois choses se perdent : ce qui a été décidé, qui s'en charge, et pourquoi. Les
outils qui résument règlent la fatigue d'écrire, mais en créent une autre : vérifier un texte fluide
dont on ne sait pas d'où il vient. Et ils envoient souvent la réunion ailleurs.

Lowsper, la page de ce dépôt, avait déjà montré deux choses (`decision.md` §22 et §43) : les petits
modèles, ceux qui tournent chez soi, **inventent** quand on leur demande de rédiger ; et des règles
simples retrouvent une bonne part des décisions sans jamais inventer.

## Le parti pris

Le Hub traite l'IA comme un stagiaire avec un surligneur, pas comme un secrétaire avec un stylo. Elle
a le droit de montrer une phrase du doigt. Elle n'a pas le droit d'en écrire une.

- L'agent rend des **numéros de phrases**, le code recopie le texte. Une citation fausse n'est pas
  détectée : elle ne peut pas être exprimée.
- Un second agent, le **contradicteur**, cherche ce qui cloche. Il signale, il ne corrige pas.
- **Une personne** valide, modifie ou rejette. Avant cela, rien n'est écrit.
- Tout le reste marche **sans IA générative** : elle doit mériter sa place par une mesure.

## Les choix qui ont compté

| Choix | Ce qu'il coûte | Ce qu'il apporte |
|---|---|---|
| SQLite, un seul fichier | une seule machine | une sauvegarde qui tient en une commande |
| Un index de recherche par espace | plus de tables | aucune fuite par les scores entre équipes |
| Fiches Markdown d'abord | des conflits à gérer | des données lisibles sans le Hub |
| Conteneurs sans route vers Internet | une commande à part pour les modèles | une promesse vérifiable, pas une déclaration |
| Des voix numérotées, jamais reconnues | quelqu'un doit les nommer à chaque réunion | aucune empreinte gardée, aucun nom deviné |

Le détail est dans `decision.md` §60 à §66, les chiffres dans [mesures.md](mesures.md).

## Ce qui a échoué, et ce que cela a changé

- **Un enregistrement refusé disparaissait en silence.** Le serveur répondait « reçu », puis le
  fichier illisible était oublié. Trouvé par le test de bout en bout. Désormais le refus est immédiat
  et l'appareil garde le fichier.
- **La restauration refusait une machine neuve.** Tous les tests passaient. Il a fallu la jouer sur
  de vrais conteneurs pour découvrir qu'un Hub tout juste démarré se croyait déjà rempli.
- **Le retour arrière ne marchait que lorsqu'il ne servait à rien.** Il était testé, mais jamais après
  un changement de format de la base. La première vraie migration l'a bloqué : l'ancien programme
  refusait de démarrer avant d'avoir pu remettre l'ancienne base. L'essai simule maintenant une
  version suivante.
- **Les corrections avaient leurs propres défauts.** Une quatrième relecture, sur les corrections des
  trois premières, en a trouvé dix, dont un moyen de glisser un piège dans une sauvegarde.
- **Une dépendance n'avait pas la licence annoncée.** Un paquet déclaré BSD contenait du code GPL.
  Nous l'avons retiré, et l'image a perdu 142 Mo.
- **La détection des attaques était trop belle.** Sur le jeu qui avait servi à l'écrire, aucune
  phrase piégée n'arrivait sans alerte. Sur un jeu nouveau, écrit ensuite, **15 sur 24** passaient
  sans l'alerte la plus grave. Nous publions les deux. La protection réelle ne vient donc pas de la
  détection : elle vient de ce qu'un agent n'a aucun pouvoir.
- **L'IA a rendu les pièges plus efficaces.** Activée partout, elle a fait entrer 92 % des pièges
  du jeu nouveau dans la file, contre 71 % avec les règles seules.
- **Notre jeu de réglage aurait conduit à la mauvaise conclusion.** Les règles y trouvaient tout, l'IA
  n'ajoutait que des erreurs. Sur un jeu neuf, mesuré une seule fois, elle fait passer les phrases
  retrouvées de 61 à 85 % en français. Elle reste éteinte, car en anglais la précision baisse et que la
  règle était fixée d'avance ; mais c'est maintenant un choix ouvert, chiffres en main.
- **L'IA fait un mauvais contradicteur.** La plus prudente signale une erreur sur dix, l'autre accuse à
  tort un élément juste sur six. Le rôle reste,
  tenu par du code ; l'IA y est éteinte par défaut.
- **Répondre à une question sans IA marche mal** : 3 bonnes réponses sur 16. Plutôt que de baisser le
  seuil et d'afficher des réponses fausses, le Hub dit « je ne trouve pas » et montre les passages
  proches.

## Ce que cette étude ne dit pas

- **Combien de temps le Hub fait gagner.** Personne ne l'a encore utilisé au travail. Le protocole
  est prêt dans [conduite-du-changement.md](conduite-du-changement.md).
- **Ce que valent les règles sur de vraies réunions.** Les corpus sont synthétiques.
- **Comment il se comporte sur un vrai iPhone ou un vrai Android.** Il a été essayé dans des
  navigateurs d'ordinateur aux dimensions d'un téléphone.

## Ce qu'on peut en réutiliser

1. Interdire une erreur par la forme de la réponse vaut mieux que la chercher après coup.
2. Garder un jeu d'essai que personne ne regarde. C'est le seul qui dise la vérité.
3. Jouer la restauration, pas seulement la sauvegarde.
4. Donner à l'IA un travail où se tromper se voit.
