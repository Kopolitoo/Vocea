"""Apprentissage de prononciations.

On fait prononcer un mot ou une expression plusieurs fois ; chaque transcription
de Whisper différente de la forme écrite devient un remplacement
« entendu -> écrit ». La forme écrite est aussi ajoutée aux mots prioritaires
envoyés à Whisper. Les enregistrements sont conservés (data/prononciations)
pour un futur entraînement du modèle sur votre voix.
"""
from __future__ import annotations

import json
import re
import wave
from datetime import datetime
from pathlib import Path

import numpy as np
import yaml

from .config import CONFIG_DIR, ROOT, normalize_phrase, strip_accents

LEARNED_FILE = CONFIG_DIR / "vocabulaire_appris.yaml"
SAMPLES_DIR = ROOT / "data" / "prononciations"


def clean_heard(text: str) -> str:
    """Retire la ponctuation de début/fin ajoutée par Whisper."""
    return re.sub(r"^[\s\W_]+|[\s.,;:!?…]+$", "", text.strip())


def _slug(s: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", strip_accents(s).lower()).strip("_")
    return s[:40] or "mot"


class PronunciationLearner:
    def __init__(self, written: str) -> None:
        self.written = written.strip()
        self.samples: list[tuple[np.ndarray, str]] = []

    def add(self, audio: np.ndarray, heard: str) -> None:
        self.samples.append((audio, clean_heard(heard)))

    def variants(self) -> list[tuple[str, int, bool]]:
        """[(variante, nombre d'occurrences, déjà correcte ?)] dans l'ordre d'apparition."""
        target = normalize_phrase(self.written)
        seen: dict[str, list] = {}
        for _, heard in self.samples:
            key = normalize_phrase(heard)
            if not key:
                continue
            if key not in seen:
                seen[key] = [heard, 0, key == target or heard == self.written]
            seen[key][1] += 1
        return [tuple(v) for v in seen.values()]

    def save(self, selected: list[str]) -> Path:
        data = {}
        if LEARNED_FILE.exists():
            data = yaml.safe_load(LEARNED_FILE.read_text(encoding="utf-8-sig")) or {}
        prio = list(data.get("mots_prioritaires") or [])
        if self.written not in prio:
            prio.append(self.written)
        repl = dict(data.get("remplacements") or {})
        for v in selected:
            if normalize_phrase(v) and normalize_phrase(v) != normalize_phrase(self.written):
                repl[v] = self.written
        data["mots_prioritaires"] = prio
        data["remplacements"] = repl
        header = ("# Prononciations apprises (menu de l'icône → « Apprendre une prononciation… »).\n"
                  "# Vous pouvez modifier ou supprimer des lignes ; le fichier est rechargé automatiquement.\n")
        LEARNED_FILE.parent.mkdir(parents=True, exist_ok=True)
        LEARNED_FILE.write_text(header + yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
                                encoding="utf-8")
        self._save_audio()
        return LEARNED_FILE

    def _save_audio(self) -> None:
        folder = SAMPLES_DIR / _slug(self.written)
        folder.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        meta = []
        for i, (audio, heard) in enumerate(self.samples):
            name = f"{stamp}_{i}.wav"
            with wave.open(str(folder / name), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(16000)
                w.writeframes((np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes())
            meta.append({"fichier": name, "ecrit": self.written, "entendu": heard})
        index = folder / "index.jsonl"
        with open(index, "a", encoding="utf-8") as f:
            for m in meta:
                f.write(json.dumps(m, ensure_ascii=False) + "\n")
