"""Import des exports Dragon NaturallySpeaking / Dragon Professional.

- Vocabulaire : fichier .txt exporté depuis l'éditeur de vocabulaire
  (un mot par ligne, « écrit\\dit » pour les mots avec forme orale).
- Commandes : fichier .xml exporté depuis le navigateur de commandes
  (MyCommands). Sont convertis : texte/autotexte, SendKeys et apparentés,
  Wait, ButtonClick, SetMousePosition (absolu / relatif), AppBringUp,
  ShellExecute, HeardWord. Le reste est listé dans un rapport.

Utilisation en ligne de commande :
    python -m vocea.dragon_import vocabulaire fichier.txt
    python -m vocea.dragon_import commandes fichier.xml
"""
from __future__ import annotations

import re
import sys
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

import yaml

from .config import CONFIG_DIR

VOCAB_OUT = CONFIG_DIR / "vocabulaire_dragon.yaml"
COMMANDS_OUT = CONFIG_DIR / "commandes_dragon.yaml"
REPORT_OUT = CONFIG_DIR / "import_dragon_rapport.txt"


def read_text_any(path: Path) -> str:
    raw = Path(path).read_bytes()
    if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        return raw.decode("utf-16")
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw[3:].decode("utf-8")
    if len(raw) > 1 and raw[1:2] == b"\x00":
        return raw.decode("utf-16-le")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252")


def _dump(path: Path, header: str, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    body = yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=200)
    path.write_text(header + body, encoding="utf-8")


# =========================================================================
# Vocabulaire
# =========================================================================
def parse_vocabulary(text: str) -> tuple[list[str], dict[str, str]]:
    words: list[str] = []
    repl: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip().strip("\ufeff")
        if not line or line.startswith(("#", ";", "@")):   # @Version=… : en-tête de l'export Dragon
            continue
        if line.startswith("\\"):      # entrées spéciales de Dragon (\virgule…)
            continue
        if "\\" in line:
            written, spoken = line.split("\\", 1)
            written, spoken = written.strip(), spoken.strip().strip("\\")
            if written and spoken and written.lower() != spoken.lower():
                repl[spoken] = written
                words.append(written)
                continue
            line = written or spoken
        if line:
            words.append(line)
    return list(dict.fromkeys(words)), repl


def import_vocabulary(path) -> str:
    head = Path(path).read_bytes()[:16]
    if head.startswith(b"DFILE") or Path(path).suffix.lower() in (".top", ".voc", ".dvc"):
        raise ValueError(
            "Ce fichier est le vocabulaire complet de Dragon (format binaire propriétaire, .Top), "
            "pas un export de vos mots. Dans Dragon : menu Vocabulaire → « Exporter… » "
            "(liste des mots personnalisés), qui produit un fichier .txt.")
    words, repl = parse_vocabulary(read_text_any(Path(path)))
    header = (f"# Importé depuis Dragon le {datetime.now():%d/%m/%Y %H:%M} ({Path(path).name}).\n"
              "# Ce fichier est régénéré à chaque import : faites vos modifications dans vocabulaire.yaml.\n")
    _dump(VOCAB_OUT, header, {"mots": words, "remplacements": repl})
    return f"{len(words)} mots et {len(repl)} formes orales importés dans {VOCAB_OUT.name}."


