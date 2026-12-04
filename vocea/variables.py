"""Commandes avec une partie variable : « allume [la/le/l'] <appareil> », « <ampoule> à <nombre> pour cent ».

Dans la phrase d'une commande :
- <liste>   une partie variable : un élément de la liste « liste » (voir plus bas) ;
- [a/b/c]   des mots facultatifs : l'un d'eux, ou rien (« [la/le/l'] ») ;
- les autres mots sont à dire tels quels.
Dans l'action, {liste} est remplacé par ce qui a été dit (« allume {appareil} »), dans tous les
types d'action (texte, touches, domotique…).

Les listes :
- <nombre>      fournie avec Vocea : un nombre entier, dit en chiffres ou en lettres ;
- vos listes     config/listes.yaml (« listes: {dossier: [documents, images]} ») ;
- de Maison      <appareil>, <ampoule>, <imprimante>, <couleur> (si Maison tourne).

Reconnaissance :
- Vosk reçoit les phrases toutes faites (les nombres de 5 en 5 jusqu'à 100) ;
- dans le texte de Whisper, la phrase doit correspondre ENTIÈREMENT à un modèle (sinon c'est de
  la dictée) ; un mot de la liste mal entendu est comparé de façon approchée.
"""
from __future__ import annotations

import copy
import itertools
import logging
import re
from dataclasses import dataclass, field

from rapidfuzz import fuzz

from .config import normalize_phrase, strip_accents

log = logging.getLogger(__name__)

NOMBRE = "nombre"
NOMBRES_VOSK = list(range(0, 101, 5))   # nombres donnés à Vosk (Whisper accepte tous les autres)
MAX_PHRASES_VOSK = 3000                  # au-delà, un modèle n'est reconnu que par Whisper
SEUIL_MOT = 85                           # comparaison approchée d'un mot (sur 100)

_MODELE = re.compile(r"<\s*([\w-]+)\s*>|\[([^\]]*)\]|([^\s<\[]+)", re.UNICODE)


def est_modele(phrase: str) -> bool:
    """Une phrase de commande avec une partie variable ?"""
    return bool(re.search(r"<\s*[\w-]+\s*>", str(phrase)))


def mots(texte: str) -> list[str]:
    """Mots comparables : minuscules, sans ponctuation, « l'appareil » -> « l' appareil »,
    « 50 % » -> « 50 pour cent »."""
    texte = re.sub(r"(\d)\s*%", r"\1 pour cent", str(texte)).replace("%", " pour cent")
    s = normalize_phrase(texte)
    s = re.sub(r"(\w)'(?=\w)", r"\1' ", s)
    return s.split()


# ------------------------------------------------------------------ nombres
_UNITES = {"zero": 0, "zéro": 0, "un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5,
           "six": 6, "sept": 7, "huit": 8, "neuf": 9, "dix": 10, "onze": 11, "douze": 12,
           "treize": 13, "quatorze": 14, "quinze": 15, "seize": 16}
_DIZAINES = {"vingt": 20, "vingts": 20, "trente": 30, "quarante": 40, "cinquante": 50,
             "soixante": 60}


def lire_nombre(toks: list[str]) -> tuple[int | None, int]:
    """Nombre de 0 à 100 au début de `toks` (chiffres ou lettres) : (valeur, mots utilisés)."""
    if not toks:
        return None, 0
    if toks[0].isdigit():
        return int(toks[0]), 1
    t = toks + [""] * 5
    if t[0] == "cent":
        return 100, 1
    i, total = 0, None
    if t[0] == "quatre" and t[1] in ("vingt", "vingts"):
        total, i = 80, 2
    elif t[0] in _DIZAINES:
        total, i = _DIZAINES[t[0]], 1
    elif t[0] in _UNITES:
        valeur = _UNITES[t[0]]
        if valeur == 10 and t[1] in ("sept", "huit", "neuf"):
            return 10 + _UNITES[t[1]], 2
        return valeur, 1
    else:
        return None, 0
    if t[i] == "et" and t[i + 1] in ("un", "une", "onze"):
        return total + _UNITES[t[i + 1]], i + 2
    if t[i] in _UNITES and t[i] not in ("zero", "zéro"):
        ajout = _UNITES[t[i]]
        total, i = total + ajout, i + 1
        if ajout == 10 and t[i] in ("sept", "huit", "neuf"):
            total, i = total + _UNITES[t[i]], i + 1
    return total, i


