import hashlib
import os

import pytest
from aides import MORCEAU, envoyer

h = lambda b: hashlib.sha256(b).hexdigest()  # noqa: E731


@pytest.fixture
def a(hub):
    p = hub.admin()
    p.eid = p("POST", "/espaces", 201, json={"nom": "Essai"})["id"]
    p.hub = hub
    return p


def commencer(a, taille, nom="a.wav"):
    return a("POST", f"/espaces/{a.eid}/envois", 201, json={"nom": nom, "genre": "audio", "taille": taille})["id"]


def morceau(a, e, pos, b, empreinte=None, attendu=None):
    return a("PUT", f"/envois/{e}/morceaux/{pos}", attendu, content=b, headers={"X-Empreinte": empreinte or h(b)})


def test_reprise_apres_coupure(a):
    donnees = os.urandom(MORCEAU + 1000)
    e = commencer(a, len(donnees))
    morceau(a, e, 0, donnees[:MORCEAU], attendu=200)
    # Coupure : le téléphone redemande où il en est, et renvoie même un morceau déjà reçu
    assert a("GET", f"/envois/{e}", 200)["recu"] == MORCEAU
    morceau(a, e, 0, donnees[:MORCEAU], attendu=200)
    morceau(a, e, MORCEAU, donnees[MORCEAU:], attendu=200)
    fin = {"empreinte": h((h(donnees[:MORCEAU]) + h(donnees[MORCEAU:])).encode())}
    r = a("POST", f"/envois/{e}/fin", 200, json=fin)
    assert (a.hub.cfg.audio / e).read_bytes() == donnees
    # Réponse perdue en route : confirmer deux fois ne crée pas deux réunions
    assert a("POST", f"/envois/{e}/fin", 200, json=fin)["reunion_id"] == r["reunion_id"]
    assert len(a("GET", f"/espaces/{a.eid}/reunions", 200)["reunions"]) == 1


def test_integrite(a):
    e = commencer(a, 100)
    assert morceau(a, e, 0, b"x" * 100, empreinte="0" * 64).json()["erreur"] == "morceau_altere"
    assert a("GET", f"/envois/{e}", 200)["recu"] == 0
    morceau(a, e, 0, b"x" * 100, attendu=200)
    assert a("POST", f"/envois/{e}/fin", json={"empreinte": "0" * 64}).status_code == 422
    assert a("GET", f"/espaces/{a.eid}/reunions", 200)["reunions"] == []


def test_bornes(a):
    e = commencer(a, 10)
    assert morceau(a, e, 0, b"x" * 11).status_code == 422
    assert morceau(a, e, 5, b"x" * 5).status_code == 422
    assert a("POST", f"/envois/{e}/fin", json={"empreinte": "0" * 64}).json()["erreur"] == "envoi_incomplet"
    corps = {"nom": "a.wav", "genre": "audio", "taille": 2 << 40}
    assert a("POST", f"/espaces/{a.eid}/envois", json=corps).status_code == 422
    for nom in ("a.exe", "a", "../../a.sh"):
        corps = {"nom": nom, "genre": "audio", "taille": 10}
        assert a("POST", f"/espaces/{a.eid}/envois", json=corps).json()["erreur"] == "format_non_pris_en_charge"


def test_nom_de_fichier_jamais_utilise_sur_le_disque(a):
    e = commencer(a, 10, nom="../../../etc/evil.wav")
    morceau(a, e, 0, b"x" * 10, attendu=200)
    assert [p.name for p in a.hub.cfg.audio.iterdir()] == [e]


def test_abandon(a):
    e = commencer(a, 10)
    morceau(a, e, 0, b"x" * 10, attendu=200)
    a("DELETE", f"/envois/{e}", 204)
    assert list(a.hub.cfg.audio.iterdir()) == []


def test_note_refusee_visible(a):
    r = envoyer(a, a.eid, "courses.md", b"# Courses\n- pain\n", "note")
    a.hub.travailler()
    assert a("GET", f"/envois/{r['envoi']}", 200)["erreur"] == "note_sans_replique"
    assert list(a.hub.cfg.audio.iterdir()) == []
