"""« cliquer valider » : analyse de la phrase, choix de l'élément par son nom, aiguillage du moteur."""
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vocea import ecran
from vocea import engine as engine_mod
from vocea.config import Config
from vocea.ecran import Element, best_match, norm
from vocea.engine import ACTIVE, Engine
from vocea.lists import parse_click
from vocea.textproc import TextProcessor


@pytest.mark.parametrize("dit, attendu", [
    ("Cliquer valider.", ("valider", "left", False)),
    ("clique sur le bouton Valider", ("valider", "left", False)),
    ("Cliquez sur Enregistrer sous", ("enregistrer sous", "left", False)),
    ("Cliquets supprimés.", ("supprimes", "left", False)),          # Whisper, dans Gmail
    ("cliquets corbeilles", ("corbeilles", "left", False)),
    ("Clique sur l'onglet Affichage", ("affichage", "left", False)),
    ("clic droit sur Fichier", ("fichier", "right", False)),
    ("double clic sur Ouvrir", ("ouvrir", "left", True)),
])
def test_phrase(dit, attendu):
    assert parse_click(dit) == attendu


@pytest.mark.parametrize("dit", ["clic droit", "double clic", "clic gauche", "pam", "valider",
                                 "Clique sur le lien pour t'inscrire avant demain soir à vingt heures"])
def test_pas_une_demande_de_clic(dit):
    assert parse_click(dit) is None


def els(*specs):
    return [Element(n, t, (10 * i, 10, 10 * i + 8, 18), order=i) for i, (n, t) in enumerate(specs)]


def test_noms():
    assert norm("&Valider…") == "valider" and norm("Copier Ctrl+C") == "copier" and norm("Éditer") == "editer"
    e = els(("Annuler", 50000), ("&Valider", 50000), ("Enregistrer sous…", 50011), ("Aide", 50005))
    assert best_match("valider", e)[0].name == "&Valider"
    assert best_match("Enregistrer", e)[0].name == "Enregistrer sous…"     # début du nom
    assert best_match("valide", e)[0].name == "&Valider"                    # orthographe proche
    assert best_match("aide", e)[0].kind == "lien"
    assert best_match("imprimer", e)[0] is None


def test_preference_bouton_puis_ordre():
    e = els(("Ouvrir", 50007), ("Ouvrir", 50000), ("Ouvrir", 50000))
    el, same = best_match("ouvrir", e)
    assert el.control_type == 50000 and el.order == 1 and same == 3        # le premier bouton


def test_fenetre_windows_hello_protegee(monkeypatch):
    from vocea import acces, winapi
    monkeypatch.setattr(winapi, "window_exe", lambda h: "credentialuibroker.exe")
    monkeypatch.setattr(ecran, "list_elements", lambda h: pytest.fail("ne doit pas lire la fenêtre"))
    monkeypatch.setattr(acces, "available", lambda: False)          # assistant non installé
    ok, msg = ecran.find_and_click(42, "ok")
    assert not ok and "Prunel" in msg
    calls = []
    monkeypatch.setattr(acces, "available", lambda: True)           # assistant installé
    monkeypatch.setattr(acces, "click", lambda name: calls.append(name) or (True, "cliqué"))
    ok, msg = ecran.find_and_click(42, "ok")
    assert ok and calls == ["ok"]
    monkeypatch.setattr(winapi, "window_exe", lambda h: "consent.exe")   # contrôle de compte : assistant
    calls.clear()
    ok, msg = ecran.find_and_click(42, "oui")
    assert ok and calls == ["oui"] and "Contrôle de compte" in msg
    monkeypatch.setattr(winapi, "window_exe", lambda h: "")              # SYSTEM : nom illisible, classe
    monkeypatch.setattr(ecran, "_class_name", lambda h: "Credential Dialog Xaml Host")
    calls.clear()
    assert ecran.find_and_click(42, "non")[0] and calls == ["non"]
    monkeypatch.setattr(winapi, "window_exe", lambda h: "logonui.exe")   # écran de connexion : jamais
    calls.clear()
    assert not ecran.find_and_click(42, "ok")[0] and calls == []


