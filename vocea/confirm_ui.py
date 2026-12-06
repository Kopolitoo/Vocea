"""Fenêtre de confirmation (arrêt / redémarrage de l'ordinateur, questions de la domotique) :
grands boutons, compte à rebours. Aussi : question de Nestor à réponse libre (« Comment
l'appeler ? ») : on répond à voix haute, le seul bouton est « Annuler »."""
from __future__ import annotations

import logging
import tkinter as tk
from tkinter import ttk
from typing import TYPE_CHECKING

from . import ui

if TYPE_CHECKING:
    from .engine import Engine

log = logging.getLogger(__name__)
_win: "ConfirmWindow | None" = None
TEXTS = {"arreter_pc": ("Éteindre l'ordinateur ?", "Éteindre maintenant"),
         "redemarrer_pc": ("Redémarrer l'ordinateur ?", "Redémarrer maintenant")}


class ConfirmWindow:
    def __init__(self, master, engine: "Engine", action: str, seconds: int,
                 title: str | None = None, button: str | None = None, on_yes=None) -> None:
        self.engine, self.action, self.left = engine, action, seconds
        self.on_yes = on_yes                  # question libre (domotique) : action si « Oui »
        self.attente = action == "attente"    # question de Nestor : réponse dite, pas de « Oui »
        self.gen = ui.generation
        title, button = (title, button) if (on_yes or self.attente) else TEXTS[action]
        c, s = ui.colors(), ui.scale()
        top = self.top = tk.Toplevel(master)
        ui.prepare(top)
        top.title("Vocea — confirmation")
        top.attributes("-topmost", True)
        top.resizable(False, False)
        frame = ttk.Frame(top, padding=int(24 * s))
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text=title, font=("Segoe UI", 22, "bold"),
                  wraplength=int(900 * s)).pack(anchor="w")
        aide = ("Répondez à voix haute. « Annule » ou le bouton pour abandonner." if self.attente
                else "Dites « je confirme » ou cliquez sur le bouton.")
        ttk.Label(frame, text=aide, font=("Segoe UI", 13)).pack(anchor="w", pady=(int(8 * s), 0))
        self.count = tk.StringVar()
        ttk.Label(frame, textvariable=self.count, font=("Segoe UI", 12), style="Muted.TLabel").pack(
            anchor="w", pady=(int(4 * s), int(18 * s)))
        st = ttk.Style(top)
        st.configure("Danger.TButton", background="#c62828", foreground="#ffffff", bordercolor="#c62828",
                     font=("Segoe UI", 15, "bold"), padding=(int(28 * s), int(18 * s)))
        st.map("Danger.TButton", background=[("active", "#e53935"), ("pressed", "#b71c1c")])
        st.configure("Big.TButton", font=("Segoe UI", 15), padding=(int(28 * s), int(18 * s)))
        row = ttk.Frame(frame)
        row.pack(fill="x")
        if not self.attente:
            ttk.Button(row, text=button, style="Danger.TButton", command=self.confirm).pack(side="left")
        ttk.Button(row, text="Annuler", style="Big.TButton", command=self.cancel).pack(
            side="left", padx=(0 if self.attente else int(16 * s), 0))
        top.protocol("WM_DELETE_WINDOW", self.cancel)
        top.bind("<Escape>", lambda e: self.cancel())
        top.update_idletasks()
        w, h = top.winfo_reqwidth(), top.winfo_reqheight()
        top.geometry(f"+{(top.winfo_screenwidth() - w) // 2}+{(top.winfo_screenheight() - h) // 3}")
        top.lift()
        self._tick()

    def alive(self) -> bool:
        try:
            return self.gen == ui.generation and bool(self.top.winfo_exists())
        except Exception:
            return False

    def _tick(self) -> None:
        if not self.alive():
            return
        if self.left <= 0:
            log.info("Confirmation expirée")
            if self.attente:
                self.engine.annuler_attente()
            else:
                self.engine._confirm = None
            self.close()
            return
        self.count.set(f"Annulation automatique dans {self.left} s")
        self.left -= 1
        self.top.after(1000, self._tick)

    def confirm(self) -> None:
        self.engine._confirm = None
        self.close()
        if self.on_yes is not None:
            self.on_yes()
        else:
            self.engine.power_action(self.action)

    def cancel(self) -> None:
        if self.attente:
            self.engine.annuler_attente()
            self.engine._show("etat", "Annulé")
            self.close()
            return
        self.engine._confirm = None
        self.engine._show("etat", "Annulé" if self.on_yes is not None else "Arrêt annulé")
        self.close()

    def close(self) -> None:
        global _win
        try:
            self.top.destroy()
        except Exception:
            pass
        if _win is self:
            _win = None


def open_confirm(engine: "Engine", action: str, seconds: int = 10) -> None:
    def run(master):
        global _win
        if _win is not None and _win.alive():
            _win.close()
        _win = ConfirmWindow(master, engine, action, seconds)
    ui.run(run)


def open_question(engine: "Engine", question: str, button: str, on_yes, seconds: int = 15) -> None:
    """Question Oui / Non (domotique : « Éteindre la 3D ? ») : gros bouton ou « je confirme »."""
    def run(master):
        global _win
        if _win is not None and _win.alive():
            _win.close()
        _win = ConfirmWindow(master, engine, "question", seconds, question, button, on_yes)
    ui.run(run)


def open_attente(engine: "Engine", question: str, seconds: int = 30) -> None:
    """Question de Nestor à réponse libre : la question, « répondez à voix haute », Annuler."""
    def run(master):
        global _win
        if _win is not None and _win.alive():
            _win.close()
        _win = ConfirmWindow(master, engine, "attente", seconds, question)
    ui.run(run)


def close_confirm() -> None:
    ui.run(lambda m: _win.close() if _win is not None and _win.alive() else None)
