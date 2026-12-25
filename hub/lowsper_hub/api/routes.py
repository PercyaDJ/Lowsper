"""Routes : elles traduisent HTTP en appels de la couche d'accès. Aucun droit n'est décidé ici."""

import json
import secrets
import sqlite3
import tempfile
import threading
import unicodedata
from collections.abc import Iterator
from pathlib import PurePosixPath
from typing import Annotated, Any
from urllib.parse import quote

import regex
from fastapi import APIRouter, Depends, Header, Path, Query, Request, Response
from fastapi.responses import StreamingResponse
from starlette.background import BackgroundTask

from .. import __version__
from ..acces import (
    base,
    comptes,
    envois,
    espaces,
    propositions,
    registre,
    reunions,
    savoir,
    taches,
)
from ..acces.contexte import Conflit, Contexte, Interdit, Introuvable, Invalide, Role
from ..agents import chaine, repondeur
from ..agents.client import ClientIA, IAIndisponible, est_privee
from ..config import Config
from ..execution import sorties
from ..ingestion import audio, depot
from ..journal import chaine as journal
from ..savoir.fichiers import Coffre, lien
from ..savoir.memoire import memoire as calculer_memoire
from ..savoir.memoire import suite as chercher_suite
from . import contrats as k

routeur = APIRouter()
COOKIE = "__Host-hub"


class NonConnecte(Invalide):
    pass


# --- Identité --------------------------------------------------------------------------------------


def _config(r: Request) -> Config:
    return r.app.state.cfg  # type: ignore[no-any-return]


def _base(r: Request) -> Iterator[sqlite3.Connection]:
    c = base.connecter(_config(r).base)
    try:
        yield c
    finally:
        c.close()


Cfg = Annotated[Config, Depends(_config)]
Base = Annotated[sqlite3.Connection, Depends(_base)]
Id = Annotated[str, Path(pattern=r"^[0-9a-f]{16}$")]


def _origine_sure(r: Request) -> None:
    """Une écriture vient de notre propre page : même hôte que celui demandé."""
    origine = r.headers.get("origin")
    if origine is not None and origine.split("://", 1)[-1] != r.headers.get("host"):
        raise Interdit


def _identite(r: Request, c: Base) -> Contexte:
    autorisation = r.headers.get("authorization", "")
    if autorisation:
        ctx = comptes.par_jeton(c, autorisation[7:]) if autorisation.startswith("Bearer hub_") else None
        if ctx is None:
            raise NonConnecte("non_connecte")
        return ctx
    trouve = comptes.par_session(c, r.cookies.get(COOKIE, ""))
    if trouve is None:
        raise NonConnecte("non_connecte")
    ctx, csrf = trouve
    if r.method not in ("GET", "HEAD"):
        _origine_sure(r)
        if not secrets.compare_digest(r.headers.get("x-csrf", "").encode(), csrf.encode()):
            raise Interdit
    return ctx


Moi = Annotated[Contexte, Depends(_identite)]


def _ouvrir(rep: Response, s: comptes.Session) -> dict[str, str]:
    rep.set_cookie(
        COOKIE, s.secret, max_age=int(comptes.SESSION_DUREE), path="/", secure=True, httponly=True, samesite="strict"
    )
    return {"csrf": s.csrf}


def _adresse(r: Request) -> str:
    return r.client.host if r.client else ""


@routeur.get("/sante", tags=["service"])
def sante(c: Base) -> dict[str, Any]:
    return {"etat": "ok", "initialise": comptes.initialisee(c)}


@routeur.post("/premier-admin", tags=["comptes"])
def premier_admin(corps: k.PremierAdmin, r: Request, rep: Response, c: Base) -> dict[str, str]:
    _origine_sure(r)
    comptes.creer_premier_admin(c, corps.jeton, corps.identifiant, corps.nom, corps.mot_de_passe)
    return _ouvrir(rep, comptes.connexion(c, corps.identifiant, corps.mot_de_passe, _adresse(r)))


