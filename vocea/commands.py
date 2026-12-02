"""Reconnaissance des commandes vocales.

Deux niveaux :
1. Vosk (processeur) avec une grammaire limitée aux phrases de commande :
   très rapide et fiable sur les mots courts (« pam »).
2. Repli sur le texte de Whisper (comparaison exacte puis approchée), pour les
   commandes contenant des mots inconnus de Vosk.
"""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path

import numpy as np
from rapidfuzz import fuzz

from .config import normalize_phrase, strip_accents
from .fstvocab import read_vocab

log = logging.getLogger(__name__)


class VoskGrammar:
    def __init__(self, model_dir: Path) -> None:
        from vosk import Model, SetLogLevel

        SetLogLevel(-1)
        self.model = Model(str(model_dir))
        self.vocab = read_vocab(model_dir)
        self.rec_cmd = None
        self.rec_wake = None
        self.phrases: set[str] = set()
        self.wake: set[str] = set()
        self.oov: list[str] = []
        self._word: dict[str, str] = {}
        self._back: dict[str, str] = {}

    def unknown_words(self, phrases) -> list[str]:
        """Mots des phrases absents du vocabulaire de Vosk (sans les nombres), dans l'ordre."""
        if self.vocab is None:
            return []
        return list(dict.fromkeys(w for p in phrases for w in p.split()
                                  if w not in self.vocab and not w[0].isdigit()))

    def _known(self, phrase: str) -> bool:
        if self.vocab is None:
            return True
        return all(w in self.vocab for w in phrase.split())

    def _make(self, phrases: set[str]):
        from vosk import KaldiRecognizer

        grammar = sorted(p for p in phrases if p and self._known(p)) + ["[unk]"]
        rec = KaldiRecognizer(self.model, 16000, json.dumps(grammar, ensure_ascii=False))
        rec.SetWords(True)
        return rec

    def build(self, phrases, wake: set[str]) -> None:
        """`phrases` dans l'ordre de priorité. Les phrases qui se prononcent pareil (« tape / taper /
        tapez entrée ») ne sont données qu'une fois à Vosk : sinon il partage sa confiance entre
        elles (≈ 1/3 chacune) et la commande, sous le seuil, n'est jamais retenue."""
        self.wake = {p for p in wake if p}
        all_phrases = list(self.wake) + [p for p in phrases if p]
        # une seule orthographe par mot qui se prononce pareil (tape/taper/tapez, entrée/entrer/entré)
        self._word = {}
        for p in all_phrases:
            for w in p.split():
                self._word.setdefault(phonetic(w) or w, w)
        self._back: dict[str, str] = {}      # forme canonique -> phrase de commande (la 1re par priorité)
        for p in all_phrases:
            self._back.setdefault(self._canon(p), p)
        self.phrases = set(self._back.values())
        self.merged = len(set(all_phrases)) - len(self._back)
        canon_phrases = set(self._back)
        self.oov = sorted(self._back[c] for c in canon_phrases if not self._known(c))
        self.rec_cmd = self._make(canon_phrases)
        self.rec_wake = self._make({self._canon(p) for p in self.wake})
        log.info("Grammaire Vosk : %d phrases (%d variantes de même prononciation regroupées)",
                 len(self.phrases), self.merged)
        if self.oov:
            log.info("Commandes avec mots inconnus de Vosk (reconnues via Whisper) : %s", ", ".join(self.oov[:30]))

    def _canon(self, phrase: str) -> str:
        return " ".join(self._word.get(phonetic(w) or w, w) for w in phrase.split())

    def recognize(self, audio: np.ndarray, wake_only: bool = False) -> tuple[str, float]:
        rec = self.rec_wake if wake_only else self.rec_cmd
        pcm = (np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes()
        rec.AcceptWaveform(pcm)
        res = json.loads(rec.FinalResult())
        rec.Reset()
        text = res.get("text", "").strip()
        words = res.get("result") or []
        conf = min((w.get("conf", 0.0) for w in words), default=0.0)
        if not text or "[unk]" in text:
            return "", 0.0
        heard = normalize_phrase(text)
        return getattr(self, "_back", {}).get(heard, heard), conf


_PHON_RULES = [
    (r"eaux?|aux?\b|au", "o"), (r"ai[sxt]?\b|ei|ai|ez\b|er\b|et\b|ê|è|é", "e"),
    (r"ph", "f"), (r"qu", "k"), (r"c(?=[aou])", "k"), (r"[ae][nm](?=[^aeiouyn]|\b)", "an"),
    (r"(ai|ei)n|[iuy][nm](?=[^aeiouyn]|\b)", "in"), (r"h", ""), (r"([a-z])\1+", r"\1"),
    (r"(?<=\w)[stdx]+\b", ""), (r"(?<=\w)e\b", ""), (r"[^a-z]", ""),
]


def phonetic(s: str) -> str:
    """Forme approximative de la prononciation française (« ta paix rentrée » ~ « tapez entrée »)."""
    s = normalize_phrase(s).replace("'", " ")
    s = s.replace("é", "é").replace("è", "è")
    for pat, rep in _PHON_RULES[:2]:
        s = re.sub(pat, rep, s)
    s = strip_accents(s)
    for pat, rep in _PHON_RULES[2:]:
        s = re.sub(pat, rep, s)
    return s


_WORD = re.compile(r"[\w'’-]+", re.UNICODE)


def _phrase_matches(words: list[str], phrase: str) -> bool:
    joined = " ".join(words)
    if joined == phrase or strip_accents(joined) == strip_accents(phrase):
        return True
    # par le son, seulement pour les commandes de 2 mots ou plus
    if len(phrase.split()) >= 2:
        pa, pb = phonetic(joined), phonetic(phrase)
        return len(pb) >= 5 and fuzz.ratio(pa, pb) >= 92
    return False


def split_commands(text: str, candidates, max_cmds: int = 4) -> tuple[str, list[str]]:
    """Repère des commandes dites à la suite, éventuellement après du texte.

    Renvoie (texte restant, [commandes]) :
    - « Copie ça, colle ça. »            -> ("", ["copie ça", "colle ça"])
    - « Voilà, tapez entrée. »           -> ("Voilà,", ["tapez entrée"])
    - « Je passe à la page suivante »    -> (texte, [])  pas de pause marquée avant la commande
    Après du texte, une commande n'est reconnue que si Whisper a marqué une pause juste
    avant (ponctuation) et si elle fait au moins 2 mots : on évite d'exécuter un morceau de phrase.
    """
    spans = [(m.start(), m.end(), normalize_phrase(m.group())) for m in _WORD.finditer(text)]
    # un mot normalisé par jeton (« point-virgule » donne deux jetons)
    tokens = []
    for s, e, w in spans:
        for part in w.split():
            tokens.append((s, e, part))
    if not tokens:
        return text, []
    cands = sorted(candidates, key=lambda c: -len(c.split()))
    max_n = max((len(c.split()) for c in cands), default=0) + 1

    found: list[tuple[int, str]] = []        # (index du 1er jeton, commande)
    end = len(tokens)
    while end > 0 and len(found) < max_cmds:
        hit = None
        # fenêtres de mots décroissantes ; par le son on tolère un mot de plus ou de moins
        # (« ta paix rentrée » = « tapez entrée »)
        for w in range(min(max_n, end), 0, -1):
            ws = [t[2] for t in tokens[end - w:end]]
            for c in cands:
                n = len(c.split())
                if n == w or (n >= 2 and abs(n - w) == 1):
                    if _phrase_matches(ws, c):
                        hit = (end - w, c)
                        break
            if hit:
                break
        if not hit:
            break
        found.insert(0, hit)
        end = hit[0]
    if not found:
        return text, []
    if end == 0:
        return "", [c for _, c in found]
    # du texte précède : n'accepter que les commandes de 2 mots+, précédées d'une ponctuation
    keep: list[tuple[int, str]] = []
    for i, c in reversed(found):
        start_char = tokens[i][0]
        before = text[:start_char].rstrip()
        if len(c.split()) >= 2 and before and before[-1] in ".,;:!?…":
            keep.insert(0, (i, c))
        else:
            break
    if not keep:
        return text, []
    cut = tokens[keep[0][0]][0]
    return text[:cut].rstrip(), [c for _, c in keep]


_VERB_END = re.compile(r"(er|ez|e)$")


def _verb_stems(phrase: str) -> tuple[str, ...]:
    """« annulez » = « annuler », « effacez » = « efface » : infinitif et impératif seulement
    (« annulé », dicté seul dans une réponse, ne doit pas annuler)."""
    return tuple(_VERB_END.sub("", w) for w in phrase.split())


def match_text(text: str, candidates, threshold: float) -> str | None:
    """Cherche une phrase de commande correspondant au texte transcrit."""
    norm = normalize_phrase(text)
    if not norm:
        return None
    cands = list(candidates)
    if norm in cands:
        return norm
    na = strip_accents(norm)
    for c in cands:
        if strip_accents(c) == na:
            return c
    # « Annulez. » pour la commande « annuler » (Whisper écrit souvent l'impératif)
    stems = _verb_stems(norm)
    if len(norm.split()) <= 4 and all(len(w) >= 3 for w in stems):
        for c in cands:
            if _verb_stems(c) == stems:
                return c
    best, best_score = None, 0.0
    for c in cands:
        if len(c) < 4:
            continue
        s = fuzz.ratio(na, strip_accents(c))
        if s > best_score:
            best, best_score = c, s
    if best is not None and best_score >= threshold:
        return best
    # comparaison par le son (phrases courtes seulement : limite les déclenchements intempestifs)
    pn = phonetic(norm)
    if len(norm.split()) <= 4 and len(pn) >= 5:
        best, best_score = None, 0.0
        for c in cands:
            pc = phonetic(c)
            if len(pc) < 5:
                continue
            s = fuzz.ratio(pn, pc)
            if s > best_score:
                best, best_score = c, s
        if best is not None and best_score >= max(threshold, 90):
            return best
    return None
