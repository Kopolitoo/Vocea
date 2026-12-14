"""Fenêtre « Commandes et vocabulaire » : édition graphique de vos commandes et de votre vocabulaire."""
from __future__ import annotations

import logging
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import TYPE_CHECKING

from . import ui
from .config import MACROS_DIR, normalize_phrase, strip_accents
from .variables import action_par_defaut
from .editor_model import (MOUSE_KINDS, STEP_TYPES, SYSTEM_ACTIONS, Command, CommandStore, VocabStore, Word,
                           summarize)

if TYPE_CHECKING:
    from .engine import Engine

log = logging.getLogger(__name__)
_window: "EditorWindow | None" = None
ALL_APPS = "Toutes les applications"


SHOW_ALL, SHOW_ON, SHOW_OFF = "Toutes", "Actives seulement", "Désactivées seulement"
SHOW_CHOICES = [SHOW_ALL, SHOW_ON, SHOW_OFF]
ORIGIN_ALL, ORIGIN_MINE, ORIGIN_VOCEA = "Toutes", "Les vôtres", "Fournies avec Vocea"
ORIGIN_CHOICES = [ORIGIN_ALL, ORIGIN_MINE, ORIGIN_VOCEA]


def collate(value):
    """Clé de tri à la française : sans accents ni majuscules (« réduire » entre « redémarrer »
    et « rejoue »), puis avec, pour départager."""
    if not isinstance(value, str):
        return (0, value, "")
    low = value.casefold()
    return (1, strip_accents(low).replace("œ", "oe").replace("æ", "ae"), low)


def open_editor(engine: "Engine", tab: str = "commandes") -> None:
    def show(master):
        global _window
        if _window is not None and _window.alive():
            _window.select(tab)
            _window.top.deiconify()
            _window.top.lift()
            _window.top.focus_force()
        else:
            _window = EditorWindow(master, engine)
            _window.select(tab)
            try:
                _window.top.state("zoomed")          # ouverte en grand
            except tk.TclError:
                pass
        _bring_to_front(_window.top)

    ui.run(show)


def jump_to_letter(tree: ttk.Treeview, char: str, label=None) -> str | None:
    """Sélectionne la première ligne dont le texte commence par `char` (sans tenir compte des
    accents ni des majuscules). Si la ligne sélectionnée commence déjà par cette lettre, passe à
    la suivante (comme dans l'Explorateur de Windows). Renvoie l'iid choisi."""
    if not char or not char.isprintable() or char.isspace():
        return None
    key = collate(char)[1]
    label = label or (lambda iid: str((tree.item(iid, "values") or [""])[0]))
    rows = []
    for iid in tree.get_children(""):
        kids = tree.get_children(iid)
        rows += list(kids) if kids else [iid]          # aide-mémoire : les lignes sous chaque thème
    if not rows:
        return None
    sel = tree.selection()
    start = rows.index(sel[0]) + 1 if sel and sel[0] in rows else 0
    for iid in rows[start:] + rows[:start]:
        if collate(label(iid).lstrip("«(<\"' "))[1].startswith(key):
            tree.selection_set(iid)
            tree.focus(iid)
            tree.see(iid)
            return iid
    return None


def bind_letter_jump(tree: ttk.Treeview, label=None) -> None:
    def on_key(e):
        if e.state & 0x4 or e.state & 0x20000:          # Ctrl ou Alt : raccourci, pas une lettre
            return None
        if len(e.char) == 1 and jump_to_letter(tree, e.char, label):
            return "break"
        return None
    tree.bind("<KeyPress>", on_key)


def _bring_to_front(top) -> None:
    """Restaure la fenêtre si elle est réduite et la passe au premier plan, même si une autre
    application est active (Windows refuse sinon : « focus stealing »)."""
    ui.bring_to_front(top)


def _text_colors(listbox: bool = False) -> dict:
    return ui.text_options(listbox)


# ----------------------------------------------------------------- capture de touches
_KEYSYMS = {"Return": "enter", "KP_Enter": "enter", "Escape": "esc", "BackSpace": "backspace", "Delete": "delete",
            "Insert": "insert", "Tab": "tab", "Prior": "pageup", "Next": "pagedown", "Home": "home", "End": "end",
            "Left": "left", "Right": "right", "Up": "up", "Down": "down", "space": "space", "Pause": "pause",
            "Print": "printscreen", "Caps_Lock": "capslock", "App": "apps",
            "colon": ":", "semicolon": ";", "comma": ",", "period": ".", "minus": "-", "plus": "+", "slash": "/",
            "backslash": "\\", "asterisk": "*", "exclam": "!", "equal": "=", "underscore": "_", "apostrophe": "'",
            "quotedbl": '"', "parenleft": "(", "parenright": ")", "less": "<", "greater": ">", "question": "?",
            "dollar": "$", "ampersand": "&", "eacute": "é", "egrave": "è", "agrave": "à", "ccedilla": "ç",
            "ugrave": "ù", "twosuperior": "²", "KP_Add": "plus", "KP_Subtract": "moins"}
_MODIFIER_KEYS = {"Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R", "Win_L", "Win_R",
                  "Meta_L", "Meta_R", "Super_L", "Super_R"}


def key_from_event(e) -> str | None:
    """Événement clavier Tk -> combinaison au format de Vocea (ctrl+shift+s), ou None (modificateur seul)."""
    if e.keysym in _MODIFIER_KEYS:
        return None
    if e.keysym in _KEYSYMS:
        key = _KEYSYMS[e.keysym]
    elif e.keysym.startswith("F") and e.keysym[1:].isdigit():
        key = e.keysym.lower()
    elif len(e.keysym) == 1:
        key = e.keysym.lower()
    elif e.char and e.char.isprintable():
        key = e.char.lower()
    else:
        key = e.keysym.lower()
    mods = []
    if e.state & 0x0004:
        mods.append("ctrl")
    if e.state & 0x20000:
        mods.append("alt")
    # Maj : gardée pour les touches spéciales et les lettres (Maj+Tab, ctrl+shift+s) ; pour un
    # symbole (« ? », « % »), le caractère obtenu contient déjà l'effet de Maj.
    if e.state & 0x0001 and (len(key) > 1 or key.isalpha() or mods):
        mods.append("shift")
    if key == "+" and mods:
        return "+".join(mods) + "++"
    return "+".join(mods + [key])