@routeur.post("/activation", tags=["comptes"], status_code=204)
def activation(corps: k.Activation, r: Request, c: Base) -> None:
    _origine_sure(r)
    comptes.activer(c, corps.jeton, corps.mot_de_passe)


@routeur.post("/connexion", tags=["comptes"])
def connexion(corps: k.Connexion, r: Request, rep: Response, c: Base) -> dict[str, str]:
    _origine_sure(r)
    return _ouvrir(rep, comptes.connexion(c, corps.identifiant, corps.mot_de_passe, _adresse(r)))


@routeur.post("/deconnexion", tags=["comptes"], status_code=204)
def deconnexion(r: Request, rep: Response, c: Base, moi: Moi) -> None:
    comptes.deconnexion(c, moi, r.cookies.get(COOKIE, ""))
    rep.delete_cookie(COOKIE, path="/", secure=True, httponly=True, samesite="strict")


@routeur.get("/session", tags=["comptes"])
def session(r: Request, c: Base, cfg: Cfg, moi: Moi) -> dict[str, Any]:
    trouve = comptes.par_session(c, r.cookies.get(COOKIE, "")) if moi.humain else None
    client: ClientIA | None = r.app.state.client
    externe = False
    if client and cfg.ia_externe_autorisee:
        try:
            externe = not est_privee(cfg.ia_url)
        except IAIndisponible:
            externe = True
    return {
        "id": moi.utilisateur_id,
        "nom": moi.nom,
        "admin": moi.admin,
        "csrf": trouve[1] if trouve else None,
        "espaces": espaces.lister(c, moi),
        "version": __version__,
        "ia": {"modele": client.modele if client else None, "agents": sorted(cfg.ia_agents) if client else [],
               "externe": externe},
        "limites": {
            "morceau": envois.MORCEAU,
            "audio_mo": cfg.audio_taille_mo,
            "audio_min": cfg.audio_duree_min,
            "audio_heures": cfg.audio_heures,
            "extensions": sorted(audio.EXTENSIONS),
        },
    }  # fmt: skip


@routeur.post("/sessions/fermer", tags=["comptes"])
def fermer_mes_sessions(c: Base, moi: Moi) -> dict[str, int]:
    return {"fermees": comptes.fermer_sessions(c, moi, moi.exiger_humain())}


# --- Personnes -------------------------------------------------------------------------------------


@routeur.get("/utilisateurs", tags=["administration"])
def utilisateurs(c: Base, moi: Moi) -> list[dict[str, Any]]:
    return comptes.lister(c, moi)


@routeur.post("/utilisateurs", tags=["administration"], status_code=201)
def creer_utilisateur(corps: k.NouveauCompte, c: Base, moi: Moi) -> dict[str, str]:
    moi.exiger_humain()
    uid, jeton = comptes.creer(c, moi, corps.identifiant, corps.nom, corps.admin)
    return {"id": uid, "jeton": jeton}


@routeur.patch("/utilisateurs/{uid}", tags=["administration"], status_code=204)
def modifier_utilisateur(uid: Id, corps: k.Compte, c: Base, moi: Moi) -> None:
    comptes.modifier(c, moi, uid, corps.actif, corps.admin)


@routeur.post("/utilisateurs/{uid}/jeton", tags=["administration"])
def jeton_activation(uid: Id, c: Base, moi: Moi) -> dict[str, str]:
    return {"jeton": comptes.nouveau_jeton(c, moi, uid)}


@routeur.post("/utilisateurs/{uid}/sessions/fermer", tags=["administration"])
def fermer_ses_sessions(uid: Id, c: Base, moi: Moi) -> dict[str, int]:
    return {"fermees": comptes.fermer_sessions(c, moi, uid)}


@routeur.get("/jetons", tags=["jetons"])
def jetons(c: Base, moi: Moi) -> list[dict[str, Any]]:
    return comptes.lister_jetons_api(c, moi)


@routeur.post("/jetons", tags=["jetons"], status_code=201)
def creer_jeton(corps: k.NouveauJeton, c: Base, moi: Moi) -> dict[str, str]:
    jid, secret = comptes.creer_jeton_api(c, moi, corps.espace_id, corps.nom, corps.role, corps.jours)
    return {"id": jid, "jeton": secret}


