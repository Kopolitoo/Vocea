"""Nombres dictés en toutes lettres -> chiffres (« vingt-deux » -> 22, « deux cents » -> 200,
« troisième » -> 3e, « cinquante pour cent » -> 50 %).

Prudences : « un » / « une » seuls restent des articles ; « neuf » seul (= nouveau) n'est converti
que devant un nom au pluriel (« neuf ans ») ; « tous les deux » en fin de phrase reste en lettres.
"""
from __future__ import annotations

import re

UNITS = {"zéro": 0, "un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6,
         "sept": 7, "huit": 8, "neuf": 9}
TEENS = {"dix": 10, "onze": 11, "douze": 12, "treize": 13, "quatorze": 14, "quinze": 15, "seize": 16}
TENS = {"vingt": 20, "vingts": 20, "trente": 30, "quarante": 40, "cinquante": 50, "soixante": 60}
HUNDRED = {"cent", "cents"}
BIG = {"mille": 1000, "million": 10**6, "millions": 10**6, "milliard": 10**9, "milliards": 10**9}
ALL = {**UNITS, **TEENS, **TENS, **{w: 100 for w in HUNDRED}, **BIG}

# ordinaux : « deuxième » -> stem « deux »
_ORD_STEMS = {"un": "unième", "deux": "deuxième", "trois": "troisième", "quatre": "quatrième",
              "cinq": "cinquième", "six": "sixième", "sept": "septième", "huit": "huitième",
              "neuf": "neuvième", "dix": "dixième", "onze": "onzième", "douze": "douzième",
              "treize": "treizième", "quatorze": "quatorzième", "quinze": "quinzième", "seize": "seizième",
              "vingt": "vingtième", "trente": "trentième", "quarante": "quarantième",
              "cinquante": "cinquantième", "soixante": "soixantième", "cent": "centième",
              "mille": "millième", "million": "millionième", "milliard": "milliardième"}
ORDINALS = {v: k for k, v in _ORD_STEMS.items()}
ORDINALS.update({v + "s": k for v, k in list(ORDINALS.items())})

_WORD = "|".join(sorted(map(re.escape, list(ALL) + list(ORDINALS)), key=len, reverse=True))
_RUN = re.compile(rf"(?<![\w-])(?:{_WORD})(?:[\s-]+(?:{_WORD})|[\s-]+et[\s-]+(?:une?|onze|unième))*(?![\w-])",
                  re.IGNORECASE)
_PCT = re.compile(r"(\d)\s*(?:pour\s*cent|pourcents?)(?!\w)", re.IGNORECASE)
_KEEP_AFTER = re.compile(r"^\s*(?:[.,;:!?…)]|$)")
_TOUS_LES = re.compile(r"(?:tous|toutes|nous|vous|à|les)\s+$", re.IGNORECASE)


def _parse(tokens: list[str]) -> list[tuple[int, int, bool]]:
    """tokens (sans « et ») -> liste de (valeur, nb de mots, ordinal) ;
    « deux trois » donne deux nombres, « quatre-vingt-dix-sept » un seul."""
    out: list[tuple[int, int, bool]] = []
    st = {"total": 0, "cur": 0, "n": 0, "on": False}

    def flush(ordinal: bool = False) -> None:
        if st["on"]:
            out.append((st["total"] + st["cur"], st["n"], ordinal))
        st.update(total=0, cur=0, n=0, on=False)

    i = 0
    while i < len(tokens):
        raw = tokens[i].lower()
        ordinal = raw in ORDINALS
        w = ORDINALS.get(raw, raw)
        on, cur, total = st["on"], st["cur"], st["total"]
        if w == "zéro":
            flush()
            st.update(on=True, n=1)
            flush(ordinal)
            i += 1
            continue
        if w in UNITS:
            if on and cur % 10 != 0:
                flush(); continue
            st["cur"] += UNITS[w]
        elif w in TEENS:
            if on and cur % 100 not in (0, 60, 80):
                flush(); continue
            st["cur"] += TEENS[w]
        elif w in TENS:
            if on and w.startswith("vingt") and cur % 100 == 4:        # quatre-vingt(s)
                st["cur"] += 76
            elif on and cur % 100 != 0:
                flush(); continue
            else:
                st["cur"] += TENS[w]
        elif w in HUNDRED:
            if on and cur >= 10:
                flush(); continue
            st["cur"] = (cur or 1) * 100
        else:                                                            # mille, million, milliard
            big = BIG[w]
            if on and total % (big * 1000) != 0:
                flush(); continue
            st["total"] = total + (cur or 1) * big
            st["cur"] = 0
        st["n"] += 1
        st["on"] = True
        if ordinal:
            flush(True)
        i += 1
    flush()
    return out


def _fmt(value: int, ordinal: bool) -> str:
    s = str(value)
    if len(s) > 4:                       # 12 500 (espace des milliers)
        groups = []
        while s:
            groups.insert(0, s[-3:]); s = s[:-3]
        s = " ".join(groups)
    return s + ("e" if ordinal else "")


_DEC = re.compile(r"(?<![\d,.])(\d+),(\d+)(?![\d,])")
_EUROS_CENTS = re.compile(r"(?<![\d,.])(\d+) ?(euros?|€) (\d{1,2})(?=\s*(?:[.,;:!?…]|$))", re.IGNORECASE)


def spoken_decimal(text: str) -> str:
    """« vingt-sept virgule huit » -> « 27,8 » (avant que « virgule » ne devienne une ponctuation)."""
    num = rf"(?:{_RUN.pattern}|\d+)"
    rx = re.compile(rf"(?<![\w-])({num})\s+virgule\s+({num})(?![\w-])", re.IGNORECASE)

    def side(s: str) -> str:
        return "1" if s.lower() in ("un", "une") else to_digits(s).replace(" ", "")

    return rx.sub(lambda m: f"{side(m.group(1))},{side(m.group(2))}", text)


