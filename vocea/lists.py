"""Commandes à listes (comme les commandes Dragon « <taper> <touche> », « ouvrir <programme> »).

- « tapez entrée », « touche tabulation », « appuie sur échap », « tape bas trois fois », « tape F5 »
- « contrôle s », « tape contrôle majuscule t », « alt F4 »
- « taper un trait » -> « - », « tape arobase » -> « @ », « tape parenthèse ouvrante » -> « ( »
- « tape B », « tape majuscule b » -> « B », « tape e accent aigu » -> « é », « tape sept » -> « 7 »
- « ouvre Brave », « lance Visual Studio Code », « démarre la calculatrice »
"""
from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import threading
import time
from pathlib import Path

from rapidfuzz import fuzz

from .config import normalize_phrase, strip_accents

log = logging.getLogger(__name__)


def canon(s: str) -> str:
    return strip_accents(normalize_phrase(s)).replace("'", " ").replace("  ", " ").strip()


TAPE_TRIGGERS = {"taper", "tape", "tapez", "tapes", "touche", "appuie", "appuyer", "appuyez", "presse", "pressez"}
FILLERS = {"sur", "la", "le", "les", "l", "un", "une", "touche", "caractere", "symbole", "signe", "lettre", "chiffre",
           "en"}   # « tapentré » dit d'un trait : Whisper écrit « Tapez en entrée » (lecture du 01/12/2026)
MODIFIERS = {"controle": "ctrl", "control": "ctrl", "ctrl": "ctrl", "contrôle": "ctrl",
             "majuscule": "shift", "majuscules": "shift", "maj": "shift", "shift": "shift",
             "alt": "alt", "windows": "win", "win": "win"}
# façons dont Whisper écrit parfois « maj » : acceptées seulement après « tape » (jamais en dictée)
MODIFIER_VARIANTS = {"mage": "shift", "madge": "shift", "mag": "shift", "maje": "shift"}
_UPPER_WORDS = {"majuscule", "maj", *MODIFIER_VARIANTS}
CONNECTORS = {"et", "plus"}

KEYS = {
    # « taper un trait » = Entrée (choix de l'utilisateur) ; le signe « - » : « tape moins » / « tape tiret »
    "trait": "enter",
    # « tapentré » écrit « Tapé à entrer » par Whisper (lecture du 01/12/2026)
    "a entrer": "enter", "a entree": "enter", "a entre": "enter",
    "entree": "enter", "entrer": "enter", "entre": "enter", "rentree": "enter", "rentrer": "enter", "enter": "enter",
    "tabulation": "tab", "tab": "tab", "echap": "esc", "echappement": "esc", "escape": "esc",
    "espace": "space", "barre espace": "space", "barre d espace": "space",
    "retour arriere": "backspace", "effacement arriere": "backspace", "backspace": "backspace", "retour": "backspace",
    "suppr": "delete", "supprimer": "delete", "suppression": "delete", "delete": "delete",
    "insertion": "insert", "inser": "insert", "insert": "insert",
    "haut": "up", "fleche haut": "up", "fleche du haut": "up", "bas": "down", "fleche bas": "down",
    "fleche du bas": "down", "gauche": "left", "fleche gauche": "left", "fleche de gauche": "left",
    "droite": "right", "fleche droite": "right", "fleche de droite": "right",
    "debut": "home", "origine": "home", "home": "home", "fin": "end", "end": "end",
    "page haut": "pageup", "page up": "pageup", "page bas": "pagedown", "page down": "pagedown",
    "page suivante": "pagedown", "page precedente": "pageup",   # « tapez maj page suivante »
    "menu": "apps", "impression ecran": "printscreen", "verrouillage majuscule": "capslock",
}
NUMBERS = {"un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7, "huit": 8,
           "neuf": 9, "dix": 10, "onze": 11, "douze": 12, "treize": 13, "quatorze": 14, "quinze": 15,
           "seize": 16, "vingt": 20}
for _n, _k in list(NUMBERS.items()):
    if 1 <= _k <= 12:
        KEYS[f"f {_n}"] = f"f{_k}"
        KEYS[f"effe {_n}"] = f"f{_k}"
for _k in range(1, 13):
    KEYS[f"f{_k}"] = f"f{_k}"
    KEYS[f"f {_k}"] = f"f{_k}"

