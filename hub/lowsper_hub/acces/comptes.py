"""Comptes, sessions, jetons. Aucun secret n'est gardé en clair : seulement son empreinte."""

import hashlib
import ipaddress
import secrets
import sqlite3
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from ..journal.chaine import noter
from .base import maintenant, nouvel_id, transaction
from .contexte import Contexte, Interdit, Introuvable, Invalide, Role, moindre

_HACHEUR = PasswordHasher()  # Argon2id, paramètres par défaut de la bibliothèque (RFC 9106)
# Vérifié quand le compte n'existe pas : même durée de réponse
_LEURRE = _HACHEUR.hash(secrets.token_hex(16))
_CALCULS = threading.BoundedSemaphore(2)
# Au-delà, refus immédiat : une connexion qui attend occupe un fil dont tout le Hub a besoin
_ATTENTE = threading.BoundedSemaphore(6)

SESSION_DUREE = 12 * 3600.0
SESSION_INACTIVITE = 2 * 3600.0
JETON_UNIQUE_DUREE = 72 * 3600.0
MOT_DE_PASSE_MIN = 12
ESSAIS_MAX = 5  # par compte et par adresse
ESSAIS_MAX_COMPTE = 30  # par compte, toutes adresses : un tiers ne bloque pas un compte en cinq essais
ESSAIS_MAX_ADRESSE = 30  # par adresse, tous comptes : un même mot de passe essayé sur chacun
ESSAIS_FENETRE = 15 * 60.0


class TropDEssais(Exception):
    pass


def _h(secret: str) -> str:
    # Secrets aléatoires de 256 bits : une empreinte simple suffit, rien à deviner
    return hashlib.sha256(secret.encode()).hexdigest()


@contextmanager
def _calcul() -> Iterator[None]:
    """Argon2 prend 64 Mo par calcul : deux à la fois au plus, pour qu'une rafale ne vide pas la mémoire."""
    if not _ATTENTE.acquire(blocking=False):
        raise TropDEssais
    try:
        with _CALCULS:
            yield
    finally:
        _ATTENTE.release()


def _hacher(mot: str) -> str:
    if len(mot) < MOT_DE_PASSE_MIN or len(set(mot)) < 5:
        raise Invalide("mot_de_passe_faible")
    if len(mot) > 256:
        raise Invalide("mot_de_passe_long")
    with _calcul():
        return _HACHEUR.hash(mot)


# --- Jetons à usage unique -------------------------------------------------------------------------


def initialisee(c: sqlite3.Connection) -> bool:
    return c.execute("SELECT 1 FROM utilisateurs WHERE admin=1 LIMIT 1").fetchone() is not None


def _jeton_unique(c: sqlite3.Connection, utilisateur_id: str | None) -> str:
    jeton = secrets.token_urlsafe(32)
    c.execute("DELETE FROM jetons_uniques WHERE utilisateur_id IS ? OR expire_le < ?", (utilisateur_id, time.time()))
    c.execute(
        "INSERT INTO jetons_uniques VALUES (?,?,?)",
        (_h(jeton), utilisateur_id, time.time() + JETON_UNIQUE_DUREE),
    )
    return jeton


def jeton_initial(c: sqlite3.Connection) -> str:
    """Commande lancée sur le serveur, tant qu'aucun administrateur n'existe."""
    with transaction(c):
        if initialisee(c):
            raise Invalide("deja_initialise")
        noter(c, "serveur", "jeton_initial_cree")
        return _jeton_unique(c, None)


def jeton_secours(c: sqlite3.Connection, identifiant: str) -> str:
    """Commande lancée sur le serveur : nouveau mot de passe pour un compte existant."""
    with transaction(c):
        r = c.execute("SELECT id FROM utilisateurs WHERE identifiant=?", (identifiant,)).fetchone()
        if not r:
            raise Introuvable
        noter(c, "serveur", "jeton_secours_cree", objet=r["id"])
        return _jeton_unique(c, r["id"])


def _verifier_jeton(c: sqlite3.Connection, jeton: str, premier: bool) -> sqlite3.Row:
    r = c.execute("SELECT * FROM jetons_uniques WHERE empreinte=?", (_h(jeton),)).fetchone()
    if not r or r["expire_le"] < time.time() or (r["utilisateur_id"] is None) != premier:
        raise Invalide("jeton_invalide")
    return r  # type: ignore[no-any-return]


