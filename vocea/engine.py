"""Chef d'orchestre : micro -> commande ou dictée -> action dans Windows."""
from __future__ import annotations

import logging
import os
import re
import threading
import time

import sounddevice as sd

from . import winapi
from .actions import ActionRunner, insert_text
from .asr import Transcriber
from .collecte import CorrectionTracker
from .audio import AudioListener
from . import actions as actions_mod
from . import sounds
from .sons_appris import SoundBank
from . import lists
from . import domotique as domotique_mod
from . import variables
from .commands import VoskGrammar, match_text, split_commands
from .config import MODELS_DIR, Config, normalize_phrase, strip_accents
from .macros import MacroError, MacroRecorder, play_macro
from .textproc import TextProcessor

log = logging.getLogger(__name__)

LOADING, ACTIVE, ASLEEP, ERROR = "chargement", "actif", "repos", "erreur"


_VOWELS = re.compile(r"[aeiouyàâäéèêëîïôöùûüœæ]+", re.IGNORECASE)
MIN_MS_PER_SYLLABLE = 60     # personne ne parle plus vite que ~16 syllabes/s


def plausible_duration(phrase: str, voice_ms) -> bool:
    """Vosk « entend » parfois une longue commande sur un mot bref (« les » -> « touche guillemet »)."""
    if voice_ms is None:
        return True
    syllables = max(1, len(_VOWELS.findall(phrase)))
    return voice_ms >= MIN_MS_PER_SYLLABLE * syllables


