"""Réunions de synthèse à plusieurs voix, pour mesurer la séparation des voix sur un jeu jamais utilisé en réglage.

Tirage figé : les voix et l'ordre de parole ne dépendent que de la graine. Les voix du corpus « hebdo » et
celles du premier jeu (graine 20261224), qui ont servi au réglage, sont exclues du second.
Textes : la démonstration fictive.

Usage : python tests/evals/corpus_voix.py DOSSIER_PIPER SORTIE [GRAINE]   (piper-tts et ffmpeg, à part du Hub)
        DOSSIER_PIPER contient fr_FR-mls-medium.onnx et fr_FR-mls-medium.onnx.json
"""

import json
import random
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
from piper_tts import PiperVoice, SynthesisConfig

REGLAGE = {7, 23, 41, 58, 86}
# Tirées par la graine 20261224 : réglage du regroupement
PREMIER_JEU = {4, 13, 20, 27, 29, 30, 67, 81, 90, 94, 99, 102, 103, 115, 116, 120}
REUNIONS = {"deux": (2, 24), "trois": (3, 30), "quatre": (4, 40), "six": (6, 54), "seule": (1, 14)}


def textes() -> list[str]:
    demo = Path(__file__).parents[2] / "demo"
    tous = []
    for f in sorted(demo.rglob("*.md")):
        tous += [
            x.split(":** ", 1)[1] for x in f.read_text("utf-8").splitlines() if x.startswith("**[") and ":** " in x
        ]
    return tous


def principal() -> None:
    piper, sortie = Path(sys.argv[1]), Path(sys.argv[2])
    graine = int(sys.argv[3]) if len(sys.argv) > 3 else 20261224
    exclues = REGLAGE if graine == 20261224 else REGLAGE | PREMIER_JEU
    sortie.mkdir(parents=True, exist_ok=True)
    voix = PiperVoice.load(str(piper / "fr_FR-mls-medium.onnx"))
    hasard = random.Random(graine)
    phrases = textes()
    hasard.shuffle(phrases)
    libres = [i for i in range(voix.config.num_speakers) if i not in exclues]
    for nom, (personnes, tours) in REUNIONS.items():
        qui = hasard.sample(libres, personnes)
        debit = {p: hasard.uniform(0.85, 1.05) for p in qui}
        pistes, verite, t, avant = [np.zeros(16000, np.float32)], [], 1.0, None
        for i in range(tours):
            p = hasard.choice([x for x in qui if x != avant] or qui)
            avant, texte = p, phrases[i % len(phrases)]
            c = list(voix.synthesize(texte, syn_config=SynthesisConfig(speaker_id=p, length_scale=debit[p])))
            x = np.concatenate([m.audio_float_array for m in c])
            n = int(len(x) * 16000 / c[0].sample_rate)
            x = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32) * 0.8
            verite.append({"debut": round(t, 2), "fin": round(t + n / 16000, 2), "qui": str(p), "texte": texte})
            pause = int(hasard.uniform(0.15, 0.9) * 16000)
            pistes += [x, np.zeros(pause, np.float32)]
            t += (n + pause) / 16000
        son = sortie / f"{nom}.wav"
        with wave.open(str(son), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(16000)
            w.writeframes((np.clip(np.concatenate(pistes), -1, 1) * 32767).astype(np.int16).tobytes())
        (sortie / f"{nom}.json").write_text(json.dumps(verite, ensure_ascii=False, indent=1), "utf-8")
        # Son de visio : bande étroite d'Opus à 16 kbit/s
        visio = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(son), "-c:a", "libopus", "-b:a", "16k"]
        subprocess.run([*visio, str(sortie / f"{nom}-visio.ogg")], check=True)
        (sortie / f"{nom}-visio.json").write_text(json.dumps(verite, ensure_ascii=False, indent=1), "utf-8")
        print(f"{nom} : {personnes} personne(s), {t:.0f} s")


if __name__ == "__main__":
    principal()
