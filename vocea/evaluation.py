"""Analyse d'une lecture guidée : compare le texte attendu à ce que Vocea comprend,
en direct et avec plusieurs modèles/réglages, puis produit un rapport HTML.

python -m vocea.evaluation data/lecture/AAAAMMJJ_HHMMSS [--sans-ouvrir] [--configs turbo,large]
"""
from __future__ import annotations

import html
import json
import os
import re
import sys
import time
import wave
from pathlib import Path

import numpy as np

from . import lists
from .commands import match_text, split_commands
from .config import Config, normalize_phrase
from .textproc import TextProcessor

CONFIGS = {
    "turbo": ("large-v3-turbo", {"modele": "large-v3-turbo", "precision": "int8_float16"}, True),
    "turbo_sans_mots": ("turbo sans mots favoris", {"modele": "large-v3-turbo", "precision": "int8_float16"}, False),
    "turbo_f16": ("turbo float16", {"modele": "large-v3-turbo", "precision": "float16"}, True),
    "large": ("large-v3 (réglage actuel)", {"modele": "large-v3", "precision": "int8_float16"}, True),
}


# ----------------------------------------------------------------- comparaison
# Même mot, autre écriture : « trois » = « 3 » (réglage « nombres »), « euros » = « € »…
_NUMBER_WORDS = {"zéro": "0", "deux": "2", "trois": "3", "quatre": "4", "cinq": "5", "six": "6", "sept": "7",
                 "huit": "8", "neuf": "9", "dix": "10", "onze": "11", "douze": "12", "treize": "13",
                 "quatorze": "14", "quinze": "15", "seize": "16", "vingt": "20"}
_SAME = {**_NUMBER_WORDS, "euros": "€", "euro": "€"}


def words(s: str) -> list[str]:
    """Mots comparés : sans ponctuation ni majuscules, nombres et symboles sous une seule forme."""
    s = s.replace("’", "'").replace("\\n", " ").lower()
    s = re.sub(r"\bpour ?cent\b", "%", s)
    s = re.sub(r"(\d)\s*([€%])", r"\1 \2", s)          # « 15% » = « 15 % », « 49,90€ » = « 49,90 € »
    return [_SAME.get(w, w) for w in re.findall(r"[\w'%€-]+", s)]


def align(ref: list[str], hyp: list[str]) -> tuple[int, list[tuple[str, str, str]]]:
    """Distance d'édition mot à mot + alignement : [(op, mot_ref, mot_hyp)] op ∈ = ~ - +"""
    n, m = len(ref), len(hyp)
    d = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        d[i][0] = i
    for j in range(m + 1):
        d[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (ref[i - 1] != hyp[j - 1]))
    ops, i, j = [], n, m
    while i or j:
        if i and j and d[i][j] == d[i - 1][j - 1] + (ref[i - 1] != hyp[j - 1]):
            ops.append(("=" if ref[i - 1] == hyp[j - 1] else "~", ref[i - 1], hyp[j - 1]))
            i, j = i - 1, j - 1
        elif i and d[i][j] == d[i - 1][j] + 1:
            ops.append(("-", ref[i - 1], ""))
            i -= 1
        else:
            ops.append(("+", "", hyp[j - 1]))
            j -= 1
    return d[n][m], ops[::-1]


def expected_parts(attendu: str) -> tuple[str, list[str]]:
    cmds = [normalize_phrase(c) for c in re.findall(r"\{([^}]*)\}", attendu)]
    text = re.sub(r"\{[^}]*\}", "", attendu).replace("\\n", "\n").strip()
    return text, cmds


def command_key(c: str) -> str:
    """Ce que fait une commande : « tapez un trait » et « tapez entrée » font tous deux Entrée."""
    steps = lists.parse_key(c)
    return str(steps) if steps else normalize_phrase(c)


def pipeline(raw: str, tp: TextProcessor, cands: set[str]) -> tuple[str, list[str]]:
    """Même traitement que le moteur (commandes, « taper … », ponctuation, vocabulaire)."""
    vtext = tp.apply_vocab(raw)
    if len(normalize_phrase(raw).split()) <= 6:
        m = match_text(vtext, cands, 90)
        if m:
            return "", [m]
    if normalize_phrase(vtext) not in cands and len(normalize_phrase(raw).split()) <= 8             and lists.parse_key(vtext):
        return "", [normalize_phrase(vtext)]
    rest, cmds = split_commands(vtext, cands)
    if cmds and not rest.strip(" ,;:.!?…"):
        return "", cmds
    text = rest.rstrip(" ,;:") if cmds else raw
    text = re.sub(r"\s*(\.\.\.|…)\s*$", "", re.sub(r"^\s*(\.\.\.|…)\s*", "", text))
    return tp.process(text, None), cmds


