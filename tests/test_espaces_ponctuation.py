"""Espaces autour de « ; » et des guillemets (ponctuation dite seule ou dans la phrase)."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vocea import engine as engine_mod
from vocea.config import Config
from vocea.engine import ACTIVE, Engine
from vocea.textproc import TextProcessor


def run(monkeypatch, seq):
    cfg = Config()
    cfg.settings["sons"] = False
    cfg.settings["texte"].update(ponctuation_auto="aucune", typographie_fr=True, espace_insecable=False)
    e = Engine(cfg)
    e.text = TextProcessor(cfg.settings, cfg.vocab_words, cfg.vocab_replacements)
    e.state = ACTIVE
    out = []

    def ins(t, hwnd=None, exe=None):
        out.append(t)
        e.ctx_hwnd = hwnd
        e.ctx_history += t
    e.insert = ins
    monkeypatch.setattr(engine_mod.winapi, "foreground_window", lambda: 42)
    monkeypatch.setattr(engine_mod.winapi, "window_exe", lambda h: "notepad.exe")

    class V:
        def recognize(self, s, wake_only=False):
            return "", 0.0
    e.vosk = V()
    for i, text in enumerate(seq):
        class A:
            def transcribe(self, s, hotwords="", prompt="", _t=text):
                return _t, {"duree_audio": 1.2, "temps": 0.3, "no_speech": 0.01, "logprob": -0.2}
        e.asr = A()
        e.handle(np.zeros(19200, dtype=np.float32), {"voix_ms": 800, "proba_moy": 0.9, "fin": 100 + 3 * i})
    return "".join(out)


def test_guillemets_et_point_virgule_dits_seuls(monkeypatch):
    typed = run(monkeypatch, ["Il a dit", "guillemet", "Bonjour", "guillemet", "Et il est parti",
                              "point virgule", "Ensuite on verra", "point"])
    assert typed == 'Il a dit "bonjour" et il est parti ; ensuite on verra.', typed


def test_point_virgule_en_fin_de_phrase(monkeypatch):
    typed = run(monkeypatch, ["Voici la liste point virgule", "Et ensuite"])
    assert typed == "Voici la liste ; et ensuite", typed


def test_guillemet_fermant_puis_point(monkeypatch):
    keys = []
    monkeypatch.setattr(engine_mod.winapi, "press_combo", lambda c: keys.append(c))
    typed = run(monkeypatch, ["Il a dit", "guillemet", "oui", "guillemet", "point"])
    # l'espace tapée après le guillemet fermant est effacée (une touche retour arrière) avant le point
    assert typed == 'Il a dit "oui" .' and keys == ["backspace"], (typed, keys)
