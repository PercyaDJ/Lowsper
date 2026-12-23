"""Fin d'un envoi : le fichier complet devient une réunion en attente, ou une tâche d'import."""

import sqlite3
from pathlib import Path
from typing import Any

from ..acces import envois, reunions, taches
from ..acces.base import transaction
from ..acces.contexte import Contexte
from ..acces.reunions import Source


def terminer(
    c: sqlite3.Connection, ctx: Contexte, envoi_id: str, empreinte: str, options: dict[str, Any], dossier: Path
) -> dict[str, Any]:
    """Rejouable : confirmer deux fois le même envoi rend la même réponse."""
    e = envois.lire(c, ctx, envoi_id)
    if e["termine"]:
        return {"reunion_id": e["reunion_id"], "issue": "identique", "erreur": e["erreur"]}
    e = envois.verifier(c, ctx, envoi_id, empreinte)
    eid = e["espace_id"]
    if e["genre"] != "audio":
        with transaction(c):
            taches.ajouter(c, "importer", eid, envoi_id, type=e["genre"], nom=e["nom"])
            envois.confirmer(c, envoi_id)
        return {"reunion_id": None, "issue": "en_cours", "erreur": None}
    titre = str(options.get("titre") or Path(e["nom"]).stem)
    s = Source(
        "audio", f"audio:{empreinte}", empreinte, titre, [], options.get("date"), options.get("heure"),
        str(options.get("projet") or ""), str(options.get("langue") or ""), etat="attente",
    )  # fmt: skip
    with transaction(c):
        rid, issue = reunions.enregistrer(c, ctx, eid, s)
        etat = reunions.lire(c, ctx, rid)["etat"]
        utile = issue == "creee" or etat == "echec"
        if utile:
            envois.rattacher(c, envoi_id, rid)
            if issue != "creee":
                reunions.avancer(c, ctx, rid, "attente")
            taches.ajouter(c, "transcrire", eid, rid, envoi=envoi_id)
        else:
            envois.oublier(c, envoi_id)
    if not utile:
        # Son déjà connu et déjà transcrit : rien à garder
        (dossier / envoi_id).unlink(missing_ok=True)
    return {"reunion_id": rid, "issue": issue, "erreur": None}


def relancer(c: sqlite3.Connection, ctx: Contexte, rid: str, dossier: Path) -> None:
    """Après un échec : reprend la transcription si le son est encore là, sinon l'analyse du texte."""
    r = reunions.lire(c, ctx, rid)
    envoi = envois.de_reunion(c, ctx, rid)
    with transaction(c):
        if r["source"] == "audio" and envoi and (dossier / envoi).is_file():
            reunions.avancer(c, ctx, rid, "attente")
            taches.ajouter(c, "transcrire", str(r["espace_id"]), rid, envoi=envoi)
        elif reunions.repliques(c, ctx, rid):
            reunions.avancer(c, ctx, rid, "analyse", 1.0)
            taches.ajouter(c, "analyser", str(r["espace_id"]), rid)
        else:
            reunions.avancer(c, ctx, rid, "echec", erreur="audio_expire")
