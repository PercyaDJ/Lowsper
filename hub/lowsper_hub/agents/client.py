"""Accès à l'IA : interface compatible OpenAI, locale par défaut. Aucun outil n'est jamais proposé."""

import ipaddress
import json
import socket
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol
from urllib.parse import urlsplit

import httpx

from ..config import Config


class IAIndisponible(Exception):
    """Pas de réponse exploitable du serveur d'IA. Le message est un code, jamais du contenu."""


@dataclass(frozen=True)
class Reponse:
    texte: str
    jetons_entree: int | None = None
    jetons_sortie: int | None = None


class ClientIA(Protocol):
    modele: str

    def completer(self, systeme: str, message: str, schema: dict[str, Any], jetons_max: int) -> Reponse: ...


def est_privee(url: str) -> bool:
    """Vrai si toutes les adresses de l'hôte sont internes. Vérifié avant chaque appel."""
    u = urlsplit(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise IAIndisponible("adresse_invalide")
    try:
        infos = socket.getaddrinfo(u.hostname, u.port or 443, type=socket.SOCK_STREAM)
    except OSError:
        raise IAIndisponible("hote_introuvable") from None
    adresses = [ipaddress.ip_address(str(i[4][0]).split("%")[0]) for i in infos]
    return all((a.is_private or a.is_loopback) and not a.is_unspecified for a in adresses)


class ClientOpenAI:
    def __init__(self, url: str, modele: str, externe_autorisee: bool, delai_s: float) -> None:
        self.modele = modele
        self._url = url.rstrip("/")
        self._externe = externe_autorisee
        self._delai = delai_s

    def completer(self, systeme: str, message: str, schema: dict[str, Any], jetons_max: int) -> Reponse:
        if not self._externe and not est_privee(self._url):
            raise IAIndisponible("adresse_externe_refusee")
        corps = {
            "model": self.modele,
            "messages": [{"role": "system", "content": systeme}, {"role": "user", "content": message}],
            "temperature": 0,
            "seed": 1,
            "max_tokens": jetons_max,
            "reasoning_effort": "none",
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "sortie", "strict": True, "schema": schema},
            },
        }
        try:
            # Ni proxy d'environnement, ni redirection : la requête va où le contrôle a regardé
            with httpx.Client(trust_env=False, follow_redirects=False, timeout=self._delai) as h:
                r = h.post(f"{self._url}/chat/completions", json=corps)
            r.raise_for_status()
            d = r.json()
            usage = d.get("usage") or {}
            texte = d["choices"][0]["message"]["content"]
        except httpx.TimeoutException:
            raise IAIndisponible("delai_depasse") from None
        except httpx.HTTPStatusError as e:
            raise IAIndisponible(f"http_{e.response.status_code}") from None
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
            raise IAIndisponible("reponse_illisible") from None
        return Reponse(str(texte or ""), usage.get("prompt_tokens"), usage.get("completion_tokens"))


class FausseIA:
    """IA factice et déterministe pour les tests : pannes, sorties invalides, réponses malveillantes.

    Elle prouve que le harnais tient. Elle ne prouve rien sur la qualité d'une vraie IA.
    """

    modele = "fausse-ia"

    def __init__(self, repondre: Callable[[str, str, dict[str, Any]], Any]) -> None:
        self._repondre = repondre
        self.appels: list[tuple[str, str]] = []

    def completer(self, systeme: str, message: str, schema: dict[str, Any], jetons_max: int) -> Reponse:
        self.appels.append((systeme, message))
        r = self._repondre(systeme, message, schema)
        if isinstance(r, Exception):
            raise r
        return Reponse(r if isinstance(r, str) else json.dumps(r, ensure_ascii=False), len(message) // 4, 10)


def depuis_config(cfg: Config) -> ClientIA | None:
    """None : pas d'IA générative, le Hub travaille avec ses règles."""
    if not cfg.ia_url or not cfg.ia_modele:
        return None
    return ClientOpenAI(cfg.ia_url, cfg.ia_modele, cfg.ia_externe_autorisee, cfg.ia_delai_s)
