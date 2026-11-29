"""Fenêtre « Lecture guidée » : on lit des phrases pièges, Vocea enregistre (sans rien taper
ni exécuter), puis une analyse compare le texte d'origine à ce qui a été compris."""
from __future__ import annotations

import json
import logging
import queue
import subprocess
import sys
import threading
import time
import wave
from datetime import datetime
from typing import TYPE_CHECKING

import numpy as np

from .config import CONFIG_DIR, ROOT

if TYPE_CHECKING:
    from .engine import Engine

log = logging.getLogger(__name__)
CORPUS_FILE = CONFIG_DIR / "lecture.txt"
SESSIONS_DIR = ROOT / "data" / "lecture"
_lock = None   # créé à la demande (ui.SingleWindow)
END_SILENCE_S = 1.2        # silence après la phrase entendue en entier avant de passer à la suite
LONG_SILENCE_S = 4.0       # silence au-delà duquel on passe même si la phrase semble incomplète


def load_corpus(path=CORPUS_FILE) -> list[dict]:
    items = []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        lire, _, attendu = line.partition("|")
        lire, attendu = lire.strip(), attendu.strip() or lire.strip()
        items.append({"lire": lire, "attendu": attendu})
    return items


def run_analysis(session_dir) -> None:
    """Lance l'analyse dans un processus séparé (ne bloque pas la dictée)."""
    exe = sys.executable
    flags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
    subprocess.Popen([exe, "-m", "vocea.evaluation", str(session_dir)], cwd=str(ROOT), creationflags=flags)


def latest_session():
    if not SESSIONS_DIR.exists():
        return None
    dirs = sorted(d for d in SESSIONS_DIR.iterdir() if (d / "session.jsonl").exists())
    return dirs[-1] if dirs else None


def open_reading(engine: "Engine") -> None:
    global _lock
    from . import ui as _ui
    if _lock is None:
        _lock = _ui.SingleWindow()
    if not _lock.acquire():
        return
    from . import ui

    def build(master):
        try:
            _build(master, engine)
        except Exception:
            _lock.release()
            raise

    ui.run(build)


def _build(master, engine: "Engine") -> None:
    import tkinter as tk
    from tkinter import ttk

    corpus = load_corpus()
    session = SESSIONS_DIR / datetime.now().strftime("%Y%m%d_%H%M%S")
    session.mkdir(parents=True, exist_ok=True)
    (session / "corpus.txt").write_text(CORPUS_FILE.read_text(encoding="utf-8-sig"), encoding="utf-8")

    q: "queue.Queue[tuple]" = queue.Queue()
    st = {"i": 0, "segs": [], "texts": [], "last": 0.0, "paused": False, "done": 0, "open": True}

    from . import ui
    root = tk.Toplevel(master)
    ui.prepare(root)
    root.title("Vocea — Lecture guidée")
    root.attributes("-topmost", True)
    root.geometry("+80+80")
    pad = {"padx": 16, "pady": 6}

    progress = tk.StringVar()
    ttk.Label(root, textvariable=progress).grid(row=0, column=0, sticky="w", **pad)
    sentence = tk.StringVar()
    ttk.Label(root, textvariable=sentence, font=("Segoe UI", 20), wraplength=1400, justify="left",
              anchor="w").grid(row=1, column=0, sticky="we", padx=16, pady=14)
    status = tk.StringVar()
    ttk.Label(root, textvariable=status, font=("Segoe UI", 11, "bold")).grid(row=2, column=0, sticky="w", **pad)
    heard = tk.StringVar()
    ttk.Label(root, textvariable=heard, wraplength=1400).grid(row=3, column=0, sticky="w", **pad)
    bar = ttk.Frame(root)
    bar.grid(row=4, column=0, sticky="we", padx=16, pady=12)
    redo = ttk.Button(bar, text="Recommencer la phrase")
    skip = ttk.Button(bar, text="Phrase suivante")
    pause = ttk.Button(bar, text="Pause")
    finish = ttk.Button(bar, text="Terminer et analyser")
    for b in (redo, skip, pause, finish):
        b.pack(side="left", padx=4)

    def show():
        i = st["i"]
        if i >= len(corpus):
            return
        progress.set(f"Phrase {i + 1} / {len(corpus)}   —   lisez à voix haute, naturellement")
        sentence.set(corpus[i]["lire"])
        status.set("J'écoute…" if not st["paused"] else "En pause")
        heard.set("")

    def reset_sentence():
        st["segs"], st["texts"], st["last"] = [], [], 0.0
        show()

    def save_sentence():
        i = st["i"]
        audio = np.concatenate(st["segs"])
        name = f"{i + 1:02d}.wav"
        with wave.open(str(session / name), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(16000)
            w.writeframes((np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes())
        rec = dict(corpus[i], n=i + 1, fichier=name, direct=st["texts"])
        with open(session / "session.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        st["done"] += 1

    def next_sentence():
        st["i"] += 1
        if st["i"] >= len(corpus):
            end()
            return
        reset_sentence()

    def on_segment(audio, text):
        q.put((audio, text))

    def poll():
        try:
            while True:
                audio, text = q.get_nowait()
                if st["paused"] or st["i"] >= len(corpus):
                    continue
                st["segs"].append(audio)
                st["texts"].append(text)
                st["last"] = time.time()
                heard.set("Compris : " + " ".join(st["texts"]))
                status.set("…")
        except queue.Empty:
            pass
        speaking = bool(engine.audio and engine.audio.speaking)
        if st["segs"] and not speaking and st["i"] < len(corpus):
            silence = time.time() - st["last"]
            expected = max(len(corpus[st["i"]]["lire"].split()), 1)
            heard_n = len(" ".join(st["texts"]).split())
            # on attend d'avoir entendu l'essentiel de la phrase (une pause au milieu ne coupe plus)
            complete = heard_n >= 0.7 * expected
            if (complete and silence >= END_SILENCE_S) or silence >= LONG_SILENCE_S:
                save_sentence()
                status.set("Enregistré ✓")
                next_sentence()
            elif not complete and silence >= END_SILENCE_S:
                status.set("Continuez… (ou « Phrase suivante »)")
        if st["open"]:
            root.after(100, poll)

    def toggle_pause():
        st["paused"] = not st["paused"]
        if st["paused"]:
            engine.stop_learning()
            pause.config(text="Reprendre")
        else:
            engine.start_learning(on_segment)
            pause.config(text="Pause")
        reset_sentence()

    def close():
        if st["open"]:
            st["open"] = False
            engine.stop_learning()
            _lock.release()
            root.destroy()

    def end():
        engine.stop_learning()
        if st["done"] and not st.get("analysing"):
            st["analysing"] = True
            sentence.set("Merci ! Analyse en cours…\nLe rapport s'ouvrira dans votre navigateur (1 à 3 minutes).")
            progress.set(f"{st['done']} phrases enregistrées dans data/lecture/{session.name}")
            status.set("")
            heard.set("")
            for b in (redo, skip, pause, finish):
                b.config(state="disabled")
            run_analysis(session)
            root.after(6000, close)
        else:
            close()

    def manual_next():
        if st["segs"]:
            save_sentence()
        next_sentence()

    redo.config(command=reset_sentence)
    skip.config(command=manual_next)
    pause.config(command=toggle_pause)
    finish.config(command=end)
    root.protocol("WM_DELETE_WINDOW", end)

    engine.start_learning(on_segment)
    show()
    root.after(100, poll)
