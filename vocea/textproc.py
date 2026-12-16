"""Mise en forme du texte dicté : ponctuation dictée, vocabulaire, typographie
française, continuité des majuscules et des espaces entre deux prises de parole,
formateurs pour le code."""
from __future__ import annotations

import re
import unicodedata

from .config import normalize_phrase, strip_accents
from .nombres import dates, decimals, spoken_decimal, to_digits

# Ponctuation dictée « à la Dragon ». Modifiable dans reglages.yaml (texte.ponctuation_dictee).
DEFAULT_SPOKEN: dict[str, str] = {
    "point à la ligne": ".\n",
    "point d'interrogation": "?",
    "point d'exclamation": "!",
    "points de suspension": "…",
    "point-virgule": ";",
    "point virgule": ";",
    "deux-points": ":",
    "virgule": ",",
    "vergule": ",",          # variantes fréquentes de « virgule » chez Whisper
    "végule": ",",           # (journal du 02/12/2026 : avant un « annuler »)
    "vergueul": ",",
    "virgul": ",",
    "à la ligne": "\n",
    "nouvelle ligne": "\n",
    "nouveau paragraphe": "\n\n",
    "ouvrez les guillemets": "«",
    "fermez les guillemets": "»",
    "ouvrez les guillaumets": "«",   # « guillemets » souvent écrit ainsi par Whisper (journal du 02/12/2026)
    "fermez les guillaumets": "»",
    "ouvrez la parenthèse": "(",
    "fermez la parenthèse": ")",
}

# Ponctuation reconnue seulement quand elle est dite SEULE (dans une phrase, ces mots gardent leur sens :
# « il reste trois points », « mettre un guillemet »).
ALONE_ONLY: dict[str, str] = {
    "trois points": "…", "deux points": ":", "guillemet": '"', "guillemets": '"',
    "guillaumet": '"', "guillaumets": '"',
    "very good": ",",        # « virgule » écrit ainsi par Whisper (journal et enregistrements, 02/12/2026)
    "point point point": "…",
}

WHISPER_ONLY_VARIANTS = {"vergule", "vergueul", "virgul", "végule", "very good", "guillaumet", "guillaumets",
                         "ouvrez les guillaumets", "fermez les guillaumets"}

CLOSING = set(",.;:!?…)]}»")
OPENING = set("«([{")
SENTENCE_END = set(".!?…")
NO_SPACE_AFTER = set("'’([{«-/\\@#\"“")
CODE_NO_SPACE_AFTER = NO_SPACE_AFTER | set(".:<_=`$")

HALLUCINATIONS = [
    re.compile(p, re.IGNORECASE)
    for p in (r"amara\.org", r"sous-?titr", r"abonnez-vous", r"merci d'avoir regard", r"^\W*$",
              r"(à|a) bientôt pour (une|un) (nouvelle|nouveau|prochaine?) (vidéo|épisode)",
              r"n['’]oubliez pas de (vous abonner|liker|mettre un pouce)", r"(likez|partagez) (la|cette) vidéo",
              r"(merci|remercie) (de|d['’]avoir) (regardé|suivi|écouté) (cette|la) vidéo", r"thanks? for watching")
]
# Phrases de fin de vidéo que Whisper « entend » sur un son BREF (« virgule » -> « d'être ici
# aujourd'hui. Merci. ») : rejetées seulement si la voix a duré moins de 1,5 s, car une vraie
# phrase dictée (« Merci d'être venus hier soir ») dure plus longtemps.
SHORT_HALLUCINATIONS = [
    re.compile(p, re.IGNORECASE)
    for p in (r"d['’]être (ici|là|avec nous) aujourd['’]hui", r"merci d['’]être (ici|là|venus?|avec nous)",
              r"merci (à tous|à vous)?\s*(de|d['’])\s*(votre attention|nous avoir (suivis|regardés|écoutés))")
]
# Sorties typiques de Whisper sur du bruit (micro réglé en français) : toujours rejetées
ALWAYS_HALLU = {"thank you", "thanks for watching", "thank you for watching", "thank you very much",
                "you", "bye", "bye bye", "merci d'avoir regardé", "merci de votre attention"}
