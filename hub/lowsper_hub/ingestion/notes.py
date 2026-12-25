"""Lecture des notes Markdown : Lowsper (français, anglais, classique ou modèle) et Meetily.

Une note est une donnée non fiable : rien n'y est exécuté ni interprété, tout est du texte.
"""

import hashlib
import html
import re
import unicodedata
from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import date as Jour
from itertools import zip_longest
from typing import Any

import yaml

from ..acces.contexte import Invalide
from ..acces.reunions import Replique, Source
from ..extraction.enrichir import langue_de

TAILLE_MAX = 5_000_000
LIGNE_MAX = 100_000  # plus d'une heure de parole sans pause
_LIGNE = re.compile(r"^\*\*\[(\d{1,3}):(\d\d):(\d\d)\] (.{1,200}?) ?:\*\* (.+)$")
_TEMPS = re.compile(r"^((?:\d{1,3}:)?\d\d:\d\d[.,]\d{3}) --> ((?:\d{1,3}:)?\d\d:\d\d[.,]\d{3})")
_NOTE = re.compile(r"^- \*\*\[\d{1,3}:\d\d:\d\d\]\*\* (.+)$")
_MEETILY_TITRE = re.compile(r"^# Transcript of the Meeting: (\S+) - (.*)$")
# « [02:05] texte », ou l'heure du poste pour les réunions anciennes
_MEETILY_LIGNE = re.compile(r"^(?:\[(\d{1,4}):(\d\d)\]|(\d{1,2}:\d\d(?::\d\d)?(?: [AP]M)?|\d{4}-\d\d-\d\dT\S+)) (.+)$")
_MOIS = {
    m: i % 12 + 1
    for i, m in enumerate(
        (
            "janvier février mars avril mai juin juillet août septembre octobre novembre décembre "
            "january february march april may june july august september october november december"
        ).split()
    )
}


class _Chargeur(yaml.SafeLoader):
    """YAML sans alias : une « bombe » de références ne peut pas remplir la mémoire."""

    def compose_node(self, parent: Any, index: Any) -> Any:
        if self.check_event(yaml.AliasEvent):
            raise yaml.YAMLError("alias interdits")
        return super().compose_node(parent, index)


def en_tete_yaml(texte: str) -> tuple[dict[str, Any], str]:
    """Sépare le front matter du corps. Un en-tête illisible est ignoré, jamais bloquant."""
    m = re.match(r"\ufeff?---\r?\n(.{0,65536}?)\r?\n---\r?\n?", texte, re.S)
    if not m:
        return {}, texte
    try:
        meta = yaml.load(m[1], Loader=_Chargeur)  # noqa: S506 (dérivé de SafeLoader)
    except (yaml.YAMLError, ValueError, RecursionError):
        return {}, texte[m.end() :]
    return ({str(k): v for k, v in meta.items()} if isinstance(meta, dict) else {}), texte[m.end() :]


def _sans_lien(s: str) -> str:
    return re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", s).strip()


def date_longue(s: str) -> str | None:
    """« lundi 5 octobre 2026 », « Monday, October 5, 2026 », « 5 October 2026 »."""
    s = s[:100].lower()
    m = re.search(r"(\d{1,2})(?:er)? ([a-zà-ÿ]+),? (\d{4})", s)
    jour, mois, an = (m[1], m[2], m[3]) if m else ("", "", "")
    if not m and (m := re.search(r"([a-zà-ÿ]+) (\d{1,2}),? (\d{4})", s)):
        jour, mois, an = m[2], m[1], m[3]
    if mois not in _MOIS or not 1 <= int(jour) <= 31:
        return None
    return f"{an}-{_MOIS[mois]:02d}-{int(jour):02d}"


def empreinte(texte: str) -> str:
    return hashlib.sha256(texte.encode()).hexdigest()


