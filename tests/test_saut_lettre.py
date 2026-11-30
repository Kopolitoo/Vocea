"""« tape tango » dans une liste de l'éditeur : va à la première ligne qui commence par T."""
import sys
import tkinter as tk
from pathlib import Path
from tkinter import ttk

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vocea.editor import jump_to_letter


@pytest.fixture(scope="module")
def root():
    # une seule racine Tk pour tout le fichier : en créer plusieurs de suite échoue parfois sous Windows
    r = tk.Tk()
    r.withdraw()
    yield r
    r.destroy()


@pytest.fixture
def tree(root):
    t = ttk.Treeview(root, columns=("phrase",), show="headings")
    for p in ["annule ça", "tapez entrée", "Tango", "écho", "Éteindre l'ordinateur", "tout sélectionner",
              "zoom avant", "« guillemet »"]:
        t.insert("", "end", values=(p,))
    yield t
    t.destroy()


def label(t, iid):
    return t.item(iid, "values")[0]


def test_premiere_puis_suivantes(tree):
    i1 = jump_to_letter(tree, "t")
    assert label(tree, i1) == "tapez entrée"
    assert label(tree, jump_to_letter(tree, "t")) == "Tango"            # même lettre : la suivante
    assert label(tree, jump_to_letter(tree, "T")) == "tout sélectionner"
    assert label(tree, jump_to_letter(tree, "t")) == "tapez entrée"     # on reboucle


def test_accents_et_guillemets(tree):
    assert label(tree, jump_to_letter(tree, "e")) == "écho"             # sans tenir compte des accents
    assert label(tree, jump_to_letter(tree, "e")) == "Éteindre l'ordinateur"
    assert label(tree, jump_to_letter(tree, "g")) == "« guillemet »"


def test_aucune_ou_pas_une_lettre(tree):
    assert jump_to_letter(tree, "q") is None and jump_to_letter(tree, " ") is None


def test_lignes_sous_des_themes(root):
    t = ttk.Treeview(root)
    th = t.insert("", "end", text="Fenêtres", open=True)
    t.insert(th, "end", text="agrandir la fenêtre")
    t.insert(th, "end", text="fermer la fenêtre")
    iid = jump_to_letter(t, "f", label=lambda i: t.item(i, "text"))
    assert t.item(iid, "text") == "fermer la fenêtre"                   # pas le titre du thème
    t.destroy()
