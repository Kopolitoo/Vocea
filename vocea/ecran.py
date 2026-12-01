"""« cliquer valider » : trouve un élément de l'écran par son nom (UI Automation) et clique dessus.

Les noms viennent de Windows (UI Automation, comme les lecteurs d'écran) : boutons, menus,
liens, onglets, cases à cocher… de la fenêtre active et des menus ouverts. Le clic est un vrai
clic de souris au centre de l'élément ; le pointeur revient ensuite où il était (Prunel).
"""
from __future__ import annotations

import logging
import os
import re
import threading
import time
import unicodedata
from dataclasses import dataclass

from rapidfuzz import fuzz

log = logging.getLogger(__name__)

# types de contrôles UI Automation (UIA_*ControlTypeId) qu'on peut cliquer, et leur nom parlé
CLICKABLE = {
    50000: "bouton", 50002: "case à cocher", 50003: "liste déroulante", 50005: "lien",
    50007: "élément de liste", 50011: "menu", 50013: "bouton radio", 50019: "onglet",
    50024: "élément d'arbre", 50029: "élément", 50031: "bouton partagé", 50004: "champ",
}
MENU_WINDOW_TYPES = {50009, 50010}          # Menu, MenuBar : fenêtres de menu ouvertes
PROTECTED_EXES = {"credentialuibroker.exe", "consent.exe", "logonui.exe"}   # Windows Hello, UAC, connexion
SECURITY_DIALOG_CLASS = "Credential Dialog Xaml Host"   # Windows Hello et contrôle de compte (UAC)


def _class_name(hwnd: int) -> str:
    import ctypes
    buf = ctypes.create_unicode_buffer(256)
    ctypes.windll.user32.GetClassNameW(hwnd, buf, 256)
    return buf.value
TYPE_PRIORITY = {50000: 0, 50011: 0, 50005: 1, 50019: 1, 50002: 1, 50013: 1, 50031: 0}

_tls = threading.local()


@dataclass
class Element:
    name: str
    control_type: int
    rect: tuple[int, int, int, int]          # gauche, haut, droite, bas (pixels physiques)
    order: int = 0                            # ordre de lecture (haut-gauche d'abord)
    raw: object = None
    own: bool = False                         # bouton d'une fenêtre de Vocea (raw = son action)

    @property
    def center(self) -> tuple[int, int]:
        l, t, r, b = self.rect
        return (l + r) // 2, (t + b) // 2

    @property
    def kind(self) -> str:
        return CLICKABLE.get(self.control_type, "élément")


