"""Espaces, membres, et index de recherche : un index plein texte par espace.

Le cloisonnement de la recherche tient à cette séparation : une requête n'ouvre que l'index d'un
espace déjà autorisé. Rien à filtrer après coup, et le classement ne dépend pas des autres espaces.
"""

import re
import sqlite3
import unicodedata

from ..journal.chaine import noter
from .base import maintenant, nouvel_id, transaction
from .contexte import Contexte, Introuvable, Invalide, Role


def index_de(espace_id: str) -> str:
    """Nom de la table d'index. Le seul nom de table construit du programme : contrôlé ici."""
    if not re.fullmatch(r"[0-9a-f]{16}", espace_id):
        raise Introuvable
    return f"index_{espace_id}"


def creer_index(c: sqlite3.Connection, espace_id: str) -> None:
    c.execute(
        f"CREATE VIRTUAL TABLE {index_de(espace_id)} USING fts5("
        "genre UNINDEXED, objet UNINDEXED, rang UNINDEXED, titre, texte,"
        ' tokenize="unicode61 remove_diacritics 2")'
    )


def _dossier(nom: str) -> str:
    sans_accent = unicodedata.normalize("NFKD", nom).encode("ascii", "ignore").decode()
    propre = re.sub(r"[^A-Za-z0-9]+", "-", sans_accent).strip("-").lower()[:40]
    return propre or "espace"


def creer(c: sqlite3.Connection, ctx: Contexte, nom: str, langue: str = "fr") -> str:
    """L'administrateur qui crée l'espace en devient le premier administrateur d'espace."""
    ctx.exiger_admin()
    uid = ctx.exiger_humain()
    nom = " ".join(nom.split())
    if not 1 <= len(nom) <= 60 or langue not in ("fr", "en"):
        raise Invalide("nom_invalide")
    eid = nouvel_id()
    with transaction(c):
        if c.execute("SELECT 1 FROM espaces WHERE nom=?", (nom,)).fetchone():
            raise Invalide("nom_pris")
        dossier = base = _dossier(nom)
        n = 2
        while c.execute("SELECT 1 FROM espaces WHERE dossier=?", (dossier,)).fetchone():
            dossier, n = f"{base}-{n}", n + 1
        c.execute(
            "INSERT INTO espaces (id, nom, dossier, langue, cree_le) VALUES (?,?,?,?,?)",
            (eid, nom, dossier, langue, maintenant()),
        )
        creer_index(c, eid)
        # Sans ce réglage, les mots d'une réunion supprimée resteraient lisibles dans le fichier de la base
        # Un nom de table ne se passe pas en paramètre : index_de() n'accepte que 16 chiffres hexadécimaux
        # nosemgrep: formatted-sql-query, sqlalchemy-execute-raw-query
        c.execute(f"INSERT INTO {index_de(eid)}({index_de(eid)}, rank) VALUES ('secure-delete', 1)")  # noqa: S608
        c.execute("INSERT INTO membres VALUES (?,?,?)", (eid, uid, Role.ADMINISTRATEUR.value))
        noter(c, ctx.acteur, "espace_cree", eid)
    return eid


def lister(c: sqlite3.Connection, ctx: Contexte, tous: bool = False) -> list[dict[str, object]]:
    """Espaces de la personne. tous : noms de tous les espaces, pour l'administrateur (sans contenu)."""
    if tous:
        ctx.exiger_admin()
    sortie = []
    for r in c.execute("SELECT * FROM espaces ORDER BY nom"):
        role = ctx.roles.get(r["id"])
        if role is not None or tous:
            sortie.append(
                {
                    "id": r["id"],
                    "nom": r["nom"],
                    "langue": r["langue"],
                    "dossier": r["dossier"],
                    "dossier_notes": r["dossier_notes"],
                    "vocabulaire": r["vocabulaire"] if role else "",
                    "role": role.value if role else None,
                }
            )
    return sortie


def lire(c: sqlite3.Connection, ctx: Contexte, espace_id: str) -> sqlite3.Row:
    ctx.exiger(espace_id)
    r = c.execute("SELECT * FROM espaces WHERE id=?", (espace_id,)).fetchone()
    if not r:
        raise Introuvable
    return r  # type: ignore[no-any-return]


def surveilles(c: sqlite3.Connection) -> list[tuple[str, str]]:
    """Pour le travailleur : (espace, sous-dossier de notes surveillé)."""
    return [(r[0], r[1]) for r in c.execute("SELECT id, dossier_notes FROM espaces WHERE dossier_notes IS NOT NULL")]


def identifiants(c: sqlite3.Connection) -> list[str]:
    return [r[0] for r in c.execute("SELECT id FROM espaces")]


def regler_notes(c: sqlite3.Connection, ctx: Contexte, espace_id: str, dossier: str | None) -> None:
    """Associe un sous-dossier du dossier de notes à l'espace. Un dossier ne sert qu'à un espace."""
    ctx.exiger_admin()
    if dossier is not None:
        morceaux = [m for m in dossier.replace("\\", "/").split("/") if m]
        if any(m.startswith(".") or len(m) > 100 for m in morceaux) or len(morceaux) > 6:
            raise Invalide("dossier_invalide")
        dossier = "/".join(morceaux) or "."
    with transaction(c):
        if not c.execute("SELECT 1 FROM espaces WHERE id=?", (espace_id,)).fetchone():
            raise Introuvable
        if dossier is not None:
            for r in c.execute(
                "SELECT dossier_notes d FROM espaces WHERE id<>? AND dossier_notes NOT NULL", (espace_id,)
            ):
                a, b = f"{r['d']}/", f"{dossier}/"
                if "." in (r["d"], dossier) or a.startswith(b) or b.startswith(a):
                    raise Invalide("dossier_deja_utilise")
        c.execute("UPDATE espaces SET dossier_notes=? WHERE id=?", (dossier, espace_id))
        noter(c, ctx.acteur, "dossier_notes_regle", espace_id, actif=dossier is not None)


