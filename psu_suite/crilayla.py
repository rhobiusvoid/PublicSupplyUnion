"""crilayla.py - CRILAYLA compressor (the CPK file compression); cpkread.crilayla is the matching decompressor.

Layout: b"CRILAYLA", u32 size of the payload (data[0x100:]), u32 body length, body, then data[:0x100] raw.
The decoder reads the body's bits from its LAST byte backwards (MSB first) and writes the payload from its end
backwards: bit 0 + 8 bits = literal; bit 1 + 13-bit offset (-3) + length (-3; 2/3/5/8-bit steps, then 8-bit
steps while 255) = copy from `offset` bytes further on. Reversing the payload turns that into plain forward LZ77.
"""
import struct

MIN_OFF, MAX_OFF = 3, 3 + (1 << 13) - 1
MAX_CHAIN = 48


def compress(data):
    data = bytes(data)
    if len(data) < 0x100 + 16:
        raise ValueError("too small to compress")
    rev = data[0x100:][::-1]
    n = len(rev)
    bits = []  # (value, width) in read order

    def put(v, w):
        bits.append((v, w))

    head = {}
    prev = [-1] * n

    def insert(i):
        if i + 3 <= n:
            k = rev[i:i + 3]
            prev[i] = head.get(k, -1)
            head[k] = i

    i = 0
    while i < n:
        best_len, best_off = 0, 0
        if i + 3 <= n:
            j = head.get(rev[i:i + 3], -1)
            chain = 0
            limit = n - i
            while j >= 0 and chain < MAX_CHAIN:
                off = i - j
                if off > MAX_OFF:
                    break
                if off >= MIN_OFF:
                    ln = 3
                    while ln < limit and rev[j + ln] == rev[i + ln]:
                        ln += 1
                    if ln > best_len:
                        best_len, best_off = ln, off
                        if ln >= 4096:
                            break
                j = prev[j]
                chain += 1
        if best_len >= 3:
            put(1, 1)
            put(best_off - 3, 13)
            v = best_len - 3
            for w in (2, 3, 5, 8):
                m = (1 << w) - 1
                if v < m:
                    put(v, w)
                    break
                put(m, w)
                v -= m
            else:
                while v >= 255:
                    put(255, 8)
                    v -= 255
                put(v, 8)
            for k in range(best_len):
                insert(i + k)
            i += best_len
        else:
            put(0, 1)
            put(rev[i], 8)
            insert(i)
            i += 1
    # pack MSB first in read order, then reverse so the first byte read is the body's last byte
    out = bytearray()
    acc = nacc = 0
    for v, w in bits:
        acc = (acc << w) | v
        nacc += w
        while nacc >= 8:
            nacc -= 8
            out.append((acc >> nacc) & 0xFF)
        acc &= (1 << nacc) - 1
    if nacc:
        out.append((acc << (8 - nacc)) & 0xFF)
    body = bytes(out[::-1])
    while len(body) % 4:  # keep the raw tail aligned
        body = b"\0" + body
    return b"CRILAYLA" + struct.pack("<II", n, len(body)) + body + data[:0x100]


if __name__ == "__main__":
    import os
    import random
    import sys
    import time
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import cpkread
    rnd = random.Random(1)
    samples = [bytes(rnd.randrange(4) for _ in range(5000)), bytes(range(256)) * 40, b"\0" * 9000,
               bytes(rnd.randrange(256) for _ in range(3000))]
    for p in sys.argv[1:]:
        samples.append(open(p, "rb").read())
    for s in samples:
        t = time.time()
        c = compress(s)
        assert cpkread.crilayla(c) == s
        print(f"ok {len(s)} -> {len(c)} ({time.time() - t:.1f}s)")
