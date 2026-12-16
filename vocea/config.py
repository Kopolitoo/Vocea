"""Chargement et rechargement à chaud des fichiers de configuration YAML."""
from __future__ import annotations

import copy
import logging
import re
import unicodedata
from pathlib import Path

import yaml

log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
MODELS_DIR = ROOT / "models"
MACROS_DIR = ROOT / "macros"
LOGS_DIR = ROOT / "logs"

SETTINGS_FILE = CONFIG_DIR / "reglages.yaml"
# Vos réglages : ce que vous changez (menus ou à la main) va ici et passe avant reglages.yaml.
# Hors de git : une mise à jour de Vocea ne les touche jamais.
PERSONAL_SETTINGS_FILE = CONFIG_DIR / "reglages_perso.yaml"
PERSONAL_HEADER = (
    "# Vos réglages personnels : ils passent avant ceux de reglages.yaml (qui sert de référence,\n"
    "# avec toutes les explications, et peut changer à chaque mise à jour de Vocea).\n"
    "# Les menus de l'icône écrivent ici. Vous pouvez aussi recopier une ligne de reglages.yaml\n"
    "# (avec sa section) et changer sa valeur. Ce fichier n'est jamais publié.\n")
COMMANDS_FILE = CONFIG_DIR / "commandes.yaml"
VOCAB_FILE = CONFIG_DIR / "vocabulaire.yaml"
LISTS_FILE = CONFIG_DIR / "listes.yaml"      # vos listes pour les commandes variables (personnel)

DEFAULT_SETTINGS: dict = {
    "reconnaissance": {
        "modele": "large-v3",
        "peripherique": "cuda",
        "precision": "int8_float16",
        "taille_faisceau": 5,
        "langue": "fr",
        "mots_favoris_max": 60,
    },
    "micro": {"peripherique": None},
    "detection_parole": {
        "seuil": 0.5,
        "silence_fin_ms": 450,
        "preroll_ms": 250,
        "duree_min_ms": 150,
        "son_court_min_ms": 64,
        "duree_max_s": 30,
        "voix_min_dictee_ms": 250,
    },
    "commandes": {
        "modele_vosk": "vosk-model-small-fr-0.22",
        "confiance_min": 0.80,
        "duree_max_s": 4.0,
        "seuil_flou": 90,
        "mots_max": 6,
        "commande_seule": False,
        "proposer_si_repete": True,
        "accord_vosk_whisper": True,
        "accord_confiance_min": 0.5,
        "accord_score_min": 60,
    },
    "commandes_systeme": {
        "reveil": ["au travail"],
        "repos": ["au repos"],
        "effacer": ["efface ça", "supprime ça"],
        "enregistrer_macro": ["enregistre une macro"],
        "fin_macro": ["fin de macro"],
        "rejouer_macro": ["rejoue la macro"],
        "recharger": ["recharge la configuration"],
        "apprendre": ["apprends un mot", "apprendre un mot"],
        "agrandir": ["agrandir la fenêtre", "agrandis la fenêtre"],
        "reduire": ["réduire la fenêtre", "réduis la fenêtre"],
        "fenetre_suivante": ["fenêtre suivante"],
        "fenetre_precedente": ["fenêtre précédente"],
        "bureau": ["afficher le bureau", "affiche le bureau"],
        "fermer_fenetre": ["fermer la fenêtre", "ferme la fenêtre"],
        "quitter_application": ["quitter l'application", "quitte l'application"],
        "arreter_pc": ["arrête l'ordinateur", "arrêter l'ordinateur", "arrêtez l'ordinateur",
                       "éteins l'ordinateur", "éteindre l'ordinateur"],
        "redemarrer_pc": ["redémarre l'ordinateur", "redémarrer l'ordinateur", "redémarrez l'ordinateur"],
        "confirmer": ["je confirme", "confirmer"],
        "annuler_arret": ["annule l'arrêt", "annuler l'arrêt"],
        "editeur_commandes": ["ouvrir explorateur de commandes", "ouvrir l'explorateur de commandes",
                              "ouvre l'explorateur de commandes"],
        "editeur_vocabulaire": ["ouvrir explorateur de vocabulaire", "ouvrir l'explorateur de vocabulaire",
                                "ouvre l'explorateur de vocabulaire"],
        "aide_memoire": ["ouvrir l'aide-mémoire", "ouvre l'aide-mémoire", "affiche l'aide-mémoire",
                         "quelles sont les commandes"],
        "mal_compris": ["mal compris", "c'est mal compris", "corrige la phrase"],
        "enregistrer_phrases": ["enregistrer des phrases", "enregistre des phrases"],
        "apprendre_son": ["apprendre un son", "apprends un son"],
    },
    "texte": {
        "injection": "presse_papiers",
        "seuil_presse_papiers": 300,
        "typographie_fr": True,
        "espace_insecable": False,
        "point_final": "intelligent",
        "pause_fin_phrase_ms": 1200,
        "ponctuation_auto": "toute",
        "nombres": "chiffres",
        "separateur_decimal": ".",
        "format_date": "JJ/MM/AAAA",
        "ponctuation_dictee": {},
        "point_final_dicte": ["point"],
        "ponctuation_alias": {},
    },
    "applications": {},
    "vignette": {"afficher": True, "duree_s": 4, "x": None, "y": None, "opacite": 0.93},
    "collecte": {"corrections": True, "delai_correction_s": 30, "repetitions": 5},
    "lecture": {"decompte_s": 3},
    "sons_appris": {"actif": True, "seuil": 0.2, "duree_max_s": 2.0, "prises": 10, "apprendre_en_route": True,
                    "confiance_vosk": 0.95, "garder_hesitations": True, "sons_courts": True, "seuil_court": 0.08},
    "demarrage": {"etat": "actif"},
    "sons": True,
    # Nestor : service local qui pilote les prises et ampoules (projet séparé)
    "domotique": {"actif": True, "adresse": "http://127.0.0.1:8765", "delai_s": 8,
                  "listes_toutes_les_s": 60, "mot_cle": "nestor", "attente_reponse_s": 30},
}


