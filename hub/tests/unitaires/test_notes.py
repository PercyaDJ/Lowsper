import json
import subprocess
from pathlib import Path

import pytest

from lowsper_hub.acces.contexte import Invalide
from lowsper_hub.ingestion.notes import en_tete_yaml, lire_note

ICI = Path(__file__).parent


@pytest.fixture(scope="module")
def vraies():
    r = subprocess.run(
        ["node", ICI / "notes.mjs"],
        capture_output=True,
        check=True,
        env={"TZ": "UTC", "PATH": "/usr/local/bin:/usr/bin:/bin:/opt/node22/bin"},
    )
    return json.loads(r.stdout)


def test_notes_ecrites_par_lowsper(vraies):
    """Les six formats réels : classique, modèle et liens, en français et en anglais."""
    assert len(vraies) == 6
    for n in vraies:
        s = lire_note(n["content"], n["name"])
        assert s.titre == "Revue « budget » : T3", n["format"]
        assert (s.date, s.heure) == ("2026-10-05", "17:00")
        assert [(r.debut, r.texte) for r in s.repliques] == [
            (1.0, "On part sur la version deux."), (5.0, "Bonjour."), (15.0, "Le budget : il tient, **promis**."),
        ]  # fmt: skip
        assert s.repliques[2].intervenant == "Claire Finance"
        assert s.repliques[0].intervenant == {"fr": "Vous", "en": "You"}[n["langue"]]
        assert s.langue == n["langue"]


def test_compte_rendu_de_la_note_non_compte_deux_fois(vraies):
    for n in vraies:
        assert sum("version deux" in r.texte for r in lire_note(n["content"], n["name"]).repliques) == 1


def test_en_tete_hostile():
    bombe = "---\na: &a [x,x]\nb: [*a,*a]\n---\ncorps"
    assert en_tete_yaml(bombe) == ({}, "corps")
    assert en_tete_yaml("---\n!!python/object/apply:os.system ['id']\n---\ncorps") == ({}, "corps")
    assert en_tete_yaml("---\n: : :\n  - [\n---\ncorps")[1] == "corps"


def test_note_sans_replique():
    with pytest.raises(Invalide) as e:
        lire_note("# Liste de courses\n\n- pain\n", "courses.md")
    assert e.value.code == "note_sans_replique"


def test_export_markdown_meetily():
    texte = (
        "# Transcript of the Meeting: meeting-abc123 - Point produit\n\n## Date: 23/12/2026\n\n"
        "[00:05] Bonjour. \n[02:10] On garde la date. \n"
    )
    s = lire_note(texte, "export.md")
    assert (s.genre, s.cle, s.titre, s.date) == ("meetily", "meetily:meeting-abc123", "Point produit", "2026-12-23")
    assert [r.debut for r in s.repliques] == [5.0, 130.0]
    # 05/06/2026 peut être le 5 juin ou le 6 mai : aucune date inventée
    assert lire_note(texte.replace("23/12/2026", "05/06/2026"), "x.md").date is None
