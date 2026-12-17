"""rotation.py - write our own Rated / Quick Match rotation into the data patch the server sends at login.

The rotation is gamemode_param.bin (inside tss/datadownload's CPK): RMPRM_BLK01_01..07 = Rated, QMPRM_BLK01_01..07 =
Quick, block 01 = Sunday .. 07 = Saturday, hours in JST (rows start every 2 h). Per row (20 columns):
  c0 hour   c1 rule (1 Basic, 2 ACE)   c2 cost code   c3 size (2 = 5v5)   c4..c8 flags (copied from a template row)
  c9..c16 map ids (one = fixed map, several = random pool; 5xxxx = space)   c17 mode label   c18 rule label   c19 image
Cost code: 1..8 = code*100, 9..13 = 350, 450, 550, 650, 750. The client shows the rows of an hour in table order
(at most 4).

Usage: python rotation.py <datadownload.json in> <datadownload.json out> [seed]
       python rotation.py plan [seed]      (print the week: block, mode, slot, cost, maps)
The defaults are COSTS / GROUND / SPACE_POOL below; events.json "rotation" overrides them (rotation_config). The same seed gives the same map pools. The same run also applies the
campaigns and banners of tools/events.json (events_build.py; GUI: events_model.py). The edited gamemode_param.bin is stored uncompressed at the end of the CPK content (the ETOC moves behind it),
its TOC row is repointed and the header totals (ContentSize, EnabledPackedSize/EnabledDataSize) are updated; the
CPK has file/TOC CRCs disabled. Every other file is left byte-for-byte as it was. Wrong totals = login fails.
"""
import base64, json, random, struct, sys, os
from . import cpkread, crilayla, csvb, events_build  # noqa: E402

from .workspace import TOOLS as HERE_ROT  # paths below are the workspace's (its root = dirname)

COST = {100: 1, 200: 2, 300: 3, 400: 4, 500: 5, 600: 6, 700: 7, 800: 8, 350: 9, 450: 10, 550: 11, 650: 12, 750: 13}
BLOCKS = 12                     # 2-hour Rotation blocks per day (rows start at 0, 2, ... 22 JST)
COSTS = [300, 350, 400, 450, 500, 550, 600, 650, 700, 750]
# Sliding window (decided 2026-12-03): block k of the week (Sunday 00:00 JST = 0) shows COSTS[k..k+3] in Rated and
# COSTS[k+4..k+7] in Quick (wrapping); the rightmost Bracket of each mode is space, the others ground. Every cost gets
# one space block and three ground blocks per mode every 10 blocks.

# Ground map weights from the owner's map reviews: score 1-5 and fit per Cost range (Low 300-400, Mid 450-550,
# High 600-750): g = good (x2), o = ok (x1), p = poor (x0.5). Only the official mirrors (Impact Site, City Ruins) exist:
# unofficial mirror ids (10601, 12401, ...) never load (tested 2026-12-04: the match never launches).
FIT = {"g": 2.0, "o": 1.0, "p": 0.5}
GROUND = {  # map id: (name, score, low, mid, high, mirror id or None)
    10000: ("Mountain Area", 4, "o", "o", "o", None),
    10200: ("Tropical Desert", 3, "g", "g", "o", None),
    10300: ("Port Base", 4, "p", "g", "g", None),
    10301: ("Port Base (Sunset)", 4, "p", "o", "g", None),
    10302: ("Port Base (High Tide)", 4, "g", "g", "o", None),
    10500: ("Impact Site", 1, "p", "p", "o", None),
    10501: ("Impact Site (Mirror)", 4, "o", "g", "g", None),
    10600: ("Deserted City", 4, "p", "g", "o", None),
    10700: ("City Ruins", 2, "p", "g", "p", None),
    10701: ("City Ruins (Mirror)", 4, "g", "g", "g", None),
    10800: ("Arctic Base", 5, "g", "g", "g", None),
    10900: ("Trenches", 2, "p", "o", "p", None),
    11100: ("Jungle", 3, "g", "g", "p", None),
    11200: ("Military Base", 3, "p", "g", "o", None),
    11300: ("Military Port", 4, "g", "g", "o", None),
    11400: ("Underground Base", 3, "g", "g", "o", None),
    11700: ("Supply Base", 1, "p", "p", "p", None),
    11800: ("Colony Drop Area", 3, "p", "g", "g", None),
    11900: ("Mass Driver", 2, "p", "o", "g", None),
    12000: ("Great Canyon", 4, "g", "g", "g", None),
    12100: ("Resort", 4, "p", "o", "g", None),
    12200: ("Mining City", 3, "o", "o", "g", None),
    12300: ("Colony Interior (Frontier IV)", 1, "p", "p", "o", None),
    12400: ("Massive Impact Site (Tampico)", 1, "p", "p", "o", None),
}
# Space: all 5 maps, the 3 favourites listed twice (2/8 each; Resource Satellite and Dark Space 1/8). Duplicate pool
# entries work (tested 2026-12-04).
SPACE_POOL = [50400, 50200, 50300, 50100, 50400, 50200, 50300, 50000]
# Team size per Bracket position (row c3; the client's labels run 1 = "6 vs 6" .. 6 = "1 vs 1", 2 = 5v5 confirmed).
# Test setup (2026-12-03): Rated slot 1 = 1v1 (enough players?), slot 2 = 5v5, slot 3 = 6v6, slot 4 (space) = 5v5.
# Quick: the same without the 1v1. 1v1 uses the normal weighted ground pools (any map works in 1v1, as in Custom).
SIZE_CODE = {"6v6": 1, "5v5": 2, "4v4": 3, "3v3": 4, "2v2": 5, "1v1": 6}
SLOT_SIZE = {"RMPRM": ["1v1", "5v5", "6v6", "5v5"], "QMPRM": ["5v5", "5v5", "6v6", "5v5"]}
SPACE_NAMES = {50000: "Dark Space", 50100: "Resource Satellite", 50200: "Space Fortress Interior",
               50300: "Derelict Colony", 50400: "Lunar Debris Belt"}  # 50000/50400 confirmed in game 2026-12-04

