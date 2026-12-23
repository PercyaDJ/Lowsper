"""Pannes et simultanéité : rien ne se perd, rien ne reste, et ce qui manque est dit.

Chaque test reproduit un défaut trouvé en relecture et corrigé.
"""

import hashlib
import os
import sqlite3
import threading
import wave
from pathlib import Path

import numpy as np
import pytest
from aides import FauxMoteur, envoyer, note

from lowsper_hub.acces import comptes, reunions
from lowsper_hub.acces.contexte import Invalide
from lowsper_hub.ingestion import audio
from lowsper_hub.travailleur import Travailleur

LIGNES = [("Camille", "On part sur la version deux, c'est décidé."), ("Noé", "Je m'en occupe vendredi, sans faute.")]


@pytest.fixture
def lieu(hub):
    a = hub.admin()
    return hub, a, a("POST", "/espaces", 201, json={"nom": "Équipe"})["id"]


def h(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def son(chemin, secondes, frequence=16000) -> bytes:
    with wave.open(str(chemin), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(frequence)
        w.writeframes((8000 * np.sin(np.arange(int(secondes * frequence)) / 9)).astype(np.int16).tobytes())
    return chemin.read_bytes()


def sons(hub) -> list[str]:
    return sorted(p.name for p in hub.cfg.audio.iterdir())


def insister(hub, fois=5) -> None:
    """Fait passer tous les essais d'une tâche, sans attendre les délais."""
    for _ in range(fois):
        hub.travailler()
        hub.c.execute("UPDATE taches SET pas_avant=0")


def liste(a, eid):
    return a("GET", f"/espaces/{eid}/reunions", 200)["reunions"]


def surveiller(hub, a, eid):
    d = hub.cfg.notes / "E"
    d.mkdir()
    a("PUT", f"/espaces/{eid}/reglages", 204, json={"dossier_notes": "E"})
    return d


def test_fin_d_envoi_simultanee_ne_perd_pas_le_son(lieu):
    hub, a, eid = lieu
    for _ in range(20):
        d = os.urandom(2000)
        e = a("POST", f"/espaces/{eid}/envois", 201, json={"nom": "a.wav", "genre": "audio", "taille": len(d)})["id"]
        a("PUT", f"/envois/{e}/morceaux/0", 200, content=d, headers={"X-Empreinte": h(d)})
        corps = {"empreinte": h(h(d).encode())}
        fils = [
            threading.Thread(target=lambda e=e, corps=corps: a("POST", f"/envois/{e}/fin", json=corps))
            for _ in range(2)
        ]
        for f in fils:
            f.start()
        for f in fils:
            f.join()
        assert (hub.cfg.audio / e).exists()


def test_fin_rejouee_apres_un_doublon(lieu, tmp_path):
    hub, a, eid = lieu
    d = son(tmp_path / "a.wav", 3)
    un = envoyer(a, eid, "a.wav", d, "audio")
    hub.travailler()
    deux = envoyer(a, eid, "a.wav", d, "audio")
    r = a("POST", f"/envois/{deux['envoi']}/fin", 200, json={"empreinte": h(h(d).encode())})
    assert r["reunion_id"] == un["reunion_id"] and sons(hub) == []


@pytest.mark.parametrize("cas", ["nombre géant", "nom en Latin-1", "caractère impossible"])
def test_une_note_absurde_n_arrete_ni_la_purge_ni_les_autres(lieu, cas):
    hub, a, eid = lieu
    d = surveiller(hub, a, eid)
    texte, nom = note("X", LIGNES), d / "a.md"
    if cas == "nombre géant":
        texte = texte.replace("---\n", "---\nduree: 1" + "0" * 400 + "\n", 1)
    elif cas == "caractère impossible":
        texte = texte.replace("---\n", '---\nprojet: "\\ud800"\n', 1).replace('projet: ""\n', "")
    else:
        nom = Path(os.fsdecode(os.fsencode(d) + b"/R\xe9union.md"))
    nom.write_text(texte)
    bonne = d / "z.md"
    bonne.write_text(note("Bonne", LIGNES[::-1]))
    vieux = hub.cfg.audio / "vieux"
    vieux.write_bytes(b"x")
    for p in (nom, bonne, vieux):
        os.utime(p, (1, 1))
    hub.travailleur.entretenir(hub.c)
    assert sons(hub) == []
    assert "Bonne" in [r["titre"] for r in liste(a, eid)]


def test_la_purge_a_lieu_meme_si_la_surveillance_tombe(lieu, monkeypatch):
    hub, _, _ = lieu
    vieux = hub.cfg.audio / "vieux"
    vieux.write_bytes(b"x")
    os.utime(vieux, (1, 1))
    monkeypatch.setattr(hub.travailleur._surveillance, "passer", lambda c: 1 / 0)
    hub.travailleur.entretenir(hub.c)
    assert sons(hub) == []


def test_decodage_interrompu_refuse_et_son_garde(lieu, tmp_path, monkeypatch):
    """Disque plein simulé : ffmpeg écrit un début, puis sort en erreur."""
    hub, a, eid = lieu
    vrai = audio.subprocess.run

    def plein(*args, **k):
        r = vrai(*args, **k)
        r.returncode = 1
        return r

    monkeypatch.setattr(audio.subprocess, "run", plein)
    r = envoyer(a, eid, "a.wav", son(tmp_path / "a.wav", 3), "audio")
    hub.travailler()
    x = a("GET", f"/reunions/{r['reunion_id']}", 200)
    assert (x["etat"], x["erreur"]) == ("echec", "audio_interrompu") and sons(hub) == [r["envoi"]]
    monkeypatch.undo()
    a("POST", f"/reunions/{r['reunion_id']}/relancer", 204)
    hub.travailler()
    assert a("GET", f"/reunions/{r['reunion_id']}", 200)["etat"] == "prete"


def test_sans_jeton_aucun_calcul_couteux(lieu, monkeypatch):
    hub, _, _ = lieu
    monkeypatch.setattr(comptes, "_hacher", lambda mot: pytest.fail("calcul avant le contrôle du jeton"))
    for f in (
        lambda: comptes.activer(hub.c, "faux", "un mot de passe fictif"),
        lambda: comptes.creer_premier_admin(hub.c, "faux", "x", "X", "un mot de passe fictif"),
    ):
        with pytest.raises(Invalide):
            f()


def test_calculs_de_mot_de_passe_bornes(monkeypatch):
    """Pas plus de deux calculs Argon2 (64 Mo chacun) en même temps."""
    actifs, maximum, verrou = 0, 0, threading.Lock()

    class Lent:
        def hash(self, mot):
            nonlocal actifs, maximum
            with verrou:
                actifs += 1
                maximum = max(maximum, actifs)
            threading.Event().wait(0.02)
            with verrou:
                actifs -= 1
            return "x"

    monkeypatch.setattr(comptes, "_HACHEUR", Lent())
    fils = [threading.Thread(target=comptes._hacher, args=("un mot de passe fictif",)) for _ in range(12)]
    for f in fils:
        f.start()
    for f in fils:
        f.join()
    assert maximum == 2


def test_reunion_supprimee_absente_du_fichier_de_la_base(lieu):
    hub, a, eid = lieu
    lignes = [("Camille", "Le dossier Xylophonard est décidé pour vendredi.")]
    envoyer(a, eid, "a.md", note("Point", lignes).encode(), "note")
    hub.travailler()
    a("DELETE", f"/reunions/{liste(a, eid)[0]['id']}", 204)
    hub.c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    contenu = hub.cfg.base.read_bytes().lower()
    assert b"xylophonard" not in contenu and b"ylophonar" not in contenu


def test_note_supprimee_ne_revient_pas_au_redemarrage(lieu):
    hub, a, eid = lieu
    p = surveiller(hub, a, eid) / "a.md"
    p.write_text(note("Confidentiel", LIGNES))
    os.utime(p, (1, 1))
    hub.travailleur.entretenir(hub.c)
    hub.travailler()
    a("DELETE", f"/reunions/{liste(a, eid)[0]['id']}", 204)
    Travailleur(hub.cfg, None, FauxMoteur).entretenir(hub.c)
    assert liste(a, eid) == []
    # Déposée à la main, elle revient : c'est un choix
    envoyer(a, eid, "a.md", p.read_bytes(), "note")
    hub.travailler()
    assert len(liste(a, eid)) == 1


def test_deux_notes_du_meme_nom_font_deux_reunions(lieu):
    hub, a, eid = lieu
    envoyer(a, eid, "reunion.md", note("Budget", LIGNES).encode(), "note")
    envoyer(a, eid, "reunion.md", note("Recrutement", LIGNES[::-1]).encode(), "note")
    hub.travailler()
    assert sorted(r["titre"] for r in liste(a, eid)) == ["Budget", "Recrutement"]


def test_erreur_passagere_pendant_un_import(lieu, monkeypatch):
    hub, a, eid = lieu
    r = envoyer(a, eid, "a.md", note("X", LIGNES).encode(), "note")
    vrai, n = reunions.enregistrer, [0]

    def une_fois(*x):
        n[0] += 1
        if n[0] == 1:
            raise sqlite3.OperationalError("database is locked")
        return vrai(*x)

    monkeypatch.setattr(reunions, "enregistrer", une_fois)
    insister(hub)
    assert a("GET", f"/envois/{r['envoi']}", 200)["reunion_id"] == liste(a, eid)[0]["id"]
    assert sons(hub) == []


def test_import_impossible_est_dit(lieu, monkeypatch):
    hub, a, eid = lieu
    r = envoyer(a, eid, "a.md", note("X", LIGNES).encode(), "note")
    monkeypatch.setattr(reunions, "enregistrer", lambda *x: 1 / 0)
    insister(hub)
    assert a("GET", f"/envois/{r['envoi']}", 200)["erreur"] == "erreur_interne" and sons(hub) == []


def test_tous_les_envois_d_une_reunion_sont_effaces(lieu, tmp_path):
    hub, a, eid = lieu
    d = son(tmp_path / "a.wav", 3)

    class Panne(FauxMoteur):
        def transcrire(self, *x):
            raise RuntimeError

    hub.travailleur._moteur = Panne()
    r = envoyer(a, eid, "a.wav", d, "audio")
    insister(hub, 4)
    envoyer(a, eid, "a.wav", d, "audio")
    assert len({s.split(".")[0] for s in sons(hub)}) == 2
    hub.travailleur._moteur = FauxMoteur()
    hub.travailler()
    assert a("GET", f"/reunions/{r['reunion_id']}", 200)["etat"] == "prete" and sons(hub) == []


def test_arret_juste_apres_l_effacement_du_son(lieu, tmp_path, monkeypatch):
    hub, a, eid = lieu
    r = envoyer(a, eid, "a.wav", son(tmp_path / "a.wav", 3), "audio")

    class Mort(BaseException):
        pass

    vrai = Travailleur._effacer

    def tuer(soi, envoi):
        vrai(soi, envoi)
        raise Mort

    monkeypatch.setattr(Travailleur, "_effacer", tuer)
    with pytest.raises(Mort):
        hub.travailler()
    monkeypatch.undo()
    hub.c.execute("UPDATE taches SET bail=0")
    hub.travailler()
    assert a("GET", f"/reunions/{r['reunion_id']}", 200)["etat"] == "prete"


def test_texte_incomplet_est_signale_puis_complete(lieu, tmp_path):
    hub, a, eid = lieu
    n = [0]

    class Expire(FauxMoteur):
        def transcrire(self, *x):
            n[0] += 1
            if n[0] == 2:
                hub.c.execute("UPDATE envois SET cree_le=0")
                hub.travailleur.purger(hub.c)
            return super().transcrire(*x)

    hub.travailleur._moteur = Expire()
    d = son(tmp_path / "a.wav", 1000, 2000)
    rid = envoyer(a, eid, "a.wav", d, "audio")["reunion_id"]
    hub.travailler()
    assert a("GET", f"/reunions/{rid}", 200)["erreur"] == "audio_expire"
    a("POST", f"/reunions/{rid}/relancer", 204)
    hub.travailler()
    x = a("GET", f"/reunions/{rid}", 200)
    assert (x["etat"], x["erreur"]) == ("prete", "texte_incomplet")
    # Le même son renvoyé reprend où la transcription s'était arrêtée
    envoyer(a, eid, "a.wav", d, "audio")
    hub.travailler()
    y = a("GET", f"/reunions/{rid}", 200)
    assert (y["etat"], y["erreur"]) == ("prete", None) and len(y["repliques"]) > len(x["repliques"])


@pytest.mark.parametrize("date", ["2026-02-31", "2026-13-01"])
def test_date_impossible(lieu, date):
    hub, a, eid = lieu
    envoyer(a, eid, "a.md", note("X", LIGNES, date=date).encode(), "note")
    hub.travailler()
    r = liste(a, eid)[0]
    assert (r["etat"], r["date"]) == ("prete", None)
    refus = a("PATCH", f"/reunions/{r['id']}", json={"titre": "X", "date": date, "projet": ""})
    assert refus.status_code == 422 and refus.json()["erreur"] == "date_invalide"


def test_erreur_imprevue_garde_les_entetes_et_se_tait(lieu, monkeypatch, caplog):
    _, a, eid = lieu
    monkeypatch.setattr(reunions, "lister", lambda *x: (_ for _ in ()).throw(RuntimeError("texte de réunion")))
    r = a("GET", f"/espaces/{eid}/reunions")
    assert r.status_code == 500 and r.json()["erreur"] == "erreur_interne"
    assert "default-src 'none'" in r.headers["content-security-policy"] and r.headers["cache-control"] == "no-store"
    assert "texte de réunion" not in caplog.text
    assert a("GET", "/journal", params={"avant": "1" + "0" * 30}).status_code == 422
