"""La colonne écrite par savoir.suivre() vient d'une liste fermée (decision.md §80)."""

from types import SimpleNamespace

import pytest

from lowsper_hub.acces import savoir
from lowsper_hub.acces.contexte import Invalide


@pytest.mark.parametrize("champ", ["chemin", "espace_id", "projet=''; --", ""])
def test_colonne_hors_liste_refusee(champ):
    ctx = SimpleNamespace(exiger=lambda *_: None)
    with pytest.raises(Invalide, match="contenu_invalide"):
        savoir.suivre(None, ctx, "r", "e", champ, "a", "b")
