"""Un seul fil d'exécution pour toutes les fenêtres (Tk n'aime pas plusieurs fenêtres
principales dans des fils différents). Chaque fenêtre est un Toplevel de la racine cachée."""
from __future__ import annotations

import logging
import queue
import threading
import tkinter as tk

log = logging.getLogger(__name__)
_q: "queue.Queue" = queue.Queue()
_lock = threading.Lock()
_thread: threading.Thread | None = None
_ready = threading.Event()
_root: tk.Tk | None = None


def _dark_mode() -> bool:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            return winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 0
    except OSError:
        return False


generation = 0   # change à chaque (re)démarrage du fil des fenêtres


def _hide_root(root) -> None:
    """La racine Tk ne doit jamais être visible ni fermable (la fermer fermerait toutes les fenêtres)."""
    root.withdraw()
    root.title("Vocea")
    root.geometry("1x1-32000-32000")
    try:
        root.attributes("-alpha", 0.0)
        root.attributes("-toolwindow", True)
    except tk.TclError:
        pass
    root.protocol("WM_DELETE_WINDOW", root.withdraw)


def _main() -> None:
    global _root, generation
    generation += 1
    _root = tk.Tk()
    _hide_root(_root)
    try:
        _root.tk.call("tk", "scaling", _root.winfo_fpixels("1i") / 72.0)
    except tk.TclError:
        pass
    try:
        _apply_theme(_root)
    except Exception:
        log.exception("Thème indisponible : thème Tk par défaut")
    _set_app_icon(_root)
    _ready.set()

    def pump():
        while True:
            try:
                fn = _q.get_nowait()
            except queue.Empty:
                break
            try:
                fn(_root)
            except Exception:
                log.exception("Erreur dans une fenêtre")
        try:
            if _root.state() != "withdrawn":     # apparue par erreur : on la recache
                _root.withdraw()
        except tk.TclError:
            pass
        _root.after(50, pump)

    pump()
    try:
        _root.mainloop()
    finally:
        log.info("Fil des fenêtres arrêté (génération %d)", generation)


_icons: list = []


def _set_app_icon(root) -> None:
    """Logo Vocea pour toutes les fenêtres (barre de titre, barre des tâches)."""
    try:
        from PIL import Image, ImageTk
        from .config import ROOT
        src = Image.open(ROOT / "graphisme" / "logo_carre.png").convert("RGBA")
        _icons[:] = [ImageTk.PhotoImage(src.resize((n, n), Image.LANCZOS), master=root) for n in (64, 32, 16)]
        root.iconphoto(True, *_icons)
    except Exception:
        log.exception("Icône des fenêtres")


def scale() -> float:
    """Facteur d'affichage Windows (2.0 pour un écran réglé à 200 %)."""
    try:
        return _root.winfo_fpixels("1i") / 96.0
    except Exception:
        return 1.0


DARK = {"bg": "#202020", "surface": "#2b2b2b", "fg": "#f2f2f2", "muted": "#a6a6a6", "border": "#454545",
        "hover": "#383838", "heading": "#2a2a2a", "accent": "#3b82f6", "accent_hover": "#5b96f7",
        "accent_fg": "#ffffff", "sel_bg": "#3b6fd4", "sel_fg": "#ffffff", "off": "#8a8a8a"}
LIGHT = {"bg": "#f3f3f3", "surface": "#ffffff", "fg": "#1b1b1b", "muted": "#5c5c5c", "border": "#c4c4c4",
         "hover": "#e6e6e6", "heading": "#e9e9e9", "accent": "#2563eb", "accent_hover": "#1d4fd0",
         "accent_fg": "#ffffff", "sel_bg": "#2563eb", "sel_fg": "#ffffff", "off": "#8c8c8c"}


def colors() -> dict:
    return DARK if _dark_mode() else LIGHT


