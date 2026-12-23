"""Ce que la personne a lu est ce qui est écrit : versions, conflits, pannes, réunions homonymes ou corrigées."""

import os
import re

import pytest
from aides import Instance, envoyer, note

from lowsper_hub.acces import base, propositions
from lowsper_hub.acces.contexte import Contexte, Invalide
from lowsper_hub.agents import chaine
from lowsper_hub.agents.client import FausseIA, IAIndisponible
from lowsper_hub.config import AGENTS_IA
from lowsper_hub.savoir import fichiers

DECISION = ("Camille", "On part sur la version deux du site.")
CHAISES = ("Noé", "On annule la commande des chaises.")


class Banc:
    def __init__(self, racine, client=None, **k):
        self.hub = Instance(racine, client, **k)
        self.a = self.hub.admin()
        self.e = self.a("POST", "/espaces", 201, json={"nom": "Atelier", "langue": "fr"})["id"]
        self.heure = 1_000_000

    def importer(self, nom, titre, repliques, **k):
        envoyer(self.a, self.e, nom, note(titre, repliques, **k).encode(), "note")
        self.hub.travailler()

    def surveiller(self, titre, repliques):
        """La même note, réécrite dans le dossier surveillé."""
        self.hub.c.execute("UPDATE espaces SET dossier_notes='n' WHERE id=?", (self.e,))
        d = self.hub.cfg.notes / "n"
        d.mkdir(exist_ok=True)
        (d / "r.md").write_text(note(titre, repliques))
        self.heure += 10
        os.utime(d / "r.md", (self.heure, self.heure))
        self.hub.travailleur._surveillance.passer(self.hub.c)

    def props(self, genre):
        return [p for p in self.a("GET", f"/espaces/{self.e}/propositions", 200) if p["type"] == genre]

    def decider(self, p, decision="valider", attendu=200, **k):
        corps = {"decision": decision, "version": p["version"], **k}
        return self.a("POST", f"/propositions/{p['id']}/decision", attendu, json=corps)

    def fichiers(self, motif):
        return sorted(self.hub.cfg.savoir.rglob(motif))


@pytest.fixture
def b(tmp_path):
    return Banc(tmp_path)


def test_contenu_change_depuis_la_lecture(b):
    b.importer("a.md", "T", [DECISION, CHAISES])
    lu = b.props("compte_rendu")[0]
    autre = b.props("decision")[1]
    b.decider(autre, "modifier", contenu={**autre["contenu"], "texte": "Texte jamais lu"})
    b.hub.travailler()
    assert b.decider(lu, attendu=409)["erreur"] == "contenu_change"
    b.hub.travailler()
    assert not b.fichiers("Réunions/*.md")


def test_deux_reunions_du_meme_titre_le_meme_jour(b):
    for nom, replique in (("a.md", DECISION), ("b.md", CHAISES)):
        b.importer(nom, "Point équipe", [replique])
        b.decider(b.props("compte_rendu")[0])
        b.hub.travailler()
    textes = [f.read_text() for f in b.fichiers("Réunions/*.md")]
    assert len(textes) == 2
    assert sorted("version deux" in t for t in textes) == [False, True]


def test_titre_et_phrase_tres_longs(b):
    b.importer("a.md", "T" * 195, [DECISION, ("Noé", "on part sur la version deux " + "et puis voilà " * 300)])
    r = b.a("GET", f"/espaces/{b.e}/reunions", 200)["reunions"][0]
    assert r["etat"] == "prete" and r["erreur"] is None
    assert b.props("decision"), "la bonne décision reste proposée"


def test_la_citation_suit_son_auteur_quand_la_note_change(b):
    b.surveiller("T", [DECISION, ("Noé", "Bonjour à tous, merci.")])
    b.hub.travailler()
    p = b.props("decision")[0]
    b.surveiller("T", [("Inès", "Bonjour, on attend deux minutes."), DECISION, ("Noé", "Bonjour à tous, merci.")])
    b.decider(p)
    b.hub.travailler()
    texte = b.fichiers("Décisions/*.md")[0].read_text()
    assert "Camille" in texte and "Inès" not in texte


def test_proposition_dont_la_citation_a_disparu(b):
    b.surveiller("T", [DECISION])
    b.hub.travailler()
    p = b.props("decision")[0]
    b.surveiller("T", [("Camille", "On part sur la version trois du site.")])
    b.hub.travailler()
    assert b.decider(p, attendu=409)["erreur"] == "perimee"


