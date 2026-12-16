"""Dates en chiffres écrites par Whisper (« 0302-1980 ») remises au format choisi (réglage format_date)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vocea.config import DEFAULT_SETTINGS as DEFAULTS
from vocea.nombres import dates
from vocea.textproc import TextProcessor


@pytest.mark.parametrize("entendu, ecrit", [
    ("0302-1980", "03/02/1980"),                       # comme Whisper l'écrit
    ("Je suis né le 0302-1980.", "Je suis né le 03/02/1980."),
    ("0 3 0 2 1980 car c'est une date.", "03/02/1980 car c'est une date."),
    ("03-02-1980", "03/02/1980"),
    ("3.2.1980", "03/02/1980"),
    ("03 02 1980", "03/02/1980"),
    ("03, 02, 1980", "03/02/1980"),
    ("25/12/2026", "25/12/2026"),
    ("1/2/2026", "01/02/2026"),
    # à laisser tel quel
    ("0002-1980", "0002-1980"),                        # jour impossible
    ("3213-1980", "3213-1980"),                        # mois impossible
    ("06 12 34 56 78", "06 12 34 56 78"),              # téléphone
    ("en 1980", "en 1980"),
    ("3 février 1980", "3 février 1980"),
    ("12 34 1850", "12 34 1850"),
    ("1234-5678", "1234-5678"),
    ("27.8", "27.8"),
])
def test_dates(entendu, ecrit):
    assert dates(entendu) == ecrit


@pytest.mark.parametrize("modele, ecrit", [
    ("JJ/MM/AAAA", "07/05/1980"),
    ("JJ-MM-AAAA", "07-05-1980"),
    ("JJ.MM.AAAA", "07.05.1980"),
    ("AAAA-MM-JJ", "1980-05-07"),
    ("aucun", "0705-1980"),
    ("", "0705-1980"),
])
def test_format_choisi(modele, ecrit):
    assert dates("0705-1980", modele) == ecrit


def _reglages(**texte):
    s = {k: (dict(v) if isinstance(v, dict) else v) for k, v in DEFAULTS.items()}
    s["texte"] = {**DEFAULTS["texte"], **texte}
    return s


def test_dictee_par_defaut():
    assert TextProcessor(_reglages(), [], {}).process("Né le 0302-1980.", None) == "Né le 03/02/1980."


def test_dictee_reglage_format():
    tp = TextProcessor(_reglages(format_date="AAAA-MM-JJ"), [], {})
    assert tp.process("Né le 0302-1980.", None) == "Né le 1980-02-03."
    tp = TextProcessor(_reglages(format_date="aucun"), [], {})
    assert tp.process("Né le 0302-1980.", None) == "Né le 0302-1980."


def test_virgule_decimale_intacte():
    tp = TextProcessor(_reglages(separateur_decimal=","), [], {})
    assert tp.process("Il fait 27,8 degrés.", None) == "Il fait 27,8 degrés."
