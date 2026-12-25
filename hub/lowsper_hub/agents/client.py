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

    def liberer(self) -> None: ...


# Liste écrite, et non « is_private » : Python y range aussi des adresses qui mènent dehors (2002::/16)
_INTERNES = [
    ipaddress.ip_network(r)
    for r in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8", "fc00::/7", "::1/128")
]


def adresses_privees(url: str) -> list[str]:
    """Adresses de l'hôte si toutes sont internes, sinon aucune. Vérifiées avant chaque appel."""
    u = urlsplit(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise IAIndisponible("adresse_invalide")
    try:
        infos = socket.getaddrinfo(u.hostname, u.port or 443, type=socket.SOCK_STREAM)
    except OSError:
        raise IAIndisponible("hote_introuvable") from None
    adresses = [ipaddress.ip_address(str(i[4][0]).split("%")[0]) for i in infos]
    return [str(a) for a in dict.fromkeys(adresses)] if all(any(a in r for r in _INTERNES) for a in adresses) else []


def est_privee(url: str) -> bool:
    return bool(adresses_privees(url))


class ClientOpenAI:
    def __init__(self, url: str, modele: str, externe_autorisee: bool, delai_s: float) -> None:
        self.modele = modele
        self._url = url.rstrip("/")
        self._externe = externe_autorisee
        self._delai = delai_s

    def liberer(self) -> None:
        """Rend tout de suite la mémoire du modèle. Propre à Ollama ; ailleurs, sans effet."""
        try:
            self._envoyer(self._url.removesuffix("/v1") + "/api/generate", {"model": self.modele, "keep_alive": 0})
        except (IAIndisponible, httpx.HTTPError):
            return

    def _envoyer(self, adresse: str, corps: dict[str, Any]) -> httpx.Response:
        url = httpx.URL(adresse)
        cibles, entetes, extensions = [url], {}, {}
        if not self._externe:
            adresses = adresses_privees(self._url)
            if not adresses:
                raise IAIndisponible("adresse_externe_refusee")
            # On joint une adresse contrôlée, sans redemander le nom : un DNS qui change ne détourne rien
            entetes, extensions = {"Host": url.netloc.decode()}, {"sni_hostname": url.host}
            cibles = [url.copy_with(host=a) for a in adresses]
        # Ni proxy d'environnement, ni redirection : la requête va où le contrôle a regardé
        with httpx.Client(trust_env=False, follow_redirects=False, timeout=self._delai) as h:
            for i, cible in enumerate(cibles):
                try:
                    r = h.post(cible, json=corps, headers=entetes, extensions=extensions)
                    break
                except httpx.ConnectError:  # « localhost » en IPv6 d'abord, serveur en IPv4 seulement
                    if i == len(cibles) - 1:
                        raise
        r.raise_for_status()
        return r

    def completer(self, systeme: str, message: str, schema: dict[str, Any], jetons_max: int) -> Reponse:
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
            d = self._envoyer(f"{self._url}/chat/completions", corps).json()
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
        self.liberations = 0

    def liberer(self) -> None:
        self.liberations += 1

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
