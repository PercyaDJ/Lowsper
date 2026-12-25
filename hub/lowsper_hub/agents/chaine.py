"""Enchaînement des agents : du code ordinaire. Chaque étape écrit dans la zone des propositions, et
nulle part ailleurs."""

import logging
import sqlite3
from collections.abc import Callable, Sequence
from datetime import date as Date
from typing import Any

from ..acces import espaces, propositions, reunions, savoir
from ..acces.base import transaction
from ..acces.contexte import Conflit, Contexte, Invalide
from ..config import Config
from ..extraction import elements, oublis
from ..extraction.enrichir import nom_provisoire
from ..savoir import faits as fiches_faits
from ..savoir.fichiers import Coffre, modifie_a_la_main, nom_de_fichier, tout_lisible
from ..validation.contenus import ELEMENTS
from . import contradicteur, documents, extracteur
from .client import ClientIA
from .documents import Fait
from .moteur import Appel
from .textes import titre_reunion

journal = logging.getLogger("lowsper_hub")

RETENUS = ("controlee", "validee", "modifiee", "executee")


def traceur(c: sqlite3.Connection, ctx: Contexte, espace_id: str, reunion_id: str | None) -> Callable[[Appel], None]:
    def noter(a: Appel) -> None:
        propositions.noter_appel(
            c, ctx, espace_id, reunion_id, a.agent, a.modele, a.consigne, a.duree_ms, a.jetons, a.resultat, a.controles
        )

    return noter


def pour(client: ClientIA | None, cfg: Config, agent: str) -> ClientIA | None:
    """L'IA, seulement pour les agents que l'administrateur a allumés."""
    return client if agent in cfg.ia_agents else None


def langues_de(langue: str) -> list[str]:
    return [x for x in langue.split(",") if x in ("fr", "en")] or ["fr", "en"]


def analyser(
    c: sqlite3.Connection, ctx: Contexte, cfg: Config, client: ClientIA | None, rid: str, relire: bool = False
) -> None:
    """Extraction, contradiction, termes, puis documents. Rejouable : rien n'est créé en double.

    relire : une personne a demandé l'IA pour cette réunion, même si l'extracteur est éteint d'habitude.
    """
    lecteur = client if relire else pour(client, cfg, "extracteur")
    r = reunions.lire(c, ctx, rid)
    eid = str(r["espace_id"])
    lignes = reunions.repliques(c, ctx, rid)
    repliques = [(float(x["debut"]), str(x["nom"]), str(x["texte"])) for x in lignes]
    langues = langues_de(str(r["langue"]))
    noter_appel = traceur(c, ctx, eid, rid)
    ia_muette = lecteur is None

    def tracer(a: Appel) -> None:
        nonlocal ia_muette
        ia_muette = ia_muette or (a.agent == "extracteur" and a.resultat != "ok")
        noter_appel(a)

    date = str(r["date"]) if r["date"] else None

    trouves = extracteur.extraire(lecteur, repliques, date, langues, tracer)
    cles: dict[str, str | None] = {}
    affirmations = []
    suites: dict[str, Sequence[str]] = {}
    for e in trouves:
        cle = propositions.cle_element(rid, e.citation)
        try:
            cles[cle] = propositions.proposer(
                c, ctx, eid, type=e.genre, agent="extracteur", origine=e.origine, cle=cle,
                contenu=e.contenu(str(r["projet"])), reunion_id=rid, citation=e.citation, rang=e.rang,
                controles={"citation_exacte": True},
            )  # fmt: skip
        except Invalide as x:
            # Phrase démesurée, sans ponctuation : elle seule est écartée, pas toute la réunion
            journal.warning("élément écarté reunion=%s code=%s", rid, x.code)
            continue
        autour = range(max(0, e.rang - 2), min(len(repliques), e.rang + 4))
        suites[cle] = [repliques[i][2] for i in autour if i > e.rang]
        affirmations.append(
            contradicteur.Affirmation(
                cle, e.genre, e.citation, [f"{repliques[i][1]} : {repliques[i][2]}" for i in autour],
                e.responsable, e.echeance_dite, e.echeance, e.origine,
            )
        )  # fmt: skip
    propositions.perimer_absentes(c, ctx, rid, ELEMENTS, set(cles), garder_ia=ia_muette)
    objecter(c, ctx, cles, affirmations, suites)
    if ia := pour(client, cfg, "contradicteur"):
        for cle, code in contradicteur.par_ia(ia, affirmations, langues[0], tracer):
            if pid := cles[cle]:
                propositions.objecter(c, ctx, pid, code, contradicteur.GRAVITES[code], "ia")

    termes(c, ctx, cfg, client, r, repliques, langues[0])
    faits = faits_de(c, ctx, rid)
    synthese = documents.synthetiser(
        pour(client, cfg, "redacteur"), documents.REDACTEUR, langues[0], list(faits.values()), tracer
    )
    rediger(c, ctx, rid, synthese)
    if synthese and (ia := pour(client, cfg, "contradicteur")):
        relire_synthese(c, ctx, ia, rid, synthese, faits, langues[0])


