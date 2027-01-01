"""Sauvegarde et restauration : une archive .tar.gz avec la base et les fiches, jamais le son ni les modèles."""

import datetime as dt
import json
import os
import shutil
import sqlite3
import sys
import tarfile
import tempfile
from pathlib import Path
from typing import IO

from .. import __version__
from ..config import Config
from ..journal import chaine
from . import base, comptes, espaces

BASE = "hub.db"
FICHES = "savoir"
INFOS = "sauvegarde.json"


def copier_base(source: sqlite3.Connection, cible: Path) -> None:
    """Copie cohérente, même pendant l'utilisation."""
    copie = sqlite3.connect(cible)
    with copie:
        source.backup(copie)
    # Les secrets de connexion n'ont rien à faire dans une sauvegarde : chacun se reconnecte
    copie.executescript(
        "PRAGMA journal_mode=DELETE; PRAGMA secure_delete=ON; DELETE FROM sessions; DELETE FROM jetons_uniques;"
        " DELETE FROM envois; VACUUM;"
    )
    copie.close()


def sauvegarder(cfg: Config, c: sqlite3.Connection, sortie: IO[bytes]) -> None:
    with tempfile.TemporaryDirectory(dir=cfg.donnees, prefix=".sauvegarde-") as d:
        copie, infos = Path(d) / BASE, Path(d) / INFOS
        copier_base(c, copie)
        infos.write_text(
            json.dumps(
                {
                    "hub": __version__,
                    "faite_le": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
                    "version_base": int(c.execute("PRAGMA user_version").fetchone()[0]),
                    "journal": chaine.verifier(c).tete,
                }
            )
        )
        with tarfile.open(fileobj=sortie, mode="w|gz") as t:
            t.add(infos, INFOS)
            t.add(copie, BASE)
            t.add(cfg.savoir, FICHES, filter=_a_garder)


def _a_garder(x: tarfile.TarInfo) -> tarfile.TarInfo | None:
    """Fichiers ordinaires seulement, sans les dossiers cachés (réglages d'Obsidian, états mis de côté)."""
    cache = any(m.startswith(".") for m in x.name.split("/"))
    return x if (x.isfile() or x.isdir()) and not cache else None


def _remplie(cfg: Config) -> bool:
    """Un Hub qui vient de démarrer a déjà une base, mais ni compte ni fiche : rien à y perdre."""
    if any(not p.name.startswith(".") for p in cfg.savoir.iterdir()):
        return True
    if not cfg.base.exists():
        return False
    c = base.connecter(cfg.base)
    try:
        # Sans migrer : après un retour arrière, la base en place est plus récente que ce programme
        version = c.execute("PRAGMA user_version").fetchone()[0]
        return bool(version > base.migrations()[-1][0] or (version and comptes.initialisee(c)))
    finally:
        c.close()


def _schema(c: sqlite3.Connection) -> set[tuple[str, str, str]]:
    return {
        (r[0], r[1], " ".join(str(r[2]).split()))
        for r in c.execute("SELECT type, name, sql FROM sqlite_master")  # sans exception : un nom peut tromper
    }


def _schema_attendu(c: sqlite3.Connection, dossier: Path) -> bool:
    """Tables, index et déclencheurs exactement ceux du Hub : les protections de la base sont bien là."""
    neuve = base.connecter(dossier / "reference.db")
    try:
        base.migrer(neuve)
        for eid in espaces.identifiants(c):
            espaces.creer_index(neuve, eid)
        return _schema(neuve) == _schema(c)
    finally:
        neuve.close()


def _extraire(entree: IO[bytes], donnees: Path, fiches: Path) -> None:
    """Refuse une archive qui, une fois décompressée, remplirait le disque."""
    place, nombre = shutil.disk_usage(fiches).free * 0.9, 0
    with tarfile.open(fileobj=entree, mode="r|gz") as t:
        for m in t:
            place, nombre = place - m.size, nombre + 1
            if place < 0 or nombre > 500_000:
                sys.exit("Cette sauvegarde est trop grande pour le disque.")
            if m.name in (BASE, INFOS):
                t.extract(m, donnees, filter="data")
            elif m.name.split("/")[0] == FICHES:
                t.extract(m, fiches, filter="data")


