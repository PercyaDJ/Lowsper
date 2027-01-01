"""Transcription par faster-whisper, morceau par morceau, avec reprise au morceau suivant après un arrêt."""

import os
import re
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any, Protocol

import numpy as np

from ..acces.contexte import Invalide
from ..acces.reunions import Replique
from ..ingestion.audio import FREQUENCE
from . import voix
from .filtres import est_une_invention, sans_repetition

MORCEAU_S = 300
MARGE_S = 30
INTERVENANT = "Participants"


@dataclass(frozen=True)
class Segment:
    debut: float
    fin: float
    texte: str
    mots: tuple[tuple[float, float, str], ...] = ()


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
        from faster_whisper.vad import VadOptions, get_speech_timestamps

        # Mêmes seuils que la lecture, mais des passages plus courts et sans marge
        self._options = VadOptions(min_silence_duration_ms=500, speech_pad_ms=0, max_speech_duration_s=FENETRE_S)
        self._detecter: Callable[..., list[dict[str, int]]] = get_speech_timestamps

        self._modele = WhisperModel(
            str(dossier),
            device="cpu",
            compute_type="int8",
            cpu_threads=coeurs or os.cpu_count() or 4,
            local_files_only=True,
        )

    def transcrire(self, son: Any, langue: str | None, vocabulaire: str) -> tuple[list[Segment], str]:
        segments, trouvee = self._lire(son, langue, vocabulaire)
        # Même sans aucun segment : cinq minutes de parole perdues sont le pire des cas
        paroles = [(p["start"] / FREQUENCE, p["end"] / FREQUENCE) for p in self._detecter(son, self._options)]
        return completer(
            segments, paroles, son, lambda x: self._lire(x, trouvee, vocabulaire, relecture=True)[0]
        ), trouvee

    def _lire(
        self, son: Any, langue: str | None, vocabulaire: str, relecture: bool = False
    ) -> tuple[list[Segment], str]:
        # Relecture : une seule tentative, sans hasard. Sur un bruit, Whisper tourne alors en boucle, et cela se voit
        reglages: dict[str, Any] = {"temperature": 0} if relecture else {}
        segments, info = self._modele.transcribe(
            son,
            language=langue,
            beam_size=5,
            vad_filter=True,
            # Un passage mal compris ne doit pas entraîner les suivants
            condition_on_previous_text=False,
            initial_prompt=vocabulaire or None,
            word_timestamps=True,
            **reglages,
        )
        return [
            Segment(s.start, s.end, s.text.strip(), tuple((m.start, m.end, m.word) for m in s.words or ()))
            for s in segments
            if not relecture or s.compression_ratio <= BOUCLE
        ], str(info.language)


BOUCLE = 2.4  # compression du texte au-delà de laquelle Whisper lui-même se juge en boucle
MANQUE_S = 2.0  # parole sans texte à partir de laquelle un passage est relu
FENETRE_S = 25.0  # Whisper lit trente secondes à la fois : un passage relu tient dans une seule lecture


def trous(paroles: Sequence[tuple[float, float]], segments: Sequence[Segment]) -> list[tuple[float, float]]:
    """Passages où quelqu'un parle sans qu'aucun mot n'ait été écrit."""
    # Un mot daté sur dix secondes est le signe d'un saut, pas d'un mot très long
    dits = sorted(
        (d - 0.5, min(f, d + 1.5) + 0.5) for s in segments for d, f, _ in (s.mots or ((s.debut, s.fin, s.texte),))
    )
    morceaux_: list[tuple[float, float, int]] = []  # début, fin, nombre de mots déjà dits avant
    for debut, fin in paroles:
        for i, (d, f) in enumerate(dits):
            if f <= debut:
                continue
            if d >= fin:
                break
            if d - debut >= 0.3:
                morceaux_.append((debut, d, i))
            debut = max(debut, f)
        if fin - debut >= 0.3:
            morceaux_.append((debut, fin, sum(d < debut for d, _ in dits)))
    # Une parole continue tient aussi dans la fenêtre
    morceaux_ = [
        (a, min(f, a + FENETRE_S), n) for d, f, n in morceaux_ for a in np.arange(d, f, FENETRE_S).tolist() if a < f
    ]
    sortie: list[tuple[float, float]] = []
    groupe: list[tuple[float, float, int]] = []
    for m in [*morceaux_, None]:
        if groupe and (m is None or m[2] != groupe[0][2] or m[1] - groupe[0][0] > FENETRE_S):
            if sum(f - d for d, f, _ in groupe) >= MANQUE_S:
                sortie.append((groupe[0][0], groupe[-1][1]))
            groupe = []
        if m:
            groupe.append(m)
    return sortie


def _couper(s: Segment, instant: float) -> list[Segment]:
    """Un segment peut enjamber le passage sauté : coupé là, la suite reste après ce qui a été retrouvé."""
    avant = tuple(m for m in s.mots if m[0] < instant)
    apres = s.mots[len(avant) :]
    if not avant or not apres or "".join(m[2] for m in s.mots).strip() != s.texte:
        return [s]
    # Un mot étiré jusqu'à la suite est le signe du saut : sa vraie fin est avant
    d, f, mot = avant[-1]
    avant = (*avant[:-1], (d, min(f, d + 1.5), mot))
    return [Segment(g[0][0], g[-1][1], "".join(m[2] for m in g).strip(), g) for g in (avant, apres)]


