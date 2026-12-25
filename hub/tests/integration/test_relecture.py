"""Juste après la réunion : corriger, ajouter, trier d'un geste. Puis dans la durée : reporter, retirer, relier."""

import io
import re
import zipfile

import pytest
from aides import FauxMoteur, Instance, envoyer, note
from test_audio import son
from test_validation import Banc

from lowsper_hub.agents.client import FausseIA
from lowsper_hub.ingestion.notes import lire_note
from lowsper_hub.savoir.fichiers import modifie_a_la_main

DEVIS = ("Noé", "Je m'occupe du devis pour vendredi. Il pleut.")
PEINTURE = ("Camille", "On part sur la peinture verte de la façade, c'est décidé.")
OUBLI = ("Inès", "Prévoyez aussi une bâche pour samedi.")


@pytest.fixture
def b(tmp_path):
    b = Banc(tmp_path)
    b.importer("a.md", "Point", [DEVIS, PEINTURE, OUBLI], projet="Nord")
    b.r = b.a("GET", f"/espaces/{b.e}/reunions", 200)["reunions"][0]["id"]
    return b


def lire(b):
    return b.a("GET", f"/reunions/{b.r}", 200)


def fiches(b, genre=None):
    return [f for f in b.a("GET", f"/espaces/{b.e}/fiches", 200) if genre in (None, f["type"])]


def corriger(b, rang, texte, attendu=204, lu=None):
    lu = lu if lu is not None else lire(b)["repliques"][rang]["texte"]
    return b.a("PUT", f"/reunions/{b.r}/repliques/{rang}", attendu, json={"texte": texte, "lu": lu})


def tout_valider(b):
    ouvertes = [p for p in lire(b)["propositions"] if p["etat"] == "controlee" and p["citation"]]
    d = [{"id": p["id"], "decision": "valider", "version": p["version"]} for p in ouvertes]
    b.a("POST", f"/reunions/{b.r}/relecture", 200, json={"decisions": d})
    b.hub.travailler()


# --- Corriger le texte ---


def test_corriger_garde_l_original_et_la_citation_suit(b):
    corriger(b, 0, "Je m'occupe du devis peinture pour vendredi. Il pleut.")
    b.hub.travailler()
    r = lire(b)
    assert r["repliques"][0]["origine"] == DEVIS[1]
    p = next(p for p in r["propositions"] if p["type"] == "action")
    assert p["citation"] == p["contenu"]["texte"] == "Je m'occupe du devis peinture pour vendredi."
    assert "devis peinture" in b.props("compte_rendu")[0]["contenu"]["corps"]
    # Revenir au texte d'origine efface la marque
    corriger(b, 0, DEVIS[1])
    assert lire(b)["repliques"][0]["origine"] is None


def test_corriger_ne_remplace_pas_un_texte_change_entre_temps(b):
    assert corriger(b, 0, "x", 409, lu="autre chose")["erreur"] == "contenu_change"
    assert corriger(b, 0, "   ", 422)


def test_phrase_effacee_la_proposition_ne_se_valide_plus(b):
    p = b.props("action")[0]
    corriger(b, 0, "Il pleut.")
    assert b.decider(p, attendu=409)["erreur"] == "perimee"


def test_correction_apres_validation_suivie_par_la_fiche(b):
    tout_valider(b)
    corriger(b, 0, "Je m'occupe du devis peinture pour vendredi. Il pleut.")
    b.hub.travailler()
    f = b.fichiers("Actions/*.md")[0].read_text()
    assert "« Je m'occupe du devis peinture pour vendredi. »" in f and not modifie_a_la_main(f)


def test_note_relue_garde_les_corrections(tmp_path):
    b = Banc(tmp_path)
    b.surveiller("T", [DEVIS, PEINTURE])
    b.hub.travailler()
    b.r = b.a("GET", f"/espaces/{b.e}/reunions", 200)["reunions"][0]["id"]
    corriger(b, 1, "On part sur la peinture bleue, c'est décidé.")
    b.surveiller("T", [("Inès", "Bonjour à tous."), DEVIS, PEINTURE])
    b.hub.travailler()
    r = lire(b)
    assert r["repliques"][2]["texte"] == "On part sur la peinture bleue, c'est décidé."
    assert [p["rang"] for p in r["propositions"] if p["type"] == "decision" and not p["perimee"]] == [2]


# --- Ajouter ce qui manque ---


