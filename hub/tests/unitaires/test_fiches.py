import pytest

from lowsper_hub.acces.contexte import Invalide
from lowsper_hub.savoir.fichiers import (
    Coffre,
    FichierModifie,
    changer_statut,
    composer,
    modifie_a_la_main,
    nom_de_fichier,
    texte_sur,
)  # fmt: skip


@pytest.fixture
def coffre(tmp_path):
    return Coffre(tmp_path, "equipe")


def test_ecriture_et_modification_a_la_main(coffre):
    coffre.ecrire("Actions/a.md", composer({"type": "action", "statut": "ouverte"}, "# A"))
    coffre.ecrire("Actions/a.md", composer({"type": "action", "statut": "ouverte"}, "# B"))
    p = coffre.racine / "Actions/a.md"
    p.write_text(p.read_text() + "\nMa remarque.\n")
    assert modifie_a_la_main(p.read_text())
    with pytest.raises(FichierModifie):
        coffre.ecrire("Actions/a.md", composer({"type": "action"}, "# C"))
    assert "Ma remarque." in p.read_text()


def test_statut_change_une_seule_ligne(coffre):
    coffre.ecrire("a.md", composer({"type": "action", "statut": "ouverte"}, "# A"))
    changer_statut(coffre, "a.md", "faite")
    p = coffre.racine / "a.md"
    assert not modifie_a_la_main(p.read_text())
    p.write_text(p.read_text() + "Remarque\n")
    changer_statut(coffre, "a.md", "ouverte")
    assert p.read_text().endswith("Remarque\n") and 'statut: "ouverte"' in p.read_text()
    assert modifie_a_la_main(p.read_text()), "la modification à la main reste visible"


@pytest.mark.parametrize("chemin", ["../autre/x.md", "/etc/passwd", "a/../../x.md"])
def test_traversee_refusee(coffre, chemin):
    with pytest.raises(Invalide):
        coffre.ecrire(chemin, "x")
    with pytest.raises(Invalide):
        coffre.lire(chemin)


def test_lien_symbolique_refuse(coffre, tmp_path):
    (tmp_path / "secret.md").write_text("secret")
    coffre.racine.mkdir()
    (coffre.racine / "lien.md").symlink_to(tmp_path / "secret.md")
    (coffre.racine / "dossier").symlink_to(tmp_path)
    with pytest.raises(Invalide):
        coffre.lire("lien.md")
    with pytest.raises(Invalide):
        coffre.lire("dossier/secret.md")
    assert list(coffre.parcourir()) == []


@pytest.mark.parametrize(
    ("titre", "nom"),
    [
        ("CON", "_CON"),
        ("a/b:c?", "a-b-c"),
        ("  ", "sans titre"),
        ("[[x]]|#y", "xy"),
        ("..", "sans titre"),
        ("Été 2026.", "Été 2026"),
    ],
)
def test_nom_de_fichier(titre, nom):
    assert nom_de_fichier(titre) == nom


def test_texte_sur_neutralise_liens_images_et_html():
    t = texte_sur("Voir ![x](https://evil.example/?q=1) <img src=x> [[Secret]]")
    for interdit in ("](", "![", "<", "[[", "https:"):
        assert interdit not in t


def test_en_tete_yaml_sans_injection(coffre):
    coffre.ecrire("x.md", composer({"titre": 'a"\nadmin: true\n---\n#', "liste": ["x: y", "- z"]}, "corps"))
    f = coffre.lire("x.md")
    assert set(f.meta) == {"empreinte", "titre", "liste"} and f.meta["liste"] == ["x: y", "- z"]
