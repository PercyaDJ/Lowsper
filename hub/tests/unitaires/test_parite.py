"""Les règles Python retiennent exactement les mêmes phrases que app/js/extract.js."""

import json
import random
import shutil
import subprocess
from pathlib import Path

import pytest
from corpus import DOSSIER, lire, repliques, reunions

from lowsper_hub.extraction import regles

NOMS = {"decision": "decision", "action": "action", "question": "question"}


def tous_les_corpus():
    jeux = []
    for m in reunions("compte-rendu", "compte-rendu-aveugle", "compte-rendu-aveugle-2"):
        jeux.append(repliques(m))
    for f in sorted(DOSSIER.glob("*.json")):
        d = lire(f.name)
        lignes = d.get("lines") if isinstance(d, dict) else d if f.name.endswith("truth.json") else None
        if isinstance(lignes, list) and lignes and isinstance(lignes[0], dict) and "ref" in lignes[0]:
            jeux.append(
                [
                    (float(x.get("start", i)), str(x.get("who", x.get("voice", "?"))), x["ref"])
                    for i, x in enumerate(lignes)
                ]
            )
    return jeux


def melanges(jeux, n=300):
    """Phrases recombinées, ponctuation et espaces inhabituels : cherche les écarts de portage."""
    alea = random.Random(7)
    textes = [t for j in jeux for _, _, t in j]
    bruit = ["  ", "\u00a0", "\u202f", "…", " ?", "!\u2009", " »", '"', "\n", "\ufeff", "’", "`", "É", "\u0085", "\x1f"]
    for _ in range(n):
        j, t = [], 0.0
        for _ in range(alea.randint(1, 12)):
            mots = alea.choice(textes).split(" ")
            for _ in range(alea.randint(0, 3)):
                mots.insert(alea.randint(0, len(mots)), alea.choice(bruit))
            j.append((t, alea.choice("ABC"), alea.choice([" ", "\u00a0"]).join(mots)))
            t += alea.choice([1, 5, 15, 25, 40])
        yield j


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js absent")
@pytest.mark.parametrize("langues", [[], ["fr"], ["fr", "en"]])
def test_parite(langues):
    jeux = tous_les_corpus()
    assert len(jeux) >= 25
    jeux += list(melanges(jeux))
    entree = [
        {"items": [{"start": d, "speaker": q, "text": t} for d, q, t in j], "langs": langues or None} for j in jeux
    ]
    r = subprocess.run(
        ["node", str(Path(__file__).with_name("parite.mjs"))],
        input=json.dumps(entree), capture_output=True, text=True, check=True,
    )  # fmt: skip
    total = 0
    for j, js in zip(jeux, json.loads(r.stdout), strict=True):
        assert [regles.phrases(t) for _, _, t in j] == js["phrases"]
        py = regles.extraire(j, langues)
        assert [(p.genre, p.debut, p.intervenant, p.texte) for p in py] == [
            (x["kind"], x["start"], x["speaker"], x["text"]) for x in js["extrait"]
        ]
        for p in py:
            assert p.texte in j[p.rang][2]
        total += len(py)
    assert total > 300
