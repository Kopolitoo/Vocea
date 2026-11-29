"""Rejoue une séquence réelle du journal à travers le moteur (Whisper et Vosk simulés)."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vocea import engine as engine_mod
from vocea.config import Config
from vocea.engine import ACTIVE, Engine
from vocea.textproc import TextProcessor


def test_sequence(monkeypatch):
    cfg = Config()
    cfg.settings["sons"] = False
    cfg.settings["texte"].update(ponctuation_auto="toute", point_final="intelligent", pause_fin_phrase_ms=1200)
    e = Engine(cfg)
    e.text = TextProcessor(cfg.settings, cfg.vocab_words, cfg.vocab_replacements)
    e.state = ACTIVE
    out = []

    def fake_insert(text, hwnd=None, exe=None):
        out.append(text)
        e.ctx_hwnd = hwnd
        e.ctx_history += text

    e.insert = fake_insert
    executed = []
    e.runner.run = lambda spec, depth=0: (executed.append(spec), "")[1]
    monkeypatch.setattr(engine_mod.winapi, "foreground_window", lambda: 42)
    monkeypatch.setattr(engine_mod.winapi, "window_exe", lambda h: "claude.exe")

    class FakeVosk:
        def recognize(self, seg, wake_only=False):
            return "", 0.0

    e.vosk = FakeVosk()
    # (texte Whisper, durée s, voix ms, proba, instant de fin)
    seq = [("Effectivement, si je fais trop de pauses, cela rajoute...", 6.6, 4960, 0.91, 100.0),
           ("un petit truc en plus.", 2.3, 1216, 0.85, 102.0),
           ("C'est assez chouette.", 1.7, 928, 0.85, 106.0),
           ("C'est assez chouette.", 1.2, 416, 0.55, 108.0),          # recopie fantôme
           ("Ta paix rentrée.", 1.7, 1056, 0.87, 112.0),
           ("« Давай, go ! »", 1.5, 900, 0.85, 116.0),               # alphabet cyrillique
           ("Ça marche bien, tapez entrée.", 2.5, 1800, 0.9, 120.0)]  # texte + commande d'un trait
    for text, dur, voix, p, fin in seq:
        class FakeASR:
            def transcribe(self, seg, hotwords="", prompt="", _t=text):
                return _t, {"duree_audio": dur, "temps": 0.3, "no_speech": 0.01, "logprob": -0.2}
        e.asr = FakeASR()
        e.handle(np.zeros(int(16000 * dur), dtype=np.float32),
                 {"voix_ms": voix, "proba_moy": p, "fin": fin})
    typed = "".join(out)
    assert typed == ("Effectivement, si je fais trop de pauses, cela rajoute un petit truc en plus. "
                     "C'est assez chouette.Ça marche bien"), typed   # après Entrée : nouvelle ligne
    assert executed == [{"touches": "enter"}, {"touches": "enter"}]