def test_un_oubli_devient_une_action_et_survit_a_une_nouvelle_analyse(b):
    assert [x["texte"] for x in lire(b)["oublies"]] == [OUBLI[1]]
    corps = {"rang": 2, "texte": OUBLI[1], "type": "action"}
    pid = b.a("POST", f"/reunions/{b.r}/elements", 201, json=corps)["id"]
    b.hub.travailler()
    r = lire(b)
    p = next(p for p in r["propositions"] if p["id"] == pid)
    assert (p["origine"], p["etat"], p["contenu"]["echeance"]) == ("personne", "controlee", "2026-10-10")
    assert r["oublies"] == []
    b.a("POST", f"/reunions/{b.r}/relancer", 204)
    b.hub.travailler()
    p = next(p for p in lire(b)["propositions"] if p["id"] == pid)
    assert (p["type"], p["perimee"], p["origine"]) == ("action", False, "personne")


def test_on_n_ajoute_que_ce_qui_a_ete_dit(b):
    corps = {"rang": 2, "texte": "Achetez dix bâches.", "type": "action"}
    assert b.a("POST", f"/reunions/{b.r}/elements", 422, json=corps)["erreur"] == "citation_absente"
    assert b.a("POST", f"/reunions/{b.r}/elements", 422, json={**corps, "rang": 99})["erreur"] == "citation_absente"


def test_un_element_rejete_peut_revenir_par_le_texte(b):
    p = b.props("decision")[0]
    b.decider(p, "rejeter", motif="faux")
    corps = {"rang": 1, "texte": p["citation"], "type": "decision"}
    assert b.a("POST", f"/reunions/{b.r}/elements", 201, json=corps)["id"] == p["id"]
    b.decider(b.props("decision")[0])
    assert b.a("POST", f"/reunions/{b.r}/elements", 409, json=corps)["erreur"] == "deja_decidee"


# --- Trier d'un geste ---


def test_relecture_tout_ou_rien(b):
    action, decision = b.props("action")[0], b.props("decision")[0]
    d = [
        {"id": action["id"], "decision": "valider", "version": action["version"]},
        {"id": decision["id"], "decision": "rejeter", "motif": "faux", "version": "périmée"},
    ]
    assert b.a("POST", f"/reunions/{b.r}/relecture", 409, json={"decisions": d})["erreur"] == "contenu_change"
    assert {p["etat"] for p in lire(b)["propositions"]} == {"controlee"}
    d[1]["version"] = decision["version"]
    assert b.a("POST", f"/reunions/{b.r}/relecture", 200, json={"decisions": d})["decisions"] == 2
    assert lire(b)["documents_en_cours"], "le compte rendu affiché contient encore l'élément rejeté"
    b.hub.travailler()
    assert not lire(b)["documents_en_cours"]
    cr = b.props("compte_rendu")[0]["contenu"]["corps"]
    assert "devis" in cr and "peinture verte" not in cr
    # Une proposition d'une autre réunion n'entre pas dans le lot
    b.importer("b.md", "Autre", [PEINTURE])
    autre = b.props("decision")[0]
    d = [{"id": autre["id"], "decision": "valider", "version": autre["version"]}]
    b.a("POST", f"/reunions/{b.r}/relecture", 404, json={"decisions": d})


# --- Dans la durée ---


def test_reporter_une_action_compte_les_reports(b):
    tout_valider(b)
    f = fiches(b, "action")[0]
    for jour in ("2026-10-16", "2026-10-23", "2026-10-20"):
        b.a("PATCH", f"/espaces/{b.e}/fiche", 204, json={"chemin": f["chemin"], "echeance": jour, "responsable": "Zoé"})
        assert fiches(b, "action")[0]["echeance"] == jour, "l'écran n'attend pas le travailleur"
        b.hub.travailler()
    g = fiches(b, "action")[0]
    assert (g["echeance"], g["reports"], g["responsable"], g["statut"]) == ("2026-10-20", 2, "Zoé", "ouverte")
    texte = b.fichiers("Actions/*.md")[0].read_text()
    assert "- Échéance : 2026-10-20" in texte and "- Qui : [[Zoé]]" in texte and not modifie_a_la_main(texte)
    assert "« Je m'occupe du devis pour vendredi. »" in texte, "la citation ne bouge jamais"


