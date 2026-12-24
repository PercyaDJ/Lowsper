import time

import pytest
from aides import MOT
from argon2.exceptions import VerificationError

from lowsper_hub.acces import comptes
from lowsper_hub.acces.contexte import Invalide


def test_aucun_compte_par_defaut(hub):
    h = hub.navigateur()
    for mot in ("admin", "changeme", MOT):
        assert h.post("/api/connexion", json={"identifiant": "admin", "mot_de_passe": mot}).status_code == 422
    assert h.get("/api/sante").json()["initialise"] is False


def test_jeton_initial_a_usage_unique(hub):
    jeton = comptes.jeton_initial(hub.c)
    corps = {"jeton": jeton, "identifiant": "admin", "nom": "Admin", "mot_de_passe": MOT}
    h = hub.navigateur()
    assert h.post("/api/premier-admin", json={**corps, "jeton": "faux"}).status_code == 422
    assert h.post("/api/premier-admin", json=corps).status_code == 200
    assert h.post("/api/premier-admin", json={**corps, "identifiant": "autre"}).status_code == 422
    with pytest.raises(Invalide):
        comptes.jeton_initial(hub.c)


def test_jeton_expire(hub):
    jeton = comptes.jeton_initial(hub.c)
    hub.c.execute("UPDATE jetons_uniques SET expire_le=?", (time.time() - 1,))
    r = hub.navigateur().post(
        "/api/premier-admin", json={"jeton": jeton, "identifiant": "admin", "nom": "A", "mot_de_passe": MOT}
    )
    assert r.json()["erreur"] == "jeton_invalide"


def test_secrets_jamais_en_clair(hub):
    a = hub.admin()
    eid = a("POST", "/espaces", 201, json={"nom": "Essai"})["id"]
    jeton = a("POST", "/jetons", 201, json={"espace_id": eid, "nom": "n8n"})["jeton"]
    session = a.http.cookies.get("__Host-hub")
    vidage = "\n".join(hub.c.iterdump())
    assert MOT not in vidage and jeton not in vidage and session not in vidage
    assert "$argon2id$" in vidage


def test_mot_de_passe_faible(hub):
    jeton = comptes.jeton_initial(hub.c)
    for mot in ("court", "aaaaaaaaaaaaaaa"):
        r = hub.navigateur().post(
            "/api/premier-admin", json={"jeton": jeton, "identifiant": "admin", "nom": "A", "mot_de_passe": mot}
        )
        assert r.json()["erreur"] == "mot_de_passe_faible"


def test_cookie(hub):
    hub.admin()
    r = hub.navigateur().post("/api/connexion", json={"identifiant": "admin", "mot_de_passe": MOT})
    c = r.headers["set-cookie"].lower()
    assert c.startswith("__host-hub=")
    for x in ("httponly", "secure", "samesite=strict", "path=/"):
        assert x in c
    assert "domain" not in c


def test_limitation_des_essais(hub):
    hub.admin()
    h = hub.navigateur()
    codes = [
        h.post("/api/connexion", json={"identifiant": "admin", "mot_de_passe": f"faux {i}"}).status_code
        for i in range(6)
    ]
    assert codes == [422] * 5 + [429]
    assert h.post("/api/connexion", json={"identifiant": "ADMIN", "mot_de_passe": MOT}).status_code == 429
    # Même limite pour un compte qui n'existe pas : rien à apprendre
    codes = [h.post("/api/connexion", json={"identifiant": "nul", "mot_de_passe": "x"}).status_code for _ in range(6)]
    assert codes == [422] * 5 + [429]
    hub.c.execute("UPDATE tentatives SET quand=quand-1000")
    assert h.post("/api/connexion", json={"identifiant": "admin", "mot_de_passe": MOT}).status_code == 200


def test_csrf_et_origine(hub):
    a = hub.admin()
    corps = {"nom": "Essai"}
    assert a.http.post("/api/espaces", json=corps).status_code == 403
    assert a.http.post("/api/espaces", json=corps, headers={"X-CSRF": "faux"}).status_code == 403
    bon = {"X-CSRF": a.csrf}
    assert a.http.post("/api/espaces", json=corps, headers={**bon, "Origin": "https://evil.example"}).status_code == 403
    assert a.http.post("/api/espaces", json=corps, headers={**bon, "Origin": "https://hub.test"}).status_code == 201
    r = a.http.post("/api/connexion", json={"identifiant": "admin", "mot_de_passe": MOT}, headers={"Origin": "null"})
    assert r.status_code == 403


def test_sessions_revocables_et_expirees(hub):
    a, autre = hub.admin(), hub.connecter("admin")
    autre("POST", "/sessions/fermer", 200)
    assert a("GET", "/session").status_code == 401
    a = hub.connecter("admin")
    a("POST", "/deconnexion", 204)
    assert a("GET", "/session").status_code == 401
    a = hub.connecter("admin")
    hub.c.execute("UPDATE sessions SET vue_le=vue_le-7300")
    assert a("GET", "/session").status_code == 401


def test_compte_desactive_perd_tout(hub):
    a = hub.admin()
    eid = a("POST", "/espaces", 201, json={"nom": "Essai"})["id"]
    m = hub.personne(a, "membre", {eid: "membre"})
    jeton = m("POST", "/jetons", 201, json={"espace_id": eid, "nom": "x", "role": "membre"})["jeton"]
    porteur = {"Authorization": f"Bearer {jeton}"}
    assert hub.navigateur().get(f"/api/espaces/{eid}/reunions", headers=porteur).status_code == 200
    uid = m("GET", "/session", 200)["id"]
    a("PATCH", f"/utilisateurs/{uid}", 204, json={"actif": False, "admin": False})
    assert m("GET", "/session").status_code == 401
    assert hub.navigateur().get(f"/api/espaces/{eid}/reunions", headers=porteur).status_code == 401
    moi = a("GET", "/session", 200)["id"]
    assert a("PATCH", f"/utilisateurs/{moi}", json={"actif": False, "admin": True}).json()["erreur"] == "dernier_admin"


def test_limite_par_compte_toutes_adresses(hub):
    """Trente essais sur un compte, même en changeant d'adresse à chaque fois."""
    hub.admin()
    for i in range(comptes.ESSAIS_MAX_COMPTE):
        with pytest.raises(Invalide):
            comptes.connexion(hub.c, "admin", "mauvais", f"10.0.0.{i}")
    with pytest.raises(comptes.TropDEssais):
        comptes.connexion(hub.c, "admin", MOT, "10.0.1.1")


def test_compte_inexistant_meme_calcul(hub, monkeypatch):
    hub.admin()
    vus = []

    class Espion:
        def verify(self, empreinte, mot):
            vus.append(empreinte[:30])
            raise VerificationError

    monkeypatch.setattr(comptes, "_HACHEUR", Espion())
    for nom in ("admin", "personne"):
        with pytest.raises(Invalide):
            comptes.connexion(hub.c, nom, "mauvais")
    # Un calcul dans les deux cas, avec les mêmes paramètres Argon2
    assert len(vus) == 2 and vus[0] == vus[1]
