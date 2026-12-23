"""Rédacteur, archiviste et rapporteur : des documents faits de citations.

Le corps de chaque document est assemblé par du code à partir d'éléments cités. L'IA n'y ajoute que
des phrases de synthèse, chacune rattachée à ses sources et refusée au moindre mot étranger.
"""

import difflib
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

import regex

from ..extraction import regles
from ..savoir.fichiers import lien, texte_sur
from .client import ClientIA
from .controles import ancree
from .moteur import Agent, Appel, SortieInvalide, appeler
from .textes import TEXTES, horodatage, titre_reunion

GENRES = ("decision", "action", "risque", "question")
SANS_NOM = regex.compile(r"^(vous|you|participants?|intervenant.*|speaker.*|\?|)$", regex.I)


@dataclass(frozen=True)
class Fait:
    """Un élément cité, tel qu'il entre dans un document."""

    cle: str
    genre: str
    texte: str  # formulation retenue (la citation, ou la correction d'une personne)
    citation: str
    qui_parle: str
    debut: float
    rang: int
    reunion_id: str
    reunion: str  # titre daté de la réunion
    responsable: str = ""
    echeance: str = ""  # date, sinon mots exacts
    statut: str = ""

    @property
    def source(self) -> dict[str, Any]:
        return {"reunion_id": self.reunion_id, "rang": self.rang}


_REDACTION = {
    "fr": """Tu résumes une réunion à partir d'éléments numérotés, déjà vérifiés.
Écris au plus {n} phrases courtes, au présent, à la troisième personne. Reprends les mots exacts des éléments.
Pour chaque phrase, donne les numéros des éléments qui la prouvent.
N'ajoute aucun nom, chiffre, date, cause ou jugement absent des éléments. Moins de phrases vaut mieux qu'une phrase incertaine.""",
    "en": """You summarise a meeting from numbered items that are already verified.
Write at most {n} short sentences, in the present tense and third person. Reuse the exact words of the items.
For each sentence, give the numbers of the items that prove it.
Add no name, figure, date, cause or judgement that is not in the items. Fewer sentences are better than an uncertain one.""",
}
PHRASES_MAX = 5
REDACTEUR = Agent("redacteur", "1", {k: v.format(n=PHRASES_MAX) for k, v in _REDACTION.items()}, 700)
RAPPORTEUR = Agent("rapporteur", "1", {k: v.format(n=PHRASES_MAX) for k, v in _REDACTION.items()}, 700)
ARCHIVISTE = Agent(
    "archiviste",
    "1",
    {
        "fr": """Tu lis des phrases numérotées d'une réunion. Repère celles qui expliquent ce que veut dire un sigle ou un terme de métier.
Rends le terme, recopié exactement de la phrase, et le numéro de la phrase. Si aucune phrase n'explique un terme, rends une liste vide.""",
        "en": """You read numbered sentences of a meeting. Find those that explain what an acronym or a business term means.
Return the term, copied exactly from the sentence, and the number of the sentence. If no sentence explains a term, return an empty list.""",
    },
    400,
)


