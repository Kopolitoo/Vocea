"""Vignette : petit cadre toujours au premier plan qui montre le dernier texte ou la dernière
commande compris par Vocea. Déplaçable à la souris ; ne prend jamais le focus (sinon le texte
dicté serait collé dedans au lieu de votre application)."""
from __future__ import annotations

import ctypes
import logging
import tkinter as tk
from ctypes import wintypes
from typing import TYPE_CHECKING

from . import ui

if TYPE_CHECKING:
    from .engine import Engine

log = logging.getLogger(__name__)
user32 = ctypes.windll.user32
GWL_EXSTYLE = -20
WS_EX_NOACTIVATE, WS_EX_TOOLWINDOW, WS_EX_TOPMOST = 0x08000000, 0x00000080, 0x00000008
SW_HIDE, SW_SHOWNOACTIVATE = 0, 4
user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.GetWindowLongPtrW.argtypes = (wintypes.HWND, ctypes.c_int)
user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.SetWindowLongPtrW.argtypes = (wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t)
user32.GetAncestor.restype = wintypes.HWND
user32.GetAncestor.argtypes = (wintypes.HWND, wintypes.UINT)

LABELS = {"texte": "TEXTE", "commande": "COMMANDE", "ignore": "IGNORÉ", "etat": "VOIX"}
_overlay: "Overlay | None" = None


def setting(engine: "Engine", key: str, default):
    return (engine.cfg.settings.get("vignette") or {}).get(key, default)


