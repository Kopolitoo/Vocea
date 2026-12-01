"""Pastilles numérotées posées sur les éléments de même nom (« cliquer enregistrer » quand il y a
plusieurs « Enregistrer ») : on dit ensuite « numéro 2 ». Toujours au premier plan, elles ne
prennent jamais le focus (sinon le texte dicté irait dedans)."""
from __future__ import annotations

import ctypes
import logging
import tkinter as tk
from ctypes import wintypes

from . import ui

log = logging.getLogger(__name__)
user32 = ctypes.windll.user32
user32.GetAncestor.restype = wintypes.HWND
user32.GetAncestor.argtypes = (wintypes.HWND, wintypes.UINT)
WS_EX_NOACTIVATE, WS_EX_TOOLWINDOW, WS_EX_TOPMOST = 0x08000000, 0x00000080, 0x00000008

_badges: list = []          # fenêtres des pastilles (fil des fenêtres uniquement)


def show(elements) -> None:
    """Numérote les éléments 1, 2, 3… dans l'ordre donné."""
    rects = [e.rect for e in elements]
    ui.run(lambda master: _show(master, rects))


def hide() -> None:
    ui.run(lambda _m: _hide())


def _hide() -> None:
    while _badges:
        w = _badges.pop()
        try:
            w.destroy()
        except tk.TclError:
            pass


def _show(master, rects) -> None:
    _hide()
    s = ui.scale()
    font = ("Segoe UI", 16, "bold")
    for n, (l, t, r, b) in enumerate(rects, 1):
        top = tk.Toplevel(master)
        top.overrideredirect(True)
        top.attributes("-topmost", True)
        top.configure(bg="#000000")
        lab = tk.Label(top, text=str(n), font=font, bg="#ffd400", fg="#000000",
                       padx=int(8 * s), pady=0)
        lab.pack(padx=2, pady=2)
        top.update_idletasks()
        w, h = top.winfo_reqwidth(), top.winfo_reqheight()
        # à gauche de l'élément, centrée en hauteur ; dedans s'il touche le bord de l'écran
        x = l - w - 2 if l - w - 2 >= 0 else l
        y = max(0, (t + b) // 2 - h // 2)
        top.geometry(f"+{x}+{y}")
        top.update_idletasks()
        hwnd = user32.GetAncestor(wintypes.HWND(top.winfo_id()), 2) or top.winfo_id()
        ex = user32.GetWindowLongW(hwnd, -20)
        user32.SetWindowLongW(hwnd, -20, ex | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TOPMOST)
        user32.SetWindowPos(wintypes.HWND(hwnd), wintypes.HWND(-1), x, y, w, h, 0x0010 | 0x0040)
        _badges.append(top)
