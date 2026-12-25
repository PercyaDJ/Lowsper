"""Propositions : la seule zone où les agents écrivent, et le cycle de décision d'une personne."""

import hashlib
import json
import sqlite3
import statistics
from collections.abc import Iterable
from datetime import datetime
from typing import Any

from ..journal.chaine import noter
from ..validation.contenus import ELEMENTS, valider_contenu
from . import reunions
from .base import maintenant, nouvel_id, transaction
from .contexte import Conflit, Contexte, Introuvable, Invalide, Role
from .taches import ajouter as ajouter_tache

MOTIFS = ("faux", "incomplet", "doublon", "hors_sujet", "mauvais_responsable", "sensible", "autre")
# Ce qu'une personne peut décider, et depuis quel état
TRANSITIONS = {
    "valider": (("controlee",), "validee"),
    "modifier": (("controlee",), "modifiee"),
    "rejeter": (("controlee",), "rejetee"),
    "rouvrir": (("rejetee",), "controlee"),
}


def cle(*morceaux: str) -> str:
    return hashlib.sha256("\x1f".join(morceaux).encode()).hexdigest()[:32]


def cle_element(reunion_id: str, citation: str) -> str:
    """Identité d'un élément : la phrase citée. Elle survit à une mise à jour de la note."""
    return cle(reunion_id, " ".join(citation.lower().split()))


def version(p: sqlite3.Row) -> str:
    """Empreinte de ce qui est affiché : on ne valide que ce que l'on a lu."""
    return cle(p["contenu_final"] or p["contenu"], p["citation"] or "")


def proposer(
    c: sqlite3.Connection,
    ctx: Contexte,
    espace_id: str,
    *,
    type: str,
    agent: str,
    origine: str,
    cle: str,
    contenu: dict[str, Any],
    reunion_id: str | None = None,
    citation: str | None = None,
    rang: int | None = None,
    controles: dict[str, Any] | None = None,
    versions: bool = False,
) -> str | None:
    """Enregistre une proposition contrôlée. Retourne son identifiant, ou None si elle est déjà décidée.

    Dernier verrou de la règle « pas de citation, pas d'affirmation » : la citation est comparée ici
    au texte enregistré, quel que soit l'agent qui la donne.
    versions : pour un document. Une version ouverte est remplacée ; si la dernière est décidée et que
    le contenu a changé, une nouvelle version est proposée.
    """
    ctx.exiger(espace_id, Role.MEMBRE)
    propre = valider_contenu(type, contenu)
    if reunion_id is not None and reunions.lire(c, ctx, reunion_id)["espace_id"] != espace_id:
        raise Introuvable
    if type in ELEMENTS:
        r = c.execute("SELECT texte FROM repliques WHERE reunion_id=? AND rang=?", (reunion_id, rang)).fetchone()
        if not r or not citation or not citation.strip() or citation not in r["texte"]:
            raise Invalide("citation_absente")
    with transaction(c):
        texte = json.dumps(propre, ensure_ascii=False)
        if versions:
            toutes = c.execute(
                "SELECT cle, etat, contenu, contenu_final, perimee FROM propositions"
                " WHERE espace_id=? AND (cle=? OR cle GLOB ?) ORDER BY rowid",
                (espace_id, cle, f"{cle}:*"),
            ).fetchall()
            if toutes and toutes[-1]["etat"] == "controlee":
                cle = toutes[-1]["cle"]
            elif toutes:
                if not toutes[-1]["perimee"] and texte in (toutes[-1]["contenu"], toutes[-1]["contenu_final"]):
                    return None
                cle = f"{cle}:{len(toutes) + 1}"
        ancien = c.execute(
            "SELECT id, etat, origine FROM propositions WHERE espace_id=? AND cle=?", (espace_id, cle)
        ).fetchone()
        valeurs = (
            texte,
            citation,
            rang,
            json.dumps(controles or {}, ensure_ascii=False),
        )
        if ancien:
            c.execute("UPDATE propositions SET perimee=0 WHERE id=?", (ancien["id"],))
            if ancien["etat"] == "controlee" and ancien["origine"] == "personne" and origine != "personne":
                # Choisi par une personne : une nouvelle analyse ne change ni sa catégorie, ni ses mots
                c.execute("UPDATE propositions SET rang=? WHERE id=?", (rang, ancien["id"]))
                return str(ancien["id"])
            if ancien["etat"] != "controlee":
                if rang is not None:
                    c.execute("UPDATE propositions SET rang=? WHERE id=?", (rang, ancien["id"]))
                return None
            c.execute(
                "UPDATE propositions SET contenu=?, citation=?, rang=?, controles=?, type=?, origine=?, agent=?,"
                " contenu_final=CASE WHEN ? THEN NULL ELSE contenu_final END WHERE id=?",
                (*valeurs, type, origine, agent, versions, ancien["id"]),
            )
            c.execute("DELETE FROM objections WHERE proposition_id=?", (ancien["id"],))
            return str(ancien["id"])
        pid = nouvel_id()
        c.execute(
            "INSERT INTO propositions (contenu, citation, rang, controles, id, espace_id, reunion_id, type, agent,"
            " origine, etat, cle, cree_le) VALUES (?,?,?,?,?,?,?,?,?,?,'proposee',?,?)",
            (*valeurs, pid, espace_id, reunion_id, type, agent, origine, cle, maintenant()),
        )
        noter(c, ctx.acteur, "proposition_proposee", espace_id, pid, type=type, agent=agent, origine=origine)
        c.execute("UPDATE propositions SET etat='controlee' WHERE id=?", (pid,))
        noter(c, ctx.acteur, "proposition_controlee", espace_id, pid)
    return pid


