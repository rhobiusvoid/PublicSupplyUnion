"""FPK packs ("FPK\\0"): animation banks, models' companion packs, paint packs (color_change), aim packs ...

Layout (little-endian): "FPK\\0", u32 entry count, u32 0x10, u32 data start; entries of 0x50 bytes: name[0x40],
u32 offset (from the data start), u32 size, u32 size padded to the pack's alignment, u32 0. Entry data follows in
entry order, each padded with zeros. The data start is the header rounded up to the alignment.

Two families in the game (surveyed 2026-12-10):
  - alignment 16, entries sorted by name ignoring case (unit_defcol.fpk puts "gm__00" after "gmg_00");
  - alignment 256, entries in a fixed order that is NOT sorted (paint packs: <model>_model.bfccbin must stay first;
    re-sorting one crashed the game).
An Fpk keeps the order and alignment it was read with; new entries go where the pack's own rule puts them.
"""
import struct

MAGIC = b"FPK\0"


def _up(n, a):
    return (n + a - 1) // a * a


class Fpk:
    def __init__(self, entries=None, align=16, sort=True):
        self.entries = list(entries or [])  # [(name, bytes)] in file order
        self.align = align
        self.sort = sort  # new entries keep the case-insensitive name order

    # ---- reading
    @classmethod
    def parse(cls, b):
        if b[:4] != MAGIC:
            raise ValueError("not an FPK pack")
        n, hsz, dstart = struct.unpack_from("<III", b, 4)
        if hsz != 0x10:
            raise ValueError(f"unexpected FPK header size {hsz:#x}")
        entries, pads = [], []
        for i in range(n):
            o = 0x10 + i * 0x50
            name = bytes(b[o:o + 0x40]).split(b"\0")[0].decode()
            off, size, padded, _ = struct.unpack_from("<4I", b, o + 0x40)
            entries.append((name, bytes(b[dstart + off:dstart + off + size])))
            pads.append((size, padded))
        align = next((a for a in (16, 256) if all(p == _up(s, a) for s, p in pads)
                      and dstart == _up(0x10 + 0x50 * n, a)), None)
        if align is None:
            raise ValueError("FPK with an alignment this library does not know (please report the file)")
        names = [e[0] for e in entries]
        return cls(entries, align, sort=names == sorted(names, key=str.upper))

    # ---- dict-like access
    def names(self):
        return [n for n, _ in self.entries]

    def __contains__(self, name):
        return any(n == name for n, _ in self.entries)

    def __getitem__(self, name):
        for n, d in self.entries:
            if n == name:
                return d
        raise KeyError(name)

    def get(self, name, default=None):
        return self[name] if name in self else default

    def items(self):
        return list(self.entries)

    def __setitem__(self, name, data):
        """Replace an entry in place, or add a new one where the pack's order rule puts it."""
        if len(name.encode()) >= 0x40:
            raise ValueError(f"FPK entry name too long (max 63 bytes): {name}")
        for i, (n, _) in enumerate(self.entries):
            if n == name:
                self.entries[i] = (name, bytes(data))
                return
        if self.sort:
            i = next((i for i, (n, _) in enumerate(self.entries) if n.upper() > name.upper()), len(self.entries))
            self.entries.insert(i, (name, bytes(data)))
        else:
            self.entries.append((name, bytes(data)))

    def __delitem__(self, name):
        before = len(self.entries)
        self.entries = [(n, d) for n, d in self.entries if n != name]
        if len(self.entries) == before:
            raise KeyError(name)

    def rename(self, old, new):
        self.entries = [((new if n == old else n), d) for n, d in self.entries]

    # ---- writing
    def to_bytes(self):
        a, n = self.align, len(self.entries)
        dstart = _up(0x10 + 0x50 * n, a)
        head, data = bytearray(MAGIC + struct.pack("<III", n, 0x10, dstart)), bytearray()
        for name, d in self.entries:
            padded = _up(len(d), a)
            head += name.encode().ljust(0x40, b"\0") + struct.pack("<4I", len(data), len(d), padded, 0)
            data += d + bytes(padded - len(d))
        return bytes(head.ljust(dstart, b"\0") + data)


def read(b):
    return Fpk.parse(b)
