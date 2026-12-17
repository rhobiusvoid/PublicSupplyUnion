"""CRI CPK archives: the installed game.cpk (about 70 GB) is read through its index, one file at a time.

The CPK's @UTF tables are XOR-encrypted (key m = 0x655f, t = 0x4115, as in CriPakTools); compressed entries use
CRILAYLA. Two ways to read a file:

  GameArchive().read_stock(path) the STOCK file from game.cpk: what builders must start from
  GameArchive().read(path)       the stock file, or the one from a mod folder being viewed (PSU_OVERLAY)
  GameArchive().read_live(path)  what the game loads: a loose override in <game>/upsteam002 wins over game.cpk.
                                 That folder holds mod output, so building from it would feed our own output back in.
"""
import hashlib
import os
import pickle
import struct

from .. import config

OVERRIDE_DIR = "upsteam002"


# ---------------------------------------------------------------- @UTF tables
def _xor(b):
    m, t = 0x655F, 0x4115
    out = bytearray(len(b))
    for i, c in enumerate(b):
        out[i] = c ^ (m & 0xFF)
        m = (m * t) & 0xFFFFFFFF
    return bytes(out)


def _val(buf, p, typ, cstr, data):
    fmt = {0: ">B", 1: ">b", 2: ">H", 3: ">h", 4: ">I", 5: ">i", 6: ">Q", 7: ">q", 8: ">f", 9: ">d"}.get(typ)
    if fmt:
        n = struct.calcsize(fmt)
        return struct.unpack_from(fmt, buf, p)[0], p + n
    if typ == 0xA:
        return cstr(struct.unpack_from(">I", buf, p)[0]), p + 4
    if typ == 0xB:
        o, s = struct.unpack_from(">II", buf, p)
        return ("data", data + o, s), p + 8
    if typ == 0xC:
        return bytes(buf[p:p + 16]), p + 16
    raise ValueError(f"unknown @UTF value type {typ}")


def parse_utf(buf, off=0):
    """An @UTF table at buf[off:] -> (name, rows as dicts)."""
    if buf[off:off + 4] != b"@UTF":
        raise ValueError(f"no @UTF table at {off}")
    base = off + 8
    _, rows_off, str_off, data_off, name_off, ncols, rowlen, nrows = struct.unpack_from(">HHIIIHHI", buf, base)
    strings, data = base + str_off, base + data_off

    def cstr(o):
        s = strings + o
        return bytes(buf[s:buf.index(b"\0", s)]).decode("utf-8", "replace")

    p, cols = base + 24, []
    for _ in range(ncols):
        flags = buf[p]
        noff = struct.unpack_from(">I", buf, p + 1)[0]
        p += 5
        const = None
        if flags & 0xF0 == 0x30:
            const, p = _val(buf, p, flags & 0x0F, cstr, data)
        cols.append((cstr(noff), flags & 0xF0, flags & 0x0F, const))
    rows = []
    for r in range(nrows):
        q, row = base + rows_off + r * rowlen, {}
        for cname, stor, typ, const in cols:
            if stor == 0x50:
                row[cname], q = _val(buf, q, typ, cstr, data)
            else:
                row[cname] = const if stor == 0x30 else None
        rows.append(row)
    return cstr(name_off), rows


def _utf_block(blob):
    """An @UTF block (16-byte header + table), plain (the server's data patch) or XOR-encrypted (game.cpk)."""
    if blob[0x10:0x14] == b"@UTF":
        return parse_utf(blob, 0x10)
    n = struct.unpack_from("<I", blob, 8)[0]
    return parse_utf(blob[:0x10] + _xor(blob[0x10:0x10 + n]), 0x10)


def toc(buf):
    """A CPK held in memory -> {path: (offset, stored size, extracted size)}"""
    if buf[:4] != b"CPK ":
        raise ValueError("not a CPK archive")
    _, h = _utf_block(buf[:0x800])
    h = h[0]
    toc_off, content_off = h.get("TocOffset"), h.get("ContentOffset")
    if not toc_off:
        return {}
    _, rows = _utf_block(buf[toc_off:toc_off + h["TocSize"]])
    base = min(x for x in (toc_off, content_off) if x)
    return {((r.get("DirName") or "") + "/" + r["FileName"]).lstrip("/"):
            (base + r["FileOffset"], r["FileSize"], r["ExtractSize"]) for r in rows}


