"""Index des fiches. La vérité est dans les fichiers : cette table se reconstruit à partir d'eux."""

import json
import re
import sqlite3
from typing import Any

from ..journal.chaine import noter
from ..savoir.fichiers import STATUTS, Coffre, Fiche, modifie_a_la_main, texte_sur
from . import espaces
from .base import nouvel_id, transaction
from .contexte import Conflit, Contexte, Introuvable, Invalide, Role
from .taches import ajouter as ajouter_tache

_CHAMPS = ("type", "titre", "statut", "responsable", "echeance", "projet", "date", "reunion")
_LUS = ("chemin", *_CHAMPS, "reunion_id", "rang", "reports", "erreur")
ELEMENTS = ("decision", "action", "risque", "question")
# Proposition, phrase avant, phrase après, et ce que le Hub avait lu dans la phrase : champ -> (avant, après)
Suivie = tuple[str, str, str, dict[str, tuple[str, str]]]
# Ce qu'une personne corrige dans une fiche déjà validée
MODIFIABLES = ("titre", "responsable", "echeance", "projet")
SUIVIS = ("projet", "date", "reunion", "responsable")  # ce que suivre() recopie de la réunion vers ses fiches


def _entier(v: Any) -> int:
    return v if type(v) is int and 0 <= v < 1_000_000 else 0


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
            " reunion, reunion_id, rang, reports, ident, empreinte) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                espace_id,
                f.chemin,
                *(valeurs[k] for k in _CHAMPS),
                _texte(f.meta.get("reunion_id")),
                _entier(f.meta.get("rang")),
                _entier(f.meta.get("reports")),
                _texte(f.meta.get("id")),
                f.empreinte,
            ),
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
        avant = _ligne(c, espace_id, chemin)["statut"]
        n = c.execute(
            "UPDATE fiches SET statut=?, erreur='' WHERE espace_id=? AND chemin=?"
            " AND type IN ('action', 'question', 'risque')",
            (statut, espace_id, chemin),
        ).rowcount
        if not n:
            raise Introuvable
        ajouter_tache(c, "statut", espace_id, chemin, statut=statut, avant={"statut": avant}, n=nouvel_id())
        noter(c, ctx.acteur, "statut_regle", espace_id, statut=statut)


def corriger(
    c: sqlite3.Connection, ctx: Contexte, espace_id: str, chemin: str, champs: dict[str, str], lu: dict[str, str]
) -> None:
    """Une personne corrige une fiche validée. L'index change tout de suite, le travailleur écrit le fichier.

    lu : valeurs affichées à cette personne. Un champ changé entre-temps par une autre doit être relu.
    """
    ctx.exiger(espace_id, Role.MEMBRE)
    ctx.exiger_humain()
    if not champs or not set(champs) <= set(MODIFIABLES) or champs.get("titre") == "":
        raise Invalide("contenu_invalide")
    with transaction(c):
        f = _ligne(c, espace_id, chemin)
        nouveaux = {k: v for k, v in champs.items() if v != f[k]}
        if any(k in lu and lu[k] != f[k] for k in nouveaux):
            raise Conflit("contenu_change")
        if not nouveaux:
            return
        repousse = nouveaux.get("echeance", "") > f["echeance"] > ""
        c.execute(
            "UPDATE fiches SET titre=?, responsable=?, echeance=?, projet=?, reports=reports+?, erreur=''"
            " WHERE espace_id=? AND chemin=?",
            (*(nouveaux.get(k, f[k]) for k in MODIFIABLES), int(repousse), espace_id, chemin),
        )
        avant = {k: f[k] for k in (*nouveaux, "reports")}
        ajouter_tache(c, "corriger", espace_id, chemin, champs=nouveaux, avant=avant, n=nouvel_id())
        noter(c, ctx.acteur, "fiche_corrigee", espace_id, champs=",".join(sorted(nouveaux)))


def _ligne(c: sqlite3.Connection, espace_id: str, chemin: str) -> sqlite3.Row:
    f = c.execute(
        "SELECT * FROM fiches WHERE espace_id=? AND chemin=? AND type IN (SELECT value FROM json_each(?))",
        (espace_id, chemin, json.dumps(ELEMENTS)),
    ).fetchone()
    if not f:
        raise Introuvable
    return f  # type: ignore[no-any-return]


