"""File de tâches persistée. Une tâche réservée par un travailleur arrêté est reprise à la fin du bail."""

import json
import sqlite3
import time
from dataclasses import dataclass
from typing import Any

from .base import transaction
from .contexte import Contexte

BAIL = 60.0
ESSAIS_MAX = 3


@dataclass(frozen=True)
class Tache:
    id: int
    genre: str
    espace_id: str
    objet: str
    charge: dict[str, Any]
    essais: int


def ajouter(c: sqlite3.Connection, genre: str, espace_id: str, objet: str, **charge: Any) -> None:
    """Sans effet si la même tâche attend déjà."""
    texte = json.dumps(charge, sort_keys=True)
    with transaction(c):
        if not c.execute(
            "SELECT 1 FROM taches WHERE genre=? AND espace_id=? AND objet=? AND charge=? AND etat='attente'",
            (genre, espace_id, objet, texte),
        ).fetchone():
            c.execute(
                "INSERT INTO taches (genre, espace_id, objet, charge, cree_le) VALUES (?,?,?,?,?)",
                (genre, espace_id, objet, texte, time.time()),
            )


def reserver(c: sqlite3.Connection, genres: tuple[str, ...]) -> Tache | None:
    t = time.time()
    with transaction(c):
        r = c.execute(
            "SELECT * FROM taches WHERE genre IN (SELECT value FROM json_each(?))"
            " AND ((etat='attente' AND pas_avant<=?) OR (etat='en_cours' AND bail<?)) ORDER BY id LIMIT 1",
            (json.dumps(genres), t, t),
        ).fetchone()
        if not r:
            return None
        if r["essais"] >= ESSAIS_MAX:
            # Le travailleur est mort trois fois sur cette tâche : ne pas tourner en boucle
            c.execute("UPDATE taches SET etat='echec', erreur='arrets_repetes', charge='{}' WHERE id=?", (r["id"],))
            return Tache(r["id"], "abandon", r["espace_id"], r["objet"], {"genre": r["genre"]}, r["essais"])
        c.execute("UPDATE taches SET etat='en_cours', essais=essais+1, bail=? WHERE id=?", (t + BAIL, r["id"]))
    return Tache(r["id"], r["genre"], r["espace_id"], r["objet"], json.loads(r["charge"]), r["essais"] + 1)


def prolonger(c: sqlite3.Connection, tache_id: int) -> None:
    c.execute("UPDATE taches SET bail=? WHERE id=? AND etat='en_cours'", (time.time() + BAIL, tache_id))


def finir(c: sqlite3.Connection, tache_id: int) -> None:
    """La charge est vidée : un nom de fichier ne doit pas survivre à la réunion supprimée."""
    c.execute("UPDATE taches SET etat='finie', erreur=NULL, charge='{}' WHERE id=?", (tache_id,))


def echouer(c: sqlite3.Connection, t: Tache, erreur: str, definitif: bool) -> bool:
    """Remet la tâche en attente, ou l'abandonne. Retourne True si elle est abandonnée."""
    abandon = definitif or t.essais >= ESSAIS_MAX
    c.execute(
        "UPDATE taches SET etat=?, erreur=?, pas_avant=?, charge=CASE WHEN ? THEN '{}' ELSE charge END WHERE id=?",
        ("echec" if abandon else "attente", erreur, time.time() + 5 * 4 ** (t.essais - 1), abandon, t.id),
    )
    return abandon


def en_attente(c: sqlite3.Connection, ctx: Contexte, espace_id: str) -> int:
    ctx.exiger(espace_id)
    return int(
        c.execute(
            "SELECT count(*) FROM taches WHERE espace_id=? AND etat IN ('attente','en_cours')", (espace_id,)
        ).fetchone()[0]
    )


def documents_en_cours(c: sqlite3.Connection, ctx: Contexte, espace_id: str, rid: str) -> bool:
    """Le compte rendu de cette réunion va être refait : ce que l'on en lit maintenant est dépassé."""
    ctx.exiger(espace_id)
    return bool(
        c.execute(
            "SELECT 1 FROM taches WHERE espace_id=? AND objet=? AND genre='documents'"
            " AND etat IN ('attente','en_cours')",
            (espace_id, rid),
        ).fetchone()
    )
