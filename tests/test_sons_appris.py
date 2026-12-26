"""Sons appris par cœur (« pam », bip, note à la bouche, claquement) : demande du 03/12/2026.
Sons synthétiques : aucun enregistrement personnel, aucun modèle."""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vocea import collecte, lists
from vocea import engine as engine_mod
from vocea import sons_appris
from vocea.config import Config
from vocea.engine import ACTIVE, ASLEEP, Engine
from vocea.sons_appris import SoundBank, distances, features
from vocea.textproc import TextProcessor

SR = 16000
rng = np.random.default_rng(7)


def silence(s):
    return rng.normal(0, 0.0005, int(SR * s)).astype(np.float32)


def bip(f=1000.0, dur=0.3, amp=0.3):
    """Bip (ou note à la bouche) entouré de silence, avec un peu de bruit."""
    t = np.arange(int(SR * dur)) / SR
    env = np.minimum(1, np.minimum(t, dur - t) * 40)
    tone = amp * env * (np.sin(2 * np.pi * f * t) + 0.3 * np.sin(2 * np.pi * 2 * f * t))
    return np.concatenate([silence(0.25), tone.astype(np.float32) + silence(dur), silence(0.25)])


def glissando(f0=300.0, f1=900.0, dur=0.4, amp=0.3):
    """Note qui monte : un autre son, à ne pas confondre avec le bip."""
    t = np.arange(int(SR * dur)) / SR
    phase = 2 * np.pi * (f0 * t + (f1 - f0) * t * t / (2 * dur))
    env = np.minimum(1, np.minimum(t, dur - t) * 40)
    return np.concatenate([silence(0.25), (amp * env * np.sin(phase)).astype(np.float32) + silence(dur),
                           silence(0.25)])


def takes(make, n, **kw):
    """n prises un peu différentes (hauteur, durée, force), comme une vraie voix."""
    out = []
    for _ in range(n):
        j = rng.uniform(0.97, 1.03)
        args = {k: v * j if isinstance(v, float) else v for k, v in kw.items()}
        out.append(make(**args) * rng.uniform(0.6, 1.4))
    return out


def test_empreinte_et_distance():
    assert features(silence(1.0) * 0) is None
    assert features(np.zeros(100, dtype=np.float32)) is None
    a, b = features(bip(1000.0)), features(bip(1010.0, amp=0.15))
    c = features(glissando())
    d = distances(a, [a, b, c])
    assert d[0] < 0.01 and d[1] < 0.1 and d[2] > 2 * d[1]


def test_apprendre_puis_reconnaitre(tmp_path):
    bank = SoundBank(tmp_path / "sons")
    bank.set_sound("bip", "tape entrée")
    for a in takes(bip, 6, f=1000.0, dur=0.3):
        assert bank.add_take("bip", a) is not None
    for a in takes(glissando, 6, f0=300.0, f1=900.0):
        bank.add_take("note qui monte", a)
    assert json.loads((tmp_path / "sons" / "sons.json").read_text(encoding="utf-8")) == [
        {"nom": "bip", "commande": "tape entrée"}, {"nom": "note qui monte", "commande": "note qui monte"}]
    assert len(list((tmp_path / "sons" / "bip").glob("*.wav"))) == 6
    hit = bank.match(bip(1005.0))
    assert hit and hit["nom"] == "bip" and hit["commande"] == "tape entrée"
    assert bank.match(glissando())["nom"] == "note qui monte"
    assert bank.match(bip(2500.0)) is None                 # autre son : rien
    assert bank.match(np.concatenate([bip()] * 8)) is None  # trop long : Vosk et Whisper s'en chargent
    # rechargé depuis le disque : pareil
    again = SoundBank(tmp_path / "sons").load()
    assert again.match(bip(1005.0))["nom"] == "bip"


def test_pas_assez_de_prises(tmp_path):
    bank = SoundBank(tmp_path / "sons")
    for a in takes(bip, 2, f=1000.0):
        bank.add_take("bip", a)
    assert bank.match(bip()) is None                       # au moins 3 prises


