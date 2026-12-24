"""Compléments propres au Hub : responsable, échéance, risques. Tout vient des mots de la phrase.

Un champ incertain reste vide et s'affiche « non précisé ». Les dates sont calculées par du code à
partir de la date de la réunion, jamais devinées par un modèle.
"""

from collections.abc import Iterable
from datetime import date, timedelta

import regex

from .regles import normaliser

_I = regex.IGNORECASE
_JOURS = "lundi mardi mercredi jeudi vendredi samedi dimanche".split()
_DAYS = "monday tuesday wednesday thursday friday saturday sunday".split()
_MOIS = "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split()
_MONTHS = "january february march april may june july august september october november december".split()
_NOMBRES = (
    "un deux trois quatre cinq six sept huit neuf dix onze douze treize quatorze quinze seize dix-sept dix-huit "
    "dix-neuf vingt vingt-et-un vingt-deux vingt-trois vingt-quatre vingt-cinq vingt-six vingt-sept vingt-huit "
    "vingt-neuf trente trente-et-un"
).split()
_NUMBERS = "one two three four five six seven eight nine ten eleven twelve".split()
_ORDINALS = (
    "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth "
    "fifteenth sixteenth seventeenth eighteenth nineteenth twentieth twenty-first twenty-second twenty-third "
    "twenty-fourth twenty-fifth twenty-sixth twenty-seventh twenty-eighth twenty-ninth thirtieth thirty-first"
).split()
# Mots qui disent une date ou un nombre : contrôlés dans tout texte rédigé par l'IA (agents/controles.py)
MOTS_DE_DATE = frozenset(_JOURS + _DAYS + _MOIS + _MONTHS + _NOMBRES + _NUMBERS + _ORDINALS)


def _ou(mots: Iterable[str]) -> str:
    return "|".join(sorted((m.replace("-", "[- ]") for m in mots), key=len, reverse=True))


_J, _D, _M, _MO = _ou(_JOURS), _ou(_DAYS), _ou(_MOIS), _ou(_MONTHS)
_JOUR_FR = rf"(?:\d{{1,2}}|1er|premier|{_ou(_NOMBRES)})"
_DAY_EN = rf"(?:\d{{1,2}}(?:st|nd|rd|th)?|{_ou(_ORDINALS)})"

# L'ordre compte : la formule la plus précise d'abord
_ECHEANCES = [
    regex.compile(rf"\b{s}\b", _I)
    for s in (
        rf"(?:(?:d'ici|avant|pour|dès) )?(?:(?:au|le) )?(?:(?:{_J}) )?{_JOUR_FR} (?:{_M})",
        rf"(?:(?:by|before|on|until) )?(?:the )?(?:{_MO}) (?:the )?{_DAY_EN}",
        rf"(?:(?:by|before|on|until) )?the {_DAY_EN} of (?:{_MO})",
        rf"(?:(?:d'ici|avant|pour|dès) )?(?:à )?(?:{_J})(?: (?:prochain|matin|midi|après-midi|soir))?",
        rf"(?:(?:by|before|on|until) )?(?:next |this )?(?:{_D})(?: (?:morning|afternoon|evening|night))?",
        r"(?:(?:d'ici|avant|pour|dès) )?(?:à )?(?:aujourd'hui|après-demain|demain(?: (?:matin|midi|après-midi|soir))?)",
        r"(?:(?:by|before) )?(?:today|tonight|tomorrow(?: (?:morning|afternoon|evening))?)",
        r"ce (?:soir|matin)|cet après-midi|this (?:morning|afternoon|evening)",
        r"(?:(?:d'ici|avant|pour) )?(?:à )?(?:la )?fin (?:de (?:la )?semaine|du mois|de l'année)",
        r"(?:(?:by|before|at) )?(?:the )?end of (?:the |this )?(?:week|month|year)",
        r"cette semaine|this week|(?:dès )?la semaine prochaine|(?:by )?next week|(?:le )?mois prochain|next month",
        rf"(?:dans|sous|d'ici) (?:\d{{1,2}}|{_ou(_NOMBRES[:15])}|une) (?:jours?|semaines?)",
        rf"(?:in|within) (?:\d{{1,2}}|{_ou(_NUMBERS)}|a) (?:days?|weeks?)",
    )
]


