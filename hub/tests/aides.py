"""Matériel commun des tests : une instance jetable, des comptes fictifs, un travailleur sans modèle."""

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from fastapi.testclient import TestClient

from lowsper_hub.acces import base, comptes
from lowsper_hub.api.application import creer
from lowsper_hub.config import Config
from lowsper_hub.transcription.moteur import Segment
from lowsper_hub.travailleur import Travailleur

MOT = "un mot de passe fictif 42"
MORCEAU = 4 * 1024 * 1024


def config(racine: Path, **k: Any) -> Config:
    for d in ("donnees", "audio", "savoir", "notes", "modeles"):
        (racine / d).mkdir(parents=True, exist_ok=True)
    return Config(*(racine / d for d in ("donnees", "audio", "savoir", "notes", "modeles")), **k)


class FauxMoteur:
    """Rend toujours les mêmes segments : prouve la mécanique, pas la qualité de la transcription."""

    def __init__(self, *textes: str) -> None:
        self.textes = textes or ("On part sur la version deux.", "Camille, tu envoies le devis vendredi.")
        self.appels = 0

    def transcrire(self, son: Any, langue: str | None, vocabulaire: str) -> tuple[list[Segment], str]:
        self.appels += 1
        return [Segment(i * 5.0, i * 5.0 + 2, t) for i, t in enumerate(self.textes)], "fr"


class FaussesVoix:
    """Empreinte tirée de la hauteur du son : prouve la mécanique, pas la reconnaissance de vraies voix."""

    def calculer(self, son: Any) -> Any:
        v = np.zeros(8)
        v[int(np.abs(np.fft.rfft(son[:12000])).argmax()) // 100 % 8] = 1
        return v


@dataclass
class Personne:
    """Un navigateur connecté."""

    http: TestClient
    csrf: str

    def __call__(self, methode: str, chemin: str, attendu: int | None = None, **k: Any) -> Any:
        r = self.http.request(methode, f"/api{chemin}", headers={"X-CSRF": self.csrf, **k.pop("headers", {})}, **k)
        if attendu is not None:
            assert r.status_code == attendu, (r.status_code, r.text[:300])
        elif r.status_code >= 400:
            return r
        return r.json() if r.content and "json" in r.headers.get("content-type", "") else r


class Instance:
    def __init__(self, racine: Path, client: Any = None, moteur: Any = None, **k: Any) -> None:
        self.cfg = config(racine, **k)
        self.app = creer(self.cfg, client)
        self.c = base.connecter(self.cfg.base)
        base.migrer(self.c)
        self.moteur = moteur or FauxMoteur()
        self.travailleur = Travailleur(self.cfg, client, lambda: self.moteur)

    def navigateur(self) -> TestClient:
        return TestClient(self.app, base_url="https://hub.test", raise_server_exceptions=False)

    def admin(self) -> Personne:
        h = self.navigateur()
        r = h.post(
            "/api/premier-admin",
            json={
                "jeton": comptes.jeton_initial(self.c),
                "identifiant": "admin",
                "nom": "Admin Fictif",
                "mot_de_passe": MOT,
            },
        )
        assert r.status_code == 200, r.text
        return Personne(h, r.json()["csrf"])

    def personne(self, admin: Personne, identifiant: str, droits: dict[str, str]) -> Personne:
        cree = admin("POST", "/utilisateurs", 201, json={"identifiant": identifiant, "nom": identifiant.title()})
        for eid, role in droits.items():
            admin("PUT", f"/espaces/{eid}/membres/{cree['id']}", 204, json={"role": role})
        h = self.navigateur()
        assert h.post("/api/activation", json={"jeton": cree["jeton"], "mot_de_passe": MOT}).status_code == 204
        return self.connecter(identifiant)

    def connecter(self, identifiant: str) -> Personne:
        h = self.navigateur()
        r = h.post("/api/connexion", json={"identifiant": identifiant, "mot_de_passe": MOT})
        assert r.status_code == 200, r.text
        return Personne(h, r.json()["csrf"])

    def travailler(self) -> int:
        return self.travailleur.tout(self.c)


def envoyer(p: Personne, eid: str, nom: str, donnees: bytes, genre: str, **options: Any) -> dict[str, Any]:
    e = p(
        "POST",
        f"/espaces/{eid}/envois",
        201,
        json={"nom": nom, "genre": genre, "taille": len(donnees), "options": options},
    )
    empreintes = ""
    for i in range(0, len(donnees), MORCEAU):
        m = donnees[i : i + MORCEAU]
        h = hashlib.sha256(m).hexdigest()
        empreintes += h
        p("PUT", f"/envois/{e['id']}/morceaux/{i}", 200, content=m, headers={"X-Empreinte": h})
    r = p("POST", f"/envois/{e['id']}/fin", 200, json={"empreinte": hashlib.sha256(empreintes.encode()).hexdigest()})
    return {**r, "envoi": e["id"]}


def note(titre: str, repliques: list[tuple[str, str]], date: str = "2026-10-05", projet: str = "") -> str:
    tete = {"titre": titre, "date": date, "projet": projet}
    corps = "\n\n".join(f"**[00:{i // 60:02d}:{i % 60:02d}] {qui} :** {t}" for i, (qui, t) in enumerate(repliques))
    return "---\n" + "".join(f"{k}: {json.dumps(v)}\n" for k, v in tete.items()) + f"---\n\n# {titre}\n\n{corps}\n"