def make_engine(monkeypatch, clicked, executed):
    cfg = Config()
    cfg.settings["sons"] = False
    e = Engine(cfg)
    e.text = TextProcessor(cfg.settings, cfg.vocab_words, cfg.vocab_replacements)
    e.state = ACTIVE
    typed = []
    e.insert = lambda t, hwnd=None, exe=None: typed.append(t)
    monkeypatch.setattr(engine_mod.winapi, "foreground_window", lambda: 42)
    monkeypatch.setattr(engine_mod.winapi, "window_exe", lambda h: "notepad.exe")
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: None)
    monkeypatch.setattr(ecran, "find_and_click",
                        lambda hwnd, t, b="left", d=False, choose=None: clicked.append((t, b, d)) or (True, f"bouton « {t} »"))
    orig = e._execute
    e._execute = lambda p, s, c: executed.append(p) or None

    class V:
        def recognize(self, s, wake_only=False):
            return "", 0.0
    e.vosk = V()

    def say(text):
        class A:
            def transcribe(self, s, hotwords="", prompt=""):
                return text, {"duree_audio": 1.8, "temps": 0.3, "no_speech": 0.01, "logprob": -0.2}
        e.asr = A()
        e.handle(np.zeros(28000, dtype=np.float32), {"voix_ms": 1200, "proba_moy": 0.9, "fin": 0})
    return say, typed


def test_moteur_clique_par_nom(monkeypatch):
    clicked, executed = [], []
    say, typed = make_engine(monkeypatch, clicked, executed)
    say("Cliquer valider.")
    say("Clic droit sur Fichier.")
    assert clicked == [("valider", "left", False), ("fichier", "right", False)] and typed == []


def test_vos_commandes_d_abord(monkeypatch):
    clicked, executed = [], []
    say, typed = make_engine(monkeypatch, clicked, executed)
    say("Clic droit.")                                  # commande fournie : clic droit sous le pointeur
    assert clicked == [] and executed == ["clic droit"]


def test_introuvable_rien_tape(monkeypatch):
    clicked, executed = [], []
    say, typed = make_engine(monkeypatch, clicked, executed)
    monkeypatch.setattr(ecran, "find_and_click", lambda *a, **k: (False, "« imprimer » introuvable"))
    say("Cliquer imprimer.")
    assert typed == []                                   # jamais tapé comme du texte


# ---------------------------------------------------------------- fenêtres de Vocea (Tk)
def test_boutons_tk_lus_directement(tk_root):
    """UI Automation ne voit pas les boutons Tk : Vocea les lit lui-même (« cliquer enregistrer »)."""
    import tkinter as tk
    from tkinter import ttk
    from vocea import ui
    from vocea.ecran import best_match
    root = tk.Toplevel(tk_root)
    try:
        clics = []
        ttk.Button(root, text="Enregistrer", command=lambda: clics.append("ok")).pack()
        ttk.Button(root, text="Supprimer", state="disabled").pack()
        nb = ttk.Notebook(root)
        nb.add(ttk.Frame(nb), text="Commandes")
        nb.add(ttk.Frame(nb), text="Aide-mémoire")
        nb.pack()
        root.update()
        els = ui._collect_tk(root, 0)
        noms = {e.name for e in els}
        assert {"Enregistrer", "Commandes", "Aide-mémoire"} <= noms and "Supprimer" not in noms
        el, _ = best_match("enregistrer", els)
        el.raw()
        assert clics == ["ok"]
        el, _ = best_match("aide memoire", els)
        el.raw()
        assert nb.index("current") == 1
    finally:
        root.destroy()


def test_ouvrir_par_initiales():
    from vocea.lists import AppIndex
    a = AppIndex.__new__(AppIndex)
    import threading
    a._lock = threading.Lock()
    a.entries = [{"cle": "visual studio code", "nom": "Visual Studio Code"},
                 {"cle": "keepassxc", "nom": "KeePassXC"}]
    assert a.find("vs code")["nom"] == "Visual Studio Code"
    assert a.find("vsc")["nom"] == "Visual Studio Code"
    assert a.find("keepass")["nom"] == "KeePassXC"
    assert a.find("keepass xa")["nom"] == "KeePassXC"     # « Ouvrir KeePass XA. » (Whisper)
    assert a.find("keepass x c")["nom"] == "KeePassXC"