def test_effacer_prise_et_son(tmp_path):
    bank = SoundBank(tmp_path / "sons")
    for a in takes(bip, 4, f=1000.0):
        bank.add_take("bip", a)
    assert bank.remove_last_take("bip")
    assert len(bank.get("bip")["prises"]) == 3 and len(list((tmp_path / "sons" / "bip").glob("*.wav"))) == 3
    assert bank.remove_sound("bip")
    assert bank.get("bip") is None and not list((tmp_path / "sons" / "bip").glob("*.wav"))
    assert json.loads((tmp_path / "sons" / "sons.json").read_text(encoding="utf-8")) == []


def test_enregistrements_deja_faits_comptent(tmp_path):
    """Les « bip » dits dans « Enregistrer des phrases » sont des prises ; le reste sert
    d'exemples à ne pas confondre."""
    for a in takes(bip, 4, f=1000.0):
        collecte.save_sample(a, "bip", "", "enregistrements")
    for a in takes(glissando, 3, f0=300.0, f1=900.0):
        collecte.save_sample(a, "zigouplouf", "", "enregistrements")
    (tmp_path / "sons").mkdir()
    (tmp_path / "sons" / "sons.json").write_text(json.dumps([{"nom": "bip", "commande": "pam"}]), encoding="utf-8")
    bank = SoundBank(tmp_path / "sons").load()
    assert len(bank.get("bip")["prises"]) == 4 and len(bank.others) == 3
    assert bank.match(bip(1002.0))["commande"] == "pam"
    assert bank.match(glissando()) is None                  # plus proche de « zigouplouf »
    # un son créé après coup récupère aussi ses enregistrements
    bank.set_sound("zigouplouf", "annuler")
    assert len(bank.get("zigouplouf")["prises"]) == 3 and bank.others == []


def test_dossier_par_defaut_suit_la_redirection_des_tests(collecte_temporaire):
    assert sons_appris.sons_dir() == collecte_temporaire.parent / "sons"


def moteur(monkeypatch, tmp_path, commandes):
    cfg = Config()
    cfg.settings["sons"] = False
    e = Engine(cfg)
    e.text = TextProcessor(cfg.settings, cfg.vocab_words, cfg.vocab_replacements)
    e.state = ACTIVE
    touches, out = [], []
    monkeypatch.setattr(engine_mod.winapi, "foreground_window", lambda: 42)
    monkeypatch.setattr(engine_mod.winapi, "window_exe", lambda h: "notepad.exe")
    monkeypatch.setattr(engine_mod.winapi, "press_combo", lambda c: touches.append(c))
    monkeypatch.setattr(cfg, "commands_for", lambda exe: commandes)
    e.insert = lambda text, hwnd=None, exe=None: out.append(text)

    class Rien:
        def recognize(self, seg, wake_only=False):
            return "", 0.0

        def transcribe(self, seg, hotwords="", prompt=""):
            raise AssertionError("Whisper ne doit pas être appelé pour un son appris")

    e.vosk = e.asr = Rien()
    e.sons = SoundBank(tmp_path / "sons")
    return e, touches, out


def test_moteur_lance_la_commande_du_son(monkeypatch, tmp_path):
    e, touches, out = moteur(monkeypatch, tmp_path, {"pam": {"touches": "ctrl+z"}})
    e.sons.set_sound("bip", "pam")
    for a in takes(bip, 5, f=1000.0):
        e.sons.add_take("bip", a)
    e.sons.set_sound("note", "virgule")
    for a in takes(glissando, 5, f0=300.0, f1=900.0):
        e.sons.add_take("note", a)
    e.handle(bip(1003.0), {"voix_ms": 300, "proba_moy": 0.9, "fin": 100.0})
    assert touches == ["ctrl+z"]
    e.handle(glissando(), {"voix_ms": 400, "proba_moy": 0.9, "fin": 101.0})
    assert "".join(out).strip() == ","                      # ponctuation : aussi possible


