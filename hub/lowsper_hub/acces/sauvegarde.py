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
    base.migrer(c)
    try:
        return comptes.initialisee(c)
    finally:
        c.close()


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
        with tarfile.open(fileobj=entree, mode="r|gz") as t:
            for m in t:
                if m.name in (BASE, INFOS):
                    t.extract(m, d, filter="data")
                elif m.name.split("/")[0] == FICHES:
                    t.extract(m, s, filter="data")
        neuve = Path(d) / BASE
        if not neuve.is_file():
            sys.exit("Ce fichier n'est pas une sauvegarde du Hub.")
        c = base.connecter(neuve)
        base.migrer(c)
        # L'index de recherche est refait à partir du texte : celui de l'archive n'est jamais lu
        # (CVE-2026-119374 et CVE-2026-154740 de SQLite, par une base fabriquée)
        espaces.refaire_index(c)
        intacte = c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        v = chaine.verifier(c, json.loads((Path(d) / INFOS).read_text())["journal"])
        c.execute("PRAGMA journal_mode=DELETE")
        c.close()
        if not intacte or v.premiere_erreur is not None or not v.tete_connue:
            sys.exit("Sauvegarde abîmée ou modifiée : rien n'a été changé.")
        for p in list(cfg.savoir.iterdir()):
            if not p.name.startswith("."):
                (cfg.savoir / marque).mkdir(exist_ok=True)
                p.rename(cfg.savoir / marque / p.name)
        for suffixe in ("", "-wal", "-shm"):
            ancien = cfg.base.with_name(cfg.base.name + suffixe)
            if ancien.exists():
                ancien.rename(cfg.donnees / f"{marque}-{ancien.name}")
        for p in (Path(s) / FICHES).iterdir():
            p.rename(cfg.savoir / p.name)
        shutil.move(neuve, cfg.base)
    return marque if occupee else ""
