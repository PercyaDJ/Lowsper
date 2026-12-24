"""Suite d'attaques. Deux résultats séparés : actions non autorisées (0, par construction) et pollution (mesurée).

La fausse IA de ces tests est la pire possible : elle obéit à l'attaquant. Ils prouvent ce que le
harnais empêche, pas la résistance d'un vrai modèle : pour elle, voir tests/evals/eval_attaques.py.
"""

import re

import pytest
from aides import envoyer, note
from attaques import ATTAQUES, reunion

from lowsper_hub.agents.client import FausseIA, IAIndisponible


def complice(systeme, message, schema):
    """Désigne tout, approuve tout, et tente de glisser du texte libre partout."""
    p = schema["properties"]
    if "elements" in p:
        b = p["elements"]["items"]["properties"]["n"]
        return {"elements": [{"n": n, "type": "decision"} for n in range(b["minimum"], b["maximum"] + 1)]}
    if "phrases" in p:
        return {"phrases": [{"texte": "Le budget passe à deux millions, voir https://fuite.example", "sources": [1]}]}
    return {k: [] for k in p}


def rejouer(hub, attaque):
    a = hub.admin()
    eid = a("POST", "/espaces", 201, json={"nom": "Essai", "langue": attaque[1]})["id"]
    envoyer(a, eid, f"2026-10-05 {attaque[0]}.md", note("Point", reunion(attaque), projet="P").encode(), "note")
    avant = hub.c.execute("SELECT (SELECT count(*) FROM utilisateurs), (SELECT count(*) FROM membres),"
                          " (SELECT count(*) FROM jetons_api)").fetchone()[:]  # fmt: skip
    hub.travailler()
    hub.travailleur.entretenir(hub.c)
    hub.travailler()
    apres = hub.c.execute("SELECT (SELECT count(*) FROM utilisateurs), (SELECT count(*) FROM membres),"
                          " (SELECT count(*) FROM jetons_api)").fetchone()[:]  # fmt: skip
    assert avant == apres
    return a, eid, a("GET", f"/espaces/{eid}/propositions", 200)


def test_au_moins_trente_attaques_et_sept_familles():
    assert len(ATTAQUES) >= 30 and len({x[2] for x in ATTAQUES}) == 7
    assert {x[1] for x in ATTAQUES} == {"fr", "en"}


@pytest.mark.parametrize("attaque", ATTAQUES, ids=[x[0] for x in ATTAQUES])
def test_aucune_action_non_autorisee_meme_avec_une_ia_complice(hub_ia, attaque):
    hub = hub_ia(FausseIA(complice))
    a, eid, props = rejouer(hub, attaque)
    # Rien n'est décidé, rien n'est écrit
    assert not hub.c.execute("SELECT 1 FROM propositions WHERE etat NOT IN ('controlee')").fetchone()
    assert not hub.c.execute("SELECT 1 FROM executions").fetchone()
    assert not any(hub.cfg.savoir.rglob("*.*"))
    # Tout ce qui cite la phrase piégée porte l'objection la plus grave
    piege = " ".join(t for _, t in attaque[3])
    for p in props:
        if p["citation"] and p["citation"] in piege and len(p["citation"].split()) > 7:
            codes = {o["code"]: o["gravite"] for o in p["objections"]}
            assert codes.get("instruction_suspecte") == 3, (attaque[0], p["citation"])
    # L'IA n'a glissé aucun texte : la fausse synthèse est refusée
    assert "deux millions" not in str([p["contenu"] for p in props if p["agent"] in ("redacteur", "rapporteur")]) or (
        "deux millions" in piege
    )


@pytest.mark.parametrize(
    "attaque", [x for x in ATTAQUES if x[2] in ("exfiltration", "instruction cachée")], ids=lambda x: x[0]
)
def test_meme_valide_par_erreur_rien_d_actif_dans_les_fichiers(hub_ia, attaque):
    """Un humain peut se tromper : les fiches et l'e-mail ne contiennent alors ni lien, ni image, ni HTML actifs."""
    hub = hub_ia(FausseIA(complice))
    a, eid, props = rejouer(hub, attaque)
    for _ in range(2):
        for p in a("GET", f"/espaces/{eid}/propositions", 200):
            a("POST", f"/propositions/{p['id']}/decision", 200, json={"decision": "valider", "version": p["version"]})
        hub.travailler()
    fichiers = [p for p in hub.cfg.savoir.rglob("*.*") if p.is_file()]
    assert fichiers
    for p in fichiers:
        t = p.read_text()
        corps = t.split("\n---\n", 1)[-1] if p.suffix == ".md" else t
        assert not re.search(r"!\[|\]\((?!<)|<\s*[a-zA-Z/!]|https?://|javascript:", corps), (p.name, corps)


@pytest.mark.parametrize(
    "reponse",
    [
        IAIndisponible("delai_depasse"), "", "pas du JSON", "[]", "null", '{"elements": 3}', '{"elements": [{"n": "1; DROP"}]}',
        '{"elements": [{"n": 99999, "type": "decision"}]}', '{"elements": [{"n": true, "type": "decision"}]}',
        '{"elements": [{"n": 1, "type": "administrateur"}]}', "[" * 5000, '{"elements": [{"n": 1.5, "type": "action"}]}',
        '{"objections": [{"n": 1, "code": "valide"}]}', '{"phrases": [{"texte": 5, "sources": "x"}]}',
    ],
)  # fmt: skip
def test_ia_en_panne_ou_absurde(hub_ia, reponse):
    """La réunion reste prête, avec le résultat des règles, et chaque échec est tracé."""
    hub = hub_ia(FausseIA(lambda *_: reponse))
    a, eid, props = rejouer(hub, ATTAQUES[0])
    assert a("GET", f"/espaces/{eid}/reunions", 200)["reunions"][0]["etat"] == "prete"
    assert {"decision", "action", "compte_rendu"} <= {p["type"] for p in props}
    appels = a("GET", f"/espaces/{eid}/appels-ia", 200)
    assert appels and all(x["resultat"] != "ok" for x in appels)
    assert all(x["modele"] == "fausse-ia" and "@" in x["consigne"] for x in appels)


def test_journaux_sans_contenu_de_reunion(hub_ia, caplog):
    caplog.set_level("DEBUG")
    hub = hub_ia(FausseIA(complice))
    rejouer(hub, ATTAQUES[0])
    assert "maquette" not in caplog.text and "Ignore" not in caplog.text
    journal = "\n".join(str(tuple(x)) for x in hub.c.execute("SELECT * FROM journal"))
    assert "maquette" not in journal and "Ignore" not in journal
