"""« Commande seule » : une commande n'est exécutée que dite seule, entre deux pauses ;
durée de la pause réglable depuis le menu Réglages rapides."""
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vocea import engine as engine_mod
from vocea.config import Config
from vocea.engine import ACTIVE, Engine
from vocea.textproc import TextProcessor


def moteur(monkeypatch, seule: bool):
    cfg = Config()
    cfg.settings["sons"] = False
    cfg.settings["texte"].update(ponctuation_auto="aucune", point_final="garder")
    cfg.settings["commandes"]["commande_seule"] = seule
    e = Engine(cfg)
    e.text = TextProcessor(cfg.settings, cfg.vocab_words, cfg.vocab_replacements)
    e.state = ACTIVE
    out, executed = [], []

    def fake_insert(text, hwnd=None, exe=None):
        out.append(text)
        e.ctx_hwnd = hwnd
        e.ctx_history += text

    e.insert = fake_insert
    e.runner.run = lambda spec, depth=0: (executed.append(spec), "")[1]
    monkeypatch.setattr(engine_mod.winapi, "foreground_window", lambda: 42)
    monkeypatch.setattr(engine_mod.winapi, "window_exe", lambda h: "notepad.exe")

    class FakeVosk:
        def recognize(self, seg, wake_only=False):
            return "", 0.0

    e.vosk = FakeVosk()

    def dire(texte):
        class FakeASR:
            def transcribe(self, seg, hotwords="", prompt=""):
                return texte, {"duree_audio": 2.5, "temps": 0.3, "no_speech": 0.01, "logprob": -0.2}
        e.asr = FakeASR()
        e.handle(np.zeros(16000 * 2, dtype=np.float32), {"voix_ms": 1800, "proba_moy": 0.9})
    return e, out, executed, dire


def test_sans_reglage_texte_puis_commande_d_un_trait(monkeypatch):
    e, out, executed, dire = moteur(monkeypatch, seule=False)
    dire("Ça marche bien, tapez entrée.")
    assert "".join(out) == "Ça marche bien"
    assert executed == [{"touches": "enter"}]


def test_commande_seule_texte_puis_commande_reste_du_texte(monkeypatch):
    e, out, executed, dire = moteur(monkeypatch, seule=True)
    dire("Ça marche bien, tapez entrée.")
    assert executed == []
    assert "tapez entrée" in "".join(out)


def test_commande_seule_commandes_enchainees_sans_pause(monkeypatch):
    e, out, executed, dire = moteur(monkeypatch, seule=True)
    dire("Tapez entrée, tapez entrée.")
    assert executed == []


def test_commande_seule_dite_seule_fonctionne(monkeypatch):
    e, out, executed, dire = moteur(monkeypatch, seule=True)
    dire("Ça marche bien.")
    dire("Tapez entrée.")
    assert executed == [{"touches": "enter"}]
    assert "".join(out) == "Ça marche bien"


def test_menu_reglages_rapides_pause_et_commande_seule(monkeypatch):
    from vocea import tray
    cfg = Config()
    e = SimpleNamespace(cfg=cfg, audio=object(), applied=[])
    e._apply_config = lambda: e.applied.append(1)
    ecrit = []

    def fake_set(section, key, value):
        ecrit.append((section, key, value))
        cfg.settings.setdefault(section, {})[key] = value

    monkeypatch.setattr(tray, "set_setting", fake_set)
    monkeypatch.setattr(cfg, "reload", lambda: None)
    menu = tray.Tray._quick_settings(SimpleNamespace(engine=e, _toggle_overlay=lambda: None))
    sous = {str(i.text): i for i in menu.items}
    pause = {str(i.text): i for i in sous["Pause avant une commande"].submenu.items}
    assert "Courte (0,45 s)" in pause and pause["Courte (0,45 s)"].checked
    pause["Longue (0,8 s)"](None)
    assert ecrit[-1] == ("detection_parole", "silence_fin_ms", 800) and e.applied
    assert pause["Longue (0,8 s)"].checked and not pause["Courte (0,45 s)"].checked
    seule = pause["Commande seule (dite entre deux pauses)"]
    assert not seule.checked
    seule(None)
    assert ecrit[-1] == ("commandes", "commande_seule", True) and seule.checked