def test_ecriture_impossible_revient_a_la_personne(b, monkeypatch):
    b.importer("a.md", "T", [DECISION])
    b.decider(b.props("decision")[0])

    def plein(*_, **__):
        raise OSError(28, "plein")

    with monkeypatch.context() as m:
        m.setattr(fichiers.Coffre, "ecrire", plein)
        for _ in range(4):
            b.hub.c.execute("UPDATE taches SET pas_avant=0")
            b.hub.travailler()
    p = b.props("decision")[0]
    assert "ecriture_impossible" in [o["code"] for o in p["objections"]]
    b.decider(p)
    b.hub.travailler()
    assert b.fichiers("Décisions/*.md")


def test_brouillon_rejoue_apres_une_coupure(b, monkeypatch):
    b.importer("a.md", "T", [DECISION])
    p = b.props("email")[0]
    b.decider(p)

    def coupure(*_):
        raise RuntimeError

    with monkeypatch.context() as m:
        m.setattr(propositions, "executee", coupure)
        b.hub.travailleur.une_tache(b.hub.c, ("executer",))
    b.hub.c.execute("UPDATE taches SET pas_avant=0")
    b.hub.travailler()
    assert b.hub.c.execute("SELECT etat FROM propositions WHERE id=?", (p["id"],)).fetchone()[0] == "executee"


def test_projet_ecrit_avec_une_autre_casse(b):
    for nom, projet, texte in (
        ("a.md", "Refonte", "tu envoies le devis"),
        ("b.md", "refonte", "tu appelles le client"),
    ):
        b.importer(nom, f"T {nom}", [("Camille", f"Noé, {texte} vendredi ?")], projet=projet)
        for p in b.props("action"):
            b.decider(p)
        b.hub.travailler()
    fiches = [p["contenu"]["corps"] for p in b.props("fiche") if p["contenu"]["genre"] == "projet"]
    assert len(fiches) == 1 and "devis" in fiches[0] and "client" in fiches[0]


def test_ancien_conflit_retire_par_le_nouveau(b):
    def tour(nom, texte):
        b.importer(nom, f"T {nom}", [("Camille", f"Noé, {texte} vendredi ?")], projet="P")
        for p in b.props("action"):
            b.decider(p)
        b.hub.travailler()
        for p in b.props("fiche"):
            if p["contenu"]["genre"] == "projet":
                b.decider(p)
        b.hub.travailler()

    tour("a.md", "tu envoies le devis")
    f = b.fichiers("Projets/*.md")[0]
    f.write_text(f.read_text() + "\nMa remarque\n")
    tour("b.md", "tu appelles le client")
    tour("c.md", "tu prépares la salle")
    conflits = [p for p in b.props("conflit") if p["contenu"]["chemin"].startswith("Projets")]
    assert len(conflits) == 1 and "salle" in conflits[0]["contenu"]["nouveau"]
    assert "Ma remarque" in f.read_text()


def test_source_juste_apres_la_suppression_d_une_homonyme(b):
    for nom, replique in (("a.md", DECISION), ("b.md", CHAISES)):
        b.importer(nom, "Point", [replique])
    premier = next(p for p in b.props("compte_rendu") if "version deux" in p["contenu"]["corps"])
    b.decider(premier)
    b.hub.travailler()
    b.a("DELETE", f"/reunions/{premier['reunion_id']}")
    b.decider(b.props("decision")[0])
    b.decider(b.props("compte_rendu")[0])
    b.hub.travailler()
    (decision,) = b.fichiers("Décisions/*.md")
    (cible,) = [f for f in b.fichiers("Réunions/*.md") if "chaises" in f.read_text()]
    assert cible.stem.endswith("(2)") and f"[[{cible.stem}]]" in decision.read_text()


def test_correction_d_un_terme_deja_connu(b):
    for nom, dit in (("a.md", "Le RGPD, c'est le règlement sur les données."), ("b.md", "Le RGPD, c'est la loi.")):
        b.importer(nom, nom, [("Camille", dit)])
    premiere, seconde = b.props("fiche")
    b.decider(premiere)
    b.hub.travailler()
    seconde = next(p for p in b.props("fiche") if p["id"] == seconde["id"])
    b.decider(seconde, "modifier", contenu={**seconde["contenu"], "corps": "Définition corrigée par une personne."})
    b.hub.travailler()
    (fiche,) = b.fichiers("Termes/*.md")
    assert "Définition corrigée par une personne." in fiche.read_text()
    assert premiere["contenu"]["corps"].strip()[:40] in fiche.read_text()


