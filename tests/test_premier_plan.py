"""« ouvrir … » : la fenêtre du programme lancé passe au premier plan (Windows simulé)."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vocea.lists import front_new_window


class FakeWin:
    """Fenêtres simulées : `appear` = nombre d'appels avant que la nouvelle fenêtre (99) apparaisse."""

    def __init__(self, fg, appear=2, pids=None):
        self.fg, self.appear, self.calls, self.activated = fg, appear, 0, []
        self.pids = pids or {}

    def main_windows(self):
        self.calls += 1
        return [99, 1, 2] if self.calls > self.appear else [1, 2]

    def foreground_window(self):
        return self.fg

    def window_pid(self, h):
        return self.pids.get(h, 1234)

    def activate(self, h):
        self.activated.append(h)
        self.fg = h
        return True


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += s


def run(win, fg_before=1, timeout=10.0):
    c = Clock()
    return front_new_window({1, 2}, fg_before, timeout, win=win, sleep=c.sleep, clock=c)


def test_nouvelle_fenetre_mise_devant():
    w = FakeWin(fg=1)
    assert run(w) == 99
    assert w.activated == [99]


def test_deja_devant_rien_a_faire():
    w = FakeWin(fg=99, appear=0)
    assert run(w) == 99
    assert w.activated == []


def test_utilisateur_passe_ailleurs():
    w = FakeWin(fg=2)                 # il a changé de fenêtre pendant le démarrage
    assert run(w) is None
    assert w.activated == []


def test_fenetre_de_vocea_active():
    w = FakeWin(fg=2, pids={2: os.getpid()})   # l'aide-mémoire ou l'éditeur de Vocea
    assert run(w) == 99


def test_aucune_fenetre_abandon():
    w = FakeWin(fg=1, appear=10**6)
    assert run(w, timeout=2.0) is None
    assert w.activated == []


# ---------------------------------------------------------------- programme déjà ouvert
from vocea.lists import match_window

WINS = [
    {"hwnd": 1, "exe": "brave.exe", "titre": "Claude - Brave", "aumid": ""},
    {"hwnd": 2, "exe": "notepad.exe", "titre": "Sans titre – Bloc-notes",
     "aumid": "Microsoft.WindowsNotepad_8wekyb3d8bbwe!App"},
    {"hwnd": 3, "exe": "code.exe", "titre": "lists.py - VOCEA - Visual Studio Code", "aumid": ""},
    {"hwnd": 4, "exe": "explorer.exe", "titre": "Documents", "aumid": ""},
    {"hwnd": 5, "exe": "winword.exe", "titre": "Rapport - Word", "aumid": ""},
    {"hwnd": 6, "exe": "claude.exe", "titre": "Claude", "aumid": "Claude_pzs8sxrjxfjjc!Claude"},
]


def test_meme_programme_par_identifiant():
    e = {"nom": "Bloc-notes", "cle": "bloc notes", "type": "startapp",
         "cible": "Microsoft.WindowsNotepad_8wekyb3d8bbwe!App"}
    assert match_window(e, WINS) == 2


def test_claude_pas_l_onglet_du_navigateur():
    e = {"nom": "Claude", "cle": "claude", "type": "startapp", "cible": "Claude_pzs8sxrjxfjjc!Claude"}
    assert match_window(e, WINS) == 6                      # l'appli, pas l'onglet « Claude - Brave »
    assert match_window(e, WINS[:1]) is None               # appli fermée : on la lance


def test_raccourci_par_exe_et_titre():
    brave = {"nom": "Brave", "cle": "brave", "type": "fichier", "cible": r"x\Brave.lnk", "genre": ".lnk"}
    assert match_window(brave, WINS, "brave.exe") == 1
    code = {"nom": "Visual Studio Code", "cle": "visual studio code", "type": "startapp",
            "cible": "Microsoft.VisualStudioCode"}
    assert match_window(code, WINS) == 3                   # par la fin du titre


def test_dossier_et_document():
    dossier = {"nom": "Documents", "cle": "documents", "type": "fichier", "cible": r"C:\U\Documents",
               "genre": "dossier"}
    assert match_window(dossier, WINS) == 4
    doc = {"nom": "Rapport", "cle": "rapport", "type": "fichier", "cible": r"D:\bureau\Rapport.docx",
           "genre": ".docx"}
    assert match_window(doc, WINS) == 5


def test_rien_d_ouvert():
    e = {"nom": "Calculatrice", "cle": "calculatrice", "type": "startapp",
         "cible": "Microsoft.WindowsCalculator_8wekyb3d8bbwe!App"}
    assert match_window(e, WINS) is None


def test_apres_controle_de_compte_force():
    """Après « cliquer oui », Windows rend la main à la fenêtre d'avant (2) : on ramène quand même
    l'installateur (99) devant."""
    w = FakeWin(fg=2)
    c = Clock()
    assert front_new_window({1, 2}, 0, 10.0, win=w, sleep=c.sleep, clock=c, force=True) == 99
    assert w.activated == [99]
