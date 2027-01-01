"""Import d'une copie de la base de Meetily (meeting_minutes.sqlite).

Schéma relevé dans le dépôt public Zackriya-Solutions/meetily (licence MIT), version 0.5.1, commit
82e72c28362254831c2bdf3bf6f4af3111196ba8, dossier frontend/src-tauri/migrations. Aucun code repris.

La base contient aussi des clés d'API (table settings) : l'autorisateur SQLite interdit de lire
autre chose que les deux tables utiles, et la copie déposée est supprimée après l'import.
"""

import hashlib
import json
import re
import sqlite3
import time
from collections import defaultdict
from pathlib import Path

from ..acces.contexte import Invalide
from ..acces.reunions import Replique, Source
from ..extraction.enrichir import langue_de

_COLONNES = {
    "meetings": {"id", "title", "created_at", "updated_at"},
    "transcripts": {"id", "meeting_id", "transcript", "timestamp"},
}
_FACULTATIVES = {"meeting_notes": {"meeting_id", "notes_markdown"}}
_PERMISES = {"meetings", "transcripts", "meeting_notes", "sqlite_master"}
_QUI = {"mic": "Vous", "system": "Participants"}
REUNIONS_MAX = 5000
REPLIQUES_MAX = 200_000
IDENTIFIANT_MAX = 200
TEXTE_MAX = 20_000_000  # caractères, toutes réunions réunies
DELAI_S = 20.0


def _autoriser(action: int, a: str | None, b: str | None, base: str | None, declencheur: str | None) -> int:
    if action == sqlite3.SQLITE_SELECT:
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_READ and a in _PERMISES and declencheur is None:
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_PRAGMA and a == "table_info":
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_FUNCTION and b in ("coalesce", "substr"):
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def lire_base(chemin: Path) -> list[Source]:
    with chemin.open("rb") as f:
        if f.read(16) != b"SQLite format 3\x00":
            raise Invalide("meetily_pas_sqlite")
    # immutable : aucun fichier annexe créé, la copie n'est jamais modifiée
    c = sqlite3.connect(f"file:{chemin.as_posix()}?mode=ro&immutable=1", uri=True)
    try:
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA trusted_schema=OFF")
        c.execute("PRAGMA cell_size_check=ON")
        c.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 5_000_000)
        c.set_authorizer(_autoriser)
        limite = time.monotonic() + DELAI_S
        c.set_progress_handler(lambda: time.monotonic() > limite, 100_000)
        return _lire(c)
    except sqlite3.DatabaseError:
        raise Invalide("meetily_illisible") from None
    finally:
        c.close()


def _colonnes(c: sqlite3.Connection, table: str) -> set[str]:
    # Une vue qui porterait le nom d'une table est refusée
    if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
        return set()
    # Un PRAGMA n'a pas de paramètre : le nom vient des constantes ci-dessus et la table existe, vérifié juste avant
    # nosemgrep: formatted-sql-query, sqlalchemy-execute-raw-query
    return {r["name"] for r in c.execute(f"PRAGMA table_info({table})")}


def _repliques(c: sqlite3.Connection, debut: str, fin: str, qui: str) -> dict[object, list[Replique]]:
    """Toutes les répliques en une seule lecture, bornée en nombre et en taille."""
    ordre = "coalesce(audio_start_time, 0), timestamp" if debut != "NULL" else "timestamp"
    sortie: dict[object, list[Replique]] = defaultdict(list)
    nombre = taille = 0
    for r in c.execute(
        f"SELECT meeting_id, transcript AS texte, {debut} AS debut, {fin} AS fin, {qui} AS qui"  # noqa: S608
        f" FROM transcripts ORDER BY {ordre}"
    ):
        texte = " ".join(str(r["texte"] or "").split())
        nombre, taille = nombre + 1, taille + len(texte)
        if len(str(r["meeting_id"])) > IDENTIFIANT_MAX:
            raise Invalide("meetily_illisible")
        if nombre > REPLIQUES_MAX or taille > TEXTE_MAX:
            raise Invalide("meetily_trop_grande")
        if texte:
            sortie[r["meeting_id"]].append(
                Replique(
                    float(r["debut"] or 0),
                    _QUI.get(str(r["qui"]), "Participants"),
                    texte,
                    float(r["fin"]) if r["fin"] is not None else None,
                )
            )
    return sortie


def _lire(c: sqlite3.Connection) -> list[Source]:
    presentes = {t: _colonnes(c, t) for t in _COLONNES}
    manquantes = [f"{t}.{x}" for t, xs in _COLONNES.items() for x in sorted(xs - presentes[t])]
    if manquantes:
        raise Invalide("meetily_schema_inconnu", "colonnes absentes : " + ", ".join(manquantes))
    t = presentes["transcripts"]
    debut = "audio_start_time" if "audio_start_time" in t else "NULL"
    fin = "audio_end_time" if "audio_end_time" in t else "NULL"
    qui = "speaker" if "speaker" in t else "NULL"
    avec_notes = _FACULTATIVES["meeting_notes"] <= _colonnes(c, "meeting_notes")
    sources = []
    lignes = c.execute(
        "SELECT substr(id, 1, ?) AS id, substr(title, 1, 300) AS title, substr(created_at, 1, 40) AS created_at"
        " FROM meetings ORDER BY created_at LIMIT ?",
        (IDENTIFIANT_MAX + 1, REUNIONS_MAX),
    ).fetchall()
    ids = [m["id"] for m in lignes]
    if any(len(str(i)) > IDENTIFIANT_MAX for i in ids) or None in ids or len(set(ids)) != len(ids):
        raise Invalide("meetily_illisible")  # une base de Meetily n'a jamais deux réunions de même identifiant
    par_reunion = _repliques(c, debut, fin, qui)
    for m in lignes:
        repliques = par_reunion.get(m["id"], [])
        if not repliques:
            continue
        notes = ""
        if avec_notes:
            n = c.execute(
                "SELECT substr(notes_markdown, 1, 20000) FROM meeting_notes WHERE meeting_id=?", (m["id"],)
            ).fetchone()
            notes = str(n[0] or "") if n else ""
        date = re.match(r"\d{4}-\d\d-\d\d", str(m["created_at"]))
        heure = re.search(r"[T ](\d\d:\d\d)", str(m["created_at"]))
        contenu = json.dumps([m["title"], notes, [(r.debut, r.intervenant, r.texte) for r in repliques]])
        sources.append(
            Source(
                genre="meetily",
                cle=f"meetily:{m['id']}",
                empreinte=hashlib.sha256(contenu.encode()).hexdigest(),
                titre=str(m["title"]),
                repliques=repliques,
                date=date[0] if date else None,
                heure=heure[1] if heure else None,
                langue=langue_de(r.texte for r in repliques),
                duree=max((r.fin or r.debut) for r in repliques) or None,
                notes=notes,
            )
        )
    if not sources:
        raise Invalide("meetily_vide")
    return sources
