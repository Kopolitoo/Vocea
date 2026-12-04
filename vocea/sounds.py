"""Petits sons d'état, joués par la sortie audio normale (et non le « haut-parleur système »
de winsound.Beep, ignoré par certaines configurations)."""
from __future__ import annotations

import io
import logging
import math
import struct
import threading
import wave
import winsound

log = logging.getLogger(__name__)
RATE = 44100

# (fréquences successives en Hz, durée de chaque note en ms)
SOUNDS = {
    "actif": ([660, 990], 70),          # montant : au travail
    "repos": ([990, 660], 90),          # descendant : au repos
    "micro_on": ([880], 60),            # aigu bref : micro rétabli
    "micro_off": ([330], 120),          # grave : micro coupé
    "macro": ([740, 740], 50),          # double : début / fin d'enregistrement de macro
    "erreur": ([220, 180], 120),        # grave double : action impossible
    "pret": ([660, 880, 990], 60),      # démarrage terminé
    "domotique": ([784, 1175], 55),     # deux notes claires : ordre de domotique exécuté
}
_cache: dict[str, bytes] = {}
_lock = threading.Lock()


def _tone(freqs: list[int], ms: int, volume: float = 0.25) -> bytes:
    frames = bytearray()
    n = int(RATE * ms / 1000)
    fade = int(RATE * 0.008)
    for f in freqs:
        for i in range(n):
            env = min(1.0, i / fade, (n - i) / fade)
            frames += struct.pack("<h", int(32767 * volume * env * math.sin(2 * math.pi * f * i / RATE)))
        frames += b"\x00\x00" * int(RATE * 0.015)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(bytes(frames))
    return buf.getvalue()


def play(kind: str) -> None:
    """Joue le son sans bloquer (un fil dédié ; un nouveau son remplace le précédent)."""
    if kind not in SOUNDS:
        return
    if kind not in _cache:
        _cache[kind] = _tone(*SOUNDS[kind])
    data = _cache[kind]

    def run():
        try:
            with _lock:
                winsound.PlaySound(data, winsound.SND_MEMORY | winsound.SND_NODEFAULT)
        except Exception:
            log.exception("Son « %s » impossible", kind)

    threading.Thread(target=run, daemon=True).start()
