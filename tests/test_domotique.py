"""Domotique : commandes variables et action « domotique » envoyée à Nestor (simulé)."""
import sys
import threading
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vocea import engine as engine_mod
from vocea import variables
from vocea.config import Config
from vocea.domotique import Client, NestorAbsent
from vocea.engine import ACTIVE, Engine
from vocea.textproc import TextProcessor


class FauxNestor:
    """Remplace le client HTTP : note les phrases reçues, répond comme Nestor."""

    def __init__(self, reponses=None, absente=False):
        self.recu = []
        self.repondu = []
        self.reponses = reponses or {}
        self.absente = absente
        self.fait = threading.Event()

    def envoyer(self, texte, confirme=False):
        self.recu.append((texte, confirme))
        try:
            if self.absente:
                raise NestorAbsent("refusé")
            return self.reponses.get((texte, confirme), {"ok": True, "reponse": f"OK {texte}"})
        finally:
            self.fait.set()

    def repondre(self, texte):
        self.repondu.append(texte)
        try:
            return self.reponses.get(("reponse", texte), {"ok": True, "reponse": f"Réponse {texte}"})
        finally:
            self.fait.set()

    def listes(self):
        if self.absente:
            raise NestorAbsent("refusé")
        return {"appareil": ["lumière", "salon", "lampe du salon", "télé", "3D"],
                "ampoule": ["lumière", "salon", "lampe du salon"],
                "imprimante": ["K1"], "couleur": ["jaune", "bleu", "blanc chaud"]}


def make_engine(monkeypatch, nestor, modeles):
    cfg = Config()
    cfg.settings["sons"] = False
    cfg.modeles = [variables.analyser(p, a) for p, a in modeles.items()]
    cfg.listes_perso = {}
    e = Engine(cfg)
    e.text = TextProcessor(cfg.settings, cfg.vocab_words, cfg.vocab_replacements)
    e.state = ACTIVE
    e.nestor = nestor
    e._charger_listes_nestor()
    e._listes_var = variables.Listes(e.listes_nestor)
    typed, shown = [], []
    e.insert = lambda t, hwnd=None, exe=None: typed.append(t)
    e._show = lambda kind, text: shown.append((kind, text))
    monkeypatch.setattr(engine_mod.winapi, "foreground_window", lambda: 42)
    monkeypatch.setattr(engine_mod.winapi, "window_exe", lambda h: "notepad.exe")
    questions = []
    from vocea import confirm_ui
    monkeypatch.setattr(confirm_ui, "open_question",
                        lambda eng, q, b, oui, s=15: questions.append((q, oui)))
    monkeypatch.setattr(confirm_ui, "close_confirm", lambda: None)

    class V:
        def recognize(self, s, wake_only=False):
            return "", 0.0
    e.vosk = V()

    def say(text):
        nestor.fait.clear()

        class A:
            def transcribe(self, s, hotwords="", prompt="", _t=text):
                return _t, {"duree_audio": 1.5, "temps": 0.3, "no_speech": 0.01, "logprob": -0.2}
        e.asr = A()
        e.handle(np.zeros(24000, dtype=np.float32), {"voix_ms": 900, "proba_moy": 0.9, "fin": 0})
        nestor.fait.wait(2)
        import time
        time.sleep(0.05)              # la réponse est traitée dans le fil « domotique »
    return e, say, typed, shown, questions


MODELES = {
    "allume [la/le/l'] <appareil>": {"domotique": "allume {appareil}"},
    "éteins [la/le/l'] <appareil>": {"domotique": "éteins {appareil}"},
    "<ampoule> à <nombre> [pour cent]": {"domotique": "{ampoule} à {nombre} %"},
    "<ampoule> en <couleur>": {"domotique": "{ampoule} en {couleur}"},
}


def test_commande_variable_envoyee_a_nestor(monkeypatch):
    nestor = FauxNestor()
    e, say, typed, shown, _ = make_engine(monkeypatch, nestor, MODELES)
    say("Allume la lumière.")
    assert nestor.recu == [("allume lumière", False)]
    assert typed == []                                     # rien n'est tapé
    assert ("commande", "OK allume lumière") in shown      # réponse de Nestor dans la vignette


def test_nombre_et_couleur(monkeypatch):
    nestor = FauxNestor()
    e, say, typed, shown, _ = make_engine(monkeypatch, nestor, MODELES)
    say("Lumière à 50 %.")
    say("Salon à vingt.")
    say("Lumière en jaune.")
    assert [t for t, _ in nestor.recu] == ["lumière à 50 %", "salon à 20 %", "lumière en jaune"]


def test_dictee_intacte(monkeypatch):
    """Une phrase qui contient un nom d'appareil mais n'est pas une commande : tapée."""
    nestor = FauxNestor()
    e, say, typed, shown, _ = make_engine(monkeypatch, nestor, MODELES)
    say("Il faut que j'allume la lumière ce soir.")
    assert nestor.recu == [] and typed and "lumière" in typed[0]


