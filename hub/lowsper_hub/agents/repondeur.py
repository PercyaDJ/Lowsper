"""Réponse à une question sur le savoir d'un espace : des passages exacts, ou « je ne trouve pas ».

La recherche ne voit que l'espace autorisé (acces/espaces.py). L'IA, si elle existe, choisit parmi
les passages trouvés. Elle n'écrit aucune phrase : une réponse inventée est impossible à exprimer.
"""

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

import regex

from ..extraction.regles import normaliser
from .client import ClientIA
from .moteur import Agent, Appel, SortieInvalide, appeler

_VIDES = frozenset(
    """le la les un une des de du au aux et ou est sont ce cet cette ces que qui quoi quel quelle quels quelles quand
    comment pourquoi combien où dans sur pour par avec sans en on nous vous il elle ils elles je tu se sa son ses leur
    a ont été avait avons avez fait faire doit dit t il y pas ne plus notre nos votre vos lequel laquelle
    c'est qu'est qu'a a-t-on t-il l'on
    the a an of to in on at by for with from is are was were be been do does did has have had we you they he she it i
    what who when where why how which that this these those our your their my not and or about there any""".split()
)


@dataclass(frozen=True)
class Passage:
    genre: str  # reunion ou fiche
    objet: str
    rang: int
    titre: str
    texte: str


def mots_cles(question: str) -> list[str]:
    mots = regex.findall(r"[\p{L}\p{N}]+", normaliser(question).replace("'", " "))
    return list(dict.fromkeys(m for m in mots if m not in _VIDES and (len(m) > 2 or m.isdigit())))[:12]


def _racine(m: str) -> str:
    return m if len(m) <= 4 else m[: max(4, len(m) - 2)]


def racines(mots: Sequence[str]) -> list[str]:
    """Débuts de mots : « livraison » retrouve « livraisons », « décidé » retrouve « décidons »."""
    return [_racine(m) for m in mots]


def classer(question: str, passages: Sequence[Passage], maximum: int = 8) -> list[tuple[Passage, float]]:
    """Part des mots de la question présents dans chaque passage. Un mot rare pèse plus dans l'ordre."""
    cles = racines(mots_cles(question))
    if not cles:
        return []
    presents = []
    for p in passages:
        texte = regex.findall(r"[\p{L}\p{N}]+", normaliser(f"{p.titre} {p.texte}").replace("'", " "))
        presents.append({k for k in cles if any(m.startswith(k) for m in texte)})
    poids = {k: math.log(1 + len(presents) / (1 + sum(k in x for x in presents))) for k in cles}
    # Tri stable : à égalité, l'ordre du moteur de recherche
    ordre = sorted(range(len(passages)), key=lambda i: -sum(poids[k] for k in presents[i]))
    return [(passages[i], len(presents[i]) / len(cles)) for i in ordre[:maximum]]


def proches(question: str, passages: Sequence[Passage]) -> list[Passage]:
    """Quand rien ne répond sûrement : de quoi continuer à chercher, présenté comme tel, jamais comme une réponse."""
    return [p for p, note in classer(question, passages, 3) if note >= SEUIL_PROCHE]


AGENT = Agent(
    "repondeur",
    "1",
    {
        "fr": """On te donne une question et des passages numérotés, tirés de réunions et de fiches.
Rends les numéros des passages qui répondent vraiment à la question, le meilleur d'abord, trois au plus.
Un passage sur le même sujet qui ne donne pas la réponse ne compte pas. Si aucun ne répond, rends une liste vide.""",
        "en": """You get a question and numbered passages taken from meetings and notes.
Return the numbers of the passages that really answer the question, best first, three at most.
A passage on the same topic that does not give the answer does not count. If none answers, return an empty list.""",
    },
    200,
)
SEUIL_SANS_IA = 0.75
SEUIL_PROCHE = 0.3


def repondre(
    client: ClientIA | None,
    question: str,
    passages: Sequence[Passage],
    langue: str,
    tracer: Callable[[Appel], None],
) -> tuple[list[Passage], str]:
    """Passages retenus et méthode (ia ou mots). Une liste vide veut dire « je ne trouve pas »."""
    classes = classer(question, passages)
    if client and classes:
        schema = {
            "type": "object",
            "properties": {
                "passages": {
                    "type": "array",
                    "maxItems": 3,
                    "items": {"type": "integer", "minimum": 1, "maximum": len(classes)},
                }
            },
            "required": ["passages"],
            "additionalProperties": False,
        }

        def lire(d: Any) -> tuple[Any, dict[str, int]]:
            ns = list(dict.fromkeys(d["passages"]))[:3]
            if any(type(n) is not int or not 1 <= n <= len(classes) for n in ns):
                raise SortieInvalide(f"1..{len(classes)}")
            return [classes[n - 1][0] for n in ns], {"passages": len(ns)}

        lignes = [f"Question : {' '.join(question.split())}", ""]
        lignes += [f"[{i + 1}] {p.titre} : {' '.join(p.texte.split())[:600]}" for i, (p, _) in enumerate(classes)]
        r = appeler(client, AGENT, langue, "\n".join(lignes), schema, lire, tracer)
        if r is not None:
            return r, "ia"
    # Sans IA, ou si elle est en panne : presque tous les mots de la question, sinon rien
    return [p for p, note in classes if note >= SEUIL_SANS_IA][:3], "mots"
