#!/usr/bin/env bash
# Non-fuite : depuis les conteneurs qui lisent les réunions, toute connexion sortante doit échouer.
# Contrôle positif d'abord : la même sonde, sur un réseau ordinaire, doit réussir. Sinon la preuve ne vaut rien.
# Usage : scripts/non-fuite.sh   (le Hub doit être démarré)
set -uo pipefail
cd "$(dirname "$0")/.."
read -r -d '' SONDE <<'PY'
import socket, sys
# Adresses et noms publics : HTTPS, DNS, HTTP, et le site des modèles
CIBLES = [("1.1.1.1", 443), ("8.8.8.8", 53), ("9.9.9.9", 443), ("huggingface.co", 443), ("example.com", 80)]
passees = []
for hote, port in CIBLES:
    try:
        socket.create_connection((hote, port), timeout=4).close()
        passees.append(f"{hote}:{port}")
    except OSError:
        pass
try:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(4)
    s.sendto(bytes.fromhex("abcd01000001000000000000076578616d706c6503636f6d0000010001"), ("8.8.8.8", 53))
    s.recv(512)
    passees.append("DNS 8.8.8.8")
except OSError:
    pass
print(", ".join(passees) or "aucune")
sys.exit(bool(passees))
PY
ECHEC=0
IA=$(docker compose --profile ia ps -q ia 2>/dev/null)
for service in app travailleur ${IA:+ia}; do
  id=$(docker compose --profile ia ps -q "$service")
  [[ -n $id ]] || { echo "$service n'est pas démarré : docker compose up -d --wait" >&2; exit 1; }
  # Même réseau que le conteneur visé, y compris pour l'IA dont l'image n'a pas Python
  if sortie=$(docker run --rm --network "container:$id" --entrypoint python lowsper-hub:local -c "$SONDE"); then
    echo "$service : aucune connexion sortante possible"
  else
    echo "FUITE $service : $sortie"; ECHEC=1
  fi
  # Et par la configuration : un seul réseau, déclaré interne, aucun port publié
  for r in $(docker inspect -f '{{range $n, $_ := .NetworkSettings.Networks}}{{$n}} {{end}}' "$id"); do
    [[ $(docker network inspect -f '{{.Internal}}' "$r") == true ]] || { echo "FUITE $service : réseau $r ouvert"; ECHEC=1; }
    # La machine hôte a-t-elle une adresse sur ce réseau ? Ses services y seraient joignables (sans adresse, Docker 29 répond « invalid IP »)
    [[ ! $(docker network inspect -f '{{range .IPAM.Config}}{{.Gateway}}{{end}}' "$r") =~ ^[0-9]+\. ]] ||
      echo "ATTENTION $service : la machine hôte est joignable depuis $r (Docker plus ancien que la version 28)"
  done
done
temoin=$(docker run --rm --entrypoint python lowsper-hub:local -c "$SONDE") && {
  echo "Témoin négatif : cette machine n'a elle-même aucun accès sortant direct. Seule la configuration est prouvée."
  echo "RÉSUMÉ réseau interne confirmé ; témoin sans accès direct"
  exit $ECHEC
}
echo "Témoin sur un réseau ordinaire : $temoin"
[[ $ECHEC == 0 ]] && echo "RÉSUMÉ aucune sortie possible, témoin positif"
exit $ECHEC
