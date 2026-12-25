"""Fin d'un envoi : le fichier complet devient une réunion en attente, ou une tâche d'import."""

import sqlite3
from pathlib import Path
from typing import Any

from ..acces import envois, espaces, reunions, taches
from ..acces.base import transaction
from ..acces.contexte import Contexte, Invalide
from ..acces.reunions import Source
from ..agents.textes import TEXTES, horodatage
from . import importer


def terminer(
    c: sqlite3.Connection, ctx: Contexte, envoi_id: str, empreinte: str, options: dict[str, Any], dossier: Path
) -> dict[str, Any]:
    """Rejouable : confirmer deux fois le même envoi, même en même temps, ne crée et n'efface rien de plus."""
    e = envois.lire(c, ctx, envoi_id)
    if e["genre"] != "audio" and not e["termine"]:
        envois.verifier(c, ctx, envoi_id, empreinte)
        try:
            importer.controler(e["genre"], dossier / envoi_id, e["nom"])
        except Invalide as x:
            envois.refuser(c, envoi_id, x.code)
            (dossier / envoi_id).unlink(missing_ok=True)
            raise
        except FileNotFoundError:
            pass  # la même fin, reçue deux fois en même temps : l'autre a déjà conclu
    with transaction(c):
        e = envois.lire(c, ctx, envoi_id)
        if e["termine"]:
            return {"reunion_id": e["reunion_id"], "issue": "identique", "erreur": e["erreur"]}
        e = envois.verifier(c, ctx, envoi_id, empreinte)
        if e["genre"] != "audio":
            taches.ajouter(c, "importer", e["espace_id"], envoi_id, type=e["genre"], nom=e["nom"])
            envois.confirmer(c, envoi_id)
            return {"reunion_id": None, "issue": "en_cours", "erreur": None}
        rid, issue, utile = _son(c, ctx, e, empreinte, options)
    if not utile:
        # Son déjà connu et déjà transcrit : rien à garder
        (dossier / envoi_id).unlink(missing_ok=True)
    return {"reunion_id": rid, "issue": issue, "erreur": None}


def _moments(marques: list[int], langue: str) -> str:
    """Moments marqués d'un appui pendant l'enregistrement : retrouvés dans le texte par leur heure."""
    return "\n".join(TEXTES[langue]["moment"].format(t=horodatage(m)) for m in sorted(set(marques)))


def _son(
    c: sqlite3.Connection, ctx: Contexte, e: sqlite3.Row, empreinte: str, options: dict[str, Any]
) -> tuple[str, str, bool]:
    eid = e["espace_id"]
    titre = str(options.get("titre") or Path(e["nom"]).stem)
    s = Source(
        "audio", f"audio:{empreinte}", empreinte, titre, [], options.get("date"), options.get("heure"),
        str(options.get("projet") or ""), str(options.get("langue") or ""), etat="attente",
        notes=_moments(options.get("marques") or [], str(espaces.lire(c, ctx, eid)["langue"])),
    )  # fmt: skip
    rid, issue = reunions.enregistrer(c, ctx, eid, s)
    # Une réunion en échec, ou dont le texte est incomplet, a encore besoin du son
    utile = issue == "creee" or reunions.lire(c, ctx, rid)["erreur"] is not None
    envois.rattacher(c, e["id"], rid)
    if utile:
        if issue != "creee":
            reunions.avancer(c, ctx, rid, "attente")
        taches.ajouter(c, "transcrire", eid, rid, envoi=e["id"])
    return rid, issue, utile


def relancer(c: sqlite3.Connection, ctx: Contexte, rid: str, dossier: Path) -> None:
    """Après un échec : reprend la transcription si le son est encore là, sinon l'analyse du texte."""
    r = reunions.lire(c, ctx, rid)
    envoi = next((e for e in envois.de_reunion(c, ctx, rid) if (dossier / e).is_file()), None)
    with transaction(c):
        if r["source"] == "audio" and envoi:
            reunions.avancer(c, ctx, rid, "attente")
            taches.ajouter(c, "transcrire", str(r["espace_id"]), rid, envoi=envoi)
        elif reunions.repliques(c, ctx, rid):
            reunions.avancer(c, ctx, rid, "analyse", 1.0)
            taches.ajouter(c, "analyser", str(r["espace_id"]), rid)
        else:
            reunions.avancer(c, ctx, rid, "echec", erreur="audio_expire")
