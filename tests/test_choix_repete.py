"""« Vouliez-vous dire ? » : la même phrase courte redite sans commande -> les 3 commandes les
plus proches, plus « écrire le texte » (demande du 03/12/2026). Plus besoin de « mal compris »."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vocea import choix_ui
from vocea import engine as engine_mod
from vocea.config import Config
from vocea.engine import ACTIVE, Engine
from vocea.textproc import TextProcessor


def moteur(monkeypatch, commandes):
    cfg = Config()
    cfg.settings["sons"] = False
    cfg.settings["texte"].update(ponctuation_auto="aucune", point_final="aucun")
    e = Engine(cfg)
    e.text = TextProcessor(cfg.settings, cfg.vocab_words, cfg.vocab_replacements)
    e.state = ACTIVE
    out, touches, montre = [], [], []

    def fake_insert(text, hwnd=None, exe=None):
        out.append(text)
        e.ctx_hwnd = hwnd
        e.ctx_history += text
    e.insert = fake_insert
    monkeypatch.setattr(engine_mod.winapi, "foreground_window", lambda: 42)
    monkeypatch.setattr(engine_mod.winapi, "window_exe", lambda h: "notepad.exe")
    monkeypatch.setattr(engine_mod.winapi, "press_combo", lambda c: touches.append(c))
    monkeypatch.setattr(cfg, "commands_for", lambda exe: commandes)
    monkeypatch.setattr(choix_ui, "show", lambda eng, heard, options: montre.append([o["label"] for o in options]))
    monkeypatch.setattr(choix_ui, "close", lambda: None)

    class Rien:
        def recognize(self, seg, wake_only=False):
            return "", 0.0
    e.vosk = Rien()
    t = {"fin": 100.0}

    def dire(texte, voix_ms=900):
        class FakeASR:
            def transcribe(self, seg, hotwords="", prompt=""):
                return texte, {"duree_audio": 1.5, "temps": 0.3, "no_speech": 0.01, "logprob": -0.2}
        e.asr = FakeASR()
        t["fin"] += 5
        e.handle(np.zeros(24000, dtype=np.float32), {"voix_ms": voix_ms, "proba_moy": 0.9, "fin": t["fin"]})
    return e, out, touches, montre, dire


CMDS = {"ferme l'onglet": {"touches": "ctrl+w"}, "nouvel onglet": {"touches": "ctrl+t"},
        "copie ça": {"touches": "ctrl+c"}, "glorbix": {"touches": "enter"}}


def test_meme_erreur_redite_propose_les_commandes(monkeypatch):
    e, out, touches, montre, dire = moteur(monkeypatch, CMDS)
    dire("Fermez l'on rigole")              # 1re fois : tapé comme d'habitude
    assert "".join(out).strip().startswith("Fermez")
    out.clear()
    dire("fermez l'on rigole.")             # 2e fois : pas retapé, choix proposés
    assert out == [] and montre
    assert montre[0][0] == "ferme l'onglet" and montre[0][-1].startswith("écrire")
    dire("Numéro un.")                      # à la voix
    assert touches == ["ctrl+w"] and e._cmd_choice is None


def test_annuler_le_choix_ne_fait_pas_ctrl_z(monkeypatch):
    cmds = {**CMDS, "annuler": {"touches": "ctrl+z"}}
    e, out, touches, montre, dire = moteur(monkeypatch, cmds)
    dire("Grobix")
    dire("Grobix")
    assert montre and e._cmd_choice
    dire("Annuler.")
    assert touches == [] and e._cmd_choice is None


def test_ecrire_le_texte_quand_meme(monkeypatch):
    e, out, touches, montre, dire = moteur(monkeypatch, CMDS)
    dire("Ferme lon")
    out.clear()
    dire("Ferme lon")
    n = len(e._cmd_choice["options"])
    assert e.pick_command_choice(n)          # dernier bouton : « écrire « … » »
    assert "ferme lon" in "".join(out).lower() and touches == []


def test_phrases_differentes_ou_longues_rien_ne_change(monkeypatch):
    e, out, touches, montre, dire = moteur(monkeypatch, CMDS)
    dire("Bonjour à tous")
    dire("Comment allez-vous")
    dire("Il fait beau aujourd'hui sur toute la côte ouest du pays")
    dire("Il fait beau aujourd'hui sur toute la côte ouest du pays")
    assert montre == [] and len(out) == 4


def test_choix_expire(monkeypatch):
    e, out, touches, montre, dire = moteur(monkeypatch, CMDS)
    dire("Fermez l'on rigole")
    dire("Fermez l'on rigole")
    e._cmd_choice["jusqua"] = 0
    out.clear()
    dire("Numéro un.")
    assert touches == []                     # trop tard : « numéro un » redevient du texte


def test_desactivable(monkeypatch):
    e, out, touches, montre, dire = moteur(monkeypatch, CMDS)
    e.cfg.settings["commandes"]["proposer_si_repete"] = False
    dire("Fermez l'on rigole")
    dire("Fermez l'on rigole")
    assert montre == []


def test_fenetre_des_choix(tk_root, monkeypatch):
    from vocea import ui
    monkeypatch.setattr(ui, "run", lambda fn: fn(tk_root))
    choisi = []

    class Moteur:
        def pick_command_choice(self, n):
            choisi.append(n)
    choix_ui.show(Moteur(), "fermez l'on rigole", [{"label": "ferme l'onglet"}, {"label": "écrire « x »"}])
    top = choix_ui._state["top"]
    boutons = []

    def chercher(w):
        for c in w.winfo_children():
            if c.winfo_class() == "TButton":
                boutons.append(c)
            chercher(c)
    chercher(top)
    assert [b.cget("text") for b in boutons] == ["1    ferme l'onglet", "2    écrire « x »", "Annuler"]
    boutons[0].invoke()
    for t in list(__import__("threading").enumerate()):
        if t.name == "choix":
            t.join(2)
    assert choisi == [1] and choix_ui._state["top"] is None


def test_open_colle_au_nom_propose_le_programme(monkeypatch):
    """« open claude » compris « OpenCLUD » (un seul mot) : on cherche quand même le programme."""
    from vocea import lists
    assert lists.parse_open_colle("OpenCLUD") == "openclud"[4:]
    assert lists.parse_open_colle("ouvrirglorbix") == "glorbix"
    assert lists.parse_open_colle("ouvrier") is None and lists.parse_open_colle("open") is None
    e, out, touches, montre, dire = moteur(monkeypatch, CMDS)
    e.apps.entries = [{"nom": "Claude"}, {"nom": "Calculatrice"}, {"nom": "Paint"}]
    ouverts = []
    monkeypatch.setattr(e, "_open_program", lambda cible: ouverts.append(cible) or True)
    dire("OpenCLUD.")
    dire("OpenCLUD")
    assert montre and montre[0][0] == "ouvrir Claude"
    dire("Numéro un.")
    assert ouverts == ["claude"]


def test_redire_la_commande_fenetre_ouverte(monkeypatch):
    """Aucun choix ne va : la commande redite autrement (même une seule fois) remplace les choix."""
    e, out, touches, montre, dire = moteur(monkeypatch, CMDS)
    dire("Grobix")
    dire("Grobix")
    assert len(montre) == 1
    out.clear()
    dire("Fermez l'on rigole")               # une seule fois, mais la fenêtre est ouverte
    assert out == [] and len(montre) == 2 and montre[1][0] == "ferme l'onglet"
    dire("Numéro un.")
    assert touches == ["ctrl+w"]


def test_commande_bien_comprise_ferme_la_fenetre(monkeypatch):
    e, out, touches, montre, dire = moteur(monkeypatch, CMDS)
    dire("Grobix")
    dire("Grobix")
    assert e._cmd_choice
    dire("Copie ça.")
    assert touches == ["ctrl+c"] and e._cmd_choice is None


def test_fenetre_ouverte_phrase_longue_tapee(monkeypatch):
    e, out, touches, montre, dire = moteur(monkeypatch, CMDS)
    dire("Grobix")
    dire("Grobix")
    out.clear()
    dire("Il fait beau aujourd'hui sur toute la côte ouest du pays")
    assert "beau" in "".join(out) and len(montre) == 1
