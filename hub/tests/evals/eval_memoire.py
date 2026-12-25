"""Mesure de ce que montre le Hub après une réunion, puis d'une réunion à l'autre : oublis, liens. Sans IA.

Jeu : reunions-suivies.json, écrit par un agent qui n'avait pas lu les règles. « reglage » est la moitié qui sert
à les régler ; « final » est l'autre moitié, à ne pas lire et à ne jamais utiliser pour régler quoi que ce soit.

La personne simulée est parfaite : elle garde les éléments de la référence, rejette le reste, ajoute ce qui
manque, et répond juste à chaque question. Les liens sont donc mesurés seuls, sans les erreurs d'extraction.

Usage : python tests/evals/eval_memoire.py [--moitie reglage|final] [--detail]
"""

import argparse
import itertools
import json
import sys
import tempfile
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parents[1] / "integration"))
from test_validation import Banc

from lowsper_hub.extraction.regles import normaliser

JEU = Path(__file__).parent / "reunions-suivies.json"
TYPES = ("decision", "action", "question", "risque")


def pareil(a, b):
    a, b = normaliser(a), normaliser(b)
    return bool(a and b) and (a in b or b in a)


def relire(b, r, t, detail):
    """Une réunion importée puis triée. Rend les chemins des fiches par phrase de la référence."""
    b.importer(f"{r['id']}.md", r["titre"], [tuple(x) for x in r["repliques"]], date=r["date"], projet=r["projet"])
    liste = b.a("GET", f"/espaces/{b.e}/reunions", 200)["reunions"]
    rid = next(x["id"] for x in liste if x["titre"] == r["titre"] and x["date"] == r["date"])
    vue = b.a("GET", f"/reunions/{rid}", 200)
    reference = r["elements"]
    proposees = [p for p in vue["propositions"] if p["type"] in TYPES]
    sue = [
        e
        for e in reference
        if any(p["rang"] == e["replique"] and pareil(p["citation"], e["phrase"]) for p in proposees)
    ]
    manquees = [e for e in reference if e not in sue]
    montres = [
        e
        for e in manquees
        if any(o["rang"] == e["replique"] and pareil(o["texte"], e["phrase"]) for o in vue["oublies"])
    ]
    t["reference"] += len(reference)
    t["proposees"] += len(proposees)
    t["retrouvees"] += len(sue)
    t["montrees"] += len(vue["oublies"])
    t["oublis_utiles"] += len(montres)
    if detail:
        for e in manquees:
            print("  MONTRÉ " if e in montres else "  MANQUÉ ", e["type"], "|", e["phrase"])
        for o in vue["oublies"]:
            if not any(o["rang"] == e["replique"] and pareil(o["texte"], e["phrase"]) for e in reference):
                print("  BRUIT  ", o["texte"])
    choix = []
    for p in proposees:
        bon = any(
            p["rang"] == e["replique"] and pareil(p["citation"], e["phrase"]) and p["type"] == e["type"]
            for e in reference
        )
        choix.append({"id": p["id"], "version": p["version"], "decision": "valider" if bon else "rejeter",
                      "motif": None if bon else "faux"})  # fmt: skip
    if choix:
        b.a("POST", f"/reunions/{rid}/relecture", 200, json={"decisions": choix})
    for e in reference:
        gardes = b.a("GET", f"/reunions/{rid}", 200)["propositions"]
        deja = any(
            p["type"] == e["type"]
            and p["etat"] != "rejetee"
            and p["rang"] == e["replique"]
            and pareil(p["citation"], e["phrase"])
            for p in gardes
        )
        if not deja:
            corps = {"rang": e["replique"], "texte": e["phrase"], "type": e["type"]}
            pid = b.a("POST", f"/reunions/{rid}/elements", 201, json=corps)["id"]
            p = next(x for x in b.a("GET", f"/reunions/{rid}", 200)["propositions"] if x["id"] == pid)
            if p["etat"] == "controlee":
                b.decider(p)
    b.hub.travailler()


def cartes(b):
    m = b.a("GET", f"/espaces/{b.e}/memoire", 200)
    for r in m["remplace"]:
        yield "remplace", (r["ancienne"]["titre"], r["nouvelle"]["titre"]), r
    for r in m["tenues"]:
        genre = "repondue" if r["action"]["type"] == "question" else "tenue"
        yield genre, (r["action"]["titre"], r["passage"]["texte"]), r
    for r in m["revient"]:
        yield "revient", tuple(f["titre"] for f in r["fiches"]), r


