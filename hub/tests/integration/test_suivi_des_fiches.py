"""Fiches renommées, retouchées, partagées : ce que le Hub efface, réécrit et annonce reste vrai."""

import pytest
from test_relecture import DEVIS, b, corriger, fiches, lire, tout_valider  # noqa: F401 (b : fixture)
from test_validation import Banc

from lowsper_hub.ingestion.notes import lire_note


def fiche(b, genre):  # noqa: F811
    return fiches(b, genre)[0]


def synchroniser(b):  # noqa: F811
    b.hub.travailleur._synchroniser(b.hub.c, b.e)


@pytest.fixture
def renommee(b):  # noqa: F811
    tout_valider(b)
    ancien = b.fichiers("Décisions/*.md")[0]
    ancien.rename(ancien.with_name("Façade.md"))
    return b


@pytest.mark.parametrize("vue", [True, False], ids=["index à jour", "index en retard"])
def test_retirer_une_fiche_renommee(renommee, vue):
    b = renommee  # noqa: F811
    if vue:
        synchroniser(b)
    b.a("DELETE", f"/espaces/{b.e}/fiche", 204, params={"chemin": fiche(b, "decision")["chemin"]})
    b.hub.travailler()
    assert not b.fichiers("Décisions/*.md")
    assert next(p for p in lire(b)["propositions"] if p["type"] == "decision")["etat"] == "rejetee"
    assert "peinture verte" not in b.props("compte_rendu")[0]["contenu"]["corps"]


def test_fiche_renommee_suit_les_corrections_et_la_suppression(renommee):
    b = renommee  # noqa: F811
    synchroniser(b)
    corriger(b, 1, "On part sur la peinture bleue de la façade, c'est décidé.")
    b.hub.travailler()
    assert "peinture bleue" in b.fichiers("Décisions/Façade.md")[0].read_text()
    assert "Décisions/Façade.md" in b.a("GET", f"/reunions/{b.r}/fichiers", 200)
    b.a("DELETE", f"/reunions/{b.r}", 204, params={"fiches": True})
    b.hub.travailler()
    assert not b.fichiers("Décisions/*.md")


def test_une_copie_de_la_fiche_garde_l_element(b):  # noqa: F811
    tout_valider(b)
    f = b.fichiers("Décisions/*.md")[0]
    f.with_name("Copie.md").write_text(f.read_text())
    synchroniser(b)
    b.a("DELETE", f"/espaces/{b.e}/fiche", 204, params={"chemin": "Décisions/Copie.md"})
    b.hub.travailler()
    assert f.exists()
    assert next(p for p in lire(b)["propositions"] if p["type"] == "decision")["etat"] == "executee"


def test_deux_personnes_corrigent_la_meme_fiche(b):  # noqa: F811
    tout_valider(b)
    f = fiche(b, "action")
    url = f"/espaces/{b.e}/fiche"
    lu = {"echeance": f["echeance"], "responsable": f["responsable"]}
    b.a("PATCH", url, 204, json={"chemin": f["chemin"], "echeance": "2026-11-20", "lu": {"echeance": f["echeance"]}})
    r = b.a("PATCH", url, 409, json={"chemin": f["chemin"], "echeance": "2026-12-01", "lu": lu})
    assert r["erreur"] == "contenu_change"
    b.a("PATCH", url, 204, json={"chemin": f["chemin"], "responsable": "Inès", "lu": {"responsable": "Noé"}})
    b.hub.travailler()
    f = fiche(b, "action")
    assert (f["echeance"], f["responsable"]) == ("2026-11-20", "Inès")


def test_deux_personnes_modifient_la_meme_reunion(b):  # noqa: F811
    corps = {"titre": "Point", "date": "2026-10-05", "projet": "Sud"}
    lu = {"titre": "Point", "date": "2026-10-05", "projet": "Nord"}
    b.a("PATCH", f"/reunions/{b.r}", 204, json={**corps, "lu": lu})
    b.a("PATCH", f"/reunions/{b.r}", 409, json={**corps, "titre": "Autre", "lu": lu})