# =========================================================================
# Commandes
# =========================================================================
DRAGON_KEYS = {
    "enter": "enter", "tab": "tab", "esc": "esc", "escape": "esc", "space": "space", "spacebar": "space",
    "backspace": "backspace", "bksp": "backspace", "bs": "backspace", "del": "delete", "delete": "delete",
    "ins": "insert", "insert": "insert", "home": "home", "end": "end", "pgup": "pageup", "pageup": "pageup",
    "pgdn": "pagedown", "pagedown": "pagedown", "left": "left", "right": "right", "up": "up", "down": "down",
    "ctrl": "ctrl", "alt": "alt", "shift": "shift", "win": "win", "apps": "apps", "capslock": "capslock",
    "printscreen": "printscreen", "prtsc": "printscreen", "pause": "pause",
    "numkey+": "plus", "numkey-": "moins",
    # noms français utilisés par Dragon en français
    "maj": "shift", "majuscule": "shift", "contrôle": "ctrl", "controle": "ctrl",
    "echap": "esc", "échap": "esc", "entrée": "enter", "entree": "enter", "espace": "space",
    "retarr": "backspace", "retour": "backspace", "suppr": "delete", "inser": "insert",
    "origine": "home", "début": "home", "debut": "home", "fin": "end",
    "pgpréc": "pageup", "pgprec": "pageup", "pgsuiv": "pagedown",
    "haut": "up", "bas": "down", "gauche": "left", "droite": "right",
    "verrmaj": "capslock", "impr": "printscreen", "applications": "apps",
}
for _i in range(1, 25):
    DRAGON_KEYS[f"f{_i}"] = f"f{_i}"


def parse_sendkeys(s: str) -> list[dict]:
    """Syntaxe Dragon : texte et {Ctrl+s}, {Enter 3}, {{} pour une accolade."""
    steps: list[dict] = []
    text = ""
    i = 0
    while i < len(s):
        c = s[i]
        if c == "{":
            j = s.find("}", i + 2 if s[i + 1:i + 2] in "{}" else i + 1)
            if j == -1:
                text += s[i:]
                break
            inner = s[i + 1:j]
            i = j + 1
            if inner in ("{", "}"):
                text += inner
                continue
            repeat = 1
            m = re.match(r"^(.*?)\s+(\d+)$", inner)
            if m:
                inner, repeat = m.group(1), int(m.group(2))
            parts = [p for p in re.split(r"[+_]", inner) if p] if inner not in ("+", "_") else [inner]
            keys = []
            for p in parts:
                low = p.lower()
                if low in DRAGON_KEYS:
                    keys.append(DRAGON_KEYS[low])
                elif len(p) == 1:
                    keys.append(p.lower())
                else:
                    raise ValueError(f"touche Dragon inconnue {{{inner}}}")
            if text:
                steps.append({"texte": text})
                text = ""
            combo = "+".join(keys) + (f"*{repeat}" if repeat > 1 else "")
            steps.append({"touches": combo})
        else:
            text += c
            i += 1
    if text:
        steps.append({"texte": text})
    return steps


def _vb_strings(args: str) -> list[str]:
    """Extrait les chaînes "..." d'une liste d'arguments VB (avec "" échappé)."""
    if re.search(r'"\s*&|&\s*"|chr\$?\(', args, re.IGNORECASE):
        raise ValueError("concaténation de chaînes non prise en charge")
    return [m.replace('""', '"') for m in re.findall(r'"((?:[^"]|"")*)"', args)]


def _vb_numbers(args: str) -> list[int]:
    return [int(x) for x in re.findall(r"-?\d+", args)]


