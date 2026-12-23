"""Répondeur sur les réunions fictives de la démonstration : 16 questions avec réponse, 8 sans.

Une réponse est juste si une des phrases montrées est celle attendue. Sans IA, puis avec.
Les questions ont été écrites avec les réunions sous les yeux : un usage réel sera plus difficile.

Usage : python tests/evals/eval_reponses.py [--ia URL MODELE]
"""

import argparse
import json
import sys
from pathlib import Path

ICI = Path(__file__).parent
sys.path.insert(0, str(ICI.parent))

from lowsper_hub.agents.client import ClientOpenAI  # noqa: E402
from lowsper_hub.agents.repondeur import Passage, proches, repondre  # noqa: E402
from lowsper_hub.ingestion.notes import lire_note  # noqa: E402

a = argparse.ArgumentParser()
a.add_argument("--ia", nargs=2, metavar=("URL", "MODELE"))
o = a.parse_args()
passages = []
for f in sorted((ICI.parents[1] / "demo/notes").glob("*.md"), reverse=True):
    s = lire_note(f.read_text("utf-8"), f.name)
    passages += [Passage("reunion", f.name, i, f"{s.titre} {s.date}", r.texte) for i, r in enumerate(s.repliques)]
questions = json.loads((ICI / "questions.json").read_text("utf-8"))["questions"]
for nom, client in [("sans IA", None)] + ([(o.ia[1], ClientOpenAI(*o.ia, False, 900))] if o.ia else []):
    justes = fausses = muettes = silences = inventees = pistes = 0
    for x in questions:
        trouves, _ = repondre(client, x["q"], passages, "fr", lambda _: None)
        bonne = any(p.texte.startswith(d) for p in trouves for d in x["attendu"])
        if x["attendu"]:
            justes, fausses, muettes = justes + bonne, fausses + (bool(trouves) and not bonne), muettes + (not trouves)
        else:
            silences, inventees = silences + (not trouves), inventees + bool(trouves)
        if x["attendu"] and not trouves:
            pistes += any(p.texte.startswith(d) for p in proches(x["q"], passages) for d in x["attendu"])
        if not bonne and (trouves or x["attendu"]):
            print(f"  {nom} | {x['q']} | {trouves[0].texte if trouves else '(je ne trouve pas)'}")
    n, vide = justes + fausses + muettes, silences + inventees
    print(f"{nom} : {justes}/{n} justes, {fausses} à côté, {muettes} « je ne trouve pas »")
    print(f"  dont {pistes} où la réponse est dans les passages proches")
    print(f"  questions sans réponse possible : {silences}/{vide} bien laissées sans réponse")
