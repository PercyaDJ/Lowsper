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


def _autoriser(action: int, a: str | None, b: str | None, base: str | None, declencheur: str | None) -> int:
    if action == sqlite3.SQLITE_SELECT:
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_READ and a in _PERMISES and declencheur is None:
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_PRAGMA and a == "table_info":
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_FUNCTION and b == "coalesce":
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
        c.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 50_000_000)
        c.set_authorizer(_autoriser)
        return _lire(c)
    except sqlite3.DatabaseError:
        raise Invalide("meetily_illisible") from None
    finally:
        c.close()


def _colonnes(c: sqlite3.Connection, table: str) -> set[str]:
    # Une vue qui porterait le nom d'une table est refusée
    if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
        return set()
    return {r["name"] for r in c.execute(f"PRAGMA table_info({table})")}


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
    reunions = c.execute("SELECT id, title, created_at FROM meetings ORDER BY created_at LIMIT ?", (REUNIONS_MAX,))
    for m in reunions.fetchall():
        repliques = [
            Replique(
                float(r["debut"] or 0),
                _QUI.get(str(r["qui"]), "Participants"),
                " ".join(str(r["texte"]).split()),
                float(r["fin"]) if r["fin"] is not None else None,
            )
            for r in c.execute(
                f"SELECT transcript AS texte, {debut} AS debut, {fin} AS fin, {qui} AS qui FROM transcripts"  # noqa: S608
                " WHERE meeting_id=? ORDER BY coalesce(audio_start_time, 0), timestamp"
                if debut != "NULL"
                else f"SELECT transcript AS texte, NULL AS debut, NULL AS fin, {qui} AS qui FROM transcripts"  # noqa: S608
                " WHERE meeting_id=? ORDER BY timestamp",
                (m["id"],),
            )
            if str(r["texte"] or "").strip()
        ]
        if not repliques:
            continue
        notes = ""
        if avec_notes:
            n = c.execute("SELECT notes_markdown FROM meeting_notes WHERE meeting_id=?", (m["id"],)).fetchone()
            notes = str(n[0] or "")[:20_000] if n else ""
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