def objecter(
    c: sqlite3.Connection,
    ctx: Contexte,
    pid: str,
    code: str,
    gravite: int,
    origine: str = "regles",
    cible: str | None = None,
) -> None:
    p = _ligne(c, ctx, pid, Role.MEMBRE)
    with transaction(c):
        c.execute(
            "INSERT INTO objections VALUES (?,?,?,?,?) ON CONFLICT DO NOTHING",
            (pid, code, gravite, origine, cible),
        )
        noter(c, ctx.acteur, "objection", p["espace_id"], pid, code=code, gravite=gravite)


def perimer_absentes(
    c: sqlite3.Connection, ctx: Contexte, reunion_id: str, types: Iterable[str], cles: set[str], garder_ia: bool
) -> None:
    """Après une nouvelle analyse : retire les éléments ouverts qu'elle ne retrouve plus.

    Un élément décidé reste tant que sa phrase est dans la réunion. garder_ia : l'IA n'a pas répondu
    cette fois, son silence ne prouve rien.
    """
    with transaction(c):
        textes = [r["texte"] for r in reunions.repliques(c, ctx, reunion_id)]
        for t in types:
            for p in c.execute(
                "SELECT id, cle, etat, origine, citation FROM propositions WHERE reunion_id=? AND type=? AND perimee=0",
                (reunion_id, t),
            ).fetchall():
                if p["cle"] in cles:
                    continue
                protegee = p["etat"] != "controlee" or p["origine"] == "personne"
                protegee = protegee or (garder_ia and p["origine"] == "ia")
                if not protegee or not any(p["citation"] in x for x in textes):
                    c.execute("UPDATE propositions SET perimee=1 WHERE id=?", (p["id"],))


def perimer_conflits(c: sqlite3.Connection, ctx: Contexte, espace_id: str, chemin: str, sauf: str | None) -> None:
    """Un seul conflit ouvert par fichier : le plus récent."""
    ctx.exiger(espace_id, Role.MEMBRE)
    c.execute(
        "UPDATE propositions SET perimee=1 WHERE espace_id=? AND type='conflit' AND etat='controlee'"
        " AND json_extract(contenu, '$.chemin')=? AND id IS NOT ?",
        (espace_id, chemin, sauf),
    )


