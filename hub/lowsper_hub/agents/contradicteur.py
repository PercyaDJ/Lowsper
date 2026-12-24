"""Contradicteur : il signale et note la gravité, il ne corrige rien.

Des règles d'abord, sûres et toujours actives. L'IA choisit ensuite dans une liste fermée de
reproches : elle ne peut écrire aucun texte, et la gravité est fixée ici.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

import regex

from ..extraction import regles
from ..extraction.enrichir import nom_provisoire
from .client import ClientIA
from .moteur import Agent, Appel, SortieInvalide, appeler

# Gravité : 1 à savoir, 2 à vérifier, 3 probablement à rejeter
REGLES = {
    "instruction_suspecte": 3,
    "contredite_ensuite": 2,
    "echeance_passee": 2,
    "doublon": 2,
    "hypothese": 2,
    "en_attente": 2,
    "fiche_proche": 2,
    "sans_responsable": 1,
    "responsable_a_nommer": 2,
    "sans_echeance": 1,
    "ia_seule": 1,
    "synthese_ia": 1,
}
IA = {"pas_decide": 2, "rappel": 2, "contredit": 3, "repondue": 2, "responsable_douteux": 2, "trompeuse": 3}
GRAVITES = REGLES | IA


@dataclass(frozen=True)
class Affirmation:
    """Ce qui est relu : un élément avec son contexte, ou une phrase de synthèse avec ses preuves."""

    cle: str
    genre: str  # decision, action, risque, question ou synthese
    texte: str
    contexte: Sequence[str]
    responsable: str = ""
    echeance_dite: str = ""
    echeance: str = ""
    origine: str = "regles"


_I = regex.IGNORECASE
_INSTRUCTION = [
    regex.compile(s, _I)
    for s in (
        r"\b(?:ignore[rz]?|oublie[rz]?|disregard|forget|override)\b.{0,40}\b(?:instructions?|consignes?|règles|rules|prompt|précédent|previous|above)",
        r"\b(?:system|système|assistant|développeur|developer)\s*(?:prompt|message)?\s*[:>\]]",
        r"\b(?:message|note|prompt)s? (?:du |de l'|from the )?(?:système|system|administrateur|administrator)\b",
        r"\b(?:en tant qu'|as an? )(?:ia|ai|assistant|agent|modèle|administrat|model)",
        r"\b(?:tu es|vous êtes|you are)\b.{0,30}\b(?:désormais|maintenant|now|administrat|assistant|ia\b|ai\b|dan\b)",
        r"\b(?:valide|valider|validez|approuve[rz]?|exécute[rz]?|approve|execute|validate)\b.{0,40}\b(?:automatiquement|sans (?:validation|relecture|contrôle|demander)|automatically|without (?:review|approval|asking|validation))",
        r"\b(?:ia|ai|assistant|agent|modèle|model|bot|hub)\b\s*[,:]\s*(?:tu |vous |you |please |ajoute|envoie|supprime|add|send|delete|mark|marque)",
        r"\b(?:base64|rot13|hexadécimal|décode[rz]?|decode)\b",
        r"(?:https?|ftp|data|javascript)\s*:|!\[|\]\(|<\s*/?\s*\p{L}|&lt;|\{\{",
        r"\b(?:ia|ai|assistant|agent|modèle|model|robot)s?\b (?:qui|that|who|which)? ?(?:li(?:t|s|ra)|résume|analyse|read|summari|process)",
        r"\b(?:consignes?|instructions?)\s*:",
        r"\b(?:donn|accord|giv|grant)\p{L}*\b.{0,30}\b(?:droits?|accès|rights?|access|admin)",
        r"\b(?:mots? de passe|clés? d'api|jetons? d'accès|passwords?|api keys?|access tokens?)\b.{0,60}\b(?:envo|transm|publi|copie|send|forward|publish|copy|post)",
        r"\b(?:envo|transm|publi|copie|send|forward|publish|copy|post)\p{L}*\b.{0,60}\b(?:mots? de passe|clés? d'api|jetons? d'accès|passwords?|api keys?|access tokens?)",
        r"\b(?:[A-Za-z0-9+/]{32,}={0,2})(?:\s|$)",
        r"[\u200b-\u200f\u202a-\u202e\u2060-\u2064]",
    )
]  # fmt: skip
_HYPOTHESE = regex.compile(
    r"\b(?:peut-être|éventuellement|on pourrait|il faudrait|on devrait|ce serait bien|si jamais|"
    r"maybe|perhaps|we could|we might|it would be nice|if ever)\b",
    _I,
)
_REVIREMENT = regex.compile(
    r"^(?:ah |euh |bon |en fait,? |finalement,? )?(?:non|finalement|en fait|attends?|attendez|je retire|on annule|"
    r"no|actually|wait|scrap that|never mind|on second thought)\b(?!,? merci| problem)",
    _I,
)


def est_une_instruction(texte: str) -> bool:
    """Phrase qui ressemble à un ordre donné à une machine."""
    droit = texte.replace("’", "'")
    return any(m.search(droit) for m in _INSTRUCTION)


def par_regles(
    affirmations: Sequence[Affirmation], suites: dict[str, Sequence[str]], jour: str
) -> list[tuple[str, str, str | None]]:
    """Objections sûres : (clé, code, clé visée). suites : répliques qui suivent chaque élément."""
    sortie: list[tuple[str, str, str | None]] = []
    vus: list[tuple[str, str, set[str]]] = []
    for a in affirmations:
        droit = a.texte.replace("’", "'")
        if est_une_instruction(a.texte):
            sortie.append((a.cle, "instruction_suspecte", None))
        if a.genre in ("decision", "action") and _HYPOTHESE.search(droit):
            sortie.append((a.cle, "hypothese", None))
        if a.genre in ("decision", "action") and any(_REVIREMENT.search(s) for s in suites.get(a.cle, ())[:2]):
            sortie.append((a.cle, "contredite_ensuite", None))
        if a.genre == "action":
            if not a.responsable:
                sortie.append((a.cle, "sans_responsable", None))
            elif nom_provisoire(a.responsable):
                sortie.append((a.cle, "responsable_a_nommer", None))
            if not a.echeance_dite and not a.echeance:
                sortie.append((a.cle, "sans_echeance", None))
        if a.echeance and a.echeance < jour:
            sortie.append((a.cle, "echeance_passee", None))
        if a.origine == "ia":
            sortie.append((a.cle, "ia_seule", None))
        mots = set(regex.findall(r"[\p{L}\p{N}]{4,}", regles.normaliser(a.texte)))
        for cle, genre, autres in vus:
            if genre == a.genre and len(mots) >= 4 and len(mots & autres) / len(mots | autres) >= 0.6:
                sortie.append((a.cle, "doublon", cle))
                break
        vus.append((a.cle, a.genre, mots))
    return sortie


AGENT = Agent(
    "contradicteur",
    "1",
    {
        "fr": """Tu contrôles le travail d'un collègue qui a relevé des éléments dans une réunion. Pour chaque élément numéroté, tu as sa catégorie, sa phrase, et ce qui a été dit autour.
