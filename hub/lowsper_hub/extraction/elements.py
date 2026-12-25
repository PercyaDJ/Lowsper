"""Éléments d'une réunion : phrases retenues par les règles, puis complétées."""

from collections.abc import Sequence
from dataclasses import dataclass, field

from . import enrichir, regles


@dataclass
class Element:
    genre: str
    rang: int
    citation: str
    origine: str = "regles"
    responsable: str = ""
    echeance_dite: str = ""
    echeance: str = ""
    controles: dict[str, str] = field(default_factory=dict)

    def contenu(self, projet: str) -> dict[str, str]:
        return {
            "texte": self.citation,
            "responsable": self.responsable,
            "echeance_dite": self.echeance_dite,
            "echeance": self.echeance,
            "projet": projet,
        }


def completer(genre: str, rang: int, citation: str, intervenant: str, date: str | None, origine: str) -> Element:
    e = Element(genre, rang, citation, origine)
    if genre == "action":
        e.responsable = enrichir.responsable(citation, intervenant)
    if genre in ("action", "decision"):
        e.echeance_dite = enrichir.echeance_dite(citation)
        e.echeance = enrichir.echeance_date(e.echeance_dite, date)
        if date and not e.echeance and enrichir.date_du_calendrier(e.echeance_dite):
            e.echeance_dite = ""  # « le devis reçu le 3 septembre » : du passé, pas une échéance
    return e


def lire_phrase(genre: str, citation: str, intervenant: str, date: str | None) -> dict[str, str]:
    """Ce que le Hub lit dans une phrase : à qui, pour quand."""
    e = completer(genre, 0, citation, intervenant, date, "")
    return {k: getattr(e, k) or "" for k in ("responsable", "echeance_dite", "echeance")}


def par_regles(
    repliques: Sequence[tuple[float, str, str]], date: str | None, langues: Sequence[str] = ()
) -> list[Element]:
    """Décisions, actions et questions des règles de Lowsper, plus les risques, dans l'ordre."""
    trouvees = {(p.rang, p.texte): p.genre for p in regles.extraire(repliques, langues)}
    for rang, (_, _, texte) in enumerate(repliques):
        for p in regles.phrases(texte):
            # Une phrase déjà retenue garde sa catégorie : une décision risquée reste une décision
            if (rang, p) not in trouvees and enrichir.est_risque(p):
                trouvees[rang, p] = "risque"
    vues: set[str] = set()
    sortie = []
    for (rang, texte), genre in sorted(trouvees.items(), key=lambda x: (x[0][0], repliques[x[0][0]][2].find(x[0][1]))):
        cle = " ".join(texte.lower().split())
        if cle not in vues:  # la même phrase dite deux fois est un seul élément
            vues.add(cle)
            sortie.append(completer(genre, rang, texte, repliques[rang][1], date, "regles"))
    return sortie