def restaurer(cfg: Config, entree: IO[bytes], remplacer: bool) -> str:
    """Vérifie tout avant de toucher à quoi que ce soit. L'état précédent est mis de côté, pas effacé."""
    occupee = _remplie(cfg)
    if occupee and not remplacer:
        sys.exit("Ce Hub contient déjà des données. Pour les mettre de côté et restaurer : ajoutez --remplacer")
    if not os.access(cfg.savoir, os.W_OK):
        sys.exit(f"Le dossier des fiches n'est pas inscriptible par l'utilisateur {os.getuid()} du conteneur.")
    marque = f".avant-{dt.datetime.now(dt.UTC):%Y%m%dT%H%M%S}"
    # Même disque que les fiches : la mise en place est un simple renommage
    with (
        tempfile.TemporaryDirectory(dir=cfg.donnees, prefix=".restauration-") as d,
        tempfile.TemporaryDirectory(dir=cfg.savoir, prefix=".restauration-") as s,
    ):
        try:
            _extraire(entree, Path(d), Path(s))
        except (tarfile.TarError, EOFError, OSError):
            sys.exit("Ce fichier n'est pas une sauvegarde du Hub, ou il est abîmé.")
        neuve = Path(d) / BASE
        if not (neuve.is_file() and (Path(d) / INFOS).is_file() and (Path(s) / FICHES).is_dir()):
            sys.exit("Ce fichier n'est pas une sauvegarde du Hub.")
        c = base.connecter(neuve)
        base.migrer(c)
        # L'index de recherche est refait à partir du texte : celui de l'archive n'est jamais lu
        # (CVE-2026-119374 et CVE-2026-154740 de SQLite, par une base fabriquée)
        conforme = _schema_attendu(c, Path(d))
        if not conforme:
            sys.exit("Sauvegarde modifiée : la structure de sa base n'est pas celle du Hub. Rien n'a été changé.")
        espaces.refaire_index(c)
        # Déjà retirés à la sauvegarde : s'il y en a, quelqu'un les a ajoutés
        c.execute("DELETE FROM sessions")
        c.execute("DELETE FROM jetons_uniques")
        c.execute("DELETE FROM envois")
        intacte = c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        v = chaine.verifier(c, json.loads((Path(d) / INFOS).read_text())["journal"])
        c.execute("PRAGMA journal_mode=DELETE")
        c.close()
        if not intacte or v.premiere_erreur is not None or not v.tete_connue:
            sys.exit("Sauvegarde abîmée ou modifiée : rien n'a été changé.")
        _mettre_en_place(cfg, neuve, Path(s) / FICHES, marque)
    return marque if occupee else ""


def _mettre_en_place(cfg: Config, neuve: Path, fiches: Path, marque: str) -> None:
    """Des renommages, défaits dans l'ordre inverse si l'un d'eux échoue."""
    faits: list[tuple[Path, Path]] = []

    def deplacer(de: Path, vers: Path) -> None:
        vers.parent.mkdir(exist_ok=True)
        shutil.move(de, vers)
        faits.append((de, vers))

    try:
        for p in list(cfg.savoir.iterdir()):
            if not p.name.startswith("."):
                deplacer(p, cfg.savoir / marque / p.name)
        for suffixe in ("", "-wal", "-shm"):
            ancien = cfg.base.with_name(cfg.base.name + suffixe)
            if ancien.exists():
                deplacer(ancien, cfg.donnees / f"{marque}-{ancien.name}")
        for p in list(fiches.iterdir()):
            deplacer(p, cfg.savoir / p.name)
        deplacer(neuve, cfg.base)
    except OSError:
        for de, vers in reversed(faits):
            shutil.move(vers, de)
        sys.exit("La restauration a échoué : l'état précédent a été remis en place.")