def _consommer(c: sqlite3.Connection, jeton: str, premier: bool) -> str | None:
    r = _verifier_jeton(c, jeton, premier)
    c.execute("DELETE FROM jetons_uniques WHERE empreinte=?", (r["empreinte"],))
    return str(r["utilisateur_id"]) if r["utilisateur_id"] else None


def creer_premier_admin(c: sqlite3.Connection, jeton: str, identifiant: str, nom: str, mot: str) -> str:
    if initialisee(c):
        raise Invalide("deja_initialise")
    # Le jeton d'abord : sans lui, aucun calcul coûteux
    _verifier_jeton(c, jeton, premier=True)
    empreinte = _hacher(mot)
    with transaction(c):
        if initialisee(c):
            raise Invalide("deja_initialise")
        _consommer(c, jeton, premier=True)
        uid = _inserer(c, identifiant, nom, admin=True)
        c.execute("UPDATE utilisateurs SET empreinte=? WHERE id=?", (empreinte, uid))
        noter(c, f"utilisateur:{uid}", "premier_admin_cree", objet=uid)
    return uid


def _tout_fermer(c: sqlite3.Connection, uid: str) -> None:
    """Sessions et jetons d'API : un accès volé ne survit pas au changement de mot de passe."""
    c.execute("DELETE FROM sessions WHERE utilisateur_id=?", (uid,))
    c.execute("UPDATE jetons_api SET revoque=1 WHERE utilisateur_id=?", (uid,))


def activer(c: sqlite3.Connection, jeton: str, mot: str) -> str:
    """Choix du mot de passe avec un lien d'activation. Sessions et jetons d'API sont révoqués."""
    _verifier_jeton(c, jeton, premier=False)
    empreinte = _hacher(mot)
    with transaction(c):
        uid = _consommer(c, jeton, premier=False)
        c.execute("UPDATE utilisateurs SET empreinte=? WHERE id=?", (empreinte, uid))
        _tout_fermer(c, str(uid))
        noter(c, f"utilisateur:{uid}", "mot_de_passe_defini", objet=uid)
    return str(uid)


# --- Sessions --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Session:
    secret: str
    csrf: str


def _reseau(adresse: str) -> str:
    """Une box IPv6 dispose de milliards d'adresses : on compte par réseau."""
    try:
        a = ipaddress.ip_address(adresse)
    except ValueError:
        return adresse
    return str(ipaddress.ip_network((a, 64), strict=False)) if a.version == 6 else adresse


def connexion(c: sqlite3.Connection, identifiant: str, mot: str, adresse: str = "") -> Session:
    compte = _h(identifiant.strip().casefold())
    reseau = _h(f"adresse|{_reseau(adresse)}")
    limites = {_h(f"{compte}|{adresse}"): ESSAIS_MAX, compte: ESSAIS_MAX_COMPTE, reseau: ESSAIS_MAX_ADRESSE}
    instant = time.time()
    # L'essai est compté avant la vérification : des requêtes simultanées ne passent pas la limite
    with transaction(c):
        c.execute("DELETE FROM tentatives WHERE quand < ?", (time.time() - ESSAIS_FENETRE,))
        trop = any(
            c.execute("SELECT count(*) FROM tentatives WHERE cle=?", (cle,)).fetchone()[0] >= maxi
            for cle, maxi in limites.items()
        )
        if not trop:
            c.executemany("INSERT INTO tentatives VALUES (?,?)", [(cle, instant) for cle in limites])
    if trop:
        raise TropDEssais
    u = c.execute("SELECT * FROM utilisateurs WHERE identifiant=? AND actif=1", (identifiant.strip(),)).fetchone()
    try:
        with _calcul():
            _HACHEUR.verify(u["empreinte"] if u and u["empreinte"] else _LEURRE, mot[:256])
        bon = bool(u and u["empreinte"])
    except (VerificationError, InvalidHashError):
        bon = False
    if not bon:
        with transaction(c):
            noter(c, f"utilisateur:{u['id']}" if u else "inconnu", "connexion_refusee")
        raise Invalide("identifiants_incorrects")
    with transaction(c):
        c.executemany("DELETE FROM tentatives WHERE cle=?", [(cle,) for cle in limites if cle != reseau])
        c.execute("DELETE FROM tentatives WHERE cle=? AND quand=?", (reseau, instant))
        c.execute("DELETE FROM sessions WHERE expire_le < ?", (time.time(),))
        s = Session(secrets.token_urlsafe(32), secrets.token_urlsafe(32))
        t = time.time()
        c.execute(
            "INSERT INTO sessions VALUES (?,?,?,?,?,?)",
            (_h(s.secret), u["id"], s.csrf, t, t, t + SESSION_DUREE),
        )
        noter(c, f"utilisateur:{u['id']}", "connexion")
    return s


