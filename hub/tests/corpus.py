"""Corpus fictifs du dépôt, lus sans les modifier."""

import json
from pathlib import Path
from typing import Any

RACINE = Path(__file__).parents[2]
DOSSIER = RACINE / "tools" / "test" / "corpus"


def lire(nom: str) -> Any:
    return json.loads((DOSSIER / nom).read_text("utf-8"))


def reunions(*noms: str) -> list[dict[str, Any]]:
    return [m for n in noms for m in lire(f"{n}.json")["meetings"]]


def repliques(reunion: dict[str, Any]) -> list[tuple[float, str, str]]:
    return [(float(i), ligne["who"], ligne["text"]) for i, ligne in enumerate(reunion["lines"])]