def test_question_puis_je_confirme(monkeypatch):
    q = "La 3D consomme 18 watts. L'éteindre ?"
    nestor = FauxNestor({("éteins 3D", False): {"ok": False, "reponse": q, "confirmation": q},
                           ("éteins 3D", True): {"ok": True, "reponse": "3D éteinte."}})
    e, say, typed, shown, questions = make_engine(monkeypatch, nestor, MODELES)
    say("Éteins la 3D.")
    assert questions and questions[0][0] == q            # fenêtre Oui / Non ouverte
    assert nestor.recu == [("éteins 3D", False)]
    say("Je confirme.")
    assert nestor.recu[-1] == ("éteins 3D", True)
    assert ("commande", "3D éteinte.") in shown


def test_question_bouton_oui(monkeypatch):
    q = "Éteindre la 3D ?"
    nestor = FauxNestor({("éteins 3D", False): {"ok": False, "reponse": q, "confirmation": q}})
    e, say, typed, shown, questions = make_engine(monkeypatch, nestor, MODELES)
    say("Éteins la 3D.")
    nestor.fait.clear()
    questions[0][1]()                                      # le gros bouton « Oui »
    nestor.fait.wait(2)
    assert nestor.recu[-1] == ("éteins 3D", True)


def test_nestor_absent(monkeypatch):
    nestor = FauxNestor(absente=True)
    e, say, typed, shown, _ = make_engine(monkeypatch, nestor, MODELES)
    # sans Nestor, pas de listes : la phrase est dictée normalement
    say("Allume la lumière.")
    assert typed and nestor.recu == []


def test_action_domotique_nestor_absent(monkeypatch):
    nestor = FauxNestor(absente=True)
    e, say, typed, shown, _ = make_engine(monkeypatch, nestor, {})
    e.domotique("allume la lumière")
    nestor.fait.wait(2)
    import time
    time.sleep(0.05)
    assert ("ignore", "Nestor ne répond pas : est-il lancé ?") in shown


def test_phrases_pour_vosk(monkeypatch):
    nestor = FauxNestor()
    e, *_ = make_engine(monkeypatch, nestor, MODELES)
    phrases = e._variable_phrases()
    assert phrases["allume la lumière"] == {"domotique": "allume lumière"}
    assert phrases["salon à vingt pour cent"] == {"domotique": "salon à 20 %"}
    assert phrases["salon à vingt"] == {"domotique": "salon à 20 %"}
    assert phrases["lampe du salon en blanc chaud"] == {"domotique": "lampe du salon en blanc chaud"}


def test_client_http_vers_un_vrai_serveur():
    """Le client parle HTTP comme Nestor l'attend (en-tête X-Nestor, JSON)."""
    import json
    from http.server import BaseHTTPRequestHandler, HTTPServer

    recu = {}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            recu["entete"] = self.headers.get("X-Nestor")
            recu["corps"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            corps = json.dumps({"ok": True, "reponse": "Lumière allumée."}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(corps)))
            self.end_headers()
            self.wfile.write(corps)

        def do_GET(self):
            corps = json.dumps({"ok": True, "appareils": ["télé"], "ampoules": [],
                                "imprimantes": [], "couleurs": ["bleu"]}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(corps)))
            self.end_headers()
            self.wfile.write(corps)

    s = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        c = Client(f"http://127.0.0.1:{s.server_address[1]}")
        assert c.envoyer("allume la lumière")["reponse"] == "Lumière allumée."
        assert recu == {"entete": "1", "corps": {"texte": "allume la lumière", "confirme": False}}
        assert c.listes() == {"appareil": ["télé"], "ampoule": [], "imprimante": [],
                              "couleur": ["bleu"]}
    finally:
        s.shutdown()
        s.server_close()


def test_client_nestor_absent():
    import socket
    with socket.socket() as t:              # un port libre, où personne n'écoute
        t.bind(("127.0.0.1", 0))
        port = t.getsockname()[1]
    c = Client(f"http://127.0.0.1:{port}", delai_s=1)
    try:
        c.envoyer("allume la lumière")
        assert False, "NestorAbsent attendue"
    except NestorAbsent:
        pass


# ------------------------------------------------------------------ mot-clé et questions de Nestor
QUESTION = {"ok": True, "reponse": "Comment voulez-vous appeler la nouvelle liste ?",
            "question": "Comment voulez-vous appeler la nouvelle liste ?", "attente": "texte"}


def avec_attente(monkeypatch):
    from vocea import confirm_ui
    ouvertes = []
    monkeypatch.setattr(confirm_ui, "open_attente", lambda eng, q, s=30: ouvertes.append(q))
    return ouvertes


