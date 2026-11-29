"""Fenêtre « Apprendre une prononciation »."""
from __future__ import annotations

import logging
import queue
import threading
from typing import TYPE_CHECKING

from .learn import LEARNED_FILE, PronunciationLearner

if TYPE_CHECKING:
    from .engine import Engine

log = logging.getLogger(__name__)
_open_lock = None   # créé à la demande (ui.SingleWindow)
SAMPLES_WANTED = 3


def open_learn_dialog(engine: "Engine", initial: str = "", on_saved=None, on_variants=None) -> None:
    """Ouvre la fenêtre (une seule à la fois). `on_saved()` est appelé après un enregistrement.
    Mode commande : si `on_variants(formes)` est fourni, les formes entendues lui sont transmises
    (elles deviennent des alias de la commande) au lieu d'aller dans le vocabulaire."""
    global _open_lock
    from . import ui as _ui
    if _open_lock is None:
        _open_lock = _ui.SingleWindow()
    if not _open_lock.acquire():
        return  # déjà ouverte
    from . import ui

    def build(master):
        try:
            _build(master, engine, initial, on_saved, on_variants)
        except Exception:
            _open_lock.release()
            raise

    ui.run(build)


def _build(master, engine: "Engine", initial: str = "", on_saved=None, on_variants=None) -> None:
    import tkinter as tk
    from tkinter import messagebox, ttk

    q: "queue.Queue[tuple]" = queue.Queue()
    state = {"learner": None, "listening": False, "checks": [], "open": True}

    from . import ui
    root = tk.Toplevel(master)
    ui.prepare(root)
    root.title("Vocea — Apprendre une prononciation")
    root.attributes("-topmost", True)
    root.resizable(False, False)
    pad = {"padx": 12, "pady": 4}

    command_mode = on_variants is not None
    if command_mode:
        root.title("Vocea — Apprendre la prononciation d'une commande")
    ttk.Label(root, text="Commande à reconnaître :" if command_mode
              else "Mot ou expression, tel qu'il doit s'écrire :").grid(row=0, column=0, sticky="w", **pad)
    written_var = tk.StringVar(value=initial)
    entry = ttk.Entry(root, textvariable=written_var, width=44)
    entry.grid(row=1, column=0, sticky="we", **pad)
    entry.focus_set()

    status = tk.StringVar(value=f"Cliquez sur « Écouter », puis prononcez-le {SAMPLES_WANTED} fois "
                                "en marquant une pause entre chaque.")
    ttk.Label(root, textvariable=status, wraplength=620).grid(row=2, column=0, sticky="w", **pad)

    listen_btn = ttk.Button(root, text="Écouter")
    listen_btn.grid(row=3, column=0, sticky="w", **pad)

    ttk.Label(root, wraplength=620, text=(
        "Ce que Vocea a compris (cochez les formes qui doivent déclencher la commande ; "
        "décochez une phrase courante, sinon la dire exécuterait la commande) :" if command_mode
        else "Ce que Vocea a compris (cochez les formes à remplacer) :")).grid(row=4, column=0, sticky="w", **pad)
    variants_frame = ttk.Frame(root)
    variants_frame.grid(row=5, column=0, sticky="we", padx=24, pady=2)

    buttons = ttk.Frame(root)
    buttons.grid(row=6, column=0, sticky="e", padx=12, pady=10)
    save_btn = ttk.Button(buttons, text="Enregistrer", state="disabled")
    save_btn.pack(side="left", padx=4)
    ttk.Button(buttons, text="Fermer", command=lambda: close()).pack(side="left", padx=4)

    def on_sample(audio, heard):
        q.put((audio, heard))

    def stop_listening():
        if state["listening"]:
            engine.stop_learning()
            state["listening"] = False
            listen_btn.config(text="Écouter")

    def toggle_listen():
        if state["listening"]:
            stop_listening()
            return
        word = written_var.get().strip()
        if not word:
            status.set("Tapez d'abord le mot tel qu'il doit s'écrire.")
            return
        learner = state["learner"]
        if learner is None or learner.written != word:
            state["learner"] = PronunciationLearner(word)
        engine.start_learning(on_sample)
        state["listening"] = True
        listen_btn.config(text="Arrêter")
        n = len(state["learner"].samples)
        status.set(f"J'écoute… prononcez « {word} » ({n}/{SAMPLES_WANTED}).")

    def refresh():
        for w in variants_frame.winfo_children():
            w.destroy()
        state["checks"] = []
        learner = state["learner"]
        if not learner:
            return
        for heard, count, correct in learner.variants():
            var = tk.BooleanVar(value=not correct)
            label = f"« {heard} »  ×{count}" + ("   ✓ déjà correct" if correct else "")
            cb = ttk.Checkbutton(variants_frame, text=label, variable=var,
                                 state="disabled" if correct else "normal")
            cb.pack(anchor="w")
            state["checks"].append((heard, var, correct))
        save_btn.config(state="normal" if learner.samples else "disabled")

    def poll():
        try:
            while True:
                audio, heard = q.get_nowait()
                learner = state["learner"]
                if learner is None:
                    continue
                learner.add(audio, heard)
                n = len(learner.samples)
                if n >= SAMPLES_WANTED:
                    stop_listening()
                    status.set("C'est noté. Vérifiez les formes cochées puis « Enregistrer ». "
                               "« Écouter » pour ajouter d'autres essais.")
                else:
                    status.set(f"J'écoute… prononcez « {learner.written} » ({n}/{SAMPLES_WANTED}).")
                refresh()
        except queue.Empty:
            pass
        if state["open"]:
            root.after(100, poll)

    def save():
        learner = state["learner"]
        if not learner:
            return
        selected = [h for h, var, correct in state["checks"] if var.get() and not correct]
        try:
            if command_mode:
                learner._save_audio()
                on_variants(selected)
            else:
                learner.save(selected)
        except Exception as ex:
            log.exception("Enregistrement de la prononciation")
            messagebox.showerror("Vocea", f"Échec : {ex}", parent=root)
            return
        log.info("Prononciation apprise : %s <- %s", learner.written, selected)
        msg = (f"« {learner.written} » : {len(selected)} autre(s) façon(s) de dire ajoutée(s)" if command_mode
               else f"Prononciation apprise : « {learner.written} »")
        try:                                  # confirmation dans la vignette, puis la fenêtre se ferme
            engine._show("etat", msg)
        except Exception:
            pass
        if on_saved:
            try:
                on_saved()
            except Exception:
                log.exception("Rafraîchissement après apprentissage")
        close()

    def close():
        state["open"] = False
        stop_listening()
        engine.stop_learning()
        _open_lock.release()
        root.destroy()

    listen_btn.config(command=toggle_listen)
    save_btn.config(command=save)
    root.protocol("WM_DELETE_WINDOW", close)
    root.bind("<Return>", lambda e: toggle_listen())
    root.after(100, poll)
