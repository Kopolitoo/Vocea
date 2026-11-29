"""Vérifie que l'application complète démarre (icône + moteur), micro coupé."""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vocea.__main__ import setup_logging
from vocea.config import Config
from vocea.engine import ACTIVE, ERROR, LOADING, Engine
from vocea.tray import Tray

setup_logging(console=True)
cfg = Config()
cfg.settings["sons"] = False
eng = Engine(cfg)
eng.muted = True              # aucun son capté, donc aucune frappe
tray = Tray(eng)
tray.icon.run_detached()
eng.start()
t = time.time()
while eng.state == LOADING and time.time() - t < 120:
    time.sleep(0.5)
print("ÉTAT :", eng.state, "| micro coupé :", eng.muted, "| erreur :", eng.error)
eng.set_muted(False)          # ouvre réellement le micro…
time.sleep(1.0)
ok_mic = eng.audio.running
eng.set_muted(True)           # …et le referme aussitôt
print("Micro ouvert puis refermé :", ok_mic, not eng.audio.running)
tray._quit()
sys.exit(0 if eng.state == ACTIVE and ok_mic else 1)
