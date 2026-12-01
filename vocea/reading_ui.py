"""Fenêtre « Lecture guidée » : on lit des phrases pièges, Vocea enregistre (sans rien taper
ni exécuter), puis une analyse compare le texte d'origine à ce qui a été compris."""
from __future__ import annotations

import json
import logging
import math
import queue
import re
import subprocess
import sys
import time
import wave
from collections import Counter
from datetime import datetime
from typing import TYPE_CHECKING

import numpy as np

from .config import CONFIG_DIR, ROOT, normalize_phrase

if TYPE_CHECKING:
    from .engine import Engine

log = logging.getLogger(__name__)
CORPUS_FILE = CONFIG_DIR / "lecture.txt"
SESSIONS_DIR = ROOT / "data" / "lecture"
_lock = None   # créé à la demande (ui.SingleWindow)
END_SILENCE_S = 1.2        # silence après la phrase entendue en entier avant de passer à la suite
# Phrase incomplète : on attend la suite. Avant, on passait après 4 s : une pause au milieu d'une
# phrase décalait toute la lecture d'une phrase (session du 27/11/2026).
LONG_SILENCE_S = 20.0
COMPLETE_COVERAGE = 0.6    # part des mots de la phrase retrouvés dans ce qui a été compris
COMPLETE_LENGTH = 0.9      # ou autant de mots compris (voix difficile : mots mal reconnus)
MIN_COVERAGE_LENGTH = 0.3  # le critère « autant de mots » demande au moins ça de mots justes
FULL_COVERAGE = 0.9        # presque tout entendu : fini même si le dernier mot est mal reconnu
# L'essentiel entendu mais pas la fin : pause à une virgule ? On attend un peu plus. Le 01/12,
# « … une colonne » puis une pause : « et vous enregistrez » était parti dans la phrase suivante.
MID_SILENCE_S = 4.0
COUNTDOWN_S = 3            # pause avant chaque phrase (reglages.yaml : lecture → decompte_s)

# Commandes vocales pendant la lecture (rien d'autre n'est exécuté). Reconnues dans une phrase
# courte qui contient le mot clé : Whisper écrit « On va recommencer la phrase », « A recommencer
# la phrase »… (lecture du 01/12/2026).
VOICE_MAX_WORDS = 5
VOICE_ACTIONS = [
    ("recommencer", re.compile(r"\brecommen\w*|^encore$|^efface ça$")),
    ("precedente", re.compile(r"\bpr[ée]c[ée]dente?\b|^(retour|revenir|reviens|en arri[eè]re|retour en arri[eè]re)$")),
    ("suivante", re.compile(r"\bsuivante\b")),
    ("terminer", re.compile(r"\btermin\w* (la lecture|et analyser)")),
]


def voice_action(text: str, expected: str = "") -> str | None:
    """Commande dite pendant la lecture, ou None (phrase à lire, trop longue…)."""
    norm = normalize_phrase(text)
    if not norm or len(norm.split()) > VOICE_MAX_WORDS or norm in normalize_phrase(expected):
        return None
    for name, rx in VOICE_ACTIONS:
        if rx.search(norm):
            return name
    return None


def is_noise(text: str, expected: str = "") -> bool:
    """Texte inventé par Whisper sur un bruit (« Merci d'avoir regardé cette vidéo ! »)."""
    from .textproc import TextProcessor
    return TextProcessor.is_hallucination(text) and coverage(text, expected) < 0.5


def load_corpus(path=None) -> list[dict]:
    items = []
    for line in (path or CORPUS_FILE).read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        lire, _, attendu = line.partition("|")
        lire, attendu = lire.strip(), attendu.strip() or lire.strip()
        items.append({"lire": lire, "attendu": attendu})
    return items


def _words(s: str) -> list[str]:
    s = s.replace("’", "'").lower()
    return re.findall(r"[\w'%€-]+", s)


def reached(expected: list[str], heard: list[str]) -> int:
    """Jusqu'où dans la phrase attendue ce qui a été compris est arrivé (nombre de mots), en comparant
    les deux textes dans l'ordre. À égalité, le plus loin. Un mot répété (« ouvrez les guillemets…
    fermez les guillemets ») ne fait plus croire que la fin a été lue (lecture du 01/12/2026, 20 h 48)."""
    n, m = len(expected), len(heard)
    prev = list(range(m + 1))                 # distance entre expected[:0] et heard[:j]
    best_i, best_d = 0, prev[m]
    for i in range(1, n + 1):
        cur = [i] + [0] * m
        for j in range(1, m + 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (expected[i - 1] != heard[j - 1]))
        prev = cur
        if cur[m] <= best_d:
            best_i, best_d = i, cur[m]
    return best_i


