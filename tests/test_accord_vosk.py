"""Accord Vosk + Whisper : Vosk hésite sur une commande complète (confiance 0,5 à 0,8), Whisper
n'y voit pas de commande mais écrit presque la même chose (« Tapet 2 ») : c'est la commande
(cas mesurés dans le journal du 04/12/2026)."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vocea import engine as engine_mod
from vocea.config import Config
from vocea.engine import ACTIVE, Engine
from vocea.textproc import TextProcessor

CMDS = {"glorbix": {"touches": "enter"}, "nouvel onglet": {"touches": "ctrl+t"}}


def moteur(monkeypatch):
    cfg = Config()
    cfg.settings["sons"] = False
    cfg.settings["texte"].update(ponctuation_auto="aucune", point_final="aucun")
    e = Engine(cfg)
    e.text = TextProcessor(cfg.settings, cfg.vocab_words, cfg.vocab_replacements)
    e.state = ACTIVE
    out, touches = [], []

    def fake_insert(text, hwnd=None, exe=None):
        out.append(text)
        e.ctx_hwnd = hwnd
        e.ctx_history += text
    e.insert = fake_insert
    monkeypatch.setattr(engine_mod.winapi, "foreground_window", lambda: 42)
    monkeypatch.setattr(engine_mod.winapi, "window_exe", lambda h: "notepad.exe")
    monkeypatch.setattr(engine_mod.winapi, "press_combo", lambda c: touches.append(c))
    monkeypatch.setattr(engine_mod.winapi, "send_text", lambda t, *a, **k: out.append(t), raising=False)
    monkeypatch.setattr(cfg, "commands_for", lambda exe: CMDS)
    t = {"fin": 100.0}

    def dire(whisper, vosk="", conf=0.0, voix_ms=900):
        class V:
            def recognize(self, seg, wake_only=False):
                return vosk, conf

        class W:
            def transcribe(self, seg, hotwords="", prompt=""):
                return whisper, {"duree_audio": 1.5, "temps": 0.3, "no_speech": 0.01, "logprob": -0.2}
        e.vosk, e.asr = V(), W()
        t["fin"] += 5
        e.handle(np.zeros(24000, dtype=np.float32), {"voix_ms": voix_ms, "proba_moy": 0.9, "fin": t["fin"]})
    return e, out, touches, dire


def test_vosk_hesite_whisper_proche_la_commande(monkeypatch):
    e, out, touches, dire = moteur(monkeypatch)
    dire("Gorbiche.", vosk="glorbix", conf=0.65)
    assert touches == ["enter"] and out == []


def test_liste_tape_contre_l_alpha(monkeypatch):
    e, out, touches, dire = moteur(monkeypatch)
    dire("Tapez contre l'alpha.", vosk="tape contrôle alpha", conf=0.68)
    assert touches == ["ctrl+a"] and out == []


def test_phrase_differente_reste_du_texte(monkeypatch):
    e, out, touches, dire = moteur(monkeypatch)
    dire("Bonne journée.", vosk="nouvel onglet", conf=0.7)
    assert touches == [] and "journée" in "".join(out)


def test_confiance_trop_basse_reste_du_texte(monkeypatch):
    e, out, touches, dire = moteur(monkeypatch)
    dire("Gorbiche.", vosk="glorbix", conf=0.3)
    assert touches == [] and out


def test_phrase_longue_reste_du_texte(monkeypatch):
    e, out, touches, dire = moteur(monkeypatch)
    dire("Il fait beau aujourd'hui sur toute la côte ouest", vosk="glorbix", conf=0.7)
    assert touches == []


def test_desactivable(monkeypatch):
    e, out, touches, dire = moteur(monkeypatch)
    e.cfg.settings["commandes"]["accord_vosk_whisper"] = False
    dire("Gorbiche.", vosk="glorbix", conf=0.65)
    assert touches == [] and out


def test_jamais_d_action_systeme_dangereuse(monkeypatch):
    e, out, touches, dire = moteur(monkeypatch)
    arret = next(p for p, a in e.cfg.system_phrases().items() if a == "arreter_pc")
    appels = []
    monkeypatch.setattr(e, "_execute", lambda *a: appels.append(a))
    dire(arret[:-2] + "ah !", vosk=arret, conf=0.7)
    assert not any(a[0] == arret for a in appels)
