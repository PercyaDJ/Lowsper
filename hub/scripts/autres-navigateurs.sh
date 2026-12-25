#!/usr/bin/env bash
# Mêmes parcours sous Firefox et WebKit (le moteur de Safari), dans l'image officielle de Playwright.
# Le Hub d'essai tourne sur cette machine, seul le navigateur est dans le conteneur.
# WebKit sous Linux n'est pas Safari sur un iPhone : un essai sur un vrai téléphone reste nécessaire.
set -uo pipefail
cd "$(dirname "$0")/.."
VERSION=$(sed -n 's/.*"version": "\(.*\)".*/\1/p' ../tools/node_modules/playwright-core/package.json | head -n1)
IMAGE="mcr.microsoft.com/playwright:v$VERSION-noble"
docker image inspect "$IMAGE" >/dev/null 2>&1 || docker pull -q "$IMAGE" >/dev/null || {
  echo "image $IMAGE indisponible"; exit 77
}
ECHECS=0
for navigateur in firefox webkit; do
  for parcours in ordinateur telephone relecture; do
    D=$(mktemp -d)
    PORT=$((21000 + RANDOM % 8000))
    mkfifo "$D/entree"
    .venv/bin/python tests/e2e/serveur.py "$D" "$PORT" <"$D/entree" >"$D/sortie" &
    exec 3>"$D/entree" # le serveur s'arrête quand cette entrée se ferme
    for _ in $(seq 100); do grep -q prêt "$D/sortie" 2>/dev/null && break; sleep 0.2; done
    docker run --rm --network host --ipc host -v "$(cd .. && pwd):/depot:ro" -e NAVIGATEUR="$navigateur" \
      -e HUB_JETON="$(cut -d' ' -f2 "$D/sortie")" -e HUB_PORT_ESSAI="$PORT" -e HOME=/root "$IMAGE" \
      timeout 240 node "/depot/hub/tests/e2e/$parcours.mjs" || ECHECS=$((ECHECS + 1))
    exec 3>&-
    wait
    rm -rf "$D"
  done
done
echo "RÉSUMÉ Firefox et WebKit, $((6 - ECHECS)) parcours réussis sur 6"
exit $((ECHECS > 0))
