import os

import pytest
from aides import note

R = [("Camille", "On part sur la version deux, c'est décidé."), ("Noé", "Je m'en occupe vendredi, sans faute.")]


@pytest.fixture
def surveille(hub):
    a = hub.admin()
    eid = a("POST", "/espaces", 201, json={"nom": "Essai"})["id"]
    a("PUT", f"/espaces/{eid}/reglages", 204, json={"dossier_notes": "Equipe"})
    (hub.cfg.notes / "Equipe").mkdir()

    def passer():
        for p in hub.cfg.notes.rglob("*"):
            if not p.is_symlink():
                s = p.stat()
                os.utime(p, ns=(s.st_atime_ns, s.st_mtime_ns - 10**10))
        hub.travailleur.entretenir(hub.c)
        hub.travailler()
        return a("GET", f"/espaces/{eid}/reunions", 200)["reunions"]

    return hub, a, eid, hub.cfg.notes / "Equipe", passer


def test_note_modifiee_sans_doublon_et_sans_perdre_les_decisions(surveille):
    hub, a, eid, dossier, passer = surveille
    p = dossier / "2026-10-05 Point.md"
    p.write_text(note("Point", R))
    (reunion,) = passer()
    props = a("GET", f"/espaces/{eid}/propositions", 200)
    decision = next(x for x in props if x["type"] == "decision")
    a(
        "POST",
        f"/propositions/{decision['id']}/decision",
        200,
        json={"decision": "valider", "version": decision["version"]},
    )
    hub.travailler()
    assert len(passer()) == 1

    p.write_text(note("Point", [*R, ("Camille", "On garde aussi le fournisseur actuel, c'est décidé.")]))
    (encore,) = passer()
    assert encore["id"] == reunion["id"]
    assert a("GET", f"/propositions/{decision['id']}", 200)["etat"] == "executee"
    textes = [x["citation"] for x in a("GET", f"/espaces/{eid}/propositions", 200) if x["type"] == "decision"]
    assert textes == ["On garde aussi le fournisseur actuel, c'est décidé."]

    # Phrase retirée de la note : sa proposition jamais décidée disparaît, la décision prise reste
    p.write_text(note("Point", R[:1]))
    passer()
    types = [x["type"] for x in a("GET", f"/espaces/{eid}/propositions", 200)]
    assert "action" not in types and "decision" not in types
    assert a("GET", f"/propositions/{decision['id']}", 200)["etat"] == "executee"


def test_fichiers_ignores(surveille):
    hub, _, _, dossier, passer = surveille
    (dossier / "courses.md").write_text("# Courses\n- pain\n")
    (dossier / "binaire.md").write_bytes(b"\xff\xfe\x00")
    (dossier / ".cache.md").write_text(note("Cachée", R))
    (hub.cfg.notes / "Autre").mkdir()
    (hub.cfg.notes / "Autre/prive.md").write_text(note("Autre équipe", R))
    (dossier / "lien.md").symlink_to(hub.cfg.notes / "Autre/prive.md")
    (dossier / "bon.md").write_text(note("Bonne", R))
    assert [r["titre"] for r in passer()] == ["Bonne"]


def test_dossier_hors_racine_refuse(surveille):
    hub, a, eid, *_ = surveille
    autre = a("POST", "/espaces", 201, json={"nom": "Autre"})["id"]
    for mauvais in ("../x", ".ssh", "Equipe", "Equipe/Sous"):
        r = a("PUT", f"/espaces/{autre}/reglages", json={"dossier_notes": mauvais})
        assert r.status_code == 422, mauvais
