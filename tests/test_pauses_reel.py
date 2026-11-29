"""Pauses courtes / longues avec le vrai Whisper (sans micro, sans frappe réelle).

python tests/test_pauses_reel.py dossier   (a.wav, b.wav, c.wav, d.wav)
a + pause 0,6 s + b + pause 2,5 s + c + pause 2,5 s + d + bruit bref
Attendu : a et b forment une seule phrase ; un point avant c et avant d ; le bruit est ignoré.
"""
import sys
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vocea import engine as engine_mod
from vocea.asr import Transcriber
from vocea.audio import CHUNK, Segmenter, SileroVAD
from vocea.commands import VoskGrammar
from vocea.config import MODELS_DIR, Config
from vocea.engine import ACTIVE, Engine
from vocea.textproc import TextProcessor


def wav(p):
    with wave.open(str(p)) as w:
        a = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    idx = np.flatnonzero(np.abs(a) > 0.01)            # retire les silences ajoutés par la synthèse vocale
    return a[max(idx[0] - 800, 0): idx[-1] + 800]


def main(folder):
    f = Path(folder)
    cfg = Config()
    cfg.settings["sons"] = False
    e = Engine(cfg)
    e.asr = Transcriber(cfg.section("reconnaissance")); e.asr.load()
    e.vosk = VoskGrammar(MODELS_DIR / cfg.section("commandes")["modele_vosk"])
    e.text = TextProcessor(cfg.settings, cfg.vocab_words, cfg.vocab_replacements)
    e._rebuild_grammar()
    e.state = ACTIVE
    out = []

    def fake_insert(text, hwnd=None, exe=None):
        out.append(text)
        e.ctx_hwnd = hwnd
        e.ctx_history += text
    e.insert = fake_insert
    engine_mod.winapi.foreground_window = lambda: 42
    engine_mod.winapi.window_exe = lambda h: "notepad.exe"

    rng = np.random.default_rng(1)
    sil = lambda s: (rng.standard_normal(int(16000 * s)) * 0.002).astype(np.float32)
    # « gargouillis » : 120 ms de bruit grave
    t = np.arange(int(16000 * 0.12)) / 16000
    burp = (0.3 * np.sin(2 * np.pi * 90 * t) * rng.standard_normal(len(t))).astype(np.float32)
    stream = np.concatenate([sil(0.5), wav(f / "a.wav"), sil(0.6), wav(f / "b.wav"), sil(2.5),
                             wav(f / "c.wav"), sil(2.5), wav(f / "d.wav"), sil(1.5), burp, sil(2.0)])
    seg = Segmenter(SileroVAD(), cfg.section("detection_parole"))
    for i in range(0, len(stream) - CHUNK, CHUNK):
        s = seg.feed(stream[i:i + CHUNK])
        if s is not None:
            info = dict(seg.last_info, fin=1000.0 + (i + CHUNK) / 16000)   # horloge = temps audio
            print(f'segment {len(s)/16000:.2f}s fin={info["fin"]:.2f} voix={info["voix_ms"]:.0f}ms pending_avant={e._pending}')
            e.handle(s, info)
            print('   ->', out[-1:] , 'pending', e._pending)
    # fin : la minuterie ajoute le point retenu après la pause
    if e._pending:
        engine_mod.time.time = lambda: e._pending["fin_voix"] + 5
        e._check_pending()
    text = "".join(out)
    print("RÉSULTAT :", repr(text))


if __name__ == "__main__":
    main(sys.argv[1])


