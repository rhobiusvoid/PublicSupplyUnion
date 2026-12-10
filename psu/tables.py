"""CSVB parameter tables ("CSVBv4.3"): unit_param.bin, weapon_param.bin, weapon_view_param.bin ...

File layout (little-endian):
  0x00  "CSVBv4.3"
  0x08  u32 table count, u32 type-array offset, u32 string-pool base (e1), u32 e2, u32 e3 (both = file end), u32
        descriptor offset
  descriptors (40 bytes each): name[16], u32 type, u32 rows, u32 row stride, u32 column count, u32 column offset,
        u32 data offset
  row data of every table (8-aligned blocks), then the column-type array (one u32 per column, all tables in order),
  then the string pool. String cells are u64 offsets from the pool base (0 = empty string).
Column types: 2 int32, 3 float32, 5 int16, 6 uint8, 10 int32, 25 uint32 (hash / flags), 27 string, 28 int16.
A table "<NAME>_" next to "<NAME>" holds its column names (row: name hash, column index, name ...).

Edits keep everything they don't touch byte-identical: an unchanged cell keeps its exact bytes (floats are never
rounded, a string keeps its pool offset); a changed string is appended to the pool, so a row that shared the old
string is not affected.
"""
import struct

MAGIC = b"CSVBv4.3"
SIZE = {2: 4, 3: 4, 5: 2, 6: 1, 10: 4, 25: 4, 27: 8, 28: 2}
FMT = {2: "<i", 3: "<f", 5: "<h", 6: "<B", 10: "<i", 25: "<I", 27: "<Q", 28: "<h"}
STRING, FLOAT = 27, 3


def _layout(ctypes):
    offs, o = [], 0
    for t in ctypes:
        s = SIZE[t]
        o = (o + s - 1) // s * s
        offs.append(o)
        o += s
    return offs


class Table:
    def __init__(self, file, desc, raw_rows):
        self.file = file
        self.name = desc["name"]
        self.ctypes = desc["ctypes"]
        self.stride = desc["stride"]
        self.type = desc["type"]
        self.offs = _layout(self.ctypes)
        self.raw = raw_rows  # [bytes] as in the file (or as last encoded)
        self.rows = [self._decode(r) for r in raw_rows]
        self._orig = [list(r) for r in self.rows]  # decoded values matching self.raw, to keep unchanged cells
        self.dirty = False
        self.columns = None  # names, filled in by CsvbFile from the meta table

    # ---- cells
    def _decode(self, raw):
        out = []
        for t, o in zip(self.ctypes, self.offs):
            v = struct.unpack_from(FMT[t], raw, o)[0]
            out.append(self.file.string(v) if t == STRING else v)
        return out

    def _encode(self, values, raw=None, orig=None):
        """values -> row bytes. Cells equal to `orig` keep their bytes from `raw` (exact floats, string offsets)."""
        b = bytearray(raw if raw is not None else bytes(self.stride))
        for c, (t, o) in enumerate(zip(self.ctypes, self.offs)):
            v = values[c]
            if orig is not None and raw is not None and orig[c] == v and type(orig[c]) is type(v):
                continue
            if t == STRING:
                struct.pack_into("<Q", b, o, self.file.add_string(v))
            elif t == FLOAT:
                struct.pack_into("<f", b, o, float(v))
            else:
                struct.pack_into(FMT[t], b, o, int(v))
        return bytes(b)

    def col(self, key):
        """A column by index, by name (first column of that name), or "#n" (by position, for repeated names)."""
        if isinstance(key, int):
            return key
        if key.startswith("#") and key[1:].isdigit():
            return int(key[1:])
        if not self.columns or key not in self.columns:
            raise KeyError(f"{self.name} has no column named {key}")
        return self.columns.index(key)

    def get(self, row, key):
        return self.rows[row][self.col(key)]

    def set(self, row, key, value):
        self.rows[row][self.col(key)] = value
        self.dirty = True

    # ---- rows
    def append(self, values):
        if len(values) != len(self.ctypes):
            raise ValueError(f"{self.name}: a row has {len(self.ctypes)} cells, got {len(values)}")
        self.rows.append(list(values))
        self.raw.append(None)
        self._orig.append(None)
        self.dirty = True
        return len(self.rows) - 1

    def copy_row(self, i):
        """Append a copy of row i (same bytes, strings shared until changed)."""
        self.rows.append(list(self.rows[i]))
        self.raw.append(self.raw[i])
        self._orig.append(list(self._orig[i]) if self._orig[i] is not None else None)
        self.dirty = True
        return len(self.rows) - 1

    def delete(self, i):
        del self.rows[i], self.raw[i], self._orig[i]
        self.dirty = True

    def sort(self, key):
        """Stable sort of the rows by a column (the game reads some tables, e.g. weapon_param INFIGHT, in order)."""
        c = self.col(key)
        order = sorted(range(len(self.rows)), key=lambda i: self.rows[i][c])
        if order != list(range(len(order))):
            self.rows, self.raw, self._orig = ([seq[i] for i in order] for seq in (self.rows, self.raw, self._orig))
            self.dirty = True

    def encoded(self):
        return [self._encode(v, r, o) for v, r, o in zip(self.rows, self.raw, self._orig)]