class Overlay:
    def __init__(self, master, engine: "Engine") -> None:
        self.engine = engine
        self.gen = ui.generation
        c = ui.colors()
        s = ui.scale()
        self.c = c
        top = self.top = tk.Toplevel(master)
        top.overrideredirect(True)
        top.attributes("-topmost", True)
        try:
            top.attributes("-alpha", float(setting(engine, "opacite", 0.93)))
        except tk.TclError:
            pass
        top.configure(bg=c["border"])
        inner = self.inner = tk.Frame(top, bg=c["surface"], padx=int(10 * s), pady=int(6 * s))
        inner.pack(padx=1, pady=1)
        self.kind = tk.Label(inner, font=("Segoe UI", 8, "bold"), bg=c["surface"], fg=c["muted"], anchor="w")
        self.kind.pack(fill="x")
        self.text = tk.Label(inner, font=("Segoe UI", 11), bg=c["surface"], fg=c["fg"], anchor="w",
                             justify="left", wraplength=int(480 * s))
        self.text.pack(fill="x")
        for w in (top, inner, self.kind, self.text):
            w.bind("<ButtonPress-1>", self._press)
            w.bind("<B1-Motion>", self._drag)
            w.bind("<ButtonRelease-1>", self._release)
            w.bind("<Button-3>", self._menu)
        self._after = None
        self._drag_from = None
        self.top.geometry("+-32000+-32000")
        self.top.update_idletasks()
        self.hwnd = user32.GetAncestor(wintypes.HWND(self.top.winfo_id()), 2) or self.top.winfo_id()
        ex = user32.GetWindowLongPtrW(self.hwnd, GWL_EXSTYLE)
        user32.SetWindowLongPtrW(self.hwnd, GWL_EXSTYLE, ex | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TOPMOST)
        user32.ShowWindow(self.hwnd, SW_HIDE)
        self.visible = False

    def alive(self) -> bool:
        try:
            return self.gen == ui.generation and bool(self.top.winfo_exists())
        except Exception:
            return False

    # ---------------------------------------------------------------- affichage
    def show(self, kind: str, text: str) -> None:
        if not setting(self.engine, "afficher", True) or not text:
            self.hide()
            return
        color = {"commande": self.c["accent"], "ignore": self.c["muted"], "etat": self.c["accent"]}.get(
            kind, self.c["fg"])
        self.kind.configure(text=LABELS.get(kind, kind.upper()))
        shown = text if len(text) <= 220 else text[:217] + "…"
        self.text.configure(text=shown, fg=color,
                            font=("Segoe UI", 11, "italic") if kind == "ignore" else ("Segoe UI", 11))
        self.top.update_idletasks()
        self._place()
        if not self.visible:
            user32.ShowWindow(self.hwnd, SW_SHOWNOACTIVATE)
            self.visible = True
        if self._after:
            self.top.after_cancel(self._after)
            self._after = None
        duration = float(setting(self.engine, "duree_s", 4))
        if duration > 0:
            self._after = self.top.after(int(duration * 1000), self.hide)

    def hide(self) -> None:
        if self._after:
            try:
                self.top.after_cancel(self._after)
            except tk.TclError:
                pass
            self._after = None
        if self.visible:
            user32.ShowWindow(self.hwnd, SW_HIDE)
            self.visible = False

    def _place(self) -> None:
        x, y = setting(self.engine, "x", None), setting(self.engine, "y", None)
        w, h = self.top.winfo_reqwidth(), self.top.winfo_reqheight()
        sw, sh = self.top.winfo_screenwidth(), self.top.winfo_screenheight()
        if x is None or y is None:            # par défaut : en bas à droite, au-dessus de la barre des tâches
            s = ui.scale()
            x, y = sw - w - int(24 * s), sh - h - int(72 * s)
        x = max(0, min(int(x), sw - 40))
        y = max(0, min(int(y), sh - 20))
        self.top.geometry(f"+{x}+{y}")
        self.top.update_idletasks()
        # placement direct par Windows (sans activer la fenêtre), au-dessus de tout
        user32.SetWindowPos(wintypes.HWND(self.hwnd), wintypes.HWND(-1), x, y, w, h, 0x0010)  # SWP_NOACTIVATE

    # ---------------------------------------------------------------- souris
    def _press(self, e) -> None:
        self._drag_from = (e.x_root - self.top.winfo_x(), e.y_root - self.top.winfo_y())
        if self._after:                       # on ne masque pas pendant qu'on la déplace
            self.top.after_cancel(self._after)
            self._after = None

    def _drag(self, e) -> None:
        if self._drag_from:
            dx, dy = self._drag_from
            self.top.geometry(f"+{e.x_root - dx}+{e.y_root - dy}")

    def _release(self, _e) -> None:
        if not self._drag_from:
            return
        self._drag_from = None
        x, y = self.top.winfo_x(), self.top.winfo_y()
        self.engine.cfg.settings.setdefault("vignette", {}).update(x=x, y=y)
        try:
            from .config import set_setting
            set_setting("vignette", "x", x)
            set_setting("vignette", "y", y)
        except Exception:
            log.exception("Position de la vignette")
        duration = float(setting(self.engine, "duree_s", 4))
        if duration > 0:
            self._after = self.top.after(int(duration * 1000), self.hide)

    def _menu(self, e) -> None:
        m = tk.Menu(self.top, tearoff=False)
        self._menu_var = tk.DoubleVar(master=self.top, value=float(setting(self.engine, "duree_s", 4)))
        for label, val in (("Affichée 2 s", 2), ("Affichée 4 s", 4), ("Affichée 8 s", 8), ("Toujours affichée", 0)):
            m.add_radiobutton(label=label, value=val, variable=self._menu_var,
                              command=lambda v=val: set_value(self.engine, "duree_s", v))
        m.add_separator()
        m.add_command(label="Masquer la vignette", command=lambda: (set_value(self.engine, "afficher", False),
                                                                    self.hide()))
        m.tk_popup(e.x_root, e.y_root)


def set_value(engine: "Engine", key: str, value) -> None:
    from .config import set_setting
    engine.cfg.settings.setdefault("vignette", {})[key] = value
    try:
        set_setting("vignette", key, value)
    except Exception:
        log.exception("Réglage de la vignette")


def attach(engine: "Engine") -> None:
    """Crée la vignette et la branche sur les événements du moteur."""
    def show(kind: str, text: str) -> None:
        def run(master):
            global _overlay
            if _overlay is None or not _overlay.alive():
                _overlay = Overlay(master, engine)
            _overlay.show(kind, text)
        ui.run(run)

    engine.display_listeners.append(show)


def hide_now() -> None:
    ui.run(lambda m: _overlay.hide() if _overlay is not None and _overlay.alive() else None)
