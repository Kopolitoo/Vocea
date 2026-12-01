"""Mots favoris de Whisper : les mots de vos commandes inconnus de Vosk y sont ajoutés."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vocea.commands import VoskGrammar
from vocea.config import Config
from vocea.engine import Engine


def test_mots_inconnus_de_vosk():
    g = VoskGrammar.__new__(VoskGrammar)
    g.vocab = {"ouvrir", "e", "mail", "tape", "entrée"}
    assert g.unknown_words(["e mail zigouplouf", "ouvrir glorbix", "tape entrée", "3d face", "zigouplouf"]) == \
        ["zigouplouf", "glorbix", "face"]
    g.vocab = None                                  # vocabulaire illisible : rien d'ajouté
    assert g.unknown_words(["e mail zigouplouf"]) == []


def test_ordre_des_mots_favoris():
    cfg = Config()
    cfg.vocab_priority = ["Vocea"]
    cfg.vocab_words = ["GitHub", "Vocea"]
    cfg.command_words = ["zigouplouf", "glorbix"]
    assert cfg.hotwords() == "Dictée en français. Vocabulaire : Vocea, zigouplouf, glorbix, GitHub."
    cfg.settings["reconnaissance"]["mots_favoris_max"] = 2
    assert cfg.hotwords() == "Dictée en français. Vocabulaire : Vocea, zigouplouf."


def test_le_moteur_remplit_les_mots_des_commandes():
    cfg = Config()
    cfg.global_commands = {"e mail zigouplouf": {"touches": "a"}, "tape entrée": {"touches": "enter"}}
    e = Engine(cfg)

    class FakeVosk(VoskGrammar):
        def __init__(self):
            self.vocab = {"e", "mail", "tape", "entrée"}

        def build(self, phrases, wake):
            self.phrases = list(phrases)

    e.vosk = FakeVosk()
    cfg.all_command_phrases = lambda: {"e mail zigouplouf", "tape entrée"}
    e._rebuild_grammar()
    assert cfg.command_words == ["zigouplouf"]
    assert "zigouplouf" in cfg.hotwords()