@routeur.delete("/jetons/{jid}", tags=["jetons"], status_code=204)
def revoquer_jeton(jid: Id, c: Base, moi: Moi) -> None:
    comptes.revoquer_jeton_api(c, moi, jid)


# --- Espaces ---------------------------------------------------------------------------------------


@routeur.get("/espaces", tags=["espaces"])
def lister_espaces(c: Base, moi: Moi, tous: bool = False) -> list[dict[str, Any]]:
    return espaces.lister(c, moi, tous)


@routeur.post("/espaces", tags=["espaces"], status_code=201)
def creer_espace(corps: k.NouvelEspace, c: Base, moi: Moi) -> dict[str, str]:
    return {"id": espaces.creer(c, moi, corps.nom, corps.langue)}


@routeur.put("/espaces/{eid}/reglages", tags=["espaces"], status_code=204)
def regler_espace(eid: Id, corps: k.Reglages, c: Base, moi: Moi) -> None:
    with base.transaction(c):
        espaces.regler_vocabulaire(c, moi, eid, corps.vocabulaire)
        if (corps.dossier_notes or None) != espaces.lire(c, moi, eid)["dossier_notes"]:
            espaces.regler_notes(c, moi, eid, corps.dossier_notes or None)


@routeur.get("/espaces/{eid}/membres", tags=["espaces"])
def membres(eid: Id, c: Base, moi: Moi) -> dict[str, Any]:
    return {"membres": espaces.membres(c, moi, eid), "annuaire": comptes.annuaire(c, moi, eid)}


@routeur.put("/espaces/{eid}/membres/{uid}", tags=["espaces"], status_code=204)
def regler_membre(eid: Id, uid: Id, corps: k.Droit, c: Base, moi: Moi) -> None:
    espaces.regler_membre(c, moi, eid, uid, corps.role)


@routeur.get("/espaces/{eid}/indicateurs", tags=["espaces"])
def indicateurs(eid: Id, c: Base, moi: Moi) -> dict[str, Any]:
    return propositions.indicateurs(c, moi, eid)


@routeur.get("/espaces/{eid}/appels-ia", tags=["administration"])
def appels_ia(eid: Id, c: Base, moi: Moi) -> list[dict[str, Any]]:
    return propositions.appels(c, moi, eid)


@routeur.get("/journal", tags=["administration"])
def lire_journal(
    c: Base, moi: Moi, espace: str | None = None, avant: Annotated[int, Query(ge=1, le=2**62)] | None = None
) -> list[dict[str, Any]]:
    return registre.lister(c, moi, espace, avant)


@routeur.get("/journal/verification", tags=["administration"])
def verifier_journal(c: Base, moi: Moi) -> dict[str, Any]:
    moi.exiger_admin()
    v = journal.verifier(c)
    return {"intact": v.intact, "lignes": v.lignes, "tete": v.tete, "premiere_erreur": v.premiere_erreur}


# --- Envois ----------------------------------------------------------------------------------------


@routeur.post("/espaces/{eid}/envois", tags=["envois"], status_code=201)
def commencer_envoi(eid: Id, corps: k.NouvelEnvoi, c: Base, cfg: Cfg, moi: Moi) -> dict[str, Any]:
    ext = PurePosixPath(corps.nom).suffix.lower().lstrip(".")
    permises = {"audio": audio.EXTENSIONS, "note": {"md", "txt", "vtt", "srt"}, "meetily": {"sqlite", "db", "sqlite3"}}
    if ext not in permises[corps.genre]:
        moi.exiger(eid)
        raise Invalide("format_non_pris_en_charge")
    maxi = {"audio": cfg.audio_taille_mo, "note": 5, "meetily": 1024}[corps.genre] * 1024 * 1024
    options = corps.options.model_dump()
    envoi = envois.commencer(c, moi, eid, corps.nom, corps.genre, corps.taille, options, maxi, cfg.audio)
    return {"id": envoi, "recu": 0, "morceau": envois.MORCEAU}