def _repliques(c: sqlite3.Connection, ctx: Contexte, rid: str) -> list[tuple[float, str, str]]:
    return [(float(x["debut"]), str(x["nom"]), str(x["texte"])) for x in reunions.repliques(c, ctx, rid)]


def retenir(c: sqlite3.Connection, ctx: Contexte, rid: str, rang: int, citation: str, genre: str) -> str:
    """Une personne désigne une phrase que les règles ont manquée. Même contrôle : la citation est exacte."""
    ctx.exiger_humain()
    r = reunions.lire(c, ctx, rid)
    eid, repliques = str(r["espace_id"]), _repliques(c, ctx, rid)
    if not 0 <= rang < len(repliques):
        raise Invalide("citation_absente")
    e = elements.completer(genre, rang, citation, repliques[rang][1], str(r["date"]) if r["date"] else None, "personne")
    cle = propositions.cle_element(rid, citation)
    with transaction(c):
        if (deja := propositions.par_cle(c, ctx, eid, cle)) and deja["etat"] == "rejetee":
            propositions.decider(c, ctx, deja["id"], "rouvrir")
        pid = propositions.proposer(
            c, ctx, eid, type=genre, agent="personne", origine="personne", cle=cle,
            contenu=e.contenu(str(r["projet"])), reunion_id=rid, citation=citation, rang=rang,
            controles={"citation_exacte": True},
        )  # fmt: skip
        if pid is None:
            raise Conflit("deja_decidee")
        a = contradicteur.Affirmation(cle, genre, citation, [], e.responsable, e.echeance_dite, e.echeance, "personne")
        objecter(c, ctx, {cle: pid}, [a], {})
    return pid


def oublies(c: sqlite3.Connection, ctx: Contexte, rid: str) -> list[dict[str, Any]]:
    """Passages non retenus qui portent des indices d'engagement, au plus cinq."""
    eid = str(reunions.lire(c, ctx, rid)["espace_id"])
    connues = propositions.lister(c, ctx, eid, (*RETENUS, "rejetee"), rid)
    return oublis.chercher(_repliques(c, ctx, rid), [p["citation"] for p in connues if p["citation"]])


def objecter(
    c: sqlite3.Connection,
    ctx: Contexte,
    cles: dict[str, str | None],
    affirmations: Sequence[contradicteur.Affirmation],
    suites: dict[str, Sequence[str]],
) -> None:
    jour = Date.today().isoformat()
    for cle, code, cible in contradicteur.par_regles(affirmations, suites, jour):
        if pid := cles[cle]:
            visee = cles.get(cible) if cible else None
            propositions.objecter(c, ctx, pid, code, contradicteur.GRAVITES[code], "regles", visee)