def echeance_dite(phrase: str) -> str:
    """Mots exacts de l'échéance dans la phrase, ou une chaîne vide."""
    droite = phrase.replace("’", "'")
    trouvees: list[tuple[int, int]] = []
    for m in _ECHEANCES:
        for t in m.finditer(droite):
            # « lundi dernier », « last Friday » : du passé, pas une échéance
            if regex.match(r" derni(?:er|ère)s?\b", droite[t.end() :], _I) or regex.search(
                r"\blast $", droite[: t.start()], _I
            ):
                continue
            if all(t.end() <= a or t.start() >= b for a, b in trouvees):
                trouvees.append((t.start(), t.end()))
    # Deux dates dans la phrase : laquelle est l'échéance ? On ne choisit pas à la place des gens
    return phrase[slice(*trouvees[0])] if len(trouvees) == 1 else ""


def date_du_calendrier(dite: str) -> bool:
    return bool(regex.search(rf"\b(?:{_M}|{_MO})\b", dite, _I))


def _rang(mot: str, *listes: list[str]) -> int | None:
    mot = mot.replace(" ", "-")
    for liste in listes:
        if mot in liste:
            return liste.index(mot)
    return None


def _nombre(mot: str) -> int | None:
    if m := regex.match(r"\d{1,2}", mot):
        return int(m[0])
    if mot in ("premier", "une", "a"):
        return 1
    r = _rang(mot, _NOMBRES, _ORDINALS, _NUMBERS)
    return None if r is None else r + 1


def _vendredi(jour: date) -> date:
    return jour + timedelta(days=(4 - jour.weekday()) % 7)


def _fin_de_mois(jour: date) -> date:
    return (jour.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)


def echeance_date(dite: str, reunion: str | None) -> str:
    """Date AAAA-MM-JJ quand elle est sans ambiguïté, sinon une chaîne vide."""
    if not dite or not reunion:
        return ""
    jour = date.fromisoformat(reunion)
    s = normaliser(dite)
    r = _calculer(s, jour)
    return r.isoformat() if r else ""


def _calculer(s: str, jour: date) -> date | None:
    m = regex.search(rf"({_JOUR_FR}) ({_M})", s) or regex.search(rf"({_DAY_EN}) of ({_MO})", s)
    paire = (m[1], m[2]) if m else None
    if not paire and (m := regex.search(rf"({_MO}) (?:the )?({_DAY_EN})", s)):
        paire = (m[2], m[1])
    if paire:
        n, mois = _nombre(paire[0]), _rang(paire[1], _MOIS, _MONTHS)
        if n is None or mois is None:
            return None
        for annee in (jour.year, jour.year + 1):
            try:
                d = date(annee, mois + 1, n)
            except ValueError:
                return None
            # Une date déjà passée ne devient l'an prochain que si c'est proche : décembre, puis janvier
            if d >= jour:
                return d if (d - jour).days <= 183 or d.year == jour.year else None
        return None
    if "après-demain" in s:
        return jour + timedelta(days=2)
    if regex.search(r"\b(demain|tomorrow)\b", s):
        return jour + timedelta(days=1)
    if regex.search(
        r"aujourd'hui|\b(today|tonight|ce soir|ce matin|cet après-midi|this (morning|afternoon|evening))\b", s
    ):
        return jour
    if m := regex.search(rf"\b({_J}|{_D})\b", s):
        cible = _rang(m[1], _JOURS, _DAYS)
        ecart = ((cible or 0) - jour.weekday()) % 7
        # Le même jour de la semaine, ou « next Friday » dit en début de semaine : deux lectures possibles
        if ecart == 0 or (regex.search(r"\bnext\b", s) and jour.weekday() + ecart < 7):
            return None
        return jour + timedelta(days=ecart)
    if regex.search(r"fin de (la )?semaine|end of (the |this )?week|cette semaine|this week", s):
        return _vendredi(jour) if jour.weekday() < 5 else None
    if regex.search(r"fin du mois|end of (the |this )?month", s):
        return _fin_de_mois(jour)
    if regex.search(r"fin de l'année|end of (the |this )?year", s):
        return date(jour.year, 12, 31)
    if m := regex.search(r"(?:dans|sous|d'ici|in|within) (\S+) (jour|semaine|day|week)", s):
        n = _nombre(m[1])
        if n is not None:
            return jour + timedelta(days=n * (7 if m[2] in ("semaine", "week") else 1))
    return None


# --- Responsable -----------------------------------------------------------------------------------

