"""Capture micro + détection de parole (Silero VAD) en flux continu.

Produit des segments audio (numpy float32, 16 kHz mono) : un segment = une
prise de parole terminée par un court silence.
"""
from __future__ import annotations

import logging
import os
import queue
import threading
import time
from collections import deque

import numpy as np
import sounddevice as sd

log = logging.getLogger(__name__)

SAMPLE_RATE = 16000
CHUNK = 512          # 32 ms, taille imposée par Silero VAD à 16 kHz
CONTEXT = 64


class SileroVAD:
    """Silero VAD v6 (fourni avec faster-whisper) utilisé en flux, bloc par bloc."""

    def __init__(self) -> None:
        import onnxruntime
        import faster_whisper

        path = os.path.join(os.path.dirname(faster_whisper.__file__), "assets", "silero_vad_v6.onnx")
        opts = onnxruntime.SessionOptions()
        opts.inter_op_num_threads = 1
        opts.intra_op_num_threads = 1
        opts.log_severity_level = 4
        self.session = onnxruntime.InferenceSession(path, providers=["CPUExecutionProvider"], sess_options=opts)
        self.reset()

    def reset(self) -> None:
        self.h = np.zeros((1, 1, 128), dtype=np.float32)
        self.c = np.zeros((1, 1, 128), dtype=np.float32)
        self.context = np.zeros(CONTEXT, dtype=np.float32)

    def __call__(self, chunk: np.ndarray) -> float:
        x = np.concatenate([self.context, chunk]).reshape(1, CHUNK + CONTEXT).astype(np.float32)
        out, self.h, self.c = self.session.run(None, {"input": x, "h": self.h, "c": self.c})
        self.context = chunk[-CONTEXT:]
        return float(np.asarray(out).reshape(-1)[0])


class Segmenter:
    """Découpe le flux en prises de parole à l'aide du VAD."""

    def __init__(self, vad: SileroVAD, cfg: dict) -> None:
        self.vad = vad
        self.update(cfg)
        self._reset()

    def update(self, cfg: dict) -> None:
        ms_per_chunk = CHUNK * 1000 / SAMPLE_RATE
        self.threshold = float(cfg.get("seuil", 0.5))
        self.neg_threshold = max(self.threshold - 0.15, 0.05)
        self.end_chunks = max(1, int(cfg.get("silence_fin_ms", 450) / ms_per_chunk))
        self.preroll_chunks = max(1, int(cfg.get("preroll_ms", 250) / ms_per_chunk))
        self.min_chunks = max(1, int(cfg.get("duree_min_ms", 150) / ms_per_chunk))
        # plus court que duree_min_ms mais au moins ceci : gardé à part pour les sons appris
        # (un « pam » bref ou chuchoté), jamais pour la dictée
        self.court_chunks = max(1, int(cfg.get("son_court_min_ms", 64) / ms_per_chunk))
        self.max_chunks = int(float(cfg.get("duree_max_s", 30)) * 1000 / ms_per_chunk)

    def _reset(self) -> None:
        self.preroll: deque[np.ndarray] = deque(maxlen=getattr(self, "preroll_chunks", 8))
        self.buf: list[np.ndarray] = []
        self.in_speech = False
        self.silence = 0
        self.speech_chunks = 0
        self.voiced = 0          # blocs où la voix est franche (p >= seuil)
        self.prob_sum = 0.0
        self.short = None        # dernier segment trop court pour la dictée : (segment, infos)

    def feed(self, chunk: np.ndarray) -> np.ndarray | None:
        """Ajoute un bloc de 512 échantillons ; renvoie un segment quand il est terminé.
        Les statistiques du segment rendu sont dans `self.last_info`."""
        p = self.p = self.vad(chunk)
        if not self.in_speech:
            self.preroll.append(chunk)
            if p >= self.threshold:
                self.in_speech = True
                self.buf = list(self.preroll)
                self.silence = 0
                self.speech_chunks = 1
                self.voiced = 1
                self.prob_sum = p
            return None

        self.buf.append(chunk)
        if p >= self.neg_threshold:
            self.silence = 0
            self.speech_chunks += 1
            self.prob_sum += p
            if p >= self.threshold:
                self.voiced += 1
        else:
            self.silence += 1

        if self.silence >= self.end_chunks or len(self.buf) >= self.max_chunks:
            seg = np.concatenate(self.buf)
            self.last_len = len(self.buf)
            ok = self.speech_chunks >= self.min_chunks
            ms = CHUNK * 1000 / SAMPLE_RATE
            self.last_info = {"voix_ms": self.voiced * ms,
                              "proba_moy": self.prob_sum / max(self.speech_chunks, 1),
                              "fin": time.time()}
            court = not ok and self.speech_chunks >= self.court_chunks
            self._reset()
            self.vad.reset()
            if ok:
                return seg
            if court:
                self.short = (seg, {**self.last_info, "court": True})
        return None


