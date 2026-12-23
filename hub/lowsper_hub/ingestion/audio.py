"""Décodage audio par ffmpeg, dans un sous-processus borné.

Le fichier vient d'un inconnu. ffmpeg reçoit une liste fermée de conteneurs, n'a que le protocole
« fichier », et le système limite sa mémoire, son temps de calcul et la taille de sa sortie. Dans
l'image, il est en plus compilé sans réseau et avec les seuls décodeurs utiles.
"""

import resource
import subprocess
from pathlib import Path

from ..acces.contexte import Invalide

FREQUENCE = 16_000
OCTETS_PAR_S = FREQUENCE * 2
_CONTENEURS = "wav,mp3,mov,aac,ogg,flac,matroska"
EXTENSIONS = frozenset({"wav", "mp3", "m4a", "mp4", "aac", "ogg", "oga", "opus", "flac", "webm"})
_MEMOIRE = 1 << 30


# Le téléphone arrête seul à la limite, avec un peu de retard écran éteint : jamais une raison de tout perdre
MARGE_S = 120


def decoder(entree: Path, sortie: Path, duree_max_s: float) -> float:
    """Écrit du son brut 16 kHz mono 16 bits. Retourne la durée en secondes."""
    # Une seconde de plus que permis : distingue « juste à la limite » de « trop long »
    duree_max_s += MARGE_S
    limite_octets = int((duree_max_s + 1) * OCTETS_PAR_S)
    # Au moins deux minutes, puis 30 fois plus vite que la lecture au pire
    delai = 120 + duree_max_s / 30

    def bornes() -> None:
        resource.setrlimit(resource.RLIMIT_AS, (_MEMOIRE, _MEMOIRE))
        resource.setrlimit(resource.RLIMIT_CPU, (int(delai), int(delai) + 5))
        resource.setrlimit(resource.RLIMIT_FSIZE, (limite_octets + 65536, limite_octets + 65536))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))

    commande = [
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
        "-protocol_whitelist", "file", "-format_whitelist", _CONTENEURS,
        "-threads", "1", "-i", f"file:{entree}",
        "-map", "0:a:0", "-vn", "-sn", "-dn", "-t", f"{duree_max_s + 1:.0f}",
        "-ac", "1", "-ar", str(FREQUENCE), "-c:a", "pcm_s16le", "-f", "s16le", f"file:{sortie}",
    ]  # fmt: skip
    try:
        r = subprocess.run(
            commande,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=delai,
            preexec_fn=bornes,  # noqa: PLW1509
            env={"PATH": "/usr/local/bin:/usr/bin:/bin"},
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise Invalide("audio_trop_long_a_lire") from None
    duree = sortie.stat().st_size / OCTETS_PAR_S if sortie.exists() else 0.0
    if duree > duree_max_s:
        raise Invalide("audio_trop_long")
    if duree < 0.1:
        raise Invalide("audio_illisible")
    if r.returncode:
        # Disque plein, mémoire ou temps de calcul épuisés : ne pas présenter un début pour le tout
        raise Invalide("audio_interrompu")
    return duree
