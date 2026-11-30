"""« ouvrir explorateur de commandes / de vocabulaire » et tri alphabétique sans accents de l'éditeur."""
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vocea import engine as engine_mod
from vocea.config import Config
from vocea.editor import collate
from vocea.engine import ACTIVE, Engine
from vocea.textproc import TextProcessor


def make_engine(monkeypatch, vosk=("", 0.0)):
    cfg = Config()
    cfg.settings["sons"] = False
    e = Engine(cfg)
    e.text = TextProcessor(cfg.settings, cfg.vocab_words, cfg.vocab_replacements)
    e.state = ACTIVE
    typed, opened = [], []
    e.insert = lambda t, hwnd=None, exe=None: typed.append(t)
    e.ui_hooks["editeur_commandes"] = lambda: opened.append("commandes")
    e.ui_hooks["editeur_vocabulaire"] = lambda: opened.append("vocabulaire")
    e.ui_hooks["aide_memoire"] = lambda: opened.append("aide")
    e._open_program = lambda target: opened.append("programme:" + target) or True
    monkeypatch.setattr(engine_mod.winapi, "foreground_window", lambda: 42)
    monkeypatch.setattr(engine_mod.winapi, "window_exe", lambda h: "notepad.exe")
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: None)

    class V:
        def recognize(self, s, wake_only=False):
            return vosk
    e.vosk = V()
    return e, typed, opened


def say(e, text):
    class A:
        def transcribe(self, s, hotwords="", prompt=""):
            return text, {"duree_audio": 2.5, "temps": 0.3, "no_speech": 0.01, "logprob": -0.2}
    e.asr = A()
    e.handle(np.zeros(40000, dtype=np.float32), {"voix_ms": 1800, "proba_moy": 0.9, "fin": 0})


@pytest.mark.parametrize("dit, onglet", [
    ("Ouvrir explorateur de commandes.", "commandes"),
    ("Ouvre l'explorateur de commandes.", "commandes"),
    ("Ouvrir l'explorateur de vocabulaire", "vocabulaire"),
    ("ouvrez l'explorateur de vocabulaire.", "vocabulaire"),
    ("Ouvrir l'aide-mémoire.", "aide"),
    ("Ouvre l'aide mémoire", "aide"),
    ("Quelles sont les commandes ?", "aide"),
])
def test_explorateur_par_whisper(monkeypatch, dit, onglet):
    e, typed, opened = make_engine(monkeypatch)
    say(e, dit)
    assert opened == [onglet] and typed == []          # jamais l'explorateur de fichiers


def test_explorateur_par_vosk(monkeypatch):
    e, typed, opened = make_engine(monkeypatch, vosk=("ouvrir explorateur de vocabulaire", 0.95))
    say(e, "")
    assert opened == ["vocabulaire"]


def test_ouvrir_programme_toujours_possible(monkeypatch):
    e, typed, opened = make_engine(monkeypatch)
    say(e, "Ouvre le bloc-notes.")
    assert opened and opened[0].startswith("programme:")


def test_tri_sans_accents():
    phrases = ["rejoue la macro", "réduire la fenêtre", "redémarrer l'ordinateur", "Recharge la configuration",
               "Zoom", "école", "Éteindre l'ordinateur"]
    assert sorted(phrases, key=collate) == [
        "école", "Éteindre l'ordinateur", "Recharge la configuration", "redémarrer l'ordinateur",
        "réduire la fenêtre", "rejoue la macro", "Zoom"]
    assert sorted([3, 1, 2], key=collate) == [1, 2, 3]


def test_aide_memoire_contenu():
    from vocea.aide import build_sections
    sections = dict(build_sections(Config()))
    assert {"Écoute", "Ponctuation", "Fenêtres", "Raccourcis fournis", "Nombres", "Code", "Ordinateur"} <= set(sections)
    said = lambda theme: " | ".join(s for s, _ in sections[theme])
    assert "au repos" in said("Écoute") and "virgule" in said("Ponctuation")
    assert "réduire la fenêtre" in said("Fenêtres") and "nouvel onglet" in said("Raccourcis fournis")
    assert "ouvrir l'aide-mémoire" in said("Vocea")
    assert "vergule" not in said("Ponctuation")                 # variantes d'écoute : pas à apprendre
    assert all(a not in ("Autres",) for a in sections)            # toute action intégrée a sa description