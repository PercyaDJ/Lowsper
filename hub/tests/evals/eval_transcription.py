"""Transcription : mots erronés et secondes de calcul par seconde de son, avec la chaîne réelle du Hub.

Même corpus et même normalisation que tools/test/eval-hebdo.mjs. Voix de synthèse : ces chiffres
comparent des réglages, ils ne prédisent pas l'erreur sur une vraie réunion.

Usage : python tests/evals/eval_transcription.py DOSSIER_DES_MODELES [small base] [--coeurs N]
        DOSSIER_DES_MODELES contient whisper-small/ ou small/.
"""

import argparse
import json
import re
import sys
import tempfile
import time
import unicodedata
from pathlib import Path

import numpy as np

from lowsper_hub.ingestion import audio
from lowsper_hub.transcription import moteur

CORPUS = Path(__file__).parents[3] / "tools/test/corpus"
SONS = {
    # nom : (fichier son, vérité, canal)
    "meeting-fr": ("meeting-fr.wav", "meeting-fr.json", None),
    "hebdo, participants, son propre": ("hebdo-others.wav", "hebdo.truth.json", "others"),
    "hebdo, participants, son visio": ("hebdo-others-teams.wav", "hebdo.truth.json", "others"),
    "hebdo, micro": ("hebdo-me.wav", "hebdo.truth.json", "me"),
    "entretien, participants, son visio": ("entretien-others-teams.wav", "entretien.truth.json", "others"),
    "entretien, micro": ("entretien-me.wav", "entretien.truth.json", "me"),
    "entretien, micro avec écho": ("entretien-me-echo.wav", "entretien.truth.json", "me"),
}


def mots(t: str) -> list[str]:
    t = "".join(c for c in unicodedata.normalize("NFD", t.lower()) if not "\u0300" <= c <= "\u036f")
    return re.sub(r"[^a-z0-9' ]+", " ", t.replace("’", "'")).replace("'", "' ").split()


def erreurs(reference: str, lu: str) -> float:
    """Distance d'édition en mots, rapportée à la référence."""
    r, h = mots(reference), mots(lu)
    avant = list(range(len(h) + 1))
    for i, x in enumerate(r, 1):
        ligne = [i]
        for j, y in enumerate(h, 1):
            ligne.append(min(avant[j] + 1, ligne[-1] + 1, avant[j - 1] + (x != y)))
        avant = ligne
    return avant[-1] / len(r)


def principal() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("modeles", type=Path)
    a.add_argument("noms", nargs="*", default=["small", "base"])
    a.add_argument("--coeurs", type=int, default=0)
    o = a.parse_args()
    for nom in o.noms:
        dossier = next(d for d in (o.modeles / f"whisper-{nom}", o.modeles / nom) if d.is_dir())
        m = moteur.Whisper(dossier, o.coeurs)
        m.transcrire(np.zeros(16000, dtype=np.float32), "fr", "")  # chargement hors mesure
        for corpus, (son, verite, canal) in SONS.items():
            v = json.loads((CORPUS / verite).read_text("utf-8"))
            repliques = v["lines"] if isinstance(v, dict) else [x for x in v if x["channel"] == canal]
            reference = " ".join(x["ref"] for x in repliques)
            for vocabulaire in ("", v["glossary"]) if isinstance(v, dict) else ("",):
                with tempfile.TemporaryDirectory() as d:
                    debut = time.monotonic()
                    duree = audio.decoder(CORPUS / son, Path(d) / "pcm", 3600)
                    lu: list[str] = []
                    moteur.transcrire(
                        m, Path(d) / "pcm", "fr", vocabulaire, 0,
                        lambda i, n, r, langue, lu=lu: lu.extend(x.texte for x in r),
                    )  # fmt: skip
                    calcul = time.monotonic() - debut
                print(
                    f"{nom:6} | {corpus + (', noms fournis' if vocabulaire else ''):36} |"
                    f" {100 * erreurs(reference, ' '.join(lu)):5.1f} % | {calcul / duree:.2f} s/s",
                    flush=True,
                )


if __name__ == "__main__":
    sys.exit(principal())