def norm(s: str) -> str:
    """« &Valider… » -> « valider » : sans accents, majuscules, raccourcis ni ponctuation."""
    s = s.replace("&", "")
    s = re.sub(r"\s*\(?(ctrl|alt|maj|shift)\+\S+\)?", " ", s, flags=re.IGNORECASE)   # « Copier Ctrl+C »
    s = unicodedata.normalize("NFD", s.lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    s = re.sub(r"[^\w]+", " ", s)
    return " ".join(s.split())


# ------------------------------------------------------------------- choix de l'élément
def best_match(spoken: str, elements: list[Element], min_score: int = 82) -> tuple[Element | None, int]:
    """L'élément dont le nom correspond le mieux, et le nombre d'éléments de même nom."""
    scored = _scored(spoken, elements, min_score)
    if not scored:
        return None, 0
    top = scored[0]
    same = sum(1 for s in scored if s[0] == top[0])
    return top[3], same


def tied(spoken: str, elements: list[Element], min_score: int = 82) -> list[Element]:
    """Tous les éléments à égalité en tête (même nom), dans l'ordre de lecture : on les numérote."""
    scored = _scored(spoken, elements, min_score)
    if not scored:
        return []
    best = scored[0][0]
    same = [s[3] for s in scored if s[0] == best]
    return sorted(same, key=lambda e: (e.rect[1] // 10, e.rect[0]))


def _scored(spoken: str, elements: list[Element], min_score: int) -> list:
    want = norm(spoken)
    if not want:
        return []
    scored = []
    for e in elements:
        n = norm(e.name)
        if not n:
            continue
        if n == want:
            score = 100
        elif n.startswith(want + " ") or n.startswith(want):
            score = 92                         # « enregistrer » -> « Enregistrer sous… »
        elif want in n.split():
            score = 86                         # mot entier dans un nom plus long
        else:
            score = int(fuzz.ratio(want, n))   # « valide » / « valider »
        if score >= min_score:
            scored.append((score, -TYPE_PRIORITY.get(e.control_type, 2), -e.order, e))
    scored.sort(key=lambda x: (x[0], x[1], x[2]), reverse=True)
    return scored


# ------------------------------------------------------------------- UI Automation
def _uia():
    """Objet IUIAutomation propre au fil (COM s'initialise par fil)."""
    u = getattr(_tls, "uia", None)
    if u is None:
        import comtypes
        import comtypes.client
        try:
            comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
        except OSError:
            pass                                # déjà initialisé dans ce fil
        comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen import UIAutomationClient as U
        u = comtypes.client.CreateObject(U.CUIAutomation, interface=U.IUIAutomation)
        _tls.uia, _tls.U = u, U
    return u, _tls.U


def _collect(root, uia, U, out: list[Element], limit: int) -> None:
    cache = uia.CreateCacheRequest()
    for pid in (U.UIA_NamePropertyId, U.UIA_ControlTypePropertyId, U.UIA_BoundingRectanglePropertyId,
                U.UIA_IsOffscreenPropertyId, U.UIA_IsEnabledPropertyId):
        cache.AddProperty(pid)
    cond = uia.CreateAndCondition(uia.ControlViewCondition,
                                  uia.CreatePropertyCondition(U.UIA_IsOffscreenPropertyId, False))
    found = root.FindAllBuildCache(U.TreeScope_Descendants, cond, cache)
    for i in range(min(found.Length, limit)):
        el = found.GetElement(i)
        try:
            ct = el.CachedControlType
            if ct not in CLICKABLE or not el.CachedIsEnabled:
                continue
            name = (el.CachedName or "").strip()
            r = el.CachedBoundingRectangle
            rect = (r.left, r.top, r.right, r.bottom)
            if not name or rect[2] - rect[0] < 2 or rect[3] - rect[1] < 2:
                continue
            out.append(Element(name, ct, rect, raw=el))
        except Exception:
            continue


def list_elements(hwnd: int, limit: int = 4000) -> list[Element]:
    """Éléments cliquables visibles de la fenêtre `hwnd` et des menus ouverts."""
    uia, U = _uia()
    out: list[Element] = []
    try:
        _collect(uia.ElementFromHandle(hwnd), uia, U, out, limit)
    except Exception as ex:
        log.warning("UI Automation : fenêtre illisible (%s)", ex)
    # menus déroulants et contextuels : fenêtres à part, enfants directs du bureau
    try:
        root = uia.GetRootElement()
        menus = root.FindAll(U.TreeScope_Children, uia.CreateOrCondition(
            uia.CreatePropertyCondition(U.UIA_ControlTypePropertyId, 50009),
            uia.CreatePropertyCondition(U.UIA_ClassNamePropertyId, "#32768")))
        for i in range(menus.Length):
            _collect(menus.GetElement(i), uia, U, out, limit)
    except Exception:
        pass
    out.sort(key=lambda e: (e.rect[1] // 8, e.rect[0]))      # ordre de lecture
    for i, e in enumerate(out):
        e.order = i
    return out


def click(element: Element, button: str = "left", double: bool = False) -> None:
    """Vrai clic au centre de l'élément ; le pointeur revient ensuite à sa place."""
    from pynput import mouse
    m = mouse.Controller()
    old = m.position
    btn = mouse.Button.right if button == "right" else mouse.Button.left
    try:
        m.position = element.center
        time.sleep(0.03)
        m.click(btn, 2 if double else 1)
        time.sleep(0.05)
    finally:
        m.position = old


def press(el: Element, button: str = "left", double: bool = False) -> None:
    """Clique sur l'élément : bouton de Vocea appelé directement, sinon vrai clic de souris."""
    if button == "left" and not double and el.own and callable(el.raw):
        from . import ui
        ui.invoke(el.raw)                  # comme un clic, sans bouger la souris
    else:
        click(el, button, double)


def _choose_or_click(spoken: str, elements: list[Element], button: str, double: bool, choose,
                     where: str, ms: float) -> tuple[bool, str]:
    same = tied(spoken, elements)
    if len(same) > 1 and choose is not None:
        log.info("Cliquer « %s »%s : %d éléments de même nom (« %s ») : numérotés (%.0f ms)",
                 spoken, where, len(same), same[0].name, ms)
        choose(same, button, double)
        return True, f"{len(same)} « {same[0].name} » : dites « numéro 1 », « numéro 2 »…"
    el = same[0]
    log.info("Cliquer « %s »%s -> %s « %s »%s (%.0f ms, %d éléments)", spoken, where, el.kind, el.name,
             f", {len(same)} de même nom : le premier" if len(same) > 1 else "", ms, len(elements))
    press(el, button, double)
    return True, f"{el.kind} « {el.name} »"


def _click_own(hwnd: int, spoken: str, button: str, double: bool, t0: float, choose) -> tuple[bool, str]:
    """Fenêtres de Vocea (Tk) : UI Automation n'y voit aucun bouton, on les lit directement."""
    from . import ui
    elements = ui.own_elements(hwnd)
    for e in elements:
        e.own = True
    ms = (time.perf_counter() - t0) * 1000
    if not tied(spoken, elements):
        log.info("Cliquer « %s » dans Vocea : introuvable parmi %d éléments (%.0f ms) : %s", spoken,
                 len(elements), ms, ", ".join(sorted({e.name for e in elements})[:20]))
        return False, f"« {spoken} » introuvable dans la fenêtre"
    return _choose_or_click(spoken, elements, button, double, choose, " dans Vocea", ms)


def find_and_click(hwnd: int, spoken: str, button: str = "left", double: bool = False,
                   choose=None) -> tuple[bool, str]:
    """Renvoie (cliqué, message pour la vignette). Plusieurs éléments de même nom : si `choose`
    est donné, choose(éléments, bouton, double) les fait numéroter au lieu de cliquer le premier."""
    from . import winapi
    exe = winapi.window_exe(hwnd)
    security = exe in PROTECTED_EXES or (not exe and _class_name(hwnd) == SECURITY_DIALOG_CLASS)
    if security:
        # Windows cache le contenu de ces fenêtres et refuse les clics et touches simulés.
        # Seul l'assistant d'accessibilité (statut UIAccess, voir outils/acces) peut y cliquer.
        from . import acces
        what = "Windows Hello" if exe == "credentialuibroker.exe" else "Contrôle de compte"
        if exe != "logonui.exe" and acces.available():
            ok, why = acces.click(spoken)
            log.info("Cliquer « %s » dans %s (assistant d'accessibilité) : %s", spoken, what, why)
            return ok, (f"{what} : « {spoken} »" if ok else f"{what} : {why}")
        log.info("Cliquer « %s » : fenêtre de sécurité Windows protégée (%s)", spoken, exe or "?")
        return False, "Fenêtre de sécurité Windows : regardez la caméra, ou cliquez avec Prunel"
    t0 = time.perf_counter()
    if winapi.window_pid(hwnd) == os.getpid():
        return _click_own(hwnd, spoken, button, double, t0, choose)
    elements = list_elements(hwnd)
    if not tied(spoken, elements):
        # les navigateurs (Brave, Chrome, Edge) n'exposent leur page qu'après une 1re demande
        time.sleep(0.3)
        elements = list_elements(hwnd)
    ms = (time.perf_counter() - t0) * 1000
    if not elements:
        # fenêtre illisible : souvent un programme lancé en administrateur (installateur), que
        # Windows interdit à Vocea de lire. L'assistant d'accessibilité, lui, y a accès.
        from . import acces
        if acces.available():
            ok, why = acces.click(spoken)
            log.info("Cliquer « %s » dans %s (fenêtre illisible, assistant d'accessibilité) : %s",
                     spoken, exe or "?", why)
            if ok:
                return True, f"bouton « {spoken} » (programme administrateur)"
            if "introuvable" in why:
                return False, f"« {spoken} » introuvable dans la fenêtre"
    if not tied(spoken, elements):
        names = sorted({e.name for e in elements if e.control_type in (50000, 50011, 50031)})[:15]
        log.info("Cliquer « %s » : introuvable parmi %d éléments (%.0f ms). Boutons et menus : %s",
                 spoken, len(elements), ms, ", ".join(names))
        return False, f"« {spoken} » introuvable dans la fenêtre"
    return _choose_or_click(spoken, elements, button, double, choose, "", ms)