class PatchArchive:
    """The server's data patch: the parameter tables (unit_param.bin, weapon_param.bin ...) the server sends to the
    game at login, a CPK held base64 in a JSON response (Public Military Union: srv/fixtures/datadownload.json).
    Read-only here: the server applies a unit's table changes itself."""

    def __init__(self, path=None):
        import base64
        import json
        self.path = path or config.patch_path()
        with open(self.path, encoding="utf-8") as f:
            self.cpk = base64.b64decode(json.load(f)["downloadData"])
        self._toc = toc(self.cpk)

    def names(self):
        return sorted(self._toc)

    def read(self, name):
        """A file by name (the folder part may be left out: 'weapon_param.bin')."""
        key = name if name in self._toc else next((k for k in self._toc if k.split("/")[-1] == name), None)
        if key is None:
            raise FileNotFoundError(f"{name} is not in the data patch")
        off, size, ext = self._toc[key]
        raw = self.cpk[off:off + size]
        return crilayla(raw) if size != ext else raw


# ---------------------------------------------------------------- CRILAYLA
def _crilayla(src):
    if src[:8] != b"CRILAYLA":
        raise ValueError("not a CRILAYLA block")
    usize, hsize = struct.unpack_from("<II", src, 8)
    comp_end = 16 + hsize
    raw_tail = src[comp_end:comp_end + 0x100]  # the first 0x100 output bytes are stored raw after the body
    out = bytearray(usize + 0x100)
    out_pos, in_pos = usize + 0x100 - 1, comp_end - 1
    pool = left = 0

    def bits(n):
        nonlocal in_pos, pool, left
        v = 0
        for _ in range(n):
            if left == 0:
                pool, in_pos, left = src[in_pos], in_pos - 1, 8
            left -= 1
            v = (v << 1) | ((pool >> left) & 1)
        return v

    written = 0
    while written < usize:
        if bits(1):
            offset, length = bits(13) + 3, 3
            for lb in (2, 3, 5, 8):
                lv = bits(lb)
                length += lv
                if lv != (1 << lb) - 1:
                    break
            else:
                while True:
                    lv = bits(8)
                    length += lv
                    if lv != 255:
                        break
            for _ in range(length):
                out[out_pos] = out[out_pos + offset]
                out_pos -= 1
            written += length
        else:
            out[out_pos] = bits(8)
            out_pos -= 1
            written += 1
    out[0:0x100] = raw_tail
    return bytes(out)


_MEM = {}
CACHE_MAX = 512 << 20  # the disk cache keeps the most recently used decompressed blocks up to this size
_pruned = set()


def prune_cache(d, cap=CACHE_MAX):
    """Delete the least recently used files of a cache folder until it is under cap bytes (a read touches a file's
    time, see cached_crilayla). Every Save makes new blocks, so without this the folder only grows (2 GB by 12-17).
    -> (files deleted, bytes freed)"""
    try:
        ents = []
        for e in os.scandir(d):
            if e.is_file():
                st = e.stat()
                ents.append((st.st_mtime, st.st_size, e.path))
    except OSError:
        return 0, 0
    total = sum(s for _, s, _ in ents)
    gone = freed = 0
    for _, s, p in sorted(ents):
        if total <= cap:
            break
        try:
            os.remove(p)
        except OSError:
            continue
        total -= s
        freed += s
        gone += 1
    return gone, freed