def _apply_theme(root) -> None:
    """Thème plat dessiné nativement (« clam » recoloré) : rapide, même sur un grand écran 4K.
    (Un thème à base d'images mettait plusieurs secondes à se redessiner.)"""
    from tkinter import font, ttk
    c = colors()
    s = scale()
    for name, size in (("TkDefaultFont", 10), ("TkTextFont", 10), ("TkMenuFont", 10), ("TkHeadingFont", 10)):
        font.nametofont(name, root=root).configure(family="Segoe UI", size=size)
    st = ttk.Style(root)
    st.theme_use("clam")
    pad = int(6 * s)
    st.configure(".", background=c["bg"], foreground=c["fg"], fieldbackground=c["surface"],
                 bordercolor=c["border"], lightcolor=c["bg"], darkcolor=c["bg"], troughcolor=c["bg"],
                 focuscolor=c["accent"], selectbackground=c["sel_bg"], selectforeground=c["sel_fg"],
                 insertcolor=c["fg"], arrowcolor=c["fg"])
    st.map(".", foreground=[("disabled", c["off"])])
    st.configure("TButton", background=c["surface"], padding=(pad * 2, pad), relief="flat", borderwidth=1)
    st.map("TButton", background=[("pressed", c["border"]), ("active", c["hover"])],
           bordercolor=[("focus", c["accent"])])
    st.configure("Accent.TButton", background=c["accent"], foreground=c["accent_fg"], bordercolor=c["accent"])
    st.map("Accent.TButton", background=[("pressed", c["accent"]), ("active", c["accent_hover"])],
           foreground=[("disabled", c["muted"])])
    try:
        from .config import user_settings as _us
        arrow = int((_us().get("interface") or {}).get("fleche_menu", 28))
    except Exception:
        arrow = 28
    for w in ("TEntry", "TCombobox", "TSpinbox"):
        st.configure(w, fieldbackground=c["surface"], foreground=c["fg"], insertcolor=c["fg"], padding=pad,
                     selectbackground=c["sel_bg"], selectforeground=c["sel_fg"], arrowcolor=c["fg"],
                     background=c["surface"], arrowsize=int(arrow * s))
        st.map(w, fieldbackground=[("readonly", c["surface"]), ("disabled", c["bg"])],
               selectbackground=[("readonly", c["surface"])], selectforeground=[("readonly", c["fg"])],
               bordercolor=[("focus", c["accent"])])
    root.option_add("*TCombobox*Listbox.font", ("Segoe UI", 10))
    root.option_add("*TCombobox*Listbox.background", c["surface"])
    root.option_add("*TCombobox*Listbox.foreground", c["fg"])
    root.option_add("*TCombobox*Listbox.selectBackground", c["sel_bg"])
    root.option_add("*TCombobox*Listbox.selectForeground", c["sel_fg"])
    root.option_add("*Menu.background", c["surface"])
    root.option_add("*Menu.foreground", c["fg"])
    root.option_add("*Menu.activeBackground", c["sel_bg"])
    root.option_add("*Menu.activeForeground", c["sel_fg"])
    st.configure("Treeview", background=c["surface"], fieldbackground=c["surface"], foreground=c["fg"],
                 rowheight=int(28 * s), borderwidth=0)
    st.map("Treeview", background=[("selected", c["sel_bg"])], foreground=[("selected", c["sel_fg"])])
    st.configure("Treeview.Heading", background=c["heading"], foreground=c["fg"], relief="flat",
                 padding=(pad, pad))
    st.map("Treeview.Heading", background=[("active", c["hover"])])
    st.configure("TNotebook", background=c["bg"], borderwidth=0, tabmargins=(0, 0, 0, 0))
    st.configure("TNotebook.Tab", background=c["bg"], foreground=c["muted"], padding=(pad * 3, pad),
                 borderwidth=0)
    st.map("TNotebook.Tab", background=[("selected", c["surface"])], foreground=[("selected", c["fg"])])
    st.configure("TCheckbutton", background=c["bg"], indicatorbackground=c["surface"],
                 indicatorforeground=c["fg"], indicatorsize=int(14 * s), indicatormargin=(0, 0, int(6 * s), 0))
    st.map("TCheckbutton", indicatorbackground=[("selected", c["accent"])],
           indicatorforeground=[("selected", c["accent_fg"])], background=[("active", c["bg"])])
    st.configure("TLabelframe", background=c["bg"], bordercolor=c["border"])
    st.configure("TLabelframe.Label", background=c["bg"], foreground=c["muted"])
    # ascenseurs larges (utilisables avec une poursuite oculaire) ; largeur réglable dans reglages.yaml
    try:
        from .config import user_settings
        width = int((user_settings().get("interface") or {}).get("ascenseur", 36))
    except Exception:
        width = 36
    thumb = c["muted"] if _dark_mode() else "#9a9a9a"
    for orient in ("Vertical.TScrollbar", "Horizontal.TScrollbar"):
        st.configure(orient, background=thumb, troughcolor=c["surface"], bordercolor=c["border"],
                     arrowcolor=c["fg"], arrowsize=int(width * s), gripcount=0, lightcolor=thumb, darkcolor=thumb)
        st.map(orient, background=[("pressed", c["accent"]), ("active", c["accent_hover"])],
               lightcolor=[("active", c["accent_hover"])], darkcolor=[("active", c["accent_hover"])])
    st.configure("TMenubutton", background=c["surface"], padding=(pad * 2, pad))
    st.map("TMenubutton", background=[("active", c["hover"])])
    st.configure("Muted.TLabel", foreground=c["muted"])
    root.option_add("*Toplevel.background", c["bg"])
    root.configure(bg=c["bg"])


