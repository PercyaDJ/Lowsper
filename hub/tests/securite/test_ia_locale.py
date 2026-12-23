import pytest

from lowsper_hub.agents import client as ia
from lowsper_hub.config import charger


@pytest.mark.parametrize(
    "url", ["http://127.0.0.1:11434/v1", "http://10.1.2.3/v1", "http://192.168.1.9:8080/v1", "http://[::1]/v1"]
)
def test_adresse_privee(url):
    assert ia.est_privee(url)


@pytest.mark.parametrize(
    "url",
    [
        "https://8.8.8.8/v1",
        "http://0.0.0.0/v1",
        "http://[2001:4860:4860::8888]/v1",
        "http://169.254.169.254@8.8.8.8/v1",
    ],
)
def test_adresse_publique(url):
    assert not ia.est_privee(url)


def test_une_seule_adresse_publique_suffit_a_refuser(monkeypatch):
    monkeypatch.setattr(
        ia.socket,
        "getaddrinfo",
        lambda *a, **k: [(0, 0, 0, "", ("10.0.0.1", 80)), (0, 0, 0, "", ("93.184.216.34", 80))],
    )
    assert not ia.est_privee("http://double.example/v1")


def test_externe_refusee_sans_reglage(monkeypatch):
    def interdit(*a, **k):
        raise AssertionError("aucune requête ne doit partir")

    monkeypatch.setattr(ia.httpx, "Client", interdit)
    c = ia.ClientOpenAI("https://8.8.8.8/v1", "m", False, 5)
    with pytest.raises(ia.IAIndisponible, match="adresse_externe_refusee"):
        c.completer("s", "m", {}, 10)


def test_reglages():
    assert charger({}).ia_externe_autorisee is False
    assert ia.depuis_config(charger({})) is None
    with pytest.raises(SystemExit):
        charger({"HUB_AUDIO_HEURES": "jamais"})
    with pytest.raises(SystemExit):
        charger({"HUB_MODELE_WHISPER": "../../etc"})
    with pytest.raises(SystemExit):
        charger({"HUB_IA_AGENTS": "espion"})
