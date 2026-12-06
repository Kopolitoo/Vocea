"""Données de l'éditeur : lecture/écriture des commandes et du vocabulaire.

Vos fichiers (commandes.yaml, vocabulaire.yaml) sont réécrits par l'éditeur.
Les fichiers importés de Dragon ne sont jamais modifiés : une commande Dragon
modifiée est copiée dans vos commandes (prioritaires) ; une commande Dragon
supprimée est ajoutée à la liste « desactivees ». Même principe pour les mots
(liste « exclus »)."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from . import config as C
from .actions import normalize_steps
from .config import load_yaml, normalize_phrase

STEP_TYPES = {
    "texte": "Texte", "touches": "Touches", "souris": "Souris", "attendre": "Attendre",
    "macro": "Macro", "lancer": "Lancer", "dossier": "Ouvrir un dossier", "commande": "Autre commande",
    "systeme": "Système",
    "deplacer": "Déplacer la souris", "deplacer_relatif": "Déplacer (relatif)",
    "secret": "Secret (mot de passe, carte…)",
    "domotique": "Domotique (Nestor)",
}
MOUSE_KINDS = ["clic", "double_clic", "triple_clic", "clic_droit", "clic_milieu",
               "maintenir", "relacher", "molette_haut", "molette_bas"]
SYSTEM_ACTIONS = ["repos", "actif", "micro", "effacer", "recharger", "apprendre",
                  "agrandir", "reduire", "fenetre_suivante", "fenetre_precedente", "bureau",
                  "fermer_fenetre", "quitter_application", "arreter_pc", "redemarrer_pc", "confirmer",
                  "annuler_arret", "editeur_commandes", "editeur_vocabulaire", "aide_memoire"]

COMMANDS_HEADER = """\
# Vos commandes vocales (fichier écrit par l'éditeur : menu de l'icône → Commandes et vocabulaire).
# Vous pouvez aussi le modifier à la main ; il est rechargé automatiquement.
#
# Forme :   "phrase à dire": action        ou        "phrase": [action, action, …]
# Actions : texte, touches (ctrl+s, "ctrl+k ctrl+s", tab*3), souris (clic, double_clic, clic_droit…),
#           attendre (ms), macro (fichier .json), lancer (programme/URL), dossier (explorateur sur
#           ce dossier : D:\\TRAVAIL, %USERPROFILE%\\Desktop, shell:Downloads), commande (autre phrase),
#           systeme (repos, actif, micro, effacer…), deplacer [x, y], deplacer_relatif [dx, dy],
#           domotique (phrase envoyée à Nestor : « allume la lumière »)
# Partie variable : "allume [la/le/l'] <appareil>": {domotique: "allume {appareil}"}
#           <liste> : un élément dit (<nombre>, vos listes de listes.yaml, <appareil> <ampoule>
#           <couleur> de Nestor) ; [a/b] : mots facultatifs ; {liste} dans l'action : ce qui a été dit.
# applications : commandes propres à un programme ;  desactivees : commandes importées à ignorer
#                (« phrase » ou « phrase @ programme.exe ») ;
# alias : autre façon de dire une commande -> « phrase » ou « phrase @ programme.exe » (ne modifie pas la dictée).
"""

VOCAB_HEADER = """\
# Votre vocabulaire (fichier écrit par l'éditeur : menu de l'icône → Commandes et vocabulaire).
# mots_prioritaires : envoyés en priorité à Whisper ; mots : orthographe/casse imposée ;
# remplacements : forme entendue -> forme écrite ; exclus : mots importés à ignorer.
"""


def _dump(path: Path, header: str, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(header + "\n" + yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=200),
                   encoding="utf-8")
    tmp.replace(path)          # écriture atomique : jamais de fichier à moitié écrit


# ======================================================================= commandes
@dataclass
class Command:
    phrase: str
    app: str | None                       # None = toutes les applications
    steps: list[list] = field(default_factory=list)   # [[type, valeur], …]
    source: str = "vous"                  # vous | vocea (fournie avec Vocea) | dragon | voix (action intégrée)
    disabled: bool = False                # commande désactivée (ignorée par Vocea)
    aliases: list[str] = field(default_factory=list)   # autres façons de la dire
    file: Path | None = None              # fichier importé d'où vient une commande Dragon

    @property
    def key(self) -> tuple[str, str]:
        return normalize_phrase(self.phrase), (self.app or "").lower()


def spec_to_steps(spec) -> list[list]:
    try:
        return [[k, v] for k, v in normalize_steps(spec)]
    except ValueError:
        return [["texte", str(spec)]]


def steps_to_spec(steps: list[list]):
    items = [{k: v} for k, v in steps]
    return items[0] if len(items) == 1 else items


def summarize(steps: list[list]) -> str:
    parts = []
    for k, v in steps:
        if k == "texte":
            s = str(v).replace("\r\n", "\n").replace("\r", "\n").replace("\n", " ↵ ")
            parts.append(f"« {s[:40]}{'…' if len(s) > 40 else ''} »")
        elif k == "attendre":
            parts.append(f"attendre {v} ms")
        elif k in ("touches", "souris", "macro", "lancer", "dossier", "systeme", "domotique"):
            parts.append(f"{STEP_TYPES.get(k, k).lower()} : {v}")
        elif k == "commande":
            parts.append(f"→ « {v} »")
        elif k == "secret":
            parts.append(f"secret « {v} » (Windows Hello)")
        else:
            parts.append(f"{STEP_TYPES.get(k, k).lower()} {v}")
    return " · ".join(parts)


BUILTIN_FILE = "commandes_vocea.yaml"     # commandes fournies avec Vocea (publiées sur GitHub)


class CommandStore:
    def __init__(self, config_dir: Path | None = None) -> None:
        self.dir = config_dir or C.CONFIG_DIR
        self.user_file = self.dir / "commandes.yaml"
        self.items: list[Command] = []
        self.disabled: list[str] = []
        self.load()

    @staticmethod
    def _target_key(target: str) -> tuple[str, str]:
        phrase, _, app = str(target).partition("@")
        return normalize_phrase(phrase), app.strip().lower()

    @staticmethod
    def target_of(cmd: "Command") -> str:
        return cmd.phrase + (f" @ {cmd.app}" if cmd.app else "")

    def load(self) -> None:
        user = load_yaml(self.user_file)
        self.aliases: dict[str, str] = {str(k): str(v) for k, v in (user.get("alias") or {}).items()}
        self.disabled = [str(x) for x in (user.get("desactivees") or [])]
        dis_keys = set()
        for entry in self.disabled:
            phrase, _, app = entry.partition("@")
            dis_keys.add((normalize_phrase(phrase), app.strip().lower()))
        items: list[Command] = []
        for phrase, spec in (user.get("commandes") or {}).items():
            items.append(Command(str(phrase), None, spec_to_steps(spec), "vous"))
        for app, cmds in (user.get("applications") or {}).items():
            for phrase, spec in (cmds or {}).items():
                items.append(Command(str(phrase), str(app).lower(), spec_to_steps(spec), "vous"))
        for c in items:
            c.disabled = c.key in dis_keys
        mine = {c.key for c in items}
        for p in sorted(self.dir.glob("commandes_*.yaml")):
            data = load_yaml(p)
            origin = "vocea" if p.name == BUILTIN_FILE else "dragon"
            src = []
            for phrase, spec in (data.get("commandes") or {}).items():
                src.append(Command(str(phrase), None, spec_to_steps(spec), origin, file=p))
            for app, cmds in (data.get("applications") or {}).items():
                for phrase, spec in (cmds or {}).items():
                    src.append(Command(str(phrase), str(app).lower(), spec_to_steps(spec), origin, file=p))
            for c in src:
                if c.key in mine:
                    continue          # remplacée par votre version
                c.disabled = c.key in dis_keys
                items.append(c)
        # commandes intégrées à Vocea (« efface ça », « au repos »…) : on peut leur donner des alias
        settings = C.deep_merge(C.DEFAULT_SETTINGS, load_yaml(self.dir / "reglages.yaml"))
        for action, phrases in (settings.get("commandes_systeme") or {}).items():
            for p in phrases or []:
                items.append(Command(str(p), None, [["systeme", action]], "voix"))
        by_key = {c.key: c for c in items}
        for variant, target in self.aliases.items():
            c = by_key.get(self._target_key(target))
            if c is not None:
                c.aliases.append(variant)
        self.items = items

    def save_aliases(self, cmd: "Command", aliases: list[str]) -> None:
        """Remplace les autres façons de dire `cmd`."""
        key = cmd.key
        self.aliases = {v: t for v, t in self.aliases.items() if self._target_key(t) != key}
        for a in aliases:
            a = " ".join(a.split())
            if a and normalize_phrase(a) != key[0]:
                self.aliases[a] = self.target_of(cmd)
        self.write()
        self.load()

    def apps(self) -> list[str]:
        return sorted({c.app for c in self.items if c.app})

    def find(self, phrase: str, app: str | None) -> Command | None:
        k = (normalize_phrase(phrase), (app or "").lower())
        return next((c for c in self.items if c.key == k), None)

    def save_command(self, cmd: Command, original: Command | None = None,
                     aliases: list[str] | None = None) -> Command:
        """Ajoute ou modifie une commande ; une commande Dragon modifiée devient la vôtre."""
        if cmd.source == "voix" or (original is not None and original.source == "voix"):
            self.save_aliases(original or cmd, aliases or [])   # commande intégrée : seuls les alias changent
            return self.find((original or cmd).phrase, None) or cmd
        if original is not None:            # les alias suivent la commande (même renommée)
            self.aliases = {v: t for v, t in self.aliases.items() if self._target_key(t) != original.key}
        if aliases is not None:
            self.aliases = {v: t for v, t in self.aliases.items() if self._target_key(t) != cmd.key}
            for a in aliases:
                a = " ".join(a.split())
                if a and normalize_phrase(a) != normalize_phrase(cmd.phrase):
                    self.aliases[a] = self.target_of(cmd)
        if original is not None and original in self.items:
            if original.source == "vous":
                self.items.remove(original)
            elif original.key != cmd.key:
                self._disable(original)   # renommée : l'originale Dragon ne doit plus répondre
        other = self.find(cmd.phrase, cmd.app)
        if other is not None and other.source == "vous":
            self.items.remove(other)
        cmd.source, cmd.disabled = "vous", False
        self.items.insert(0, cmd)
        self.write()
        self.load()
        return self.find(cmd.phrase, cmd.app) or cmd

    def delete(self, cmd: Command) -> None:
        if cmd.source == "voix":
            return
        if cmd.source == "vocea":
            # fournie avec Vocea (fichier publié) : on ne la retire pas du fichier, on la désactive
            self._disable(cmd)
            self.write()
            self.load()
            return
        self.aliases = {v: t for v, t in self.aliases.items() if self._target_key(t) != cmd.key}
        if cmd.source == "vous":
            self.items.remove(cmd)
        else:
            # commande Dragon : retirée du fichier importé (elle reviendrait seulement en réimportant)
            self._remove_from_import(cmd)
        self.disabled = [e for e in self.disabled
                         if (normalize_phrase(e.partition("@")[0]), e.partition("@")[2].strip().lower()) != cmd.key]
        self.write()
        self.load()

    @staticmethod
    def _remove_from_import(cmd: "Command") -> None:
        if cmd.file is None or not cmd.file.exists():
            return
        text = cmd.file.read_text(encoding="utf-8-sig")
        header = "".join(l + "\n" for l in text.splitlines() if l.startswith("#"))
        data = yaml.safe_load(text) or {}
        if cmd.app:
            apps = data.get("applications") or {}
            for app in list(apps):
                if str(app).lower() == cmd.app:
                    apps[app] = {p: s for p, s in (apps[app] or {}).items() if str(p) != cmd.phrase}
                    if not apps[app]:
                        del apps[app]
        else:
            data["commandes"] = {p: s for p, s in (data.get("commandes") or {}).items() if str(p) != cmd.phrase}
        _dump(cmd.file, header, data)

    def set_enabled(self, cmd: Command, enabled: bool) -> None:
        if cmd.source not in ("dragon", "vous", "vocea"):
            return
        if enabled:
            k = cmd.key
            self.disabled = [e for e in self.disabled
                             if (normalize_phrase(e.partition("@")[0]), e.partition("@")[2].strip().lower()) != k]
        else:
            self._disable(cmd)
        self.write()
        self.load()

    def _disable(self, cmd: Command) -> None:
        entry = cmd.phrase + (f" @ {cmd.app}" if cmd.app else "")
        if entry not in self.disabled:
            self.disabled.append(entry)

    def write(self) -> None:
        mine = [c for c in self.items if c.source == "vous"]
        data: dict = {"commandes": {c.phrase: steps_to_spec(c.steps) for c in mine if not c.app}}
        apps: dict = {}
        for c in mine:
            if c.app:
                apps.setdefault(c.app, {})[c.phrase] = steps_to_spec(c.steps)
        if apps:
            data["applications"] = apps
        if self.aliases:
            data["alias"] = self.aliases
        if self.disabled:
            data["desactivees"] = self.disabled
        _dump(self.user_file, COMMANDS_HEADER, data)


# ======================================================================= vocabulaire
@dataclass
class Word:
    written: str
    forms: list[str] = field(default_factory=list)   # formes entendues -> written
    priority: bool = False
    source: str = "vous"                              # vous | appris | dragon


class VocabStore:
    def __init__(self, config_dir: Path | None = None) -> None:
        self.dir = config_dir or C.CONFIG_DIR
        self.user_file = self.dir / "vocabulaire.yaml"
        self.learned_file = self.dir / "vocabulaire_appris.yaml"
        self.items: list[Word] = []
        self.excluded: list[str] = []
        self.load()

    def _read(self, path: Path, source: str, into: dict[str, Word]) -> None:
        data = load_yaml(path)

        def get(w: str) -> Word:
            if w not in into:
                into[w] = Word(w, source=source)
            return into[w]

        for w in data.get("mots_prioritaires") or []:
            get(str(w)).priority = True
        for w in data.get("mots") or []:
            get(str(w))
        for heard, w in (data.get("remplacements") or {}).items():
            word = get(str(w))
            if str(heard) not in word.forms:
                word.forms.append(str(heard))

    def load(self) -> None:
        user = load_yaml(self.user_file)
        self.excluded = [str(x) for x in (user.get("exclus") or [])]
        mine: dict[str, Word] = {}
        self._read(self.user_file, "vous", mine)
        learned: dict[str, Word] = {}
        self._read(self.learned_file, "appris", learned)
        for w, word in learned.items():
            if w in mine:
                mine[w].forms += [f for f in word.forms if f not in mine[w].forms]
                mine[w].priority |= word.priority
            else:
                mine[w] = word
        imported: dict[str, Word] = {}
        for p in sorted(self.dir.glob("vocabulaire_*.yaml")):
            if p.name != self.learned_file.name:
                self._read(p, "dragon", imported)
        self.items = list(mine.values()) + [w for k, w in imported.items()
                                            if k not in mine and k not in self.excluded]

    def find(self, written: str) -> Word | None:
        return next((w for w in self.items if w.written == written), None)

    def save_word(self, word: Word, original: Word | None = None) -> None:
        if original is not None and original in self.items:
            self.items.remove(original)
            if original.source == "dragon" and original.written != word.written:
                self.excluded.append(original.written)
        other = self.find(word.written)
        if other is not None:
            self.items.remove(other)
        word.source = "vous"
        self.items.insert(0, word)
        self.write()
        self.load()

    def delete(self, word: Word) -> None:
        self.items.remove(word)
        if word.source == "dragon" and word.written not in self.excluded:
            self.excluded.append(word.written)
        self.write()
        self.load()

    def write(self) -> None:
        mine = [w for w in self.items if w.source in ("vous", "appris")]
        data = {
            "mots_prioritaires": [w.written for w in mine if w.priority],
            "mots": [w.written for w in mine if not w.priority],
            "remplacements": {f: w.written for w in mine for f in w.forms},
        }
        if self.excluded:
            data["exclus"] = self.excluded
        _dump(self.user_file, VOCAB_HEADER, data)
        if self.learned_file.exists():   # fusionné dans vocabulaire.yaml
            _dump(self.learned_file, "# Prononciations apprises (fusionnées dans vocabulaire.yaml par l'éditeur).\n", {})
