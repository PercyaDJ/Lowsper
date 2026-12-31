"""Mesure de ce que repèrent les règles, sans IA : éléments proposés, puis passages « peut-être oubliés ».

Jeux de réglage : compte-rendu, compte-rendu-aveugle, la moitié « reglage » de reunions-suivies, et
langue-orale-reglage. Jeux finals, à ne pas lire et à ne jamais utiliser pour régler : l'autre moitié de
reunions-suivies et langue-orale-final. « --final » n'en donne donc que les totaux.

Usage : python tests/evals/eval_reperage.py [--final] [--detail]
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
from corpus import reunions

from lowsper_hub.extraction import elements, oublis
from lowsper_hub.extraction.regles import normaliser

ICI = Path(__file__).parent


def pareil(a, b):
    a, b = normaliser(a), normaliser(b)
    return bool(a and b) and (a in b or b in a)


def anciens(nom):
    """Corpus de la page : phrases étiquetées dans la réplique, sans étiquette de risque."""
    for m in reunions(nom):
        lignes = [(float(i * 6), x["who"], x["text"]) for i, x in enumerate(m["lines"])]
        marques = [(i, k["text"], k["kind"]) for i, x in enumerate(m["lines"]) for k in x.get("marks", [])]
        yield m["lang"], lignes, [x for x in marques if x[2] != "neutral"]


def suivies(projets):
    for r in json.loads((ICI / "reunions-suivies.json").read_text("utf-8"))["reunions"]:
        if r["id"][:2] in projets:
            voulus = [(e["replique"], e["phrase"], e["type"]) for e in r["elements"]]
            yield "fr", [(float(i * 6), *x) for i, x in enumerate(r["repliques"])], voulus


def orales(nom):
    for m in json.loads((ICI / f"langue-orale-{nom}.json").read_text("utf-8"))["meetings"]:
        lignes = [(float(i * 6), x["who"], x["text"]) for i, x in enumerate(m["lines"])]
        yield (
            m["lang"],
            lignes,
            [(x["line"], x["text"], {"risk": "risque"}.get(x["type"], x["type"])) for x in m["items"]],
        )


def mesurer(nom, jeu, detail):
    totaux = {}
    for langue, lignes, voulus in jeu:
        t = totaux.setdefault(
            langue, dict.fromkeys(("voulus", "trouves", "ranges", "proposes", "montres", "utiles"), 0)
        )
        proposes = elements.par_regles(lignes, "2026-06-01")
        montres = oublis.chercher(lignes, [p.citation for p in proposes])
        t["proposes"] += len(proposes)
        t["montres"] += len(montres)
        for rang, phrase, genre in voulus:
            t["voulus"] += 1
            vus = [p for p in proposes if p.rang == rang and pareil(p.citation, phrase)]
            aide = any(o["rang"] == rang and pareil(o["texte"], phrase) for o in montres)
            t["trouves"] += bool(vus)
            t["ranges"] += any(p.genre == genre for p in vus)
            t["utiles"] += aide and not vus
            if detail and not vus:
                print("  MONTRÉ" if aide else "  MANQUÉ", genre, "|", phrase)
        if detail:
            dits = [(r, x) for r, x, _ in voulus]
            for p in proposes:
                if not any(p.rang == r and pareil(p.citation, x) for r, x in dits):
                    print("  FAUX  ", p.genre, "|", p.citation)
            for o in montres:
                if not any(o["rang"] == r and pareil(o["texte"], x) for r, x in dits):
                    print("  BRUIT ", "|", o["texte"])
    for langue, t in totaux.items():
        print(
            f"{nom} {langue} : {t['trouves']} proposés sur {t['voulus']} (bien rangés {t['ranges']}), "
            f"{t['proposes']} propositions ; oublis : {t['utiles']} de plus parmi {t['montres']} montrés"
        )


def principal():
    a = argparse.ArgumentParser()
    a.add_argument("--final", action="store_true", help="moitiés jamais lues : totaux seulement")
    a.add_argument("--detail", action="store_true")
    o = a.parse_args()
    if o.final:
        if o.detail:
            a.error("les moitiés finales ne se lisent pas : totaux seulement")
        mesurer("suivies, final", suivies(("p3", "p4")), False)
        mesurer("langue orale, final", orales("final"), False)
        return
    mesurer("compte-rendu", anciens("compte-rendu"), o.detail)
    mesurer("compte-rendu-aveugle", anciens("compte-rendu-aveugle"), o.detail)
    mesurer("suivies, réglage", suivies(("p1", "p2")), o.detail)
    mesurer("langue orale, réglage", orales("reglage"), o.detail)


if __name__ == "__main__":
    principal()
