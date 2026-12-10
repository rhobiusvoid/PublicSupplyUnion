"""Skeletons ("BFSKELH", <bank>_skel.bin and model skeletons).

Header (little-endian): 0x18 u64 file size, 0x20 u64 bone record size (0x60), 0x28 u64 bone records offset (0x90),
0x30 u64 name block, 0x38 u64 parent table (s16 per bone, -1 = root), 0x40 u32 bone count.
Bone record (0x60): 0x00-0x1f not decoded (kept as is), 0x20 local 4x4 matrix, row-vector convention: rotation in
the upper 3x3 (as the transpose of the column-vector rotation), translation in the last row (+0x50).
Name block: "STROS" header, u64 +0x20 strings start, u64 +0x28 a table sorted by name of (u32 string offset,
u32 bone); strings are stored byte-reversed in 8-byte words.
Names can repeat (Marasai: Root|Root ...) and some carry Maya paths ("Ef_muzzle_00|Root|...|Ef_muzzle_00"): bones
are matched across skeletons by key = (first path part, lowercase; n-th time it appears).
"""
import struct

from .. import names

MAGIC = b"BFSKELH"


class Skeleton:
    def __init__(self, b):
        b = bytes(b)
        if b[:7] != MAGIC:
            raise ValueError("not a skeleton (BFSKELH)")
        self.b = bytearray(b)
        self.n = n = struct.unpack_from("<I", b, 0x40)[0]
        self.rec_size, self.rec_off = struct.unpack_from("<QQ", b, 0x20)
        po = struct.unpack_from("<Q", b, 0x38)[0]
        self.parent = list(struct.unpack_from(f"<{n}h", b, po))
        nm = names.read_block(b, struct.unpack_from("<Q", b, 0x30)[0])
        self.names = [nm.get(i, f"bone{i}") for i in range(n)]
        self.key, seen = [], {}
        for nm in self.names:
            k = nm.split("|")[0].lower()
            self.key.append((k, seen.get(k, 0)))
            seen[k] = seen.get(k, 0) + 1
        self.index = {k: i for i, k in enumerate(self.key)}

    def short_name(self, i):
        return self.names[i].split("|")[0]

    def find(self, name, nth=0):
        """Bone index by name (case-insensitive, Maya path prefix ignored), or None."""
        return self.index.get((name.split("|")[0].lower(), nth))

    def _m(self, i):
        return self.rec_off + self.rec_size * i + 0x20

    def local_matrix(self, i):
        """4x4 rows (row-vector convention: p' = p @ M; translation = last row)."""
        v = struct.unpack_from("<16f", self.b, self._m(i))
        return [list(v[r * 4:r * 4 + 4]) for r in range(4)]

    def set_local_matrix(self, i, rows):
        struct.pack_into("<16f", self.b, self._m(i), *[x for r in rows for x in r])

    def bind_translation(self, i):
        return struct.unpack_from("<3f", self.b, self._m(i) + 0x30)

    def set_bind_translation(self, i, t):
        struct.pack_into("<3f", self.b, self._m(i) + 0x30, *t)

    def children(self, i):
        return [j for j, p in enumerate(self.parent) if p == i]

    def to_bytes(self):
        return bytes(self.b)


def read(b):
    return Skeleton(b)