_EN_LETTRES = {0: "zéro", 1: "un", 2: "deux", 3: "trois", 4: "quatre", 5: "cinq", 6: "six",
               7: "sept", 8: "huit", 9: "neuf", 10: "dix", 11: "onze", 12: "douze", 13: "treize",
               14: "quatorze", 15: "quinze", 16: "seize", 20: "vingt", 30: "trente",
               40: "quarante", 50: "cinquante", 60: "soixante", 80: "quatre vingts", 100: "cent"}


def nombre_en_lettres(n: int) -> str:
    """0 à 100 en lettres, mots séparés par des espaces (forme des phrases de Vosk)."""
    if n in _EN_LETTRES:
        return _EN_LETTRES[n]
    if n < 20:
        return "dix " + _EN_LETTRES[n - 10]
    dizaine = 60 if 60 <= n < 80 else 80 if n >= 80 else n // 10 * 10
    reste = n - dizaine
    base = "quatre vingt" if dizaine == 80 else _EN_LETTRES[dizaine]
    if reste in (1, 11) and dizaine < 80:
        return f"{base} et {nombre_en_lettres(reste)}"
    return f"{base} {nombre_en_lettres(reste)}"


# ------------------------------------------------------------------ modèle
@dataclass
class Element:
    genre: str                       # "mot", "option" ou "liste"
    valeur: object                   # mot ; liste d'alternatives (listes de mots) ; nom de liste


@dataclass
class Modele:
    phrase: str                      # telle qu'écrite dans la commande
    action: object                   # action avec {liste} à remplacer
    app: str | None = None
    elements: list[Element] = field(default_factory=list)

    @property
    def listes(self) -> list[str]:
        return [e.valeur for e in self.elements if e.genre == "liste"]


def analyser(phrase: str, action, app: str | None = None) -> Modele:
    m = Modele(str(phrase), action, app)
    for trouve in _MODELE.finditer(str(phrase)):
        liste, option, mot = trouve.groups()
        if liste is not None:
            m.elements.append(Element("liste", liste.lower()))
        elif option is not None:
            alternatives = [mots(a) for a in option.split("/")]
            m.elements.append(Element("option", [a for a in alternatives if a]))
        else:
            for w in mots(mot):
                m.elements.append(Element("mot", w))
    return m


def _meme_mot(a: str, b: str) -> bool:
    if a == b or strip_accents(a) == strip_accents(b):
        return True
    return len(b) >= 4 and fuzz.ratio(strip_accents(a), strip_accents(b)) >= SEUIL_MOT


@dataclass
class Resultat:
    modele: Modele
    valeurs: dict[str, str]
    score: float

    @property
    def action(self):
        return substituer(self.modele.action, self.valeurs)

    @property
    def libelle(self) -> str:
        texte = self.modele.phrase
        for nom, valeur in self.valeurs.items():
            texte = re.sub(rf"<\s*{re.escape(nom)}\s*>", valeur, texte)
        return " ".join(re.sub(r"\[[^\]]*\]", " ", texte).split())


class Listes:
    """Les éléments de chaque liste : {nom: [élément dit, …]} (<nombre> est intégrée)."""

    def __init__(self, listes: dict[str, list[str]] | None = None) -> None:
        self.listes: dict[str, list[str]] = {}
        self.maj(listes or {})

    def maj(self, listes: dict[str, list[str]]) -> None:
        for nom, elements in listes.items():
            self.listes[str(nom).lower()] = [str(e) for e in (elements or []) if str(e).strip()]

    def connait(self, nom: str) -> bool:
        return nom == NOMBRE or bool(self.listes.get(nom))

    def elements(self, nom: str) -> list[tuple[list[str], str]]:
        """[(mots de l'élément, valeur)] ; les plus longs d'abord (« lampe du salon » avant
        « lampe »)."""
        out = [(mots(e), e) for e in self.listes.get(nom, [])]
        return sorted(out, key=lambda x: -len(x[0]))