# Banners: every date string ending a live banner is overwritten in place (same CSVB string pool slot, NUL padded).
def rotation_config(ev=None):
    """events.json "rotation" over the defaults above:
      seed        map pool seed (else events.json "seed")
      costs       the cost cycle; block k shows costs[k..k+3] in Rated and costs[k+4..k+7] in Quick (wrapping)
      sizes       {"rated": [4 team sizes], "quick": [4]} per Bracket, left to right
      spaceSlot   {"rated": 3, "quick": 3}: the Bracket (0-3) that is space, or null for none
      ground      {map id: [score 0-5, low, mid, high fit g/o/p]}: score 0 = never picked
      spacePool   [space map ids], one Bracket's pool; a map listed twice comes up twice as often"""
    r = (ev or {}).get("rotation", {})
    cfg = {"seed": r.get("seed", (ev or {}).get("seed", 20261203)),
           "costs": list(r.get("costs", COSTS)),
           "sizes": {"RMPRM": list(r.get("sizes", {}).get("rated", SLOT_SIZE["RMPRM"])),
                     "QMPRM": list(r.get("sizes", {}).get("quick", SLOT_SIZE["QMPRM"]))},
           "space": {"RMPRM": r.get("spaceSlot", {}).get("rated", 3), "QMPRM": r.get("spaceSlot", {}).get("quick", 3)},
           "ground": {m: (v[1], v[2], v[3], v[4]) for m, v in GROUND.items()},
           "spacePool": list(r.get("spacePool", SPACE_POOL))}
    for m, v in r.get("ground", {}).items():
        cfg["ground"][int(m)] = tuple(v)
    return cfg


def validate_rotation(cfg):
    """Raise ValueError if the rotation cannot be built."""
    if len(cfg["costs"]) < 1 or any(c not in COST for c in cfg["costs"]):
        raise ValueError(f"Rotation costs must be from {sorted(COST)}")
    for p in ("RMPRM", "QMPRM"):
        if len(cfg["sizes"][p]) != 4 or any(x not in SIZE_CODE for x in cfg["sizes"][p]):
            raise ValueError(f"Rotation team sizes need 4 of {list(SIZE_CODE)}")
        if cfg["space"][p] not in (None, 0, 1, 2, 3):
            raise ValueError("Rotation space Bracket must be 1-4 or none")
    for m, (score, *fit) in cfg["ground"].items():
        if not 0 <= score <= 5 or any(f not in FIT for f in fit):
            raise ValueError(f"Rotation map {m}: score 0-5 and fit g/o/p")
    if sum(1 for v in cfg["ground"].values() if v[0] > 0) < 8:
        raise ValueError("Rotation: at least 8 ground maps need a score above 0 (a pool holds 8)")
    if not 1 <= len(cfg["spacePool"]) <= 8 or any(m not in SPACE_NAMES for m in cfg["spacePool"]):
        raise ValueError("Rotation space pool: 1-8 entries of the space maps")


