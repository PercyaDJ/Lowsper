#!/usr/bin/env bash
# Un Hub jetable, à côté du vôtre : démarrage, premier compte en HTTPS, démonstration, sauvegarde,
# restauration sur une instance vide. Tout est effacé à la fin.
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
  fiches 'rm -rf /essai/*' && rmdir "$D"
}
trap nettoyer EXIT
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
echo "RÉSUMÉ démarrage, premier compte, $FICHES fiches, sauvegarde et restauration sur instance vide"
