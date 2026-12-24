"""Journal en ajout seul : chaque ligne porte l'empreinte de la précédente.

Seuls des identifiants, des codes et des nombres y entrent, jamais du contenu de réunion.
"""

import hashlib
import json
import sqlite3
from dataclasses import dataclass

from ..acces.base import maintenant

ORIGINE = "0" * 64
Detail = str | int | float | bool | None


def _empreinte(precedente: str, champs: list[str | None]) -> str:
    brut = json.dumps([precedente, *champs], ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(brut.encode()).hexdigest()


def noter(
    c: sqlite3.Connection,
    acteur: str,
    action: str,
    espace_id: str | None = None,
    objet: str | None = None,
    **details: Detail,
) -> None:
    """À appeler dans la transaction de l'action journalisée : les deux réussissent, ou aucune."""
    if not c.in_transaction:
        raise RuntimeError("le journal s'écrit dans la transaction de l'action")
    derniere = c.execute("SELECT empreinte FROM journal ORDER BY id DESC LIMIT 1").fetchone()
    precedente = derniere[0] if derniere else ORIGINE
    quand = maintenant()
    texte = json.dumps(details, ensure_ascii=False, sort_keys=True)
    c.execute(
        "INSERT INTO journal (quand, acteur, action, espace_id, objet, details, precedente, empreinte)"
        " VALUES (?,?,?,?,?,?,?,?)",
        (
            quand,
            acteur,
            action,
            espace_id,
            objet,
            texte,
            precedente,
            _empreinte(precedente, [quand, acteur, action, espace_id, objet, texte]),
        ),
    )


@dataclass(frozen=True)
class Verification:
    intact: bool
    lignes: int
    tete: str
    premiere_erreur: int | None = None
    tete_connue: bool = True


def verifier(c: sqlite3.Connection, tete_attendue: str | None = None) -> Verification:
    """Relit toute la chaîne. tete_attendue : empreinte notée ailleurs, qui doit s'y trouver encore."""
    precedente, nombre, vue = ORIGINE, 0, tete_attendue in (None, ORIGINE)
    for attendu, r in enumerate(c.execute("SELECT * FROM journal ORDER BY id"), 1):
        calcul = _empreinte(
            precedente, [r["quand"], r["acteur"], r["action"], r["espace_id"], r["objet"], r["details"]]
        )
        if r["id"] != attendu or r["precedente"] != precedente or r["empreinte"] != calcul:
            return Verification(False, nombre, precedente, r["id"], vue)
        precedente, nombre = calcul, nombre + 1
        vue = vue or calcul == tete_attendue
    # Lignes retirées à la fin : la base se souvient du dernier numéro donné
    donnees = c.execute("SELECT coalesce(max(seq), 0) FROM sqlite_sequence WHERE name='journal'").fetchone()[0]
    if donnees > nombre:
        return Verification(False, nombre, precedente, nombre + 1, vue)
    return Verification(vue, nombre, precedente, None, vue)
