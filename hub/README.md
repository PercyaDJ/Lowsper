# Lowsper Hub

[English](README.en.md) | **Français**

**Une réunion devient du travail prêt à valider, sur votre serveur, sans rien envoyer ailleurs.**

Le Hub reçoit un enregistrement, une note [Lowsper](../README.fr.md) ou un export Meetily. Il
propose des décisions, des actions, des risques et des questions ouvertes, chacun avec **la phrase
exacte** dont il vient. Une personne valide. Alors seulement, le Hub écrit des fiches Markdown, un
compte rendu, un brouillon d'e-mail et un suivi. De réunion en réunion, il aide à retrouver ce qui a été
dit de chaque décision et de chaque promesse.

![Relire une réunion sur une page : garder, décider plus tard ou rejeter chaque élément](../docs/images/hub/relecture.png)

*Entreprise, personnes et propos inventés pour la démonstration.*

## Essayer

Il faut Docker. Rien d'autre.

```bash
cd hub
cp .env.example .env
sudo chown -R 1000:1000 dossiers/savoir              # Linux, seulement si « id -u » n'affiche pas 1000
docker compose up -d --build --wait
docker compose exec app lowsper-hub jeton-initial   # puis ouvrez https://localhost:8443
docker compose exec app lowsper-hub demo            # dix réunions fictives, après le premier compte
```

Le guide complet, avec l'accès depuis un téléphone : [installation](../docs/hub/installation.md).

## Ce qui le distingue

- **Relire sur une seule page.** Un choix par ligne, un bouton, un compte rendu à copier. Les phrases
  peut-être oubliées sont montrées, le texte se corrige, une validation se retire.
- **« En a-t-on reparlé ? »** : depuis une fiche, les trois passages les plus proches des réunions suivantes,
  sans IA. Le bon passage y est un peu plus d'une fois sur deux ([mesures](../docs/hub/mesures.md)). Quand
  les mots se répètent, le Hub demande de lui-même si une décision est remplacée ou une promesse tenue.
- **Préparer la suivante** : ce qui est en retard, ce qui attend une réponse, à copier en ordre du jour.
- **Pas de citation, pas d'affirmation.** Du code vérifie que chaque phrase citée existe, au
  caractère près. L'IA désigne des passages ; elle ne les réécrit pas.
- **Rien ne sort.** Les conteneurs qui lisent vos réunions n'ont pas de route vers Internet.
  `scripts/non-fuite.sh` le vérifie chez vous.
- **Utile sans IA générative.** Des règles font le travail de base ; un modèle local est une option,
  lancé à la demande puis arrêté.
- **Un contradicteur**, fait de règles, relit les propositions et signale ce qui cloche. Il ne corrige rien.
- **Il distingue les voix, vous les nommez.** Rien n'est gardé des voix, ni comparé d'une réunion à l'autre.
- **Vos fiches vous appartiennent.** Markdown lisible partout, modifiable à la main, jamais écrasé.
- **Le son est éphémère.** Supprimé dès la transcription, au plus tard après 24 heures.

![Carte « Qui parle ? » : une phrase par voix, un bouton pour la nommer](../docs/images/hub/qui-parle.png)

<img src="../docs/images/hub/telephone-a-valider.png" alt="Validation au téléphone" width="300">

![Préparer la prochaine réunion : promesses en retard, questions sans réponse](../docs/images/hub/preparer.png)

## Ce qu'il ne fait pas

Aucun envoi d'e-mail, aucun robot qui rejoint une visio, aucune reconnaissance des voix d'une réunion à l'autre, aucun
classement des personnes. Il se trompe : c'est pour cela que quelqu'un valide.

## Lowsper ou Lowsper Hub ?

| | Lowsper | Lowsper Hub |
|---|---|---|
| Pour | une personne, sur son poste | une équipe |
| Installation | aucune, une page à ouvrir | un serveur avec Docker |
| Sert à | transcrire en direct | décider, retrouver, suivre |

Les deux marchent séparément. Le Hub peut surveiller le dossier de notes de Lowsper.

## En savoir plus

[Architecture](../docs/hub/architecture.md) ·
[Sécurité](../docs/hub/securite.md) ·
[Mesures](../docs/hub/mesures.md) ·
[Conduite du changement](../docs/hub/conduite-du-changement.md) ·
[Étude de cas](../docs/hub/etude-de-cas.md) ·
[Composants tiers](THIRD_PARTY_LICENSES.md)

Développer : `uv sync --locked`, puis `scripts/verifier.sh`. Licence MIT.