def capture_keys(parent, callback) -> None:
    top = tk.Toplevel(parent)
    top.title("Capturer une combinaison")
    top.transient(parent)
    top.attributes("-topmost", True)
    top.resizable(False, False)
    ttk.Label(top, text="Appuyez sur la combinaison de touches voulue…", padding=(20, 16, 20, 4)).pack()
    shown = tk.StringVar(value="…")
    ttk.Label(top, textvariable=shown, font=("Segoe UI", 18, "bold"), padding=(20, 4)).pack()
    ttk.Label(top, text="(la touche Windows ne peut pas être capturée : tapez « win+… » à la main)",
              padding=(20, 0, 20, 8)).pack()
    ttk.Button(top, text="Annuler", command=top.destroy).pack(pady=(0, 14))

    def on_key(e):
        combo = key_from_event(e)
        if combo is None:
            return "break"
        shown.set(combo)
        top.after(350, lambda: (callback(combo), top.destroy()))
        return "break"

    top.bind("<KeyPress>", on_key)
    top.grab_set()
    top.focus_force()


# ----------------------------------------------------------------- fenêtre
class EditorWindow:
    def __init__(self, master, engine: "Engine") -> None:
        self.engine = engine
        self.gen = ui.generation
        self.top = tk.Toplevel(master)
        self.top.title("Vocea — Commandes et vocabulaire")
        ui.prepare(self.top, 1400, 800)
        self.top.minsize(int(900 * ui.scale()), int(560 * ui.scale()))
        self.nb = ttk.Notebook(self.top)
        self.nb.pack(fill="both", expand=True, padx=12, pady=12)
        from .aide import AideTab
        self.cmds = CommandsTab(self.nb, self)
        self.vocab = VocabTab(self.nb, self)
        self.aide = AideTab(self.nb, self)
        self.nb.add(self.cmds, text="  Commandes  ")
        self.nb.add(self.vocab, text="  Vocabulaire  ")
        self.nb.add(self.aide, text="  Aide-mémoire  ")
        self.top.protocol("WM_DELETE_WINDOW", self.close)

    def alive(self) -> bool:
        # une fenêtre d'un fil des fenêtres précédent (arrêté) est perdue : on en recrée une
        if self.gen != ui.generation:
            return False
        try:
            return bool(self.top.winfo_exists())
        except Exception:
            return False

    def select(self, tab: str) -> None:
        if tab.startswith("aide"):
            self.aide.refresh()
            self.nb.select(self.aide)
        else:
            self.nb.select(self.vocab if tab.startswith("voc") else self.cmds)

    def close(self) -> None:
        if self.cmds.dirty or self.vocab.dirty:
            r = messagebox.askyesnocancel("Vocea", "Enregistrer les modifications en cours ?", parent=self.top)
            if r is None:
                return
            if r:
                if self.cmds.dirty and not self.cmds.save():
                    return
                if self.vocab.dirty and not self.vocab.save():
                    return
        self.top.destroy()


class _ListPane(ttk.Frame):
    """Base : barre d'outils + liste à gauche + formulaire à droite."""

    def __init__(self, nb, win: EditorWindow) -> None:
        super().__init__(nb, padding=8)
        self.win = win
        self.dirty = False
        self.current = None
        self.by_iid: dict[str, object] = {}
        self.bar = ttk.Frame(self)
        self.bar.pack(fill="x", pady=(0, 8))
        ttk.Label(self.bar, text="Rechercher :").pack(side="left")
        self.v_search = tk.StringVar()
        ttk.Entry(self.bar, textvariable=self.v_search, width=30).pack(side="left", padx=(6, 16))
        self.v_search.trace_add("write", lambda *a: self.refresh())
        paned = ttk.PanedWindow(self, orient="horizontal")
        paned.pack(fill="both", expand=True)
        left = ttk.Frame(paned)
        self.form = ttk.Frame(paned, padding=(16, 0, 0, 0))
        paned.add(left, weight=3)
        paned.add(self.form, weight=2)
        self.paned = paned

        # la liste prend ~60 % de la largeur dès que la fenêtre a sa taille (la poignée reste déplaçable)
        def place_sash(e):
            if e.width > 200:
                paned.sashpos(0, int(e.width * 0.60))
                paned.unbind("<Configure>")

        paned.bind("<Configure>", place_sash)
        self.tree = ttk.Treeview(left, show="headings", selectmode="browse")
        sb = ttk.Scrollbar(left, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="left", fill="y")
        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        bind_letter_jump(self.tree)              # « tape tango » : première commande en T
        self.count = tk.StringVar()
        ttk.Label(self, textvariable=self.count).pack(anchor="w", pady=(6, 0))

    # --- colonnes triables ------------------------------------------------------
    def setup_columns(self, cols: dict, stretch: str) -> None:
        self.cols = cols
        self.sort_col, self.sort_rev = next(iter(cols)), False
        self.tree.configure(columns=list(cols))
        s = ui.scale()
        for c, (title, w) in cols.items():
            self.tree.heading(c, text=title, command=lambda c=c: self.sort_by(c))
            self.tree.column(c, width=int(w * s), minwidth=int(60 * s), stretch=(c == stretch))
        self._update_headings()

    def _update_headings(self) -> None:
        for c, (title, _w) in self.cols.items():
            arrow = (" ▼" if self.sort_rev else " ▲") if c == self.sort_col else ""
            self.tree.heading(c, text=title + arrow)

    def sort_by(self, col: str) -> None:
        self.sort_rev = not self.sort_rev if col == self.sort_col else False
        self.sort_col = col
        self._update_headings()
        self.refresh()
        self._reselect_current()

    def sorted_items(self, items):
        first = next(iter(self.cols))
        return sorted(items, key=lambda o: (collate(self.sort_value(o, self.sort_col)),
                                            collate(self.sort_value(o, first))),
                      reverse=self.sort_rev)

    def sort_value(self, obj, col: str):
        raise NotImplementedError

    def _on_select(self, _e=None) -> None:
        sel = self.tree.selection()
        if not sel:
            return
        obj = self.by_iid.get(sel[0])
        if obj is self.current:
            return
        if self.dirty:
            r = messagebox.askyesnocancel("Vocea", "Enregistrer les modifications en cours ?", parent=self)
            if r is None:
                self._reselect_current()
                return
            if r and not self.save():
                self._reselect_current()
                return
        self.load(obj)

    def _reselect_current(self) -> None:
        for iid, o in self.by_iid.items():
            if o is self.current:
                self.tree.selection_set(iid)
                return

    def mark(self, *_a) -> None:
        self.dirty = True