def titre_de(c: sqlite3.Connection, ctx: Contexte, r: dict[str, object]) -> str:
    """Titre daté, unique dans l'espace : il nomme la fiche du compte rendu et sert de lien vers elle."""

    mien = titre_reunion(str(r["titre"]), str(r["date"]) if r["date"] else None)
    return reunions.titre_unique(c, ctx, str(r["id"]), mien, nom_de_fichier)


def faits_de(c: sqlite3.Connection, ctx: Contexte, rid: str) -> dict[str, Fait]:
    """Éléments de la réunion qui ne sont pas rejetés, tels que corrigés."""
    r = reunions.lire(c, ctx, rid)
    titre = titre_de(c, ctx, r)
    par_rang = {x["rang"]: x for x in reunions.repliques(c, ctx, rid)}
    sortie = {}
    for p in propositions.lister(c, ctx, str(r["espace_id"]), RETENUS, rid):
        if p["type"] in ELEMENTS and p["rang"] in par_rang and p["citation"] in par_rang[p["rang"]]["texte"]:
            x, k = par_rang[p["rang"]], p["contenu"]
            sortie[p["id"]] = Fait(
                p["id"], p["type"], k["texte"], p["citation"], x["nom"], x["debut"], p["rang"], rid, titre,
                k["responsable"], k["echeance"] or k["echeance_dite"],
            )  # fmt: skip
    return sortie


def rediger(c: sqlite3.Connection, ctx: Contexte, rid: str, synthese: list[dict[str, Any]] | None = None) -> None:
    """Lecture et écriture d'un seul tenant : une décision prise entre les deux serait ignorée."""
    with transaction(c):
        _rediger(c, ctx, rid, synthese)


def _rediger(c: sqlite3.Connection, ctx: Contexte, rid: str, synthese: list[dict[str, Any]] | None) -> None:
    """Compte rendu et e-mail, reconstruits par du code après chaque décision.

    synthese None : reprend les phrases déjà rédigées, moins celles dont un élément a été rejeté ou corrigé.
    """
    r = reunions.lire(c, ctx, rid)
    eid = str(r["espace_id"])
    langue = str(espaces.lire(c, ctx, eid)["langue"])
    date = str(r["date"]) if r["date"] else None
    faits = faits_de(c, ctx, rid)
    cle_cr, cle_mail = propositions.cle(rid, "compte_rendu"), propositions.cle(rid, "email")
    if synthese is None:
        ancien = propositions.derniere(c, ctx, eid, cle_cr)
        synthese = ancien["controles"].get("synthese", []) if ancien else []
    phrases = [p for p in synthese if all(k in faits and faits[k].texte == faits[k].citation for k in p["cles"])]
    sources = [f.source for f in faits.values()]
    titre = titre_de(c, ctx, r)
    liste = list(faits.values())
    objet, corps_mail = documents.email(langue, str(r["titre"]), date, liste, phrases)
    lots: list[tuple[str, str, dict[str, Any]]] = [
        ("compte_rendu", cle_cr, {
            "titre": titre, "corps": documents.compte_rendu(langue, titre, liste, phrases),
            "projet": str(r["projet"]), "sources": sources,
        }),
        ("email", cle_mail, {"objet": objet, "corps": corps_mail, "sources": sources}),
    ]  # fmt: skip
    ouverts = propositions.lister(c, ctx, eid, ("controlee",), rid)
    attente = sum(p["type"] in ELEMENTS for p in ouverts)
    anciennes = {
        p["type"]: [o for o in p["objections"] if o["origine"] == "ia"]
        for p in ouverts
        if p["type"] in ("compte_rendu", "email")
    }
    for type_, cle, contenu in lots:
        pid = propositions.proposer(
            c, ctx, eid, type=type_, agent="redacteur", origine="regles+ia" if phrases else "regles", cle=cle,
            contenu=contenu, reunion_id=rid, controles={"synthese": synthese, "elements": len(faits)}, versions=True,
        )  # fmt: skip
        if not pid:
            continue
        if attente:
            propositions.objecter(c, ctx, pid, "en_attente", contradicteur.GRAVITES["en_attente"])
        if phrases:
            propositions.objecter(c, ctx, pid, "synthese_ia", contradicteur.GRAVITES["synthese_ia"])
            for o in anciennes.get(type_, []):
                propositions.objecter(c, ctx, pid, o["code"], o["gravite"], "ia", o["cible"])


