"""Collecte de votre voix pour améliorer la reconnaissance (étape 4 de la feuille de route).

Chaque exemple est un WAV (16 kHz mono) accompagné du bon texte, rangé dans
data/collecte/<source>/AAAAMMJJ/ avec un index.jsonl :
  {"fichier", "ecrit" (bon texte), "entendu" (ce que Whisper avait compris), "source", "date"}

Sources :
- corrections : « efface ça » puis redicté peu après -> l'audio effacé et le texte redicté ;
- mal_compris : commande « mal compris » -> la dernière phrase, corrigée à la main ;
- enregistrements : fenêtre « Enregistrer des phrases » (expressions dites plusieurs fois).

Rien ne sort de la machine ; data/ n'est jamais dans git.
"""
from __future__ import annotations

import json
import logging
import time
import wave
from dataclasses import dataclass
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np

from .config import ROOT, normalize_phrase

log = logging.getLogger(__name__)

DATA_DIR = ROOT / "data"
COLLECTE_DIR = DATA_DIR / "collecte"
# autres enregistrements déjà présents, comptés dans le total
AUTRES_DOSSIERS = ("prononciations", "lecture", "sons")


def save_sample(audio: np.ndarray, written: str, heard: str, source: str,
                base: Path | None = None) -> Path:
    """Enregistre un exemple (WAV + ligne d'index). Renvoie le chemin du WAV."""
    now = datetime.now()
    folder = (base or COLLECTE_DIR) / source / now.strftime("%Y%m%d")
    folder.mkdir(parents=True, exist_ok=True)
    stem = now.strftime("%H%M%S_%f")[:-3]
    path = folder / f"{stem}.wav"
    n = 1
    while path.exists():
        path = folder / f"{stem}_{n}.wav"
        n += 1
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes((np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes())
    rec = {"fichier": path.name, "ecrit": written.strip(), "entendu": heard.strip(), "source": source,
           "date": now.isoformat(timespec="seconds")}
    with open(folder / "index.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    log.info("Collecte (%s) : « %s » (entendu « %s »)", source, rec["ecrit"], rec["entendu"])
    return path


def load_samples(base: Path | None = None) -> list[dict]:
    """Tous les exemples collectés : [{..., "chemin": Path}]."""
    out = []
    for index in sorted((base or COLLECTE_DIR).glob("*/*/index.jsonl")):
        for line in index.read_text(encoding="utf-8").splitlines():
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            rec["chemin"] = index.parent / rec.get("fichier", "")
            if rec["chemin"].exists():
                out.append(rec)
    return out


def stats(data_dir: Path | None = None) -> dict:
    """Durée et nombre d'enregistrements de votre voix : {"collecte": (n, s), "prononciations": …, "total": …}"""
    data_dir = data_dir or DATA_DIR
    res = {}
    for name in ("collecte",) + AUTRES_DOSSIERS:
        n, secs = 0, 0.0
        for f in (data_dir / name).rglob("*.wav") if (data_dir / name).exists() else []:
            try:
                with wave.open(str(f)) as w:
                    secs += w.getnframes() / w.getframerate()
                n += 1
            except (wave.Error, OSError, EOFError):
                pass
        res[name] = (n, secs)
    res["total"] = (sum(v[0] for v in res.values()), sum(v[1] for v in res.values()))
    return res


def stats_text(data_dir: Path | None = None) -> str:
    n, secs = stats(data_dir)["total"]
    return f"{n} enregistrements de votre voix, {secs / 60:.0f} min au total"


def is_correction(heard: str, redicted: str) -> bool:
    """La nouvelle dictée corrige-t-elle la précédente (même phrase, mieux comprise) ?
    Identique : rien à apprendre. Trop différente : vous avez changé d'avis, ce n'est pas
    la transcription de l'audio effacé."""
    a, b = normalize_phrase(heard), normalize_phrase(redicted)
    if not a or not b or a == b:
        return False
    return SequenceMatcher(None, a, b).ratio() >= 0.5


@dataclass
class _Dictee:
    audio: np.ndarray
    heard: str
    t: float


class CorrectionTracker:
    """Suit « dictée -> efface ça -> nouvelle dictée » pour garder les corrections.

    Une paire (audio effacé, texte redicté) n'est enregistrée qu'à l'action suivante :
    si la nouvelle dictée est elle aussi effacée, on attend la suivante pour le même audio.
    """

    def __init__(self, enabled: bool = True, delay_s: float = 30.0, clock=time.time) -> None:
        self.enabled = enabled
        self.delay_s = delay_s
        self.clock = clock
        self.last: _Dictee | None = None        # dernière dictée tapée
        self.erased: _Dictee | None = None      # dictée effacée, en attente du bon texte
        self.candidate: tuple[_Dictee, str, float] | None = None   # (effacée, texte redicté, instant)
        self.saved: list[Path] = []

    def dictated(self, audio: np.ndarray, heard: str) -> None:
        """Une dictée vient d'être tapée."""
        now = self.clock()
        self._commit()
        if self.erased is not None and now - self.erased.t <= self.delay_s \
                and is_correction(self.erased.heard, heard):
            self.candidate = (self.erased, heard, now)
        self.erased = None
        self.last = _Dictee(audio, heard, now)

    def erase(self) -> None:
        """« efface ça » vient d'effacer la dernière dictée."""
        now = self.clock()
        if self.candidate is not None and self.last is not None and self.candidate[1] == self.last.heard:
            # la correction était elle aussi fausse : on garde l'audio d'origine en attente
            self.erased = _Dictee(self.candidate[0].audio, self.candidate[0].heard, now)
            self.candidate = None
        else:
            self._commit()
            self.erased = _Dictee(self.last.audio, self.last.heard, now) if self.last else None
        self.last = None

    def other(self) -> None:
        """Une autre action (commande, ponctuation…) : la correction en attente est confirmée,
        et « efface ça » ne portera plus sur la dernière dictée."""
        self._commit()
        self.erased = None
        self.last = None

    def flush(self) -> None:
        self._commit()

    def _commit(self) -> None:
        c, self.candidate = self.candidate, None
        if c is None or not self.enabled:
            return
        erased, written, _ = c
        try:
            self.saved.append(save_sample(erased.audio, written, erased.heard, "corrections"))
        except Exception:
            log.exception("Collecte d'une correction impossible")


def remove_sample(path: Path) -> None:
    """Supprime un exemple : son WAV et sa ligne d'index. Sans retirer la ligne, un nouvel exemple
    enregistré dans la même milliseconde reprenait le nom du fichier supprimé et était compté deux
    fois (vu sur la vérification GitHub, plus rapide)."""
    path = Path(path)
    try:
        path.unlink()
    except OSError:
        pass
    index = path.parent / "index.jsonl"
    if not index.exists():
        return
    keep = []
    for line in index.read_text(encoding="utf-8").splitlines():
        try:
            if json.loads(line).get("fichier") == path.name:
                continue
        except ValueError:
            pass
        keep.append(line)
    index.write_text("".join(l + "\n" for l in keep), encoding="utf-8")


# ------------------------------------------------------- « Enregistrer des phrases »
CONTROLES = {
    "arreter": ["arrête l'enregistrement", "arrêter l'enregistrement", "stop", "arrête", "arrêter"],
    "passer": ["passer", "passe", "phrase suivante", "suivante"],
    "refaire": ["refaire", "refais", "recommence", "recommencer"],
}


def parse_phrases(text: str) -> list[str]:
    """Une phrase par ligne, sans doublons ni lignes vides."""
    return list(dict.fromkeys(line.strip() for line in text.splitlines() if line.strip()))


class PhraseSession:
    """Fait dire chaque phrase `repetitions` fois ; chaque prise est enregistrée tout de suite.

    add() renvoie : "pris" (une prise de plus), "suivante" (phrase terminée),
    "fini" (toutes les phrases faites), "vide" (rien entendu), ou le nom d'un contrôle
    dit à voix haute (« passer », « refaire », « arrête l'enregistrement »).
    """

    def __init__(self, phrases: list[str], repetitions: int = 5, save=None) -> None:
        self.phrases = list(phrases)
        self.repetitions = max(1, int(repetitions))
        self.index = 0
        self.count = 0
        self.taken: list[Path] = []
        self._save = save or (lambda audio, written, heard: save_sample(audio, written, heard, "enregistrements"))
        self._controls = {normalize_phrase(p): name for name, ps in CONTROLES.items() for p in ps}

    @property
    def current(self) -> str:
        return self.phrases[self.index] if self.index < len(self.phrases) else ""

    @property
    def done(self) -> bool:
        return self.index >= len(self.phrases)

    def add(self, audio: np.ndarray, heard: str) -> str:
        if self.done:
            return "fini"
        key = normalize_phrase(heard)
        if not key:
            return "vide"
        control = self._controls.get(key)
        if control and key != normalize_phrase(self.current):
            if control == "passer":
                self.skip()
                return "fini" if self.done else "suivante"
            if control == "refaire":
                self.redo()
            return control
        self.taken.append(self._save(audio, self.current, heard))
        self.count += 1
        if self.count >= self.repetitions:
            self.skip()
            return "fini" if self.done else "suivante"
        return "pris"

    def skip(self) -> None:
        self.index += 1
        self.count = 0

    def redo(self) -> None:
        """Annule la dernière prise (de la phrase en cours, ou la dernière de la précédente)."""
        if not self.taken:
            return
        remove_sample(self.taken.pop())
        if self.count:
            self.count -= 1
        elif self.index > 0:
            self.index -= 1
            self.count = self.repetitions - 1


def suggested_phrases(engine, limit: int = 40) -> list[str]:
    """Vos mots et commandes que la reconnaissance connaît mal : commandes aux mots
    inconnus de Vosk, mots prioritaires de votre vocabulaire."""
    out = list(getattr(getattr(engine, "vosk", None), "oov", None) or [])
    cfg = getattr(engine, "cfg", None)
    out += list(getattr(cfg, "vocab_priority", None) or [])
    seen, res = set(), []
    for p in out:
        k = normalize_phrase(p)
        if k and k not in seen:
            seen.add(k)
            res.append(p)
    return res[:limit]


# Commandes de base à enregistrer, écrites comme Whisper devrait les écrire
_ALPHABET = ["alpha", "bravo", "charlie", "delta", "écho", "François", "golgoth", "haricot", "india",
             "juliette", "kilo", "lima", "mike", "Noël", "oscar", "papa", "Québec", "Roméo", "sierra",
             "tango", "uniforme", "victor", "wagon", "xylophone", "youpi", "zoulou"]
COMMANDES_DE_BASE = {
    # « taper » (dit « tapé ») : votre façon de dire ; seule exception, « tape entrée » (« tapentré »)
    "Alphabet": [f"taper {m}" for m in _ALPHABET] + ["taper maj alpha", "taper maj bravo", "taper maj sierra"],
    # lettres simples (« taper bé ») : se confondent plus à l'oreille (bé, dé, té, pé, vé)
    "Lettres": [f"taper {c}" for c in "abcdefghijklmnopqrstuvwxyz"] + ["taper maj b", "taper maj d", "taper maj i grec"],
    "Touches": ["tape entrée", "taper tabulation", "taper échap", "taper espace", "taper retour",
                "taper suppression", "taper flèche haut", "taper flèche bas", "taper flèche gauche",
                "taper flèche droite", "taper haut", "taper bas", "taper début", "taper fin", "taper page haut",
                "taper page bas", "taper F2", "taper F5", "taper bas trois fois"],
    "Symboles": ["taper moins", "taper tiret", "taper plus", "taper point", "taper virgule", "taper arobase",
                 "taper dièse", "taper dollar", "taper pourcent", "taper étoile", "taper égal", "taper underscore",
                 "taper slash", "taper antislash", "taper parenthèse ouvrante", "taper parenthèse fermante",
                 "taper accolade ouvrante", "taper accolade fermante", "taper crochet ouvrant",
                 "taper crochet fermant", "taper guillemet", "taper apostrophe", "taper inférieur",
                 "taper supérieur", "taper et commercial"],
    "Combinaisons": ["contrôle s", "contrôle c", "contrôle v", "contrôle x", "contrôle z", "contrôle a",
                     "alt F4", "alt tab", "taper contrôle maj sierra", "taper contrôle maj tango", "taper contrôle entrée"],
    "Chiffres et accents": [f"taper {c}" for c in ("zéro", "un", "deux", "trois", "quatre", "cinq", "six",
                                                    "sept", "huit", "neuf")]
                           + ["taper e accent aigu", "taper e accent grave", "taper a accent grave",
                              "taper c cédille", "taper e accent circonflexe"],
    "Ponctuation": ["virgule", "point", "point à la ligne", "à la ligne", "nouveau paragraphe",
                    "point d'interrogation", "point d'exclamation", "points de suspension", "point-virgule",
                    "deux-points", "ouvrez les guillemets", "fermez les guillemets", "ouvrez la parenthèse",
                    "fermez la parenthèse"],
    # « cliquer non » dans une fenêtre (reconnu par Vosk, liste lists.CLICK_BUTTONS)
    "Boutons": [f"cliquer {b}" for b in ("oui", "non", "ok", "annuler", "valider", "fermer", "enregistrer",
                                         "suivant", "terminer", "continuer")],
}


# Banc d'essai : mots courts candidats pour les commandes les plus utilisées et les plus mal
# reconnues (« pam », « virgule », « annuler »… : journal du 02/12/2026). On les enregistre, puis on
# mesure lesquels Vocea reconnaît le mieux avec votre voix, sans les confondre avec d'autres.
# Tous sont dans le vocabulaire de Vosk. « dot » et « cancel » : proposés par l'utilisateur.
MOTS_A_ESSAYER = {
    "clic": ["pam", "clic", "toc", "tac", "top", "bim"],
    "virgule": ["virgule", "une virgule", "coma", "vir"],
    "point": ["point", "dot", "point final", "stop"],
    "point à la ligne": ["point à la ligne", "point ligne", "point retour"],
    "annuler": ["annuler", "cancel", "oups", "zut", "défaire"],
    "entrée": ["tape entrée", "entrée", "valide", "go"],
    "au repos": ["au repos", "dodo", "chut", "silence"],
}


def words_to_try() -> list[str]:
    return [m for mots in MOTS_A_ESSAYER.values() for m in mots]


def vocea_commands(cfg) -> list[str]:
    """Première formulation de chaque commande intégrée de Vocea (« efface ça », « au repos »…)."""
    out = []
    for action, phrases in ((getattr(cfg, "settings", None) or {}).get("commandes_systeme") or {}).items():
        if phrases and action not in ("arreter_pc", "redemarrer_pc", "confirmer", "annuler_arret"):
            out.append(phrases[0])
    return out
