"""Point d'entrée : python -m vocea [--console] [--micros]"""
from __future__ import annotations

import argparse
import logging
import sys
from logging.handlers import RotatingFileHandler

from .config import LOGS_DIR, Config


def setup_logging(console: bool) -> None:
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    handlers: list[logging.Handler] = [
        RotatingFileHandler(LOGS_DIR / "vocea.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    ]
    if console and sys.stdout is not None:
        handlers.append(logging.StreamHandler(sys.stdout))
    logging.basicConfig(level=logging.INFO, handlers=handlers,
                        format="%(asctime)s %(levelname)-7s %(name)s : %(message)s", datefmt="%H:%M:%S")
    for noisy in ("httpx", "httpx2", "huggingface_hub", "faster_whisper"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def main() -> int:
    ap = argparse.ArgumentParser(prog="vocea", description="Dictée et commandes vocales locales")
    ap.add_argument("--console", action="store_true", help="affiche le journal dans la console")
    ap.add_argument("--micros", action="store_true", help="liste les micros disponibles et quitte")
    args = ap.parse_args()

    if args.micros:
        from .audio import list_input_devices
        print("\n".join(list_input_devices()))
        return 0

    setup_logging(args.console)
    log = logging.getLogger("vocea")

    from . import winapi
    winapi.set_dpi_aware()
    if not winapi.single_instance():
        log.warning("Vocea est déjà lancé.")
        return 1

    from .engine import Engine
    from .tray import Tray

    cfg = Config()
    engine = Engine(cfg)
    tray = Tray(engine)
    engine.start()
    log.info("Démarrage…")
    tray.run()
    log.info("Arrêt.")
    logging.shutdown()
    # sortie franche : un fil de fenêtres (Tk) encore actif ne doit pas garder Vocea en vie,
    # sinon la relance serait bloquée par la vérification « déjà lancé »
    import os
    os._exit(0)


if __name__ == "__main__":
    sys.exit(main())
