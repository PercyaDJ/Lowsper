"""Qui demande, et ce qu'il a le droit de faire. Toute fonction de acces/ appelée pour une
personne reçoit un Contexte. S'en passent : la file de tâches, la purge du son et la surveillance des notes."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum


class Role(StrEnum):
    LECTEUR = "lecteur"
    MEMBRE = "membre"
    ADMINISTRATEUR = "administrateur"


_NIVEAU = {Role.LECTEUR: 1, Role.MEMBRE: 2, Role.ADMINISTRATEUR: 3}


class Introuvable(Exception):
    """L'objet n'existe pas, ou la personne n'a pas à savoir qu'il existe : même réponse."""


class Interdit(Exception):
    """La personne voit l'espace mais son rôle ne suffit pas."""


class Invalide(Exception):
    """Demande incorrecte. Le code est traduit par l'interface."""

    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.code = code


class Conflit(Invalide):
    """L'état a changé entre-temps (réponse 409)."""


def moindre(a: Role, b: Role) -> Role:
    return a if _NIVEAU[a] <= _NIVEAU[b] else b


@dataclass(frozen=True)
class Contexte:
    acteur: str
    utilisateur_id: str | None = None
    nom: str = ""
    admin: bool = False
    # Une session de navigateur, donc une personne présente. Un jeton d'API ne peut pas décider.
    humain: bool = False
    roles: Mapping[str, Role] = field(default_factory=dict)

    @staticmethod
    def systeme(nom: str, espace_id: str) -> "Contexte":
        """Identité du travailleur pour une tâche : un seul espace, aucune décision possible."""
        return Contexte(acteur=f"systeme:{nom}", roles={espace_id: Role.MEMBRE})

    def exiger(self, espace_id: str, role: Role = Role.LECTEUR) -> None:
        actuel = self.roles.get(espace_id)
        if actuel is None:
            raise Introuvable
        if _NIVEAU[actuel] < _NIVEAU[role]:
            raise Interdit

    def exiger_admin(self) -> None:
        if not self.admin:
            raise Interdit

    def exiger_humain(self) -> str:
        if not self.humain or self.utilisateur_id is None:
            raise Interdit
        return self.utilisateur_id
