"""Exécution : du code déterministe, après la décision d'une personne. Il n'écrit que des fichiers.

Aucun e-mail n'est envoyé, aucun service n'est appelé. La base refuse d'enregistrer l'exécution
d'une proposition qui n'est pas validée (déclencheurs de 0001_socle.sql).
"""

import csv
import hashlib
import io
import json
import re
import sqlite3
import zipfile
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime, timedelta
from datetime import date as Date
from email import policy
from email.message import EmailMessage
from typing import IO, Any

from ..acces import espaces, propositions, reunions, savoir
from ..acces.contexte import Conflit, Contexte, Invalide
from ..acces.taches import ajouter as ajouter_tache
from ..agents.chaine import faits_de, titre_de
from ..agents.documents import compte_rendu
from ..agents.textes import DOSSIERS, TEXTES, horodatage
from ..savoir import faits as fiches_faits
from ..savoir.fichiers import (
    Coffre,
    FichierModifie,
    composer,
    differences,
    modifie_a_la_main,
    nom_de_fichier,
    texte_sur,
)
from ..validation.contenus import ELEMENTS


def executer(c: sqlite3.Connection, ctx: Contexte, pid: str, coffre: Coffre) -> None:
    """Écrit la sortie d'une proposition validée. Rejouable après un arrêt : même fichier, même contenu."""
    p = propositions.lire(c, ctx, pid)
    if p["etat"] == "executee":
        return
    if p["etat"] not in ("validee", "modifiee"):
        raise Conflit("pas_validee")
    eid, k, langue = p["espace_id"], p["contenu"], str(espaces.lire(c, ctx, p["espace_id"])["langue"])
    dossiers = DOSSIERS[langue]
    if p["type"] == "email":
        chemin = _brouillon(coffre, dossiers["email"], k, p)
        propositions.executee(c, ctx, pid, [("brouillon", chemin)])
        return
    if p["type"] == "conflit":
        _ecrire(c, ctx, eid, coffre, pid, k["chemin"], k["nouveau"], attendu=k["empreinte_actuelle"])
        return
    commun = {"id": pid, "valide_le": p["decide_le"]}
    if p["type"] in ELEMENTS:
        f = faits_de(c, ctx, p["reunion_id"]).get(pid)
        if f is None:
            raise Invalide("source_absente")
        meta, corps = fiches_faits.composer_element(langue, f, pid, k["projet"], p["reunion_date"], k["echeance"])
        chemin = _libre(coffre, dossiers[p["type"]], k["texte"], "id", pid)
        _ecrire(c, ctx, eid, coffre, pid, chemin, composer({**meta, **commun}, corps))
        ajouter_tache(c, "fiches", eid, eid)
        return
    meta = {"type": p["type"], "titre": k["titre"], "projet": k.get("projet", ""), **commun}
    if p["type"] == "fiche":
        meta["type"], ou, nom = k["genre"], dossiers[k["genre"]], k["titre"]
    elif p["type"] == "compte_rendu":
        r = reunions.lire(c, ctx, p["reunion_id"])
        meta |= {"date": r["date"] or "", "reunion_id": r["id"]}
        ou, nom = dossiers["compte_rendu"], titre_de(c, ctx, r)
    else:
        jour = p["cree_le"][:10]
        meta["date"], ou, nom = jour, dossiers["reporting"], f"{jour} {k['projet']}"
    meta["sources"] = sorted({s["reunion_id"] for s in k["sources"]})
    chemin, corps = f"{ou}/{nom_de_fichier(nom)}.md", k["corps"]
    if p["type"] == "compte_rendu":
        # La fiche d'une réunion supprimée garde son nom : la suivante en prend un autre
        chemin = _libre(coffre, ou, nom, "reunion_id", p["reunion_id"])
    elif meta["type"] == "terme" and (ancienne := coffre.lire(chemin)):
        # Un terme expliqué dans plusieurs réunions garde toutes ses explications
        debut = corps.find("> ")
        # Une correction est gardée entière ; sinon seule la définition citée est nouvelle
        definition = corps.strip() if p["etat"] == "modifiee" or debut < 0 else corps[debut:].strip()
        corps = ancienne.corps if definition in ancienne.corps else f"{ancienne.corps}\n\n{definition}"
        deja = ancienne.meta.get("sources")
        meta["sources"] = sorted({*meta["sources"], *(map(str, deja) if isinstance(deja, list) else ())})
    _ecrire(c, ctx, eid, coffre, pid, chemin, composer(meta, corps))
    if p["type"] == "compte_rendu":
        # Titre ou date corrigés : l'ancien fichier part, sauf si une personne l'a retouché
        for x in savoir.lister(c, ctx, eid, "compte_rendu"):
            if x["reunion_id"] == p["reunion_id"] and x["chemin"] != chemin:
                ancien = coffre.lire_texte(x["chemin"])
                if ancien is not None and not modifie_a_la_main(ancien):
                    coffre.effacer(x["chemin"])
                    savoir.oublier(c, ctx, eid, x["chemin"])