class CsvbFile:
    def __init__(self, b):
        b = bytes(b)
        if b[:8] != MAGIC:
            raise ValueError("not a CSVB v4.3 table file")
        self.b = b
        nt, self.toff, self.e1, self.e2, self.e3, self.doff = struct.unpack_from("<6I", b, 8)
        descs = []
        for i in range(nt):
            o = self.doff + 40 * i
            name = b[o:o + 16].split(b"\0")[0].decode("latin1")
            typ, rows, stride, ncol, coloff, dataoff = struct.unpack_from("<6I", b, o + 16)
            descs.append(dict(name=name, type=typ, rows=rows, stride=stride, ncol=ncol, coloff=coloff,
                              dataoff=dataoff))
        ct = list(struct.unpack_from(f"<{sum(d['ncol'] for d in descs)}I", b, self.toff))
        k = 0
        for d in descs:
            d["ctypes"], k = ct[k:k + d["ncol"]], k + d["ncol"]
        self.descs = descs
        self.new_pool = bytearray()
        self._pool_index = {}
        self.tables = {}
        for d in descs:
            raw = [b[d["dataoff"] + i * d["stride"]:d["dataoff"] + (i + 1) * d["stride"]] for i in range(d["rows"])]
            self.tables[d["name"]] = Table(self, d, raw)
        for name, t in self.tables.items():
            meta = self.tables.get(name + "_")
            if meta is not None and not name.endswith("_"):
                t.columns = [r[2] if isinstance(r[2], str) else "" for r in meta.rows]
                if len(t.columns) != len(t.ctypes):
                    t.columns = None

    # ---- strings
    def string(self, off):
        if off == 0:
            return ""
        old = len(self.b) - self.e1
        if off >= old:  # appended in this session
            s = off - old
            return self.new_pool[s:self.new_pool.index(0, s)].decode("utf-8", "replace")
        p = self.e1 + off
        return self.b[p:self.b.index(b"\0", p)].decode("utf-8", "replace")

    def add_string(self, s):
        if s == "":
            return 0
        if s not in self._pool_index:
            self._pool_index[s] = len(self.b) - self.e1 + len(self.new_pool)
            self.new_pool += s.encode("utf-8") + b"\0"
        return self._pool_index[s]

    # ---- access
    def __getitem__(self, name):
        return self.tables[name]

    def names(self):
        return [d["name"] for d in self.descs]

    # ---- writing
    def to_bytes(self):
        if not self.new_pool and not any(t.dirty for t in self.tables.values()):
            return self.b
        b = self.b
        if self.e2 != len(b) or self.e3 != len(b):
            raise ValueError("string pool is not at the end of the file: editing it is not supported")
        order = sorted(self.descs, key=lambda d: d["dataoff"])
        start = order[0]["dataoff"]
        end = max(d["dataoff"] + d["rows"] * d["stride"] for d in self.descs)
        if not 0 <= self.toff - end < 16:
            raise ValueError("row data is not followed by the type array")
        out, pos = bytearray(b[:start]), {}
        for d in order:
            t = self.tables[d["name"]]
            blob = b"".join(t.encoded()) if t.dirty else b[d["dataoff"]:d["dataoff"] + d["rows"] * d["stride"]]
            while len(out) % 8:
                out.append(0)
            pos[d["name"]] = (len(out), len(t.rows))
            out += blob
        while len(out) % 16 != self.toff % 16:
            out.append(0)
        delta = len(out) - self.toff
        out += b[self.toff:]  # type array, pool
        out += self.new_pool
        while len(out) % 16:
            out.append(0)
        struct.pack_into("<5I", out, 12, self.toff + delta, self.e1 + delta, len(out), len(out), self.doff)
        for i, d in enumerate(self.descs):
            off, n = pos[d["name"]]
            struct.pack_into("<I", out, self.doff + 40 * i + 20, n)
            struct.pack_into("<I", out, self.doff + 40 * i + 36, off)
        return bytes(out)


def read(b):
    return CsvbFile(b)