@routeur.get("/envois/{envoi}", tags=["envois"])
def etat_envoi(envoi: Id, c: Base, moi: Moi) -> dict[str, Any]:
    e = envois.lire(c, moi, envoi)
    return {x: e[x] for x in ("id", "recu", "taille", "termine", "reunion_id", "erreur")}


async def _brut(r: Request) -> bytes:
    return await r.body()


@routeur.put("/envois/{envoi}/morceaux/{position}", tags=["envois"])
def recevoir_morceau(
    envoi: Id,
    position: int,
    c: Base,
    cfg: Cfg,
    moi: Moi,
    donnees: Annotated[bytes, Depends(_brut)],
    x_empreinte: Annotated[str, Header(pattern=r"^[0-9a-f]{64}$")],
) -> dict[str, int]:
    return {"recu": envois.recevoir(c, moi, envoi, position, donnees, x_empreinte, cfg.audio)}


@routeur.post("/envois/{envoi}/fin", tags=["envois"])
def terminer_envoi(envoi: Id, corps: k.FinEnvoi, c: Base, cfg: Cfg, moi: Moi) -> dict[str, Any]:
    options = json.loads(envois.lire(c, moi, envoi)["options"])
    return depot.terminer(c, moi, envoi, corps.empreinte, options, cfg.audio)


@routeur.delete("/envois/{envoi}", tags=["envois"], status_code=204)
def abandonner_envoi(envoi: Id, c: Base, cfg: Cfg, moi: Moi) -> None:
    envois.abandonner(c, moi, envoi, cfg.audio)


# --- Réunions --------------------------------------------------------------------------------------


@routeur.get("/espaces/{eid}/reunions", tags=["réunions"])
def lister_reunions(eid: Id, c: Base, moi: Moi, projet: str | None = None) -> dict[str, Any]:
    return {
        "reunions": reunions.lister(c, moi, eid, projet),
        "projets": reunions.projets(c, moi, eid),
        "taches": taches.en_attente(c, moi, eid),
    }


@routeur.get("/reunions/{rid}", tags=["réunions"])
def lire_reunion(rid: Id, c: Base, moi: Moi) -> dict[str, Any]:
    r = reunions.lire(c, moi, rid)
    etats = ("controlee", "validee", "modifiee", "rejetee", "executee")
    chemins = dict(propositions.fichiers_de(c, moi, rid))
    lues = propositions.lister(c, moi, str(r["espace_id"]), etats, rid, perimees=True)
    return {
        **r,
        "repliques": [dict(x) for x in reunions.repliques(c, moi, rid)],
        "propositions": [{**p, "chemin": chemins.get(p["id"])} for p in lues],
        "oublies": chaine.oublies(c, moi, rid) if r["etat"] == "prete" else [],
        "lecture_ia": propositions.dernier_appel(c, moi, rid, "extracteur"),
        "documents_en_cours": taches.documents_en_cours(c, moi, str(r["espace_id"]), rid),
    }


@routeur.get("/reunions/{rid}/reunion.md", tags=["sorties"])
def exporter_reunion(rid: Id, c: Base, moi: Moi) -> Response:
    nom, texte = sorties.reunion_md(c, moi, rid)
    return _telecharger(texte, "text/markdown", nom)


@routeur.get("/reunions/{rid}/fichiers", tags=["réunions"])
def fichiers_reunion(rid: Id, c: Base, moi: Moi) -> list[str]:
    """Fiches et brouillons qu'une suppression peut emporter, montrés avant de choisir."""
    return [chemin for _, chemin in propositions.fichiers_de(c, moi, rid)]


@routeur.post("/reunions/{rid}/relecture", tags=["propositions"])
def relire(rid: Id, corps: k.Relecture, c: Base, moi: Moi) -> dict[str, int]:
    """Tout ce que la personne vient de lire et de trier, décidé d'un seul geste explicite."""
    return {"decisions": propositions.decider_ensemble(c, moi, rid, [d.model_dump() for d in corps.decisions])}


