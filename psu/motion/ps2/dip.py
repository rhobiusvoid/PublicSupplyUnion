"""dip.py - research: list / extract _DATA.DIP from the VOTOMS PS2 disc (SLPS-25827), for the Scopedog's
own model, motions and sounds. Reads the user's own extracted disc; never commit what it writes.

    python psu/motion/ps2/dip.py list    "<disc folder>/_DATA.DIP" [filter]
    python psu/motion/ps2/dip.py extract "<disc folder>/_DATA.DIP" <out folder> [filter]

Layout (little-endian):
  0x00 u32 directory size (bytes)      0x04 u32 name pool size     0x08 u32 data size
  0x0c u32 directory offset (0x20)     0x10 u32 name pool offset   0x14 u32 data offset (0x15800)
  directory: 12-byte entries, entry 0 = root
      u32 (name index << 16) | kind     kind 0x00 = folder, 0xff = file
      folder: u32 child count, u32 first child entry
      file:   u32 size in 32-byte units, u32 offset from the data offset
  name pool: 32-byte NUL-padded name slots; name index = slot number
"""
import os
import struct
import sys


def read_dir(path):
    with open(path, "rb") as f:
        head = f.read(0x20)
        dsize, nsize, _, doff, noff, data = struct.unpack_from("<6I", head)
        f.seek(doff)
        d = f.read(dsize)
        f.seek(noff)
        pool = f.read(nsize)
    names = [pool[k:k + 32].split(b"\0")[0] for k in range(0, len(pool), 32)]  # 32-byte name slots
    ents = [struct.unpack_from("<3I", d, 12 * i) for i in range(dsize // 12)]
    out = []

    def walk(i, prefix):
        w, a, b = ents[i]
        name = names[w >> 16].decode("ascii", "replace")
        if (w & 0xFFFF) == 0xFF:
            out.append((prefix + name, data + b, a * 32))  # size in 32-byte units (files are padded)
            return
        p = "" if i == 0 else prefix + name + "/"
        for c in range(b, b + a):
            walk(c, p)

    walk(0, "")
    return out


def main(argv):
    if len(argv) < 2 or argv[0] not in ("list", "extract"):
        sys.exit(__doc__)
    files = read_dir(argv[1])
    flt = argv[3] if argv[0] == "extract" and len(argv) > 3 else (argv[2] if argv[0] == "list" and len(argv) > 2 else "")
    files = [f for f in files if flt in f[0]]
    if argv[0] == "list":
        for name, off, size in files:
            print(f"{off:#010x} {size:10} {name}")
        print(f"{len(files)} files")
        return
    out = argv[2]
    with open(argv[1], "rb") as src:
        for name, off, size in files:
            dst = os.path.join(out, *name.split("/"))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            src.seek(off)
            with open(dst, "wb") as f:
                f.write(src.read(size))
    print(f"{len(files)} files -> {out}")


if __name__ == "__main__":
    main(sys.argv[1:])


def pac_entries(b):
    """A .pac/.mpc/.atp container (also inside the DIP): u32 count, u32 0x100, u32 0, u32 0x10, then 32-byte entries
    (name 16, type 4, u32 size, u32 offset, u32 0) -> [(name.type, bytes)]."""
    n = struct.unpack_from("<I", b, 0)[0]
    out = []
    for i in range(n):
        e = 0x10 + 0x20 * i
        name = b[e:e + 16].split(b"\0")[0].decode("ascii", "replace")
        ext = b[e + 16:e + 20].split(b"\0")[0].decode("ascii", "replace")
        size, off = struct.unpack_from("<II", b, e + 20)
        out.append((f"{name}.{ext}", b[off:off + size]))
    return out


def mpc_entries(b):
    """A motion pack (motion/*.mpc): u32 directory bytes, u32 data bytes, u32 directory offset, u32 data offset;
    12-byte entries: u8 kind (0 folder, 0xff or 1 file), u8 ?, u16 child count (folder) or size in 32-byte units (file),
    char name[4], u32 first child (folder) or offset from the data offset (file); entry 0 = root.
    -> [("A000/00A", bytes)]"""
    dsize, _, doff, data = struct.unpack_from("<4I", b, 0)
    ents = [struct.unpack_from("<BBH4sI", b, doff + 12 * i) for i in range(dsize // 12)]
    out = []

    def walk(i, prefix):
        kind, _, n, name, x = ents[i]
        name = name.split(b"\0")[0].decode("ascii", "replace")
        if kind:  # 0xff (or 1, twice in at.mpc) = file
            out.append((prefix + name, b[data + x:data + x + n * 32]))
            return
        p = "" if i == 0 else prefix + name + "/"
        for c in range(x, x + n):
            walk(c, p)

    walk(0, "")
    return out
