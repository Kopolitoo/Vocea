"""Aide-mémoire : toutes les commandes fournies avec Vocea, rangées par thème, pour les réviser.
Construit à partir de la configuration réelle (il suit donc vos réglages et les nouvelles versions)."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from . import ui
from .config import normalize_phrase
from .editor_model import CommandStore, summarize
from .lists import SPELLING_ALPHABET
from .textproc import ALONE_ONLY, DEFAULT_SPOKEN, FORMATTERS, WHISPER_ONLY_VARIANTS

# action système -> (thème, ce qu'elle fait)
SYSTEM_HELP = {
    "reveil": ("Écoute", "Vocea se remet à écouter (après « au repos »)"),
    "repos": ("Écoute", "Vocea n'écoute plus que « au travail »"),
    "micro": ("Écoute", "Coupe / rétablit le micro"),
    "effacer": ("Correction", "Efface le dernier texte dicté"),
    "agrandir": ("Fenêtres", "Agrandit la fenêtre active (ou la restaure)"),
    "reduire": ("Fenêtres", "Réduit la fenêtre active dans la barre des tâches"),
    "fenetre_suivante": ("Fenêtres", "Passe à la fenêtre suivante"),
    "fenetre_precedente": ("Fenêtres", "Revient à la fenêtre précédente"),
    "bureau": ("Fenêtres", "Affiche le bureau"),
    "fermer_fenetre": ("Fenêtres", "Ferme la fenêtre active (comme la croix)"),
    "quitter_application": ("Fenêtres", "Quitte le programme actif (toutes ses fenêtres)"),
    "arreter_pc": ("Ordinateur", "Éteint l'ordinateur, après confirmation"),
    "redemarrer_pc": ("Ordinateur", "Redémarre l'ordinateur, après confirmation"),
    "confirmer": ("Ordinateur", "Confirme l'arrêt ou le redémarrage demandé"),
    "annuler_arret": ("Ordinateur", "Annule un arrêt ou un redémarrage en cours"),
    "recharger": ("Vocea", "Relit les réglages, commandes et vocabulaire"),
    "apprendre": ("Vocea", "Apprendre la prononciation d'un mot"),
    "editeur_commandes": ("Vocea", "Ouvre la fenêtre des commandes"),
    "editeur_vocabulaire": ("Vocea", "Ouvre la fenêtre du vocabulaire"),
    "aide_memoire": ("Vocea", "Ouvre cet aide-mémoire"),
    "mal_compris": ("Correction", "Corrige la dernière phrase : sa voix et le bon texte sont gardés pour apprendre"),
    "enregistrer_phrases": ("Vocea", "Enregistrer des phrases dites plusieurs fois, pour mieux reconnaître votre voix"),
    "apprendre_son": ("Vocea", "Apprendre un mot court ou un bruit (bip, note, claquement) qui lance une commande"),
    "enregistrer_macro": ("Macros", "Commence à enregistrer vos gestes (souris, clavier)"),
    "fin_macro": ("Macros", "Termine l'enregistrement de la macro"),
    "rejouer_macro": ("Macros", "Rejoue la dernière macro enregistrée"),
}
ORDER = ["Écoute", "Correction", "Ponctuation", "Cliquer", "Fenêtres", "Raccourcis fournis", "Touches et symboles",
         "Alphabet",
         "Ouvrir un programme", "Nombres", "Code", "Secrets", "Ordinateur", "Macros", "Vocea", "Autres"]

SPELLING_SHOWN = {"echo": "écho", "francois": "François", "noel": "Noël", "quebec": "Québec", "romeo": "Roméo"}
KEYS_EXAMPLES = [
    ("tapez entrée · taper un trait (Entrée) · touche tabulation · appuie sur échap", "Appuie sur une touche"),
    ("tape bas trois fois · tape entrée deux fois", "Répète une touche"),
    ("contrôle s · tape contrôle majuscule t · alt F4", "Combinaison de touches"),
    ("tape arobase · tape parenthèse ouvrante · tape moins · tape underscore", "Tape un symbole (@, (, -, _…)"),
    ("tape B · tape majuscule b · tape e accent aigu · tape sept", "Tape une lettre ou un chiffre"),
]
OPEN_EXAMPLES = [
    ("ouvre Brave · lance Visual Studio Code · ouvre la calculatrice", "Ouvre un programme du menu Démarrer"),
    ("ouvre <nom d'un raccourci, fichier ou dossier du bureau>", "Ouvre un élément du bureau"),
]


def _show_symbol(s: str) -> str:
    return {"\n": "↵ à la ligne", "\n\n": "↵↵ nouveau paragraphe", ".\n": ". puis ↵"}.get(s, s)


def build_sections(cfg) -> list[tuple[str, list[tuple[str, str]]]]:
    """[(thème, [(ce que vous dites, ce que ça fait), …]), …] dans l'ordre de ORDER."""
    sec: dict[str, list[tuple[str, str]]] = {k: [] for k in ORDER}
    for action, phrases in (cfg.settings.get("commandes_systeme") or {}).items():
        if not phrases:
            continue
        theme, what = SYSTEM_HELP.get(action, ("Autres", action))
        sec[theme].append((" · ".join(phrases), what))
    sec["Écoute"].append(("(clic gauche sur l'icône du micro)", "Coupe / rétablit le micro"))

    t = cfg.settings.get("texte") or {}
    spoken = dict(DEFAULT_SPOKEN)
    spoken.update({str(k): str(v) for k, v in (t.get("ponctuation_dictee") or {}).items()})
    by_symbol: dict[str, list[str]] = {}
    for k, v in spoken.items():
        if v and k not in WHISPER_ONLY_VARIANTS:
            by_symbol.setdefault(v, []).append(k)
    for f in t.get("point_final_dicte") or ["point"]:
        by_symbol.setdefault(".", []).insert(0, f"{f} (en fin de phrase)")
    for k, v in ALONE_ONLY.items():
        by_symbol.setdefault(v, []).append(f"{k} (dit seul)")
    for sym, words in by_symbol.items():
        sec["Ponctuation"].append((" · ".join(dict.fromkeys(words)), _show_symbol(sym)))

    store = CommandStore()
    for c in sorted((c for c in store.items if c.source == "vocea"), key=lambda c: (c.app or "", c.phrase.lower())):
        said = c.phrase + (f"   (dans {c.app})" if c.app else "")
        what = summarize(c.steps) + ("   — désactivée" if c.disabled else "")
        sec["Raccourcis fournis"].append((said, what))

    sec["Cliquer"] += [
        ("cliquer valider · clique sur le bouton Annuler · cliquez sur Fichier",
         "Clique sur l'élément de la fenêtre qui porte ce nom (bouton, menu, lien, onglet…)"),
        ("clic droit sur Fichier", "Clic droit sur l'élément nommé"),
        ("double clic sur Documents", "Double clic sur l'élément nommé"),
        ("(un nom partiel suffit : « cliquer enregistrer » → « Enregistrer sous… »)",
         "Le pointeur revient ensuite à sa place"),
    ]
    sec["Touches et symboles"] += KEYS_EXAMPLES
    sec["Alphabet"] += [("tape alpha bravo charlie · tape maj kilo oscar papa oscar lima", "abc · Kopol"),
                        ("tape maj roméo  (ou « majuscule »)", "R"),
                        ("tape contrôle alpha", "Ctrl+A")]
    sec["Alphabet"] += [(f"tape {SPELLING_SHOWN.get(w, w)}", c) for w, c in SPELLING_ALPHABET.items()]
    sec["Ouvrir un programme"] += OPEN_EXAMPLES
    sep = "," if str(t.get("separateur_decimal", ".")).strip() == "," else "."
    if str(t.get("nombres", "chiffres")).lower() != "lettres":
        sec["Nombres"] += [("vingt-deux · deux mille vingt-six", "22 · 2026"),
                           ("le troisième étage", "le 3e étage"),
                           ("vingt pour cent", "20 %"),
                           ("vingt-sept virgule huit", f"27{sep}8"),
                           ("zéro six douze trente-quatre…", "06 12 34…")]
    from .nombres import dates
    exemple = dates("0302-1980", t.get("format_date", "JJ/MM/AAAA"))
    if exemple != "0302-1980":
        sec["Nombres"].append(("une date (Whisper écrit « 0302-1980 »)", exemple))
    else:
        sec["Nombres"].append(("(réglage « nombres : lettres »)", "Les nombres restent comme Whisper les écrit"))
    by_result: dict[str, list[str]] = {}
    for word, fn in FORMATTERS.items():
        if word in ("kamel", "collez"):            # variantes d'écoute, pas à apprendre
            continue
        by_result.setdefault(fn(["nom", "utilisateur"]), []).append(word)
    for result, words in by_result.items():
        sec["Code"].append((" · ".join(f"{w} nom utilisateur" for w in words), result))
    sec["Secrets"].append(("(vos commandes avec l'action « Secret »)",
                           "Windows Hello vérifie votre visage, puis Vocea tape le secret"))
    return [(k, v) for k, v in ((k, sec[k]) for k in ORDER) if v]


