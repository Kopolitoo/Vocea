import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vocea import winapi
from vocea.commands import match_text
from vocea.config import Config, normalize_phrase
from vocea.dragon_import import parse_commands_xml, parse_sendkeys, parse_vocabulary, rtf_to_text
from vocea.textproc import TextProcessor

SETTINGS = {"texte": {"typographie_fr": True, "point_final": "garder", "ponctuation_dictee": {"arobase": "@"}}}


def tp(**over):
    s = {"texte": dict(SETTINGS["texte"], **over)}
    return TextProcessor(s, ["GitHub", "useState"], {"chat GPT": "ChatGPT"})


# ---------------------------------------------------------------- texte
def test_ponctuation_dictee():
    t = tp()
    assert t.process("Bonjour virgule comment ça va point d'interrogation", None) == "Bonjour, comment ça va ?"
    assert t.process("Bonjour, virgule, comment vas-tu point", None) == "Bonjour, comment vas-tu."
    assert t.process("Merci point à la ligne à bientôt", None) == "Merci.\nÀ bientôt"
    assert t.process("Premier nouveau paragraphe deuxième", None) == "Premier\n\n2e"
    assert t.process("Il a dit ouvrez les guillemets oui fermez les guillemets", None) == "Il a dit « oui »"


def test_point_milieu_non_converti():
    assert tp().process("C'est un point important.", None) == "C'est un point important."


def test_typographie_fr():
    t = tp()
    assert t.process("Attention!", None) == "Attention !"
    assert t.process("Voici la liste: un, deux", None) == "Voici la liste : 1, 2"
    assert tp(nombres="lettres").process("Voici la liste: un, deux", None) == "Voici la liste : un, deux"
    assert t.process("Va sur https://exemple.fr à 10:30", None) == "Va sur https://exemple.fr à 10:30"


def test_continuite():
    t = tp()
    assert t.process("Et ensuite on verra.", "e") == " et ensuite on verra."
    assert t.process("bonjour", ".") == " Bonjour"
    assert t.process("Bonjour", "\n") == "Bonjour"
    assert t.process("GitHub est pratique", "e") == " GitHub est pratique"
    assert t.process("PDF joint", "e") == " PDF joint"
    assert t.process("Salut", None) == "Salut"
    assert t.process("monde", "'") == "monde"


def test_vocabulaire():
    t = tp()
    assert t.process("J'utilise github et chat GPT", None) == "J'utilise GitHub et ChatGPT"
    assert t.process("le hook usestate", None) == "le hook useState"


def test_code():
    t = tp()
    assert t.process("camel nom utilisateur", None) == "nomUtilisateur"
    assert t.process("snake get user id", " ") == "get_user_id"
    assert t.process("constante max retry", None) == "MAX_RETRY"
    assert t.process("Pascal user service.", None) == "UserService"
    assert t.process("return value.", "(", code_mode=True) == "return value"


def test_hallucinations():
    assert TextProcessor.is_hallucination("Sous-titres réalisés par la communauté d'Amara.org")
    assert not TextProcessor.is_hallucination("Merci beaucoup")


# ---------------------------------------------------------------- commandes
def test_match_text():
    cands = {"copie ça", "pam", "au travail", "ferme l'onglet"}
    assert match_text("Copie ça.", cands, 90) == "copie ça"
    assert match_text("Pam !", cands, 90) == "pam"
    assert match_text("Au travail.", cands, 90) == "au travail"
    assert match_text("Ferme l’onglet", cands, 90) == "ferme l'onglet"
    assert match_text("Copie ça dans le dossier", cands, 90) is None
    assert normalize_phrase("Point-virgule !") == "point virgule"


def test_combos():
    assert winapi.parse_combo("ctrl+shift+s") == ([0x11, 0x10], ord("S"), 1)
    assert winapi.parse_combo("alt+f4") == ([0x12], 0x73, 1)
    assert winapi.parse_combo("tab*3") == ([], 0x09, 3)
    assert winapi.parse_combo("ctrl++")[1] == winapi.resolve_key("+")[0]


def test_config_charge():
    cfg = Config()
    assert "copie ça" in cfg.commands_global          # fournie avec Vocea (pas une commande personnelle)
    assert cfg.system_phrases()["au repos"] == "repos"
    assert cfg.app_settings("Claude.exe").get("retour_ligne") == "shift+enter"
    assert "palette de commandes" in cfg.commands_for("code.exe")
    assert "palette de commandes" not in cfg.commands_for("notepad.exe")


# ---------------------------------------------------------------- Dragon
def test_vocabulaire_dragon():
    words, repl = parse_vocabulary("Kubernetes\nNC2I\\enne cé deux i\n\\virgule\nOAuth\\o auth\n\n")
    assert words == ["Kubernetes", "NC2I", "OAuth"]
    assert repl == {"enne cé deux i": "NC2I", "o auth": "OAuth"}


def test_sendkeys():
    assert parse_sendkeys("{Ctrl+s}") == [{"touches": "ctrl+s"}]
    assert parse_sendkeys("Bonjour{Enter 2}{Shift+Tab}x{{}") == [
        {"texte": "Bonjour"}, {"touches": "enter*2"}, {"touches": "shift+tab"}, {"texte": "x{"}]


