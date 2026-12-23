"""Entrée des réunions : notes déposées ou surveillées, base Meetily, fichiers audio."""

import logging
import sqlite3
import time
from pathlib import Path

from ..acces import espaces, reunions, taches
from ..acces.contexte import Contexte, Invalide
from . import meetily, notes

journal = logging.getLogger("lowsper_hub")


def enregistrer(c: sqlite3.Connection, ctx: Contexte, eid: str, s: reunions.Source) -> tuple[str, str]:
    rid, issue = reunions.enregistrer(c, ctx, eid, s)
    if issue != "identique":
        taches.ajouter(c, "analyser", eid, rid)
    return rid, issue


def note(c: sqlite3.Connection, ctx: Contexte, eid: str, chemin: Path, nom: str) -> tuple[str, str]:
    if chemin.stat().st_size > notes.TAILLE_MAX:
        raise Invalide("note_trop_grande")
    try:
        texte = chemin.read_text("utf-8")
    except UnicodeDecodeError:
        raise Invalide("note_illisible") from None
    return enregistrer(c, ctx, eid, notes.lire_note(texte, nom))


def base_meetily(c: sqlite3.Connection, ctx: Contexte, eid: str, chemin: Path) -> list[tuple[str, str]]:
    return [enregistrer(c, ctx, eid, s) for s in meetily.lire_base(chemin)]


class Surveillance:
    """Dossiers de notes, monté en lecture seule. Un fichier inchangé (taille, date) n'est pas relu."""

    def __init__(self, racine: Path) -> None:
        self._racine = racine
        self._vus: dict[tuple[str, str], tuple[int, int]] = {}

    def passer(self, c: sqlite3.Connection) -> int:
        n = 0
        for eid, dossier in espaces.surveilles(c):
            ctx = Contexte.systeme("notes", eid)
            base = (self._racine / dossier).resolve()
            if not base.is_dir() or (base != self._racine.resolve() and self._racine.resolve() not in base.parents):
                continue
            for p in sorted(base.rglob("*.md")):
                rel = p.relative_to(self._racine.resolve()).as_posix()
                if p.is_symlink() or any(m.startswith((".", "~")) for m in rel.split("/")):
                    continue
                if base not in p.resolve().parents:
                    continue
                n += self._fichier(c, ctx, eid, p, rel)
        return n

    def _fichier(self, c: sqlite3.Connection, ctx: Contexte, eid: str, p: Path, rel: str) -> int:
        try:
            s = p.stat()
            etat = (s.st_size, s.st_mtime_ns)
            # Un fichier tout juste touché est peut-être en cours de synchronisation : au passage suivant
            if self._vus.get((eid, rel)) == etat or time.time() - s.st_mtime < 2:
                return 0
            _, issue = note(c, ctx, eid, p, rel)
            self._vus[eid, rel] = etat
            return int(issue != "identique")
        except Invalide as e:
            # Tout fichier Markdown n'est pas une réunion : ignoré, sans bloquer les autres
            self._vus[eid, rel] = etat
            journal.info("note ignorée espace=%s code=%s", eid, e.code)
        except OSError as e:
            journal.warning("note illisible espace=%s erreur=%s", eid, type(e).__name__)
        return 0
