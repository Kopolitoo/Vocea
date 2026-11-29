import sys
from pathlib import Path
from types import SimpleNamespace as E

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vocea.editor import key_from_event
from vocea.winapi import parse_combo

CTRL, SHIFT, ALT = 0x4, 0x1, 0x20000


def test_capture():
    assert key_from_event(E(keysym="s", char="\x13", state=CTRL)) == "ctrl+s"
    assert key_from_event(E(keysym="S", char="S", state=CTRL | SHIFT)) == "ctrl+shift+s"
    assert key_from_event(E(keysym="Tab", char="\t", state=SHIFT)) == "shift+tab"
    assert key_from_event(E(keysym="F4", char="", state=ALT)) == "alt+f4"
    assert key_from_event(E(keysym="Return", char="\r", state=0)) == "enter"
    assert key_from_event(E(keysym="colon", char=":", state=CTRL)) == "ctrl+:"
    assert key_from_event(E(keysym="question", char="?", state=SHIFT)) == "?"
    assert key_from_event(E(keysym="plus", char="+", state=CTRL)) == "ctrl++"
    assert key_from_event(E(keysym="Control_L", char="", state=0)) is None
    for combo in ("ctrl+s", "ctrl+shift+s", "shift+tab", "alt+f4", "enter", "ctrl+:", "ctrl++"):
        parse_combo(combo)   # toutes utilisables par Vocea