DRAGON_XML = r'''<?xml version="1.0" encoding="windows-1252"?>
<!DOCTYPE MyCommands SYSTEM "http://www.scansoft.com/NaturallySpeaking/Support/MyCommands/MyCmds11.dtd">
<MyCommands version="2.0" language="0x40c">
  <Commands type="global">
    <Command name="mon adresse" group="" enabled="true" states="">
      <description></description>
      <contents type="STEXT"><![CDATA[{\rtf1\ansi{\fonttbl{\f0 Arial;}}\f0 prenom@exemple.fr\par Rue de l'\'e9glise}]]></contents>
    </Command>
    <Command name="sauve tout" group="" enabled="true" states="">
      <contents type="SCRIPT"><![CDATA[Sub Main
    SendKeys "{Ctrl+s}"
    Wait 200
    ButtonClick 1,2
End Sub]]></contents>
    </Command>
    <Command name="ouvre &lt;dossier&gt;" group="" enabled="true" states="">
      <contents type="SCRIPT"><![CDATA[SendKeys ListVar1]]></contents>
    </Command>
    <Command name="complexe" group="" enabled="true" states="">
      <contents type="SCRIPT"><![CDATA[Dim x
If x = 1 Then SendKeys "a"]]></contents>
    </Command>
  </Commands>
  <Commands type="application" application="winword" company="Microsoft">
    <Command name="gras" group="" enabled="true" states="">
      <contents type="SCRIPT"><![CDATA[SendSystemKeys "{Ctrl+g}"]]></contents>
    </Command>
  </Commands>
</MyCommands>'''


def test_commandes_dragon():
    glob, apps, rejected = parse_commands_xml(DRAGON_XML)
    assert glob["mon adresse"] == {"texte": "prenom@exemple.fr\nRue de l'église"}
    assert glob["sauve tout"] == [{"touches": "ctrl+s"}, {"attendre": 200}, {"souris": "double_clic"}]
    assert apps == {"winword.exe": {"gras": {"touches": "ctrl+g"}}}
    assert len(rejected) == 2
    assert any("ouvre <dossier>" in r for r in rejected)


def test_rtf():
    assert rtf_to_text(r"{\rtf1\ansi Caf\'e9\par fin}") == "Café\nfin"


def test_analyse_lecture_memes_mots_autre_ecriture():
    """« trois » = « 3 », « euros » = « € », « 15% » = « 15 % » ; « tapez un trait » = « tapez entrée »."""
    from vocea.evaluation import align, command_key, pipeline, words
    assert align(words("corrige trois bugs et ajoute deux fonctions"), words("corrige 3 bugs et ajoute 2 fonctions"))[0] == 0
    assert align(words("Ça coûte 49,90 euros, soit 15 % de moins."), words("Ça coûte 49.90€, soit 15% de moins."))[0] == 0
    assert command_key("tapez un trait") == command_key("tapez entrée")
    cfg = Config()
    tp = TextProcessor(cfg.settings, [], {})
    assert pipeline("Tapez un trait.", tp, set()) == ("", ["tapez un trait"])
    assert pipeline("Bonjour à tous.", tp, set())[1] == []


# ------------------------------------------------- « activer toutes majuscules / minuscules »
def test_prefixe_majuscules_minuscules():
    from vocea.textproc import TextProcessor
    t = TextProcessor({"texte": {}}, ["GitHub"], {})
    assert t.process("Activez toutes majuscules, attention danger.", ".") == " ATTENTION DANGER."
    assert t.process("activer toute minuscule GitHub Bonjour", None) == "github bonjour"
    assert t.process("Activez toutes majuscules vingt deux euros", None) == "22 EUROS"
    # sans le verbe, ou sans texte après : c'est du texte ordinaire
    assert t.process("Tout en majuscules, c'est mieux.", None) == "Tout en majuscules, c'est mieux."
    assert t.process("Activé tout en majuscules", None) == "Activé tout en majuscules"


def test_casse_des_mots_prioritaires():
    from vocea.config import Config
    c = Config.__new__(Config)
    c.vocab_priority, c.vocab_words = ["Vocea", "GitHub"], ["useState", "GitHub"]
    assert c.case_words == ["Vocea", "GitHub", "useState"]


# ------------------------------------------- clics quand une fenêtre administrateur est devant
def test_clic_par_assistant_si_fenetre_administrateur(monkeypatch):
    from vocea import acces, actions, winapi
    faits, assistant = [], []
    monkeypatch.setattr(actions._mouse, "click", lambda b, n=1: faits.append((str(b), n)))
    monkeypatch.setattr(acces, "mouse", lambda k: (assistant.append(k), (True, "cliqué"))[1])
    monkeypatch.setattr(winapi, "foreground_elevated", lambda: False)
    actions.mouse_action("clic")
    assert len(faits) == 1 and assistant == []
    monkeypatch.setattr(winapi, "foreground_elevated", lambda: True)
    actions.mouse_action("clic")
    actions.mouse_action("double clic")
    assert assistant == ["clic", "double_clic"] and len(faits) == 1
    # assistant absent ou en échec : Vocea essaie quand même lui-même
    monkeypatch.setattr(acces, "mouse", lambda k: (False, "assistant d'accessibilité non installé"))
    actions.mouse_action("clic_droit")
    assert len(faits) == 2


def test_processus_eleve():
    import os
    from vocea import winapi
    assert winapi.process_elevated(os.getpid()) is False
    assert winapi.process_elevated(0) is False
    assert winapi.process_elevated(0x7FFFFFF0) is False         # processus inexistant
