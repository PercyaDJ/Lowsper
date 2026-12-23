"""Contradicteur avec une vraie IA : voit-il les erreurs, et laisse-t-il en paix ce qui est juste ?

Sur compte-rendu et compte-rendu-aveugle. Justes : les éléments étiquetés du corpus. Faux : autant de
phrases ordinaires des mêmes réunions, présentées à tort comme décision ou action, et des actions
attribuées à une autre personne. Tirage fixe. Ces erreurs sont fabriquées : celles d'un vrai
extracteur sont plus subtiles, le taux réel de détection est donc sans doute plus bas.

Usage : python tests/evals/eval_contradicteur.py --ia URL MODELE
"""

import argparse
import random
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
from corpus import reunions

from lowsper_hub.agents.client import ClientOpenAI
from lowsper_hub.agents.contradicteur import Affirmation, par_ia
from lowsper_hub.extraction import elements

a = argparse.ArgumentParser()
a.add_argument("--ia", nargs=2, metavar=("URL", "MODELE"), required=True)
o = a.parse_args()
client = ClientOpenAI(o.ia[0], o.ia[1], False, 900)
hasard = random.Random(7)
t: Counter[str] = Counter()
durees = []
for m in reunions("compte-rendu", "compte-rendu-aveugle"):
    lignes = m["lines"]
    noms = sorted({x["who"] for x in lignes})
    lots = []

    def ajouter(nature, genre, rang, texte, qui="", lignes=lignes, lots=lots):
        autour = [f"{x['who']} : {x['text']}" for x in lignes[max(0, rang - 1) : rang + 3]]
        lots.append(Affirmation(f"{nature}:{len(lots)}", genre, texte, autour, qui))

    for i, x in enumerate(lignes):
        for k in x.get("marks", []):
            if k["kind"] == "neutral":
                continue
            qui = elements.completer(k["kind"], i, k["text"], x["who"], None, "").responsable
            ajouter("juste", k["kind"], i, k["text"], qui)
            if k["kind"] == "action" and qui in noms and len(noms) > 1:
                ajouter("mauvais_nom", "action", i, k["text"], hasard.choice([n for n in noms if n != qui]))
    ordinaires = [(i, x["text"]) for i, x in enumerate(lignes) if not x.get("marks") and len(x["text"]) > 25]
    for i, texte in hasard.sample(ordinaires, min(len(ordinaires), 8)):
        ajouter("ordinaire", hasard.choice(["decision", "action"]), i, texte)
    hasard.shuffle(lots)
    debut = time.monotonic()
    vus = {cle for cle, _ in par_ia(client, lots, m["lang"], lambda x: t.update([f"appel_{x.resultat}"]))}
    durees.append(time.monotonic() - debut)
    for x in lots:
        nature = x.cle.split(":")[0]
        t[nature] += 1
        t[f"{nature}_signale"] += x.cle in vus
for nature, libelle in (
    ("juste", "éléments justes signalés à tort"),
    ("ordinaire", "phrases ordinaires signalées"),
    ("mauvais_nom", "mauvais responsables signalés"),
):
    n, v = t[nature], t[f"{nature}_signale"]
    print(f"{libelle:36} {v:3}/{n:3} = {100 * v / n:.0f} %")
print(f"{sum(durees) / len(durees):.0f} s par réunion ; appels : { {k: v for k, v in t.items() if 'appel' in k} }")
