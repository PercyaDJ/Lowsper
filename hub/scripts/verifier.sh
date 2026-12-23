#!/usr/bin/env bash
# Tous les contrôles du Hub, une ligne chacun : OK, ÉCHEC ou BLOQUÉ (avec la raison).
# Sort en erreur au moindre échec. Le détail de chaque contrôle est dans hub/tests/sortie/.
# Usage : scripts/verifier.sh [nom...]   (sans nom : tout)
set -uo pipefail
cd "$(dirname "$0")/.."
mkdir -p tests/sortie
ECHECS=0
CHOIX=" $* "

controle() { # nom, commande...
  local nom=$1; shift
  [[ $CHOIX == "  " || $CHOIX == *" $nom "* ]] || return 0
  local journal="tests/sortie/$nom.log" debut=$SECONDS code=0
  "$@" >"$journal" 2>&1 || code=$?
  case $code in
    0) printf 'OK      %-14s %4d s  %s\n' "$nom" $((SECONDS - debut)) "$(grep -m1 '^RÉSUMÉ' "$journal" | cut -c9-)" ;;
    77) printf 'BLOQUÉ  %-14s %4d s  %s\n' "$nom" $((SECONDS - debut)) "$(tail -n1 "$journal")" ;;
    *) printf 'ÉCHEC   %-14s %4d s  voir hub/%s\n' "$nom" $((SECONDS - debut)) "$journal"; ECHECS=$((ECHECS + 1)) ;;
  esac
}

py() { .venv/bin/python -m "$@"; }

controle lint py ruff check .
controle format py ruff format --check .
controle types py mypy
controle unitaires py pytest tests/unitaires

exit $((ECHECS > 0))