def remplacer(c: sqlite3.Connection, ctx: Contexte, espace_id: str, ancienne: str, nouvelle: str | None) -> None:
    """Une personne dit qu'une décision en remplace une autre. nouvelle None : l'ancienne redevient valable."""
    ctx.exiger(espace_id, Role.MEMBRE)
    ctx.exiger_humain()
    with transaction(c):
        f = [_ligne(c, espace_id, x) for x in (ancienne, nouvelle) if x is not None]
        if any(x["type"] != "decision" for x in f) or ancienne == nouvelle:
            raise Invalide("contenu_invalide")
        champs = {"statut": "", "remplacee_par": ""}
        if nouvelle is not None:
            nom = nouvelle.rsplit("/", 1)[-1].removesuffix(".md")
            champs = {"statut": "remplacee", "remplacee_par": f"[[{nom}]]"}
        c.execute(
            "UPDATE fiches SET statut=?, erreur='' WHERE espace_id=? AND chemin=?",
            (champs["statut"], espace_id, ancienne),
        )
        avant = {"statut": f[0]["statut"]}
        ajouter_tache(c, "corriger", espace_id, ancienne, champs=champs, avant=avant, n=nouvel_id())
        noter(c, ctx.acteur, "decision_remplacee" if nouvelle else "decision_retablie", espace_id)


def suivre(
    c: sqlite3.Connection,
    ctx: Contexte,
    rid: str,
    espace_id: str,
    champ: str,
    avant: str,
    apres: str,
    rangs: set[int] | None = None,
) -> None:
    """Un nom, un projet ou un titre changé dans la réunion est suivi par ses fiches déjà écrites."""
    ctx.exiger(espace_id, Role.MEMBRE)
    if champ not in SUIVIS:
        raise Invalide("contenu_invalide")
    if avant == apres:
        return
    with transaction(c):
        for f in c.execute(
            "SELECT * FROM fiches WHERE espace_id=? AND reunion_id=? AND type IN (SELECT value FROM json_each(?))",
            (espace_id, rid, json.dumps(ELEMENTS)),
        ).fetchall():
            if f[champ] == avant and (not rangs or f["rang"] in rangs):
                # Tout de suite dans l'index : un second changement, avant le travailleur, compare au premier
                # Colonne contrôlée à l'entrée de la fonction, valeurs en paramètres
                # nosemgrep: python.sqlalchemy.security.sqlalchemy-execute-raw-query.sqlalchemy-execute-raw-query
                c.execute(
                    f"UPDATE fiches SET {champ}=? WHERE espace_id=? AND chemin=?",  # noqa: S608
                    (apres, espace_id, f["chemin"]),
                )
                ajouter_tache(
                    c, "corriger", espace_id, f["chemin"], champs={champ: apres}, avant={champ: avant}, n=nouvel_id()
                )


def suivre_voix(c: sqlite3.Connection, ctx: Contexte, rid: str, espace_id: str, siens: set[int], nom: str) -> None:
    """Une voix reçoit un nom : les fiches qui la citent disent qui a parlé."""
    ctx.exiger(espace_id, Role.MEMBRE)
    with transaction(c):
        for f in c.execute(
            "SELECT chemin, rang FROM fiches WHERE espace_id=? AND reunion_id=? AND ident<>''"
            " AND type IN (SELECT value FROM json_each(?))",
            (espace_id, rid, json.dumps(ELEMENTS)),
        ).fetchall():
            if f["rang"] in siens:
                ajouter_tache(c, "corriger", espace_id, f["chemin"], champs={"intervenant": nom}, n=nouvel_id())


def suivre_citations(c: sqlite3.Connection, ctx: Contexte, espace_id: str, suivies: list[Suivie]) -> None:
    """Texte corrigé dans la réunion : la fiche déjà écrite cite la phrase corrigée, et ce qui en était lu."""
    ctx.exiger(espace_id, Role.MEMBRE)
    with transaction(c):
        for pid, avant, apres, lus in suivies:
            for f in c.execute("SELECT * FROM fiches WHERE espace_id=? AND ident=?", (espace_id, pid)).fetchall():
                champs = {"citation": apres}
                if f["titre"] == _texte(texte_sur(avant)):
                    champs["titre"] = apres
                champs |= {k: v for k, (ancien, v) in lus.items() if f[k] == _texte(texte_sur(ancien))}
                ajouter_tache(c, "corriger", espace_id, f["chemin"], champs=champs, id=pid, n=nouvel_id())


