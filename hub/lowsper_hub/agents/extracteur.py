"""Extracteur : les règles d'abord, l'IA ensuite, qui ne fait que désigner des numéros de phrases.

Le modèle ne recopie rien : il rend le numéro d'une phrase et une catégorie. La citation est donc
exacte par construction, et une phrase inventée est impossible à exprimer.
"""

from collections.abc import Callable, Sequence
from typing import Any

from ..extraction import elements, regles
from .client import ClientIA
from .moteur import Agent, Appel, SortieInvalide, appeler

GENRES = ("decision", "action", "risque", "question")
FENETRE = 60  # phrases par appel
RECOUVREMENT = 10

AGENT = Agent(
    nom="extracteur",
    version="1",
    consignes={
        "fr": """Tu relis le transcript d'une réunion. Chaque phrase porte un numéro.
Désigne les phrases qui portent :
- "decision" : un choix arrêté pendant cette réunion (option retenue, date fixée, refus explicite). Pas une proposition encore discutée, ni une ancienne décision rappelée, ni une hypothèse.
- "action" : une tâche confiée à une personne ou prise par une personne identifiable. Pas une suggestion sans responsable.
- "risque" : un danger pour le projet, dit clairement.
- "question" : une question restée sans réponse, ou un point déclaré non tranché. Pas une question qui reçoit une réponse, ni une question technique ou de politesse.
La plupart des phrases ne portent rien : ne les cite pas. Dans le doute, abstiens-toi.""",  # noqa: E501
        "en": """You review the transcript of a meeting. Each sentence has a number.
Point out the sentences that carry:
- "decision": a choice settled during this meeting (option chosen, date set, explicit refusal). Not a proposal still under discussion, nor a past decision being recalled, nor a hypothesis.
- "action": a task given to a person or taken by an identifiable person. Not a suggestion without an owner.
- "risque": a danger for the project, clearly stated.
- "question": a question left unanswered, or a point declared undecided. Not a question that gets an answer, nor a technical or polite question.
Most sentences carry nothing: do not list them. When in doubt, leave it out.""",  # noqa: E501
    },
)


def _schema(premier: int, dernier: int) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "elements": {
                "type": "array",
                "maxItems": 40,
                "items": {
                    "type": "object",
                    "properties": {
                        "n": {"type": "integer", "minimum": premier, "maximum": dernier},
                        "type": {"type": "string", "enum": list(GENRES)},
                    },
                    "required": ["n", "type"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["elements"],
        "additionalProperties": False,
    }


def designer(
    client: ClientIA,
    repliques: Sequence[tuple[float, str, str]],
    langue: str,
    tracer: Callable[[Appel], None],
) -> dict[tuple[int, str], str]:
    """Phrases désignées par l'IA : (rang de la réplique, phrase exacte) vers catégorie."""
    plat = [(rang, qui, p) for rang, (_, qui, t) in enumerate(repliques) for p in regles.phrases(t)]
    choix: dict[tuple[int, str], str] = {}
    pas = FENETRE - RECOUVREMENT
    for debut in range(0, max(1, len(plat) - RECOUVREMENT), pas):
        fenetre = range(debut, min(debut + FENETRE, len(plat)))
        if not fenetre:
            break
        # Un saut de ligne dans une réplique ne doit pas pouvoir imiter une phrase numérotée
        lignes = [f"[{i + 1}] {_plat(plat[i][1])} : {_plat(plat[i][2])}" for i in fenetre]

        def lire(d: Any, fenetre: range = fenetre) -> tuple[Any, dict[str, int]]:
            garde, hors = {}, 0
            for e in d["elements"]:
                n, genre = e["n"], e["type"]
                if type(n) is not int or n - 1 not in fenetre or genre not in GENRES:
                    hors += 1
                elif regles.compter_mots(plat[n - 1][2]) >= 4:
                    garde[n - 1] = genre
            if hors and not garde:
                raise SortieInvalide(f"n: {fenetre[0] + 1}..{fenetre[-1] + 1}")
            return garde, {"designees": len(garde), "hors_limites": hors}

        r = appeler(client, AGENT, langue, "\n".join(lignes), _schema(debut + 1, fenetre[-1] + 1), lire, tracer)
        for i, genre in (r or {}).items():
            choix.setdefault((plat[i][0], plat[i][2]), genre)
    return choix


def _plat(s: str) -> str:
    return " ".join(s.split())


def extraire(
    client: ClientIA | None,
    repliques: Sequence[tuple[float, str, str]],
    date: str | None,
    langues: Sequence[str],
    tracer: Callable[[Appel], None],
) -> list[elements.Element]:
    """Les règles décident ; l'IA ajoute ce qu'elles ont manqué, et confirme le reste."""
    trouves = elements.par_regles(repliques, date, langues)
    if client is None or not repliques:
        return trouves
    choix = designer(client, repliques, langues[0] if langues else "fr", tracer)
    connus = {" ".join(e.citation.lower().split()): e for e in trouves}
    for (rang, phrase), genre in choix.items():
        cle = " ".join(phrase.lower().split())
        if cle in connus:
            connus[cle].origine = "regles+ia" if connus[cle].origine != "ia" else "ia"
            continue
        e = elements.completer(genre, rang, phrase, repliques[rang][1], date, "ia")
        connus[cle] = e
        trouves.append(e)
    return sorted(trouves, key=lambda e: (e.rang, repliques[e.rang][2].find(e.citation)))
