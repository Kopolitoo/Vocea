"""Sons appris par cœur : un mot court (« pam ») ou un simple bruit (bip, note à la bouche,
claquement de consonne) qui lance une commande.

Vosk et Whisper devinent des mots français ; ici, rien n'est deviné : le son entendu est
comparé directement à vos propres prises (empreinte du son, alignée dans le temps par DTW).
Il faut donc l'apprendre : 8 à 10 prises, dans la fenêtre « Apprendre un son ».

Rangement (jamais dans git) : data/sons/sons.json
  [{"nom": "pam", "commande": "pam"}, …] et les prises dans data/sons/<nom>/*.wav.
Les enregistrements de data/collecte dont le texte est le nom du son comptent aussi comme
prises (vos 5 « pam » de « Enregistrer des phrases » servent tout de suite) ; les autres
enregistrements courts servent d'exemples à ne PAS confondre avec un son appris.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import wave
from datetime import datetime
from pathlib import Path

import numpy as np

from . import collecte
from .config import normalize_phrase, strip_accents

log = logging.getLogger(__name__)

SR = 16000
_N_FFT, _HOP, _N_MELS = 400, 160, 40         # fenêtres de 25 ms tous les 10 ms
_FAR = 9.0                                   # distance « rien à voir »
TRIM_DB = 20.0                               # silence rogné : plus de 20 dB sous le plus fort
PLANCHER_DB = 25.0                           # détails plus faibles que ça (sous le plus fort) : effacés
BRUIT_X = 1.5                                # bruit de fond retiré (x 1,5), mesuré sur les tranches calmes
AUTO_MAX = 40                                # prises apprises en route (pam sûrs de Vosk), par son
VERIFIER_MAX = 300                           # sons hésitants gardés pour mesurer (data/sons/_a_verifier)
DIST_MIN = 0.02                              # plus proche que ça, deux sons ne se départagent plus
MARGE = 1.3                                  # le son appris doit être nettement plus proche que le reste


def sons_dir() -> Path:
    return collecte.COLLECTE_DIR.parent / "sons"     # suit la redirection des tests


# ------------------------------------------------------------------ empreinte et comparaison
def _mel_filters() -> np.ndarray:
    def hz2mel(f):
        return 2595 * np.log10(1 + f / 700)

    def mel2hz(m):
        return 700 * (10 ** (m / 2595) - 1)
    pts = mel2hz(np.linspace(hz2mel(60), hz2mel(7600), _N_MELS + 2))
    bins = np.fft.rfftfreq(_N_FFT, 1 / SR)
    fb = np.zeros((_N_MELS, len(bins)), dtype=np.float32)
    for m in range(_N_MELS):
        lo, mid, hi = pts[m], pts[m + 1], pts[m + 2]
        fb[m] = np.clip(np.minimum((bins - lo) / (mid - lo), (hi - bins) / (hi - mid)), 0, None)
    return fb


_FB = _mel_filters()
_WIN = np.hanning(_N_FFT).astype(np.float32)


def features(audio: np.ndarray) -> np.ndarray | None:
    """Empreinte d'un son : une ligne par 10 ms (spectre log-mel normalisé), silence rogné.
    None si le son est trop court ou vide.

    Insensible au bruit de fond : le 22/12/2026, Windows ne filtrait plus le bruit du micro, et
    les « pam » du jour ne ressemblaient plus aux prises faites avec le filtre. Le bruit des
    tranches calmes est donc retiré, puis tout ce qui est trop faible ramené au même plancher."""
    a = np.asarray(audio, dtype=np.float32).ravel()
    if len(a) < _N_FFT * 2 or not np.any(a):
        return None
    n = 1 + (len(a) - _N_FFT) // _HOP
    idx = np.arange(_N_FFT)[None, :] + _HOP * np.arange(n)[:, None]
    spec = np.abs(np.fft.rfft(a[idx] * _WIN, axis=1)) ** 2
    mel = spec @ _FB.T
    p = mel.sum(axis=1)
    calme = p <= np.percentile(p, 15)
    if p[calme].mean() < p.max() / 10:                # sinon le son est tenu du début à la fin (bip)
        mel = np.maximum(mel - BRUIT_X * mel[calme].mean(axis=0), 0)
    if mel.max() <= 0:
        return None
    e = 10 * np.log10(mel.sum(axis=1) + 1e-10)        # puissance de chaque tranche, en dB
    m = np.log10(mel + mel.max() * 10 ** (-PLANCHER_DB / 10))
    keep = np.where(e > e.max() - TRIM_DB)[0]          # plus faible que ça : du silence
    m = m[keep[0]:keep[-1] + 1]
    if len(m) < 5:
        return None
    m = m - m.mean()          # niveau moyen retiré, forme du spectre gardée (un bip tenu reste un bip)
    return (m / (np.linalg.norm(m, axis=1, keepdims=True) + 1e-6)).astype(np.float32)


def coarse(f: np.ndarray, k: int = 4) -> np.ndarray:
    """Empreinte grossière (une ligne par 40 ms) pour trier vite les exemples."""
    n = max(1, len(f) // k)
    g = f[:n * k].reshape(n, k, -1).mean(axis=1) if len(f) >= k else f
    return (g / (np.linalg.norm(g, axis=1, keepdims=True) + 1e-6)).astype(np.float32)


def distances(f: np.ndarray, templates: list[np.ndarray]) -> np.ndarray:
    """Distance DTW (0 = identique, ~0.1 = même son, ≥ 0.2 = autre chose) entre `f` et chaque
    modèle, calculée pour tous les modèles à la fois (diagonale par diagonale)."""
    if not templates:
        return np.zeros(0)
    n = len(f)
    lens = np.array([len(t) for t in templates])
    k = int(lens.max())
    m = len(templates)
    tpl = np.zeros((m, k, f.shape[1]), dtype=np.float32)
    for i, t in enumerate(templates):
        tpl[i, :len(t)] = t
    cost = 1.0 - np.einsum("nd,mkd->mnk", f, tpl)          # (m, n, k)
    d = np.full((m, n + 1, k + 1), np.inf, dtype=np.float32)
    d[:, 0, 0] = 0.0
    for s in range(2, n + k + 1):
        i = np.arange(max(1, s - k), min(n, s - 1) + 1)
        j = s - i
        best = np.minimum(np.minimum(d[:, i - 1, j], d[:, i, j - 1]), d[:, i - 1, j - 1])
        d[:, i, j] = cost[:, i - 1, j - 1] + best
    out = d[np.arange(m), n, lens] / (n + lens)
    ratio = np.maximum(lens, n) / np.minimum(lens, n)
    out[ratio > 2.5] = _FAR                                   # durées trop différentes
    return out


def canon(text: str) -> str:
    """Même mot à l'orthographe près : « Click » = « clic », « Pam. » = « pam »."""
    s = strip_accents(str(text).lower())
    s = re.sub(r"ck|qu|k", "c", s)
    return re.sub(r"[^a-z0-9]+", "", s)


