#!/usr/bin/env bash
# Un Hub jetable, à côté du vôtre : démarrage, premier compte en HTTPS, démonstration, sauvegarde,
# restauration sur une instance vide, retour arrière après une version qui change la base.
# Tout est effacé à la fin, et vos images gardent leur nom.
# Usage : scripts/essai-conteneurs.sh [non-fuite]   (non-fuite : seulement ce contrôle)
set -euo pipefail
cd "$(dirname "$0")/.."
D=$(mktemp -d)
mkdir -p "$D/notes" "$D/savoir"
chmod 0777 "$D/savoir"
chmod 0755 "$D" "$D/notes"
export COMPOSE_PROJECT_NAME=lowsper-hub-essai HUB_ADRESSE=127.0.0.1 HUB_PORT=${HUB_PORT_ESSAI:-18443} HUB_NOM=localhost \
  HUB_DOSSIER_NOTES="$D/notes" HUB_DOSSIER_SAVOIR="$D/savoir" HUB_IA_URL= HUB_IA_MODELE=
URL="https://localhost:$HUB_PORT"
nettoyer() {
  docker compose down -v >/dev/null 2>&1
  remettre_images
  fiches 'rm -rf /essai/*' && rmdir "$D"
}
trap nettoyer EXIT
# Le retour arrière déplace les noms des images : on note où ils étaient
IMAGES=(lowsper-hub lowsper-hub-facade)
empreinte() { docker image inspect -f '{{.Id}}' "$1" 2>/dev/null || true; }
AVANT=()
for i in "${IMAGES[@]}"; do AVANT+=("$(empreinte "$i:local")" "$(empreinte "$i:precedente")"); done
remettre_images() {
  local n=0 i e
  for i in "${IMAGES[@]}"; do
    for e in local precedente; do
      if [[ -n ${AVANT[n]} ]]; then docker tag "${AVANT[n]}" "$i:$e"
      else [[ $e == local ]] || docker rmi "$i:$e" >/dev/null 2>&1 || true; fi
      n=$((n + 1))
    done
  done
}
# Les fiches appartiennent à l'utilisateur du conteneur : on les lit avec lui
fiches() { docker run --rm --user 0 -v "$D:/essai" --entrypoint sh lowsper-hub:local -c "$1"; }
hub() { docker compose exec -T app lowsper-hub "$@"; }
verifier() { if "${@:2}"; then echo "  ok    $1"; else echo "  ÉCHEC $1"; exit 1; fi; }

docker compose up -d --wait 2>&1 | tail -n 3
[[ ${1:-} == non-fuite ]] && { scripts/non-fuite.sh; exit; }

certificat() { docker compose cp facade:/data/caddy/pki/authorities/local/root.crt "$D/racine.crt" >/dev/null 2>&1; }
certificat
appel() { curl -sS --cacert "$D/racine.crt" --noproxy '*' -H "Origin: $URL" -H 'Content-Type: application/json' "$@"; }
verifier "HTTPS avec le certificat du Hub" test "$(appel -o /dev/null -w '%{http_code}' "$URL/")" = 200
JETON=$(hub jeton-initial | sed -n 's/^ \{2,\}\([A-Za-z0-9_-]\{20,\}\)$/\1/p')
MOT=$(head -c 18 /dev/urandom | base64)
CODE=$(appel -o /dev/null -w '%{http_code}' -d "{\"jeton\":\"$JETON\",\"identifiant\":\"essai\",\"nom\":\"Essai\",\"mot_de_passe\":\"$MOT\"}" "$URL/api/premier-admin")
verifier "premier administrateur créé avec le jeton" test "$CODE" = 200
CODE=$(appel -o /dev/null -w '%{http_code}' -d "{\"jeton\":\"$JETON\",\"identifiant\":\"autre\",\"nom\":\"Autre\",\"mot_de_passe\":\"$MOT\"}" "$URL/api/premier-admin")
verifier "jeton refusé la deuxième fois" test "$CODE" != 200
for s in app travailleur facade; do
  verifier "$s : ni root, ni écriture dans l'image" sh -c "docker compose exec -T $s sh -c '[ \$(id -u) != 0 ] && ! touch /essai 2>/dev/null'"
done
hub demo
FICHES=$(fiches "find /essai/savoir -name '*.md' | wc -l")
verifier "démonstration chargée par une commande ($FICHES fiches)" test "$FICHES" -gt 30
ARCHIVE=$(scripts/sauvegarder.sh "$D/sauvegarde")
fiches 'cp -r /essai/savoir /essai/avant'
verifier "sauvegarde lisible par son seul propriétaire" test "$(stat -c %a "$ARCHIVE" 2>/dev/null || stat -f %Lp "$ARCHIVE")" = 600

docker compose down -v 2>&1 | tail -n 1
fiches 'rm -rf /essai/savoir/*'
docker compose up -d --wait 2>&1 | tail -n 1
scripts/restaurer.sh "$ARCHIVE" 2>&1 | tail -n 1
verifier "restauration sur une instance vide : mêmes fiches" fiches "diff -r -x '.*' /essai/avant /essai/savoir"
verifier "journal intact après restauration" hub verifier-journal
certificat # une instance neuve a son propre certificat
CODE=$(appel -o /dev/null -w '%{http_code}' -d "{\"identifiant\":\"essai\",\"mot_de_passe\":\"$MOT\"}" "$URL/api/connexion")
verifier "le compte d'avant se connecte" test "$CODE" = 200
verifier "un Hub rempli n'est pas remplacé sans --remplacer" sh -c "! scripts/restaurer.sh '$ARCHIVE' >/dev/null 2>&1"

# Une version suivante, qui change le format de la base, puis le retour à celle-ci
ARCHIVE=$(scripts/sauvegarder.sh "$D/sauvegarde2")
for i in "${IMAGES[@]}"; do docker tag "$i:local" "$i:precedente"; done
mkdir "$D/suivante"
echo 'CREATE TABLE essai_suivante (x TEXT);' >"$D/suivante/9999_essai.sql"
printf 'FROM lowsper-hub:precedente\nCOPY 9999_essai.sql /app/lowsper_hub/acces/migrations/\n' >"$D/suivante/Dockerfile"
docker build -q -t lowsper-hub:local "$D/suivante" >/dev/null
docker compose up -d --no-build --wait 2>&1 | tail -n 1
version() { docker compose exec -T app python -c "import sqlite3; print(sqlite3.connect('/srv/hub/donnees/hub.sqlite').execute('PRAGMA user_version').fetchone()[0])"; }
verifier "version suivante : la base a changé de format" test "$(version)" = 9999
scripts/mettre-a-jour.sh --retour "$ARCHIVE" 2>&1 | tail -n 1
verifier "retour arrière : la base d'avant est revenue" test "$(version)" != 9999
verifier "retour arrière : mêmes fiches" fiches "diff -r -x '.*' /essai/avant /essai/savoir"
verifier "retour arrière : journal intact" hub verifier-journal
echo "RÉSUMÉ démarrage, premier compte, $FICHES fiches, sauvegarde, restauration sur instance vide, retour arrière"
