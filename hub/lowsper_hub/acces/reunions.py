"""Réunions et répliques."""

import difflib
import hashlib
import json
import re
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date as Jour
from pathlib import PurePosixPath
from typing import Any

from ..extraction.elements import lire_phrase
from ..extraction.enrichir import echeance_date, nom_provisoire
from ..extraction.regles import phrases
from ..journal.chaine import noter
from . import espaces
from .base import maintenant, nouvel_id, transaction
from .contexte import Conflit, Contexte, Introuvable, Invalide, Role


@dataclass(frozen=True)
class Replique:
    debut: float
    intervenant: str
    texte: str
    fin: float | None = None


@dataclass
class Source:
    """Une réunion telle que la donne sa source, avant enregistrement."""

    genre: str
    cle: str
    empreinte: str
    titre: str
    repliques: list[Replique]
    date: str | None = None
    heure: str | None = None
    projet: str = ""
    langue: str = ""
    duree: float | None = None
    notes: str = ""
    etat: str = "analyse"


def _titre(t: str) -> str:
    return " ".join(t.split())[:200] or "Réunion"


def _date(d: str | None) -> str | None:
    if not d:
        return None
    try:
        return Jour.fromisoformat(d).isoformat()
    except ValueError:
        raise Invalide("date_invalide") from None


def enregistrer(c: sqlite3.Connection, ctx: Contexte, espace_id: str, s: Source) -> tuple[str, str]:
    """Crée la réunion, la met à jour, ou ne fait rien. Retourne (identifiant, creee | maj | identique)."""
    ctx.exiger(espace_id, Role.MEMBRE)
    with transaction(c):
        r = c.execute("SELECT * FROM reunions WHERE espace_id=? AND cle_source=?", (espace_id, s.cle)).fetchone()
        if not r:
            # Même contenu sous un autre nom : fichier renommé, déplacé ou déposé deux fois
            r = c.execute(
                "SELECT * FROM reunions WHERE espace_id=? AND empreinte_source=? AND source=?",
                (espace_id, s.empreinte, s.genre),
            ).fetchone()
            if r:
                if s.genre == "note":
                    c.execute("UPDATE reunions SET cle_source=? WHERE id=?", (s.cle, r["id"]))
                return r["id"], "identique"
        if r and r["empreinte_source"] == s.empreinte:
            return r["id"], "identique"
        if r:
            rid, issue = r["id"], "maj"
            # Titre, date et projet ont pu être corrigés dans le Hub : la source ne les écrase pas
            c.execute(
                "UPDATE reunions SET empreinte_source=?, langue=?, duree=?, notes=?, etat=?, erreur=NULL,"
                " maj_le=? WHERE id=?",
                (s.empreinte, s.langue, s.duree, s.notes, s.etat, maintenant(), rid),
            )
        else:
            rid, issue = nouvel_id(), "creee"
            c.execute(
                "INSERT INTO reunions (id, espace_id, titre, date, heure, projet, source, cle_source,"
                " empreinte_source, langue, duree, notes, etat, cree_par, cree_le, maj_le)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    rid,
                    espace_id,
                    _titre(s.titre),
                    _date(s.date),
                    s.heure,
                    " ".join(s.projet.split())[:80],
                    s.genre,
                    s.cle,
                    s.empreinte,
                    s.langue,
                    s.duree,
                    s.notes,
                    s.etat,
                    ctx.utilisateur_id,
                    maintenant(),
                    maintenant(),
                ),
            )
        remplacer_repliques(c, ctx, rid, s.repliques)
        noter(c, ctx.acteur, f"reunion_{issue}", espace_id, rid, source=s.genre, repliques=len(s.repliques))
    return rid, issue


def _ligne(c: sqlite3.Connection, ctx: Contexte, rid: str, role: Role = Role.LECTEUR) -> sqlite3.Row:
    r = c.execute("SELECT * FROM reunions WHERE id=?", (rid,)).fetchone()
    if not r:
        raise Introuvable
    ctx.exiger(r["espace_id"], role)
    return r  # type: ignore[no-any-return]