def cost_range(c):
    return 0 if c <= 400 else 1 if c <= 550 else 2


def ground_weights(cost, cfg=None):
    cfg = cfg or rotation_config()
    w = {}
    for mid, (score, lo, mi, hi) in cfg["ground"].items():
        x = score * FIT[(lo, mi, hi)[cost_range(cost)]]
        if x > 0:
            w[mid] = x
    return w


def draw_pool(rng, cost, n=8, cfg=None):
    """Weighted draw of n distinct ground maps (Efraimidis-Spirakis keys)."""
    w = ground_weights(cost, cfg)
    return sorted(w, key=lambda m: rng.random() ** (1.0 / w[m]), reverse=True)[:n]


def week_plan(seed=None, cfg=None):
    """[(day 1-7, hour, prefix, slot 0-3, cost, space?, maps, size)] for the whole week."""
    cfg = cfg or rotation_config()
    rng = random.Random(cfg["seed"] if seed is None else seed)
    costs = cfg["costs"]
    plan = []
    for day in range(1, 8):
        for blk in range(BLOCKS):
            k = (day - 1) * BLOCKS + blk
            for i in range(8):
                prefix, slot = ("RMPRM", i) if i < 4 else ("QMPRM", i - 4)
                cost = costs[(k + i) % len(costs)]
                space = slot == cfg["space"][prefix]
                maps = cfg["spacePool"] if space else draw_pool(rng, cost, cfg=cfg)
                plan.append((day, blk * 2, prefix, slot, cost, space, maps, cfg["sizes"][prefix][slot]))
    return plan


def _parse(b):
    import tempfile
    with tempfile.NamedTemporaryFile(delete=False, suffix=".bin") as f:
        f.write(b)
    try:
        return csvb.parse(f.name)
    finally:
        os.unlink(f.name)


def csvb_replace(b, new_rows):
    """new_rows: {table name: [raw row bytes]}. Rebuilds the data region, shifts everything after it."""
    _, ds, (toff, e1, e2, e3, doff) = _parse(b)
    order = sorted(ds, key=lambda d: d["dataoff"])
    start = order[0]["dataoff"]
    end = max(d["dataoff"] + d["rows"] * d["stride"] for d in ds)
    assert 0 <= toff - end < 16, "data region is not followed by the type array"
    out = bytearray(b[:start])
    pos = {}
    for d in order:
        rows = new_rows.get(d["name"])
        blob = b"".join(rows) if rows is not None else b[d["dataoff"]:d["dataoff"] + d["rows"] * d["stride"]]
        while len(out) % 8:
            out.append(0)
        pos[d["name"]] = (len(out), len(rows) if rows is not None else d["rows"])
        out += blob
    while len(out) % 16 != toff % 16:
        out.append(0)
    delta = len(out) - toff
    out += b[toff:]
    struct.pack_into("<5I", out, 12, toff + delta, e1 + delta, e2 + delta, e3 + delta, doff)
    for i, d in enumerate(ds):
        o = doff + 40 * i
        off, n = pos[d["name"]]
        struct.pack_into("<I", out, o + 20, n)
        struct.pack_into("<I", out, o + 36, off)
    return bytes(out)


def find_template(b, ds, hdr, prefix, kind):
    by = {d["name"]: d for d in ds}
    for day in range(1, 8):
        d = by[f"{prefix}_BLK01_{day:02d}"]
        for i, r in enumerate(csvb.rows(b, hdr, d)):
            maps = [m for m in r[9:17] if m]
            ground = all(m < 50000 for m in maps)
            if r[1] == 1 and r[3] == 2 and len(maps) > 1 and ground == (kind == "ground") and r[17].endswith(("_00", "_01")):
                return b[d["dataoff"] + i * d["stride"]: d["dataoff"] + (i + 1) * d["stride"]]
    raise AssertionError(f"no {kind} random-pool template row in {prefix}")