def test_mot_cle_envoie_la_phrase_entiere(monkeypatch):
    nestor = FauxNestor()
    e, say, typed, shown, _ = make_engine(monkeypatch, nestor, MODELES)
    say("Nestor, ajoute du pain à la liste des courses.")
    assert nestor.recu == [("ajoute du pain à la liste des courses", False)]
    assert typed == []
    say("Nestore ajoute Du Café aux courses")            # mot-clé un peu mal entendu
    assert nestor.recu[-1] == ("ajoute Du Café aux courses", False)


def test_sans_mot_cle_c_est_de_la_dictee(monkeypatch):
    nestor = FauxNestor()
    e, say, typed, shown, _ = make_engine(monkeypatch, nestor, MODELES)
    nestor.fait.set()
    say("Il a acheté du Nestlé hier.")
    assert nestor.recu == [] and typed


def test_mot_cle_desactive(monkeypatch):
    nestor = FauxNestor()
    e, say, typed, shown, _ = make_engine(monkeypatch, nestor, MODELES)
    e.cfg.settings.setdefault("domotique", {})["mot_cle"] = ""
    nestor.fait.set()
    say("Nestor, ajoute du pain à la liste des courses.")
    assert nestor.recu == [] and typed


def test_question_puis_reponse(monkeypatch):
    ouvertes = avec_attente(monkeypatch)
    nestor = FauxNestor({("crée une liste", False): QUESTION})
    e, say, typed, shown, _ = make_engine(monkeypatch, nestor, MODELES)
    say("Nestor, crée une liste")
    assert e._attente and e._attente["genre"] == "reponse"
    assert ouvertes == ["Comment voulez-vous appeler la nouvelle liste ?"]
    say("Bricolage.")                                    # la réponse n'est pas tapée
    assert nestor.repondu == ["Bricolage."] and typed == []
    assert e._attente is None
    assert ("commande", "Réponse Bricolage.") in shown


def test_question_enchainee(monkeypatch):
    avec_attente(monkeypatch)
    rappel = {"ok": True, "reponse": "Quand ?", "question": "« X » : quand voulez-vous un rappel ?",
              "attente": "texte"}
    nestor = FauxNestor({("ajoute une tâche", False): QUESTION, ("reponse", "X"): rappel})
    e, say, typed, shown, _ = make_engine(monkeypatch, nestor, MODELES)
    say("Nestor, ajoute une tâche")
    say("X")
    assert e._attente and e._attente["question"] == "« X » : quand voulez-vous un rappel ?"
    say("Demain matin")
    assert nestor.repondu == ["X", "Demain matin"] and e._attente is None and typed == []


def test_nestor_seul_puis_phrase(monkeypatch):
    ouvertes = avec_attente(monkeypatch)
    nestor = FauxNestor()
    e, say, typed, shown, _ = make_engine(monkeypatch, nestor, MODELES)
    nestor.fait.set()
    say("Nestor.")
    assert e._attente["genre"] == "phrase" and ouvertes == ["Nestor vous écoute."]
    say("Allume la lumière.")
    assert nestor.recu == [("Allume la lumière", False)] and typed == []


def test_attente_expiree_redevient_dictee(monkeypatch):
    avec_attente(monkeypatch)
    nestor = FauxNestor({("crée une liste", False): QUESTION})
    e, say, typed, shown, _ = make_engine(monkeypatch, nestor, MODELES)
    say("Nestor, crée une liste")
    e._attente["jusqua"] = 0
    nestor.fait.set()
    say("Bonjour à tous.")
    assert nestor.repondu == [] and typed and e._attente is None


def test_annuler_previent_nestor(monkeypatch):
    avec_attente(monkeypatch)
    nestor = FauxNestor({("crée une liste", False): QUESTION})
    e, say, typed, shown, _ = make_engine(monkeypatch, nestor, MODELES)
    say("Nestor, crée une liste")
    nestor.fait.clear()
    e.annuler_attente()
    nestor.fait.wait(2)
    assert nestor.repondu == ["annule"] and e._attente is None


def test_vosk_ne_decide_pas_seul_pour_nestor(monkeypatch):
    nestor = FauxNestor()
    e, say, typed, shown, _ = make_engine(monkeypatch, nestor, MODELES)

    class V:
        def recognize(self, s, wake_only=False):
            return "nestor allume la lumière", 0.97      # Vosk se trompe, très sûr de lui
    e.vosk = V()
    say("Nestor, ajoute du lait aux courses")
    assert nestor.recu == [("ajoute du lait aux courses", False)]


def test_vos_commandes_nestor_d_abord(monkeypatch):
    ouverts = []
    nestor = FauxNestor()
    e, say, typed, shown, _ = make_engine(monkeypatch, nestor, {
        **MODELES, "nestor historique [de] [la/le/l'/du] <appareil>": {"lancer": "page?{appareil}"},
        "nestor allume [la/le/l'] <appareil>": {"domotique": "allume {appareil}"}})
    e._run_list = lambda action, libelle: ouverts.append(action)
    nestor.fait.set()
    say("Nestor, historique de la télé.")
    assert ouverts == [{"lancer": "page?télé"}] and nestor.recu == []
