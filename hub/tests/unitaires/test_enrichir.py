import pytest

from lowsper_hub.extraction.enrichir import echeance_date, echeance_dite, est_risque, langue_de, responsable

LUNDI = "2026-10-05"


@pytest.mark.parametrize(
    ("phrase", "dite", "date"),
    [
        ("Je t'envoie ça vendredi.", "vendredi", "2026-10-09"),
        ("On livre le 15 octobre.", "le 15 octobre", "2026-10-15"),
        ("On livre avant le vingt novembre.", "avant le vingt novembre", "2026-11-20"),
        ("Rendez-vous le 3 janvier.", "le 3 janvier", "2027-01-03"),
        ("Je le fais demain matin.", "demain matin", "2026-10-06"),
        ("C'est prêt d'ici la fin du mois.", "d'ici la fin du mois", "2026-10-31"),
        ("I'll send it by Friday.", "by Friday", "2026-10-09"),
        ("We ship on October 15th.", "on October 15th", "2026-10-15"),
        ("Give me two answers within three days.", "within three days", "2026-10-08"),
        # Deux lectures possibles, ou du passé : aucune date
        ("On se voit lundi.", "lundi", ""),
        ("Next Friday works.", "Next Friday", ""),
        ("On en a parlé lundi dernier.", "", ""),
        ("Le 31 février peut-être.", "Le 31 février", ""),
        ("On regarde ça ensemble.", "", ""),
    ],
)
def test_echeance(phrase, dite, date):
    assert echeance_dite(phrase) == dite
    assert dite in phrase
    assert echeance_date(dite, LUNDI) == date


def test_sans_date_de_reunion_aucune_date_calculee():
    assert echeance_date("vendredi", None) == ""


@pytest.mark.parametrize(
    ("phrase", "qui"),
    [
        ("Camille, tu envoies le devis ?", "Camille"),
        ("Tu peux relancer le traiteur, Noé ?", "Noé"),
        ("Je m'en occupe.", "Inès"),
        ("I'll draft it tonight.", "Inès"),
        ("Priya will send the slides.", "Priya"),
        ("Il faut relancer le traiteur.", ""),
        ("Alors, tu envoies le devis ?", ""),
    ],
)
def test_responsable(phrase, qui):
    assert responsable(phrase, "Inès") == qui


def test_responsable_jamais_collectif():
    assert responsable("Je m'en occupe.", "Participants") == ""


def test_risque():
    assert est_risque("Il y a un gros risque de retard sur les photos.")
    assert est_risque("I'm worried the supplier could miss the date.")
    assert not est_risque("Il n'y a aucun risque de ce côté-là.")
    assert not est_risque("Est-ce qu'il y a un risque sur la date ?")


def test_langue():
    assert langue_de(["On se voit demain pour en parler avec les autres."]) == "fr"
    assert langue_de(["We should talk about this with the others tomorrow."]) == "en"


@pytest.mark.parametrize(
    ("phrase", "dite"),
    [
        ("Je vous envoie demain le compte rendu du 12 septembre.", ""),
        ("On garde le devis reçu le 3 septembre.", "le 3 septembre"),
    ],
)
def test_deux_dates_ou_date_passee_restent_vides(phrase, dite):
    assert echeance_dite(phrase) == dite
    assert not echeance_date(dite, "2026-10-05")


@pytest.mark.parametrize("phrase", ["Demain, tu envoies le devis à Noé.", "Vendredi, tu envoies le devis ?"])
def test_un_jour_n_est_pas_un_responsable(phrase):
    assert responsable(phrase, "Camille") == ""
