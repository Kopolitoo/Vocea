"""Arrêt / redémarrage avec confirmation (commande Windows simulée) et suppression d'une commande Dragon."""
import subprocess
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vocea import engine as engine_mod
from vocea.config import Config
from vocea.editor_model import CommandStore
from vocea.engine import ACTIVE, Engine
from vocea.textproc import TextProcessor


def make_engine(monkeypatch):
    cfg = Config()
    cfg.settings["sons"] = False
    e = Engine(cfg)
    e.text = TextProcessor(cfg.settings, cfg.vocab_words, cfg.vocab_replacements)
    e.state = ACTIVE
    typed, calls = [], []
    e.insert = lambda t, hwnd=None, exe=None: typed.append(t)
    monkeypatch.setattr(engine_mod.winapi, "foreground_window", lambda: 42)
    monkeypatch.setattr(engine_mod.winapi, "window_exe", lambda h: "notepad.exe")
    monkeypatch.setattr(subprocess, "run", lambda args, **kw: calls.append(args))   # aucun vrai arrêt
    from vocea import confirm_ui
    monkeypatch.setattr(confirm_ui, "open_confirm", lambda eng, action, s=10: calls.append(["fenetre", action]))
    monkeypatch.setattr(confirm_ui, "close_confirm", lambda: None)

    class V:
        def recognize(self, s, wake_only=False):
            return "", 0.0
    e.vosk = V()

    def say(text):
        class A:
            def transcribe(self, s, hotwords="", prompt="", _t=text):
                return _t, {"duree_audio": 1.5, "temps": 0.3, "no_speech": 0.01, "logprob": -0.2}
        e.asr = A()
        e.handle(np.zeros(24000, dtype=np.float32), {"voix_ms": 900, "proba_moy": 0.9, "fin": 0})
    return e, say, typed, calls


def test_arret_demande_confirmation(monkeypatch):
    e, say, typed, calls = make_engine(monkeypatch)
    say("Arrête l'ordinateur.")
    assert calls == [["fenetre", "arreter_pc"]]          # la fenêtre s'ouvre, rien n'est éteint
    say("Je confirme.")
    assert calls[-1] == ["shutdown", "/s", "/t", "10"]
    say("Annule l'arrêt.")
    assert calls[-1] == ["shutdown", "/a"]


def test_confirmation_expiree_ou_absente(monkeypatch):
    e, say, typed, calls = make_engine(monkeypatch)
    say("Je confirme.")                                  # aucune demande : c'est du texte
    assert calls == [] and typed and "confirme" in typed[0].lower()
    say("Redémarre l'ordinateur.")
    assert calls == [["fenetre", "redemarrer_pc"]]
    e._confirm["jusqua"] = 0                             # délai de 10 s dépassé
    say("Je confirme.")
    assert not any(c[0] == "shutdown" for c in calls)


def test_fenetre_confirmation_boutons(monkeypatch):
    """La vraie fenêtre : « Annuler » n'éteint rien, le bouton rouge lance l'arrêt (simulé)."""
    import time
    from vocea import confirm_ui, ui
    calls = []
    monkeypatch.setattr(subprocess, "run", lambda args, **kw: calls.append(args))

    class Eng:
        _confirm = {"action": "arreter_pc"}
        def _show(self, k, t): pass
        def power_action(self, name): calls.append(name)
    eng = Eng()
    confirm_ui.open_confirm(eng, "arreter_pc", 10)
    time.sleep(1.5)
    res = {}
    def check(m):
        w = confirm_ui._win
        res["ouverte"] = w is not None and w.alive()
        res["texte"] = w.count.get()
        w.cancel()
    ui.run(check); time.sleep(0.5)
    assert res["ouverte"] and "Annulation automatique dans" in res["texte"]
    assert calls == [] and eng._confirm is None and confirm_ui._win is None
    confirm_ui.open_confirm(eng, "redemarrer_pc", 10); time.sleep(1.0)
    ui.run(lambda m: confirm_ui._win.confirm()); time.sleep(0.5)
    assert calls == ["redemarrer_pc"] and confirm_ui._win is None


def test_supprimer_commande_dragon(tmp_path):
    d = tmp_path / "config"
    d.mkdir()
    (d / "commandes.yaml").write_text('commandes:\n  "copie ça": { touches: ctrl+c }\n'
                                      'desactivees:\n- grouper ça @ brave.exe\n', encoding="utf-8")
    (d / "commandes_dragon.yaml").write_text(
        '# Importé depuis Dragon\ncommandes:\n  "page suivante": { touches: pagedown }\n  "garder": { touches: f5 }\n'
        'applications:\n  brave.exe:\n    "grouper ça": { touches: ctrl+g }\n', encoding="utf-8")
    s = CommandStore(d)
    s.delete(s.find("page suivante", None))
    s.delete(s.find("grouper ça", "brave.exe"))
    s2 = CommandStore(d)
    assert s2.find("page suivante", None) is None and s2.find("grouper ça", "brave.exe") is None
    assert s2.find("garder", None).source == "dragon"
    text = (d / "commandes_dragon.yaml").read_text(encoding="utf-8")
    assert text.startswith("# Importé depuis Dragon") and "page suivante" not in text
    assert s2.disabled == []                             # plus besoin de la garder « désactivée »