# ---------------------------------------------------------------- plusieurs éléments de même nom
def test_choix_par_numero():
    from vocea.lists import parse_choice
    assert parse_choice("Numéro deux.") == 2
    assert parse_choice("2") == 2 and parse_choice("N° 3") == 3
    assert parse_choice("cliquer trois") == 3 and parse_choice("le premier") == 1
    assert parse_choice("annuler") == 0
    assert parse_choice("deux points") is None and parse_choice("bonjour") is None


def test_pastilles_puis_numero(monkeypatch):
    """Deux « Enregistrer » : pastilles numérotées, puis « numéro 2 » clique le second."""
    from vocea import numeros, winapi
    els = [Element("Enregistrer", 50000, (10, 300, 90, 330)), Element("Enregistrer", 50000, (10, 100, 90, 130)),
           Element("Annuler", 50000, (100, 100, 190, 130))]
    monkeypatch.setattr(ecran, "list_elements", lambda h, limit=400: els)
    monkeypatch.setattr(winapi, "window_exe", lambda h: "notepad.exe")
    monkeypatch.setattr(winapi, "window_pid", lambda h: -1)
    monkeypatch.setattr(engine_mod.winapi, "foreground_window", lambda: 42)
    shown, hidden, clicked = [], [], []
    monkeypatch.setattr(numeros, "show", lambda e: shown.append(list(e)))
    monkeypatch.setattr(numeros, "hide", lambda: hidden.append(1))
    monkeypatch.setattr(ecran, "click", lambda el, b="left", d=False: clicked.append(el.rect))
    cfg = Config()
    cfg.settings["sons"] = False
    e = Engine(cfg)
    e.state = ACTIVE
    assert e.click_by_name("enregistrer")
    assert clicked == [] and len(shown) == 1
    assert [x.rect[1] for x in shown[0]] == [100, 300]          # numérotés dans l'ordre de lecture
    assert e._take_choice("numéro cinq", final=True) and clicked == []   # trop grand : refusé, on attend
    assert e._take_choice("numéro deux", final=True)
    assert clicked == [(10, 300, 90, 330)] and hidden
    assert not e._take_choice("numéro deux", final=True)        # plus rien en attente


def test_autre_phrase_retire_les_pastilles(monkeypatch):
    from vocea import numeros
    hidden = []
    monkeypatch.setattr(numeros, "show", lambda e: None)
    monkeypatch.setattr(numeros, "hide", lambda: hidden.append(1))
    cfg = Config()
    cfg.settings["sons"] = False
    e = Engine(cfg)
    e._offer_choice([Element("A", 50000, (0, 0, 9, 9))] * 2, "left", False)
    assert not e._take_choice("bonjour à tous", final=False) and not hidden   # Vosk : on attend Whisper
    assert not e._take_choice("bonjour à tous", final=True) and hidden


def test_un_seul_element_pas_de_pastilles(monkeypatch):
    from vocea import numeros, winapi
    monkeypatch.setattr(ecran, "list_elements", lambda h, limit=400: [Element("Annuler", 50000, (0, 0, 9, 9))])
    monkeypatch.setattr(winapi, "window_exe", lambda h: "notepad.exe")
    monkeypatch.setattr(winapi, "window_pid", lambda h: -1)
    shown, clicked = [], []
    monkeypatch.setattr(numeros, "show", lambda e: shown.append(e))
    monkeypatch.setattr(ecran, "click", lambda el, b="left", d=False: clicked.append(el.name))
    ok, _ = ecran.find_and_click(42, "annuler", choose=lambda *a: shown.append(a))
    assert ok and clicked == ["Annuler"] and shown == []


