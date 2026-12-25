"""Passages peut-être oubliés : les règles avouent ce qu'elles n'ont pas retenu.

Une phrase est montrée si elle porte plusieurs indices d'engagement. Elle n'est pas une proposition :
seule une personne peut en faire une action, une décision, un risque ou une question.
"""

from collections.abc import Collection, Sequence
from typing import Any

import regex

from . import enrichir, regles

_I = regex.IGNORECASE
_OBLIGATION = regex.compile(
    r"\b(?:il (?:faut|faudra|faudrait)|faut qu|faudrait|"
    r"(?:on|tu|je|nous|vous|il|elle) (?:doi[st]|devons|devez|devra\w*)|"
    r"pense[rz]? à|n'oublie[rz]?|à faire|reste à|prévois?|prévoyez|"
    r"need(?:s)? to|has to|have to|must|should|don't forget|remember to|make sure|we'll need)\b",
    _I,
)
_ENGAGEMENT = regex.compile(
    r"\b(?:je (?:vais|\p{L}+rai)|je m'(?:en )?(?:occupe|engage)|on va|nous allons|"
    r"on (?:garde|prend|reste|part|fait|arrête|choisit|retient|laisse)|"
    r"i'll|i will|we'll|we will|we're going)\b",
    _I,
)
# Tâches réparties d'un trait : « Lucie fait le courrier, Bastien voit le transporteur et moi le reste »
_PARTAGE = regex.compile(r"\b(?:et moi|and me|toi|and i)\b[^,.?!]*", _I)
_DEMANDE = regex.compile(r"\b(?:on|nous|we)\b.*\b(?:quand|comment|when|how)\b|^(?:should we|do we)\b", _I)
_CHIFFRE = regex.compile(r"\b\d[\d .,]*(?: ?(?:€|euros?|%|pour cent|k|jours?|days?|percent))|\b\d{3,}\b", _I)
_PASSE = regex.compile(
    r"\b(?:hier|l'an dernier|la semaine dernière|le mois dernier|on avait|rappelle|yesterday|"
    r"last (?:week|month|year)|as a reminder)\b",
    _I,
)
_REPORTE = regex.compile(
    r"\b(?:pas encore|un de ces jours|one of these days|not get into|nobody knows|on n'en est pas)\b", _I
)


def note(phrase: str, intervenant: str) -> int:
    droite = phrase.replace("’", "'").strip()
    if len(droite.split()) < 5 or _PASSE.search(droite) or _REPORTE.search(droite):
        return 0
    if droite.endswith("?"):
        return 2 * bool(_DEMANDE.search(droite))
    n = 2 * bool(_OBLIGATION.search(droite)) + bool(_ENGAGEMENT.search(droite))
    n += 2 * (droite.count(",") >= 1 and bool(_PARTAGE.search(droite)))
    n += bool(enrichir.echeance_dite(phrase)) + bool(_CHIFFRE.search(droite))
    return n + bool(enrichir.responsable(phrase, intervenant))


def chercher(
    repliques: Sequence[tuple[float, str, str]], retenues: Collection[str], maximum: int = 5
) -> list[dict[str, Any]]:
    """Les phrases les plus chargées d'indices parmi celles que rien ne cite, dans l'ordre de la réunion."""
    vues = {" ".join(r.lower().split()) for r in retenues}
    trouves = []
    for rang, (_, qui, texte) in enumerate(repliques):
        for p in regles.phrases(texte):
            cle = " ".join(p.lower().split())
            if cle in vues or any(cle in v or v in cle for v in vues):
                continue
            if (n := note(p, qui)) >= 2:
                vues.add(cle)
                trouves.append((n, rang, p))
    meilleurs = sorted(trouves, key=lambda x: -x[0])[:maximum]
    return [{"rang": rang, "texte": p} for _, rang, p in sorted(meilleurs, key=lambda x: x[1])]
