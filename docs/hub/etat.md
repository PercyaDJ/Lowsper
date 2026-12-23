# État de la mission Lowsper Hub

Mémoire de travail, tenue à jour à chaque étape. La mission est dans [mission.md](mission.md).

**Lot en cours** : H1.
**Prochaine action** : API, comptes, conteneurs.

## Environnement relevé (H0, 23 décembre 2026)

| Élément | Valeur |
|---|---|
| Système | Linux 6.18.44, machine virtuelle éphémère |
| Processeur | Intel Xeon à 2,10 GHz, 4 cœurs virtuels |
| Mémoire | 15 Go, sans échange |
| Disque | environ 60 Go disponibles au départ |
| Carte graphique | aucune |
| Docker | 29.10.1, Compose 5.8.1, buildx 0.39.1 (démon lancé dans la session) |
| Réseau | Hugging Face, Docker Hub, PyPI, Debian, ffmpeg.org : accessibles. Dépôt public de Meetily : lecture Git |
| Outils | Python 3.12, uv 0.11, Node.js 22, ffmpeg, Playwright 1.63 avec Chromium |

**Référence `npm test`** (avant toute modification) : sans variable, échec au test `test:csp`,
`Executable doesn't exist at /opt/pw-browsers/chromium_headless_shell-1194` (la machine a une autre
révision de Chromium). Avec `CHROMIUM_PATH=/opt/pw-browsers/chromium`, comme le prévoit
`AGENTS.md` : **code 0**.

## Lots

### H0. Départ
- [x] Mission enregistrée et poussée. Preuve : `docs/hub/mission.md`, extrait de la transcription.
- [x] `npm test` de référence : ci-dessus.
- [x] Environnement relevé : ci-dessus.
- [x] Décisions du §2 dans `decision.md` (§60), section « Hub » dans `AGENTS.md`, squelette, `verifier.sh`.

## À décider par le mainteneur

(rien pour l'instant)

## Blocages

(aucun)
