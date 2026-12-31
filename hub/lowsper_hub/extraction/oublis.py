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
# Un ennui, un manque, un dégât : les règles de risque ne connaissent que « risque » et « inquiet »
_ENNUI = regex.compile(
    r"\b(?:ne (?:suffi\p{L}+|tien\p{L}+|march\p{L}+|fonctionn\p{L}+) (?:pas|plus)|en retard|de retard|"
    r"en panne|en moins|"
    r"fuite|fissur\p{L}*|cassée?s?|abîmée?s?|fichue?s?|foutue?s?|moisi\p{L}*|débord\p{L}*|suint\p{L}*|goutte|"
    r"ça gagne|"
    r"dange\p{L}+|peur|inquiét\p{L}*|trop juste|trop court|on (?:perd|manque|n'a plus)|je (?:perds|"
    r"ne vois pas comment)|"
    r"pas le droit|ingérable|intenable|bloqu\p{L}+|coincée?s?|s'envole\p{L}*|"
    r"(?:is|are|we're|it's|be) (?:late|behind|short|stuck|down|broken|leaking|failing)|running out|"
    r"out of (?:time|money|stock)|"
    r"not enough|won't (?:last|hold|work|be enough)|can't (?:afford|keep up|cope)|scares? me|keeps? (?:\p{L}+ing)|"
    r"behind schedule|falling apart|dangerous|unsafe|a problem|in trouble)\b",
    _I,
)
_SINON = regex.compile(
    r"\bsi (?:on|je|tu|ça|il|elle|ils|elles|nous|vous)\b.{0,40}\bne?\b.{0,30}\b(?:pas|plus)\b|\bsinon\b|"
    r"\botherwise\b|\bor else\b|"
    r"\bif (?:we|i|it|they|he|she|that) (?:don't|doesn't|can't|isn't|aren't|miss\p{L}*)\b",
    _I,
)
# Un accord ou un choix dit sans formule : « allez, on cuisine nous-mêmes », « okay, blue it is »
_ACCORD = regex.compile(
    r"^(?:(?:oui|ok|okay|bon|allez|bah|ben|alors|voilà|parfait|très bien|d'accord|donc|right|yeah|yes|fine|"
    r"alright|all right|"
    r"so|good|great|then)[, ]+)+(?:(?:c'est (?:bon|ok|oui) pour)|(?:on|vous|nous|we|you|it's)\b|prenez\b|prends\b|"
    r"(?:\p{L}+ ){1,3}it is\b)|\b(?:ça me va|c'est bon pour (?:moi|nous)|works for me|fine by me|i'm (?:fine|"
    r"happy|good) with)\b|"
    r"\b(?:on|vous) (?:n'en |n'|ne |n'y )\p{L}+ (?:pas|plus|que)\b|\b(?:on|we) (?:les|le|la) \p{L}+",
    _I,
)
_PERSONNE = regex.compile(
    r"\b(?:personne|nobody|no one|stays? put|hors de question|no way|point final)\b|, point\.?$", _I
)
# Langue parlée : « on charge plus la nuit », sans « ne »
_NIE = regex.compile(r"\b(?:on|vous|we) (?:(?:l'|le |la |les |y )?\p{L}+ (?:plus|pas)|don't \p{L}+)\b", _I)
_SUITE = regex.compile(
    r"\bif\b.{0,80}\b(?:we|you|we're|there's)\b.{0,30}\b(?:lose|could|can't|won't|off|nobody|get)\b|"
    r"\b(?:we|you) (?:could easily|could lose|could end up|might lose|lose)\b|\bsi\b.{0,80}\bon (?:va|perd|est|a)\b|"
    r"\b(?:ça|ca) (?:ne )?me plaît pas\b|\bi don't like\b",
    _I,
)
_ADRESSE = regex.compile(
    r"^\p{Lu}\p{L}+, .*(?:\b(?:yeah|okay|ok|please|hein|d'accord|s'il te plaît|s'il vous plaît) ?[?.!])$"
)
_OUVERTE = regex.compile(
    r"\b(?:est-ce qu|qui|quand|où|combien|ou pas|ou non|ou nous|quelqu'un|une date|who|when|where|how (?:much|"
    r"many|long)|"
    r"or not|anyone|anybody|do we (?:have|know)|can we|is there|elle|ils?)\b",
    _I,
)
_PASSE = regex.compile(
    r"\b(?:hier|l'an dernier|la semaine dernière|le mois dernier|on avait|rappelle qu|yesterday|"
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
    if _ADRESSE.search(droite):
        return 3
    if droite.endswith("?"):
        return 2 * (bool(_DEMANDE.search(droite)) or (len(droite.split()) >= 7 and bool(_OUVERTE.search(droite))))
    n = 2 * bool(_OBLIGATION.search(droite)) + bool(_ENGAGEMENT.search(droite))
    n += 2 * (droite.count(",") >= 1 and bool(_PARTAGE.search(droite)))
    n += 2 * bool(_ENNUI.search(droite)) + bool(_SINON.search(droite)) + 2 * bool(_ACCORD.search(droite))
    n += 2 * bool(_SUITE.search(droite)) + bool(_NIE.search(droite)) + 2 * bool(_PERSONNE.search(droite))
    n += bool(enrichir.echeance_dite(phrase)) + bool(_CHIFFRE.search(droite))
    return n + bool(enrichir.responsable(phrase, intervenant))


def chercher(
    repliques: Sequence[tuple[float, str, str]], retenues: Collection[str], maximum: int = 8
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