@routeur.post("/reunions/{rid}/elements", tags=["propositions"], status_code=201)
def retenir(rid: Id, corps: k.Phrase, c: Base, moi: Moi) -> dict[str, str]:
    with base.transaction(c):
        pid = chaine.retenir(c, moi, rid, corps.rang, corps.texte, corps.type)
        _refaire(c, moi, rid)
    return {"id": pid}


@routeur.put("/reunions/{rid}/repliques/{rang}", tags=["réunions"], status_code=204)
def corriger_replique(rid: Id, rang: int, corps: k.Correction, c: Base, moi: Moi) -> None:
    with base.transaction(c):
        suivies = reunions.corriger(c, moi, rid, rang, corps.texte, corps.lu, propositions.cle_element)
        savoir.suivre_citations(c, moi, str(reunions.lire(c, moi, rid)["espace_id"]), suivies)
        _refaire(c, moi, rid)


@routeur.post("/reunions/{rid}/ia", tags=["réunions"], status_code=202)
def relire_par_ia(rid: Id, r: Request, c: Base, moi: Moi) -> dict[str, str]:
    """L'IA locale, pour cette réunion et sur demande : chargée, puis déchargée."""
    m = reunions.lire(c, moi, rid)
    moi.exiger(str(m["espace_id"]), Role.MEMBRE)
    if r.app.state.client is None:
        raise Invalide("ia_absente")
    if m["etat"] != "prete":
        raise Conflit("reunion_en_cours")
    with base.transaction(c):
        reunions.avancer(c, moi, rid, "analyse", 1.0)
        taches.ajouter(c, "analyser", str(m["espace_id"]), rid, relire=True)
    return {"etat": "en_cours"}


@routeur.patch("/reunions/{rid}", tags=["réunions"], status_code=204)
def modifier_reunion(rid: Id, corps: k.ReunionModifiee, c: Base, moi: Moi) -> None:
    with base.transaction(c):
        avant = reunions.lire(c, moi, rid)
        nom = chaine.titre_de(c, moi, avant)
        reunions.modifier(c, moi, rid, corps.titre, corps.date, corps.projet, corps.lu)
        r, eid = reunions.lire(c, moi, rid), str(avant["espace_id"])
        for champ in ("projet", "date"):
            savoir.suivre(c, moi, rid, eid, champ, str(avant[champ] or ""), str(r[champ] or ""))
        savoir.suivre(c, moi, rid, eid, "reunion", lien(nom), lien(chaine.titre_de(c, moi, r)))
        _refaire(c, moi, rid)


@routeur.put("/reunions/{rid}/intervenants", tags=["réunions"], status_code=204)
def renommer_intervenant(rid: Id, corps: k.Intervenant, c: Base, moi: Moi) -> None:
    with base.transaction(c):
        avant, apres, siens, partage = reunions.renommer(c, moi, rid, corps.cle, corps.nom)
        eid = str(reunions.lire(c, moi, rid)["espace_id"])
        savoir.suivre(c, moi, rid, eid, "responsable", avant, apres, siens if partage else None)
        savoir.suivre_voix(c, moi, rid, eid, siens, apres)
        _refaire(c, moi, rid)


def _refaire(c: sqlite3.Connection, moi: Contexte, rid: str) -> None:
    r = reunions.lire(c, moi, rid)
    if r["etat"] == "prete":
        taches.ajouter(c, "documents", str(r["espace_id"]), rid)


@routeur.post("/reunions/{rid}/relancer", tags=["réunions"], status_code=204)
def relancer_reunion(rid: Id, c: Base, cfg: Cfg, moi: Moi) -> None:
    depot.relancer(c, moi, rid, cfg.audio)


