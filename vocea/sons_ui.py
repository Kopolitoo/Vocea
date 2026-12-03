"""Fenêtre « Apprendre un son » : un mot court (« pam ») ou un bruit (bip, note à la bouche,
claquement de consonne) dit 8 à 10 fois, qui lancera ensuite une commande.

Grands boutons (clic au regard). Pendant l'enregistrement, chaque son entendu devient une
prise (Whisper n'est pas utilisé). « Essayer » dit quel son appris est reconnu, sans rien lancer.
Supprimer un son demande une confirmation : bouton, ou « valider » / « je confirme » à la voix.
"""
from __future__ import annotations

import logging
import queue
import threading
from typing import TYPE_CHECKING

from . import ui
from .collecte_ui import VALIDER, _center, _clear_hooks, _play, _set_hooks, _styles

if TYPE_CHECKING:
    from .engine import Engine

log = logging.getLogger(__name__)
_lock = None
CONFIRMER = VALIDER + ["je confirme", "confirmer"]


def command_choices(engine: "Engine") -> list[str]:
    """Les commandes qu'un son peut lancer : les vôtres, celles de Vocea, la ponctuation."""
    out = set(engine.cfg.all_command_phrases()) | set(engine.cfg.system_phrases())
    if engine.text is not None:
        out |= set(engine.text.punct_phrases)
    return sorted(out)


def describe(sound: dict) -> str:
    n = len(sound["prises"])
    return f"{sound['nom']}  →  {sound['commande']}   ({n} prise{'s' if n > 1 else ''})"


