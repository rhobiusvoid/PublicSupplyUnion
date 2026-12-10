import os
import struct, sys

def parse_utf(buf, off):
    """Parse an @UTF table at buf[off:]. Returns (name, columns, rows) with rows as list of dicts."""
    assert buf[off:off+4] == b'@UTF', f"no @UTF at {off}: {buf[off:off+8]!r}"
    base = off + 8
    (size,) = struct.unpack('>I', buf[off+4:off+8])
    ver, rows_off, str_off, data_off, name_off, ncols, rowlen, nrows = struct.unpack('>HHIIIHHI', buf[base:base+24])
    strings = base + str_off
    data = base + data_off
    def cstr(o):
        s = strings + o
        e = buf.index(b'\x00', s)
        return buf[s:e].decode('utf-8', 'replace')
    name = cstr(name_off)
    p = base + 24
    cols = []
    for _ in range(ncols):
        flags = buf[p]; p += 1
        (noff,) = struct.unpack('>I', buf[p:p+4]); p += 4
        stor = flags & 0xF0
        typ = flags & 0x0F
        const = None
        if stor == 0x30:
            const, p = read_val(buf, p, typ, cstr, data)
        cols.append((cstr(noff), stor, typ, const))
    rows = []
    rp = base + rows_off
    for r in range(nrows):
        q = rp + r * rowlen
        row = {}
        for cname, stor, typ, const in cols:
            if stor == 0x50:
                v, q = read_val(buf, q, typ, cstr, data)
            elif stor == 0x30:
                v = const
            else:
                v = None
            row[cname] = v
        rows.append(row)
    return name, cols, rows

def read_val(buf, p, typ, cstr, data):
    if typ == 0: return buf[p], p + 1
    if typ == 1: return struct.unpack('>b', buf[p:p+1])[0], p + 1
    if typ == 2: return struct.unpack('>H', buf[p:p+2])[0], p + 2
    if typ == 3: return struct.unpack('>h', buf[p:p+2])[0], p + 2
    if typ == 4: return struct.unpack('>I', buf[p:p+4])[0], p + 4
    if typ == 5: return struct.unpack('>i', buf[p:p+4])[0], p + 4
    if typ == 6: return struct.unpack('>Q', buf[p:p+8])[0], p + 8
    if typ == 7: return struct.unpack('>q', buf[p:p+8])[0], p + 8
    if typ == 8: return struct.unpack('>f', buf[p:p+4])[0], p + 4
    if typ == 9: return struct.unpack('>d', buf[p:p+8])[0], p + 8
    if typ == 0xA:
        (o,) = struct.unpack('>I', buf[p:p+4]); return cstr(o), p + 4
    if typ == 0xB:
        o, s = struct.unpack('>II', buf[p:p+8]); return ('data', data + o, s), p + 8
    if typ == 0xC: return buf[p:p+16], p + 16
    raise ValueError(typ)

_CACHE = os.path.join(__import__("psu.config", fromlist=["x"]).cache_dir(), "suite_crilayla")
_MEM = {}


def crilayla(src):
    """Decompress a CRILAYLA block, cached in memory and in tools/.cache (pure-Python decompression is slow; the same
    game files come back on every launch). Delete tools/.cache to clear it."""
    import hashlib
    k = hashlib.blake2b(bytes(src), digest_size=16).hexdigest()
    if k in _MEM:
        return _MEM[k]
    p = os.path.join(_CACHE, k)
    try:
        with open(p, "rb") as f:
            out = f.read()
    except OSError:
        out = _crilayla(src)
        try:
            os.makedirs(_CACHE, exist_ok=True)
            with open(p + ".tmp", "wb") as f:
                f.write(out)
            os.replace(p + ".tmp", p)
        except OSError:
            pass
    _MEM[k] = out
    return out


def _crilayla(src):
    """Decompress a CRILAYLA block (src starts with b'CRILAYLA')."""
    assert src[:8] == b'CRILAYLA'
    usize, hsize = struct.unpack('<II', src[8:16])
    header = src[16 + hsize - 0:16 + hsize] if False else None
    comp_end = 16 + hsize  # compressed body occupies [16, 16+hsize)
    # last 0x100 bytes of the output are stored raw right after the body
    raw_tail = src[comp_end:comp_end + 0x100]
    out = bytearray(usize + 0x100)
    out_pos = usize + 0x100 - 1
    in_pos = comp_end - 1
    bit_pool = 0
    bits_left = 0
    def get_bits(n):
        nonlocal in_pos, bit_pool, bits_left
        val = 0
        for _ in range(n):
            if bits_left == 0:
                bit_pool = src[in_pos]; in_pos -= 1; bits_left = 8
            bits_left -= 1
            val = (val << 1) | ((bit_pool >> bits_left) & 1)
        return val
    # read from the back; first 16 bytes of body region are start (header) handled by loop end
    # Per known implementation: loop until bytes written == usize
    written = 0
    lens = (2, 3, 5, 8)
    while written < usize:
        if get_bits(1):
            offset = get_bits(13) + 3
            length = 3
            for lb in lens:
                lv = get_bits(lb)
                length += lv
                if lv != (1 << lb) - 1:
                    break
            else:
                while True:
                    lv = get_bits(8)
                    length += lv
                    if lv != 255:
                        break
            for _ in range(length):
                out[out_pos] = out[out_pos + offset]
                out_pos -= 1
                written += 1
        else:
            out[out_pos] = get_bits(8)
            out_pos -= 1
            written += 1
    out[0:0x100] = raw_tail
    return bytes(out)

def load(path):
    return open(path, 'rb').read()

def list_cpk(path, show=True):
    buf = load(path)
    assert buf[:4] == b'CPK ', buf[:8]
    hname, hcols, hrows = parse_utf(buf, 0x10)
    h = hrows[0]
    if show:
        print(f"{path}: header table {hname!r} fields: " + ", ".join(f"{k}={v}" for k, v in h.items() if not (isinstance(v, tuple))))
    toc_off = h.get('TocOffset'); content_off = h.get('ContentOffset')
    files = []
    if toc_off:
        assert buf[toc_off:toc_off+4] == b'TOC ', buf[toc_off:toc_off+8]
        tname, tcols, trows = parse_utf(buf, toc_off + 0x10)
        base = min(x for x in (toc_off, content_off) if x)
        for r in trows:
            d = r.get('DirName') or ''
            n = r['FileName']
            files.append(((d + '/' + n) if d else n, base + r['FileOffset'], r['FileSize'], r['ExtractSize']))
    return buf, h, files

if __name__ == '__main__':
    buf, h, files = list_cpk(sys.argv[1])
    print(len(files), 'files')
    for name, off, size, esize in files:
        print(f"{name}\toffset={off}\tsize={size}\textract={esize}{'  (compressed)' if esize != size else ''}")