# Quick events (events.json "quickEvents"), decoded from live captures 20/21 (.scratch/special-battles/research.md):
#   {"day": "sunday", "slot": 3, "type": "limited", "restriction": "general", "cost": 550, "size": "5v5", "map": 10800}
#   {"day": "sunday", "slot": 4, "type": "situation", "situation": 85, "map": 10800}   (optional "size": "3v3")
#   {"day": "saturday", "slot": 3, "type": "special", "restriction": "raid", "cost": 700, "map": 11800}  (live: 4v4, 6 min)
# slot = the Quick Bracket 1-4 it replaces, all day (every 2-hour block). The rows are cloned from live rows of these
# types (their mode/rule labels are strings in the file), so the gamemode_param of capture 21 is the base when present.
DAYS = ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"]
RESTRICT = {"general": 1, "raid": 2, "support": 3}
EVENT_GM = os.path.join(os.path.dirname(HERE_ROT), "fixtures", "gamemode_param_c21.bin")


def event_templates(b, ds, hdr):
    """{type: row bytes} plus {map: image} from the live rows in this gamemode_param."""
    tpl, img = {}, {}
    for d in ds:
        if not d["name"].startswith(("QMPRM_BLK", "RMPRM_BLK")):
            continue
        for i, r in enumerate(csvb.rows(b, hdr, d)):
            raw = b[d["dataoff"] + i * d["stride"]: d["dataoff"] + (i + 1) * d["stride"]]
            maps = [m for m in r[9:17] if m]
            if len(maps) == 1:
                img.setdefault(maps[0], r[19])
            if r[17] == "$game_mode_09" and r[1] == 1 and r[18] == "$game_rule_01":
                tpl.setdefault("limited", raw)
            elif r[1] == 107:
                tpl.setdefault("special", raw)
            elif r[1] == 113:
                tpl.setdefault("situation", raw)
    return tpl, img


def apply_quick_events(b, ds, hdr, rows, events):
    if not events:
        return rows
    by = {d["name"]: d for d in ds}
    d0 = by["QMPRM_BLK01_01"]
    offs, _ = csvb.layout(d0)
    ct = d0["ctypes"]
    put = lambda r, c, v: struct.pack_into(csvb.FMT[ct[c]], r, offs[c], v)
    tpl, img = event_templates(b, ds, hdr)
    for e in events:
        typ = e["type"]
        if typ not in tpl:
            raise SystemExit(f"quickEvents: no live '{typ}' row to copy in this gamemode_param ({EVENT_GM} missing?)")
        day = DAYS.index(e["day"].lower()) + 1
        name = f"QMPRM_BLK01_{day:02d}"
        tbl = rows[name]
        slot = int(e["slot"]) - 1
        if e["map"] not in img:
            raise SystemExit(f"quickEvents: no picture known for map {e['map']}")
        for k in range(len(tbl)):
            if k % 4 != slot:
                continue
            r = bytearray(tpl[typ])
            hour = struct.unpack_from("<h", tbl[k], offs[0])[0]
            put(r, 0, hour)
            if typ == "situation":
                put(r, 7, int(e["situation"]))
                if e.get("size"):  # optional team size (untested: live situation rows keep their own)
                    put(r, 3, SIZE_CODE[e["size"]])
            else:
                put(r, 2, COST[int(e["cost"])])
                put(r, 3, SIZE_CODE[e.get("size", "5v5" if typ == "limited" else "4v4")])
                put(r, 4, RESTRICT[e["restriction"]])
            for j in range(8):
                put(r, 9 + j, int(e["map"]) if j == 0 else 0)
            put(r, 19, img[e["map"]])
            tbl[k] = bytes(r)
    return rows


def build_rows(b, ds, hdr, plan):
    by = {d["name"]: d for d in ds}
    offs, _ = csvb.layout(by["RMPRM_BLK01_01"])
    tpl = {(p, k): find_template(b, ds, hdr, p, k) for p in ("RMPRM", "QMPRM") for k in ("ground", "space")}
    out = {}
    for day, hour, prefix, slot, cost, space, maps, size in plan:
        r = bytearray(tpl[(prefix, "space" if space else "ground")])
        struct.pack_into("<h", r, offs[0], hour)
        struct.pack_into("<h", r, offs[1], 1)      # Basic rule
        struct.pack_into("<h", r, offs[2], COST[cost])
        struct.pack_into("<h", r, offs[3], SIZE_CODE[size])
        for j in range(8):
            struct.pack_into("<i", r, offs[9 + j], maps[j] if j < len(maps) else 0)
        out.setdefault(f"{prefix}_BLK01_{day:02d}", []).append(bytes(r))
    return out


