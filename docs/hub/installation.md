# Installer et exploiter Lowsper Hub

Analogie : installer le Hub, c'est poser un coffre dans vos locaux. Trois commandes le mettent en
place ; la porte ne donne que sur votre réseau.

Statut des affirmations de cette page : *testé* (commande jouée sur la machine de développement,
Linux, Docker 29.10, Compose 5.8) ou *non vérifié*. Rien n'a été essayé sur Windows, macOS,
Proxmox, ni sur un vrai téléphone.

## Ce qu'il faut

| | Sans IA générative | Avec IA générative locale |
|---|---|---|
| Processeur | 2 cœurs | 4 cœurs ou plus |
| Mémoire pour Docker | 5 Go | 14 Go |
| Disque | 5 Go | 15 Go |
| Logiciel | Docker 28 ou plus conseillé (25 et 26 possibles, voir [les limites](securite.md#limites-assumées) ; pas 27), Compose 2.21 ou plus (essayé avec 29.10 et 5.8) | idem |

La mémoire vient des limites de `compose.yaml` (4,8 Go sans IA, 8 Go de plus avec). La
durée des traitements selon le modèle est dans [mesures.md](mesures.md).

## Démarrer (*testé* sous Linux)

```bash
git clone https://github.com/PercyaDJ/Lowsper.git
cd Lowsper/hub
cp .env.example .env
sudo chown -R 1000:1000 dossiers/savoir   # Linux, seulement si « id -u » n'affiche pas 1000
docker compose up -d --build --wait
docker compose exec app lowsper-hub jeton-initial
```

1. La construction compile un petit ffmpeg et prend quelques minutes la première fois.
2. La dernière commande affiche un jeton valable une fois. Ouvrez <https://localhost:8443>, collez
   le jeton, choisissez votre identifiant et votre mot de passe. Il n'existe aucun compte par défaut.
3. Le navigateur signale un certificat inconnu : c'est normal, le Hub fabrique le sien. Voir
   « HTTPS » plus bas pour supprimer cet avertissement.

**Transcription** (facultative si vous n'importez que des notes) :

```bash
scripts/installer-modeles.sh          # Whisper small, 490 Mo, et séparation des voix, 7 Mo
```

Pour un texte plus juste, surtout dans le bruit ou en visio, choisissez `turbo` (1,6 Go). Comptez une
à deux heures de calcul par heure de réunion sur 2 cœurs, contre 16 à 39 minutes avec `small` avant relecture ([mesures](mesures.md)) :

```bash
sed -i 's/^HUB_MODELE_WHISPER=.*/HUB_MODELE_WHISPER=turbo/' .env
scripts/installer-modeles.sh && docker compose up -d --wait
```

C'est la seule commande qui télécharge un modèle. La révision est figée et l'empreinte SHA-256
vérifiée. Ensuite, le Hub ne sort plus sur Internet.

**Découvrir avec des données fictives** :

```bash
docker compose exec app lowsper-hub demo
```

La commande crée un espace à part, « Vélombrine (démonstration fictive) » : dix réunions inventées
qui se suivent, des fiches, des actions et une file à valider.

**IA générative locale** (facultative) :

```bash
scripts/installer-modeles.sh gemma-4-e4b
```

puis dans `.env` : `COMPOSE_PROFILES=ia`, `HUB_IA_URL=http://ia:11434/v1`,
`HUB_IA_MODELE=gemma-4-e4b`, et `docker compose up -d --wait`.

## Selon le système

### Linux (*testé*)
Le Hub écrit les fiches sous l'identifiant 1000 : le dossier `dossiers/savoir` doit lui appartenir,
d'où la ligne `chown` ci-dessus. Pour que les fiches vous appartiennent plutôt à vous, reportez
`id -u` et `id -g` dans `HUB_UID` et `HUB_GID`. Ne mettez pas 0 : le Hub ne tourne jamais en root.

### Windows (*non vérifié*)
Docker Desktop avec WSL 2. Clonez le dépôt **dans WSL** (par exemple `~/Lowsper`), pas dans
`C:\Users`, puis suivez les commandes Linux dans le terminal WSL. Pour surveiller les notes de
Lowsper rangées côté Windows : `HUB_DOSSIER_NOTES=/mnt/c/Users/vous/Lowsper/Notes`.

### macOS (*non vérifié*)
Docker Desktop, en lui donnant assez de mémoire (Settings, Resources). Mac Apple Silicon : l'image
se construit et passe l'essai complet sur Linux arm64, en CI.

### Proxmox (*non vérifié*)
Prenez une **machine virtuelle** Debian 13, 4 cœurs, 8 Go (16 avec IA) : c'est le cas le plus
simple et le mieux isolé. Un conteneur LXC est possible, non privilégié, avec les options
`nesting=1` et `keyctl=1`. Dans les deux cas, installez Docker depuis le dépôt officiel, puis
suivez les commandes Linux.

## Y accéder depuis un téléphone

**N'exposez jamais le Hub directement sur Internet** : ni redirection de port sur la box, ni
`HUB_ADRESSE=0.0.0.0` sur un serveur public. Le téléphone passe par un VPN, comme s'il était au bureau.

1. Installez un VPN sur le serveur et sur le téléphone : WireGuard, ou Tailscale qui se règle en
   quelques minutes.
2. Dans `.env` : `HUB_ADRESSE=` l'adresse du serveur **dans le VPN**, `HUB_NOM=` le nom, ou
   l'adresse, que vous taperez dans le navigateur. Puis `docker compose up -d --wait`.
3. Ouvrez `https://<nom>:8443` sur le téléphone, connectez-vous, puis ajoutez l'application à
   l'écran d'accueil (menu de partage sur iPhone, menu du navigateur sur Android).

**Partager un son directement (Android).** Une fois l'application installée depuis Chrome, le menu « Partager » du
dictaphone propose « Lowsper Hub ». Le Hub demande alors s'il faut envoyer le fichier. Sans réseau ou VPN éteint, le
son attend sur l'appareil et part quand le Hub répond de nouveau, application ouverte. *Testé* avec un Chromium au
format téléphone et la même requête que celle du système ; le menu d'un vrai Android est *non vérifié*. Safari
(iPhone, iPad) ne propose pas ce partage : passez par « Déposer un fichier ».

Ce parcours est testé avec un Chromium, un Firefox et un WebKit au format téléphone, pas avec un vrai
iPhone ni un vrai Android : c'est la première chose à essayer chez vous.

## HTTPS

Le micro et l'installation sur l'écran d'accueil exigent une connexion HTTPS que l'appareil accepte.

**Certificat du Hub (par défaut).** Récupérez l'autorité du Hub et installez-la sur chaque appareil :

```bash
docker compose cp facade:/data/caddy/pki/authorities/local/root.crt lowsper-hub.crt
```

- iPhone : ouvrez le fichier, installez le profil, puis activez la confiance dans Réglages,
  Général, Informations, Réglages des certificats.
- Android : Paramètres, Sécurité, Installer un certificat, Certificat CA. Firefox pour Android peut
  demander un réglage de plus.
- Windows, macOS : ajoutez-le aux autorités racines de confiance.

Ces chemins de menus viennent de la documentation des systèmes et ne sont *pas vérifiés* ici.

**Votre propre certificat.** Plus simple si vous avez déjà un nom de domaine ou Tailscale
(`tailscale cert` en fournit un reconnu partout). Déposez les deux fichiers dans
`dossiers/certificats` et ajoutez dans `.env` :

```
HUB_CERTIFICAT=/certificats/hub.crt /certificats/hub.key
```

La façade n'est pas root : elle doit pouvoir lire la clé. Donnez-la-lui, et à elle seule :
`sudo chown 10001 dossiers/certificats/hub.key && sudo chmod 400 dossiers/certificats/hub.key`.

## Notes Lowsper et Meetily

- **Notes Lowsper** : `HUB_DOSSIER_NOTES` est monté en **lecture seule** et surveillé. Synchronisez-le
  depuis vos postes (Nextcloud, Syncthing, partage réseau), puis choisissez dans l'administration
  quel sous-dossier alimente quel espace. Une note modifiée met à jour sa réunion, sans doublon.
- **Meetily** : déposez une copie de `meeting_minutes.sqlite`, ou un export Markdown, comme un
  fichier ordinaire. Quittez Meetily avant de copier la base.

## Sauvegarder, restaurer, mettre à jour (*testé*)

```bash
scripts/sauvegarder.sh                       # crée sauvegardes/lowsper-hub-<date>.tar.gz, sans arrêt
scripts/restaurer.sh <archive>               # sur une instance vide
scripts/restaurer.sh <archive> --remplacer   # sur un Hub rempli : l'ancien état est mis de côté
```

L'archive contient vos réunions **en clair**, jamais le son ni les sessions. Rangez-la sur un
disque chiffré, ailleurs que sur le serveur, et essayez une restauration de temps en temps : une
sauvegarde jamais restaurée n'est qu'un espoir. Une instance neuve fabrique une nouvelle autorité de
certificat : réinstallez-la sur les téléphones.

Chaque nuit, avec cron :

```
15 2 * * * cd /chemin/Lowsper/hub && scripts/sauvegarder.sh /disque/sauvegardes >/dev/null
```

Mise à jour, qui commence par une sauvegarde et garde les images actuelles :

```bash
git pull
scripts/mettre-a-jour.sh
scripts/mettre-a-jour.sh --retour <archive affichée>   # en cas de problème
```

## Dépannage

| Symptôme | Cause probable et remède |
|---|---|
| `travailleur is unhealthy` | `docker compose logs travailleur`. Souvent le dossier des fiches : `sudo chown -R 1000:1000 dossiers/savoir` |
| Un seul intervenant, « Participants » | Hub installé avant la séparation des voix : `scripts/installer-modeles.sh wespeaker` ; ou une seule voix trouvée |
| « Modèle de transcription absent » | `scripts/installer-modeles.sh` |
| La façade s'arrête, `hub.key: permission denied` | La clé n'est pas lisible par elle : voir [HTTPS](#https) |
| `ia is unhealthy`, `mkdir /modeles-ia/ollama: read-only` | Aucun modèle installé : `scripts/installer-modeles.sh gemma-4-e4b` |
| Mot de passe perdu | `docker compose exec app lowsper-hub jeton-secours <identifiant>`, puis « J'ai un jeton » sur l'écran de connexion |
| Micro refusé sur le téléphone | L'adresse doit être en `https://` et le certificat accepté |
| Transcription lente | `HUB_MODELE_WHISPER=small`, ou `base`, plus rapides et moins précis |
| Texte plein d'erreurs | Rapprochez le téléphone des personnes, loin du bruit ; puis `HUB_MODELE_WHISPER=turbo` |
| Une fiche a disparu de la recherche | `docker compose exec travailleur lowsper-hub reconstruire` |

## Images déjà construites (*non vérifié*, rien n'est publié)

Aujourd'hui, chacun construit les images chez soi. Le workflow `.github/workflows/hub-images.yml` est prêt à
les publier sur `ghcr.io`, pour amd64 et arm64, avec liste de composants et attestation signée. Il ne se
lance qu'à la main, depuis `main`, et n'a jamais tourné. **Avant la première publication**, le mainteneur doit
trancher un point : publier une image, c'est distribuer FFmpeg (LGPL) et des paquets Debian et Alpine (dont
certains sous GPL), donc devoir proposer leur code source. Une fois une version publiée :

```bash
V=X.Y.Z
for i in lowsper-hub lowsper-hub-facade; do
  gh attestation verify "oci://ghcr.io/percyadj/$i:$V" --repo PercyaDJ/Lowsper
  docker pull "ghcr.io/percyadj/$i:$V" && docker tag "ghcr.io/percyadj/$i:$V" "$i:local"
done
docker compose up -d --wait    # sans --build
```

## Vérifier soi-même

| Question | Commande |
|---|---|
| Le Hub peut-il envoyer quelque chose dehors ? | `scripts/non-fuite.sh` |
| Le journal a-t-il été modifié ? | `docker compose exec app lowsper-hub verifier-journal` |
| Tout fonctionne-t-il sur ma machine ? | `scripts/verifier.sh` (outils de développement nécessaires) |

Derrière un proxy d'entreprise, réglez-le dans Docker lui-même (`~/.docker/config.json`) : il ne
sert qu'à la construction et au téléchargement des modèles.

## Changer une image de base

Les images sont figées par empreinte dans `Dockerfile` et `compose.yaml`. Pour en changer :
`docker buildx imagetools inspect python:3.12-slim-trixie`, remplacez l'empreinte, puis
`scripts/verifier.sh images conteneurs audit`.

## Désinstaller

`docker compose down -v` efface la base, le son et les modèles. Vos fiches restent dans
`dossiers/savoir` : ce sont des fichiers Markdown, lisibles sans le Hub.
