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
    0) printf 'OK      %-14s %4d s  %s\n' "$nom" $((SECONDS - debut)) "$(grep '^RÉSUMÉ' "$journal" | sed 's/^RÉSUMÉ //' | paste -sd '|' - | sed 's/|/ ; /g')" ;;
    77) printf 'BLOQUÉ  %-14s %4d s  %s\n' "$nom" $((SECONDS - debut)) "$(tail -n1 "$journal")" ;;
    *) printf 'ÉCHEC   %-14s %4d s  voir hub/%s\n' "$nom" $((SECONDS - debut)) "$journal"; ECHECS=$((ECHECS + 1)) ;;
  esac
}

py() { .venv/bin/python -m "$@"; }
exige() { # commande nécessaire, sinon BLOQUÉ
  command -v "$1" >/dev/null || { echo "$1 absent de cette machine"; exit 77; }
}
js() (
  cd ..
  tools/node_modules/.bin/eslint -c tools/eslint.hub.config.js hub \
    && tools/node_modules/.bin/prettier --config tools/.prettierrc.json --check "hub/{web,scripts,tests}/**/*.{js,mjs}"
)
tests_js() { node tests/unitaires/catalogue.mjs | sed "s/^/RÉSUMÉ /"; }
tests_py() { # résumé de pytest repris sur la ligne du contrôle
  py pytest -n auto "$@" | tee /dev/stderr | sed -n 's/^=* *\([0-9]* passed.*\) in .*/RÉSUMÉ \1/p'
}
e2e() { node tests/e2e/ordinateur.mjs && node tests/e2e/telephone.mjs && node tests/e2e/incidents.mjs && node tests/e2e/relecture.mjs && node tests/e2e/partage.mjs; }
docker_present() ( exige docker; docker info >/dev/null 2>&1 || { echo "le démon Docker ne répond pas"; exit 77; } )
images() { docker_present && docker compose build app facade && docker images --format 'RÉSUMÉ application {{.Size}}' lowsper-hub:local; }
essai() { docker_present && scripts/essai-conteneurs.sh "$@"; }
audit() { docker_present && scripts/audit.sh; }
navigateurs() { docker_present && scripts/autres-navigateurs.sh; }

controle lint py ruff check .
controle format py ruff format --check .
controle js js
controle types py mypy
controle unitaires tests_py tests/unitaires
controle traductions tests_js
controle integration tests_py tests/integration
controle securite tests_py tests/securite
controle e2e e2e
controle navigateurs navigateurs
controle images images
controle conteneurs essai
controle non-fuite essai non-fuite
controle audit audit

exit $((ECHECS > 0))