class SonsAuVolume:
    """Repère un son bref et isolé (« pam ») à son volume, sans demander au VAD si c'est de la
    parole : sur une voix fatiguée, il se déclenche trop tard (début du « pam » coupé) ou jamais.
    Sert seulement aux sons appris ; la dictée et les commandes gardent le découpage du VAD."""

    AVANT = 4            # blocs gardés avant et après le son
    CALME = 5            # blocs calmes suffisants quand le VAD, lui, a déjà fini

    def __init__(self, cfg: dict) -> None:
        self.i = 0           # numéro du bloc en cours (continue après une coupure du micro)
        self.update(cfg)
        self.reset()

    def update(self, cfg: dict) -> None:
        ms = CHUNK * 1000 / SAMPLE_RATE
        self.actif = bool(cfg.get("sons_au_volume", True))
        self.ecart_db = float(cfg.get("volume_ecart_db", 12))
        self.min_db = float(cfg.get("volume_min_db", -48))
        self.proba_min = float(cfg.get("volume_proba_min", 0.1))
        self.fin = max(1, int(cfg.get("silence_fin_ms", 450) / ms))
        self.max_blocs = int(float(cfg.get("volume_duree_max_ms", 1100)) / ms)

    def reset(self) -> None:
        self.hist: deque[np.ndarray] = deque(maxlen=self.max_blocs + self.fin + 2 * self.AVANT + 2)
        self.db: deque[float] = deque(maxlen=150)          # ~5 s, pour le bruit de fond
        self.dernier_fort = -10 ** 6
        self._oublier()

    def _oublier(self) -> None:
        self.debut = None        # premier bloc fort du son en cours
        self.isole = False
        self.pmax = 0.0

    def feed(self, chunk: np.ndarray, p: float) -> bool:
        """Ajoute un bloc. True quand un son bref et isolé vient de se terminer (voir `prendre`)."""
        self.i += 1
        self.hist.append(chunk)
        db = 20 * np.log10(float(np.sqrt(np.mean(chunk ** 2))) + 1e-9)
        fond = max(float(np.percentile(self.db, 20)), -70.0) if len(self.db) >= 10 else -60.0
        self.db.append(db)
        if db >= max(fond + self.ecart_db, self.min_db):
            if self.debut is None:
                self.debut, self.pmax = self.i, 0.0
                self.isole = self.i - self.dernier_fort > self.fin
            self.dernier_fort = self.i
        if self.debut is None:
            return False
        self.pmax = max(self.pmax, p)
        if self.i - self.dernier_fort < self.fin:
            return False
        if self._bon():
            return True
        self._oublier()
        return False

    def _bon(self) -> bool:
        n = self.dernier_fort - self.debut + 1
        return self.actif and self.isole and 3 <= n <= self.max_blocs and self.pmax >= self.proba_min

    def prendre(self, debut_vad: int | None = None) -> tuple[np.ndarray, tuple[int, int]] | None:
        """Le son (audio, (premier bloc, dernier bloc)), puis l'oublie. `debut_vad` : premier bloc
        du segment que le VAD vient de rendre ; le son doit en être le début, et être fini."""
        if self.debut is None or not self._bon():
            return None
        if debut_vad is not None and (self.i - self.dernier_fort < self.CALME
                                      or self.debut > debut_vad + 12 or self.dernier_fort < debut_vad):
            return None
        blocs = list(self.hist)
        premier = self.i - len(blocs) + 1                  # numéro du plus ancien bloc gardé
        a = max(0, self.debut - self.AVANT - premier)
        b = min(len(blocs), self.dernier_fort + self.AVANT + 1 - premier)
        out = np.concatenate(blocs[a:b]), (self.debut, self.dernier_fort)
        self._oublier()
        return out