def retirer(
    c: sqlite3.Connection, ctx: Contexte, espace_id: str, chemin: str, coffre: Coffre, retouchee: bool = False
) -> None:
    """Une validation regrettée : la fiche est effacée, et le compte rendu se refait sans elle.

    retouchee : la personne sait que ce fichier a été modifié à la main, et l'efface quand même.
    """
    ctx.exiger(espace_id, Role.MEMBRE)
    ctx.exiger_humain()
    with transaction(c):
        f = _ligne(c, espace_id, chemin)
        texte = coffre.lire_texte(chemin)
        if not retouchee and texte is not None and modifie_a_la_main(texte):
            raise Conflit("fiche_retouchee")
        ajouter_tache(
            c, "retirer", espace_id, chemin, retouchee=retouchee, de=f["reunion_id"], id=f["ident"], n=nouvel_id()
        )
        noter(c, ctx.acteur, "fiche_retiree", espace_id)


def signaler(
    c: sqlite3.Connection, ctx: Contexte, espace_id: str, chemin: str, coffre: Coffre, avant: dict[str, Any], code: str
) -> None:
    """Le fichier n'a pas pu être écrit : l'index redit ce qu'il contient, et la fiche montre pourquoi."""
    ctx.exiger(espace_id, Role.MEMBRE)
    try:
        f = coffre.lire(chemin)
    except (Invalide, OSError):
        f = None
    with transaction(c):
        if f:
            c.execute("UPDATE fiches SET empreinte='' WHERE espace_id=? AND chemin=?", (espace_id, chemin))
            indexer(c, ctx, espace_id, f)
        for k in ("statut", "reports", *MODIFIABLES) if not f else ():
            if k in avant:
                # Colonne prise dans la liste fermée de la boucle, valeurs en paramètres
                # nosemgrep: python.sqlalchemy.security.sqlalchemy-execute-raw-query.sqlalchemy-execute-raw-query
                c.execute(f"UPDATE fiches SET {k}=? WHERE espace_id=? AND chemin=?", (avant[k], espace_id, chemin))  # noqa: S608
        c.execute("UPDATE fiches SET erreur=? WHERE espace_id=? AND chemin=?", (code, espace_id, chemin))


def retablir_remplacees(c: sqlite3.Connection, ctx: Contexte, espace_id: str, chemin: str, coffre: Coffre) -> None:
    """Une décision retirée ne remplace plus rien : celles qu'elle remplaçait redeviennent valables."""
    ctx.exiger(espace_id, Role.MEMBRE)
    nom = chemin.rsplit("/", 1)[-1].removesuffix(".md")
    with transaction(c):
        for r in c.execute(
            "SELECT chemin, statut FROM fiches WHERE espace_id=? AND statut='remplacee'", (espace_id,)
        ).fetchall():
            f = coffre.lire(r["chemin"])
            if f and f.meta.get("remplacee_par") == f"[[{nom}]]":
                champs = {"statut": "", "remplacee_par": ""}
                c.execute("UPDATE fiches SET statut='' WHERE espace_id=? AND chemin=?", (espace_id, r["chemin"]))
                avant = {"statut": r["statut"]}
                ajouter_tache(c, "corriger", espace_id, r["chemin"], champs=champs, avant=avant, n=nouvel_id())


def chemin_de(c: sqlite3.Connection, ctx: Contexte, espace_id: str, ident: str) -> str | None:
    """Où est aujourd'hui la fiche tirée de cette proposition."""
    ctx.exiger(espace_id)
    r = c.execute("SELECT chemin FROM fiches WHERE espace_id=? AND ident=? LIMIT 1", (espace_id, ident)).fetchone()
    return str(r[0]) if r else None


def oublier(c: sqlite3.Connection, ctx: Contexte, espace_id: str, chemin: str) -> None:
    """Fichier effacé par le travailleur : l'index suit."""
    ctx.exiger(espace_id, Role.MEMBRE)
    with transaction(c):
        c.execute("DELETE FROM fiches WHERE espace_id=? AND chemin=?", (espace_id, chemin))
        espaces.indexer(c, espace_id, "fiche", chemin, [])


def ecarter(c: sqlite3.Connection, ctx: Contexte, espace_id: str, cle: str) -> None:
    """Rapprochement jugé faux ou sans intérêt : il ne revient pas."""
    ctx.exiger(espace_id, Role.MEMBRE)
    ctx.exiger_humain()
    c.execute("INSERT OR IGNORE INTO rapprochements_ecartes VALUES (?,?)", (espace_id, cle))


def ecartes(c: sqlite3.Connection, ctx: Contexte, espace_id: str) -> set[str]:
    ctx.exiger(espace_id)
    return {r[0] for r in c.execute("SELECT cle FROM rapprochements_ecartes WHERE espace_id=?", (espace_id,))}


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
        {k: r[k] for k in _LUS}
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
    return {**{k: r[k] for k in _LUS}, "corps": f.corps, "liens": _liens(c, espace_id, f.corps)}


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