# ----------------------------------------------------------------- onglet Commandes
class CommandsTab(_ListPane):
    def __init__(self, nb, win) -> None:
        super().__init__(nb, win)
        self.store = CommandStore()
        ttk.Label(self.bar, text="Application :").pack(side="left")
        self.v_filter = tk.StringVar(value=ALL_APPS)
        self.cb_filter = ui.combobox(self.bar, textvariable=self.v_filter, width=24)
        self.cb_filter.pack(side="left", padx=(6, 16))
        self.cb_filter.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        ttk.Label(self.bar, text="Origine :").pack(side="left")
        self.v_origin = tk.StringVar(value=ORIGIN_ALL)
        cb_origin = ui.combobox(self.bar, textvariable=self.v_origin, width=20, values=ORIGIN_CHOICES)
        cb_origin.pack(side="left", padx=(6, 16))
        cb_origin.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        ttk.Label(self.bar, text="Afficher :").pack(side="left")
        self.v_show = tk.StringVar(value=SHOW_ALL)
        cb_show = ui.combobox(self.bar, textvariable=self.v_show, width=18, values=SHOW_CHOICES)
        cb_show.pack(side="left", padx=(6, 16))
        cb_show.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        ttk.Button(self.bar, text="+  Nouvelle commande", style="Accent.TButton",
                   command=self.new).pack(side="right")

        self.setup_columns({"phrase": ("Phrase à dire", 165), "app": ("Application", 110), "type": ("Type", 120),
                            "actions": ("Actions", 250), "source": ("Origine", 125)}, stretch="actions")
        self.tree.tag_configure("off", foreground=ui.colors()["off"])
        self._build_form()
        self.refresh()
        self.new(ask=False)

    # --- formulaire -------------------------------------------------------
    def _build_form(self) -> None:
        f = self.form
        f.columnconfigure(0, weight=1)
        self.title = tk.StringVar(value="Nouvelle commande")
        ttk.Label(f, textvariable=self.title, font=("Segoe UI", 14, "bold")).grid(row=0, column=0, sticky="w")
        self.note = tk.StringVar()
        ttk.Label(f, textvariable=self.note, wraplength=700).grid(row=1, column=0, sticky="w", pady=(2, 10))

        ttk.Label(f, text="Phrase à dire").grid(row=2, column=0, sticky="w")
        self.v_phrase = tk.StringVar()
        self.e_phrase = ttk.Entry(f, textvariable=self.v_phrase)
        self.e_phrase.grid(row=3, column=0, sticky="we", pady=(2, 10))
        self.v_phrase.trace_add("write", self.mark)

        ttk.Label(f, text="Application").grid(row=4, column=0, sticky="w")
        self.v_app = tk.StringVar(value=ALL_APPS)
        self.cb_app = ui.combobox(f, textvariable=self.v_app)
        self.cb_app.bind("<<ComboboxSelected>>", self._app_chosen)
        self.cb_app.grid(row=5, column=0, sticky="we", pady=(2, 10))
        self.v_app.trace_add("write", self.mark)

        ttk.Label(f, text="Autres façons de la dire (une par ligne) — elles ne modifient pas la dictée").grid(
            row=6, column=0, sticky="w")
        arow = ttk.Frame(f)
        arow.grid(row=7, column=0, sticky="we", pady=(2, 10))
        arow.columnconfigure(0, weight=1)
        # 9 lignes visibles, et un ascenseur (large, clic au regard) pour voir les suivantes
        self.t_alias = tk.Text(arow, height=9, wrap="word", **_text_colors())
        self.t_alias.grid(row=0, column=0, sticky="we")
        self.t_alias.bind("<KeyRelease>", self.mark)
        sb_alias = ttk.Scrollbar(arow, orient="vertical", command=self.t_alias.yview)
        sb_alias.grid(row=0, column=1, sticky="ns")
        self.t_alias.configure(yscrollcommand=sb_alias.set)
        ttk.Button(arow, text="🎤  Apprendre en la prononçant…", command=self.learn).grid(
            row=0, column=2, sticky="n", padx=(8, 0))

        ttk.Label(f, text="Actions (exécutées dans l'ordre)").grid(row=8, column=0, sticky="w")
        box = ttk.Frame(f)
        box.grid(row=9, column=0, sticky="nsew", pady=(2, 6))
        f.rowconfigure(9, weight=1)
        box.columnconfigure(0, weight=1)
        self.lb = tk.Listbox(box, height=6, activestyle="none", exportselection=False, **_text_colors(True))
        self.lb.grid(row=0, column=0, sticky="nsew")
        self.lb.bind("<<ListboxSelect>>", lambda e: self._show_step())
        side = ttk.Frame(box)
        side.grid(row=0, column=1, sticky="n", padx=(8, 0))
        add = ttk.Menubutton(side, text="+ Ajouter")
        menu = tk.Menu(add, tearoff=False)
        for k, label in STEP_TYPES.items():
            menu.add_command(label=label, command=lambda k=k: self._add_step(k))
        add["menu"] = menu
        add.pack(fill="x", pady=2)
        self.step_buttons = [add]
        for text, cmd in (("Monter", lambda: self._move(-1)), ("Descendre", lambda: self._move(1)),
                          ("Retirer", self._remove_step)):
            b = ttk.Button(side, text=text, command=cmd)
            b.pack(fill="x", pady=2)
            self.step_buttons.append(b)

        self.detail = ttk.LabelFrame(f, text="Action sélectionnée", padding=10)
        self.detail.grid(row=10, column=0, sticky="we", pady=(4, 10))

        btns = ttk.Frame(f)
        btns.grid(row=11, column=0, sticky="we")
        ttk.Button(btns, text="Enregistrer", style="Accent.TButton", command=self.save).pack(side="left")
        ttk.Button(btns, text="Annuler les modifications", command=lambda: self.load(self.current)).pack(
            side="left", padx=8)
        self.btn_dup = ttk.Button(btns, text="Dupliquer", command=self.duplicate)
        self.btn_dup.pack(side="left")
        self.btn_toggle = ttk.Button(btns, text="Réactiver", command=self._toggle)
        self.btn_delete = ttk.Button(btns, text="Supprimer", command=self.delete)
        self.btn_delete.pack(side="right")
        self.steps: list[list] = []

    OTHER_APP = "Autre programme…"

    def _apps_values(self) -> list[str]:
        """Applications connues + programmes ouverts en ce moment + « Autre programme… »."""
        known = set(self.store.apps())
        known |= {str(a).lower() for a in (self.win.engine.cfg.settings.get("applications") or {})}
        try:
            from .winapi import list_windows
            known |= {w["exe"] for w in list_windows() if w["exe"] and w["titre"]}
        except Exception:
            pass
        known -= {"pythonw.exe", "python.exe", "applicationframehost.exe", "textinputhost.exe",
                  "shellexperiencehost.exe", "searchhost.exe", "startmenuexperiencehost.exe",
                  "lockapp.exe", "crossdeviceresume.exe", "phoneexperiencehost.exe", "msedgewebview2.exe"}
        return [ALL_APPS] + sorted(known) + [self.OTHER_APP]

    def _app_chosen(self, _e=None) -> None:
        if self.v_app.get() != self.OTHER_APP:
            return
        from tkinter import simpledialog
        prev = self.current.app if self.current is not None and self.current.app else ALL_APPS
        name = simpledialog.askstring("Vocea", "Nom du programme (ex. : notepad.exe) :", parent=self.win.top)
        if name and name.strip():
            name = name.strip().lower()
            self.v_app.set(name if name.endswith(".exe") else name + ".exe")
        else:
            self.v_app.set(prev)

    # --- liste ------------------------------------------------------------
    @staticmethod
    def _type(c: Command) -> str:
        kinds = list(dict.fromkeys(STEP_TYPES.get(k, k) for k, _ in c.steps))
        return kinds[0] if len(kinds) == 1 else ("Suite d'actions" if kinds else "—")

    @staticmethod
    def _source(c: Command) -> str:
        if c.source == "voix":
            return "Vocea (intégrée)"
        name = {"dragon": "Dragon", "vocea": "Vocea (fournie)"}.get(c.source, "vous")
        return f"{name} (désactivée)" if c.disabled else name

    def sort_value(self, c: Command, col: str):
        return {"phrase": normalize_phrase(c.phrase), "app": c.app or "", "type": self._type(c),
                "actions": summarize(c.steps).lower(), "source": self._source(c)}[col]

    def refresh(self) -> None:
        self.cb_filter["values"] = [ALL_APPS, "Globales"] + self.store.apps()
        q = normalize_phrase(self.v_search.get())
        flt = self.v_filter.get()
        self.tree.delete(*self.tree.get_children())
        self.by_iid.clear()
        shown = 0
        for c in self.sorted_items(self.store.items):
            if flt == "Globales" and c.app:
                continue
            if flt not in (ALL_APPS, "Globales") and c.app != flt:
                continue
            show = self.v_show.get()
            if (show == SHOW_OFF and not c.disabled) or (show == SHOW_ON and c.disabled):
                continue
            origin = self.v_origin.get()
            provided = c.source in ("voix", "vocea")
            if (origin == ORIGIN_MINE and provided) or (origin == ORIGIN_VOCEA and not provided):
                continue
            text = summarize(c.steps)
            if c.aliases:
                text += f"   (aussi : {', '.join(c.aliases)})"
            if q and q not in normalize_phrase(c.phrase) and q not in normalize_phrase(text):
                continue
            iid = self.tree.insert("", "end", values=(c.phrase, c.app or "toutes", self._type(c), text,
                                                      self._source(c)),
                                   tags=("off",) if c.disabled else ())
            self.by_iid[iid] = c
            shown += 1
        n = {s: sum(c.source == s for c in self.store.items) for s in ("vous", "dragon", "voix", "vocea")}
        off = sum(c.disabled for c in self.store.items)
        dragon = f" · {n['dragon']} importées de Dragon" if n["dragon"] else ""
        self.count.set(f"{shown} affichées · {n['vous']} à vous{dragon}"
                       f" · {n['voix'] + n['vocea']} fournies avec Vocea · {off} désactivées")

    def load(self, cmd: Command | None) -> None:
        self.current = cmd
        self.cb_app["values"] = self._apps_values()
        if cmd is None:
            self.title.set("Nouvelle commande")
            self.note.set("Donnez une phrase et au moins une action, puis « Enregistrer ».")
            self.v_phrase.set("")
            self.v_app.set(ALL_APPS)
            self.steps = [["texte", ""]]
        else:
            self.title.set(cmd.phrase)
            notes = {"vous": "Une de vos commandes.",
                     "dragon": "Commande importée de Dragon : vos modifications seront enregistrées dans vos "
                               "commandes (prioritaires), le fichier importé n'est pas modifié.",
                     "vocea": "Commande fournie avec Vocea : si vous la modifiez, votre version est enregistrée "
                              "dans vos commandes personnelles (prioritaires). Pour ne plus l'utiliser : « Désactiver ».",
                     "voix": "Commande intégrée à Vocea : vous pouvez lui ajouter d'autres façons de la dire."}
            self.note.set(notes[cmd.source] + (" Elle est désactivée : Vocea l'ignore." if cmd.disabled else ""))
            self.v_phrase.set(cmd.phrase)
            self.v_app.set(cmd.app or ALL_APPS)
            self.steps = [list(s) for s in cmd.steps]
        self.t_alias.delete("1.0", "end")
        self.t_alias.insert("1.0", "\n".join(cmd.aliases) if cmd else "")
        builtin = cmd is not None and cmd.source == "voix"
        self.e_phrase.configure(state="disabled" if builtin else "normal")
        self.cb_app.configure(state="disabled" if builtin else "readonly")
        for b in self.step_buttons:
            b.configure(state="disabled" if builtin else "normal")
        self.lb.configure(state="normal")       # une liste désactivée ne peut pas être remplie
        self._builtin = builtin
        self.btn_toggle.pack_forget()
        if cmd is not None and cmd.source in ("dragon", "vous", "vocea"):
            self.btn_toggle.configure(text="Réactiver" if cmd.disabled else "Désactiver")
            self.btn_toggle.pack(side="right", padx=8)
        self.btn_delete.configure(state="normal" if cmd is not None and cmd.source in ("vous", "dragon")
                                  else "disabled")
        self.btn_dup.configure(state="normal" if cmd is not None and not builtin else "disabled")
        self._fill_steps(0)
        if builtin:
            self.lb.configure(state="disabled")
            for w in self.detail.winfo_children():
                for sub in [w] + list(w.winfo_children()):
                    if isinstance(sub, (ttk.Entry, ttk.Combobox, ttk.Spinbox, ttk.Button, ttk.Checkbutton, tk.Text)):
                        try:
                            sub.configure(state="disabled")
                        except tk.TclError:
                            pass
        self.dirty = False

    def new(self, ask: bool = True) -> None:
        if ask and self.dirty:
            r = messagebox.askyesnocancel("Vocea", "Enregistrer les modifications en cours ?", parent=self)
            if r is None or (r and not self.save()):
                return
        self.tree.selection_remove(self.tree.selection())
        self.load(None)

    # --- actions (étapes) ---------------------------------------------------
    def _fill_steps(self, select: int | None = None) -> None:
        self.lb.delete(0, "end")
        for i, s in enumerate(self.steps):
            self.lb.insert("end", f"{i + 1}.  {summarize([s])}")
        if self.steps:
            i = min(select if select is not None else 0, len(self.steps) - 1)
            self.lb.selection_set(i)
        self._show_step()

    def _sel(self) -> int | None:
        s = self.lb.curselection()
        return s[0] if s else None

    def _add_step(self, kind: str) -> None:
        default = {"texte": "", "touches": "", "souris": "clic", "attendre": 300, "macro": "", "lancer": "", "dossier": "",
                   "commande": "", "systeme": "repos", "deplacer": [0, 0], "deplacer_relatif": [0, 0],
                   "secret": " ".join(self.v_phrase.get().split()),
                   # « allume [la/le/l'] <appareil> » -> « allume {appareil} »
                   "domotique": action_par_defaut(self.v_phrase.get())}[kind]
        i = self._sel()
        pos = len(self.steps) if i is None else i + 1
        self.steps.insert(pos, [kind, default])
        self.mark()
        self._fill_steps(pos)

    def _move(self, d: int) -> None:
        i = self._sel()
        if i is None or not 0 <= i + d < len(self.steps):
            return
        self.steps[i], self.steps[i + d] = self.steps[i + d], self.steps[i]
        self.mark()
        self._fill_steps(i + d)

    def _remove_step(self) -> None:
        i = self._sel()
        if i is None:
            return
        del self.steps[i]
        self.mark()
        self._fill_steps(max(i - 1, 0))

    def _set_value(self, i: int, value) -> None:
        if i < len(self.steps) and self.steps[i][1] != value:
            self.steps[i][1] = value
            self.mark()
            self.lb.delete(i)
            self.lb.insert(i, f"{i + 1}.  {summarize([self.steps[i]])}")
            self.lb.selection_set(i)

    def _show_step(self) -> None:
        for w in self.detail.winfo_children():
            w.destroy()
        i = self._sel()
        if i is None:
            ttk.Label(self.detail, text="Ajoutez une action avec « + Ajouter ».").pack(anchor="w")
            return
        kind, val = self.steps[i]
        d = self.detail
        d.configure(text=f"Action {i + 1} : {STEP_TYPES.get(kind, kind)}")

        def var_entry(initial, width=40, values=None, readonly=False):
            v = tk.StringVar(value="" if initial is None else str(initial))
            if values is not None:
                w = ui.combobox(d, values=values, editable=not readonly, textvariable=v, width=width)
            else:
                w = ttk.Entry(d, textvariable=v, width=width)
            v.trace_add("write", lambda *a: self._set_value(i, v.get()))
            return v, w

        if kind == "texte":
            ttk.Label(d, text="Texte à insérer (plusieurs lignes possibles) :").pack(anchor="w")
            t = tk.Text(d, height=5, width=60, wrap="word", **_text_colors())
            t.insert("1.0", str(val))
            t.pack(fill="x", pady=4)
            t.bind("<KeyRelease>", lambda e: self._set_value(i, t.get("1.0", "end-1c")))
        elif kind == "touches":
            ttk.Label(d, text="Combinaison (ex. ctrl+s ; plusieurs : « ctrl+k ctrl+s » ; répétée : « tab*3 ») :").pack(
                anchor="w")
            row = ttk.Frame(d)
            row.pack(fill="x", pady=4)
            v = tk.StringVar(value=str(val))
            ttk.Entry(row, textvariable=v, width=30).pack(side="left")
            v.trace_add("write", lambda *a: self._set_value(i, v.get()))

            def captured(combo):
                cur = v.get().strip()
                v.set(f"{cur} {combo}".strip() if add_more.get() and cur else combo)

            ttk.Button(row, text="Capturer…", command=lambda: capture_keys(self.win.top, captured)).pack(
                side="left", padx=8)
            add_more = tk.BooleanVar(value=False)
            ttk.Checkbutton(row, text="ajouter à la suite", variable=add_more).pack(side="left")
        elif kind == "souris":
            ttk.Label(d, text="Action de la souris (à l'endroit du pointeur) :").pack(anchor="w")
            var_entry(val, 24, MOUSE_KINDS, readonly=True)[1].pack(anchor="w", pady=4)
        elif kind == "attendre":
            ttk.Label(d, text="Durée de la pause en millisecondes :").pack(anchor="w")
            v = tk.StringVar(value=str(val))
            ttk.Spinbox(d, from_=0, to=60000, increment=50, textvariable=v, width=10).pack(anchor="w", pady=4)
            v.trace_add("write", lambda *a: self._set_value(i, int(v.get()) if v.get().isdigit() else 0))
        elif kind == "macro":
            macros = sorted(str(p.relative_to(MACROS_DIR)).replace("\\", "/")
                            for p in MACROS_DIR.rglob("*.json")) if MACROS_DIR.exists() else []
            ttk.Label(d, text="Macro enregistrée (dossier macros) :").pack(anchor="w")
            var_entry(val, 50, macros)[1].pack(anchor="w", pady=4)
            ttk.Label(d, text="Pour en créer une : dites « enregistre une macro » … « fin de macro ».").pack(anchor="w")
        elif kind == "lancer":
            ttk.Label(d, text="Programme, fichier, dossier ou adresse web :").pack(anchor="w")
            row = ttk.Frame(d)
            row.pack(fill="x", pady=4)
            v = tk.StringVar(value=str(val))
            ttk.Entry(row, textvariable=v, width=50).pack(side="left")
            v.trace_add("write", lambda *a: self._set_value(i, v.get()))

            def browse():
                p = filedialog.askopenfilename(parent=self.win.top, title="Choisir un programme ou un fichier")
                if p:
                    v.set(p.replace("/", "\\"))

            ttk.Button(row, text="Parcourir…", command=browse).pack(side="left", padx=8)
        elif kind == "dossier":
            ttk.Label(d, text="Dossier à ouvrir dans l'explorateur de fichiers :").pack(anchor="w")
            row = ttk.Frame(d)
            row.pack(fill="x", pady=4)
            v = tk.StringVar(value=str(val))
            ttk.Entry(row, textvariable=v, width=50).pack(side="left")
            v.trace_add("write", lambda *a: self._set_value(i, v.get()))

            def browse_dir():
                p = filedialog.askdirectory(parent=self.win.top, title="Choisir un dossier")
                if p:
                    v.set(p.replace("/", "\\"))

            ttk.Button(row, text="Parcourir…", command=browse_dir).pack(side="left", padx=8)
            ttk.Label(d, text="Exemples : D:\\TRAVAIL   %USERPROFILE%\\Desktop   shell:Downloads").pack(anchor="w")
        elif kind == "commande":
            ttk.Label(d, text="Exécuter une autre commande :").pack(anchor="w")
            phrases = sorted({c.phrase for c in self.store.items})
            var_entry(val, 40, phrases)[1].pack(anchor="w", pady=4)
        elif kind == "systeme":
            ttk.Label(d, text="Action de Vocea :").pack(anchor="w")
            var_entry(val, 20, SYSTEM_ACTIONS, readonly=True)[1].pack(anchor="w", pady=4)
        elif kind == "secret":
            self._secret_form(d, i, str(val))
        elif kind == "domotique":
            ttk.Label(d, text="Phrase envoyée à Nestor (la domotique) :").pack(anchor="w")
            var_entry(val, 50)[1].pack(anchor="w", pady=4)
            ttk.Label(d, text="Exemples : allume la lumière · lumière à 50 % · salon en jaune\n"
                              "{appareil}, {nombre}… sont remplacés par ce que vous avez dit "
                              "(phrase avec <appareil>, <nombre>…).").pack(anchor="w")
        elif kind in ("deplacer", "deplacer_relatif"):
            ttk.Label(d, text="Position en pixels (x, y)" + (" par rapport au pointeur" if kind == "deplacer_relatif"
                                                              else " sur l'écran") + " :").pack(anchor="w")
            row = ttk.Frame(d)
            row.pack(anchor="w", pady=4)
            xy = list(val) if isinstance(val, (list, tuple)) and len(val) == 2 else [0, 0]
            vx, vy = tk.StringVar(value=str(xy[0])), tk.StringVar(value=str(xy[1]))
            for lab, v in (("x", vx), ("y", vy)):
                ttk.Label(row, text=lab).pack(side="left", padx=(0, 4))
                ttk.Spinbox(row, from_=-10000, to=10000, textvariable=v, width=8).pack(side="left", padx=(0, 12))

            def upd(*_a):
                try:
                    self._set_value(i, [int(vx.get()), int(vy.get())])
                except ValueError:
                    pass

            vx.trace_add("write", upd)
            vy.trace_add("write", upd)

    def _secret_form(self, d, i: int, name: str) -> None:
        """Secret : seul son nom est dans la commande ; la valeur va dans le coffre de Windows."""
        from . import coffre
        s = ui.scale()
        ttk.Label(d, text="Nom du secret (le texte lui-même n'est jamais écrit dans les fichiers de Vocea) :").pack(
            anchor="w")
        v_name = tk.StringVar(value=name)
        ttk.Entry(d, textvariable=v_name, width=40).pack(anchor="w", pady=4)
        status = tk.StringVar()

        def refresh_status(*_a):
            n = " ".join(v_name.get().split())
            self._set_value(i, n)
            status.set(("✓ Enregistré dans le coffre de Windows." if coffre.exists(n) else
                        "✗ Pas encore dans le coffre : saisissez-le ci-dessous puis « Ranger dans le coffre ».")
                       if n else "Donnez un nom au secret.")

        v_name.trace_add("write", refresh_status)
        ttk.Label(d, textvariable=status).pack(anchor="w", pady=(0, 6))
        ttk.Label(d, text="Mot de passe, numéro de carte… (masqué) :").pack(anchor="w")
        v_value = tk.StringVar()
        pad = (int(14 * s), int(8 * s))
        line = ttk.Frame(d)
        line.pack(anchor="w", pady=4)
        e = ttk.Entry(line, textvariable=v_value, width=40, show="•", font=("Segoe UI", 14))
        e.pack(side="left")
        eye = ttk.Button(line, text="👁  Afficher", padding=pad)

        def toggle_eye(hide: bool | None = None):
            # œil : vérifier ce qu'on a saisi avant de le ranger ; masqué à nouveau dès qu'il est rangé
            masked = str(e.cget("show")) != ""
            reveal = masked if hide is None else not hide
            e.configure(show="" if reveal else "•")
            eye.configure(text="👁  Masquer" if reveal else "👁  Afficher")

        eye.configure(command=toggle_eye)
        eye.pack(side="left", padx=8)
        row = ttk.Frame(d)
        row.pack(anchor="w", pady=4)

        def store_it():
            n = " ".join(v_name.get().split())
            if not n or not v_value.get():
                messagebox.showwarning("Vocea", "Donnez un nom et saisissez le secret.", parent=self)
                return
            try:
                coffre.save(n, v_value.get())
            except Exception as ex:
                log.error("Secret « %s » non enregistré : %s", n, type(ex).__name__)
                messagebox.showerror("Vocea", f"Le coffre de Windows a refusé : {ex}", parent=self)
                return
            v_value.set("")                       # on ne garde pas le secret dans la fenêtre
            toggle_eye(hide=True)
            log.info("Secret « %s » rangé dans le coffre de Windows", n)
            refresh_status()

        def forget_it():
            n = " ".join(v_name.get().split())
            if n and coffre.exists(n) and messagebox.askyesno(
                    "Vocea", f"Effacer le secret « {n} » du coffre de Windows ?", parent=self):
                coffre.delete(n)
                log.info("Secret « %s » effacé du coffre", n)
                refresh_status()

        ttk.Button(row, text="Ranger dans le coffre", style="Accent.TButton", padding=pad,
                   command=store_it).pack(side="left")
        ttk.Button(row, text="Effacer du coffre", padding=pad, command=forget_it).pack(side="left", padx=8)
        ttk.Label(d, text="À la commande vocale, Windows Hello vérifie votre visage, puis Vocea tape le secret "
                          "dans la fenêtre active (sans passer par le presse-papiers).",
                  wraplength=int(620 * s)).pack(anchor="w", pady=(8, 0))
        refresh_status()

    # --- enregistrer / supprimer ----------------------------------------------
    def _aliases(self) -> list[str]:
        return [l.strip() for l in self.t_alias.get("1.0", "end").splitlines() if l.strip()]

    def save(self) -> bool:
        if self.current is not None and self.current.source == "voix":   # commande intégrée : alias seuls
            try:
                self.store.save_aliases(self.current, self._aliases())
            except Exception as ex:
                log.exception("Enregistrement des alias")
                messagebox.showerror("Vocea", f"Échec de l'enregistrement : {ex}", parent=self)
                return False
            key = self.current.key
            self.dirty = False
            self.refresh()
            found = next((c for c in self.store.items if c.key == key and c.source == "voix"), None)
            if found:
                self._select_obj(found)
                self.load(found)
            return True
        phrase = " ".join(self.v_phrase.get().split())
        app = self.v_app.get().strip().lower()
        app = None if not app or app == ALL_APPS.lower() else (app if app.endswith(".exe") else app + ".exe")
        steps = [s for s in self.steps if not (s[0] in ("texte", "touches", "macro", "lancer", "dossier", "commande",
                                                        "secret")
                                               and not str(s[1]).strip())]
        if not phrase:
            messagebox.showwarning("Vocea", "Indiquez la phrase à dire.", parent=self)
            return False
        if not steps:
            messagebox.showwarning("Vocea", "Ajoutez au moins une action (non vide).", parent=self)
            return False
        for k, v in steps:
            if k == "touches":
                from .winapi import parse_combo
                try:
                    for c in str(v).split():
                        parse_combo(c)
                except Exception as ex:
                    messagebox.showwarning("Vocea", f"Touches incorrectes : {v}\n{ex}", parent=self)
                    return False
        other = self.store.find(phrase, app)
        if other is not None and other is not self.current and other.source == "vous":
            if not messagebox.askyesno("Vocea", f"La commande « {other.phrase} » existe déjà pour "
                                               f"{app or 'toutes les applications'}. La remplacer ?", parent=self):
                return False
        try:
            saved = self.store.save_command(Command(phrase, app, steps), self.current, aliases=self._aliases())
        except Exception as ex:
            log.exception("Enregistrement de commande")
            messagebox.showerror("Vocea", f"Échec de l'enregistrement : {ex}", parent=self)
            return False
        self.dirty = False
        self.refresh()
        self._select_obj(saved)
        self.load(saved)
        return True

    def duplicate(self) -> None:
        """Nouvelle commande qui reprend les actions (et l'application) de celle affichée :
        il ne reste qu'à changer la phrase. L'original n'est pas modifié."""
        if self.current is None or self._builtin:
            return
        phrase = " ".join(self.v_phrase.get().split())
        app, steps = self.v_app.get(), [list(st) for st in self.steps]
        self.tree.selection_remove(*self.tree.selection())
        self.load(None)
        self.title.set(f"Copie de « {phrase} »")
        self.note.set("Changez la phrase à dire (dictez-la : elle est sélectionnée), puis « Enregistrer ». "
                      "La commande d'origine n'est pas modifiée.")
        self.v_phrase.set(f"{phrase} copie")
        self.v_app.set(app)
        self.steps = steps
        self._fill_steps(0)
        self.dirty = True
        self.e_phrase.focus_set()
        self.e_phrase.select_range(0, "end")
        self.e_phrase.icursor("end")

    def _select_obj(self, obj) -> None:
        for iid, o in self.by_iid.items():
            if o.key == obj.key and o.source == obj.source:
                self.current = o
                self.tree.selection_set(iid)
                self.tree.see(iid)
                return

    def delete(self) -> None:
        c = self.current
        if c is None or c.source not in ("vous", "dragon"):
            return
        msg = f"Supprimer la commande « {c.phrase} » ?"
        if c.source == "dragon":
            msg += ("\n\nElle est retirée des commandes importées de Dragon. Elle ne reviendrait que si "
                    "vous réimportiez votre export Dragon.\n(Pour la garder en réserve : « Désactiver ».)")
        secrets = [str(v) for k, v in c.steps if k == "secret"]
        if secrets:
            msg += "\n\nSon secret sera aussi effacé du coffre de Windows (s'il ne sert à aucune autre commande)."
        if not messagebox.askyesno("Vocea", msg, parent=self):
            return
        self.store.delete(c)
        if secrets:
            from . import coffre
            used = {str(v) for o in self.store.items for k, v in o.steps if k == "secret"}
            for name in secrets:
                if name not in used and coffre.delete(name):
                    log.info("Secret « %s » effacé du coffre", name)
        self.dirty = False
        self.refresh()
        self.load(None)

    def learn(self) -> None:
        """Apprendre à la voix d'autres façons de dire la commande (ajoutées comme alias)."""
        from .learn_ui import open_learn_dialog
        phrase = " ".join(self.v_phrase.get().split())
        if not phrase:
            messagebox.showinfo("Vocea", "Indiquez d'abord la phrase de la commande.", parent=self)
            return

        def got(variants):
            current = self._aliases()
            for v in variants:
                if v not in current and normalize_phrase(v) != normalize_phrase(phrase):
                    current.append(v)
            self.t_alias.delete("1.0", "end")
            self.t_alias.insert("1.0", "\n".join(current))
            self.mark()
            self.save()

        open_learn_dialog(self.win.engine, initial=phrase, on_variants=got)

    def _toggle(self) -> None:
        c = self.current
        if c is None or c.source not in ("dragon", "vous", "vocea"):
            return
        self.store.set_enabled(c, c.disabled)
        self.refresh()
        self._select_obj(c)
        found = self.store.find(c.phrase, c.app)
        self.load(found)