COMPRESS_MIN = 0x200  # files at least this big go in CRILAYLA-compressed (the client refuses a ~4 MB+ patch)


def cpk_replace(cpk, name, data):
    """Append data (stored plain: cpk_compact compresses each file once at the end) and repoint the TOC row of
    `name`; update the header sizes."""
    stored = data
    buf = bytearray(cpk)
    _, hcols, hrows = cpkread.parse_utf(buf, 0x10)
    h = hrows[0]
    toc, content = h["TocOffset"], h["ContentOffset"]
    base = min(toc, content)
    # TOC row layout
    tb = toc + 0x10 + 8
    ver, rows_off, str_off, data_off, name_off, ncols, rowlen, nrows = struct.unpack(">HHIIIHHI", buf[tb:tb + 24])
    _, tcols, trows = cpkread.parse_utf(buf, toc + 0x10)
    sizes = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 8, 7: 8, 8: 4, 9: 8, 0xA: 4, 0xB: 8, 0xC: 16}
    col_off, o = {}, 0
    for cname, stor, typ, _ in tcols:
        if stor == 0x50:
            col_off[cname] = o
            o += sizes[typ]
    idx = [i for i, r in enumerate(trows) if r["FileName"] == name]
    assert len(idx) == 1, name
    old = trows[idx[0]]
    hb = 0x10 + 8
    _, hrows_off, _, _, _, _, hrowlen, _ = struct.unpack(">HHIIIHHI", buf[hb:hb + 24])
    ho, o = {}, 0
    for cname, stor, typ, _ in hcols:
        if stor == 0x50:
            ho[cname] = o
            o += sizes[typ]
    hrow = hb + hrows_off
    etoc, etoc_size = h["EtocOffset"], h["EtocSize"]
    assert etoc == content + h["ContentSize"], "expected the ETOC right after the content"
    # keep the standard layout: [header][TOC][GTOC][content ... new file][ETOC]
    tail = bytes(buf[etoc:])                     # ETOC and its padding
    del buf[etoc:]
    new_off = len(buf)                           # content end is 64-aligned
    buf += stored
    while len(buf) % 64:
        buf.append(0)
    new_etoc = len(buf)
    buf += tail
    row = tb + rows_off + idx[0] * rowlen
    struct.pack_into(">I", buf, row + col_off["FileSize"], len(stored))
    struct.pack_into(">I", buf, row + col_off["ExtractSize"], len(data))
    struct.pack_into(">Q", buf, row + col_off["FileOffset"], new_off - base)
    struct.pack_into(">Q", buf, hrow + ho["ContentSize"], new_etoc - content)
    struct.pack_into(">Q", buf, hrow + ho["EtocOffset"], new_etoc)
    # totals over all files (CRI names them the other way round: EnabledPackedSize = sum of ExtractSize)
    for col, field in (("EnabledPackedSize", "ExtractSize"), ("EnabledDataSize", "FileSize")):
        v = struct.unpack_from(">Q", buf, hrow + ho[col])[0]
        assert v == sum(r[field] for r in trows), (col, v)
        struct.pack_into(">Q", buf, hrow + ho[col], v - old[field] + (len(data) if field == "ExtractSize" else len(stored)))
    return bytes(buf)


