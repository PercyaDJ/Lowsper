"""Envois par morceaux : reprise après coupure, contrôle d'intégrité, taille bornée."""

import hashlib
import json
import os
import shutil
import sqlite3
import time
from pathlib import Path
from typing import Any

from ..journal.chaine import noter
from . import reunions
from .base import nouvel_id, transaction
from .contexte import Conflit, Contexte, Introuvable, Invalide, Role

MORCEAU = 4 * 1024 * 1024
EN_COURS_MAX = 20
QUOTA = 10 * 1024**3  # octets par personne, fichiers encore présents ou en cours d'envoi
RESERVE = 1024**3  # place toujours laissée sur le disque


def commencer(
    c: sqlite3.Connection, ctx: Contexte, espace_id: str, nom: str, genre: str, taille: int, options: dict[str, Any],
    taille_max: int, dossier: Path,
) -> str:  # fmt: skip
    ctx.exiger(espace_id, Role.MEMBRE)
    if not 0 < taille <= taille_max:
        raise Invalide("fichier_trop_grand" if taille > 0 else "fichier_vide")
    eid = nouvel_id()
    with transaction(c):
        n = c.execute(
            "SELECT count(*) FROM envois WHERE utilisateur_id IS ? AND termine=0", (ctx.utilisateur_id,)
        ).fetchone()[0]
        if n >= EN_COURS_MAX:
            raise Invalide("trop_d_envois")
        # Un son transcrit est déjà effacé : seul ce qui occupe ou va occuper le disque compte
        siens = c.execute("SELECT id, taille, termine FROM envois WHERE utilisateur_id IS ?", (ctx.utilisateur_id,))
        total = sum(r["taille"] for r in siens if not r["termine"] or (dossier / r["id"]).exists())
        if total + taille > max(QUOTA, taille_max):
            raise Invalide("trop_d_envois")
        attendus = c.execute("SELECT coalesce(sum(taille - recu), 0) FROM envois WHERE termine=0").fetchone()[0]
        if shutil.disk_usage(dossier).free < taille + attendus + RESERVE:
            raise Invalide("disque_plein")
        c.execute(
            "INSERT INTO envois (id, espace_id, utilisateur_id, nom, genre, taille, options, cree_le)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (eid, espace_id, ctx.utilisateur_id, Path(nom).name[:200], genre, taille, json.dumps(options), time.time()),
        )
        noter(c, ctx.acteur, "envoi_commence", espace_id, eid, genre=genre, taille=taille)
    return eid


def lire(c: sqlite3.Connection, ctx: Contexte, envoi_id: str) -> sqlite3.Row:
    """Un envoi n'est visible que de la personne qui l'a commencé."""
    r = c.execute("SELECT * FROM envois WHERE id=?", (envoi_id,)).fetchone()
    if not r or r["utilisateur_id"] != ctx.utilisateur_id:
        raise Introuvable
    ctx.exiger(r["espace_id"], Role.MEMBRE)
    return r  # type: ignore[no-any-return]


def recevoir(
    c: sqlite3.Connection, ctx: Contexte, envoi_id: str, position: int, donnees: bytes, empreinte: str, dossier: Path
) -> int:
    """Ajoute un morceau. Un morceau déjà reçu est accepté sans effet. Retourne le total reçu."""
    bonne = hashlib.sha256(donnees).hexdigest() == empreinte
    with transaction(c):
        r = lire(c, ctx, envoi_id)
        if not bonne:
            raise Invalide("morceau_altere")
        if r["termine"]:
            raise Conflit("envoi_termine")
        attendu = min(MORCEAU, r["taille"] - position)
        if position % MORCEAU or position < 0 or len(donnees) != attendu:
            raise Invalide("morceau_invalide")
        if position < r["recu"]:
            return int(r["recu"])
        if position > r["recu"]:
            raise Conflit("morceau_manquant")
        if shutil.disk_usage(dossier).free < len(donnees) + RESERVE // 2:
            raise Invalide("disque_plein")
        with (dossier / envoi_id).open("r+b" if position else "wb") as f:
            f.seek(position)
            f.write(donnees)
            f.truncate()
            f.flush()
            os.fsync(f.fileno())
        c.execute(
            "UPDATE envois SET recu=recu+?, empreintes=empreintes||? WHERE id=?", (len(donnees), empreinte, envoi_id)
        )
        return int(r["recu"]) + len(donnees)


def verifier(c: sqlite3.Connection, ctx: Contexte, envoi_id: str, empreinte: str) -> sqlite3.Row:
    """Fin d'envoi : tout est reçu, et l'empreinte des empreintes de morceaux est celle de l'expéditeur."""
    r = lire(c, ctx, envoi_id)
    if r["recu"] != r["taille"]:
        raise Conflit("envoi_incomplet")
    if hashlib.sha256(r["empreintes"].encode()).hexdigest() != empreinte:
        raise Invalide("fichier_altere")
    return r


def abandonner(c: sqlite3.Connection, ctx: Contexte, envoi_id: str, dossier: Path) -> None:
    with transaction(c):
        r = lire(c, ctx, envoi_id)
        if r["termine"]:
            raise Conflit("envoi_termine")
        c.execute("DELETE FROM envois WHERE id=?", (envoi_id,))
        noter(c, ctx.acteur, "envoi_abandonne", r["espace_id"], envoi_id)
    (dossier / envoi_id).unlink(missing_ok=True)


def confirmer(c: sqlite3.Connection, envoi_id: str) -> None:
    c.execute("UPDATE envois SET termine=1 WHERE id=?", (envoi_id,))


def rattacher(c: sqlite3.Connection, envoi_id: str, reunion_id: str) -> None:
    c.execute("UPDATE envois SET termine=1, reunion_id=? WHERE id=?", (reunion_id, envoi_id))


def de_reunion(c: sqlite3.Connection, ctx: Contexte, reunion_id: str) -> list[str]:
    """Tous les envois rattachés à une réunion, du plus récent au plus ancien."""
    espace_id = reunions.lire(c, ctx, reunion_id)["espace_id"]
    ctx.exiger(str(espace_id), Role.MEMBRE)
    return [r[0] for r in c.execute("SELECT id FROM envois WHERE reunion_id=? ORDER BY cree_le DESC", (reunion_id,))]


def refuser(c: sqlite3.Connection, envoi_id: str, code: str) -> None:
    c.execute("UPDATE envois SET termine=1, erreur=? WHERE id=?", (code, envoi_id))


def expires(c: sqlite3.Connection, avant: float) -> list[tuple[str, str, str | None]]:
    """Pour la purge : envois plus anciens que la limite, quel que soit leur état."""
    return [tuple(r) for r in c.execute("SELECT id, espace_id, reunion_id FROM envois WHERE cree_le < ?", (avant,))]


def oublier(c: sqlite3.Connection, envoi_id: str) -> None:
    c.execute("DELETE FROM envois WHERE id=?", (envoi_id,))


def connus(c: sqlite3.Connection) -> set[str]:
    return {r[0] for r in c.execute("SELECT id FROM envois")}