def cached_crilayla(src, d, cap=CACHE_MAX):
    """A CRILAYLA block through the disk cache folder d (most recently used kept, up to cap bytes)."""
    k = hashlib.blake2b(bytes(src), digest_size=16).hexdigest()
    if k in _MEM:
        return _MEM[k]
    p = os.path.join(d, k)
    try:
        with open(p, "rb") as f:
            out = f.read()
        try:
            os.utime(p)  # used now: keep it over older blocks
        except OSError:
            pass
    except OSError:
        out = _crilayla(src)
        try:
            os.makedirs(d, exist_ok=True)
            with open(p + ".tmp", "wb") as f:
                f.write(out)
            os.replace(p + ".tmp", p)
        except OSError:
            pass
        if d not in _pruned:  # once per run, after the first new block
            _pruned.add(d)
            prune_cache(d, cap)
    _MEM[k] = out
    return out


def crilayla(src):
    """Decompress a CRILAYLA block (cached in memory and on disk: the pure-Python decoder is slow)."""
    return cached_crilayla(src, os.path.join(config.cache_dir(), "crilayla"))


# ---------------------------------------------------------------- the installed game
class GameArchive:
    """The installed game.cpk: index() {path: (offset, stored size, extracted size)}, read(), read_live()."""

    def __init__(self, game_dir=None, overlays=None):
        self.game_dir = game_dir or config.game_dir()
        self.cpk_path = os.path.join(self.game_dir, "game.cpk")
        self._index = None
        # mod folders to VIEW (laid out like the game's): their files win in read() and `in`; builders use read_stock
        if overlays is None:
            overlays = [d for d in os.environ.get("PSU_OVERLAY", "").split(os.pathsep) if d]
        self.overlays = [d for d in overlays if os.path.isdir(d)]

    def _overlay(self, path):
        for d in self.overlays:
            p = os.path.join(d, *path.split("/"))
            if os.path.isfile(p):
                return p
        return None

    def index(self):
        if self._index is None:
            st = os.stat(self.cpk_path)
            cache = os.path.join(config.cache_dir(), f"gamecpk_{st.st_size}_{int(st.st_mtime)}.pkl")
            try:
                with open(cache, "rb") as f:
                    self._index = pickle.load(f)
            except (OSError, pickle.UnpicklingError, EOFError):
                with open(self.cpk_path, "rb") as f:
                    _, h = _utf_block(f.read(0x800))
                    h = h[0]
                    f.seek(h["TocOffset"])
                    _, rows = _utf_block(f.read(h["TocSize"]))
                base = min(h["TocOffset"], h["ContentOffset"])
                self._index = {((r.get("DirName") or "") + "/" + r["FileName"]).lstrip("/"):
                               (base + r["FileOffset"], r["FileSize"], r["ExtractSize"]) for r in rows}
                with open(cache, "wb") as f:
                    pickle.dump(self._index, f)
        return self._index

    def __contains__(self, path):
        return path in self.index() or self._overlay(path) is not None

    def names(self, prefix="", suffix=""):
        found = {n for n in self.index() if n.startswith(prefix) and n.endswith(suffix)}
        for d in self.overlays:
            for root, _, files in os.walk(d):
                for f in files:
                    n = os.path.relpath(os.path.join(root, f), d).replace(os.sep, "/")
                    if n.startswith(prefix) and n.endswith(suffix):
                        found.add(n)
        return sorted(found)

    def read(self, path):
        """The file from a viewed mod folder if one has it, else the stock file."""
        p = self._overlay(path)
        if p:
            with open(p, "rb") as f:
                return f.read()
        return self.read_stock(path)

    def read_stock(self, path):
        """The stock file from game.cpk: what builders must start from."""
        try:
            off, size, ext = self.index()[path]
        except KeyError:
            raise FileNotFoundError(f"{path} is not in game.cpk") from None
        with open(self.cpk_path, "rb") as f:
            f.seek(off)
            raw = f.read(size)
        return crilayla(raw) if size != ext else raw

    def read_live(self, path):
        """The file as the game loads it: the loose override (mod output) if there is one, else the stock file."""
        loose = os.path.join(self.game_dir, OVERRIDE_DIR, path)
        if os.path.isfile(loose):
            with open(loose, "rb") as f:
                return f.read()
        return self.read_stock(path)


_DEFAULT = None


def game():
    """The shared GameArchive for the configured game folder."""
    global _DEFAULT
    if _DEFAULT is None:
        _DEFAULT = GameArchive()
    return _DEFAULT
