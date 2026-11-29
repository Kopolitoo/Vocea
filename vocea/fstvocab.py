"""Lit le vocabulaire d'un modèle Vosk depuis la table de symboles de Gr.fst (format OpenFST)."""
from __future__ import annotations

import struct
from pathlib import Path

FST_MAGIC = 2125659606
SYMTAB_MAGIC = 2125658996


class _Reader:
    def __init__(self, data: bytes) -> None:
        self.d = data
        self.p = 0

    def i32(self) -> int:
        v = struct.unpack_from("<i", self.d, self.p)[0]
        self.p += 4
        return v

    def i64(self) -> int:
        v = struct.unpack_from("<q", self.d, self.p)[0]
        self.p += 8
        return v

    def u64(self) -> int:
        v = struct.unpack_from("<Q", self.d, self.p)[0]
        self.p += 8
        return v

    def string(self) -> str:
        n = self.i32()
        s = self.d[self.p:self.p + n]
        self.p += n
        return s.decode("utf-8", "replace")


def _symtab(r: _Reader) -> list[str]:
    if r.i32() != SYMTAB_MAGIC:
        raise ValueError("table de symboles invalide")
    r.string()          # nom
    r.i64()             # available_key
    size = r.i64()
    words = []
    for _ in range(size):
        words.append(r.string())
        r.i64()
    return words


def read_vocab(model_dir: Path) -> set[str] | None:
    """Renvoie l'ensemble des mots connus, ou None si illisible."""
    words_txt = model_dir / "graph" / "words.txt"
    if words_txt.exists():
        return {l.split()[0] for l in words_txt.read_text(encoding="utf-8").splitlines() if l.strip()}
    fst = model_dir / "graph" / "Gr.fst"
    if not fst.exists():
        return None
    data = fst.read_bytes()
    r = _Reader(data)
    try:
        if r.i32() != FST_MAGIC:
            return None
        r.string()      # type de FST
        r.string()      # type d'arc
        r.i32()         # version
        flags = r.i32()
        r.u64()         # propriétés
        r.i64(); r.i64(); r.i64()  # start, numstates, numarcs
        isyms = _symtab(r) if flags & 1 else None
        osyms = _symtab(r) if flags & 2 else None
        syms = osyms or isyms
        return set(syms) if syms else None
    except Exception:
        return None