def same_text(a: str, b: str) -> bool:
    norm = lambda s: re.sub(r"\s+", " ", s.replace(" ", " ").replace("\xa0", " ")).strip().rstrip(".")
    return norm(a) == norm(b)


def score(item: dict, out: str, cmds: list[str]) -> dict:
    exp_text, exp_cmds = expected_parts(item["attendu"])
    dist, ops = align(words(exp_text), words(out))
    ok_cmds = [command_key(c) for c in cmds] == [command_key(c) for c in exp_cmds]
    return {"sortie": out, "commandes": cmds, "erreurs": dist, "mots": max(len(words(exp_text)), 1),
            "ops": ops, "exacte": same_text(out, exp_text) and ok_cmds, "commandes_ok": ok_cmds}


# ----------------------------------------------------------------- exécution
def read_wav(p: Path) -> np.ndarray:
    with wave.open(str(p)) as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768


def evaluate(session: Path, config_keys: list[str], log=print) -> dict:
    cfg = Config()
    tp = TextProcessor(cfg.settings, cfg.vocab_words, cfg.vocab_replacements)
    cands = cfg.all_command_phrases() | set(cfg.system_phrases())
    items = [json.loads(l) for l in (session / "session.jsonl").read_text(encoding="utf-8").splitlines() if l]
    audios = [read_wav(session / it["fichier"]) for it in items]
    results = {"items": items, "configs": {}}

    # en direct : ce que Vocea a compris pendant la lecture (prises de parole successives)
    if any(it.get("direct") for it in items):
        direct = []
        for it in items:
            out, cmds = pipeline(" ".join(t.strip() for t in it.get("direct", [])), tp, cands)
            direct.append(score(it, out, cmds))
        results["configs"]["direct"] = {"nom": "en direct (pendant la lecture)", "res": direct, "temps": None}

    from .asr import Transcriber
    base = dict(cfg.section("reconnaissance"))
    for key in config_keys:
        name, over, use_hot = CONFIGS[key]
        log(f"Analyse avec {name}…")
        tr = Transcriber(dict(base, **over))
        try:
            tr.load()
        except Exception as ex:
            log(f"  impossible de charger {name} : {ex}")
            continue
        res, total = [], 0.0
        for it, a in zip(items, audios):
            t = time.perf_counter()
            raw, _ = tr.transcribe(a, hotwords=cfg.hotwords() if use_hot else "")
            total += time.perf_counter() - t
            out, cmds = pipeline(raw, tp, cands)
            r = score(it, out, cmds)
            r["brut"] = raw
            res.append(r)
        results["configs"][key] = {"nom": name, "res": res, "temps": total / max(len(items), 1)}
        del tr
    return results


# ----------------------------------------------------------------- rapport
CSS = """
:root{--bg:#fafaf7;--fg:#1d1d1b;--mute:#6b6b66;--line:#e4e2dc;--card:#fff;--bad:#c0392b;--badbg:#fdecea;
--good:#1e7e34;--goodbg:#e6f4ea;--ins:#8a5a00;--insbg:#fff4d6;--acc:#2f5d9e}
@media (prefers-color-scheme:dark){:root{--bg:#18181a;--fg:#ececea;--mute:#9a9a94;--line:#2e2e31;--card:#202023;
--bad:#ff8a7a;--badbg:#3a2220;--good:#7fd38f;--goodbg:#1d3324;--ins:#f0c060;--insbg:#3a3020;--acc:#8fb4ff}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 "Segoe UI",system-ui,sans-serif}
main{max-width:1100px;margin:0 auto;padding:32px 20px 60px}h1{font-size:26px;margin:0 0 4px}
.sub{color:var(--mute);margin:0 0 28px}h2{font-size:18px;margin:36px 0 12px}
table{border-collapse:collapse;width:100%;background:var(--card);border:1px solid var(--line);border-radius:10px;overflow:hidden}
th,td{padding:8px 12px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
th{font-weight:600;color:var(--mute);font-size:13px}td.n{font-variant-numeric:tabular-nums;text-align:right}
.best{font-weight:700;color:var(--good)}.card{background:var(--card);border:1px solid var(--line);border-radius:10px;
padding:14px 16px;margin:0 0 12px}.ref{font-weight:600;margin-bottom:8px}.row{display:grid;grid-template-columns:190px 1fr;
gap:10px;padding:3px 0;font-size:14px}.lab{color:var(--mute)}.ok{color:var(--good)}del{background:var(--badbg);
color:var(--bad);text-decoration:line-through}ins{background:var(--insbg);color:var(--ins);text-decoration:none}
.sw{background:var(--badbg);color:var(--bad);border-radius:3px;padding:0 2px}.tag{font-size:12px;border-radius:99px;
padding:1px 8px;margin-left:6px}.t-ok{background:var(--goodbg);color:var(--good)}.t-ko{background:var(--badbg);color:var(--bad)}
.filters{margin:0 0 14px}label{margin-right:16px;color:var(--mute)}
@media (max-width:700px){.row{grid-template-columns:1fr}}
"""