def coverage(heard: str, expected: str) -> float:
    """Part des mots attendus retrouvés dans le texte compris (dans n'importe quel ordre)."""
    exp, got = Counter(_words(expected)), Counter(_words(heard))
    n = sum(exp.values())
    return sum(min(c, got[w]) for w, c in exp.items()) / n if n else 1.0


class ReadingTracker:
    """Rattache chaque prise de parole à la bonne phrase et décide quand passer à la suivante.

    `save(index, segments, textes)` enregistre une phrase. Une pause au milieu d'une phrase ne fait
    plus avancer : on attend la suite, sauf si ce qui est dit est déjà la phrase suivante."""

    def __init__(self, corpus: list[dict], save, clock=time.time, unsave=None, countdown_s: float = 0.0) -> None:
        self.corpus, self.save, self.clock = corpus, save, clock
        self.unsave = unsave or (lambda i: None)
        self.countdown_s = countdown_s      # pause avant chaque phrase : respirer, savoir quand parler
        self.i = 0
        self.saved_idx: set[int] = set()
        self.reset()
        self.start_countdown()

    def start_countdown(self) -> None:
        self.ready_at = self.clock() + self.countdown_s

    def countdown_left(self) -> float:
        """Secondes avant de pouvoir parler (0 : à vous)."""
        return max(0.0, self.ready_at - self.clock())

    @property
    def saved(self) -> int:
        return len(self.saved_idx)

    @property
    def done(self) -> bool:
        return self.i >= len(self.corpus)

    @property
    def expected(self) -> str:
        return self.corpus[self.i]["lire"] if not self.done else ""

    @property
    def heard(self) -> str:
        return " ".join(self.texts)

    def reset(self) -> None:
        self.segs: list = []
        self.texts: list[str] = []
        self.last = 0.0

    def _end_heard(self) -> bool:
        """Ce qui a été compris arrive-t-il jusqu'à la fin de la phrase (mots dans l'ordre) ?"""
        exp = _words(self.expected)
        return not exp or reached(exp, _words(self.heard)) >= len(exp)

    def mostly(self) -> bool:
        """L'essentiel de la phrase a été entendu."""
        heard, exp = self.heard, self.expected
        cov = coverage(heard, exp)
        # assez de mots compris, mais seulement si une partie au moins correspond : sinon
        # « D'accord, fermez les guillemets » passait pour « C'est incroyable point d'exclamation »
        return cov >= COMPLETE_COVERAGE or (cov >= MIN_COVERAGE_LENGTH
                                            and len(_words(heard)) >= COMPLETE_LENGTH * max(len(_words(exp)), 1))

    def complete(self) -> bool:
        """Phrase finie : presque tout entendu, ou l'essentiel et sa fin."""
        return coverage(self.heard, self.expected) >= FULL_COVERAGE or (self.mostly() and self._end_heard())

    def _starts_next(self, text: str) -> bool:
        """Ce qui vient d'être dit est-il déjà la phrase suivante (le reste de celle-ci sauté) ?"""
        if self.i + 1 >= len(self.corpus) or not self.texts:
            return False
        seg = _words(text)
        if len(seg) < 2:
            return False
        rest = Counter(_words(self.expected)) - Counter(_words(self.heard))
        nxt = Counter(_words(self.corpus[self.i + 1]["lire"]))
        in_rest = sum(min(c, rest[w]) for w, c in Counter(seg).items()) / len(seg)
        in_next = sum(min(c, nxt[w]) for w, c in Counter(seg).items()) / len(seg)
        return in_next >= 0.6 and in_next >= in_rest + 0.3

    def next(self) -> str:
        """Enregistre la phrase en cours (s'il y a du son) et passe à la suivante."""
        if self.segs and not self.done:
            self.save(self.i, self.segs, self.texts)
            self.saved_idx.add(self.i)
        self.i += 1
        self.reset()
        self.start_countdown()
        return "fini" if self.done else "suivante"

    def previous(self) -> str:
        """Revient à la phrase précédente (un bruit a fait passer) : elle est effacée et à relire."""
        if self.done:
            self.i = len(self.corpus)
        if self.i > 0:
            self.i -= 1
            if self.i in self.saved_idx:
                self.unsave(self.i)
                self.saved_idx.discard(self.i)
        self.reset()
        self.start_countdown()
        return "precedente"

    def add(self, audio, text: str) -> str:
        """Une prise de parole. Renvoie : « suivante », « recommencer », « precedente », « terminer »
        (dits à la voix), « bruit » ou « attente » (ignoré : bruit, ou dit pendant le décompte),
        « suite_detectee » (la phrase suivante a commencé), « ajoute » ou « fini »."""
        if self.done:
            return "fini"
        action = voice_action(text, self.expected)
        if action == "suivante":
            return self.next()
        if action == "recommencer":
            self.reset()
            self.start_countdown()
            return action
        if action == "precedente":
            return self.previous()
        if action:
            return action
        if self.countdown_left() > 0:
            log.info("Lecture : « %s » ignoré (décompte en cours)", text)
            return "attente"
        if is_noise(text, self.expected):
            log.info("Lecture : « %s » ignoré (bruit)", text)
            return "bruit"
        status = "ajoute"
        if self._starts_next(text):
            log.info("Lecture : « %s » est déjà la phrase suivante", text)
            self.next()
            status = "suite_detectee"
        self.segs.append(audio)
        self.texts.append(text)
        self.last = self.clock()
        return status

    def tick(self, speaking: bool = False) -> str:
        """Appelé régulièrement : « enregistre » (phrase finie, on passe), « continuez »
        (phrase incomplète, on attend), « fini » ou « »."""
        if self.done or not self.segs or speaking:
            return ""
        silence = self.clock() - self.last
        wait = END_SILENCE_S if self.complete() else (MID_SILENCE_S if self.mostly() else LONG_SILENCE_S)
        if silence >= wait:
            return "fini" if self.next() == "fini" else "enregistre"
        if silence >= END_SILENCE_S:
            return "continuez"
        return ""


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


