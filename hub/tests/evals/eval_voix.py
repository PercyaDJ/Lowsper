"""Séparation des voix : voix trouvées, et part des mots attribués à la bonne personne, avec la chaîne réelle.

« Attribués » : chaque voix trouvée est rapprochée au mieux d'une personne, comme le ferait quelqu'un qui
les nomme. « Mêlés » : mots d'une voix qui réunit deux personnes, l'erreur que l'utilisateur ne peut pas réparer.

Usage : python tests/evals/eval_voix.py MODELES SON.wav VERITE.json [...]   (MODELES : whisper-small/, wespeaker/)
        python tests/evals/eval_voix.py MODELES --echo   (micro qui reprend le son des autres)
"""

import itertools
import json
import os
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

import numpy as np
from eval_transcription import CORPUS, erreurs

from lowsper_hub.acces.reunions import Replique
from lowsper_hub.ingestion import audio
from lowsper_hub.transcription import moteur, voix


def mesurer(modele: moteur.Moteur, empreintes: voix.Empreintes, son: Path, verite: Path) -> None:
    v = json.loads(verite.read_text("utf-8"))
    with tempfile.TemporaryDirectory() as d:
        pcm = Path(d) / "pcm"
        duree = audio.decoder(son, pcm, 7200)
        phrases: list[Replique] = []
        moteur.transcrire(modele, pcm, "fr", "", 0, lambda i, n, r, langue: phrases.extend(r))
        debut = time.monotonic()
        lues = moteur.separer(empreintes, pcm, phrases, "Intervenant")
        calcul = time.monotonic() - debut
    compte: Counter[tuple[str, str]] = Counter()
    for r in lues:
        milieu = (r.debut + (r.fin or r.debut)) / 2
        qui = min(v, key=lambda x: max(x["debut"] - milieu, milieu - x["fin"], 0))["qui"]
        compte[r.intervenant, qui] += len(r.texte.split())
    trouvees, reelles = sorted({a for a, _ in compte}), sorted({x["qui"] for x in v})
    total = sum(compte.values())
    larges = trouvees + [""] * (len(reelles) - len(trouvees))
    juste = max(
        sum(compte[a, b] for a, b in zip(p, reelles, strict=True))
        for p in itertools.permutations(larges, len(reelles))
    )  # fmt: skip
    purs = sum(max(compte[a, b] for b in reelles) for a in trouvees)
    print(
        f"{son.stem:16} | {len(trouvees)} voix pour {len(reelles)} | {100 * juste / total:3.0f} % attribués |"
        f" {100 - 100 * purs / total:3.0f} % mêlés | {calcul / duree:.3f} s/s",
        flush=True,
    )


def echo(modele: moteur.Moteur, empreintes: voix.Empreintes) -> None:
    """Mots faux du micro avec écho : tout le texte, puis la seule voix qui ressemble au porteur du micro."""
    v = json.loads((CORPUS / "entretien.truth.json").read_text("utf-8"))
    reference = " ".join(x["ref"] for x in v if x["channel"] == "me")
    with tempfile.TemporaryDirectory() as d:
        pcm = Path(d) / "pcm"
        audio.decoder(CORPUS / "entretien-me-echo.wav", pcm, 7200)
        phrases: list[Replique] = []
        moteur.transcrire(modele, pcm, "fr", "", 0, lambda i, n, r, langue: phrases.extend(r))
        lues = moteur.separer(empreintes, pcm, phrases, "Intervenant")
    print(f"tout le texte : {100 * erreurs(reference, ' '.join(r.texte for r in lues)):.1f} % de mots faux")
    for nom in sorted({r.intervenant for r in lues}):
        sien = " ".join(r.texte for r in lues if r.intervenant == nom)
        print(f"{nom} : {len(sien.split())} mots, {100 * erreurs(reference, sien):.1f} % de mots faux")


def principal() -> None:
    modeles, coeurs = Path(sys.argv[1]), int(os.environ.get("HUB_COEURS", "0"))
    m, e = moteur.Whisper(modeles / "whisper-small", coeurs), voix.WeSpeaker(modeles / "wespeaker", coeurs)
    m.transcrire(np.zeros(16000, dtype=np.float32), "fr", "")
    if sys.argv[2] == "--echo":
        echo(m, e)
        return
    for son, verite in zip(sys.argv[2::2], sys.argv[3::2], strict=True):
        mesurer(m, e, Path(son), Path(verite))


if __name__ == "__main__":
    principal()