def test_moteur_reveil_par_un_son(monkeypatch, tmp_path):
    e, touches, out = moteur(monkeypatch, tmp_path, {})
    wake = next(p for p, a in e.cfg.system_phrases().items() if a == "reveil")
    for a in takes(bip, 5, f=1000.0):
        e.sons.add_take("bip", a)
    e.sons.set_sound("bip", wake)
    e.state = ASLEEP
    e.handle(bip(998.0), {"voix_ms": 300, "proba_moy": 0.9, "fin": 100.0})
    assert e.state == ACTIVE


def test_sons_desactives(monkeypatch, tmp_path):
    e, touches, out = moteur(monkeypatch, tmp_path, {"pam": {"touches": "ctrl+z"}})
    for a in takes(bip, 5, f=1000.0):
        e.sons.add_take("bip", a)
    e.sons.set_sound("bip", "pam")
    e.cfg.settings["sons_appris"] = {"actif": False}
    assert e._match_sound(bip()) is None


def test_apprentissage_sans_whisper(monkeypatch, tmp_path):
    e, touches, out = moteur(monkeypatch, tmp_path, {})
    recu = []
    e.start_learning(lambda a, t: recu.append(t), transcribe=False)
    e.handle(bip(), {"voix_ms": 300})
    assert recu == [""] and touches == []


def test_open_comme_ouvrir():
    assert lists.parse_open("Open Chrome") == "chrome"
    assert lists.parse_open("open mes documents") == "mes documents"
    assert lists.known_folder(lists.parse_open("open documents")) == "shell:Personal"


class FauxMoteur:
    def __init__(self, bank):
        self.cfg = Config()
        self.cfg.settings["sons_appris"] = {"prises": 3, "seuil": 0.2}
        self.text = None
        self.sons = bank
        self.voice_hooks = {}
        self.learning = None
        self.transcribe = None

    def start_learning(self, cb, transcribe=True):
        self.learning, self.transcribe = cb, transcribe

    def stop_learning(self):
        self.learning = None


def _widgets(w, cls, out=None):
    out = [] if out is None else out
    for c in w.winfo_children():
        if c.winfo_class() == cls:
            out.append(c)
        _widgets(c, cls, out)
    return out


def _attendre(tk_root, top):
    for _ in range(4):
        tk_root.update()
        top.after(120)
        tk_root.update()


def test_fenetre_apprendre_un_son(tk_root, monkeypatch, tmp_path):
    from vocea import sons_ui, ui
    monkeypatch.setattr(ui, "run", lambda fn: fn(tk_root))
    monkeypatch.setattr(ui, "ensure_started", lambda: 1)

    class ToutDeSuite:                                  # rechargement : sans fil, pour le test
        def __init__(self, target, **kw):
            self.target = target

        def start(self):
            self.target()
    monkeypatch.setattr(sons_ui.threading, "Thread", ToutDeSuite)
    e = FauxMoteur(SoundBank(tmp_path / "sons"))
    sons_ui._lock = None
    sons_ui.open_sounds(e)
    top = [w for w in tk_root.winfo_children() if "Apprendre un son" in w.title()][-1]
    boutons = {b.cget("text"): b for b in _widgets(top, "TButton")}
    assert {"Enregistrer", "Essayer", "Effacer la dernière prise", "Supprimer ce son", "Fermer"} <= set(boutons)
    _widgets(top, "TEntry")[0].insert(0, "bip")
    _widgets(top, "TCombobox")[0].set("pam")
    boutons["Enregistrer"].invoke()
    assert e.learning is not None and e.transcribe is False      # pas de Whisper
    for a in takes(bip, 3, f=1000.0):
        e.learning(a, "")
    _attendre(tk_root, top)
    assert e.learning is None                                     # 3 prises : fini
    assert len(e.sons.get("bip")["prises"]) == 3 and e.sons.get("bip")["commande"] == "pam"
    boutons["Essayer"].invoke()
    e.learning(bip(1004.0), "")
    _attendre(tk_root, top)
    assert any("Reconnu" in str(l.cget("text")) for l in _widgets(top, "TLabel"))
    # supprimer : confirmation, à la voix
    boutons["Supprimer ce son"].invoke()
    assert e.sons.get("bip") is not None and "je confirme" in e.voice_hooks
    e.voice_hooks["je confirme"]()
    assert e.sons.get("bip") is None and e.voice_hooks == {}
    boutons["Fermer"].invoke()
    assert not top.winfo_exists()


