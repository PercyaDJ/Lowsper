# syntax=docker/dockerfile:1
# Une image pour l'application et le travailleur, une petite pour la façade HTTPS.
# Bases figées par empreinte : pour les mettre à jour, voir docs/hub/installation.md.

# --- ffmpeg réduit : sept conteneurs audio, aucun code réseau ----------------------------------------
FROM python:3.12-slim-trixie@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76 AS ffmpeg
RUN apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev make nasm xz-utils curl
ARG FFMPEG=8.1.4
ARG FFMPEG_SHA256=8155bdaf6640bfcec206d543a152832d1737a225eb64edf7d9e4f912f0f04bac
WORKDIR /src
RUN curl -fsSLO "https://ffmpeg.org/releases/ffmpeg-$FFMPEG.tar.xz" \
 && echo "$FFMPEG_SHA256  ffmpeg-$FFMPEG.tar.xz" | sha256sum -c - \
 && tar xf "ffmpeg-$FFMPEG.tar.xz" --strip-components=1
RUN ./configure --disable-everything --disable-autodetect --disable-network --disable-doc --disable-debug \
      --disable-ffplay --disable-ffprobe --disable-avdevice --disable-swscale \
      --enable-protocol=file \
      --enable-demuxer=wav,mp3,mov,aac,ogg,flac,matroska \
      --enable-decoder=pcm_u8,pcm_s16le,pcm_s24le,pcm_s32le,pcm_f32le,mp3float,aac,alac,vorbis,opus,flac \
      --enable-parser=aac,mpegaudio,opus,vorbis,flac \
      --enable-encoder=pcm_s16le --enable-muxer=pcm_s16le \
      --enable-filter=aresample,aformat,anull,atrim \
 && make -j"$(nproc)" ffmpeg && strip ffmpeg && ./ffmpeg -hide_banner -demuxers

# --- Dépendances Python, exactement celles de uv.lock ------------------------------------------------
FROM python:3.12-slim-trixie@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76 AS dependances
RUN pip install --no-cache-dir --root-user-action=ignore uv==0.11.32
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN UV_PROJECT_ENVIRONMENT=/venv UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy \
    uv sync --locked --no-dev --no-install-project --python /usr/local/bin/python3

# --- Façade : Caddy, sans aucun privilège (le port est supérieur à 1024) -----------------------------
FROM caddy:2-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0 AS facade
# Correctifs de sécurité publiés par Alpine depuis l'image officielle
RUN apk upgrade --no-cache && setcap -r /usr/bin/caddy && install -d -m 0777 /data/caddy /config/caddy
COPY Caddyfile /etc/caddy/Caddyfile
USER 10001:10001

# --- Application et travailleur -----------------------------------------------------------------------
FROM python:3.12-slim-trixie@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76 AS application
# pip ne sert plus : autant de code en moins dans l'image finale
RUN pip uninstall -y --root-user-action=ignore pip \
 && install -d -m 0777 /srv/hub/donnees /srv/hub/audio /srv/hub/modeles /srv/hub/savoir /srv/hub/notes
COPY --from=ffmpeg /src/ffmpeg /usr/local/bin/ffmpeg
COPY --from=dependances /venv /venv
WORKDIR /app
COPY lowsper_hub lowsper_hub
COPY web web
COPY demo demo
RUN printf '#!/bin/sh\nexec python -m lowsper_hub.commandes "$@"\n' > /usr/local/bin/lowsper-hub \
 && chmod 0755 /usr/local/bin/lowsper-hub && python -m compileall -q lowsper_hub
ENV PATH=/venv/bin:/usr/local/bin:/usr/bin:/bin PYTHONPATH=/app PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    HF_HUB_OFFLINE=1 HUB_WEB=/app/web HOME=/tmp
USER 10001:10001
# Pour un lancement sans compose. compose.yaml donne son propre contrôle à chaque service.
HEALTHCHECK --interval=30s --start-period=30s --timeout=6s \
  CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/api/sante', timeout=5)"]
CMD ["lowsper-hub", "api"]
