import sqlite3

import pytest

from lowsper_hub.journal import chaine


def test_chaine_intacte_puis_alteree(hub):
    hub.admin()
    c = hub.c
    v = chaine.verifier(c)
    assert v.intact and v.lignes >= 3
    with pytest.raises(sqlite3.IntegrityError):
        c.execute("UPDATE journal SET acteur='autre'")
    with pytest.raises(sqlite3.IntegrityError):
        c.execute("DELETE FROM journal")
    # Un attaquant qui contrôle le fichier retire les verrous : le chaînage le voit
    c.execute("DROP TRIGGER journal_fige_maj")
    c.execute("DROP TRIGGER journal_fige_sup")
    c.execute("UPDATE journal SET acteur='autre' WHERE id=2")
    assert chaine.verifier(c).premiere_erreur == 2


def test_lignes_retirees_a_la_fin(hub):
    hub.admin()
    tete = chaine.verifier(hub.c).tete
    hub.c.execute("DROP TRIGGER journal_fige_sup")
    hub.c.execute("DELETE FROM journal WHERE id=(SELECT max(id) FROM journal)")
    assert not chaine.verifier(hub.c).intact, "la base se souvient du dernier numéro donné"
    hub.c.execute("UPDATE sqlite_sequence SET seq=(SELECT max(id) FROM journal) WHERE name='journal'")
    assert chaine.verifier(hub.c).intact, "indétectable sans l'empreinte notée ailleurs"
    v = chaine.verifier(hub.c, tete)
    assert not v.intact and not v.tete_connue