def juste(genre, textes, liens):
    """Le lien de la référence que cette carte montre, ou None."""
    for i, x in enumerate(liens):
        if x["type"] == "revient" and genre == "revient":
            if sum(any(pareil(y, e[1]) for e in x["elements"]) for y in textes) >= 2:
                return i
        elif x["type"] == genre:
            a, c = (x["ancienne"], x["nouvelle"]) if genre == "remplace" else (x["action"], x["passage"])
            if pareil(textes[0], a[1]) and pareil(textes[1], c[1]):
                return i
    return None


def repondre(b, genre, carte, bon):
    if not bon or genre == "revient":
        b.a("POST", f"/espaces/{b.e}/memoire/ecarter", 204, json={"cle": carte["cle"]})
    elif genre == "remplace":
        corps = {"ancienne": carte["ancienne"]["chemin"], "nouvelle": carte["nouvelle"]["chemin"]}
        b.a("POST", f"/espaces/{b.e}/memoire/remplacer", 204, json=corps)
    else:
        b.a("POST", f"/espaces/{b.e}/statut", 204, json={"chemin": carte["action"]["chemin"], "statut": "faite"})


def mesurer(jeu, projets, detail):
    t, trouves, montres = Counter(), set(), Counter()
    liens = [x for x in jeu["liens"] if (x.get("elements") or [x.get("ancienne") or x["action"]])[0][0][:2] in projets]
    with tempfile.TemporaryDirectory() as d:
        b = Banc(Path(d))
        for r in sorted((r for r in jeu["reunions"] if r["id"][:2] in projets), key=lambda r: r["date"]):
            relire(b, r, t, detail)
            for _ in range(5):  # une réponse peut découvrir la carte suivante
                vues = list(cartes(b))
                for genre, textes, carte in vues:
                    i = juste(genre, textes, liens)
                    montres[genre] += 1
                    if i is not None:
                        trouves.add(i)
                        montres[f"{genre} juste"] += 1
                    if detail:
                        print("  JUSTE" if i is not None else "  FAUX ", genre, *(f"\n      {x}" for x in textes))
                    repondre(b, genre, carte, i is not None)
                b.hub.travailler()
                if not vues:
                    break
        chemins = {
            (f["reunion_id"], normaliser(f["titre"])): f["chemin"] for f in b.a("GET", f"/espaces/{b.e}/fiches", 200)
        }
        vues = {(r["titre"], r["date"]): r["id"] for r in b.a("GET", f"/espaces/{b.e}/reunions", 200)["reunions"]}
        ids = {r["id"]: vues.get((r["titre"], r["date"])) for r in jeu["reunions"]}
        dites = {
            (ids[r["id"]], n): " ".join(x[1].split()) for r in jeu["reunions"] for n, x in enumerate(r["repliques"])
        }
        for x in liens:
            e = x.get("elements") or [x.get("ancienne") or x["action"], x.get("nouvelle") or x["passage"]]
            for (rid, phrase), (_, plus_tard) in itertools.pairwise(e):
                t["suites"] += 1
                chemin = chemins.get((ids[rid], normaliser(phrase)))
                lus = b.a("GET", f"/espaces/{b.e}/suite", 200, params={"chemin": chemin}) if chemin else []
                t["sans fiche"] += chemin is None
                t["suites trouvees"] += any(plus_tard in dites.get((y["reunion_id"], y["rang"]), "") for y in lus)
    if detail:
        for i, x in enumerate(liens):
            if i not in trouves:
                print("  LIEN MANQUÉ", x["type"], *(f"\n      {v}" for k, v in x.items() if k != "type"))
    return t, liens, trouves, montres


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--moitie", choices=("reglage", "final"), default="reglage")
    a.add_argument("--detail", action="store_true")
    o = a.parse_args()
    if o.detail and o.moitie == "final":
        a.error("la moitié finale ne se lit pas")
    projets = ("p1", "p2") if o.moitie == "reglage" else ("p3", "p4")
    t, liens, trouves, montres = mesurer(json.loads(JEU.read_text("utf-8")), projets, o.detail)
    print(f"Moitié « {o.moitie} » : {t['reference']} éléments de référence")
    print(f"  proposés par les règles : {t['retrouvees']} retrouvés, {t['proposees']} proposés")
    oublies = t["reference"] - t["retrouvees"]
    print(f"  oubliés : {oublies}, dont {t['oublis_utiles']} montrés parmi {t['montrees']} passages")
    for genre in ("remplace", "tenue", "repondue", "revient"):
        n = {i for i, x in enumerate(liens) if x["type"] == genre}
        print(
            f"  {genre} : {len(trouves & n)} sur {len(n)}, {montres[genre]} cartes, {montres[f'{genre} juste']} justes"
        )
    print(
        f"  « En a-t-on reparlé ? » : {t['suites trouvees']} sur {t['suites']} dans l'une des trois répliques montrées"
        f" ({t['sans fiche']} sans fiche)"
    )


if __name__ == "__main__":
    main()
