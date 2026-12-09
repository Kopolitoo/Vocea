"""Bouton « Dupliquer » de l'éditeur de commandes (vraie fenêtre Tk, fichiers temporaires)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_editeur_donnees import make_dir  # noqa: E402


def test_dupliquer_une_commande(tk_root, tmp_path, monkeypatch):
    from vocea import config, editor, editor_model
    d = make_dir(tmp_path)
    monkeypatch.setattr(editor, "CommandStore", lambda *a, **k: editor_model.CommandStore(d), raising=False)
    monkeypatch.setattr(editor, "VocabStore", lambda *a, **k: editor_model.VocabStore(d), raising=False)
    cfg = config.Config.__new__(config.Config)
    cfg.settings, cfg.vocab_words, cfg.vocab_priority = {}, [], []
    eng = type("FauxMoteur", (), {"cfg": cfg})()
    w = editor.EditorWindow(tk_root, eng)
    try:
        tab = w.cmds
        assert int(tab.t_alias.cget("height")) == 9
        orig = next(c for c in tab.store.items if c.phrase == "mon site")
        tab._select_obj(orig)
        tab.load(orig)
        assert str(tab.btn_dup.cget("state")) == "normal"
        tab.duplicate()
        assert tab.current is None and tab.dirty
        assert tab.v_phrase.get() == "mon site copie"
        assert tab.steps == [list(s) for s in orig.steps]
        tab.v_phrase.set("mon autre site")
        assert tab.save()
        phrases = {c.phrase for c in editor_model.CommandStore(d).items}
        assert {"mon site", "mon autre site"} <= phrases          # l'original est gardé
    finally:
        w.top.destroy()