SYMBOLS = {
    "tiret": "-", "moins": "-", "trait d union": "-", "point": ".", "virgule": ",",
    "point virgule": ";", "deux points": ":", "point d exclamation": "!", "point d interrogation": "?",
    "arobase": "@", "arobas": "@", "diese": "#", "hashtag": "#", "dollar": "$", "pourcent": "%",
    "pour cent": "%", "pourcentage": "%", "etoile": "*", "asterisque": "*", "plus": "+", "egal": "=",
    "egale": "=", "souligne": "_", "tiret bas": "_", "underscore": "_", "slash": "/", "barre oblique": "/",
    "antislash": "\\", "barre oblique inversee": "\\", "backslash": "\\", "barre verticale": "|", "pipe": "|",
    "et commercial": "&", "esperluette": "&", "guillemet": '"', "guillemets": '"', "apostrophe": "'",
    "parenthese ouvrante": "(", "parenthese fermante": ")", "ouvrir la parenthese": "(",
    "fermer la parenthese": ")", "accolade ouvrante": "{", "accolade fermante": "}",
    "crochet ouvrant": "[", "crochet fermant": "]", "inferieur": "<", "plus petit que": "<",
    "superieur": ">", "plus grand que": ">", "tilde": "~", "accent circonflexe": "^", "chapeau": "^",
    "euro": "€", "degre": "°", "paragraphe": "§", "fleche": "->",
}
LETTER_NAMES = {"a": "a", "be": "b", "ce": "c", "de": "d", "e": "e", "effe": "f", "ge": "g", "ache": "h",
                "i": "i", "ji": "j", "ka": "k", "elle": "l", "emme": "m", "enne": "n", "o": "o", "pe": "p",
                "cu": "q", "ku": "q", "erre": "r", "esse": "s", "te": "t", "u": "u", "ve": "v",
                "double ve": "w", "ixe": "x", "iks": "x", "i grec": "y", "zede": "z"}
for _c in "abcdefghijklmnopqrstuvwxyz":
    LETTER_NAMES.setdefault(_c, _c)
LETTER_NAMES["grec"] = "y"        # Vosk perd souvent le « i » de « i grec » (« tape maj grec »)
# Alphabet d'épellation (international, un peu personnalisé) : « tape alpha » -> a,
# « tape majuscule bravo » -> B, « tape alpha bravo charlie » -> abc. Sans accents (voir canon()).
SPELLING_ALPHABET = {
    "alpha": "a", "bravo": "b", "charlie": "c", "delta": "d", "echo": "e", "francois": "f",
    "golgoth": "g", "haricot": "h", "india": "i", "juliette": "j", "kilo": "k", "lima": "l",
    "mike": "m", "noel": "n", "oscar": "o", "papa": "p", "quebec": "q", "romeo": "r",
    "sierra": "s", "tango": "t", "uniforme": "u", "victor": "v", "wagon": "w", "xylophone": "x",
    "youpi": "y", "zoulou": "z",
}
# variantes d'écriture de Whisper (non affichées dans l'aide-mémoire)
SPELLING_VARIANTS = {"charly": "c", "juliet": "j", "golgot": "g", "golgotha": "g", "maik": "m",
                     "uniform": "u", "zulu": "z", "yupi": "y", "xylophon": "x"}
SPELLING = {**SPELLING_ALPHABET, **SPELLING_VARIANTS}
ACCENTED = {"e accent aigu": "é", "e accent grave": "è", "e accent circonflexe": "ê", "a accent grave": "à",
            "a accent circonflexe": "â", "u accent grave": "ù", "u accent circonflexe": "û",
            "i accent circonflexe": "î", "o accent circonflexe": "ô", "c cedille": "ç", "e trema": "ë",
            "i trema": "ï"}
DIGITS = {"zero": "0", "un": "1", "deux": "2", "trois": "3", "quatre": "4", "cinq": "5", "six": "6",
          "sept": "7", "huit": "8", "neuf": "9"}
DIGITS["une"] = "1"
for _d in "0123456789":
    DIGITS[_d] = _d


def _count(tokens: list[str]) -> tuple[list[str], int]:
    """« … trois fois » -> (tokens sans la fin, 3)."""
    if len(tokens) >= 3 and tokens[-1] == "fois":
        n = tokens[-2]
        if n.isdigit():
            return tokens[:-2], max(1, min(int(n), 50))
        if n in NUMBERS:
            return tokens[:-2], NUMBERS[n]
    return tokens, 1