def remplacer_repliques(c: sqlite3.Connection, ctx: Contexte, rid: str, repliques: list[Replique]) -> None:
    _ligne(c, ctx, rid, Role.MEMBRE)
    with transaction(c):
        # Une note relue garde les corrections faites ici, tant que sa phrase d'origine n'a pas changé
        anciennes = c.execute("SELECT * FROM repliques WHERE reunion_id=? ORDER BY rang", (rid,)).fetchall()
        corrigees = _corrigees(anciennes, repliques)
        c.execute("DELETE FROM repliques WHERE reunion_id=?", (rid,))
        _ajouter(c, rid, 0, repliques)
        for rang, texte in corrigees.items():
            c.execute("UPDATE repliques SET texte=?, origine=texte WHERE reunion_id=? AND rang=?", (texte, rid, rang))
        repliques = [replace(x, texte=corrigees.get(i, x.texte)) for i, x in enumerate(repliques)]
        _recaler(c, rid, repliques)
        reindexer(c, ctx, rid)


def _corrigees(anciennes: list[sqlite3.Row], nouvelles: list[Replique]) -> dict[int, str]:
    """Corrections à reprendre, par rang. Une phrase dite plusieurs fois n'est corrigée que là où elle l'était."""
    avant: dict[tuple[str, str], list[sqlite3.Row]] = {}
    apres: dict[tuple[str, str], list[int]] = {}
    for x in anciennes:
        dit = x["origine"] or x["texte"]
        for cle in (("", dit), (x["intervenant"], dit)):
            avant.setdefault(cle, []).append(x)
    for i, r in enumerate(nouvelles):
        for cle in (("", r.texte), (r.intervenant, r.texte)):
            apres.setdefault(cle, []).append(i)
    sortie: dict[int, str] = {}
    for cle, lignes in avant.items():
        rangs = apres.get(cle, [])
        # Autant de fois avant et après : la même place. Sinon, dans le doute, le texte de la note est gardé
        if len(rangs) == len(lignes) and (cle[0] or len(rangs) == 1):
            sortie |= {i: str(x["texte"]) for i, x in zip(rangs, lignes, strict=True) if x["origine"]}
    return sortie


def _recaler(c: sqlite3.Connection, rid: str, repliques: list[Replique]) -> None:
    """Chaque citation suit sa phrase : sinon, elle serait attribuée à qui parle maintenant à ce rang."""
    for p in c.execute(
        "SELECT id, rang, citation FROM propositions WHERE reunion_id=? AND citation IS NOT NULL AND rang IS NOT NULL",
        (rid,),
    ).fetchall():
        rangs = [i for i, r in enumerate(repliques) if p["citation"] in r.texte]
        if rangs:
            rang = min(rangs, key=lambda i: abs(i - p["rang"]))
            c.execute("UPDATE propositions SET rang=? WHERE id=?", (rang, p["id"]))
        else:
            c.execute("UPDATE propositions SET perimee=1 WHERE id=?", (p["id"],))


def _ajouter(c: sqlite3.Connection, rid: str, rang: int, repliques: list[Replique]) -> None:
    c.executemany(
        "INSERT INTO repliques (reunion_id, rang, debut, fin, intervenant, texte) VALUES (?,?,?,?,?,?)",
        [(rid, rang + i, r.debut, r.fin, r.intervenant, r.texte) for i, r in enumerate(repliques)],
    )


def ecartee(c: sqlite3.Connection, ctx: Contexte, espace_id: str, s: Source) -> bool:
    """Note supprimée dans le Hub : la surveillance du dossier ne la fait pas revenir."""
    ctx.exiger(espace_id)
    return (
        c.execute(
            "SELECT 1 FROM notes_ecartees WHERE espace_id=? AND empreinte IN (?,?)",
            (espace_id, _cle(s.cle), s.empreinte),
        ).fetchone()
        is not None
    )


def _cle(cle: str) -> str:
    return hashlib.sha256(cle.encode()).hexdigest()