def deep_merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_yaml(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            data = yaml.safe_load(f)
        return data or {}
    except Exception as e:  # erreur de syntaxe : on garde l'ancienne config
        log.error("Erreur de lecture de %s : %s", path.name, e)
        raise


_PUNCT_RE = re.compile(r"[^\w\s'-]", re.UNICODE)


def normalize_phrase(s: str) -> str:
    """Forme canonique d'une phrase pour comparer commandes et reconnaissance."""
    s = unicodedata.normalize("NFC", s or "").lower()
    s = s.replace("’", "'").replace("-", " ")
    s = _PUNCT_RE.sub(" ", s)
    return " ".join(s.split())


def strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def user_settings() -> dict:
    """reglages.yaml puis vos réglages personnels (sans les valeurs par défaut du code)."""
    return deep_merge(load_yaml(SETTINGS_FILE), load_yaml(PERSONAL_SETTINGS_FILE))


def set_setting(section: str, key: str, value) -> None:
    """Enregistre une valeur dans vos réglages personnels (reglages_perso.yaml), en conservant
    les commentaires et la mise en page. reglages.yaml n'est jamais modifié."""
    path = PERSONAL_SETTINGS_FILE
    text = path.read_text(encoding="utf-8-sig") if path.exists() else PERSONAL_HEADER
    val = str(value).lower() if isinstance(value, bool) else str(value)
    if isinstance(value, str):
        try:
            ok = yaml.safe_load(f"k: {val}") == {"k": value}
        except yaml.YAMLError:
            ok = False
        if not ok:                       # « , », « . », « oui »… : entre guillemets pour rester du texte
            val = '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'
    lines = text.splitlines()
    sec_re = re.compile(rf"^{re.escape(section)}:\s*(#.*)?$")
    key_re = re.compile(rf"^(\s+){re.escape(key)}:(\s*)([^#\n]*?)(\s*#.*)?$")
    start = next((i for i, l in enumerate(lines) if sec_re.match(l)), None)
    if start is None:
        lines += ["", f"{section}:", f"  {key}: {val}"]
    else:
        end = next((i for i in range(start + 1, len(lines)) if lines[i] and not lines[i][0].isspace()
                    and not lines[i].startswith("#")), len(lines))
        for i in range(start + 1, end):
            m = key_re.match(lines[i])
            if m:
                comment = m.group(4) or ""
                lines[i] = f"{m.group(1)}{key}: {val}" + (comment.rjust(len(comment)) if comment else "")
                break
        else:
            lines.insert(start + 1, f"  {key}: {val}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


class Config:
    """Réunit réglages, commandes et vocabulaire. `reload_if_changed()` recharge à chaud."""

    def __init__(self) -> None:
        self.settings: dict = copy.deepcopy(DEFAULT_SETTINGS)
        self.commands_global: dict[str, object] = {}
        self.commands_app: dict[str, dict[str, object]] = {}
        self.vocab_words: list[str] = []
        self.vocab_priority: list[str] = []
        # mots de vos commandes inconnus de Vosk (« zigouplouf », « glorbix »…) : ces commandes passent
        # par Whisper, qui les reconnaît mieux s'ils sont dans ses mots favoris (rempli par le moteur)
        self.command_words: list[str] = []
        self.vocab_replacements: dict[str, str] = {}
        self.modeles: list = []                  # commandes avec une partie variable (variables.py)
        self.listes_perso: dict[str, list[str]] = {}
        self._mtimes: dict[Path, float] = {}
        self.reload()

    # -- fichiers -------------------------------------------------------
    def _files(self) -> list[Path]:
        files = [SETTINGS_FILE, PERSONAL_SETTINGS_FILE, COMMANDS_FILE, VOCAB_FILE, LISTS_FILE]
        files += sorted(CONFIG_DIR.glob("commandes_*.yaml"))
        files += sorted(CONFIG_DIR.glob("vocabulaire_*.yaml"))
        return files

    def _snapshot(self) -> dict[Path, float]:
        return {p: p.stat().st_mtime for p in self._files() if p.exists()}

    def reload_if_changed(self) -> bool:
        if self._snapshot() != self._mtimes:
            try:
                self.reload()
                return True
            except Exception:
                self._mtimes = self._snapshot()  # évite de reboucler sur l'erreur
        return False

    def reload(self) -> None:
        settings = deep_merge(DEFAULT_SETTINGS, user_settings())

        # Commandes : fichiers importés d'abord, puis commandes.yaml (prioritaire)
        from .variables import analyser, est_modele
        cmd_files = sorted(CONFIG_DIR.glob("commandes_*.yaml")) + [COMMANDS_FILE]
        glob_cmds: dict[str, object] = {}
        app_cmds: dict[str, dict[str, object]] = {}
        # commandes avec une partie variable (« allume <appareil> ») : (clé, application) -> modèle
        modeles: dict[tuple[str, str], object] = {}
        for p in cmd_files:
            data = load_yaml(p)
            for phrase, action in (data.get("commandes") or {}).items():
                if est_modele(phrase):
                    modeles[(normalize_phrase(str(phrase)), "")] = analyser(phrase, action)
                    continue
                glob_cmds[normalize_phrase(str(phrase))] = action
            for app, cmds in (data.get("applications") or {}).items():
                d = app_cmds.setdefault(str(app).lower(), {})
                for phrase, action in (cmds or {}).items():
                    if est_modele(phrase):
                        modeles[(normalize_phrase(str(phrase)), str(app).lower())] = analyser(
                            phrase, action, str(app).lower())
                        continue
                    d[normalize_phrase(str(phrase))] = action
        # commandes désactivées (ex. importées de Dragon) : « phrase » ou « phrase @ appli.exe »
        user_cmds = load_yaml(COMMANDS_FILE)
        for entry in user_cmds.get("desactivees") or []:
            phrase, _, app = str(entry).partition("@")
            key, app = normalize_phrase(phrase), app.strip().lower()
            (app_cmds.get(app, {}) if app else glob_cmds).pop(key, None)
            modeles.pop((key, app), None)
        # alias : autre façon de dire une commande (appris à la voix) -> « phrase » ou « phrase @ appli.exe »
        for variant, target in (user_cmds.get("alias") or {}).items():
            phrase, _, app = str(target).partition("@")
            phrase, app = phrase.strip(), app.strip().lower()
            d = app_cmds.setdefault(app, {}) if app else glob_cmds
            d.setdefault(normalize_phrase(str(variant)), {"commande": phrase})

        voc_files = sorted(CONFIG_DIR.glob("vocabulaire_*.yaml")) + [VOCAB_FILE]
        words: list[str] = []
        prio: list[str] = []
        repl: dict[str, str] = {}
        for p in voc_files:
            data = load_yaml(p)
            words += [str(w) for w in (data.get("mots") or [])]
            prio += [str(w) for w in (data.get("mots_prioritaires") or [])]
            for spoken, written in (data.get("remplacements") or {}).items():
                repl[str(spoken)] = str(written)

        excluded = {str(w) for w in (load_yaml(VOCAB_FILE).get("exclus") or [])}
        if excluded:
            words = [w for w in words if w not in excluded]
            prio = [w for w in prio if w not in excluded]
            repl = {k: v for k, v in repl.items() if v not in excluded}

        # vos listes pour les commandes variables (« <dossier> ») : config/listes.yaml
        listes = {str(k): [str(x) for x in (v or [])]
                  for k, v in (load_yaml(LISTS_FILE).get("listes") or {}).items()}

        self.settings = settings
        self.commands_global = glob_cmds
        self.commands_app = app_cmds
        self.modeles = list(modeles.values())
        self.listes_perso = listes
        self.vocab_words = list(dict.fromkeys(words))
        self.vocab_priority = list(dict.fromkeys(prio))
        self.vocab_replacements = repl
        self._mtimes = self._snapshot()
        log.info(
            "Configuration chargée : %d commandes globales, %d applications, %d mots, %d remplacements",
            len(glob_cmds), len(app_cmds), len(self.vocab_words), len(repl),
        )

    @property
    def case_words(self) -> list[str]:
        """Mots dont la casse est imposée à l'écrit (« Vocea », « GitHub », « NASA ») :
        tous les mots du vocabulaire, prioritaires compris."""
        return list(dict.fromkeys(self.vocab_priority + self.vocab_words))

    # -- accès pratiques -----------------------------------------------
    def section(self, name: str) -> dict:
        return self.settings.get(name) or {}

    def app_settings(self, exe: str | None) -> dict:
        apps = {str(k).lower(): v for k, v in (self.settings.get("applications") or {}).items()}
        return apps.get((exe or "").lower()) or {}

    def commands_for(self, exe: str | None) -> dict[str, object]:
        cmds = dict(self.commands_global)
        cmds.update(self.commands_app.get((exe or "").lower(), {}))
        return cmds

    def all_command_phrases(self) -> set[str]:
        phrases = set(self.commands_global)
        for d in self.commands_app.values():
            phrases |= set(d)
        return phrases

    def system_phrases(self) -> dict[str, str]:
        """phrase normalisée -> nom de l'action système."""
        out = {}
        for action, phrases in (self.settings.get("commandes_systeme") or {}).items():
            for p in phrases or []:
                out[normalize_phrase(p)] = action
        return out

    def hotwords(self) -> str:
        """Mots favoris pour Whisper, présentés en français : une liste brute de mots
        anglais (GitHub, Python…) le faisait parfois basculer en anglais (mesuré sur une lecture réelle)."""
        n = int(self.section("reconnaissance").get("mots_favoris_max", 60))
        # mesuré sur 492 commandes enregistrées : 241 -> 286 bien comprises par Whisper,
        # dictée de la lecture guidée 94 -> 88 erreurs (01/12/2026)
        words = list(dict.fromkeys(self.vocab_priority + self.command_words + self.vocab_words))[:n]
        return ("Dictée en français. Vocabulaire : " + ", ".join(words) + ".") if words else ""