def _spell(tokens: list[str], upper_first: bool = False) -> str | None:
    """« alpha majuscule bravo charlie » -> « aBc » ; None si un mot n'est pas une lettre épelée."""
    out, upper = [], upper_first
    for t in tokens:
        if t in _UPPER_WORDS:
            upper = True
            continue
        if t not in SPELLING:
            return None
        out.append(SPELLING[t].upper() if upper else SPELLING[t])
        upper = False
    return "".join(out) or None


def _just_one(tokens: list[str]) -> bool:
    """Dernier mot (avant « … fois ») qui ressemble à un article mais n'en est pas un :
    « un » = le chiffre 1 (« taper un » = « taper 1 »), « l » = la lettre (« taper l »)."""
    return bool(tokens) and (tokens[0] in ("un", "une") or tokens[0] in LETTER_NAMES)         and _count(tokens)[0] == tokens[:1]


# « taper l » dit vite : Whisper écrit un sigle, « TPL », « KPD », « TAPX », « TPMJD » (maj d),
# « Tapeka » (k). La lettre voulue est à la fin. Mesuré sur 145 lettres enregistrées.
_SIGLE = re.compile(r"^[tk]a?pe?(mj|maj)?([a-z]|ka|ku|cu)$")


def _sigle(tokens: list[str]) -> list[dict] | None:
    """Un seul mot, sigle de « taper <lettre> » -> la lettre ; sinon None.
    Prix à payer : « TPE » ou « KPI » dits seuls tapent « e » ou « i »."""
    if len(tokens) != 1 or tokens[0] in TAPE_TRIGGERS:
        return None
    m = _SIGLE.match(tokens[0])
    if not m:
        return None
    c = LETTER_NAMES.get(m.group(2))
    if not c:
        return None
    return [{"texte": c.upper() if m.group(1) else c}]


def parse_key(text: str) -> list[dict] | None:
    """Phrase « taper … » -> actions Vocea, ou None si ce n'en est pas une."""
    tokens = canon(text).split()
    if not tokens:
        return None
    sigle = _sigle(tokens)
    if sigle:
        return sigle
    i = 0
    if tokens[0] in TAPE_TRIGGERS:
        i = 1
    elif tokens[0] not in MODIFIERS:          # sans déclencheur : seulement « contrôle s », « alt F4 »…
        return None
    while i < len(tokens) and tokens[i] in FILLERS and not _just_one(tokens[i:]):
        i += 1
    mods: list[str] = []
    known = {**MODIFIERS, **MODIFIER_VARIANTS} if i == 1 or tokens[0] in TAPE_TRIGGERS else MODIFIERS
    while i < len(tokens) and (tokens[i] in known or (mods and tokens[i] in CONNECTORS and i + 1 < len(tokens))):
        if tokens[i] in CONNECTORS:              # « contrôle et alpha », « ctrl plus s » (« contrôle plus » = Ctrl++)
            i += 1
            continue
        m = known[tokens[i]]
        if m not in mods:
            mods.append(m)
        i += 1
    rest, n = _count(tokens[i:])
    while rest and rest[0] in FILLERS and " ".join(rest) not in SYMBOLS and " ".join(rest) not in LETTER_NAMES             and not _just_one(rest):
        rest = rest[1:]
    key = " ".join(rest)
    if not key:
        return None
    if mods == [] and tokens[0] in MODIFIERS:
        return None
    rep = f"*{n}" if n > 1 else ""
    if key in KEYS:
        return [{"touches": "+".join(mods + [KEYS[key]]) + rep}]
    char = (SYMBOLS.get(key) or ACCENTED.get(key) or LETTER_NAMES.get(key) or DIGITS.get(key)
            or SPELLING.get(key))
    if char is None:
        spelled = _spell(rest, upper_first=(mods == ["shift"]))
        if spelled and mods in ([], ["shift"]):
            return [{"texte": spelled * n}]
        return None
    if mods and mods != ["shift"]:            # raccourci : ctrl+c, ctrl++, alt+1…
        if len(char) != 1:
            return None
        k = char.lower()
        return [{"touches": "+".join(mods + [k]) + rep}]      # « ctrl++ » est compris par Vocea
    if mods == ["shift"]:
        char = char.upper()
    return [{"texte": char * n}]