_NOM = r"\p{Lu}[\p{L}'’-]+"
_APPEL = regex.compile(
    rf"(?:^|[\s,.!?])({_NOM}),? (?:s'il te plaît,? )?(?:tu |vous |peux-tu |pouvez-vous |est-ce que tu |"
    r"could you |can you |would you |you |you're )"
)
_APPEL_FIN = regex.compile(rf"\b(?i:tu|vous|you)\b.*, ({_NOM}) ?[?.!]*$")
_TIERS = regex.compile(
    rf"(?:^|[\s,.!?])({_NOM}) (?:s'occupe|se charge|prend|envoie|prépare|relance|rédige|vérifie|appelle|contacte|"
    r"transmet|organise|will|takes|owns|sends|prepares|handles|drafts|calls|is going to)\b"
)
_MOI = regex.compile(r"\b(je|j'|i'll|i will|i'm|i am|i can|i shall|let me|leave it with me)", _I)
_MOTS_DEBUT = frozenset(
    "Alors Bon Donc Ok Okay Oui Non Et Mais Merci Parfait Super Bien Très Si On Nous Vous Tu Je Il Elle Ça Then So Yes "
    "No And But Thanks Great Good Well If We You I It They He She Le La Les Pour Pas Ce Cette The For Not This That "
    "Puis Ensuite Sinon Now Right Aujourd'hui Demain Hier Après-demain Today Tomorrow Yesterday Tonight".split()
) | {m.capitalize() for m in _JOURS + _DAYS + _MOIS + _MONTHS}
_COLLECTIFS = frozenset({"participants", "participant", "intervenants", "?", ""})

_PROVISOIRE = regex.compile(r"(?:intervenant|speaker) \d+", _I)


def nom_provisoire(nom: str) -> bool:
    """« Intervenant 2 » : une voix que personne n'a encore nommée."""
    return bool(_PROVISOIRE.fullmatch(nom.strip()))


def responsable(phrase: str, intervenant: str) -> str:
    """Personne nommée dans la phrase, ou celle qui parle si elle s'engage. Sinon vide."""
    for motif in (_APPEL, _APPEL_FIN, _TIERS):
        for m in motif.finditer(phrase):
            if m[1] not in _MOTS_DEBUT:
                return str(m[1])
    if _MOI.search(phrase.replace("’", "'")) and intervenant.lower() not in _COLLECTIFS:
        return intervenant
    return ""


# --- Risques ---------------------------------------------------------------------------------------

_RISQUE = [
    regex.compile(rf"\b(?:{s})", _I)
    for s in (
        r"(?:le |un |des |les )?(?:gros |vrai |seul |principal )?risques?\b(?! de rien)",
        r"(?:on|ça|cela|il|elle|nous|ils|elles) (?:risque|risquent|risquons)\b",
        r"(?:ça|cela|ce qui) m'inquiète",
        r"(?:je suis|on est|nous sommes) inqui(?:et|ète|ets)",
        r"(?:j'ai|on a) (?:peur|une crainte|des craintes)\b",
        r"point de blocage|(?:est|c'est) bloquant",
        r"on ne tiendra pas|on n'y arrivera pas|(?:le|la) (?:délai|date|planning) (?:est|sera) (?:intenable|menacée?)",
        r"(?:the |a |main |biggest |big |real )?risks?\b(?! assessment)",
        r"(?:i'm|i am|we're|we are) (?:worried|concerned)\b",
        r"my (?:concern|worry|fear) is",
        r"(?:might|may|could) (?:slip|fail|break|be late|miss the)",
        r"we won't make it|single point of failure|is a blocker",
    )
]
_SANS_RISQUE = regex.compile(
    r"\b(?:aucun risque|pas de risque|sans risque|ne risque rien|ça ne risque pas|no risk|risk[- ]free|not worried)", _I
)


def est_risque(phrase: str) -> bool:
    s = phrase.replace("’", "'")
    return (
        len(s.split()) >= 5
        and not s.rstrip().endswith("?")
        and not _SANS_RISQUE.search(s)
        and any(m.search(s) for m in _RISQUE)
    )


# --- Langue, projet --------------------------------------------------------------------------------


def langue_de(textes: Iterable[str]) -> str:
    from .regles import MOTS_EN, MOTS_FR

    fr = en = 0
    for t in textes:
        for m in regex.findall(r"[\p{L}']+", normaliser(t)):
            fr += m in MOTS_FR
            en += m in MOTS_EN
    return "en" if en > fr else "fr"
