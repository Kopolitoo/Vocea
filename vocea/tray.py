"""Icône dans la zone de notification (à droite de la barre des tâches).

Clic gauche : couper / rétablir le micro. Clic droit : menu.
"""
from __future__ import annotations

import logging
import os
import threading

import pystray
from PIL import Image, ImageDraw

from .config import (COMMANDS_FILE, CONFIG_DIR, LOGS_DIR, PERSONAL_HEADER, PERSONAL_SETTINGS_FILE,
                     SETTINGS_FILE, VOCAB_FILE, set_setting)
from .engine import ACTIVE, ASLEEP, ERROR, LOADING, Engine
from . import collecte, collecte_ui, overlay, sons_ui, ui
from .editor import open_editor
from .learn_ui import open_learn_dialog
from .reading_ui import latest_session, open_reading, run_analysis

log = logging.getLogger(__name__)

COLORS = {ACTIVE: (46, 160, 80), ASLEEP: (225, 150, 40), LOADING: (60, 120, 220), ERROR: (200, 40, 40)}


_LOGO_CACHE: dict = {}


def _logo(size: int) -> Image.Image | None:
    """Micro arc-en-ciel (graphisme/logo_micro.png) à la taille voulue."""
    if size not in _LOGO_CACHE:
        from .config import ROOT
        p = ROOT / "graphisme" / "logo_micro.png"
        try:
            _LOGO_CACHE[size] = Image.open(p).convert("RGBA").resize((size, size), Image.LANCZOS)
        except Exception:
            _LOGO_CACHE[size] = None
    return _LOGO_CACHE[size]


def make_icon(state: str, muted: bool) -> Image.Image:
    """Icône : le logo Vocea + une pastille d'état (vert au travail, orange au repos, bleu
    chargement, rouge erreur) ; micro coupé : logo en gris barré."""
    from PIL import ImageEnhance, ImageOps
    s = 64
    logo = _logo(s)
    if logo is None:                         # repli si le logo est introuvable
        img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
        ImageDraw.Draw(img).ellipse((2, 2, s - 2, s - 2), fill=COLORS.get(state, (120, 120, 120)))
    else:
        img = logo.copy()
    if muted:
        gray = ImageOps.grayscale(img.convert("RGB")).convert("RGBA")
        gray.putalpha(img.getchannel("A").point(lambda a: a * 0.75))
        img = gray
    elif state == ASLEEP:
        img = ImageEnhance.Brightness(img).enhance(0.55)
    d = ImageDraw.Draw(img)
    w = (255, 255, 255, 255)
    if muted:
        d.line((8, 8, 56, 56), fill=(235, 40, 40, 255), width=8)
        return img
    color = COLORS.get(state, (120, 120, 120))
    d.ellipse((38, 38, 63, 63), fill=w)                      # pastille d'état
    d.ellipse((41, 41, 60, 60), fill=color + (255,))
    if state == ASLEEP:
        d.text((47, 42), "z", fill=w)
    return img


def _diag_dir():
    from .config import ROOT
    d = ROOT / "data" / "diagnostic"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _open(path) -> None:
    try:
        os.startfile(str(path))
    except Exception:
        log.exception("Ouverture impossible : %s", path)


def _open_personal() -> None:
    if not PERSONAL_SETTINGS_FILE.exists():
        PERSONAL_SETTINGS_FILE.write_text(PERSONAL_HEADER, encoding="utf-8")
    _open(PERSONAL_SETTINGS_FILE)


def _stats_label() -> str:
    try:
        return collecte.stats_text()
    except Exception:
        return "Enregistrements : inconnu"


def _open_collecte() -> None:
    collecte.COLLECTE_DIR.mkdir(parents=True, exist_ok=True)
    _open(collecte.COLLECTE_DIR)