def parse_script(script: str) -> list[dict]:
    steps: list[dict] = []
    for raw in script.splitlines():
        line = raw.strip()
        if not line or line.startswith("'") or re.match(r"(?i)^rem\b", line):
            continue
        if re.match(r"(?i)^(sub\s+main|end\s+sub|option\s+explicit)\b", line):
            continue
        m = re.match(r"(?i)^(\w+)\s*(.*)$", line)
        if not m:
            raise ValueError(f"ligne non comprise : {line}")
        cmd, args = m.group(1).lower(), m.group(2).strip()
        if args.startswith("(") and args.endswith(")"):
            args = args[1:-1]
        if cmd in ("sendkeys", "senddragonkeys", "sendsystemkeys", "sendkeysex"):
            for s in _vb_strings(args):
                steps += parse_sendkeys(s)
        elif cmd == "wait":
            n = _vb_numbers(args)
            steps.append({"attendre": n[0] if n else 100})
        elif cmd == "buttonclick":
            n = _vb_numbers(args) or [1, 1]
            button = n[0] if n else 1
            count = n[1] if len(n) > 1 else 1
            kind = {1: "clic", 2: "clic_droit", 4: "clic_milieu", 3: "clic_milieu"}.get(button, "clic")
            if kind == "clic" and count == 2:
                kind = "double_clic"
            elif kind == "clic" and count == 3:
                kind = "triple_clic"
            steps.append({"souris": kind})
        elif cmd == "setmouseposition":
            n = _vb_numbers(args)
            if len(n) < 3:
                raise ValueError(f"SetMousePosition incomplet : {line}")
            mode, x, y = n[0], n[1], n[2]
            if mode == 0:
                steps.append({"deplacer": [x, y]})
            elif mode == 2:
                steps.append({"deplacer_relatif": [x, y]})
            else:
                raise ValueError("SetMousePosition relatif à la fenêtre non pris en charge")
        elif cmd in ("appbringup", "shellexecute"):
            s = _vb_strings(args)
            if not s:
                raise ValueError(f"{cmd} sans chemin")
            steps.append({"lancer": s[-1] if cmd == "appbringup" and len(s) > 1 else s[0]})
        elif cmd == "heardword":
            steps.append({"commande": " ".join(_vb_strings(args))})
        else:
            raise ValueError(f"instruction « {m.group(1)} » non prise en charge")
    if not steps:
        raise ValueError("script vide")
    return steps


def rtf_to_text(rtf: str) -> str:
    if not rtf.lstrip().startswith("{\\rtf"):
        return rtf
    # supprime les groupes de destination ignorables et tables
    out = re.sub(r"\{\\\*[^{}]*(\{[^{}]*\}[^{}]*)*\}", "", rtf)
    out = re.sub(r"\{\\(fonttbl|colortbl|stylesheet|info)[^{}]*(\{[^{}]*\}[^{}]*)*\}", "", out)
    out = re.sub(r"\\'([0-9a-fA-F]{2})", lambda m: bytes([int(m.group(1), 16)]).decode("cp1252"), out)
    out = re.sub(r"\\u(-?\d+)\??", lambda m: chr(int(m.group(1)) % 65536), out)
    out = re.sub(r"\\(par|line)\b ?", "\n", out)
    out = re.sub(r"\\tab\b ?", "\t", out)
    out = re.sub(r"\\([{}\\])", r"\1", out)
    out = re.sub(r"\\[a-zA-Z]+-?\d* ?", "", out)
    out = out.replace("{", "").replace("}", "")
    return out.strip("\r\n")


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def parse_commands_xml(text: str) -> tuple[dict, dict, list[str]]:
    # retire la DTD externe (évite toute tentative de résolution)
    text = re.sub(r"<!DOCTYPE[^>]*>", "", text, count=1)
    text = re.sub(r"^<\?xml[^>]*\?>", "", text.lstrip())
    root = ET.fromstring(text)
    parent = {c: p for p in root.iter() for c in p}
    glob: dict[str, object] = {}
    apps: dict[str, dict[str, object]] = {}
    rejected: list[str] = []

    for el in root.iter():
        if _local(el.tag) != "command":
            continue
        name = (el.get("name") or "").strip()
        if not name:
            continue
        scope = None
        p = parent.get(el)
        while p is not None:
            if _local(p.tag) == "commands":
                if (p.get("type") or "").lower() == "application":
                    scope = (p.get("application") or p.get("module") or "").strip().lower()
                break
            p = parent.get(p)
        if el.get("enabled", "true").lower() == "false":
            rejected.append(f"{name} : désactivée dans Dragon")
            continue
        if re.search(r"[<\[]", name):
            rejected.append(f"{name} : contient une liste ou une partie facultative (pas encore pris en charge)")
            continue
        contents = None
        for c in el:
            if _local(c.tag) in ("contents", "content"):
                contents = c
                break
        if contents is None:
            rejected.append(f"{name} : contenu introuvable")
            continue
        ctype = (contents.get("type") or "").upper()
        body = (contents.text or "").strip("\r\n")
        try:
            if "TEXT" in ctype or ctype in ("AUTOTEXT", "STEXT"):
                action = {"texte": rtf_to_text(body)}
            elif "SCRIPT" in ctype or "STEP" in ctype:
                steps = parse_script(body)
                action = steps[0] if len(steps) == 1 else steps
            else:
                raise ValueError(f"type « {ctype or '?'} » (macro enregistrée ?) non pris en charge")
        except ValueError as ex:
            rejected.append(f"{name}{' [' + scope + ']' if scope else ''} : {ex}")
            continue
        if scope:
            exe = scope if scope.endswith(".exe") else scope + ".exe"
            apps.setdefault(exe, {})[name] = action
        else:
            glob[name] = action
    return glob, apps, rejected


