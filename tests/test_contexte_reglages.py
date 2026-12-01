import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vocea import config as config_mod
from vocea import engine as engine_mod
from vocea.config import Config
from vocea.engine import Engine
from vocea.textproc import TextProcessor


def engine(monkeypatch):
    e = Engine(Config())
    monkeypatch.setattr(engine_mod.winapi, "foreground_window", lambda: 42)
    e.ctx_hwnd, e.ctx_history = 42, "précisions !"
    return e


def test_contexte_garde_apres_raccourci(monkeypatch):
    e = engine(monkeypatch)
    e._context_after_command({"touches": "ctrl+z"})
    assert e._prev_char(42) == "!"                      # -> « ! Tapez » avec espace
    e._context_after_command({"touches": "enter"})
    assert e._prev_char(42) == "\n"                     # nouvelle ligne : pas d'espace
    e._context_after_command([{"touches": "shift+tab"}, {"attendre": 100}])
    assert e._prev_char(42) == "\t"


def test_contexte_oublie_apres_clic(monkeypatch):
    e = engine(monkeypatch)
    e._context_after_command({"souris": "clic"})
    assert e._prev_char(42) is None
    e.ctx_hwnd, e.ctx_history = 42, "x"
    e._context_after_command({"macro": "pixel_up.json"})
    assert e._prev_char(42) is None


def test_espace_apres_commande():
    t = TextProcessor({"texte": {}}, [], {})
    assert t.process("Tapez", "!") == " Tapez"
    assert t.process("Il faudra", ".") == " Il faudra"


def test_bruits_de_gorge():
    H = TextProcessor.is_hallucination
    assert H("Mmh.", {}, {"voix_ms": 544, "proba_moy": 0.73})
    assert H("Pula", {}, {"voix_ms": 256, "proba_moy": 0.69})      # court et faible
    assert not H("Pula", {}, {"voix_ms": 600, "proba_moy": 0.9})
    assert H("Hmm hmm", {}, {"voix_ms": 500, "proba_moy": 0.7})


def test_vergueul():
    t = TextProcessor({"texte": {}}, [], {})
    assert t.process("c'est super bien vergueul en plus", None) == "c'est super bien, en plus"


def test_commande_par_le_son():
    from vocea.commands import match_text
    cands = {"tapez entrée", "tape entrée", "copie ça", "annuler", "au repos"}
    assert match_text("Ta paix rentrée.", cands, 90) in ("tapez entrée", "tape entrée")
    for phrase in ("C'est assez chouette.", "Au revoir.", "Merci.", "Il confond.", "D'accord", "Très bien"):
        assert match_text(phrase, cands, 90) is None, phrase


def test_commandes_en_fin_de_phrase_et_enchainees():
    from vocea.commands import split_commands
    c = {"tapez entrée", "copie ça", "colle ça", "page suivante", "pam", "annuler"}
    assert split_commands("Voilà, tapez entrée.", c) == ("Voilà,", ["tapez entrée"])
    assert split_commands("Voilà. Ta paix rentrée.", c) == ("Voilà.", ["tapez entrée"])
    assert split_commands("Copie ça, colle ça.", c) == ("", ["copie ça", "colle ça"])
    assert split_commands("Pam, annuler", c) == ("", ["pam", "annuler"])
    # sans pause marquée avant, ou commande d'un seul mot après du texte : c'est du texte
    assert split_commands("Je passe à la page suivante.", c)[1] == []
    assert split_commands("Il faut tout annuler.", c)[1] == []
    assert split_commands("Bon, annuler.", c)[1] == []
    assert split_commands("Ça peut rentrer.", c)[1] == []


def test_ponctuation_dictee_tolerante():
    t = TextProcessor({"texte": {}}, [], {})
    assert t.process("Merci beaucoup. A la ligne. A bientôt.", None) == "Merci beaucoup.\nA bientôt."
    assert t.process("C'est incroyable ! Point d'exclamation !", None) == "C'est incroyable !"
    assert t.process("Comment vas-tu point d'interrogation ?", None) == "Comment vas-tu ?"


