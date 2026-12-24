# Déployer le Hub dans une équipe

Un outil de réunion échoue rarement pour une raison technique. Il échoue parce qu'on l'a imposé,
parce que personne ne valide, ou parce que chacun craint d'être surveillé. Ce kit traite ces trois
points. Il est écrit pour une équipe de 5 à 30 personnes.

Statut : *non vérifié*. Aucune équipe réelle ne l'a encore suivi. Les durées sont des propositions.

## 1. Cadrer le besoin

Une réunion de 45 minutes, avec la personne qui décide et deux personnes de terrain.

| Question | Ce qu'il faut obtenir |
|---|---|
| Quel est le problème ? | Un exemple précis de la semaine passée, pas « on communique mal » |
| Quelles réunions d'abord ? | Une ou deux réunions récurrentes, jamais « toutes » |
| Qu'est-ce qui reste dehors ? | Entretiens individuels, sujets de santé, sanctions : par écrit |
| Qui valide ? | Un nom par réunion, et un remplaçant |
| Comment saura-t-on que ça marche ? | Deux mesures au plus, relevées **avant** de commencer |

**Si le problème est « nous avons trop de réunions », le Hub n'est pas la réponse.** Supprimez-en d'abord.

## 2. Grille d'entretien

Vingt minutes par personne, trois à cinq personnes de rôles différents. Écoutez, ne vendez rien.

1. Racontez la dernière réunion où une décision a été oubliée ou refaite.
2. Que faites-vous dans l'heure qui suit une réunion ? Combien de temps ?
3. Où cherchez-vous ce qui a été décidé il y a trois mois ? Montrez-moi.
4. Qui n'était pas là et aurait dû savoir ? Comment l'a-t-il appris ?
5. Qu'est-ce qui vous gênerait si la réunion était enregistrée ?
6. Dans quel cas refuseriez-vous que l'outil soit allumé ?
7. Si l'outil se trompait une fois sur dix, que se passerait-il ?

Les réponses 5 et 6 comptent plus que les autres : elles deviennent les règles d'usage.

## 3. Accord et information

- **Accord des participants à chaque réunion**, demandé à voix haute, avec le droit de dire non.
- **Avant le premier usage** : information écrite de l'équipe (quoi, pourquoi, combien de temps, qui
  y a accès), et consultation des représentants du personnel s'il y en a.
- Enregistrer des voix est un traitement de données personnelles. Faites valider la base légale, la
  durée de conservation et l'inscription au registre par la personne compétente : ce document n'est
  pas un avis juridique.

## 4. Rôles

| Rôle | Qui | Travail | Temps à prévoir |
|---|---|---|---|
| Référent | une personne de l'équipe | règles d'usage, questions, bilan | à mesurer pendant le pilote |
| Valideur | l'animateur de la réunion | décide des propositions le jour même | à mesurer : le Hub donne le délai |
| Administrateur | informatique | installation, sauvegardes, comptes | à mesurer |
| Lecteur | tout le monde | consulte, signale une erreur | |

Sans valideur nommé, n'allez pas plus loin : la file se remplit et l'outil meurt.

## 5. Formation d'une heure

| Minutes | Contenu | Support |
|---|---|---|
| 0 à 10 | Le problème de l'équipe, et ce que l'outil ne fait pas | les exemples des entretiens |
| 10 à 25 | Démonstration sur l'entreprise fictive Vélombrine | `lowsper-hub demo` |
| 25 à 45 | Chacun valide, corrige et rejette sur son téléphone | file « À valider » de la démonstration |
| 45 à 55 | Trouver l'erreur : deux propositions sont discutables, lesquelles ? | idem |
| 55 à 60 | Règles d'usage, à qui poser une question | une page affichée |

L'exercice de 45 à 55 est le plus important. Il apprend que l'outil se trompe et que valider
n'est pas cliquer.

## 6. Plan sur 30 jours

| Jours | Action | On continue si |
|---|---|---|
| 1 à 5 | Entretiens, cadrage, mesure de départ, installation, démonstration | une réunion, un valideur et des règles écrites |
| 6 à 12 | Une seule réunion pilote, note prise aussi comme avant | la file est vidée sous 24 heures |
| 13 | Bilan de 20 minutes : garder, corriger, arrêter | personne ne demande l'arrêt |
| 14 à 26 | Deuxième réunion ; la note d'avant s'arrête | les corrections diminuent |
| 27 à 30 | Mesure d'arrivée, retour de chacun, décision écrite | voir ci-dessous |

## 7. Critères d'arrêt

Fixés avant de commencer, sinon on ne s'arrête jamais. Arrêtez si, au jour 30 :

- plus de la moitié des propositions sont rejetées ;
- la file attend plus de trois jours, deux semaines de suite ;
- une personne a dit ne plus parler librement à cause de l'enregistrement ;
- une décision fausse est entrée dans le savoir et a eu une conséquence ;
- la mesure d'arrivée n'est pas meilleure que celle de départ.

Arrêter est un résultat normal. Les fiches restent lisibles sans le Hub.

## 8. Mesurer

Dans **Administration, Indicateurs**, par espace : propositions validées sans retouche, modifiées,
rejetées et pourquoi, délai de validation. **Aucun chiffre par personne**, et c'est définitif :
ces nombres jugent l'outil, pas les gens.

**Temps gagné : le Hub ne l'affiche pas, car il ne le connaît pas.** Pour le mesurer honnêtement :

1. Pendant cinq réunions **avant**, chaque participant note les minutes passées ensuite au compte
   rendu et à la recherche d'une décision.
2. Même relevé pendant cinq réunions **avec** le Hub, en comptant la validation.
3. Comparez les médianes, publiez aussi le détail. Avec dix réunions, une petite différence ne
   prouve rien : dites-le.

## 9. Foire aux questions

**Mon chef peut-il écouter la réunion ?** Non. Le son est supprimé dès la transcription, et au plus
tard après 24 heures. Il n'existe aucun bouton d'écoute.

**Qui voit quoi ?** Seulement les membres de l'espace. L'administrateur peut s'ajouter à un espace,
et cela s'inscrit dans le journal.

**L'IA envoie-t-elle nos réunions quelque part ?** Non. Elle tourne sur votre serveur, sur un réseau
sans sortie. `scripts/non-fuite.sh` le vérifie chez vous.

**Et si l'outil se trompe ?** Il se trompe. C'est pourquoi rien n'entre dans le savoir sans une
personne, et pourquoi chaque élément montre la phrase exacte dont il vient.

**Puis-je refuser l'enregistrement ?** Oui. Prenez alors des notes : l'outil accepte aussi du texte.

**Peut-on corriger une fiche ?** Oui, avec n'importe quel éditeur. Le Hub ne l'écrasera pas.

**Reconnaît-il les voix ?** Il les distingue, il ne les reconnaît pas. Dans une réunion, il
sépare « Intervenant 1 » d'« Intervenant 2 » ; il ne sait pas qui c'est, et une personne donne les noms.
Le calcul a lieu en mémoire, puis il est oublié : aucune empreinte n'est écrite, ni comparée d'une réunion
à l'autre. Pour s'en passer tout à fait : `HUB_SEPARER_VOIX=non`.

**Que devient tout cela si nous arrêtons ?** Vos fiches sont des fichiers Markdown dans un dossier.
