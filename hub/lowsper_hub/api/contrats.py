"""Corps des requêtes. Tout champ inconnu est refusé."""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from ..acces.contexte import Role

Ligne = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
Secret = Annotated[str, StringConstraints(min_length=1, max_length=300)]
Empreinte = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class _Corps(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PremierAdmin(_Corps):
    jeton: Secret
    identifiant: Ligne
    nom: Ligne
    mot_de_passe: Secret


class Activation(_Corps):
    jeton: Secret
    mot_de_passe: Secret


class Connexion(_Corps):
    identifiant: Ligne
    mot_de_passe: Secret


class NouveauCompte(_Corps):
    identifiant: Ligne
    nom: Ligne
    admin: bool = False


class Compte(_Corps):
    actif: bool
    admin: bool


class NouvelEspace(_Corps):
    nom: Ligne
    langue: Literal["fr", "en"] = "fr"


class Reglages(_Corps):
    dossier_notes: Ligne | None = None
    vocabulaire: Annotated[str, StringConstraints(max_length=1000)] = ""


class Droit(_Corps):
    role: Role | None


class NouveauJeton(_Corps):
    espace_id: Ligne
    nom: Ligne
    role: Role = Role.LECTEUR
    jours: int = Field(default=90, ge=1, le=365)


class OptionsReunion(_Corps):
    titre: Ligne = ""
    date: Annotated[str, StringConstraints(pattern=r"^\d{4}-\d\d-\d\d$")] | None = None
    heure: Annotated[str, StringConstraints(pattern=r"^\d\d:\d\d$")] | None = None
    projet: Ligne = ""
    langue: Literal["", "fr", "en"] = ""
    marques: Annotated[list[Annotated[int, Field(ge=0, le=100_000)]], Field(max_length=200)] = []


class NouvelEnvoi(_Corps):
    nom: Ligne
    genre: Literal["audio", "note", "meetily"]
    taille: int
    options: OptionsReunion = OptionsReunion()


class FinEnvoi(_Corps):
    empreinte: Empreinte


class ReunionModifiee(_Corps):
    titre: Ligne
    date: Ligne | None
    projet: Ligne = ""
    lu: dict[Ligne, Ligne] = {}


class Intervenant(_Corps):
    cle: Ligne
    nom: Ligne


class Decision(_Corps):
    decision: Literal["valider", "modifier", "rejeter", "rouvrir"]
    contenu: dict[str, Any] | None = None
    motif: Ligne | None = None
    commentaire: Annotated[str, StringConstraints(max_length=500)] = ""
    version: Ligne | None = None  # celle de la proposition affichée ; exigée, sauf pour rouvrir


class Tri(_Corps):
    id: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{16}$")]
    decision: Literal["valider", "rejeter"]
    motif: Ligne | None = None
    version: Ligne


class Relecture(_Corps):
    decisions: Annotated[list[Tri], Field(min_length=1, max_length=500)]


class Phrase(_Corps):
    rang: Annotated[int, Field(ge=0, le=1_000_000)]
    texte: Annotated[str, StringConstraints(min_length=1, max_length=4000)]
    type: Literal["decision", "action", "risque", "question"]


class Correction(_Corps):
    texte: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100_000)]
    lu: Annotated[str, StringConstraints(max_length=100_000)]  # texte affiché avant la correction


Chemin = Annotated[str, StringConstraints(min_length=1, max_length=400)]


class FicheCorrigee(_Corps):
    chemin: Chemin
    titre: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)] | None = None
    responsable: Ligne | None = None
    echeance: Annotated[str, StringConstraints(pattern=r"^(\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01]))?$")] | None = (
        None
    )
    projet: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] | None = None
    lu: dict[Ligne, Annotated[str, StringConstraints(max_length=300)]] = {}


class Remplacement(_Corps):
    ancienne: Chemin
    nouvelle: Chemin | None


class Ecart(_Corps):
    cle: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")]


class Question(_Corps):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=400)]


class Statut(_Corps):
    chemin: Annotated[str, StringConstraints(max_length=400)]
    statut: Literal["ouverte", "faite", "abandonnee"]


class Rapport(_Corps):
    projet: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
