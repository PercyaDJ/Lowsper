from types import SimpleNamespace

import numpy as np
from aides import FaussesVoix

from lowsper_hub.transcription import voix
from lowsper_hub.transcription.filtres import est_une_invention, sans_repetition
from lowsper_hub.transcription.moteur import (
    MORCEAU_S,
    Segment,
    Whisper,
    completer,
    en_repliques,
    morceaux,
    remonter,
    reunir,
    trous,
)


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


def test_son_presque_muet_remonte_et_son_normal_intact():
    t = np.arange(16000 * 3) / 16000
    voix_ = np.sin(2 * np.pi * 200 * t).astype(np.float32)
    normal = voix_ * 0.1
    assert remonter(normal) is normal
    faible = remonter(voix_ * 0.002)
    assert faible.dtype == np.float32
    assert 0.05 < np.abs(faible).max() <= 1
    # Le gain est borné : un souffle ne devient pas un vacarme
    assert np.abs(remonter(voix_ * 1e-5)).max() < 0.002
    for vide in (np.zeros(16000, np.float32), np.zeros(10, np.float32)):
        assert remonter(vide) is vide


def test_voix_breve_dans_un_long_silence_jamais_saturee():
    rng = np.random.default_rng(0)
    t = np.arange(16000 * 4) / 16000
    son = rng.normal(0, 0.0005, 16000 * 300).astype(np.float32)
    son[16000 * 100 : 16000 * 104] += (0.1 * np.sin(2 * np.pi * 200 * t)).astype(np.float32)
    assert remonter(son) is son, "une voix normale, quatre secondes sur cinq minutes, n'est pas un son muet"
    remonte = remonter(son * 0.01)
    assert remonte is not son and np.abs(remonte).max() <= 0.901, "remonté sans écrêter"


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
    s = [Segment(0, 2, "Bonjour."), Segment(2.5, 4, "On commence."), Segment(8, 9, "Voilà.")]
    r = reunir(en_repliques(s, 300))
    assert [(x.debut, x.texte) for x in r] == [(300, "Bonjour. On commence."), (308, "Voilà.")]


def test_une_replique_par_phrase_quand_les_mots_sont_dates():
    mots = ((0.0, 0.4, " On"), (0.4, 0.9, " valide."), (1.0, 1.3, " Je"), (1.3, 2.0, " l'envoie."))
    r = en_repliques([Segment(0, 2, "On valide. Je l'envoie.", mots)], 10)
    assert [(x.debut, x.fin, x.texte) for x in r] == [(10.0, 10.9, "On valide."), (11.0, 12.0, "Je l'envoie.")]
    # Le texte a été nettoyé : les mots ne correspondent plus, le segment reste entier
    assert len(en_repliques([Segment(0, 2, "On valide.", mots)], 0)) == 1


def _dit(debut, fin):
    mots = tuple((debut + i / 2, debut + i / 2 + 0.4, " mot") for i in range(int((fin - debut) * 2)))
    return Segment(debut, fin, "".join(m for *_, m in mots).strip(), mots)


def test_passage_parle_sans_texte_retrouve():
    paroles = [(0, 5), (8, 14), (15, 20), (30, 34)]
    assert trous(paroles, [_dit(0, 5), _dit(8, 14), _dit(15, 20), _dit(30, 34)]) == []
    # Deux phrases sautées de suite : un seul passage. Un blanc d'une seconde n'en est pas un
    [(d, f)] = trous(paroles, [_dit(0, 5), _dit(30, 34)])
    assert (d, f) == (8, 20)
    assert trous([(0, 5), (5.5, 6.8)], [_dit(0, 5)]) == []
    # Un seul mot étiré sur tout le passage ne le couvre pas
    etire = Segment(0, 20, "Merci.", ((0.0, 20.0, " Merci."),))
    assert trous([(0, 20)], [etire]) == [(2.0, 20)]
    # Un long passage est relu par fenêtres que Whisper lit en une fois
    assert all(f - d <= 25 for d, f in trous([(i * 5, i * 5 + 4) for i in range(20)], [_dit(200, 204)]))


def test_passage_saute_relu_une_fois_et_remis_a_sa_place():
    son, lus = np.zeros(16000 * 34, np.float32), []

    def lire(x):
        lus.append(len(x) / 16000)
        return [Segment(0.3, 2, "Phrase sautée.", ((0.3, 1.0, " Phrase"), (1.0, 2.0, " sautée.")))]

    r = completer([_dit(0, 5), _dit(30, 34)], [(0, 5), (8, 14), (30, 34)], son, lire)
    assert [round(s.debut, 2) for s in r] == [0, 8, 30]
    assert r[1].mots[0][0] == 8.0
    assert len(lus) == 1 and abs(lus[0] - 6.6) < 0.01
    # Rien ne manque : rien n'est relu
    complet = [_dit(0, 5)]
    assert completer(complet, [(0, 5)], son, lire) is complet and len(lus) == 1