def vosk_phrases() -> dict[str, list[dict]]:
    """Phrases simples à ajouter à la grammaire Vosk (rapide) -> actions."""
    out: dict[str, list[dict]] = {}
    # variantes qui se confondent à l'oreille avec une autre (liaison : « tape rentrée » ≈ « tape entrée ») :
    # gardées pour le texte de Whisper, mais pas dans la grammaire Vosk où elles partageraient la confiance
    vosk_skip = {"rentree", "rentrer", "entre", "retour", "end", "home", "enter", "delete", "insert", "escape",
                 "a entrer", "a entree", "a entre"}
    for trig in ("tape", "tapez", "taper", "touche"):
        for key in KEYS:
            if key in vosk_skip:
                continue
            if not key[0].isdigit() and not re.search(r"\d", key):
                out[f"{trig} {key}"] = parse_key(f"{trig} {key}")
        for sym in SYMBOLS:
            if sym == "accent circonflexe":   # Vosk l'entendait à la place de « e accent circonflexe »
                continue                       # (« ^ » : « taper chapeau »)
            out[f"{trig} {sym}"] = parse_key(f"{trig} {sym}")
            out[f"{trig} un {sym}"] = parse_key(f"{trig} un {sym}")
        # lettres simples (« taper bé ») et chiffres (« taper un ») : sans eux, Vosk n'entendait
        # que « tape » et Whisper écrivait « top bn », « top eo »… (journal du 01/12/2026)
        # majuscule : « maj » seulement (« taper maj bé »), la forme dite ; « majuscule » reste compris
        # par Whisper. Les deux à la fois faisaient passer « virgule » sous le seuil de Vosk.
        for c in "abcdefghijklmnopqrstuvwxyz":
            out[f"{trig} {c}"] = parse_key(f"{trig} {c}")
            out[f"{trig} maj {c}"] = parse_key(f"{trig} maj {c}")
        for d in ("zéro", "un", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf"):
            out[f"{trig} {d}"] = parse_key(f"{trig} {d}")
        for acc in ACCENTED:                  # « taper e accent circonflexe », « taper c cédille »
            out[f"{trig} {acc}"] = parse_key(f"{trig} {acc}")
        for word in SPELLING_ALPHABET:            # une lettre épelée : rapide par Vosk
            out[f"{trig} {word}"] = parse_key(f"{trig} {word}")
            out[f"{trig} maj {word}"] = parse_key(f"{trig} maj {word}")
    return {k: v for k, v in out.items() if v}


# ======================================================================= ouvrir un programme
OPEN_TRIGGERS = {"ouvre", "ouvrir", "ouvrez", "open", "lance", "lancer", "lancez", "demarre", "demarrer", "demarrez"}
OPEN_FILLERS = {"le", "la", "les", "l", "un", "une", "programme", "logiciel", "application", "appli",
                "dossier", "fichier", "raccourci", "document", "du", "de"}
VENDORS = {"google", "microsoft", "adobe", "mozilla", "apple"}
_SKIP = re.compile(r"uninstall|desinstall|readme|lisez|release notes|documentation|website|site web|"
                   r"\baide\b|\bhelp\b|license|licence", re.IGNORECASE)


class AppIndex:
    """Programmes du menu Démarrer (y compris applications du Store) et raccourcis du bureau."""

    def __init__(self) -> None:
        self.entries: list[dict] = []       # {"nom", "cle", "type": startapp|fichier, "cible"}
        self.updated = 0.0
        self._lock = threading.Lock()

    def refresh(self) -> None:
        entries: list[dict] = []
        try:
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            out = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command",
                 "[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
                 "Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress"],
                capture_output=True, timeout=30, creationflags=flags)
            data = json.loads(out.stdout.decode("utf-8", "replace") or "[]")
            if isinstance(data, dict):
                data = [data]
            for d in data:
                name, app_id = d.get("Name") or "", d.get("AppID") or ""
                if name and app_id and not _SKIP.search(strip_accents(name)):
                    entries.append({"nom": name, "type": "startapp", "cible": app_id})
        except Exception:
            log.exception("Liste des programmes du menu Démarrer")
        self._start_entries = entries
        self._merge()
        log.info("%d programmes, fichiers et dossiers indexés pour « ouvrir … »", len(self.entries))

    def refresh_desktop(self) -> None:
        """Relit seulement le bureau (rapide) : pour un élément ajouté depuis la dernière mise à jour."""
        self._merge()

    def _merge(self) -> None:
        # le bureau d'abord : à nom égal, votre raccourci / fichier / dossier l'emporte sur le menu Démarrer
        entries = self._desktop_entries() + list(getattr(self, "_start_entries", []))
        seen, uniq = set(), []
        for e in entries:
            e["cle"] = canon(e["nom"])
            if e["cle"] and e["cle"] not in seen:
                seen.add(e["cle"])
                uniq.append(e)
        with self._lock:
            self.entries = uniq
            self.updated = time.time()

    def _desktop_entries(self) -> list[dict]:
        """Tout ce qui est sur le bureau : raccourcis, programmes, fichiers et dossiers."""
        out = []
        for folder in self._desktops():
            try:
                items = list(folder.iterdir())
            except OSError:
                continue
            for p in items:
                name = p.name
                if name.lower() in ("desktop.ini", "thumbs.db") or name.startswith(("~$", ".")):
                    continue
                try:
                    if os.stat(p).st_file_attributes & 0x2:      # caché
                        continue
                except (OSError, AttributeError):
                    pass
                label = name if p.is_dir() else p.stem
                if not _SKIP.search(strip_accents(label)):
                    out.append({"nom": label, "type": "fichier", "cible": str(p),
                                "genre": "dossier" if p.is_dir() else (p.suffix.lower() or "fichier")})
        return out

    @staticmethod
    def _desktops() -> list[Path]:
        """Bureau de l'utilisateur (même déplacé, ex. D:\\bureau ou OneDrive) et bureau public."""
        import ctypes
        out: list[Path] = []
        for csidl in (0x0010, 0x0019):                      # CSIDL_DESKTOPDIRECTORY, CSIDL_COMMON_DESKTOPDIRECTORY
            buf = ctypes.create_unicode_buffer(1024)
            try:
                if ctypes.windll.shell32.SHGetFolderPathW(None, csidl, None, 0, buf) == 0 and buf.value:
                    out.append(Path(buf.value))
            except Exception:
                pass
        for base in (os.environ.get("USERPROFILE", ""), os.environ.get("PUBLIC", "")):
            for name in ("Desktop", "Bureau", "OneDrive\\Desktop", "OneDrive\\Bureau"):
                if base:
                    out.append(Path(base) / name)
        seen, res = set(), []
        for p in out:
            key = str(p).lower()
            if key not in seen and p.is_dir():
                seen.add(key)
                res.append(p)
        return res

    def find(self, spoken: str) -> dict | None:
        from .commands import phonetic
        q = canon(spoken)
        if not q:
            return None
        with self._lock:
            entries = list(self.entries)
        best, best_score = None, 0.0
        for e in entries:
            k = e["cle"]
            toks = [t for t in k.split() if t not in VENDORS]
            k2 = " ".join(toks)
            # initiales : « vs code » / « vsc » -> Visual Studio Code
            sigles = {"".join(t[0] for t in toks[:n]) + (" " + " ".join(toks[n:]) if toks[n:] else "")
                      for n in range(2, len(toks) + 1)} if len(toks) >= 2 else set()
            if q in (k, k2) or q in sigles:
                score = 100.0
            else:
                score = max(fuzz.ratio(q, k), fuzz.ratio(q, k2), fuzz.ratio(phonetic(q), phonetic(k2)) * 0.98,
                            # sans espaces : « keepass xa » (Whisper) -> keepassxc
                            fuzz.ratio(q.replace(" ", ""), k2.replace(" ", "")))
                # « ouvre visual » -> Visual Studio Code ; « ouvre chrome » -> Google Chrome
                if k2.startswith(q + " ") or (q in toks and len(toks) <= 2):
                    score = max(score, 92.0)
            if score > best_score or (score == best_score and best and len(k) < len(best["cle"])):
                best, best_score = e, score
        return best if best is not None and best_score >= 85 else None

    def open_window(self, entry: dict) -> int | None:
        """Fenêtre déjà ouverte de ce programme (la plus en avant), ou None."""
        from . import winapi
        me = os.getpid()
        wins = []
        for h in winapi.main_windows():
            try:
                if winapi.window_pid(h) == me:
                    continue
                wins.append({"hwnd": h, "exe": winapi.window_exe(h), "titre": winapi.window_title(h),
                             "aumid": winapi.window_aumid(h)})
            except Exception:
                continue
        return match_window(entry, wins, self._target_exe(entry))

    _lnk_cache: dict = {}

    @classmethod
    def _target_exe(cls, entry: dict) -> str:
        """Nom du .exe que lance l'entrée (« brave.exe »), si on peut le savoir."""
        cible = entry.get("cible", "")
        if entry.get("type") == "startapp":
            return Path(cible).name.lower() if cible.lower().endswith(".exe") else ""
        if cible.lower().endswith(".exe"):
            return Path(cible).name.lower()
        if cible.lower().endswith(".lnk"):
            if cible not in cls._lnk_cache:
                cls._lnk_cache[cible] = _lnk_target(cible)
            t = cls._lnk_cache[cible]
            return Path(t).name.lower() if t.lower().endswith(".exe") else ""
        return ""

    @staticmethod
    def launch(entry: dict) -> None:
        from . import winapi
        try:
            winapi.allow_foreground_any()
        except Exception:
            pass
        if entry["type"] == "startapp":
            subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{entry['cible']}"])
        else:
            os.startfile(entry["cible"])


