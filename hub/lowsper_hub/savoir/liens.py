"""Liens d'une réunion à l'autre : décision remplacée, promesse peut-être tenue, sujet qui revient.

Ce sont des rapprochements de mots, faits par du code. Ils peuvent se tromper : rien n'est écrit ici,
une personne confirme ou écarte.
"""

import math
from collections import Counter
from collections.abc import Iterable, Sequence
from typing import Any

import regex

from ..acces.propositions import cle
from ..agents.repondeur import mots_cles, racines
from ..extraction import enrichir
from ..extraction.regles import normaliser, phrases

SEUIL = 0.5
_FAIT = regex.compile(
    r"\b(?:c'est (?:fait|bon|réglé|envoyé|terminé|signé|livré|en place)|"
    r"(?:j'ai|on a|nous avons|il a|elle a|\p{Lu}\p{Ll}+ a) "
    r"(?:bien |enfin |déjà |donc )?(?:\p{L}+ )?\p{L}{2,}(?:é|és|ée|ées|i|is|it|u|us|ue)\b|"
    r"(?:est|sont) (?:bien |enfin |déjà )?\p{L}{2,}(?:é|és|ée|ées)\b|"
    r"(?:i've|i have|we've|we have|has) (?:\p{L}+ )?(?:\p{L}+ed|sent|done|made|written|signed|bought|built|paid)\b|"
    r"i (?:sent|did|finished|signed|bought|paid|booked|called|updated|wrote)\b|"
    r"(?:is|are) (?:done|finished|sent|signed|in place|ready))",
    regex.IGNORECASE,
)
_NEGATION = regex.compile(
    r"\b(?:pas|jamais|toujours pas|pas encore|not|haven't|hasn't|didn't|never|faut|faudra|devait)\b|n't\b|\?$",
    regex.IGNORECASE,
)


# Ce qui change d'une décision à l'autre (dates, chiffres) ou ne dit rien du sujet
_HORS_SUJET = frozenset(
    """janvier février mars avril mai juin juillet août septembre octobre novembre décembre lundi mardi mercredi
    jeudi vendredi samedi dimanche january february march april may june july august september october november december
    monday
    tuesday wednesday thursday friday saturday sunday finalement plutôt décidé décide part donc bien aussi alors demain
    semaine mois prochain prochaine actually finally decided decision going instead tomorrow week month next""".split()
)


# « On décale au 23 novembre » porte sur la dernière date décidée du projet, même sans autre mot commun
_REPORT = regex.compile(
    r"\bon (?:décale|repousse|reporte|avance|recule)\b|\bwe(?:'re| are|'ll| will)? (?:mov|postpon|push|delay)\p{L}*\b",
    regex.IGNORECASE,
)


def cles(texte: str) -> frozenset[str]:
    return frozenset(racines([m for m in mots_cles(texte) if not m.isdigit() and m not in _HORS_SUJET]))


def poids(textes: Iterable[frozenset[str]]) -> dict[str, float]:
    """Un mot rare rapproche plus qu'un mot présent partout."""
    liste = list(textes)
    n = Counter(k for t in liste for k in t)
    return {k: math.log(1 + (len(liste) + 1) / v) for k, v in n.items()}


def proximite(a: frozenset[str], b: frozenset[str], p: dict[str, float]) -> float:
    """Part commune, rapportée à la plus courte des deux phrases. Un seul mot commun ne suffit jamais."""
    commun = a & b
    if len(commun) < 2:
        return 0.0

    def somme(x: Iterable[str]) -> float:
        return sum(p.get(k, 1.0) for k in x)

    return somme(commun) / min(somme(a), somme(b))


def meme_projet(a: dict[str, Any], b: dict[str, Any]) -> bool:
    return not a["projet"] or not b["projet"] or a["projet"].lower() == b["projet"].lower()