def combobox(parent, values=None, editable: bool = False, height: int = 15, **kw):
    """Liste déroulante : 15 éléments visibles ; un clic n'importe où sur le champ l'ouvre."""
    from tkinter import ttk
    cb = ttk.Combobox(parent, values=values or [], height=height, state="normal" if editable else "readonly", **kw)
    if not editable:
        def post(_e):
            if str(cb.cget("state")) != "disabled":
                cb.after(1, lambda: cb.tk.call("ttk::combobox::Post", cb))
            return "break"
        cb.bind("<Button-1>", post)
    return cb


def text_options(listbox: bool = False) -> dict:
    """Couleurs des widgets tk classiques (Text, Listbox), avec sélection et curseur bien visibles."""
    c = colors()
    o = {"bg": c["surface"], "fg": c["fg"], "highlightthickness": 1, "highlightbackground": c["border"],
         "highlightcolor": c["accent"], "selectbackground": c["sel_bg"], "selectforeground": c["sel_fg"],
         "borderwidth": 0, "relief": "flat"}
    o["font"] = ("Segoe UI", 10)
    if not listbox:
        o.update(insertbackground=c["fg"], insertwidth=max(2, int(2 * scale())), padx=8, pady=6)
    return o


def prepare(top, w: int | None = None, h: int | None = None) -> None:
    """Fond du thème + taille exprimée en points logiques (adaptée à l'échelle de l'écran)."""
    top.configure(bg=colors()["bg"])
    if w and h:
        s = scale()
        top.geometry(f"{int(w * s)}x{int(h * s)}")


def bring_to_front(top) -> None:
    """Passe la fenêtre au premier plan, même si une autre application est active : Windows
    refuse sinon (« focus stealing ») et ce qu'on tape ou dicte irait dans l'autre fenêtre."""
    try:
        top.update_idletasks()
        hwnd = int(top.wm_frame(), 16)
    except (tk.TclError, ValueError):
        return
    from . import winapi
    threading.Thread(target=lambda: winapi.activate(hwnd), daemon=True).start()