def _lnk_target(path: str) -> str:
    """Cible d'un raccourci .lnk ("" si illisible)."""
    try:
        import comtypes
        import comtypes.client
        try:
            comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
        except OSError:
            pass
        sh = comtypes.client.CreateObject("WScript.Shell", dynamic=True)
        return str(sh.CreateShortcut(path).TargetPath or "")
    except Exception:
        log.debug("Raccourci illisible : %s", path, exc_info=True)
        return ""


_TITLE_SEP = re.compile(r"\s+[-–—|:]\s+")


def match_window(entry: dict, windows: list[dict], target_exe: str = "") -> int | None:
    """Parmi les fenêtres ouvertes (de la plus en avant à la plus en arrière), celle du programme
    de `entry`. D'abord par programme (.exe ou identifiant d'application), sinon par titre :
    « Sans titre – Bloc-notes », « … - Visual Studio Code », dossier « Documents »."""
    cle = entry.get("cle") or canon(entry.get("nom", ""))
    toks = [t for t in cle.split() if t not in VENDORS]
    cle2 = " ".join(toks) or cle
    cible = entry.get("cible", "")
    aumid = cible if entry.get("type") == "startapp" else ""
    genre = entry.get("genre", "")
    if genre == "dossier":                          # dossier : fenêtre de l'explorateur
        for w in windows:
            t = w["titre"]
            if w["exe"] == "explorer.exe" and (canon(t) == cle or t.lower().startswith(cible.lower())):
                return w["hwnd"]
        return None
    for w in windows:                               # 1) même programme
        if (target_exe and w["exe"] == target_exe) or (aumid and w.get("aumid", "").lower() == aumid.lower()):
            return w["hwnd"]
    for w in windows:                               # 2) nom du programme = nom du .exe (claude.exe)
        stem = canon(w["exe"].rsplit(".", 1)[0]) if w["exe"] else ""
        if stem and stem in (cle, cle2, cle.replace(" ", ""), cle2.replace(" ", "")):
            return w["hwnd"]
    for w in windows:                               # 3) titre : « document – Programme »
        parts = [canon(p) for p in _TITLE_SEP.split(w["titre"]) if p.strip()]
        if not parts:
            continue
        # un programme écrit son nom à la fin ; un document (fichier du bureau) au début
        if genre and genre not in (".lnk", ".exe", ".url"):
            if parts[0] in (cle, canon(Path(cible).name)):
                return w["hwnd"]
        elif parts[-1] in (cle, cle2) or (len(parts) == 1 and parts[0] in (cle, cle2)):
            return w["hwnd"]
    return None


