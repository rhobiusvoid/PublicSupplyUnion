"""langfile.py - text overrides through the loose-file folder (no game.cpk repack).

    python tools/langfile.py build     # game.cpk language/<lang>/lang_01.bin + tools/lang_overrides.json
                                        #   -> <game dir>/upsteam002/language/<lang>/lang_01.bin
    python tools/langfile.py remove    # delete those override files again
    python tools/langfile.py show KEY  # print a key's text from game.cpk and from the override

lang_overrides.json = {"us": {"$ms_psy_00": "<English name>", ...}}. A key that exists gets its text replaced; a
missing key is appended (the BF_LANGUAGE table is not sorted). Close the game before build/remove.
"""
import json
import struct
import os
import sys
from . import csvb  # noqa: E402
from . import events_build as E  # noqa: E402
from . import gamecpk as G  # noqa: E402

from .workspace import TOOLS as HERE  # the workspace's tools folder (events.json, data files)
OVERRIDES = os.path.join(HERE, "lang_overrides.json")
TABLE = "BF_LANGUAGE"
FILE = "lang_01.bin"


def out_path(lang):
    return os.path.join(G.GAME_DIR, G.OVERRIDE, "language", lang, FILE)


def compact_pool(b):
    """The same file with its string pool rebuilt: every distinct string once (the game's jp file repeats ~14k
    strings, ~54 KB). Rows keep their text; only the pool offsets change."""
    _, ds, (toff, e1, e2, e3, doff) = csvb.parse_bytes(bytes(b))
    out = bytearray(b[:e1])
    pool, at = bytearray(4), {}  # the game's pools start with 4 zero bytes (offset 0 = empty)
    for d in ds:
        lo, _ = csvb.layout(d)
        for r in range(d["rows"]):
            for c, t in enumerate(d["ctypes"]):
                if t != 27:
                    continue
                pos = d["dataoff"] + r * d["stride"] + lo[c]
                v = struct.unpack_from("<Q", b, pos)[0]
                if not v:
                    continue
                raw = bytes(b[e1 + v:b.index(b"\0", e1 + v)])
                if raw not in at:
                    at[raw] = len(pool)
                    pool += raw + b"\0"
                struct.pack_into("<Q", out, pos, at[raw])
    out += pool
    while len(out) % 16:
        out.append(0)
    struct.pack_into("<2I", out, 20, len(out), len(out))  # e2, e3: end of the pool
    return bytes(out)


def apply(b, texts):
    """The game's file is zero-padded after the string pool (2.42 MB, ~374 KB of zeros); edit without the padding,
    then pad back to the same size, so the file never grows. A file without room (jp) gets its pool de-duplicated
    first (compact_pool)."""
    size = len(b)
    try:
        return _apply(b, texts, size)
    except AssertionError:
        e3 = E._parse(b)[2][3]
        return _apply(compact_pool(b[:e3]) + bytes(size - e3), texts, size)


def _apply(b, texts, size):
    e3 = E._parse(b)[2][3]
    assert not any(b[e3:]), "unexpected data after the string pool"
    b = b[:e3]
    rows = E.table_rows(b, TABLE)
    at = {r[0]: i for i, r in enumerate(rows)}
    new = [k for k in texts if k not in at]
    if new:
        b = E.set_rows(b, TABLE, len(rows) + len(new), template_row=0)
        for i, k in enumerate(new):
            at[k] = len(rows) + i
            b = E.set_cells(b, TABLE, at[k], {0: k})
    for k, v in texts.items():
        b = E.set_cells(b, TABLE, at[k], {1: v})
    assert len(b) <= size, "the overrides do not fit in the file's padding"
    return b + bytes(size - len(b)), len(new)


def build():
    ov = json.load(open(OVERRIDES, encoding="utf-8"))
    idx = G.index()
    for lang, texts in ov.items():
        texts = {k: v for k, v in texts.items() if not k.startswith("_")}
        b = G.read(f"language/{lang}/{FILE}", idx=idx)
        b2, added = apply(b, texts)
        check = {r[0]: r[1] for r in E.table_rows(b2, TABLE)}
        assert all(check[k] == v for k, v in texts.items())
        p = out_path(lang)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "wb").write(b2)
        print(f"{lang}: {len(texts)} texts ({added} new keys) -> {p}")


def remove():
    ov = json.load(open(OVERRIDES, encoding="utf-8"))
    for lang in ov:
        p = out_path(lang)
        if os.path.exists(p):
            os.remove(p)
            print("removed", p)


def show(key):
    idx = G.index()
    for lang in json.load(open(OVERRIDES, encoding="utf-8")):
        orig = {r[0]: r[1] for r in E.table_rows(G.read(f"language/{lang}/{FILE}", idx=idx), TABLE)}
        p = out_path(lang)
        cur = {r[0]: r[1] for r in E.table_rows(open(p, "rb").read(), TABLE)} if os.path.exists(p) else {}
        print(f"{lang}: game {orig.get(key)!r}  override {cur.get(key)!r}")


if __name__ == "__main__":
    if sys.argv[1:2] == ["build"]:
        build()
    elif sys.argv[1:2] == ["remove"]:
        remove()
    elif sys.argv[1:2] == ["show"] and len(sys.argv) == 3:
        show(sys.argv[2])
    else:
        print(__doc__)