class Tray:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self.icon = pystray.Icon("vocea", make_icon(engine.state, engine.muted), "Vocea", menu=self._menu())
        engine.add_listener(self._refresh)
        engine.ui_hooks["apprendre"] = lambda: open_learn_dialog(engine)
        engine.ui_hooks["editeur_commandes"] = lambda: open_editor(engine, "commandes")
        engine.ui_hooks["editeur_vocabulaire"] = lambda: open_editor(engine, "vocabulaire")
        engine.ui_hooks["aide_memoire"] = lambda: open_editor(engine, "aide")
        engine.ui_hooks["mal_compris"] = lambda: collecte_ui.open_correction(engine)
        engine.ui_hooks["enregistrer_phrases"] = lambda: collecte_ui.open_recorder(engine)
        engine.ui_hooks["apprendre_son"] = lambda: sons_ui.open_sounds(engine)
        overlay.attach(engine)

    def _menu(self) -> pystray.Menu:
        e = self.engine
        M = pystray.MenuItem
        return pystray.Menu(
            M(lambda i: "Rétablir le micro" if e.muted else "Couper le micro",
              lambda: e.toggle_mute(), default=True),
            pystray.Menu.SEPARATOR,
            M("Au travail (écoute active)", lambda: e.set_state(ACTIVE),
              checked=lambda i: e.state == ACTIVE, radio=True, enabled=lambda i: e.state in (ACTIVE, ASLEEP)),
            M("Au repos", lambda: e.set_state(ASLEEP),
              checked=lambda i: e.state == ASLEEP, radio=True, enabled=lambda i: e.state in (ACTIVE, ASLEEP)),
            pystray.Menu.SEPARATOR,
            M("Apprendre une prononciation…", lambda: open_learn_dialog(e),
              enabled=lambda i: e.state in (ACTIVE, ASLEEP)),
            M("Lecture guidée (test de reconnaissance)…", lambda: open_reading(e),
              enabled=lambda i: e.state in (ACTIVE, ASLEEP)),
            M("Votre voix (pour mieux la reconnaître)", pystray.Menu(
                M("Corriger la dernière phrase (« mal compris »)…", lambda: collecte_ui.open_correction(e),
                  enabled=lambda i: e.last_dictation is not None),
                M("Enregistrer des phrases…", lambda: collecte_ui.open_recorder(e),
                  enabled=lambda i: e.state in (ACTIVE, ASLEEP)),
                M("Apprendre un son (mot court, bip, claquement)…", lambda: sons_ui.open_sounds(e),
                  enabled=lambda i: e.state in (ACTIVE, ASLEEP)),
                M(lambda i: _stats_label(), None, enabled=False),
                M("Ouvrir le dossier des enregistrements", lambda: _open_collecte()),
            )),
            M("Analyser la dernière lecture", self._analyse_last),
            M("Réglages rapides", self._quick_settings()),
            M("Commandes et vocabulaire…", lambda: open_editor(e, "commandes")),
            M("Aide-mémoire des commandes…", lambda: open_editor(e, "aide")),
            M("Modifier mes réglages (fichier)", lambda: _open_personal()),
            M("Voir tous les réglages expliqués (référence)", lambda: _open(SETTINGS_FILE)),
            M("Importer depuis Dragon…", pystray.Menu(
                M("Vocabulaire (.txt)…", lambda: self._import("vocab")),
                M("Commandes (.xml)…", lambda: self._import("commandes")),
            )),
            M("Ouvrir le dossier de configuration", lambda: _open(CONFIG_DIR)),
            M("Ouvrir le journal", lambda: _open(LOGS_DIR / "vocea.log")),
            pystray.Menu.SEPARATOR,
            M("Quitter", self._quit),
        )

    def _toggle_overlay(self) -> None:
        e = self.engine
        on = not bool((e.cfg.settings.get("vignette") or {}).get("afficher", True))
        overlay.set_value(e, "afficher", on)
        if on:
            e._show("etat", "Vignette affichée — déplacez-la à la souris")
        else:
            overlay.hide_now()

    def _analyse_last(self) -> None:
        s = latest_session()
        if s is None:
            log.info("Aucune lecture guidée à analyser")
            return
        report = s / "rapport.html"
        if report.exists():
            _open(report)
        else:
            run_analysis(s)

    def _quick_settings(self) -> pystray.Menu:
        e = self.engine
        M = pystray.MenuItem

        def current(key, default):
            return e.cfg.section("texte").get(key, default)

        def setter(key, value):
            def apply():
                try:
                    set_setting("texte", key, value)
                    e.cfg.reload()
                    log.info("Réglage %s = %s", key, value)
                except Exception:
                    log.exception("Modification du réglage %s", key)
            return apply

        def radio(label, key, value, default):
            return M(label, setter(key, value), radio=True,
                     checked=lambda i, k=key, v=value, d=default: str(current(k, d)) == str(v))

        pauses = [(800, "Courte (0,8 s)"), (1200, "Normale (1,2 s)"), (1600, "Longue (1,6 s)"),
                  (2200, "Très longue (2,2 s)"), (3000, "Maximale (3 s)")]
        def apply_setting(section, key, value):
            try:
                set_setting(section, key, value)
                e.cfg.reload()
                if e.audio is not None:
                    e._apply_config()          # la détection de parole prend la nouvelle pause tout de suite
                log.info("Réglage %s.%s = %s", section, key, value)
            except Exception:
                log.exception("Modification du réglage %s.%s", section, key)

        def silence_ms(_=None):
            return int(e.cfg.section("detection_parole").get("silence_fin_ms", 450))

        def alone_on(_=None):
            return bool(e.cfg.section("commandes").get("commande_seule", False))

        silences = [(300, "Très courte (0,3 s)"), (450, "Courte (0,45 s)"), (600, "Moyenne (0,6 s)"),
                    (800, "Longue (0,8 s)"), (1000, "Très longue (1 s)")]

        def diag_on(_=None):
            return bool((e.cfg.settings.get("diagnostic") or {}).get("audio"))

        def toggle_diag():
            try:
                set_setting("diagnostic", "audio", not diag_on())
                e.cfg.reload()
                log.info("Enregistrement de diagnostic : %s", diag_on())
            except Exception:
                log.exception("Diagnostic")

        def asleep_at_start(_=None):
            return str(e.cfg.section("demarrage").get("etat", "actif")) == "repos"

        return pystray.Menu(
            M("Démarrer au repos (dire « au travail » pour dicter)",
              lambda: apply_setting("demarrage", "etat", "actif" if asleep_at_start() else "repos"),
              checked=asleep_at_start),
            pystray.Menu.SEPARATOR,
            M("Enregistrer ma voix pour diagnostic", toggle_diag, checked=diag_on),
            M("Ouvrir les enregistrements", lambda: _open(_diag_dir())),
            pystray.Menu.SEPARATOR,
            M("Vignette", pystray.Menu(
                M("Afficher la vignette", lambda: self._toggle_overlay(),
                  checked=lambda i: bool((e.cfg.settings.get("vignette") or {}).get("afficher", True))),
                pystray.Menu.SEPARATOR,
                *[M(lbl, (lambda v: (lambda: overlay.set_value(e, "duree_s", v)))(v), radio=True,
                    checked=lambda i, v=v: float((e.cfg.settings.get("vignette") or {}).get("duree_s", 4)) == v)
                  for lbl, v in (("Affichée 2 s", 2), ("Affichée 4 s", 4), ("Affichée 8 s", 8),
                                 ("Toujours affichée", 0))])),
            M("Pause avant une commande", pystray.Menu(
                *[M(lbl, (lambda v: (lambda: apply_setting("detection_parole", "silence_fin_ms", v)))(v),
                    radio=True, checked=lambda i, v=v: silence_ms() == v) for v, lbl in silences],
                pystray.Menu.SEPARATOR,
                M("Commande seule (dite entre deux pauses)",
                  lambda: apply_setting("commandes", "commande_seule", not alone_on()), checked=alone_on))),
            M("Pause de fin de phrase", pystray.Menu(
                *[radio(lbl, "pause_fin_phrase_ms", v, 1200) for v, lbl in pauses])),
            M("Ponctuation ajoutée automatiquement", pystray.Menu(
                radio("Toute (. ! ?)", "ponctuation_auto", "toute", "toute"),
                radio("Sans points d'exclamation", "ponctuation_auto", "sans_exclamation", "toute"),
                radio("Aucune (je dicte la ponctuation)", "ponctuation_auto", "aucune", "toute"))),
            M("Nombres", pystray.Menu(
                radio("En chiffres (22, 3e, 06 12…)", "nombres", "chiffres", "chiffres"),
                radio("En lettres", "nombres", "lettres", "chiffres"))),
            M("Séparateur décimal", pystray.Menu(
                radio("Point (27.8)", "separateur_decimal", ".", "."),
                radio("Virgule (27,8)", "separateur_decimal", ",", "."))),
            M("Format des dates", pystray.Menu(
                radio("03/02/1980", "format_date", "JJ/MM/AAAA", "JJ/MM/AAAA"),
                radio("03-02-1980", "format_date", "JJ-MM-AAAA", "JJ/MM/AAAA"),
                radio("03.02.1980", "format_date", "JJ.MM.AAAA", "JJ/MM/AAAA"),
                radio("1980-02-03", "format_date", "AAAA-MM-JJ", "JJ/MM/AAAA"),
                radio("Telles que Whisper les écrit", "format_date", "aucun", "JJ/MM/AAAA"))),
        )

    def _import(self, kind: str) -> None:
        def run(master):
            import tkinter as tk
            from tkinter import filedialog, messagebox

            from .dragon_import import import_commands, import_vocabulary

            top = tk.Toplevel(master)
            top.withdraw()
            top.attributes("-topmost", True)
            try:
                if kind == "vocab":
                    path = filedialog.askopenfilename(parent=top, title="Export du vocabulaire Dragon",
                                                      filetypes=[("Texte", "*.txt"), ("Tous", "*.*")])
                else:
                    path = filedialog.askopenfilename(parent=top, title="Export des commandes Dragon",
                                                      filetypes=[("Dragon", "*.xml *.dat"), ("Tous", "*.*")])
                if path:
                    try:
                        msg = import_vocabulary(path) if kind == "vocab" else import_commands(path)
                        messagebox.showinfo("Import Dragon", msg, parent=top)
                    except Exception as ex:
                        log.exception("Import Dragon")
                        messagebox.showerror("Import Dragon", f"Échec : {ex}", parent=top)
            finally:
                top.destroy()

        ui.run(run)

    def _refresh(self, engine: Engine) -> None:
        self.icon.icon = make_icon(engine.state, engine.muted)
        label = {ACTIVE: "au travail", ASLEEP: "au repos", LOADING: "chargement…", ERROR: "erreur"}[engine.state]
        title = f"Vocea : {label}" + (" (micro coupé)" if engine.muted else "")
        if engine.error:
            title += f"\n{engine.error}"
        elif engine.last_heard:
            title += f"\n« {engine.last_heard} »"
        self.icon.title = title[:120]
        self.icon.update_menu()

    def _quit(self) -> None:
        self.engine.shutdown()
        self.icon.stop()

    def run(self) -> None:
        self.icon.run()
