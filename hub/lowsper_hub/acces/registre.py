"""Lecture du journal : l'administrateur de l'instance voit tout, celui d'un espace voit le sien."""

import json
import sqlite3
from typing import Any

from .contexte import Contexte, Role


def lister(
    c: sqlite3.Connection, ctx: Contexte, espace_id: str | None = None, avant: int | None = None, limite: int = 100
) -> list[dict[str, Any]]:
    if espace_id is None:
        ctx.exiger_admin()
    elif not ctx.admin:
        ctx.exiger(espace_id, Role.ADMINISTRATEUR)
    return [
        {
            "id": r["id"],
            "quand": r["quand"],
            "acteur": r["nom"] or r["acteur"],
            "action": r["action"],
            "espace": r["espace"],
            "objet": r["objet"],
            "details": json.loads(r["details"]),
        }
        for r in c.execute(
            "SELECT j.*, u.nom, e.nom AS espace FROM journal j"
            " LEFT JOIN utilisateurs u ON j.acteur = 'utilisateur:' || u.id LEFT JOIN espaces e ON e.id=j.espace_id"
            " WHERE (? IS NULL OR j.espace_id=?) AND (? IS NULL OR j.id<?) ORDER BY j.id DESC LIMIT ?",
            (espace_id, espace_id, avant, avant, min(limite, 500)),
        )
    ]
