"""Index des fiches. La vérité est dans les fichiers : cette table se reconstruit à partir d'eux."""

import re
import sqlite3
from typing import Any

from ..journal.chaine import noter
from ..savoir.fichiers import STATUTS, Coffre, Fiche
from . import espaces
from .base import transaction
from .contexte import Contexte, Introuvable, Invalide, Role
from .taches import ajouter as ajouter_tache

_CHAMPS = ("type", "titre", "statut", "responsable", "echeance", "projet", "date", "reunion")


def _texte(v: Any) -> str:
    return " ".join(str(v).split())[:300] if v is not None else ""


def indexer(c: sqlite3.Connection, ctx: Contexte, espace_id: str, f: Fiche) -> bool:
    """Retourne False si la fiche est déjà à jour dans l'index."""
    ctx.exiger(espace_id, Role.MEMBRE)
    r = c.execute("SELECT empreinte FROM fiches WHERE espace_id=? AND chemin=?", (espace_id, f.chemin)).fetchone()
    if r and r[0] == f.empreinte:
        return False
    titre = _texte(f.meta.get("titre")) or f.chemin.rsplit("/", 1)[-1].removesuffix(".md")
    valeurs = {k: _texte(f.meta.get(k)) for k in _CHAMPS}
    valeurs.update(titre=titre, type=valeurs["type"] or "note")
    with transaction(c):
        c.execute("DELETE FROM fiches WHERE espace_id=? AND chemin=?", (espace_id, f.chemin))
        c.execute(
            "INSERT INTO fiches (espace_id, chemin, type, titre, statut, responsable, echeance, projet, date,"
            " reunion, empreinte) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (espace_id, f.chemin, *(valeurs[k] for k in _CHAMPS), f.empreinte),
        )
        espaces.indexer(c, espace_id, "fiche", f.chemin, [(0, titre, f.corps)])
    return True


def synchroniser(c: sqlite3.Connection, ctx: Contexte, espace_id: str, coffre: Coffre) -> int:
    """Relit tous les fichiers de l'espace : ajoute, met à jour, retire. Retourne le nombre de changements."""
    ctx.exiger(espace_id, Role.MEMBRE)
    vus, n = set(), 0
    for f in coffre.parcourir():
        vus.add(f.chemin)
        n += indexer(c, ctx, espace_id, f)
    for r in c.execute("SELECT chemin FROM fiches WHERE espace_id=?", (espace_id,)).fetchall():
        if r[0] not in vus:
            with transaction(c):
                c.execute("DELETE FROM fiches WHERE espace_id=? AND chemin=?", (espace_id, r[0]))
                espaces.indexer(c, espace_id, "fiche", r[0], [])
            n += 1
    return n


def regler_statut(c: sqlite3.Connection, ctx: Contexte, espace_id: str, chemin: str, statut: str) -> None:
    """Une personne déclare une action faite. Le travailleur l'écrit dans la fiche, qui fait foi."""
    ctx.exiger(espace_id, Role.MEMBRE)
    ctx.exiger_humain()
    if statut not in STATUTS:
        raise Invalide("statut_inconnu")
    with transaction(c):
        n = c.execute(
            "UPDATE fiches SET statut=? WHERE espace_id=? AND chemin=? AND type IN ('action', 'question', 'risque')",
            (statut, espace_id, chemin),
        ).rowcount
        if not n:
            raise Introuvable
        ajouter_tache(c, "statut", espace_id, chemin, statut=statut)
        noter(c, ctx.acteur, "statut_regle", espace_id, statut=statut)


def vider(c: sqlite3.Connection, ctx: Contexte, espace_id: str) -> None:
    """Avant une reconstruction complète depuis les fichiers."""
    ctx.exiger(espace_id, Role.MEMBRE)
    with transaction(c):
        for r in c.execute("SELECT chemin FROM fiches WHERE espace_id=?", (espace_id,)).fetchall():
            espaces.indexer(c, espace_id, "fiche", r[0], [])
        c.execute("DELETE FROM fiches WHERE espace_id=?", (espace_id,))


def lister(
    c: sqlite3.Connection, ctx: Contexte, espace_id: str, type: str | None = None, projet: str | None = None
) -> list[dict[str, Any]]:
    ctx.exiger(espace_id)
    return [
        {k: r[k] for k in ("chemin", *_CHAMPS)}
        for r in c.execute(
            "SELECT * FROM fiches WHERE espace_id=? AND (? IS NULL OR type=?) AND (? IS NULL OR projet=?)"
            " ORDER BY type, date DESC, titre",
            (espace_id, type, type, projet, projet),
        )
    ]


def lire(c: sqlite3.Connection, ctx: Contexte, espace_id: str, chemin: str, coffre: Coffre) -> dict[str, Any]:
    """Contenu d'une fiche indexée : un chemin que l'index ne connaît pas n'est jamais ouvert."""
    ctx.exiger(espace_id)
    r = c.execute("SELECT * FROM fiches WHERE espace_id=? AND chemin=?", (espace_id, chemin)).fetchone()
    f = coffre.lire(chemin) if r else None
    if not r or not f:
        raise Introuvable
    return {**{k: r[k] for k in ("chemin", *_CHAMPS)}, "corps": f.corps, "liens": _liens(c, espace_id, f.corps)}


def _liens(c: sqlite3.Connection, espace_id: str, corps: str) -> dict[str, str]:
    """Cible de chaque lien [[Titre]] connu de l'espace."""
    sortie = {}
    for nom in set(re.findall(r"\[\[([^\]|#]{1,200})", corps)):
        r = c.execute(
            "SELECT chemin FROM fiches WHERE espace_id=? AND (chemin=? OR substr(chemin, -length(?))=?) LIMIT 1",
            (espace_id, f"{nom}.md", f"/{nom}.md", f"/{nom}.md"),
        ).fetchone()
        if r:
            sortie[nom] = r[0]
    return sortie
