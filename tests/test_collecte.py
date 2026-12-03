"""Collecte de votre voix : corrections après « efface ça », « mal compris », « Enregistrer des phrases »."""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vocea import collecte
from vocea import engine as engine_mod
from vocea.collecte import CorrectionTracker, PhraseSession
from vocea.config import Config
from vocea.engine import ACTIVE, Engine
from vocea.textproc import TextProcessor


def son(valeur: float, secondes: float = 0.5) -> np.ndarray:
    return np.full(int(16000 * secondes), valeur, dtype=np.float32)


class Horloge:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def exemples(dossier):
    return [(r["ecrit"], r["entendu"], r["source"]) for r in collecte.load_samples(dossier)]


# ------------------------------------------------------------------ suivi des corrections
def test_effacer_puis_redicter_garde_la_correction(collecte_temporaire):
    h = Horloge()
    tr = CorrectionTracker(clock=h)
    tr.dictated(son(0.1), "je vais au marcher")
    h.t += 3
    tr.erase()
    h.t += 4
    tr.dictated(son(0.2), "je vais au marché")
    assert collecte.load_samples(collecte_temporaire) == []     # pas encore : attend l'action suivante
    tr.other()
    recs = collecte.load_samples(collecte_temporaire)
    assert [(r["ecrit"], r["entendu"], r["source"]) for r in recs] == \
        [("je vais au marché", "je vais au marcher", "corrections")]
    # c'est bien l'audio effacé qui est gardé, pas celui de la nouvelle dictée
    import wave
    with wave.open(str(recs[0]["chemin"])) as w:
        data = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    assert abs(int(data[0]) - int(0.1 * 32767)) <= 1


def test_redicte_puis_dicte_la_suite(collecte_temporaire):
    h = Horloge()
    tr = CorrectionTracker(clock=h)
    tr.dictated(son(0.1), "Zigou plouf")
    tr.erase()
    tr.dictated(son(0.2), "Zigouplouf")
    tr.dictated(son(0.3), "et la suite de la phrase")       # confirme la correction
    assert exemples(collecte_temporaire) == [("Zigouplouf", "Zigou plouf", "corrections")]


def test_pas_de_correction_si_identique_trop_different_ou_trop_tard(collecte_temporaire):
    h = Horloge()
    tr = CorrectionTracker(clock=h, delay_s=30)
    tr.dictated(son(0.1), "Bonjour à tous")
    tr.erase()
    tr.dictated(son(0.2), "Bonjour à tous.")                  # même texte : rien à apprendre
    tr.other()
    tr.dictated(son(0.1), "Bonjour à tous")
    tr.erase()
    tr.dictated(son(0.2), "Finalement je préfère écrire autre chose")   # changé d'avis
    tr.other()
    tr.dictated(son(0.1), "je vais au marcher")
    tr.erase()
    h.t += 31
    tr.dictated(son(0.2), "je vais au marché")                # trop tard
    tr.flush()
    assert exemples(collecte_temporaire) == []


def test_correction_elle_aussi_effacee(collecte_temporaire):
    """Deux essais ratés : l'audio d'origine est associé au texte finalement accepté."""
    h = Horloge()
    tr = CorrectionTracker(clock=h)
    tr.dictated(son(0.1), "Zig ou plouf")
    tr.erase()
    tr.dictated(son(0.2), "Zigue ou plouf")
    tr.erase()
    tr.dictated(son(0.3), "zigouplouf")
    tr.flush()
    recs = collecte.load_samples(collecte_temporaire)
    assert [(r["ecrit"], r["entendu"]) for r in recs] == [("zigouplouf", "Zig ou plouf")]


def test_desactive(collecte_temporaire):
    tr = CorrectionTracker(enabled=False)
    tr.dictated(son(0.1), "je vais au marcher")
    tr.erase()
    tr.dictated(son(0.2), "je vais au marché")
    tr.flush()
    assert exemples(collecte_temporaire) == []


