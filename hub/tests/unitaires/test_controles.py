import pytest

from lowsper_hub.agents.controles import ancree

S = ["Camille : On garde le fournisseur actuel et on signe avant le 15 octobre pour 12 000 euros."]


def test_phrase_fidele():
    assert ancree("Camille garde le fournisseur actuel.", S) is None


@pytest.mark.parametrize(
    ("phrase", "code"),
    [
        ("La signature aura lieu avant le 16 octobre.", "nombre"),
        ("On signe en novembre.", "date_ou_nombre"),
        ("Le fournisseur Durandal est gardé.", "nom"),
        ("On ne garde pas le fournisseur actuel.", "negation"),
        ("On garde le fournisseur car il est rapide.", "mot_absent"),
    ],
)
def test_invention_refusee(phrase, code):
    assert ancree(phrase, S) == code


def test_une_phrase_tient_dans_une_seule_source():
    assert ancree("Camille signe pour 15 000 euros.", ["Camille : On signe le 15 octobre pour 12 000 euros."])
    s = ["Camille : On garde le fournisseur actuel.", "Noé : On ne change pas la date."]
    assert ancree("On ne garde pas le fournisseur actuel.", s)
    assert ancree("Noé garde le fournisseur actuel.", s)
    assert not ancree("Camille garde le fournisseur actuel.", s)
