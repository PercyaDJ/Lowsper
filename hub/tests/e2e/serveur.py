"""Hub complet pour les tests de navigateur : vraie API en HTTPS, vrai travailleur, fausse transcription.

La fausse transcription prouve le parcours, jamais la qualité du texte.
Usage : python serveur.py <dossier jetable> <port>. Écrit « prêt <jeton initial> » quand tout répond.
"""

import subprocess
import sys
import threading
import time
from pathlib import Path

import uvicorn

sys.path.insert(0, str(Path(__file__).parents[1]))
from aides import FauxMoteur, config

from lowsper_hub import demo
from lowsper_hub.acces import base, comptes
from lowsper_hub.api.application import creer
from lowsper_hub.travailleur import Travailleur

TEXTES = (
    "On valide le passage à la version deux du portail, c'est décidé.",
    "Noé, tu envoies le devis au prestataire avant vendredi.",
    "Le risque, c'est que la livraison prenne deux semaines de retard.",
    "Est-ce qu'on garde l'ancien formulaire ? On ne sait pas encore.",
)


def principal() -> None:
    racine, port = Path(sys.argv[1]), int(sys.argv[2])
    cfg = config(racine)
    cle, cert = racine / "cle.pem", racine / "cert.pem"
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes",
         "-days", "2", "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1",
         "-keyout", str(cle), "-out", str(cert)],
        check=True, capture_output=True,
    )  # fmt: skip
    app = creer(cfg)
    c = base.connecter(cfg.base)
    base.migrer(c)
    threading.Thread(target=Travailleur(cfg, None, lambda: FauxMoteur(*TEXTES)).lancer, daemon=True).start()
    serveur = uvicorn.Server(
        uvicorn.Config(
            app,
            host="127.0.0.1",
            port=port,
            ssl_keyfile=cle,
            ssl_certfile=cert,
            log_level="warning",
            timeout_keep_alive=75,
        )
    )
    fil = threading.Thread(target=serveur.run, daemon=True)
    fil.start()
    while not serveur.started:
        if not fil.is_alive():
            sys.exit(1)
        time.sleep(0.05)
    print("prêt", comptes.jeton_initial(c), flush=True)
    for ligne in sys.stdin:  # vit tant que le test vit
        if ligne.strip() == "demo":  # captures d'écran : les réunions fictives de la démonstration
            demo.charger(c)
            print("démonstration chargée", flush=True)


principal()