# ----------------------------------------------------------------- onglet Vocabulaire
class VocabTab(_ListPane):
    SOURCES = {"vous": "vous", "appris": "appris (prononcé)", "dragon": "Dragon"}

    def __init__(self, nb, win) -> None:
        super().__init__(nb, win)
        self.store = VocabStore()
        ttk.Label(self.bar, text="Origine :").pack(side="left")
        self.v_filter = tk.StringVar(value="Toutes")
        cb = ui.combobox(self.bar, values=["Toutes", "vous", "appris (prononcé)", "Dragon"], textvariable=self.v_filter, width=20)
        cb.pack(side="left", padx=(6, 16))
        cb.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        ttk.Button(self.bar, text="+  Nouveau mot", style="Accent.TButton", command=self.new).pack(side="right")
        self.setup_columns({"mot": ("Mot (tel qu'il s'écrit)", 170), "formes": ("Formes entendues corrigées", 260),
                            "prio": ("Prioritaire", 90), "source": ("Origine", 125)}, stretch="formes")
        self._build_form()
        self.refresh()
        self.load(None)

    def _build_form(self) -> None:
        f = self.form
        f.columnconfigure(0, weight=1)
        self.title = tk.StringVar(value="Nouveau mot")
        ttk.Label(f, textvariable=self.title, font=("Segoe UI", 14, "bold")).grid(row=0, column=0, sticky="w")
        self.note = tk.StringVar()
        ttk.Label(f, textvariable=self.note, wraplength=700).grid(row=1, column=0, sticky="w", pady=(2, 10))
        ttk.Label(f, text="Mot ou expression, tel qu'il doit s'écrire").grid(row=2, column=0, sticky="w")
        self.v_word = tk.StringVar()
        ttk.Entry(f, textvariable=self.v_word).grid(row=3, column=0, sticky="we", pady=(2, 10))
        self.v_word.trace_add("write", self.mark)
        ttk.Label(f, text="Formes mal entendues à corriger (une par ligne)").grid(row=4, column=0, sticky="w")
        self.t_forms = tk.Text(f, height=6, wrap="word", **_text_colors())
        self.t_forms.grid(row=5, column=0, sticky="we", pady=(2, 4))
        self.t_forms.bind("<KeyRelease>", self.mark)
        ttk.Label(f, text="Ex. pour « NC2I » : « ENNEC 2I ». Le plus simple : « Apprendre en le prononçant ».",
                  wraplength=700).grid(row=6, column=0, sticky="w", pady=(0, 8))
        self.v_prio = tk.BooleanVar()
        ttk.Checkbutton(f, text="Prioritaire : envoyé à Whisper pour l'aider à reconnaître ce mot",
                        variable=self.v_prio, command=self.mark).grid(row=7, column=0, sticky="w", pady=(0, 12))
        ttk.Button(f, text="🎤  Apprendre en le prononçant…", command=self.learn).grid(row=8, column=0, sticky="w")
        btns = ttk.Frame(f)
        btns.grid(row=9, column=0, sticky="we", pady=(18, 0))
        ttk.Button(btns, text="Enregistrer", style="Accent.TButton", command=self.save).pack(side="left")
        ttk.Button(btns, text="Annuler les modifications", command=lambda: self.load(self.current)).pack(
            side="left", padx=8)
        ttk.Button(btns, text="Supprimer", command=self.delete).pack(side="right")

    def sort_value(self, w: Word, col: str):
        return {"mot": w.written.lower(), "formes": ", ".join(w.forms).lower(),
                "prio": 0 if w.priority else 1, "source": self.SOURCES[w.source]}[col]

    def refresh(self) -> None:
        q = self.v_search.get().strip().lower()
        flt = self.v_filter.get()
        self.tree.delete(*self.tree.get_children())
        self.by_iid.clear()
        shown = 0
        for w in self.sorted_items(self.store.items):
            src = self.SOURCES[w.source]
            if flt != "Toutes" and src != flt:
                continue
            forms = ", ".join(w.forms)
            if q and q not in w.written.lower() and q not in forms.lower():
                continue
            iid = self.tree.insert("", "end", values=(w.written, forms, "✓" if w.priority else "", src))
            self.by_iid[iid] = w
            shown += 1
        self.count.set(f"{shown} affichés · {len(self.store.items)} mots au total"
                       f" · {len(self.store.excluded)} mots importés exclus")

    def load(self, w: Word | None) -> None:
        self.current = w
        self.v_word.set(w.written if w else "")
        self.t_forms.delete("1.0", "end")
        self.t_forms.insert("1.0", "\n".join(w.forms) if w else "")
        self.v_prio.set(bool(w and w.priority))
        self.title.set(w.written if w else "Nouveau mot")
        notes = {None: "Ajoutez un nom propre, un terme technique, un sigle…",
                 "vous": "Un de vos mots.",
                 "appris": "Appris en le prononçant.",
                 "dragon": "Importé de Dragon : vos modifications seront enregistrées dans votre vocabulaire."}
        self.note.set(notes[w.source if w else None])
        self.dirty = False

    def new(self) -> None:
        if self.dirty:
            r = messagebox.askyesnocancel("Vocea", "Enregistrer les modifications en cours ?", parent=self)
            if r is None or (r and not self.save()):
                return
        self.tree.selection_remove(self.tree.selection())
        self.load(None)

    def save(self) -> bool:
        written = " ".join(self.v_word.get().split())
        if not written:
            messagebox.showwarning("Vocea", "Indiquez le mot tel qu'il doit s'écrire.", parent=self)
            return False
        forms = [l.strip() for l in self.t_forms.get("1.0", "end").splitlines() if l.strip()]
        forms = list(dict.fromkeys(f for f in forms if normalize_phrase(f) != normalize_phrase(written)))
        try:
            self.store.save_word(Word(written, forms, self.v_prio.get()), self.current)
        except Exception as ex:
            log.exception("Enregistrement du mot")
            messagebox.showerror("Vocea", f"Échec de l'enregistrement : {ex}", parent=self)
            return False
        self.dirty = False
        self.refresh()
        self._select_written(written)
        return True

    def _select_written(self, written: str) -> None:
        for iid, o in self.by_iid.items():
            if o.written == written:
                self.tree.selection_set(iid)
                self.tree.see(iid)
                self.load(o)
                return

    def delete(self) -> None:
        w = self.current
        if w is None:
            return
        if not messagebox.askyesno("Vocea", f"Supprimer « {w.written} » du vocabulaire ?", parent=self):
            return
        self.store.delete(w)
        self.refresh()
        self.load(None)

    def learn(self) -> None:
        from .learn_ui import open_learn_dialog
        written = " ".join(self.v_word.get().split())

        def saved():
            self.store.load()
            self.refresh()
            if written:
                self._select_written(written)

        open_learn_dialog(self.win.engine, initial=written, on_saved=saved)