class AudioListener:
    """Ouvre le micro, applique le VAD, pousse les segments dans `out_queue`.

    `mute()` ferme réellement le flux micro (l'indicateur Windows disparaît).
    """

    def __init__(self, cfg_vad: dict, device=None) -> None:
        self.out_queue: "queue.Queue[np.ndarray]" = queue.Queue()
        self._raw: "queue.Queue[np.ndarray]" = queue.Queue()
        self.segmenter = Segmenter(SileroVAD(), cfg_vad)
        self.volume = SonsAuVolume(cfg_vad)
        self.device = device
        self.stream: sd.InputStream | None = None
        self._pending = np.zeros(0, dtype=np.float32)
        self._stop = threading.Event()
        self._worker = threading.Thread(target=self._loop, name="vad", daemon=True)
        self._worker.start()
        self.level = 0.0

    # -- flux micro ------------------------------------------------------
    def _callback(self, indata, frames, time_info, status) -> None:
        if status:
            log.debug("Statut audio : %s", status)
        self._raw.put(indata[:, 0].copy())

    def start(self) -> None:
        if self.stream is not None:
            return
        self.stream = sd.InputStream(
            samplerate=SAMPLE_RATE, channels=1, dtype="float32",
            blocksize=CHUNK, device=self.device, callback=self._callback,
        )
        self.stream.start()
        name = sd.query_devices(self.stream.device, "input")["name"] if self.stream.device is not None else "?"
        log.info("Micro ouvert : %s", name)

    def stop(self) -> None:
        if self.stream is None:
            return
        try:
            self.stream.stop()
            self.stream.close()
        finally:
            self.stream = None
            # vide ce qui était en cours pour ne pas transcrire une demi-phrase
            while not self._raw.empty():
                self._raw.get_nowait()
            self._pending = np.zeros(0, dtype=np.float32)
            self.segmenter._reset()
            self.segmenter.vad.reset()
            self.volume.reset()
        log.info("Micro fermé")

    @property
    def running(self) -> bool:
        return self.stream is not None

    def shutdown(self) -> None:
        self._stop.set()
        self.stop()

    # -- traitement -------------------------------------------------------
    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                data = self._raw.get(timeout=0.2)
            except queue.Empty:
                continue
            self._pending = np.concatenate([self._pending, data])
            while len(self._pending) >= CHUNK:
                chunk, self._pending = self._pending[:CHUNK], self._pending[CHUNK:]
                self.level = float(np.sqrt(np.mean(chunk ** 2)))
                for item in self._decouper(chunk):
                    self.out_queue.put(item)

    def _decouper(self, chunk: np.ndarray) -> list[tuple[np.ndarray, dict]]:
        """Un bloc de plus : les segments terminés (0, 1 ou 2), avec leurs infos."""
        s, out = self.segmenter, []
        try:
            seg = s.feed(chunk)
        except Exception:
            log.exception("Erreur VAD")
            return []
        item = (seg, s.last_info) if seg is not None else None
        if item is None and s.short is not None:
            # trop court pour la dictée : seulement pour les sons appris (« pam » bref)
            item, s.short = s.short, None
        try:
            fini = self.volume.feed(chunk, s.p)
            if item is not None:
                fin = self.volume.i
                debut = fin - s.last_len + 1
                item[1]["blocs"] = (debut, fin)
                son = self.volume.prendre(debut)           # le même son, sans son début coupé
                if son is not None:
                    item[1]["son"] = son[0]
            elif fini and not s.in_speech:
                son = self.volume.prendre()
                if son is not None:                        # le VAD n'a rien vu, ou seulement un bout
                    out.append((son[0], {"voix_ms": 0.0, "proba_moy": 0.0, "fin": time.time(),
                                         "court": True, "volume": True, "blocs": son[1]}))
        except Exception:
            log.exception("Sons au volume")
        return ([item] if item is not None else []) + out

    @property
    def speaking(self) -> bool:
        return self.segmenter.in_speech


def list_input_devices() -> list[str]:
    out = []
    for i, d in enumerate(sd.query_devices()):
        if d["max_input_channels"] > 0:
            out.append(f"{i}: {d['name']}")
    return out


def wait_ms(ms: float) -> None:
    time.sleep(ms / 1000.0)
