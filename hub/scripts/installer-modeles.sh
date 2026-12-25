#!/usr/bin/env bash
# Télécharge les modèles, une seule fois. C'est la seule étape qui parle à Internet (Hugging Face).
# Révisions et empreintes SHA-256 figées dans lowsper_hub/modeles.lock.json.
# Usage : scripts/installer-modeles.sh [whisper-small] [whisper-turbo] [whisper-base] [qwen3.5-4b] ...
#         sans argument : la transcription (HUB_MODELE_WHISPER : small 490 Mo, turbo 1,6 Go) et la séparation des voix (7 Mo)
set -euo pipefail
cd "$(dirname "$0")/.."
[[ -f .env ]] && WHISPER=$(sed -n 's/^HUB_MODELE_WHISPER=//p' .env | tail -n1)
[[ $# -gt 0 ]] || set -- "whisper-${WHISPER:-small}" wespeaker
docker image inspect lowsper-hub:local >/dev/null 2>&1 || docker compose build app
for modele in "$@"; do
  case $modele in
    whisper-* | wespeaker) docker compose run --rm telechargeur /modeles "$modele" ;;
    *)
      docker compose run --rm telechargeur /modeles-ia "$modele"
      # Le dossier « manifests » : Ollama veut le créer au démarrage, or le service lit ce volume sans y écrire
      docker compose run --rm importateur-ia \
        "ollama serve >/tmp/ollama.log 2>&1 & until ollama list >/dev/null 2>&1; do sleep 1; done
         cd /modeles-ia/$modele && ollama create $modele -f Modelfile
         mkdir -p /modeles-ia/ollama/manifests && chmod -R a+rX /modeles-ia/ollama
         rm -f /modeles-ia/$modele/*.gguf"
      echo "Pour l'activer, dans .env : COMPOSE_PROFILES=ia, HUB_IA_URL=http://ia:11434/v1, HUB_IA_MODELE=$modele"
      ;;
  esac
done