def _correspondre(elements: list[Element], toks: list[str], listes: Listes,
                  valeurs: dict, score: float):
    """Essaie de faire correspondre TOUS les mots ; renvoie (valeurs, score) ou None."""
    if not elements:
        return (valeurs, score) if not toks else None
    e, reste = elements[0], elements[1:]
    if e.genre == "mot":
        if toks and _meme_mot(toks[0], e.valeur):
            return _correspondre(reste, toks[1:], listes, valeurs,
                                 score + (1 if toks[0] == e.valeur else 0.8))
        return None
    if e.genre == "option":
        meilleur = None
        for alt in e.valeur + [[]]:                    # une des alternatives, ou rien
            n = len(alt)
            if all(i < len(toks) and _meme_mot(toks[i], w) for i, w in enumerate(alt)):
                r = _correspondre(reste, toks[n:], listes, valeurs, score + n)
                if r and (meilleur is None or r[1] > meilleur[1]):
                    meilleur = r
        return meilleur
    # partie variable
    if e.valeur == NOMBRE:
        valeur, n = lire_nombre(toks)
        if valeur is None:
            return None
        return _correspondre(reste, toks[n:], listes, {**valeurs, NOMBRE: str(valeur)}, score + n)
    meilleur = None
    for mots_e, valeur in listes.elements(e.valeur):
        n = len(mots_e)
        if n and len(toks) >= n and all(_meme_mot(a, b) for a, b in zip(toks[:n], mots_e)):
            exact = sum(1 if a == b else 0.8 for a, b in zip(toks[:n], mots_e))
            r = _correspondre(reste, toks[n:], listes, {**valeurs, e.valeur: valeur},
                              score + exact)
            if r and (meilleur is None or r[1] > meilleur[1]):
                meilleur = r
    return meilleur


def correspondre(modele: Modele, texte: str, listes: Listes) -> Resultat | None:
    """La phrase dite correspond-elle entièrement au modèle ?"""
    if not all(listes.connait(n) for n in modele.listes):
        return None
    r = _correspondre(modele.elements, mots(texte), listes, {}, 0.0)
    return Resultat(modele, r[0], r[1]) if r else None


def chercher(modeles: list[Modele], texte: str, listes: Listes,
             app: str | None = None) -> Resultat | None:
    """Le meilleur modèle pour cette phrase (ceux de l'application active d'abord)."""
    app = (app or "").lower()
    trouves = []
    for m in modeles:
        if m.app and m.app != app:
            continue
        r = correspondre(m, texte, listes)
        if r:
            trouves.append((1 if m.app else 0, r.score, r))
    if not trouves:
        return None
    return max(trouves, key=lambda x: (x[0], x[1]))[2]


def developper(modele: Modele, listes: Listes, limite: int = MAX_PHRASES_VOSK):
    """Toutes les phrases du modèle pour Vosk : [(phrase, valeurs)], ou [] si trop nombreuses."""
    choix = []
    total = 1
    for e in modele.elements:
        if e.genre == "mot":
            options = [([e.valeur], {})]
        elif e.genre == "option":
            options = [(alt, {}) for alt in e.valeur] + [([], {})]
        elif e.valeur == NOMBRE:
            options = [(nombre_en_lettres(n).split(), {NOMBRE: str(n)}) for n in NOMBRES_VOSK]
        else:
            options = [(m, {e.valeur: v}) for m, v in listes.elements(e.valeur)]
            if not options:
                return []
        total *= len(options)
        if total > limite:
            log.info("Commande « %s » : plus de %d phrases, reconnue par Whisper seulement",
                     modele.phrase, limite)
            return []
        choix.append(options)
    out = []
    for combinaison in itertools.product(*choix):
        toks, valeurs = [], {}
        for t, v in combinaison:
            toks += t
            valeurs.update(v)
        # « l' appareil » -> « l'appareil » (forme des phrases de Vosk et de normalize_phrase)
        out.append((re.sub(r"' ", "'", " ".join(toks)), valeurs))
    return out


def substituer(action, valeurs: dict[str, str]):
    """Remplace {liste} par la valeur dite, dans toutes les chaînes de l'action."""
    def remplacer(texte: str) -> str:
        for nom, valeur in valeurs.items():
            texte = texte.replace("{" + nom + "}", valeur)
        return texte

    def parcourir(x):
        if isinstance(x, str):
            return remplacer(x)
        if isinstance(x, list):
            return [parcourir(v) for v in x]
        if isinstance(x, dict):
            return {k: parcourir(v) for k, v in x.items()}
        return x
    return parcourir(copy.deepcopy(action))


def action_par_defaut(phrase: str) -> str:
    """Pour l'éditeur : « allume [la/le/l'] <appareil> » -> « allume {appareil} »."""
    texte = re.sub(r"\[[^\]]*\]", " ", str(phrase))
    texte = re.sub(r"<\s*([\w-]+)\s*>", r"{\1}", texte)
    return " ".join(texte.split())