def relire_synthese(
    c: sqlite3.Connection,
    ctx: Contexte,
    client: ClientIA,
    rid: str,
    synthese: Sequence[dict[str, Any]],
    faits: dict[str, Fait],
    langue: str,
) -> None:
    eid = str(reunions.lire(c, ctx, rid)["espace_id"])
    phrases = [
        contradicteur.Affirmation(
            str(i),
            "synthese",
            p["texte"],
            [f"{faits[k].qui_parle} : {faits[k].citation}" for k in p["cles"] if k in faits],
        )
        for i, p in enumerate(synthese)
    ]
    for i, code in contradicteur.par_ia(client, phrases, langue, traceur(c, ctx, eid, rid)):
        for type_ in ("compte_rendu", "email"):
            d = propositions.derniere(c, ctx, eid, propositions.cle(rid, type_))
            if d and d["etat"] == "controlee":
                propositions.objecter(
                    c, ctx, d["id"], code, contradicteur.GRAVITES[code], "ia", synthese[int(i)]["texte"][:200]
                )


def termes(
    c: sqlite3.Connection,
    ctx: Contexte,
    cfg: Config,
    client: ClientIA | None,
    r: dict[str, object],
    repliques: Sequence[tuple[float, str, str]],
    langue: str,
) -> None:
    """Archiviste, première partie : les termes expliqués pendant la réunion."""
    rid, eid = str(r["id"]), str(r["espace_id"])
    reunion = titre_de(c, ctx, r)
    langue_espace = str(espaces.lire(c, ctx, eid)["langue"])
    ia = pour(client, cfg, "archiviste")
    for terme, rang, phrase in documents.definitions(ia, repliques, langue, traceur(c, ctx, eid, rid)):
        debut, qui, _ = repliques[rang]
        corps = documents.fiche_terme(langue_espace, terme, phrase, qui, debut, reunion)
        pid = propositions.proposer(
            c, ctx, eid, type="fiche", agent="archiviste", origine="regles", cle=propositions.cle("terme", rid, terme.lower()),
            contenu={"genre": "terme", "titre": terme, "corps": corps, "projet": str(r["projet"]),
                     "sources": [{"reunion_id": rid, "rang": rang}]},
            reunion_id=rid, controles={"citation_exacte": True}, versions=True,
        )  # fmt: skip
        if pid and contradicteur.est_une_instruction(phrase):
            propositions.objecter(c, ctx, pid, "instruction_suspecte", 3)