def annoncer_troncons(c: sqlite3.Connection, ctx: Contexte, rid: str, total: int) -> None:
    _ligne(c, ctx, rid, Role.MEMBRE)
    c.execute("UPDATE reunions SET troncons_total=? WHERE id=?", (total, rid))


def incomplete(c: sqlite3.Connection, ctx: Contexte, rid: str) -> bool:
    """Le son a disparu avant la fin de la transcription : le texte s'arrête en route."""
    r = _ligne(c, ctx, rid)
    return bool(r["troncons"] < r["troncons_total"])


def troncons_faits(c: sqlite3.Connection, ctx: Contexte, rid: str) -> int:
    return int(_ligne(c, ctx, rid, Role.MEMBRE)["troncons"])


def ajouter_troncon(c: sqlite3.Connection, ctx: Contexte, rid: str, numero: int, repliques: list[Replique]) -> None:
    """Enregistre un morceau transcrit, une seule fois : après un arrêt, la reprise part du suivant."""
    _ligne(c, ctx, rid, Role.MEMBRE)
    with transaction(c):
        if not c.execute(
            "UPDATE reunions SET troncons=? WHERE id=? AND troncons=?", (numero + 1, rid, numero)
        ).rowcount:
            return
        n = c.execute("SELECT coalesce(max(rang), -1) + 1 FROM repliques WHERE reunion_id=?", (rid,)).fetchone()[0]
        _ajouter(c, rid, n, repliques)


def reindexer(c: sqlite3.Connection, ctx: Contexte, rid: str) -> None:
    r = _ligne(c, ctx, rid, Role.MEMBRE)
    lignes = [(x["rang"], r["titre"], x["texte"]) for x in repliques(c, ctx, rid)]
    espaces.indexer(c, r["espace_id"], "reunion", rid, lignes)


def repliques(c: sqlite3.Connection, ctx: Contexte, rid: str) -> list[sqlite3.Row]:
    """Répliques avec le nom affiché (nom donné à la main, sinon celui de la source)."""
    _ligne(c, ctx, rid)
    return c.execute(
        "SELECT r.rang, r.debut, r.fin, r.intervenant AS cle, coalesce(i.nom, r.intervenant) AS nom, r.texte,"
        " r.origine"
        " FROM repliques r LEFT JOIN intervenants i ON i.reunion_id=r.reunion_id AND i.cle=r.intervenant"
        " WHERE r.reunion_id=? ORDER BY r.rang",
        (rid,),
    ).fetchall()


_CHAMPS = "id, espace_id, titre, date, heure, projet, source, langue, duree, notes, etat, avancement, erreur, cree_le"


def lire(c: sqlite3.Connection, ctx: Contexte, rid: str) -> dict[str, object]:
    r = _ligne(c, ctx, rid)
    return {k.strip(): r[k.strip()] for k in _CHAMPS.split(",")}


def lister(c: sqlite3.Connection, ctx: Contexte, espace_id: str, projet: str | None = None) -> list[dict[str, object]]:
    ctx.exiger(espace_id)
    return [
        dict(r)
        for r in c.execute(
            f"SELECT {_CHAMPS}, (SELECT count(*) FROM propositions p WHERE p.reunion_id=reunions.id"  # noqa: S608
            " AND p.etat='controlee' AND p.perimee=0) AS a_valider"
            " FROM reunions WHERE espace_id=? AND (? IS NULL OR projet=?)"
            " ORDER BY coalesce(date, substr(cree_le, 1, 10)) DESC, coalesce(heure, '') DESC, cree_le DESC",
            (espace_id, projet, projet),
        )
    ]


def projets(c: sqlite3.Connection, ctx: Contexte, espace_id: str) -> list[str]:
    ctx.exiger(espace_id)
    return [
        r[0]
        for r in c.execute(
            "SELECT DISTINCT projet FROM reunions WHERE espace_id=? AND projet<>'' ORDER BY projet",
            (espace_id,),
        )
    ]


_A_ECRIRE = ("controlee", "validee", "modifiee")