# -------------------------------------------------------------------------
# Format binaire .dat (« LHSP », sérialisation MFC) du navigateur de commandes
# -------------------------------------------------------------------------
MAGIC = b"\xFD\x02\xF8\xFF"
T_TEXT, T_MOUSE, T_STEPS, T_SCRIPT, T_SCRIPT2, T_KEYS = 1, 2, 3, 4, 16, 17
_VK_TO_NAME = {0x0D: "enter", 0x09: "tab", 0x1B: "esc", 0x20: "space", 0x08: "backspace", 0x2E: "delete",
               0x2D: "insert", 0x24: "home", 0x23: "end", 0x21: "pageup", 0x22: "pagedown", 0x25: "left",
               0x26: "up", 0x27: "right", 0x28: "down", 0x5D: "apps", 0x14: "capslock", 0x2C: "printscreen",
               0x13: "pause", 0x10: "shift", 0x11: "ctrl", 0x12: "alt", 0x5B: "win",
               0xAF: "volumeup", 0xAE: "volumedown", 0xAD: "mute", 0xB3: "playpause", 0xB0: "next", 0xB1: "prev"}
_MOD_BITS = ((2, "ctrl"), (4, "alt"), (1, "shift"), (8, "win"))


def _vk_name(vk: int) -> str:
    if 0x41 <= vk <= 0x5A or 0x30 <= vk <= 0x39:
        return chr(vk).lower()
    if 0x70 <= vk <= 0x87:
        return f"f{vk - 0x6F}"
    return _VK_TO_NAME.get(vk, f"vk{vk:#04x}")


def _combo(vk: int, mods: int) -> str:
    return "+".join([n for bit, n in _MOD_BITS if mods & bit] + [_vk_name(vk)])


class _Bin:
    def __init__(self, data: bytes) -> None:
        self.d = data
        self.p = 0

    def u8(self) -> int:
        v = self.d[self.p]
        self.p += 1
        return v

    def u16(self) -> int:
        v = int.from_bytes(self.d[self.p:self.p + 2], "little")
        self.p += 2
        return v

    def u32(self) -> int:
        if self.p + 4 > len(self.d):
            raise ValueError("fin de fichier")
        v = int.from_bytes(self.d[self.p:self.p + 4], "little")
        self.p += 4
        return v

    def cstr(self) -> str:
        n = self.u8()
        if n == 0xFF:
            n = self.u16()
            if n == 0xFFFF:
                n = self.u32()
        if self.p + n > len(self.d):
            raise ValueError("chaîne hors du fichier")
        s = self.d[self.p:self.p + n].decode("cp1252", "replace")
        self.p += n
        return s

    def header(self) -> dict:
        name = self.cstr()
        nlists = self.u32()
        if nlists > 20:
            raise ValueError("en-tête invalide")
        lists = [self.cstr() for _ in range(nlists)]
        desc, group = self.cstr(), self.cstr()
        flag = self.u8()
        if flag > 1 or self.d[self.p:self.p + 4] != MAGIC:
            raise ValueError("en-tête invalide")
        self.p += 4 + 8
        app = (self.cstr(), self.cstr(), self.cstr()) if flag else None
        self.u32()
        typ = self.u32()
        self.p += 6
        return {"name": name, "lists": lists, "desc": desc, "group": group, "app": app, "type": typ}


