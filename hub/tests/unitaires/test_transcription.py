import numpy as np

from lowsper_hub.transcription.filtres import est_une_invention, sans_repetition
from lowsper_hub.transcription.moteur import MORCEAU_S, Segment, en_repliques, morceaux


def test_inventions_connues():
    for t in (
        "Sous-titres réalisés par la communauté d'Amara.org",
        "Merci d'avoir regardé cette vidéo !",
        "...",
        "Euh, bah.",
    ):
        assert est_une_invention(t, 5), t
    assert est_une_invention("Merci.", 0.8)
    assert not est_une_invention("Merci.", 3)
    assert not est_une_invention("Merci d'envoyer le devis.", 1)


def test_repetitions():
    assert sans_repetition("on y va on y va on y va, c'est bon") == "on y va, c'est bon"
    assert sans_repetition("il y a combien, il y a combien de temps") == "il y a combien, il y a combien de temps"
    assert sans_repetition("non non") == "non non"


def test_coupes_dans_le_silence_et_reproductibles():
    son = (np.random.default_rng(1).normal(0, 3000, 16000 * 700)).astype(np.int16)
    son[16000 * 285 : 16000 * 287] = 0
    a = morceaux(son)
    assert a == morceaux(son)
    assert a[0][0] == 0 and a[-1][1] == len(son)
    assert all(x[1] == y[0] for x, y in zip(a, a[1:], strict=False))
    assert 285 <= a[0][1] / 16000 <= 287
    assert all(f - d <= MORCEAU_S * 16000 for d, f in a)


def test_repliques_decalees_et_regroupees():
    r = en_repliques([Segment(0, 2, "Bonjour."), Segment(2.5, 4, "On commence."), Segment(8, 9, "Voilà.")], 300)
    assert [(x.debut, x.texte) for x in r] == [(300, "Bonjour. On commence."), (308, "Voilà.")]