def front_new_window(before: set[int], fg_before: int, timeout: float = 10.0,
                     win=None, sleep=time.sleep, clock=time.monotonic, force: bool = False) -> int | None:
    """Après « ouvrir … » : attend la fenêtre du programme lancé et la met au premier plan.
    Windows la laisse souvent derrière (Vocea n'est pas la fenêtre active quand il lance).
    `before` : fenêtres principales avant le lancement ; `fg_before` : fenêtre active à ce moment.
    Ne vole pas le premier plan si l'utilisateur est passé ailleurs entre-temps (sauf `force` :
    après « cliquer oui » au contrôle de compte, Windows rend la main à la fenêtre d'avant)."""
    if win is None:
        from . import winapi as win
    end = clock() + timeout
    while clock() < end:
        sleep(0.15)
        new = [h for h in win.main_windows() if h not in before]
        if not new:
            continue
        hwnd = new[0]
        fg = win.foreground_window()
        if fg == hwnd:
            return hwnd                       # il s'est mis devant tout seul
        if not force and fg not in (fg_before, 0) and fg not in new and win.window_pid(fg) != os.getpid():
            return None                       # l'utilisateur travaille ailleurs : on ne dérange pas
        sleep(0.3)                            # laisse la fenêtre finir de s'afficher
        win.activate(hwnd)
        return hwnd
    return None