def _roles(c: sqlite3.Connection, uid: str) -> dict[str, Role]:
    return {
        r["espace_id"]: Role(r["role"])
        for r in c.execute("SELECT espace_id, role FROM membres WHERE utilisateur_id=?", (uid,))
    }


def par_session(c: sqlite3.Connection, secret: str) -> tuple[Contexte, str] | None:
    """Identité et jeton CSRF d'une session valide, sinon None."""
    t = time.time()
    r = c.execute(
        "SELECT s.*, u.nom, u.admin FROM sessions s JOIN utilisateurs u ON u.id=s.utilisateur_id"
        " WHERE s.empreinte=? AND s.expire_le>? AND s.vue_le>? AND u.actif=1",
        (_h(secret), t, t - SESSION_INACTIVITE),
    ).fetchone()
    if not r:
        return None
    if t - r["vue_le"] > 60:
        c.execute("UPDATE sessions SET vue_le=? WHERE empreinte=?", (t, r["empreinte"]))
    uid = r["utilisateur_id"]
    return (
        Contexte(f"utilisateur:{uid}", uid, r["nom"], bool(r["admin"]), True, _roles(c, uid)),
        str(r["csrf"]),
    )


def par_jeton(c: sqlite3.Connection, secret: str) -> Contexte | None:
    """Identité d'un jeton d'API : un seul espace, jamais plus que le rôle actuel de son propriétaire."""
    r = c.execute(
        "SELECT j.* FROM jetons_api j JOIN utilisateurs u ON u.id=j.utilisateur_id"
        " WHERE j.empreinte=? AND j.revoque=0 AND j.expire_le>? AND u.actif=1",
        (_h(secret), time.time()),
    ).fetchone()
    if not r:
        return None
    role = _roles(c, r["utilisateur_id"]).get(r["espace_id"])
    if role is None:
        return None
    return Contexte(
        f"jeton:{r['id']}",
        r["utilisateur_id"],
        r["nom"],
        roles={r["espace_id"]: moindre(role, Role(r["role"]))},
    )


def deconnexion(c: sqlite3.Connection, ctx: Contexte, secret: str) -> None:
    with transaction(c):
        c.execute("DELETE FROM sessions WHERE empreinte=?", (_h(secret),))
        noter(c, ctx.acteur, "deconnexion")


def fermer_sessions(c: sqlite3.Connection, ctx: Contexte, uid: str) -> int:
    """Révoque toutes les sessions d'un compte : le sien, ou n'importe lequel pour l'administrateur."""
    if uid != ctx.exiger_humain():
        ctx.exiger_admin()
    with transaction(c):
        n = c.execute("DELETE FROM sessions WHERE utilisateur_id=?", (uid,)).rowcount
        noter(c, ctx.acteur, "sessions_fermees", objet=uid, nombre=n)
    return int(n)


# --- Personnes (administrateur) --------------------------------------------------------------------


def _inserer(c: sqlite3.Connection, identifiant: str, nom: str, admin: bool) -> str:
    identifiant, nom = identifiant.strip(), " ".join(nom.split())
    if not 3 <= len(identifiant) <= 80 or any(x.isspace() for x in identifiant):
        raise Invalide("identifiant_invalide")
    if not 1 <= len(nom) <= 80:
        raise Invalide("nom_invalide")
    if c.execute("SELECT 1 FROM utilisateurs WHERE identifiant=?", (identifiant,)).fetchone():
        raise Invalide("identifiant_pris")
    uid = nouvel_id()
    c.execute(
        "INSERT INTO utilisateurs (id, identifiant, nom, admin, cree_le) VALUES (?,?,?,?,?)",
        (uid, identifiant, nom, int(admin), maintenant()),
    )
    return uid


def creer(c: sqlite3.Connection, ctx: Contexte, identifiant: str, nom: str, admin: bool) -> tuple[str, str]:
    """Crée un compte sans mot de passe. Retourne son identifiant interne et un jeton d'activation."""
    ctx.exiger_admin()
    with transaction(c):
        uid = _inserer(c, identifiant, nom, admin)
        noter(c, ctx.acteur, "compte_cree", objet=uid, admin=admin)
        return uid, _jeton_unique(c, uid)