def cpk_compact(cpk, compress=True):
    """Drop the dead copies cpk_replace leaves behind: lay the live files out again from the content start, in their
    current order, aligned like the original (Align), and move the ETOC up behind them. compress: files stored plain
    from COMPRESS_MIN bytes up go in CRILAYLA-compressed when that is smaller (the slow part of a build; events.json
    "uncompressedPatch": true skips it, for launcher players only: the patch grows past the game's own 4 MiB)."""
    buf = bytes(cpk)
    _, hcols, hrows = cpkread.parse_utf(bytearray(buf), 0x10)
    h = hrows[0]
    toc, content, align = h["TocOffset"], h["ContentOffset"], h["Align"] or 64
    base = min(toc, content)
    sizes = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 8, 7: 8, 8: 4, 9: 8, 0xA: 4, 0xB: 8, 0xC: 16}
    tb = toc + 0x10 + 8
    _, rows_off, _, _, _, _, rowlen, _ = struct.unpack(">HHIIIHHI", buf[tb:tb + 24])
    _, tcols, trows = cpkread.parse_utf(bytearray(buf), toc + 0x10)
    col_off, o = {}, 0
    for cname, stor, typ, _ in tcols:
        if stor == 0x50:
            col_off[cname] = o
            o += sizes[typ]
    hb = 0x10 + 8
    _, hrows_off, _, _, _, _, _, _ = struct.unpack(">HHIIIHHI", buf[hb:hb + 24])
    ho, o = {}, 0
    for cname, stor, typ, _ in hcols:
        if stor == 0x50:
            ho[cname] = o
            o += sizes[typ]
    hrow = hb + hrows_off
    etoc = h["EtocOffset"]
    out = bytearray(buf[:content])
    packed_delta = 0
    order = sorted(range(len(trows)), key=lambda i: trows[i]["FileOffset"])
    for i in order:
        r = trows[i]
        start = base + r["FileOffset"]
        data = buf[start:start + r["FileSize"]]
        if compress and r["FileSize"] == r["ExtractSize"] and r["FileSize"] >= COMPRESS_MIN:
            c = crilayla.compress(data)
            if len(c) < len(data):
                packed_delta += len(data) - len(c)
                data = c
                struct.pack_into(">I", out, tb + rows_off + i * rowlen + col_off["FileSize"], len(c))
        while len(out) % align:
            out.append(0)
        struct.pack_into(">Q", out, tb + rows_off + i * rowlen + col_off["FileOffset"], len(out) - base)
        out += data
    while len(out) % align:
        out.append(0)
    new_etoc = len(out)
    out += buf[etoc:]
    struct.pack_into(">Q", out, hrow + ho["ContentSize"], new_etoc - content)
    struct.pack_into(">Q", out, hrow + ho["EtocOffset"], new_etoc)
    v = struct.unpack_from(">Q", out, hrow + ho["EnabledDataSize"])[0]  # = sum of FileSize (see cpk_replace)
    struct.pack_into(">Q", out, hrow + ho["EnabledDataSize"], v - packed_delta)
    return bytes(out)


def get_file(cpk, name):
    _, _, files = _list(cpk)
    ent = [f for f in files if f[0].endswith(name)][0]
    raw = cpk[ent[1]:ent[1] + ent[2]]
    return cpkread.crilayla(raw) if ent[3] != ent[2] else raw


def main(src, dst, seed=None, events=events_build.EVENTS):
    """Rotation (seed: argument, else events.json "seed") + campaigns and banners from events.json."""
    ev = events_build.load(events)
    events_build.validate(ev)
    cfg = rotation_config(ev)
    validate_rotation(cfg)
    seed = seed or cfg["seed"]
    j = json.load(open(src, encoding="utf-8"))
    cpk = base64.b64decode(j["downloadData"])
    # the patch's boot_version.bin must equal what the server announces (config gameVersion), or every login fails
    boot = get_file(cpk, "boot_version.bin").decode(errors="replace")
    cfgp = os.path.join(os.path.dirname(HERE_ROT), "config.json")
    want = json.load(open(cfgp, encoding="utf-8")).get("gameVersion") if os.path.isfile(cfgp) else None
    if want and boot != want:
        raise SystemExit(f"{src}: boot_version {boot} but config.json gameVersion is {want}: wrong base file "
                         f"(the live base is srv/fixtures/datadownload.json)")
    gm = get_file(cpk, "gamemode_param.bin")
    if ev.get("quickEvents") and os.path.isfile(EVENT_GM):
        gm = open(EVENT_GM, "rb").read()  # same game version; it carries live Limited/Special/Situation rows to copy
    _, ds, hdr = _parse(gm)
    plan = week_plan(seed, cfg)
    gm2 = csvb_replace(gm, apply_quick_events(gm, ds, hdr, build_rows(gm, ds, hdr, plan), ev.get("quickEvents")))
    for e in ev.get("quickEvents") or []:
        if e.get("ruleLabel"):  # e.g. $game_rule_04_08m (Simple Battle 8 min); set after the rebuild, strings go in the pool
            t = f"QMPRM_BLK01_{DAYS.index(e['day'].lower()) + 1:02d}"
            for k in range(len(events_build.table_rows(gm2, t))):
                if k % 4 == int(e["slot"]) - 1:
                    gm2 = events_build.set_cells(gm2, t, k, {18: e["ruleLabel"]})
    cpk2 = cpk_replace(cpk, "gamemode_param.bin", gm2)
    cpk2 = events_build.apply(cpk2, ev, get_file, cpk_replace)
    fast = bool(ev.get("uncompressedPatch"))
    cpk3 = cpk_compact(cpk2, compress=not fast)
    if fast and len(cpk3) > events_build.CPK_CAP:
        print(f"uncompressedPatch: the CPK would be {len(cpk3):,} bytes, over what fits in the {events_build.PATCH_CAP >> 20} "
              "MiB download as base64: compressed instead")
        cpk3 = cpk_compact(cpk2, compress=True)
    if len(cpk3) > events_build.CPK_CAP:
        raise SystemExit(f"The data patch is {len(cpk3):,} bytes even compressed: as base64 it is over the launcher's "
                         f"{events_build.PATCH_CAP >> 20} MiB download limit and every login would fail. Undo some table "
                         "changes.")
    cpk2 = cpk3
    j["downloadData"] = base64.b64encode(cpk2).decode()
    tmp = dst + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(j, f, separators=(",", ":"))
    os.replace(tmp, dst)
    print(f"seed {seed}; gamemode_param.bin {len(gm)} -> {len(gm2)} bytes; events from {events}; "
          f"CPK {len(cpk)} -> {len(cpk2)}; wrote {dst}")
    write_boot_copy(cpk2)