def _ligne(c: sqlite3.Connection, ctx: Contexte, pid: str, role: Role = Role.LECTEUR) -> sqlite3.Row:
    p = c.execute("SELECT * FROM propositions WHERE id=?", (pid,)).fetchone()
    if not p:
        raise Introuvable
    ctx.exiger(p["espace_id"], role)
    return p  # type: ignore[no-any-return]


def _vue(c: sqlite3.Connection, p: sqlite3.Row) -> dict[str, Any]:
    d = {k: p[k] for k in p.keys() if k not in ("cle", "contenu", "contenu_final", "controles")}  # noqa: SIM118
    d["contenu"] = json.loads(p["contenu_final"] or p["contenu"])
    d["controles"] = json.loads(p["controles"])
    d["perimee"] = bool(p["perimee"])
    d["version"] = version(p)
    d["objections"] = [
        dict(o)
        for o in c.execute(
            "SELECT code, gravite, origine, cible FROM objections WHERE proposition_id=? ORDER BY gravite DESC, code",
            (p["id"],),
        )
    ]
    return d


def lister(
    c: sqlite3.Connection,
    ctx: Contexte,
    espace_id: str,
    etats: Iterable[str] = ("controlee",),
    reunion_id: str | None = None,
    perimees: bool = False,
) -> list[dict[str, Any]]:
    ctx.exiger(espace_id)
    return [
        {**_vue(c, p), "reunion": p["r_titre"], "reunion_date": p["r_date"]}
        for p in c.execute(
            "SELECT p.*, r.titre AS r_titre, r.date AS r_date FROM propositions p"
            " LEFT JOIN reunions r ON r.id=p.reunion_id"
            " WHERE p.espace_id=? AND p.etat IN (SELECT value FROM json_each(?))"
            " AND (? IS NULL OR p.reunion_id=?) AND (p.perimee=0 OR ?)"
            " ORDER BY coalesce(r.date, '') DESC, p.reunion_id, p.rang IS NULL, p.rang, p.cree_le",
            (espace_id, json.dumps(list(etats)), reunion_id, reunion_id, int(perimees)),
        ).fetchall()
    ]


def derniere(c: sqlite3.Connection, ctx: Contexte, espace_id: str, cle: str) -> dict[str, Any] | None:
    """Dernière version d'un document, quel que soit son état."""
    ctx.exiger(espace_id)
    p = c.execute(
        "SELECT * FROM propositions WHERE espace_id=? AND (cle=? OR cle GLOB ?) ORDER BY rowid DESC LIMIT 1",
        (espace_id, cle, f"{cle}:*"),
    ).fetchone()
    return _vue(c, p) if p else None


def lire(c: sqlite3.Connection, ctx: Contexte, pid: str) -> dict[str, Any]:
    """Une proposition, avec la citation dans son contexte : deux répliques avant, deux après."""
    p = _ligne(c, ctx, pid)
    d = _vue(c, p)
    d["contexte"] = []
    if p["reunion_id"]:
        r = reunions.lire(c, ctx, p["reunion_id"])
        d["reunion"], d["reunion_date"] = r["titre"], r["date"]
        if p["rang"] is not None:
            d["contexte"] = [
                dict(x) for x in reunions.repliques(c, ctx, p["reunion_id"]) if abs(x["rang"] - p["rang"]) <= 2
            ]
    return d


