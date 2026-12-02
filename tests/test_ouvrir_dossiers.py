"""« ouvrir ordinateur », « ouvrir documents »…, type de commande « dossier », « annulez »,
« Guillaumet », et « annuler » après le point ajouté à part (demandes du 02/12/2026)."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vocea import engine as engine_mod
from vocea import lists
from vocea.commands import match_text
from vocea.config import Config
from vocea.engine import ACTIVE, Engine
from vocea.textproc import TextProcessor


def test_dossiers_de_windows(monkeypatch):
    monkeypatch.setattr(lists, "this_pc_name", lambda: "Machin")      # « Ce PC » renommé par l'utilisateur
    cas = {"ouvrir ordinateur": lists.THIS_PC, "ouvrir Machin": lists.THIS_PC, "ouvrir ce PC": lists.THIS_PC,
           "ouvre mes documents": "shell:Personal", "ouvrir le dossier images": "shell:My Pictures",
           "ouvrir vidéos": "shell:My Video", "ouvrir la musique": "shell:My Music",
           "ouvrir téléchargements": "shell:Downloads"}
    for dit, chemin in cas.items():
        assert lists.known_folder(lists.parse_open(dit)) == chemin, dit
    assert lists.known_folder(lists.parse_open("ouvrir Chrome")) is None
    monkeypatch.setattr(lists, "this_pc_name", lambda: "")
    assert lists.known_folder("machin") is None


def test_open_folder_lance_l_explorateur(monkeypatch):
    lance = []
    monkeypatch.setattr("subprocess.Popen", lambda args, **kw: lance.append(args))
    monkeypatch.setattr("vocea.winapi.main_windows", lambda: [])
    monkeypatch.setattr("vocea.winapi.foreground_window", lambda: 0)
    monkeypatch.setattr(lists, "front_new_window", lambda before, fg: None)
    monkeypatch.setenv("VOCEA_ESSAI", r"C:\essai")
    lists.open_folder(r"%VOCEA_ESSAI%\sous dossier")
    assert lance == [["explorer.exe", r"C:\essai\sous dossier"]]


def moteur(monkeypatch, commandes=None):
    cfg = Config()
    cfg.settings["sons"] = False
    cfg.settings["texte"].update(ponctuation_auto="toute", point_final="intelligent", pause_fin_phrase_ms=800)
    e = Engine(cfg)
    e.text = TextProcessor(cfg.settings, cfg.vocab_words, cfg.vocab_replacements)
    e.state = ACTIVE
    out, touches, executed = [], [], []

    def fake_insert(text, hwnd=None, exe=None):
        e._separate_period = 0.0
        out.append(text)
        e.ctx_hwnd = hwnd
        e.ctx_history += text

    e.insert = fake_insert
    monkeypatch.setattr(engine_mod.winapi, "foreground_window", lambda: 42)
    monkeypatch.setattr(engine_mod.winapi, "window_exe", lambda h: "notepad.exe")
    monkeypatch.setattr(engine_mod.winapi, "press_combo", lambda c: touches.append(c))
    if commandes:
        monkeypatch.setattr(cfg, "commands_for", lambda exe: commandes)

    class FakeVosk:
        def recognize(self, seg, wake_only=False):
            return "", 0.0

    e.vosk = FakeVosk()

    def dire(texte, fin=100.0):
        class FakeASR:
            def transcribe(self, seg, hotwords="", prompt=""):
                return texte, {"duree_audio": 1.5, "temps": 0.3, "no_speech": 0.01, "logprob": -0.2}
        e.asr = FakeASR()
        e.handle(np.zeros(24000, dtype=np.float32), {"voix_ms": 1200, "proba_moy": 0.9, "fin": fin})
    return e, out, touches, dire


def test_moteur_ouvrir_documents(monkeypatch):
    ouverts = []
    monkeypatch.setattr(lists, "open_folder", lambda p: ouverts.append(p))
    e, out, touches, dire = moteur(monkeypatch)
    dire("Ouvrir mes documents.")
    assert ouverts == ["shell:Personal"] and out == []


def test_commande_type_dossier(monkeypatch):
    ouverts = []
    monkeypatch.setattr(lists, "open_folder", lambda p: ouverts.append(p))
    e, out, touches, dire = moteur(monkeypatch, {"ouvrir travail": {"dossier": r"D:\TRAVAIL"}})
    dire("Ouvrir travail.")
    assert ouverts == [r"D:\TRAVAIL"]


def test_annulez_est_la_commande_annuler():
    cands = {"annuler", "efface ça", "copie ça"}
    assert match_text("Annulez.", cands, 90) == "annuler"
    assert match_text("Effacez ça.", cands, 90) == "efface ça"
    assert match_text("Bonjour.", cands, 90) is None


def test_guillaumet_est_un_guillemet(monkeypatch):
    e, out, touches, dire = moteur(monkeypatch)
    dire("Guillaumet.")
    assert "".join(out).strip() == '"'
    assert "guillaumet" not in e.text.vosk_punct          # forme de Whisper seulement


def test_annuler_apres_le_point_ajoute_a_part(monkeypatch):
    """Le point de fin de phrase est tapé après la pause : « annuler » l'annule avec la phrase."""
    e, out, touches, dire = moteur(monkeypatch, {"annuler": {"touches": "ctrl+z"}})
    dire("Bonjour à tous.", fin=100.0)
    assert e._pending
    e._commit_pending()                                   # la pause a duré : le point est tapé à part
    assert out[-1] == "."
    dire("Annuler.", fin=110.0)
    assert touches == ["ctrl+z", "ctrl+z"]
    # sans point à part : un seul Ctrl+Z
    touches.clear()
    dire("Annuler.", fin=120.0)
    assert touches == ["ctrl+z"]


def test_very_good_est_une_virgule(monkeypatch):
    """« virgule » écrit « Very good » ou « végule » par Whisper (journal du 02/12/2026)."""
    e, out, touches, dire = moteur(monkeypatch)
    dire("Bonjour")
    dire("Very good.")
    dire("Végule.")
    assert "".join(out).count(",") == 2
    assert "very good" not in e.text.vosk_punct and "végule" not in e.text.vosk_punct


def test_mots_a_essayer():
    from vocea import collecte
    mots = collecte.words_to_try()
    assert "dot" in mots and "cancel" in mots and "pam" in mots
    assert len(mots) == len(set(mots))


def test_alias_de_ponctuation_dits_seuls(monkeypatch):
    """« coma » = virgule, « dot » = point, « point ligne » = point à la ligne, mais seulement dits
    seuls : dans une phrase, « coma » reste « coma » (banc d'essai du 02/12/2026)."""
    e, out, touches, dire = moteur(monkeypatch)
    e.cfg.settings["texte"]["ponctuation_alias"] = {"coma": "virgule", "dot": "point",
                                                    "point ligne": "point à la ligne"}
    e.text = TextProcessor(e.cfg.settings, e.cfg.vocab_words, e.cfg.vocab_replacements)
    assert {"coma", "dot", "point ligne"} <= e.text.vosk_punct          # de vrais mots : aussi pour Vosk
    dire("Bonjour")
    dire("Coma.")
    dire("tout le monde")
    dire("Dot.")
    texte = "".join(out)
    assert texte.startswith("Bonjour,") and texte.rstrip().endswith("monde.")
    out.clear()
    dire("Il est dans le coma depuis hier")
    assert "coma" in "".join(out)
    out.clear()
    dire("Point ligne.")
    assert "".join(out).startswith(".")