def _suivre_contenus(c: sqlite3.Connection, rid: str, changer: Callable[[dict[str, Any], sqlite3.Row], None]) -> None:
    """Change les propositions pas encore écrites : une validation en attente du travailleur suit aussi."""
    for p in c.execute(
        "SELECT id, rang, etat, contenu, contenu_final FROM propositions WHERE reunion_id=? AND citation NOT NULL"
        " AND etat IN (?,?,?)",
        (rid, *_A_ECRIRE),
    ).fetchall():
        contenus = []
        for brut in (p["contenu"], p["contenu_final"]):
            k = json.loads(brut) if brut else None
            if k:
                changer(k, p)
            contenus.append(json.dumps(k, ensure_ascii=False) if k else None)
        c.execute("UPDATE propositions SET contenu=?, contenu_final=? WHERE id=?", (*contenus, p["id"]))


def modifier(
    c: sqlite3.Connection, ctx: Contexte, rid: str, titre: str, date: str | None, projet: str,
    lu: dict[str, str] | None = None,
) -> None:  # fmt: skip
    """lu : ce que la personne avait sous les yeux. Un champ changé entre-temps par une autre doit être relu."""
    r = _ligne(c, ctx, rid, Role.MEMBRE)
    with transaction(c):
        if any(str(r[k] or "") != v for k, v in (lu or {}).items() if k in ("titre", "date", "projet")):
            raise Conflit("contenu_change")
        c.execute(
            "UPDATE reunions SET titre=?, date=?, projet=?, maj_le=? WHERE id=?",
            (_titre(titre), _date(date), propre := " ".join(projet.split())[:80], maintenant(), rid),
        )

        def changer(k: dict[str, Any], _: sqlite3.Row) -> None:
            if k.get("projet") == r["projet"]:
                k["projet"] = propre
            if k.get("echeance_dite") and k["echeance"] == echeance_date(k["echeance_dite"], r["date"]):
                # « vendredi » dépend du jour de la réunion
                k["echeance"] = echeance_date(k["echeance_dite"], _date(date))

        _suivre_contenus(c, rid, changer)
        reindexer(c, ctx, rid)
        noter(c, ctx.acteur, "reunion_modifiee", r["espace_id"], rid)


def _suivre(citation: str, avant: str, apres: str) -> str | None:
    """La même phrase dans le texte corrigé : même place, sinon la plus ressemblante. Jamais une autre phrase."""
    if citation in apres:
        return citation
    anciennes, nouvelles = phrases(avant), phrases(apres)
    notes = [difflib.SequenceMatcher(None, citation.lower(), p.lower()).ratio() for p in nouvelles]
    if citation in anciennes and len(anciennes) == len(nouvelles) and notes[i := anciennes.index(citation)] >= 0.6:
        return nouvelles[i]
    note, phrase = max(zip(notes, nouvelles, strict=True), default=(0.0, ""))
    return phrase if note >= 0.6 else None


