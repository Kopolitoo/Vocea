"""Configuration de pytest.

Les scripts d'essai manuels (micro, GPU, fichiers WAV, vraie souris) ne sont pas des tests
automatiques : ils se lancent à la main, un par un (voir README). pytest les ignore.
"""
import os
import sys
import threading

import pytest

collect_ignore = [
    "test_apprentissage_reel.py",
    "test_bout_en_bout.py",
    "test_cliquer_reel.py",
    "test_demarrage.py",
    "test_macros_lecture.py",
    "test_pauses_reel.py",
]

_exit = {"code": 0}


@pytest.fixture(autouse=True)
def collecte_temporaire(tmp_path, monkeypatch):
    """Les exemples de voix collectés pendant les tests vont dans un dossier temporaire,
    jamais dans data/."""
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from vocea import collecte
    monkeypatch.setattr(collecte, "COLLECTE_DIR", tmp_path / "collecte")
    # vos réglages personnels : jamais ceux de la machine pendant les tests
    from vocea import config
    monkeypatch.setattr(config, "PERSONAL_SETTINGS_FILE", tmp_path / "reglages_perso.yaml")
    # les fenêtres ouvertes par les tests ne prennent pas le premier plan (pas d'appui sur Alt)
    from vocea import winapi
    monkeypatch.setattr(winapi, "activate", lambda hwnd, timeout=1.0: True)
    return tmp_path / "collecte"


@pytest.fixture(scope="session")
def tk_root():
    """Une seule racine Tk pour tous les tests : en créer une deuxième après la première
    échoue sur les machines de GitHub (« Can't find a usable init.tcl »)."""
    import tkinter as tk
    r = tk.Tk()
    r.withdraw()
    yield r
    r.destroy()


def pytest_sessionfinish(session, exitstatus):
    _exit["code"] = int(exitstatus)


def pytest_unconfigure(config):
    # Certains tests démarrent le fil des fenêtres de Vocea (Tk). À la fermeture de Python,
    # Tk se bloque s'il tourne encore dans un autre fil : pytest ne rendrait jamais la main.
    # Les résultats sont déjà affichés ici : on quitte directement, avec le bon code.
    if any(t.name == "fenetres" and t.is_alive() for t in threading.enumerate()):
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(_exit["code"])