def render_ops(ops) -> str:
    out = []
    for op, r, h in ops:
        if op == "=":
            out.append(html.escape(h))
        elif op == "~":
            out.append(f'<span class="sw" title="attendu : {html.escape(r)}">{html.escape(h)}</span>')
        elif op == "-":
            out.append(f"<del>{html.escape(r)}</del>")
        else:
            out.append(f"<ins>{html.escape(h)}</ins>")
    return " ".join(out)


def realign(items: list[dict], res: list[dict]) -> tuple[int, int, list[list]]:
    """Aligne TOUT le texte attendu sur TOUT le texte compris, puis répartit les écarts par phrase.
    Insensible au découpage : une phrase coupée en deux ou deux phrases fusionnées ne décalent rien."""
    ref, owner = [], []
    for i, it in enumerate(items):
        ws = words(expected_parts(it["attendu"])[0])
        ref += ws
        owner += [i] * len(ws)
    hyp = words(" ".join(r["sortie"] for r in res))
    dist, ops = align(ref, hyp)
    per: list[list] = [[] for _ in items]
    ri, cur = 0, 0
    for op in ops:
        if op[0] != "+":
            cur = owner[ri]
            ri += 1
        per[cur].append(op)
    return dist, len(ref), per


def command_score(items: list[dict], res: list[dict]) -> tuple[int, int]:
    from collections import Counter
    exp = Counter(command_key(c) for it in items for c in expected_parts(it["attendu"])[1])
    got = Counter(command_key(c) for r in res for c in r["commandes"])
    return sum(min(n, got[c]) for c, n in exp.items()), sum(exp.values())