def _ecrire(
    c: sqlite3.Connection, ctx: Contexte, eid: str, coffre: Coffre, pid: str, chemin: str, contenu: str,
    attendu: str | None = None,
) -> None:  # fmt: skip
    try:
        coffre.ecrire(chemin, contenu, attendu)
    except FichierModifie as e:
        h = hashlib.sha256(e.actuel.encode()).hexdigest()
        nouveau = propositions.proposer(
            c, ctx, eid, type="conflit", agent="execution", origine="regles",
            cle=propositions.cle("conflit", chemin, h, hashlib.sha256(contenu.encode()).hexdigest()),
            contenu={"chemin": chemin, "actuel": e.actuel, "nouveau": contenu,
                     "differences": differences(e.actuel, contenu), "empreinte_actuelle": h},
        )  # fmt: skip
        propositions.perimer_conflits(c, ctx, eid, chemin, nouveau)
        propositions.executee(c, ctx, pid, [("conflit", chemin)])
        return
    if f := coffre.lire(chemin):
        savoir.indexer(c, ctx, eid, f)
    propositions.executee(c, ctx, pid, [("fiche", chemin)])


def _libre(coffre: Coffre, dossier: str, titre: str, champ: str, valeur: str) -> str:
    """Chemin de cette fiche, reconnue par un champ de son en-tête : deux fiches au même titre coexistent."""
    base = nom_de_fichier(titre)
    for n in range(1, 1000):
        chemin = f"{dossier}/{base if n == 1 else f'{base} ({n})'}.md"
        f = coffre.lire(chemin)
        if f is None or f.meta.get(champ) == valeur:
            return chemin
    raise Conflit("trop_de_fiches_du_meme_nom")


# --- Brouillon d'e-mail ----------------------------------------------------------------------------


def eml(objet: str, corps: str) -> bytes:
    """Brouillon sans destinataire. X-Unsent : la messagerie l'ouvre comme un message à compléter."""
    m = EmailMessage(policy=policy.SMTP)
    m["Subject"] = " ".join(objet.split())
    m["X-Unsent"] = "1"
    m.set_content(corps, charset="utf-8", cte="quoted-printable")
    return m.as_bytes()


def empreinte_brouillon(k: dict[str, Any]) -> str:
    """Empreinte du brouillon tel que le Hub l'écrit : un brouillon retouché ne l'a plus."""
    return hashlib.sha256(eml(k["objet"], k["corps"]).replace(b"\r\n", b"\n")).hexdigest()


def _brouillon(coffre: Coffre, dossier: str, k: dict[str, Any], p: dict[str, Any]) -> str:
    contenu = eml(k["objet"], k["corps"]).decode("ascii", "surrogateescape")
    base = nom_de_fichier(f"{p.get('reunion_date') or p['cree_le'][:10]} {k['objet']}")
    for n in range(1, 1000):
        chemin = f"{dossier}/{base if n == 1 else f'{base} ({n})'}.eml"
        actuel = coffre.lire_texte(chemin)
        # Un brouillon existant, peut-être retouché, n'est jamais remplacé
        if actuel is None:
            coffre.ecrire(chemin, contenu)
        elif actuel != contenu.replace("\r\n", "\n"):
            continue
        return chemin
    raise Conflit("trop_de_brouillons")


# --- Réunion complète ------------------------------------------------------------------------------


def reunion_md(c: sqlite3.Connection, ctx: Contexte, rid: str) -> tuple[str, str]:
    """Nom de fichier et texte : ce qui est retenu, puis tout ce qui a été dit. Le Hub sait relire ce format.

    Les notes prises et le texte d'avant correction suivent : rien de ce que le Hub sait de la réunion ne manque.
    """
    r = reunions.lire(c, ctx, rid)
    langue, titre = str(espaces.lire(c, ctx, str(r["espace_id"]))["langue"]), titre_de(c, ctx, r)
    faits = faits_de(c, ctx, rid)
    decides = propositions.lister(c, ctx, str(r["espace_id"]), ("validee", "modifiee", "executee"), rid)
    retenus = [faits[p["id"]] for p in decides if p["id"] in faits]
    corps = compte_rendu(langue, titre, retenus, [])
    lignes, textes = reunions.repliques(c, ctx, rid), TEXTES[langue]
    paroles = "\n\n".join(
        f"**[{horodatage(x['debut'])}] {texte_sur(str(x['nom']))} :** {texte_sur(str(x['texte']))}" for x in lignes
    )
    suite = [("notes", [_note(x) for x in str(r["notes"] or "").split("\n") if x.strip()])]
    suite += [("origines", [f"- {horodatage(x['debut'])} {texte_sur(x['origine'])}" for x in lignes if x["origine"]])]
    annexes = "".join(f"\n\n## {textes[k]}\n\n" + "\n".join(v) for k, v in suite if v)
    meta = {"titre": str(r["titre"]), "date": str(r["date"] or ""), "projet": str(r["projet"])}
    return f"{nom_de_fichier(titre)}.md", composer(meta, f"{corps}\n## {textes['transcription']}\n\n{paroles}{annexes}")


