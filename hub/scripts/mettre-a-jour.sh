#!/usr/bin/env bash
# Après avoir récupéré la nouvelle version du dépôt : sauvegarde, garde les images actuelles, reconstruit.
# Si la nouvelle version ne démarre pas : scripts/mettre-a-jour.sh --retour <archive>
# Usage : scripts/mettre-a-jour.sh [--retour <archive.tar.gz>]
set -euo pipefail
cd "$(dirname "$0")/.."
IMAGES=(lowsper-hub lowsper-hub-facade)
if [[ ${1:-} == --retour ]]; then
  [[ -f ${2:-} ]] || { echo "Donnez l'archive faite avant la mise à jour." >&2; exit 2; }
  for i in "${IMAGES[@]}"; do docker tag "$i:precedente" "$i:local"; done
  # La base a pu changer de format : la sauvegarde d'avant revient avec le programme d'avant
  docker compose up -d --no-build --no-deps --force-recreate app travailleur facade
  exec scripts/restaurer.sh "$2" --remplacer
fi
ARCHIVE=$(scripts/sauvegarder.sh)
# Seulement si la version en place fonctionne : relancer après un échec ne doit pas écraser la bonne
if [[ $(docker inspect -f '{{.State.Health.Status}}' "$(docker compose ps -q app)") == healthy ]]; then
  for i in "${IMAGES[@]}"; do docker tag "$i:local" "$i:precedente"; done
fi
docker compose build app facade
if docker compose up -d --wait; then
  echo "Mise à jour terminée. Sauvegarde d'avant : $ARCHIVE"
else
  echo "La nouvelle version ne démarre pas. Pour revenir : scripts/mettre-a-jour.sh --retour $ARCHIVE" >&2
  exit 1
fi
