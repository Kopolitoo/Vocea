"""Exécution des actions associées aux commandes."""
from __future__ import annotations

import logging
import os
import threading
import time
from typing import TYPE_CHECKING

import pyperclip
from pynput import mouse

from . import acces, winapi
from .macros import play_macro

if TYPE_CHECKING:
    from .engine import Engine

log = logging.getLogger(__name__)

_mouse = mouse.Controller()
_BTN = {"gauche": mouse.Button.left, "droit": mouse.Button.right, "milieu": mouse.Button.middle}


class _ClipboardPaster:
    """Colle du texte via le presse-papiers puis restaure l'ancien contenu.

    Une seule restauration, différée après la DERNIÈRE insertion : deux dictées
    rapprochées ne peuvent pas coller l'ancien contenu par erreur."""

    RESTORE_DELAY = 1.0

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._saved = None
        self._timer: threading.Timer | None = None

    def paste(self, text: str) -> None:
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()      # restauration en attente : on garde la sauvegarde d'origine
            else:
                self._saved = winapi.clipboard_save()
            if not winapi.clipboard_set_text(text):
                raise RuntimeError("presse-papiers indisponible")
            time.sleep(0.02)
            winapi.press_combo("ctrl+v")
            self._timer = threading.Timer(self.RESTORE_DELAY, self._restore)
            self._timer.daemon = True
            self._timer.start()

    def _restore(self) -> None:
        with self._lock:
            self._timer = None
            saved, self._saved = self._saved, None
            if saved is not None:
                winapi.clipboard_restore(saved)


_paster = _ClipboardPaster()


def insert_text(text: str, method: str = "presse_papiers", newline: str = "enter", clip_threshold: int = 300) -> None:
    """method : presse_papiers (fiable partout), frappe (touche par touche), auto."""
    if not text:
        return
    use_clip = method == "presse_papiers" or (method == "auto" and len(text) >= clip_threshold)
    if not use_clip:
        winapi.type_unicode(text, newline_combo=newline)
        return
    try:
        _paster.paste(text)
    except RuntimeError:
        log.warning("Presse-papiers indisponible : frappe touche par touche")
        winapi.type_unicode(text, newline_combo=newline)


def mouse_action(kind: str) -> None:
    k = str(kind).lower().replace(" ", "_")
    if k in acces.MOUSE and winapi.foreground_elevated():
        # fenêtre lancée en administrateur au premier plan (PowerShell, resmon…) : Windows jette
        # les clics de Vocea, même ailleurs à l'écran. L'assistant UIAccess, lui, peut cliquer.
        ok, msg = acces.mouse(k)
        log.info("Clic par l'assistant (fenêtre administrateur au premier plan) : %s", msg)
        if ok:
            return
    if k in ("clic", "clic_gauche", "click", "left"):
        _mouse.click(mouse.Button.left)
    elif k in ("double_clic", "double", "double_click"):
        _mouse.click(mouse.Button.left, 2)
    elif k in ("triple_clic",):
        _mouse.click(mouse.Button.left, 3)
    elif k in ("clic_droit", "right", "right_click"):
        _mouse.click(mouse.Button.right)
    elif k in ("clic_milieu", "middle"):
        _mouse.click(mouse.Button.middle)
    elif k in ("maintenir", "presser"):
        _mouse.press(mouse.Button.left)
    elif k in ("relacher", "relâcher"):
        _mouse.release(mouse.Button.left)
    elif k in ("molette_haut", "monte"):
        _mouse.scroll(0, 3)
    elif k in ("molette_bas", "descends"):
        _mouse.scroll(0, -3)
    else:
        raise ValueError(f"Action souris inconnue : {kind}")


def normalize_steps(spec) -> list[tuple[str, object]]:
    """Accepte : "texte", {cle: valeur}, ou une liste de ceux-ci."""
    if spec is None:
        return []
    if isinstance(spec, str):
        return [("texte", spec)]
    if isinstance(spec, dict):
        return [(str(k).lower(), v) for k, v in spec.items()]
    if isinstance(spec, list):
        out = []
        for s in spec:
            out += normalize_steps(s)
        return out
    raise ValueError(f"Action invalide : {spec!r}")


class ActionRunner:
    def __init__(self, engine: "Engine") -> None:
        self.engine = engine

    def run(self, spec, depth: int = 0) -> str:
        """Exécute les étapes ; renvoie le texte inséré (pour « efface ça »)."""
        inserted = ""
        if depth > 5:
            raise RuntimeError("Commandes imbriquées trop profondément")
        steps = normalize_steps(spec)
        for i, (kind, val) in enumerate(steps):
            if kind in ("texte", "text"):
                txt = str(val)
                self.engine.insert(txt)
                inserted += txt
            elif kind in ("touches", "keys", "touche"):
                for combo in (val if isinstance(val, list) else [val]):
                    winapi.press_combo(str(combo))
            elif kind == "souris":
                mouse_action(val)
            elif kind == "deplacer":
                x, y = _xy(val)
                _mouse.position = (x, y)
            elif kind == "deplacer_relatif":
                dx, dy = _xy(val)
                _mouse.move(dx, dy)
            elif kind == "attendre":
                time.sleep(float(val) / 1000)
            elif kind == "macro":
                play_macro(str(val), speed=float(self.engine.cfg.section("macros").get("vitesse", 1.0)))
            elif kind == "lancer":
                os.startfile(os.path.expandvars(str(val)))
            elif kind == "dossier":           # explorateur de fichiers sur ce dossier, au premier plan
                from .lists import open_folder
                open_folder(str(val))
            elif kind == "commande":
                inserted += self.engine.run_command_phrase(str(val), depth + 1)
            elif kind == "systeme":
                self.engine.system_action(str(val))
            elif kind == "domotique":         # phrase envoyée à Nestor (en arrière-plan)
                self.engine.domotique(str(val))
            elif kind == "secret":
                # Windows Hello attend en arrière-plan (Vocea reste à l'écoute : « cliquer OK »…) ;
                # la suite de la commande s'exécute une fois le secret tapé.
                self.engine.type_secret(str(val), after=[{k: v} for k, v in steps[i + 1:]])   # jamais compté dans « efface ça »
                break
            else:
                raise ValueError(f"Type d'action inconnu : {kind}")
        return inserted


def _xy(val) -> tuple[int, int]:
    if isinstance(val, str):
        a, b = val.replace(";", ",").split(",")
        return int(a), int(b)
    return int(val[0]), int(val[1])
