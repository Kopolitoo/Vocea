"""Domotique : commandes variables et action « domotique » envoyée à Maison (simulé)."""
import sys
import threading
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vocea import engine as engine_mod
from vocea import variables
from vocea.config import Config
from vocea.domotique import Client, MaisonAbsente
from vocea.engine import ACTIVE, Engine
from vocea.textproc import TextProcessor


class FausseMaison:
    """Remplace le client HTTP : note les phrases reçues, répond comme Maison."""

    def __init__(self, reponses=None, absente=False):
        self.recu = []
        self.reponses = reponses or {}
        self.absente = absente
        self.fait = threading.Event()

    def envoyer(self, texte, confirme=False):
        self.recu.append((texte, confirme))
        try:
            if self.absente:
                raise MaisonAbsente("refusé")
            return self.reponses.get((texte, confirme), {"ok": True, "reponse": f"OK {texte}"})
        finally:
            self.fait.set()

    def listes(self):
        if self.absente:
            raise MaisonAbsente("refusé")
        return {"appareil": ["lumière", "salon", "lampe du salon", "télé", "3D"],
                "ampoule": ["lumière", "salon", "lampe du salon"],
                "imprimante": ["K1"], "couleur": ["jaune", "bleu", "blanc chaud"]}


def make_engine(monkeypatch, maison, modeles):
    cfg = Config()
    cfg.settings["sons"] = False
    cfg.modeles = [variables.analyser(p, a) for p, a in modeles.items()]
    cfg.listes_perso = {}
    e = Engine(cfg)
    e.text = TextProcessor(cfg.settings, cfg.vocab_words, cfg.vocab_replacements)
    e.state = ACTIVE
    e.maison = maison
    e._charger_listes_maison()
    e._listes_var = variables.Listes(e.listes_maison)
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
        maison.fait.clear()

        class A:
            def transcribe(self, s, hotwords="", prompt="", _t=text):
                return _t, {"duree_audio": 1.5, "temps": 0.3, "no_speech": 0.01, "logprob": -0.2}
        e.asr = A()
        e.handle(np.zeros(24000, dtype=np.float32), {"voix_ms": 900, "proba_moy": 0.9, "fin": 0})
        maison.fait.wait(2)
        import time
        time.sleep(0.05)              # la réponse est traitée dans le fil « domotique »
    return e, say, typed, shown, questions


MODELES = {
    "allume [la/le/l'] <appareil>": {"domotique": "allume {appareil}"},
    "éteins [la/le/l'] <appareil>": {"domotique": "éteins {appareil}"},
    "<ampoule> à <nombre> [pour cent]": {"domotique": "{ampoule} à {nombre} %"},
    "<ampoule> en <couleur>": {"domotique": "{ampoule} en {couleur}"},
}


def test_commande_variable_envoyee_a_maison(monkeypatch):
    maison = FausseMaison()
    e, say, typed, shown, _ = make_engine(monkeypatch, maison, MODELES)
    say("Allume la lumière.")
    assert maison.recu == [("allume lumière", False)]
    assert typed == []                                     # rien n'est tapé
    assert ("commande", "OK allume lumière") in shown      # réponse de Maison dans la vignette


def test_nombre_et_couleur(monkeypatch):
    maison = FausseMaison()
    e, say, typed, shown, _ = make_engine(monkeypatch, maison, MODELES)
    say("Lumière à 50 %.")
    say("Salon à vingt.")
    say("Lumière en jaune.")
    assert [t for t, _ in maison.recu] == ["lumière à 50 %", "salon à 20 %", "lumière en jaune"]


def test_dictee_intacte(monkeypatch):
    """Une phrase qui contient un nom d'appareil mais n'est pas une commande : tapée."""
    maison = FausseMaison()
    e, say, typed, shown, _ = make_engine(monkeypatch, maison, MODELES)
    say("Il faut que j'allume la lumière ce soir.")
    assert maison.recu == [] and typed and "lumière" in typed[0]


def test_question_puis_je_confirme(monkeypatch):
    q = "La 3D consomme 18 watts. L'éteindre ?"
    maison = FausseMaison({("éteins 3D", False): {"ok": False, "reponse": q, "confirmation": q},
                           ("éteins 3D", True): {"ok": True, "reponse": "3D éteinte."}})
    e, say, typed, shown, questions = make_engine(monkeypatch, maison, MODELES)
    say("Éteins la 3D.")
    assert questions and questions[0][0] == q            # fenêtre Oui / Non ouverte
    assert maison.recu == [("éteins 3D", False)]
    say("Je confirme.")
    assert maison.recu[-1] == ("éteins 3D", True)
    assert ("commande", "3D éteinte.") in shown


def test_question_bouton_oui(monkeypatch):
    q = "Éteindre la 3D ?"
    maison = FausseMaison({("éteins 3D", False): {"ok": False, "reponse": q, "confirmation": q}})
    e, say, typed, shown, questions = make_engine(monkeypatch, maison, MODELES)
    say("Éteins la 3D.")
    maison.fait.clear()
    questions[0][1]()                                      # le gros bouton « Oui »
    maison.fait.wait(2)
    assert maison.recu[-1] == ("éteins 3D", True)


def test_maison_absente(monkeypatch):
    maison = FausseMaison(absente=True)
    e, say, typed, shown, _ = make_engine(monkeypatch, maison, MODELES)
    # sans Maison, pas de listes : la phrase est dictée normalement
    say("Allume la lumière.")
    assert typed and maison.recu == []


def test_action_domotique_maison_absente(monkeypatch):
    maison = FausseMaison(absente=True)
    e, say, typed, shown, _ = make_engine(monkeypatch, maison, {})
    e.domotique("allume la lumière")
    maison.fait.wait(2)
    import time
    time.sleep(0.05)
    assert ("ignore", "Maison ne répond pas : est-il lancé ?") in shown


def test_phrases_pour_vosk(monkeypatch):
    maison = FausseMaison()
    e, *_ = make_engine(monkeypatch, maison, MODELES)
    phrases = e._variable_phrases()
    assert phrases["allume la lumière"] == {"domotique": "allume lumière"}
    assert phrases["salon à vingt pour cent"] == {"domotique": "salon à 20 %"}
    assert phrases["salon à vingt"] == {"domotique": "salon à 20 %"}
    assert phrases["lampe du salon en blanc chaud"] == {"domotique": "lampe du salon en blanc chaud"}


def test_client_http_vers_un_vrai_serveur():
    """Le client parle HTTP comme Maison l'attend (en-tête X-Maison, JSON)."""
    import json
    from http.server import BaseHTTPRequestHandler, HTTPServer

    recu = {}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            recu["entete"] = self.headers.get("X-Maison")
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


def test_client_maison_absente():
    import socket
    with socket.socket() as t:              # un port libre, où personne n'écoute
        t.bind(("127.0.0.1", 0))
        port = t.getsockname()[1]
    c = Client(f"http://127.0.0.1:{port}", delai_s=1)
    try:
        c.envoyer("allume la lumière")
        assert False, "MaisonAbsente attendue"
    except MaisonAbsente:
        pass
