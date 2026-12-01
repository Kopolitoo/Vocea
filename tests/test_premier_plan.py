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