def ensure_started() -> int:
    """Démarre (ou redémarre) le fil des fenêtres si besoin ; renvoie sa génération."""
    global _thread
    with _lock:
        if _thread is None or not _thread.is_alive():
            _ready.clear()
            _thread = threading.Thread(target=_main, name="fenetres", daemon=True)
            _thread.start()
    _ready.wait(10)
    return generation


def run(fn) -> None:
    """Exécute fn(racine) dans le fil des fenêtres."""
    ensure_started()
    _q.put(fn)


# --------------------------------------------------------------- « cliquer <nom> » chez Vocea
# Les boutons Tk ne sont pas visibles par UI Automation : on les lit directement ici.
_TK_TYPES = {"TButton": 50000, "Button": 50000, "TCheckbutton": 50002, "Checkbutton": 50002,
             "TRadiobutton": 50013, "Radiobutton": 50013, "TMenubutton": 50011, "Menubutton": 50011}


def _tk_disabled(w) -> bool:
    try:
        return bool(w.instate(["disabled"]))
    except Exception:
        try:
            return str(w.cget("state")) == "disabled"
        except Exception:
            return False


def _collect_tk(root, hwnd: int) -> list:
    from .ecran import Element
    tops = [root] + [w for w in _descendants(root) if w.winfo_class() == "Toplevel"]
    out = []
    for top in tops:
        try:
            if not top.winfo_viewable():
                continue
            if hwnd and hwnd not in (int(top.wm_frame(), 16), top.winfo_id()):
                continue
        except Exception:
            continue
        for w in _descendants(top):
            try:
                if w.winfo_toplevel() is not top or not w.winfo_viewable():
                    continue
                cls = w.winfo_class()
                x, y = w.winfo_rootx(), w.winfo_rooty()
                rect = (x, y, x + w.winfo_width(), y + w.winfo_height())
                if cls in _TK_TYPES:
                    text = str(w.cget("text") or "").strip()
                    if text and not _tk_disabled(w):
                        out.append(Element(text, _TK_TYPES[cls], rect,
                                           raw=getattr(w, "invoke", None) if cls != "TMenubutton" else None))
                elif cls == "TNotebook":
                    for tab in w.tabs():
                        text = str(w.tab(tab, "text") or "").strip()
                        if text and str(w.tab(tab, "state")) != "disabled":
                            out.append(Element(text, 50019, rect, raw=lambda w=w, tab=tab: w.select(tab)))
            except Exception:
                continue
    for i, e in enumerate(sorted(out, key=lambda e: (e.rect[1] // 10, e.rect[0]))):
        e.order = i
    return out


def _descendants(w):
    for c in w.winfo_children():
        yield c
        yield from _descendants(c)


def own_elements(hwnd: int, timeout: float = 2.0) -> list:
    """Boutons, cases et onglets visibles de la fenêtre Vocea `hwnd`."""
    if _thread is None or not _thread.is_alive() or threading.current_thread() is _thread:
        return []
    result, done = [], threading.Event()

    def job(root):
        try:
            result.extend(_collect_tk(root, hwnd))
        finally:
            done.set()
    _q.put(job)
    done.wait(timeout)
    return list(result)


def invoke(fn, timeout: float = 2.0) -> None:
    """Appelle fn() (un bouton Tk) dans le fil des fenêtres."""
    done = threading.Event()

    def job(_root):
        try:
            fn()
        finally:
            done.set()
    _q.put(job)
    done.wait(timeout)


class SingleWindow:
    """Verrou « une seule fenêtre de ce type » qui se libère tout seul si le fil des fenêtres
    a redémarré entre-temps (sinon une fenêtre perdue empêcherait toute réouverture)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._gen = -1

    def acquire(self) -> bool:
        gen = ensure_started()
        with self._lock:
            if self._gen == gen:
                return False
            self._gen = gen
            return True

    def release(self) -> None:
        with self._lock:
            self._gen = -1


def is_dark() -> bool:
    return _dark_mode()