def _is_header(data: bytes, pos: int) -> bool:
    r = _Bin(data)
    r.p = pos
    try:
        h = r.header()
    except Exception:
        return False
    return bool(h["name"]) and all(ord(c) >= 32 for c in h["name"])


def _next_header(data: bytes, pos: int) -> int | None:
    i = data.find(MAGIC, pos)
    while i != -1:
        # remonte jusqu'à 400 octets pour trouver le début de l'enregistrement
        for start in range(max(pos, i - 400), i):
            if _is_header(data, start):
                r = _Bin(data)
                r.p = start
                r.header()
                if r.p > i:
                    return start
        i = data.find(MAGIC, i + 1)
    return None


def _steps_content(r: _Bin) -> list[dict]:
    steps: list[dict] = []
    for _ in range(r.u32()):
        k = r.u8()
        if k == 1:
            vk, mods = r.u8(), r.u8()
            combo = _combo(vk, mods)
            if steps and "touches" in steps[-1] and isinstance(steps[-1]["touches"], str):
                steps[-1]["touches"] += " " + combo
            else:
                steps.append({"touches": combo})
        elif k == 3:
            steps.append({"attendre": r.u32()})
        elif k == 11:
            steps.append({"texte": r.cstr()})
        elif k == 6:
            r.u8()
            prog, args = r.cstr(), r.cstr()
            r.cstr()
            r.u32()
            if args:
                raise ValueError("lancement de programme avec arguments non pris en charge")
            steps.append({"lancer": prog})
        else:
            raise ValueError(f"étape pas-à-pas de type {k} non prise en charge")
    return steps


_MOUSE_MSG = {0x201: ("left", True), 0x202: ("left", False), 0x203: ("left", True),
              0x204: ("right", True), 0x205: ("right", False), 0x206: ("right", True),
              0x207: ("middle", True), 0x208: ("middle", False), 0x209: ("middle", True)}


def _mouse_macro(r: _Bin) -> dict:
    """Macro souris/clavier enregistrée par Dragon -> macro Vocea.

    Chaque événement souris est en coordonnées client de la fenêtre dont l'index
    est donné par son dernier champ ; on garde l'identité de ces fenêtres pour
    les retrouver au moment de rejouer."""
    windows = []
    for _ in range(r.u32()):
        exe, _desc, _company, title, _title2, cls = (r.cstr() for _ in range(6))
        windows.append({"exe": exe, "titre": title, "classe": cls})
    events = []
    t0 = None
    for _ in range(r.u32()):
        kind = r.u8()
        if kind == 2:
            t, msg, x, y, win = r.u32(), r.u32(), r.u32(), r.u32(), r.u32()
            x = x - (1 << 32) if x >= 1 << 31 else x
            y = y - (1 << 32) if y >= 1 << 31 else y
            if win >= len(windows):
                raise ValueError("macro souris : fenêtre de référence absente")
            t0 = t if t0 is None else t0
            ev = {"t": round((t - t0) / 1000, 3), "x": x, "y": y, "fen": win}
            if msg == 0x200:
                ev["type"] = "move"
            elif msg in _MOUSE_MSG:
                btn, pressed = _MOUSE_MSG[msg]
                ev.update(type="click", button=btn, pressed=pressed)
            else:
                raise ValueError(f"macro souris : événement {msg:#x} non pris en charge (molette ?)")
            events.append(ev)
        elif kind == 1:
            t, vk, flags = r.u32(), r.u16(), r.u16()
            t0 = t if t0 is None else t0
            events.append({"t": round((t - t0) / 1000, 3), "type": "key", "vk": vk,
                           "pressed": not (flags & 0x8000)})
        else:
            raise ValueError(f"macro souris : événement de type {kind} inconnu")
    if not events:
        raise ValueError("macro vide")
    used = sorted({e["fen"] for e in events if "fen" in e})
    # ne garde que les fenêtres utiles, et renumérote
    remap = {old: new for new, old in enumerate(used)}
    for e in events:
        if "fen" in e:
            e["fen"] = remap[e["fen"]]
    return {"source": "Dragon", "coordonnees": "physiques",
            "fenetres": [windows[i] for i in used], "evenements": events}