def decimals(text: str, sep: str = ".") -> str:
    """« 27,8 » -> « 27.8 » (sep = ".") ; « 2600 euros 80 » -> « 2600.80 euros »."""
    def euros(m: re.Match) -> str:
        return f"{m.group(1)}{sep}{int(m.group(3)):02d} {m.group(2)}"
    text = _EUROS_CENTS.sub(euros, text)
    if sep != ",":
        text = _DEC.sub(lambda m: f"{m.group(1)}{sep}{m.group(2)}", text)
    return text


def to_digits(text: str) -> str:
    def repl(m: re.Match) -> str:
        words = [t for t in re.split(r"[\s-]+", m.group(0)) if t and t.lower() != "et"]
        parts = _parse(words)
        if len(parts) > 1 and re.search(r"[\s-]et[\s-]", m.group(0), re.IGNORECASE):
            # « deux et trois » : deux nombres reliés par « et », qu'on garde
            return " et ".join(to_digits(x) for x in re.split(r"[\s-]+et[\s-]+", m.group(0), flags=re.IGNORECASE))
        after = text[m.end():]
        before = text[:m.start()]
        if len(parts) == 1 and parts[0][1] == 1 and not parts[0][2]:
            w = words[0].lower()
            if w in ("un", "une"):
                return m.group(0)
            if w == "neuf" and not re.match(r"\s+\w+[sx]\b", after):
                return m.group(0)
            if _TOUS_LES.search(before) and _KEEP_AFTER.match(after):
                return m.group(0)               # « tous les deux. » / « nous deux »
        if len(parts) > 1 and parts[0][0] == 0 and not any(o for _, _, o in parts) and all(v < 100 for v, _, _ in parts):
            # numéro de téléphone : « zéro six douze trente-quatre » -> 06 12 34
            vals = [v for v, _, _ in parts]
            groups = ["0" + str(vals[1])] if vals[1] < 10 else ["0", f"{vals[1]:02d}"]
            groups += [f"{v:02d}" for v in vals[2:]]
            return " ".join(groups)
        res, k = [], 0
        for value, count, ordinal in parts:
            chunk = words[k:k + count]
            k += count
            if count == 1 and not ordinal and chunk[0].lower() in ("un", "une"):
                res.append(chunk[0])
            else:
                res.append(_fmt(value, ordinal))
        return " ".join(res)

    text = re.sub(r"(?<!\w)pour\s+cents?(?!\w)", "pourcent", text, flags=re.IGNORECASE)   # protège « cent »
    out = _RUN.sub(repl, text)
    # « un » à côté d'autres nombres est un nombre : « un, 2, 3 », « entre un et 3 », « 2 ou un »
    out = re.sub(r"(?<![\w-])une?(?=(?:,\s*|\s+(?:et|ou|à)\s+)\d)", "1", out, flags=re.IGNORECASE)
    out = re.sub(r"(\d(?:,\s*|\s+(?:et|ou|à)\s+))une?(?![\w-])", r"\g<1>1", out, flags=re.IGNORECASE)
    out = _PCT.sub(r"\1 %", out)
    return re.sub(r"(?<!\w)pourcent(?!\w)", "pour cent", out)


# Dates en chiffres, telles que Whisper les écrit, remises en JJ/MM/AAAA :
# « 0302-1980 », « 03-02-1980 », « 3.2.1980 », « 03, 02, 1980 », « 0 3 0 2 1980 » -> « 03/02/1980 ».
# L'année doit compter 4 chiffres (19xx ou 20xx) et le jour et le mois être plausibles,
# pour ne toucher ni aux numéros de téléphone ni aux autres nombres.
_AN = r"((?:19|20)\d{2})"
_SEP = r"(?:\s*[-./,]\s*|\s+)"
_DATE_COLLEE = re.compile(rf"(?<![\w/.,-])(\d{{2}})(\d{{2}}){_SEP}{_AN}(?![\w/-]|[.,]\d)")
_DATE_SEPAREE = re.compile(rf"(?<![\w/.,-])(\d{{1,2}}){_SEP}(\d{{1,2}}){_SEP}{_AN}(?![\w/-]|[.,]\d)")
_DATE_CHIFFRES = re.compile(rf"(?<![\w/.,-])(\d) (\d) (\d) (\d)\s+{_AN}(?![\w/-]|[.,]\d)")


def dates(text: str, modele: str = "JJ/MM/AAAA") -> str:
    """« 0302-1980 » / « 03-02-1980 » / « 0 3 0 2 1980 » -> « 03/02/1980 » (selon `modele`,
    fait de JJ, MM et AAAA ; « aucun » ou vide : dates laissées telles que Whisper les écrit)."""
    modele = str(modele or "").strip()
    if not modele or modele.lower() in ("aucun", "non", "false"):
        return text

    def date(jour: str, mois: str, an: str, brut: str) -> str:
        j, m = int(jour), int(mois)
        if not (1 <= j <= 31 and 1 <= m <= 12):
            return brut
        return (modele.replace("AAAA", an).replace("aaaa", an)
                .replace("MM", f"{m:02d}").replace("mm", f"{m:02d}")
                .replace("JJ", f"{j:02d}").replace("jj", f"{j:02d}"))

    text = _DATE_CHIFFRES.sub(lambda m: date(m[1] + m[2], m[3] + m[4], m[5], m[0]), text)
    text = _DATE_COLLEE.sub(lambda m: date(m[1], m[2], m[3], m[0]), text)
    return _DATE_SEPAREE.sub(lambda m: date(m[1], m[2], m[3], m[0]), text)