# ======================================================================= cliquer sur un élément
# Whisper entend souvent « cliquets » pour « cliquez » (« Cliquets supprimés » dans Gmail)
CLICK_TRIGGERS = {"cliquer", "clique", "cliquez", "cliques", "clic", "clics", "click",
                  "cliquet", "cliquets", "cliquette", "cliquettes"}
CLICK_FILLERS = {"sur", "le", "la", "les", "l", "un", "une", "du", "de", "bouton", "menu", "lien",
                 "onglet", "case", "element", "icone"}


def parse_click(text: str) -> tuple[str, str, bool] | None:
    """« clique sur le bouton Valider » -> ("valider", "left", False) ;
    « clic droit sur Fichier » -> ("fichier", "right", False) ; « double clic sur Ouvrir » -> double.
    None si ce n'est pas « cliquer … » (ou s'il n'y a pas de nom : « clic droit » est une commande)."""
    tokens = canon(text).split()
    double = False
    if tokens[:1] == ["double"]:
        double, tokens = True, tokens[1:]
    if len(tokens) < 2 or tokens[0] not in CLICK_TRIGGERS:
        return None
    rest, button = tokens[1:], "left"
    if rest[:1] in (["droit"], ["droite"]):
        button, rest = "right", rest[1:]
    elif rest[:1] in (["gauche"],):
        rest = rest[1:]
    while rest and rest[0] in CLICK_FILLERS:
        rest = rest[1:]
    if not rest or len(rest) > 6:
        return None
    return " ".join(rest), button, double


# boutons courants des fenêtres : « cliquer non » reconnu par Vosk (rapide, grammaire fermée).
# Sans cela, Whisper écrivait « Que des canons » à chaque essai (journal du 03/12/2026).
# Liste courte exprès : chaque mot ajouté à Vosk peut en gêner d'autres (mesuré sur vos enregistrements).
# Les autres boutons restent compris par Whisper (« cliquer Imprimer »).
CLICK_BUTTONS = ("oui", "non", "ok", "annuler", "valider", "fermer", "enregistrer", "suivant", "terminer",
                 "continuer")


def vosk_click_phrases() -> list[str]:
    """« cliquer non », « clique oui »… pour la grammaire de Vosk."""
    return [f"{t} {b}" for b in CLICK_BUTTONS for t in ("cliquer", "clique")]


CHOICE_WORDS = {"un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7,
                "huit": 8, "neuf": 9, "dix": 10, "onze": 11, "douze": 12, "treize": 13, "quatorze": 14,
                "quinze": 15, "seize": 16, "premier": 1, "premiere": 1, "second": 2, "seconde": 2,
                "deuxieme": 2, "troisieme": 3, "quatrieme": 4, "cinquieme": 5}
CHOICE_FILLERS = {"numero", "num", "n", "no", "cliquer", "clique", "cliquez", "clic", "click", "le", "la",
                  "sur", "choisir", "choisis", "choix", "bouton"}
CHOICE_CANCEL = {"annuler", "annule", "annulez", "aucun", "aucune", "rien"}


def parse_choice(text: str) -> int | None:
    """Après les pastilles numérotées : « numéro deux », « 2 », « cliquer trois » -> 2, 3… ;
    « annuler » -> 0 ; None si ce n'est pas un choix."""
    tokens = [t for t in canon(text).split() if t not in CHOICE_FILLERS]
    if len(tokens) != 1:
        return None
    t = tokens[0]
    if t in CHOICE_CANCEL:
        return 0
    if t.isdigit() and 0 < int(t) < 100:
        return int(t)
    return CHOICE_WORDS.get(t)