def _slug(s: str) -> str:
    from .config import strip_accents
    return re.sub(r"[^a-z0-9]+", "_", strip_accents(s).lower()).strip("_")[:50] or "macro"


def parse_commands_dat(data: bytes, macros_out: dict | None = None) -> tuple[dict, dict, list[str]]:
    """`macros_out` reçoit {chemin relatif : contenu} des macros souris converties."""
    if macros_out is None:
        macros_out = {}
    if not data.startswith(b"LHSP"):
        raise ValueError("ce n'est pas un export binaire Dragon (LHSP)")
    count = int.from_bytes(data[17:21], "little")
    r = _Bin(data)
    r.p = 21
    glob: dict[str, object] = {}
    apps: dict[str, dict[str, object]] = {}
    rejected: list[str] = []

    for _ in range(count):
        if not _is_header(data, r.p):
            nxt = _next_header(data, r.p)
            if nxt is None:
                break
            r.p = nxt
        h = r.header()
        name, typ = h["name"].strip(), h["type"]
        where = f" [{h['app'][0]}]" if h["app"] else ""
        action = None
        reason = None
        try:
            if typ == T_TEXT:
                rtf, plain = r.cstr(), r.cstr()
                action = {"texte": plain if plain else rtf_to_text(rtf)}
            elif typ in (T_SCRIPT, T_SCRIPT2):
                steps = parse_script(r.cstr())
                action = steps[0] if len(steps) == 1 else steps
            elif typ == T_KEYS:
                steps = parse_sendkeys(r.cstr())
                action = steps[0] if len(steps) == 1 else steps
            elif typ == T_STEPS:
                steps = _steps_content(r)
                action = steps[0] if len(steps) == 1 else steps
            elif typ == T_MOUSE:
                macro = _mouse_macro(r)
                rel = "dragon/" + _slug(name + (f"_{h['app'][0]}" if h["app"] else "")) + ".json"
                macros_out[rel] = macro
                action = {"macro": rel}
            else:
                reason = f"type de commande {typ} inconnu"
        except ValueError as ex:
            reason = str(ex)
        # on se cale toujours sur le début de l'enregistrement suivant
        if not _is_header(data, r.p):
            nxt = _next_header(data, r.p)
            r.p = nxt if nxt is not None else len(data)

        if h["lists"] or re.search(r"[<\[]", name):
            reason = "contient une liste <…> (pas encore pris en charge)"
        if h["group"].lower() == "exemples" and reason is None:
            reason = f"commande d'exemple fournie par Dragon (groupe « {h['group']} »)"
        if reason:
            rejected.append(f"{name}{where} : {reason}")
            continue
        if h["app"]:
            exe = h["app"][0].lower()
            exe = exe if exe.endswith(".exe") else exe + ".exe"
            apps.setdefault(exe, {})[name] = action
        else:
            glob[name] = action
    return glob, apps, rejected


# -------------------------------------------------------------------------
# Données sensibles : on ne les recopie pas en clair sans le demander
# -------------------------------------------------------------------------
_SENSITIVE_NAME = re.compile(
    r"carte (bleue|bancaire|de crédit)|mot de passe|password|passwd|sécurité sociale|securite sociale"
    r"|\biban\b|\brib\b|\bcode pin\b|\bcvv\b|cryptogramme|num[ée]ro de compte|compte bancaire",
    re.IGNORECASE)


def _luhn(digits: str) -> bool:
    total, alt = 0, False
    for c in reversed(digits):
        d = int(c)
        if alt:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
        alt = not alt
    return total % 10 == 0


