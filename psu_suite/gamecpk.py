"""gamecpk.py - read single files out of the installed game.cpk (70 GB; only the index and the file are read).

    python gamecpk.py list [filter]
    python gamecpk.py get <path in cpk> <out file>

The CPK's @UTF tables are XOR-encrypted (CriPakTools key: m = 0x655f, t = 0x4115). The index is cached in the temp
folder, keyed by game.cpk's size and time. Loose overrides in <game dir>/upsteam002 win over game.cpk in game.
"""
import os
import pickle
import struct
import sys
import tempfile
from . import cpkread  # noqa: E402

try:  # the game's folder: PSU_GAME_DIR, PSU settings, or found through Steam (psu.config)
    from psu import config as _config
    GAME_DIR = _config.game_dir()
except FileNotFoundError:
    GAME_DIR = os.environ.get("PSU_GAME_DIR", "")
OVERRIDE = "upsteam002"


def _dec(b):
    m, t = 0x655F, 0x4115
    out = bytearray(len(b))
    for i, c in enumerate(b):
        out[i] = c ^ (m & 0xFF)
        m = (m * t) & 0xFFFFFFFF
    return bytes(out)


def _utf(blob):
    n = struct.unpack_from("<I", blob, 8)[0]
    return cpkread.parse_utf(blob[:0x10] + _dec(blob[0x10:0x10 + n]), 0x10)


def index(game_dir=GAME_DIR):
    """{path: (offset, size, extract size)}"""
    path = os.path.join(game_dir, "game.cpk")
    st = os.stat(path)
    cache = os.path.join(tempfile.gettempdir(), f"psu_suite_gamecpk_{st.st_size}_{int(st.st_mtime)}.pkl")
    if os.path.exists(cache):
        with open(cache, "rb") as f:
            return pickle.load(f)
    with open(path, "rb") as f:
        _, _, h = _utf(f.read(0x800))
        h = h[0]
        f.seek(h["TocOffset"])
        _, _, rows = _utf(f.read(h["TocSize"]))
    base = min(h["TocOffset"], h["ContentOffset"])
    idx = {((r.get("DirName") or "") + "/" + r["FileName"]).lstrip("/"):
           (base + r["FileOffset"], r["FileSize"], r["ExtractSize"]) for r in rows}
    with open(cache, "wb") as f:
        pickle.dump(idx, f)
    return idx


def read(name, game_dir=GAME_DIR, idx=None, overrides=True):
    """A file as the game sees it: the loose override if there is one, else from game.cpk."""
    loose = os.path.join(game_dir, OVERRIDE, name)
    if overrides and os.path.isfile(loose):
        return open(loose, "rb").read()
    off, size, ext = (idx or index(game_dir))[name]
    with open(os.path.join(game_dir, "game.cpk"), "rb") as f:
        f.seek(off)
        raw = f.read(size)
    return cpkread.crilayla(raw) if size != ext else raw


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["list"]:
        for n in sorted(index()):
            if len(a) < 2 or a[1].lower() in n.lower():
                print(n)
    elif a[:1] == ["get"] and len(a) == 3:
        open(a[2], "wb").write(read(a[1], overrides=False))
        print("wrote", a[2])
    else:
        print(__doc__)
