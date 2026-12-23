"""Contrôles automatiques des textes rédigés par l'IA : rien qui ne soit dans les sources citées.

Le contrôle est volontairement sévère : une phrase juste mais trop reformulée est perdue, une
phrase inventée ne doit pas passer. Le texte de repli est toujours la citation elle-même.
"""

from collections.abc import Iterable

import regex

from ..extraction.enrichir import MOTS_DE_DATE
from ..extraction.regles import normaliser

_MOT = regex.compile(r"[\p{L}\p{N}]+")
_NOM = regex.compile(r"(?<![.!?:«\"]\s)(?<!^)\b\p{Lu}[\p{L}\p{N}-]+")
_NOMBRE = regex.compile(r"\d+(?:[ \u00a0\u202f.,]\d{3})*(?:[.,]\d+)?")
_SENSIBLES = MOTS_DE_DATE - {"un", "une", "one", "second", "may", "march"}
# Négations : une phrase qui en perd ou en gagne une peut dire l'inverse
_NEGATIONS = frozenset("ne n pas plus jamais rien aucun aucune sans not no never none without t".split())
# Mots de liaison et verbes de compte rendu : seuls mots permis sans être dans la source
_LIAISON = frozenset(
    """le la les l un une des de du d au aux et ou mais donc or ni car que qui quoi dont où ce cet cette ces c ça cela
    son sa ses leur leurs mon ma mes notre nos votre vos il elle ils elles on nous vous je j tu se s y en à a est sont
    sera seront été être avoir ont dans par pour sur sous avec entre vers chez après avant pendant depuis lors afin
    aussi ainsi également puis enfin comme si tout tous toute toutes
    réunion équipe projet décision décisions décidé décidée décide action actions risque risques question questions
    point points reste restent ouverte ouvertes ouvert participants discuté abordé
    the an and or but so of to in on at by for with from into over as is are was were be been has have had will shall
    this that these those it its he she they we you i his her their our your my who which what when where
    meeting team project decision decisions decided action actions risk risks question questions open remains remain
    also then finally discussed agreed""".split()
)


def _racine(m: str) -> str:
    """Forme courte de comparaison : « commandons » et « commander » se rejoignent."""
    return m if len(m) <= 5 else m[: max(5, len(m) - 3)]


def _nombres(s: str) -> set[str]:
    """« 12 000 » est un nombre, pas 12 et 000."""
    return {regex.sub(r"[ \u00a0\u202f.,]", "", x) for x in _NOMBRE.findall(s)}


def ancree(phrase: str, sources: Iterable[str]) -> str | None:
    """None si la phrase tient dans une seule de ses sources, sinon le code du premier écart.

    Une seule : mélanger deux phrases vraies suffit à en faire une fausse.
    """
    ecarts = [_ancree(phrase, s) for s in sources]
    return None if None in ecarts else (ecarts[0] if ecarts else "source_inconnue")


def _ancree(phrase: str, source: str) -> str | None:
    mots_source = set(_MOT.findall(normaliser(source)))
    if _nombres(phrase) - _nombres(source):
        return "nombre"
    mots = _MOT.findall(normaliser(phrase))
    if any(m in _SENSIBLES and m not in mots_source for m in mots):
        return "date_ou_nombre"
    for m in _NOM.finditer(phrase):
        morceaux = _MOT.findall(normaliser(m[0]))
        if any(x not in mots_source for x in morceaux if x not in _LIAISON):
            return "nom"
    if sum(m in _NEGATIONS for m in mots) != sum(m in _NEGATIONS for m in _MOT.findall(normaliser(source))):
        return "negation"
    racines = {_racine(m) for m in mots_source}
    inconnus = [m for m in mots if m not in _LIAISON and m not in mots_source and _racine(m) not in racines]
    return "mot_absent" if inconnus else None
