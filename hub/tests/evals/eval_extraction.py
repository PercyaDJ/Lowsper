"""Mesure de l'extraction, règles seules puis règles et IA, avec la méthode de tools/test/eval-extract.mjs.

Réglage permis sur compte-rendu et compte-rendu-aveugle seulement. « --final » mesure
compte-rendu-aveugle-2, une seule fois, sans réglage ensuite, et le consigne dans resultats/.

Usage : python tests/evals/eval_extraction.py [--ia URL MODELE] [--jeu dev|aveugle] [--langue fr]
        [--final] [--liste]
"""

import argparse
import json
import re
import sys
import time
import unicodedata
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
from corpus import repliques, reunions

from lowsper_hub.agents import extracteur
from lowsper_hub.agents.client import ClientOpenAI
from lowsper_hub.extraction import elements

RESULTATS = Path(__file__).parent / "resultats"


def mots(t: str) -> list[str]:
    t = "".join(c for c in unicodedata.normalize("NFD", t.lower()) if not "\u0300" <= c <= "\u036f")
    return re.sub(r"[^a-z0-9' ]+", " ", t.replace("’", "'")).replace("'", "' ").split()


def couvre(a: str, b: str) -> float:
    ra, rb = mots(a), Counter(mots(b))
    return sum((Counter(ra) & rb).values()) / len(ra) if ra else 0


def noter(reunion, trouves):
    """Associe chaque phrase retenue à une phrase étiquetée de la même réplique (60 % des mots)."""
    marques = [{**k, "ligne": i} for i, x in enumerate(reunion["lines"]) for k in x.get("marks", [])]
    prises, lignes = set(), []
    for e in trouves:
        mieux, score = None, 0.0
        for i, k in enumerate(marques):
            if i in prises or k["ligne"] != e.rang:
                continue
            s = couvre(k["text"], e.citation) / 2 + couvre(e.citation, k["text"]) / 2
            if s > score:
                mieux, score = i, s
        if mieux is not None and score >= 0.6:
            prises.add(mieux)
            lignes.append((e, marques[mieux]))
        else:
            lignes.append((e, None))
    return lignes, [k for i, k in enumerate(marques) if i not in prises and k["kind"] != "neutral"], marques


def bilan(jeux, extraire, seulement=lambda e: True):
    t = Counter()
    details = []
    for m in jeux:
        trouves = [e for e in extraire(m) if e.genre != "risque" and seulement(e)]
        lignes, oubliees, marques = noter(m, trouves)
        t["attendues"] += sum(k["kind"] != "neutral" for k in marques)
        for e, k in lignes:
            if k is None:
                t["fausses"] += 1
            elif k["kind"] != "neutral":
                t["retrouvees"] += 1
                t["bien_rangees"] += k["kind"] == e.genre or e.genre in k.get("also", [])
        details += [(m["id"], "FAUSSE" if k is None else "ok", e.genre, e.origine, e.citation) for e, k in lignes]
        details += [(m["id"], "OUBLIEE", k["kind"], "", k["text"]) for k in oubliees]
    retenues = t["retrouvees"] + t["fausses"]
    return {
        "attendues": t["attendues"],
        "retrouvees_pct": round(100 * t["retrouvees"] / t["attendues"], 1),
        "precision_pct": round(100 * t["retrouvees"] / retenues, 1) if retenues else None,
        "bien_rangees_pct": round(100 * t["bien_rangees"] / t["retrouvees"], 1) if t["retrouvees"] else None,
        "compte": f"{t['retrouvees']}/{t['attendues']}, {t['fausses']} fausses",
    }, details


def principal():
    a = argparse.ArgumentParser()
    a.add_argument("--ia", nargs=2, metavar=("URL", "MODELE"))
    a.add_argument("--jeu", choices=("dev", "aveugle"))
    a.add_argument("--langue", choices=("fr", "en"))
    a.add_argument("--final", action="store_true")
    a.add_argument("--liste", action="store_true")
    a.add_argument("--regles-attendues", action="store_true", help="contrôle : retrouver les chiffres du §40")
    o = a.parse_args()
    noms = {"dev": ["compte-rendu"], "aveugle": ["compte-rendu-aveugle"]}
    if o.final or o.regles_attendues:
        jeux = {"aveugle-2": reunions("compte-rendu-aveugle-2")}
    else:
        jeux = {k: reunions(*v) for k, v in noms.items() if o.jeu in (None, k)}
    cible = RESULTATS / f"aveugle-2-{o.ia[1].split(':')[0] if o.ia else 'regles'}.json"
    if o.final and cible.exists():
        sys.exit(f"{cible.name} existe : la mesure finale ne se fait qu'une fois")
    client = ClientOpenAI(o.ia[0], o.ia[1], False, 900) if o.ia else None
    traces = []
    sortie = {}
    for nom, tous in jeux.items():
        for langue in ("fr", "en"):
            js = [m for m in tous if m["lang"] == langue]
            if o.langue not in (None, langue):
                continue
            debut = time.monotonic()
            regle, _ = bilan(js, lambda m: elements.par_regles(repliques(m), None))
            sortie[f"{nom}-{langue}"] = {"regles": regle}
            if client:
                faits = {
                    m["id"]: extracteur.extraire(client, repliques(m), None, [m["lang"]], traces.append) for m in js
                }
                ia, details = bilan(js, lambda m, faits=faits: faits[m["id"]])
                # Rappel de l'IA sans les règles : les règles ont été réglées sur ces jeux, pas elle
                sortie[f"{nom}-{langue}"]["ia_seule"], _ = bilan(
                    js, lambda m, faits=faits: faits[m["id"]], lambda e: "ia" in e.origine
                )
                sortie[f"{nom}-{langue}"]["regles_et_ia"] = {**ia, "secondes": round(time.monotonic() - debut)}
                if o.liste and not o.final:
                    for d in details:
                        if d[1] != "ok" or d[3] == "ia":
                            print("  ", *d, sep=" | ")
    if o.regles_attendues:
        fr, en = sortie["aveugle-2-fr"]["regles"], sortie["aveugle-2-en"]["regles"]
        obtenu = [
            round(x) for x in (fr["retrouvees_pct"], fr["precision_pct"], en["retrouvees_pct"], en["precision_pct"])
        ]
        print("RÉSUMÉ règles seules sur aveugle-2 (fr, en) :", obtenu)
        sys.exit(obtenu != [61, 87, 73, 86])
    print(json.dumps(sortie, ensure_ascii=False, indent=1))
    if client:
        print("appels :", Counter(t.resultat for t in traces), "jetons :", sum(t.jetons[0] or 0 for t in traces),
              sum(t.jetons[1] or 0 for t in traces))  # fmt: skip
    if o.final:
        RESULTATS.mkdir(exist_ok=True)
        cible.write_text(json.dumps({"consigne": extracteur.AGENT.consigne_id, **sortie}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    principal()