def test_fiche_retouchee_a_la_main_seul_l_en_tete_change(b):
    tout_valider(b)
    chemin = b.fichiers("Actions/*.md")[0]
    chemin.write_text(chemin.read_text() + "\nMa remarque.\n")
    avant = chemin.read_text().split("---\n", 2)[2]
    b.a("PATCH", f"/espaces/{b.e}/fiche", 204, json={"chemin": f"Actions/{chemin.name}", "echeance": "2026-11-02"})
    b.hub.travailler()
    apres = chemin.read_text()
    assert apres.split("---\n", 2)[2] == avant and 'echeance: "2026-11-02"' in apres and modifie_a_la_main(apres)


def test_retirer_une_validation_regrettee(b):
    tout_valider(b)
    f = fiches(b, "decision")[0]
    b.a("DELETE", f"/espaces/{b.e}/fiche", 204, params={"chemin": f["chemin"]})
    b.hub.travailler()
    assert not fiches(b, "decision") and not b.fichiers("Décisions/*.md")
    assert "peinture verte" not in b.props("compte_rendu")[0]["contenu"]["corps"]


def test_nom_titre_et_projet_suivis_par_les_fiches_ecrites(b):
    tout_valider(b)
    b.decider(b.props("compte_rendu")[0])
    b.a("PUT", f"/reunions/{b.r}/intervenants", 204, json={"cle": "Noé", "nom": "Noémie"})
    b.a("PATCH", f"/reunions/{b.r}", 204, json={"titre": "Point peinture", "date": "2026-10-05", "projet": "Sud"})
    b.hub.travailler()
    f = fiches(b, "action")[0]
    assert (f["responsable"], f["projet"], f["reunion"]) == ("Noémie", "Sud", "[[2026-10-05 Point peinture]]")
    b.decider(b.props("compte_rendu")[0])
    b.hub.travailler()
    assert [x.name for x in b.fichiers("Réunions/*.md")] == ["2026-10-05 Point peinture.md"]


def test_date_corrigee_recalcule_vendredi(b):
    assert b.props("action")[0]["contenu"]["echeance"] == "2026-10-09"
    b.a("PATCH", f"/reunions/{b.r}", 204, json={"titre": "Point", "date": "2026-10-12", "projet": "Nord"})
    assert b.props("action")[0]["contenu"]["echeance"] == "2026-10-16"


def test_memoire_confirme_ou_ecarte(b):
    tout_valider(b)
    suite = [
        ("Camille", "Finalement, on part sur une façade à la peinture bleue, c'est décidé."),
        ("Noé", "J'ai envoyé le devis, je m'en occupe plus."),
    ]
    b.importer("b.md", "Suite", suite, date="2026-10-19", projet="Nord")
    b.decider(b.props("decision")[0])
    b.hub.travailler()
    m = b.a("GET", f"/espaces/{b.e}/memoire", 200)
    (r,) = m["remplace"]
    assert "verte" in r["ancienne"]["titre"] and "bleue" in r["nouvelle"]["titre"]
    corps = {"ancienne": r["ancienne"]["chemin"], "nouvelle": r["nouvelle"]["chemin"]}
    b.a("POST", f"/espaces/{b.e}/memoire/remplacer", 204, json=corps)
    b.hub.travailler()
    assert b.a("GET", f"/espaces/{b.e}/memoire", 200)["remplace"] == []
    verte = next(f for f in b.fichiers("Décisions/*.md") if "verte" in f.name).read_text()
    assert 'statut: "remplacee"' in verte and "remplacee_par" in verte
    assert "remplacée depuis" in b.props("fiche")[0]["contenu"]["corps"]
    b.a("POST", f"/espaces/{b.e}/memoire/remplacer", 204, json={**corps, "nouvelle": None})
    b.hub.travailler()
    (r,) = b.a("GET", f"/espaces/{b.e}/memoire", 200)["remplace"]
    b.a("POST", f"/espaces/{b.e}/memoire/ecarter", 204, json={"cle": r["cle"]})
    assert b.a("GET", f"/espaces/{b.e}/memoire", 200)["remplace"] == []


# --- Emporter, effacer ---


def test_reunion_exportee_puis_relue(b):
    tout_valider(b)
    rep = b.a("GET", f"/reunions/{b.r}/reunion.md", 200)
    assert "attachment" in rep.headers["content-disposition"]
    s = lire_note(rep.text, "x.md")
    assert [(r.intervenant, r.texte) for r in s.repliques] == [DEVIS, PEINTURE, OUBLI]
    assert (s.date, s.projet) == ("2026-10-05", "Nord")
    z = zipfile.ZipFile(io.BytesIO(b.a("GET", f"/espaces/{b.e}/archive.zip", 200).content))
    noms = z.namelist()
    assert any(n.startswith("Actions/") for n in noms) and "Transcriptions/2026-10-05 Point.md" in noms
    assert z.testzip() is None