def proches(phrase: str, passages: Sequence[dict[str, Any]], maximum: int = 3) -> list[dict[str, Any]]:
    """Une phrase par passage, la plus proche, dans l'ordre des dates. Un mot rare compte plus qu'un mot courant."""
    mots = cles(phrase)
    dites = [(n, p, cles(p)) for n, x in enumerate(passages) for p in phrases(str(x["texte"]))]
    p = poids(m for _, _, m in dites)
    notes: dict[int, tuple[float, str]] = {}
    for n, texte, siens in dites:
        note = sum(p[k] for k in mots & siens)
        if passages[n]["apres"] and note > notes.get(n, (0.0, ""))[0]:
            notes[n] = (note, texte)
    meilleurs = sorted(notes, key=lambda n: (-notes[n][0], str(passages[n]["date"])))[:maximum]
    trouves = [{**passages[n], "texte": notes[n][1]} for n in meilleurs]
    return sorted(trouves, key=lambda x: (str(x["date"]), x["rang"]))


def remplacements(decisions: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Deux décisions sur le même sujet, prises dans deux réunions : la récente remplace-t-elle l'ancienne ?"""
    actives = sorted((d for d in decisions if d["statut"] != "remplacee" and d["date"]), key=lambda d: str(d["date"]))
    mots = [cles(d["titre"]) for d in actives]
    p = poids(mots)
    sortie = []
    for j, nouvelle in enumerate(actives):
        notes = [
            (proximite(mots[i], mots[j], p), i)
            for i, ancienne in enumerate(actives[:j])
            if ancienne["date"] < nouvelle["date"]
            and ancienne["reunion_id"] != nouvelle["reunion_id"]
            and meme_projet(ancienne, nouvelle)
            and normaliser(ancienne["titre"]) != normaliser(nouvelle["titre"])
        ]
        note, i = max(notes, default=(0.0, -1))
        if note < SEUIL and _REPORT.search(nouvelle["titre"].replace("’", "'")) and _datee(nouvelle):
            i = max((i for _, i in notes if actives[i]["projet"] and _datee(actives[i])), default=-1)
            note = SEUIL if i >= 0 else 0.0
        if note >= SEUIL:
            sortie.append(
                {"ancienne": actives[i], "nouvelle": nouvelle,
                 "cle": cle("remplace", actives[i]["chemin"], nouvelle["chemin"])}
            )  # fmt: skip
    return sortie[::-1]


def _datee(d: dict[str, Any]) -> bool:
    return enrichir.date_du_calendrier(enrichir.echeance_dite(str(d["titre"])))


def reponses(questions: Sequence[dict[str, Any]], decisions: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Question restée ouverte, et décision plus récente qui semble y répondre."""
    p = poids(cles(x["titre"]) for x in (*questions, *decisions))
    sortie = []
    for q in questions:
        mots = cles(q["titre"])
        notes = [
            (proximite(mots, cles(d["titre"]), p), str(d["date"]), n)
            for n, d in enumerate(decisions)
            if d["date"] > q["date"] and meme_projet(q, d)
        ]
        note, _, n = max(notes, default=(0.0, "", -1))
        if note >= SEUIL:
            sortie.append({"action": q, "decision": decisions[n]})
    return sortie


def annonce(action: dict[str, Any], repliques: Iterable[dict[str, Any]], p: dict[str, float]) -> dict[str, Any] | None:
    """Phrase d'une réunion plus récente qui semble dire que cette action est faite."""
    mots = cles(action["titre"])
    mieux, note = None, SEUIL
    for r in repliques:
        for phrase in phrases(str(r["texte"])):
            droite = phrase.replace("’", "'")
            if _NEGATION.search(droite) or not _FAIT.search(droite):
                continue
            if (n := proximite(mots, cles(phrase), p)) >= note:
                mieux, note = {**r, "texte": phrase}, n
    return mieux


def recurrences(fiches: Sequence[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Points ouverts du même genre, soulevés dans plusieurs réunions."""
    ouverts = [f for f in fiches if f["statut"] == "ouverte" and f["type"] in ("question", "risque", "action")]
    mots = [cles(f["titre"]) for f in ouverts]
    p = poids(mots)
    groupes: list[list[int]] = []
    for i, f in enumerate(ouverts):
        for g in groupes:
            t = ouverts[g[0]]
            if t["type"] == f["type"] and meme_projet(t, f) and proximite(mots[g[0]], mots[i], p) >= SEUIL:
                g.append(i)
                break
        else:
            groupes.append([i])
    trouves = [[ouverts[i] for i in g] for g in groupes if len({ouverts[i]["reunion_id"] for i in g}) > 1]
    return sorted(trouves, key=len, reverse=True)
