#!/usr/bin/env bash
# Remet une sauvegarde en place. Sur un Hub déjà rempli, il faut le demander : --remplacer
# (l'état précédent est alors mis de côté, pas effacé).
# Usage : scripts/restaurer.sh <archive.tar.gz> [--remplacer]
set -euo pipefail
[[ -f ${1:-} ]] || { echo "Usage : scripts/restaurer.sh <archive.tar.gz> [--remplacer]" >&2; exit 2; }
ARCHIVE=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
shift
cd "$(dirname "$0")/.."
docker compose stop app travailleur
CODE=0
docker compose run --rm -T --no-deps travailleur lowsper-hub restaurer "$@" <"$ARCHIVE" || CODE=$?
docker compose up -d --wait
exit $CODE
