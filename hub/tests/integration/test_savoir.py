"""Savoir : fichiers retouchés à la main, base refaite depuis les fichiers, liens, sauvegarde."""

import io
import re
import tarfile
from argparse import Namespace

import pytest
from aides import Instance, config, envoyer, note

from lowsper_hub import commandes
from lowsper_hub.acces import base, comptes, sauvegarde

REPLIQUES = [
    ("Camille", "On part sur la version deux du site, c'est décidé."),
    ("Noé", "Je m'occupe du devis vendredi."),
    ("Camille", "Le RGPD, c'est le règlement sur les données personnelles."),
    ("Noé", "Il y a un gros risque de retard sur les photos du catalogue."),
    ("Camille", "Qui valide le budget ? On n'a pas la réponse."),
]


def tout_valider(a, hub, eid):
    for _ in range(6):
        for p in a("GET", f"/espaces/{eid}/propositions", 200):
            # Un document peut être refait par la validation précédente : 409, on relit
            if p["type"] != "conflit":
                a("POST", f"/propositions/{p['id']}/decision", json={"decision": "valider", "version": p["version"]})
        hub.travailler()


@pytest.fixture
def plein(hub):
    a = hub.admin()
    eid = a("POST", "/espaces", 201, json={"nom": "Site web", "langue": "fr"})["id"]
    for jour in ("2026-10-05", "2026-10-12"):
        envoyer(a, eid, f"{jour}.md", note("Point site", REPLIQUES, jour, "Refonte").encode(), "note")
    hub.travailler()
    tout_valider(a, hub, eid)
    return a, hub, eid, hub.cfg.savoir / "site-web"


def test_fiche_retouchee_jamais_ecrasee(plein):
    a, hub, eid, racine = plein
    fiche = racine / "Projets/Refonte.md"
    retouche = fiche.read_text() + "\nMa remarque à la main.\n"
    fiche.write_text(retouche)
    envoyer(a, eid, "3.md", note("Suite", REPLIQUES, "2026-10-19", "Refonte").encode(), "note")
    hub.travailler()
    tout_valider(a, hub, eid)
    assert fiche.read_text() == retouche
    conflit = next(p for p in a("GET", f"/espaces/{eid}/propositions", 200) if p["type"] == "conflit")
    assert conflit["contenu"]["chemin"] == "Projets/Refonte.md"
    assert "-Ma remarque à la main." in conflit["contenu"]["differences"]

    # Retouchée encore pendant que la personne lisait : sa décision ne vaut plus, rien n'est perdu
    fiche.write_text(retouche + "\nEncore une.\n")
    a(
        "POST",
        f"/propositions/{conflit['id']}/decision",
        200,
        json={"decision": "valider", "version": conflit["version"]},
    )
    hub.travailler()
    assert fiche.read_text().endswith("Encore une.\n")
    conflit = next(p for p in a("GET", f"/espaces/{eid}/propositions", 200) if p["type"] == "conflit")
    a(
        "POST",
        f"/propositions/{conflit['id']}/decision",
        200,
        json={"decision": "valider", "version": conflit["version"]},
    )
    hub.travailler()
    assert "Ma remarque" not in fiche.read_text()
    assert "2026-10-19 Suite" in fiche.read_text()


def test_liens_et_en_tetes(plein):
    """Chaque lien [[...]] mène à un fichier qui existe, chaque fiche a son en-tête : Obsidian s'y retrouve."""
    racine = plein[3]
    fiches = list(racine.rglob("*.md"))
    noms = {p.stem for p in fiches}
    assert len(fiches) > 10
    for p in fiches:
        texte = p.read_text()
        assert re.match(r"---\n(\w+: .*\n)*type: ", texte), p
        for cible in re.findall(r"\[\[([^\]|]+)", texte):
            assert cible.split("/")[-1] in noms, (p.name, cible)


def test_base_perdue_savoir_reconstruit(plein, tmp_path):
    a, hub, eid, _ = plein
    avant = {f["chemin"]: (f["type"], f["titre"]) for f in a("GET", f"/espaces/{eid}/fiches", 200)}
    actions = a("GET", f"/espaces/{eid}/actions", 200)
    trouve = a("GET", f"/espaces/{eid}/recherche", 200, params={"q": "retard photos"})
    hub.c.execute("DELETE FROM fiches")
    hub.c.commit()
    assert a("GET", f"/espaces/{eid}/fiches", 200) == []
    commandes.reconstruire(hub.cfg, Namespace())
    assert {f["chemin"]: (f["type"], f["titre"]) for f in a("GET", f"/espaces/{eid}/fiches", 200)} == avant
    assert a("GET", f"/espaces/{eid}/actions", 200) == actions
    apres = a("GET", f"/espaces/{eid}/recherche", 200, params={"q": "retard photos"})
    assert sorted(x["texte"] for x in apres) == sorted(x["texte"] for x in trouve)


