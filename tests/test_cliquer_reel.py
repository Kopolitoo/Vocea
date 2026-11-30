"""Essai réel (manuel) : une boîte de dialogue Windows Oui / Non / Annuler ; Vocea clique « Non »
par son nom. Déplace vraiment la souris (puis la remet en place).
Lancer : .venv\\Scripts\\python.exe tests\\test_cliquer_reel.py"""
import ctypes
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pynput import mouse

from vocea import ecran, winapi


def main() -> int:
    winapi.set_dpi_aware()
    u = ctypes.windll.user32
    res = {}
    th = threading.Thread(target=lambda: res.update(r=u.MessageBoxW(0, "Essai de Vocea : quel bouton ?",
                                                                    "Vocea essai cliquer", 0x3 | 0x40000)))
    th.start()
    time.sleep(1.2)
    h = u.FindWindowW(None, "Vocea essai cliquer")
    before = mouse.Controller().position
    ok, msg = ecran.find_and_click(h, "non")
    th.join(5)
    back = mouse.Controller().position == before
    print(f"cliqué : {ok} ({msg}) ; la boîte a reçu « Non » : {res.get('r') == 7} ; pointeur revenu : {back}")
    return 0 if ok and res.get("r") == 7 and back else 1


if __name__ == "__main__":
    sys.exit(main())