def test_meme_terme_dans_deux_reunions(b):
    b.importer("a.md", "A", [("Camille", "Le RGPD, c'est le règlement sur les données personnelles.")])
    b.importer("b.md", "B", [("Noé", "Le RGPD, c'est la loi que tout le monde oublie.")])
    fiches = b.props("fiche")
    assert len({p["reunion_id"] for p in fiches}) == 2
    for p in fiches:
        assert {s["reunion_id"] for s in p["contenu"]["sources"]} == {p["reunion_id"]}


def test_synthese_inventee_par_l_ia_absente_du_compte_rendu(tmp_path):
    def menteuse(_s, _m, schema):
        if "phrases" in schema["properties"]:
            faux = [
                ("Noé signe le contrat pour 15 000 euros.", [1, 2]),
                ("On ne part pas sur la version deux.", [2, 3]),
            ]
            return {"phrases": [{"texte": t, "sources": s} for t, s in faux]}
        return {k: [] for k in schema["properties"]}

    b = Banc(tmp_path, FausseIA(menteuse), ia_agents=frozenset(AGENTS_IA))
    contrat = ("Camille", "On signe le contrat avant le 15 octobre pour 12 000 euros, c'est décidé.")
    b.importer("a.md", "T", [contrat, DECISION, ("Inès", "On ne change pas la date de livraison, c'est décidé.")])
    corps = b.props("compte_rendu")[0]["contenu"]["corps"]
    assert "15 000" not in corps and "ne part pas" not in corps and "12 000" in corps


def test_ia_en_panne_ne_retire_pas_ce_qu_elle_avait_trouve(tmp_path):
    panne = []
    phrases = [("Noé", "Bonjour à tous, merci."), ("Camille", "Le logo bleu nous convient à tous.")]

    def ia(_s, _m, schema):
        if panne:
            return IAIndisponible("delai_depasse")
        if "elements" in schema["properties"]:
            return {"elements": [{"n": 2, "type": "decision"}]}
        return {k: [] for k in schema["properties"]}

    b = Banc(tmp_path, FausseIA(ia), ia_agents=frozenset(AGENTS_IA))
    b.surveiller("T", phrases)
    b.hub.travailler()
    assert len(b.props("decision")) == 1, "les règles seules ne trouvent pas cette phrase"
    panne.append(True)
    b.surveiller("T", [*phrases, ("Noé", "Bonne journée à tous.")])
    b.hub.travailler()
    assert [p["perimee"] for p in b.props("decision")] == [False]
    assert "logo bleu" in b.props("compte_rendu")[0]["contenu"]["corps"]


def test_redaction_et_rejet_simultanes(b):
    """Le compte rendu est composé dans une seule transaction : un rejet attend, puis le fait recomposer."""
    b.importer("a.md", "T", [DECISION, CHAISES])
    p = b.props("decision")[1]
    autre = base.connecter(b.hub.cfg.base)
    vrai, vus = chaine.faits_de, []

    def verifier(c, *x):
        vus.append(c.in_transaction)
        return vrai(c, *x)

    chaine.faits_de = verifier
    try:
        chaine.rediger(autre, Contexte.systeme("x", b.e), p["reunion_id"])
    finally:
        chaine.faits_de = vrai
        autre.close()
    assert vus and all(vus)
    b.decider(p, "rejeter", motif="faux")
    b.hub.travailler()
    assert "chaises" not in b.props("compte_rendu")[0]["contenu"]["corps"]


# --- Fiches modifiées à la main ---


@pytest.fixture
def coffre(tmp_path):
    c = fichiers.Coffre(tmp_path.resolve(), "e")
    c.ecrire("a.md", fichiers.composer({"type": "action", "statut": "ouverte"}, "# A"))
    return c


def test_fiche_enregistree_dans_un_autre_encodage(coffre):
    f = coffre.racine / "a.md"
    brut = (f.read_text() + "Réunion annulée à l'été\n").encode("cp1252")
    f.write_bytes(brut)
    with pytest.raises(Invalide, match="fiche_pas_utf8"):
        fichiers.changer_statut(coffre, "a.md", "faite")
    assert f.read_bytes() == brut


def test_fiche_modifiee_pendant_l_ecriture(coffre, monkeypatch):
    f, vrai = coffre.racine / "a.md", fichiers.os.fsync

    def entre_temps(fd):
        vrai(fd)
        f.write_text(f.read_text() + "\nMa remarque\n")

    monkeypatch.setattr(fichiers.os, "fsync", entre_temps)
    with pytest.raises(fichiers.FichierModifie):
        coffre.ecrire("a.md", fichiers.composer({"a": 1}, "# B"))
    assert re.search("Ma remarque", f.read_text())