def test_retirer_la_decision_qui_remplace_retablit_l_ancienne(b):  # noqa: F811
    b.importer("b.md", "Suite", [("Camille", "On part sur la peinture bleue de la façade.")], date="2026-10-12")
    for p in b.props("decision"):
        b.decider(p)
    b.hub.travailler()
    bleue, verte = (f["chemin"] for f in sorted(fiches(b, "decision"), key=lambda f: "verte" in f["titre"]))
    b.a("POST", f"/espaces/{b.e}/memoire/remplacer", 204, json={"ancienne": verte, "nouvelle": bleue})
    b.hub.travailler()
    b.a("DELETE", f"/espaces/{b.e}/fiche", 204, params={"chemin": bleue})
    b.hub.travailler()
    synchroniser(b)
    assert [f["statut"] for f in fiches(b, "decision")] == [""]
    assert "peinture bleue" not in b.fichiers("Décisions/*.md")[0].read_text()


def test_vendredi_corrige_en_mardi_change_l_echeance(b):  # noqa: F811
    corriger(b, 0, DEVIS[1].replace("vendredi", "mardi"))
    assert b.props("action")[0]["contenu"]["echeance"] == "2026-10-06"
    tout_valider(b)
    corriger(b, 0, DEVIS[1])
    b.hub.travailler()
    f = fiche(b, "action")
    assert (f["echeance"], f["reports"]) == ("2026-10-09", 0)


def test_echeance_reglee_par_une_personne_gardee(b):  # noqa: F811
    p = b.props("action")[0]
    b.decider(p, "modifier", contenu={**p["contenu"], "echeance": "2026-12-24"})
    b.hub.travailler()
    corriger(b, 0, DEVIS[1].replace("vendredi", "mardi"))
    b.hub.travailler()
    assert fiche(b, "action")["echeance"] == "2026-12-24"


def valider_fiches(b):  # noqa: F811
    for p in b.props("fiche"):
        b.decider(p)
    b.hub.travailler()


def test_fiches_de_personne_et_de_projet_sans_element_effacees(b):  # noqa: F811
    tout_valider(b)
    valider_fiches(b)
    assert b.fichiers("Personnes/Noé.md")
    b.a("DELETE", f"/espaces/{b.e}/fiche", 204, params={"chemin": fiche(b, "action")["chemin"]})
    b.hub.travailler()
    assert not b.fichiers("Personnes/*.md")
    assert "devis" not in str(b.props("fiche"))
    # Retenue de nouveau, la même phrase redonne la même fiche
    p = next(p for p in lire(b)["propositions"] if p["type"] == "action")
    b.a("POST", f"/reunions/{b.r}/elements", 201, json={"rang": 0, "texte": p["citation"], "type": "action"})
    b.hub.travailler()
    for p in b.props("action"):
        b.decider(p)
    b.hub.travailler()
    assert "Noé" in [p["contenu"]["titre"] for p in b.props("fiche")]


def test_fiche_de_personne_retouchee_gardee(b):  # noqa: F811
    tout_valider(b)
    valider_fiches(b)
    f = b.fichiers("Personnes/Noé.md")[0]
    f.write_text(f.read_text() + "\nMa note.\n")
    b.a("DELETE", f"/espaces/{b.e}/fiche", 204, params={"chemin": fiche(b, "action")["chemin"]})
    b.hub.travailler()
    assert "Ma note." in f.read_text()


def test_supprimer_la_reunion_emporte_aussi_ces_fiches(b):  # noqa: F811
    tout_valider(b)
    valider_fiches(b)
    assert {"Personnes/Noé.md", "Projets/Nord.md"} <= set(b.a("GET", f"/reunions/{b.r}/fichiers", 200))
    b.a("DELETE", f"/reunions/{b.r}", 204, params={"fiches": True})
    b.hub.travailler()
    assert not b.fichiers("**/*.md")
    assert not b.hub.c.execute("SELECT 1 FROM propositions WHERE contenu LIKE '%devis%'").fetchone()