def open_sounds(engine: "Engine") -> None:
    global _lock
    if _lock is None:
        _lock = ui.SingleWindow()
    if not _lock.acquire():
        return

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

    s = ui.scale()
    bank = engine.sons
    scfg = engine.cfg.section("sons_appris")
    q: "queue.Queue" = queue.Queue()
    st = {"mode": None, "open": True, "target": int(scfg.get("prises", 10)), "count": 0, "confirm": False,
          "last_audio": None}

    top = tk.Toplevel(master)
    ui.prepare(top)
    _styles(top)
    top.title("Vocea — Apprendre un son")
    top.attributes("-topmost", True)
    frame = ttk.Frame(top, padding=int(20 * s))
    frame.pack(fill="both", expand=True)

    ttk.Label(frame, text="Sons appris (cliquez pour en choisir un) :", font=("Segoe UI", 13)).pack(anchor="w")
    box = ttk.Frame(frame)
    box.pack(fill="both", expand=True, pady=(int(4 * s), int(10 * s)))
    lb = tk.Listbox(box, height=5, width=52, activestyle="none", exportselection=False,
                    **{**ui.text_options(listbox=True), "font": ("Segoe UI", 15)})
    bar = tk.Scrollbar(box, command=lb.yview, width=int(28 * s))
    lb.configure(yscrollcommand=bar.set)
    lb.pack(side="left", fill="both", expand=True)
    bar.pack(side="right", fill="y")

    form = ttk.Frame(frame)
    form.pack(fill="x")
    ttk.Label(form, text="Nom du son :", font=("Segoe UI", 13)).grid(row=0, column=0, sticky="w")
    name_var = tk.StringVar(top)
    ttk.Entry(form, textvariable=name_var, font=("Segoe UI", 15), width=22).grid(
        row=0, column=1, sticky="we", padx=(int(8 * s), 0), pady=int(4 * s), ipady=int(4 * s))
    ttk.Label(form, text="Commande lancée :", font=("Segoe UI", 13)).grid(row=1, column=0, sticky="w")
    cmd_cb = ui.combobox(form, values=command_choices(engine), editable=True, font=("Segoe UI", 15), width=30)
    cmd_cb.grid(row=1, column=1, sticky="we", padx=(int(8 * s), 0), pady=int(4 * s), ipady=int(4 * s))
    form.columnconfigure(1, weight=1)
    ttk.Label(frame, text="Exemples : « pam » → pam, un bip → tape entrée, un claquement de langue → annuler.",
              style="Muted.TLabel", font=("Segoe UI", 11)).pack(anchor="w", pady=(int(2 * s), 0))

    status = tk.StringVar(top, value="Écrivez un nom (ou choisissez un son), la commande, puis « Enregistrer ».")
    ttk.Label(frame, textvariable=status, font=("Segoe UI", 16, "bold"), wraplength=int(780 * s)).pack(
        anchor="w", pady=(int(12 * s), int(12 * s)))

    row = ttk.Frame(frame)
    row.pack(fill="x")
    rec_btn = ttk.Button(row, text="Enregistrer", style="BigAccent.TButton")
    rec_btn.pack(side="left")
    try_btn = ttk.Button(row, text="Essayer", style="Big.TButton")
    try_btn.pack(side="left", padx=(int(12 * s), 0))
    undo_btn = ttk.Button(row, text="Effacer la dernière prise", style="Big.TButton")
    undo_btn.pack(side="left", padx=(int(12 * s), 0))
    row2 = ttk.Frame(frame)
    row2.pack(fill="x", pady=(int(12 * s), 0))
    play_btn = ttk.Button(row2, text="Réécouter", style="Big.TButton")
    play_btn.pack(side="left")
    del_btn = ttk.Button(row2, text="Supprimer ce son", style="Big.TButton")
    del_btn.pack(side="left", padx=(int(12 * s), 0))
    ttk.Button(row2, text="Fermer", style="Big.TButton", command=lambda: close()).pack(side="right")
    ttk.Label(frame, text="Conseil : 8 à 10 prises, avec une petite pause entre chacune, à la voix "
                          "que vous aurez en l'utilisant (y compris fatiguée).",
              style="Muted.TLabel", font=("Segoe UI", 11), wraplength=int(780 * s)).pack(
        anchor="w", pady=(int(12 * s), 0))

    def refresh_list(select: str | None = None):
        lb.delete(0, "end")
        for i, snd in enumerate(bank.sounds):
            lb.insert("end", describe(snd))
            if select and snd["nom"] == select:
                lb.selection_set(i)
                lb.see(i)

    def chosen(_e=None):
        sel = lb.curselection()
        if sel and sel[0] < len(bank.sounds):
            snd = bank.sounds[sel[0]]
            name_var.set(snd["nom"])
            cmd_cb.set(snd["commande"])
            cancel_confirm()

    def listen(mode: str):
        st["mode"] = mode
        engine.start_learning(lambda audio, heard: q.put(audio), transcribe=False)

    def stop(msg: str | None = None):
        if st["mode"]:
            engine.stop_learning()
        st["mode"] = None
        rec_btn.config(text="Enregistrer")
        try_btn.config(text="Essayer")
        if msg:
            status.set(msg)

    def record():
        if st["mode"] == "rec":
            stop(f"Arrêté : {st['count']} prise(s) enregistrée(s).")
            return
        stop()
        nom = name_var.get().strip()
        if not nom:
            status.set("Écrivez d'abord le nom du son (par exemple « pam » ou « bip »).")
            return
        cmd = cmd_cb.get().strip() or nom
        cmd_cb.set(cmd)
        bank.set_sound(nom, cmd)
        refresh_list(nom)
        st["count"] = 0
        listen("rec")
        rec_btn.config(text="Arrêter")
        status.set(f"Faites le son « {nom} » ({1}/{st['target']})…")

    def try_it():
        if st["mode"] == "try":
            stop("Essai arrêté.")
            return
        stop()
        if not bank.sounds:
            status.set("Aucun son appris pour l'instant.")
            return
        listen("try")
        try_btn.config(text="Arrêter l'essai")
        status.set("Faites un son : Vocea dit lequel il reconnaît (sans rien lancer)…")

    def undo():
        nom = name_var.get().strip()
        if nom and bank.remove_last_take(nom):
            st["count"] = max(0, st["count"] - 1)
            refresh_list(nom)
            status.set(f"Dernière prise de « {nom} » effacée.")
        else:
            status.set("Aucune prise à effacer pour ce son.")

    def play():
        if st["last_audio"] is not None:
            _play(st["last_audio"])

    def cancel_confirm():
        if st["confirm"]:
            st["confirm"] = False
            _clear_hooks(engine, (CONFIRMER,))
            del_btn.config(text="Supprimer ce son", style="Big.TButton")

    def delete():
        nom = name_var.get().strip()
        snd = bank.get(nom) if nom else None
        if snd is None:
            status.set("Choisissez d'abord un son dans la liste.")
            return
        if not st["confirm"]:
            st["confirm"] = True
            del_btn.config(text="Confirmer la suppression", style="BigAccent.TButton")
            _set_hooks(engine, {tuple(CONFIRMER): lambda: ui.run(lambda m: delete())})
            status.set(f"Supprimer « {snd['nom']} » et ses prises ? Cliquez encore, ou dites « je confirme ».")
            top.after(10000, cancel_confirm)
            return
        cancel_confirm()
        stop()
        bank.remove_sound(snd["nom"])
        refresh_list()
        name_var.set("")
        status.set(f"« {snd['nom']} » est oublié.")

    def poll():
        try:
            while True:
                audio = q.get_nowait()
                st["last_audio"] = audio
                if st["mode"] == "rec":
                    nom = name_var.get().strip()
                    if bank.add_take(nom, audio) is None:
                        status.set("Son trop court ou trop faible, refaites-le.")
                        continue
                    st["count"] += 1
                    refresh_list(nom)
                    if st["count"] >= st["target"]:
                        stop(f"Terminé : « {nom} » a {len(bank.get(nom)['prises'])} prises. "
                             "Cliquez sur « Essayer » pour vérifier.")
                    else:
                        status.set(f"Encore ! ({st['count'] + 1}/{st['target']})")
                elif st["mode"] == "try":
                    hit = bank.match(audio, seuil=float(scfg.get("seuil", 0.2)))
                    last = bank.last
                    log.info("Essayer un son : %s", {k: (round(v, 3) if isinstance(v, float) else v)
                                                     for k, v in (last or {}).items()} or "rien")
                    if hit:
                        status.set(f"Reconnu : « {hit['nom']} » → {hit['commande']}   "
                                   f"(distance {hit['distance']:.2f}). Refaites un son, ou « Arrêter l'essai ».")
                    elif last:
                        status.set(f"Pas reconnu. Le plus proche : « {last['nom']} » (distance "
                                   f"{last['distance']:.2f}, il faut moins de {float(scfg.get('seuil', 0.2)):.2f} "
                                   f"et nettement moins que « {last.get('rival', '')} » à "
                                   f"{last['suivant']:.2f}).")
                    else:
                        status.set("Pas reconnu (son trop court, trop long, ou pas assez de prises).")
        except queue.Empty:
            pass
        if st["open"]:
            top.after(100, poll)

    def close():
        if not st["open"]:
            return
        st["open"] = False
        stop()
        cancel_confirm()
        _lock.release()
        try:
            top.destroy()
        except Exception:
            pass

    def reload():
        try:
            bank.load()       # vos derniers enregistrements de « Enregistrer des phrases » aussi
        except Exception:
            log.exception("Sons appris : rechargement")
        ui.run(lambda m: refresh_list() if st["open"] else None)

    rec_btn.config(command=record)
    try_btn.config(command=try_it)
    undo_btn.config(command=undo)
    play_btn.config(command=play)
    del_btn.config(command=delete)
    lb.bind("<<ListboxSelect>>", chosen)
    top.protocol("WM_DELETE_WINDOW", close)
    top.bind("<Escape>", lambda e: close())
    refresh_list()
    threading.Thread(target=reload, name="sons-appris", daemon=True).start()
    _center(top)
    top.after(100, poll)