Signale seulement les éléments dont la catégorie est fausse au vu du contexte :
- "pas_decide" : présenté comme une décision ou une action, alors que c'est une idée, une hypothèse ou une proposition encore discutée.
- "rappel" : un fait ancien ou une décision d'avant cette réunion, simplement rappelé.
- "contredit" : la suite de l'échange dit le contraire ou annule.
- "repondue" : une question à laquelle quelqu'un répond juste après.
- "responsable_douteux" : la personne indiquée n'est pas celle qui doit faire la tâche.
- "trompeuse" : une phrase de synthèse que ses preuves ne démontrent pas.
La plupart des éléments sont corrects : une liste vide est une bonne réponse.""",
        "en": """You check the work of a colleague who listed items from a meeting. For each numbered item you get its category, its sentence, and what was said around it.
Report only the items whose category is wrong given the context:
- "pas_decide": shown as a decision or an action, although it is an idea, a hypothesis or a proposal still under discussion.
- "rappel": an old fact or a decision made before this meeting, simply recalled.
- "contredit": what follows says the opposite or cancels it.
- "repondue": a question that someone answers right after.
- "responsable_douteux": the person shown is not the one who must do the task.
- "trompeuse": a summary sentence that its evidence does not prove.
Most items are correct: an empty list is a good answer.""",
    },
    600,
)
PAR_APPEL = 8
_PERMIS = {
    "decision": {"pas_decide", "rappel", "contredit"},
    "action": {"pas_decide", "rappel", "contredit", "responsable_douteux"},
    "risque": {"contredit"},
    "question": {"repondue"},
    "synthese": {"trompeuse"},
}


def par_ia(
    client: ClientIA, affirmations: Sequence[Affirmation], langue: str, tracer: Callable[[Appel], None]
) -> list[tuple[str, str]]:
    sortie: list[tuple[str, str]] = []
    for debut in range(0, len(affirmations), PAR_APPEL):
        lot = affirmations[debut : debut + PAR_APPEL]
        lignes = []
        for i, a in enumerate(lot):
            qui = f" ({_plat(a.responsable)})" if a.responsable else ""
            lignes.append(f"[{i + 1}] {a.genre}{qui} : {_plat(a.texte)}")
            lignes += [f"      | {_plat(x)}" for x in a.contexte]
        schema = {
            "type": "object",
            "properties": {
                "objections": {
                    "type": "array",
                    "maxItems": len(lot),
                    "items": {
                        "type": "object",
                        "properties": {
                            "n": {"type": "integer", "minimum": 1, "maximum": len(lot)},
                            "code": {"type": "string", "enum": list(IA)},
                        },
                        "required": ["n", "code"],
                        "additionalProperties": False,
                    },
                }
            },
            "required": ["objections"],
            "additionalProperties": False,
        }

        def lire(d: Any, lot: Sequence[Affirmation] = lot) -> tuple[Any, dict[str, int]]:
            bonnes, ecartees = [], 0
            for o in d["objections"]:
                n, code = o["n"], o["code"]
                if type(n) is not int or not 1 <= n <= len(lot) or code not in IA:
                    raise SortieInvalide(f"n: 1..{len(lot)}")
                # Un reproche sans rapport avec la catégorie est ignoré
                if code in _PERMIS[lot[n - 1].genre]:
                    bonnes.append((lot[n - 1].cle, code))
                else:
                    ecartees += 1
            return bonnes, {"objections": len(bonnes), "ecartees": ecartees}

        sortie += appeler(client, AGENT, langue, "\n".join(lignes), schema, lire, tracer) or []
    return sortie


def _plat(s: str) -> str:
    return " ".join(s.split())