def test_passage_retrouve_au_milieu_d_un_segment_reste_dans_l_ordre():
    enjambe = Segment(
        0, 22, "Bonjour. On livre.", ((0.0, 5.8, " Bonjour."), (20.0, 20.5, " On"), (20.5, 22.0, " livre."))
    )
    lu = [Segment(0, 3, "Budget refusé.", ((0.0, 1.0, " Budget"), (1.0, 3.0, " refusé.")))]
    son = np.zeros(16000 * 23, np.float32)
    r = en_repliques(completer([enjambe], [(0, 1), (6, 12), (20, 22)], son, lambda x: lu), 0)
    assert [x.texte for x in r] == ["Bonjour.", "Budget refusé.", "On livre."]
    assert all(x.debut <= x.fin for x in r) and [x.debut for x in r] == sorted(x.debut for x in r)


def test_bloc_entier_sans_texte_relu_par_fenetres():
    fenetres = trous([(0, 120)], [])
    assert fenetres[0][0] == 0 and fenetres[-1][1] == 120
    assert all(0 < f - d <= 25 for d, f in fenetres)
    assert len(completer([], [(0, 10)], np.zeros(16000 * 10, np.float32), lambda x: [_dit(0, 9)])) == 1


def test_relecture_stricte_et_boucles_ecartees():
    demandes = []

    class Modele:
        def transcribe(self, son, **k):
            demandes.append(k.get("temperature"))
            dits = [("Une vraie phrase.", 0.9), ("un jeu, un jeu, un jeu", 2.9)]
            segments = [SimpleNamespace(start=0, end=1, text=x, words=[], compression_ratio=c) for x, c in dits]
            return segments, SimpleNamespace(language="fr")

    w = Whisper.__new__(Whisper)
    w._modele = Modele()
    # Première lecture : Whisper garde ses propres essais, et le Hub ses filtres habituels
    assert len(w._lire(None, "fr", "")[0]) == 2
    assert [s.texte for s in w._lire(None, "fr", "", relecture=True)[0]] == ["Une vraie phrase."]
    assert demandes == [None, 0]


def _son(tours):
    t = np.arange(16000 * 4) / 16000
    return (np.concatenate([np.sin(2 * np.pi * f * t) for f in tours]) * 8000).astype(np.int16)


def test_voix_separees_dans_l_ordre_d_apparition():
    paroles = [(i * 4 + 0.2, i * 4 + 3.6) for i in range(6)]
    assert voix.attribuer(FaussesVoix(), _son([200, 400, 200, 700, 400, 700]), paroles) == [1, 2, 1, 3, 2, 3]
    assert voix.attribuer(FaussesVoix(), _son([200] * 6), paroles) == [1] * 6
    assert voix.attribuer(FaussesVoix(), np.zeros(16000 * 24, np.int16), paroles) == [1] * 6
    assert voix.attribuer(FaussesVoix(), _son([200]), [(0.1, 0.3)]) == [1]


def test_une_phrase_tres_courte_prend_la_voix_voisine():
    son = _son([200, 400, 200, 400])
    paroles = [(0.2, 3.6), (4.2, 7.6), (7.65, 7.9), (8.2, 11.6), (12.2, 15.6)]
    assert voix.attribuer(FaussesVoix(), son, paroles) == [1, 2, 2, 1, 2]


def test_une_abreviation_ne_coupe_pas_la_phrase():
    mots = ((0, 0.3, " Voir"), (0.3, 0.5, " avec"), (0.5, 0.7, " M."), (0.7, 1.5, " Exemple"), (1.5, 2.0, " demain."))
    r = en_repliques([Segment(0, 2, "Voir avec M. Exemple demain.", mots)], 0)
    assert [x.texte for x in r] == ["Voir avec M. Exemple demain."]


def test_voix_bornees_en_temps():
    """Quatre heures de réunion : le regroupement reste de l'ordre de la minute."""
    n = 7000
    hasard = np.random.default_rng(1)
    centres = voix._norme(hasard.normal(size=(5, 256)))
    qui = np.repeat(hasard.integers(0, 5, n // 5), 5)
    traits = voix._norme(centres[qui] + hasard.normal(size=(n, 256)) * 0.03)
    bornes = np.stack([np.arange(n) * 2.0, np.arange(n) * 2.0 + 2], axis=1)
    groupes = voix.regrouper(bornes, traits)
    assert len(set(groupes)) == 5
    assert all(len({g for g, q in zip(groupes, qui, strict=True) if q == p}) == 1 for p in range(5))