@routeur.delete("/reunions/{rid}", tags=["réunions"], status_code=204)
def supprimer_reunion(rid: Id, c: Base, cfg: Cfg, moi: Moi, fiches: bool = False) -> None:
    """fiches : efface aussi les fichiers écrits à partir de cette seule réunion, sauf ceux retouchés à la main."""
    sons = envois.de_reunion(c, moi, rid)
    with base.transaction(c):
        eid, fichiers = str(reunions.lire(c, moi, rid)["espace_id"]), propositions.fichiers_de(c, moi, rid)
        emails = {p["id"]: p for p in propositions.lister(c, moi, eid, ("executee",), rid, perimees=True)}
        brouillons = {i: sorties.empreinte_brouillon(p["contenu"]) for i, p in emails.items() if p["type"] == "email"}
        if fiches:
            propositions.oublier_versions(c, moi, rid)
        reunions.supprimer(c, moi, rid)
        for pid, chemin in fichiers if fiches else []:
            taches.ajouter(c, "retirer", eid, chemin, reunion=rid, id=pid, brouillon=brouillons.get(pid, ""))
    for envoi in sons:
        for suffixe in ("", ".pcm", ".part"):
            (cfg.audio / f"{envoi}{suffixe}").unlink(missing_ok=True)


# --- Propositions ----------------------------------------------------------------------------------


@routeur.get("/espaces/{eid}/propositions", tags=["propositions"])
def lister_propositions(eid: Id, c: Base, moi: Moi, etat: str = "controlee") -> list[dict[str, Any]]:
    return propositions.lister(c, moi, eid, etat.split(","))


@routeur.get("/propositions/{pid}", tags=["propositions"])
def lire_proposition(pid: Id, c: Base, moi: Moi) -> dict[str, Any]:
    return propositions.lire(c, moi, pid)


@routeur.post("/propositions/{pid}/decision", tags=["propositions"])
def decider(pid: Id, corps: k.Decision, c: Base, moi: Moi) -> dict[str, str]:
    etat = propositions.decider(
        c, moi, pid, corps.decision, corps.contenu, corps.motif, corps.commentaire, corps.version
    )
    return {"etat": etat}


def _telecharger(contenu: str | bytes, type_: str, nom: str) -> Response:
    simple = unicodedata.normalize("NFKD", nom).encode("ascii", "ignore").decode().replace('"', "").replace("\\", "")
    entete = f"attachment; filename=\"{simple}\"; filename*=UTF-8''{quote(nom, safe='')}"
    return Response(contenu, media_type=type_, headers={"Content-Disposition": entete})


@routeur.get("/propositions/{pid}/brouillon.eml", tags=["sorties"])
def brouillon(pid: Id, c: Base, moi: Moi) -> Response:
    """Seulement après validation : rien ne sort sans décision."""
    p = propositions.lire(c, moi, pid)
    if p["type"] != "email" or p["etat"] not in ("validee", "modifiee", "executee"):
        raise Introuvable
    return _telecharger(sorties.eml(p["contenu"]["objet"], p["contenu"]["corps"]), "message/rfc822", "brouillon.eml")


# --- Savoir et suivi -------------------------------------------------------------------------------


def _coffre(c: sqlite3.Connection, cfg: Config, moi: Contexte, eid: str) -> Coffre:
    return Coffre(cfg.savoir, str(espaces.lire(c, moi, eid)["dossier"]))


@routeur.get("/espaces/{eid}/fiches", tags=["savoir"])
def lister_fiches(
    eid: Id, c: Base, moi: Moi, type: str | None = None, projet: str | None = None
) -> list[dict[str, Any]]:
    return savoir.lister(c, moi, eid, type, projet)


@routeur.get("/espaces/{eid}/fiche", tags=["savoir"])
def lire_fiche(eid: Id, chemin: Annotated[str, Query(max_length=400)], c: Base, cfg: Cfg, moi: Moi) -> dict[str, Any]:
    return savoir.lire(c, moi, eid, chemin, _coffre(c, cfg, moi, eid))


def _passages(c: sqlite3.Connection, moi: Contexte, eid: str, mots: list[str], tous: bool) -> list[dict[str, Any]]:
    """Résultats lisibles : l'extrait utile, et de quoi ouvrir la source."""
    sortie = []
    for t in espaces.chercher(c, moi, eid, mots, tous):
        d = {x: t[x] for x in ("genre", "objet", "rang", "titre", "texte")}
        if d["genre"] == "reunion":
            r = reunions.lire(c, moi, str(d["objet"]))
            d["date"] = r["date"]
        else:
            d["texte"] = _extrait(str(d["texte"]), mots)
        sortie.append(d)
    return sortie


