"""Qui parle : voix séparées dans une réunion, nommées par une personne, jamais gardées.

Les empreintes sont fausses (la hauteur d'un son) : ces tests prouvent la mécanique, pas la justesse sur
de vraies voix. Celle-ci se mesure avec tests/evals/eval_voix.py.
"""

import io
import wave

import numpy as np
import pytest
from aides import FaussesVoix, FauxMoteur, envoyer

from lowsper_hub.transcription.moteur import Segment

TOURS = [
    (200, "On part sur la version deux."),
    (400, "Je m'occupe du devis pour vendredi."),
    (200, "Parfait, merci bien."),
]


def son(tours) -> bytes:
    t = np.arange(16000 * 10) / 16000
    x = np.concatenate([np.sin(2 * np.pi * f * t) for f, _ in tours])
    sortie = io.BytesIO()
    with wave.open(sortie, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes((8000 * x).astype(np.int16).tobytes())
    return sortie.getvalue()


class Moteur(FauxMoteur):
    def __init__(self, tours):
        self.tours = tours

    def transcrire(self, *_):
        return [Segment(i * 10 + 0.2, i * 10 + 9.8, t) for i, (_, t) in enumerate(self.tours)], "fr"


@pytest.fixture
def deposer(hub):
    a = hub.admin()
    eid = a("POST", "/espaces", 201, json={"nom": "Essai"})["id"]

    def suite(empreintes, tours=TOURS):
        hub.moteur = Moteur(tours)
        hub.travailleur._empreintes = empreintes
        rid = envoyer(a, eid, "point.wav", son(tours), "audio", date="2026-10-05")["reunion_id"]
        hub.travailler()
        return a, rid, a("GET", f"/reunions/{rid}", 200)

    return suite


def test_voix_separees_puis_nommees(hub, deposer):
    a, rid, r = deposer(FaussesVoix())
    assert [x["nom"] for x in r["repliques"]] == ["Intervenant 1", "Intervenant 2", "Intervenant 1"]
    action = lambda: next(p for p in a("GET", f"/reunions/{rid}", 200)["propositions"] if p["type"] == "action")  # noqa: E731
    codes = lambda: {o["code"] for o in action()["objections"]}  # noqa: E731
    # « Je m'en occupe » : c'est la voix 2, mais une voix sans nom n'est pas un responsable
    assert action()["contenu"]["responsable"] == "Intervenant 2" and "responsable_a_nommer" in codes()
    a("PUT", f"/reunions/{rid}/intervenants", 204, json={"cle": "Intervenant 2", "nom": "Intervenant 2"})
    assert "responsable_a_nommer" in codes()
    a("PUT", f"/reunions/{rid}/intervenants", 204, json={"cle": "Intervenant 2", "nom": "Soline"})
    assert action()["contenu"]["responsable"] == "Soline" and "responsable_a_nommer" not in codes()


def test_rien_n_est_garde_des_voix(hub, deposer):
    """Ni le son, ni une empreinte : seul le numéro de voix reste, propre à cette réunion."""
    trace = []

    class Traceur(FaussesVoix):
        def calculer(self, x):
            v = super().calculer(x) * 0.123456789
            trace.append(v)
            return v

    deposer(Traceur())
    assert trace and list(hub.cfg.audio.iterdir()) == []
    hub.c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    fichiers = [p for d in (hub.cfg.donnees, hub.cfg.savoir) for p in d.rglob("*") if p.is_file()]
    motifs = [m for v in trace for m in (v.tobytes(), v.astype(np.float32).tobytes(), b"0.123456789")]
    assert fichiers and not [p for p in fichiers for m in motifs if m in p.read_bytes()]


@pytest.mark.parametrize("cas", ["absent", "panne", "refuse"])
def test_sans_separation_rien_n_est_perdu(hub, deposer, cas):
    class Panne:
        def calculer(self, _):
            raise RuntimeError("contenu confidentiel")

    if cas == "refuse":
        object.__setattr__(hub.cfg, "separer_voix", False)
    _, _, r = deposer({"absent": None, "panne": Panne(), "refuse": FaussesVoix()}[cas])
    assert r["etat"] == "prete" and {x["nom"] for x in r["repliques"]} == {"Participants"}
    assert " ".join(x["texte"] for x in r["repliques"]) == " ".join(t for _, t in TOURS)


def test_reprise_apres_arret_pendant_la_separation(hub, deposer):
    class Arret(FaussesVoix):
        def calculer(self, _):
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        deposer(Arret())
    hub.travailleur._empreintes = FaussesVoix()
    hub.moteur = hub.travailleur._moteur = None  # la transcription, déjà enregistrée, n'est pas refaite
    hub.c.execute("UPDATE taches SET bail=0, pas_avant=0")
    hub.travailler()
    lus = [x[0] for x in hub.c.execute("SELECT DISTINCT intervenant FROM repliques ORDER BY 1")]
    assert lus == ["Intervenant 1", "Intervenant 2"] and list(hub.cfg.audio.iterdir()) == []


def test_separer_deux_voix_nommees_pareil_par_erreur(hub, deposer):
    """Corriger une fusion ne donne pas à l'un les actions de l'autre."""
    a, rid, _ = deposer(
        FaussesVoix(), [(200, "Je m'occupe du devis pour vendredi."), (400, "Je m'occupe de l'affiche pour lundi.")] * 2
    )
    nommer = lambda cle, nom: a("PUT", f"/reunions/{rid}/intervenants", 204, json={"cle": cle, "nom": nom})  # noqa: E731
    qui = lambda: {  # noqa: E731
        p["citation"].split()[3]: p["contenu"]["responsable"]
        for p in a("GET", f"/reunions/{rid}", 200)["propositions"]
        if p["type"] == "action"
    }
    assert set(qui().values()) == {"Intervenant 1", "Intervenant 2"}
    nommer("Intervenant 1", "Soline")
    nommer("Intervenant 2", "Soline")
    assert set(qui().values()) == {"Soline"}
    nommer("Intervenant 2", "Noé")
    assert qui() == {"devis": "Soline", "l'affiche": "Noé"}


def test_nom_encore_provisoire_garde_l_alerte(hub, deposer):
    a, rid, _ = deposer(FaussesVoix())
    for nom, attendue in (("Intervenant 9", True), ("Soline", False), ("", True)):
        a("PUT", f"/reunions/{rid}/intervenants", 204, json={"cle": "Intervenant 2", "nom": nom})
        p = next(p for p in a("GET", f"/reunions/{rid}", 200)["propositions"] if p["type"] == "action")
        assert ("responsable_a_nommer" in {o["code"] for o in p["objections"]}) is attendue, nom


def test_pas_de_lien_vers_une_voix_sans_nom(hub, deposer):
    a, rid, r = deposer(FaussesVoix())
    p = next(p for p in r["propositions"] if p["type"] == "action")
    a("POST", f"/propositions/{p['id']}/decision", 200, json={"decision": "valider", "version": p["version"]})
    hub.travailler()
    fiches = [f.read_text("utf-8") for f in hub.cfg.savoir.rglob("*.md")]
    assert any("Intervenant 2" in f for f in fiches) and not any("[[Intervenant" in f for f in fiches)
