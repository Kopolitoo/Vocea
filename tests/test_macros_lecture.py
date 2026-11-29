"""Lecture des macros avec souris et clavier simulés (aucun vrai clic).

python tests/test_macros_lecture.py
"""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vocea import macros, winapi
from vocea.config import MACROS_DIR

winapi.set_dpi_aware()
log = []


class FakeMouse:
    def __init__(self):
        self._pos = (0, 0)

    @property
    def position(self):
        return self._pos

    @position.setter
    def position(self, p):
        self._pos = p
        log.append(("pos", p))

    def press(self, b): log.append(("press", b.name, self._pos))
    def release(self, b): log.append(("release", b.name, self._pos))
    def scroll(self, dx, dy): log.append(("scroll", dx, dy))


macros.mouse.Controller = FakeMouse
winapi.key_down = lambda vk: log.append(("keydown", vk))
winapi.key_up = lambda vk: log.append(("keyup", vk))

# 1) coordonnées relatives à une fenêtre réelle (la barre des tâches existe toujours)
tmp = Path(tempfile.mkdtemp())
m = {"coordonnees": "physiques", "activer": False, "fenetres": [{"exe": "explorer", "titre": "", "classe": "Shell_TrayWnd"}],
     "evenements": [{"t": 0, "type": "click", "button": "left", "pressed": True, "x": 10, "y": 20, "fen": 0},
                    {"t": 0.01, "type": "click", "button": "left", "pressed": False, "x": 10, "y": 20, "fen": 0}]}
(tmp / "t.json").write_text(json.dumps(m))
macros.play_macro(str(tmp / "t.json"))
ox, oy = winapi.window_origin(macros.find_window(m["fenetres"][0]))
assert log[1] == ("press", "left", (ox + 10, oy + 20)), log
print(f"1. clic relatif à la barre des tâches -> écran ({ox + 10}, {oy + 20}) : OK")

# 2) fenêtre absente : erreur AVANT toute action
log.clear()
m["fenetres"][0] = {"exe": "inexistant", "titre": "x", "classe": "PasDeTelleClasse"}
(tmp / "t.json").write_text(json.dumps(m))
try:
    macros.play_macro(str(tmp / "t.json"))
    raise AssertionError("aurait dû échouer")
except macros.MacroError as e:
    assert log == [], log
    print("2. fenêtre absente -> refus sans aucun clic :", e)

# 3) « maintenir » : la touche reste enfoncée à la fin
log.clear()
macros.play_macro(str(MACROS_DIR / "dragon" / "maintenir_shift.json"))
assert log == [("keydown", 0x10)], log
log.clear()
macros.play_macro(str(MACROS_DIR / "dragon" / "relachez_shift.json"))
assert log == [("keyup", 0x10)], log
print("3. maintenir / relâcher Shift : OK")

# 4) les 32 macros Dragon : quelles fenêtres sont trouvables maintenant ?
wins = winapi.list_windows()
for f in sorted((MACROS_DIR / "dragon").glob("*.json")):
    d = json.loads(f.read_text(encoding="utf-8"))
    status = []
    for w in d["fenetres"]:
        status.append(("✓ " if macros.find_window(w, wins) else "✗ ") + f"{w['exe']}/{w['classe']}")
    n = sum(e["type"] == "click" for e in d["evenements"])
    print(f"   {f.stem:28} {n} clic(s)  {' | '.join(status) or '(clavier seul)'}")


