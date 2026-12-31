"""Rapprochements entre réunions et passages oubliés : des règles simples, sur des phrases inventées."""

import pytest

from lowsper_hub.extraction import oublis
from lowsper_hub.savoir import liens


def fiche(titre, date, type="decision", rid=None, statut="", projet="Nord"):
    return {
        "titre": titre, "date": date, "type": type, "statut": statut, "projet": projet, "chemin": f"{date} {titre}",
        "reunion_id": rid or date,
    }  # fmt: skip


def test_une_decision_recente_sur_le_meme_sujet_est_rapprochee():
    d = [
        fiche("On ouvre l'atelier le 12 octobre.", "2026-09-07"),
        fiche("On garde le fournisseur de peinture actuel.", "2026-09-07"),
        fiche("Finalement, on ouvre l'atelier le 9 novembre.", "2026-10-05"),
    ]
    (r,) = liens.remplacements(d)
    assert (r["ancienne"]["titre"], r["nouvelle"]["titre"]) == (d[0]["titre"], d[2]["titre"])
    # Déjà remplacée, autre projet, même réunion : rien à demander
    assert not liens.remplacements([{**d[0], "statut": "remplacee"}, d[2]])
    assert not liens.remplacements([{**d[0], "projet": "Sud"}, d[2]])
    assert not liens.remplacements([{**d[0], "reunion_id": "x", "date": "2026-10-05"}, d[2]])


def test_un_report_de_date_vise_la_derniere_date_du_projet():
    d = [
        fiche("Alors on ouvre le 9 novembre.", "2026-09-28"),
        fiche("On décale l'ouverture au 23 novembre.", "2026-10-19"),
    ]
    assert len(liens.remplacements(d)) == 1
    assert not liens.remplacements([{**d[0], "projet": ""}, {**d[1], "projet": ""}])
    assert not liens.remplacements([{**d[0], "titre": "Alors on ouvre la fenêtre."}, d[1]])


def test_une_decision_repond_a_une_question_ouverte():
    q = fiche("Qui va encadrer l'équipe du Nord ?", "2026-09-14", "question", statut="ouverte")
    d = [fiche("On retient Oriane pour encadrer le Nord.", "2026-09-28"), fiche("On garde le camion.", "2026-10-05")]
    assert [r["decision"] for r in liens.reponses([q], d)] == [d[0]]
    assert not liens.reponses([{**q, "date": "2026-10-01"}], d), "une réponse vient après la question"


def test_un_seul_mot_commun_ne_rapproche_pas():
    d = [fiche("On repeint l'atelier en vert.", "2026-09-07"), fiche("On ferme l'atelier en août.", "2026-10-05")]
    assert not liens.remplacements(d)


@pytest.mark.parametrize(
    "phrase, attendu",
    [
        ("J'ai envoyé le devis de la peinture mardi.", True),
        ("Le devis de la peinture est parti, c'est fait.", True),
        ("Noé a bien envoyé le devis peinture.", True),
        ("Le devis de la peinture n'est pas envoyé.", False),
        ("Il faut envoyer le devis de la peinture.", False),
        ("Le devis de la peinture est envoyé ?", False),
        ("J'ai envoyé les photos.", False),
    ],
)
def test_promesse_peut_etre_tenue(phrase, attendu):
    a = fiche("J'envoie le devis de la peinture vendredi.", "2026-09-07", "action")
    assert bool(liens.annonce(a, [{"texte": phrase}], {})) is attendu


def test_en_anglais_aussi():
    a = fiche("I will send the paint quote on Friday.", "2026-09-07", "action")
    assert liens.annonce(a, [{"texte": "I sent the paint quote yesterday."}], {})
    assert not liens.annonce(a, [{"texte": "I haven't sent the paint quote."}], {})


def test_ce_qui_revient():
    q = [
        fiche("Qui paie la garantie du cadre ?", "2026-09-07", "question", statut="ouverte"),
        fiche("Et la garantie du cadre, qui la paie ?", "2026-10-05", "question", statut="ouverte"),
        fiche("Où range-t-on les casques ?", "2026-10-05", "question", statut="ouverte"),
    ]
    assert [len(g) for g in liens.recurrences(q)] == [2]
    assert not liens.recurrences([{**q[0], "statut": "faite"}, q[1]])


@pytest.mark.parametrize(
    "phrase",
    [
        "Le chauffe-eau ne tient plus la journée entière.",
        "If the pump goes over the weekend, we lose the whole batch.",
        "On rend plus les clés après vingt heures, point.",
        "Et la salle du fond, elle ferme à quelle heure ?",
        "Il faut que j'y retourne, la voisine avait dit de repasser au printemps.",
    ],
)
def test_oubli_montre_quand_la_langue_est_orale(phrase):
    r = [(0.0, "Noé", phrase), (4.0, "Inès", "Il fait beau ce matin sur le port.")]
    assert [x["texte"] for x in oublis.chercher(r, [])] == [phrase]


def test_oublis_au_plus_huit_et_jamais_ce_qui_est_retenu():
    phrases = [f"Il faut prévenir le voisin numéro {i} avant lundi." for i in range(12)]
    r = [(0.0, "Noé", " ".join(phrases)), (5.0, "Inès", "Il fait beau. On avait décidé de repeindre l'an dernier.")]
    trouves = oublis.chercher(r, [phrases[0]])
    assert len(trouves) == 8 and phrases[0] not in [x["texte"] for x in trouves]
    assert all(x["rang"] == 0 and x["texte"] in r[0][2] for x in trouves)