def synthetiser(
    client: ClientIA | None,
    agent: Agent,
    langue: str,
    faits: Sequence[Fait],
    tracer: Callable[[Appel], None],
) -> list[dict[str, Any]]:
    """Phrases de synthèse prouvées : [{texte, cles}]. Une phrase non prouvée est écartée, et comptée."""
    faits = faits[:40]
    if client is None or len(faits) < 2:
        return []
    lignes = [f"[{i + 1}] ({f.genre}) {_plat(f.qui_parle)} : {_plat(f.citation)}" for i, f in enumerate(faits)]
    schema = {
        "type": "object",
        "properties": {
            "phrases": {
                "type": "array",
                "maxItems": PHRASES_MAX,
                "items": {
                    "type": "object",
                    "properties": {
                        "texte": {"type": "string", "maxLength": 300},
                        "sources": {
                            "type": "array",
                            "minItems": 1,
                            "maxItems": 4,
                            "items": {"type": "integer", "minimum": 1, "maximum": len(faits)},
                        },
                    },
                    "required": ["texte", "sources"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["phrases"],
        "additionalProperties": False,
    }

    def lire(d: Any) -> tuple[Any, dict[str, int]]:
        gardees, controles = [], {"phrases": 0}
        for p in d["phrases"][:PHRASES_MAX]:
            controles["phrases"] += 1
            if not isinstance(p["texte"], str) or not isinstance(p["sources"], list):
                raise SortieInvalide("phrases")
            texte, numeros = " ".join(p["texte"].split()), p["sources"]
            if not numeros or any(type(n) is not int or not 1 <= n <= len(faits) for n in numeros):
                ecart: str | None = "source_inconnue"
            else:
                citees = [faits[n - 1] for n in numeros]
                ecart = ancree(texte, [f"{f.qui_parle} {f.citation}" for f in citees])
            if ecart:
                controles[f"ecartee_{ecart}"] = controles.get(f"ecartee_{ecart}", 0) + 1
            elif texte:
                gardees.append({"texte": texte_sur(texte), "cles": [f.cle for f in citees]})
        return gardees, controles

    return appeler(client, agent, langue, "\n".join(lignes), schema, lire, tracer) or []


def _plat(s: str) -> str:
    return " ".join(s.split())


def _qui(f: Fait, t: dict[str, str]) -> str:
    return texte_sur(f.responsable) or t["non_precise"]


def _guillemets(s: str, langue: str) -> str:
    return f"“{texte_sur(s)}”" if langue == "en" else f"« {texte_sur(s)} »"


def _cellule(s: str) -> str:
    return texte_sur(s).replace("|", "/")


def compte_rendu(langue: str, titre: str, faits: Sequence[Fait], synthese: Sequence[dict[str, Any]]) -> str:
    t = TEXTES[langue]
    out = [f"# {texte_sur(titre)}", ""]
    if synthese:
        out += [f"## {t['synthese']}", "", t["synthese_note"], "", *(f"- {p['texte']}" for p in synthese), ""]
    for genre in GENRES:
        liste = [f for f in faits if f.genre == genre]
        if not liste:
            continue
        out += [f"## {t[genre]}", ""]
        for f in liste:
            detail = ""
            if genre == "action":
                detail = (
                    f" ({t['qui'].lower()} : {_qui(f, t)} ; {t['quand'].lower()} : {f.echeance or t['non_precise']})"
                )
            corrige = "" if f.texte == f.citation else f"{texte_sur(f.texte)}. "
            out.append(
                f"- {corrige}**[{horodatage(f.debut)}] {texte_sur(f.qui_parle)}** : "
                f"{_guillemets(f.citation, langue)}{detail}"
            )
        out.append("")
    if not faits:
        out += [t["aucun"], ""]
    return "\n".join(out).strip() + "\n"


def email(
    langue: str, titre: str, date: str | None, faits: Sequence[Fait], synthese: Sequence[dict[str, Any]]
) -> tuple[str, str]:
    """Objet et corps en texte simple. Aucun destinataire : la personne le choisit dans sa messagerie."""
    t = TEXTES[langue]
    titre = texte_sur(titre)
    quand = t["suivi_date"].format(date=date) if date and date not in titre else ""
    out = [t["bonjour"], "", t["suivi_intro"].format(titre=titre, date=quand), ""]
    out += [p["texte"] for p in synthese]
    if synthese:
        out.append("")
    for genre in GENRES:
        liste = [f for f in faits if f.genre == genre]
        if liste:
            out += [f"{t[genre]} :" if langue == "fr" else f"{t[genre]}:"]
            for f in liste:
                suffixe = f" ({_qui(f, t)}, {f.echeance or t['non_precise']})" if genre == "action" else ""
                out.append(f"- {texte_sur(f.texte)}{suffixe}")
            out.append("")
    out += [t["suivi_fin"]]
    return t["suivi_objet"].format(titre=titre)[:200], "\n".join(out) + "\n"


def _puce(f: Fait, langue: str) -> str:
    t = TEXTES[langue]
    suite = ""
    if f.genre == "action":
        suite = f" ({_qui(f, t)}, {f.echeance or t['non_precise']})"
    return f"- {texte_sur(f.texte)}{suite} {lien(f.reunion)}"


def fiche_projet(langue: str, projet: str, faits: Sequence[Fait]) -> str:
    t = TEXTES[langue]
    out = [f"# {texte_sur(projet)}", "", f"## {t['reunions']}", ""]
    out += [f"- {lien(r)}" for r in sorted({f.reunion for f in faits}, reverse=True)]
    for genre in GENRES:
        liste = [f for f in faits if f.genre == genre]
        if liste:
            out += ["", f"## {t[genre]}", "", *(_puce(f, langue) for f in liste)]
    return "\n".join(out) + "\n"


def fiche_personne(langue: str, nom: str, faits: Sequence[Fait]) -> str:
    t = TEXTES[langue]
    return "\n".join([f"# {texte_sur(nom)}", "", f"## {t['action']}", "", *(_puce(f, langue) for f in faits)]) + "\n"


_SIGLE = r"\p{Lu}[\p{Lu}\p{N}]{1,9}"
_DEFINITIONS = [
    regex.compile(s)
    for s in (
        rf"\b({_SIGLE}),? (?:c'est[- ]à[- ]dire|c'est|ça veut dire|signifie|veut dire) (?:l[ea]s? |l'|une? )?\p{{L}}+",
        rf"\b({_SIGLE}),? (?:stands for|means|is short for) \p{{L}}+",
    )
]

_FORMULE = regex.compile(
    r"c'est[- ]à[- ]dire|veut dire|signifie|on appelle|stands for|means|we call|definition|définition", regex.I
)


def definitions(
    client: ClientIA | None,
    repliques: Sequence[tuple[float, str, str]],
    langue: str,
    tracer: Callable[[Appel], None],
) -> list[tuple[str, int, str]]:
    """Termes expliqués pendant la réunion : (terme, rang, phrase exacte)."""
    plat = [(rang, p) for rang, (_, _, t) in enumerate(repliques) for p in regles.phrases(t)]
    trouves: dict[str, tuple[int, str]] = {}
    for rang, p in plat:
        droite = p.replace("’", "'")
        for m in (x for d in _DEFINITIONS for x in d.finditer(droite)):
            trouves.setdefault(m[1], (rang, p))
    # Seules les phrases qui portent un sigle ou une formule d'explication sont soumises à l'IA
    formule = regex.compile(
        r"c'est[- ]à[- ]dire|veut dire|signifie|on appelle|stands for|means|we call|definition|définition", regex.I
    )
    candidates = [(r, p) for r, p in plat if formule.search(p.replace("’", "'")) and len(p.split()) >= 5][:40]
    if client and candidates:
        schema = {
            "type": "object",
            "properties": {
                "termes": {
                    "type": "array",
                    "maxItems": 10,
                    "items": {
                        "type": "object",
                        "properties": {
                            "terme": {"type": "string", "maxLength": 60},
                            "n": {"type": "integer", "minimum": 1, "maximum": len(candidates)},
                        },
                        "required": ["terme", "n"],
                        "additionalProperties": False,
                    },
                }
            },
            "required": ["termes"],
            "additionalProperties": False,
        }

        def lire(d: Any) -> tuple[Any, dict[str, int]]:
            bons, refuses = [], 0
            for x in d["termes"]:
                n, terme = x["n"], str(x["terme"]).strip()
                if type(n) is not int or not 1 <= n <= len(candidates):
                    raise SortieInvalide(f"n: 1..{len(candidates)}")
                # Terme recopié à l'identique, assez long pour être un terme, et pas la phrase entière
                if 2 <= len(terme) <= 60 and terme in candidates[n - 1][1] and len(terme.split()) <= 5:
                    bons.append((terme, *candidates[n - 1]))
                else:
                    refuses += 1
            return bons, {"termes": len(bons), "refuses": refuses}

        lignes = [f"[{i + 1}] {_plat(p)}" for i, (_, p) in enumerate(candidates)]
        for terme, rang, p in appeler(client, ARCHIVISTE, langue, "\n".join(lignes), schema, lire, tracer) or []:
            trouves.setdefault(terme, (rang, p))
    return [(terme, rang, p) for terme, (rang, p) in trouves.items()]


def fiche_terme(langue: str, terme: str, citation: str, qui: str, debut: float, reunion: str) -> str:
    t = TEXTES[langue]
    return (
        f"# {texte_sur(terme)}\n\n## {t['definition']}\n\n> {_guillemets(citation, langue)}\n>\n"
        f"> {texte_sur(qui)}, [{horodatage(debut)}], {lien(reunion)}\n"
    )


def proche(titre: str, existants: Sequence[str]) -> str | None:
    """Titre existant presque identique : doublon probable (« Projet Orion », « Projet Orian »)."""
    a = regles.normaliser(titre)
    for e in existants:
        b = regles.normaliser(e)
        if a != b and difflib.SequenceMatcher(None, a, b).ratio() >= 0.87:
            return e
    return None


def reporting(langue: str, projet: str, jour: str, faits: Sequence[Fait], synthese: Sequence[dict[str, Any]]) -> str:
    """Chaque ligne renvoie à une réunion."""
    t = TEXTES[langue]
    out = [f"# {t['reporting'].format(projet=texte_sur(projet))}", "", t["arrete"].format(date=jour), ""]
    par_cle = {f.cle: f for f in faits}
    if synthese:
        out += [f"## {t['marquants']}", "", t["synthese_note"], ""]
        for p in synthese:
            liens = " ".join(sorted({lien(par_cle[k].reunion) for k in p["cles"] if k in par_cle}))
            out.append(f"- {p['texte']} {liens}")
        out.append("")
    actions = [f for f in faits if f.genre == "action"]
    retard = [f for f in actions if f.statut == "ouverte" and regex.match(r"\d{4}-", f.echeance) and f.echeance < jour]
    groupes = [
        ("retard", retard),
        ("ouvertes", [f for f in actions if f.statut == "ouverte" and f not in retard]),
        ("faites", [f for f in actions if f.statut == "faite"]),
        *((g, [f for f in faits if f.genre == g]) for g in ("decision", "risque", "question")),
    ]
    for cle, liste in groupes:
        if not liste:
            continue
        out += [f"## {t[cle]}", ""]
        if liste[0].genre == "action":
            out += [f"| {t['quoi']} | {t['qui']} | {t['quand']} | {t['source']} |", "|---|---|---|---|"]
            for f in liste:
                colonnes = _cellule(f.texte), _cellule(_qui(f, t)), f.echeance or t["non_precise"], lien(f.reunion)
                out.append(f"| {' | '.join(colonnes)} |")
        else:
            out += [_puce(f, langue) for f in liste]
        out.append("")
    if not faits:
        out.append(t["aucun"])
    return "\n".join(out).strip() + "\n"


def titre_date(titre: str, date: str | None) -> str:
    return titre_reunion(titre, date)
