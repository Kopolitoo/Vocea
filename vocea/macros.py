"""Enregistrement et lecture de macros souris + clavier."""
from __future__ import annotations

import json
import logging
import threading
import time
from datetime import datetime
from pathlib import Path

from pynput import keyboard, mouse

from . import winapi
from .config import MACROS_DIR

log = logging.getLogger(__name__)

_BUTTONS = {"left": mouse.Button.left, "right": mouse.Button.right, "middle": mouse.Button.middle}


class MacroRecorder:
    def __init__(self) -> None:
        self.events: list[dict] = []
        self._t0 = 0.0
        self._last_move = 0.0
        self._ml = None
        self._kl = None
        self.active = False

    def _t(self) -> float:
        return round(time.perf_counter() - self._t0, 4)

    def start(self) -> None:
        self.events = []
        self._t0 = time.perf_counter()
        self.active = True

        def on_move(x, y, *a):
            now = time.perf_counter()
            if now - self._last_move >= 0.015:
                self._last_move = now
                self.events.append({"t": self._t(), "type": "move", "x": x, "y": y})

        def on_click(x, y, button, pressed, *a):
            self.events.append({"t": self._t(), "type": "click", "x": x, "y": y,
                                "button": button.name, "pressed": pressed})

        def on_scroll(x, y, dx, dy, *a):
            self.events.append({"t": self._t(), "type": "scroll", "x": x, "y": y, "dx": dx, "dy": dy})

        def key_vk(k):
            vk = getattr(k, "vk", None)
            if vk is None and hasattr(k, "value"):
                vk = getattr(k.value, "vk", None)
            return vk

        def on_press(k, *a):
            vk = key_vk(k)
            if vk:
                self.events.append({"t": self._t(), "type": "key", "vk": vk, "pressed": True})

        def on_release(k, *a):
            vk = key_vk(k)
            if vk:
                self.events.append({"t": self._t(), "type": "key", "vk": vk, "pressed": False})

        self._ml = mouse.Listener(on_move=on_move, on_click=on_click, on_scroll=on_scroll)
        self._kl = keyboard.Listener(on_press=on_press, on_release=on_release)
        self._ml.start()
        self._kl.start()
        log.info("Enregistrement de macro démarré")

    def stop(self) -> Path | None:
        if not self.active:
            return None
        self.active = False
        for l in (self._ml, self._kl):
            if l:
                l.stop()
        MACROS_DIR.mkdir(parents=True, exist_ok=True)
        data = {"cree": datetime.now().isoformat(timespec="seconds"), "coordonnees": "physiques",
                "evenements": self.events}
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = MACROS_DIR / f"macro_{stamp}.json"
        for p in (path, MACROS_DIR / "derniere.json"):
            p.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        log.info("Macro enregistrée : %s (%d événements)", path.name, len(self.events))
        return path


def play_macro(name: str, speed: float = 1.0) -> None:
    path = Path(name)
    if not path.is_absolute():
        path = MACROS_DIR / name
    if path.suffix == "":
        path = path.with_suffix(".json")
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, list):
        data = {"evenements": data}
    events = data.get("evenements", [])
    windows = data.get("fenetres", [])
    # anciennes macros enregistrées en coordonnées « logiques » (avant la prise en compte du DPI)
    scale = 1.0 if data.get("coordonnees") == "physiques" else winapi.system_scale()
    handles: dict[int, int] = {}
    origins: dict[int, tuple[int, int]] = {}

    # retrouve toutes les fenêtres avant de commencer (pas de clic au hasard)
    for ev in events:
        i = ev.get("fen")
        if i is not None and i not in handles:
            spec = windows[i]
            hwnd = find_window(spec)
            if not hwnd:
                raise MacroError(f"fenêtre introuvable : {spec.get('titre') or spec.get('classe')} "
                                 f"({spec.get('exe', '?')})")
            handles[i] = hwnd

    def pos(ev) -> tuple[int, int]:
        i = ev.get("fen")
        if i is None:
            return round(ev["x"] * scale), round(ev["y"] * scale)
        if i not in origins:
            # au premier usage : on amène la fenêtre devant pour que le clic l'atteigne
            if data.get("activer", True) and not winapi.activate(handles[i]):
                raise MacroError("impossible de mettre la fenêtre au premier plan : "
                                 f"{winapi.window_title(handles[i])}")
            # repère : coin de la fenêtre (cadre compris), comme Dragon ; « client » en option
            origins[i] = (winapi.client_origin(handles[i]) if data.get("repere") == "client"
                          else winapi.window_origin(handles[i]))
        ox, oy = origins[i]
        return ox + ev["x"], oy + ev["y"]

    m = mouse.Controller()
    t_prev = events[0]["t"] if events else 0.0
    held_vk: set[int] = set()
    held_btn: set = set()
    try:
        for ev in events:
            wait = (ev["t"] - t_prev) / max(speed, 0.01)
            if wait > 0:
                time.sleep(min(wait, 10))
            t_prev = ev["t"]
            kind = ev["type"]
            if kind == "move":
                m.position = pos(ev)
            elif kind == "click":
                m.position = pos(ev)
                btn = _BUTTONS.get(ev["button"], mouse.Button.left)
                if ev["pressed"]:
                    m.press(btn)
                    held_btn.add(btn)
                else:
                    m.release(btn)
                    held_btn.discard(btn)
            elif kind == "scroll":
                m.position = pos(ev)
                m.scroll(ev["dx"], ev["dy"])
            elif kind == "key":
                if ev["pressed"]:
                    winapi.key_down(ev["vk"])
                    held_vk.add(ev["vk"])
                else:
                    winapi.key_up(ev["vk"])
                    held_vk.discard(ev["vk"])
    except BaseException:
        # en cas d'erreur seulement : ne rien laisser enfoncé. Une macro qui se termine
        # normalement peut volontairement laisser une touche maintenue (« maintenir Shift »).
        for vk in held_vk:
            winapi.key_up(vk)
        for btn in held_btn:
            m.release(btn)
        raise


class MacroError(RuntimeError):
    pass


def _exe_base(name: str) -> str:
    n = (name or "").lower()
    return n[:-4] if n.endswith(".exe") else n


def find_window(spec: dict, windows: list[dict] | None = None) -> int | None:
    """Retrouve la fenêtre de référence d'une macro : même classe, même programme,
    titre le plus proche ; la fenêtre au premier plan est préférée."""
    from rapidfuzz import fuzz

    windows = windows if windows is not None else winapi.list_windows()
    cls, exe, title = spec.get("classe", ""), _exe_base(spec.get("exe", "")), spec.get("titre", "")
    cands = [w for w in windows if w["classe"] == cls and (not exe or _exe_base(w["exe"]) == exe)]
    if spec.get("titre_contient"):
        cands = [w for w in cands if spec["titre_contient"].lower() in w["titre"].lower()]
    if not cands and exe:
        return None
    if not cands:
        return None
    for w in cands:
        if title and w["titre"] == title:
            return w["hwnd"]
    fg = winapi.foreground_window()
    best = max(cands, key=lambda w: (fuzz.token_set_ratio(w["titre"], title) if title else 0) + (5 if w["hwnd"] == fg else 0))
    return best["hwnd"]
