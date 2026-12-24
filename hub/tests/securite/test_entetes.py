import re

from lowsper_hub.api.application import ENTETES


def test_entetes_sur_toute_reponse(hub):
    h = hub.navigateur()
    for chemin in ("/api/sante", "/api/inconnu", "/", "/api/session", "/nimporte"):
        r = h.get(chemin)
        for k, v in ENTETES.items():
            assert r.headers[k] == v, chemin


def test_csp_stricte():
    csp = ENTETES["Content-Security-Policy"]
    assert "unsafe" not in csp and "*" not in csp and "http" not in csp
    assert csp.startswith("default-src 'none'")


def test_requete_trop_grande(hub):
    r = hub.navigateur().post("/api/connexion", content=b"x" * (5 * 1024 * 1024))
    assert r.status_code == 413


def test_erreur_ne_repete_pas_la_valeur(hub):
    r = hub.navigateur().post("/api/connexion", json={"identifiant": ["secret-1"], "mot_de_passe": 3})
    assert r.status_code == 422 and "secret-1" not in r.text


def test_openapi_publie_sans_page_distante(hub):
    h = hub.navigateur()
    d = h.get("/api/openapi.json").json()
    assert len(d["paths"]) > 30
    assert h.get("/docs").status_code == 404
    assert not re.search(r"https?://cdn", h.get("/api/openapi.json").text)
