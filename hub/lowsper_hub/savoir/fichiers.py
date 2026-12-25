"""Fiches Markdown : lisibles sans le Hub, compatibles Obsidian, jamais écrasées si modifiées à la main.

Chaque fiche porte dans son en-tête l'empreinte de ce que le Hub a écrit. Si le fichier ne lui
correspond plus, une personne l'a modifié : le Hub propose alors sa version au lieu de l'écrire.
"""

import difflib
import hashlib
import json
import os
import re
import tempfile
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..acces.contexte import Invalide
from ..ingestion.notes import en_tete_yaml

TAILLE_MAX = 2_000_000
_RESERVES = re.compile(r"^(con|prn|aux|nul|com\d|lpt\d)$", re.I)
_EMPREINTE = re.compile(r'^empreinte: "([0-9a-f]{64})"\n', re.M)


def nom_de_fichier(titre: str, defaut: str = "sans titre") -> str:
    """Nom valide sous Windows, macOS, Linux et dans un lien Obsidian."""
    s = "".join(" " if unicodedata.category(c)[0] == "C" else c for c in unicodedata.normalize("NFC", titre))
    s = re.sub(r"[/\\:]", "-", s)
    s = re.sub(r'[<>"|?*#^\[\]«»]', "", s)
    s = " ".join(s.split())
    if len(s) > 80:
        s = s[:80].rsplit(" ", 1)[0] or s[:80]
    s = s.strip(" .,;-") or defaut
    return f"_{s}" if _RESERVES.match(s.split(".")[0]) else s


def lien(titre: str) -> str:
    return f"[[{nom_de_fichier(titre)}]]"


def texte_sur(s: str) -> str:
    """Texte venu d'une réunion, écrit dans une fiche : aucun HTML, lien ou image ne survit."""
    s = " ".join(s.split())
    s = s.replace("<", "‹").replace(">", "›")
    s = re.sub(r"\[(?=\[)", "[ ", s)
    s = re.sub(r"\]\s*\(", "] (", s).replace("![", "! [")
    s = re.sub(r"\bwww\.", "www .", s, flags=re.I).replace("\\\\", "\\ \\")
    s = re.sub(r"\b([a-z][a-z0-9+.-]{0,30})://", r"\1 : ", s, flags=re.I)
    return re.sub(r"\b(javascript|vbscript|data|file|mailto|tel|sms|obsidian):", r"\1 : ", s, flags=re.I)


def _yaml(v: Any) -> str:
    # Une chaîne JSON est une chaîne YAML valide : aucun piège de deux-points, dièse ou oui/non
    if isinstance(v, list):
        return "".join(f"\n  - {json.dumps(str(x), ensure_ascii=False)}" for x in v)
    if isinstance(v, bool | int | float):
        return f" {json.dumps(v)}"
    return f" {json.dumps(str(v), ensure_ascii=False)}"


def composer(meta: dict[str, Any], corps: str) -> str:
    """Fiche complète, avec son empreinte."""
    tete = "".join(f"{k}:{_yaml(v)}\n" for k, v in meta.items() if v not in (None, "", []) and k != "empreinte")
    sans = f"---\n{tete}---\n\n{corps.strip()}\n"
    h = hashlib.sha256(sans.encode()).hexdigest()
    return sans.replace("---\n", f'---\nempreinte: "{h}"\n', 1)


def modifie_a_la_main(texte: str) -> bool:
    m = _EMPREINTE.search(texte[:4096])
    if not m or not texte.startswith("---\n"):
        return True
    sans = texte[: m.start()] + texte[m.end() :]
    return hashlib.sha256(sans.encode()).hexdigest() != m[1]


@dataclass(frozen=True)
class Fiche:
    chemin: str
    meta: dict[str, Any]
    corps: str
    empreinte: str


class FichierModifie(Exception):
    """Le fichier a été modifié à la main depuis la dernière écriture du Hub."""

    def __init__(self, chemin: str, actuel: str) -> None:
        super().__init__(chemin)
        self.chemin = chemin
        self.actuel = actuel