def test_evaluation_alignement():
    from vocea.evaluation import align, expected_parts, words
    d, ops = align(words("Leur fils leur a donné leurs clés."), words("Leur fils leur a donné leur clé."))
    assert d == 2 and [o[0] for o in ops].count("~") == 2
    assert expected_parts("Voilà{tapez entrée}") == ("Voilà", ["tapez entrée"])
    assert expected_parts("Merci.\\nÀ bientôt") == ("Merci.\nÀ bientôt", [])


def test_alphabet_non_latin():
    assert TextProcessor.is_hallucination("« Давай, go ! »")
    assert TextProcessor.is_hallucination("ご視聴ありがとうございました")
    assert not TextProcessor.is_hallucination("Ça coûte 15 € à l'œil, déjà vu ?")


def test_repetition_sur_son_faible(monkeypatch):
    e = engine(monkeypatch)
    e.ctx_history = "On a bien un sous-de-ligne. C'est assez chouette"
    assert e._is_repeat("C'est assez chouette.", {"voix_ms": 416, "proba_moy": 0.55})
    assert not e._is_repeat("C'est assez chouette.", {"voix_ms": 1200, "proba_moy": 0.9})   # vraiment redit
    assert not e._is_repeat("Autre chose.", {"voix_ms": 416, "proba_moy": 0.55})


def test_set_setting_garde_les_commentaires(tmp_path, monkeypatch):
    f = tmp_path / "reglages.yaml"
    f.write_text("# entête\ntexte:\n  injection: presse_papiers   # commentaire\n"
                 "  pause_fin_phrase_ms: 1200   # pause\nsons: true\n", encoding="utf-8")
    monkeypatch.setattr(config_mod, "PERSONAL_SETTINGS_FILE", f)
    config_mod.set_setting("texte", "pause_fin_phrase_ms", 2200)
    config_mod.set_setting("texte", "ponctuation_auto", "aucune")
    out = f.read_text(encoding="utf-8")
    assert "  pause_fin_phrase_ms: 2200   # pause" in out
    assert "  ponctuation_auto: aucune" in out and "# entête" in out and "# commentaire" in out
    import yaml
    d = yaml.safe_load(out)
    assert d["texte"]["pause_fin_phrase_ms"] == 2200 and d["sons"] is True


def test_reglages_personnels_hors_du_fichier_publie(tmp_path, monkeypatch):
    """Les menus écrivent dans reglages_perso.yaml, qui passe avant reglages.yaml (jamais modifié) :
    une mise à jour de Vocea ne se heurte plus à vos réglages (01/12/2026)."""
    ref = tmp_path / "reglages.yaml"
    ref.write_text("detection_parole:\n  silence_fin_ms: 450   # pause\n  seuil: 0.5\n", encoding="utf-8")
    perso = tmp_path / "reglages_perso.yaml"
    monkeypatch.setattr(config_mod, "SETTINGS_FILE", ref)
    monkeypatch.setattr(config_mod, "PERSONAL_SETTINGS_FILE", perso)
    avant = ref.read_text(encoding="utf-8")
    config_mod.set_setting("detection_parole", "silence_fin_ms", 300)
    assert ref.read_text(encoding="utf-8") == avant                 # la référence n'est pas touchée
    texte = perso.read_text(encoding="utf-8")
    assert texte.startswith("# Vos réglages personnels") and "  silence_fin_ms: 300" in texte
    u = config_mod.user_settings()
    assert u["detection_parole"] == {"silence_fin_ms": 300, "seuil": 0.5}
    c = Config()
    assert c.section("detection_parole")["silence_fin_ms"] == 300
    assert c.section("detection_parole")["seuil"] == 0.5
