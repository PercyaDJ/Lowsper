"""Qui parle : sépare les voix d'une même réunion, sans savoir à qui elles sont.

Méthode reprise de app/js/speakers.js : une empreinte (256 nombres, WeSpeaker) toutes les secondes, puis
un regroupement de toutes les empreintes. Les empreintes vivent en mémoire le temps du calcul : elles ne
sont ni écrites, ni comparées d'une réunion à l'autre. Les noms, c'est une personne qui les donne.
"""

from collections.abc import Sequence
from pathlib import Path
from typing import Any, Protocol

import numpy as np

from ..ingestion.audio import FREQUENCE

FENETRE = 2.0
PAS = 1.0
PROLONGE = 0.6  # similarité pour prolonger un tour de parole
TOURS_MAX = 400  # au-delà, seuls les plus longs font les groupes : calcul borné
VOIX_MAX = 12
NETTETE_MIN = 0.12  # sous ce seuil, aucun découpage n'est net : une seule voix
MEME_VOIX = 0.7  # deux groupes plus proches que cela sont une même personne
VOIX_MIN_S, VOIX_MIN_PART = 8.0, 0.02  # plus brève, une voix rejoint la plus proche
COURTE = 0.8  # phrase trop brève pour une empreinte
PAUSE = 1.0
SILENCE = 0.002

Tableau = Any


class Empreintes(Protocol):
    def calculer(self, son: Tableau) -> Tableau: ...


def _filtres() -> Tableau:
    """80 filtres triangulaires sur l'échelle mel, comme Kaldi."""

    def mel(f: Tableau) -> Tableau:
        return 1127.0 * np.log1p(f / 700.0)

    bornes = np.linspace(mel(np.float64(20.0)), mel(np.float64(FREQUENCE / 2)), 82)
    f = mel(np.arange(257) * FREQUENCE / 512)[None, :]
    g, c, d = bornes[:-2, None], bornes[1:-1, None], bornes[2:, None]
    m = np.maximum(0, np.minimum((f - g) / (c - g), (d - f) / (d - c)))
    m[:, 256] = 0
    return m.T


class WeSpeaker:
    def __init__(self, dossier: Path, coeurs: int = 0) -> None:
        import onnxruntime

        o = onnxruntime.SessionOptions()
        o.intra_op_num_threads = coeurs
        fichier = str(dossier / "onnx" / "model_quantized.onnx")
        self._modele = onnxruntime.InferenceSession(fichier, o, providers=["CPUExecutionProvider"])
        self._mel = _filtres()
        self._hamming = 0.54 - 0.46 * np.cos(2 * np.pi * np.arange(400) / 399)

    def _spectre(self, son: Tableau) -> Tableau:
        trames = np.lib.stride_tricks.sliding_window_view(son.astype(np.float64) * 32768, 400)[::160]
        trames = trames - trames.mean(axis=1, keepdims=True)
        avant = np.concatenate([trames[:, :1], trames[:, :-1]], axis=1)
        puissance = np.abs(np.fft.rfft((trames - 0.97 * avant) * self._hamming, 512)) ** 2
        s = np.log(np.maximum(puissance @ self._mel, 1.1920929e-07))
        return (s - s.mean(axis=0)).astype(np.float32)

    def calculer(self, son: Tableau) -> Tableau:
        return _norme(self._modele.run(None, {"input_features": self._spectre(son)[None]})[0][0])


def _norme(v: Tableau) -> Tableau:
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)


def fenetres(paroles: Sequence[tuple[float, float]]) -> list[tuple[float, float]]:
    """Fenêtres de deux secondes, calées dans chaque phrase : à cheval sur deux personnes, une empreinte
    ne ressemble à aucune des deux et fait apparaître une voix de trop."""
    sortie = []
    for a, b in paroles:
        if b - a < COURTE:
            continue
        if b - a <= FENETRE:
            sortie.append((a, b))
            continue
        n = int((b - a - FENETRE) / PAS + 0.01) + 1
        sortie += [(a + i * PAS, a + i * PAS + FENETRE) for i in range(n)]
        if b - sortie[-1][1] > 0.3:
            sortie.append((b - FENETRE, b))
    return sortie


def attribuer(empreintes: Empreintes, son: Tableau, paroles: Sequence[tuple[float, float]]) -> list[int]:
    """Numéro de voix de chaque phrase (début, fin), dans l'ordre d'apparition ; que des 1 si rien ne se distingue."""
    gardees, traits = [], []
    for a, b in fenetres(paroles):
        bloc = np.asarray(son[int(a * FREQUENCE) : int(b * FREQUENCE)], dtype=np.float32) / 32768
        if len(bloc) >= COURTE * FREQUENCE * 0.9 and float(np.sqrt(np.square(bloc).mean())) > SILENCE:
            gardees.append((a, b))
            traits.append(empreintes.calculer(bloc))
    if not traits:
        return [1] * len(paroles)
    groupes = regrouper(np.array(gardees), np.array(traits))
    bornes = np.array(gardees)
    brutes = []
    for a, b in paroles:
        commun = np.minimum(b, bornes[:, 1]) - np.maximum(a, bornes[:, 0])
        votes: dict[int, float] = {}
        for i in np.flatnonzero(commun > 0):
            votes[groupes[i]] = votes.get(groupes[i], 0.0) + float(commun[i])
        # Trop courte pour une empreinte (« Oui. ») : la voix la plus proche dans le temps
        brutes.append(max(votes, key=lambda g: votes[g]) if votes else groupes[int(commun.argmax())])
    noms: dict[int, int] = {}
    return [noms.setdefault(g, len(noms) + 1) for g in brutes]