SECURITY_ANSWERS = {"oui", "non", "ok", "okay", "annuler", "continuer", "fermer"}


def parse_security_answer(text: str) -> str | None:
    """Dans Windows Hello ou le contrôle de compte seulement (peu de boutons) : tolère une voix
    fatiguée. « Que dit que oui ? » (Whisper pour « cliquez oui ») -> « oui ». Il faut une phrase
    courte qui finit par le nom du bouton et commence comme « clique » (« que », « qui », « clic »…)."""
    tokens = canon(text).split()
    if not 2 <= len(tokens) <= 5 or tokens[-1] not in SECURITY_ANSWERS:
        return None
    first = tokens[0]
    if first in CLICK_TRIGGERS or fuzz.ratio(first, "clique") >= 60 or first in ("que", "qui", "ke", "kli"):
        return "ok" if tokens[-1] == "okay" else tokens[-1]
    return None


# ======================================================================= dossiers de Windows
# « ouvrir ordinateur », « ouvrir documents »… : l'explorateur de fichiers sur un dossier de Windows,
# même sans raccourci sur le bureau. « shell: » suit les dossiers déplacés (OneDrive, autre disque).
THIS_PC = "shell:MyComputerFolder"
KNOWN_FOLDERS = {
    "ordinateur": THIS_PC, "ce pc": THIS_PC, "poste de travail": THIS_PC, "explorateur de fichiers": THIS_PC,
    "documents": "shell:Personal", "images": "shell:My Pictures", "videos": "shell:My Video",
    "musique": "shell:My Music", "musiques": "shell:My Music", "telechargements": "shell:Downloads",
}
_FOLDER_FILLERS = {"mes", "mon", "ma", "le", "la", "les", "dossier", "dossiers"}
_THIS_PC_KEY = r"Software\Microsoft\Windows\CurrentVersion\Explorer\CLSID\{20D04FE0-3AEA-1069-A2D8-08002B30309D}"


def this_pc_name() -> str:
    """Nom affiché de « Ce PC » (on peut le renommer dans l'explorateur), ou « »."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _THIS_PC_KEY) as k:
            return str(winreg.QueryValueEx(k, "")[0] or "")
    except OSError:
        return ""


def known_folder(spoken: str) -> str | None:
    """« ordinateur », « mes documents », « le dossier images »… -> chemin pour l'explorateur, ou None."""
    tokens = canon(spoken).split()
    while tokens and tokens[0] in _FOLDER_FILLERS:
        tokens = tokens[1:]
    name = " ".join(tokens)
    if not name:
        return None
    if name in KNOWN_FOLDERS:
        return KNOWN_FOLDERS[name]
    pc = canon(this_pc_name())
    if pc and name == pc:
        return THIS_PC
    return None


def open_folder(path: str) -> None:
    """Ouvre l'explorateur de fichiers sur un dossier, puis met sa fenêtre au premier plan."""
    from . import winapi
    target = os.path.expandvars(str(path).strip().strip('"'))
    before, fg_before = set(winapi.main_windows()), winapi.foreground_window()
    subprocess.Popen(["explorer.exe", target])

    def au_premier_plan():
        try:
            front_new_window(before, fg_before)
        except Exception:
            log.exception("Premier plan de l'explorateur")
    threading.Thread(target=au_premier_plan, name="premier-plan", daemon=True).start()


def parse_open(text: str) -> str | None:
    """« ouvre le programme Brave » -> « brave » ; None si ce n'est pas une commande « ouvrir »."""
    tokens = canon(text).split()
    if len(tokens) < 2 or tokens[0] not in OPEN_TRIGGERS:
        return None
    rest = tokens[1:]
    while rest and rest[0] in OPEN_FILLERS:
        rest = rest[1:]
    return " ".join(rest) or None


OPEN_COLLES = ("ouvrir", "ouvrez", "ouvre", "open")


def parse_open_colle(text: str) -> str | None:
    """« OpenCLUD » (Whisper a collé les deux mots) -> « clud » ; seulement pour proposer des
    choix, jamais pour ouvrir directement (« ouvrier », « opera » ne sont pas des commandes)."""
    tokens = canon(text).split()
    if not tokens:
        return None
    for t in OPEN_COLLES:
        if tokens[0].startswith(t) and len(tokens[0]) - len(t) >= 3:
            return " ".join([tokens[0][len(t):]] + tokens[1:])
    return None
