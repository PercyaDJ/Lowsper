#!/usr/bin/env bash
# Sauvegarde le Hub sans l'arrêter : base, fiches et réglages. Ni le son, ni les modèles.
# L'archive contient vos réunions en clair : rangez-la sur un disque chiffré.
# Usage : scripts/sauvegarder.sh [dossier]   (par défaut : ./sauvegardes)
set -euo pipefail
umask 077
CIBLE=$(mkdir -p "${1:-$(dirname "$0")/../sauvegardes}" && cd "${1:-$(dirname "$0")/../sauvegardes}" && pwd)
cd "$(dirname "$0")/.."
NOM="$CIBLE/lowsper-hub-$(date +%Y-%m-%d-%H%M%S)"
trap 'rm -f "$NOM.partiel"' EXIT
docker compose exec -T travailleur lowsper-hub sauvegarder >"$NOM.partiel"
gzip -t "$NOM.partiel"
mv "$NOM.partiel" "$NOM.tar.gz"
[[ -f .env ]] && cp .env "$NOM.env"
echo "$NOM.tar.gz"