def nouveau_jeton(c: sqlite3.Connection, ctx: Contexte, uid: str) -> str:
    ctx.exiger_admin()
    with transaction(c):
        if not c.execute("SELECT 1 FROM utilisateurs WHERE id=?", (uid,)).fetchone():
            raise Introuvable
        noter(c, ctx.acteur, "jeton_activation_cree", objet=uid)
        return _jeton_unique(c, uid)


def modifier(c: sqlite3.Connection, ctx: Contexte, uid: str, actif: bool, admin: bool) -> None:
    ctx.exiger_admin()
    with transaction(c):
        if not c.execute("SELECT 1 FROM utilisateurs WHERE id=?", (uid,)).fetchone():
            raise Introuvable
        c.execute("UPDATE utilisateurs SET actif=?, admin=? WHERE id=?", (int(actif), int(admin), uid))
        if not c.execute("SELECT 1 FROM utilisateurs WHERE admin=1 AND actif=1").fetchone():
            raise Invalide("dernier_admin")
        if not actif:
            _tout_fermer(c, uid)
        noter(c, ctx.acteur, "compte_modifie", objet=uid, actif=actif, admin=admin)


def lister(c: sqlite3.Connection, ctx: Contexte) -> list[dict[str, object]]:
    ctx.exiger_admin()
    return [
        {
            "id": r["id"],
            "identifiant": r["identifiant"],
            "nom": r["nom"],
            "admin": bool(r["admin"]),
            "actif": bool(r["actif"]),
            "active": r["empreinte"] is not None,
        }
        for r in c.execute("SELECT * FROM utilisateurs ORDER BY nom")
    ]


def annuaire(c: sqlite3.Connection, ctx: Contexte, espace_id: str) -> list[dict[str, object]]:
    """Noms des comptes actifs, pour l'administrateur d'un espace qui veut y ajouter quelqu'un."""
    if not ctx.admin:
        ctx.exiger(espace_id, Role.ADMINISTRATEUR)
    return [dict(r) for r in c.execute("SELECT id, nom FROM utilisateurs WHERE actif=1 ORDER BY nom")]


# --- Jetons d'API ----------------------------------------------------------------------------------


def creer_jeton_api(
    c: sqlite3.Connection, ctx: Contexte, espace_id: str, nom: str, role: Role, jours: int
) -> tuple[str, str]:
    uid = ctx.exiger_humain()
    if role is Role.ADMINISTRATEUR:
        raise Interdit
    ctx.exiger(espace_id, role)
    nom = " ".join(nom.split())
    if not 1 <= len(nom) <= 60 or not 1 <= jours <= 365:
        raise Invalide("jeton_parametres")
    secret, jid = "hub_" + secrets.token_urlsafe(32), nouvel_id()
    with transaction(c):
        c.execute(
            "INSERT INTO jetons_api (id, empreinte, nom, utilisateur_id, espace_id, role, cree_le, expire_le)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (jid, _h(secret), nom, uid, espace_id, role.value, maintenant(), time.time() + jours * 86400),
        )
        noter(c, ctx.acteur, "jeton_api_cree", espace_id, jid, role=role.value, jours=jours)
    return jid, secret


def lister_jetons_api(c: sqlite3.Connection, ctx: Contexte) -> list[dict[str, object]]:
    """Les siens ; tous pour l'administrateur, qui doit pouvoir les révoquer."""
    uid = ctx.exiger_humain()
    return [
        dict(r)
        for r in c.execute(
            "SELECT j.id, j.nom, j.espace_id, j.role, j.cree_le, j.expire_le, u.nom AS personne, e.nom AS espace"
            " FROM jetons_api j JOIN utilisateurs u ON u.id=j.utilisateur_id JOIN espaces e ON e.id=j.espace_id"
            " WHERE (j.utilisateur_id=? OR ?) AND j.revoque=0 AND j.expire_le>? ORDER BY j.cree_le",
            (uid, int(ctx.admin), time.time()),
        )
    ]


def revoquer_jeton_api(c: sqlite3.Connection, ctx: Contexte, jid: str) -> None:
    uid = ctx.exiger_humain()
    with transaction(c):
        n = c.execute(
            "UPDATE jetons_api SET revoque=1 WHERE id=? AND (utilisateur_id=? OR ?)",
            (jid, uid, int(ctx.admin)),
        ).rowcount
        if not n:
            raise Introuvable
        noter(c, ctx.acteur, "jeton_api_revoque", objet=jid)