def test_fichier_ajoute_ou_supprime_a_la_main(plein):
    a, hub, eid, racine = plein
    (racine / "Termes/Recette.md").write_text("# Recette\n\nEssai final avant livraison du catalogue.\n")
    (racine / "Projets/Refonte.md").unlink()
    hub.travailleur.entretenir(hub.c)
    chemins = {f["chemin"] for f in a("GET", f"/espaces/{eid}/fiches", 200)}
    assert "Termes/Recette.md" in chemins
    assert "Projets/Refonte.md" not in chemins
    assert a("GET", f"/espaces/{eid}/recherche", 200, params={"q": "Essai final"})


def test_sauvegarde_puis_restauration_sur_instance_vide(plein, tmp_path):
    a, hub, eid, racine = plein
    archive = io.BytesIO()
    sauvegarde.sauvegarder(hub.cfg, hub.c, archive)
    archive.seek(0)
    with tarfile.open(fileobj=archive) as t:
        assert {n.split("/")[0] for n in t.getnames()} == {"sauvegarde.json", "hub.db", "savoir"}

    neuf = config(tmp_path / "neuf")
    archive.seek(0)
    vide = base.connecter(neuf.base)  # comme dans les conteneurs : la base existe dès le premier démarrage
    base.migrer(vide)
    comptes.jeton_initial(vide)
    vide.close()
    assert sauvegarde.restaurer(neuf, archive, False) == ""
    c = base.connecter(neuf.base)
    # Aucune session ni aucun jeton de connexion dans une sauvegarde
    assert c.execute("SELECT count(*) FROM sessions").fetchone()[0] == 0
    c.close()
    relu = Instance(tmp_path / "neuf")
    b = relu.connecter("admin")
    assert b("GET", f"/espaces/{eid}/fiches", 200) == a("GET", f"/espaces/{eid}/fiches", 200)
    assert (
        b("GET", f"/espaces/{eid}/reunions", 200)["reunions"] == a("GET", f"/espaces/{eid}/reunions", 200)["reunions"]
    )
    contenu = lambda r: {p.relative_to(r): p.read_bytes() for p in r.rglob("*.*")}  # noqa: E731
    assert contenu(neuf.savoir / "site-web") == contenu(racine)

    # L'index de recherche, refait à la restauration, trouve la même chose
    assert b("GET", f"/espaces/{eid}/recherche?q=portail", 200) == a("GET", f"/espaces/{eid}/recherche?q=portail", 200)

    # Un Hub déjà rempli n'est jamais remplacé sans le demander, et l'ancien état est mis de côté
    archive.seek(0)
    with pytest.raises(SystemExit, match="--remplacer"):
        sauvegarde.restaurer(neuf, archive, False)
    archive.seek(0)
    marque = sauvegarde.restaurer(neuf, archive, True)
    assert (neuf.savoir / marque / "site-web").is_dir()
    assert list(neuf.donnees.glob(f"{marque}-*"))


@pytest.mark.parametrize("piege", ["../dehors.txt", "savoir/../../dehors.txt", "/dehors.txt"])
def test_archive_piegee_ou_abimee(plein, tmp_path, piege):
    hub = plein[1]
    neuf = config(tmp_path / "neuf")
    bonne = io.BytesIO()
    sauvegarde.sauvegarder(hub.cfg, hub.c, bonne)
    with pytest.raises((EOFError, tarfile.TarError, OSError, SystemExit)):
        sauvegarde.restaurer(neuf, io.BytesIO(bonne.getvalue()[:3000]), False)
    mauvaise = io.BytesIO()
    with tarfile.open(fileobj=mauvaise, mode="w:gz") as t:
        x = tarfile.TarInfo(piege)
        x.size = 3
        t.addfile(x, io.BytesIO(b"non"))
    mauvaise.seek(0)
    with pytest.raises((tarfile.TarError, SystemExit)):
        sauvegarde.restaurer(neuf, mauvaise, False)
    assert not neuf.base.exists()
    assert not list(tmp_path.rglob("dehors.txt"))


def test_restaurer_quand_la_base_est_plus_recente_que_le_programme(plein, tmp_path):
    """Retour arrière : la version suivante a changé la base, c'est justement ce qu'il faut remplacer."""
    _, hub, _, _ = plein
    archive = io.BytesIO()
    sauvegarde.sauvegarder(hub.cfg, hub.c, archive)
    hub.c.execute("PRAGMA user_version=9999")
    archive.seek(0)
    with pytest.raises(SystemExit, match="remplacer"):
        sauvegarde.restaurer(hub.cfg, archive, False)
    hub.c.close()
    archive.seek(0)
    sauvegarde.restaurer(hub.cfg, archive, True)
    c = base.connecter(hub.cfg.base)
    assert c.execute("PRAGMA user_version").fetchone()[0] == base.migrations()[-1][0]
