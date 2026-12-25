"""Licences des paquets Python livrés dans l'image : écrit ou vérifie THIRD_PARTY_LICENSES.md."""

import re
import sys
from importlib import metadata
from pathlib import Path

RACINE = Path(__file__).parents[1]
FICHIER = RACINE / "THIRD_PARTY_LICENSES.md"
# Licences permissives, plus MPL-2.0 (obligation limitée aux fichiers modifiés : aucun ne l'est)
PERMISES = re.compile(r"MIT|BSD|Apache|ISC|PSF|Python Software|MPL|Mozilla|Zlib|Unlicense|CC0", re.I)
REFUSEES = re.compile(r"GPL|AGPL|SSPL|Commons Clause", re.I)
AUTRES = """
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
"""


def licence(d: metadata.Distribution) -> str:
    m = d.metadata
    texte = m.get("License-Expression") or ""
    if not texte:
        classes = [c.split(" :: ")[-1] for c in m.get_all("Classifier") or [] if c.startswith("License ::")]
        texte = "; ".join(c for c in classes if c != "OSI Approved") or (m.get("License") or "").strip().split("\n")[0]
    return texte.strip()


def tableau() -> tuple[str, list[str]]:
    noms = re.findall(r"^([A-Za-z0-9_.-]+)==([^ ;\\]+)(.*)", (RACINE / "dist/exigences.txt").read_text(), re.M)
    lignes, defauts = [], []
    for nom, version, condition in noms:
        try:
            texte = licence(metadata.distribution(nom))
        except metadata.PackageNotFoundError:
            if "platform" not in condition and "python" not in condition:
                defauts.append(f"{nom} : absent de l'environnement")
            continue  # paquet d'un autre système
        if not PERMISES.search(texte) or REFUSEES.search(texte):
            defauts.append(f"{nom} : licence à examiner ({texte or 'non déclarée'})")
        lignes.append(f"| {nom} | {version} | {texte} |")
    entete = "# Composants tiers de Lowsper Hub\n\nFichier produit par `scripts/licences.py`.\n\n"
    return entete + "## Python\n\n| Paquet | Version | Licence déclarée |\n|---|---|---|\n" + "\n".join(
        lignes
    ) + "\n" + AUTRES, defauts


texte, defauts = tableau()
if "--verifier" not in sys.argv:
    FICHIER.write_text(texte, "utf-8")
elif not FICHIER.exists() or FICHIER.read_text("utf-8") != texte:
    defauts.append("THIRD_PARTY_LICENSES.md n'est plus à jour : python scripts/licences.py")
print("\n".join(defauts) or f"{texte.count('| ') // 4} composants, licences permissives")
sys.exit(bool(defauts))