def lire_note(texte: str, nom: str) -> Source:
    """Reconnaît le format et rend la réunion. Lève Invalide si aucune réplique n'est trouvée."""
    if len(texte) > TAILLE_MAX:
        raise Invalide("note_trop_grande")
    entier = texte.replace("\r\n", "\n")
    lowsper = any(_LIGNE.match(x) for x in entier.split("\n"))
    # Un fichier texte peut commencer par « --- » sans avoir d'en-tête : rien n'en est alors mis de côté
    meta, corps = (
        en_tete_yaml(entier) if lowsper or not nom.lower().endswith((".txt", ".vtt", ".srt")) else ({}, entier)
    )
    corps = corps if meta else entier
    lecteur: Callable[[dict[str, Any], str, str], Source] = (
        _meetily if _MEETILY_TITRE.match(corps.lstrip().split("\n", 1)[0]) else _lowsper
    )
    if nom.lower().endswith((".vtt", ".srt")):
        lecteur = _sous_titres
    elif nom.lower().endswith(".txt") and not lowsper:
        lecteur = _texte_simple
    if any(len(x) > LIGNE_MAX for x in corps.split("\n")):
        raise Invalide("note_illisible")
    s = lecteur(meta, corps, nom)
    if not s.repliques:
        raise Invalide("note_sans_replique")
    try:
        s.date = s.date and Jour.fromisoformat(s.date).isoformat()
    except ValueError:
        s.date = None  # 31 février : date inconnue plutôt que réunion refusée
    s.empreinte = empreinte(texte)
    s.langue = s.langue or langue_de(r.texte for r in s.repliques)
    return s


def _lowsper(meta: dict[str, Any], corps: str, nom: str) -> Source:
    repliques: list[Replique] = []
    notes: list[str] = []
    champs: dict[str, str] = {}
    titre = ""
    for ligne in corps.split("\n"):
        if m := _LIGNE.match(ligne):
            debut = int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3])
            # Intervenant écrit en lien [[Nom]] : seul le nom compte
            repliques.append(Replique(float(debut), _sans_lien(m[4]) or "?", m[5].strip()))
        elif m := _NOTE.match(ligne):
            notes.append(m[1].strip())
        elif not repliques and (m := re.match(r"^- \*\*(.{1,60}?)\*\* ?: (.*)$", ligne)):
            champs[m[1].strip().lower()] = m[2].strip()
        elif not titre and (m := re.match(r"^# (.+)$", ligne)):
            titre = re.sub(r"^(Transcript de réunion|Meeting transcript) ?:? ?", "", m[1]).strip()
    repliques = [
        replace(r, fin=max(suivante.debut, r.debut)) if suivante else r
        for r, suivante in zip_longest(repliques, repliques[1:])
    ]
    brut = nom.rsplit("/", 1)[-1].removesuffix(".md")
    date = str(meta.get("date") or "")[:10]
    if not re.fullmatch(r"\d{4}-\d\d-\d\d", date):
        jour = champs.get("date") or champs.get("enregistré le") or champs.get("recorded on") or ""
        m_nom = re.search(r"\d{4}-\d\d-\d\d", brut)
        date = date_longue(jour) or (m_nom[0] if m_nom else "")
    horaires = champs.get("horaires") or champs.get("time") or ""
    m_h = re.search(r"(\d{1,2})[:h](\d\d)( ?[ap]m)?", horaires, re.I) or re.search(r"_(\d\d)h(\d\d)", brut)
    heure = None
    if m_h:
        h = int(m_h[1])
        suffixe = (m_h[3] if m_h.lastindex and m_h.lastindex >= 3 else "") or ""
        if "p" in suffixe.lower() and h < 12:
            h += 12
        elif "a" in suffixe.lower() and h == 12:
            h = 0
        heure = f"{h:02d}:{m_h[2]}"
    langue = (champs.get("langue") or champs.get("language") or "").lower()
    noms = {"fr": ("français", "french"), "en": ("anglais", "english")}
    langues = [code for code, mots in noms.items() if any(m in langue for m in mots)]
    projet = meta.get("projet") or meta.get("project") or ""
    duree = meta.get("duree")
    return Source(
        genre="note",
        cle=f"note:{nom}",
        empreinte="",
        titre=titre or re.sub(r"^\d{4}-\d\d-\d\d[ _-]*", "", brut) or brut,
        repliques=repliques,
        date=date or None,
        heure=heure,
        projet=_sans_lien(str(projet)[:200]) if isinstance(projet, str) else "",
        langue=",".join(langues),
        duree=float(duree) * 60 if isinstance(duree, int | float) else None,
        notes="\n".join(notes),
    )