def test_supprimer_avec_ou_sans_les_fiches(b):
    tout_valider(b)
    b.importer("b.md", "Autre", [("Zoé", "On garde les casques jaunes, c'est décidé.")])
    b.decider(next(p for p in b.props("decision")))
    b.hub.travailler()
    chemins = b.a("GET", f"/reunions/{b.r}/fichiers", 200)
    assert len(chemins) == 2
    b.a("DELETE", f"/reunions/{b.r}", 204, params={"fiches": "true"})
    b.hub.travailler()
    assert not b.fichiers("Actions/*.md") and len(b.fichiers("Décisions/*.md")) == 1


# --- IA à la demande ---


def test_ia_a_la_demande_chargee_puis_rendue(hub_ia):
    def repondre(systeme, message, schema):
        n = next(int(m) for m in re.findall(r"\[(\d+)\][^\[]*bâche", message))
        return {"elements": [{"n": n, "type": "action"}]}

    ia = FausseIA(repondre)
    hub = hub_ia(ia, ia_agents=frozenset())
    a = hub.admin()
    e = a("POST", "/espaces", 201, json={"nom": "Atelier"})["id"]
    envoyer(a, e, "a.md", note("Point", [DEVIS, OUBLI]).encode(), "note")
    hub.travailler()
    assert not ia.appels, "sans demande, l'IA reste endormie"
    rid = a("GET", f"/espaces/{e}/reunions", 200)["reunions"][0]["id"]
    assert a("GET", f"/reunions/{rid}", 200)["lecture_ia"] is None
    a("POST", f"/reunions/{rid}/ia", 202)
    assert a("POST", f"/reunions/{rid}/ia", 409)["erreur"] == "reunion_en_cours"
    hub.travailler()
    r = a("GET", f"/reunions/{rid}", 200)
    assert ia.liberations == 1 and r["etat"] == "prete" and r["lecture_ia"]["resultat"] == "ok"
    assert any(p["origine"] == "ia" and p["citation"] == OUBLI[1] for p in r["propositions"])


def test_sans_ia_installee_la_demande_est_refusee(b):
    assert b.a("POST", f"/reunions/{b.r}/ia", 422)["erreur"] == "ia_absente"


# --- Autres sources ---


def test_moments_marques_gardes_avec_le_son(tmp_path):
    hub = Instance(tmp_path, moteur=FauxMoteur())
    a = hub.admin()
    e = a("POST", "/espaces", 201, json={"nom": "Atelier"})["id"]
    r = envoyer(a, e, "a.wav", son(tmp_path / "s.wav", 3), "audio", marques=[65, 2, 65])
    assert a("GET", f"/reunions/{r['reunion_id']}", 200)["notes"].split("\n") == [
        "Moment marqué à 00:00:02", "Moment marqué à 00:01:05",
    ]  # fmt: skip


VTT = """WEBVTT

1
00:00:01.000 --> 00:00:03.500
<v Noé Fictif>On part sur la peinture verte,</v>

2
00:00:03.500 --> 00:00:05.000
<v Noé Fictif>c'est <i>décidé</i>.</v>

00:00:06.000 --> 00:00:08.000
Inès: Je m'occupe du devis.
"""


def test_sous_titres_et_texte_simple():
    s = lire_note(VTT, "2026-10-05 Point.vtt")
    assert [(r.debut, r.intervenant, r.texte) for r in s.repliques] == [
        (1.0, "Noé Fictif", "On part sur la peinture verte, c'est décidé."), (6.0, "Inès", "Je m'occupe du devis."),
    ]  # fmt: skip
    assert (s.titre, s.date) == ("Point", "2026-10-05")
    s = lire_note("1\n00:01:02,500 --> 00:01:04,000\nBonjour à tous.\n", "x.srt")
    assert [(r.debut, r.intervenant) for r in s.repliques] == [(62.5, "Participants")]
    s = lire_note("Noé : Je m'occupe du devis.\n\nEt voilà : c'est tout.\n", "x.txt")
    assert [(r.intervenant, r.texte) for r in s.repliques] == [
        ("Noé", "Je m'occupe du devis."), ("Participants", "Et voilà : c'est tout."),
    ]  # fmt: skip