def report(results: dict, session: Path) -> Path:
    items, confs = results["items"], results["configs"]
    stats = {}
    for k, c in confs.items():
        dist, n, per = realign(items, c["res"])
        ok, tot = command_score(items, c["res"])
        errs = [sum(o[0] != "=" for o in p) for p in per]
        stats[k] = {"wer": 100 * dist / max(n, 1), "per": per, "errs": errs, "cmd": (ok, tot),
                    "exactes": sum(1 for i, e in enumerate(errs) if e == 0 and words(expected_parts(items[i]["attendu"])[0]))}
    best = min(stats, key=lambda k: stats[k]["wer"])
    n_text = sum(1 for it in items if words(expected_parts(it["attendu"])[0]))
    rows = []
    for k, c in confs.items():
        s = stats[k]
        t = f"{c['temps'] * 1000:.0f} ms" if c.get("temps") else "—"
        cls = ' class="best"' if k == best else ""
        rows.append(f"<tr><td{cls}>{html.escape(c['nom'])}</td><td class='n'{cls}>{s['wer']:.1f} %</td>"
                    f"<td class='n'>{s['exactes']} / {n_text}</td><td class='n'>{s['cmd'][0]} / {s['cmd'][1]}</td>"
                    f"<td class='n'>{t}</td></tr>")
    cards = []
    for i, it in enumerate(items):
        any_err = any(stats[k]["errs"][i] for k in confs)
        lines = []
        for k, c in confs.items():
            e = stats[k]["errs"][i]
            tag = '<span class="tag t-ok">exact</span>' if not e else f'<span class="tag t-ko">{e} err.</span>'
            lines.append(f'<div class="row"><div class="lab">{html.escape(c["nom"])}</div>'
                         f'<div>{render_ops(stats[k]["per"][i]) or "<span class=lab>(rien)</span>"}{tag}</div></div>')
        cards.append(f'<div class="card{" err" if any_err else ""}"><div class="ref">{it["n"]}. '
                     f'{html.escape(it["attendu"])}</div>{"".join(lines)}</div>')
    cmd_lines = "".join(
        f"<div class='row'><div class='lab'>{html.escape(c['nom'])}</div><div>"
        f"{html.escape(', '.join(x for r in c['res'] for x in r['commandes']) or '—')}</div></div>"
        for c in confs.values())
    page = f"""<!doctype html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Rapport de lecture Vocea</title>
<style>{CSS}</style></head><body><main>
<h1>Rapport de lecture</h1><p class="sub">Session {html.escape(session.name)} · {len(items)} phrases ·
erreurs = mots manquants, en trop ou différents (la ponctuation et les majuscules ne comptent pas).
Le texte compris est réaligné sur le texte d'origine : une phrase coupée ou fusionnée ne décale rien.</p>
<h2>Résumé</h2><table><tr><th>Configuration</th><th>Taux d'erreur (mots)</th><th>Phrases exactes</th>
<th>Commandes reconnues</th><th>Temps / phrase</th></tr>{''.join(rows)}</table>
<h2>Commandes détectées</h2><div class="card">{cmd_lines}</div>
<h2>Détail par phrase</h2><div class="filters"><label><input type="checkbox" id="only"> n'afficher que les phrases avec erreurs</label>
<span class="lab"><span class="sw">mot</span> différent (survol = attendu) · <del>manquant</del> · <ins>en trop</ins></span></div>
{''.join(cards)}
</main><script>
const c=document.getElementById('only');c.addEventListener('change',()=>{{
document.querySelectorAll('.card').forEach(e=>{{e.style.display=(c.checked&&!e.classList.contains('err'))?'none':''}})}});
</script></body></html>"""
    out = session / "rapport.html"
    out.write_text(page, encoding="utf-8")
    # résumé lisible par la machine (pour comparer plusieurs sessions)
    summary = {k: {"nom": c["nom"], "taux_erreur": round(stats[k]["wer"], 2), "exactes": stats[k]["exactes"],
                   "commandes": list(stats[k]["cmd"]), "temps": c.get("temps")} for k, c in confs.items()}
    (session / "resume.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    detail = [{"n": it["n"], "attendu": it["attendu"],
               **{k: {"sortie": c["res"][i]["sortie"], "brut": c["res"][i].get("brut"),
                      "commandes": c["res"][i]["commandes"], "erreurs": stats[k]["errs"][i]}
                  for k, c in confs.items()}} for i, it in enumerate(items)]
    (session / "resultats.json").write_text(json.dumps(detail, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


def load_results(session: Path) -> dict:
    """Recharge une analyse déjà faite (pour régénérer le rapport sans recalculer)."""
    items = [json.loads(l) for l in (session / "session.jsonl").read_text(encoding="utf-8").splitlines() if l]
    detail = json.loads((session / "resultats.json").read_text(encoding="utf-8"))
    resume = json.loads((session / "resume.json").read_text(encoding="utf-8"))
    confs = {}
    for k, meta in resume.items():
        confs[k] = {"nom": meta["nom"], "temps": meta.get("temps"),
                    "res": [{"sortie": d[k]["sortie"], "commandes": d[k]["commandes"], "brut": d[k].get("brut")}
                            for d in detail]}
    return {"items": items, "configs": confs}


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    session = Path(argv[0])
    keys = list(CONFIGS)
    for a in argv[1:]:
        if a.startswith("--configs="):
            keys = [k for k in a.split("=", 1)[1].split(",") if k in CONFIGS]
    log_file = session / "analyse.log"

    def log(msg):
        with open(log_file, "a", encoding="utf-8") as f:
            f.write(msg + "\n")
        if sys.stdout:
            try:
                print(msg)
            except Exception:
                pass

    try:
        if "--rapport-seul" in argv and (session / "resultats.json").exists():
            res = load_results(session)
        else:
            res = evaluate(session, keys, log)
        out = report(res, session)
        log(f"Rapport : {out}")
        if "--sans-ouvrir" not in argv:
            os.startfile(str(out))
    except Exception:
        import traceback
        log(traceback.format_exc())
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
