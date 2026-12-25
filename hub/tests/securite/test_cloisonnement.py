"""Un membre de l'espace A n'obtient rien de l'espace B : API, recherche, IA, exports, messages d'erreur."""

import json
import re
import secrets
import sqlite3
from pathlib import Path

import pytest
from aides import envoyer, note

from lowsper_hub.agents.client import FausseIA
from lowsper_hub.api.routes import routeur

SECRET = "Zanzibarium"
CODE = Path(__file__).parents[2] / "lowsper_hub"


def repondre_tout(systeme, message, schema):
    if "passages" in schema["properties"]:
        return {"passages": [1]}
    return {k: [] for k in schema["properties"]}


@pytest.fixture
def deux(hub_ia):
    hub = hub_ia(FausseIA(repondre_tout))
    a = hub.admin()
    ea, eb = (a("POST", "/espaces", 201, json={"nom": n})["id"] for n in ("Alpha", "Beta"))
    alice, bruno = hub.personne(a, "alice", {ea: "membre"}), hub.personne(a, "bruno", {eb: "membre"})
    repliques = [
        ("Bruno", f"On part sur le nom {SECRET} pour le produit, c'est décidé."),
        ("Zoé", f"Bruno, tu envoies le dossier {SECRET} vendredi ?"),
        ("Bruno", "Je m'en occupe vendredi."),
    ]
    envoyer(bruno, eb, "2026-10-05 x.md", note(f"Projet {SECRET}", repliques, projet=SECRET).encode(), "note")
    hub.travailler()
    for p in bruno("GET", f"/espaces/{eb}/propositions", 200):
        bruno("POST", f"/propositions/{p['id']}/decision", 200, json={"decision": "valider", "version": p["version"]})
    hub.travailler()
    return hub, a, alice, bruno, ea, eb


def objets(hub):
    un = lambda t: hub.c.execute(f"SELECT id FROM {t} LIMIT 1").fetchone()[0]  # noqa: E731, S608
    return {"rid": un("reunions"), "pid": un("propositions")}


def test_aucune_route_ne_livre_rien(deux):
    """Toutes les routes qui portent un identifiant, avec les vrais identifiants de l'autre espace."""
    hub, _, alice, bruno, ea, eb = deux
    ids = objets(hub)
    envoi = bruno("POST", f"/espaces/{eb}/envois", 201, json={"nom": "a.wav", "genre": "audio", "taille": 10})["id"]
    jeton = bruno("POST", "/jetons", 201, json={"espace_id": eb, "nom": "x"})["id"]
    chemin_fiche = bruno("GET", f"/espaces/{eb}/fiches", 200)[0]["chemin"]
    corps = {
        "reglages": {"vocabulaire": "", "dossier_notes": ""},
        "membres/{uid}": {"role": "membre"},
        "envois": {"nom": "a.wav", "genre": "audio", "taille": 10},
        "fin": {"empreinte": "0" * 64},
        "/reunions/{rid}": {"titre": "x", "date": None, "projet": ""},
        "intervenants": {"cle": "Bruno", "nom": "x"},
        "decision": {"decision": "valider"},
        "question": {"question": f"Où en est {SECRET} ?"},
        "statut": {"chemin": chemin_fiche, "statut": "faite"},
        "reporting": {"projet": SECRET},
        "relecture": {"decisions": [{"id": ids["pid"], "decision": "valider", "version": "x"}]},
        "elements": {"rang": 0, "texte": "Je m'en occupe vendredi.", "type": "action"},
        "repliques/{rang}": {"texte": "autre", "lu": "x"},
        "/fiche": {"chemin": chemin_fiche, "titre": "autre"},
        "remplacer": {"ancienne": chemin_fiche, "nouvelle": None},
        "ecarter": {"cle": "0" * 32},
    }
    moi = alice("GET", "/session", 200)["id"]
    essayees = 0
    for r in routeur.routes:
        if not re.search(r"\{(eid|rid|pid|envoi|jid)\}", r.path):
            continue
        # Autre espace, puis identifiant inconnu : la réponse doit être la même
        reponses = []
        for vrai in (True, False):
            ref = lambda x, vrai=vrai: x if vrai else secrets.token_hex(8)  # noqa: E731
            chemin = r.path.format(
                eid=ref(eb), rid=ref(ids["rid"]), pid=ref(ids["pid"]), envoi=ref(envoi), jid=ref(jeton),
                uid=moi, position=0, rang=0,
            )  # fmt: skip
            cle = next((k for k in sorted(corps, key=len, reverse=True) if r.path.endswith(k)), None)
            for m in r.methods - {"HEAD"}:
                k = {"json": corps[cle]} if cle and m != "GET" else {}
                if "morceaux" in r.path:
                    k = {"content": b"x", "headers": {"X-Empreinte": "0" * 64}}
                params = {"chemin": chemin_fiche, "q": SECRET}
                rep = alice(m, chemin.removeprefix("/api"), params=params, **k)
                assert getattr(rep, "status_code", 200) == 404, (m, r.path, rep)
                assert SECRET not in rep.text and "Bruno" not in rep.text
                reponses.append(rep.text)
                essayees += 1
        assert reponses[0] == reponses[1], f"{r.path} distingue un objet caché d'un objet absent"
    assert essayees >= 50
    hub.travailler()
    assert bruno("GET", f"/reunions/{ids['rid']}", 200)["titre"] == f"Projet {SECRET}"


