"""Transcription par faster-whisper, morceau par morceau, avec reprise au morceau suivant après un arrêt."""

import os
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any, Protocol

import numpy as np

from ..acces.contexte import Invalide
from ..acces.reunions import Replique
from ..ingestion.audio import FREQUENCE
from .filtres import est_une_invention, sans_repetition

MORCEAU_S = 300
MARGE_S = 30
INTERVENANT = "Participants"


@dataclass(frozen=True)
class Segment:
    debut: float
    fin: float
    texte: str


class Moteur(Protocol):
    def transcrire(self, son: Any, langue: str | None, vocabulaire: str) -> tuple[list[Segment], str]: ...


class Whisper:
    def __init__(self, dossier: Path, coeurs: int) -> None:
        if not (dossier / "model.bin").is_file():
            raise Invalide("modele_absent")
        # faster-whisper importe « av » pour lire des fichiers, ce que le Hub ne lui demande jamais.
        # Ce paquet embarque du code GPL et des décodeurs inutiles : il n'est pas installé (pyproject.toml).
        sys.modules.setdefault("av", ModuleType("av"))
        from faster_whisper import WhisperModel

        self._modele = WhisperModel(
            str(dossier),
            device="cpu",
            compute_type="int8",
            cpu_threads=coeurs or os.cpu_count() or 4,
            local_files_only=True,
        )

    def transcrire(self, son: Any, langue: str | None, vocabulaire: str) -> tuple[list[Segment], str]:
        segments, info = self._modele.transcribe(
            son,
            language=langue,
            beam_size=5,
            vad_filter=True,
            # Un passage mal compris ne doit pas entraîner les suivants
            condition_on_previous_text=False,
            initial_prompt=vocabulaire or None,
        )
        return [Segment(s.start, s.end, s.text.strip()) for s in segments], str(info.language)


def morceaux(son: Any) -> list[tuple[int, int]]:
    """Coupe dans le passage le plus calme avant cinq minutes. Même son, mêmes coupes : la reprise en dépend."""
    coupes, a, n = [], 0, len(son)
    pas = FREQUENCE // 10
    while n - a > MORCEAU_S * FREQUENCE:
        debut = a + (MORCEAU_S - MARGE_S) * FREQUENCE
        zone = np.asarray(son[debut : a + MORCEAU_S * FREQUENCE], dtype=np.float32)
        energie = np.square(zone[: len(zone) // pas * pas]).reshape(-1, pas).mean(axis=1)
        calme = np.convolve(energie, np.ones(5) / 5, mode="valid")
        b = debut + (int(calme.argmin()) + 2) * pas + pas // 2
        coupes.append((a, b))
        a = b
    coupes.append((a, n))
    return coupes


def en_repliques(segments: list[Segment], decalage: float) -> list[Replique]:
    """Segments filtrés, puis réunis en paragraphes : une pause de plus d'une seconde en ouvre un nouveau."""
    sortie: list[Replique] = []
    for s in segments:
        texte = sans_repetition(s.texte)
        if est_une_invention(texte, s.fin - s.debut):
            continue
        d, f = round(s.debut + decalage, 2), round(s.fin + decalage, 2)
        avant = sortie[-1] if sortie else None
        if avant and avant.fin is not None and d - avant.fin < 1.0 and len(avant.texte) + len(texte) < 400:
            sortie[-1] = Replique(avant.debut, INTERVENANT, f"{avant.texte} {texte}", f)
        else:
            sortie.append(Replique(d, INTERVENANT, texte, f))
    return sortie


def transcrire(
    moteur: Moteur,
    pcm: Path,
    langue: str | None,
    vocabulaire: str,
    depuis: int,
    enregistrer: Callable[[int, int, list[Replique], str], None],
) -> None:
    """enregistrer(numéro, total, répliques, langue) est appelé après chaque morceau, avant le suivant."""
    son = np.memmap(pcm, dtype=np.int16, mode="r")
    decoupe = morceaux(son)
    for i, (a, b) in enumerate(decoupe):
        if i < depuis:
            continue
        bloc = np.asarray(son[a:b], dtype=np.float32) / 32768
        segments, trouvee = moteur.transcrire(bloc, langue, vocabulaire)
        # Langue reconnue sur le premier morceau qui contient de la parole, puis gardée
        if segments and not langue:
            langue = trouvee
        enregistrer(i, len(decoupe), en_repliques(segments, a / FREQUENCE), langue or "")
