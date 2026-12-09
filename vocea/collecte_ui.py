"""Fenêtres de collecte de votre voix : « mal compris » et « Enregistrer des phrases ».

Grands boutons (clic au regard) et réponses à la voix : « valider », « annuler »,
« passer », « refaire », « arrête l'enregistrement ».
"""
from __future__ import annotations

import logging
import queue
from typing import TYPE_CHECKING

from . import collecte, ui

if TYPE_CHECKING:
    from .engine import Engine

log = logging.getLogger(__name__)
_lock_correction = None
_lock_recorder = None

VALIDER = ["valider", "valide", "c'est bon", "je valide"]
ANNULER = ["annuler", "annule"]


def _styles(top) -> None:
    from tkinter import ttk
    s, c = ui.scale(), ui.colors()
    st = ttk.Style(top)
    st.configure("Big.TButton", font=("Segoe UI", 15), padding=(int(26 * s), int(16 * s)))
    st.configure("BigAccent.TButton", font=("Segoe UI", 15, "bold"), padding=(int(26 * s), int(16 * s)),
                 background=c["accent"], foreground=c["accent_fg"], bordercolor=c["accent"])
    st.configure("Mid.TButton", font=("Segoe UI", 13), padding=(int(16 * s), int(12 * s)))
    st.map("BigAccent.TButton", background=[("pressed", c["accent"]), ("active", c["accent_hover"])])


def _center(top) -> None:
    top.update_idletasks()
    w, h = top.winfo_reqwidth(), top.winfo_reqheight()
    top.geometry(f"+{(top.winfo_screenwidth() - w) // 2}+{(top.winfo_screenheight() - h) // 3}")
    top.lift()
    top.focus_force()
    ui.bring_to_front(top)          # ouverte à la voix : Vocea n'est pas au premier plan


def _play(audio) -> None:
    try:
        import sounddevice as sd
        sd.play(audio, 16000)
    except Exception:
        log.exception("Lecture du son impossible")


def _set_hooks(engine: "Engine", mapping: dict) -> None:
    from .config import normalize_phrase
    for phrases, fn in mapping.items():
        for p in phrases:
            engine.voice_hooks[normalize_phrase(p)] = fn


def _clear_hooks(engine: "Engine", phrases_lists) -> None:
    from .config import normalize_phrase
    for phrases in phrases_lists:
        for p in phrases:
            engine.voice_hooks.pop(normalize_phrase(p), None)


# ------------------------------------------------------------------ « mal compris »
def open_correction(engine: "Engine") -> None:
    """Corrige la dernière phrase dictée : son audio et le bon texte vont dans data/collecte."""
    global _lock_correction
    last = engine.last_dictation
    if not last:
        engine._show("etat", "Rien à corriger : aucune phrase dictée")
        return
    if _lock_correction is None:
        _lock_correction = ui.SingleWindow()
    if not _lock_correction.acquire():
        return
    audio, heard = last

    def build(master):
        try:
            _build_correction(master, engine, audio, heard)
        except Exception:
            _lock_correction.release()
            raise
    ui.run(build)


def _build_correction(master, engine: "Engine", audio, heard: str) -> None:
    import tkinter as tk
    from tkinter import ttk

    s = ui.scale()
    top = tk.Toplevel(master)
    ui.prepare(top)
    _styles(top)
    top.title("Vocea — phrase mal comprise")
    top.attributes("-topmost", True)
    frame = ttk.Frame(top, padding=int(22 * s))
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text="Vocea a compris :", font=("Segoe UI", 13)).pack(anchor="w")
    ttk.Label(frame, text=heard, font=("Segoe UI", 14, "italic"), wraplength=int(760 * s),
              style="Muted.TLabel").pack(anchor="w", pady=(int(2 * s), int(12 * s)))
    ttk.Label(frame, text="Le bon texte (tapez-le ou dictez-le), puis « valider » :",
              font=("Segoe UI", 13)).pack(anchor="w")
    var = tk.StringVar(top, value=heard)
    entry = ttk.Entry(frame, textvariable=var, font=("Segoe UI", 16), width=48)
    entry.pack(fill="x", pady=(int(4 * s), int(16 * s)), ipady=int(6 * s))
    row = ttk.Frame(frame)
    row.pack(fill="x")
    state = {"open": True}

    def close():
        if not state["open"]:
            return
        state["open"] = False
        _clear_hooks(engine, (VALIDER, ANNULER))
        _lock_correction.release()
        try:
            top.destroy()
        except Exception:
            pass

    def valider():
        text = var.get().strip()
        if text:
            try:
                collecte.save_sample(audio, text, heard, "mal_compris")
                engine._show("etat", f"Correction gardée : « {text} »")
            except Exception:
                log.exception("Correction non enregistrée")
                engine._show("etat", "Correction non enregistrée (voir le journal)")
        close()

    ttk.Button(row, text="Valider", style="BigAccent.TButton", command=valider).pack(side="left")
    ttk.Button(row, text="Réécouter", style="Big.TButton", command=lambda: _play(audio)).pack(
        side="left", padx=(int(14 * s), 0))
    ttk.Button(row, text="Annuler", style="Big.TButton", command=close).pack(side="left", padx=(int(14 * s), 0))
    ttk.Label(frame, text="À la voix : « valider » ou « annuler ».", style="Muted.TLabel",
              font=("Segoe UI", 11)).pack(anchor="w", pady=(int(12 * s), 0))

    # les réponses vocales arrivent du fil du moteur : on les repasse au fil des fenêtres
    _set_hooks(engine, {tuple(VALIDER): lambda: ui.run(lambda m: valider()),
                        tuple(ANNULER): lambda: ui.run(lambda m: close())})
    top.protocol("WM_DELETE_WINDOW", close)
    top.bind("<Escape>", lambda e: close())
    top.bind("<Return>", lambda e: valider())
    _center(top)
    entry.focus_set()
    entry.select_range(0, "end")      # dicter remplace le texte
    entry.icursor("end")