# ------------------------------------------------------------------ fichiers
def slug(nom: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", strip_accents(nom.lower())).strip("_")
    return s or "son"


def _read_wav(path: Path) -> np.ndarray:
    with wave.open(str(path)) as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768


def _write_wav(path: Path, audio: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes())


class SoundBank:
    """Les sons appris, leurs prises (empreintes) et les exemples à ne pas confondre."""

    def __init__(self, base: Path | None = None, max_s: float = 1.5) -> None:
        self.base = base
        self.max_s = max_s
        self.sounds: list[dict] = []        # [{"nom", "commande", "prises": [(chemin, empreinte)]}]
        self.others: list[tuple[str, np.ndarray]] = []   # (texte, empreinte) : à ne pas confondre
        self._lock = threading.RLock()
        self.last: dict | None = None          # dernier calcul (journal, « Essayer »)
        # clé d'une commande : deux phrases qui font la même chose ont la même clé (le moteur
        # la remplace pour suivre vos alias : « glorbaf » -> glorbix -> Entrée = « tape entrée »)
        self.command_key = canon

    @property
    def folder(self) -> Path:
        return self.base or sons_dir()

    # ---------------------------------------------------------------- chargement
    def load(self) -> "SoundBank":
        with self._lock:
            sounds = []
            for rec in self._read_index():
                nom = str(rec.get("nom", "")).strip()
                if not nom:
                    continue
                prises = []
                for p in sorted((self.folder / slug(nom)).glob("*.wav")):
                    f = self._feat_file(p)
                    if f is not None:
                        prises.append((p, f))
                sounds.append({"nom": nom, "commande": str(rec.get("commande", nom)).strip(), "prises": prises})
            names = {canon(s["nom"]): s for s in sounds}
            others = []
            for r in collecte.load_samples():
                f = self._feat_file(r["chemin"])
                if f is None:
                    continue
                s = names.get(canon(r.get("ecrit", "")))
                if s is not None:
                    s["prises"].append((r["chemin"], f))      # déjà dit dans « Enregistrer des phrases »
                else:
                    others.append((normalize_phrase(r.get("ecrit", "")), f))
            self.sounds, self.others = sounds, others
        log.info("Sons appris : %s (%d exemples à ne pas confondre)",
                 ", ".join(f"{s['nom']} ({len(s['prises'])} prises)" for s in sounds) or "aucun", len(others))
        return self

    def _coarse_others(self) -> list[np.ndarray]:
        key = (id(self.others), len(self.others))
        if getattr(self, "_coarse_key", None) != key:
            self._coarse_cache = [coarse(t) for _, t in self.others]
            self._coarse_key = key
        return self._coarse_cache

    def _feat_file(self, path: Path) -> np.ndarray | None:
        try:
            a = _read_wav(path)
        except (OSError, wave.Error, EOFError):
            return None
        if len(a) / SR > self.max_s + 1.0:
            return None
        return features(a)

    def _read_index(self) -> list[dict]:
        p = self.folder / "sons.json"
        if not p.exists():
            return []
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            log.warning("data/sons/sons.json illisible")
            return []
        return data if isinstance(data, list) else []

    def _save_index(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        data = [{"nom": s["nom"], "commande": s["commande"]} for s in self.sounds]
        (self.folder / "sons.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    # ---------------------------------------------------------------- modification
    def get(self, nom: str) -> dict | None:
        key = normalize_phrase(nom)
        return next((s for s in self.sounds if normalize_phrase(s["nom"]) == key), None)

    def _same(self, sound: dict, text: str) -> bool:
        """Cet enregistrement (ou ce son) dit-il la même chose que `sound` ? Même mot, ou une
        phrase qui lance la même commande : ce n'est pas un rival."""
        if canon(text) == canon(sound["nom"]):
            return True
        try:
            return self.command_key(text) == self.command_key(sound["commande"])
        except Exception:
            return False

    def set_sound(self, nom: str, commande: str) -> dict:
        """Crée le son (ou change sa commande)."""
        with self._lock:
            s = self.get(nom)
            if s is None:
                s = {"nom": nom.strip(), "commande": commande.strip(), "prises": []}
                key = canon(nom)
                # ses enregistrements déjà faits dans « Enregistrer des phrases » deviennent des prises
                s["prises"] = [(None, f) for texte, f in self.others if canon(texte) == key]
                self.others = [(texte, f) for texte, f in self.others if canon(texte) != key]
                self.sounds.append(s)
            else:
                s["commande"] = commande.strip()
            self._save_index()
            return s

    def add_take(self, nom: str, audio: np.ndarray, auto: bool = False) -> Path | None:
        """Ajoute une prise. None si le son est vide ou trop court pour en tirer une empreinte.
        `auto` : prise apprise en route (fichier auto_*.wav) ; au-delà de AUTO_MAX, la plus
        ancienne est oubliée, les prises faites dans la fenêtre restent toutes."""
        f = features(audio)
        if f is None:
            return None
        with self._lock:
            s = self.get(nom)
            if s is None:
                s = self.set_sound(nom, nom)
            folder = self.folder / slug(s["nom"])
            stem = folder / (("auto_" if auto else "") + datetime.now().strftime("%Y%m%d_%H%M%S_%f"))
            path, n = stem.with_suffix(".wav"), 1
            while path.exists():
                path, n = stem.with_name(f"{stem.name}_{n}.wav"), n + 1
            _write_wav(path, audio)
            s["prises"].append((path, f))
            autos = [i for i, (p, _) in enumerate(s["prises"])
                     if p is not None and Path(p).parent == folder and Path(p).name.startswith("auto_")]
            for i in reversed(autos[:max(0, len(autos) - AUTO_MAX)]):
                Path(s["prises"][i][0]).unlink(missing_ok=True)
                del s["prises"][i]
        log.info("Son « %s » : prise %d enregistrée%s", s["nom"], len(s["prises"]), " (apprise en route)" if auto else "")
        return path

    def save_hesitation(self, audio: np.ndarray, result: dict) -> None:
        """Garde un son court proche d'un son appris mais pas retenu, pour mesurer plus tard
        (data/sons/_a_verifier : WAV + index.jsonl). Les plus anciens au-delà de VERIFIER_MAX partent."""
        folder = self.folder / "_a_verifier"
        try:
            path = folder / (datetime.now().strftime("%Y%m%d_%H%M%S_%f") + ".wav")
            _write_wav(path, audio)
            rec = {"fichier": path.name, "date": datetime.now().isoformat(timespec="seconds"),
                   **{k: (round(v, 4) if isinstance(v, float) else v) for k, v in result.items()}}
            with open(folder / "index.jsonl", "a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            old = sorted(folder.glob("*.wav"))
            for p in old[:max(0, len(old) - VERIFIER_MAX)]:
                p.unlink(missing_ok=True)
        except OSError:
            log.exception("Son hésitant non gardé")

    def remove_last_take(self, nom: str) -> bool:
        """Retire la dernière prise faite dans « Apprendre un son »."""
        with self._lock:
            s = self.get(nom)
            if not s:
                return False
            for i in range(len(s["prises"]) - 1, -1, -1):
                p = s["prises"][i][0]
                if p is not None and Path(p).parent == self.folder / slug(s["nom"]):
                    Path(p).unlink(missing_ok=True)
                    del s["prises"][i]
                    return True
            return False

    def remove_sound(self, nom: str) -> bool:
        """Oublie le son et ses prises (les enregistrements de data/collecte restent)."""
        with self._lock:
            s = self.get(nom)
            if not s:
                return False
            for p, _ in s["prises"]:
                if p is not None and Path(p).parent == self.folder / slug(s["nom"]):
                    Path(p).unlink(missing_ok=True)
            self.sounds.remove(s)
            self._save_index()
            return True

    # ---------------------------------------------------------------- reconnaissance
    def match(self, audio: np.ndarray, seuil: float = 0.2, min_prises: int = 3) -> dict | None:
        """Le son appris le plus proche, s'il est assez proche et plus proche que tout le reste :
        {"nom", "commande", "distance", "suivant", "rival"} ; sinon None (Vosk et Whisper prennent
        le relais). Un son ou un enregistrement qui lance la même commande n'est pas un rival."""
        self.last = None
        if len(audio) / SR > self.max_s:
            return None
        with self._lock:
            sounds = [s for s in self.sounds if len(s["prises"]) >= min_prises]
            if not sounds:
                return None
            f = features(audio)
            if f is None:
                return None
            tpl, owner, texts = [], [], []
            for i, s in enumerate(sounds):
                for _, t in s["prises"]:
                    tpl.append(t)
                    owner.append(i)
            # exemples à ne pas confondre : comparés d'abord en gros (rapide), puis les 40 plus proches
            if self.others:
                near = np.argsort(distances(coarse(f), self._coarse_others()))[:40]
                for j in near:
                    tpl.append(self.others[j][1])
                    owner.append(-1)
                    texts.append(self.others[j][0])
            d = distances(f, tpl)
        owner = np.array(owner)
        best_by = []
        for i, s in enumerate(sounds):
            ds = np.sort(d[owner == i])
            best_by.append(float(ds[:2].mean()))                # les deux prises les plus proches
        i = int(np.argmin(best_by))
        dist, win = best_by[i], sounds[i]
        rivals = [(b, sounds[k]["nom"]) for k, b in enumerate(best_by)
                  if k != i and not self._same(win, sounds[k]["commande"]) and not self._same(win, sounds[k]["nom"])]
        od = d[owner == -1]
        by_text: dict[str, list[float]] = {}
        for t, x in zip(texts, od):
            if not self._same(win, t):
                by_text.setdefault(t, []).append(float(x))
        for t, xs in by_text.items():
            rivals.append((float(np.mean(sorted(xs)[:2])), t))
        nxt, rival = min(rivals) if rivals else (_FAR, "")
        res = {"nom": win["nom"], "commande": win["commande"], "distance": dist, "suivant": nxt, "rival": rival}
        self.last = res
        if dist > seuil or nxt <= max(dist, DIST_MIN) * MARGE:
            return None
        return res

    def nearest(self, audio: np.ndarray) -> list[tuple[str, float]]:
        """Pour « Essayer » : chaque son appris et sa distance, du plus proche au plus loin."""
        f = features(audio)
        if f is None:
            return []
        with self._lock:
            out = []
            for s in self.sounds:
                if s["prises"]:
                    ds = np.sort(distances(f, [t for _, t in s["prises"]]))
                    out.append((s["nom"], float(ds[:2].mean())))
        return sorted(out, key=lambda x: x[1])
