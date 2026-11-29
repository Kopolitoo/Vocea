import struct
import sys
from pathlib import Path

import numpy as np
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vocea import learn
from vocea.dragon_import import is_sensitive, parse_commands_dat
from vocea.textproc import TextProcessor


# ------------------------------------------------------------ format .dat synthétique
def cs(s: str) -> bytes:
    b = s.encode("cp1252")
    return (bytes([len(b)]) if len(b) < 255 else b"\xff" + struct.pack("<H", len(b))) + b


def record(name, typ, content: bytes, app=None, lists=(), group="") -> bytes:
    out = cs(name) + struct.pack("<I", len(lists)) + b"".join(cs(l) for l in lists)
    out += cs("") + cs(group) + bytes([1 if app else 0]) + b"\xFD\x02\xF8\xFF" + b"\x00" * 8
    if app:
        out += cs(app) + cs("Produit") + cs("Editeur")
    out += struct.pack("<I", 0) + struct.pack("<I", typ) + b"\x00" * 6 + content
    return out


def build_dat(records: list[bytes]) -> bytes:
    head = b"LHSP" + bytes.fromhex("070287000000000000000000") + b"\x04" + struct.pack("<I", len(records))
    assert len(head) == 21
    return head + b"".join(records)


def test_dat_synthetique():
    rtf = r"{\rtf1\ansi bonjour\par}"
    data = build_dat([
        record("ma signature", 1, cs(rtf) + cs("Cordialement,\r\nMoi")),
        record("remonte", 3, struct.pack("<I", 1) + bytes([1, 0x26, 4]), app="explorer"),
        record("rapport", 3, struct.pack("<I", 3) + bytes([1, 0x53, 2]) + bytes([3]) + struct.pack("<I", 500)
               + bytes([11]) + cs("ok")),
        record("capture", 4, cs('Sub Main\r\n  SendSystemKeys "{Win+Shift+S}"\r\nEnd Sub\r\n')),
        record("page haut", 17, cs("{PgPréc}")),
        record("clic fenêtre", 2, struct.pack("<I", 0) + struct.pack("<I", 0)),
        record("efface <n> fois", 16, cs("Sub Main\r\nEnd Sub"), lists=("n",)),
        record("démo", 17, cs("{Ctrl+z}"), group="Exemples"),
    ])
    glob, apps, rejected = parse_commands_dat(data)
    assert glob["ma signature"] == {"texte": "Cordialement,\r\nMoi"}
    assert apps == {"explorer.exe": {"remonte": {"touches": "alt+up"}}}
    assert glob["rapport"] == [{"touches": "ctrl+s"}, {"attendre": 500}, {"texte": "ok"}]
    assert glob["capture"] == {"touches": "win+shift+s"}
    assert glob["page haut"] == {"touches": "pageup"}
    assert len(rejected) == 3 and not any(k in glob for k in ("clic fenêtre", "démo"))


def test_donnees_sensibles():
    assert is_sensitive("numéro de carte bleue", {"texte": "1234"})
    assert is_sensitive("divers", {"texte": "4111 1111 1111 1111"})          # carte (Luhn)
    assert is_sensitive("divers", {"texte": "Abc@d3fgH!"})                   # mot de passe
    assert not is_sensitive("mon mail", {"texte": "prenom.nom@exemple.fr"})
    assert not is_sensitive("mon site", {"texte": "https://exemple.fr/a?b=1"})
    assert not is_sensitive("snippet", {"texte": "for (byte i = 0; i < 1; i++) {"})


# ------------------------------------------------------------ apprentissage
def test_apprentissage(tmp_path, monkeypatch):
    monkeypatch.setattr(learn, "LEARNED_FILE", tmp_path / "vocabulaire_appris.yaml")
    monkeypatch.setattr(learn, "SAMPLES_DIR", tmp_path / "prononciations")
    l = learn.PronunciationLearner("NC2I")
    a = np.zeros(1600, dtype=np.float32)
    for heard in ("N.C. 2 I.", "Enne c'est deux i", "N.C. 2 I", "NC2I."):
        l.add(a, heard)
    v = l.variants()
    assert v == [("N.C. 2 I", 2, False), ("Enne c'est deux i", 1, False), ("NC2I", 1, True)]
    l.save(["N.C. 2 I", "Enne c'est deux i"])
    data = yaml.safe_load((tmp_path / "vocabulaire_appris.yaml").read_text(encoding="utf-8"))
    assert data["mots_prioritaires"] == ["NC2I"]
    assert data["remplacements"] == {"N.C. 2 I": "NC2I", "Enne c'est deux i": "NC2I"}
    assert len(list((tmp_path / "prononciations" / "nc2i").glob("*.wav"))) == 4

    t = TextProcessor({"texte": {}}, [], data["remplacements"])
    assert t.process("J'ai reçu le N.C. 2 I hier.", None) == "J'ai reçu le NC2I hier."
    assert t.process("Enne c'est deux i, c'est validé.", None) == "NC2I, c'est validé."
    assert t.apply_vocab("N. C. 2 I") == "NC2I"
    assert t.apply_vocab("le NC2 I et le N.C.2I") == "le NC2I et le NC2I"
    assert t.apply_vocab("une NC2IX") == "une NC2IX"          # pas au milieu d'un mot
