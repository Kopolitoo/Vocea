import sys

import pytest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vocea import engine as engine_mod
from vocea import lists
from vocea.lists import AppIndex, canon, parse_key, parse_open
from vocea.winapi import parse_combo


def test_taper():
    cases = {
        "Tapez entrée.": [{"touches": "enter"}], "Taper un trait.": [{"touches": "enter"}], "Tape moins.": [{"texte": "-"}],
        "Tape underscore": [{"texte": "_"}],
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
    monkeypatch.setattr(e.apps, "open_window", lambda entry: None)   # Brave pas déjà ouvert sur cette machine

    class V:
        def recognize(self, seg, wake_only=False):
            return "", 0.0
    e.vosk = V()
    for text in ("Tape moins.", "Tape contrôle majuscule T", "Ouvre Brave.", "Tape majuscule b"):
        class A:
            def transcribe(self, seg, hotwords="", prompt="", _t=text):
                return _t, {"duree_audio": 1.5, "temps": 0.3, "no_speech": 0.01, "logprob": -0.2}
        e.asr = A()
        e.handle(np.zeros(24000, dtype=np.float32), {"voix_ms": 900, "proba_moy": 0.9, "fin": 0})
    assert typed == ["-", "B"] and keys == ["ctrl+shift+t"] and launched == ["Brave"]


@pytest.mark.parametrize("dit, tape", [
    ("Tape alpha", "a"), ("taper Écho.", "e"), ("Tapez Québec", "q"), ("tape Noël", "n"),
    ("tape François", "f"), ("tape youpi", "y"), ("tape zoulou", "z"), ("tape Golgoth", "g"),
    ("tape majuscule Roméo", "R"),
    ("tape alpha bravo charlie", "abc"),
    ("tape majuscule kilo oscar papa oscar lima", "Kopol"),
    ("tape alpha majuscule bravo", "aB"),
    ("tape alpha trois fois", "aaa"),
    ("tape maj alpha", "A"), ("Tape Maj. Roméo.", "R"), ("tape maj kilo oscar", "Ko"),
    ("tape mage alpha", "A"), ("tape Madge bravo", "B"), ("tape alpha mag bravo", "aB"),
])
def test_alphabet_epele(dit, tape):
    assert parse_key(dit) == [{"texte": tape}]


def test_tape_toujours_en_touches(monkeypatch):
    """« tape … » : vraies touches même en mode collage ; la dictée, elle, reste collée."""
    from vocea import actions, config as C
    from vocea.engine import Engine
    cfg = C.Config()
    cfg.settings.setdefault("texte", {})["injection"] = "presse_papiers"
    e = Engine(cfg)
    methods = []
    monkeypatch.setattr(engine_mod, "insert_text", lambda text, method="", **k: methods.append((text, method)))
    monkeypatch.setattr(engine_mod.winapi, "foreground_window", lambda: 42)
    monkeypatch.setattr(engine_mod.winapi, "window_exe", lambda h: "notepad.exe")
    monkeypatch.setattr(engine_mod.winapi, "window_pid", lambda h: -1)
    e._run_list(parse_key("tape tango"), "tape tango")
    e.insert("Bonjour à tous.")
    assert methods == [("t", "frappe"), ("Bonjour à tous.", "presse_papiers")]


@pytest.mark.parametrize("dit, touches", [
    ("Tapez CTRL et ALPHA", "ctrl+a"), ("tape contrôle plus s", "ctrl+s"), ("contrôle et maj et t", "ctrl+shift+t"),
    ("tape alt et F4", "alt+f4"),
    ("tape contrôle plus", "ctrl++"), ("contrôle plus", "ctrl++"),           # « plus » en dernier : la touche +
])
def test_et_plus_entre_les_touches(dit, touches):
    assert parse_key(dit) == [{"touches": touches}]


def test_vosk_combinaison_hors_liste(monkeypatch):
    """Vosk comprend « tape contrôle alpha » (pas dans la liste toute faite) : exécuté, pas tapé en texte."""
    import numpy as np
    from vocea import config as C
    from vocea.engine import ACTIVE, Engine
    from vocea.textproc import TextProcessor
    cfg = C.Config()
    e = Engine(cfg)
    e.text = TextProcessor(cfg.settings, cfg.vocab_words, cfg.vocab_replacements)
    e.state = ACTIVE
    e._list_phrases = lists.vosk_phrases()
    assert "tape contrôle alpha" not in e._list_phrases
    pressed, typed = [], []
    monkeypatch.setattr(engine_mod.winapi, "foreground_window", lambda: 42)
    monkeypatch.setattr(engine_mod.winapi, "window_exe", lambda h: "notepad.exe")
    from vocea import actions
    monkeypatch.setattr(actions.winapi, "press_combo", lambda c: pressed.append(c))
    e.insert = lambda t, hwnd=None, exe=None: typed.append(t)

    class V:
        def recognize(self, s, wake_only=False):
            return "tape contrôle alpha", 1.0
    e.vosk = V()
    e.handle(np.zeros(16000, dtype=np.float32), {"voix_ms": 1500, "proba_moy": 0.9, "fin": 0})
    assert pressed == ["ctrl+a"] and typed == []


def test_fenetres_de_vocea_en_touches(monkeypatch):
    import os
    from vocea import config as C
    from vocea.engine import Engine
    e = Engine(C.Config())
    methods = []
    monkeypatch.setattr(engine_mod, "insert_text", lambda text, method="", **k: methods.append(method))
    monkeypatch.setattr(engine_mod.winapi, "window_exe", lambda h: "pythonw.exe")
    monkeypatch.setattr(engine_mod.winapi, "window_pid", lambda h: os.getpid())
    e.insert("texte", hwnd=42)
    assert methods == ["frappe"]


def test_alphabet_complet_et_prudent():
    assert "".join(lists.SPELLING_ALPHABET.values()) == "abcdefghijklmnopqrstuvwxyz"
    assert parse_key("tape contrôle alpha") == [{"touches": "ctrl+a"}]
    assert parse_key("Victor") is None                        # sans « tape » : c'est de la dictée
    assert parse_key("tape alpha Victor bonjour") is None      # un mot qui n'est pas une lettre : rien
    assert lists.vosk_phrases()["tape alpha"] == [{"texte": "a"}]
    assert lists.vosk_phrases()["tape maj alpha"] == [{"texte": "A"}]
    assert parse_key("mage alpha") is None and parse_key("Mage noir") is None   # « mage » seulement après « tape »


def test_taper_un_est_le_chiffre_1():
    """« taper un » se dit comme « taper 1 » : c'est le chiffre, pas un article."""
    from vocea.lists import parse_key
    assert parse_key("taper un") == [{"texte": "1"}]
    assert parse_key("tape une") == [{"texte": "1"}]
    assert parse_key("taper un trois fois") == [{"texte": "111"}]
    assert parse_key("taper contrôle un") == [{"touches": "ctrl+1"}]
    # « un » suivi d'un symbole reste un article
    assert parse_key("taper un tiret") == [{"texte": "-"}]
    assert parse_key("taper un plus") == [{"texte": "+"}]
    assert parse_key("taper une étoile") == [{"texte": "*"}]
    assert parse_key("taper l") == [{"texte": "l"}]                  # la lettre, pas « l' »
    assert parse_key("taper majuscule l") == [{"texte": "L"}]


def test_vosk_connait_lettres_simples_et_chiffres():
    """« taper bé », « taper un » : sans eux dans la grammaire, Vosk n'entendait que « tape »
    et Whisper écrivait « top bn », « top eo »…"""
    from vocea.lists import vosk_phrases
    v = vosk_phrases()
    assert v["taper b"] == [{"texte": "b"}] and v["tape l"] == [{"texte": "l"}]
    assert v["taper un"] == [{"texte": "1"}] and v["tape zéro"] == [{"texte": "0"}]
    assert all(v[k] for k in v)


def test_maj_plutot_que_majuscule():
    """L'utilisateur dit « maj » : « taper maj bé » (B), « taper maj i grec » (Y), « contrôle maj sierra »."""
    from vocea.lists import parse_key, vosk_phrases
    assert parse_key("taper maj bé") == [{"texte": "B"}]
    assert parse_key("taper maj i grec") == [{"texte": "Y"}]
    assert parse_key("taper contrôle maj sierra") == [{"touches": "ctrl+shift+s"}]
    v = vosk_phrases()
    assert v["taper maj b"] == [{"texte": "B"}] and v["taper maj bravo"] == [{"texte": "B"}]


def test_sigles_de_whisper_pour_taper_une_lettre():
    """« taper l » dit vite : Whisper écrit « TPL », « KPD », « TAPX », « Tapeka »… (enregistrements réels)."""
    from vocea.lists import parse_key
    for heard, want in [("TPL.", "l"), ("KPD.", "d"), ("TAPX.", "x"), ("Tapeka.", "k"), ("TAPEU", "u"),
                        ("Tpk.", "k"), ("TPMJD.", "D"), ("KPA.", "a")]:
        assert parse_key(heard) == [{"texte": want}], heard
    # mots ordinaires et déclencheurs seuls : rien
    for heard in ("Tapez.", "Taper", "tape", "Tapis.", "Top.", "TP", "Topics.", "Bonjour.", "Tapis grec."):
        assert parse_key(heard) is None, heard


def test_grec_seul_et_accents():
    from vocea.lists import parse_key, vosk_phrases
    assert parse_key("tape maj grec") == [{"texte": "Y"}]          # Vosk perd le « i » de « i grec »
    v = vosk_phrases()
    assert "tape accent circonflexe" not in v                      # entendu à la place de « e accent circonflexe »
    assert v["taper e accent circonflexe"] == [{"texte": "ê"}] and v["tape c cedille"] == [{"texte": "ç"}]
    assert parse_key("taper chapeau") == [{"texte": "^"}]


def test_tapentre_dit_d_un_trait():
    """« tapentré » : Whisper écrit « Tapez en entrée », « Tapé à entrer » (lecture du 01/12/2026)."""
    from vocea.lists import parse_key
    for t in ("Tapez en entrée.", "Tapé à entrer.", "Tapez à entrée"):
        assert parse_key(t) == [{"touches": "enter"}], t
    assert parse_key("taper a") == [{"texte": "a"}]            # la lettre a reste la lettre a


def test_page_suivante_et_precedente():
    """« tapez page suivante », « tapez maj page suivante » (demande du 03/12/2026)."""
    from vocea import lists
    assert lists.parse_key("tapez page suivante") == [{"touches": "pagedown"}]
    assert lists.parse_key("Tapez maj page suivante.") == [{"touches": "shift+pagedown"}]
    assert lists.parse_key("taper page précédente") == [{"touches": "pageup"}]
    assert "tape page suivante" in lists.vosk_phrases()


def test_selectionne_la_ligne():
    from vocea.commands import match_text
    from vocea.config import Config
    cmds = Config().commands_for(None)
    assert cmds["sélectionne la ligne"] == {"touches": "home shift+end"}
    assert match_text("Sélectionnez la ligne.", set(cmds), 90) == "sélectionne la ligne"