def fiches(c: sqlite3.Connection, ctx: Contexte, eid: str, coffre: Coffre) -> None:
    """Archiviste, seconde partie : fiches de projet et de personne, faites des seuls éléments validés."""
    langue = str(espaces.lire(c, ctx, eid)["langue"])
    tous, lisible = fiches_faits.elements(coffre), tout_lisible(coffre)
    projets: dict[str, list[Fait]] = {}
    personnes: dict[str, list[Fait]] = {}
    ecritures: dict[str, str] = {}

    def commun(nom: str) -> str:
        """« Refonte » et « refonte » vont dans la même fiche, sous l'écriture la plus récente."""
        return ecritures.setdefault(nom_de_fichier(nom).lower(), nom)

    for f, projet in tous:
        if projet:
            projets.setdefault(commun(projet), []).append(f)
        if f.genre == "action" and f.responsable and not nom_provisoire(f.responsable):
            personnes.setdefault(commun(f.responsable), []).append(f)
    for genre, groupes, composer in (
        ("projet", projets, documents.fiche_projet),
        ("personne", personnes, documents.fiche_personne),
    ):
        for titre, liste in groupes.items():
            try:
                pid = propositions.proposer(
                    c, ctx, eid, type="fiche", agent="archiviste", origine="regles",
                    cle=propositions.cle(genre, nom_de_fichier(titre).lower()),
                    contenu={"genre": genre, "titre": titre, "corps": composer(langue, titre, liste),
                             "projet": titre if genre == "projet" else "", "sources": [f.source for f in liste]},
                    controles={"elements": len(liste)}, versions=True,
                )  # fmt: skip
            except Invalide as x:
                # Nom ou longueur impossibles, saisis à la main : les autres fiches continuent
                journal.warning("fiche écartée espace=%s code=%s", eid, x.code)
                continue
            if pid and (voisin := documents.proche(titre, [t for t in groupes if t != titre])):
                propositions.objecter(c, ctx, pid, "fiche_proche", 2, "regles", voisin[:200])
        # Plus aucun élément validé sous ce nom : la fiche ne citerait que des phrases retirées
        gardes = {nom_de_fichier(t).lower() for t in groupes}
        if not lisible:
            continue  # l'élément qui manque est peut-être dans un fichier abîmé
        for fiche in savoir.lister(c, ctx, eid, genre):
            nom = nom_de_fichier(str(fiche["titre"])).lower()
            texte = coffre.lire_texte(str(fiche["chemin"]))
            if nom not in gardes and texte is not None and not modifie_a_la_main(texte):
                coffre.effacer(str(fiche["chemin"]))
                savoir.oublier(c, ctx, eid, str(fiche["chemin"]))
                propositions.perimer_versions(c, ctx, eid, propositions.cle(genre, nom))
        propositions.perimer_orphelines(c, ctx, eid, genre, {propositions.cle(genre, x) for x in gardes})


def reporting(
    c: sqlite3.Connection, ctx: Contexte, cfg: Config, client: ClientIA | None, eid: str, projet: str, coffre: Coffre
) -> None:
    """Rapporteur : l'état d'un projet, lu dans les fiches validées de plusieurs réunions."""
    langue = str(espaces.lire(c, ctx, eid)["langue"])
    jour = Date.today().isoformat()
    faits = [f for f, p in fiches_faits.elements(coffre) if p == projet]
    tracer = traceur(c, ctx, eid, None)
    synthese = documents.synthetiser(pour(client, cfg, "rapporteur"), documents.RAPPORTEUR, langue, faits, tracer)
    corps = documents.reporting(langue, projet, jour, faits, synthese)
    pid = propositions.proposer(
        c, ctx, eid, type="reporting", agent="rapporteur", origine="regles+ia" if synthese else "regles",
        cle=propositions.cle("reporting", projet, jour),
        contenu={"titre": corps.split("\n", 1)[0].removeprefix("# ")[:200], "projet": projet, "corps": corps,
                 "sources": [f.source for f in faits]},
        controles={"elements": len(faits), "synthese": synthese}, versions=True,
    )  # fmt: skip
    if pid and synthese:
        propositions.objecter(c, ctx, pid, "synthese_ia", 1)
        if ia := pour(client, cfg, "contradicteur"):
            par_cle = {f.cle: f for f in faits}
            phrases = [
                contradicteur.Affirmation(str(i), "synthese", p["texte"], [par_cle[k].citation for k in p["cles"]])
                for i, p in enumerate(synthese)
            ]
            for i, code in contradicteur.par_ia(ia, phrases, langue, tracer):
                propositions.objecter(
                    c, ctx, pid, code, contradicteur.GRAVITES[code], "ia", synthese[int(i)]["texte"][:200]
                )
