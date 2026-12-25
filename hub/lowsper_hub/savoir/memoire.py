"""Ce que les réunions disent ensemble, calculé à la demande : aucun travail de fond, aucune table à tenir."""

import sqlite3
from typing import Any

from ..acces import espaces, reunions, savoir
from ..acces.contexte import Contexte, Introuvable
from ..acces.propositions import cle
from . import liens

MAXIMUM = 400  # fiches comparées, les plus récentes


def memoire(c: sqlite3.Connection, ctx: Contexte, eid: str) -> dict[str, Any]:
    ecartes = savoir.ecartes(c, ctx, eid)
    fiches = sorted(savoir.lister(c, ctx, eid), key=lambda f: str(f["date"]), reverse=True)
    decisions = [f for f in fiches if f["type"] == "decision"][:MAXIMUM]
    ouvertes = [f for f in fiches if f["statut"] == "ouverte"][:MAXIMUM]
    groupes = liens.recurrences(ouvertes)
    revient = [{"fiches": g, "cle": cle("revient", *sorted(f["chemin"] for f in g))} for g in groupes]
    return {
        "remplace": [r for r in liens.remplacements(decisions) if r["cle"] not in ecartes][:10],
        "tenues": [
            *_repondues([f for f in ouvertes if f["type"] == "question"], decisions, ecartes),
            *_tenues(c, ctx, eid, [f for f in ouvertes if f["type"] == "action"], ecartes),
        ][:10],
        "revient": [r for r in revient if r["cle"] not in ecartes][:10],
    }


REUNIONS_RELUES = 30  # réunions du projet relues à la demande, les plus récentes


def suite(c: sqlite3.Connection, ctx: Contexte, eid: str, chemin: str) -> list[dict[str, Any]]:
    """En a-t-on reparlé ? Les passages des réunions suivantes les plus proches de cette fiche.

    Une aide à la recherche, pas une affirmation : la personne qui demande lit et juge.
    """
    f = next((x for x in savoir.lister(c, ctx, eid) if x["chemin"] == chemin), None)
    if f is None:
        raise Introuvable
    # Celles d'avant ne sont pas montrées, mais disent quels mots sont courants dans ce projet
    voisines = [r for r in reunions.lister(c, ctx, eid) if liens.meme_projet(f, r)][:REUNIONS_RELUES]
    passages = [
        {
            "reunion_id": r["id"],
            "reunion": r["titre"],
            "date": r["date"],
            "rang": x["rang"],
            "texte": x["texte"],
            "apres": str(r["date"] or "") > str(f["date"]) and r["id"] != f["reunion_id"],
        }
        for r in voisines
        for x in reunions.repliques(c, ctx, str(r["id"]))
    ]
    return [{k: v for k, v in x.items() if k != "apres"} for x in liens.proches(str(f["titre"]), passages)]


def _repondues(
    questions: list[dict[str, Any]], decisions: list[dict[str, Any]], ecartes: set[str]
) -> list[dict[str, Any]]:
    sortie = []
    for r in liens.reponses(questions, decisions):
        d, q = r["decision"], r["action"]
        passage = {"reunion_id": d["reunion_id"], "rang": d["rang"], "texte": d["titre"], "date": d["date"],
                   "reunion": d["reunion"].strip("[]")}  # fmt: skip
        identifiant = cle("repondue", q["chemin"], d["chemin"])
        if identifiant not in ecartes:
            sortie.append({"action": q, "passage": passage, "cle": identifiant})
    return sortie


def _tenues(
    c: sqlite3.Connection, ctx: Contexte, eid: str, actions: list[dict[str, Any]], ecartes: set[str]
) -> list[dict[str, Any]]:
    p = liens.poids(liens.cles(a["titre"]) for a in actions)
    dates: dict[str, dict[str, Any] | None] = {}
    sortie = []
    for a in actions:
        mots = sorted(liens.cles(a["titre"]))
        candidates = []
        for t in espaces.chercher(c, ctx, eid, mots, tous=False, limite=60, genre="reunion"):
            rid = str(t["objet"])
            if rid not in dates:
                try:
                    dates[rid] = dict(reunions.lire(c, ctx, rid))
                except Introuvable:
                    dates[rid] = None
            r = dates[rid]
            if r and rid != a["reunion_id"] and str(r["date"] or "") > str(a["date"]):
                candidates.append(
                    {"reunion_id": rid, "rang": t["rang"], "texte": t["texte"],
                     "reunion": r["titre"], "date": r["date"]}
                )  # fmt: skip
        if trouve := liens.annonce(a, candidates, p):
            identifiant = cle("tenue", a["chemin"], trouve["reunion_id"], trouve["texte"])
            if identifiant not in ecartes:
                sortie.append({"action": a, "passage": trouve, "cle": identifiant})
    return sortie