class Engine:
    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg
        self.state = LOADING
        self.muted = False
        self.error: str | None = None
        self.last_heard = ""
        self._listeners: list = []
        self.asr: Transcriber | None = None
        self.vosk: VoskGrammar | None = None
        self.text: TextProcessor | None = None
        self.audio: AudioListener | None = None
        self.recorder = MacroRecorder()
        self.runner = ActionRunner(self)
        # contexte de saisie (pour espaces / majuscules / « efface ça »)
        self.ctx_hwnd = 0
        self.ctx_history = ""
        self.last_inserted = ""
        self._lock = threading.RLock()
        self._learn_cb = None            # apprentissage de prononciation en cours
        self._pending = None             # point final retenu : {"hwnd", "fin_voix"}
        self._separate_period = 0.0      # instant où ce point a été tapé à part (pour « annuler »)
        self._recent: list[tuple[float, str]] = []   # dernières phrases dictées (anti-répétition)
        self.ui_hooks: dict = {}         # actions d'interface (ex. ouvrir la fenêtre d'apprentissage)
        self.display_listeners: list = []   # vignette : (genre, texte) à chaque événement
        self.apps = lists.AppIndex()     # programmes pour « ouvrir … »
        self._list_phrases: dict = {}
        self._click_phrases: set = set()  # « cliquer non »… dans la grammaire de Vosk
        self._miss: tuple | None = None   # (instant, texte) : dernière phrase courte sans commande
        self._cmd_choice: dict | None = None   # fenêtre « Vouliez-vous dire ? » ouverte
        self._apps_refreshed = 0.0
        # collecte de votre voix : « efface ça » puis redicté -> exemple pour l'apprentissage
        col = cfg.section("collecte") if hasattr(cfg, "section") else {}
        self.collecte = CorrectionTracker(enabled=bool(col.get("corrections", True)),
                                          delay_s=float(col.get("delai_correction_s", 30)))
        self.last_dictation: tuple | None = None   # (audio, texte Whisper) de la dernière dictée
        self.voice_hooks: dict = {}      # phrase -> action, le temps qu'une fenêtre l'attend (« valider »)
        self._learn_transcribe = True    # apprentissage d'un son : pas besoin de Whisper
        # sons appris par cœur (« pam », un bip, un claquement…) : fenêtre « Apprendre un son »
        self.sons = SoundBank(max_s=float((cfg.section("sons_appris") if hasattr(cfg, "section") else {})
                                          .get("duree_max_s", 2.0)))
        # domotique : Nestor (service local) et commandes avec une partie variable
        self.nestor = domotique_mod.depuis_reglages(cfg.section("domotique")) \
            if hasattr(cfg, "section") else None
        self.listes_nestor: dict[str, list[str]] = {}     # <appareil>, <ampoule>… données par Nestor
        # Question de Nestor en cours (« Comment l'appeler ? ») : la phrase suivante est la réponse.
        # {"genre": "reponse" | "phrase", "question", "jusqua"} ou None.
        self._attente: dict | None = None
        self._listes_var = variables.Listes()             # toutes les listes (vos listes + Nestor)

    # -- état et notifications -------------------------------------------
    def add_listener(self, cb) -> None:
        self._listeners.append(cb)

    def _notify(self) -> None:
        for cb in list(self._listeners):
            try:
                cb(self)
            except Exception:
                log.exception("Erreur de notification")

    def _show(self, kind: str, text: str) -> None:
        """Annonce un événement à la vignette. kind : texte | commande | ignore | etat."""
        for cb in list(self.display_listeners):
            try:
                cb(kind, text)
            except Exception:
                log.exception("Vignette")

    def _sound(self, kind: str) -> None:
        if self.cfg.settings.get("sons", True):
            sounds.play(kind)

    def _beep(self, freq: int, ms: int) -> None:      # compatibilité : son d'erreur ou de macro
        self._sound("erreur" if freq < 400 else "macro")

    def set_state(self, state: str) -> None:
        if state == self.state:
            return
        self.state = state
        log.info("État : %s", state)
        if state == ACTIVE:
            self._sound("actif")
            self._show("etat", "Au travail")
        elif state == ASLEEP:
            self._sound("repos")
            self._show("etat", "Au repos")
        self._notify()

    def set_muted(self, muted: bool) -> None:
        changed = muted != self.muted
        self.muted = muted
        if self.audio:
            (self.audio.stop if muted else self.audio.start)()
        log.info("Micro %s", "coupé" if muted else "activé")
        if changed:
            self._sound("micro_off" if muted else "micro_on")
            self._show("etat", "Micro coupé" if muted else "Micro activé")
        self._notify()

    def toggle_mute(self) -> None:
        self.set_muted(not self.muted)

    # -- démarrage -------------------------------------------------------
    def start(self) -> None:
        threading.Thread(target=self._boot, name="demarrage", daemon=True).start()

    def _mic_device(self):
        dev = self.cfg.section("micro").get("peripherique")
        if dev is None or dev == "":
            return None
        if isinstance(dev, int):
            return dev
        for i, d in enumerate(sd.query_devices()):
            if d["max_input_channels"] > 0 and str(dev).lower() in d["name"].lower():
                return i
        log.warning("Micro « %s » introuvable, utilisation du micro par défaut", dev)
        return None

    def _boot(self) -> None:
        try:
            self.asr = Transcriber(self.cfg.section("reconnaissance"))
            self.asr.load()
            vosk_dir = MODELS_DIR / self.cfg.section("commandes").get("modele_vosk", "vosk-model-small-fr-0.22")
            self.vosk = VoskGrammar(vosk_dir)
            self.text = TextProcessor(self.cfg.settings, self.cfg.case_words, self.cfg.vocab_replacements)
            self._charger_listes_nestor()       # avant la grammaire : « allume la lumière » dès le départ
            self._rebuild_grammar()
            self.sons.command_key = self._command_key
            try:
                self.sons.load()
            except Exception:
                log.exception("Sons appris non chargés")
            self.audio = AudioListener(self.cfg.section("detection_parole"), device=self._mic_device())
            if not self.muted:
                self.audio.start()
            for target, name in ((self._process_loop, "traitement"), (self._watch_loop, "surveillance"),
                                 (self._listes_nestor_loop, "listes-nestor")):
                threading.Thread(target=target, name=name, daemon=True).start()
            self._start_input_watch()
            self._refresh_apps()
            self._apps_refreshed = time.time()
            self.state = ASLEEP if self.cfg.section("demarrage").get("etat") == "repos" else ACTIVE
            log.info("Prêt (%s)", self.state)
            self._sound("pret")
        except Exception as e:
            log.exception("Échec du démarrage")
            self.error = str(e)
            self.state = ERROR
        self._notify()

    def _variable_phrases(self) -> dict[str, object]:
        """Phrases toutes faites des commandes variables (« allume la lumière »), pour Vosk :
        phrase -> action déjà complétée. Les modèles propres à une application passent par
        Whisper seulement (la grammaire de Vosk est commune à toutes les applications)."""
        self._listes_var = variables.Listes({**self.listes_nestor, **getattr(self.cfg, "listes_perso", {})})
        out: dict[str, object] = {}
        for m in getattr(self.cfg, "modeles", []):
            if m.app:
                continue
            for phrase, valeurs in variables.developper(m, self._listes_var):
                out.setdefault(normalize_phrase(phrase), variables.substituer(m.action, valeurs))
        return out

    def _rebuild_grammar(self) -> None:
        sysmap = self.cfg.system_phrases()
        wake = {p for p, a in sysmap.items() if a == "reveil"}
        self._list_phrases = lists.vosk_phrases()      # « tape entrée », « taper un trait »…
        var_phrases = self._variable_phrases()          # « allume la lumière », « salon à vingt pour cent »…
        self._list_phrases.update(var_phrases)
        # ordre de priorité : commandes de Vocea, vos commandes, vos commandes variables,
        # ponctuation dictée, puis les listes intégrées
        punct = sorted(self.text.vosk_punct) if self.text is not None else []
        self._click_phrases = {normalize_phrase(p) for p in lists.vosk_click_phrases()}
        ordered = (list(sysmap) + sorted(self.cfg.all_command_phrases()) + sorted(var_phrases) + punct
                   + list(self._list_phrases) + sorted(self._click_phrases))
        self.vosk.build(ordered, wake)
        self.cfg.command_words = self.vosk.unknown_words(sorted(self.cfg.all_command_phrases()))

    def _refresh_apps(self) -> None:
        threading.Thread(target=self.apps.refresh, name="programmes", daemon=True).start()

    def _insert_punct(self, phrase: str, hwnd: int, exe: str) -> None:
        """Ponctuation dite seule : insérée avec les bons espaces selon ce qui précède."""
        from .textproc import ALONE_ONLY
        phrase = self.text.punct_alias.get(normalize_phrase(phrase), phrase)   # « coma » -> « virgule »
        code_mode = self.cfg.app_settings(exe).get("mode") == "code"
        prev, space_before = self._prev(hwnd)
        sym = ALONE_ONLY.get(normalize_phrase(phrase))
        if sym == '"':
            # guillemet droit : ouvrant ou fermant selon le nombre déjà tapé dans cette fenêtre
            history = self.ctx_history if hwnd and hwnd == self.ctx_hwnd else ""
            if history.count('"') % 2 == 0:
                glue = prev is None or space_before or prev.isspace() or prev in "([{«"
                out = '"' if glue else ' "'
            else:
                out = '"'
        elif sym:
            out = self.text._join(prev, sym, code_mode, space_before=space_before)
        else:
            out = self.text.process(phrase, prev, code_mode=code_mode, space_before=space_before)
        out = self._with_trailing_space(out, hwnd)
        if out:
            self._drop_typed_space(out, space_before)
            self.insert(out, hwnd, exe)
            self.last_inserted = out
            self.collecte.other()
        self.last_heard = phrase
        self._show("texte", out.strip() or phrase)
        self._notify()

    def _run_list(self, steps: list[dict], label: str) -> None:
        """Exécute une commande à liste (« taper … ») : texte inséré ou touches."""
        self._miss = None
        self._clear_choice()                  # une autre commande : les pastilles disparaissent
        self._close_cmd_choice()
        log.info("Commande à liste : %s -> %s", label, steps)
        self._show("commande", label)
        self.last_heard = label
        # « tape … » : de vraies touches, toujours (pas de collage) : marche dans les listes,
        # les raccourcis, les jeux, les terminaux, et ne touche pas au presse-papiers
        self._force_keys = True
        try:
            inserted = self.runner.run(steps)
        finally:
            self._force_keys = False
        self.last_inserted = inserted
        self.collecte.other()
        if not inserted:
            self._context_after_command(steps)
        self._notify()

    def _open_folder(self, spoken: str, path: str) -> None:
        """« ouvrir ordinateur », « ouvrir documents » : l'explorateur de fichiers sur ce dossier."""
        log.info("Ouvrir le dossier « %s » -> %s", spoken, path)
        self._close_cmd_choice()
        self.last_heard = f"ouvrir {spoken}"
        self._show("commande", self.last_heard)
        try:
            lists.open_folder(path)
        except Exception:
            log.exception("Ouverture du dossier %s", path)
            self._beep(300, 250)
        self.collecte.other()
        self.reset_context()
        self._notify()

    def _open_program(self, spoken: str) -> bool:
        entry = self.apps.find(spoken)
        if entry is None:                     # peut-être ajouté au bureau depuis : on relit le bureau
            self.apps.refresh_desktop()
            entry = self.apps.find(spoken)
        if entry is None:
            log.info("« ouvrir %s » : aucun programme ni élément du bureau correspondant", spoken)
            return False
        log.info("Ouvrir « %s » -> %s", spoken, entry["nom"])
        self._close_cmd_choice()
        self.last_heard = f"ouvrir {entry['nom']}"
        self._show("commande", self.last_heard)
        # déjà ouvert : on repasse sa fenêtre au premier plan au lieu de le relancer
        try:
            hwnd = self.apps.open_window(entry)
        except Exception:
            log.exception("Fenêtre déjà ouverte de %s", entry["nom"])
            hwnd = None
        if hwnd and winapi.activate(hwnd):
            log.info("« %s » déjà ouvert : fenêtre « %s » au premier plan", entry["nom"], winapi.window_title(hwnd))
            self._show("commande", f"{entry['nom']} : déjà ouvert, au premier plan")
            self.reset_context()
            self._notify()
            return True
        try:
            before, fg_before = set(winapi.main_windows()), winapi.foreground_window()
            self.apps.launch(entry)
        except Exception:
            log.exception("Lancement de %s", entry["nom"])
            self._beep(300, 250)
        else:
            def au_premier_plan():
                try:
                    if lists.front_new_window(before, fg_before) is None:
                        log.info("« %s » : pas de nouvelle fenêtre à mettre au premier plan", entry["nom"])
                except Exception:
                    log.exception("Premier plan de %s", entry["nom"])
            threading.Thread(target=au_premier_plan, name="premier-plan", daemon=True).start()
        self.reset_context()
        self._notify()
        return True

    def _apply_config(self) -> None:
        with self._lock:
            self.nestor = domotique_mod.depuis_reglages(self.cfg.section("domotique"))
            self.text.update(self.cfg.settings, self.cfg.case_words, self.cfg.vocab_replacements)
            self._rebuild_grammar()
            self.audio.segmenter.update(self.cfg.section("detection_parole"))
            self.audio.volume.update(self.cfg.section("detection_parole"))

    # -- domotique (Nestor) ------------------------------------------------
    def _charger_listes_nestor(self) -> bool:
        """Lit les noms des appareils dans Nestor. Vrai si les listes ont changé."""
        client = self.nestor
        try:
            listes = client.listes() if client is not None else {}
        except domotique_mod.NestorAbsent:
            listes = {}
        except Exception:
            log.exception("Listes de Nestor illisibles")
            return False
        if listes == self.listes_nestor:
            return False
        self.listes_nestor = listes
        log.info("Listes de Nestor : %s", ", ".join(f"{k} ({len(v)})" for k, v in listes.items())
                 or "aucune (Nestor ne répond pas)")
        return True

    def _listes_nestor_loop(self) -> None:
        """Nestor peut démarrer après Vocea, ou un appareil être ajouté : on relit ses listes."""
        while True:
            time.sleep(float(self.cfg.section("domotique").get("listes_toutes_les_s", 60)))
            try:
                if self._charger_listes_nestor() and getattr(self.cfg, "modeles", None):
                    with self._lock:
                        self._rebuild_grammar()
            except Exception:
                log.exception("Mise à jour des listes de Nestor")

    def domotique(self, texte: str, confirme: bool = False) -> None:
        """Action « domotique » : envoie la phrase à Nestor, en arrière-plan (la dictée n'attend
        jamais le réseau). Réponse : un son et la vignette ; question Oui / Non si Nestor en pose une."""
        client = self.nestor
        if client is None:
            self._sound("erreur")
            self._show("ignore", "Domotique désactivée (réglage domotique : actif)")
            return

        def run():
            try:
                r = client.envoyer(texte, confirme)
            except domotique_mod.NestorAbsent as ex:
                log.warning("Domotique « %s » : Nestor ne répond pas (%s)", texte, ex)
                self._sound("erreur")
                self._show("ignore", "Nestor ne répond pas : est-il lancé ?")
                return
            except Exception:
                log.exception("Domotique « %s »", texte)
                self._sound("erreur")
                return
            log.info("Domotique « %s » -> %s", texte, r.get("reponse"))
            self._reponse_nestor(r, texte, confirme)

        threading.Thread(target=run, name="domotique", daemon=True).start()

    def _reponse_nestor(self, r: dict, texte: str, confirme: bool = False) -> None:
        """Ce que Nestor a répondu : question à réponse libre, question Oui / Non, ou résultat."""
        if r.get("question") and r.get("attente") == "texte":
            self._attendre_nestor("reponse", str(r["question"]),
                                  None if r.get("ok") else r.get("reponse"))
            return
        question = r.get("confirmation")
        if question and not confirme:
            self._confirm = {"action": "domotique", "texte": texte, "jusqua": time.time() + 15}
            self._sound("macro")
            self._show("etat", f"{question}  Dites « je confirme »")
            try:
                from . import confirm_ui
                confirm_ui.open_question(self, question, "Oui",
                                         lambda: self.domotique(texte, confirme=True), 15)
            except Exception:
                log.exception("Fenêtre de confirmation impossible")
        elif r.get("ok"):
            self._sound("domotique")
            self._show("commande", r.get("reponse") or texte)
        else:
            self._sound("erreur")
            self._show("ignore", r.get("reponse") or "Nestor n'a pas pu le faire")

    # -- questions de Nestor (réponse libre) ------------------------------
    def _pour_nestor(self, texte: str) -> str | None:
        """« Nestor, ajoute du pain… » -> « ajoute du pain… » (texte dit, ponctuation gardée) ;
        None si la phrase ne commence pas par le mot-clé (réglage domotique : mot_cle)."""
        cle = normalize_phrase(str(self.cfg.section("domotique").get("mot_cle") or ""))
        mots = str(texte or "").split()
        if not cle or self.nestor is None or not mots:
            return None
        premier = normalize_phrase(mots[0].strip(" ,;:.!?…\"'«»"))
        if premier != cle:
            from rapidfuzz import fuzz
            # « Nestore », « Nestors » : mot-clé mal entendu, mais assez proche
            if len(premier) < 4 or fuzz.ratio(strip_accents(premier), strip_accents(cle)) < 85:
                return None
        return " ".join(mots[1:]).strip(" ,;:.!?…")

    def _attendre_nestor(self, genre: str, question: str, avant: str | None = None) -> None:
        """Nestor attend une réponse : la phrase suivante lui est envoyée (pas tapée)."""
        duree = int(float(self.cfg.section("domotique").get("attente_reponse_s", 30)))
        self._attente = {"genre": genre, "question": question, "jusqua": time.time() + duree}
        log.info("Nestor attend une réponse : %s", question)
        self._sound("macro")
        self._show("etat", f"{avant + '  ' if avant else ''}{question}  (répondez, ou « annule »)")
        try:
            from . import confirm_ui
            confirm_ui.open_attente(self, question, duree)
        except Exception:
            log.exception("Fenêtre de question impossible")

    def annuler_attente(self, prevenir: bool = True) -> None:
        """Bouton « Annuler » ou délai écoulé : Nestor oublie sa question."""
        a, self._attente = self._attente, None
        client = self.nestor
        if prevenir and a and a.get("genre") == "reponse" and client is not None:
            threading.Thread(target=lambda: self._sans_erreur(client.repondre, "annule"),
                             name="nestor-annule", daemon=True).start()

    @staticmethod
    def _sans_erreur(f, *args) -> None:
        try:
            f(*args)
        except Exception:
            pass

    def _repondre_nestor(self, seg, info: dict, hwnd) -> None:
        """La phrase qui suit une question de Nestor : transcrite par Whisper et envoyée."""
        min_voice = float(self.cfg.section("detection_parole").get("voix_min_dictee_ms", 250))
        if info.get("voix_ms", 1e9) < min_voice:
            return
        text, meta = self.asr.transcribe(seg, hotwords=self.cfg.hotwords(), prompt=self._prompt(hwnd))
        if not text or TextProcessor.is_hallucination(text, meta, info):
            if text:
                self._show("ignore", f"{text}   (ignoré : bruit)")
            return
        a, self._attente = self._attente, None
        self._close_confirm()
        log.info("Réponse à Nestor (%s) : %s", a["question"], text)
        self._diag(seg, info, type="reponse_nestor", texte=text)
        if a["genre"] == "phrase":
            reste = self._pour_nestor(text)
            self.domotique(reste if reste is not None else text.strip(" .!?…"))
            return
        client = self.nestor
        if client is None:
            return
        reponse = text.strip()

        def run():
            try:
                r = client.repondre(reponse)
            except domotique_mod.NestorAbsent as ex:
                log.warning("Réponse à Nestor : il ne répond pas (%s)", ex)
                self._sound("erreur")
                self._show("ignore", "Nestor ne répond pas : est-il lancé ?")
                return
            except Exception:
                log.exception("Réponse à Nestor")
                self._sound("erreur")
                return
            log.info("Réponse à Nestor « %s » -> %s", reponse, r.get("reponse"))
            self._reponse_nestor(r, reponse)

        threading.Thread(target=run, name="nestor-reponse", daemon=True).start()

    def _chercher_variable(self, text: str, exe: str | None):
        """Commande variable qui correspond entièrement à la phrase (sinon None : dictée)."""
        modeles = getattr(self.cfg, "modeles", None)
        if not modeles:
            return None
        try:
            return variables.chercher(modeles, text, self._listes_var, exe)
        except Exception:
            log.exception("Commandes variables")
            return None

    def _watch_loop(self) -> None:
        while True:
            time.sleep(1.5)
            try:
                if self.cfg.reload_if_changed():
                    self._apply_config()
                    log.info("Configuration rechargée")
                if time.time() - self._apps_refreshed > 1800:     # nouveaux programmes installés
                    self._apps_refreshed = time.time()
                    self._refresh_apps()
            except Exception:
                log.exception("Rechargement de la configuration impossible")

    def _start_input_watch(self) -> None:
        """Un vrai clic ou une vraie frappe déplace le curseur : on oublie le contexte."""
        from pynput import keyboard, mouse

        def on_click(x, y, button, pressed, *args):
            if pressed and not (args and args[0]):
                self.reset_context()

        def on_press(key, *args):
            if not (args and args[0]):  # args[0] = injected (événement simulé)
                self.reset_context()

        mouse.Listener(on_click=on_click).start()
        keyboard.Listener(on_press=on_press).start()

    # -- contexte de saisie ------------------------------------------------
    def reset_context(self) -> None:
        self.ctx_hwnd = 0
        self.ctx_history = ""
        self._pending = None

    # -- point final retenu ------------------------------------------------
    # Whisper met un point à chaque pause. On ne tape pas ce point tout de suite :
    # si vous reprenez vite, la phrase continue ; si la pause dure, il est ajouté.
    def _pause_s(self) -> float:
        return float(self.cfg.section("texte").get("pause_fin_phrase_ms", 1200)) / 1000

    def _commit_pending(self) -> None:
        p, self._pending = self._pending, None
        if p and winapi.foreground_window() == p["hwnd"] == self.ctx_hwnd:
            self.insert(".", p["hwnd"])
            self.last_inserted += "."
            # ce point est tapé à part, après la pause : l'application l'annule à part (Ctrl+Z en deux fois)
            self._separate_period = time.time()

    def _check_pending(self) -> None:
        p = self._pending
        if p and not (self.audio and self.audio.speaking) and time.time() - p["fin_voix"] >= self._pause_s():
            with self._lock:
                if self._pending is p:
                    self._commit_pending()

    def _resolve_pending(self, seg_len_s: float, info: dict | None) -> None:
        """Nouvelle prise de parole : la pause qui la précède était-elle une fin de phrase ?"""
        p = self._pending
        if not p:
            return
        vad = self.cfg.section("detection_parole")
        now = (info or {}).get("fin", time.time())
        debut_voix = now - seg_len_s + float(vad.get("preroll_ms", 250)) / 1000
        if debut_voix - p["fin_voix"] >= self._pause_s():
            self._commit_pending()
        else:
            self._pending = None   # la phrase continue : pas de point

    def _prev(self, hwnd: int) -> tuple[str | None, bool]:
        """(dernier caractère hors espace finale, espace déjà tapée après lui ?)"""
        if hwnd and hwnd == self.ctx_hwnd and self.ctx_history:
            h = self.ctx_history
            if h.endswith(" ") and len(h) > 1 and not h[-2].isspace():
                return h[-2], True
            return h[-1], False
        return None, False

    def _prev_char(self, hwnd: int) -> str | None:
        return self._prev(hwnd)[0]

    def _drop_typed_space(self, out: str, space_before: bool) -> None:
        """« "oui" » suivi de « point » : l'espace tapée d'avance est retirée avant « . , ) … »."""
        if space_before and out[:1] in ".,)]}…":
            winapi.press_combo("backspace")
            self.ctx_history = self.ctx_history[:-1]

    def _with_trailing_space(self, out: str, hwnd: int) -> str:
        """Espace tapée tout de suite après « ; » et après un guillemet fermant."""
        if out.endswith(";"):
            return out + " "
        if out.endswith('"'):
            history = self.ctx_history if hwnd and hwnd == self.ctx_hwnd else ""
            if (history + out).count('"') % 2 == 0:      # nombre pair : celui-ci ferme
                return out + " "
        return out

    def _prompt(self, hwnd: int) -> str:
        return self.ctx_history[-200:] if hwnd and hwnd == self.ctx_hwnd else ""

    def insert(self, text: str, hwnd: int | None = None, exe: str | None = None) -> None:
        if not text:
            return
        self._separate_period = 0.0
        hwnd = hwnd or winapi.foreground_window()
        exe = exe if exe is not None else winapi.window_exe(hwnd)
        app = self.cfg.app_settings(exe)
        t = self.cfg.section("texte")
        method = app.get("injection", t.get("injection", "auto"))
        if getattr(self, "_force_keys", False) or (hwnd and winapi.window_pid(hwnd) == os.getpid()):
            # fenêtres de Vocea (éditeur, aide-mémoire…) : une liste ne réagit pas à Ctrl+V,
            # il faut de vraies touches (« tape tango » -> aller aux commandes en T)
            method = "frappe"
        insert_text(
            text,
            method=method,
            newline=app.get("retour_ligne", "enter"),
            clip_threshold=int(t.get("seuil_presse_papiers", 300)),
        )
        if hwnd != self.ctx_hwnd:
            self.ctx_history = ""
        self.ctx_hwnd = hwnd
        self.ctx_history = (self.ctx_history + text)[-400:]

    # -- traitement des prises de parole ------------------------------------
    def _process_loop(self) -> None:
        import queue as _q
        while True:
            try:
                seg, info = self.audio.out_queue.get(timeout=0.1)
            except _q.Empty:
                try:
                    self._check_pending()
                except Exception:
                    log.exception("Erreur (point final)")
                continue
            if self.muted:
                continue
            try:
                with self._lock:
                    self.handle(seg, info)
            except Exception:
                log.exception("Erreur pendant le traitement")

    def handle(self, seg, info: dict | None = None) -> None:
        info = info or {}
        if info.get("volume"):
            vu = getattr(self, "_vu", None)        # dernier segment du VAD : (premier bloc, dernier bloc)
            if vu and not self._rejete and info["blocs"][0] <= vu[1] and info["blocs"][1] >= vu[0]:
                return                             # ce son a déjà servi (commande ou dictée)
        else:
            self._vu, self._rejete = info.get("blocs"), False
        dur = len(seg) / 16000
        ccfg = self.cfg.section("commandes")
        conf_min = float(ccfg.get("confiance_min", 0.8))
        fuzzy = float(ccfg.get("seuil_flou", 90))
        sysmap = self.cfg.system_phrases()
        c = getattr(self, "_confirm", None)
        if not c or time.time() > c["jusqua"]:
            # « je confirme » n'est une commande que si une confirmation est attendue ; sinon c'est du texte
            sysmap = {p: a for p, a in sysmap.items() if a != "confirmer"}
        hwnd = winapi.foreground_window()
        exe = winapi.window_exe(hwnd)
        cmds = self.cfg.commands_for(exe)
        t0 = time.perf_counter()

        cb = self._learn_cb
        if cb is not None and info.get("court") and self._learn_transcribe:
            return          # lecture de phrases : un son trop bref n'est pas une phrase
        if cb is not None:  # apprentissage : on transcrit sans rien taper ni exécuter
            text = ""
            if self._learn_transcribe:
                text, _ = self.asr.transcribe(seg, hotwords=self.cfg.hotwords())
                log.info("Apprentissage, entendu : %s", text)
            son = info.get("son")
            cb(seg if self._learn_transcribe or son is None else son, text)
            return

        if info.get("court"):
            self._handle_short(seg, info, sysmap, cmds, hwnd, exe)
            return
        hit = doute = jete = None
        if info.get("son") is not None:            # le son entier : le VAD coupe parfois le début
            hit = self._match_sound(info["son"], seuil=self._seuil_volume(), noter=False)
        if not hit:
            hit = self._match_sound(seg)
            doute = None if hit else self._son_probable()
            jete = None if hit else self._son_probable(cle="jete")
        if self.state == ASLEEP:
            wake = {p for p, a in sysmap.items() if a == "reveil"}
            if hit and normalize_phrase(hit["commande"]) in wake:
                self.set_state(ACTIVE)
                return
            phrase, conf = self.vosk.recognize(seg, wake_only=True)
            if not (phrase in wake and conf >= conf_min) and dur <= 2.5:
                text, _ = self.asr.transcribe(seg)
                phrase = match_text(text, wake, fuzzy) or ""
            if phrase in wake:
                self.set_state(ACTIVE)
            return
        if self.state != ACTIVE:
            return
        self._resolve_pending(dur, info)

        # Nestor a posé une question (« Comment l'appeler ? ») : cette phrase est la réponse.
        a = self._attente
        if a is not None:
            if time.time() <= a["jusqua"]:
                self._repondre_nestor(seg, info, hwnd)
                return
            self._attente = None

        # 0) son appris par cœur : comparé à vos propres prises, avant toute devinette
        if hit and self._run_sound(hit, seg, info, sysmap, cmds, hwnd, exe):
            return

        # 1) commande rapide via Vosk
        if dur <= float(ccfg.get("duree_max_s", 4.0)):
            phrase, conf = self.vosk.recognize(seg)
            if phrase and conf >= conf_min and not plausible_duration(phrase, info.get("voix_ms")):
                log.info("Vosk a proposé « %s » (confiance %.2f) : trop peu de voix (%.0f ms), non retenu",
                         phrase, conf, info.get("voix_ms", 0))
                conf = 0.0
            if phrase and conf >= conf_min and self._pour_nestor(phrase) is not None:
                # Vosk ne connaît que les phrases toutes faites : « Nestor, ajoute du lait aux
                # courses » pourrait devenir « nestor allume la lumière ». Whisper vérifie.
                log.info("Vosk a proposé « %s » (confiance %.2f) : phrase pour Nestor, vérifiée par Whisper",
                         phrase, conf)
                conf = 0.0
            if phrase and conf >= conf_min and self._take_choice(phrase, final=False):
                return
            if phrase and conf >= conf_min and phrase not in sysmap and phrase not in cmds \
                    and phrase in self.text.punct_phrases:
                log.info("Ponctuation (Vosk %.2f) : %s", conf, phrase)
                self._diag(seg, info, type="ponctuation", texte=phrase, app=exe)
                self._insert_punct(phrase, hwnd, exe)
                return
            list_steps = None
            if phrase and conf >= conf_min and phrase not in sysmap and phrase not in cmds:
                # « tape contrôle alpha » : pas dans la liste toute faite, mais une combinaison valide
                list_steps = self._list_phrases.get(phrase) or lists.parse_key(phrase)
            if list_steps:
                self._diag(seg, info, type="commande_vosk", commande=phrase, confiance=conf, app=exe)
                log.info("Commande à liste (Vosk %.2f, voix %.0f ms) : %s", conf, info.get("voix_ms", 0), phrase)
                self._run_list(list_steps, phrase)
                return
            if phrase and conf >= conf_min and (phrase in sysmap or phrase in cmds):
                log.info("Commande (Vosk %.2f, %.0f ms) : %s", conf, (time.perf_counter() - t0) * 1000, phrase)
                self._diag(seg, info, type="commande_vosk", commande=phrase, confiance=conf, app=exe)
                self._execute(phrase, sysmap, cmds)
                self._learn_from_vosk(phrase, conf, seg, info)
                return
            if phrase and conf >= conf_min and normalize_phrase(phrase) in self._click_phrases:
                clic = lists.parse_click(phrase)
                if clic:
                    log.info("Cliquer (Vosk %.2f) : %s", conf, phrase)
                    self._diag(seg, info, type="cliquer", texte=phrase, app=exe)
                    self._show("commande", phrase)
                    self.click_by_name(*clic)
                    return
            if phrase:
                log.info("Vosk a proposé « %s » (confiance %.2f) : non retenu", phrase, conf)
        else:
            phrase, conf = "", 0.0
        vosk_phrase, vosk_conf = phrase, conf     # gardés pour l'accord avec Whisper (étape 4)

        # 1 bis) Vosk n'a pas trouvé d'autre commande et le son le plus proche est un son appris :
        # c'est lui. Avant, ces « pam » partaient en « bruit » ou en dictée, et il fallait les redire.
        if doute and self._run_sound(doute, seg, info, sysmap, cmds, hwnd, exe):
            return

        # trop peu de voix réelle (bruit bref) : pas de dictée
        min_voice = float(self.cfg.section("detection_parole").get("voix_min_dictee_ms", 250))
        if info.get("voix_ms", 1e9) < min_voice:
            if jete and self._run_sound(jete, seg, info, sysmap, cmds, hwnd, exe):
                return                  # il allait être jeté : autant suivre la ressemblance
            log.info("Ignoré (bruit, %.0f ms de voix)", info["voix_ms"])
            self._rejete = True
            self._diag(seg, info, type="bruit", vosk=phrase)
            return

        # 2) Whisper
        text, meta = self.asr.transcribe(seg, hotwords=self.cfg.hotwords(), prompt=self._prompt(hwnd))
        is_punct = normalize_phrase(text) in self.text.punct_phrases   # « point » seul : jamais du bruit
        hallu = not text or (not is_punct and TextProcessor.is_hallucination(text, meta, info))
        why = "bruit"
        if not hallu and self._is_repeat(text, info):
            hallu, why = True, "répétition"
        if self.cfg.settings.get("journal_texte", True):
            log.info("Entendu (%.1f s audio, voix %.0f ms, p=%.2f, %.0f ms)%s : %s", meta["duree_audio"],
                     info.get("voix_ms", -1), info.get("proba_moy", -1), meta["temps"] * 1000,
                     f" [ignoré : {why}]" if hallu and text else "", text)
        self._diag(seg, info, type="whisper", texte=text, ignore=why if hallu else None, vosk=phrase,
                   vosk_confiance=conf, no_speech=meta.get("no_speech"), logprob=meta.get("logprob"), app=exe)
        if text and self._take_choice(text, final=not hallu):   # « numéro 2 » après les pastilles
            return
        if hallu:
            if why == "bruit" and jete and self._run_sound(jete, seg, info, sysmap, cmds, hwnd, exe):
                return
            self._rejete = True
            # même phrase redite (filtrée comme « répétition ») : c'est peut-être une commande mal comprise
            if why == "répétition" and self._offer_commands(text, hwnd, cmds, sysmap):
                return
            if text:
                self._show("ignore", f"{text}   (ignoré : {why})")
            return
        self.last_heard = text

        # 3) commande(s) reconnue(s) dans le texte de Whisper (après prononciations apprises)
        cands = set(sysmap) | set(cmds)
        vtext = self.text.apply_vocab(text)
        hook = self.voice_hooks.get(normalize_phrase(vtext)) or self.voice_hooks.get(normalize_phrase(text))
        if hook:
            log.info("Réponse à une fenêtre : %s", text)
            self._show("commande", text)
            hook()
            return
        # « Nestor, ajoute du pain à la liste des courses » : Nestor comprend la phrase entière
        reste = self._pour_nestor(text)
        if reste is not None:
            # vos commandes qui commencent par « Nestor » d'abord (« Nestor, historique de la
            # consommation » ouvre une page) ; sinon Nestor comprend lui-même la phrase.
            if normalize_phrase(vtext) in cands:
                log.info("Commande (Whisper) : %s", normalize_phrase(vtext))
                self._execute(normalize_phrase(vtext), sysmap, cmds)
                return
            var = self._chercher_variable(vtext, exe)
            if var:
                log.info("Commande variable (Whisper) : %s -> %s", var.modele.phrase, var.valeurs)
                self._diag(seg, info, type="commande_variable", texte=text, app=exe)
                self._run_list(var.action, var.libelle)
                return
            self._diag(seg, info, type="nestor", texte=text, app=exe)
            if reste:
                log.info("Pour Nestor : %s", reste)
                self.domotique(reste)
            else:                       # « Nestor. » seul : la phrase suivante est pour lui
                self._attendre_nestor("phrase", "Nestor vous écoute.")
            return
        n_words = len(normalize_phrase(text).split())
        # ponctuation dite seule (« point », « trois points », « guillemet »…)
        if normalize_phrase(vtext) in self.text.punct_phrases and normalize_phrase(vtext) not in cands:
            self._insert_punct(normalize_phrase(vtext), hwnd, exe)
            return
        # Windows Hello / contrôle de compte au premier plan : « Que dit que oui ? » = « cliquez oui »
        if not lists.parse_click(vtext) and self._security_window(hwnd, exe):
            ans = lists.parse_security_answer(vtext)
            if ans:
                log.info("Fenêtre de sécurité : « %s » compris comme « cliquer %s »", text, ans)
                self._diag(seg, info, type="cliquer", texte=text, app=exe)
                self.click_by_name(ans)
                return
        # vos commandes (phrase exacte) d'abord, puis les commandes à listes, puis l'approché
        if normalize_phrase(vtext) not in cands and n_words <= 8:
            # vos commandes variables : la phrase entière doit correspondre (« lumière à 37 % »)
            var = self._chercher_variable(vtext, exe)
            if var:
                log.info("Commande variable (Whisper) : %s -> %s", var.modele.phrase, var.valeurs)
                self._diag(seg, info, type="commande_variable", texte=text, app=exe)
                self._run_list(var.action, var.libelle)
                return
            steps = lists.parse_key(vtext)
            if steps:
                self._diag(seg, info, type="liste", texte=text, app=exe)
                self._run_list(steps, normalize_phrase(vtext))
                return
            clic = lists.parse_click(vtext)
            if clic:
                # vos commandes d'abord (« clic droit », « double clic »…), sinon l'élément de l'écran
                phrase = match_text(vtext, cands, fuzzy)
                if phrase:
                    log.info("Commande (Whisper) : %s", phrase)
                    self._execute(phrase, sysmap, cmds)
                else:
                    self._diag(seg, info, type="cliquer", texte=text, app=exe)
                    self.click_by_name(*clic)
                return
            target = lists.parse_open(vtext)
            if target:
                # « ouvre l'explorateur de commandes » est une commande, pas un programme à chercher
                phrase = match_text(vtext, cands, fuzzy)
                if phrase:
                    log.info("Commande (Whisper) : %s", phrase)
                    self._execute(phrase, sysmap, cmds)
                    return
                folder = lists.known_folder(target)
                if folder:
                    self._open_folder(target, folder)
                    return
                if self._open_program(target):
                    return
                if self._offer_commands(text, hwnd, cmds, sysmap):
                    return
        if n_words <= int(ccfg.get("mots_max", 6)):
            phrase = match_text(vtext, cands, fuzzy)
            if phrase:
                log.info("Commande (Whisper) : %s", phrase)
                self._execute(phrase, sysmap, cmds)
                return
        rest, trailing = split_commands(vtext, cands)
        if trailing and ccfg.get("commande_seule") and (rest.strip(" ,;:.!?…") or len(trailing) > 1):
            # « commande seule » : une commande n'est exécutée que dite seule, entre deux pauses
            log.info("Commande dite sans pause (%s) : tapée comme du texte", " | ".join(trailing))
            trailing = []
        if trailing and not rest.strip(" ,;:.!?…"):
            log.info("Commandes enchaînées (Whisper) : %s", " | ".join(trailing))
            for p in trailing:
                self._execute(p, sysmap, cmds)
                time.sleep(0.05)
            return
        if trailing:
            log.info("Texte puis commande(s) : %s", " | ".join(trailing))
            text = rest.rstrip(" ,;:")

        # 4) dictée. Avant : Vosk a hésité sur une commande et Whisper a entendu presque la même
        # chose (« Tapet 2 » / « tape deux ») : les deux sont d'accord, c'est la commande.
        if not trailing and self._accord_vosk(vosk_phrase, vosk_conf, vtext, text, sysmap, cmds, hwnd, exe):
            return
        # même phrase courte redite sans commande : on propose les commandes proches
        if not trailing and self._offer_commands(text, hwnd, cmds, sysmap):
            return
        app = self.cfg.app_settings(exe)
        code_mode = app.get("mode") == "code"
        tcfg = self.cfg.section("texte")
        smart = tcfg.get("point_final", "intelligent") == "intelligent" and not code_mode
        auto_punct = tcfg.get("ponctuation_auto", "toute")
        self._recent.append((time.time(), normalize_phrase(text)))
        self._recent = self._recent[-6:]
        # « ... » de Whisper = phrase coupée par une pause, pas des points de suspension voulus
        text = re.sub(r"^\s*(\.\.\.|…)\s*", "", text)
        if re.search(r"(\.\.\.|…)\s*$", text):
            text = re.sub(r"\s*(\.\.\.|…)\s*$", "", text) + ("." if smart else "")
        if not code_mode and auto_punct == "aucune":
            text = re.sub(r"\s*[.!?]+$", "", text)            # vous dictez votre ponctuation
        elif not code_mode and auto_punct == "sans_exclamation" and re.search(r"[^!?\s]\s*!\s*$", text):
            text = re.sub(r"\s*!\s*$", ".", text)               # « ! » ajouté par Whisper -> point
        auto_period = False
        if smart and text.endswith(".") and not text.endswith(".."):
            text, auto_period = text[:-1], True   # le point de Whisper est retenu
        prev, space_before = self._prev(hwnd)
        out = self.text.process(text, prev, code_mode=code_mode, space_before=space_before)
        out = self._with_trailing_space(out, hwnd)
        self._drop_typed_space(out, space_before)
        self.insert(out, hwnd, exe)
        self.last_inserted = out
        if out.strip():
            self.collecte.dictated(seg, text)
            self.last_dictation = (seg, text)
        self._show("texte", out.strip())
        if auto_period and out and out.rstrip(" ")[-1:] not in ".!?…:;,\n":
            fin = info.get("fin", time.time())
            silence = float(self.cfg.section("detection_parole").get("silence_fin_ms", 450)) / 1000
            self._pending = {"hwnd": hwnd, "fin_voix": fin - silence}
        if trailing:
            if self._pending:            # Whisper a entendu une fin de phrase avant la commande
                self._commit_pending()
            for p in trailing:
                time.sleep(0.05)
                self._execute(p, sysmap, cmds)
        self._notify()

    def _handle_short(self, seg, info: dict, sysmap: dict, cmds: dict, hwnd: int, exe: str) -> None:
        """Son plus bref que la durée minimale de dictée (avant : jeté sans trace). Un « pam »
        rapide ou chuchoté tombait là : on ne le compare qu'aux sons appris, avec un seuil plus
        strict, et on le note dans le journal pour compter ces ratés. Même chose pour un son repéré
        au volume seulement (`info["volume"]`), qui doit ressembler nettement : le VAD n'y a pas
        entendu de parole. En cas de doute sur un son court, Vosk départage."""
        self._rejete = not info.get("volume")
        scfg = self.cfg.section("sons_appris") if hasattr(self.cfg, "section") else {}
        if not scfg.get("sons_courts", True) or not self.sons.sounds:
            return
        seuil = self._seuil_volume() if info.get("volume") else float(scfg.get("seuil_court", 0.08))
        hit = self._match_sound(seg, seuil=seuil)
        last = self.sons.last
        if not hit and self.state == ACTIVE and not info.get("volume"):
            hit = self._son_probable(seuil)
            if hit:
                phrase, conf = self.vosk.recognize(seg)
                conf_min = float(self.cfg.section("commandes").get("confiance_min", 0.8))
                if phrase and conf >= conf_min and self._command_key(phrase) != self._command_key(hit["commande"]):
                    log.info("Vosk entend plutôt « %s » (confiance %.2f) : son non retenu", phrase, conf)
                    hit = None
        if last and last["distance"] <= 0.3:
            log.info("Son %s (voix %.0f ms) : « %s » à %.3f (rival « %s » à %.3f)%s",
                     "au volume" if info.get("volume") else "court", info.get("voix_ms", 0),
                     last["nom"], last["distance"], last.get("rival", ""), last["suivant"],
                     " : retenu" if hit else "")
        if not hit:
            return
        if self.state == ASLEEP:
            wake = {p for p, a in sysmap.items() if a == "reveil"}
            if normalize_phrase(hit["commande"]) in wake:
                self.set_state(ACTIVE)
            return
        if self.state == ACTIVE:
            self._rejete = False
            self._run_sound(hit, seg, info, sysmap, cmds, hwnd, exe)

    def _seuil_volume(self) -> float:
        scfg = self.cfg.section("sons_appris") if hasattr(self.cfg, "section") else {}
        return float(scfg.get("seuil_volume", 0.08))

    def _son_probable(self, seuil: float | None = None, cle: str = "doute") -> dict | None:
        """Le dernier son comparé, s'il ressemble surtout à un son appris sans que ce soit net
        (un autre mot n'est pas loin) : retenu seulement si Vosk n'entend pas d'autre commande.
        `cle` = "jete" : règle plus souple, pour un son qui serait sinon jeté comme bruit."""
        from .sons_appris import DIST_MIN
        scfg = self.cfg.section("sons_appris") if hasattr(self.cfg, "section") else {}
        last = self.sons.last
        if not scfg.get("actif", True) or not last:
            return None
        s_max, marge = {"doute": (0.12, 1.0), "jete": (0.1, 0.8)}[cle]
        if last["distance"] > min(seuil or 1.0, float(scfg.get("seuil_" + cle, s_max))) \
                or last["suivant"] < max(last["distance"], DIST_MIN) * float(scfg.get("marge_" + cle, marge)):
            return None
        return {**last, "doute": True}

    def _match_sound(self, seg, seuil: float | None = None, noter: bool = True) -> dict | None:
        scfg = self.cfg.section("sons_appris") if hasattr(self.cfg, "section") else {}
        if not scfg.get("actif", True) or not self.sons.sounds:
            return None
        t0 = time.perf_counter()
        try:
            hit = self.sons.match(seg, seuil=float(scfg.get("seuil", 0.15)) if seuil is None else seuil)
        except Exception:
            log.exception("Sons appris : comparaison impossible")
            return None
        last = self.sons.last
        if noter and last and not hit and last["distance"] <= float(scfg.get("seuil", 0.2)) * 1.5:
            log.info("Son « %s » proche mais pas retenu (distance %.3f, « %s » à %.3f)",
                     last["nom"], last["distance"], last.get("rival", ""), last["suivant"])
            if scfg.get("garder_hesitations", True) and last["distance"] <= float(scfg.get("seuil", 0.2)):
                self.sons.save_hesitation(seg, last)
        if hit:
            hit["ms"] = (time.perf_counter() - t0) * 1000
        return hit

    def _learn_from_vosk(self, phrase: str, conf: float, seg, info: dict) -> None:
        """« pam » sûr pour Vosk, mais pas reconnu comme son appris : ce pam de tous les jours
        devient une prise de « pam » (voix fatiguée, basse…). Les sons apprennent en route."""
        from .sons_appris import canon
        scfg = self.cfg.section("sons_appris") if hasattr(self.cfg, "section") else {}
        if not scfg.get("apprendre_en_route", True) or conf < float(scfg.get("confiance_vosk", 0.95)):
            return
        if len(seg) / 16000 > self.sons.max_s or info.get("voix_ms", 1000) < 100:
            return
        s = next((s for s in self.sons.sounds if canon(s["nom"]) == canon(phrase)), None)
        if s is None:
            return
        try:
            self.sons.add_take(s["nom"], seg, auto=True)
        except Exception:
            log.exception("Prise apprise en route")

    def _command_key(self, phrase: str) -> str:
        """Même clé pour deux phrases qui font la même chose (alias, « glorbix » = « tape entrée »)."""
        from .sons_appris import canon
        p = normalize_phrase(phrase)
        sysmap = self.cfg.system_phrases()
        cmds = self.cfg.commands_for(None)
        for _ in range(5):                       # alias : {"commande": "glorbix"}
            spec = cmds.get(p)
            if isinstance(spec, dict) and set(spec) == {"commande"}:
                p = normalize_phrase(str(spec["commande"]))
            else:
                break
        if p in sysmap:
            return "systeme:" + sysmap[p]
        spec = cmds.get(p) or self._list_phrases.get(p) or lists.parse_key(p)
        if spec:
            steps = spec if isinstance(spec, list) else [spec]
            return repr([{str(k): str(v).lower().replace(" ", "") for k, v in st.items()}
                         if isinstance(st, dict) else str(st) for st in steps])
        return canon(p)

    def _run_sound(self, hit: dict, seg, info: dict, sysmap: dict, cmds: dict, hwnd: int, exe: str) -> bool:
        """Lance la commande d'un son appris. False si cette commande n'existe pas (ici)."""
        p = normalize_phrase(hit["commande"])
        log.info("Son appris%s « %s » (distance %.3f, « %s » à %.3f, %.0f ms) -> %s",
                 " de justesse" if hit.get("doute") else "", hit["nom"], hit["distance"], hit.get("rival", ""),
                 hit["suivant"], hit.get("ms", 0), p)
        self._diag(seg, info, type="son", son=hit["nom"], commande=p, distance=hit["distance"], app=exe)
        if p in sysmap or p in cmds:
            self._execute(p, sysmap, cmds)
            return True
        if self.text is not None and p in self.text.punct_phrases:
            self._show("commande", p)
            self._insert_punct(p, hwnd, exe)
            return True
        steps = self._list_phrases.get(p) or lists.parse_key(p)
        if steps:
            self._run_list(steps, p)
            return True
        log.warning("Son « %s » : commande « %s » introuvable", hit["nom"], hit["commande"])
        return False

    def _diag(self, seg, info: dict, **fields) -> None:
        """Enregistrement optionnel (menu → diagnostic) : audio + ce que Vocea en a fait."""
        if not (self.cfg.settings.get("diagnostic") or {}).get("audio"):
            return
        try:
            import json
            import wave
            from datetime import datetime

            import numpy as np

            from .config import ROOT
            now = datetime.now()
            folder = ROOT / "data" / "diagnostic" / now.strftime("%Y%m%d")
            folder.mkdir(parents=True, exist_ok=True)
            name = now.strftime("%H%M%S_%f")[:-3] + ".wav"
            with wave.open(str(folder / name), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(16000)
                w.writeframes((np.clip(seg, -1, 1) * 32767).astype(np.int16).tobytes())
            rec = {"fichier": name, "crete": round(float(np.max(np.abs(seg))), 3),
                   "rms": round(float(np.sqrt(np.mean(seg ** 2))), 4),
                   "voix_ms": info.get("voix_ms"), "proba_moy": info.get("proba_moy"), **fields}
            with open(folder / "index.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
        except Exception:
            log.exception("Enregistrement de diagnostic")

    def _is_repeat(self, text: str, info: dict) -> bool:
        """Whisper recopie parfois la phrase précédente (donnée en contexte) sur un son faible."""
        norm = normalize_phrase(text)
        if self.text is not None and norm in self.text.punct_phrases:
            return False          # « point », « virgule »… se répètent légitimement
        now = time.time()
        recent = any(n == norm and now - t < 90 for t, n in self._recent)
        in_context = len(norm) > 8 and norm in normalize_phrase(self.ctx_history[-300:])
        weak = info.get("proba_moy", 1.0) < 0.75 or info.get("voix_ms", 1e9) < 700
        return (recent or in_context) and weak

    def _execute(self, phrase: str, sysmap: dict, cmds: dict) -> None:
        self._clear_choice()                  # une autre commande : les pastilles disparaissent
        self._miss = None                     # « efface ça » puis la même phrase : une correction, pas une erreur
        self._close_cmd_choice()              # commande bien comprise : la fenêtre des choix ne sert plus
        self.last_heard = phrase
        self._show("commande", phrase)
        if phrase in sysmap:
            if sysmap[phrase] not in ("effacer", "mal_compris"):
                self.collecte.other()
            self.system_action(sysmap[phrase])
        else:
            self.collecte.other()
            if self._undo_with_period(cmds[phrase]):
                log.info("Annuler : le point ajouté après la pause est annulé avec la phrase")
                winapi.press_combo("ctrl+z")
            self._separate_period = 0.0
            try:
                inserted = self.runner.run(cmds[phrase])
            except MacroError as ex:
                log.warning("Macro « %s » non jouée : %s", phrase, ex)
                self._beep(300, 250)
                inserted = ""
            self.last_inserted = inserted
            if not inserted:
                self._context_after_command(cmds[phrase])
        self._notify()

    def _undo_with_period(self, spec) -> bool:
        """Commande « annuler » (Ctrl+Z seul) juste après un point ajouté à part après la pause ?"""
        if not getattr(self, "_separate_period", 0.0) or time.time() - self._separate_period > 60:
            return False
        from .actions import normalize_steps
        try:
            steps = normalize_steps(spec)
        except ValueError:
            return False
        return (len(steps) == 1 and steps[0][0] in ("touches", "keys", "touche")
                and str(steps[0][1]).replace(" ", "").lower() == "ctrl+z")

    def _context_after_command(self, spec) -> None:
        """Après un raccourci clavier, le curseur est généralement toujours après le texte :
        on garde le contexte (pour l'espace et la majuscule). Après un clic ou une macro,
        sa position est inconnue : on l'oublie."""
        from .actions import normalize_steps
        try:
            steps = normalize_steps(spec)
        except ValueError:
            steps = []
        if not steps or any(k not in ("touches", "keys", "touche", "attendre") for k, _ in steps):
            self.reset_context()
            return
        self._pending = None
        keys = " ".join(str(v) for k, v in steps if k != "attendre").lower()
        if re.search(r"(^|[\s+])(enter|entrée|entree|return)(\*\d+)?($|\s)", keys):
            self.ctx_history += "\n"       # nouvelle ligne : majuscule, pas d'espace
        elif re.search(r"(^|[\s+])tab(\*\d+)?($|\s)", keys):
            self.ctx_history += "\t"

    def run_command_phrase(self, phrase: str, depth: int = 0) -> str:
        p = normalize_phrase(phrase)
        sysmap = self.cfg.system_phrases()
        if p in sysmap:
            self.system_action(sysmap[p])
            return ""
        cmds = self.cfg.commands_for(winapi.window_exe(winapi.foreground_window()))
        if p in cmds:
            return self.runner.run(cmds[p], depth)
        log.warning("Commande appelée introuvable : %s", phrase)
        return ""

    def system_action(self, name: str) -> None:
        name = name.lower()
        if name in ("reveil", "actif"):
            self.set_state(ACTIVE)
        elif name == "repos":
            self.set_state(ASLEEP)
        elif name == "effacer":
            n = len(self.last_inserted)
            if n and winapi.foreground_window() == self.ctx_hwnd:
                winapi.press_combo(f"backspace*{n}")
                self.ctx_history = self.ctx_history[:-n] if len(self.ctx_history) >= n else ""
                self.collecte.erase()
            else:
                self.collecte.other()
            self.last_inserted = ""
        elif name == "enregistrer_macro":
            self.recorder.start()
            self._beep(660, 80)
        elif name == "fin_macro":
            self.recorder.stop()
            self._beep(660, 80)
        elif name == "rejouer_macro":
            play_macro("derniere.json")
        elif name == "recharger":
            self.cfg.reload()
            self._apply_config()
        elif name == "micro":
            self.toggle_mute()
        elif name in ("agrandir", "reduire", "fenetre_suivante", "fenetre_precedente", "bureau",
                      "fermer_fenetre", "quitter_application"):
            self.window_action(name)
        elif name in ("arreter_pc", "redemarrer_pc"):
            # action lourde : on demande une confirmation vocale dans les 10 s
            self._confirm = {"action": name, "jusqua": time.time() + 10}
            what = "Éteindre" if name == "arreter_pc" else "Redémarrer"
            log.info("%s l'ordinateur : en attente de confirmation", what)
            self._sound("macro")
            self._show("etat", f"{what} l'ordinateur ? Dites « je confirme » (10 s)")
            try:
                from . import confirm_ui
                confirm_ui.open_confirm(self, name, 10)
            except Exception:
                log.exception("Fenêtre de confirmation impossible")
        elif name == "confirmer":
            c, self._confirm = getattr(self, "_confirm", None), None
            self._close_confirm()
            if not c or time.time() > c["jusqua"]:
                log.info("« je confirme » sans demande en attente : ignoré")
                return
            if c["action"] == "domotique":          # question de Nestor (« Éteindre la 3D ? »)
                self.domotique(c["texte"], confirme=True)
                return
            self.power_action(c["action"])
        elif name == "annuler_arret":
            self._confirm = None
            self._close_confirm()
            self.power_action("annuler")
        elif name in self.ui_hooks:
            self.ui_hooks[name]()
        else:
            log.warning("Action système inconnue : %s", name)

    def _close_confirm(self) -> None:
        try:
            from . import confirm_ui
            if confirm_ui._win is not None:
                confirm_ui.close_confirm()
        except Exception:
            pass

    def click_by_name(self, target: str, button: str = "left", double: bool = False) -> bool:
        """« cliquer valider » : clique sur l'élément de la fenêtre active qui porte ce nom."""
        from . import ecran
        hwnd = winapi.foreground_window()
        self.last_heard = f"cliquer {target}"
        exe = winapi.window_exe(hwnd)
        consent = (self._security_window(hwnd, exe) and exe != "credentialuibroker.exe"
                   and target in ("oui", "ok", "continuer"))      # « oui » au contrôle de compte
        before = set(winapi.main_windows()) if consent else set()
        try:
            ok, msg = ecran.find_and_click(hwnd, target, button, double, choose=self._offer_choice)
        except Exception:
            log.exception("Cliquer « %s »", target)
            ok, msg = False, f"« {target} » : lecture de la fenêtre impossible"
        if ok and consent:
            # « oui » au contrôle de compte : le programme autorisé (installateur…) s'ouvre souvent
            # derrière ; on attend sa fenêtre et on la met au premier plan.
            def au_premier_plan():
                try:
                    h = lists.front_new_window(before, 0, timeout=20.0, force=True)
                    log.info("Après le contrôle de compte : %s", f"« {winapi.window_title(h)} » au premier plan"
                             if h else "aucune nouvelle fenêtre")
                except Exception:
                    log.exception("Premier plan après le contrôle de compte")
            threading.Thread(target=au_premier_plan, name="premier-plan", daemon=True).start()
        if ok:
            self._show("commande", ("double clic : " if double else "clic droit : " if button == "right"
                                    else "clic : ") + msg)
        else:
            self._sound("erreur")
            self._show("ignore", msg)
        self.reset_context()          # le curseur de saisie a pu changer de place
        self._notify()
        return ok

    @staticmethod
    def _security_window(hwnd: int, exe: str) -> bool:
        from . import ecran
        try:
            return exe in ("credentialuibroker.exe", "consent.exe") or (
                not exe and bool(hwnd) and ecran._class_name(hwnd) == ecran.SECURITY_DIALOG_CLASS)
        except Exception:
            return False

    CHOICE_DELAY_S = 30

    def _offer_choice(self, elements, button: str, double: bool) -> None:
        """Plusieurs éléments de même nom : pastilles numérotées, puis « numéro 2 »."""
        from . import numeros
        self._choice = {"elements": list(elements), "button": button, "double": double,
                        "jusqua": time.time() + self.CHOICE_DELAY_S}
        try:
            numeros.show(elements)
        except Exception:
            log.exception("Pastilles numérotées")

    # -- accord Vosk + Whisper ---------------------------------------------
    def _accord_vosk(self, phrase: str, conf: float, vtext: str, text: str, sysmap: dict, cmds: dict,
                     hwnd: int, exe: str) -> bool:
        """Vosk (qui ne connaît que les commandes) a proposé une commande complète sans en être
        sûr, Whisper n'a pas trouvé de commande mais a écrit une phrase courte qui lui ressemble
        (à l'écrit ou à l'oreille) : on exécute la commande de Vosk au lieu de taper le texte.
        Mesuré sur le journal : « Tapet 2 » / « tape deux », « Tapez contre l'alpha » / « tape
        contrôle alpha », « Tapez sur Prétend » / « tape suppression »."""
        ccfg = self.cfg.section("commandes")
        if not phrase or not ccfg.get("accord_vosk_whisper", True):
            return False
        if conf < float(ccfg.get("accord_confiance_min", 0.5)):
            return False
        norm = normalize_phrase(vtext)
        if not norm or len(norm.split()) > int(ccfg.get("mots_max", 6)):
            return False
        if phrase in sysmap and sysmap[phrase] in self._CHOICE_EXCLUDED:
            return False                       # jamais « éteins l'ordinateur » sur un doute
        from rapidfuzz import fuzz
        from .commands import phonetic

        def sounds(a: str) -> str:
            return phonetic(a).replace(" ", "")
        score = max(fuzz.ratio(norm, phrase), fuzz.ratio(sounds(norm), sounds(phrase)))
        if score < float(ccfg.get("accord_score_min", 60)):
            return False
        steps = None
        if phrase not in sysmap and phrase not in cmds:
            steps = self._list_phrases.get(phrase) or lists.parse_key(phrase)
        clic = None
        if not steps and phrase not in sysmap and phrase not in cmds                 and normalize_phrase(phrase) in self._click_phrases:
            clic = lists.parse_click(phrase)
        if not (steps or clic or phrase in sysmap or phrase in cmds):
            return False                       # morceau de phrase : pas une commande complète
        log.info("Accord Vosk %.2f + Whisper « %s » (%.0f) : commande %s", conf, text, score, phrase)
        if steps:
            self._run_list(steps, phrase)
        elif clic:
            self._show("commande", phrase)
            self.click_by_name(*clic)
        else:
            self._execute(phrase, sysmap, cmds)
        return True

    # -- « Vouliez-vous dire ? » : la même erreur redite --------------------
    _CHOICE_EXCLUDED = {"arreter_pc", "redemarrer_pc", "quitter_application", "confirmer", "annuler_arret",
                        "effacer", "mal_compris"}

    def _offer_commands(self, text: str, hwnd: int, cmds: dict, sysmap: dict) -> bool:
        """Whisper donne la même phrase courte deux fois de suite, sans commande : il se trompe
        sans doute de la même façon. Au lieu de la retaper, on propose les 3 commandes les plus
        proches (fenêtre, « numéro 1 »…), plus « écrire le texte »."""
        from rapidfuzz import fuzz
        ccfg = self.cfg.section("commandes") if hasattr(self.cfg, "section") else {}
        if not ccfg.get("proposer_si_repete", True) or self.text is None:
            return False
        norm = normalize_phrase(self.text.apply_vocab(text))
        if not norm or len(norm.split()) > int(ccfg.get("mots_max", 6)):
            return False
        now, prev = time.time(), self._miss
        self._miss = (now, norm)
        # fenêtre déjà ouverte : la commande redite autrement donne de nouveaux choix
        redite = bool(self._cmd_choice) and now <= self._cmd_choice["jusqua"]
        if not redite and (not prev or now - prev[0] > 30 or fuzz.ratio(prev[1], norm) < 75):
            return False
        options = self._closest_options(norm, cmds, sysmap)
        if not options:
            if redite:
                self._close_cmd_choice()
            return False
        self._miss = None
        options.append({"label": f"écrire « {text.strip()} »", "texte": text})
        log.info("%s (« %s ») : choix proposés %s", "Commande redite" if redite else "Même phrase redite",
                 text, [o["label"] for o in options])
        self._cmd_choice = {"options": options, "hwnd": hwnd, "jusqua": now + 30, "entendu": text}
        try:
            from . import choix_ui
            choix_ui.show(self, text, options)
        except Exception:
            log.exception("Fenêtre des choix")
        self._show("commande", "Vouliez-vous dire ? " + " / ".join(
            f"{i} : {o['label']}" for i, o in enumerate(options, 1)))
        return True

    def _closest_options(self, norm: str, cmds: dict, sysmap: dict, k: int = 3) -> list[dict]:
        """Les k commandes (ou programmes pour « ouvrir … ») les plus proches, à l'écrit comme
        à l'oreille (forme phonétique) ; phrase entière, pas un morceau."""
        from rapidfuzz import fuzz
        from .commands import phonetic

        def sounds(a: str) -> str:
            return phonetic(a).replace(" ", "")

        def score(a: str, b: str) -> float:
            return max(fuzz.ratio(a, b), fuzz.ratio(sounds(a), sounds(b)))
        scored = []
        # « OpenCLUD » : « open » collé au nom du programme
        target = lists.parse_open(norm) or lists.parse_open_colle(norm)
        if target and self.apps.entries:
            names = {e["nom"] for e in self.apps.entries if e.get("nom")}
            for name in names:
                sc = score(target, normalize_phrase(name))
                if sc >= 55:
                    scored.append((sc, {"label": f"ouvrir {name}", "ouvrir": name}))
        # « tape un trait » doublonne « tape trait » : on garde la forme courte
        lst = {p for p in self._list_phrases if " un " not in f" {p} "}
        choices = set(cmds) | {p for p, a in sysmap.items() if a not in self._CHOICE_EXCLUDED} | lst
        if target:                       # « ouvrir … » : les programmes et les commandes « ouvrir … »
            choices = {c for c in choices if lists.parse_open(c)}
        seen = set()
        for phrase in sorted(choices, key=lambda c: -score(norm, normalize_phrase(c))):
            sc = score(norm, normalize_phrase(phrase))
            if sc < 55 or len(seen) >= 2 * k:
                break
            try:
                key = self._command_key(phrase)
            except Exception:
                key = phrase
            if key in seen:
                continue
            seen.add(key)
            scored.append((sc, {"label": phrase, "commande": phrase}))
        scored.sort(key=lambda x: -x[0])
        return [o for _, o in scored[:k]]

    def pick_command_choice(self, n: int) -> bool:
        """Choix n (1, 2…) dans la fenêtre « Vouliez-vous dire ? » ; 0 = annuler."""
        with self._lock:
            c = self._cmd_choice
            if not c:
                return False
            if n == 0 or time.time() > c["jusqua"]:
                self._close_cmd_choice()
                self._show("ignore", "Choix annulé")
                return True
            if n > len(c["options"]):
                self._sound("erreur")
                self._show("ignore", f"Pas de numéro {n} : de 1 à {len(c['options'])}")
                return True
            opt = c["options"][n - 1]
            self._close_cmd_choice()
            log.info("Vouliez-vous dire : numéro %d -> %s", n, opt["label"])
            hwnd = c["hwnd"]
            if hwnd and winapi.foreground_window() != hwnd:
                winapi.activate(hwnd)
            exe = winapi.window_exe(hwnd)
            if "texte" in opt:
                prev, space_before = self._prev(hwnd)
                out = self.text.process(opt["texte"], prev, space_before=space_before)
                self.insert(out, hwnd, exe)
            elif "ouvrir" in opt:
                self._open_program(normalize_phrase(opt["ouvrir"]))
            else:
                p = opt["commande"]
                sysmap = self.cfg.system_phrases()
                cmds = self.cfg.commands_for(exe)
                if p in sysmap or p in cmds:
                    self._execute(p, sysmap, cmds)
                else:
                    steps = self._list_phrases.get(p) or lists.parse_key(p)
                    if steps:
                        self._run_list(steps, p)
            self._notify()
            return True

    def _close_cmd_choice(self) -> None:
        if self._cmd_choice:
            self._cmd_choice = None
            try:
                from . import choix_ui
                choix_ui.close()
            except Exception:
                log.exception("Fenêtre des choix")

    def _clear_choice(self) -> None:
        if getattr(self, "_choice", None):
            self._choice = None
            try:
                from . import numeros
                numeros.hide()
            except Exception:
                log.exception("Pastilles numérotées")

    def _take_choice(self, text: str, final: bool) -> bool:
        """Si des pastilles attendent un numéro : « numéro 2 » clique le 2e élément, « annuler »
        les retire. `final` : rien d'autre ne sera essayé (on retire alors les pastilles)."""
        cc = self._cmd_choice
        if cc:
            if time.time() > cc["jusqua"]:
                self._close_cmd_choice()
            else:
                n = lists.parse_choice(text)
                if n is not None:
                    return self.pick_command_choice(n)
        c = getattr(self, "_choice", None)
        if not c:
            return False
        if time.time() > c["jusqua"]:
            self._clear_choice()
            return False
        n = lists.parse_choice(text)
        if n is None:
            if final:
                self._clear_choice()          # vous êtes passé à autre chose
            return False
        if n == 0:
            self._clear_choice()
            self._show("ignore", "Choix annulé")
            return True
        if n > len(c["elements"]):
            self._sound("erreur")
            self._show("ignore", f"Pas de numéro {n} : de 1 à {len(c['elements'])}")
            return True
        el = c["elements"][n - 1]
        self._clear_choice()
        from . import ecran
        log.info("Cliquer : numéro %d -> %s « %s »", n, el.kind, el.name)
        try:
            ecran.press(el, c["button"], c["double"])
            self._show("commande", f"clic : {el.kind} « {el.name} » (numéro {n})")
        except Exception:
            log.exception("Cliquer numéro %d", n)
            self._sound("erreur")
        self.reset_context()
        self._notify()
        return True

    def type_secret(self, name: str, after=None) -> None:
        """Tape un secret du coffre de Windows, après Windows Hello. Le secret n'est jamais
        écrit dans le journal, la vignette, le presse-papiers ni l'historique de contexte.
        Windows Hello attend dans un fil à part : Vocea reste à l'écoute pendant ce temps
        (« cliquer OK », « cliquer annuler »). `after` : étapes à exécuter une fois le secret tapé."""
        from . import coffre
        hwnd = winapi.foreground_window()          # la fenêtre où vous étiez en disant la commande
        if self.recorder.active:
            log.warning("Secret « %s » non tapé : une macro est en cours d'enregistrement", name)
            self._sound("erreur")
            self._show("ignore", "Secret non tapé : terminez d'abord la macro (« fin de macro »)")
            return
        if not coffre.exists(name):
            log.warning("Secret « %s » absent du coffre de Windows", name)
            self._sound("erreur")
            self._show("ignore", f"Secret « {name} » introuvable : enregistrez-le dans l'éditeur des commandes")
            return
        self._show("etat", f"Windows Hello : regardez la caméra pour taper « {name} »")

        def suite():
            try:
                ok, why = coffre.verify(f"Vocea : taper le secret « {name} »")
                if not ok:
                    log.info("Secret « %s » non tapé : Windows Hello %s", name, why)
                    self._sound("erreur")
                    self._show("ignore", f"Secret non tapé ({why})")
                    return
                value = coffre.read(name) or ""
                try:
                    if hwnd:
                        winapi.activate(hwnd)
                        time.sleep(0.15)
                    winapi.type_unicode(value)       # frappe directe : jamais par le presse-papiers
                finally:
                    value = ""
                self.reset_context()                 # rien du secret ne reste dans le contexte
                log.info("Secret « %s » tapé", name)
                self._show("commande", f"Secret « {name} » tapé")
                if after:
                    self.runner.run(after)
                    self.reset_context()
            except Exception:
                log.exception("Secret « %s »", name)
                self._sound("erreur")
            finally:
                self._notify()

        threading.Thread(target=suite, name="secret", daemon=True).start()

    def power_action(self, name: str) -> None:
        """Arrêt / redémarrage de Windows (délai de 10 s, annulable par « annule l'arrêt »)."""
        import subprocess
        args = {"arreter_pc": ["shutdown", "/s", "/t", "10"], "redemarrer_pc": ["shutdown", "/r", "/t", "10"],
                "annuler": ["shutdown", "/a"]}[name]
        msg = {"arreter_pc": "Arrêt de l'ordinateur dans 10 s — « annule l'arrêt » pour annuler",
               "redemarrer_pc": "Redémarrage dans 10 s — « annule l'arrêt » pour annuler",
               "annuler": "Arrêt annulé"}[name]
        log.info("%s : %s", msg, " ".join(args))
        self._show("etat", msg)
        self._sound("erreur" if name != "annuler" else "actif")
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            subprocess.run(args, creationflags=flags, timeout=10, capture_output=True)
        except Exception:
            log.exception("Commande %s", args)

    def window_action(self, name: str) -> None:
        """Agrandir / réduire la fenêtre active, passer à la suivante, afficher le bureau."""
        hwnd = winapi.foreground_window()
        if name == "agrandir" and hwnd:
            winapi.show_window(hwnd, 9 if winapi.is_maximized(hwnd) else 3)   # SW_RESTORE / SW_MAXIMIZE
        elif name == "reduire" and hwnd:
            winapi.show_window(hwnd, 6)                                        # SW_MINIMIZE
        elif name == "fenetre_suivante":
            winapi.press_combo("alt+esc")
        elif name == "fenetre_precedente":
            winapi.press_combo("alt+shift+esc")
        elif name == "bureau":
            winapi.press_combo("win+d")
        elif name == "fermer_fenetre" and hwnd:
            winapi.close_window(hwnd)
        elif name == "quitter_application" and hwnd:
            exe = winapi.window_exe(hwnd)
            if exe in ("explorer.exe", "pythonw.exe", "python.exe"):   # jamais le bureau ni Vocea lui-même
                log.info("« Quitter l'application » ignoré pour %s", exe)
            else:
                n = winapi.close_application(hwnd)
                log.info("Quitter %s : %d fenêtre(s) fermée(s)", exe, n)
        self.reset_context()

    def start_learning(self, callback, transcribe: bool = True) -> None:
        """Les prochaines prises de parole sont envoyées à `callback(audio, texte)`
        (texte vide si `transcribe` est faux : apprentissage d'un son)."""
        self._learn_transcribe = transcribe
        self._learn_cb = callback
        if self.muted:
            self.set_muted(False)

    def stop_learning(self) -> None:
        self._learn_cb = None

    def shutdown(self) -> None:
        self.collecte.flush()
        if self.audio:
            self.audio.shutdown()