def corriger(
    c: sqlite3.Connection, ctx: Contexte, rid: str, rang: int, texte: str, lu: str, cle_de: Callable[[str, str], str]
) -> list[tuple[str, str, str, dict[str, tuple[str, str]]]]:
    """Une personne corrige ce que la machine a mal entendu. Le texte d'origine est gardé à côté.

    lu : texte affiché à cette personne. Retourne les citations qui ont suivi : (proposition, avant, après, ce qui en
    était lu). « vendredi » corrigé en « mardi » change l'échéance, sauf si une personne l'a réglée elle-même.
    """
    r = _ligne(c, ctx, rid, Role.MEMBRE)
    ctx.exiger_humain()
    propre = " ".join(texte.split())
    if not propre:
        raise Invalide("texte_vide")
    suivies = []
    with transaction(c):
        if r["etat"] in ("attente", "transcription"):
            raise Conflit("reunion_en_cours")
        x = c.execute(
            "SELECT r.texte, r.origine, coalesce(i.nom, r.intervenant) AS qui FROM repliques r"
            " LEFT JOIN intervenants i ON i.reunion_id=r.reunion_id AND i.cle=r.intervenant"
            " WHERE r.reunion_id=? AND r.rang=?",
            (rid, rang),
        ).fetchone()
        if not x:
            raise Introuvable
        if x["texte"] != lu:
            raise Conflit("contenu_change")
        origine = x["origine"] or x["texte"]
        c.execute(
            "UPDATE repliques SET texte=?, origine=? WHERE reunion_id=? AND rang=?",
            (propre, None if propre == origine else origine, rid, rang),
        )
        for p in c.execute(
            "SELECT id, type, citation, contenu, contenu_final FROM propositions"
            " WHERE reunion_id=? AND rang=? AND citation NOT NULL",
            (rid, rang),
        ).fetchall():
            nouvelle = _suivre(p["citation"], x["texte"], propre)
            if nouvelle == p["citation"]:
                continue
            cle = cle_de(rid, nouvelle or "")
            if (
                nouvelle is None
                or c.execute(
                    "SELECT 1 FROM propositions WHERE espace_id=? AND cle=? AND id<>?", (r["espace_id"], cle, p["id"])
                ).fetchone()
            ):
                c.execute("UPDATE propositions SET perimee=1 WHERE id=?", (p["id"],))
                continue
            contenus = []
            ancien, neuf = (lire_phrase(p["type"], y, x["qui"], r["date"]) for y in (p["citation"], nouvelle))
            lus = {k: (ancien[k], neuf[k]) for k in ("echeance", "responsable") if ancien[k] != neuf[k]}
            for brut in (p["contenu"], p["contenu_final"]):
                k = json.loads(brut) if brut else None
                if k and k.get("texte") == p["citation"]:
                    k["texte"] = nouvelle
                    # Chaque champ encore tel que le Hub l'avait lu ; ce qu'une personne a réglé reste
                    k |= {n: v for n, v in neuf.items() if n in k and k[n] == ancien[n]}
                contenus.append(json.dumps(k, ensure_ascii=False) if k else None)
            c.execute(
                "UPDATE propositions SET citation=?, cle=?, contenu=?, contenu_final=? WHERE id=?",
                (nouvelle, cle, *contenus, p["id"]),
            )
            suivies.append((str(p["id"]), str(p["citation"]), nouvelle, lus))
        reindexer(c, ctx, rid)
        noter(c, ctx.acteur, "replique_corrigee", r["espace_id"], rid, rang=rang)
    return suivies


def renommer(c: sqlite3.Connection, ctx: Contexte, rid: str, cle: str, nom: str) -> tuple[str, str, set[int], bool]:
    """Retourne l'ancien nom, le nouveau, les rangs que cette voix a dits, et si une autre porte l'ancien nom."""
    r = _ligne(c, ctx, rid, Role.MEMBRE)
    nom = re.sub(r"[\[\]|#*_`<>]", "", " ".join(nom.split()))[:60].strip()
    with transaction(c):
        if not c.execute("SELECT 1 FROM repliques WHERE reunion_id=? AND intervenant=?", (rid, cle)).fetchone():
            raise Introuvable
        ancien = c.execute("SELECT nom FROM intervenants WHERE reunion_id=? AND cle=?", (rid, cle)).fetchone()
        c.execute("DELETE FROM intervenants WHERE reunion_id=? AND cle=?", (rid, cle))
        if nom and nom != cle:
            c.execute("INSERT INTO intervenants VALUES (?,?,?)", (rid, cle, nom))
        # Le responsable d'une proposition encore ouverte suit le nouveau nom
        avant, apres = (ancien[0] if ancien else cle), (nom or cle)
        # Une autre voix porte le même nom : ne suivre que ce que celle-ci a dit
        partage = c.execute(
            "SELECT 1 FROM repliques r LEFT JOIN intervenants i ON i.reunion_id=r.reunion_id AND i.cle=r.intervenant"
            " WHERE r.reunion_id=? AND r.intervenant<>? AND coalesce(i.nom, r.intervenant)=?",
            (rid, cle, avant),
        ).fetchone()
        siens = {x[0] for x in c.execute("SELECT rang FROM repliques WHERE reunion_id=? AND intervenant=?", (rid, cle))}

        def changer(k: dict[str, Any], p: sqlite3.Row) -> None:
            if k.get("responsable") == avant and (not partage or p["rang"] in siens):
                k["responsable"] = apres
                if nom_provisoire(apres):
                    c.execute(
                        "INSERT INTO objections VALUES (?,'responsable_a_nommer',2,'regles',NULL)"
                        " ON CONFLICT DO NOTHING",
                        (p["id"],),
                    )
                else:
                    c.execute(
                        "DELETE FROM objections WHERE proposition_id=? AND code='responsable_a_nommer'", (p["id"],)
                    )

        _suivre_contenus(c, rid, changer)
        noter(c, ctx.acteur, "intervenant_renomme", r["espace_id"], rid)
    return avant, apres, siens, bool(partage)


