"""Stickers (the game calls them markings): the 256 sticker slots, and filling or replacing one with your own image.

Each sticker dec_NNN (NNN = its row in marking_param.bin UNIQUE, 000-255) is three images and two texts:
  decal/dec_NNN.dds                      256x256 DXT5, one mip: what is painted on the suit
  ui/icon/DECALL/DECALL_dec_NNN.gbo      300x300 DXT5, encrypted (iconfile): the big picture (shop, paint menu);
                                         the sticker at 0.85 scale from (42, 44) with a drop shadow
  ui/icon/DECALM/DECALM_dec_NNN.gbo      160x132 DXT5, encrypted: the list icon; 0.40 scale from (30, 16)
  $marking_dec_NNN / $ruby_dec_NNN       name / sort key (lang_01)
The save keeps a placed sticker as one byte (its number: the paint records' sticker bytes, 2026-12-06), so the
game can't have more than 256: new stickers go in the free slots (no files, release flag 0: dec_187, dec_255) or
replace one of the game's. Measured 2026-12-12 from the game's files; untested in game.

events.json "stickers": {"dec_187": {"name": "My sticker"}}: the art is <workspace>/data/stickers/dec_187.png
(any size; fitted into the square, transparent where it's empty). A free slot also gets a marking_param row like
the game's stickers (rarity 1, 1000 DP / 10 RT, on sale).
"""
import datetime
import os

import numpy as np

from .workspace import ROOT

ART_DIR = os.path.join(ROOT, "data", "stickers")
TABLE = ("marking_param.bin", "UNIQUE")
DECAL = (256, 256)
ICONS = {"DECALL": ((300, 300), 0.855, (42, 44), 4), "DECALM": ((160, 132), 0.40, (30, 16), 2)}


def art_path(code):
    return os.path.join(ART_DIR, code + ".png")


def entries(ev):
    return {c: e for c, e in (ev.get("stickers") or {}).items() if not c.startswith("_")}


def square(rgba, size=256):
    """Fit an image into a transparent size x size square, aspect kept."""
    from psu import dds as D
    h, w = rgba.shape[:2]
    s = size / max(w, h)
    nw, nh = max(1, round(w * s)), max(1, round(h * s))
    img = D.resize(rgba, nw, nh) if (nw, nh) != (w, h) else rgba
    out = np.zeros((size, size, 4), np.uint8)
    y, x = (size - nh) // 2, (size - nw) // 2
    out[y:y + nh, x:x + nw] = img
    return out


def icon(decal, size, scale, at, shadow):
    """An icon like the game's: the sticker scaled onto a transparent canvas, with a soft dark drop shadow."""
    from psu import dds as D
    w, h = size
    n = round(256 * scale)
    s = D.resize(decal, n, n).astype(np.float32) / 255
    out = np.zeros((h, w, 4), np.float32)

    def paste(img, x, y):
        x0, y0, x1, y1 = max(0, x), max(0, y), min(w, x + n), min(h, y + n)
        if x1 <= x0 or y1 <= y0:
            return
        src = img[y0 - y:y1 - y, x0 - x:x1 - x]
        a, b = src[..., 3:4], out[y0:y1, x0:x1]
        oa = a + b[..., 3:4] * (1 - a)
        rgb = (src[..., :3] * a + b[..., :3] * b[..., 3:4] * (1 - a)) / np.maximum(oa, 1e-6)
        out[y0:y1, x0:x1] = np.concatenate([rgb, oa], -1)

    sh = np.zeros_like(s)
    sh[..., 3] = s[..., 3] * 0.6
    paste(sh, at[0] + shadow, at[1] + shadow)
    paste(s, at[0], at[1])
    return (out * 255 + 0.5).astype(np.uint8)


def images(rgba):
    """Your picture -> {game path: DDS bytes (icons not yet encrypted)} for sticker 'dec_NNN' (paths use {c})."""
    from psu import dds as D
    decal = square(rgba)
    out = {"decal/{c}.dds": D.encode(decal, b"DXT5")}
    for d, (size, scale, at, shadow) in ICONS.items():
        out[f"ui/icon/{d}/{d}_{{c}}.gbo"] = D.encode(icon(decal, size, scale, at, shadow), b"DXT5")
    return out


def files(ev, report=None):
    """{game path: bytes} for every sticker in events.json that has its art."""
    from . import iconfile
    out, key = {}, None
    for c, e in entries(ev).items():
        p = art_path(c)
        if not os.path.isfile(p):
            if report is not None:
                report.append(f"sticker {c}: no art at {p}")
            continue
        from psu import dds as D
        for path, b in images(D.read_png(p)).items():
            path = path.format(c=c)
            if path.endswith(".gbo"):
                if key is None:
                    key = iconfile.load_key()
                b = iconfile.xor(b, key)
            out[path] = b
    return out


def texts(ev):
    t = {}
    for c, e in entries(ev).items():
        if e.get("name"):
            t["$marking_" + c] = e["name"]
            t["$ruby_" + c] = e["name"].lower().replace(" ", "")
    return t


def apply_rows(cpk, ev, get_file, cpk_replace):
    """Free slots in events.json stickers (release flag 0) get a row like the game's stickers: on sale from today."""
    from . import events_build as E
    want = entries(ev)
    if not want:
        return cpk
    b = get_file(cpk, TABLE[0])
    h = E.table_header(b, TABLE[1])
    rows = E.table_rows(b, TABLE[1])
    today = datetime.date.today()
    template = {"rarity": 1, "dpTradeClass": 1, "dpTradeClassLevel": 1, "dpTradePrice": 1000, "rcTradePrice": 10,
                "tradeReleaseYear": today.year, "tradeReleaseMonth": today.month, "tradeReleaseDate": today.day,
                "releaseFlag": 129}
    for i, r in enumerate(rows):
        if r[0] in want and not r[h.index("releaseFlag")]:
            b = E.set_cells(b, TABLE[1], i, {h.index(k): v for k, v in template.items()})
    return cpk_replace(cpk, TABLE[0], b)
