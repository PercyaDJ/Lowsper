# Composants tiers de Lowsper Hub

Fichier produit par `scripts/licences.py`.

## Python

| Paquet | Version | Licence déclarée |
|---|---|---|
| annotated-doc | 0.0.7 | MIT |
| annotated-types | 0.8.0 | MIT |
| anyio | 4.16.0 | MIT |
| argon2-cffi | 25.1.0 | MIT |
| argon2-cffi-bindings | 26.2.0 | MIT |
| certifi | 2026.11.20 | Mozilla Public License 2.0 (MPL 2.0) |
| cffi | 2.1.1 | MIT-0 |
| click | 8.5.1 | BSD-3-Clause |
| ctranslate2 | 4.9.4 | MIT |
| fastapi | 0.168.4 | MIT |
| faster-whisper | 1.2.1 | MIT License |
| filelock | 4.7.0 | MIT |
| flatbuffers | 26.12.11 | Apache 2.0 |
| fsspec | 2026.9.0 | BSD-3-Clause |
| h11 | 0.16.0 | MIT License |
| hf-xet | 1.8.2 | Apache-2.0 |
| httpcore | 1.0.9 | BSD-3-Clause |
| httpcore2 | 2.18.2 | BSD-3-Clause |
| httpx | 0.29.0 | BSD-3-Clause |
| httpx2 | 2.18.2 | BSD-3-Clause |
| huggingface-hub | 2.8.0 | Apache Software License |
| idna | 3.22 | BSD-3-Clause |
| numpy | 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |
| onnxruntime | 1.32.0 | MIT License |
| opentelemetry-api | 1.46.2 | Apache-2.0 |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause |
| protobuf | 7.37.1 | BSD-3-Clause |
| pycparser | 3.12 | BSD-3-Clause |
| pydantic | 2.14.4 | MIT |
| pydantic-core | 2.50.5 | MIT |
| pyyaml | 6.0.5 | MIT License |
| regex | 2026.12.23 | Apache-2.0 AND CNRI-Python |
| starlette | 1.11.2 | BSD-3-Clause |
| tokenizers | 0.23.3 | Apache Software License |
| tqdm | 4.70.2 | MPL-2.0 AND MIT |
| truststore | 0.10.5 | MIT |
| typing-extensions | 4.16.0 | PSF-2.0 |
| typing-inspection | 0.4.5 | MIT |
| uvicorn | 0.58.0 | BSD-3-Clause |

## Hors Python

| Composant | Où | Licence |
|---|---|---|
| Python 3.12 et Debian 13 (image officielle) | application, travailleur | PSF-2.0 ; Debian : licence de chaque paquet |
| FFmpeg 8.1, compilé sans composant GPL, sans réseau | application, travailleur | LGPL-2.1-or-later |
| Caddy 2 et Alpine Linux (image officielle) | façade HTTPS | Apache-2.0 ; Alpine : licence de chaque paquet |
| Ollama (image officielle) | profil facultatif « ia » | MIT |
| Whisper small, base et large-v3-turbo, au format CTranslate2 | téléchargés à l'installation | MIT |
| WeSpeaker ResNet34-LM (VoxCeleb), au format ONNX | téléchargé à l'installation | CC-BY-4.0, équipe WeSpeaker |
| Modèles de langage proposés (voir `lowsper_hub/modeles.lock.json`) | téléchargés sur demande | Apache-2.0 |

Le paquet `av`, demandé par faster-whisper, n'est pas installé : il contient x264 et x265, sous GPL.

Les images sont construites chez vous : ce dépôt ne distribue aucun de ces composants.