def completer(
    segments: list[Segment], paroles: Sequence[tuple[float, float]], son: Any, lire: Callable[[Any], list[Segment]]
) -> list[Segment]:
    """Relit une fois, seul, chaque passage parlé resté sans texte. Whisper saute parfois plusieurs phrases."""
    ajouts: list[Segment] = []
    for d, f in trous(paroles, segments):
        a = max(0.0, d - 0.3)
        avant = len(ajouts)
        for s in lire(son[int(a * FREQUENCE) : int((f + 0.3) * FREQUENCE)]):
            mots = tuple((x + a, y + a, m) for x, y, m in s.mots)
            ajouts.append(Segment(s.debut + a, s.fin + a, s.texte, mots))
        if len(ajouts) > avant:
            segments = [x for s in segments for x in _couper(s, d)]
    return sorted([*segments, *ajouts], key=lambda s: s.debut) if ajouts else segments


SOURD = 0.005  # niveau de parole en dessous duquel la détection de parole commence à rater des phrases


def remonter(bloc: Any) -> Any:
    """Remet à niveau un son presque muet. Un son normal n'est pas touché : la mesure n'y montre aucun gain."""
    trames = bloc[: len(bloc) // 480 * 480].reshape(-1, 480)  # 30 ms
    if not len(trames):
        return bloc
    # La seconde et demie la plus forte sur cinq minutes : qui parle peu ne doit pas passer pour muet
    niveau = float(np.percentile(np.sqrt(np.square(trames).mean(axis=1)), 99.5))
    if not 0 < niveau < SOURD:
        return bloc
    return (bloc * min(0.1 / niveau, 0.9 / float(np.abs(bloc).max()), 100)).astype(np.float32)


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


_ABREGE = re.compile(r"\s*(?:mme|mlle|mrs?|ms|dr|pr|st|[a-z])\.$", re.I)  # « M. Exemple » : pas une fin de phrase


def _phrases(s: Segment) -> list[Segment]:
    """Coupe un segment après chaque fin de phrase : deux personnes peuvent s'y suivre."""
    if "".join(m[2] for m in s.mots).strip() != s.texte:
        return [s]
    sortie, debut = [], 0
    for i, m in enumerate(s.mots):
        if i == len(s.mots) - 1 or (
            m[2].rstrip().endswith((".", "?", "!", "…")) and not _ABREGE.match(m[2]) and i - debut >= 1
        ):
            groupe = s.mots[debut : i + 1]
            sortie.append(Segment(groupe[0][0], groupe[-1][1], "".join(x[2] for x in groupe).strip()))
            debut = i + 1
    return sortie


def en_repliques(segments: list[Segment], decalage: float) -> list[Replique]:
    """Une réplique par phrase, filtrée. Elles sont réunies en paragraphes à la fin (voir reunir)."""
    sortie = []
    for s in segments:
        texte = sans_repetition(s.texte)
        if est_une_invention(texte, s.fin - s.debut):
            continue
        for p in _phrases(s) if texte == s.texte else [Segment(s.debut, s.fin, texte)]:
            sortie.append(Replique(round(p.debut + decalage, 2), INTERVENANT, p.texte, round(p.fin + decalage, 2)))
    return sortie


def reunir(phrases: Sequence[Replique]) -> list[Replique]:
    """Paragraphes : une pause de plus d'une seconde, ou une autre voix, en ouvre un nouveau."""
    sortie: list[Replique] = []
    for r in phrases:
        avant = sortie[-1] if sortie else None
        if (
            avant
            and avant.intervenant == r.intervenant
            and r.debut - (avant.fin or avant.debut) < 1.0
            and len(avant.texte) + len(r.texte) < 400
        ):
            sortie[-1] = Replique(avant.debut, avant.intervenant, f"{avant.texte} {r.texte}", r.fin)
        else:
            sortie.append(r)
    return sortie


def separer(empreintes: voix.Empreintes, pcm: Path, phrases: Sequence[Replique], nom: str) -> list[Replique]:
    """Un nom provisoire par voix : « Intervenant 1 ». Une seule voix trouvée : on ne prétend rien."""
    son = np.memmap(pcm, dtype=np.int16, mode="r")
    numeros = voix.attribuer(empreintes, son, [(r.debut, r.fin or r.debut) for r in phrases])
    if len(set(numeros)) < 2:
        return list(phrases)
    return [Replique(r.debut, f"{nom} {n}", r.texte, r.fin) for r, n in zip(phrases, numeros, strict=True)]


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
        bloc = remonter(np.asarray(son[a:b], dtype=np.float32) / 32768)
        segments, trouvee = moteur.transcrire(bloc, langue, vocabulaire)
        # Langue reconnue sur le premier morceau qui contient de la parole, puis gardée
        if segments and not langue:
            langue = trouvee
        enregistrer(i, len(decoupe), en_repliques(segments, a / FREQUENCE), langue or "")
