"""Lecture guidée : une pause au milieu d'une phrase ne décale plus la suite (session du 27/11/2026)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vocea.reading_ui import ReadingTracker, coverage

CORPUS = [{"lire": t, "attendu": t} for t in (
    "Il est parti et elle est restée à la maison.",
    "C'est simple et efficace, et c'est rapide.",
    "Le chat de mes voisins est noir et blanc et il est gentil.",
)]


class Horloge:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def lecteur():
    h = Horloge()
    saved = []

    def unsave(i):
        saved[:] = [x for x in saved if x[0] != i]

    tr = ReadingTracker(CORPUS, lambda i, segs, texts: saved.append((i, list(texts))), clock=h, unsave=unsave)
    return tr, h, saved


def attendre(tr, h, secondes):
    res = []
    for _ in range(int(secondes * 10)):
        h.t += 0.1
        r = tr.tick()
        if r:
            res.append(r)
    return res


def test_pause_au_milieu_d_une_phrase():
    tr, h, saved = lecteur()
    tr.add("a", "Il est parti !")
    assert "continuez" in attendre(tr, h, 6)        # avant : passait à la suite au bout de 4 s
    assert tr.i == 0 and saved == []
    tr.add("b", "Et elle est restée à la maison.")
    assert "enregistre" in attendre(tr, h, 1.5)
    assert saved == [(0, ["Il est parti !", "Et elle est restée à la maison."])]
    assert tr.i == 1


def test_phrase_suivante_commencee_sans_finir():
    tr, h, saved = lecteur()
    tr.add("a", "Il est parti")
    assert tr.add("b", "C'est simple et efficace") == "suite_detectee"
    assert saved == [(0, ["Il est parti"])]
    assert tr.i == 1 and tr.texts == ["C'est simple et efficace"]


def test_suite_de_la_meme_phrase_n_est_pas_la_suivante():
    tr, h, saved = lecteur()
    tr.add("a", "Il est parti")
    assert tr.add("b", "et elle est restée à la maison") == "ajoute"
    assert tr.i == 0


def test_phrase_complete_mal_reconnue_passe_quand_meme():
    """Voix difficile : assez de mots compris, même faux, suffisent."""
    tr, h, saved = lecteur()
    tr.add("a", "Il est partie est elle et resté a la maisons")
    assert "enregistre" in attendre(tr, h, 1.5)


def test_tres_long_silence_passe_a_la_suite():
    tr, h, saved = lecteur()
    tr.add("a", "Il est parti")
    assert "enregistre" in attendre(tr, h, 21)


def test_commandes_vocales():
    tr, h, saved = lecteur()
    tr.add("a", "Il est parti")
    assert tr.add("x", "On va recommencer la phrase.") == "recommencer"     # entendu le 01/12
    assert tr.texts == []
    tr.add("a", "Il est parti")
    assert tr.add("x", "Phrase suivante.") == "suivante"
    assert saved == [(0, ["Il est parti"])] and tr.i == 1
    assert tr.add("x", "Terminer la lecture.") == "terminer"


def test_fin_de_la_lecture():
    tr, h, saved = lecteur()
    for i, it in enumerate(CORPUS):
        tr.add(str(i), it["lire"])
        res = attendre(tr, h, 1.5)
    assert res[-1] == "fini" and tr.done and len(saved) == 3
    assert tr.add("z", "encore") == "fini"


def test_couverture():
    assert coverage("il est parti", CORPUS[0]["lire"]) == 0.3
    assert coverage("", "") == 1.0


def test_fenetre(tk_root, tmp_path, monkeypatch):
    import json

    import numpy as np

    from vocea import reading_ui, ui
    corpus = tmp_path / "lecture.txt"
    corpus.write_text("# essai\nIl est parti.\nC'est simple.\n", encoding="utf-8")
    monkeypatch.setattr(reading_ui, "CORPUS_FILE", corpus)
    monkeypatch.setattr(reading_ui, "SESSIONS_DIR", tmp_path / "lecture")
    monkeypatch.setattr(reading_ui, "run_analysis", lambda d: None)

    from types import SimpleNamespace
    monkeypatch.setattr("vocea.config.set_setting", lambda *a: None)

    class Moteur:
        audio = None
        learning = None
        cfg = SimpleNamespace(section=lambda name: {"decompte_s": 0})

        def start_learning(self, cb):
            self.learning = cb

        def stop_learning(self):
            self.learning = None

    e = Moteur()
    reading_ui._lock = ui.SingleWindow()
    reading_ui._lock._gen = 99
    reading_ui._build(tk_root, e)
    top = [w for w in tk_root.winfo_children() if "Lecture guidée" in w.title()][-1]
    boutons = {}

    def tous(w):
        for c in w.winfo_children():
            if c.winfo_class() == "TButton":
                boutons[c.cget("text")] = c
            tous(c)
    tous(top)
    assert {"◀ Phrase précédente", "Recommencer", "Phrase suivante ▶", "Pause",
            "Terminer et analyser"} <= set(boutons)
    e.learning(np.zeros(1600, dtype=np.float32), "Il est parti.")
    for _ in range(3):
        tk_root.update()
        top.after(120)
        tk_root.update()
    boutons["Phrase suivante ▶"].invoke()
    session = next((tmp_path / "lecture").iterdir())
    lignes = (session / "session.jsonl").read_text(encoding="utf-8").splitlines()
    assert json.loads(lignes[0])["lire"] == "Il est parti."          # le corpus du test, pas celui de config/
    assert json.loads(lignes[0])["direct"] == ["Il est parti."]
    assert (session / "01.wav").exists()
    boutons["◀ Phrase précédente"].invoke()                       # un bruit avait fait passer
    assert (session / "session.jsonl").read_text(encoding="utf-8") == ""
    assert not (session / "01.wav").exists()
    e.learning(np.zeros(1600, dtype=np.float32), "Il est parti.")
    for _ in range(3):
        tk_root.update()
        top.after(120)
        tk_root.update()
    boutons["Phrase suivante ▶"].invoke()
    assert (session / "01.wav").exists()
    boutons["Terminer et analyser"].invoke()


def test_formes_entendues_des_commandes_vocales():
    from vocea.reading_ui import voice_action
    for t in ("On recommence la phrase.", "On va recommencer la phrase.", "A recommencer la phrase.",
              "Recommence.", "Encore."):
        assert voice_action(t, CORPUS[0]["lire"]) == "recommencer", t
    for t in ("Retour.", "Phrase précédente.", "Revenir.", "En arrière."):
        assert voice_action(t, CORPUS[0]["lire"]) == "precedente", t
    assert voice_action("Phrase suivante.") == "suivante"
    # une phrase à lire n'est jamais une commande
    assert voice_action("Il faut retirer cette erreur puis tester la nouvelle version.") is None
    assert voice_action("Retour", "Retour à la maison.") is None


def test_retour_a_la_phrase_precedente():
    tr, h, saved = lecteur()
    tr.add("a", CORPUS[0]["lire"])
    attendre(tr, h, 1.5)
    assert tr.i == 1 and [x[0] for x in saved] == [0]
    tr.add("b", "C'est simple")
    assert tr.add("x", "Retour.") == "precedente"
    assert tr.i == 0 and tr.texts == [] and saved == []          # la phrase 1 est effacée, à relire
    tr.add("a", CORPUS[0]["lire"])
    attendre(tr, h, 1.5)
    assert [x[0] for x in saved] == [0] and tr.i == 1
    assert tr.previous() == "precedente" and tr.previous() == "precedente" and tr.i == 0   # déjà au début


def test_bruit_ignore():
    tr, h, saved = lecteur()
    tr.add("a", "Il est parti et elle est restée à la maison.")
    assert tr.add("n", "Merci d'avoir regardé cette vidéo !") == "bruit"
    assert tr.add("n", "Je vous remercie d'avoir regardé cette vidéo !") == "bruit"
    assert tr.texts == ["Il est parti et elle est restée à la maison."]


def test_pause_a_une_virgule_la_fin_n_est_pas_perdue():
    """Lecture du 01/12 : « … une colonne. » puis une pause : la fin partait dans la phrase suivante."""
    corpus = [{"lire": t, "attendu": t} for t in (
        "Vous ajoutez une ligne, vous retirez une colonne et vous enregistrez.",
        "Il a fallu que j'articule lentement pour être compris, mais maintenant ça va mieux.",
    )]
    h = Horloge()
    saved = []
    tr = ReadingTracker(corpus, lambda i, segs, texts: saved.append((i, list(texts))), clock=h)
    tr.add("a", "Vous ajoutez une ligne, vous retirez une colonne.")
    assert "enregistre" not in attendre(tr, h, 3)      # l'essentiel, mais pas la fin : on attend
    tr.add("b", "Et vous rej'enregistrez.")             # la fin, même mal reconnue
    assert "enregistre" in attendre(tr, h, 1.5)
    assert saved[0] == (0, ["Vous ajoutez une ligne, vous retirez une colonne.", "Et vous rej'enregistrez."])
    tr.add("c", "Il a fallu que j'articule lentement.")
    tr.add("d", "Pour être compris.")
    assert "fini" not in attendre(tr, h, 3)
    tr.add("e", "Mais maintenant ça va mieux.")
    assert attendre(tr, h, 1.5)[-1] == "fini"
    assert len(saved[1][1]) == 3


def test_essentiel_sans_la_fin_passe_apres_4_s():
    """Dernier mot jamais reconnu : on ne reste pas bloqué 20 s."""
    tr, h, saved = lecteur()
    tr.add("a", "Il est parti et elle est restée")
    res = attendre(tr, h, 4.5)
    assert "continuez" in res and "enregistre" in res


def test_mot_repete_ne_fait_pas_croire_a_la_fin():
    """« Il a dit… ouvrez les guillemets » : la phrase finit aussi par « guillemets » (01/12, 20 h 48)."""
    corpus = [{"lire": "Il a dit ouvrez les guillemets d'accord fermez les guillemets", "attendu": ""},
              {"lire": "C'est incroyable point d'exclamation", "attendu": ""}]
    h = Horloge()
    saved = []
    tr = ReadingTracker(corpus, lambda i, segs, texts: saved.append((i, list(texts))), clock=h)
    tr.add("a", "Il a dit...")
    tr.add("b", "Ouvrez les guillemets.")
    assert "enregistre" not in attendre(tr, h, 3)
    tr.add("c", "D'accord.")
    tr.add("d", "Fermez les guillemets.")
    assert "enregistre" in attendre(tr, h, 1.5)
    assert len(saved[0][1]) == 4


def test_autant_de_mots_mais_aucun_juste_ne_suffit_pas():
    corpus = [{"lire": "C'est incroyable point d'exclamation", "attendu": ""}, CORPUS[0]]
    h = Horloge()
    tr = ReadingTracker(corpus, lambda *a: None, clock=h)
    tr.add("a", "D'accord, fermez les guillemets.")
    assert "enregistre" not in attendre(tr, h, 5)       # avant : passait au bout de 4 s


def test_decompte_avant_chaque_phrase():
    h = Horloge()
    saved = []
    tr = ReadingTracker(CORPUS, lambda i, segs, texts: saved.append((i, list(texts))), clock=h, countdown_s=3)
    assert tr.countdown_left() == 3
    assert tr.add("souffle", "Il est parti") == "attente"        # dit pendant le décompte : ignoré
    assert tr.texts == []
    h.t += 3
    assert tr.countdown_left() == 0
    tr.add("a", CORPUS[0]["lire"])
    attendre(tr, h, 1.5)
    assert tr.i == 1 and tr.countdown_left() > 1.5              # nouveau décompte pour la phrase 2
    assert tr.add("x", "Retour.") == "precedente"               # les commandes marchent pendant le décompte
    assert tr.i == 0 and tr.countdown_left() == 3


def test_fenetre_decompte(tk_root, tmp_path, monkeypatch):
    from types import SimpleNamespace

    from vocea import reading_ui, ui
    corpus = tmp_path / "lecture.txt"
    corpus.write_text("Il est parti." + chr(10), encoding="utf-8")
    monkeypatch.setattr(reading_ui, "CORPUS_FILE", corpus)
    monkeypatch.setattr(reading_ui, "SESSIONS_DIR", tmp_path / "lecture")
    ecrit = []
    monkeypatch.setattr("vocea.config.set_setting", lambda *a: ecrit.append(a))

    class Moteur:
        audio = None
        cfg = SimpleNamespace(section=lambda name: {"decompte_s": 2})

        def start_learning(self, cb):
            pass

        def stop_learning(self):
            pass

    reading_ui._lock = ui.SingleWindow()
    reading_ui._lock._gen = 98
    reading_ui._build(tk_root, Moteur())
    top = [w for w in tk_root.winfo_children() if "Lecture guidée" in w.title()][-1]
    tk_root.update()
    top.after(150)
    tk_root.update()
    textes = []

    def tous(w):
        for c in w.winfo_children():
            try:
                textes.append(str(c.cget("text")) or "")
            except Exception:
                pass
            v = None
            try:
                v = c.cget("textvariable")
            except Exception:
                pass
            if v:
                textes.append(top.getvar(str(v)))
            tous(c)
    tous(top)
    assert any(t.startswith("Attendez") for t in textes)
    assert "2 s" in textes
    plus = [c for c in top.winfo_children()[2].winfo_children() if str(c.cget("text") if c.winfo_class() == "TButton" else "") == "+"][0]
    plus.invoke()
    assert ecrit[-1] == ("lecture", "decompte_s", 3)
    top.destroy()