# Rejetées seulement si la voix détectée est faible (sinon c'est peut-être vraiment dit)
SUSPECT_HALLU = {"merci", "merci beaucoup", "merci merci", "ah", "oh", "eh", "hein", "hum", "hmm", "euh",
                 "bah", "ben", "bon", "ok", "okay", "voilà", "au revoir", "très bien", "d'accord", "oui", "non",
                 "allô", "allo", "salut", "pff", "chut", "so", "yeah", "the end", "fin"}
NON_LATIN = re.compile(r"[Ͱ-ϿЀ-ԯ֐-ۿऀ-෿฀-໿"
                       r"ᄀ-ᇿ぀-ヿ㐀-鿿가-힯]")
INTERJECTION = re.compile(r"(m+h*|h+m+|m+h+m*|e+u+h+|a+h+|o+h+|p+f+|h+e+i*n*|b+e+u+h+)( \1)*")
URL_ALONE = re.compile(r"(https?://)?(www\.)?[\w-]+\.(com|fr|org|net)/?", re.IGNORECASE)


_ACCENTS = {"a": "aàâä", "e": "eéèêë", "i": "iîï", "o": "oôö", "u": "uùûü", "c": "cç"}


def _accent_free(word: str) -> str:
    """« à » reconnaît aussi « a » (Whisper oublie parfois l'accent d'une majuscule : « A la ligne »)."""
    out = []
    for ch in word:
        base = strip_accents(ch).lower()
        out.append(f"[{_ACCENTS[base]}]" if base in _ACCENTS else re.escape(ch))
    return "".join(out)


def _words_pattern(phrase: str, sep: str = r"[\s'’-]+") -> str:
    """Motif tolérant : espaces, apostrophes droites/courbes, tirets, accents."""
    parts = re.split(r"[\s'’-]+", phrase.strip())
    return sep.join(_accent_free(p) for p in parts if p)


# Pour les remplacements, on tolère aussi les points et virgules que Whisper
# insère parfois au milieu d'un sigle (« N.C. 2 I » -> « NC2I »).
_REPL_SEP = r"[\s'’.,-]*"


def _compact(s: str) -> str:
    """Clé de comparaison sans séparateurs : « N.C. 2 I » == « NC2I » == « nc2 i »."""
    return re.sub(r"[\s'’.,-]+", "", normalize_phrase(s))


# -- formateurs pour le code -----------------------------------------------
def _ident_words(text: str) -> list[str]:
    t = strip_accents(text).lower()
    return [w for w in re.split(r"[^a-z0-9]+", t) if w]


def _camel(w):
    return w[0] + "".join(x.capitalize() for x in w[1:]) if w else ""


FORMATTERS = {
    "camel": _camel, "chameau": _camel, "kamel": _camel,
    "pascal": lambda w: "".join(x.capitalize() for x in w),
    "snake": lambda w: "_".join(w), "serpent": lambda w: "_".join(w),
    "constante": lambda w: "_".join(w).upper(),
    "kebab": lambda w: "-".join(w), "brochette": lambda w: "-".join(w),
    "collé": lambda w: "".join(w), "collez": lambda w: "".join(w),
    "point com": lambda w: ".".join(w),
}


# « activer toutes majuscules attention danger » -> ATTENTION DANGER (minuscules de même).
# Le verbe est exigé pour qu'une phrase qui commence par « tout en majuscules » reste du texte.
CASE_PREFIX = re.compile(
    r"^\s*activ(?:ez|er|ée|és|e|é)\s+(?:tout(?:es|e|s)?\s+)?(?:en\s+)?(majuscules?|minuscules?)(?!\w)[\s,.:;!-]*",
    re.IGNORECASE)


