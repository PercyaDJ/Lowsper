"""Application HTTP : sécurité des échanges, erreurs, fichiers de l'interface."""

import logging
import os
import re
import sqlite3
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from .. import __version__
from ..acces import base
from ..acces.comptes import TropDEssais
from ..acces.contexte import Conflit, Interdit, Introuvable, Invalide
from ..acces.envois import MORCEAU
from ..agents.client import ClientIA, depuis_config
from ..config import Config
from .routes import NonConnecte, routeur

journal = logging.getLogger("lowsper_hub")

ENTETES = {
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; "
        "media-src 'self' blob:; manifest-src 'self'; worker-src 'self'; form-action 'self'; base-uri 'none'; "
        "frame-ancestors 'none'; require-trusted-types-for 'script'; trusted-types hub"
    ),
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "microphone=(self), camera=(), geolocation=(), display-capture=(), usb=(), payment=()",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Strict-Transport-Security": "max-age=31536000",
}


# Un corps JSON décodé pèse jusqu'à vingt fois sa taille, et il est décodé avant toute authentification
CORPS_MAX = 64 * 1024
_PLUS_GRANDS = (
    (re.compile(r"/api/envois/[0-9a-f]+/morceaux/\d+"), MORCEAU + 65536),  # octets bruts, gardés tels quels
    (re.compile(r"/api/propositions/[0-9a-f]+/decision"), 512 * 1024),  # compte rendu corrigé à la main
)


def _corps_max(chemin: str) -> int:
    return next((n for motif, n in _PLUS_GRANDS if motif.fullmatch(chemin)), CORPS_MAX)


def _erreur(statut: int, code: str, message: str = "") -> JSONResponse:
    return JSONResponse({"erreur": code, "message": message or code}, statut)


def creer(cfg: Config, client: ClientIA | None = None, web: Path | None = None) -> FastAPI:
    @asynccontextmanager
    async def vie(app: FastAPI) -> Any:
        c = base.connecter(cfg.base)
        base.migrer(c)
        c.close()
        yield

    # Pas de page Swagger : elle charge ses scripts depuis un CDN. Le contrat est dans /api/openapi.json
    app = FastAPI(
        title="Lowsper Hub",
        version=__version__,
        description="API REST de Lowsper Hub. Un jeton (en-tête « Authorization: Bearer hub_... ») est limité "
        "à un espace, révocable, et ne peut prendre aucune décision à la place d'une personne.",
        docs_url=None,
        redoc_url=None,
        openapi_url="/api/openapi.json",
        lifespan=vie,
    )
    app.state.cfg = cfg
    app.state.client = client if client is not None else depuis_config(cfg)
    app.include_router(routeur, prefix="/api")

    @app.middleware("http")
    async def proteger(requete: Request, suite: Callable[[Request], Awaitable[Response]]) -> Response:
        rep: Response
        longueur = requete.headers.get("content-length", "0")
        maxi = _corps_max(requete.url.path)
        if requete.method == "POST" and requete.url.path == "/partage":
            # Normalement reçu par le service worker, sur l'appareil. S'il manque, le son n'est pas lu : on explique
            rep = RedirectResponse("/#/partage/absent", 303)
        elif "transfer-encoding" in requete.headers or not longueur.isdigit() or int(longueur) > maxi:
            rep = _erreur(413, "requete_trop_grande")
        else:
            try:
                rep = await suite(requete)
            except Exception as e:
                # Ici et non dans un gestionnaire : la réponse garde ses en-têtes de sécurité, et le message
                # de l'exception, qui peut contenir du texte de réunion, n'atteint aucun journal
                journal.error("erreur interne type=%s", type(e).__name__)
                rep = _erreur(500, "erreur_interne")
        for k, v in ENTETES.items():
            rep.headers[k] = v
        if requete.url.path.startswith("/api/"):
            rep.headers["Cache-Control"] = "no-store"
        elif "Cache-Control" not in rep.headers:
            # Revérifié à chaque visite : une mise à jour du Hub est visible tout de suite
            rep.headers["Cache-Control"] = "no-cache"
        return rep

    codes: dict[type[Exception], tuple[int, str]] = {
        Introuvable: (404, "introuvable"),
        Interdit: (403, "interdit"),
        TropDEssais: (429, "trop_d_essais"),
        NonConnecte: (401, "non_connecte"),
    }
    for exc, (statut, code) in codes.items():
        app.add_exception_handler(exc, lambda _r, _e, s=statut, k=code: _erreur(s, k))

    @app.exception_handler(Invalide)
    async def invalide(_r: Request, e: Invalide) -> Response:
        return _erreur(409 if isinstance(e, Conflit) else 422, e.code, str(e))

    @app.exception_handler(RequestValidationError)
    async def requete_invalide(_r: Request, e: RequestValidationError) -> Response:
        # Les champs fautifs seulement : la valeur reçue n'est pas répétée
        champs = sorted({".".join(map(str, x["loc"][1:])) for x in e.errors()})
        return _erreur(422, "requete_invalide", ", ".join(champs)[:300])

    @app.exception_handler(sqlite3.OperationalError)
    async def occupee(_r: Request, e: sqlite3.OperationalError) -> Response:
        journal.error("base erreur=%s", type(e).__name__)
        return _erreur(503, "reessayer")

    dossier = web or Path(os.environ.get("HUB_WEB", Path(__file__).parents[2] / "web"))
    if dossier.is_dir():
        app.mount("/", StaticFiles(directory=dossier, html=True), name="web")
    return app