def test_relancer_une_reunion_incomplete_garde_l_original(b):  # noqa: F811
    corriger(b, 1, "On part sur la peinture bleue de la façade, c'est décidé.")
    b.hub.c.execute("UPDATE reunions SET troncons=1, troncons_total=2 WHERE id=?", (b.r,))
    b.a("POST", f"/reunions/{b.r}/relancer", 204)
    b.hub.travailler()
    assert "peinture verte" in lire(b)["repliques"][1]["origine"]


def test_deux_renommages_avant_le_travailleur(b):  # noqa: F811
    tout_valider(b)
    for nom in ("Camile", "Camille B"):
        b.a("PUT", f"/reunions/{b.r}/intervenants", 204, json={"cle": "Noé", "nom": nom})
    b.hub.travailler()
    f = b.fichiers("Actions/*.md")[0].read_text()
    assert 'responsable: "Camille B"' in f
    assert 'intervenant: "Camille B"' in f
    assert fiche(b, "action")["responsable"] == "Camille B"


def test_valider_puis_renommer_aussitot(b):  # noqa: F811
    b.decider(b.props("action")[0])
    b.a("PUT", f"/reunions/{b.r}/intervenants", 204, json={"cle": "Noé", "nom": "Camille B"})
    b.hub.travailler()
    assert fiche(b, "action")["responsable"] == "Camille B"


# --- Import : aucune parole perdue ---

FIN = "00:00:04,000 --> 00:00:05,000\nPaul : oui.\n"


def test_texte_qui_commence_par_des_tirets(tmp_path):
    b = Banc(tmp_path)  # noqa: F811
    b.importer("a.md", "T", [DEVIS])
    s = lire_note("---\nMarie : on garde le vert.\nPaul : on arrête le rouge.\n---\nMarie : merci.\n", "x.txt")
    assert [r.texte for r in s.repliques] == ["on garde le vert.", "on arrête le rouge.", "merci."]


@pytest.mark.parametrize(
    "texte",
    [
        "1\n00:00:01,000 --> 00:00:03,000\nMarie : on garde\n\nle vert.\n\n2\n" + FIN,
        "1\n00:00:01,000 --> 00:00:03,000\nMarie : on garde\nle vert.\n2\n" + FIN,
    ],
    ids=["ligne vide", "blocs collés"],
)
def test_srt_mal_forme(texte):
    assert [r.texte for r in lire_note(texte, "x.srt").repliques] == ["on garde le vert.", "oui."]


def test_vtt_noms_de_blocs_et_remarques_ignores():
    texte = (
        "WEBVTT\n\nintro\n00:01.000 --> 00:03.000\nMarie : on garde.\n\nNOTE relu par personne\n\n"
        "suite\n00:04.000 --> 00:05.000\nPaul : oui.\n"
    )
    assert [r.texte for r in lire_note(texte, "x.vtt").repliques] == ["on garde.", "oui."]


def test_en_a_t_on_reparle(b):  # noqa: F811
    tout_valider(b)
    suite = [("Inès", "Bonjour à tous. Pour la peinture, le vert ne plaît à personne."), ("Noé", "Il pleut encore.")]
    b.importer("b.md", "Suite", suite, date="2026-10-12", projet="Nord")
    b.importer("c.md", "Ailleurs", [("Inès", "La peinture verte arrive.")], date="2026-10-12", projet="Sud")
    chemin = fiche(b, "decision")["chemin"]
    lus = b.a("GET", f"/espaces/{b.e}/suite", 200, params={"chemin": chemin})
    assert [x["texte"] for x in lus] == ["Pour la peinture, le vert ne plaît à personne."]
    b.a("GET", f"/espaces/{b.e}/suite", 404, params={"chemin": "Décisions/Inconnue.md"})


@pytest.mark.parametrize("abime", [b"---\nstatut: [\n---\nPeinture", "---\ntitre: é\n---\n".encode("cp1252")])
def test_un_fichier_abime_n_efface_aucune_fiche_de_personne(b, abime):  # noqa: F811
    tout_valider(b)
    valider_fiches(b)
    b.fichiers("Actions/*.md")[0].write_bytes(abime)
    b.a("DELETE", f"/espaces/{b.e}/fiche", 204, params={"chemin": fiche(b, "decision")["chemin"]})
    b.hub.travailler()
    assert b.fichiers("Personnes/Noé.md")