def regrouper(bornes: Tableau, traits: Tableau) -> list[int]:
    """Groupe de chaque empreinte. bornes : (début, fin) de chaque fenêtre."""
    durees = bornes[:, 1] - bornes[:, 0]
    tours: list[list[int]] = []
    sommes: list[Tableau] = []
    for i, e in enumerate(traits * durees[:, None]):
        if tours and bornes[i, 0] - bornes[i - 1, 1] <= PAUSE and float(_norme(sommes[-1]) @ traits[i]) >= PROLONGE:
            tours[-1].append(i)
            sommes[-1] = sommes[-1] + e
        else:
            tours.append([i])
            sommes.append(e.astype(np.float64))
    s = np.array(sommes)
    poids = np.array([durees[t].sum() for t in tours])
    # Réunion très longue : les tours les plus longs font les groupes, les autres rejoignent le plus proche
    base = np.sort(np.argsort(-poids, kind="stable")[:TOURS_MAX])
    de_base = _fusionner(_choisir(s[base], poids[base]), s[base])
    if len(base) == len(tours):
        groupes = de_base
    else:
        noms = np.unique(de_base)
        centres = _norme(np.array([s[base][de_base == g].sum(axis=0) for g in noms]))
        groupes = noms[(_norme(s) @ centres.T).argmax(axis=1)]
        groupes[base] = de_base
    sortie = [0] * len(traits)
    for tour, g in zip(tours, groupes, strict=True):
        for i in tour:
            sortie[i] = int(g)
    return sortie


def _arbre(s: Tableau, poids: Tableau) -> list[tuple[int, int]]:
    """Fusions successives des deux groupes les plus proches (lien moyen)."""
    d, w = s @ s.T, poids.copy()
    np.fill_diagonal(d, -np.inf)
    sim = d / np.outer(w, w)
    fusions = []
    for _ in range(len(s) - 1):
        a, b = sorted(divmod(int(sim.argmax()), len(s)))
        d[a] += d[b]
        d[:, a] = d[a]
        w[a] += w[b]
        d[a, a] = -np.inf
        d[b], d[:, b] = -np.inf, -np.inf
        sim[a] = d[a] / (w[a] * w)
        sim[:, a] = sim[a]
        sim[b], sim[:, b] = -np.inf, -np.inf
        fusions.append((a, b))
    return fusions


def _choisir(s: Tableau, poids: Tableau) -> Tableau:
    """Le découpage le plus net, de 2 à 12 voix qui parlent assez longtemps. Aucun n'est net : une voix."""
    n = len(s)
    fusions = _arbre(s, poids)
    mini = max(VOIX_MIN_S, VOIX_MIN_PART * float(poids.sum()))
    unite = _norme(s)
    distance = 1 - unite @ unite.T
    np.fill_diagonal(distance, 0)
    meilleur, nettete, vus = np.zeros(n, dtype=int), NETTETE_MIN, set()
    for combien in range(1, n + 1):
        lab = np.arange(n)
        for a, b in fusions[: n - combien]:
            lab[lab == lab[b]] = lab[a]
        lab, k = _absorber(np.unique(lab, return_inverse=True)[1], s, poids, mini)
        if k > VOIX_MAX:
            break
        if k < 2 or k in vus:
            continue
        vus.add(k)
        if (x := _nettete(distance, lab, k, poids)) > nettete:
            meilleur, nettete = lab, x
    return meilleur


def _absorber(lab: Tableau, s: Tableau, poids: Tableau, mini: float) -> tuple[Tableau, int]:
    """Les groupes trop brefs (bruit, rires, paroles mêlées) rejoignent la voix la plus proche."""
    membre = np.eye(int(lab.max()) + 1)[lab]
    w, sommes = membre.T @ poids, membre.T @ s
    grands = np.flatnonzero(w >= mini)
    if not len(grands):
        return np.zeros_like(lab), 1
    vers = (sommes @ sommes[grands].T / np.outer(w, w[grands])).argmax(axis=1)
    vers[grands] = np.arange(len(grands))
    return vers[lab], len(grands)


def _nettete(distance: Tableau, lab: Tableau, k: int, poids: Tableau) -> float:
    """Silhouette pondérée : chaque tour ressemble-t-il plus à sa voix qu'à la voisine ?"""
    membre = np.eye(k)[lab] * poids[:, None]
    total, w = distance @ membre, np.tile(membre.sum(axis=0), (len(lab), 1))
    ligne = np.arange(len(lab))
    w[ligne, lab] -= poids
    seul = w[ligne, lab] <= 0
    moyenne = total / np.maximum(w, 1e-9)
    sienne = moyenne[ligne, lab].copy()
    moyenne[ligne, lab] = np.inf
    autre = moyenne.min(axis=1)
    score = (autre - sienne) / np.maximum(np.maximum(autre, sienne), 1e-9)
    return float((score * poids)[~seul].sum() / max(poids[~seul].sum(), 1e-9))


def _fusionner(lab: Tableau, s: Tableau) -> Tableau:
    """Deux groupes presque identiques sont une même personne, coupée en deux par son intonation."""
    lab = lab.copy()
    while len(ids := np.unique(lab)) > 1:
        c = _norme(np.array([s[lab == i].sum(axis=0) for i in ids]))
        proche = c @ c.T
        np.fill_diagonal(proche, -1)
        a, b = divmod(int(proche.argmax()), len(ids))
        if proche[a, b] < MEME_VOIX:
            break
        lab[lab == ids[b]] = ids[a]
    return lab
