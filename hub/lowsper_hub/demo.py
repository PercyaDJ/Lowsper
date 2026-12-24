"""Démonstration : une entreprise inventée de 25 personnes, dix réunions reliées, dans un espace à part.

Les réunions suivent le vrai chemin (import, règles, contrôles, fiches). Seules les décisions sont
jouées d'avance, par trois personnes fictives sans mot de passe, et le journal les nomme ainsi.
"""

import contextlib
import json
import sqlite3
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .acces import comptes, espaces, propositions, reunions, savoir, taches
from .acces.contexte import Conflit, Contexte, Invalide, Role
from .ingestion import importer

DOSSIER = Path(__file__).parents[1] / "demo"
DELAI_S = 600


def attendre(c: sqlite3.Connection, ctx: Contexte, eid: str) -> None:
    """Le conteneur « travailleur » fait le travail : on attend qu'il ait fini."""
    limite = time.monotonic() + DELAI_S
    while taches.en_attente(c, ctx, eid):
        if time.monotonic() > limite:
            raise SystemExit("Le travailleur ne répond pas : docker compose ps")
        time.sleep(0.5)


def charger(c: sqlite3.Connection, attente: Callable[[sqlite3.Connection, Contexte, str], None] = attendre) -> str:
    d = json.loads((DOSSIER / "decisions.json").read_text("utf-8"))
    commande = Contexte("commande:demo", admin=True)
    admin = next((u for u in comptes.lister(c, commande) if u["admin"] and u["actif"] and u["active"]), None)
    if admin is None:
        raise SystemExit("Créez d'abord le premier compte : lowsper-hub jeton-initial")
    uid = str(admin["id"])
    moi = Contexte("commande:demo", uid, admin=True, humain=True)
    try:
        eid = espaces.creer(c, moi, d["entreprise"])
    except Invalide:
        raise SystemExit("La démonstration est déjà chargée.") from None
    systeme = Contexte.systeme("demo", eid)
    acteurs = {}
    connus = {u["identifiant"]: str(u["id"]) for u in comptes.lister(c, commande)}
    for identifiant, nom in d["personnes"].items():
        fictif = f"demo-{identifiant}"
        # Compte sans mot de passe, désactivé aussitôt : personne ne peut s'y connecter
        fid = connus.get(fictif) or comptes.creer(c, commande, fictif, nom, False)[0]
        comptes.modifier(c, commande, fid, False, False)
        espaces.regler_membre(c, moi, eid, fid, Role.MEMBRE)
        acteurs[identifiant] = Contexte(f"demonstration:{identifiant}", fid, nom, False, True, {eid: Role.MEMBRE})

    for f in sorted((DOSSIER / "notes").glob("*.md")):
        importer.note(c, systeme, eid, f, None, f.name)
    attente(c, systeme, eid)
    # Les éléments d'abord, puis les documents, qui sont refaits après chaque décision
    for elements in (True, False):
        for r in reunions.lister(c, systeme, eid):
            if r["date"] not in d["a_valider"]:
                _decider(c, acteurs[d["decide"][r["projet"]]], eid, str(r["id"]), d, elements)
        attente(c, systeme, eid)
    for p in propositions.lister(c, systeme, eid):
        if p["type"] == "fiche":
            _valider(c, acteurs["ines"], p)
    attente(c, systeme, eid)
    for a in savoir.lister(c, systeme, eid, "action"):
        if a["titre"] in d["faites"]:
            savoir.regler_statut(c, acteurs["ines"], eid, str(a["chemin"]), "faite")
    attente(c, systeme, eid)
    taches.ajouter(c, "reporting", eid, d["reporting"])
    attente(c, systeme, eid)
    return eid


def _valider(c: sqlite3.Connection, ctx: Contexte, p: dict[str, Any]) -> None:
    with contextlib.suppress(Conflit):  # refaite entre-temps : la version à jour reste à valider
        propositions.decider(c, ctx, p["id"], "valider", lue=p["version"])


def _decider(c: sqlite3.Connection, ctx: Contexte, eid: str, rid: str, d: dict[str, Any], elements: bool) -> None:
    for p in propositions.lister(c, ctx, eid, reunion_id=rid):
        citation = p["citation"]
        if elements != bool(citation):
            continue
        if motif := d["rejets"].get(citation):
            propositions.decider(c, ctx, p["id"], "rejeter", motif=motif, lue=p["version"])
        elif correction := d["corrections"].get(citation):
            propositions.decider(c, ctx, p["id"], "modifier", {**p["contenu"], **correction}, lue=p["version"])
        else:
            _valider(c, ctx, p)
