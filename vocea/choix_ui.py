"""Fenêtre « Vouliez-vous dire ? » : quand Whisper donne deux fois de suite la même phrase
courte sans commande, les 3 commandes les plus proches, plus « écrire le texte ».
Fenêtre ouverte, une commande redite autrement remplace les choix.

Grands boutons (clic au regard) ; à la voix : « numéro 1 », « deux »…, « annuler ».
La fenêtre ne prend pas le clavier (WS_EX_NOACTIVATE) : la commande choisie part dans la
fenêtre où vous travailliez. Elle se ferme seule après 30 s.
"""
from __future__ import annotations

import logging
import threading
from typing import TYPE_CHECKING

from . import ui

if TYPE_CHECKING:
    from .engine import Engine

log = logging.getLogger(__name__)
_state: dict = {"top": None}
DUREE_S = 30


def show(engine: "Engine", heard: str, options: list[dict]) -> None:
    ui.run(lambda master: _build(master, engine, heard, options))


def close() -> None:
    ui.run(lambda master: _destroy())


def _destroy() -> None:
    top, _state["top"] = _state["top"], None
    if top is not None:
        try:
            top.destroy()
        except Exception:
            pass


def _no_activate(top, x: int, y: int) -> None:
    """La fenêtre reçoit les clics sans voler le clavier à la fenêtre de travail : style posé
    pendant qu'elle est encore hors de l'écran, puis affichée sans activation."""
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        user32.GetAncestor.argtypes = (wintypes.HWND, wintypes.UINT)
        user32.GetAncestor.restype = wintypes.HWND
        user32.GetWindowLongPtrW.argtypes = (wintypes.HWND, ctypes.c_int)
        user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
        user32.SetWindowLongPtrW.argtypes = (wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t)
        user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
        hwnd = user32.GetAncestor(wintypes.HWND(top.winfo_id()), 2) or top.winfo_id()
        ex = user32.GetWindowLongPtrW(hwnd, -20)
        user32.SetWindowLongPtrW(hwnd, -20, ex | 0x08000000 | 0x00000080 | 0x00000008)
        user32.ShowWindow(hwnd, 0)                       # SW_HIDE
        top.geometry(f"+{x}+{y}")
        top.update_idletasks()
        user32.ShowWindow(hwnd, 4)                       # SW_SHOWNOACTIVATE
    except Exception:
        log.exception("Fenêtre des choix : style sans activation")
        top.geometry(f"+{x}+{y}")


def _build(master, engine: "Engine", heard: str, options: list[dict]) -> None:
    import tkinter as tk
    from tkinter import ttk

    from .collecte_ui import _styles
    _destroy()
    s, c = ui.scale(), ui.colors()
    top = tk.Toplevel(master)
    _state["top"] = top
    ui.prepare(top)
    _styles(top)
    top.title("Vocea — vouliez-vous dire ?")
    top.overrideredirect(True)
    top.attributes("-topmost", True)
    top.configure(bg=c["accent"])
    top.geometry("+-32000+-32000")                       # hors de l'écran le temps de la construire
    frame = ttk.Frame(top, padding=int(18 * s))
    frame.pack(fill="both", expand=True, padx=2, pady=2)
    ttk.Label(frame, text=f"Compris deux fois : « {heard.strip()} »", style="Muted.TLabel",
              font=("Segoe UI", 12), wraplength=int(640 * s)).pack(anchor="w")
    ttk.Label(frame, text="Vouliez-vous dire :", font=("Segoe UI", 15, "bold")).pack(
        anchor="w", pady=(int(4 * s), int(8 * s)))

    def pick(n: int):
        _destroy()
        threading.Thread(target=engine.pick_command_choice, args=(n,), name="choix", daemon=True).start()

    for i, opt in enumerate(options, 1):
        ttk.Button(frame, text=f"{i}    {opt['label']}", style="BigAccent.TButton" if i == 1 else "Big.TButton",
                   command=lambda n=i: pick(n)).pack(fill="x", pady=(0, int(8 * s)))
    ttk.Button(frame, text="Annuler", style="Big.TButton", command=lambda: pick(0)).pack(
        fill="x", pady=(int(4 * s), 0))
    ttk.Label(frame, text=f"À la voix : « numéro 1 »… « numéro {len(options)} », ou « annuler ».\n"
                          "Aucun ne va ? Redites la commande autrement : de nouveaux choix s'affichent.",
              style="Muted.TLabel", font=("Segoe UI", 11)).pack(anchor="w", pady=(int(10 * s), 0))
    top.update_idletasks()
    w, h = top.winfo_reqwidth(), top.winfo_reqheight()
    _no_activate(top, (top.winfo_screenwidth() - w) // 2, max(0, (top.winfo_screenheight() - h) // 4))
    top.after(DUREE_S * 1000, lambda: _destroy() if _state["top"] is top else None)