def test_fenetre_administrateur_via_l_assistant(monkeypatch):
    """Installateur lancé en administrateur : Vocea n'y lit rien, l'assistant clique « Suivant »."""
    from vocea import acces, winapi
    monkeypatch.setattr(ecran, "list_elements", lambda h, limit=400: [])
    monkeypatch.setattr(ecran.time, "sleep", lambda s: None)
    monkeypatch.setattr(winapi, "window_exe", lambda h: "prunel_setup.exe")
    monkeypatch.setattr(winapi, "window_pid", lambda h: -1)
    calls = []
    monkeypatch.setattr(acces, "available", lambda: True)
    monkeypatch.setattr(acces, "click", lambda name, timeout_ms=8000: calls.append(name) or (True, "cliqué"))
    ok, msg = ecran.find_and_click(42, "suivant")
    assert ok and calls == ["suivant"]
    monkeypatch.setattr(acces, "click", lambda name, timeout_ms=8000: (False, "bouton introuvable"))
    assert not ecran.find_and_click(42, "suivant")[0]


@pytest.mark.parametrize("dit, attendu", [
    ("Que dit que oui ?", "oui"), ("Cliquez oui.", "oui"), ("clic non", "non"), ("cliqué OK", "ok"),
    ("oui", None), ("Je pense que oui", None), ("dis-moi oui", None), ("que dit que peut-être", None)])
def test_reponse_fenetre_de_securite(dit, attendu):
    """Contrôle de compte avec une voix fatiguée : « Que dit que oui ? » (Whisper) = « cliquez oui »."""
    from vocea.lists import parse_security_answer
    assert parse_security_answer(dit) == attendu


def test_oui_au_controle_de_compte_ramene_l_installateur(monkeypatch):
    from vocea import lists, winapi
    monkeypatch.setattr(engine_mod.winapi, "foreground_window", lambda: 42)
    monkeypatch.setattr(winapi, "window_exe", lambda h: "consent.exe")
    monkeypatch.setattr(winapi, "main_windows", lambda: [1, 2])
    monkeypatch.setattr(ecran, "find_and_click", lambda *a, **k: (True, "Contrôle de compte : « oui »"))
    appels = []
    monkeypatch.setattr(lists, "front_new_window", lambda before, fg, timeout=10.0, force=False:
                        appels.append((before, force)) or 99)
    cfg = Config()
    cfg.settings["sons"] = False
    e = Engine(cfg)
    e.state = ACTIVE
    assert e.click_by_name("oui")
    import threading, time
    for t in threading.enumerate():
        if t.name == "premier-plan":
            t.join(2)
    assert appels == [({1, 2}, True)]
    appels.clear()
    e.click_by_name("non")                        # « non » : rien à ramener
    time.sleep(0.05)
    assert appels == []


def test_cliquer_non_par_vosk(monkeypatch):
    """« cliquer non » : Vosk le reconnaît (grammaire), Whisper écrivait « Que des canons »
    (journal du 03/12/2026)."""
    import numpy as np
    from vocea import engine as engine_mod
    from vocea.config import Config
    from vocea.engine import ACTIVE, Engine
    from vocea import lists
    from vocea.textproc import TextProcessor
    cfg = Config()
    cfg.settings["sons"] = False
    e = Engine(cfg)
    e.text = TextProcessor(cfg.settings, cfg.vocab_words, cfg.vocab_replacements)
    e.state = ACTIVE
    e._click_phrases = {p for p in lists.vosk_click_phrases()}
    monkeypatch.setattr(engine_mod.winapi, "foreground_window", lambda: 42)
    monkeypatch.setattr(engine_mod.winapi, "window_exe", lambda h: "outlook.exe")
    clics = []
    monkeypatch.setattr(e, "click_by_name", lambda *a: clics.append(a) or True)

    class FakeVosk:
        def recognize(self, seg, wake_only=False):
            return "cliquer non", 0.97

    class PasWhisper:
        def transcribe(self, *a, **k):
            raise AssertionError("Whisper ne doit pas être appelé")
    e.vosk, e.asr = FakeVosk(), PasWhisper()
    e.handle(np.zeros(16000, dtype=np.float32), {"voix_ms": 700, "proba_moy": 0.9, "fin": 1.0})
    assert clics == [("non", "left", False)]
    assert "clique oui" in lists.vosk_click_phrases() and len(lists.vosk_click_phrases()) == 20
