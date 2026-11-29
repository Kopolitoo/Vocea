import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vocea import engine as engine_mod
from vocea import lists
from vocea.lists import AppIndex, canon, parse_key, parse_open
from vocea.winapi import parse_combo


def test_taper():
    cases = {
        "Tapez entrée.": [{"touches": "enter"}], "Taper un trait.": [{"texte": "-"}],
        "Tape B.": [{"texte": "b"}], "Tape majuscule b": [{"texte": "B"}],
        "touche F5": [{"touches": "f5"}], "Tape F cinq": [{"touches": "f5"}],
        "Contrôle S.": [{"touches": "ctrl+s"}], "Tape contrôle majuscule T": [{"touches": "ctrl+shift+t"}],
        "Alt F4": [{"touches": "alt+f4"}], "appuie sur échap": [{"touches": "esc"}],
        "tape bas trois fois": [{"touches": "down*3"}], "tape e accent aigu": [{"texte": "é"}],
        "tape sept": [{"texte": "7"}], "tape arobase": [{"texte": "@"}], "Contrôle plus": [{"touches": "ctrl++"}],
        "Tape la touche tabulation": [{"touches": "tab"}], "taper deux points": [{"texte": ":"}],
        "Tape point d'exclamation": [{"texte": "!"}], "Tape parenthèse ouvrante": [{"texte": "("}],
    }
    for text, expected in cases.items():
        assert parse_key(text) == expected, text
        for step in expected:
            if "touches" in step:
                parse_combo(step["touches"])
    for text in ("contrôle technique", "je tape vite", "Tape-toi la tête", "Alt", "Tapez", "touche pas à ça"):
        assert parse_key(text) is None, text


def test_ouvrir():
    idx = AppIndex()
    names = ["Brave", "Visual Studio Code", "Calculatrice", "Bloc-notes", "Google Chrome",
             "Afficher le fichier journal Dragon", "Explorateur de fichiers", "Paramètres", "Word"]
    idx.entries = [{"nom": n, "cle": canon(n), "type": "startapp", "cible": n} for n in names]
    found = lambda t: (idx.find(parse_open(t)) or {}).get("nom") if parse_open(t) else None
    assert found("Ouvre Brave.") == "Brave"
    assert found("Lance Visual Studio Code") == "Visual Studio Code"
    assert found("ouvre visual") == "Visual Studio Code"
    assert found("Ouvre Chrome") == "Google Chrome"
    assert found("ouvre le bloc-notes") == "Bloc-notes"
    assert found("ouvre la calculatrice") == "Calculatrice"
    assert found("ouvre un fichier") is None
    assert found("ouvre la porte") is None
    assert parse_open("Je vais ouvrir la porte") is None


DICTEE = [  # phrases réellement dictées (journal du 27/11)
    "Je me demande si je dicte du texte à toute vitesse.", "Il a fallu que j'articule lentement.",
    "Je suis vraiment très agréablement surpris !", "Il faudra pouvoir régler ces petits temps de pause.",
    "Je ne comprends pas pourquoi je ne t'ai pas demandé plus tôt de travailler sur un tel projet",
    "Alors que ton logiciel lui me le permet.", "Il ne va plus saisir le raccourci avec le clavier.",
    "Ça a été écrit tout seul.", "Effectivement, si je fais trop de pauses, cela rajoute...",
    "Touche pas à ça, c'est fragile.", "Tape-toi la tête contre le mur.", "Ouvre les yeux, c'est évident.",
    "Lance-toi, tu verras bien.", "Ouvrir une issue sur GitHub pour ce bug.", "Je tape vite au clavier.",
    "Contrôle technique de la voiture demain.", "Alt est une touche du clavier.",
]


def test_pas_de_declenchement_sur_la_dictee():
    bad = [t for t in DICTEE if parse_key(t)]
    assert bad == [], bad
    # « ouvrir » : seulement si la suite est le nom d'un programme
    idx = AppIndex()
    idx.entries = [{"nom": n, "cle": canon(n), "type": "startapp", "cible": n}
                   for n in ("Brave", "GitHub Desktop", "Calculatrice", "Word")]
    bad = [t for t in DICTEE if parse_open(t) and idx.find(parse_open(t))]
    assert bad == [], bad


def test_moteur(monkeypatch):
    from vocea.config import Config
    from vocea.engine import ACTIVE, Engine
    from vocea.textproc import TextProcessor
    cfg = Config()
    cfg.settings["sons"] = False
    e = Engine(cfg)
    e.text = TextProcessor(cfg.settings, cfg.vocab_words, cfg.vocab_replacements)
    e.state = ACTIVE
    typed, keys, launched = [], [], []
    e.insert = lambda t, hwnd=None, exe=None: typed.append(t)
    monkeypatch.setattr(engine_mod.winapi, "foreground_window", lambda: 42)
    monkeypatch.setattr(engine_mod.winapi, "window_exe", lambda h: "notepad.exe")
    monkeypatch.setattr(engine_mod.actions_mod.winapi, "press_combo", lambda c: keys.append(c))
    e.apps.entries = [{"nom": "Brave", "cle": "brave", "type": "startapp", "cible": "Brave"}]
    monkeypatch.setattr(e.apps, "launch", lambda entry: launched.append(entry["nom"]))

    class V:
        def recognize(self, seg, wake_only=False):
            return "", 0.0
    e.vosk = V()
    for text in ("Taper un trait.", "Tape contrôle majuscule T", "Ouvre Brave.", "Tape majuscule b"):
        class A:
            def transcribe(self, seg, hotwords="", prompt="", _t=text):
                return _t, {"duree_audio": 1.5, "temps": 0.3, "no_speech": 0.01, "logprob": -0.2}
        e.asr = A()
        e.handle(np.zeros(24000, dtype=np.float32), {"voix_ms": 900, "proba_moy": 0.9, "fin": 0})
    assert typed == ["-", "B"] and keys == ["ctrl+shift+t"] and launched == ["Brave"]