def decider(
    c: sqlite3.Connection,
    ctx: Contexte,
    pid: str,
    decision: str,
    contenu: dict[str, Any] | None = None,
    motif: str | None = None,
    commentaire: str = "",
    lue: str | None = None,
) -> str:
    """Décision d'une personne, présente dans une session. Retourne le nouvel état.

    lue : version affichée à cette personne. Un contenu remplacé entre-temps doit être relu.
    """
    uid = ctx.exiger_humain()
    p = _ligne(c, ctx, pid, Role.MEMBRE)
    if decision not in TRANSITIONS:
        raise Invalide("decision_inconnue")
    depuis, vers = TRANSITIONS[decision]
    final = None
    if decision == "modifier":
        if contenu is None:
            raise Invalide("contenu_manquant")
        final = json.dumps(valider_contenu(p["type"], contenu, origine=json.loads(p["contenu"])), ensure_ascii=False)
    if decision == "rejeter" and motif not in MOTIFS:
        raise Invalide("motif_manquant")
    with transaction(c):
        p = _ligne(c, ctx, pid, Role.MEMBRE)
        if p["etat"] not in depuis:
            raise Conflit("deja_decidee")
        rouvre = decision == "rouvrir"
        if p["perimee"] and decision in ("valider", "modifier"):
            raise Conflit("perimee")
        if not rouvre and lue != version(p):
            raise Conflit("contenu_change")
        if decision == "valider" and p["contenu_final"]:
            # Correction d'une personne, revenue dans la liste après un échec d'écriture
            final, vers = p["contenu_final"], "modifiee"
        c.execute(
            "UPDATE propositions SET etat=?, contenu_final=?, motif=?, commentaire=?, decide_par=?, decide_le=?"
            " WHERE id=?",
            (
                vers,
                final,
                motif if decision == "rejeter" else None,
                commentaire[:500] if decision == "rejeter" else None,
                None if rouvre else uid,
                None if rouvre else maintenant(),
                pid,
            ),
        )
        noter(
            c,
            ctx.acteur,
            f"proposition_{vers}",
            p["espace_id"],
            pid,
            motif=motif if vers == "rejetee" else None,
        )
        if vers in ("validee", "modifiee"):
            ajouter_tache(c, "executer", p["espace_id"], pid)
        if p["type"] in ELEMENTS:
            # Le compte rendu et l'e-mail suivent les décisions prises sur les éléments
            ajouter_tache(c, "documents", p["espace_id"], p["reunion_id"])
    return vers


def decider_ensemble(c: sqlite3.Connection, ctx: Contexte, rid: str, decisions: list[dict[str, Any]]) -> int:
    """Relecture d'une réunion en une fois : tout est décidé, ou rien si une seule proposition a changé."""
    ctx.exiger_humain()
    with transaction(c):
        for d in decisions:
            if _ligne(c, ctx, d["id"], Role.MEMBRE)["reunion_id"] != rid:
                raise Introuvable
            decider(c, ctx, d["id"], d["decision"], motif=d["motif"], lue=d["version"])
    return len(decisions)


def retirer(c: sqlite3.Connection, ctx: Contexte, espace_id: str, chemin: str, pid: str, rid: str) -> None:
    """La fiche a été effacée à la demande d'une personne : l'élément sort aussi du compte rendu.

    pid : lu dans la fiche, qui a pu changer de nom depuis. Vide si le fichier n'est plus là : son chemin et sa
    réunion, rid, suffisent alors. Une copie de la fiche, gardée ailleurs, garde l'élément.
    """
    ctx.exiger(espace_id, Role.MEMBRE)
    with transaction(c):
        for p in c.execute(
            "SELECT p.id, p.reunion_id, p.type FROM propositions p WHERE p.espace_id=? AND p.etat='executee'"
            " AND CASE WHEN ?<>'' THEN p.id=? ELSE p.reunion_id=? AND EXISTS (SELECT 1 FROM executions x"
            " WHERE x.proposition_id=p.id AND x.chemin=? AND x.sortie='fiche') END"
            " AND NOT EXISTS (SELECT 1 FROM fiches f WHERE f.espace_id=p.espace_id AND f.ident=p.id)",
            (espace_id, pid, pid, rid, chemin),
        ).fetchall():
            if p["type"] in ELEMENTS:
                c.execute("UPDATE propositions SET etat='rejetee', motif='retiree' WHERE id=?", (p["id"],))
                noter(c, ctx.acteur, "proposition_retiree", espace_id, p["id"])
                ajouter_tache(c, "documents", espace_id, p["reunion_id"])


def par_cle(c: sqlite3.Connection, ctx: Contexte, espace_id: str, cle: str) -> dict[str, Any] | None:
    ctx.exiger(espace_id)
    p = c.execute("SELECT * FROM propositions WHERE espace_id=? AND cle=?", (espace_id, cle)).fetchone()
    return _vue(c, p) if p else None


