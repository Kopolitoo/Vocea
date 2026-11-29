"""Apprentissage de prononciation avec le vrai Whisper (sans micro).

Usage : python tests/test_apprentissage_reel.py dossier_wav
Fichiers attendus : <mot>_0.wav, <mot>_1.wav… (essais) et phrase_0.wav (contrôle).
Les résultats sont écrits dans un dossier temporaire, pas dans config/.
"""
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vocea import learn
from vocea.asr import Transcriber
from vocea.config import Config
from vocea.textproc import TextProcessor

WORDS = {"nc2i": "NC2I", "esp": "ESP32"}


def read_wav(p):
    with wave.open(str(p)) as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768


def main(folder):
    folder = Path(folder)
    tmp = Path(tempfile.mkdtemp())
    learn.LEARNED_FILE = tmp / "vocabulaire_appris.yaml"
    learn.SAMPLES_DIR = tmp / "prononciations"
    cfg = Config()
    asr = Transcriber(cfg.section("reconnaissance"))
    asr.load()

    phrase = read_wav(folder / "phrase_0.wav")
    raw, _ = asr.transcribe(phrase, hotwords=cfg.hotwords())
    before = TextProcessor(cfg.settings, cfg.vocab_words, cfg.vocab_replacements).process(raw, None)
    print("AVANT apprentissage :", before)

    for prefix, written in WORDS.items():
        l = learn.PronunciationLearner(written)
        for f in sorted(folder.glob(f"{prefix}_*.wav")):
            heard, _ = asr.transcribe(read_wav(f), hotwords=cfg.hotwords())
            l.add(read_wav(f), heard)
        print(f"  « {written} » entendu comme : {l.variants()}")
        l.save([h for h, _, ok in l.variants() if not ok])

    import yaml
    learned = yaml.safe_load(learn.LEARNED_FILE.read_text(encoding="utf-8"))
    repl = dict(cfg.vocab_replacements, **learned["remplacements"])
    hot = " ".join(learned["mots_prioritaires"]) + " " + cfg.hotwords()
    raw, _ = asr.transcribe(phrase, hotwords=hot)
    after = TextProcessor(cfg.settings, cfg.vocab_words + learned["mots_prioritaires"], repl).process(raw, None)
    print("Whisper brut après  :", raw)
    print("APRÈS apprentissage :", after)
    ok = all(w in after for w in WORDS.values())
    print("RÉSULTAT :", "OK" if ok else "ÉCHEC")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main(sys.argv[1])
