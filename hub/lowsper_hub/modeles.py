"""Installation des modèles : le seul code du Hub qui parle à Internet, lancé à part et à la main.

Révision figée, empreinte SHA-256 vérifiée avant que le fichier porte son nom définitif.
« python -m lowsper_hub.modeles whisper-small » (voir scripts/installer-modeles.sh)
"""

import hashlib
import json
import sys
from importlib import resources  # nosemgrep: python.lang.compatibility.python37.python37-compatibility-importlib2
from pathlib import Path
from typing import Any

import httpx


def catalogue() -> dict[str, dict[str, Any]]:
    return json.loads((resources.files("lowsper_hub") / "modeles.lock.json").read_text("utf-8"))  # type: ignore[no-any-return]


def _empreinte(p: Path) -> str:
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def telecharger(url: str, cible: Path, attendue: str) -> None:
    """Reprend un téléchargement coupé. Un fichier altéré est effacé, jamais gardé."""
    if cible.is_file() and _empreinte(cible) == attendue:
        print(f"  {cible.name} : déjà là, empreinte vérifiée")
        return
    partiel = cible.with_name(cible.name + ".partiel")
    recu = partiel.stat().st_size if partiel.exists() else 0
    entetes = {"Range": f"bytes={recu}-"} if recu else {}
    with (
        httpx.Client(follow_redirects=True, timeout=60) as h,
        h.stream("GET", url, headers=entetes) as r,
    ):
        if r.status_code != 416:
            r.raise_for_status()
            total = recu + int(r.headers.get("content-length", 0)) if r.status_code == 206 else 0
            with partiel.open("ab" if r.status_code == 206 else "wb") as f:
                vu = 0
                for bloc in r.iter_bytes(1 << 20):
                    f.write(bloc)
                    if f.tell() >> 27 > vu:
                        vu = f.tell() >> 27
                        print(
                            f"  {cible.name} : {f.tell() >> 20} Mo" + (f" sur {total >> 20}" if total else ""),
                            flush=True,
                        )
    if _empreinte(partiel) != attendue:
        partiel.unlink()
        sys.exit(f"{cible.name} : empreinte inattendue, fichier effacé. Relancez ; si cela se répète, n'insistez pas.")
    partiel.replace(cible)
    print(f"  {cible.name} : empreinte vérifiée")


def installer(nom: str, racine: Path) -> Path:
    m = catalogue().get(nom)
    if not m:
        sys.exit(f"Modèle inconnu : {nom}. Connus : {', '.join(catalogue())}")
    print(f"{nom} : {m['depot']}, révision {m['revision'][:12]}, licence {m['licence']}")
    dossier = racine / nom
    dossier.mkdir(parents=True, exist_ok=True)
    for fichier, h in m["fichiers"].items():
        (dossier / fichier).parent.mkdir(parents=True, exist_ok=True)
        telecharger(f"https://huggingface.co/{m['depot']}/resolve/{m['revision']}/{fichier}", dossier / fichier, h)
    if m["genre"] == "ia":
        gguf = next(iter(m["fichiers"]))
        # Contexte de 8 192 jetons : assez pour nos fenêtres, sans remplir la mémoire
        (dossier / "Modelfile").write_text(f"FROM ./{gguf}\nPARAMETER num_ctx 8192\nPARAMETER temperature 0\n")
    return dossier


if __name__ == "__main__":
    for x in sys.argv[2:]:
        installer(x, Path(sys.argv[1]))
