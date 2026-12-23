"""Commandes du serveur : « docker compose exec app lowsper-hub <commande> »."""

import argparse
import json
import logging
import os
import sqlite3
import sys
from pathlib import Path

from . import __version__
from .acces import base, comptes, espaces, sauvegarde, savoir
from .acces.contexte import Contexte, Introuvable, Invalide
from .config import Config, charger
from .journal import chaine
from .savoir.fichiers import Coffre


def _ouvrir(cfg: Config) -> sqlite3.Connection:
    if not cfg.donnees.is_dir():
        sys.exit(f"Dossier absent : {cfg.donnees}")
    c = base.connecter(cfg.base)
    base.migrer(c)
    return c


def api(cfg: Config, a: argparse.Namespace) -> None:
    import uvicorn

    from .api.application import creer

    # X-Forwarded-For : port non publié. Seuls la façade et les conteneurs du Hub joignent ce réseau interne
    uvicorn.run(
        creer(cfg), host=a.hote, port=a.port, access_log=False, server_header=False, proxy_headers=True,
        forwarded_allow_ips="*", timeout_keep_alive=30,
    )  # fmt: skip


def travailleur(cfg: Config, a: argparse.Namespace) -> None:
    from .travailleur import Travailleur

    if not os.access(cfg.savoir, os.W_OK):
        sys.exit(
            f"Le dossier des fiches n'est pas inscriptible par l'utilisateur {os.getuid()} du conteneur. "
            "Réglez HUB_UID et HUB_GID dans .env, ou donnez-lui le dossier (docs/hub/installation.md)."
        )
    _ouvrir(cfg).close()
    Travailleur(cfg).lancer(Path(a.vivant) if a.vivant else None)


def jeton_initial(cfg: Config, a: argparse.Namespace) -> None:
    try:
        jeton = comptes.jeton_initial(_ouvrir(cfg))
    except Invalide:
        sys.exit("Un administrateur existe déjà. Mot de passe perdu : lowsper-hub jeton-secours <identifiant>")
    print("Jeton du premier administrateur, valable 72 heures et une seule fois :\n")
    print(f"  {jeton}\n")
    print("Ouvrez le Hub dans le navigateur et collez-le.")


def jeton_secours(cfg: Config, a: argparse.Namespace) -> None:
    try:
        jeton = comptes.jeton_secours(_ouvrir(cfg), a.identifiant)
    except Introuvable:
        sys.exit("Identifiant inconnu.")
    print(f"Jeton pour choisir un nouveau mot de passe, valable 72 heures et une seule fois :\n\n  {jeton}\n")
    print("Sur l'écran de connexion du Hub : « J'ai un jeton pour choisir mon mot de passe ».")


def verifier_journal(cfg: Config, a: argparse.Namespace) -> None:
    v = chaine.verifier(_ouvrir(cfg), a.tete)
    if v.premiere_erreur is not None:
        sys.exit(f"JOURNAL ALTÉRÉ à la ligne {v.premiere_erreur} ({v.lignes} lignes intactes avant)")
    if not v.tete_connue:
        sys.exit("JOURNAL RÉÉCRIT : l'empreinte donnée ne s'y trouve plus")
    print(f"Journal intact : {v.lignes} lignes. Empreinte de tête à noter ailleurs :\n{v.tete}")


def reconstruire(cfg: Config, a: argparse.Namespace) -> None:
    c = _ouvrir(cfg)
    for eid in espaces.identifiants(c):
        ctx = Contexte.systeme("reconstruction", eid)
        dossier = str(espaces.lire(c, ctx, eid)["dossier"])
        savoir.vider(c, ctx, eid)
        n = savoir.synchroniser(c, ctx, eid, Coffre(cfg.savoir, dossier))
        print(f"{dossier} : {n} fiches relues")


def sauvegarder(cfg: Config, a: argparse.Namespace) -> None:
    if sys.stdout.isatty():
        sys.exit("Utilisez scripts/sauvegarder.sh, qui range l'archive dans un fichier.")
    sauvegarde.sauvegarder(cfg, _ouvrir(cfg), sys.stdout.buffer)


def restaurer(cfg: Config, a: argparse.Namespace) -> None:
    ancien = sauvegarde.restaurer(cfg, sys.stdin.buffer, a.remplacer)
    print("Restauration terminée." + (f" L'état précédent est gardé sous le nom {ancien}." if ancien else ""))


def demo(cfg: Config, a: argparse.Namespace) -> None:
    from .demo import charger as charger_demo

    print("Chargement de dix réunions fictives, une minute environ...", flush=True)
    charger_demo(_ouvrir(cfg))
    print("Démonstration prête : entreprise, personnes et propos inventés. Rechargez la page du Hub.")


def openapi(cfg: Config, a: argparse.Namespace) -> None:
    from .api.application import creer

    print(json.dumps(creer(cfg).openapi(), ensure_ascii=False, indent=1))


def main() -> None:
    p = argparse.ArgumentParser(prog="lowsper-hub")
    p.add_argument("--version", action="version", version=__version__)
    s = p.add_subparsers(dest="commande", required=True)
    x = s.add_parser("api", help="serveur web (lancé par Compose)")
    x.add_argument("--hote", default="0.0.0.0")  # noqa: S104 (dans un conteneur, sans port publié)
    x.add_argument("--port", type=int, default=8000)
    x.set_defaults(f=api)
    x = s.add_parser("travailleur", help="tâches longues (lancé par Compose)")
    x.add_argument("--vivant", help="fichier touché tant que tout va bien (contrôle de santé)")
    x.set_defaults(f=travailleur)
    s.add_parser("jeton-initial", help="jeton du premier administrateur").set_defaults(f=jeton_initial)
    x = s.add_parser("jeton-secours", help="jeton pour un mot de passe perdu")
    x.add_argument("identifiant")
    x.set_defaults(f=jeton_secours)
    x = s.add_parser("verifier-journal", help="contrôle l'intégrité du journal")
    x.add_argument("--tete", help="empreinte notée auparavant, qui doit s'y trouver encore")
    x.set_defaults(f=verifier_journal)
    s.add_parser("reconstruire", help="refait l'index du savoir à partir des fichiers").set_defaults(f=reconstruire)
    s.add_parser("sauvegarder", help="archive sur la sortie (voir scripts/sauvegarder.sh)").set_defaults(f=sauvegarder)
    x = s.add_parser("restaurer", help="archive lue sur l'entrée (voir scripts/restaurer.sh)")
    x.add_argument("--remplacer", action="store_true", help="met de côté les données présentes")
    x.set_defaults(f=restaurer)
    s.add_parser("demo", help="charge une entreprise fictive et dix réunions").set_defaults(f=demo)
    s.add_parser("openapi", help="contrat de l'API REST").set_defaults(f=openapi)
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    # Les bibliothèques peuvent journaliser une adresse ou un contenu : seulement leurs alertes
    for nom in ("httpx", "faster_whisper", "uvicorn"):
        logging.getLogger(nom).setLevel(logging.WARNING)
    a.f(charger(), a)


if __name__ == "__main__":
    main()
