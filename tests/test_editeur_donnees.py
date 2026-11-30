import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vocea import config as C
from vocea.editor_model import Command, CommandStore, VocabStore, Word, summarize


def make_dir(tmp_path):
    d = tmp_path / "config"
    d.mkdir()
    (d / "commandes.yaml").write_text(
        'commandes:\n  "copie ça": { touches: ctrl+c }\n  "mon site": { texte: "https://exemple.fr" }\n'
        'applications:\n  code.exe:\n    "palette": { touches: ctrl+shift+p }\n', encoding="utf-8")
    (d / "commandes_dragon.yaml").write_text(
        'commandes:\n  "page suivante": { touches: pagedown }\n  "copie ça": { touches: ctrl+insert }\n'
        'applications:\n  brave.exe:\n    "grouper ça": { touches: ctrl+g }\n', encoding="utf-8")
    (d / "vocabulaire.yaml").write_text("mots_prioritaires: [GitHub]\nmots: [Docker]\n"
                                        "remplacements:\n  chat GPT: ChatGPT\n", encoding="utf-8")
    (d / "vocabulaire_appris.yaml").write_text("mots_prioritaires: [NC2I]\nremplacements:\n  ENNEC 2I: NC2I\n",
                                               encoding="utf-8")
    (d / "vocabulaire_dragon.yaml").write_text("mots: [Tinkercad, Fritzing]\nremplacements:\n  frizing: Fritzing\n",
                                               encoding="utf-8")
    return d


def test_commandes(tmp_path, monkeypatch):
    d = make_dir(tmp_path)
    s = CommandStore(d)
    keys = {(c.phrase, c.app, c.source) for c in s.items}
    assert ("copie ça", None, "vous") in keys and ("copie ça", None, "dragon") not in keys   # la vôtre l'emporte
    assert ("grouper ça", "brave.exe", "dragon") in keys

    # modifier une commande Dragon -> devient la vôtre
    dr = s.find("page suivante", None)
    s.save_command(Command("page suivante", None, [["touches", "pagedown"], ["attendre", 100]]), dr)
    c = s.find("page suivante", None)
    assert c.source == "vous" and summarize(c.steps) == "touches : pagedown · attendre 100 ms"

    # désactiver une commande Dragon -> ignorée par Vocea (la suppression définitive est testée ailleurs)
    s.set_enabled(s.find("grouper ça", "brave.exe"), False)
    assert s.find("grouper ça", "brave.exe").disabled
    monkeypatch.setattr(C, "CONFIG_DIR", d)
    monkeypatch.setattr(C, "COMMANDS_FILE", d / "commandes.yaml")
    monkeypatch.setattr(C, "VOCAB_FILE", d / "vocabulaire.yaml")
    monkeypatch.setattr(C, "SETTINGS_FILE", d / "reglages.yaml")
    cfg = C.Config()
    assert "grouper ça" not in cfg.commands_for("brave.exe")
    assert cfg.commands_for(None)["page suivante"] == [{"touches": "pagedown"}, {"attendre": 100}]

    # réactiver
    s.set_enabled(s.find("grouper ça", "brave.exe"), True)
    assert not s.find("grouper ça", "brave.exe").disabled
    # le fichier Dragon n'a jamais été modifié
    assert "pagedown }" in (d / "commandes_dragon.yaml").read_text(encoding="utf-8")


def test_desactiver_commande_a_vous(tmp_path, monkeypatch):
    d = make_dir(tmp_path)
    s = CommandStore(d)
    s.set_enabled(s.find("mon site", None), False)
    assert CommandStore(d).find("mon site", None).disabled
    patch_config(monkeypatch, d)
    assert "mon site" not in C.Config().commands_for(None)          # Vocea l'ignore
    s = CommandStore(d)
    s.set_enabled(s.find("mon site", None), True)
    assert not CommandStore(d).find("mon site", None).disabled
    assert "mon site" in C.Config().commands_for(None)
    # supprimer une commande désactivée nettoie la liste
    s = CommandStore(d)
    s.set_enabled(s.find("mon site", None), False)
    s.delete(s.find("mon site", None))
    assert CommandStore(d).disabled == []


