"""Aller-retour entre un élément validé et sa fiche : la fiche porte tout, la base n'est qu'un index."""

from typing import Any

from ..agents.documents import Fait
from ..agents.textes import TEXTES, horodatage
from ..extraction.enrichir import nom_provisoire
from .fichiers import Coffre, Fiche, lien, texte_sur

ELEMENTS = ("decision", "action", "risque", "question")


def composer_element(langue: str, f: Fait, pid: str, projet: str, date: str | None, echeance: str) -> tuple[Any, str]:
    """En-tête et corps de la fiche d'un élément validé."""
    t = TEXTES[langue]
    meta = {
        "type": f.genre,
        "titre": texte_sur(f.texte),
        "statut": "ouverte" if f.genre in ("action", "question", "risque") else "",
        "responsable": texte_sur(f.responsable),
        "echeance": echeance,
        "echeance_dite": texte_sur(f.echeance) if f.echeance != echeance else "",
        "projet": texte_sur(projet),
        "date": date or "",
        "reunion": lien(f.reunion),
        "citation": texte_sur(f.citation),
        "intervenant": texte_sur(f.qui_parle),
        "moment": horodatage(f.debut),
        "reunion_id": f.reunion_id,
        "rang": f.rang,
        "id": pid,
    }
    corps = [f"# {texte_sur(f.texte)}", ""]
    guillemets = ("“", "”") if langue == "en" else ("« ", " »")
    corps += [f"> {guillemets[0]}{texte_sur(f.citation)}{guillemets[1]}", ">"]
    corps += [f"> {texte_sur(f.qui_parle)}, [{horodatage(f.debut)}], {lien(f.reunion)}", ""]
    if f.genre == "action":
        # Pas de lien vers « Intervenant 2 » : il relierait des personnes différentes d'une réunion à l'autre
        qui = texte_sur(f.responsable) if nom_provisoire(f.responsable) else lien(f.responsable)
        corps.append(f"- {t['qui']} : {qui if f.responsable else t['non_precise']}")
        corps.append(f"- {t['quand']} : {f.echeance or t['non_precise']}")
    if projet:
        corps.append(f"- {t['projet']} : {lien(projet)}")
    return meta, "\n".join(corps)


def _s(v: Any) -> str:
    return str(v) if isinstance(v, str | int | float) or hasattr(v, "isoformat") else ""


def _secondes(moment: str) -> float:
    morceaux = moment.split(":")
    if len(morceaux) != 3 or not all(m.isdigit() for m in morceaux):
        return 0.0
    return float(int(morceaux[0]) * 3600 + int(morceaux[1]) * 60 + int(morceaux[2]))


def lire_element(f: Fiche) -> Fait | None:
    """Élément lu dans une fiche, même corrigée à la main. None si ce n'en est pas un."""
    m = f.meta
    if m.get("type") not in ELEMENTS or not _s(m.get("citation")) or not _s(m.get("titre")):
        return None
    rang = m.get("rang")
    return Fait(
        cle=_s(m.get("id")) or f.chemin,
        genre=str(m["type"]),
        texte=_s(m["titre"]),
        citation=_s(m["citation"]),
        qui_parle=_s(m.get("intervenant")) or "?",
        debut=_secondes(_s(m.get("moment"))),
        rang=rang if isinstance(rang, int) else 0,
        reunion_id=_s(m.get("reunion_id")),
        reunion=_s(m.get("reunion")).removeprefix("[[").removesuffix("]]"),
        responsable=_s(m.get("responsable")),
        echeance=_s(m.get("echeance")) or _s(m.get("echeance_dite")),
        statut=_s(m.get("statut")),
    )


def elements(coffre: Coffre) -> list[tuple[Fait, str]]:
    """Tous les éléments validés de l'espace, avec leur projet, du plus récent au plus ancien."""
    trouves = [
        (e, _s(f.meta.get("projet")), _s(f.meta.get("date"))) for f in coffre.parcourir() if (e := lire_element(f))
    ]
    trouves.sort(key=lambda x: (x[2], x[0].reunion_id), reverse=True)
    return [(e, projet) for e, projet, _ in trouves]
