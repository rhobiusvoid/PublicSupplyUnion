"""iconfile.py - convert between the game's .gbo images and plain PNG/DDS.

    python iconfile.py decode <file.gbo> <out.png|out.dds>
    python iconfile.py encode <image.png|image.dds> <out.gbo>
    python iconfile.py ppm <image.dds> <out.ppm>          (view a DXT1/DXT5 DDS)

A .gbo (ui/icon/...) is a normal PNG or DDS file XORed with a 256-byte key, byte i with key[i & 0xff]
(decrypt function at exe VA 0x14105b9d0, key at VA 0x14140d640). The key is read from the game's exe, so it is not
stored in this repo; pass --exe if the game is not in the default folder.

Loose files (confirmed 2026-12-04): the game mounts the folder <game dir>/upsteam002 above game.cpk, so a file placed
at its game.cpk path there replaces the original, e.g. upsteam002/ui/icon/MON/MON_camp_0005_US.gbo.
Gacha banner art = gacha_param TBL_* column "banner" (camp_0005 -> ui/icon/MON/MON_camp_0005_<LANG>.gbo), 1280x720.
"""
import os
import struct
import sys

def _unpacked_exe():  # an unpacked copy of the game's exe next to it (made by the owner; holds the icon key)
    import glob
    try:
        from psu import config
        hits = sorted(glob.glob(os.path.join(config.game_dir(), "*.exe.unpacked.exe")))
    except FileNotFoundError:
        hits = []
    return hits[0] if hits else ""


EXE = _unpacked_exe()
KEY_VA = 0x14140D640


def load_key(exe=EXE):
    import pefile
    pe = pefile.PE(exe, fast_load=True)
    rva = KEY_VA - pe.OPTIONAL_HEADER.ImageBase
    key = pe.get_data(rva, 256)
    # sanity: the first bytes of every .gbo decrypt to a PNG or DDS signature with this key
    assert bytes(a ^ b for a, b in zip(key[:4], b"\x56\x3a\xdb\xc8")) == b"\x89PNG", "unexpected key (other exe version?)"
    return key


def xor(data, key):
    return bytes(c ^ key[i & 0xFF] for i, c in enumerate(data))


def _rgb565(c):
    r, g, b = (c >> 11) & 31, (c >> 5) & 63, c & 31
    return (r << 3 | r >> 2, g << 2 | g >> 4, b << 3 | b >> 2)


def dds_info(dds):
    """(width, height, fourcc) of a DDS file."""
    if dds[:4] != b"DDS ":
        raise ValueError("not a DDS file")
    h, w = struct.unpack_from("<II", dds, 12)
    return w, h, dds[84:88]


def dds_to_ppm(dds, step=1):
    """Decode a DXT1 (BC1) or DXT5 (BC3) DDS to a binary PPM (Tk shows PPM natively). step > 1 keeps every
    step-th pixel (a smaller, faster preview). Alpha is dropped."""
    w, h, cc = dds_info(dds)
    if cc not in (b"DXT1", b"DXT5"):
        raise ValueError(f"DDS format {cc!r} is not supported (DXT1 / DXT5 only)")
    bs = 8 if cc == b"DXT1" else 16
    bw, bh = (w + 3) // 4, (h + 3) // 4
    ow, oh = (w + step - 1) // step, (h + step - 1) // step
    out = bytearray(ow * oh * 3)
    data = memoryview(dds)[128:]
    for by in range(bh):
        for bx in range(bw):
            o = (by * bw + bx) * bs + (bs - 8)  # BC3: the colour half follows 8 bytes of alpha
            c0, c1, bits = struct.unpack_from("<HHI", data, o)
            p0, p1 = _rgb565(c0), _rgb565(c1)
            if c0 > c1 or bs == 16:
                pal = (p0, p1, tuple((2 * a + b) // 3 for a, b in zip(p0, p1)),
                       tuple((a + 2 * b) // 3 for a, b in zip(p0, p1)))
            else:
                pal = (p0, p1, tuple((a + b) // 2 for a, b in zip(p0, p1)), (0, 0, 0))
            for py in range(4):
                y = by * 4 + py
                if y >= h or y % step:
                    continue
                for px in range(4):
                    x = bx * 4 + px
                    if x >= w or x % step:
                        continue
                    i = ((y // step) * ow + x // step) * 3
                    out[i:i + 3] = bytes(pal[(bits >> (2 * (py * 4 + px))) & 3])
    return b"P6 %d %d 255\n" % (ow, oh) + bytes(out)


def dds_to_png(dds, step=1):
    """The same picture as a PNG (Tk's PhotoImage reads PNG data; zlib only, no image library needed)."""
    import zlib
    ppm = dds_to_ppm(dds, step)
    i = ppm.index(b"\n")
    w, h = map(int, ppm[:i].split()[1:3])
    px = ppm[i + 1:]
    raw = b"".join(b"\0" + px[y * w * 3:(y + 1) * w * 3] for y in range(h))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def main(argv):
    exe = EXE
    if "--exe" in argv:
        i = argv.index("--exe")
        exe = argv[i + 1]
        del argv[i:i + 2]
    if len(argv) == 3 and argv[0] == "ppm":
        open(argv[2], "wb").write(dds_to_ppm(open(argv[1], "rb").read()))
        print("wrote", argv[2])
        return 0
    if len(argv) != 3 or argv[0] not in ("decode", "encode"):
        print(__doc__)
        return 1
    mode, src, dst = argv
    key = load_key(exe)
    data = open(src, "rb").read()
    if mode == "encode":
        assert data[:4] in (b"\x89PNG", b"DDS "), "input must be a PNG or DDS file"
        w, h = struct.unpack(">II", data[16:24]) if data[:4] == b"\x89PNG" else dds_info(data)[:2]
        if (w, h) != (1280, 720):
            print(f"note: image is {w}x{h}; banners and lobby slides are 1280x720")
    out = xor(data, key)
    if mode == "decode":
        assert out[:4] in (b"\x89PNG", b"DDS "), "not a .gbo image (no PNG/DDS signature after decoding)"
    open(dst, "wb").write(out)
    print(f"wrote {dst} ({len(out)} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
