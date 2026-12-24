"""Son : sept formats, bornes, reprise après arrêt brutal, et surtout effacement, succès comme échec."""

import os
import subprocess
import sys
import textwrap
import time
import wave
from pathlib import Path

import numpy as np
import pytest
from aides import FauxMoteur, Instance, envoyer

from lowsper_hub.acces import base, taches
from lowsper_hub.acces.contexte import Contexte, Invalide
from lowsper_hub.ingestion import audio

EXEMPLES = Path(__file__).parents[3] / "tools/test/fixtures/import"


def son(chemin: Path, secondes: float, frequence: int = 16000) -> bytes:
    t = np.arange(int(secondes * frequence))
    with wave.open(str(chemin), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(frequence)
        w.writeframes((8000 * np.sin(t / 9)).astype(np.int16).tobytes())
    return chemin.read_bytes()


@pytest.fixture
def espace(hub):
    a = hub.admin()
    return hub, a, a("POST", "/espaces", 201, json={"nom": "Essai"})["id"]


def sons_restants(hub) -> list[str]:
    return sorted(p.name for p in hub.cfg.audio.iterdir())


@pytest.mark.parametrize("ext", ["wav", "mp3", "m4a", "aac", "ogg", "flac", "webm"])
def test_sept_formats(ext, tmp_path):
    duree = audio.decoder(EXEMPLES / f"extrait.{ext}", tmp_path / "s.pcm", 600)
    reference = audio.decoder(EXEMPLES / "extrait.wav", tmp_path / "r.pcm", 600)
    assert abs(duree - reference) < 0.3
    assert np.abs(np.fromfile(tmp_path / "s.pcm", np.int16)).max() > 1000


def test_fichiers_hostiles(tmp_path):
    sortie = tmp_path / "s.pcm"
    (tmp_path / "secret.txt").write_text("secret")
    for nom, contenu in {
        "vide.wav": b"",
        "bruit.mp3": os.urandom(50_000),
        # Listes de lecture qui feraient lire un autre fichier, ou une adresse
        "liste.m4a": f"#EXTM3U\n#EXTINF:1,\nfile://{tmp_path}/secret.txt\n".encode(),
        "concat.wav": f"ffconcat version 1.0\nfile '{EXEMPLES}/extrait.wav'\n".encode(),
        "reseau.webm": b"#EXTM3U\n#EXTINF:1,\nhttp://127.0.0.1:1/x.wav\n",
    }.items():
        (tmp_path / nom).write_bytes(contenu)
        with pytest.raises(Invalide) as e:
            audio.decoder(tmp_path / nom, sortie, 60)
        assert e.value.code == "audio_illisible", nom
        sortie.unlink(missing_ok=True)


def test_duree_maximale(tmp_path, monkeypatch):
    son(tmp_path / "a.wav", 5)
    # Un arrêt automatique un peu en retard passe, un son vraiment trop long non
    assert audio.decoder(tmp_path / "a.wav", tmp_path / "s.pcm", 3) == pytest.approx(5)
    monkeypatch.setattr(audio, "MARGE_S", 1)
    assert audio.decoder(tmp_path / "a.wav", tmp_path / "s.pcm", 5) == pytest.approx(5)
    with pytest.raises(Invalide, match="audio_trop_long"):
        audio.decoder(tmp_path / "a.wav", tmp_path / "s.pcm", 3)


def test_audio_efface_des_la_transcription(espace, tmp_path):
    hub, a, eid = espace
    donnees = son(tmp_path / "a.wav", 12)
    r = envoyer(a, eid, "Point fictif.wav", donnees, "audio", date="2026-10-05")
    assert sons_restants(hub) == [r["envoi"]]
    hub.travailler()
    assert sons_restants(hub) == []
    reunion = a("GET", f"/reunions/{r['reunion_id']}", 200)
    assert (reunion["etat"], reunion["titre"], round(reunion["duree"])) == ("prete", "Point fictif", 12)
    assert {p["type"] for p in reunion["propositions"]} >= {"decision", "action"}
    # Le même son, déposé à nouveau : même réunion, rien gardé, pas de second calcul
    r2 = envoyer(a, eid, "autre nom.wav", donnees, "audio")
    assert (r2["reunion_id"], r2["issue"]) == (r["reunion_id"], "identique")
    assert sons_restants(hub) == [] and hub.travailler() == 0


def test_audio_efface_apres_un_echec_au_plus_tard_au_delai(espace, tmp_path):
    hub, a, eid = espace

    class Panne(FauxMoteur):
        def transcrire(self, *_):
            raise RuntimeError("contenu confidentiel")

    hub.moteur = Panne()
    r = envoyer(a, eid, "a.wav", son(tmp_path / "a.wav", 3), "audio")
    for _ in range(taches.ESSAIS_MAX + 1):
        hub.travailler()
        hub.c.execute("UPDATE taches SET pas_avant=0")
    assert a("GET", f"/reunions/{r['reunion_id']}", 200)["etat"] == "echec"
    assert sons_restants(hub), "gardé pour une relance, jusqu'au délai"
    hub.c.execute("UPDATE envois SET cree_le=cree_le-?", (23.9 * 3600,))
    assert hub.travailleur.purger(hub.c) == 0
    hub.c.execute("UPDATE envois SET cree_le=cree_le-?", (0.2 * 3600,))
    assert hub.travailleur.purger(hub.c) >= 1
    assert sons_restants(hub) == []
    a("POST", f"/reunions/{r['reunion_id']}/relancer", 204)
    assert a("GET", f"/reunions/{r['reunion_id']}", 200)["erreur"] == "audio_expire"


def test_audio_illisible_ou_sans_parole(espace, tmp_path):
    hub, a, eid = espace
    r = envoyer(a, eid, "a.mp3", os.urandom(5000), "audio")
    hub.travailler()
    assert a("GET", f"/reunions/{r['reunion_id']}", 200)["erreur"] == "audio_illisible"
    hub.travailleur._moteur = type("Muet", (), {"transcrire": lambda *_: ([], "fr")})()
    r = envoyer(a, eid, "b.wav", son(tmp_path / "b.wav", 3), "audio")
    hub.travailler()
    assert a("GET", f"/reunions/{r['reunion_id']}", 200)["erreur"] == "audio_sans_parole"
    hub.c.execute("UPDATE envois SET cree_le=0")
    hub.travailleur.purger(hub.c)
    assert sons_restants(hub) == []


def test_purge_efface_aussi_les_envois_abandonnes_et_les_inconnus(espace):
    hub, a, eid = espace
    e = a("POST", f"/espaces/{eid}/envois", 201, json={"nom": "a.wav", "genre": "audio", "taille": 100})["id"]
    (hub.cfg.audio / e).write_bytes(b"x")
    orphelin = hub.cfg.audio / "inconnu.pcm"
    orphelin.write_bytes(b"x")
    os.utime(orphelin, (0, 0))
    hub.travailleur.purger(hub.c)
    assert sons_restants(hub) == [e]
    hub.c.execute("UPDATE envois SET cree_le=0")
    hub.travailleur.purger(hub.c)
    assert sons_restants(hub) == []


def test_supprimer_une_reunion_supprime_son_audio(espace, tmp_path):
    hub, a, eid = espace
    r = envoyer(a, eid, "a.wav", son(tmp_path / "a.wav", 3), "audio")
    a("DELETE", f"/reunions/{r['reunion_id']}", 204)
    assert sons_restants(hub) == []
    hub.travailler()
    assert a("GET", f"/espaces/{eid}/reunions", 200)["reunions"] == []


PROCESSUS = """
import os, sys, time
from pathlib import Path
sys.path[:0] = {chemins!r}
from aides import FauxMoteur, config
from lowsper_hub.travailleur import Travailleur
from lowsper_hub.acces import base

class Lent(FauxMoteur):
    def transcrire(self, son, langue, vocabulaire):
        with open({trace!r}, "a") as f: f.write("x")
        time.sleep({pause})
        return super().transcrire(son, langue, vocabulaire)

t = Travailleur(config(Path({racine!r})), None, Lent)
t.tout(base.connecter(t.cfg.base))
"""


def test_reprise_apres_arret_brutal(tmp_path):
    """Un vrai processus travailleur, tué (kill -9) en pleine transcription : rien de perdu, rien de refait."""
    hub = Instance(tmp_path / "hub")
    a = hub.admin()
    eid = a("POST", "/espaces", 201, json={"nom": "Essai"})["id"]
    r = envoyer(a, eid, "a.wav", son(tmp_path / "long.wav", 700, 2000), "audio")
    trace = tmp_path / "trace"
    code = lambda pause: textwrap.dedent(PROCESSUS).format(  # noqa: E731
        chemins=[str(Path(__file__).parents[1]), str(Path(__file__).parents[2])],
        trace=str(trace), pause=pause, racine=str(tmp_path / "hub"),
    )  # fmt: skip
    p = subprocess.Popen([sys.executable, "-c", code(0.6)])
    for _ in range(200):
        if trace.exists() and len(trace.read_text()) >= 2:
            break
        time.sleep(0.05)
    p.kill()
    p.wait()
    faits = hub.c.execute("SELECT troncons FROM reunions").fetchone()[0]
    assert faits >= 1
    # Le bail court encore : personne d'autre ne prend la tâche. Il expire, elle est reprise.
    assert hub.travailler() == 0
    hub.c.execute("UPDATE taches SET bail=0")
    subprocess.run([sys.executable, "-c", code(0)], check=True)
    reunion = a("GET", f"/reunions/{r['reunion_id']}", 200)
    assert reunion["etat"] == "prete"
    total = hub.c.execute("SELECT troncons FROM reunions").fetchone()[0]
    assert len(trace.read_text()) == total + 1, "seul le morceau interrompu est refait"
    debuts = [x["debut"] for x in reunion["repliques"]]
    assert debuts == sorted(debuts) and len(debuts) == len(set(debuts))
    assert sons_restants(hub) == []


def test_arrets_repetes_abandonnes_proprement(espace, tmp_path):
    """Un fichier qui tue le travailleur à chaque fois ne bloque pas la file pour toujours."""
    hub, a, eid = espace
    r = envoyer(a, eid, "a.wav", son(tmp_path / "a.wav", 3), "audio")
    c = base.connecter(hub.cfg.base)
    for _ in range(10):
        t = taches.reserver(c, ("transcrire",))
        if t is None or t.genre == "abandon":
            break
        c.execute("UPDATE taches SET bail=0")
    assert t is not None and t.genre == "abandon"
    hub.travailleur._echec(c, Contexte.systeme("t", eid),
                           "transcrire", t.objet, "arrets_repetes")  # fmt: skip
    assert a("GET", f"/reunions/{r['reunion_id']}", 200)["erreur"] == "arrets_repetes"