class AideTab(ttk.Frame):
    """Onglet en lecture seule : thèmes dépliés, recherche."""

    def __init__(self, nb, win) -> None:
        super().__init__(nb, padding=8)
        self.win = win
        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 8))
        ttk.Label(bar, text="Rechercher :").pack(side="left")
        self.v_search = tk.StringVar()
        ttk.Entry(bar, textvariable=self.v_search, width=30).pack(side="left", padx=(6, 16))
        self.v_search.trace_add("write", lambda *a: self.refresh())
        ttk.Label(bar, text="Les commandes fournies avec Vocea, par thème. Dites « ouvrir l'aide-mémoire » "
                            "pour revenir ici.", style="Muted.TLabel").pack(side="left")
        box = ttk.Frame(self)
        box.pack(fill="both", expand=True)
        s = ui.scale()
        self.tree = ttk.Treeview(box, columns=("effet",), show="tree headings", selectmode="browse")
        self.tree.heading("#0", text="Ce que vous dites")
        self.tree.heading("effet", text="Ce que ça fait")
        self.tree.column("#0", width=int(620 * s), stretch=True)
        self.tree.column("effet", width=int(520 * s), stretch=True)
        self.tree.tag_configure("theme", font=("Segoe UI", 11, "bold"))
        from .editor import bind_letter_jump
        bind_letter_jump(self.tree, label=lambda iid: self.tree.item(iid, "text"))
        sb = ttk.Scrollbar(box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="left", fill="y")
        self.count = tk.StringVar()
        ttk.Label(self, textvariable=self.count).pack(anchor="w", pady=(6, 0))
        self.bind("<Visibility>", lambda e: self.refresh() if not self.tree.get_children() else None)

    def refresh(self) -> None:
        q = normalize_phrase(self.v_search.get())
        self.tree.delete(*self.tree.get_children())
        total = 0
        for theme, rows in build_sections(self.win.engine.cfg):
            if q:
                rows = [r for r in rows if q in normalize_phrase(r[0]) or q in normalize_phrase(r[1])
                        or q in normalize_phrase(theme)]
            if not rows:
                continue
            parent = self.tree.insert("", "end", text=f"{theme}  ({len(rows)})", open=True, tags=("theme",))
            for said, what in rows:
                self.tree.insert(parent, "end", text=said, values=(what,))
            total += len(rows)
        self.count.set(f"{total} commandes et exemples")