def regler_vocabulaire(c: sqlite3.Connection, ctx: Contexte, espace_id: str, vocabulaire: str) -> None:
    """Noms propres et sigles de l'espace : la transcription les écrit mieux quand elle les connaît."""
    ctx.exiger(espace_id, Role.ADMINISTRATEUR)
    with transaction(c):
        c.execute("UPDATE espaces SET vocabulaire=? WHERE id=?", (" ".join(vocabulaire.split())[:600], espace_id))
        noter(c, ctx.acteur, "vocabulaire_regle", espace_id)


def membres(c: sqlite3.Connection, ctx: Contexte, espace_id: str) -> list[dict[str, object]]:
    if not ctx.admin:
        ctx.exiger(espace_id, Role.ADMINISTRATEUR)
    return [
        dict(r)
        for r in c.execute(
            "SELECT u.id, u.nom, u.identifiant, m.role FROM membres m JOIN utilisateurs u ON u.id=m.utilisateur_id"
            " WHERE m.espace_id=? ORDER BY u.nom",
            (espace_id,),
        )
    ]


def regler_membre(c: sqlite3.Connection, ctx: Contexte, espace_id: str, uid: str, role: Role | None) -> None:
    """Donne, change ou retire (role None) un droit. L'administrateur de l'instance ou de l'espace."""
    if not ctx.admin:
        ctx.exiger(espace_id, Role.ADMINISTRATEUR)
    ctx.exiger_humain()
    with transaction(c):
        if not c.execute("SELECT 1 FROM espaces WHERE id=?", (espace_id,)).fetchone():
            raise Introuvable
        if not c.execute("SELECT 1 FROM utilisateurs WHERE id=?", (uid,)).fetchone():
            raise Introuvable
        if role is None:
            c.execute("DELETE FROM membres WHERE espace_id=? AND utilisateur_id=?", (espace_id, uid))
            c.execute("UPDATE jetons_api SET revoque=1 WHERE espace_id=? AND utilisateur_id=?", (espace_id, uid))
        else:
            c.execute(
                "INSERT INTO membres VALUES (?,?,?) ON CONFLICT DO UPDATE SET role=excluded.role",
                (espace_id, uid, role.value),
            )
        if not c.execute("SELECT 1 FROM membres WHERE espace_id=? AND role='administrateur'", (espace_id,)).fetchone():
            raise Invalide("dernier_admin")
        noter(c, ctx.acteur, "droit_regle", espace_id, uid, role=role.value if role else None)


# --- Recherche -------------------------------------------------------------------------------------


def indexer(c: sqlite3.Connection, espace_id: str, genre: str, objet: str, lignes: list[tuple[int, str, str]]) -> None:
    """Remplace les entrées d'un objet : (rang, titre, texte)."""
    t = index_de(espace_id)
    # Nom contrôlé par index_de(), valeurs en paramètres
    # nosemgrep: python.sqlalchemy.security.sqlalchemy-execute-raw-query.sqlalchemy-execute-raw-query
    c.execute(f"DELETE FROM {t} WHERE genre=? AND objet=?", (genre, objet))  # noqa: S608
    c.executemany(
        f"INSERT INTO {t} (genre, objet, rang, titre, texte) VALUES (?,?,?,?,?)",  # noqa: S608
        [(genre, objet, rang, titre, texte) for rang, titre, texte in lignes],
    )


def refaire_index(c: sqlite3.Connection) -> None:
    for eid in identifiants(c):
        t = index_de(eid)
        # Nom contrôlé par index_de()
        # nosemgrep: formatted-sql-query, sqlalchemy-execute-raw-query
        c.execute(f"INSERT INTO {t}({t}) VALUES ('rebuild')")  # noqa: S608


def chercher(
    c: sqlite3.Connection,
    ctx: Contexte,
    espace_id: str,
    mots: list[str],
    tous: bool = True,
    limite: int = 30,
    genre: str | None = None,
) -> list[dict[str, object]]:
    """Recherche plein texte dans un espace. tous : tous les mots exigés, sinon au moins un."""
    ctx.exiger(espace_id)
    propres = [m for m in (re.sub(r'["\x00]', " ", m).strip() for m in mots[:20]) if m]
    if not propres:
        return []
    requete = (" AND " if tous else " OR ").join(f'"{m}"*' for m in propres)
    t = index_de(espace_id)
    return [
        dict(r)
        for r in c.execute(
            f"SELECT genre, objet, rang, titre, texte, bm25({t}) AS score FROM {t}"  # noqa: S608
            f" WHERE {t} MATCH ? AND (? IS NULL OR genre=?) ORDER BY score LIMIT ?",
            (requete, genre, genre, limite),
        )
    ]