BOOT_NAME = "boot_param/boot_param.cpk"
BOOT_BUFFER = 0xd00000  # the game loads the built-in pack into a fixed buffer of this size


def write_boot_copy(patch):
    """The game also keeps its BUILT-IN table pack (game.cpk boot_param/boot_param.cpk: the same 64 tables, older)
    loaded, and online matches resolve some data through it: rows the patch ADDS (new weapons, suits) were missing
    there. Ship the patch as that pack too, through the launcher (data/launcher/game/upsteam002/<pack>, a loose file
    that wins over game.cpk), keeping the original boot_version.bin so the download still counts as newer.
    Skipped when the workspace has no launcher folder or the game folder is not set."""
    root = os.path.dirname(HERE_ROT)
    game = os.path.join(root, "data", "launcher", "game")
    if not os.path.isdir(game):
        return
    out = os.path.join(game, "upsteam002", *BOOT_NAME.split("/"))
    try:
        from . import gamecpk
        orig = gamecpk.read(BOOT_NAME, overrides=False)
    except Exception as err:  # no game folder: leave any earlier copy alone rather than guess
        print(f"built-in pack copy skipped ({err})")
        return
    cpk = cpk_compact(cpk_replace(patch, "boot_version.bin", get_file(orig, "boot_version.bin")), compress=True)
    if len(cpk) > BOOT_BUFFER:
        if os.path.exists(out):
            os.remove(out)
        print(f"WARNING: built-in pack copy is {len(cpk):,} bytes, over the game's {BOOT_BUFFER:,} byte buffer: "
              "not shipped (new rows will not work in online matches)")
        return
    os.makedirs(os.path.dirname(out), exist_ok=True)
    if os.path.isfile(out) and open(out, "rb").read() == cpk:
        return
    tmp = out + ".tmp"
    with open(tmp, "wb") as f:
        f.write(cpk)
    os.replace(tmp, out)
    print(f"built-in pack copy {len(cpk):,} bytes -> {out}")


def print_plan(seed=None):
    days = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
    names = {m: GROUND[m][0] for m in GROUND}
    names.update({GROUND[m][5]: GROUND[m][0] + " (Mirror)" for m in GROUND if GROUND[m][5]})
    names.update(SPACE_NAMES)
    for day, hour, prefix, slot, cost, space, maps, size in week_plan(seed, rotation_config(events_build.load(events_build.EVENTS))):
        mode = "Rated" if prefix == "RMPRM" else "Quick"
        kind = "SPACE " if space else "ground"
        print(f"{days[day - 1]} {hour:02d}:00 {mode} {slot + 1} {cost} {size} {kind} " + ", ".join(names[m] for m in maps))


def _list(cpk):
    import tempfile
    with tempfile.NamedTemporaryFile(delete=False, suffix=".cpk") as f:
        f.write(cpk)
    try:
        return cpkread.list_cpk(f.name, False)
    finally:
        os.unlink(f.name)


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "plan":
        print_plan(*(int(a) for a in sys.argv[2:3]))
    else:
        main(sys.argv[1], sys.argv[2], *(int(a) for a in sys.argv[3:4]))