class Coffre:
    """Le dossier de fiches d'un espace. Aucun chemin ne peut en sortir."""

    def __init__(self, savoir: Path, dossier: str) -> None:
        self.racine = (savoir / dossier).resolve()
        if savoir.resolve() not in self.racine.parents:
            raise Invalide("chemin_interdit")

    def _chemin(self, relatif: str) -> Path:
        p = self.racine / relatif
        if self.racine not in p.resolve().parents or p.is_symlink():
            raise Invalide("chemin_interdit")
        return p

    def lire_texte(self, relatif: str) -> str | None:
        p = self._chemin(relatif)
        if not p.is_file():
            return None
        if p.stat().st_size > TAILLE_MAX:
            raise Invalide("fiche_trop_grande")
        try:
            return p.read_text("utf-8")
        except UnicodeDecodeError:
            # Réenregistrée dans un autre codage : la réécrire détruirait ses accents
            raise Invalide("fiche_pas_utf8") from None

    def lire(self, relatif: str) -> Fiche | None:
        t = self.lire_texte(relatif)
        if t is None:
            return None
        meta, corps = en_tete_yaml(t)
        return Fiche(relatif, meta, corps.strip(), hashlib.sha256(t.encode()).hexdigest())

    def ecrire(self, relatif: str, contenu: str, attendu: str | None = None) -> None:
        """Écriture atomique. attendu : empreinte du fichier que la personne a accepté de remplacer."""
        p = self._chemin(relatif)
        actuel = self.lire_texte(relatif)
        if actuel is not None and actuel != contenu:
            accepte = attendu is not None and hashlib.sha256(actuel.encode()).hexdigest() == attendu
            if not accepte and (attendu is not None or modifie_a_la_main(actuel)):
                raise FichierModifie(relatif, actuel)
        p.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=".hub-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
                f.write(contenu)
                f.flush()
                os.fsync(f.fileno())
            Path(tmp).chmod(0o640)
            # Une retouche faite pendant l'écriture gagne : il ne reste que l'instant du remplacement
            if (maintenant := self.lire_texte(relatif)) != actuel:
                raise FichierModifie(relatif, maintenant or "")
            Path(tmp).replace(p)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    def fichiers(self) -> Iterator[tuple[str, bytes]]:
        """Fiches et brouillons, octet pour octet. Mêmes exclusions que la lecture."""
        for p in sorted(self.racine.rglob("*")) if self.racine.is_dir() else []:
            rel = p.relative_to(self.racine).as_posix()
            if p.suffix not in (".md", ".eml") or any(m.startswith(".") for m in rel.split("/")):
                continue
            try:
                self._chemin(rel)
                if p.is_file():
                    yield rel, p.read_bytes()
            except (Invalide, OSError):
                continue

    def effacer(self, relatif: str) -> None:
        p = self._chemin(relatif)
        if not p.name.endswith((".md", ".eml")):
            raise Invalide("chemin_interdit")
        p.unlink(missing_ok=True)

    def parcourir(self) -> Iterator[Fiche]:
        """Toutes les fiches lisibles. Les liens symboliques et les dossiers cachés sont ignorés."""
        if not self.racine.is_dir():
            return
        for p in sorted(self.racine.rglob("*.md")):
            rel = p.relative_to(self.racine).as_posix()
            if any(m.startswith(".") for m in rel.split("/")):
                continue
            try:
                f = self.lire(rel)
            except (Invalide, OSError):
                continue
            if f:
                yield f


def tout_lisible(coffre: Coffre) -> bool:
    """Aucune fiche illisible ou à l'en-tête cassé : ce qui manque à la lecture a donc vraiment disparu."""
    lues = {f.chemin: f for f in coffre.parcourir()}
    return all(
        chemin in lues and (lues[chemin].meta or not contenu.startswith(b"---"))
        for chemin, contenu in coffre.fichiers()
        if chemin.endswith(".md")
    )


def regler_entete(texte: str, champ: str, valeur: Any) -> str:
    """Remplace ou ajoute une seule ligne d'en-tête, sans toucher au reste du fichier."""
    ligne = f"{champ}:{_yaml(valeur)}"
    fin = texte.find("\n---", 4)
    if not texte.startswith("---\n") or fin < 0:
        raise Invalide("fiche_sans_statut")
    tete, n = re.subn(rf"^{champ}:.*$", lambda _: ligne, texte[:fin], count=1, flags=re.M)
    return (tete if n else f"{tete}\n{ligne}") + texte[fin:]


STATUTS = ("ouverte", "faite", "abandonnee")


def changer_statut(coffre: Coffre, chemin: str, statut: str) -> None:
    """Change une seule ligne de l'en-tête. Le reste, même corrigé à la main, est gardé tel quel."""
    texte = coffre.lire_texte(chemin)
    if texte is None or statut not in STATUTS:
        raise Invalide("fiche_absente")
    a_la_main = modifie_a_la_main(texte)
    nouveau, n = re.subn(r"^statut:.*$", f'statut: "{statut}"', texte, count=1, flags=re.M)
    if not n:
        raise Invalide("fiche_sans_statut")
    if not a_la_main:
        sans = _EMPREINTE.sub("", nouveau, count=1)
        h = hashlib.sha256(sans.encode()).hexdigest()
        nouveau = sans.replace("---\n", f'---\nempreinte: "{h}"\n', 1)
    coffre.ecrire(chemin, nouveau, hashlib.sha256(texte.encode()).hexdigest())


def differences(actuel: str, nouveau: str) -> str:
    return "\n".join(
        difflib.unified_diff(actuel.splitlines(), nouveau.splitlines(), "fichier actuel", "version du Hub", lineterm="")
    )[:50_000]