_IA_LIBRE = threading.Lock()


def _extrait(corps: str, mots: list[str]) -> str:
    """Ligne de la fiche qui contient le plus de mots cherchés, sans marques Markdown."""
    # Un titre de rubrique (« Décisions ») n'apprend rien : il ne sert que si la fiche n'a rien d'autre
    brutes = [x for x in corps.split("\n") if not x.startswith("#")]
    brutes = brutes if any(x.strip() for x in brutes) else corps.split("\n")
    lignes = [regex.sub(r"[>*#|\[\]]+", " ", x).strip(" -") for x in brutes]
    lignes = [" ".join(x.split()) for x in lignes if x]
    cles = [m.lower() for m in mots]
    return max(lignes, key=lambda x: sum(m in x.lower() for m in cles), default="")[:400]


@routeur.get("/espaces/{eid}/recherche", tags=["savoir"])
def recherche(eid: Id, c: Base, moi: Moi, q: Annotated[str, Query(max_length=200)] = "") -> list[dict[str, Any]]:
    # Débuts de mots, comme pour une question : « garanties » retrouve « garantie »
    mots = repondeur.racines([m.lower() for m in regex.findall(r"[\p{L}\p{N}]+", q)])
    return _passages(c, moi, eid, mots, tous=True)


@routeur.post("/espaces/{eid}/question", tags=["savoir"])
def question(eid: Id, corps: k.Question, r: Request, c: Base, cfg: Cfg, moi: Moi) -> dict[str, Any]:
    """Passages exacts qui répondent, ou une liste vide : « je ne trouve pas », avec les passages les plus proches."""
    moi.exiger(eid)
    langue = str(espaces.lire(c, moi, eid)["langue"])
    mots = repondeur.racines(repondeur.mots_cles(corps.question))
    trouves = _passages(c, moi, eid, mots, tous=False)
    par_cle = {(t["genre"], t["objet"], t["rang"]): t for t in trouves}
    passages = [repondeur.Passage(t["genre"], t["objet"], t["rang"], t["titre"], t["texte"]) for t in trouves]
    tracer = chaine.traceur(c, Contexte.systeme("question", eid), eid, None)
    # Une question à l'IA à la fois : les suivantes ont tout de suite la réponse par mots
    client = chaine.pour(r.app.state.client, cfg, "repondeur")
    libre = client is not None and _IA_LIBRE.acquire(blocking=False)
    try:
        retenus, methode = repondeur.repondre(client if libre else None, corps.question, passages, langue, tracer)
    finally:
        if libre:
            _IA_LIBRE.release()
    proches = [] if retenus else repondeur.proches(corps.question, passages)

    def lire(liste: list[repondeur.Passage]) -> list[dict[str, Any]]:
        return [par_cle[p.genre, p.objet, p.rang] for p in liste]

    # L'IA prévue mais pas consultée (occupée ou en panne) : la personne doit le savoir
    sans_ia = client is not None and methode != "ia" and bool(repondeur.classer(corps.question, passages))
    return {"passages": lire(retenus), "proches": lire(proches), "methode": methode, "sans_ia": sans_ia}


@routeur.get("/espaces/{eid}/actions", tags=["suivi"])
def actions(eid: Id, c: Base, moi: Moi) -> list[dict[str, Any]]:
    return savoir.lister(c, moi, eid, "action")


@routeur.post("/espaces/{eid}/statut", tags=["suivi"], status_code=204)
def regler_statut(eid: Id, corps: k.Statut, c: Base, moi: Moi) -> None:
    savoir.regler_statut(c, moi, eid, corps.chemin, corps.statut)


@routeur.patch("/espaces/{eid}/fiche", tags=["suivi"], status_code=204)
def corriger_fiche(eid: Id, corps: k.FicheCorrigee, c: Base, moi: Moi) -> None:
    champs = {x: v for x, v in corps.model_dump(exclude={"chemin", "lu"}).items() if v is not None}
    savoir.corriger(c, moi, eid, corps.chemin, champs, corps.lu)


