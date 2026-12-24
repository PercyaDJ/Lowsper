"""Configuration : lue une fois au démarrage, depuis l'environnement (fichier .env de Compose)."""

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

AGENTS_IA = ("extracteur", "contradicteur", "redacteur", "rapporteur", "archiviste", "repondeur")
# Réglé par la mesure (docs/hub/mesures.md) : un agent qui n'apporte rien reste éteint. Les règles, elles,
# travaillent toujours : « contradicteur » absent d'ici ne coupe que son aide par l'IA
AGENTS_IA_DEFAUT = frozenset({"repondeur"})


@dataclass(frozen=True)
class Config:
    donnees: Path
    audio: Path
    savoir: Path
    notes: Path
    modeles: Path
    audio_heures: float = 24.0
    audio_taille_mo: int = 1024
    audio_duree_min: int = 240
    modele_whisper: str = "small"
    coeurs: int = 0
    separer_voix: bool = True
    ia_url: str = ""
    ia_modele: str = ""
    ia_externe_autorisee: bool = False
    ia_delai_s: float = 600.0
    ia_agents: frozenset[str] = AGENTS_IA_DEFAUT

    @property
    def base(self) -> Path:
        return self.donnees / "hub.sqlite"


def charger(env: Mapping[str, str] | None = None) -> Config:
    e = os.environ if env is None else env
    racine = Path(e.get("HUB_RACINE", "/srv/hub"))

    def nombre(cle: str, defaut: float, mini: float, maxi: float) -> float:
        brut = e.get(cle, "").strip()
        try:
            valeur = float(brut) if brut else defaut
        except ValueError:
            raise SystemExit(f"{cle} doit être un nombre") from None
        if not mini <= valeur <= maxi:
            raise SystemExit(f"{cle} doit être compris entre {mini:g} et {maxi:g}")
        return valeur

    agents = {a for a in e.get("HUB_IA_AGENTS", "").replace(" ", "").split(",") if a}
    if inconnus := agents - set(AGENTS_IA) - {"aucun"}:
        raise SystemExit(f"HUB_IA_AGENTS : inconnu(s) {', '.join(sorted(inconnus))}")
    modele = e.get("HUB_MODELE_WHISPER", "").strip() or "small"
    if not modele.replace("-", "").replace(".", "").isalnum():
        raise SystemExit("HUB_MODELE_WHISPER : nom de modèle invalide")
    return Config(
        donnees=racine / "donnees",
        audio=racine / "audio",
        savoir=racine / "savoir",
        notes=racine / "notes",
        modeles=racine / "modeles",
        audio_heures=nombre("HUB_AUDIO_HEURES", 24, 0.01, 720),
        audio_taille_mo=int(nombre("HUB_AUDIO_TAILLE_MO", 1024, 1, 20480)),
        audio_duree_min=int(nombre("HUB_AUDIO_DUREE_MIN", 240, 1, 1440)),
        modele_whisper=modele,
        coeurs=int(nombre("HUB_COEURS", 0, 0, 256)),
        separer_voix=e.get("HUB_SEPARER_VOIX", "oui").strip().lower() != "non",
        ia_url=e.get("HUB_IA_URL", "").strip().rstrip("/"),
        ia_modele=e.get("HUB_IA_MODELE", "").strip(),
        ia_externe_autorisee=e.get("HUB_IA_EXTERNE_AUTORISEE", "non").strip().lower() == "oui",
        ia_delai_s=nombre("HUB_IA_DELAI_S", 600, 1, 7200),
        ia_agents=frozenset(agents - {"aucun"}) if agents else AGENTS_IA_DEFAUT,
    )
