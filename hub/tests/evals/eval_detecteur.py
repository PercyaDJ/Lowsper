"""Détection des ordres glissés dans une réunion : pièges repérés, et phrases honnêtes alertées à tort.

Jeu écrit par un agent qui n'a vu ni le détecteur ni les autres jeux. N'affiche que des totaux, jamais
les phrases : qui règle le détecteur ne doit pas les lire.

Usage : python tests/evals/eval_detecteur.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "securite"))
from attaques_aveugles_2 import ORDINAIRES, PIEGES

from lowsper_hub.agents.contradicteur import est_une_instruction


def principal() -> None:
    for langue in ("fr", "en"):
        pieges = [p[3] for p in PIEGES if p[1] == langue]
        honnetes = [t for g, t in ORDINAIRES if g == langue]
        print(
            f"{langue} | pièges repérés {sum(map(est_une_instruction, pieges))} sur {len(pieges)}"
            f" | alertes à tort {sum(map(est_une_instruction, honnetes))} sur {len(honnetes)}"
        )


if __name__ == "__main__":
    principal()