NOUN_BEFORE_POINT = {"au", "à", "le", "un", "ce", "du", "mon", "ton", "son", "notre", "votre", "leur",
                     "quel", "bon", "mauvais", "même", "dernier", "premier", "chaque", "tel", "aucun"}


class TextProcessor:
    def __init__(self, settings: dict, vocab_words: list[str], replacements: dict[str, str]) -> None:
        self.update(settings, vocab_words, replacements)

    def update(self, settings: dict, vocab_words: list[str], replacements: dict[str, str]) -> None:
        t = settings.get("texte") or {}
        self.typo_fr = bool(t.get("typographie_fr", True))
        self.nbsp = " " if t.get("espace_insecable") else " "
        self.final_period = t.get("point_final", "garder")
        self.digits = str(t.get("nombres", "chiffres")).lower() != "lettres"
        self.date_fmt = str(t.get("format_date", "JJ/MM/AAAA") or "aucun")
        self.dec_sep = "," if str(t.get("separateur_decimal", ".")).strip() in (",", "virgule") else "."

        spoken = dict(DEFAULT_SPOKEN)
        spoken.update({str(k): str(v) for k, v in (t.get("ponctuation_dictee") or {}).items()})
        self.spoken = {k: v for k, v in spoken.items() if v != ""}
        order = sorted(self.spoken, key=len, reverse=True)
        self._spoken_keys = {strip_accents(normalize_phrase(k)): self.spoken[k] for k in order}
        # la ponctuation que Whisper a mise autour du mot dicté est absorbée (évite « ! ! », « ,, »)
        self._spoken_re = re.compile(
            r"[\s,;.!?]*(?<!\w)(" + "|".join(_words_pattern(k) for k in order) + r")(?!\w)[\s,;.!?]*",
            re.IGNORECASE,
        ) if order else None
        finals = [str(x) for x in (t.get("point_final_dicte") or ["point"])]
        # Alias de ponctuation, reconnus SEULEMENT dits seuls (« coma » -> « virgule ») : dans une phrase,
        # le mot garde son sens (« il est dans le coma »). Réglage texte.ponctuation_alias.
        self.punct_alias = {normalize_phrase(str(k)): normalize_phrase(str(v))
                            for k, v in (t.get("ponctuation_alias") or {}).items() if str(v).strip()}
        # phrases de ponctuation dites seules (« point », « virgule », « à la ligne »…) : commandes rapides
        self.punct_phrases = ({normalize_phrase(k) for k in self.spoken} | {normalize_phrase(f) for f in finals}
                              | {normalize_phrase(k) for k in ALONE_ONLY} | set(self.punct_alias))
        # pour Vosk, seulement les vraies formes : les déformations de Whisper (« vergule »…) y
        # partageraient la confiance avec « virgule » et la commande ne serait plus retenue
        self.vosk_punct = {p for p in self.punct_phrases if p not in WHISPER_ONLY_VARIANTS}
        self._final_re = re.compile(
            r"[\s,]*(?<!\w)(?:" + "|".join(_words_pattern(f) for f in finals) + r")[\s.]*$", re.IGNORECASE
        ) if finals else None

        # remplacements : forme dite -> forme écrite
        self._repl = {_compact(k): v for k, v in replacements.items() if _compact(k)}
        keys = sorted({normalize_phrase(k) for k in replacements if _compact(k)}, key=len, reverse=True)
        self._repl_re = re.compile(
            r"(?<!\w)(" + "|".join(_words_pattern(k, _REPL_SEP) for k in keys) + r")(?!\w)", re.IGNORECASE
        ) if keys else None

        # casse des mots personnalisés (GitLab, useState, Kubernetes…)
        self._case = {}
        for w in vocab_words:
            if w and w != w.lower():
                self._case[w.lower()] = w
        ck = sorted(self._case, key=len, reverse=True)
        self._case_re = re.compile(
            r"(?<!\w)(" + "|".join(re.escape(k) for k in ck) + r")(?!\w)", re.IGNORECASE
        ) if ck else None

    # ------------------------------------------------------------------
    @staticmethod
    def is_hallucination(text: str, meta: dict | None = None, info: dict | None = None) -> bool:
        """Texte inventé par Whisper sur un bruit (souffle, ventre, clavier…) ?"""
        meta, info = meta or {}, info or {}
        if any(p.search(text) for p in HALLUCINATIONS):
            return True
        if info.get("voix_ms", 1e9) < 1500 and any(p.search(text) for p in SHORT_HALLUCINATIONS):
            return True
        if meta.get("no_speech", 0) > 0.6 and meta.get("logprob", 0) < -1.0:
            return True
        if NON_LATIN.search(text):       # cyrillique, grec, arabe, hébreu, asiatique… (« Давай, go ! »)
            return True
        norm = normalize_phrase(text)
        if norm in ALWAYS_HALLU:
            return True
        # court ET voix faible : bruit (raclement de gorge, souffle…)
        if info.get("voix_ms", 1e9) < 400 and info.get("proba_moy", 1.0) < 0.72:
            return True
        suspect = (norm in SUSPECT_HALLU or len(norm) <= 1 or INTERJECTION.fullmatch(norm) is not None
                   or URL_ALONE.fullmatch(text.strip(" .")) is not None)
        if suspect:
            weak_voice = (info.get("voix_ms", 1e9) < 300 or info.get("proba_moy", 1.0) < 0.75)
            if weak_voice or meta.get("no_speech", 0) > 0.4 or meta.get("logprob", 0) < -0.9:
                return True
        return False

    def apply_vocab(self, text: str) -> str:
        """Remplacements « entendu -> écrit » (vocabulaire, prononciations apprises)."""
        if self._repl_re is None:
            return text
        def sub(m):
            heard = m.group(1)
            out = self._repl.get(_compact(heard), heard)
            if heard[:1].isupper() and out[:1].islower():   # « Foteuil » en début de phrase -> « Fauteuil »
                out = out[0].upper() + out[1:]
            return out
        return self._repl_re.sub(sub, text)

    def format_code(self, text: str) -> str | None:
        """« camel nom utilisateur » -> nomUtilisateur. None si pas de formateur."""
        norm = normalize_phrase(text)
        for key in sorted(FORMATTERS, key=len, reverse=True):
            if norm.startswith(key + " "):
                words = _ident_words(norm[len(key):])
                if words:
                    return FORMATTERS[key](words)
        return None

    def _apply_spoken(self, text: str) -> str:
        if self._final_re is not None:
            def final(m):
                # « au point », « le point », « un bon point » : c'est le nom, pas la ponctuation
                before = re.findall(r"[\wÀ-ÿ']+", text[:m.start()].lower())
                if before and before[-1] in NOUN_BEFORE_POINT:
                    return m.group(0)
                return " \x00.\x00"
            text = self._final_re.sub(final, text)
        if self._spoken_re is not None:
            def rep(m):
                sym = self._spoken_keys.get(strip_accents(normalize_phrase(m.group(1))), m.group(1))
                lead = m.group(0)[:m.start(1) - m.start(0)]
                ends = [c for c in lead if c in ".!?"]
                if sym.strip("\n") == "" and ends:       # « Merci. À la ligne » : on garde le point
                    sym = ends[-1] + sym
                return f" \x00{sym}\x00 "
            text = self._spoken_re.sub(rep, text)
        if "\x00" not in text:
            return text

        pieces = text.split("\x00")  # alterne texte / symbole
        out = ""
        cap_next = False
        glue = False  # pas d'espace avant le prochain morceau de texte
        for i, piece in enumerate(pieces):
            if i % 2 == 0:
                piece = piece.strip(" ")
                if not piece:
                    continue
                if cap_next:
                    piece = _cap_first(piece)
                    cap_next = False
                if out and not glue and not out.endswith((" ", "\n")):
                    out += " "
                out += piece
                glue = False
                continue
            sym = piece
            out = out.rstrip(" ")
            if sym.strip("\n") == "":            # retour à la ligne / paragraphe
                out += sym
                cap_next = glue = True
            elif sym[0] in OPENING:              # « ( [
                if out and not out.endswith("\n"):
                    out += " "
                out += sym
                glue = True
            else:                                # , . ; : ! ? … » )
                if sym[0] in ".?!…;:":
                    out = out.rstrip(",.")
                out += sym
                glue = sym.endswith("\n")
                if sym.rstrip("\n")[-1:] in SENTENCE_END or sym.endswith("\n"):
                    cap_next = True
        return out

    def _french_typo(self, text: str) -> str:
        n = self.nbsp
        text = re.sub(r"(?<=[\w»)\]])\s*([;!?])", n + r"\1", text)
        text = re.sub(r"(?<=[\w»)\]])\s*:(?=\s|$)", n + ":", text)
        text = re.sub(r"«\s*", "«" + n, text)
        text = re.sub(r"\s*»", n + "»", text)
        text = re.sub(r"([;:!?»])(?=[^\W\d_])", r"\1 ", text)  # espace après si collé à un mot
        return text

    def process(self, text: str, prev: str | None, code_mode: bool = False, space_before: bool = False) -> str:
        """`prev` = dernier caractère (hors espace) déjà tapé dans ce contexte (None si inconnu) ;
        `space_before` : une espace est déjà tapée après lui (« ; », guillemet fermant)."""
        text = unicodedata.normalize("NFC", text).strip()
        if not text:
            return ""

        formatted = self.format_code(text)
        if formatted is not None:
            return self._join(prev, formatted, code_mode=True, raw=True, space_before=space_before)

        m = CASE_PREFIX.match(text)
        if m and text[m.end():].strip():
            rest = self.process(text[m.end():], None, code_mode=code_mode)
            rest = rest.upper() if m.group(1).lower().startswith("maj") else rest.lower()
            return self._join(prev, rest, code_mode, raw=True, space_before=space_before)

        if code_mode or self.final_period == "retirer":
            if text.endswith(".") and not text.endswith(".."):
                text = text[:-1]

        text = self.apply_vocab(text)
        if self.digits:
            text = spoken_decimal(text)
        text = self._apply_spoken(text)
        if self.digits:
            text = to_digits(text)
        text = dates(text, self.date_fmt)
        text = decimals(text, self.dec_sep)
        if self._case_re is not None:
            text = self._case_re.sub(lambda m: self._case.get(m.group(1).lower(), m.group(1)), text)

        if self.typo_fr and not code_mode:
            text = self._french_typo(text)

        return self._join(prev, text, code_mode, space_before=space_before)

    def _join(self, prev: str | None, text: str, code_mode: bool, raw: bool = False,
              space_before: bool = False) -> str:
        if not text:
            return ""
        if not raw and not code_mode and prev is not None:
            if prev in SENTENCE_END or prev == "\n":
                text = _cap_first(text)
            else:
                text = self._lower_first(text)
        if prev is None or prev.isspace() or space_before:
            return text
        if text[0] in "\n":
            return text
        no_space = CODE_NO_SPACE_AFTER if code_mode else NO_SPACE_AFTER
        if prev in no_space:
            return text
        if text[0] in CLOSING:
            if self.typo_fr and not code_mode and text[0] in ";:!?»":
                return self.nbsp + text.lstrip()
            return text
        return " " + text

    def _lower_first(self, text: str) -> str:
        m = re.match(r"(\W*)(\w+)(.*)", text, re.DOTALL)
        if not m:
            return text
        pre, word, rest = m.groups()
        if word.lower() in self._case:
            return text
        if len(word) > 1 and word[1:].lower() != word[1:]:  # sigle (PDF, GitHub…)
            return text
        return pre + word[0].lower() + word[1:] + rest


def _cap_first(text: str) -> str:
    for i, c in enumerate(text):
        if c.isalpha():
            return text[:i] + c.upper() + text[i + 1:]
        if not c.isspace() and c not in "«\"'(":
            return text
    return text