def test_meme_mot_autre_orthographe(tmp_path):
    """« Click » appris : les « clic » de « Enregistrer des phrases » sont ses prises, pas des rivaux."""
    assert sons_appris.canon("Click") == sons_appris.canon("clic.") == "clic"
    for a in takes(bip, 4, f=1000.0):
        collecte.save_sample(a, "clic", "", "enregistrements")
    bank = SoundBank(tmp_path / "sons").load()
    bank.set_sound("Click", "pam")
    assert len(bank.get("Click")["prises"]) == 4 and bank.others == []


def test_meme_commande_pas_rival(tmp_path):
    """Deux sons (ou un enregistrement) qui lancent la même commande ne se bloquent pas :
    « bip » et « Click » -> pam ; « glorbaf », alias de « glorbix », ne bloque pas « glorbix »."""
    for a in takes(bip, 4, f=1000.0):
        collecte.save_sample(a, "zigouplouf", "", "enregistrements")   # même son, autre texte
    bank = SoundBank(tmp_path / "sons").load()
    for a in takes(bip, 5, f=1003.0):
        bank.add_take("bip", a)
    bank.set_sound("bip", "pam")
    assert bank.match(bip(1001.0)) is None                  # « zigouplouf » trop proche : rival
    assert bank.last["rival"] == "zigouplouf"
    bank.command_key = lambda p: "clic gauche" if sons_appris.canon(p) in ("pam", "zigouplouf") else p
    hit = bank.match(bip(1001.0))
    assert hit and hit["commande"] == "pam"
    for a in takes(bip, 5, f=997.0):
        bank.add_take("Click", a)
    bank.set_sound("Click", "pam")
    assert bank.match(bip(1000.0))["commande"] == "pam"     # bip et Click : même commande


def test_cle_de_commande_suit_les_alias(monkeypatch, tmp_path):
    e, touches, out = moteur(monkeypatch, tmp_path, {"glorbix": {"touches": "enter"},
                                                    "glorbaf": {"commande": "glorbix"},
                                                    "pam": {"souris": "clic"}})
    e._list_phrases = lists.vosk_phrases()
    assert e._command_key("glorbaf") == e._command_key("glorbix") == e._command_key("tape entrée")
    assert e._command_key("pam") != e._command_key("glorbix")


def test_dernier_calcul_oublie_si_son_trop_long(tmp_path):
    bank = SoundBank(tmp_path / "sons")
    for a in takes(bip, 4, f=1000.0):
        bank.add_take("bip", a)
    bank.match(bip(1500.0))
    assert bank.last is not None
    bank.match(np.concatenate([bip()] * 8))
    assert bank.last is None                     # le journal ne montre pas un ancien calcul


def test_prises_apprises_en_route_limitees(tmp_path, monkeypatch):
    monkeypatch.setattr(sons_appris, "AUTO_MAX", 3)
    bank = SoundBank(tmp_path / "sons")
    for a in takes(bip, 2, f=1000.0):
        bank.add_take("bip", a)
    for a in takes(bip, 5, f=1000.0):
        bank.add_take("bip", a, auto=True)
    dossier = tmp_path / "sons" / "bip"
    assert len(list(dossier.glob("auto_*.wav"))) == 3            # les plus anciennes oubliées
    assert len(list(dossier.glob("*.wav"))) == 5 and len(bank.get("bip")["prises"]) == 5