# ------------------------------------------------------------------ dans le moteur
def moteur(monkeypatch):
    cfg = Config()
    cfg.settings["sons"] = False
    cfg.settings["texte"].update(ponctuation_auto="aucune", point_final="garder")
    e = Engine(cfg)
    e.text = TextProcessor(cfg.settings, cfg.vocab_words, cfg.vocab_replacements)
    e.state = ACTIVE
    out = []

    def fake_insert(text, hwnd=None, exe=None):
        out.append(text)
        e.ctx_hwnd = hwnd
        e.ctx_history += text

    e.insert = fake_insert
    e.runner.run = lambda spec, depth=0: ""
    monkeypatch.setattr(engine_mod.winapi, "foreground_window", lambda: 42)
    monkeypatch.setattr(engine_mod.winapi, "window_exe", lambda h: "notepad.exe")
    touches = []
    monkeypatch.setattr(engine_mod.winapi, "press_combo", lambda c: touches.append(c))

    class FakeVosk:
        def recognize(self, seg, wake_only=False):
            return "", 0.0

    e.vosk = FakeVosk()

    def dire(texte, valeur=0.1):
        class FakeASR:
            def transcribe(self, seg, hotwords="", prompt=""):
                return texte, {"duree_audio": 2.0, "temps": 0.3, "no_speech": 0.01, "logprob": -0.2}
        e.asr = FakeASR()
        e.handle(son(valeur, 2.0), {"voix_ms": 1500, "proba_moy": 0.9})
    return e, out, touches, dire


def test_moteur_efface_ca_puis_redicte(monkeypatch, collecte_temporaire):
    e, out, touches, dire = moteur(monkeypatch)
    dire("Je vais au marcher", 0.1)
    dire("Efface ça.", 0.5)
    dire("Je vais au marché", 0.2)
    dire("Ensuite on verra", 0.3)
    assert touches and touches[0].startswith("backspace*")
    assert exemples(collecte_temporaire) == [("Je vais au marché", "Je vais au marcher", "corrections")]
    assert e.last_dictation[1] == "Ensuite on verra"


def test_moteur_efface_apres_ponctuation_ne_collecte_pas(monkeypatch, collecte_temporaire):
    """« efface ça » après « virgule » efface la virgule, pas la phrase : rien à associer."""
    e, out, touches, dire = moteur(monkeypatch)
    dire("Je vais au marcher")
    dire("virgule")
    dire("Efface ça.")
    dire("Je vais au marché")
    e.shutdown()
    assert exemples(collecte_temporaire) == []


def test_moteur_reponse_a_une_fenetre(monkeypatch):
    e, out, touches, dire = moteur(monkeypatch)
    appels = []
    e.voice_hooks["valider"] = lambda: appels.append(1)
    dire("Valider.")
    assert appels == [1] and out == []
    del e.voice_hooks["valider"]
    dire("Valider.")
    assert out                               # sans fenêtre ouverte, c'est du texte


def test_commandes_systeme_de_collecte():
    sysmap = Config().system_phrases()
    assert sysmap.get("mal compris") == "mal_compris"
    assert sysmap.get("enregistrer des phrases") == "enregistrer_phrases"


def test_mal_compris_ouvre_la_fenetre(monkeypatch):
    e, out, touches, dire = moteur(monkeypatch)
    ouvert = []
    e.ui_hooks["mal_compris"] = lambda: ouvert.append(e.last_dictation[1])
    dire("Zigou plouf")
    dire("Mal compris.")
    assert ouvert == ["Zigou plouf"]


# ------------------------------------------------------------------ « Enregistrer des phrases »
def test_session_de_phrases(collecte_temporaire):
    s = PhraseSession(["zigouplouf", "ouvre la messagerie"], repetitions=2)
    assert s.add(son(0.1), "Zigou plouf") == "pris"
    assert s.add(son(0.1), "") == "vide"
    assert s.add(son(0.1), "zigouplouf") == "suivante"
    assert s.current == "ouvre la messagerie"
    assert s.add(son(0.1), "Refaire.") == "refaire"              # annule la dernière prise
    assert (s.current, s.count) == ("zigouplouf", 1)
    assert s.add(son(0.1), "Zigouplouf") == "suivante"
    assert s.add(son(0.1), "Passer.") == "fini"
    assert s.done
    recs = collecte.load_samples(collecte_temporaire)
    assert [(r["ecrit"], r["entendu"], r["source"]) for r in recs] == [
        ("zigouplouf", "Zigou plouf", "enregistrements"),
        ("zigouplouf", "Zigouplouf", "enregistrements")]


def test_session_arret_a_la_voix(collecte_temporaire):
    s = PhraseSession(["bonjour"], repetitions=3)
    assert s.add(son(0.1), "Arrête l'enregistrement.") == "arreter"
    assert s.count == 0
    # un mot de contrôle qui est la phrase à dire est bien enregistré
    s = PhraseSession(["passer"], repetitions=1)
    assert s.add(son(0.1), "Passer.") == "fini"
    assert len(s.taken) == 1


