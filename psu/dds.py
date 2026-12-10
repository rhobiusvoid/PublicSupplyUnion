"""DDS textures in the formats suits use, and PNG in and out (numpy + the standard library only).

The game's suit textures:
  BFCC pack (color_change/bfcc/<kind>/<model>_bfcc.fpk), per texture set NN:
    <model>_NN_col.DDS     DXT5, colour
    <model>_NN_gloss.DDS   DXT5, gloss
    <model>_NN_chg_n2.DDS  32-bit BGRA (uncompressed); alpha = the paint region each texel belongs to (categorical:
                           never blend it), RGB = paint detail
  _Tex.bin: per texture set the packed bump map (DXT5: R = normal x, G = surface detail, B = 255, A = normal y), and
    small DXT1 / DXT5 images for decals and emissive parts.
Stock BFCC images carry one mip level; Tex.bin images carry full mip chains.

    decode(dds)                  -> (h, w, 4) uint8 RGBA (top mip)
    encode(rgba, fmt, mips)      -> a whole DDS (fmt "DXT1", "DXT5" or "RGBA"); mips = full chain
    like(template, rgba)         -> a DDS in the template's format and mip layout, at rgba's size
    resize(rgba, w, h)           -> box / bilinear resample; categorical=True keeps alpha values (most common)
    read_png(path) / write_png(path, rgba)

The block encoder fits each block's colours along their principal axis (inset range fit) and alpha over its 8-level
range, vectorised over every block: good on smooth art and exact on flat blocks.
"""
import struct
import zlib

import numpy as np

DDSD_MIPMAPCOUNT, DDSCAPS_MIPMAP = 0x20000, 0x400000


# ---------------------------------------------------------------- header
def info(dds):
    """-> (width, height, format, mip count); format b"DXT1", b"DXT3", b"DXT5" or b"RGBA" (32-bit)"""
    if dds[:4] != b"DDS ":
        raise ValueError("not a DDS file")
    h, w = struct.unpack_from("<II", dds, 12)
    mips = max(1, struct.unpack_from("<I", dds, 28)[0])
    flags = struct.unpack_from("<I", dds, 80)[0]
    fmt = dds[84:88] if flags & 4 else b"RGBA"
    if fmt == b"RGBA" and struct.unpack_from("<I", dds, 88)[0] != 32:
        raise ValueError("only 32-bit uncompressed DDS is supported")
    return w, h, bytes(fmt), mips