def _texts(action) -> list[str]:
    from .actions import normalize_steps
    try:
        return [str(v) for k, v in normalize_steps(action) if k in ("texte", "text")]
    except ValueError:
        return []


def is_sensitive(name: str, action) -> bool:
    if _SENSITIVE_NAME.search(name):
        return True
    for t in _texts(action):
        s = t.strip()
        digits = re.sub(r"[\s-]", "", s)
        if digits.isdigit() and 13 <= len(digits) <= 19 and _luhn(digits):
            return True                                   # numéro de carte
        if (" " not in s and 8 <= len(s) <= 64 and re.search(r"[a-zA-Z]", s) and re.search(r"\d", s)
                and re.search(r"[^\w.]", s) and "://" not in s and not re.fullmatch(r"[\w.+-]+@[\w-]+\.[\w.]+", s)):
            return True                                   # ressemble à un mot de passe
    return False


def _filter_sensitive(glob: dict, apps: dict, rejected: list[str], include: bool) -> int:
    n = 0
    for scope, cmds in [(None, glob)] + list(apps.items()):
        for name in list(cmds):
            if is_sensitive(name, cmds[name]):
                n += 1
                if not include:
                    del cmds[name]
                    rejected.append(f"{name}{' [' + scope + ']' if scope else ''} : contenu sensible "
                                    "(mot de passe, carte, n° de sécurité sociale…) non recopié")
    return n


def import_commands(path, include_sensitive: bool = False) -> str:
    raw = Path(path).read_bytes()
    if raw.startswith(b"LHSP"):
        macros: dict = {}
        glob, apps, rejected = parse_commands_dat(raw, macros)
        import json
        from .config import MACROS_DIR
        out_dir = MACROS_DIR / "dragon"
        out_dir.mkdir(parents=True, exist_ok=True)
        for old in out_dir.glob("*.json"):   # régénéré à chaque import
            old.unlink()
        for rel, macro in macros.items():
            (MACROS_DIR / rel).write_text(json.dumps(macro, ensure_ascii=False, indent=1), encoding="utf-8")
    else:
        glob, apps, rejected = parse_commands_xml(read_text_any(Path(path)))
    n_sensitive = _filter_sensitive(glob, apps, rejected, include_sensitive)
    header = (f"# Importé depuis Dragon le {datetime.now():%d/%m/%Y %H:%M} ({Path(path).name}).\n"
              "# Ce fichier est régénéré à chaque import : faites vos modifications dans commandes.yaml\n"
              "# (une commande de même nom dans commandes.yaml est prioritaire).\n")
    data: dict = {"commandes": glob}
    if apps:
        data["applications"] = apps
    _dump(COMMANDS_OUT, header, data)
    n_apps = sum(len(v) for v in apps.values())
    report = [f"Import du {datetime.now():%d/%m/%Y %H:%M} depuis {path}",
              f"Commandes importées : {len(glob)} globales, {n_apps} propres à une application",
              f"Commandes non importées : {len(rejected)}", ""] + rejected
    REPORT_OUT.write_text("\n".join(report), encoding="utf-8")
    msg = f"{len(glob) + n_apps} commandes importées dans {COMMANDS_OUT.name}."
    if rejected:
        msg += f"\n{len(rejected)} non importées : détail dans {REPORT_OUT.name}."
    if n_sensitive and not include_sensitive:
        msg += (f"\n{n_sensitive} contiennent des données sensibles et n'ont pas été recopiées en clair "
                "(voir le rapport ; ajoutez-les vous-même dans commandes.yaml si vous le souhaitez).")
    return msg


def main(argv: list[str]) -> int:
    include = "--inclure-sensibles" in argv
    argv = [a for a in argv if a != "--inclure-sensibles"]
    if len(argv) != 2 or argv[0] not in ("vocabulaire", "commandes"):
        print(__doc__)
        return 2
    if argv[0] == "vocabulaire":
        print(import_vocabulary(argv[1]))
    else:
        print(import_commands(argv[1], include_sensitive=include))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