def test_pam_sur_pour_vosk_devient_une_prise(monkeypatch, tmp_path):
    """Vosk est sûr de « pam » mais le son appris ne l'a pas reconnu : ce pam devient une prise."""
    e, touches, out = moteur(monkeypatch, tmp_path, {"pam": {"touches": "ctrl+z"}})
    for a in takes(glissando, 4, f0=300.0, f1=900.0):
        e.sons.add_take("pam", a)
    e.sons.set_sound("pam", "pam")

    class VoskSur:
        def recognize(self, seg, wake_only=False):
            return "pam", 0.98
    e.vosk = VoskSur()
    e.handle(bip(1000.0), {"voix_ms": 300, "proba_moy": 0.9, "fin": 1.0})
    assert touches == ["ctrl+z"]
    assert len(list((tmp_path / "sons" / "pam").glob("auto_*.wav"))) == 1
    e.cfg.settings["sons_appris"] = {"apprendre_en_route": False}
    e.handle(bip(1000.0), {"voix_ms": 300, "proba_moy": 0.9, "fin": 2.0})
    assert len(list((tmp_path / "sons" / "pam").glob("auto_*.wav"))) == 1


def test_sons_hesitants_gardes(tmp_path, monkeypatch):
    monkeypatch.setattr(sons_appris, "VERIFIER_MAX", 2)
    bank = SoundBank(tmp_path / "sons")
    for i in range(3):
        bank.save_hesitation(bip(), {"nom": "pam", "distance": 0.11, "rival": "point", "suivant": 0.12})
    dossier = tmp_path / "sons" / "_a_verifier"
    assert len(list(dossier.glob("*.wav"))) == 2
    lignes = [json.loads(l) for l in (dossier / "index.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(lignes) == 3 and lignes[0]["rival"] == "point"
    assert SoundBank(tmp_path / "sons").load().sounds == []       # pas pris pour un son


def test_son_court_seulement_pour_les_sons_appris(monkeypatch, tmp_path):
    """Un « pam » bref (moins que duree_min_ms) était jeté sans trace : il est maintenant
    comparé aux sons appris, mais ne part jamais vers Vosk, Whisper ou la dictée."""
    e, touches, out = moteur(monkeypatch, tmp_path, {"pam": {"touches": "ctrl+z"}})
    e.sons.set_sound("bip", "pam")
    for a in takes(bip, 5, f=1000.0):
        e.sons.add_take("bip", a)

    class Interdit:
        def recognize(self, seg, wake_only=False):
            raise AssertionError("Vosk ne doit pas voir un son court")

        def transcribe(self, seg, hotwords="", prompt=""):
            raise AssertionError("Whisper ne doit pas voir un son court")
    e.vosk = e.asr = Interdit()
    e.handle(bip(1003.0), {"voix_ms": 96, "proba_moy": 0.6, "fin": 100.0, "court": True})
    assert touches == ["ctrl+z"]
    e.handle(glissando(), {"voix_ms": 96, "proba_moy": 0.6, "fin": 101.0, "court": True})
    assert touches == ["ctrl+z"] and out == []              # autre son bref : rien du tout
    e.cfg.settings["sons_appris"]["sons_courts"] = False
    e.handle(bip(1003.0), {"voix_ms": 96, "proba_moy": 0.6, "fin": 102.0, "court": True})
    assert touches == ["ctrl+z"]


def test_segmenteur_garde_les_sons_courts_a_part():
    from vocea.audio import CHUNK, Segmenter

    class FauxVAD:
        def __init__(self):
            self.p = []

        def __call__(self, chunk):
            return self.p.pop(0) if self.p else 0.0

        def reset(self):
            pass
    vad = FauxVAD()
    seg = Segmenter(vad, {"duree_min_ms": 150, "son_court_min_ms": 64, "silence_fin_ms": 100})
    vad.p = [0.9, 0.9, 0.9] + [0.0] * 10          # ~96 ms de voix : trop court pour la dictée
    rendus = [seg.feed(np.zeros(CHUNK, np.float32)) for _ in range(13)]
    assert all(r is None for r in rendus)
    assert seg.short is not None and seg.short[1]["court"]
    seg.short = None
    vad.p = [0.9] + [0.0] * 10                     # un seul bloc : bruit, rien
    for _ in range(11):
        seg.feed(np.zeros(CHUNK, np.float32))
    assert seg.short is None


def test_bruit_de_fond_sans_effet_sur_la_comparaison(tmp_path):
    """22/12/2026 : Windows ne filtrait plus le bruit du micro, et les « pam » ne ressemblaient
    plus aux prises faites avec le filtre (silence parfait autour du son)."""
    r = np.random.default_rng(3)
    propre = glissando(amp=0.05)
    propre[:3500] = 0.0
    propre[-3500:] = 0.0
    bruyant = propre + r.normal(0, 0.0025, len(propre)).astype(np.float32)
    d = float(distances(features(bruyant), [features(propre)])[0])
    autre = float(distances(features(bruyant), [features(bip(amp=0.05))])[0])
    assert d < 0.05 and autre > 3 * d


def _moteur_en_doute(monkeypatch, tmp_path, vosk, distance=0.08, suivant=0.09):
    cmds = {"pam": {"touches": "ctrl+z"}, "page en bas": {"touches": "pagedown"}}
    e, touches, out = moteur(monkeypatch, tmp_path, cmds)
    e.sons.set_sound("bip", "pam")

    def match(audio, seuil=0.2, min_prises=3):
        e.sons.last = {"nom": "bip", "commande": "pam", "distance": distance, "suivant": suivant, "rival": "go"}
        return None
    e.sons.match = match
    e.sons.save_hesitation = lambda *a: None

    class Vosk:
        def recognize(self, seg, wake_only=False):
            return vosk
    e.vosk = Vosk()
    return e, touches, out


def test_son_de_justesse_retenu_si_vosk_n_entend_rien(monkeypatch, tmp_path):
    """« pam » le plus proche, mais de peu : il partait en « bruit » et il fallait le redire."""
    for vosk in (("", 0.0), ("alba", 0.88), ("page en bas", 0.4)):
        e, touches, out = _moteur_en_doute(monkeypatch, tmp_path, vosk)
        e.handle(bip(), {"voix_ms": 128, "proba_moy": 0.8, "fin": 1.0})
        assert touches == ["ctrl+z"] and out == [], vosk


def test_son_de_justesse_laisse_la_place_a_une_autre_commande(monkeypatch, tmp_path):
    e, touches, out = _moteur_en_doute(monkeypatch, tmp_path, ("page en bas", 0.97))
    e.handle(bip(), {"voix_ms": 500, "proba_moy": 0.8, "fin": 1.0})
    assert touches == ["pagedown"]


def test_son_trop_loin_ou_rival_plus_proche_pas_retenu(monkeypatch, tmp_path):
    for d, s in ((0.13, 0.14), (0.08, 0.06)):
        e, touches, out = _moteur_en_doute(monkeypatch, tmp_path, ("", 0.0), d, s)
        e.handle(bip(), {"voix_ms": 128, "proba_moy": 0.8, "fin": 1.0})
        assert touches == [] and out == []


def _flux(ecouteur, audio):
    from vocea.audio import CHUNK
    out = []
    for i in range(0, len(audio) - CHUNK, CHUNK):
        out += ecouteur._decouper(audio[i:i + CHUNK])
    return out


def _ecouteur(probas, **cfg):
    """Découpage réel, avec un VAD dont les probabilités sont données bloc par bloc."""
    from vocea.audio import AudioListener, Segmenter, SonsAuVolume

    class FauxVAD:
        def __init__(self):
            self.n = -1

        def __call__(self, chunk):
            self.n += 1
            return probas(self.n)

        def reset(self):
            pass
    e = AudioListener.__new__(AudioListener)
    e.segmenter, e.volume = Segmenter(FauxVAD(), cfg), SonsAuVolume(cfg)
    return e


def _au_milieu(son):
    return np.concatenate([silence(1.5), son, silence(1.5)]).astype(np.float32)


def test_son_rate_par_le_vad_repere_au_volume():
    """Voix faible : le VAD ne se déclenche pas (0,3), le son est quand même proposé aux sons appris."""
    segs = _flux(_ecouteur(lambda n: 0.3), _au_milieu(bip()))
    assert len(segs) == 1
    audio, info = segs[0]
    assert info["volume"] and info["court"] and 0.3 <= len(audio) / SR <= 0.8
    assert _flux(_ecouteur(lambda n: 0.3, sons_au_volume=False), _au_milieu(bip())) == []
    assert _flux(_ecouteur(lambda n: 0.01), _au_milieu(bip())) == []       # rien d'une voix (bip de Windows)
    assert _flux(_ecouteur(lambda n: 0.3), _au_milieu(bip(dur=2.0))) == []  # trop long


def test_debut_coupe_par_le_vad_retrouve():
    """Le VAD se déclenche à la fin du son : le son entier est joint au segment, sans doublon."""
    son = _au_milieu(bip(dur=0.6))                  # son de 1,75 s à 2,35 s, soit les blocs 54 à 73
    segs = _flux(_ecouteur(lambda n: 0.9 if 68 <= n <= 74 else 0.2, preroll_ms=64), son)
    assert len(segs) == 1
    seg, info = segs[0]
    assert "volume" not in info
    d_seg = float(distances(features(info["son"]), [features(bip(dur=0.6))])[0])
    assert d_seg < 0.05 and len(features(info["son"])) > len(features(seg)) + 20


def test_son_au_volume_ne_clique_pas_deux_fois(monkeypatch, tmp_path):
    e, touches, out = moteur(monkeypatch, tmp_path, {"pam": {"touches": "ctrl+z"}})
    e.sons.set_sound("bip", "pam")
    for a in takes(bip, 5, f=1000.0):
        e.sons.add_take("bip", a)
    vad = {"voix_ms": 300, "proba_moy": 0.9, "fin": 1.0, "blocs": (10, 40)}
    volume = {"voix_ms": 0.0, "proba_moy": 0.0, "fin": 1.1, "court": True, "volume": True, "blocs": (12, 25)}
    e.handle(bip(1003.0), dict(vad))
    e.handle(bip(1003.0), dict(volume))
    assert touches == ["ctrl+z"]                             # même son : une seule commande
    e.handle(bip(1003.0), {**volume, "blocs": (60, 75)})
    assert touches == ["ctrl+z"] * 2                          # un autre son, plus tard
    e.handle(glissando(), {**vad, "voix_ms": 96, "blocs": (90, 120)})      # bout de son jeté (bruit)
    e.handle(bip(1003.0), {**volume, "blocs": (92, 110)})
    assert touches == ["ctrl+z"] * 3                          # le son entier est repris


def test_son_qui_allait_etre_jete(monkeypatch, tmp_path):
    """Rival un peu plus proche, mais Vosk ne l'entend pas et le son partait à la poubelle : pam.
    Une vraie phrase, elle, reste dictée."""
    e, touches, out = _moteur_en_doute(monkeypatch, tmp_path, ("alba", 0.88), 0.076, 0.064)
    e.handle(bip(), {"voix_ms": 128, "proba_moy": 0.8, "fin": 1.0})
    assert touches == ["ctrl+z"]

    class Whisper:
        def transcribe(self, seg, hotwords="", prompt=""):
            return "Bonjour tout le monde", {"duree_audio": 1.0, "temps": 0.1, "no_speech": 0.0, "logprob": -0.1}
    e.asr = Whisper()
    e.handle(bip(), {"voix_ms": 600, "proba_moy": 0.9, "fin": 9.0})
    assert touches == ["ctrl+z"] and "onjour tout le monde" in "".join(out)
