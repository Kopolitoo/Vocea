"""Test de bout en bout sans micro ni frappe réelle.

Usage : python tests/test_bout_en_bout.py dossier_wav
Chaque fichier .wav (16 kHz mono) est une prise de parole ; ils sont enchaînés
avec des silences, découpés par le VAD puis traités par le vrai moteur. Les
insertions de texte et les actions sont interceptées au lieu d'être exécutées.
"""
import sys
import time
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vocea.asr import Transcriber
from vocea.audio import CHUNK, Segmenter, SileroVAD
from vocea.commands import VoskGrammar
from vocea.config import MODELS_DIR, Config
from vocea.engine import ACTIVE, Engine
from vocea.textproc import TextProcessor


def read_wav(p: Path) -> np.ndarray:
    with wave.open(str(p)) as w:
        assert w.getframerate() == 16000 and w.getnchannels() == 1
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768


def main(folder: str) -> None:
    cfg = Config()
    cfg.settings["sons"] = False
    eng = Engine(cfg)
    t = time.perf_counter()
    eng.asr = Transcriber(cfg.section("reconnaissance"))
    eng.asr.load()
    print(f"Whisper chargé sur {eng.asr.device} en {time.perf_counter() - t:.1f} s")
    eng.vosk = VoskGrammar(MODELS_DIR / cfg.section("commandes")["modele_vosk"])
    eng.text = TextProcessor(cfg.settings, cfg.vocab_words, cfg.vocab_replacements)
    eng._rebuild_grammar()
    eng.state = ACTIVE

    events = []
    eng.insert = lambda text, hwnd=None, exe=None: (events.append(("TEXTE", text)),
                                                    setattr(eng, "ctx_history", eng.ctx_history + text),
                                                    setattr(eng, "ctx_hwnd", hwnd))
    eng.runner.run = lambda spec, depth=0: (events.append(("ACTION", spec)), "")[1]

    rng = np.random.default_rng(0)
    silence = lambda s: (rng.standard_normal(int(16000 * s)) * 0.002).astype(np.float32)
    audio = [silence(0.8)]
    for p in sorted(Path(folder).glob("*.wav"), key=lambda p: int(p.stem)):
        audio += [read_wav(p), silence(1.0)]
    stream = np.concatenate(audio)

    seg = Segmenter(SileroVAD(), cfg.section("detection_parole"))
    for i in range(0, len(stream) - CHUNK, CHUNK):
        s = seg.feed(stream[i:i + CHUNK])
        if s is None:
            continue
        n = len(events)
        state_before = eng.state
        t = time.perf_counter()
        eng.handle(s)
        ms = (time.perf_counter() - t) * 1000
        new = events[n:] or [("ÉTAT", eng.state) if eng.state != state_before else ("RIEN", eng.last_heard)]
        for kind, val in new:
            print(f"[{len(s) / 16000:4.1f} s audio | {ms:5.0f} ms] {kind:6} {val!r}")


if __name__ == "__main__":
    main(sys.argv[1])
