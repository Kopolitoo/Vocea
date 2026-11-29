import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vocea import engine as engine_mod
from vocea.config import Config
from vocea.engine import Engine
from vocea.textproc import TextProcessor


# ------------------------------------------------------------ bruits
def test_hallucinations_sur_bruit():
    H = TextProcessor.is_hallucination
    assert H("Thank you.")                                             # toujours
    assert H("www.microsoft.com", {}, {"voix_ms": 200, "proba_moy": 0.6})
    assert H("Merci.", {}, {"voix_ms": 900, "proba_moy": 0.62})        # ventre : voix faible
    assert not H("Merci.", {}, {"voix_ms": 450, "proba_moy": 0.93})    # vrai « merci »
    assert H("Q.", {}, {"voix_ms": 280, "proba_moy": 0.7})
    assert not H("Je ne comprends pas.", {}, {"voix_ms": 1500, "proba_moy": 0.6})


# ------------------------------------------------------------ point final retenu
def make_engine(monkeypatch):
    cfg = Config()
    e = Engine(cfg)
    typed = []

    def fake_insert(text, hwnd=None, exe=None):
        typed.append(text)
        e.ctx_hwnd = hwnd
        e.ctx_history += text

    e.insert = fake_insert
    monkeypatch.setattr(engine_mod.winapi, "foreground_window", lambda: 42)
    e.ctx_hwnd = 42
    e.ctx_history = "On dirait que par moments"
    return e, typed


def test_pause_courte_la_phrase_continue(monkeypatch):
    e, typed = make_engine(monkeypatch)
    e._pending = {"hwnd": 42, "fin_voix": 100.0}
    # nouvelle prise de parole de 2 s émise à t=102.6 -> la voix reprend vers 100.85 : 0,85 s de pause
    e._resolve_pending(2.0, {"fin": 102.6})
    assert typed == [] and e._pending is None


def test_pause_longue_point_ajoute(monkeypatch):
    e, typed = make_engine(monkeypatch)
    e._pending = {"hwnd": 42, "fin_voix": 100.0}
    e._resolve_pending(2.0, {"fin": 104.0})          # 2,25 s de pause
    assert typed == ["."]


def test_pas_de_point_dans_une_autre_fenetre(monkeypatch):
    e, typed = make_engine(monkeypatch)
    e._pending = {"hwnd": 7, "fin_voix": 100.0}       # l'utilisateur a changé de fenêtre
    e._commit_pending()
    assert typed == []


def test_minuterie(monkeypatch):
    e, typed = make_engine(monkeypatch)
    monkeypatch.setattr(engine_mod.time, "time", lambda: 200.0)
    e._pending = {"hwnd": 42, "fin_voix": 199.5}
    e._check_pending()
    assert typed == []                                # 0,5 s : trop tôt
    e._pending = {"hwnd": 42, "fin_voix": 198.0}
    e._check_pending()
    assert typed == ["."]