def save_wav(path, segs) -> None:
    audio = np.concatenate(segs)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes((np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes())


def _build(master, engine: "Engine") -> None:
    import tkinter as tk
    from tkinter import ttk

    from . import ui

    corpus = load_corpus()
    session = SESSIONS_DIR / datetime.now().strftime("%Y%m%d_%H%M%S")
    session.mkdir(parents=True, exist_ok=True)
    (session / "corpus.txt").write_text(CORPUS_FILE.read_text(encoding="utf-8-sig"), encoding="utf-8")

    q: "queue.Queue[tuple]" = queue.Queue()
    st = {"paused": False, "open": True}

    def save(i, segs, texts):
        name = f"{i + 1:02d}.wav"
        save_wav(session / name, segs)
        rec = dict(corpus[i], n=i + 1, fichier=name, direct=list(texts))
        with open(session / "session.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    def unsave(i):
        """Efface la phrase i déjà enregistrée (son et ligne de session.jsonl)."""
        name = f"{i + 1:02d}.wav"
        try:
            (session / name).unlink()
        except OSError:
            pass
        path = session / "session.jsonl"
        if path.exists():
            keep = [l for l in path.read_text(encoding="utf-8").splitlines()
                    if l and json.loads(l).get("n") != i + 1]
            path.write_text("".join(l + "\n" for l in keep), encoding="utf-8")

    cfg = getattr(engine, "cfg", None)
    countdown = float((cfg.section("lecture") if cfg else {}).get("decompte_s", COUNTDOWN_S))
    tracker = ReadingTracker(corpus, save, unsave=unsave, countdown_s=countdown)

    s = ui.scale()
    root = tk.Toplevel(master)
    ui.prepare(root)
    root.title("Vocea — Lecture guidée")
    root.attributes("-topmost", True)
    root.geometry("+80+80")
    st_ = ttk.Style(root)
    st_.configure("Big.TButton", font=("Segoe UI", 15), padding=(int(22 * s), int(14 * s)))
    st_.configure("Wait.TLabel", font=("Segoe UI", 26, "bold"), foreground="#d97706")
    st_.configure("Go.TLabel", font=("Segoe UI", 26, "bold"), foreground="#16a34a")
    pad = {"padx": 16, "pady": 6}

    progress = tk.StringVar(root)
    ttk.Label(root, textvariable=progress).grid(row=0, column=0, sticky="w", **pad)
    sentence = tk.StringVar(root)
    ttk.Label(root, textvariable=sentence, font=("Segoe UI", 20), wraplength=1400, justify="left",
              anchor="w").grid(row=1, column=0, sticky="we", padx=16, pady=14)
    cue_row = ttk.Frame(root)
    cue_row.grid(row=2, column=0, sticky="we", padx=16, pady=(0, 4))
    cue = tk.StringVar(root)
    cue_label = ttk.Label(cue_row, textvariable=cue, style="Wait.TLabel", width=16)
    cue_label.pack(side="left")
    ttk.Label(cue_row, text="Pause avant chaque phrase :").pack(side="left", padx=(24, 6))
    ttk.Button(cue_row, text="−", width=3, style="Big.TButton", command=lambda: set_countdown(-1)).pack(side="left")
    countdown_var = tk.StringVar(root, value=f"{tracker.countdown_s:g} s")
    ttk.Label(cue_row, textvariable=countdown_var, font=("Segoe UI", 15, "bold"), width=5,
              anchor="center").pack(side="left")
    ttk.Button(cue_row, text="+", width=3, style="Big.TButton", command=lambda: set_countdown(1)).pack(side="left")
    status = tk.StringVar(root)
    ttk.Label(root, textvariable=status, font=("Segoe UI", 12, "bold")).grid(row=6, column=0, sticky="w", **pad)
    heard = tk.StringVar(root)
    ttk.Label(root, textvariable=heard, wraplength=1400).grid(row=3, column=0, sticky="w", **pad)
    bar = ttk.Frame(root)
    bar.grid(row=4, column=0, sticky="we", padx=16, pady=12)
    back = ttk.Button(bar, text="◀ Phrase précédente", style="Big.TButton")
    redo = ttk.Button(bar, text="Recommencer", style="Big.TButton")
    skip = ttk.Button(bar, text="Phrase suivante ▶", style="Big.TButton")
    pause = ttk.Button(bar, text="Pause", style="Big.TButton")
    finish = ttk.Button(bar, text="Terminer et analyser", style="Big.TButton")
    for b in (back, redo, skip, pause, finish):
        b.pack(side="left", padx=6)
    ttk.Label(root, style="Muted.TLabel", text="À la voix : « suivante », « recommence », « retour » "
              "(phrase précédente), « terminer la lecture ». Une pause au milieu d'une phrase ne fait pas "
              "passer à la suivante.").grid(row=5, column=0, sticky="w", **pad)

    def show_cue():
        left = tracker.countdown_left()
        if st["paused"] or tracker.done:
            cue.set("")
        elif left > 0:
            cue.set(f"Attendez… {math.ceil(left)}")
            cue_label.configure(style="Wait.TLabel")
        else:
            cue.set("À vous !")
            cue_label.configure(style="Go.TLabel")

    def set_countdown(delta: int):
        tracker.countdown_s = min(10.0, max(0.0, tracker.countdown_s + delta))
        countdown_var.set(f"{tracker.countdown_s:g} s")
        try:
            from .config import set_setting
            set_setting("lecture", "decompte_s", int(tracker.countdown_s))
        except Exception:
            log.exception("Réglage du décompte non enregistré")

    def show():
        if tracker.done:
            return
        progress.set(f"Phrase {tracker.i + 1} / {len(corpus)}   —   lisez à voix haute, naturellement")
        sentence.set(tracker.expected)
        status.set("J'écoute…" if not st["paused"] else "En pause")
        heard.set("Compris : " + tracker.heard if tracker.texts else "")

    def on_segment(audio, text):
        q.put((audio, text))

    def poll():
        try:
            while True:
                audio, text = q.get_nowait()
                if st["paused"] or tracker.done:
                    continue
                res = tracker.add(audio, text)
                if res == "terminer":
                    end()
                    return
                if res == "fini":
                    end()
                    return
                show()
                if res == "ajoute":
                    status.set("…")
                elif res == "precedente":
                    status.set("Retour à la phrase précédente : relisez-la")
                elif res == "recommencer":
                    status.set("On recommence la phrase")
                elif res == "bruit":
                    status.set("Bruit ignoré")
                elif res == "attente":
                    status.set("Ignoré : attendez la fin du décompte")
                elif res == "suite_detectee":
                    status.set("Phrase précédente enregistrée ✓ (vous étiez déjà à la suivante)")
        except queue.Empty:
            pass
        res = tracker.tick(bool(engine.audio and engine.audio.speaking))
        if res == "fini":
            end()
            return
        if res == "enregistre":
            show()
            status.set("Enregistré ✓")
        elif res == "continuez":
            status.set("Continuez… (ou « phrase suivante »)")
        show_cue()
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
        tracker.reset()
        show()

    def close():
        if st["open"]:
            st["open"] = False
            engine.stop_learning()
            _lock.release()
            root.destroy()

    def end():
        engine.stop_learning()
        if tracker.segs and not tracker.done:      # la phrase en cours, si elle a été lue
            tracker.next()
        if tracker.saved and not st.get("analysing"):
            st["analysing"] = True
            sentence.set("Merci ! Analyse en cours…\nLe rapport s'ouvrira dans votre navigateur (1 à 3 minutes).")
            progress.set(f"{tracker.saved} phrases enregistrées dans data/lecture/{session.name}")
            status.set("")
            heard.set("")
            for b in (back, redo, skip, pause, finish):
                b.config(state="disabled")
            run_analysis(session)
            root.after(6000, close)
        else:
            close()

    def manual_next():
        if tracker.next() == "fini":
            end()
        else:
            show()

    def manual_redo():
        tracker.reset()
        show()

    def manual_back():
        tracker.previous()
        show()
        status.set("Retour à la phrase précédente : relisez-la")

    back.config(command=manual_back)
    redo.config(command=manual_redo)
    skip.config(command=manual_next)
    pause.config(command=toggle_pause)
    finish.config(command=end)
    root.protocol("WM_DELETE_WINDOW", end)

    engine.start_learning(on_segment)
    show()
    root.after(100, poll)