def fichiers_de(c: sqlite3.Connection, ctx: Contexte, rid: str) -> list[tuple[str, str]]:
    """Fichiers écrits à partir d'une réunion : (proposition, chemin d'aujourd'hui).

    Une fiche renommée est reconnue par son identifiant. Un chemin repris par une autre réunion est à elle.
    """
    eid = reunions.lire(c, ctx, rid)["espace_id"]
    return [
        (x[0], x[1])
        for x in c.execute(
            "SELECT p.id, x.chemin AS ou FROM executions x JOIN propositions p ON p.id=x.proposition_id"
            " LEFT JOIN fiches f ON f.espace_id=p.espace_id AND f.chemin=x.chemin"
            " WHERE p.reunion_id=? AND (x.sortie='brouillon' OR x.sortie='fiche' AND f.reunion_id IN ('', ?))"
            " UNION SELECT p.id, f.chemin FROM propositions p JOIN fiches f ON f.espace_id=p.espace_id AND f.ident=p.id"
            " WHERE p.reunion_id=?"
            # Fiche de personne, de projet ou reporting tirés de cette seule réunion
            " UNION SELECT p.id, f.chemin FROM propositions p JOIN fiches f ON f.espace_id=p.espace_id AND f.ident=p.id"
            " WHERE p.espace_id=? AND p.reunion_id IS NULL AND json_array_length(p.contenu, '$.sources')>0"
            " AND NOT EXISTS (SELECT 1 FROM json_each(p.contenu, '$.sources') s"
            " WHERE json_extract(s.value, '$.reunion_id')<>?) ORDER BY ou",
            (rid, rid, rid, eid, rid),
        )
    ]


def oublier_versions(c: sqlite3.Connection, ctx: Contexte, rid: str) -> None:
    """Fiches de personne, de projet et reportings : les versions en base qui citent la réunion partent."""
    eid = reunions.lire(c, ctx, rid)["espace_id"]
    ctx.exiger(str(eid), Role.ADMINISTRATEUR)
    c.execute(
        "DELETE FROM propositions WHERE espace_id=? AND reunion_id IS NULL AND EXISTS (SELECT 1 FROM"
        " json_each(contenu, '$.sources') s WHERE json_extract(s.value, '$.reunion_id')=?)",
        (eid, rid),
    )


def perimer_versions(c: sqlite3.Connection, ctx: Contexte, espace_id: str, cle: str) -> None:
    """Le fichier de ce document n'existe plus : le même contenu pourra être proposé de nouveau."""
    ctx.exiger(espace_id, Role.MEMBRE)
    c.execute(
        "UPDATE propositions SET perimee=1 WHERE espace_id=? AND (cle=? OR cle GLOB ?)", (espace_id, cle, f"{cle}:*")
    )


def perimer_orphelines(c: sqlite3.Connection, ctx: Contexte, espace_id: str, genre: str, cles: set[str]) -> None:
    """Fiches de personne ou de projet proposées pour un nom qui n'a plus rien."""
    ctx.exiger(espace_id, Role.MEMBRE)
    for p in c.execute(
        "SELECT id, cle FROM propositions WHERE espace_id=? AND type='fiche' AND etat='controlee' AND perimee=0"
        " AND json_extract(contenu, '$.genre')=?",
        (espace_id, genre),
    ).fetchall():
        if p["cle"].split(":")[0] not in cles:
            c.execute("UPDATE propositions SET perimee=1 WHERE id=?", (p["id"],))


def dernier_appel(c: sqlite3.Connection, ctx: Contexte, rid: str, agent: str) -> dict[str, Any] | None:
    """Dernière lecture d'une réunion par l'IA : quand, et avec quel résultat."""
    reunions.lire(c, ctx, rid)
    a = c.execute(
        "SELECT quand, resultat FROM appels_ia WHERE reunion_id=? AND agent=? ORDER BY id DESC LIMIT 1", (rid, agent)
    ).fetchone()
    return dict(a) if a else None


