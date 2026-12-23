"""Contrats de données des propositions : ce qu'un agent peut proposer, ce qu'une personne peut corriger."""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from ..acces.contexte import Invalide

ELEMENTS = ("decision", "action", "risque", "question")

Court = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
CourtRempli = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Texte = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
Corps = Annotated[str, StringConstraints(min_length=1, max_length=100_000)]
Jour = Annotated[str, StringConstraints(pattern=r"^(\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01]))?$")]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Element(_Strict):
    """Décision, action, risque ou question. Un champ vide s'affiche « non précisé »."""

    texte: Texte
    responsable: Court = ""
    echeance_dite: Court = ""  # mots exacts de la réunion (« vendredi »)
    echeance: Jour = ""  # date calculée par du code, ou corrigée par une personne
    projet: Court = ""


class SourceCitee(_Strict):
    reunion_id: str
    rang: int


class Fiche(_Strict):
    genre: Literal["projet", "personne", "terme"]
    titre: CourtRempli
    corps: Corps
    projet: Court = ""
    sources: list[SourceCitee] = Field(min_length=1)


class CompteRendu(_Strict):
    titre: CourtRempli
    corps: Corps
    projet: Court = ""
    sources: list[SourceCitee]


class Email(_Strict):
    objet: CourtRempli
    corps: Corps
    sources: list[SourceCitee]


class Reporting(_Strict):
    titre: CourtRempli
    projet: CourtRempli
    corps: Corps
    sources: list[SourceCitee]


class ConflitFichier(_Strict):
    """Un fichier a été modifié à la main : la nouvelle version attend, avec ses différences."""

    chemin: CourtRempli
    actuel: str
    nouveau: Corps
    differences: str
    empreinte_actuelle: str


_MODELES: dict[str, type[_Strict]] = {
    **dict.fromkeys(ELEMENTS, Element),
    "fiche": Fiche,
    "compte_rendu": CompteRendu,
    "email": Email,
    "reporting": Reporting,
    "conflit": ConflitFichier,
}
# Ce qu'une personne ne change pas en corrigeant : les preuves et la destination
_FIGES = ("sources", "chemin", "actuel", "empreinte_actuelle", "differences", "genre", "echeance_dite")


def valider_contenu(type: str, contenu: dict[str, Any], origine: dict[str, Any] | None = None) -> dict[str, Any]:
    if origine is not None:
        contenu = {**contenu, **{k: origine[k] for k in _FIGES if k in origine}}
    try:
        return _MODELES[type].model_validate(contenu).model_dump()
    except (ValidationError, KeyError) as e:
        champs = ",".join(".".join(map(str, x["loc"])) for x in e.errors()) if isinstance(e, ValidationError) else type
        raise Invalide("contenu_invalide", f"champs : {champs}") from None
