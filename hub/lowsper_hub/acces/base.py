"""Connexion SQLite, transactions et migrations versionnées."""

import re
import secrets
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from importlib import resources  # nosemgrep: python.lang.compatibility.python37.python37-compatibility-importlib2
from pathlib import Path

Ligne = sqlite3.Row


def maintenant() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def nouvel_id() -> str:
    return secrets.token_hex(8)


def connecter(chemin: Path) -> sqlite3.Connection:
    # Une connexion par requête, passée d'un fil à l'autre par FastAPI, jamais partagée
    c = sqlite3.connect(chemin, timeout=30, isolation_level=None, check_same_thread=False)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA synchronous=NORMAL")
    c.execute("PRAGMA foreign_keys=ON")
    c.execute("PRAGMA trusted_schema=OFF")
    # Une réunion supprimée ne doit pas rester lisible dans les pages libérées
    c.execute("PRAGMA secure_delete=ON")
    return c


@contextmanager
def transaction(c: sqlite3.Connection) -> Iterator[None]:
    """Écriture atomique ; imbriquée, elle rejoint la transaction en cours."""
    if c.in_transaction:
        yield
        return
    c.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        c.execute("ROLLBACK")
        raise
    c.execute("COMMIT")


def migrations() -> list[tuple[int, str]]:
    dossier = resources.files("lowsper_hub.acces") / "migrations"
    trouvees = []
    for f in dossier.iterdir():
        m = re.fullmatch(r"(\d{4})_\w+\.sql", f.name)
        if m:
            trouvees.append((int(m[1]), f.read_text("utf-8")))
    return sorted(trouvees)


def migrer(c: sqlite3.Connection) -> int:
    """Applique les migrations manquantes, chacune dans sa transaction. Retourne la version."""
    toutes = migrations()
    version = int(c.execute("PRAGMA user_version").fetchone()[0])
    if version > toutes[-1][0]:
        raise SystemExit(
            f"Base en version {version}, plus récente que ce programme ({toutes[-1][0]}). "
            "Revenez à la version suivante du Hub, ou restaurez une sauvegarde."
        )
    for numero, sql in toutes:
        if numero > version:
            try:
                c.executescript(f"BEGIN IMMEDIATE;\n{sql}\nPRAGMA user_version={numero};\nCOMMIT;")
            except sqlite3.OperationalError:
                if c.in_transaction:
                    c.execute("ROLLBACK")
                # Un autre processus a pu l'appliquer pendant l'attente du verrou
                if int(c.execute("PRAGMA user_version").fetchone()[0]) < numero:
                    raise
            version = numero
    return version