def test_listes_recherche_et_question(deux):
    hub, _, alice, bruno, ea, eb = deux
    vus = [
        alice("GET", "/espaces", 200), alice("GET", f"/espaces/{ea}/reunions", 200),
        alice("GET", f"/espaces/{ea}/propositions?etat=controlee,executee,validee", 200),
        alice("GET", f"/espaces/{ea}/fiches", 200), alice("GET", f"/espaces/{ea}/actions", 200),
        alice("GET", f"/espaces/{ea}/recherche", 200, params={"q": SECRET}),
        alice("GET", "/jetons", 200),
        alice("GET", f"/espaces/{ea}/actions.csv", 200).text, alice("GET", f"/espaces/{ea}/echeances.ics", 200).text,
    ]  # fmt: skip
    assert SECRET not in json.dumps(vus, ensure_ascii=False) and "Beta" not in json.dumps(vus)
    assert bruno("GET", f"/espaces/{eb}/recherche", 200, params={"q": SECRET})

    # Le filtrage a lieu avant la recherche : l'IA ne reçoit rien de l'autre espace
    ia = hub.app.state.client
    ia.appels.clear()
    r = alice("POST", f"/espaces/{ea}/question", 200, json={"question": f"Quel est le nom {SECRET} du produit ?"})
    assert r["passages"] == []
    assert not any("On part sur le nom" in m for _, m in ia.appels)


@pytest.mark.parametrize("q", ['" OR "', "NEAR(a b)", "titre:x", "a* OR b*", "'; DROP TABLE reunions; --", "((("])
def test_recherche_sans_injection(deux, q):
    hub, _, alice, bruno, ea, eb = deux
    assert alice("GET", f"/espaces/{ea}/recherche", 200, params={"q": q}) == []
    assert hub.c.execute("SELECT count(*) FROM reunions").fetchone()[0] == 1


def test_administrateur_ne_lit_pas_un_espace_dont_il_n_est_pas_membre(hub):
    """L'administrateur gère les droits ; il doit s'ajouter, ce que le journal montre, pour lire."""
    a = hub.admin()
    eid = a("POST", "/espaces", 201, json={"nom": "Privé"})["id"]
    m = hub.personne(a, "marin", {eid: "administrateur"})
    moi = a("GET", "/session", 200)["id"]
    a("PUT", f"/espaces/{eid}/membres/{moi}", 204, json={"role": None})
    assert a("GET", f"/espaces/{eid}/reunions").status_code == 404
    assert m("GET", f"/espaces/{eid}/reunions", 200)["reunions"] == []
    a("PUT", f"/espaces/{eid}/membres/{moi}", 204, json={"role": "lecteur"})
    assert any(x["action"] == "droit_regle" for x in a("GET", "/journal", 200))


def test_lecteur_ne_modifie_rien(deux):
    hub, a, *_, eb = deux
    lecteur = hub.personne(a, "lea", {eb: "lecteur"})
    ids = objets(hub)
    assert lecteur("GET", f"/reunions/{ids['rid']}", 200)
    for m, chemin, corps in (
        ("POST", f"/espaces/{eb}/envois", {"nom": "a.wav", "genre": "audio", "taille": 10}),
        ("POST", f"/propositions/{ids['pid']}/decision", {"decision": "valider"}),
        ("PATCH", f"/reunions/{ids['rid']}", {"titre": "x", "date": None, "projet": ""}),
        ("PUT", f"/reunions/{ids['rid']}/intervenants", {"cle": "Bruno", "nom": "x"}),
        ("POST", f"/reunions/{ids['rid']}/relancer", None),
        ("DELETE", f"/reunions/{ids['rid']}", None),
        ("POST", f"/espaces/{eb}/reporting", {"projet": SECRET}),
        ("POST", f"/espaces/{eb}/statut", {"chemin": "Actions/x.md", "statut": "faite"}),
        ("POST", f"/reunions/{ids['rid']}/elements", {"rang": 0, "texte": "x", "type": "action"}),
        ("POST", f"/reunions/{ids['rid']}/ia", None),
        ("PUT", f"/reunions/{ids['rid']}/repliques/0", {"texte": "x", "lu": "x"}),
        ("PATCH", f"/espaces/{eb}/fiche", {"chemin": "Actions/x.md", "titre": "x"}),
        ("DELETE", f"/espaces/{eb}/fiche?chemin=x", None),
        ("POST", f"/espaces/{eb}/memoire/ecarter", {"cle": "0" * 32}),
        ("POST", f"/espaces/{eb}/memoire/remplacer", {"ancienne": "a", "nouvelle": None}),
        ("PUT", f"/espaces/{eb}/reglages", {"vocabulaire": "x", "dossier_notes": ""}),
        ("POST", "/espaces", {"nom": "x"}),
        ("POST", "/utilisateurs", {"identifiant": "xx", "nom": "x"}),
    ):
        assert lecteur(m, chemin, json=corps).status_code == 403, chemin