def _source(nom: str, repliques: list[Replique]) -> Source:
    brut = re.sub(r"\.(?:txt|vtt|srt)$", "", nom.rsplit("/", 1)[-1], flags=re.I)
    m = re.search(r"\d{4}-\d\d-\d\d", brut)
    titre = re.sub(r"^\d{4}-\d\d-\d\d[ _-]*", "", brut) or brut
    return Source("note", f"note:{nom}", "", titre, repliques, date=m[0] if m else None)


def _ajouter(repliques: list[Replique], debut: float, qui: str, texte: str, fin: float | None = None) -> None:
    """Deux passages de suite de la même voix n'en font qu'un, sans devenir illisible."""
    d = repliques[-1] if repliques else None
    if d and d.intervenant == qui and len(d.texte) < 600:
        repliques[-1] = replace(d, texte=f"{d.texte} {texte}", fin=fin)
    else:
        repliques.append(Replique(debut, qui, texte, fin))


def _blocs(corps: str, vtt: bool) -> Iterator[tuple[re.Match[str], str]]:
    """Chaque ligne d'heures ouvre un sous-titre. Une ligne vide ou absente ne fait perdre aucune parole."""
    lignes = [x.strip() for x in corps.split("\n")]
    heures = [(i, m) for i, x in enumerate(lignes) if (m := _TEMPS.match(x))]
    for (i, m), suivant in zip_longest(heures, heures[1:]):
        bloc = lignes[i + 1 : suivant[0] if suivant else len(lignes)]
        # Le numéro ou le nom du sous-titre suivant est sur la ligne juste avant ses heures
        if suivant and bloc and (bloc[-1].isdigit() or (vtt and len(bloc) > 1 and not bloc[-2])):
            bloc.pop()
        if vtt and "" in bloc:
            bloc = bloc[: bloc.index("")]  # après une ligne vide : une remarque NOTE ou un style, pas une parole
        yield m, " ".join(x for x in bloc if x)


def _sous_titres(meta: dict[str, Any], corps: str, nom: str) -> Source:
    """Sous-titres WebVTT ou SubRip : le format que rendent la plupart des outils de visioconférence."""
    repliques: list[Replique] = []
    for m, texte in _blocs(corps.replace("\ufeff", ""), nom.lower().endswith(".vtt")):
        debut, fin = _heure(m[1]), _heure(m[2])
        # Plusieurs voix dans un même bloc : morceaux = [avant, voix 1, texte 1, voix 2, texte 2…]
        morceaux = re.split(r"<v(?:\.[^ >]{0,80})?[ \t]([^<>]{1,80})>", texte)
        avant = _sans_balise(morceaux[0])
        passages = [_qui_dit(avant)] if avant else []
        passages += [(_sans_balise(v), _sans_balise(x)) for v, x in zip(morceaux[1::2], morceaux[2::2], strict=True)]
        for qui, dit in passages:
            if dit:
                _ajouter(repliques, debut, qui or "Participants", dit, fin)
    return _source(nom, repliques)


def _sans_balise(texte: str) -> str:
    """Mise en forme et heures <00:00:02.000> retirées, puis &amp; et &#39; relus."""
    return " ".join(html.unescape(re.sub(r"</?[a-z][^<>]{0,100}>|</?>|<[\d:.]{1,20}>", "", texte, flags=re.I)).split())


_HEURE_DE_LIGNE = re.compile(r"^[\[(]?(\d{1,2}(?::\d\d){1,2})(?:[.,]\d{1,3})?[\])]?(?: ?[-–:])?(?: (.*))?$")


