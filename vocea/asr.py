"""Transcription avec faster-whisper sur la carte graphique."""
from __future__ import annotations

import logging
import os
import sys
import time
from pathlib import Path

import numpy as np

from .config import MODELS_DIR

log = logging.getLogger(__name__)


def setup_cuda_dlls() -> None:
    """Rend visibles les DLL CUDA (cuBLAS, cuDNN) installées via pip."""
    base = Path(sys.prefix) / "Lib" / "site-packages" / "nvidia"
    if not base.exists():
        return
    for sub in base.iterdir():
        b = sub / "bin"
        if b.is_dir():
            try:
                os.add_dll_directory(str(b))
            except (OSError, AttributeError):
                pass
            os.environ["PATH"] = str(b) + os.pathsep + os.environ.get("PATH", "")


class Transcriber:
    def __init__(self, cfg: dict) -> None:
        self.cfg = cfg
        self.model = None
        self.device = None

    def load(self) -> None:
        setup_cuda_dlls()
        from faster_whisper import WhisperModel

        name = self.cfg.get("modele", "large-v3-turbo")
        device = self.cfg.get("peripherique", "cuda")
        compute = self.cfg.get("precision", "int8_float16")
        root = str(MODELS_DIR / "whisper")
        t = time.perf_counter()

        def make(dev, comp):
            try:  # modèle déjà présent : aucun accès réseau
                return WhisperModel(name, device=dev, compute_type=comp, download_root=root, local_files_only=True)
            except Exception as e:
                if "local" not in str(e).lower() and "snapshot" not in str(e).lower() and "find" not in str(e).lower():
                    raise
                log.info("Téléchargement du modèle Whisper « %s » (une seule fois)…", name)
                return WhisperModel(name, device=dev, compute_type=comp, download_root=root)

        try:
            self.model = make(device, compute)
            self.device = device
        except Exception as e:
            log.error("Impossible d'utiliser %s (%s) : %s. Repli sur le processeur.", device, compute, e)
            self.model = make("cpu", "int8")
            self.device = "cpu"
        log.info("Modèle Whisper « %s » chargé sur %s en %.1f s", name, self.device, time.perf_counter() - t)
        self.transcribe(np.zeros(16000, dtype=np.float32))  # préchauffage

    def transcribe(self, audio: np.ndarray, hotwords: str = "", prompt: str = "") -> tuple[str, dict]:
        t = time.perf_counter()
        segments, info = self.model.transcribe(
            audio,
            language=self.cfg.get("langue", "fr"),
            beam_size=int(self.cfg.get("taille_faisceau", 5)),
            vad_filter=False,
            condition_on_previous_text=False,
            without_timestamps=True,
            hotwords=hotwords or None,
            initial_prompt=prompt or None,
            temperature=[0.0, 0.2, 0.4],
        )
        parts, no_speech, logprob = [], [], []
        for s in segments:
            parts.append(s.text)
            no_speech.append(s.no_speech_prob)
            logprob.append(s.avg_logprob)
        text = "".join(parts).strip()
        meta = {
            "duree_audio": len(audio) / 16000,
            "temps": time.perf_counter() - t,
            "no_speech": max(no_speech) if no_speech else 1.0,
            "logprob": min(logprob) if logprob else -10.0,
        }
        return text, meta
