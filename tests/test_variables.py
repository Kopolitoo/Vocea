"""Commandes avec une partie variable (« allume [la/le/l'] <appareil> »)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vocea.variables import (Listes, action_par_defaut, analyser, chercher, correspondre,
                             developper, est_modele, lire_nombre, mots, nombre_en_lettres,
                             substituer)

LISTES = Listes({
    "appareil": ["lumière", "lampe du salon", "salon", "télévision", "télé", "ordinateur", "3D",
                 "K1", "Ender"],
    "ampoule": ["lumière", "lampe du salon", "salon"],
    "couleur": ["jaune", "bleu", "blanc chaud", "rouge"],
})
ALLUME = analyser("allume [la/le/l'] <appareil>", {"domotique": "allume {appareil}"})
POURCENT = analyser("<ampoule> à <nombre> pour cent", {"domotique": "{ampoule} à {nombre} %"})
COULEUR = analyser("<ampoule> en <couleur>", {"domotique": "{ampoule} en {couleur}"})
MODELES = [ALLUME, POURCENT, COULEUR]


def test_est_modele():
    assert est_modele("allume <appareil>") and not est_modele("allume la lumière")


def test_mots():
    assert mots("Allume l'ordinateur.") == ["allume", "l'", "ordinateur"]
    assert mots("Lumière à 50 %.") == ["lumière", "à", "50", "pour", "cent"]
    assert mots("lumière à 50%") == ["lumière", "à", "50", "pour", "cent"]


@pytest.mark.parametrize("texte, action", [
    ("Allume la lumière.", {"domotique": "allume lumière"}),
    ("allume l'ordinateur", {"domotique": "allume ordinateur"}),
    ("Allume la télé", {"domotique": "allume télé"}),
    ("allume salon", {"domotique": "allume salon"}),
    ("allume la lampe du salon", {"domotique": "allume lampe du salon"}),
    ("allume la 3D", {"domotique": "allume 3D"}),
    ("allume la K1", {"domotique": "allume K1"}),
    ("Lumière à 50 %.", {"domotique": "lumière à 50 %"}),
    ("lumière à cinquante pour cent", {"domotique": "lumière à 50 %"}),
    ("salon à 20 %", {"domotique": "salon à 20 %"}),
    ("salon à soixante et onze pour cent", {"domotique": "salon à 71 %"}),
    ("Lumière en jaune.", {"domotique": "lumière en jaune"}),
    ("salon en blanc chaud", {"domotique": "salon en blanc chaud"}),
    ("allume la télévisions", {"domotique": "allume télévision"}),     # mal entendu
])
def test_reconnu(texte, action):
    r = chercher(MODELES, texte, LISTES)
    assert r is not None and r.action == action


@pytest.mark.parametrize("texte", [
    "allume la lumière du salon s'il te plaît",   # mots en trop : de la dictée
    "il faut que j'allume la lumière",
    "allume le frigo",                             # pas dans la liste
    "lumière à pour cent",
    "Bonjour, comment ça va ?",
    "allume",
])
def test_pas_reconnu(texte):
    assert chercher(MODELES, texte, LISTES) is None


def test_liste_vide_ou_inconnue_jamais_reconnue():
    m = analyser("ouvre <dossier>", {"texte": "{dossier}"})
    assert correspondre(m, "ouvre documents", LISTES) is None
    assert developper(m, LISTES) == []


def test_libelle():
    assert chercher(MODELES, "allume la télé", LISTES).libelle == "allume télé"


@pytest.mark.parametrize("n, lettres", [
    (0, "zéro"), (5, "cinq"), (17, "dix sept"), (21, "vingt et un"), (45, "quarante cinq"),
    (70, "soixante dix"), (71, "soixante et onze"), (80, "quatre vingts"), (81, "quatre vingt un"),
    (95, "quatre vingt quinze"), (100, "cent"),
])
def test_nombres_en_lettres_et_retour(n, lettres):
    assert nombre_en_lettres(n) == lettres
    assert lire_nombre(lettres.split()) == (n, len(lettres.split()))


def test_developper_pour_vosk():
    phrases = dict(developper(ALLUME, LISTES))
    assert phrases["allume la lumière"] == {"appareil": "lumière"}
    assert phrases["allume l'ordinateur"] == {"appareil": "ordinateur"}
    assert phrases["allume salon"] == {"appareil": "salon"}
    nombres = dict(developper(POURCENT, LISTES))
    assert nombres["lumière à cinquante pour cent"] == {"ampoule": "lumière", "nombre": "50"}
    assert len(nombres) == 3 * 21


def test_trop_de_phrases_pour_vosk():
    m = analyser("<appareil> <appareil> <nombre> <nombre>", "x")
    assert developper(m, LISTES, limite=1000) == []


def test_substituer_partout():
    action = [{"texte": "appareil {appareil}"}, {"touches": "ctrl+s"}, {"attendre": 300}]
    assert substituer(action, {"appareil": "télé"}) == [
        {"texte": "appareil télé"}, {"touches": "ctrl+s"}, {"attendre": 300}]


def test_action_par_defaut():
    assert action_par_defaut("allume [la/le/l'] <appareil>") == "allume {appareil}"
    assert action_par_defaut("<ampoule> à <nombre> pour cent") == "{ampoule} à {nombre} pour cent"


def test_modele_d_une_application():
    m = analyser("ouvre l'onglet <nombre>", {"touches": "ctrl+{nombre}"}, app="chrome.exe")
    assert chercher([m], "ouvre l'onglet 3", LISTES, app="notepad.exe") is None
    assert chercher([m], "ouvre l'onglet trois", LISTES, app="chrome.exe").action == {"touches": "ctrl+3"}
