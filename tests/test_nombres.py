"""Nombres en chiffres (option texte.nombres) et commande « réduire la fenêtre » via l'alias Whisper."""
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vocea import engine as engine_mod
from vocea.config import Config
from vocea.engine import ACTIVE, Engine
from vocea.nombres import to_digits
from vocea.textproc import TextProcessor


@pytest.mark.parametrize("dit, ecrit", [
    ("J'ai essayé cinq fois.", "J'ai essayé 5 fois."),
    ("vingt-deux euros", "22 euros"),
    ("quatre-vingt-dix-sept ans", "97 ans"),
    ("soixante et onze", "71"),
    ("vingt et un jours", "21 jours"),
    ("deux cents personnes", "200 personnes"),
    ("mille cinq cents", "1500"),
    ("deux mille vingt-six", "2026"),
    ("trois millions deux cent mille", "3 200 000"),
    ("le troisième étage", "le 3e étage"),
    ("le vingt et unième siècle", "le 21e siècle"),
    ("vingt pour cent des gens", "20 % des gens"),
    ("zéro six douze trente-quatre cinquante-six soixante-dix-huit", "06 12 34 56 78"),
    ("deux, trois, quatre", "2, 3, 4"),
    ("un, deux, trois", "1, 2, 3"),
    ("entre un et cinq", "entre 1 et 5"),
    ("un et une", "un et une"),
    # pièges : articles et sens non numériques
    ("un fauteuil neuf", "un fauteuil neuf"),
    ("une voiture", "une voiture"),
    ("neuf ans", "9 ans"),
    ("tous les deux.", "tous les deux."),
    ("tous les deux jours", "tous les 2 jours"),
    ("pour cent personnes", "pour cent personnes"),
])
def test_to_digits(dit, ecrit):
    assert to_digits(dit) == ecrit


def test_option_lettres():
    cfg = Config()
    s = dict(cfg.settings)
    s["texte"] = dict(s.get("texte") or {}, nombres="chiffres", ponctuation_auto="toute")
    assert TextProcessor(s, [], {}).process("Il a vingt-deux ans.", None) == "Il a 22 ans."
    s["texte"]["nombres"] = "lettres"
    assert TextProcessor(s, [], {}).process("Il a vingt-deux ans.", None) == "Il a vingt-deux ans."


@pytest.mark.parametrize("dit, point, virgule", [
    ("27,8.", "27.8.", "27,8."),
    ("2600,81 euros", "2600.81 euros", "2600,81 euros"),
    ("27898227,78", "27898227.78", "27898227,78"),
    ("2600 euros 80", "2600.80 euros", "2600,80 euros"),
    ("vingt-sept virgule huit", "27.8", "27,8"),
    ("un virgule cinq kilos", "1.5 kilos", "1,5 kilos"),
    ("zéro virgule zéro cinq", "0.05", "0,05"),
    # inchangés
    ("Bonjour virgule comment vas-tu", "Bonjour, comment vas-tu", "Bonjour, comment vas-tu"),
    ("2600 euros 80 personnes", "2600 euros 80 personnes", "2600 euros 80 personnes"),
    ("1, 2, 3", "1, 2, 3", "1, 2, 3"),
])
def test_separateur_decimal(dit, point, virgule):
    for sep, attendu in ((".", point), (",", virgule)):
        s = {"texte": {"typographie_fr": True, "point_final": "garder", "separateur_decimal": sep}}
        assert TextProcessor(s, [], {}).process(dit, None) == attendu


def test_reduire_fenetre_alias_whisper(monkeypatch, tmp_path):
    # configuration de test (indépendante de vos commandes personnelles, non publiées)
    import shutil
    from vocea import config as C
    d = tmp_path / "config"
    d.mkdir()
    shutil.copy(C.CONFIG_DIR / "reglages.yaml", d / "reglages.yaml")
    shutil.copy(C.CONFIG_DIR / "commandes_vocea.yaml", d / "commandes_vocea.yaml")
    (d / "commandes.yaml").write_text("alias:\n  radio LF NET: réduire la fenêtre\n", encoding="utf-8")
    for name, value in (("CONFIG_DIR", d), ("COMMANDS_FILE", d / "commandes.yaml"),
                        ("VOCAB_FILE", d / "vocabulaire.yaml"), ("SETTINGS_FILE", d / "reglages.yaml")):
        monkeypatch.setattr(C, name, value)
    cfg = Config()
    cfg.settings["sons"] = False
    e = Engine(cfg)
    e.text = TextProcessor(cfg.settings, cfg.vocab_words, cfg.vocab_replacements)
    e.state = ACTIVE
    typed, actions = [], []
    e.insert = lambda t, hwnd=None, exe=None: typed.append(t)
    e.window_action = lambda name, *a, **k: actions.append(name)
    monkeypatch.setattr(engine_mod.winapi, "foreground_window", lambda: 42)
    monkeypatch.setattr(engine_mod.winapi, "window_exe", lambda h: "notepad.exe")
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: None)

    class V:
        def recognize(self, s, wake_only=False):
            return "", 0.0
    e.vosk = V()

    class A:
        def transcribe(self, s, hotwords="", prompt=""):
            return "Radio, LF, NET.", {"duree_audio": 2.0, "temps": 0.3, "no_speech": 0.01, "logprob": -0.2}
    e.asr = A()
    e.handle(np.zeros(32000, dtype=np.float32), {"voix_ms": 1300, "proba_moy": 0.9, "fin": 0})
    assert typed == [] and actions == ["reduire"]


@pytest.mark.parametrize("dit, ecrit", [
    ("au point.", "au point."),
    ("avec un séparateur décimal au point.", "avec un séparateur décimal au point."),
    ("On a fait le point.", "On a fait le point."),
    ("Merci point", "Merci."),
    ("Bonjour point", "Bonjour."),
])
def test_point_final_ou_nom(dit, ecrit):
    s = {"texte": {"typographie_fr": True, "point_final": "garder"}}
    assert TextProcessor(s, [], {}).process(dit, None) == ecrit


def test_duree_plausible_commande_vosk():
    from vocea.engine import plausible_duration
    assert not plausible_duration("touche guillemet", 150)     # un « les » bref
    assert plausible_duration("touche guillemet", 700)
    assert plausible_duration("pam", 120)
    assert plausible_duration("tape entrée", 500)
    assert plausible_duration("tape entrée", None)             # durée inconnue : on ne bloque pas