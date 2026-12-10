"""Name blocks of the BF engine files ("SORT" in models, "STROS" in skeletons).

Block: magic, u32 count at +4, u64 +0x20 strings start, u64 +0x28 a table sorted by name of (u32 string offset,
u32 index), both relative to the block. The strings area is stored byte-reversed in 8-byte words.
"""
import struct


def read_block(b, at):
    """-> {index: name}"""
    n = struct.unpack_from("<I", b, at + 4)[0]
    strings, table = struct.unpack_from("<QQ", b, at + 0x20)
    base, out = at + strings, {}
    for i in range(n):
        off, k = struct.unpack_from("<II", b, at + table + 8 * i)
        s = bytearray()
        while True:
            c = b[base + (off & ~7) + 7 - (off & 7)]
            if c == 0:
                break
            s.append(c)
            off += 1
        out[k] = s.decode("utf-8", "replace")
    return out


def rename_in_block(b, at, old, new):
    """Same-length rename inside a block's strings area (b: bytearray). -> times replaced."""
    if len(old.encode()) != len(new.encode()):
        raise ValueError("a name can only be replaced by one of the same length")
    strings, table = struct.unpack_from("<QQ", b, at + 0x20)
    a, z = at + strings, at + table
    plain = bytearray(b"".join(bytes(b[k:k + 8][::-1]) for k in range(a, z, 8)))
    n = plain.count(old.encode())
    plain = plain.replace(old.encode(), new.encode())
    b[a:z] = b"".join(bytes(plain[k:k + 8][::-1]) for k in range(0, len(plain), 8))
    return n
