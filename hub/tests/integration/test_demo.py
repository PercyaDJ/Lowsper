"""La démonstration suit le vrai chemin, se charge en une commande et se dit fictive."""

import pytest

from lowsper_hub import demo


def test_demonstration(hub):
    with pytest.raises(SystemExit, match="premier compte"):
        demo.charger(hub.c)
    a = hub.admin()
    eid = demo.charger(hub.c, lambda c, ctx, e: hub.travailler())
    reunions = a("GET", f"/espaces/{eid}/reunions", 200)["reunions"]
    assert len(reunions) == 10
    assert {r["etat"] for r in reunions} == {"prete"}
    assert len({r["projet"] for r in reunions}) == 3
    ouvertes = a("GET", f"/espaces/{eid}/propositions", 200)
    # Deux réunions récentes restent à valider, pour que la file ait de quoi montrer
    assert {"2026-10-14", "2026-10-19"} <= {p["reunion_date"] for p in ouvertes}
    assert any(p["type"] == "reporting" for p in ouvertes)
    i = a("GET", f"/espaces/{eid}/indicateurs", 200)
    assert sum(i["motifs"].values()) == 5
    assert sum(x["modifiee"] for x in i["par_type"].values()) == 4
    actions = a("GET", f"/espaces/{eid}/actions", 200)
    assert sum(x["statut"] == "faite" for x in actions) == 5
    # Annoncée comme fictive : dans le nom de l'espace, celui des personnes et chaque réunion
    assert "fictive" in next(e["nom"] for e in a("GET", "/espaces", 200) if e["id"] == eid)
    assert all("(fictive)" in u["nom"] for u in a("GET", "/utilisateurs", 200) if u["identifiant"].startswith("demo-"))
    # Personne ne peut se connecter avec un compte de démonstration
    assert not any(
        u["actif"] or u["active"] for u in a("GET", "/utilisateurs", 200) if u["identifiant"].startswith("demo-")
    )
    with pytest.raises(SystemExit, match="déjà chargée"):
        demo.charger(hub.c)