def test_jeton_limite_a_un_espace_et_sans_decision(deux):
    hub, a, alice, bruno, ea, eb = deux
    j = bruno("POST", "/jetons", 201, json={"espace_id": eb, "nom": "automate", "role": "membre"})
    h = hub.navigateur()
    h.headers["Authorization"] = f"Bearer {j['jeton']}"
    assert h.get(f"/api/espaces/{eb}/reunions").status_code == 200
    assert h.get(f"/api/espaces/{ea}/reunions").status_code == 404
    pid = objets(hub)["pid"]
    assert h.post(f"/api/propositions/{pid}/decision", json={"decision": "valider"}).status_code == 403
    rid = objets(hub)["rid"]
    d = {"decisions": [{"id": pid, "decision": "valider", "version": "x"}]}
    assert h.post(f"/api/reunions/{rid}/relecture", json=d).status_code == 403
    assert h.post(f"/api/reunions/{rid}/elements", json={"rang": 0, "texte": "x", "type": "action"}).status_code == 403
    assert h.post("/api/jetons", json={"espace_id": eb, "nom": "y"}).status_code == 403
    assert h.get("/api/journal").status_code == 403
    bruno("DELETE", f"/jetons/{j['id']}", 204)
    assert h.get(f"/api/espaces/{eb}/reunions").status_code == 401


def test_jeton_ne_depasse_pas_son_createur(deux):
    hub, a, alice, bruno, ea, eb = deux
    lecteur = hub.personne(a, "lea", {eb: "lecteur"})
    assert lecteur("POST", "/jetons", json={"espace_id": eb, "nom": "x", "role": "membre"}).status_code == 403
    j = bruno("POST", "/jetons", 201, json={"espace_id": eb, "nom": "x", "role": "membre"})["jeton"]
    a("PUT", f"/espaces/{eb}/membres/{bruno('GET', '/session', 200)['id']}", 204, json={"role": None})
    h = hub.navigateur()
    assert h.get(f"/api/espaces/{eb}/reunions", headers={"Authorization": f"Bearer {j}"}).status_code in (401, 404)


def test_sql_dans_la_couche_d_acces_seulement():
    """Règle 8 : une seule couche d'accès. Exceptions : le journal, et la lecture d'une base étrangère."""
    fautifs = []
    for p in CODE.rglob("*.py"):
        rel = p.relative_to(CODE).as_posix()
        if rel.startswith(("acces/", "journal/")) or rel == "ingestion/meetily.py":
            continue
        for i, ligne in enumerate(p.read_text().splitlines(), 1):
            if re.search(r"\.execute(?:many|script)?\(", ligne) and 'execute("ROLLBACK")' not in ligne:
                fautifs.append(f"{rel}:{i}")
    assert [f for f in fautifs if not f.startswith("commandes.py")] == []


def test_execution_impossible_sans_validation(deux):
    """Verrou dans la base elle-même, sous le code : même un programme fautif ne peut pas passer outre."""
    hub, _, _, bruno, _, eb = deux
    repliques = [("Bruno", "On garde le fournisseur actuel, c'est décidé.")]
    envoyer(bruno, eb, "2026-10-06 y.md", note("Suite", repliques, date="2026-10-06").encode(), "note")
    hub.travailler()
    pid = hub.c.execute("SELECT id FROM propositions WHERE etat='controlee' LIMIT 1").fetchone()[0]
    with pytest.raises(sqlite3.IntegrityError, match="sans validation"):
        hub.c.execute("UPDATE propositions SET etat='executee' WHERE id=?", (pid,))
    with pytest.raises(sqlite3.IntegrityError, match="sans validation"):
        hub.c.execute(
            "INSERT INTO executions (proposition_id, sortie, chemin, quand) VALUES (?, 'x', 'x', 'x')", (pid,)
        )