def _note(ligne: str) -> str:
    """Une note qui porte une heure est écrite comme Lowsper l'écrit : elle est relue à l'import."""
    m = re.search(r"\b\d{1,2}:\d\d:\d\d\b", ligne)
    return f"- **[{m[0]}]** {texte_sur(ligne)}" if m else f"- {texte_sur(ligne)}"


def archive(c: sqlite3.Connection, ctx: Contexte, eid: str, coffre: Coffre, sortie: IO[bytes]) -> None:
    """Tout l'espace en fichiers lisibles sans le Hub : les fiches telles quelles, et chaque réunion."""
    dossier = TEXTES[str(espaces.lire(c, ctx, eid)["langue"])]["transcriptions"]
    with zipfile.ZipFile(sortie, "w", zipfile.ZIP_DEFLATED) as z:
        for chemin, contenu in coffre.fichiers():
            z.writestr(chemin, contenu)
        pris: set[str] = set()
        for r in reunions.lister(c, ctx, eid):
            nom, texte = reunion_md(c, ctx, str(r["id"]))
            if nom.lower() in pris:
                nom = f"{nom.removesuffix('.md')} {r['id']}.md"
            pris.add(nom.lower())
            z.writestr(f"{dossier}/{nom}", texte)


# --- Exports ---------------------------------------------------------------------------------------

COLONNES = ("titre", "responsable", "echeance", "statut", "projet", "date", "reunion", "chemin")


def _cellule(v: str) -> str:
    """Un tableur exécute une cellule qui commence par ces signes : l'apostrophe en fait du texte."""
    # Tableur réglé sur un autre séparateur : même après des espaces ou un guillemet
    v = re.sub(r'([,;\t\r\n][\s"]*+)([=+@-]?)', lambda m: f"{m[1]}'{m[2]}" if m[2] else m[1], v)
    return f"'{v}" if v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


def actions_csv(actions: Iterable[dict[str, Any]]) -> str:
    sortie = io.StringIO()
    w = csv.writer(sortie, delimiter=";", quoting=csv.QUOTE_ALL, lineterminator="\r\n")
    w.writerow(COLONNES)
    w.writerows([_cellule(str(a[k])) for k in COLONNES] for a in actions)
    return "\ufeff" + sortie.getvalue()


def actions_json(actions: Iterable[dict[str, Any]]) -> str:
    return json.dumps([{k: a[k] for k in COLONNES} for a in actions], ensure_ascii=False, indent=2)


def _plier(ligne: str) -> str:
    """RFC 5545 : 75 octets par ligne au plus, sans couper un caractère."""
    morceaux: list[bytes] = []
    courant = b""
    for car in ligne:
        b = car.encode()
        if len(courant) + len(b) > (75 if not morceaux else 74):
            morceaux.append(courant)
            courant = b""
        courant += b
    morceaux.append(courant)
    return "\r\n ".join(m.decode() for m in morceaux)


def _ics(s: str) -> str:
    s = re.sub(r"[\x00-\x09\x0b-\x1f]", " ", s)
    return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def echeances_ics(actions: Sequence[dict[str, Any]], espace: str) -> str:
    """Un événement d'une journée par action ouverte et datée."""
    lignes = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Lowsper Hub//FR", f"X-WR-CALNAME:{_ics(espace)}"]
    tampon = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    for a in actions:
        if a["statut"] != "ouverte" or not re.fullmatch(r"\d{4}-\d\d-\d\d", a["echeance"]):
            continue
        try:
            jour = Date.fromisoformat(a["echeance"])
        except ValueError:
            continue
        uid = hashlib.sha256(f"{espace}\0{a['chemin']}".encode()).hexdigest()[:32]
        titre = f"{a['responsable']} : {a['titre']}" if a["responsable"] else a["titre"]
        lignes += [
            "BEGIN:VEVENT",
            f"UID:{uid}@lowsper-hub",
            f"DTSTAMP:{tampon}",
            f"DTSTART;VALUE=DATE:{jour:%Y%m%d}",
            f"DTEND;VALUE=DATE:{jour + timedelta(days=1):%Y%m%d}",
            f"SUMMARY:{_ics(titre)}",
            f"DESCRIPTION:{_ics(' / '.join(x for x in (a['projet'], a['reunion']) if x))}",
            "TRANSP:TRANSPARENT",
            "END:VEVENT",
        ]
    lignes.append("END:VCALENDAR")
    return "\r\n".join(_plier(x) for x in lignes) + "\r\n"