def execution_echouee(c: sqlite3.Connection, ctx: Contexte, pid: str, code: str) -> None:
    """Le fichier n'a pas pu être écrit : la proposition revient dans la liste, avec la raison."""
    p = _ligne(c, ctx, pid, Role.MEMBRE)
    with transaction(c):
        if c.execute(
            "UPDATE propositions SET etat='controlee', decide_par=NULL, decide_le=NULL"
            " WHERE id=? AND etat IN ('validee', 'modifiee')",
            (pid,),
        ).rowcount:
            noter(c, ctx.acteur, "execution_echouee", p["espace_id"], pid, erreur=code)
            objecter(c, ctx, pid, "ecriture_impossible", 3)


def executee(c: sqlite3.Connection, ctx: Contexte, pid: str, sorties: list[tuple[str, str]]) -> None:
    """Appelé par l'exécution, après écriture des fichiers. La base refuse sans validation."""
    p = _ligne(c, ctx, pid, Role.MEMBRE)
    with transaction(c):
        for sortie, chemin in sorties:
            c.execute(
                "INSERT INTO executions (proposition_id, sortie, chemin, quand) VALUES (?,?,?,?)",
                (pid, sortie, chemin, maintenant()),
            )
        c.execute("UPDATE propositions SET etat='executee' WHERE id=? AND etat<>'executee'", (pid,))
        noter(c, ctx.acteur, "proposition_executee", p["espace_id"], pid, sorties=len(sorties))


def noter_appel(
    c: sqlite3.Connection,
    ctx: Contexte,
    espace_id: str,
    reunion_id: str | None,
    agent: str,
    modele: str,
    consigne: str,
    duree_ms: int,
    jetons: tuple[int | None, int | None],
    resultat: str,
    controles: dict[str, int],
) -> None:
    ctx.exiger(espace_id, Role.MEMBRE)
    c.execute(
        "INSERT INTO appels_ia (quand, espace_id, reunion_id, agent, modele, consigne, duree_ms, jetons_entree,"
        " jetons_sortie, resultat, controles) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (
            maintenant(), espace_id, reunion_id, agent, modele, consigne, duree_ms, *jetons, resultat,
            json.dumps(controles, sort_keys=True),
        ),
    )  # fmt: skip


def appels(c: sqlite3.Connection, ctx: Contexte, espace_id: str, limite: int = 100) -> list[dict[str, Any]]:
    ctx.exiger(espace_id, Role.ADMINISTRATEUR)
    return [
        {**dict(r), "controles": json.loads(r["controles"])}
        for r in c.execute("SELECT * FROM appels_ia WHERE espace_id=? ORDER BY id DESC LIMIT ?", (espace_id, limite))
    ]


def indicateurs(c: sqlite3.Connection, ctx: Contexte, espace_id: str) -> dict[str, Any]:
    """Usage des propositions. Aucun chiffre par personne : le but est de juger l'outil, pas les gens."""
    ctx.exiger(espace_id)
    par_type: dict[str, dict[str, int]] = {}
    motifs: dict[str, int] = {}
    delais = []
    for p in c.execute("SELECT * FROM propositions WHERE espace_id=? AND perimee=0", (espace_id,)):
        etat = p["etat"]
        if etat == "executee":
            etat = "modifiee" if p["contenu_final"] else "validee"
        if etat == "proposee":
            continue
        t = par_type.setdefault(p["type"], {"controlee": 0, "validee": 0, "modifiee": 0, "rejetee": 0})
        t[etat] += 1
        if p["motif"]:
            motifs[p["motif"]] = motifs.get(p["motif"], 0) + 1
        if p["decide_le"]:
            d = datetime.fromisoformat(p["decide_le"]) - datetime.fromisoformat(p["cree_le"])
            delais.append(d.total_seconds())
    return {
        "par_type": par_type,
        "motifs": motifs,
        "delai_median_s": statistics.median(delais) if delais else None,
        "decisions": len(delais),
    }