def test_phrases_et_suggestions():
    assert collecte.parse_phrases("  un\n\ndeux\nun\n") == ["un", "deux"]

    class V:
        oov = ["glorbix", "pastille"]

    class C:
        vocab_priority = ["Pastille", "Zigouplouf"]

    class E:
        vosk, cfg = V(), C()
    assert collecte.suggested_phrases(E()) == ["glorbix", "pastille", "Zigouplouf"]


def test_statistiques(tmp_path):
    collecte.save_sample(son(0.1, 1.0), "un", "un", "corrections", base=tmp_path / "collecte")
    collecte.save_sample(son(0.1, 2.0), "deux", "de", "enregistrements", base=tmp_path / "collecte")
    (tmp_path / "lecture" / "x").mkdir(parents=True)
    import shutil
    shutil.copy(next((tmp_path / "collecte").rglob("*.wav")), tmp_path / "lecture" / "x" / "a.wav")
    st = collecte.stats(tmp_path)
    assert st["collecte"][0] == 2 and abs(st["collecte"][1] - 3.0) < 0.01
    assert st["total"][0] == 3
    assert "3 enregistrements" in collecte.stats_text(tmp_path)


def test_index_jsonl_lisible(collecte_temporaire):
    p = collecte.save_sample(son(0.1), "Bonjour", "bonjour", "mal_compris")
    lignes = (p.parent / "index.jsonl").read_text(encoding="utf-8").splitlines()
    rec = json.loads(lignes[-1])
    assert rec["fichier"] == p.name and rec["ecrit"] == "Bonjour" and rec["source"] == "mal_compris"
    collecte.remove_sample(p)
    assert collecte.load_samples(collecte_temporaire) == []


# ------------------------------------------------------------------ fenêtres
class FauxMoteur:
    def __init__(self, cfg=None):
        self.cfg = cfg or Config()
        self.voice_hooks = {}
        self.shown = []
        self.learning = None
        self.vosk = None

    def _show(self, kind, text):
        self.shown.append(text)

    def start_learning(self, cb):
        self.learning = cb

    def stop_learning(self):
        self.learning = None


def _boutons(w, out=None):
    out = [] if out is None else out
    for c in w.winfo_children():
        if c.winfo_class() == "TButton":
            out.append(c)
        _boutons(c, out)
    return out


def test_fenetre_mal_compris(tk_root, monkeypatch, collecte_temporaire):
    from vocea import collecte_ui, ui
    monkeypatch.setattr(ui, "run", lambda fn: fn(tk_root))
    monkeypatch.setattr(ui, "ensure_started", lambda: 1)
    e = FauxMoteur()
    collecte_ui._lock_correction = None
    e.last_dictation = (son(0.1), "Zigou plouf")
    collecte_ui.open_correction(e)
    top = [w for w in tk_root.winfo_children() if "mal comprise" in w.title()][-1]
    assert "valider" in e.voice_hooks and "annuler" in e.voice_hooks
    entree = [c for c in top.winfo_children()[0].winfo_children() if c.winfo_class() == "TEntry"][0]
    entree.delete(0, "end")
    entree.insert(0, "zigouplouf")
    e.voice_hooks["valider"]()                       # « valider » à la voix
    assert not top.winfo_exists()
    assert e.voice_hooks == {}
    assert exemples(collecte_temporaire) == [("zigouplouf", "Zigou plouf", "mal_compris")]


def test_fenetre_mal_compris_sans_phrase(tk_root):
    from vocea import collecte_ui
    e = FauxMoteur()
    e.last_dictation = None
    collecte_ui.open_correction(e)
    assert e.shown and "Rien à corriger" in e.shown[0]


def test_fenetre_enregistrer_des_phrases(tk_root, monkeypatch, collecte_temporaire):
    from vocea import collecte_ui, ui
    monkeypatch.setattr(ui, "run", lambda fn: fn(tk_root))
    monkeypatch.setattr(ui, "ensure_started", lambda: 1)
    e = FauxMoteur()
    e.cfg.settings.setdefault("collecte", {})["repetitions"] = 2
    collecte_ui._lock_recorder = None
    collecte_ui.open_recorder(e, ["bonjour"])
    top = [w for w in tk_root.winfo_children() if "Enregistrer des phrases" in w.title()][-1]
    boutons = {b.cget("text"): b for b in _boutons(top)}
    assert {"Commencer", "Refaire", "Passer", "Fermer"} <= set(boutons)
    boutons["Commencer"].invoke()
    assert e.learning is not None
    e.learning(son(0.1), "Bonjour.")
    e.learning(son(0.1), "Bonjour !")
    for _ in range(5):
        tk_root.update()
        top.after(120)
        tk_root.update()
    assert e.learning is None                         # fini : l'écoute s'arrête
    assert exemples(collecte_temporaire) == [("bonjour", "Bonjour.", "enregistrements"),
                                             ("bonjour", "Bonjour !", "enregistrements")]
    boutons["Fermer"].invoke()
    assert not top.winfo_exists()