@routeur.delete("/espaces/{eid}/fiche", tags=["suivi"], status_code=204)
def retirer_fiche(
    eid: Id, chemin: Annotated[str, Query(max_length=400)], c: Base, cfg: Cfg, moi: Moi, retouchee: bool = False
) -> None:
    """retouchee : efface la fiche même si elle a été modifiée à la main depuis son écriture."""
    savoir.retirer(c, moi, eid, chemin, _coffre(c, cfg, moi, eid), retouchee)


@routeur.get("/espaces/{eid}/memoire", tags=["suivi"])
def memoire(eid: Id, c: Base, moi: Moi) -> dict[str, Any]:
    """Rapprochements entre réunions, à confirmer ou à écarter. Calculés à la demande."""
    return calculer_memoire(c, moi, eid)


@routeur.get("/espaces/{eid}/suite", tags=["suivi"])
def suite_fiche(eid: Id, chemin: Annotated[str, Query(max_length=400)], c: Base, moi: Moi) -> list[dict[str, Any]]:
    """En a-t-on reparlé ? Passages des réunions suivantes les plus proches de cette fiche."""
    return chercher_suite(c, moi, eid, chemin)


@routeur.post("/espaces/{eid}/memoire/remplacer", tags=["suivi"], status_code=204)
def remplacer_decision(eid: Id, corps: k.Remplacement, c: Base, moi: Moi) -> None:
    savoir.remplacer(c, moi, eid, corps.ancienne, corps.nouvelle)


@routeur.post("/espaces/{eid}/memoire/ecarter", tags=["suivi"], status_code=204)
def ecarter_rapprochement(eid: Id, corps: k.Ecart, c: Base, moi: Moi) -> None:
    savoir.ecarter(c, moi, eid, corps.cle)


@routeur.get("/espaces/{eid}/archive.zip", tags=["sorties"])
def exporter_espace(eid: Id, c: Base, cfg: Cfg, moi: Moi) -> Response:
    coffre = _coffre(c, cfg, moi, eid)
    f = tempfile.SpooledTemporaryFile(max_size=16_000_000)  # noqa: SIM115 (fermé après l'envoi)
    sorties.archive(c, moi, eid, coffre, f)
    f.seek(0)
    return StreamingResponse(
        iter(lambda: f.read(262_144), b""), media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="lowsper-hub.zip"'}, background=BackgroundTask(f.close),
    )  # fmt: skip


@routeur.get("/espaces/{eid}/actions.csv", tags=["sorties"])
def exporter_csv(eid: Id, c: Base, moi: Moi) -> Response:
    return _telecharger(sorties.actions_csv(savoir.lister(c, moi, eid, "action")), "text/csv", "actions.csv")


@routeur.get("/espaces/{eid}/actions.json", tags=["sorties"])
def exporter_json(eid: Id, c: Base, moi: Moi) -> Response:
    return _telecharger(sorties.actions_json(savoir.lister(c, moi, eid, "action")), "application/json", "actions.json")


@routeur.get("/espaces/{eid}/echeances.ics", tags=["sorties"])
def exporter_ics(eid: Id, c: Base, moi: Moi) -> Response:
    nom = str(espaces.lire(c, moi, eid)["nom"])
    return _telecharger(
        sorties.echeances_ics(savoir.lister(c, moi, eid, "action"), nom), "text/calendar", "echeances.ics"
    )


@routeur.post("/espaces/{eid}/reporting", tags=["suivi"], status_code=202)
def demander_reporting(eid: Id, corps: k.Rapport, c: Base, moi: Moi) -> dict[str, str]:
    moi.exiger(eid, Role.MEMBRE)
    if not savoir.lister(c, moi, eid, projet=corps.projet):
        raise Invalide("projet_sans_fiche")
    taches.ajouter(c, "reporting", eid, corps.projet)
    return {"etat": "en_cours"}