def level_size(fmt, w, h):
    if fmt == b"DXT1":
        return max(1, (w + 3) // 4) * max(1, (h + 3) // 4) * 8
    if fmt in (b"DXT3", b"DXT5"):
        return max(1, (w + 3) // 4) * max(1, (h + 3) // 4) * 16
    return w * h * 4


def size_of(dds):
    w, h, fmt, mips = info(dds)
    return 128 + sum(level_size(fmt, max(1, w >> i), max(1, h >> i)) for i in range(mips))


def header(fmt, w, h, mips=1):
    hdr = bytearray(128)
    hdr[0:4] = b"DDS "
    flags = 0x1 | 0x2 | 0x4 | 0x1000 | (0x80000 if fmt != b"RGBA" else 0x8) | (DDSD_MIPMAPCOUNT if mips > 1 else 0)
    pitch = level_size(fmt, w, h) if fmt != b"RGBA" else w * 4
    struct.pack_into("<7I", hdr, 4, 124, flags, h, w, pitch, 0, mips)
    struct.pack_into("<I", hdr, 76, 32)
    if fmt == b"RGBA":
        struct.pack_into("<I4sI4I", hdr, 80, 0x41, b"\0\0\0\0", 32, 0x00FF0000, 0x0000FF00, 0x000000FF,
                         0xFF000000)
    else:
        struct.pack_into("<I4s", hdr, 80, 0x4, fmt)
    caps = 0x1000 | ((0x8 | DDSCAPS_MIPMAP) if mips > 1 else 0)
    struct.pack_into("<I", hdr, 108, caps)
    return bytes(hdr)


# ---------------------------------------------------------------- decode
def _565(c):
    c = c.astype(np.uint32)
    r, g, b = (c >> 11) & 31, (c >> 5) & 63, c & 31
    return np.stack([(r << 3) | (r >> 2), (g << 2) | (g >> 4), (b << 3) | (b >> 2)], -1).astype(np.int32)


def _blocks_to_image(px, w, h):
    bw, bh = max(1, (w + 3) // 4), max(1, (h + 3) // 4)
    img = px.reshape(bh, bw, 4, 4, 4).transpose(0, 2, 1, 3, 4).reshape(bh * 4, bw * 4, 4)
    return np.ascontiguousarray(img[:h, :w])


def decode(dds, level=0):
    w, h, fmt, mips = info(dds)
    o = 128
    for i in range(level):
        o += level_size(fmt, max(1, w >> i), max(1, h >> i))
    w, h = max(1, w >> level), max(1, h >> level)
    if fmt == b"RGBA":
        px = np.frombuffer(dds, np.uint8, w * h * 4, o).reshape(h, w, 4)
        return px[:, :, [2, 1, 0, 3]].copy()
    bs = 8 if fmt == b"DXT1" else 16
    n = max(1, (w + 3) // 4) * max(1, (h + 3) // 4)
    blk = np.frombuffer(dds, np.uint8, n * bs, o).reshape(n, bs)
    cb = blk[:, bs - 8:]
    c0 = cb[:, 0].astype(np.uint32) | (cb[:, 1].astype(np.uint32) << 8)
    c1 = cb[:, 2].astype(np.uint32) | (cb[:, 3].astype(np.uint32) << 8)
    bits = cb[:, 4:8].copy().view("<u4")[:, 0]
    p0, p1 = _565(c0), _565(c1)
    four = (c0 > c1) | (bs == 16)
    p2 = np.where(four[:, None], (2 * p0 + p1) // 3, (p0 + p1) // 2)
    p3 = np.where(four[:, None], (p0 + 2 * p1) // 3, 0)
    pal = np.stack([p0, p1, p2, p3], 1)
    idx = (bits[:, None] >> (2 * np.arange(16, dtype=np.uint32))) & 3
    rgb = np.take_along_axis(pal, idx[:, :, None].astype(np.int64), 1)
    if fmt == b"DXT5":
        a0, a1 = blk[:, 0].astype(np.int32), blk[:, 1].astype(np.int32)
        ab = np.zeros(n, np.uint64)
        for k in range(6):
            ab |= blk[:, 2 + k].astype(np.uint64) << np.uint64(8 * k)
        ai = ((ab[:, None] >> (3 * np.arange(16, dtype=np.uint64))) & np.uint64(7)).astype(np.int64)
        k = np.arange(8)
        eight = np.where(k == 0, a0[:, None], np.where(k == 1, a1[:, None],
                         ((8 - k) * a0[:, None] + (k - 1) * a1[:, None]) // 7))
        six = np.where(k == 0, a0[:, None], np.where(k == 1, a1[:, None], np.where(
            k < 6, ((6 - k) * a0[:, None] + (k - 1) * a1[:, None]) // 5, np.where(k == 6, 0, 255))))
        a = np.take_along_axis(np.where((a0 > a1)[:, None], eight, six), ai, 1)
    elif fmt == b"DXT3":
        ab = blk[:, :8].copy().view("<u8")[:, 0]
        a = (((ab[:, None] >> (4 * np.arange(16, dtype=np.uint64))) & np.uint64(15)) * np.uint64(17)).astype(np.int64)
    else:
        a = np.where((~four)[:, None] & (idx == 3), 0, 255)
    px = np.concatenate([rgb, a[:, :, None]], 2).astype(np.uint8)
    return _blocks_to_image(px, w, h)


# ---------------------------------------------------------------- encode
def _to_blocks(rgba):
    h, w = rgba.shape[:2]
    H, W = (h + 3) // 4 * 4, (w + 3) // 4 * 4
    if (H, W) != (h, w):  # small mips (2x2, 1x1): repeat the edge
        rgba = np.pad(rgba, ((0, H - h), (0, W - w), (0, 0)), mode="edge")
    return rgba.reshape(H // 4, 4, W // 4, 4, 4).transpose(0, 2, 1, 3, 4).reshape(-1, 16, 4).astype(np.float32)


def _colour_blocks(rgb):
    """-> (c0, c1, bits) for BC1/BC3 colour halves, 4-colour mode (c0 > c1, or equal: flat)"""
    mean = rgb.mean(1, keepdims=True)
    d = rgb - mean
    cov = np.einsum("nki,nkj->nij", d, d)
    axis = np.ones((len(rgb), 3), np.float32)
    for _ in range(6):
        axis = np.einsum("nij,nj->ni", cov, axis)
        axis /= np.linalg.norm(axis, axis=1, keepdims=True) + 1e-9
    t = np.einsum("nki,ni->nk", d, axis)
    lo, hi = t.min(1), t.max(1)
    inset = (hi - lo) / 16
    e0 = mean[:, 0] + axis * (hi - inset)[:, None]
    e1 = mean[:, 0] + axis * (lo + inset)[:, None]

    def q565(e):
        e = np.clip(np.rint(e), 0, 255).astype(np.int32)
        return ((e[:, 0] * 31 + 127) // 255 << 11) | ((e[:, 1] * 63 + 127) // 255 << 5) | ((e[:, 2] * 31 + 127) // 255)
    c0, c1 = q565(e0), q565(e1)
    swap = c0 < c1
    c0, c1 = np.where(swap, c1, c0), np.where(swap, c0, c1)
    p0, p1 = _565(c0.astype(np.uint32)), _565(c1.astype(np.uint32))
    pal = np.stack([p0, p1, (2 * p0 + p1) // 3, (p0 + 2 * p1) // 3], 1).astype(np.float32)
    idx = ((rgb[:, :, None, :] - pal[:, None, :, :]) ** 2).sum(-1).argmin(-1).astype(np.uint32)
    idx = np.where((c0 == c1)[:, None], 0, idx)
    bits = (idx << (2 * np.arange(16, dtype=np.uint32))).sum(1).astype(np.uint32)
    return c0, c1, bits


def _pack_colour(out, at, c0, c1, bits):
    out[:, at + 0], out[:, at + 1] = c0 & 255, c0 >> 8
    out[:, at + 2], out[:, at + 3] = c1 & 255, c1 >> 8
    for i in range(4):
        out[:, at + 4 + i] = (bits >> np.uint32(8 * i)) & np.uint32(255)


def encode_dxt1(rgba):
    px = _to_blocks(rgba)
    out = np.zeros((len(px), 8), np.uint8)
    _pack_colour(out, 0, *_colour_blocks(px[:, :, :3]))
    return out.tobytes()


def encode_dxt5(rgba):
    px = _to_blocks(rgba)
    out = np.zeros((len(px), 16), np.uint8)
    a = px[:, :, 3]
    a0, a1 = a.max(1).astype(np.int32), a.min(1).astype(np.int32)
    k = np.arange(8)
    apal = np.where(k == 0, a0[:, None], np.where(k == 1, a1[:, None],
                    ((8 - k) * a0[:, None] + (k - 1) * a1[:, None]) // 7)).astype(np.float32)
    ai = np.abs(a[:, :, None] - apal[:, None, :]).argmin(-1).astype(np.uint64)
    ai = np.where((a0 == a1)[:, None], np.uint64(0), ai)
    abits = (ai << (3 * np.arange(16, dtype=np.uint64))).sum(1)
    out[:, 0], out[:, 1] = a0, a1
    for i in range(6):
        out[:, 2 + i] = (abits >> np.uint64(8 * i)) & np.uint64(255)
    _pack_colour(out, 8, *_colour_blocks(px[:, :, :3]))
    return out.tobytes()


def _level(fmt, rgba):
    if fmt == b"DXT1":
        return encode_dxt1(rgba)
    if fmt == b"DXT5":
        return encode_dxt5(rgba)
    if fmt == b"RGBA":
        return np.ascontiguousarray(rgba[:, :, [2, 1, 0, 3]]).tobytes()
    raise ValueError(f"cannot write DDS format {fmt!r}")


def mip_chain(rgba, categorical=False):
    out = [rgba]
    while out[-1].shape[0] > 1 or out[-1].shape[1] > 1:
        h, w = out[-1].shape[:2]
        out.append(resize(out[-1], max(1, w // 2), max(1, h // 2), categorical))
    return out


def encode(rgba, fmt=b"DXT5", mips=False, categorical=False):
    fmt = fmt.encode() if isinstance(fmt, str) else fmt
    rgba = np.asarray(rgba, np.uint8)
    h, w = rgba.shape[:2]
    levels = mip_chain(rgba, categorical) if mips else [rgba]
    return header(fmt, w, h, len(levels)) + b"".join(_level(fmt, lv) for lv in levels)


def like(template, rgba, categorical=None):
    """A DDS like `template` (format; a full mip chain if it has more than one level) holding rgba. 32-bit
    templates (the chg_n2 maps) resample their alpha categorically."""
    w, h, fmt, mips = info(template)
    if categorical is None:
        categorical = fmt == b"RGBA"
    out = encode(rgba, fmt, mips > 1, categorical)
    hdr = bytearray(template[:128])  # the template's own header, sizes rewritten
    struct.pack_into("<3I", hdr, 12, *struct.unpack_from("<3I", out, 12))
    struct.pack_into("<I", hdr, 28, struct.unpack_from("<I", out, 28)[0])
    return bytes(hdr) + out[128:]


# ---------------------------------------------------------------- resampling
def resize(rgba, w, h, categorical=False):
    """Area-average down / bilinear up to w x h. categorical: alpha takes the most common value of the source
    texels (paint regions are indices, never blends)."""
    src = np.asarray(rgba)
    sh, sw = src.shape[:2]
    if (sh, sw) == (h, w):
        return src.copy()
    if sh % h == 0 and sw % w == 0:  # exact box
        fy, fx = sh // h, sw // w
        blk = src.reshape(h, fy, w, fx, src.shape[2]).transpose(0, 2, 1, 3, 4).reshape(h, w, fy * fx, src.shape[2])
        out = np.rint(blk.astype(np.float32).mean(2)).astype(np.uint8)
        if categorical:
            a = blk[:, :, :, 3].reshape(-1, fy * fx)
            out[:, :, 3] = _mode_rows(a).reshape(h, w)
        return out
    ys = (np.arange(h) + 0.5) * sh / h - 0.5
    xs = (np.arange(w) + 0.5) * sw / w - 0.5
    y0 = np.clip(np.floor(ys).astype(int), 0, sh - 1)
    x0 = np.clip(np.floor(xs).astype(int), 0, sw - 1)
    y1, x1 = np.clip(y0 + 1, 0, sh - 1), np.clip(x0 + 1, 0, sw - 1)
    fy = np.clip(ys - y0, 0, 1)[:, None, None]
    fx = np.clip(xs - x0, 0, 1)[None, :, None]
    s = src.astype(np.float32)
    top = s[y0][:, x0] * (1 - fx) + s[y0][:, x1] * fx
    bot = s[y1][:, x0] * (1 - fx) + s[y1][:, x1] * fx
    out = np.rint(top * (1 - fy) + bot * fy).astype(np.uint8)
    if categorical:
        ny = np.clip(np.rint(ys).astype(int), 0, sh - 1)
        nx = np.clip(np.rint(xs).astype(int), 0, sw - 1)
        out[:, :, 3] = src[ny][:, nx][:, :, 3]
    return out


def _mode_rows(a):
    """most common value per row of a (n, k) uint8 array"""
    counts = np.zeros((a.shape[0], 256), np.int32)
    np.add.at(counts, (np.repeat(np.arange(a.shape[0]), a.shape[1]), a.ravel()), 1)
    return counts.argmax(1).astype(np.uint8)


# ---------------------------------------------------------------- PNG
def read_png(path):
    """8-bit greyscale / RGB / RGBA / grey+alpha / palette PNG -> (h, w, 4) uint8 RGBA (Pillow when installed:
    faster, and any PNG)"""
    try:
        from PIL import Image
        with Image.open(path) as im:
            return np.asarray(im.convert("RGBA")).copy()
    except ImportError:
        pass
    with open(path, "rb") as f:
        data = f.read()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"{path}: not a PNG")
    o, idat, plte, trns = 8, [], None, None
    while o < len(data):
        n, kind = struct.unpack_from(">I4s", data, o)
        body = data[o + 8:o + 8 + n]
        if kind == b"IHDR":
            w, h, depth, ctype, _, _, interlace = struct.unpack(">IIBBBBB", body)
        elif kind == b"PLTE":
            plte = np.frombuffer(body, np.uint8).reshape(-1, 3)
        elif kind == b"tRNS":
            trns = np.frombuffer(body, np.uint8)
        elif kind == b"IDAT":
            idat.append(body)
        o += 12 + n
    if depth != 8 or interlace:
        raise ValueError(f"{path}: only 8-bit, non-interlaced PNG is supported (save it again as 8-bit RGBA)")
    ch = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[ctype]
    raw = np.frombuffer(zlib.decompress(b"".join(idat)), np.uint8).reshape(h, 1 + w * ch)
    out = np.zeros((h, w * ch), np.int32)
    prev = np.zeros(w * ch, np.int32)
    for y in range(h):
        ft, line = raw[y, 0], raw[y, 1:].astype(np.int32)
        if ft == 0:
            cur = line
        elif ft == 2:
            cur = (line + prev) & 255
        elif ft == 1:
            cur = np.cumsum(line.reshape(w, ch), 0).reshape(-1) & 255
        else:
            cur = np.zeros_like(line)
            for x in range(w * ch):  # sub / average / paeth: sequential
                a = cur[x - ch] if x >= ch else 0
                b = prev[x]
                c = prev[x - ch] if x >= ch else 0
                if ft == 1:
                    p = a
                elif ft == 3:
                    p = (a + b) // 2
                else:
                    pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                    p = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
                cur[x] = (line[x] + p) & 255
        out[y] = cur
        prev = cur
    px = out.astype(np.uint8).reshape(h, w, ch)
    if ctype == 0:
        return np.concatenate([np.repeat(px, 3, 2), np.full((h, w, 1), 255, np.uint8)], 2)
    if ctype == 2:
        return np.concatenate([px, np.full((h, w, 1), 255, np.uint8)], 2)
    if ctype == 3:
        alpha = np.full(len(plte), 255, np.uint8)
        if trns is not None:
            alpha[:len(trns)] = trns
        return np.concatenate([plte[px[:, :, 0]], alpha[px[:, :, 0]][:, :, None]], 2)
    if ctype == 4:
        return np.concatenate([np.repeat(px[:, :, :1], 3, 2), px[:, :, 1:]], 2)
    return px.copy()


def write_png(path, rgba):
    rgba = np.ascontiguousarray(np.asarray(rgba, np.uint8))
    h, w = rgba.shape[:2]
    raw = np.concatenate([np.zeros((h, 1), np.uint8), rgba.reshape(h, w * 4)], 1).tobytes()

    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))