# ------------------------------------------------------------ « Enregistrer des phrases »
def open_recorder(engine: "Engine", phrases: list[str] | None = None) -> None:
    global _lock_recorder
    if _lock_recorder is None:
        _lock_recorder = ui.SingleWindow()
    if not _lock_recorder.acquire():
        return

    def build(master):
        try:
            _build_recorder(master, engine, phrases or [])
        except Exception:
            _lock_recorder.release()
            raise
    ui.run(build)


def _build_recorder(master, engine: "Engine", phrases: list[str]) -> None:
    import tkinter as tk
    from tkinter import ttk

    s = ui.scale()
    reps = int(engine.cfg.section("collecte").get("repetitions", 5))
    q: "queue.Queue[tuple]" = queue.Queue()
    state = {"session": None, "listening": False, "open": True, "reps": max(1, reps)}

    top = tk.Toplevel(master)
    ui.prepare(top)
    _styles(top)
    top.title("Vocea — Enregistrer des phrases")
    top.attributes("-topmost", True)
    frame = ttk.Frame(top, padding=int(20 * s))
    frame.pack(fill="both", expand=True)
    head = ttk.Frame(frame)
    head.pack(fill="x")
    ttk.Label(head, text="Phrases à enregistrer (une par ligne). Chacune dite", font=("Segoe UI", 13)).pack(
        side="left")
    reps_var = tk.StringVar(top, value=str(state["reps"]))
    ttk.Button(head, text="−", width=3, style="Big.TButton", command=lambda: set_reps(-1)).pack(
        side="left", padx=(int(8 * s), 0))
    ttk.Label(head, textvariable=reps_var, font=("Segoe UI", 16, "bold"), width=3, anchor="center").pack(
        side="left")
    ttk.Button(head, text="+", width=3, style="Big.TButton", command=lambda: set_reps(1)).pack(side="left")
    ttk.Label(head, text="fois", font=("Segoe UI", 13)).pack(side="left", padx=(int(6 * s), 0))
    box = ttk.Frame(frame)
    box.pack(fill="both", expand=True, pady=(int(4 * s), int(8 * s)))
    text = tk.Text(box, height=7, width=56, wrap="word", **{**ui.text_options(), "font": ("Segoe UI", 13)})
    bar = tk.Scrollbar(box, command=text.yview, width=int(28 * s))     # barre large (clic au regard)
    text.configure(yscrollcommand=bar.set)
    text.pack(side="left", fill="both", expand=True)
    bar.pack(side="right", fill="y")
    text.insert("1.0", "\n".join(phrases))

    current = tk.StringVar(top, value="")
    ttk.Label(frame, textvariable=current, font=("Segoe UI", 22, "bold"), wraplength=int(760 * s)).pack(
        anchor="w", pady=(int(6 * s), 0))
    status = tk.StringVar(top, value="Cliquez sur « Commencer », puis dites la phrase affichée, "
                                "avec une pause entre chaque fois.")
    ttk.Label(frame, textvariable=status, font=("Segoe UI", 12), wraplength=int(760 * s)).pack(
        anchor="w", pady=(int(4 * s), int(12 * s)))

    row = ttk.Frame(frame)
    row.pack(fill="x")
    start_btn = ttk.Button(row, text="Commencer", style="BigAccent.TButton")
    start_btn.pack(side="left")
    redo_btn = ttk.Button(row, text="Refaire", style="Big.TButton")
    redo_btn.pack(side="left", padx=(int(12 * s), 0))
    skip_btn = ttk.Button(row, text="Passer", style="Big.TButton")
    skip_btn.pack(side="left", padx=(int(12 * s), 0))
    ttk.Button(row, text="Fermer", style="Big.TButton", command=lambda: close()).pack(side="right")
    row2 = ttk.Frame(frame)
    row2.pack(fill="x", pady=(int(10 * s), 0))
    ttk.Label(row2, text="Ajouter à la liste :", font=("Segoe UI", 13)).grid(row=0, column=0, columnspan=4,
                                                                         sticky="w")
    themes = [("Mes mots et commandes difficiles", lambda: collecte.suggested_phrases(engine))]
    themes += [(nom, (lambda l=liste: l)) for nom, liste in collecte.COMMANDES_DE_BASE.items()]
    themes += [("Commandes de Vocea", lambda: collecte.vocea_commands(engine.cfg))]
    themes += [("Mots à essayer", collecte.words_to_try)]
    for i, (nom, source) in enumerate(themes):
        ttk.Button(row2, text=nom, style="Mid.TButton", command=lambda n=nom, f=source: suggest(n, f())).grid(
            row=1 + i // 4, column=i % 4, sticky="we", padx=(0, int(8 * s)), pady=(int(6 * s), 0))
    total = tk.StringVar(top, value="")
    ttk.Label(frame, textvariable=total, style="Muted.TLabel", font=("Segoe UI", 11)).pack(
        anchor="w", pady=(int(10 * s), 0))
    ttk.Label(frame, text="À la voix pendant l'écoute : « passer », « refaire », « arrête l'enregistrement ».",
              style="Muted.TLabel", font=("Segoe UI", 11)).pack(anchor="w")

    def refresh_total():
        try:
            total.set(collecte.stats_text())
        except Exception:
            total.set("")

    def show():
        sess = state["session"]
        if sess is None:
            current.set("")
            return
        if sess.done:
            current.set("Terminé, merci !")
            status.set(f"{len(sess.taken)} enregistrement(s) gardé(s) dans data/collecte.")
        else:
            current.set(f"« {sess.current} »")
            status.set(f"Dites-la ({sess.count + 1}/{sess.repetitions})"
                       + ("…" if state["listening"] else " — cliquez sur « Commencer »."))
        refresh_total()

    def stop():
        if state["listening"]:
            engine.stop_learning()
            state["listening"] = False
            start_btn.config(text="Commencer")
        show()

    def start():
        if state["listening"]:
            stop()
            return
        sess = state["session"]
        wanted = collecte.parse_phrases(text.get("1.0", "end"))
        if sess is None or sess.done or wanted != sess.phrases:
            if not wanted:
                status.set("Écrivez d'abord au moins une phrase (une par ligne).")
                return
            sess = state["session"] = collecte.PhraseSession(wanted, state["reps"])
        engine.start_learning(lambda audio, heard: q.put((audio, heard)))
        state["listening"] = True
        start_btn.config(text="Arrêter")
        show()

    def redo():
        if state["session"]:
            state["session"].redo()
            show()

    def skip():
        sess = state["session"]
        if sess and not sess.done:
            sess.skip()
            if sess.done:
                stop()
            show()

    def suggest(nom: str, found: list[str]):
        have = collecte.parse_phrases(text.get("1.0", "end"))
        new = [p for p in found if p not in have]
        if new:
            text.insert("end", ("\n" if have else "") + "\n".join(new))
            text.see("end")
        status.set(f"{nom} : {len(new)} phrase(s) ajoutée(s). Retirez celles que vous ne voulez pas enregistrer."
                   if new else f"{nom} : déjà dans la liste.")

    def set_reps(delta: int):
        state["reps"] = min(20, max(1, state["reps"] + delta))
        reps_var.set(str(state["reps"]))
        sess = state["session"]
        if sess is not None and not sess.done:
            sess.repetitions = max(state["reps"], sess.count + 1)
            show()

    def poll():
        try:
            while True:
                audio, heard = q.get_nowait()
                sess = state["session"]
                if sess is None or not state["listening"]:
                    continue
                res = sess.add(audio, heard)
                log.info("Enregistrer des phrases : « %s » -> %s", heard, res)
                if res in ("fini", "arreter"):
                    stop()
                show()
        except queue.Empty:
            pass
        if state["open"]:
            top.after(100, poll)

    def close():
        if not state["open"]:
            return
        state["open"] = False
        if state["listening"]:
            engine.stop_learning()
        _lock_recorder.release()
        try:
            top.destroy()
        except Exception:
            pass

    start_btn.config(command=start)
    redo_btn.config(command=redo)
    skip_btn.config(command=skip)
    top.protocol("WM_DELETE_WINDOW", close)
    top.bind("<Escape>", lambda e: close())
    refresh_total()
    _center(top)
    top.after(100, poll)