def test_commandes_fournies_avec_vocea(tmp_path, monkeypatch):
    d = make_dir(tmp_path)
    (d / "commandes_vocea.yaml").write_text('commandes:\n  "nouvel onglet": { touches: ctrl+t }\n'
                                            '  "fermer l\'onglet": { touches: ctrl+w }\n', encoding="utf-8")
    s = CommandStore(d)
    assert s.find("nouvel onglet", None).source == "vocea"
    # supprimer = désactiver : le fichier publié n'est jamais modifié
    s.delete(s.find("nouvel onglet", None))
    assert CommandStore(d).find("nouvel onglet", None).disabled
    assert "nouvel onglet" in (d / "commandes_vocea.yaml").read_text(encoding="utf-8")
    patch_config(monkeypatch, d)
    assert "nouvel onglet" not in C.Config().commands_for(None)
    # modifier = votre version, prioritaire, dans commandes.yaml
    s = CommandStore(d)
    s.save_command(Command("fermer l'onglet", None, [["touches", "ctrl+f4"]]), s.find("fermer l'onglet", None))
    assert CommandStore(d).find("fermer l'onglet", None).source == "vous"
    assert C.Config().commands_for(None)["fermer l'onglet"] == {"touches": "ctrl+f4"}
    assert "ctrl+f4" not in (d / "commandes_vocea.yaml").read_text(encoding="utf-8")


def patch_config(monkeypatch, d):
    monkeypatch.setattr(C, "CONFIG_DIR", d)
    monkeypatch.setattr(C, "COMMANDS_FILE", d / "commandes.yaml")
    monkeypatch.setattr(C, "VOCAB_FILE", d / "vocabulaire.yaml")
    monkeypatch.setattr(C, "SETTINGS_FILE", d / "reglages.yaml")


def test_alias(tmp_path, monkeypatch):
    d = make_dir(tmp_path)
    s = CommandStore(d)
    # commande intégrée (efface ça) : visible, et on peut lui donner des alias
    eff = s.find("efface ça", None)
    assert eff.source == "voix" and eff.steps == [["systeme", "effacer"]]
    s.save_aliases(eff, ["Cephasasah", "EFSS"])
    # commande à vous + alias ; Dragon modifiée + alias
    s.save_command(Command("copie ça", None, [["touches", "ctrl+c"]]), s.find("copie ça", None),
                   aliases=["Go Peace"])
    s.save_command(Command("grouper ça", "brave.exe", [["touches", "ctrl+g"]]), s.find("grouper ça", "brave.exe"),
                   aliases=["groupe ça"])
    s2 = CommandStore(d)
    assert s2.find("efface ça", None).aliases == ["Cephasasah", "EFSS"]
    assert s2.find("copie ça", None).aliases == ["Go Peace"]
    assert s2.find("grouper ça", "brave.exe").aliases == ["groupe ça"]

    patch_config(monkeypatch, d)
    cfg = C.Config()
    assert cfg.commands_for(None)["cephasasah"] == {"commande": "efface ça"}
    assert cfg.commands_for(None)["go peace"] == {"commande": "copie ça"}
    assert cfg.commands_for("brave.exe")["groupe ça"] == {"commande": "grouper ça"}
    assert "groupe ça" not in cfg.commands_for("notepad.exe")
    assert "Go Peace" not in cfg.vocab_replacements          # la dictée n'est pas touchée
    # commandes de fenêtre intégrées
    sp = cfg.system_phrases()
    assert sp["agrandir la fenêtre"] == "agrandir" and sp["afficher le bureau"] == "bureau"
    assert sp["fenêtre suivante"] == "fenetre_suivante" and sp["réduire la fenêtre"] == "reduire"

    # supprimer une commande à vous supprime ses alias
    s2.delete(s2.find("copie ça", None))
    assert "Go Peace" not in CommandStore(d).aliases


def test_vocabulaire(tmp_path, monkeypatch):
    d = make_dir(tmp_path)
    v = VocabStore(d)
    nc = v.find("NC2I")
    assert nc.priority and nc.forms == ["ENNEC 2I"] and nc.source == "appris"
    assert v.find("Fritzing").forms == ["frizing"] and v.find("Fritzing").source == "dragon"

    v.save_word(Word("Fritzing", ["frizing", "Freezing"], True), v.find("Fritzing"))
    v.delete(v.find("Tinkercad"))
    v.save_word(Word("ComfyUI", ["comfy UI"], True))
    v2 = VocabStore(d)
    assert v2.find("Fritzing").source == "vous" and v2.find("Fritzing").forms == ["frizing", "Freezing"]
    assert v2.find("Tinkercad") is None and v2.find("NC2I").forms == ["ENNEC 2I"]

    monkeypatch.setattr(C, "CONFIG_DIR", d)
    monkeypatch.setattr(C, "COMMANDS_FILE", d / "commandes.yaml")
    monkeypatch.setattr(C, "VOCAB_FILE", d / "vocabulaire.yaml")
    monkeypatch.setattr(C, "SETTINGS_FILE", d / "reglages.yaml")
    cfg = C.Config()
    assert "Tinkercad" not in cfg.vocab_words
    assert cfg.vocab_replacements["Freezing"] == "Fritzing" and cfg.vocab_replacements["ENNEC 2I"] == "NC2I"
    assert "ComfyUI" in cfg.vocab_priority