def _texte_simple(meta: dict[str, Any], corps: str, nom: str) -> Source:
    """Une réplique par ligne : « 00:12 Nom : ce qui est dit », l'heure et le nom étant facultatifs."""
    lignes = [" ".join(x.split()) for x in corps.replace("\ufeff", "").split("\n") if x.strip()]
    heures = [_HEURE_DE_LIGNE.match(x) for x in lignes]
    # « 14:30, on se retrouve » : une heure isolée fait partie de la phrase
    datees = len([1 for m in heures if m]) * 2 >= max(len(lignes), 4)
    repliques: list[Replique] = []
    debut = 0.0
    for ligne, m in zip(lignes, heures, strict=True):
        if datees and m:
            debut, ligne = _heure(m[1]), m[2] or ""
        qui, dit = _qui_dit(ligne)
        if any(x.isalnum() for x in dit):
            repliques.append(Replique(debut, qui, dit))
    return _source(nom, repliques)


# Titres de rubrique : « Décision : on garde le vert » n'a pas été dit par une personne nommée Décision
_RUBRIQUES = frozenset(
    "absents action agenda annexe attendees attention bilan conclusion contexte context date decision example exemple"
    " important info information lieu next note objectif objet ordre participants point presents probleme problem"
    " prochaine prochaines ps question rappel remarque reponse answer reminder resultat resume risque risk sujet"
    " subject summary synthese todo topic warning".split()
)


def _qui_dit(texte: str) -> tuple[str, str]:
    m = re.match(
        r"^((?:[A-ZÀ-Ý][\w'’.-]{0,30}|\d{1,2})(?: (?:[A-ZÀ-Ý][\w'’.-]{0,30}|\d{1,2}|de|du)){0,3}) ?: (.+)$", texte
    )
    if m:
        mot = unicodedata.normalize("NFD", m[1].split()[0].lower())
        mot = "".join(x for x in mot if not unicodedata.combining(x))
        if mot not in _RUBRIQUES and mot.removesuffix("s") not in _RUBRIQUES:
            return m[1], m[2].strip()
    return "Participants", texte


def _heure(s: str) -> float:
    morceaux = [float(x) for x in s.replace(",", ".").split(":")]
    return sum(x * 60**i for i, x in enumerate(reversed(morceaux)))


def _meetily(meta: dict[str, Any], corps: str, nom: str) -> Source:
    """Export « Copy transcript » de Meetily (useCopyOperations.ts, version 0.5.1)."""
    lignes = corps.lstrip().split("\n")
    m = _MEETILY_TITRE.match(lignes[0])
    if not m:
        raise Invalide("note_inconnue")
    identifiant, titre = m[1], m[2].strip()
    repliques = []
    date = None
    for ligne in lignes[1:]:
        if ligne.startswith("## Date:"):
            date = _date_locale(ligne[8:].strip())
        elif t := _MEETILY_LIGNE.match(ligne):
            debut = int(t[1]) * 60 + int(t[2]) if t[1] else 0
            repliques.append(Replique(float(debut), "Participants", t[4].strip()))
    return Source("meetily", f"meetily:{identifiant}", "", titre or nom, repliques, date=date)


def _date_locale(s: str) -> str | None:
    """« 12/23/2026 » ou « 23/12/2026 » : acceptée seulement si une seule lecture est possible."""
    if m := re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", s):
        a, b, an = int(m[2]), int(m[3]), int(m[1])
        return f"{an}-{a:02d}-{b:02d}" if 1 <= a <= 12 and 1 <= b <= 31 else None
    if not (m := re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", s)):
        return None
    a, b, an = int(m[1]), int(m[2]), int(m[3])
    if a == b and a <= 12:
        return f"{an}-{a:02d}-{b:02d}"
    if a > 12 >= b >= 1 and a <= 31:
        return f"{an}-{b:02d}-{a:02d}"
    if b > 12 >= a >= 1 and b <= 31:
        return f"{an}-{a:02d}-{b:02d}"
    return None
