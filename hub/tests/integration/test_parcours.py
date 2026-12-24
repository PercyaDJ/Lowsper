"""Le parcours complet, par l'API : une note entre, une personne décide, les fichiers sortent."""

from aides import envoyer, note

REPLIQUES = [
    ("Camille", "Bonjour à tous, on commence par le site."),
    ("Noé", "On part sur la version deux du site, c'est décidé."),
    ("Camille", "Noé, tu envoies le devis au client vendredi ?"),
    ("Noé", "Je m'en occupe vendredi, sans faute."),
    ("Camille", "Il y a un gros risque de retard sur les photos du catalogue."),
    ("Noé", "Le RGPD, c'est le règlement sur les données personnelles."),
    ("Camille", "Qui valide le budget de communication ? On n'a toujours pas la réponse."),
]


def test_parcours_complet(hub):
    a = hub.admin()
    eid = a("POST", "/espaces", 201, json={"nom": "Site web", "langue": "fr"})["id"]
    r = envoyer(a, eid, "2026-10-05 Point site.md", note("Point site", REPLIQUES, projet="Refonte").encode(), "note")
    assert r["issue"] == "en_cours"
    hub.travailler()
    reunion = a("GET", f"/espaces/{eid}/reunions", 200)["reunions"][0]
    assert (reunion["etat"], reunion["date"], reunion["projet"]) == ("prete", "2026-10-05", "Refonte")

    # Chaque élément porte une citation exacte
    ouvertes = a("GET", f"/espaces/{eid}/propositions", 200)
    types = {p["type"] for p in ouvertes}
    assert {"decision", "action", "risque", "question", "compte_rendu", "email", "fiche"} <= types
    textes = " ".join(t for _, t in REPLIQUES)
    for p in ouvertes:
        if p["citation"]:
            assert p["citation"] in textes
    assert not any(hub.cfg.savoir.rglob("*.md")), "rien n'est écrit avant une décision"

    # Décisions : un rejet motivé, une correction, le reste validé
    elements = [p for p in ouvertes if p["citation"]]
    rejetee = next(p for p in elements if p["type"] == "risque")
    corrigee = next(p for p in elements if p["type"] == "action")
    a(
        "POST",
        f"/propositions/{rejetee['id']}/decision",
        422,
        json={"decision": "rejeter", "version": rejetee["version"]},
    )
    a(
        "POST",
        f"/propositions/{rejetee['id']}/decision",
        200,
        json={"decision": "rejeter", "version": rejetee["version"], "motif": "faux"},
    )
    contenu = {
        **corrigee["contenu"],
        "texte": "Envoyer le devis au client",
        "responsable": "Noé",
        "echeance": "2026-10-09",
    }
    a(
        "POST",
        f"/propositions/{corrigee['id']}/decision",
        200,
        json={"decision": "modifier", "version": corrigee["version"], "contenu": contenu},
    )
    for p in elements:
        if p["id"] not in (rejetee["id"], corrigee["id"]):
            a("POST", f"/propositions/{p['id']}/decision", 200, json={"decision": "valider", "version": p["version"]})
    hub.travailler()

    # Le compte rendu suit : l'élément rejeté en sort, la correction y entre
    ouvertes = {p["type"]: p for p in a("GET", f"/espaces/{eid}/propositions", 200)}
    cr = ouvertes["compte_rendu"]["contenu"]["corps"]
    assert rejetee["citation"] not in cr
    assert "Envoyer le devis au client" in cr
    assert not any(o["code"] == "en_attente" for o in ouvertes["compte_rendu"]["objections"])
    courriel = ouvertes["email"]["id"]
    assert a("GET", f"/propositions/{courriel}/brouillon.eml").status_code == 404
    for p in a("GET", f"/espaces/{eid}/propositions", 200):
        a("POST", f"/propositions/{p['id']}/decision", 200, json={"decision": "valider", "version": p["version"]})
    hub.travailler()

    racine = hub.cfg.savoir / "site-web"
    fichiers = {p.relative_to(racine).as_posix() for p in racine.rglob("*.*")}
    assert "Actions/Envoyer le devis au client.md" in fichiers
    assert "Réunions/2026-10-05 Point site.md" in fichiers
    assert "Projets/Refonte.md" in fichiers
    assert "Personnes/Noé.md" in fichiers
    assert "Termes/RGPD.md" in fichiers
    eml = a("GET", f"/propositions/{courriel}/brouillon.eml", 200).text
    assert "X-Unsent: 1" in eml
    assert "\nTo:" not in eml

    # Suivi et exports
    action = next(x for x in a("GET", f"/espaces/{eid}/actions", 200) if x["echeance"])
    assert (action["responsable"], action["echeance"], action["statut"]) == ("Noé", "2026-10-09", "ouverte")
    assert "DTSTART;VALUE=DATE:20261009" in a("GET", f"/espaces/{eid}/echeances.ics", 200).text
    assert "Envoyer le devis au client" in a("GET", f"/espaces/{eid}/actions.csv", 200).text
    a("POST", f"/espaces/{eid}/statut", 204, json={"chemin": action["chemin"], "statut": "faite"})
    hub.travailler()
    assert 'statut: "faite"' in (racine / action["chemin"]).read_text()

    # Reporting, question, indicateurs
    a("POST", f"/espaces/{eid}/reporting", 202, json={"projet": "Refonte"})
    hub.travailler()
    rapport = next(p for p in a("GET", f"/espaces/{eid}/propositions", 200) if p["type"] == "reporting")
    lignes = [x for x in rapport["contenu"]["corps"].split("\n") if x.startswith("- ") or "Envoyer" in x]
    assert lignes
    assert all("[[2026-10-05 Point site]]" in x for x in lignes)
    q = a("POST", f"/espaces/{eid}/question", 200, json={"question": "Qui envoie le devis au client ?"})
    assert q["passages"]
    q = a("POST", f"/espaces/{eid}/question", 200, json={"question": "Quelle est la capitale de l'Australie ?"})
    assert q["passages"] == []
    i = a("GET", f"/espaces/{eid}/indicateurs", 200)
    assert i["par_type"]["risque"]["rejetee"] == 1
    assert i["motifs"] == {"faux": 1}
    assert a("GET", "/journal/verification", 200)["intact"]