def avancer(
    c: sqlite3.Connection,
    ctx: Contexte,
    rid: str,
    etat: str,
    avancement: float = 0.0,
    erreur: str | None = None,
    langue: str | None = None,
    duree: float | None = None,
) -> None:
    """État réel du traitement, affiché à l'accueil. erreur : un code, jamais du contenu."""
    r = _ligne(c, ctx, rid, Role.MEMBRE)
    with transaction(c):
        c.execute(
            "UPDATE reunions SET etat=?, avancement=?, erreur=?, langue=coalesce(?, langue),"
            " duree=coalesce(?, duree), maj_le=? WHERE id=?",
            (etat, avancement, erreur, langue, duree, maintenant(), rid),
        )
        if etat != r["etat"]:
            noter(c, ctx.acteur, "reunion_etat", r["espace_id"], rid, etat=etat, erreur=erreur)


def titre_unique(c: sqlite3.Connection, ctx: Contexte, rid: str, titre: str, nommer: Callable[[str], str]) -> str:
    """Titre donné une fois pour toutes : supprimer une réunion ne renomme pas les autres.

    Pris par une autre réunion, ou par la fiche d'une réunion supprimée, il reçoit un numéro.
    """
    with transaction(c):
        r = _ligne(c, ctx, rid)
        # Raccourci avant le numéro, pour que le nom de fichier ne le coupe pas
        court = nommer(titre)[:70].strip()
        actuel = str(r["titre_unique"])
        if actuel == titre or re.fullmatch(rf"{re.escape(court)} \(\d+\)", actuel):
            return actuel
        autres = c.execute("SELECT titre_unique FROM reunions WHERE espace_id=? AND id<>?", (r["espace_id"], rid))
        pris = {nommer(x[0]).lower() for x in autres if x[0]}
        fiches = c.execute("SELECT chemin FROM fiches WHERE espace_id=? AND type='compte_rendu'", (r["espace_id"],))
        pris |= {PurePosixPath(x[0]).stem.lower() for x in fiches}
        n, libre = 1, titre
        while nommer(libre).lower() in pris:
            n, libre = n + 1, f"{court} ({n + 1})"
        c.execute("UPDATE reunions SET titre_unique=? WHERE id=?", (libre, rid))
        return libre


def supprimer(c: sqlite3.Connection, ctx: Contexte, rid: str) -> None:
    """Efface la réunion, ses répliques et ses propositions. Les fiches déjà écrites restent."""
    r = _ligne(c, ctx, rid, Role.ADMINISTRATEUR)
    ctx.exiger_humain()
    with transaction(c):
        espaces.indexer(c, r["espace_id"], "reunion", rid, [])
        c.execute("UPDATE envois SET reunion_id=NULL WHERE reunion_id=?", (rid,))
        if r["source"] == "note":
            c.executemany(
                "INSERT OR IGNORE INTO notes_ecartees VALUES (?,?)",
                [(r["espace_id"], e) for e in (_cle(r["cle_source"]), r["empreinte_source"])],
            )
        c.execute("DELETE FROM taches WHERE objet=? AND etat='attente'", (rid,))
        c.execute("DELETE FROM reunions WHERE id=?", (rid,))
        noter(c, ctx.acteur, "reunion_supprimee", r["espace_id"], rid)
