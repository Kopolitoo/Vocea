"""Secrets : coffre de Windows, Windows Hello (simulé), jamais dans le journal ni la vignette."""
import logging
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vocea import coffre
from vocea import engine as engine_mod
from vocea.config import Config
from vocea.editor_model import summarize, spec_to_steps
from vocea.engine import ACTIVE, Engine

NOM = "essai-pytest-vocea"
SECRET = "Tr3s-S€cret!42"


@pytest.fixture
def coffre_essai():
    coffre.save(NOM, SECRET)
    yield
    coffre.delete(NOM)


def make_engine(monkeypatch, hello=(True, "vérifié")):
    cfg = Config()
    cfg.settings["sons"] = False
    e = Engine(cfg)
    e.state = ACTIVE
    typed, shown, hello_calls = [], [], []
    e.display_listeners.append(lambda kind, text: shown.append(text))
    monkeypatch.setattr(engine_mod.winapi, "foreground_window", lambda: 42)
    monkeypatch.setattr(engine_mod.winapi, "activate", lambda h, timeout=1.0: True)
    monkeypatch.setattr(engine_mod.winapi, "type_unicode", lambda text, newline_combo="enter": typed.append(text))
    monkeypatch.setattr(coffre, "verify", lambda msg, timeout=60: hello_calls.append(msg) or hello)
    return e, typed, shown, hello_calls


def test_coffre_aller_retour(coffre_essai):
    assert coffre.read(NOM) == SECRET and coffre.exists(NOM) and NOM in coffre.names()
    assert coffre.read("nexiste-pas-vocea") is None


def test_secret_tape_apres_hello(monkeypatch, coffre_essai, caplog):
    e, typed, shown, hello = make_engine(monkeypatch)
    caplog.set_level(logging.DEBUG)
    inserted = e.runner.run({"secret": NOM})
    assert typed == [SECRET] and len(hello) == 1 and NOM in hello[0]
    assert inserted == ""                                  # « efface ça » ne le connaît pas
    assert SECRET not in caplog.text and all(SECRET not in s for s in shown)
    assert SECRET not in e.ctx_history


def test_hello_refuse(monkeypatch, coffre_essai, caplog):
    e, typed, shown, hello = make_engine(monkeypatch, hello=(False, "annulé"))
    e.runner.run({"secret": NOM})
    assert typed == [] and any("non tapé" in s for s in shown)
    assert SECRET not in caplog.text


def test_secret_absent(monkeypatch):
    e, typed, shown, hello = make_engine(monkeypatch)
    e.runner.run({"secret": "nexiste-pas-vocea"})
    assert typed == [] and hello == []                     # pas de Windows Hello pour rien


def test_pas_pendant_une_macro(monkeypatch, coffre_essai):
    e, typed, shown, hello = make_engine(monkeypatch)
    e.recorder.active = True
    e.runner.run({"secret": NOM})
    assert typed == [] and hello == []
    e.recorder.active = False


def test_resume_editeur():
    steps = spec_to_steps({"secret": "banque"})
    assert steps == [["secret", "banque"]] and summarize(steps) == "secret « banque » (Windows Hello)"