# ------------------------------------------------------------------ commandes de base
def test_commandes_de_base_sont_des_commandes_valides():
    from vocea import lists
    cfg = Config()
    tp = TextProcessor(cfg.settings, [], {})
    from vocea.config import normalize_phrase
    for theme, phrases in collecte.COMMANDES_DE_BASE.items():
        assert phrases and len(set(phrases)) == len(phrases), theme
        for p in phrases:
            if theme == "Ponctuation":
                assert normalize_phrase(p) in tp.punct_phrases, p
            elif theme == "Boutons":
                assert p in lists.vosk_click_phrases() and lists.parse_click(p), p
            else:
                assert lists.parse_key(p), p


def test_commandes_de_vocea():
    phrases = collecte.vocea_commands(Config())
    assert "efface ça" in phrases and "au repos" in phrases and "mal compris" in phrases
    assert not any("ordinateur" in p for p in phrases)       # jamais « arrête l'ordinateur » à répétition


def test_fenetre_ajoute_un_theme_et_regle_les_repetitions(tk_root, monkeypatch, collecte_temporaire):
    from vocea import collecte_ui, ui
    monkeypatch.setattr(ui, "run", lambda fn: fn(tk_root))
    monkeypatch.setattr(ui, "ensure_started", lambda: 1)
    e = FauxMoteur()
    e.cfg.settings.setdefault("collecte", {})["repetitions"] = 2
    collecte_ui._lock_recorder = None
    collecte_ui.open_recorder(e, [])
    top = [w for w in tk_root.winfo_children() if "Enregistrer des phrases" in w.title()][-1]
    boutons = {b.cget("text"): b for b in _boutons(top)}
    assert {"Alphabet", "Lettres", "Touches", "Symboles", "Combinaisons", "Commandes de Vocea"} <= set(boutons)
    boutons["Alphabet"].invoke()
    boutons["Alphabet"].invoke()                               # pas de doublons
    texte = [w for w in _tous(top) if w.winfo_class() == "Text"][0]
    lignes = collecte.parse_phrases(texte.get("1.0", "end"))
    assert lignes == collecte.COMMANDES_DE_BASE["Alphabet"]
    boutons["−"].invoke()                                      # 2 -> 1 fois
    boutons["Commencer"].invoke()
    e.learning(son(0.1), "Taper alpha.")
    for _ in range(3):
        tk_root.update()
        top.after(120)
        tk_root.update()
    assert exemples(collecte_temporaire) == [("taper alpha", "Taper alpha.", "enregistrements")]
    boutons["Fermer"].invoke()


def _tous(w):
    out = []
    for c in w.winfo_children():
        out.append(c)
        out += _tous(c)
    return out


def test_commandes_de_base_a_l_infinitif():
    """« taper » (dit « tapé ») partout, sauf « tape entrée » ; ni « trait », ni « suppr »."""
    toutes = [p for ps in collecte.COMMANDES_DE_BASE.values() for p in ps]
    assert not any(p.startswith("tape ") and p != "tape entrée" for p in toutes)
    assert "taper retour" in toutes and "taper suppression" in toutes and "taper plus" in toutes
    assert "taper un" in toutes and not any("trait" in p or "suppr " in p + " " for p in toutes)


def test_refaire_puis_meme_nom_de_fichier(collecte_temporaire, monkeypatch):
    """Prise supprimée puis nouvelle prise dans la même milliseconde : même nom de fichier.
    L'ancienne ligne d'index ne doit pas la faire compter deux fois (échec vu sur GitHub)."""
    import datetime as dt

    class Fige(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return dt.datetime(2026, 12, 1, 21, 0, 0, 123000)

    monkeypatch.setattr(collecte, "datetime", Fige)
    a = collecte.save_sample(son(0.1), "un", "un", "enregistrements")
    b = collecte.save_sample(son(0.1), "un", "hum", "enregistrements")
    assert a.name != b.name
    collecte.remove_sample(b)
    c = collecte.save_sample(son(0.1), "un", "Un.", "enregistrements")
    assert c.name == b.name                                   # le nom est réutilisé
    assert exemples(collecte_temporaire) == [("un", "un", "enregistrements"), ("un", "Un.", "enregistrements")]
