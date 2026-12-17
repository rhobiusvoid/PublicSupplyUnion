"""events_build.py - campaigns and banners for the data patch, from tools/events.json.

events.json (edited by hand or with tools/events_model.py):
  startDash        system_param SDC_PARAM: on (1/0), days, and bonuses in percent ON TOP of normal
                   (0 = 1x, 900 = 10x): dp, exp, cp, containers; missions = daily mission reward multiplier.
                   The server gives Start Dash to the players in config "startDash" (default "all").
  hangar           Hangar Enhancement (enhance_facility_param HNG_CAMP row 3 = better Great/Howling odds,
                   ENHBNS_CAMP row 2 = 3x enhancement points when recycling): on + end date. Off = the live dates.
  gboDays          Bonus Days (system_param BODAY_PERIOD, CBC_PARAM, CBC_RWDDP/EXP/CP/CNTN1/CNTN2, reward_param
                   RWD_PERIOD row 2): start, end, and dp/exp/cp in percent on top (200 = 3x).
  limitedMissions  directive_param LDTV_MNG_SET: mission set id, start, end.
  banners          gacha_param banner slots by table name (the slot number = RNDMAP row = the server's banner
                   index): per used row firstday, lastday, displaylastday, banner image (camp_NNNN =
                   ui/icon/MON/MON_camp_NNNN_<LANG>.gbo), price, price10. (10-pull-only banners: not possible
                   from the data; clearing flag bit 1 or 32 still shows the single pull, tested 2026-12-04.)
  testBanners      (testing) number of extra Supply Drop copies to add; testBannerSlots = RNDMAP rows to put them in
                   first (replacing the banner there). Result: the game shows rows 0-10 only, typed by row
                   (SLOT_TYPES); see tools/EVENTS_EDITOR.md.
  pve              Battle Simulator (pve_param): rankingUpload (0 = never send times to the Steam leaderboards),
                   missions {code: {timeLimit, map, layoutFrom, music, bossMusic, multiHp, suits, waves}}; see
                   apply_pve. map must be one with a spawn layout (PVE_MAPS).
  giftOperators    [first, last]: announcers in that index range can be given through the reward box (reward type 23,
                   item no = index; the claim code unlocks only rows with OPE_PRM rule 4 or 6, so other rows in the
                   range are set to rule 4). Ownership is per account; the gift itself is in gifts.json.
  dpShopAll        {"price": 10}: everything is sold in the DP shop at that price from the first rank: every level below
                   50 of every real suit and weapon (ones live flags at all; not transform halves), every custom part,
                   wear, accessory, mark and pattern (cosmetics without an RT price get the same RT price). See
                   apply_dp_shop.
  dpShop           {kind: {key: {sell, price, rank, rankLevel, rt}}}: DP shop items one by one, applied after Unit
                   Changes and dpShopAll. kind = units / weapons (key "rgm_00:1" = code:level), parts (key = part
                   code, c_parts_01_3), wears / accessories / marks / patterns (key = code). sell true = listed
                   (フラグ bit 1, cosmetics releaseFlag 129; a sale date of 0 or 3000 becomes 2018/9/27), false =
                   taken off (suits and weapons also leave the RT shop: bit 128); price = DP; rank 1-15 = the pilot rank needed (1 Private 2nd Class .. 15 General,
                   0 = none) and rankLevel its level; rt = RT price (cosmetics). A missing field keeps the game's.
                   A suit level sold here is made usable (release_units): flag 129, rank 1/1 when it had none, its
                   weapons at that level dated, default weapons marked, and it leaves the MS refusal list, so an
                   unreleased suit (date 3000) does not kick to the title screen.
                   The game sells a suit or weapon level only once the levels below it are owned.
  clearRefusal     true: empty the client's MS refusal list (uis_param UIPM_REFUSAL: 37 collab/unreleased suits
                   that can be neither bought nor claimed while listed) and its custom part blacklist
                   (UIPM_REFUSAL3: Enhancement Program [Melee] c_parts_64). A part sold through dpShop also leaves it.
  freeSoundPacks   [bits]: the Premium Sound Pack tracks (sound_param BGMSEL flag 128|bit: 1 = Vol. 1, 2 = Vol. 2,
                   4 = a third pack) become free BGM (flag 64). The client re-syncs the packs to Steam DLC ownership
                   at every boot, so a server grant cannot unlock them.
  skillTuning      {key: {cond, cv1, cv2, time, effects: [[effect id, value], ...]}}: rewrites a skill's or custom part's
                   perk_param row (trigger condition, its two values, duration in frames (60 = 1 s) and up to 16
                   effects; a missing field keeps the game's). key = skill code (msskill_17_01), "#1582" for an
                   unnamed skill (skill_param row), or "part:c_parts_01_5". Some perk rows are shared by several
                   skills: tuning one changes them all. Effect and condition names: tools/perk_effects.json.
  weaponTuning     {weapon code: {"levels": {"1": {LEVEL column: value}, "*": {...}}, "unique": {UNIQUE column: value}}}:
                   weapon_param stats. LEVEL (per weapon level; "*" = every level): 威力 damage, よろけ蓄積値 stagger
                   build-up, 射程 range, 装弾数 magazine, 消費弾数 ammo per shot, HP. UNIQUE (the whole weapon; times in
                   frames, 60 = 1 s): リロード時間 reload, 収束完了フレーム focus, 使用後クールタイム cooldown, 連射速度
                   rate of fire, ヒット回数 hits, 対MS補正 / 対拠点補正 damage vs MS / bases, 速度 speed, 爆発半径 blast
                   radius, ... (any column with a unique name). Applied after Unit Changes.
                   Columns that hold a weapon row number (同時発射する武器番号, 収束後の武器番号, 分離後の武器番号NN)
                   also take a weapon code, e.g. "同時発射する武器番号": "at_sdg_94_00": a melee weapon then fires that
                   weapon with each swing (like at_fkp_01_00 -> at_fkp_02_00). The partner must be in the suit's
                   loadout (hidden: 装備セットで表示しない 1). Unlike アクション saber_burst_bolt (the Blast Bolt), whose
                   partner is hard-coded by name (at_dkg_04_00 / at_dkg_05_00 in the exe).
  monthlyMs        [{code, levels, start, end}]: extra bonus suits (reward_param SPMS_LIST, the "monthly MS" whose
                   sorties earn bonus rewards and count for the "own monthly MS" mission); added to the live list,
                   whose last window ends 2027/1/10.
  quickEvents      Limited / Special / Situation Battles in a Quick slot for a whole day (see rotation.py).
  rotation         the normal Rated / Quick rotation: costs, team sizes, space Bracket, ground map weights, space
                   pool (rotation.rotation_config); missing = the defaults in rotation.py. "seed" = map seed.
  progression      paint unlock rank, hangar hours, engineers Lv5 only, engineer use goals % (apply_progression);
                   missing keys = stock.
  globalSkills     {"skills": [skill code | "#row"], "enhancement78": bool}: skills on every suit (apply_global_skills):
                   Hangar Enhancement stages 7-8 emptied + free (first two skills), then hidden slots 30-32.
  stickers         {"dec_NNN": {"name": ...}}: your sticker art in a slot (stickers.py; art in data/stickers)
  tableEdits       {file: {table: {row: {column: value}}}}: any cell of any param table (column = unique name or
                   "#index"), applied after everything else. The suit's per-direction melee data (weapon_param
                   INFIGHT), projectile tables, unit_param COMMON etc. (app.py Game Data tab writes these.)
  stepArt          step-up art, which lives per step in STBL_STEPUPn's banner column: {"TBL_STEPUP4":
                   {"camp_0007": "camp_0040"}} replaces that image everywhere in the step-up.
  lobbyShortcuts   [facility, ...] (uiscript.FACILITIES: sortie, supply, clanTerminal, clanCamp, hangar, simulator,
                   salon, rewards): a Facilities item in the lobby menu that opens them; here its header lines (outgame_param
                   HEADER rows for the menu screen), the menu itself goes through the launcher (newweapons.deliver).
Dates are JST, "YYYY/M/D HH:MM" (banners also take seconds).

    python events_build.py defaults <datadownload_response.json> <events.json>   (write the live values)
"""
import json
import os
import re
import struct
import sys
from datetime import datetime
from . import csvb  # noqa: E402
from .columns import PROJECTILE_TABLES  # noqa: E402

from .workspace import TOOLS as HERE  # the workspace's tools folder (events.json, data files)
EVENTS = os.path.join(HERE, "events.json")
BANNER_TABLES = ["TBL_NORMAL", "TBL_LIMITED", "TBL_STEPUP1", "TBL_STEPUP2", "TBL_STEPUP3", "TBL_STEPUP4",
                 "TBL_STEPUP5", "TBL_STEPUP6", "TBL_STEPUP7", "TBL_STEPUP8", "TBL_STEPUP9"]
BANNER_COLS = ["firstday", "lastday", "displaylastday", "banner", "price", "price10"]
# What the game shows each RNDMAP row as (tested in game 2026-12-04). The row, not the table in it, decides the type;
# only rows 0-10 are ever shown, and rows 11+ are ignored.
SLOT_TYPES = ["Supply Drop", "Limited", "Tutorial", "Boosted (step-up)", "Boosted (step-up)", "Boosted (step-up)",
              "Boosted (step-up)", "Boosted (step-up)", "Boosted (step-up)", "Boosted (step-up)", "Boosted (step-up)"]
BONUS_DAYS_DATED = ["CBC_RWDDP", "CBC_RWDEXP", "CBC_RWDCP", "CBC_RWDCNTN1", "CBC_RWDCNTN2"]

# The data patch's size limit. The game alone caps an HTTP reply at 4 MiB (exe 0x1411adfe9); the PMU launcher's stub DLL
# raises that to the launcher stub's patchcap_mb (default 64 MiB) and every player connects through the launcher
# (owner decision 2026-12-08), so the patch may grow up to that.
GAME_PATCH_CAP = 4 * 1024 * 1024
PATCH_CAP = 64 * 1024 * 1024
# The decoded CPK goes into a second buffer the login script allocates (exe 0x141001048, 4 MiB); the stub raises that
# one to the same cap since 2026-12-08, so the limit that binds is the download: base64 = 4/3 of the CPK.
CPK_CAP = PATCH_CAP * 3 // 4 - 4096


def parse_date(s):
    """The game's date strings: 2026/12/3 14:00, 2026/12/3  4:59, 2026/12/10 13:30:59."""
    s = re.sub(r"\s+", " ", s.strip())
    for f in ("%Y/%m/%d %H:%M:%S", "%Y/%m/%d %H:%M"):
        try:
            return datetime.strptime(s, f)
        except ValueError:
            pass
    raise ValueError(f"not a date: {s!r} (use YYYY/M/D HH:MM)")


# ---- CSVB cell access ----

def _parse(b):
    return csvb.parse_bytes(bytes(b))


_ROWS = {}


def _key(b):
    import hashlib
    return hashlib.blake2b(b, digest_size=16).digest()


def table_rows(b, table):
    """Rows of one table (cached by file content; each call gets its own row lists to change)."""
    k = (_key(b), table)
    if k not in _ROWS:
        b, ds, hdr = b, *_parse(b)[1:]
        d = {x["name"]: x for x in ds}[table]
        _ROWS[k] = csvb.rows(b, hdr, d)
    return [list(r) if isinstance(r, list) else r for r in _ROWS[k]]


def table_header(b, table):
    """Column names from the <TABLE>_ meta table when the file has one."""
    _, ds, hdr = _parse(b)
    by = {x["name"]: x for x in ds}
    m = by.get(table + "_")
    return csvb.meta_names(b, hdr, csvb.rows(b, hdr, m)) if m else None


def pooled(b, e1, e2, s):
    """offset (from e1) of the string s in the pool b[e1:e2], or -1"""
    b = bytes(b)
    k = b.find(b"\0" + s + b"\0", e1 - 1, e2)
    return k + 1 - e1 if k >= 0 else -1


def set_cells(b, table, row, values):
    """Overwrite cells {col: value} of one row. A string the pool already holds is reused (the game groups a
    model's rows by comparing the modelCode cells' string POINTERS: unit_emissive UNIQUE rows of one model that each
    had their own copy of the code stopped the group after the first row, so the model's other lights got no colour
    and drew white); a new string is appended to the pool (the end of the file). Pooled strings are never changed in
    place, so a cell never changes another row that shares its string."""
    _, ds, hdr = _parse(b)
    toff, e1, e2, e3, doff = hdr
    assert e2 == e3 == len(b), "string pool is not at the end of the file"
    d = {x["name"]: x for x in ds}[table]
    cur = csvb.rows(b, hdr, d, only=row)[0]
    values = {c: v for c, v in values.items()
              if not (cur[c] == v or (d["ctypes"][c] == 3 and abs(cur[c] - float(v)) < 1e-6))}
    if not values:
        return b
    offs, _ = csvb.layout(d)
    b = bytearray(b)
    pool = {}
    for c, v in values.items():
        t = d["ctypes"][c]
        at = d["dataoff"] + row * d["stride"] + offs[c]
        if t == 27:
            s = v.encode()
            if s and s not in pool:
                at_ = pooled(b, e1, e2, s)
                pool[s] = at_ if at_ >= 0 else len(b) - e1
                if at_ < 0:
                    b += s + b"\0"
            struct.pack_into("<Q", b, at, pool[s] if s else 0)
        elif t == 3:
            struct.pack_into("<f", b, at, float(v))
        else:
            struct.pack_into(csvb.FMT[t], b, at, int(v))
    while len(b) % 16:
        b.append(0)
    struct.pack_into("<2I", b, 20, len(b), len(b))  # e2, e3: end of the pool
    return bytes(b)


def set_numbers(b, table, edits):
    """Bulk set_cells for numbers only: edits {row: {col: value}}, written in one pass."""
    _, ds, hdr = _parse(b)
    d = {x["name"]: x for x in ds}[table]
    offs, _ = csvb.layout(d)
    b = bytearray(b)
    for row, values in edits.items():
        for c, v in values.items():
            t = d["ctypes"][c]
            at = d["dataoff"] + row * d["stride"] + offs[c]
            if t == 27:
                raise ValueError(f"{table} col {c} is a string column")
            if t == 3:
                struct.pack_into("<f", b, at, float(v))
            else:
                struct.pack_into(csvb.FMT[t], b, at, int(v))
    return bytes(b)


# ---- events ----

def defaults(get):
    """The live values (get(name) returns a param file from the original patch)."""
    sp, ef, rp, dp, gp = (get(n) for n in ("system_param.bin", "enhance_facility_param.bin", "reward_param.bin",
                                           "directive_param.bin", "gacha_param.bin"))
    sd = table_rows(sp, "SDC_PARAM")[0]
    bd = table_rows(sp, "BODAY_PERIOD")[0]
    lm = table_rows(dp, "LDTV_MNG_SET")[0]
    ev = {
        "startDash": {"on": sd[0], "days": sd[1], "dp": sd[2], "exp": sd[3], "cp": sd[4], "containers": sd[5],
                      "missions": sd[6]},
        "hangar": {"on": False, "end": table_rows(ef, "HNG_CAMP")[2][1]},
        "gboDays": {"start": bd[0], "end": bd[1], "dp": table_rows(sp, "CBC_RWDDP")[0][2],
                    "exp": table_rows(sp, "CBC_RWDEXP")[0][2], "cp": table_rows(sp, "CBC_RWDCP")[0][2]},
        "limitedMissions": {"set": lm[0], "start": lm[1], "end": lm[2]},
        "banners": {},
    }
    for t in BANNER_TABLES:
        hdr = table_header(gp, t)
        ev["banners"][t] = [{c: r[hdr.index(c)] for c in ["uid"] + BANNER_COLS}
                            for r in table_rows(gp, t) if r[0]]
    return ev


def add_tables(b, clones):
    """Add tables to a CSVB file: clones = [(new name, source table)], each a copy of the source's rows and column
    types; a source with a column-name table (NAME_) gets a copy of that too. The file is rebuilt in the game's own
    order: tables first, then their NAME_ tables in the same order (the client pairs them by position), data and
    column types in table order, 8-aligned data starting right after the descriptors, string pool unchanged.
    With no clones the original file comes back byte for byte."""
    _, ds, (toff, e1, e2, e3, doff) = _parse(b)
    by = {d["name"]: dict(d) for d in ds}  # untouched copies: where each table's rows and types are in b
    ds = [dict(d) for d in ds]
    new = []
    for name, src in clones:
        assert len(name) < 15 and name not in by, name
        new.append(dict(by[src], name=name, src=src))
        if src + "_" in by:
            new.append(dict(by[src + "_"], name=name + "_", src=src + "_"))
    for d in ds:
        d["src"] = d["name"]
    order = [d for d in ds if not d["name"].endswith("_")] + [d for d in new if not d["name"].endswith("_")]
    order += [d for d in ds if d["name"].endswith("_")] + [d for d in new if d["name"].endswith("_")]
    if not new:
        order = ds  # keep whatever order the file had
    out = bytearray(b[:doff]) + bytearray(40 * len(order))
    types = bytearray()
    for d in order:
        s_ = by[d["src"]]
        while len(out) % 8:
            out.append(0)
        d["dataoff"] = len(out)
        out += b[s_["dataoff"]:s_["dataoff"] + s_["rows"] * s_["stride"]]
        d["coloff"] = len(types)
        types += b[toff + s_["coloff"]:toff + s_["coloff"] + 4 * s_["ncol"]]
    while len(out) % 16:
        out.append(0)
    new_toff = len(out)
    out += types
    while len(out) % 16:
        out.append(0)
    new_e1 = len(out)
    out += b[e1:]
    struct.pack_into("<6I", out, 8, len(order), new_toff, new_e1, new_e1 + (e2 - e1), new_e1 + (e3 - e1), doff)
    for i, d in enumerate(order):
        o = doff + 40 * i
        out[o:o + 16] = d["name"].encode().ljust(16, b"\0")
        struct.pack_into("<6I", out, o + 16, d["typ"], d["rows"], d["stride"], d["ncol"], d["coloff"], d["dataoff"])
    return bytes(out)


def set_rows(b, table, n, template_row=0):
    """Grow (or cut) a table to n rows; new rows are copies of template_row."""
    _, ds, hdr = _parse(b)
    d = {x["name"]: x for x in ds}[table]
    rows = [b[d["dataoff"] + i * d["stride"]:d["dataoff"] + (i + 1) * d["stride"]] for i in range(d["rows"])]
    if len(rows) == n:
        return b
    rows = rows[:n] + [rows[template_row]] * (n - len(rows))
    from . import rotation as R
    return R.csvb_replace(b, {table: rows})


def add_header_rows(og, rows):
    """outgame_param HEADER (the header line a menu screen shows per cursor number: [title key, screen, cursor number,
    text key]): add the rows whose (screen, cursor number) is not there yet; new rows are copies of the screen's
    first row, then filled in."""
    have = table_rows(og, "HEADER")
    keys = {(r[1], r[2]) for r in have}
    new = [r for r in rows if (r[1], r[2]) not in keys]
    if not new:
        return og
    tpl = next((i for i, r in enumerate(have) if r[1] == new[0][1]), 0)
    n = len(have)
    og = set_rows(og, "HEADER", n + len(new), template_row=tpl)
    for k, r in enumerate(new):
        og = set_cells(og, "HEADER", n + k, dict(enumerate(r)))
    return og


def add_test_banners(gp, count, first_image=1, slots=None):
    """Stress test: count copies of the Supply Drop banner (TBL_NORMAL with the Normal pickup/step/special tables),
    each its own RNDMAP row (slots: these rows first, replacing what is there; then free rows; then new rows), live
    now, with uid 2612001.. and art camp_NNNN cycling from first_image."""
    names = [f"TBL_TEST{i:03d}" for i in range(1, count + 1)]
    gp = add_tables(gp, [(n, "TBL_NORMAL") for n in names])
    rnd = table_rows(gp, "RNDMAP")
    used = [i for i, r in enumerate(rnd) if r[0]]
    free = list(slots or []) + [i for i, r in enumerate(rnd) if not r[0] and i not in (slots or [])]
    need = max(0, count - len(free))
    if need:
        gp = set_rows(gp, "RNDMAP", len(rnd) + need, template_row=free[0] if free else used[-1])
        free += list(range(len(rnd), len(rnd) + need))
    hdr = table_header(gp, "TBL_NORMAL")
    normal = table_rows(gp, "TBL_NORMAL")[0]
    for k, (n, slot) in enumerate(zip(names, free)):
        gp = set_cells(gp, "RNDMAP", slot, {0: n, 1: "NTBL_PICKUP", 2: "NTBL_STEPUP", 3: "NTBL_SPECIAL"})
        img = f"camp_{(first_image - 1 + k) % 60 + 1:04d}"
        gp = set_cells(gp, n, 0, {0: 2612001 + k, hdr.index("firstday"): normal[hdr.index("firstday")],
                                  hdr.index("lastday"): normal[hdr.index("lastday")],
                                  hdr.index("displaylastday"): normal[hdr.index("displaylastday")],
                                  hdr.index("banner"): img})
    return gp


def step_table(t):
    """TBL_STEPUP4 -> STBL_STEPUP4 (None for banners without steps)."""
    return "S" + t if t.startswith("TBL_STEPUP") else None


def step_images(gp, t):
    """The distinct images a step-up's steps use, in order."""
    st = step_table(t)
    if not st:
        return []
    col = table_header(gp, st).index("banner")
    out = []
    for r in table_rows(gp, st):
        if r[col] and r[col] not in out:
            out.append(r[col])
    return out


def apply(cpk, ev, get_file, cpk_replace):
    """Write the events into the CPK's param files. get_file/cpk_replace come from rotation."""
    orig_wp, orig_equip = get_file(cpk, "weapon_param.bin"), get_file(cpk, "weapon_equip_param.bin")  # melee_guard
    sp = get_file(cpk, "system_param.bin")
    s = ev["startDash"]
    sp = set_cells(sp, "SDC_PARAM", 0, {0: s["on"], 1: s["days"], 2: s["dp"], 3: s["exp"], 4: s["cp"],
                                         5: s["containers"], 6: s["missions"]})
    g = ev["gboDays"]
    sp = set_cells(sp, "BODAY_PERIOD", 0, {0: g["start"], 1: g["end"]})
    sp = set_cells(sp, "CBC_PARAM", 0, {1: g["start"], 2: g["end"]})
    for t in BONUS_DAYS_DATED:
        sp = set_cells(sp, t, 0, {0: g["start"], 1: g["end"]})
    for t, k in (("CBC_RWDDP", "dp"), ("CBC_RWDEXP", "exp"), ("CBC_RWDCP", "cp")):
        sp = set_cells(sp, t, 0, {2: g[k]})
    if ev.get("giftOperators"):
        # system_param OPE_PRM: one row per announcer [unlock rule, value]. The reward box's announcer case
        # (exe 0x1409a50ab, reward type 23) unlocks a row only when its rule is 4 (token pack / DLC) or 6.
        lo, hi = ev["giftOperators"]
        for i, r in enumerate(table_rows(sp, "OPE_PRM")):
            if lo <= i <= hi and r[0] not in (4, 6):
                sp = set_cells(sp, "OPE_PRM", i, {0: 4, 1: 0})
    cpk = cpk_replace(cpk, "system_param.bin", sp)
    if ev.get("freeSoundPacks"):
        so = get_file(cpk, "sound_param.bin")
        locked = {128 | b for b in ev["freeSoundPacks"]}
        for i, r in enumerate(table_rows(so, "BGMSEL")):
            if r[4] in locked:
                so = set_cells(so, "BGMSEL", i, {4: 64})
        cpk = cpk_replace(cpk, "sound_param.bin", so)

    rp = get_file(cpk, "reward_param.bin")
    if table_rows(rp, "RWD_PERIOD")[1][:2] != [g["start"], g["end"]]:  # the Bonus Days row of the reward-rate periods
        rp = set_cells(rp, "RWD_PERIOD", 1, {0: g["start"], 1: g["end"]})
        cpk = cpk_replace(cpk, "reward_param.bin", rp)

    if ev["hangar"]["on"]:
        ef = get_file(cpk, "enhance_facility_param.bin")
        ef = set_cells(ef, "HNG_CAMP", 2, {1: ev["hangar"]["end"]})
        ef = set_cells(ef, "ENHBNS_CAMP", 1, {1: ev["hangar"]["end"]})
        cpk = cpk_replace(cpk, "enhance_facility_param.bin", ef)

    lm = ev["limitedMissions"]
    dp = get_file(cpk, "directive_param.bin")
    dp = set_cells(dp, "LDTV_MNG_SET", 0, {0: lm["set"], 1: lm["start"], 2: lm["end"]})
    cpk = cpk_replace(cpk, "directive_param.bin", dp)

    gp = get_file(cpk, "gacha_param.bin")
    for t, entries in ev["banners"].items():
        hdr = table_header(gp, t)
        used = [i for i, r in enumerate(table_rows(gp, t)) if r[0]]
        rows = table_rows(gp, t)
        for i, e in zip(used, entries):
            cells = {hdr.index(c): e[c] for c in BANNER_COLS}
            gp = set_cells(gp, t, i, cells)
    for t, swap in ev.get("stepArt", {}).items():
        st = step_table(t)
        col = table_header(gp, st).index("banner")
        for i, r in enumerate(table_rows(gp, st)):
            if r[col] in swap:
                gp = set_cells(gp, st, i, {col: swap[r[col]]})
    if ev.get("testBanners"):
        gp = add_test_banners(gp, ev["testBanners"], slots=ev.get("testBannerSlots"))
    cpk = cpk_replace(cpk, "gacha_param.bin", gp)
    if ev.get("newProjectiles"):
        cpk = apply_new_projectiles(cpk, ev["newProjectiles"], get_file, cpk_replace)
    if ev.get("newUnits"):  # first: new weapons may be stowed on them, Unit Changes edits them
        cpk = apply_new_units(cpk, ev["newUnits"], get_file, cpk_replace)
    if ev.get("newWeapons"):  # first: Unit Changes, Weapon Tuning and tableEdits may use the new codes
        cpk = apply_new_weapons(cpk, ev["newWeapons"], get_file, cpk_replace)
    if "pve" in ev:
        cpk = apply_pve(cpk, ev["pve"], get_file, cpk_replace)
    if ev.get("units"):
        cpk = apply_units(cpk, ev["units"], get_file, cpk_replace)
    if ev.get("dpShopAll"):
        cpk = apply_dp_shop(cpk, ev["dpShopAll"], get_file, cpk_replace)
    if ev.get("dpShop"):
        cpk = apply_dp_shop_items(cpk, ev["dpShop"], get_file, cpk_replace)
    if ev.get("clearRefusal"):
        ui = get_file(cpk, "uis_param.bin")
        codes = [r[0] for r in table_rows(get_file(cpk, "unit_param.bin"), "UNIQUE")]
        cpk = cpk_replace(cpk, "uis_param.bin", unrefuse_parts(unrefuse(ui, codes)))
    if ev.get("skillTuning"):
        cpk = apply_skill_tuning(cpk, ev["skillTuning"], get_file, cpk_replace)
    if ev.get("weaponTuning"):
        cpk = apply_weapon_tuning(cpk, ev["weaponTuning"], get_file, cpk_replace)
    if ev.get("weaponRows"):  # after weaponTuning: it may point a weapon at another melee number / projectile row
        cpk = apply_weapon_rows(cpk, ev["weaponRows"], get_file, cpk_replace)
    if ev.get("monthlyMs"):
        cpk = apply_monthly_ms(cpk, ev["monthlyMs"], get_file, cpk_replace)
    if ev.get("situations"):
        from . import situations
        cpk = situations.apply_situations(cpk, ev["situations"], get_file, cpk_replace)
    if ev.get("lobbyShortcuts"):
        from . import uiscript
        og = get_file(cpk, "outgame_param.bin")
        cpk = cpk_replace(cpk, "outgame_param.bin", add_header_rows(og, uiscript.header_rows(ev["lobbyShortcuts"])))
    if ev.get("progression"):
        cpk = apply_progression(cpk, ev["progression"], get_file, cpk_replace)
    if ev.get("globalSkills"):  # after newUnits / units / situations: their level rows get them too
        cpk = apply_global_skills(cpk, ev["globalSkills"], get_file, cpk_replace)
    if ev.get("stickers"):  # free sticker slots go on sale (stickers.py)
        from . import stickers
        cpk = stickers.apply_rows(cpk, ev, get_file, cpk_replace)
    if ev.get("animRows"):  # before tableEdits, which may tune the new rows
        cpk = apply_anim_rows(cpk, ev["animRows"], get_file, cpk_replace)
    edited = set()  # melee numbers whose rows tableEdits change (row indices are the table's before the sort)
    pre = table_rows(get_file(cpk, "weapon_param.bin"), "INFIGHT")
    for r in ((ev.get("tableEdits") or {}).get("weapon_param.bin") or {}).get("INFIGHT", {}):
        if 0 <= int(r) < len(pre):
            edited.add(pre[int(r)][0])
    if ev.get("tableEdits"):
        cpk = apply_table_edits(cpk, ev["tableEdits"], get_file, cpk_replace)
    cpk = unsell_special_levels(cpk, get_file, cpk_replace)
    # last: tableEdits address INFIGHT rows by their index before the sort; always (no change when already sorted),
    # so rows added any way (newUnits, tableEdits) are reachable
    wp = get_file(cpk, "weapon_param.bin")
    sw = sort_infight(wp)
    if sw is not wp:
        cpk = cpk_replace(cpk, "weapon_param.bin", sw)
    if ev.get("meleeGuard", True):  # "meleeGuard": false turns it off (only for a guard that is wrong)
        ucodes = [r[0] for r in table_rows(get_file(cpk, "unit_param.bin"), "UNIQUE")]
        bad = melee_guard(orig_wp, sw, orig_equip, get_file(cpk, "weapon_equip_param.bin"), ucodes,
                          unit_bank_hashes(cpk, get_file, ucodes), ev, edited)
        if bad:
            lines = [f"  {u} / {w} (melee {n}): {why}" for u, w, n, why in bad[:15]]
            raise ValueError(f"Melee guard: {len(bad)} stock suit melee swing(s) would change although nothing in the "
                             "setup asks for it (a row in the wrong place, or a shared row edited):\n" + "\n".join(lines) +
                             (f"\n  ... and {len(bad) - 15} more" if len(bad) > 15 else ""))
    return cpk


PROGRESSION_STOCK = {"paintFromRank": 3, "hangarHours": 70, "engineersLv5Only": False, "engineerGoalPercent": 100,
                     "quitPenalty": True, "hangarBoostMax": 9, "clothesEverywhere": False, "badgesEasy": False,
                     "quickGroups": True}
HANGAR_TABLES = ("HNG_ABI_01", "HNG_ABI_02", "HNG_ABI_03")
ENGINEER_GOAL_TABLES = tuple(f"EXP_DEVSUB{i:02d}" for i in range(1, 9))
BADGE_TABLES = tuple(f"BDG_{c:02d}_{cost}" for c in range(3) for cost in range(100, 751, 50))


def apply_progression(cpk, pr, get_file, cpk_replace):
    """progression (missing keys = stock, PROGRESSION_STOCK):
      paintFromRank        force_class_unlock_param UNIQUE: the rank (class 1-15, 3 = Lance Corporal) of the row whose
                           flag is 1. The game ORs 1<<flag for every row whose class is at or below the pilot's, so
                           flag 1 = the paint editor (the only rank-3 unlock; found 2026-12-12).
      hangarHours          enhance_facility_param HNG_ABI_01-03 column 0 (minutes; stock 4200 = 70 h). A Mechanic
                           Ticket takes off 5 h, so the hours / 5 tickets skip a whole enhancement.
      engineersLv5Only     EXP_SKLDEV_DAT (one row per engineer: EX Coins, DP, Lv1-Lv5 %, Great Success %, use-bonus
                           flag): every engineer draws Lv5 at 100%.
      engineerGoalPercent  EXP_DEVSUB01-08, each engineer's use-count bonuses as (uses, coin %), (uses, DP %),
                           (uses, Great Success): the uses (columns 0, 2, 4) scaled, rounded up; bonuses kept.
      hangarBoostMax       the most boost steps (each one more round of tickets) one enhancement can take; stock 9.
                           Not in the data: the launcher delivers the hangar screens' limits and pmu/hangar_boost.txt
                           for the stub DLL (newweapons.deliver, uiscript.hangar_screen).
      quickGroups          off: no group sortie in Quick Match, like Rated. Not in the data: the launcher delivers the
                           Sortie Counter's mode list script with its "with friends" (private room / Group Matchmake)
                           check always false (uiscript.no_quick_groups, window0109.lua).
      clothesEverywhere    every avatar outfit and accessory usable in ground and space battles: avatar_body_param2
                           BODYPRM flag and avatar_accessories_param UNIQUE flag get bits 1 (ground battle: combat
                           suits) and 2 (space battle: normal suits); T-shirts and event accessories have neither.
                           Rows with flag 0 (NPC bodies, dummies) are left alone. Bits read from the item lists
                           2026-12-12, untested in game.
      badgesEasy           Badge Challenge (favorite suits): buddy_badge_param BDG_<category>_<cost> (3 suit categories x
                           costs 100-750 = 42 tables, read by exe 0x1409c48c0), 7 rows = the 7 badges (Wins, Total
                           Score, Damage Dealt, Assist Score, Rival / Basic / Ace Wins), columns [value a match must
                           reach, bronze, silver, gold = matches of the 15 saved that must reach it]. Easy: value 0
                           and 1/1/1, so one saved match earns a badge outright (a win for the win badges, any match
                           for the score ones). Unlocking favorites (the suit's 4th enhancement stage) is unchanged.
      quitPenalty          system_param BR_ENABLE (Battle Retire): off = 0. Every penalty getter of the client's retire
                           state (game state +0x5e38) checks it first (exe 0x140a00410): points read 0, the level reads
                           1 (GOOD), no points are added before a battle (0x1409570f0), no sortie ban (0x140958080), no
                           reward cut. Found 2026-12-12; the server also clears the save's points on login."""
    import math
    pr = {**PROGRESSION_STOCK, **pr}
    fc = get_file(cpk, "force_class_unlock_param.bin")
    for i, r in enumerate(table_rows(fc, "UNIQUE")):
        if r[1] == 1 and r[0] != int(pr["paintFromRank"]):
            fc = set_cells(fc, "UNIQUE", i, {0: int(pr["paintFromRank"])})
    cpk = cpk_replace(cpk, "force_class_unlock_param.bin", fc)
    ef = get_file(cpk, "enhance_facility_param.bin")
    minutes = int(round(float(pr["hangarHours"]) * 60))
    for t in HANGAR_TABLES:
        for i, r in enumerate(table_rows(ef, t)):
            if r[0] != minutes:
                ef = set_cells(ef, t, i, {0: minutes})
    if pr["engineersLv5Only"]:
        for i, _ in enumerate(table_rows(ef, "EXP_SKLDEV_DAT")):
            ef = set_cells(ef, "EXP_SKLDEV_DAT", i, {2: 0, 3: 0, 4: 0, 5: 0, 6: 100})
    pct = int(pr["engineerGoalPercent"])
    if pct != 100:
        for t in ENGINEER_GOAL_TABLES:
            for i, r in enumerate(table_rows(ef, t)):
                cells = {c: max(1, math.ceil(r[c] * pct / 100)) for c in (0, 2, 4) if r[c]}
                if cells:
                    ef = set_cells(ef, t, i, cells)
    cpk = cpk_replace(cpk, "enhance_facility_param.bin", ef)
    if pr["clothesEverywhere"]:
        for fname, table, col in (("avatar_body_param2.bin", "BODYPRM", "flag"), ("avatar_accessories_param.bin", "UNIQUE", "flag")):
            b = get_file(cpk, fname)
            fi = table_header(b, table).index(col)
            for i, r in enumerate(table_rows(b, table)):
                if r[fi] and (r[fi] | 6) != r[fi]:
                    b = set_cells(b, table, i, {fi: r[fi] | 6})
            cpk = cpk_replace(cpk, fname, b)
    if pr["badgesEasy"]:
        bb = get_file(cpk, "buddy_badge_param.bin")
        for t in BADGE_TABLES:
            for i, r in enumerate(table_rows(bb, t)):
                if list(r[:4]) != [0, 1, 1, 1]:
                    bb = set_cells(bb, t, i, {0: 0, 1: 1, 2: 1, 3: 1})
        cpk = cpk_replace(cpk, "buddy_badge_param.bin", bb)
    sp = get_file(cpk, "system_param.bin")
    want = 1 if pr["quitPenalty"] else 0
    if table_rows(sp, "BR_ENABLE")[0][0] != want:
        cpk = cpk_replace(cpk, "system_param.bin", set_cells(sp, "BR_ENABLE", 0, {0: want}))
    return cpk


SHOP_COLS = ("フラグ", "購入DP値", "購入リサイクルポイント値", "DP交換可能階級", "DP交換可能階級レベル")


def unsell_special_levels(cpk, get_file, cpk_replace):
    """unit_param / weapon_param LEVEL rows at level 50+ (situation-only stats, e.g. a situation's weaponLevel 99)
    are never sold: on live all 1,259 such unit rows have フラグ 0 and no prices. A row copied from a normal level
    (situations do) carries that level's shop flag and prices, and the Recycle Ticket shop then offers e.g. a Lv99
    weapon: the client crashed opening the shop when its lineup drew one (2026-12-10)."""
    for name in ("unit_param.bin", "weapon_param.bin"):
        b = get_file(cpk, name)
        h = table_header(b, "LEVEL")
        cols = [h.index(c) for c in SHOP_COLS]
        edits = {i: {c: 0 for c in cols} for i, r in enumerate(table_rows(b, "LEVEL"))
                 if r[1] >= 50 and any(r[c] for c in cols)}
        if edits:
            cpk = cpk_replace(cpk, name, set_numbers(b, "LEVEL", edits))
    return cpk


GLOBAL_HIDDEN_SLOTS = ("29", "30", "31")  # unit_param LEVEL skill columns = slots 30-32 (hidden, always on)
GLOBAL_ENH_SLOTS = ("22", "23")           # slots 23-24 = Hangar Enhancement stages 7-8


def global_skill_ids(sk, entries):
    """globalSkills entries (skill code or '#<skill_param row>') -> skill_param row numbers; unknown ones dropped."""
    codes = {r[0]: i for i, r in enumerate(table_rows(sk, "UNIQUE")) if isinstance(r[0], str) and r[0] not in ("-", "")}
    out = []
    for e in entries:
        e = str(e).strip()
        if e.startswith("#") and e[1:].isdigit():
            out.append(int(e[1:]))
        elif e in codes:
            out.append(codes[e])
    return [i for i in out if i > 0]


def apply_global_skills(cpk, gs, get_file, cpk_replace):
    """globalSkills {"skills": [skill code | "#row", ...], "enhancement78": bool}: skills every suit carries, on every
    unit_param LEVEL row (every suit, every level, new suits included).
    enhancement78 on: Hangar Enhancement stages 7 and 8 (slots 23-24) are emptied on every suit and cost 0 points;
    the first two skills go there. Stages 7-8 are never reached in the stock game (最大強化P = the stage-6 cost), so
    their stock skills were dormant. The game checks each enhancement slot on its own (exe 0x140a0a1d0: slot 16+k
    active when it holds a skill and reqEnhancePointSkill<16+k> <= the suit's points; Forced Deploy on 5-star suits is
    stage 1 at 0 points), so cost 0 = always on and stages 1-6 are untouched.
    The rest (up to 3) go to the hidden slots 30-32 (always on, not shown): the first free one per row; a row whose
    hidden slots are all taken (only situation-only levels 80+ use them) keeps its own skills and skips the rest."""
    up = get_file(cpk, "unit_param.bin")
    ids = global_skill_ids(get_file(cpk, "skill_param.bin"), gs.get("skills") or [])
    enh = bool(gs.get("enhancement78"))
    if not ids and not enh:
        return cpk
    h = table_header(up, "LEVEL")
    pts = [i for i, c in enumerate(h) if c == "必要強化P"]  # 8 stage costs
    ecols = [h.index(c) for c in GLOBAL_ENH_SLOTS]
    hcols = [h.index(c) for c in GLOBAL_HIDDEN_SLOTS]
    allcols = [h.index(c) for c in h[:h.index("近距離")] if c.isdigit()]
    in_enh, hidden = (ids[:2], ids[2:5]) if enh else ([], ids[:3])
    edits = {}
    for n, r in enumerate(table_rows(up, "LEVEL")):
        e = {}
        if enh:
            for k, c in enumerate(ecols):
                e[c] = in_enh[k] if k < len(in_enh) else 0
            e[pts[6]] = 0
            e[pts[7]] = 0
        have = {r[c] for c in allcols} | set(in_enh)
        free = [c for c in hcols if not r[c]]
        for i in hidden:
            if i in have or not free:
                continue
            e[free.pop(0)] = i
        e = {c: v for c, v in e.items() if r[c] != v}
        if e:
            edits[n] = e
    if edits:
        cpk = cpk_replace(cpk, "unit_param.bin", set_numbers(up, "LEVEL", edits))
    return cpk


def sort_infight(b):
    """weapon_param INFIGHT rows in 格闘番号 order (stable). The game's melee-motion lookup (exe 0x140a0f780) walks
    the table from the top and stops at the first row with a higher number, so a row appended at the end (a new
    suit's) is never reached: the swing silently uses another suit's row for that number (the last one before
    the stop; for 13 the generic unit-0 row). The game's own table is sorted.
    Within a number the generic default row (unit 0, tag fnv1("0")) goes last, as in every group of the game's table:
    a suit without a row of its own gets the last row the walk passed, so a suit row placed after the default (a new
    suit's) became every other suit's swing (2026-12-17: the base beam saber took the Gouf Early Type's / Scopedog's
    downswing hitbox and hit a second time; 15 rows in 8 numbers were out of place)."""
    from . import rotation as R
    _, ds, hdr = _parse(b)
    d = {x["name"]: x for x in ds}["INFIGHT"]
    rows = csvb.rows(b, hdr, d)
    raw = [b[d["dataoff"] + i * d["stride"]:d["dataoff"] + (i + 1) * d["stride"]] for i in range(d["rows"])]
    h0 = fnv1("0")
    order = sorted(range(len(raw)), key=lambda i: (rows[i][0], rows[i][1] == 0 and rows[i][2] == h0))
    if order == list(range(len(raw))):
        return b
    return R.csvb_replace(b, {"INFIGHT": [raw[i] for i in order]})


NEW_WEAPON_CODE = re.compile(r"[a-z]{2}_[a-z0-9]{3}_\d{2}_\d{2}")


def fnv1(text):
    """FNV-1 32-bit, the game's table hash (weapon_view_param keys weapons and suits by it)."""
    h = 0x811C9DC5
    for b in text.encode():
        h = ((h * 0x01000193) & 0xFFFFFFFF) ^ b
    return h


def projectile_model(k):
    """Model folder of new projectile look k: game files bullet/<name>/<name>_Mdl.bin ... (newweapons delivers them)."""
    return f"b_pmu_{k:02d}"


def apply_new_projectiles(cpk, new, get_file, cpk_replace):
    """newProjectiles [{from, model, cells}]: new projectile looks (bullet_view_param UNIQUE rows, which weapon_param 弾番号
    indexes), appended after the game's, each a copy of row `from` (trail, hit effects, spin, scale). model: a weapon
    model name (weapon/ms/<model>/...), copied as this look's own model folder projectile_model(k); blank = keep the
    base look's model. cells: {column name or "#index": value} on top (trail effect 追従SFX, spin 回転X/Y/Z, scale).
    Look k is row (game's row count) + k."""
    bv = get_file(cpk, "bullet_view_param.bin")
    n0 = len(table_rows(bv, "UNIQUE"))
    for k, p in enumerate(new):
        src = int(p["from"])
        if not 0 <= src < n0 + k:
            raise ValueError(f"New projectile look {k}: no look {src} to copy")
        bv = set_rows(bv, "UNIQUE", n0 + k + 1, template_row=src)
        h = table_header(bv, "UNIQUE")
        cells = {table_col(h, c, len(h), f"new projectile look {k}"): v for c, v in p.get("cells", {}).items()}
        cells[0] = f"b_pmu_{k:02d}_00"
        if p.get("model"):
            cells[1] = projectile_model(k)
        bv = set_cells(bv, "UNIQUE", n0 + k, cells)
    return cpk_replace(cpk, "bullet_view_param.bin", bv)


def own_weapon_rows(wp, wi):
    """Weapon row wi (weapon_param UNIQUE) gets table rows of its own (newWeapons own_rows): a melee weapon (弾タイプ
    11) a new melee number = the highest in INFIGHT + 1, with a copy of every INFIGHT row of its old number (default
    rows and suits' own rows: each suit swings as before); a projectile weapon a copy of its projectile table row,
    appended. Other kinds have no table row. -> weapon_param bytes"""
    uh = table_header(wp, "UNIQUE")
    bc, pc = uh.index("弾タイプ"), uh.index("個別パラメータID")
    r = table_rows(wp, "UNIQUE")[wi]
    bt, pid = r[bc], r[pc]
    if bt == 11:
        inf = table_rows(wp, "INFIGHT")
        src = [i for i, x in enumerate(inf) if x[0] == pid]
        if not src:
            return wp
        to = max(x[0] for x in inf) + 1
        for k, i in enumerate(src):
            wp = set_rows(wp, "INFIGHT", len(inf) + k + 1, template_row=i)
        wp = set_numbers(wp, "INFIGHT", {len(inf) + k: {0: to} for k in range(len(src))})
        return set_numbers(wp, "UNIQUE", {wi: {pc: to}})
    t = PROJECTILE_TABLES.get(bt)
    if t:
        pr = table_rows(wp, t)
        if 0 <= pid < len(pr):
            wp = set_rows(wp, t, len(pr) + 1, template_row=pid)
            return set_numbers(wp, "UNIQUE", {wi: {pc: len(pr)}})
    return wp


def unit_bank_hashes(cpk, get_file, codes):
    """{unit row: fnv1(its motion bank)} from unit_view_param ユニットアニメ (INFIGHT ユニットアニメ holds that hash)."""
    vb = get_file(cpk, "unit_view_param.bin")
    vh = table_header(vb, "UNIQUE")
    ac = vh.index("ユニットアニメ")
    by = {r[0]: r[ac] for r in table_rows(vb, "UNIQUE")}
    return {i: fnv1(by[fnv1(c)]) for i, c in enumerate(codes) if isinstance(by.get(fnv1(c)), str)}


def infight_order(rows):
    """INFIGHT row indices in the order the build leaves them (sort_infight): by melee number, each number's
    generic default row (unit 0, tag fnv1("0")) last, otherwise as they are."""
    h0 = fnv1("0")
    return sorted(range(len(rows)), key=lambda i: (rows[i][0], rows[i][1] == 0 and rows[i][2] == h0))


def infight_row(rows, no, unit_row=0, bank_hash=None, as_is=False):
    """The INFIGHT row (index) the game uses for melee number no on suit unit_row, as the exe's lookup 0x140a0f780
    does it (decompiled 2026-12-17) on the table as the build leaves it (infight_order): walk the rows of that number
    from the top, stop at the first one for this suit (ユニットコード) or for its motion bank (ユニットアニメ =
    fnv1(bank)); none -> the LAST row of the number, whatever suit it is for. None if the number has no rows.
    as_is: walk the rows in their actual order (a finished table, as the game reads it; melee_guard)."""
    hit = None
    for i in (range(len(rows)) if as_is else infight_order(rows)):
        r = rows[i]
        if r[0] > no:
            break
        if r[0] == no:
            hit = i
            if (unit_row and r[1] == unit_row) or (bank_hash is not None and r[2] == bank_hash):
                return i
    return hit


def generic_default_row(rows, no):
    """The number's generic default row (unit 0, tag fnv1("0")): what suits without a row of their own get. None if
    it has none (then they get the number's last row)."""
    h0 = fnv1("0")
    return next((i for i, r in enumerate(rows) if r[0] == no and r[1] == 0 and r[2] == h0), None)


def melee_guard(orig_wp, wp, orig_equip, equip, ucodes, banks, ev, edited_numbers=()):
    """Every stock suit's melee swings must come out of the build as in the game's own data, unless the setup asks
    for a change: [(suit code, weapon code, melee number, what differs)] for the ones that do not (2026-12-17: new
    suits' rows placed after a number's default row gave 37 stock suits another suit's beam saber, heat hawk and
    naginata swings; nothing asked for that). Per suit and melee weapon (stock loadout and the new one) the row the
    game picks (infight_row) in the original and the built table are compared, everything but the row's own
    number / suit / bank tag. Allowed: a weapon whose melee number changed (Weapon Tuning, own rows), weaponRows
    melee for that suit or "default", tableEdits on rows of that number (edited_numbers)."""
    def melee(b):
        h = table_header(b, "UNIQUE")
        bc, pc = h.index("弾タイプ"), h.index("個別パラメータID")
        return {r[0]: r[pc] for r in table_rows(b, "UNIQUE") if isinstance(r[0], str) and r[bc] == 11}
    om, nm = melee(orig_wp), melee(wp)
    orows, nrows = table_rows(orig_wp, "INFIGHT"), table_rows(wp, "INFIGHT")
    allow_all, allow = set(edited_numbers), set()
    for code, spec in (ev.get("weaponRows") or {}).items():
        no = nm.get(code)
        for who in (spec.get("melee") or {}):
            if who == "default":
                allow_all.add(no)
            else:
                allow.add((who, no))
    wcodes = [r[0] for r in table_rows(wp, "UNIQUE")]
    ocodes = [r[0] for r in table_rows(orig_wp, "UNIQUE")]

    def loadout(eq, codes):
        out = {}
        for r in table_rows(eq, "UNIQUE"):
            out.setdefault(r[0], set()).update(codes[r[k]] for k in range(1, len(r), 3)
                                               if isinstance(r[k], int) and 0 < r[k] < len(codes))
        return out
    olo, nlo = loadout(orig_equip, ocodes), loadout(equip, wcodes)
    cols = table_header(wp, "INFIGHT")
    bad, seen = [], set()
    for ui in sorted(olo):
        if not 0 < ui < len(ucodes):
            continue
        for w in sorted((olo.get(ui, set()) | nlo.get(ui, set())) & set(om)):
            no = om[w]
            if nm.get(w) != no or no in allow_all or (ucodes[ui], no) in allow or (ui, no) in seen:
                continue
            seen.add((ui, no))
            a = infight_row(orows, no, ui, banks.get(ui), as_is=True)
            b = infight_row(nrows, no, ui, banks.get(ui), as_is=True)  # the order the game will read
            if a is None or b is None:
                if (a is None) != (b is None):
                    bad.append((ucodes[ui], w, no, "no melee row" if b is None else "a row it never had"))
                continue
            diff = [f"{cols[k]} {orows[a][k]} -> {nrows[b][k]}" for k in range(3, len(cols))
                    if orows[a][k] != nrows[b][k]]
            if diff:
                who = "its own row" if nrows[b][1] == ui else ("the default row" if nrows[b][1] == 0
                                                               else f"suit {nrows[b][1]}'s row")
                bad.append((ucodes[ui], w, no, f"now uses {who}: " + ", ".join(diff[:4]) +
                            (f" (+{len(diff) - 4} more)" if len(diff) > 4 else "")))
    return bad


PREVIEW_SECTIONS = ("newProjectiles", "newUnits", "newWeapons", "units", "weaponTuning")


def preview_weapon_tables(cpk, ev):
    """weapon_param as the build makes it before weaponRows (newUnits, newWeapons, Unit Changes, Weapon Tuning on the
    original patch), for editors that show the rows new suits and weapons get. About 10 s. -> dict"""
    from . import rotation as R
    steps = (("newProjectiles", apply_new_projectiles), ("newUnits", apply_new_units),
             ("newWeapons", apply_new_weapons), ("units", apply_units), ("weaponTuning", apply_weapon_tuning))
    for k, f in steps:
        if ev.get(k):
            cpk = f(cpk, ev[k], R.get_file, R.cpk_replace)
    wp = R.get_file(cpk, "weapon_param.bin")
    uh = table_header(wp, "UNIQUE")
    units = [r[0] for r in table_rows(R.get_file(cpk, "unit_param.bin"), "UNIQUE")]
    tables = {t: table_rows(wp, t) for t in set(PROJECTILE_TABLES.values()) | {"INFIGHT"}}
    return {"rows": table_rows(wp, "UNIQUE"), "bc": uh.index("弾タイプ"), "pc": uh.index("個別パラメータID"),
            "tables": tables, "headers": {t: [str(x) for x in table_header(wp, t)] for t in tables},
            "units": units, "banks": unit_bank_hashes(cpk, R.get_file, units)}


def apply_weapon_rows(cpk, spec, get_file, cpk_replace):
    """weaponRows {weapon code: {"projectile": {column: value}, "melee": {suit code | "default": {column: value}}}}:
    a weapon's table rows edited by weapon and suit instead of by row index (tableEdits), so they also reach the
    rows new suits and new weapons get at build time. Columns: a unique column name or "#index".
      projectile  the weapon's row of its projectile table (弾タイプ picks the table, 個別パラメータID the row). Shared
                  with every weapon pointing at the same row: new weapons have their own (newWeapons own_rows).
      melee       the swings (weapon_param INFIGHT) with the weapon's melee number on one suit. A suit without a row
                  of its own for that number first gets one, a copy of the row it used (the default for its motion
                  bank), so the change stays on that suit; the row is still shared by that suit's other weapons with
                  the same number (new weapons have their own number). "default" = the default row itself, used by
                  every suit without its own row. {"from": "<suit code>"} in a suit's cells: its new row is a copy of
                  that suit's row instead (a melee number with only per-suit rows and no default, e.g. the Heavygun
                  family's shield bash 308, has no row another suit could use; 2026-12-17).
    Applied after newUnits, newWeapons and weaponTuning (which may change a weapon's melee number), before
    tableEdits."""
    wp = get_file(cpk, "weapon_param.bin")
    uh = table_header(wp, "UNIQUE")
    bc, pc = uh.index("弾タイプ"), uh.index("個別パラメータID")
    wrows = table_rows(wp, "UNIQUE")
    wcodes = [r[0] for r in wrows]
    ucodes = [r[0] for r in table_rows(get_file(cpk, "unit_param.bin"), "UNIQUE")]
    banks = None
    _, ds, _ = _parse(wp)
    ctypes = {x["name"]: x["ctypes"] for x in ds}

    def cells_for(table, cells, where):
        h = table_header(wp, table)
        out = {}
        for k, v in cells.items():
            c = table_col(h, k, len(ctypes[table]), where)
            if (ctypes[table][c] == 27) != isinstance(v, str):
                raise ValueError(f"{where} {k}: {'text' if ctypes[table][c] == 27 else 'a number'} expected, got {v!r}")
            out[c] = v
        return out

    for code, s in spec.items():
        if code not in wcodes:
            raise ValueError(f"weaponRows: no weapon {code!r}")
        r = wrows[wcodes.index(code)]
        bt, pid = r[bc], r[pc]
        if s.get("projectile"):
            t = PROJECTILE_TABLES.get(bt)
            if not t or not 0 <= pid < len(table_rows(wp, t)):
                raise ValueError(f"weaponRows {code}: it has no projectile row (弾タイプ {bt})")
            wp = set_cells(wp, t, pid, cells_for(t, s["projectile"], f"weaponRows {code} projectile"))
        for who, cells in (s.get("melee") or {}).items():
            if bt != 11:
                raise ValueError(f"weaponRows {code}: not a melee weapon (弾タイプ {bt})")
            rows = table_rows(wp, "INFIGHT")
            if who == "default":
                at = generic_default_row(rows, pid)
                if at is None:
                    raise ValueError(f"weaponRows {code}: melee number {pid} has no default row")
            else:
                if who not in ucodes:
                    raise ValueError(f"weaponRows {code}: no suit {who!r}")
                ui = ucodes.index(who)
                src = (cells or {}).get("from")
                own = next((i for i, x in enumerate(rows) if x[0] == pid and x[1] == ui), None)
                if src and own is None:
                    if src not in ucodes:
                        raise ValueError(f"weaponRows {code} melee {who}: from {src!r} is not a suit")
                    at = next((i for i, x in enumerate(rows) if x[0] == pid and x[1] == ucodes.index(src)), None)
                    if at is None:
                        raise ValueError(f"weaponRows {code} melee {who}: {src} has no row of melee number {pid}")
                else:
                    if banks is None:
                        banks = unit_bank_hashes(cpk, get_file, ucodes)
                    at = infight_row(rows, pid, ui, banks.get(ui))
                if at is None:
                    raise ValueError(f"weaponRows {code}: melee number {pid} has no row {who} could use")
                if rows[at][1] != ui:  # its own row, a copy of the one it used
                    wp = set_rows(wp, "INFIGHT", len(rows) + 1, template_row=at)
                    wp = set_numbers(wp, "INFIGHT", {len(rows): {1: ui, 2: fnv1("0")}})
                    at = len(rows)
            cells = dict(cells or {})
            cells.pop("from", None)
            hits = cells.pop("hits", None)
            if cells:
                wp = set_cells(wp, "INFIGHT", at, cells_for("INFIGHT", cells, f"weaponRows {code} melee {who}"))
            for d, edit in (hits or {}).items():
                wp = own_hit_rows(wp, at, d, cells_for, f"weaponRows {code} melee {who} hits {d}", edit)
    return cpk_replace(cpk, "weapon_param.bin", wp)


HIT_DIRECTIONS = ("front", "back", "left", "right")
HIT_TABLES = {0: "SLASH", 1: "STRIKE"}


def own_hit_rows(wp, at, direction, cells_for, where, edit):
    """weaponRows melee "hits" {direction: {column: value}}: the hit volume of one swing (INFIGHT row `at`; block
    front / back / left / right = the 4 swing directions) gets rows of its own: its SLASH (タイプ 0: an arc) or
    STRIKE (タイプ 1: a thrust) row and the rows it chains to (次の軌跡) are copied to new last rows, every copy
    edited, and the INFIGHT block pointed at the first copy. The originals are shared by many suits' swings.
    SLASH: 当たり半径 hit radius, 半径 arc radius, 高さ height, 前後/左右オフセット, 傾き tilt, 開始角度/区間角度
    start / sweep angle. STRIKE: 当たり半径, 射程 reach, 当たりの最大長さ, X / Y / Z start (Y = height), ヨー, ピッチ.
    A value may be [operator, number]: ["min", 7] caps it, ["max", 5] raises it to at least that, ["add", 2]; or a
    list of those, applied in order: [["min", 7], ["add", 3]] caps at 7, then lifts by 3."""
    if direction not in HIT_DIRECTIONS:
        raise ValueError(f"{where}: the direction is one of {', '.join(HIT_DIRECTIONS)}")
    d = HIT_DIRECTIONS.index(direction)
    tcol, rcol = 21 + 5 * d, 22 + 5 * d
    row = table_rows(wp, "INFIGHT")[at]
    table = HIT_TABLES.get(row[tcol])
    if table is None:
        raise ValueError(f"{where}: swing type {row[tcol]} has no hit volume table")
    h = [str(x) for x in table_header(wp, table)]
    ncol = h.index("次の軌跡")
    rows = table_rows(wp, table)
    chain, r = [], row[rcol]
    while 0 < r < len(rows) and r not in chain:  # 次の軌跡 0 ends a chain
        chain.append(r)
        r = rows[r][ncol]
    if not chain:
        raise ValueError(f"{where}: no {table} row {row[rcol]}")
    ops = {k: v for k, v in edit.items() if isinstance(v, list)}
    plain = cells_for(table, {k: v for k, v in edit.items() if k not in ops}, where)
    opcols = {k: (table_col(h, k, len(h), where), v) for k, v in ops.items()}
    base = len(rows)
    wp = set_rows(wp, table, base + len(chain), template_row=chain[0])
    for i, src in enumerate(chain):
        vals = dict(enumerate(rows[src]))
        vals[ncol] = base + i + 1 if i + 1 < len(chain) else 0
        vals.update(plain)
        for k, (c, v) in opcols.items():
            for op, n in (v if v and isinstance(v[0], list) else [v]):
                if op not in ("min", "max", "add"):
                    raise ValueError(f"{where} {k}: the operator is min, max or add")
                vals[c] = min(vals[c], n) if op == "min" else max(vals[c], n) if op == "max" else vals[c] + n
        wp = set_numbers(wp, table, {base + i: vals})
    return set_numbers(wp, "INFIGHT", {at: {rcol: base}})


def apply_new_weapons(cpk, new, get_file, cpk_replace):
    """newWeapons [{code, from, name, suits, model_from, model_count}]: a new weapon that starts as a copy of `from`.
      model_from            optional weapon code: take its held model(s), their bones and stow positions instead
                            (the copied stow positions are made for the donor's own suit, so they float on others)
      model_count           optional: keep only the first N held models (the Pixy's daggers are 2: right, left)
      model_slots           optional [indices]: keep only these held models, e.g. [1] = the donor's left-hand one
                            (a left-handed throw like the Pixy's own Hand Grenade, アニメカテゴリ 6, holds it in
                            LeftWeapon). weapon_view_param has no rotation for held models: a backhand grip comes
                            from the motion (the Efreet kunai draw clips spin it), not from data.
      no_stow               true: no stow positions at all, so the model shows only while the weapon is in use
                            (like the Pixy's grenade)
      stow                  optional {joint, pos [x, y, z], rot [x, y, z], scale}: its own stow position (a new
                            weapon_view_param MOUNTPOS row: offset from the joint, degrees, size while stowed; the
                            game's own run 0.7-1.0) used by all its MOUNT rows instead of the donor's. Bind poses are
                            identity, so pos = where the grip sits minus the joint's model-space position (the Zaku
                            MG's row 49 lands behind its waist that way). Weapon space: grip at the origin, barrel
                            +z, y up; rot y 90 lays the barrel across the back (direction of + not verified).
      icon_from             optional weapon code whose icons the launcher copies instead of the donor's (hidden
                            weapons like at_dkg_04_00 have none, and a reward box entry without icons crashed)
      model_plain           true: the held model is a renamed copy (plain_model(code), e.g. wa_pxy_90) without the
                            model's <model>_fcmd.fcmd, so its effect commands do not run: the Pixy's beam dagger
                            model lights its blade (GrpBD_R5 via WP_SABER_START), which stayed in the hand after the
                            throw. newweapons delivers the copy (Mdl, FWMdl, Vtx, Tex, collision).
                            But then the held one has no blade either; the game's own thrown beam dagger
                            (at_dbr_05_00) instead keeps the real model, has アクション saber (fnv1 2463565204: the
                            game runs WP_SABER_START/STOP) and flies as an effect only (bullet look: no 弾モデル,
                            追従SFX Blt_BD_dbr). Flint's at_flt_02_00 hides his melee daggers via code (triblade_flt).
                            bullet_view_param 回転X/Y/Z are spin speeds only (no fixed tilt column): Y = flat spin
                            (Butterfly Edge 900), X = end over end.
      weapon_param UNIQUE   a new last row (copy of the donor, code replaced); the donor's LEVEL rows copied to it
      own_rows              default true: the copy gets rows of its own, so tuning it never changes the donor or any
                            other weapon: a melee weapon a new melee number (every INFIGHT row of the donor's number
                            copied under it: the default rows and each suit's own swings), a projectile weapon its own
                            row of its projectile table (own_weapon_rows). false = share the donor's rows.
      view                  optional {weapon_view_param UNIQUE column (name or "#index"): value} on the new row,
                            e.g. {"マズルSfx": "Mzl_MGV", "マズルSfx（スナイプ）": "Mzl_MGV_scp"} (the Scopedog's own
                            gun sound: a newEffects copy playing a newSounds cue)
      weapon_view_param     the donor's model row (UNIQUE, keyed by fnv1(code)) and stow rows (MOUNT, keyed by
                            fnv1(suit), fnv1(weapon)); `suits` also get a MOUNT row copied from the donor's first one
                            when they have none, so the weapon has a stow position on them
    Rows are appended, so no existing weapon moves (saves and loadouts keep their ids). The name, icons (ui/icon/WIN,
    WL, WM/<prefix>_<code>.gbo) and other text live in game files, not in the patch: newweapons.py delivers those
    through the launcher. Put the weapon on a suit with Unit Changes (units[].equip)."""
    wp = get_file(cpk, "weapon_param.bin")
    vp = get_file(cpk, "weapon_view_param.bin")
    codes = [r[0] for r in table_rows(wp, "UNIQUE")]
    for w in new:
        code, src = w["code"], w["from"]
        if not NEW_WEAPON_CODE.fullmatch(code):
            raise ValueError(f"New weapon {code!r}: a code looks like wa_pxy_90_00")
        if code in codes:
            raise ValueError(f"New weapon {code}: that code is already a weapon")
        if src not in codes:
            raise ValueError(f"New weapon {code}: no weapon {src!r} to copy")
        si, ni = codes.index(src), len(codes)
        wp = set_rows(wp, "UNIQUE", ni + 1, template_row=si)
        wp = set_cells(wp, "UNIQUE", ni, {0: code})
        lv = table_rows(wp, "LEVEL")
        mine = [i for i, r in enumerate(lv) if r[0] == si]
        for k, i in enumerate(mine):
            wp = set_rows(wp, "LEVEL", len(lv) + k + 1, template_row=i)
        wp = set_numbers(wp, "LEVEL", {len(lv) + k: {0: ni} for k in range(len(mine))})
        codes.append(code)
        if w.get("own_rows", True):
            wp = own_weapon_rows(wp, ni)
        hs, hn = fnv1(src), fnv1(code)
        vr = table_rows(vp, "UNIQUE")
        vi = [i for i, r in enumerate(vr) if r[0] == hs]
        if vi:
            vp = set_rows(vp, "UNIQUE", len(vr) + 1, template_row=vi[0])
            vp = set_numbers(vp, "UNIQUE", {len(vr): {0: hn}})
            look = w.get("model_from")
            if look:  # the held model(s) and their bones from another weapon (e.g. the Pixy's beam dagger)
                li = [i for i, r in enumerate(vr) if r[0] == fnv1(look)]
                if not li:
                    raise ValueError(f"New weapon {code}: {look} has no model row")
                vp = set_cells(vp, "UNIQUE", len(vr), {c: vr[li[0]][c] for c in [1, 2] + list(range(18, 42))})
            keep = w.get("model_slots")
            if keep is not None:  # keep only these held models, in this order (e.g. [1] = the donor's left one)
                cur = table_rows(vp, "UNIQUE")[len(vr)]
                pairs = [(cur[18 + 2 * i], cur[19 + 2 * i]) for i in keep if 0 <= i < cur[1]]
                cells = {1: len(pairs)}
                for j in range(12):
                    m, b = pairs[j] if j < len(pairs) else ("-", "-")
                    cells[18 + 2 * j], cells[19 + 2 * j] = m, b
                vp = set_cells(vp, "UNIQUE", len(vr), cells)
            n = w.get("model_count")
            if n is not None:  # keep only the first n held models (0 = nothing in the hands)
                cur = table_rows(vp, "UNIQUE")[len(vr)]
                n = max(0, min(int(n), cur[1]))
                vp = set_cells(vp, "UNIQUE", len(vr), {1: n, **{c: "-" for c in range(18 + 2 * n, 42)}})
            if w.get("model_plain"):  # its own copy of the held model, without the model's effect commands
                cur = table_rows(vp, "UNIQUE")[len(vr)]
                vp = set_cells(vp, "UNIQUE", len(vr), {c: plain_model(code) for c in range(18, 42, 2)
                                                       if cur[c] not in ("-", "")})
            view = w.get("view")
            if view:  # {weapon_view_param UNIQUE column: value}: e.g. マズルSfx = its own muzzle effect (newEffects)
                vh = table_header(vp, "UNIQUE")
                vp = set_cells(vp, "UNIQUE", len(vr), {col_index(vh, k): v for k, v in view.items()})
            hs = fnv1(look) if look else hs  # stow positions follow the model
        mr = table_rows(vp, "MOUNT")
        mi = [] if w.get("no_stow") else [i for i, r in enumerate(mr) if r[1] == hs]  # no row = hidden until used
        have = {mr[i][0] for i in mi}
        add = [(i, mr[i][0]) for i in mi]
        for s in w.get("suits", []):
            if mi and fnv1(s) not in have:
                add.append((mi[0], fnv1(s)))
                have.add(fnv1(s))
        for k, (i, _) in enumerate(add):
            vp = set_rows(vp, "MOUNT", len(mr) + k + 1, template_row=i)
        vp = set_numbers(vp, "MOUNT", {len(mr) + k: {0: uh, 1: hn} for k, (_, uh) in enumerate(add)})
        st = w.get("stow")
        if st and not w.get("no_stow"):  # its own stow position (MOUNTPOS row) on every suit that stows it
            mp = table_rows(vp, "MOUNTPOS")
            vp = set_rows(vp, "MOUNTPOS", len(mp) + 1, template_row=0)
            pos, rot = list(st.get("pos", (0, 0, 0))), list(st.get("rot", (0, 0, 0)))
            vp = set_cells(vp, "MOUNTPOS", len(mp), {0: st["joint"], 1: pos[0], 2: pos[1], 3: pos[2],
                                                    4: rot[0], 5: rot[1], 6: rot[2], 7: st.get("scale", 1.0)})
            mine = [i for i, r in enumerate(table_rows(vp, "MOUNT")) if r[1] == hn]
            vp = set_numbers(vp, "MOUNT", {i: {2: len(mp), **{c: 0 for c in range(3, 14)}} for i in mine})
    cpk = cpk_replace(cpk, "weapon_param.bin", wp)
    return cpk_replace(cpk, "weapon_view_param.bin", vp)


SFX_FILE = "sfx/sfx3_data.bin"
SFX_ROWS = 18  # rows per effect: 3 levels (quality / distance) x 6 slots (particle group, sound, shake ...)


def add_effects(sfx, effects):
    """newEffects [{name, from, groups}]: new effect names in sfx/sfx3_data.bin (a game file, not the data patch:
    newweapons delivers it), each a copy of effect `from` with particle groups swapped ({old: new}).
    Effect names are what projectile looks (bullet_view_param 追従SFX, 着弾SFX ...) and other tables take; each names
    particle groups of ptcl/effect.ptc. A weapon model's fcmd command 33 plays a particle group directly (the Pixy's
    beam blade: GrpBD_R5), which is why such a group shows nothing as a 追従SFX until an effect names it.
    sfx3_data.bin (decoded 2026-12-09): CSVB, GA_SFX2_BODY = 1107 effects x 18 rows, unsorted (appending is fine);
    row = [effect name (first row only), group / sound / shake name, 12 variant columns]. Particle group names
    are in effect.ptc's SORT section (names stored reversed per 8-byte word -> group index)."""
    rows = table_rows(sfx, "GA_SFX2_BODY")
    starts = {r[0]: i for i, r in enumerate(rows) if r[0]}
    for e in effects:
        name, src = e["name"], e["from"]
        if name in starts:
            raise ValueError(f"New effect {name}: that effect already exists")
        if src not in starts:
            raise ValueError(f"New effect {name}: no effect {src!r} to copy")
        s, n = starts[src], len(table_rows(sfx, "GA_SFX2_BODY"))
        for k in range(SFX_ROWS):
            sfx = set_rows(sfx, "GA_SFX2_BODY", n + k + 1, template_row=s + k)
        swap = e.get("groups", {})
        for k in range(SFX_ROWS):
            cells = {}
            if k == 0:
                cells[0] = name
            for c, g in enumerate(rows[s + k][1:], 1):  # the main column and the variants (ground types ...)
                if isinstance(g, str) and g in swap:
                    cells[c] = swap[g]
            if cells:
                sfx = set_cells(sfx, "GA_SFX2_BODY", n + k, cells)
        starts[name] = n
    return sfx


def plain_model(code):
    """newWeapons model_plain: the model name of a new weapon's own model copy (wa_pxy_90_00 -> wa_pxy_90)."""
    return code[:-3]


NEW_UNIT_CODE = re.compile(r"[a-z0-9]{3}_\d\d")


def apply_new_units(cpk, new, get_file, cpk_replace):
    """newUnits [{code, from, levels, form_of, look}]: a new suit that starts as a copy of `from` (stats, look, weapons,
    melee).
      form_of   optional: the code of an earlier new suit this one is the transformed form of. Both rows point at each
                other (unit_param 変形後のユニット番号) and this one is marked as the form (変形後のユニットか？ 1), like
                bau_00/bau_01 or tcb_00/tcb_01 (SFS); tank forms (lot_01, hld_01) are the same plus look 戦車タイプ 2
      look      optional {unit_view_param UNIQUE column name: value} for its own look row, e.g. 戦車タイプ 2 (drives
                like a transformed tank: forward/back, crouch to drift), 幅/奥行き (its box, tanks 3/13.5),
                ユニットアニメ "ms_768" (its own motion bank: a bank the game lacks starts as a copy of the donor's,
                newweapons delivers it)
      infight_from  optional [suit codes]: also copy those suits' melee motion rows (weapon_param INFIGHT) for the
                melee numbers the new suit has no row for yet (a weapon copied from that suit keeps its melee number)
      infight_copy  optional [{"no": n, "unit": code | "bank": "ms_001", "to": new number}]: one melee row copied
                under a new number (bank: the generic row that bank's suits use, e.g. 12 = the Zaku-frame Blow); a
                weapon with 個別パラメータID = to gets its own swings (forms look rows up under the BASE suit)
      melee     optional {"<melee number>": {INFIGHT column name or "#index": value}}: change the new suit's own row
                for that melee number, e.g. 最大数 (max combo), 2撃目補正値, 挌闘判定力 (priority), "#23" (forward
                damage factor; back #28, left #33, right #38)
      unit_param UNIQUE         a new last row (copy of the donor): code, name key (= code: $ms_<code>), $brief_<code>
      unit_param LEVEL          the donor's rows for levels 1..`levels` (default 1), pointing at the new row
      unit_view_param UNIQUE    the donor's look row keyed by fnv1(code): same model and motion bank (borrowed)
      unit_paint_param UNIQUE   the donor's paint row keyed by fnv1(code)
      weapon_equip_param        the donor's weapon lists (UNIQUE / MAIN / INFIGHT rows, keyed by unit row)
      weapon_param INFIGHT      the donor's melee motion rows, keyed by unit row
      weapon_view_param MOUNT   the donor's stow positions, keyed by fnv1(code)
    Rows are appended, so no suit moves; the new suit's row number (for gifts: type 1, no) is 768, 769, ... in order.
    Names and icons are game files: newweapons.py delivers them through the launcher. Unit Changes edits the rest."""
    up = get_file(cpk, "unit_param.bin")
    codes = [r[0] for r in table_rows(up, "UNIQUE")]
    files = {f: get_file(cpk, f) for f in ("unit_view_param.bin", "unit_paint_param.bin", "weapon_equip_param.bin",
                                           "weapon_param.bin", "weapon_view_param.bin", "unit_emissive.bin")}

    def copy_rows(fname, table, match, change):
        """Append a copy of every row where match(row) holds, with change(row index) -> {col: value} applied."""
        b = files[fname]
        rows = table_rows(b, table)
        src = [i for i, r in enumerate(rows) if match(r)]
        for k, i in enumerate(src):
            b = set_rows(b, table, len(rows) + k + 1, template_row=i)
            b = set_numbers(b, table, {len(rows) + k: change(i)})
        files[fname] = b
        return len(src)

    for u in new:
        code, src = u["code"], u["from"]
        if not NEW_UNIT_CODE.fullmatch(code):
            raise ValueError(f"New suit {code!r}: a code looks like sdg_00")
        if code in codes:
            raise ValueError(f"New suit {code}: that code is already a suit")
        if src not in codes:
            raise ValueError(f"New suit {code}: no suit {src!r} to copy")
        si, ni = codes.index(src), len(codes)
        up = set_rows(up, "UNIQUE", ni + 1, template_row=si)
        up = set_cells(up, "UNIQUE", ni, {0: code, 1: code, 2: "$brief_" + code})
        lv = table_rows(up, "LEVEL")
        mine = [i for i, r in enumerate(lv) if r[0] == si and r[1] <= int(u.get("levels", 1))]
        for k, i in enumerate(mine):
            up = set_rows(up, "LEVEL", len(lv) + k + 1, template_row=i)
        up = set_numbers(up, "LEVEL", {len(lv) + k: {0: ni} for k in range(len(mine))})
        codes.append(code)
        hs, hn = fnv1(src), fnv1(code)
        copy_rows("unit_view_param.bin", "UNIQUE", lambda r: r[0] == hs, lambda i: {0: hn})
        copy_rows("unit_paint_param.bin", "UNIQUE", lambda r: r[0] == hs, lambda i: {0: hn})
        for t in ("UNIQUE", "MAIN", "INFIGHT"):
            copy_rows("weapon_equip_param.bin", t, lambda r: r[0] == si, lambda i: {0: ni})
        # unit_emissive UNIQUE: the light parts' glow colours, per MODEL code and emi_* material (without a row the
        # lights draw black). The donor model's rows, once per model (forms share it); "emissive":
        # {material: {column: value}} overrides (r0 g0 b0 = the lit colour).
        model = (u.get("look") or {}).get("ユニットモデル", code)
        eb = files["unit_emissive.bin"]
        erows = table_rows(eb, "UNIQUE")
        if not any(r[0] == model for r in erows):
            donor_model = u.get("emissive_from", src)
            srcrows = [i for i, r in enumerate(erows) if r[0] == donor_model]
            eh = table_header(eb, "UNIQUE")
            for k, i in enumerate(srcrows):
                eb = set_rows(eb, "UNIQUE", len(erows) + k + 1, template_row=i)
                cells = {0: model}
                for col, val in (u.get("emissive") or {}).get(erows[i][2], {}).items():
                    cells[table_col(eh, col, len(erows[i]), f"newUnits {code} emissive")] = val
                eb = set_cells(eb, "UNIQUE", len(erows) + k, cells)
            files["unit_emissive.bin"] = eb
        copy_rows("weapon_param.bin", "INFIGHT", lambda r: r[1] == si, lambda i: {1: ni})
        for other in u.get("infight_from", []):
            if other not in codes:
                raise ValueError(f"New suit {code}: infight_from {other!r} is not a suit")
            oi = codes.index(other)
            have = {r[0] for r in table_rows(files["weapon_param.bin"], "INFIGHT") if r[1] == ni}
            copy_rows("weapon_param.bin", "INFIGHT", lambda r: r[1] == oi and r[0] not in have, lambda i: {1: ni})
        for cp in u.get("infight_copy", []):
            # one melee row under a new number for this suit: {"no": n, "unit": code} or {"no": n, "bank": "ms_001"}
            # (the generic rows the game uses for a bank's suits, e.g. the Zaku-frame Blow 12), "to": new number.
            # A weapon gets it with 個別パラメータID = to (its own swings: a form's own melee, 2026-12-10)
            n0, to = int(cp["no"]), int(cp["to"])
            if "unit" in cp:
                if cp["unit"] not in codes:
                    raise ValueError(f"New suit {code}: infight_copy unit {cp['unit']!r} is not a suit")
                ui = codes.index(cp["unit"])
                match = lambda r, n0=n0, ui=ui: r[0] == n0 and r[1] == ui
            else:
                bh = fnv1(cp["bank"])
                match = lambda r, n0=n0, bh=bh: r[0] == n0 and r[1] == 0 and r[2] == bh
            if any(r[0] == to and r[1] == ni for r in table_rows(files["weapon_param.bin"], "INFIGHT")):
                raise ValueError(f"New suit {code}: infight_copy to {to}: it already has a melee row {to}")
            if copy_rows("weapon_param.bin", "INFIGHT", match, lambda i, to=to: {0: to, 1: ni, 2: fnv1("0")}) != 1:
                raise ValueError(f"New suit {code}: infight_copy {cp}: needs exactly one source row")
        if u.get("melee"):
            b = files["weapon_param.bin"]
            ih, ir = table_header(b, "INFIGHT"), table_rows(b, "INFIGHT")
            for no, cells in u["melee"].items():
                at = [i for i, r in enumerate(ir) if r[1] == ni and r[0] == int(no)]
                if not at:
                    raise ValueError(f"New suit {code}: no melee row {no} (add its suit to infight_from)")
                b = set_numbers(b, "INFIGHT", {at[0]: {table_col(ih, k, len(ih), f"newUnits {code} melee {no}"): v
                                                       for k, v in cells.items()}})
            files["weapon_param.bin"] = b
        copy_rows("weapon_view_param.bin", "MOUNT", lambda r: r[0] == hs, lambda i: {0: hn})
        base = u.get("form_of")
        if base:
            prev = [x["code"] for x in new[:new.index(u)]]
            if base not in prev:
                raise ValueError(f"New suit {code}: form_of {base!r} must be a new suit listed before it")
            uh = table_header(up, "UNIQUE")
            ti, fi = uh.index("変形後のユニット番号"), uh.index("変形後のユニットか？")
            bi = codes.index(base)
            up = set_numbers(up, "UNIQUE", {ni: {ti: bi, fi: 1}, bi: {ti: ni, fi: 0}})
        if u.get("look"):
            vb = files["unit_view_param.bin"]
            vh, vr = table_header(vb, "UNIQUE"), table_rows(vb, "UNIQUE")
            vi = next((i for i, r in enumerate(vr) if r[0] == hn), None)
            if vi is None:
                raise ValueError(f"New suit {code}: {src} has no look row to change")
            files["unit_view_param.bin"] = set_cells(vb, "UNIQUE", vi, {
                table_col(vh, k, len(vh), f"newUnits {code} look"): val for k, val in u["look"].items()})
    cpk = cpk_replace(cpk, "unit_param.bin", up)
    for f, b in files.items():
        cpk = cpk_replace(cpk, f, b)
    return cpk


def table_col(h, name, ncols, where):
    """A tableEdits column key -> index: "#12" (by position, for repeated or missing names) or a unique column name."""
    if name.startswith("#") and name[1:].isdigit():
        i = int(name[1:])
        if i >= ncols:
            raise ValueError(f"tableEdits {where}: no column {name}")
        return i
    if not h or h.count(name) != 1:
        raise ValueError(f"tableEdits {where}: no single column named {name!r} (use #index)")
    return h.index(name)


def apply_anim_rows(cpk, rows_in, get_file, cpk_replace):
    """animRows [{from: clip name, to: clip name, cells: {column: value}}]: unit_param ANIM (one table for every
    suit, keyed by FNV-1 of the clip name: blend frames, leg IK, aimMotion = the aim pack clip it aims with) gets a
    copy of the row of `from` under `to`. A clip without a row has no aim set (a new form's hover clips: the gun
    took the hover lean). An existing `to` row is overwritten in place."""
    up = get_file(cpk, "unit_param.bin")
    h = table_header(up, "ANIM")
    for e in rows_in:
        rows = table_rows(up, "ANIM")
        keys = [r[0] & 0xffffffff for r in rows]
        src = fnv1(e["from"])
        if src not in keys:
            raise ValueError(f"animRows: no ANIM row for {e['from']!r}")
        si = keys.index(src)
        dst = fnv1(e["to"])
        if dst in keys:
            di = keys.index(dst)
        else:
            di = len(rows)
            up = set_rows(up, "ANIM", di + 1, template_row=si)
        cells = {0: dst}
        for col, val in (e.get("cells") or {}).items():
            cells[table_col(h, col, len(rows[si]), f"animRows {e['to']}")] = val
        if di != len(rows):  # overwrite: copy the source row's cells first
            cells = {**{k: v for k, v in enumerate(rows[si])}, **cells}
        up = set_cells(up, "ANIM", di, cells)
    return cpk_replace(cpk, "unit_param.bin", up)


def apply_table_edits(cpk, edits, get_file, cpk_replace):
    """tableEdits {file: {table: {row: {column: value}}}}: any cell of any param table, applied last (so it wins
    over every other section). column = a unique column name or "#index"; row = the row index in the table.
    Strings stay strings (string columns), numbers numbers. Made for the tables no other section covers, e.g.
    weapon_param INFIGHT (each suit's melee motions: per-direction damage, cancel frames) or the projectile tables."""
    for fname, tables in edits.items():
        try:
            b = get_file(cpk, fname)
        except IndexError:
            raise ValueError(f"tableEdits: no file {fname!r} in the data patch")
        _, ds, hdr = _parse(b)
        by = {x["name"]: x for x in ds}
        for table, rows in tables.items():
            if table not in by:
                raise ValueError(f"tableEdits: {fname} has no table {table!r}")
            d = by[table]
            h = table_header(b, table)
            for row, cells in rows.items():
                r = int(row)
                if not 0 <= r < d["rows"]:
                    raise ValueError(f"tableEdits {fname} {table}: no row {row}")
                vals = {}
                for k, v in cells.items():
                    c = table_col(h, k, len(d["ctypes"]), f"{fname} {table}")
                    if (d["ctypes"][c] == 27) != isinstance(v, str):
                        raise ValueError(f"tableEdits {fname} {table} row {row} {k}: "
                                         f"{'text' if d['ctypes'][c] == 27 else 'a number'} expected, got {v!r}")
                    vals[c] = v
                b = set_cells(b, table, r, vals)
        cpk = cpk_replace(cpk, fname, b)
    return cpk


def refusal_code(code):
    """uis_param UIPM_REFUSAL stores unit codes lightly scrambled: 'psy_00' -> 'qu|bc' (+1, +2, +3, '_' dropped,
    +0x32, +0x33)."""
    return "".join(chr(ord(c) + k) for c, k in zip(code[:3] + code[4:6], (1, 2, 3, 0x32, 0x33)))


def unrefuse(b, codes):
    """Drop units from the client's MS refusal list (uis_param UIPM_REFUSAL). A listed suit cannot be bought or
    claimed from the gift box (client check 0x140ca7950, reported as steam_cheat1 IsBlackList)."""
    from . import rotation as R
    _, ds, hdr = _parse(b)
    d = {x["name"]: x for x in ds}["UIPM_REFUSAL"]
    drop = {refusal_code(c) for c in codes}
    rows = csvb.rows(b, hdr, d)
    raw = [b[d["dataoff"] + i * d["stride"]:d["dataoff"] + (i + 1) * d["stride"]] for i in range(d["rows"])]
    keep = [r for r, v in zip(raw, rows) if v[0] not in drop]
    return b if len(keep) == len(raw) else R.csvb_replace(b, {"UIPM_REFUSAL": keep})


def part_refusal_code(code):
    """c_parts_64_1 -> 'gf': the client's custom part blacklist (uis_param UIPM_REFUSAL3, check exe 0x140ca76d0)
    stores the 2-digit part number with +0x31 / +0x32 and refuses every level of it (steam_cheat1 IsBlackList,
    KindStr CP; the DP shop takes the DP and the part never arrives)."""
    n = code.split("_")[2]
    return chr(ord(n[0]) + 0x31) + chr(ord(n[1]) + 0x32)


def unrefuse_parts(b, codes=None):
    """Drop custom parts (codes like c_parts_64_1; None = all) from UIPM_REFUSAL3."""
    from . import rotation as R
    _, ds, hdr = _parse(b)
    d = {x["name"]: x for x in ds}["UIPM_REFUSAL3"]
    rows = csvb.rows(b, hdr, d)
    raw = [b[d["dataoff"] + i * d["stride"]:d["dataoff"] + (i + 1) * d["stride"]] for i in range(d["rows"])]
    drop = None if codes is None else {part_refusal_code(c) for c in codes}
    keep = [r for r, v in zip(raw, rows) if drop is not None and v[0] not in drop]
    return b if len(keep) == len(raw) else R.csvb_replace(b, {"UIPM_REFUSAL3": keep})


SHOP_DATE = (2018, 9, 27)  # a sale date in the past (the PC release)


def apply_dp_shop(cpk, opt, get_file, cpk_replace):
    """Put everything in the DP shop (live's own markers, read off what live sells):
      suits, weapons, custom parts: フラグ bit 1 = sold for DP, 購入DP値 = price, DP交換可能階級/レベル = rank 1/1
        (the starter suits' value), 年/月/日 = the sale date (3000 or 0 = never).
      wears (avatar_body_param2), accessories, marks, patterns: releaseFlag 128 = sold, dpTradePrice / DP = price,
        rank fields 0/0 (as the sold marks), tradeRelease date.
    Situation (80+) and other special levels (50+), transform halves (unit UNIQUE 変形後のユニットか？ = 1) and units or
    weapons with no フラグ on any level (not real shop items) are left alone."""
    price = int(opt.get("price", 10))

    def dated(r, y, m, d):
        return {} if 0 < r[y] < 3000 else {y: SHOP_DATE[0], m: SHOP_DATE[1], d: SHOP_DATE[2]}

    def level_table(b, table, skip):
        h = table_header(b, table)
        c = {n: h.index(n) for n in ("DP交換可能階級", "DP交換可能階級レベル", "購入DP値", "年", "月", "日", "フラグ")}
        edits = {}
        for i, r in enumerate(table_rows(b, table)):
            if skip(r):
                continue
            cells = {c["購入DP値"]: price, c["DP交換可能階級"]: 1, c["DP交換可能階級レベル"]: 1, c["フラグ"]: r[c["フラグ"]] | 1}
            cells.update(dated(r, c["年"], c["月"], c["日"]))
            edits[i] = cells
        return set_numbers(b, table, edits)

    def unflagged(b, table="LEVEL"):
        """Items whose rows all have フラグ 0: never a real shop item on live (placeholders, bases, obstacles, NPC and
        boss units, vehicles, sub-weapons that only come with a suit). Selling them listed ~10x live's weapons and made
        the shop hitch, and the nameless suits showed but could not be bought."""
        fl = table_header(b, table).index("フラグ")
        flagged = {r[0] for r in table_rows(b, table) if r[fl]}
        return {r[0] for r in table_rows(b, table)} - flagged

    up = get_file(cpk, "unit_param.bin")
    uq = table_rows(up, "UNIQUE")
    tcol = table_header(up, "UNIQUE").index("変形後のユニットか？")
    bad = {i for i, r in enumerate(uq) if r[0] in ("-", "") or str(r[0]).startswith("ava_") or r[tcol] == 1}
    bad |= unflagged(up)
    cpk = cpk_replace(cpk, "unit_param.bin", level_table(up, "LEVEL", lambda r: r[0] in bad or not 1 <= r[1] < 50))
    wp = get_file(cpk, "weapon_param.bin")
    wq = table_rows(wp, "UNIQUE")
    wbad = unflagged(wp)
    cpk = cpk_replace(cpk, "weapon_param.bin",
                      level_table(wp, "LEVEL", lambda r: r[0] in wbad or wq[r[0]][0] in ("-", "") or not 1 <= r[1] < 50))
    cp = get_file(cpk, "custom_parts_param.bin")
    cpk = cpk_replace(cpk, "custom_parts_param.bin", level_table(cp, "UNIQUE", lambda r: not r[0]))

    # Cosmetics: releaseFlag 128 = listed (the RT shop, at the RT price), 1 = also in the DP shop (live sells wears as
    # 1153 and accessories as 129). With 128 alone, items live never sold landed in the RT shop for 0 RT; an item
    # with no RT price gets the DP price as its RT price.
    for name, table, cols in (
            ("avatar_body_param2.bin", "BODYPRM", ("dpTradeClass", "dpTradeClassLevel", "dpTradePrice", "rcTradePrice",
                                                   "tradeReleaseYear", "tradeReleaseMonth", "tradeReleaseDate", "releaseFlag")),
            ("avatar_accessories_param.bin", "UNIQUE", ("階級", "レベル", "DP", "リサイクル", "年", "月", "日", "releaseFlag")),
            ("marking_param.bin", "UNIQUE", ("dpTradeClass", "dpTradeClassLevel", "dpTradePrice", "rcTradePrice",
                                             "tradeReleaseYear", "tradeReleaseMonth", "tradeReleaseDate", "releaseFlag")),
            ("pattern_param.bin", "UNIQUE", ("dpTradeClass", "dpTradeClassLevel", "dpTradePrice", "rcTradePrice",
                                             "tradeReleaseYear", "tradeReleaseMonth", "tradeReleaseDate", "releaseFlag"))):
        b = get_file(cpk, name)
        h = table_header(b, table)
        k, kl, pr, rc, y, m, d, rf = (h.index(x) for x in cols)
        edits = {}
        for i, r in enumerate(table_rows(b, table)):
            if not r[0] or r[0] in ("-", "dummy", "none"):
                continue
            cells = {k: 0, kl: 0, pr: price, rf: r[rf] | 129}
            if r[rc] <= 0:
                cells[rc] = price
            cells.update(dated(r, y, m, d))
            edits[i] = cells
        cpk = cpk_replace(cpk, name, set_numbers(b, table, edits))
    return cpk


# DP shop items one by one (events.json "dpShop"): kind -> (file, table, name table, columns, sell bits).
# Columns: rank, rank level, DP price, RT price (cosmetics), sale year/month/day, flag column.
_LV_COLS = ("DP交換可能階級", "DP交換可能階級レベル", "購入DP値", None, "年", "月", "日", "フラグ")
_COS_COLS = ("dpTradeClass", "dpTradeClassLevel", "dpTradePrice", "rcTradePrice", "tradeReleaseYear",
             "tradeReleaseMonth", "tradeReleaseDate", "releaseFlag")
SHOP_KINDS = {
    "units": ("unit_param.bin", "LEVEL", "UNIQUE", _LV_COLS, 1),
    "weapons": ("weapon_param.bin", "LEVEL", "UNIQUE", _LV_COLS, 1),
    "parts": ("custom_parts_param.bin", "UNIQUE", None, _LV_COLS, 1),
    "wears": ("avatar_body_param2.bin", "BODYPRM", None, _COS_COLS, 129),
    "accessories": ("avatar_accessories_param.bin", "UNIQUE", None,
                    ("階級", "レベル", "DP", "リサイクル", "年", "月", "日", "releaseFlag"), 129),
    "marks": ("marking_param.bin", "UNIQUE", None, _COS_COLS, 129),
    "patterns": ("pattern_param.bin", "UNIQUE", None, _COS_COLS, 129),
}
SHOP_FIELDS = ("rank", "rankLevel", "price", "rt")


def shop_index(cpk, kind, get_file):
    """(file bytes, table, {key: row index}, rows, {field: column}) for one dpShop kind. Keys: 'rgm_00:1' (suit or
    weapon code : level), the part code ('c_parts_01_3'), the cosmetic code ('dec_040')."""
    name, table, names, cols, _ = SHOP_KINDS[kind]
    b = get_file(cpk, name)
    h = table_header(b, table)
    c = dict(zip(SHOP_FIELDS + ("year", "month", "day", "flag"), (h.index(x) if x else None for x in cols)))
    rows = table_rows(b, table)
    keys = {}
    if names:
        codes = [r[0] for r in table_rows(b, names)]
        for i, r in enumerate(rows):
            if 0 <= r[0] < len(codes) and codes[r[0]] not in ("-", ""):
                keys[f"{codes[r[0]]}:{r[1]}"] = i
    else:
        k = 2 if kind == "parts" else 0
        for i, r in enumerate(rows):
            if r[k] and r[k] not in ("-", "dummy", "none", "reserve") and (kind != "parts" or r[0]):
                keys[r[k]] = i
    return b, table, keys, rows, c


def shop_game(r, c, kind):
    """One item row's shop values {sell, price, rank, rankLevel[, rt]}."""
    out = {"sell": bool(r[c["flag"]] & 1), "price": r[c["price"]], "rank": r[c["rank"]], "rankLevel": r[c["rankLevel"]]}
    if c["rt"] is not None:
        out["rt"] = r[c["rt"]]
    return out


def apply_dp_shop_items(cpk, shop, get_file, cpk_replace):
    """dpShop {kind: {key: {sell, price, rank, rankLevel, rt}}} (see the docstring at the top)."""
    released = []
    sold_parts = []
    for kind, items in shop.items():
        if kind not in SHOP_KINDS:
            raise ValueError(f"dpShop: unknown kind {kind!r} (one of {', '.join(SHOP_KINDS)})")
        if not items:
            continue
        b, table, keys, rows, c = shop_index(cpk, kind, get_file)
        bits = SHOP_KINDS[kind][4]
        edits = {}
        for key, e in items.items():
            if key not in keys:
                raise ValueError(f"dpShop {kind}: no item {key!r}")
            i = keys[key]
            r = rows[i]
            cells = {}
            for f in SHOP_FIELDS:
                if f in e:
                    if c[f] is None:
                        raise ValueError(f"dpShop {kind} {key}: {f} does not apply here")
                    v = e[f]
                    hi = 15 if f == "rank" else 99 if f == "rankLevel" else 99999999
                    if not isinstance(v, int) or not 0 <= v <= hi:
                        raise ValueError(f"dpShop {kind} {key}: {f} {v!r} must be a whole number from 0 to {hi}")
                    cells[c[f]] = v
            if "sell" in e:
                if e["sell"]:
                    cells[c["flag"]] = r[c["flag"]] | bits | (128 if kind == "units" else 0)
                    if not 0 < r[c["year"]] < 3000:
                        cells.update({c["year"]: SHOP_DATE[0], c["month"]: SHOP_DATE[1], c["day"]: SHOP_DATE[2]})
                    if kind == "parts":
                        sold_parts.append(key)
                    if kind == "units":
                        if not r[c["rank"]] and "rank" not in e:  # unreleased rows have rank 0/0; live DP suits 1/1
                            cells.update({c["rank"]: 1, c["rankLevel"]: max(1, e.get("rankLevel", 1))})
                        released.append(key)
                else:  # 2026-12-16: suits and weapons leave the RT shop too (128: listed there at the RP price;
                    # the Scopedog's guns copied it from the Zaku's and showed in the RT shop)
                    cells[c["flag"]] = r[c["flag"]] & ~(129 if kind in ("units", "weapons") else 1)
            edits[i] = cells
        cpk = cpk_replace(cpk, SHOP_KINDS[kind][0], set_numbers(b, table, edits))
    if released:
        cpk = release_units(cpk, released, get_file, cpk_replace)
    if sold_parts:
        ui = get_file(cpk, "uis_param.bin")
        ui2 = unrefuse_parts(ui, sold_parts)
        if ui2 != ui:
            cpk = cpk_replace(cpk, "uis_param.bin", ui2)
    return cpk


def release_units(cpk, keys, get_file, cpk_replace):
    """Safety catch for suits sold through dpShop (keys 'jde_00:1'): an unreleased suit (sale date 3000, flag 0) is
    bought but kicks the player to the title screen on use, and the DP shop refuses a suit whose default weapons lack
    their marks (boss tests 2026-12-04). For each sold suit level:
      - its weapons (weapon_equip_param UNIQUE 主兵装/装備NN, INFIGHT 格闘兵装NN) at that level get a past date when theirs
        is 3000 or 0;
      - the default main and melee weapon at that level also get a normal suit's marks when their flag is 0 (Lv1
        1024 = comes with the suit, higher levels 129 like live);
      - a weapon sold for DP (flag bit 1, e.g. those 129s) with no price or rank gets rank 1/1 and live's usual price
        for that weapon level (the median over live's DP weapons): a 0 DP weapon showed in the Depot and buying it
        threw players out with Communication error 1110 (Flint Lv2/Lv3, 2026-12-06). Prices set in dpShop stay;
      - the suit leaves the client's MS refusal list (uis_param UIPM_REFUSAL).
    weapon_param.bin is only rewritten when a row changes (it is big: watch the patch size, PATCH_CAP)."""
    up = get_file(cpk, "unit_param.bin")
    we = get_file(cpk, "weapon_equip_param.bin")
    wp = get_file(cpk, "weapon_param.bin")
    codes = [r[0] for r in table_rows(up, "UNIQUE")]
    weh, wih = table_header(we, "UNIQUE"), table_header(we, "INFIGHT")
    wlh = table_header(wp, "LEVEL")
    fc, yc, mc, dc = (wlh.index(x) for x in ("フラグ", "年", "月", "日"))
    pc, rc, rlc = (wlh.index(x) for x in ("購入DP値", "DP交換可能階級", "DP交換可能階級レベル"))
    wrows = table_rows(wp, "LEVEL")
    live_prices = {}
    for r in wrows:
        if r[fc] & 1 and r[pc] > 0 and 0 < r[yc] < 3000:
            live_prices.setdefault(r[1], []).append(r[pc])
    usual = {lv: sorted(v)[len(v) // 2] for lv, v in live_prices.items()}
    at = {(r[0], r[1]): i for i, r in enumerate(wrows)}
    eq = {r[0]: r for r in table_rows(we, "UNIQUE")}
    inf = {r[0]: r for r in table_rows(we, "INFIGHT")}
    wcols = [i for i, n in enumerate(weh) if n == "主兵装" or (n.startswith("装備") and n[2:].isdigit())]
    icols = [i for i, n in enumerate(wih) if n.startswith("格闘兵装")]
    edits = {}
    for key in keys:
        code, _, lv = key.rpartition(":")
        lv = int(lv)
        uid = codes.index(code)
        main = eq[uid][weh.index("主兵装")] if uid in eq else None
        melee = inf[uid][wih.index("格闘兵装00")] if uid in inf else None
        wids = {eq[uid][i] for i in wcols} if uid in eq else set()
        wids |= {inf[uid][i] for i in icols} if uid in inf else set()
        for wid in wids:
            i = at.get((wid, lv)) if isinstance(wid, int) and wid > 0 else None
            if i is None:
                continue
            r = wrows[i]
            cells = {}
            if not 0 < r[yc] < 3000:
                cells.update({yc: SHOP_DATE[0], mc: SHOP_DATE[1], dc: SHOP_DATE[2]})
            if wid in (main, melee) and not r[fc]:
                cells[fc] = 1024 if lv == 1 else 129
            if cells.get(fc, r[fc]) & 1:
                if r[pc] <= 0:
                    cells[pc] = usual.get(lv, 5000)
                if r[rc] <= 0 or r[rlc] <= 0:
                    cells[rc], cells[rlc] = 1, 1
            if cells:
                edits[i] = {**edits.get(i, {}), **cells}
    if edits:
        cpk = cpk_replace(cpk, "weapon_param.bin", set_numbers(wp, "LEVEL", edits))
    ui = get_file(cpk, "uis_param.bin")
    ui2 = unrefuse(ui, sorted({k.rpartition(":")[0] for k in keys}))
    if ui2 != ui:
        cpk = cpk_replace(cpk, "uis_param.bin", ui2)
    return cpk


def col_index(h, k):
    """A column key -> index: "#12" = by position (for repeated names like 必要強化P), else the first column so named."""
    if k.startswith("#") and k[1:].isdigit() and int(k[1:]) < len(h):
        return int(k[1:])
    return h.index(k)


def apply_units(cpk, units, get_file, cpk_replace):
    """Make suits buyable/playable (unit_param). units = [{code, level, pve_moves, level_cells, unique_cells}]:
      code         unit code, e.g. psy_00 (unit_param UNIQUE column ユニットコード); also removed from the client's MS
                   refusal list (uis_param UIPM_REFUSAL), which otherwise blocks buying and claiming it
      level        the unit_param LEVEL row to change. The DP shop only sells a level once the levels below it are
                   owned, so a new player suit should be Lv1.
      pve_moves    {"1": 3}: first copy the original Lv1 row into Lv3 (everything but the level) and point every
                   pve_param MSDEF row that uses this suit at Lv1 to Lv3, so PvE keeps the original boss.
      level_cells  {LEVEL column name: value}, e.g. コスト, HP, 購入DP値, 年/月/日, フラグ
      unique_cells {UNIQUE column name: value}, e.g. 出典タイトル (series), 所属 (faction)
      skills_all_levels  true: the skill slots changed in level_cells go on every level row of the suit
      copy_equip_from  unit code: take that suit's weapon lists (weapon_equip_param UNIQUE/MAIN/INFIGHT); bisection tests
      copy_ids_from    unit code: take that suit's Lv1 skill/part id columns ('0'..'31' of LEVEL); bisection tests
      equip         {"main": [[code, level], ...], "melee": [[code, level], ...], "all": [[code, level, link], ...]}:
                    the suit's weapon lists in full (weapon_equip_param MAIN = selectable main weapons, up to 16;
                    INFIGHT = melee choices, up to 4; UNIQUE = every weapon the suit carries, up to 16, with the suit
                    level that unlocks it and an optional linked weapon code). A missing list keeps the game's. Lets
                    a suit use weapons it has in data but never offers (e.g. a boss's wg_psy_01..03 as mains).
                    ORDER: keep usable weapons above the actions (at_all_*); the game's suits only put hidden helpers
                    (装備セットで表示しない) after them. A usable weapon below the actions shows in the loadout screen
                    but can lose its battle button to another weapon (Slave Wraith Beam Rifle / Visor Unit).
      hide_weapons  [weapon codes]: drop them from the suit's weapon list (weapon_equip_param UNIQUE), e.g. the
                    bit pieces wf_pg2_00_01..05 that crash the weapon screen
      mark_weapons  true: the default main and melee weapons (weapon_equip_param UNIQUE 主兵装 / INFIGHT 格闘兵装00)
                    get a normal suit's starting-weapon marks on their Lv1 row (フラグ 1024 + the release date). Off by
                    default: it puts weapon_param.bin (4.6 MB) uncompressed into the patch.
      melee_power   0.5: scale the 威力 (power) of the suit's melee weapons (weapon_equip_param INFIGHT; not the
                    tackle replacements like Big Zam's shield tackle) on their Lv1 row.
                    A melee weapon pve_param MSDEF uses at Lv1 first gets its original Lv1 row copied into Lv3, and
                    those MSDEF rows move to Lv3, so PvE bosses keep their melee. Puts weapon_param.bin in the patch."""
    up = get_file(cpk, "unit_param.bin")
    we = get_file(cpk, "weapon_equip_param.bin")
    wp = get_file(cpk, "weapon_param.bin")
    uh, lh = table_header(up, "UNIQUE"), table_header(up, "LEVEL")
    codes = [r[0] for r in table_rows(up, "UNIQUE")]
    weh, wih = table_header(we, "UNIQUE"), table_header(we, "INFIGHT")
    wlh = table_header(wp, "LEVEL")
    pp = get_file(cpk, "pve_param.bin")
    moved_pve = equip_changed = weapons_changed = False
    wcodes = [r[0] for r in table_rows(wp, "UNIQUE")]
    for u in units:
        uid = codes.index(u["code"])
        lrows = table_rows(up, "LEVEL")
        for src, dst in u.get("pve_moves", {}).items():
            src, dst = int(src), int(dst)
            si = [i for i, r in enumerate(lrows) if r[0] == uid and r[1] == src]
            di = [i for i, r in enumerate(lrows) if r[0] == uid and r[1] == dst]
            if not si or not di:
                raise ValueError(f"{u['code']}: pve_moves needs both Lv{src} and Lv{dst} rows")
            up = set_cells(up, "LEVEL", di[0], {c: v for c, v in enumerate(lrows[si[0]]) if c != 1})
            for i, r in enumerate(table_rows(pp, "MSDEF")):
                if r[1] == u["code"] and r[2] == src:
                    pp = set_cells(pp, "MSDEF", i, {2: dst})
                    moved_pve = True
        if u.get("copy_equip_from"):
            src = codes.index(u["copy_equip_from"])
            for t in ("UNIQUE", "MAIN", "INFIGHT"):
                rows = table_rows(we, t)
                sr = [r for r in rows if r[0] == src][0]
                i = [i for i, r in enumerate(rows) if r[0] == uid][0]
                we = set_cells(we, t, i, {c: v for c, v in enumerate(sr) if c > 0})
            equip_changed = True
        if u.get("copy_ids_from"):
            src = codes.index(u["copy_ids_from"])
            lr = table_rows(up, "LEVEL")
            sr = [r for r in lr if r[0] == src and r[1] == 1][0]
            i = [i for i, r in enumerate(lr) if r[0] == uid and r[1] == u["level"]][0]
            up = set_cells(up, "LEVEL", i, {c: sr[c] for c, n in enumerate(lh) if n.isdigit()})
        if u.get("equip"):
            we = set_equip(we, uid, u["code"], u["equip"], wcodes)
            equip_changed = True
        if u.get("hide_weapons"):
            hide = {wcodes.index(c) for c in u["hide_weapons"]}
            for i, r in enumerate(table_rows(we, "UNIQUE")):
                if r[0] == uid:
                    slots = [r[1 + 3 * k:4 + 3 * k] for k in range(16) if r[1 + 3 * k] and r[1 + 3 * k] not in hide]
                    slots += [[0, 0, 0]] * (16 - len(slots))
                    we = set_cells(we, "UNIQUE", i, {1 + 3 * k + j: v for k, sl in enumerate(slots) for j, v in enumerate(sl)})
                    equip_changed = True
        if u.get("melee_power") is not None:
            infight = {x for r in table_rows(we, "INFIGHT") if r[0] == uid for x in r[1::2] if x}
            mdh = table_header(pp, "MSDEF")
            wc, wl_ = mdh.index("infightWeaponCode"), mdh.index("infightWeaponLv")
            for wid, wcode in enumerate(wcodes):
                if wid not in infight:
                    continue
                wrows = table_rows(wp, "LEVEL")
                l1 = [i for i, r in enumerate(wrows) if r[0] == wid and r[1] == 1]
                if not l1:
                    continue
                pve = [i for i, r in enumerate(table_rows(pp, "MSDEF")) if r[wc] == wcode and r[wl_] == 1]
                if pve:
                    l3 = [i for i, r in enumerate(wrows) if r[0] == wid and r[1] == 3]
                    if not l3:
                        raise ValueError(f"{wcode}: melee_power needs a Lv3 row for PvE")
                    if any(r[wc] == wcode and r[wl_] == 3 for r in table_rows(pp, "MSDEF")):
                        raise ValueError(f"{wcode}: PvE already uses Lv3")
                    wp = set_cells(wp, "LEVEL", l3[0], {c: v for c, v in enumerate(wrows[l1[0]]) if c != 1})
                    for i in pve:
                        pp = set_cells(pp, "MSDEF", i, {wl_: 3})
                    moved_pve = True
                pw = wlh.index("威力")
                wp = set_cells(wp, "LEVEL", l1[0], {pw: int(round(wrows[l1[0]][pw] * u["melee_power"]))})
                weapons_changed = True
        lv = [i for i, r in enumerate(table_rows(up, "LEVEL")) if r[0] == uid and r[1] == u["level"]]
        if not lv:
            raise ValueError(f"{u['code']} has no Lv{u['level']} row")
        cells = u.get("level_cells", {})
        up = set_cells(up, "LEVEL", lv[0], {col_index(lh, k): v for k, v in cells.items()})
        if u.get("skills_all_levels"):  # the changed skill slots on every level row of the suit, not just this one
            skill_cols = {h for h in lh[:lh.index("近距離")] if h and h.isdigit()}
            sk = {col_index(lh, k): v for k, v in cells.items() if k in skill_cols}
            for i, r in enumerate(table_rows(up, "LEVEL")):
                if r[0] == uid and i != lv[0] and sk:
                    up = set_cells(up, "LEVEL", i, sk)
        if u.get("unique_cells"):
            up = set_cells(up, "UNIQUE", uid, {col_index(uh, k): v for k, v in u["unique_cells"].items()})
        date = {wlh.index(k): cells[k] for k in ("年", "月", "日") if k in cells}
        main = [r[weh.index("主兵装")] for r in table_rows(we, "UNIQUE") if r[0] == uid]
        melee = [r[wih.index("格闘兵装00")] for r in table_rows(we, "INFIGHT") if r[0] == uid]
        wrows = table_rows(wp, "LEVEL")
        for wid in (main[:1] + melee[:1]) if u.get("mark_weapons") else []:
            for i, r in enumerate(wrows):
                if wid and r[0] == wid and r[1] == 1:
                    wp = set_cells(wp, "LEVEL", i, {wlh.index("フラグ"): 1024, **date})
    cpk = cpk_replace(cpk, "unit_param.bin", up)
    ui = get_file(cpk, "uis_param.bin")
    ui2 = unrefuse(ui, [u["code"] for u in units])
    if ui2 != ui:
        cpk = cpk_replace(cpk, "uis_param.bin", ui2)
    if moved_pve:
        cpk = cpk_replace(cpk, "pve_param.bin", pp)
    if equip_changed:
        cpk = cpk_replace(cpk, "weapon_equip_param.bin", we)
    if weapons_changed or any(u.get("mark_weapons") for u in units):
        cpk = cpk_replace(cpk, "weapon_param.bin", wp)
    return cpk


def set_equip(we, uid, code, equip, wcodes):
    """apply_units "equip": rewrite a suit's MAIN / INFIGHT / UNIQUE rows of weapon_equip_param."""
    def wid(c):
        if not c:
            return 0
        if c not in wcodes:
            raise ValueError(f"{code} equip: no weapon {c!r}")
        return wcodes.index(c)
    for t, key, n, width in (("MAIN", "main", 16, 2), ("INFIGHT", "melee", 4, 2), ("UNIQUE", "all", 16, 3)):
        if key not in equip:
            continue
        ents = equip[key]
        if len(ents) > n:
            raise ValueError(f"{code} equip {key}: at most {n} weapons")
        idx = [i for i, r in enumerate(table_rows(we, t)) if r[0] == uid]
        if not idx:
            raise ValueError(f"{code} has no weapon_equip_param {t} row")
        cells = {}
        for k in range(n):
            e = list(ents[k]) if k < len(ents) else []
            vals = [wid(e[0]) if e else 0, int(e[1]) if len(e) > 1 else 0]
            if width == 3:
                vals.append(wid(e[2]) if len(e) > 2 and e[2] else 0)
            for j, v in enumerate(vals):
                cells[1 + width * k + j] = v
        we = set_cells(we, t, idx[0], cells)
    return we


# Maps that have a Battle Simulator spawn layout (pve/*_arrangement.json) in patch 213.
PVE_MAPS = {10000: "Mountains", 10300: "Harbor Base", 10500: "Crash Site", 10600: "Abandoned City",
            11200: "Military Base", 11700: "Supply Base", 11900: "Mass Driver Facility", 12300: "Frontier IV",
            20000: "Arctic Base (PvE)", 20100: "Ruined City (PvE)", 20200: "Military Base (PvE)",
            50000: "Dark Space", 50100: "Resource Satellite", 50200: "Space Fortress Interior",
            50400: "Above the Lunar Surface", 59000: "Space (PvE)", 59100: "Space 2 (PvE)"}

# Battle Simulator AI names: role_power -> pve_param AIDEF key (all use the newer "ver2" trees).
AI_ROLES = {"allround": "汎用_万能", "melee": "汎用_格闘", "shooter": "汎用_射撃", "support": "支援2",
            "fixedsupport": "支援2_定点", "skill_allround": "汎用_万能_スキル", "skill_melee": "汎用_格闘_スキル",
            "skill_shooter": "汎用_射撃_スキル"}
AI_POWERS = {"weak": "弱", "mid": "中", "strong": "強"}


def ai_key(name):
    """'allround_strong' -> 'AI:汎用_万能_強'; a raw 'AI:...' key passes through."""
    if name.startswith("AI:"):
        return name
    role, _, power = name.rpartition("_")
    if role not in AI_ROLES or power not in AI_POWERS:
        raise ValueError(f"unknown AI {name!r} (use e.g. allround_strong, melee_mid, shooter_weak, support_mid)")
    return f"AI:{AI_ROLES[role]}_{AI_POWERS[power]}"


TARGET_MODES = {"none": 0, "all": 1024, "random": 2048}  # wave optTarget: mode + one bit per enemy (en1 = bit 0)
END_TYPES = {1: "kill count", 2: "targets destroyed", 3: "boss destroyed"}


def apply_pve(cpk, pv, get_file, cpk_replace):
    """Battle Simulator (pve_param): OTHER.rankingUpload, and per mission:
      timeLimit   seconds (the game's own: 480)
      map, layoutFrom   a map with a spawn layout, and the mission there whose layout and navmesh to use
      music, bossMusic  bgm_bo2_NNN codes; multiHp = enemy HP multiplier with 2+ players (game: 1.7 or 2.0)
      suits  {slot: [unit, level, main weapon, melee weapon, AI]}: 0-2 = the suits players or AI allies use,
             3-11 = Enemy 1-9 (AI "" = keep the mission's own). A slot the mission leaves empty gets a new suit row.
      waves  the whole wave list: [{endType, endVal, target: none/all/random, targets: [enemy numbers],
             enemies: {enemy number: count}}]. endType 1 = kill count (endVal = kills to move on,
             e.g. Survival 4, 4, 7), 2 = targets destroyed (endVal of them), 3 = boss destroyed;
             target random = one of the target enemies is the boss (the Boss mission's random boss).
             Position, spawn condition and respawn are kept; an enemy new to a wave spawns at its own point (Enemy N = N).
    The unit level and weapons must exist (enemies normally use a PvE level, 50+). Every wave that spawns an enemy
    gets that enemy's level and AI.
    A wave table is shared by the missions of one series (e.g. pve32_201 = 32201-32212); only one of them runs."""
    pp = get_file(cpk, "pve_param.bin")
    if "rankingUpload" in pv:
        pp = set_cells(pp, "OTHER", 0, {2: int(pv["rankingUpload"])})
    if not pv.get("missions"):
        return cpk_replace(cpk, "pve_param.bin", pp)
    up = get_file(cpk, "unit_param.bin")
    uq = table_rows(up, "UNIQUE")
    levels = {(uq[r[0]][1], r[1]) for r in table_rows(up, "LEVEL") if 0 <= r[0] < len(uq)}
    weapons = {r[0] for r in table_rows(get_file(cpk, "weapon_param.bin"), "UNIQUE")}
    ph = table_header(pp, "PVEDEF")
    pdef = table_rows(pp, "PVEDEF")
    ais = {r[0] for r in table_rows(pp, "AIDEF")}
    for code, m in pv["missions"].items():
        row = next((i for i, r in enumerate(pdef) if r[1] == int(code)), None)
        if row is None:
            raise ValueError(f"Battle Simulator mission {code} does not exist")
        mission = pdef[row]
        cells = {}
        if "map" in m:
            same = [r for r in pdef if r[ph.index("mapCodeNo")] == int(m["map"])]
            src = next((r for r in same if r[1] == int(m.get("layoutFrom", 0))), same[0] if same else None)
            if src is None:
                raise ValueError(f"mission {code}: map {m['map']} has no Battle Simulator spawn layout")
            for c in ("mapCodeNo", "fnArrangement", "fnNavMesh"):
                cells[ph.index(c)] = src[ph.index(c)]
        if "timeLimit" in m:
            t = int(m["timeLimit"])
            if not 30 <= t <= 5999:
                raise ValueError(f"mission {code}: time limit must be 30-5999 seconds")
            cells[ph.index("timeLimitSec")] = t
        for key, col in (("music", "bgmCodeBattle"), ("bossMusic", "bgmCodeBoss")):
            if m.get(key):
                cells[ph.index(col)] = m[key]
        if "multiHp" in m:
            cells[ph.index("multiEnemyHpRate")] = float(m["multiHp"])
        pp = set_cells(pp, "PVEDEF", row, cells)
        wave = mission[ph.index("waveTblKey")]
        wh = table_header(pp, wave)
        if "waves" in m:
            pp = set_waves(pp, wave, wh, m["waves"], code)
        msrow = {r[0]: i for i, r in enumerate(table_rows(pp, "MSDEF"))}
        for slot, s in m.get("suits", {}).items():
            k = int(slot)
            unit, lv, main, melee, ai = s
            if (unit, lv) not in levels:
                raise ValueError(f"mission {code} slot {k}: {unit} has no level {lv}")
            for w in (main, melee):
                if w not in weapons:
                    raise ValueError(f"mission {code} slot {k}: weapon {w} does not exist")
            ai = ai_key(ai) if ai else ""
            if ai and ai not in ais:
                raise ValueError(f"mission {code} slot {k}: AI {ai} is not in AIDEF")
            key = mission[ph.index(f"msKey{k:02d}")]
            cells = {}
            if key not in msrow:  # an empty slot: a new MSDEF row for it
                if not ai:
                    raise ValueError(f"mission {code} slot {k}: a new suit needs an AI")
                key = f"{code}_slot{k:02d}"
                n = len(msrow)
                pp = set_rows(pp, "MSDEF", n + 1)
                pp = set_cells(pp, "MSDEF", n, {0: key, 10: "", 11: ""})
                msrow[key] = n
                cells[ph.index(f"msKey{k:02d}")] = key
            if k >= 3 and not mission[ph.index(f"popSet{k:02d}")]:
                cells[ph.index(f"popSet{k:02d}")] = k - 2
            pp = set_cells(pp, "MSDEF", msrow[key], {1: unit, 2: lv, 3: main, 4: 1, 5: melee, 6: 1,
                                                     7: "", 8: "", 9: ""})
            if ai:
                cells[ph.index(f"ai{k:02d}")] = ai
            pp = set_cells(pp, "PVEDEF", row, cells)
        # every wave that spawns an enemy gets that enemy's level and AI
        mission = table_rows(pp, "PVEDEF")[row]
        ms = table_rows(pp, "MSDEF")
        msrow = {r[0]: i for i, r in enumerate(ms)}
        edited = {int(k) for k in m.get("suits", {})}
        for k in range(3, 12):
            pop, key = mission[ph.index(f"popSet{k:02d}")], mission[ph.index(f"msKey{k:02d}")]
            if not pop or key not in msrow:
                continue
            lv, ai = ms[msrow[key]][2], mission[ph.index(f"ai{k:02d}")]
            lvc, aic, rac = (wh.index(f"en{pop}{c}") for c in ("lv", "ai", "rankingAi"))
            for i, w in enumerate(table_rows(pp, wave)):
                if w[wh.index(f"en{pop}pop")] and (k in edited or not w[lvc]):
                    pp = set_cells(pp, wave, i, {lvc: lv, aic: ai, rac: ai} if ai else {lvc: lv})
    return cpk_replace(cpk, "pve_param.bin", pp)


def set_waves(pp, wave, wh, waves, code):
    """Rewrite a wave table from the editor's wave list (see apply_pve)."""
    if not 1 <= len(waves) <= 20:
        raise ValueError(f"mission {code}: 1-20 waves")
    old = table_rows(pp, wave)
    pp = set_rows(pp, wave, len(waves), len(old) - 1)
    for i, wv in enumerate(waves):
        cur = table_rows(pp, wave)[i]
        counts = {int(e): int(n) for e, n in wv.get("enemies", {}).items() if int(n) > 0}
        if not counts or any(not 1 <= e <= 9 for e in counts) or any(n > 99 for n in counts.values()):
            raise ValueError(f"mission {code} wave {i + 1}: needs enemies 1-9, counts 1-99")
        targets = [int(e) for e in wv.get("targets", [])]
        mode = TARGET_MODES[wv.get("target", "none")]
        if mode and not targets:
            raise ValueError(f"mission {code} wave {i + 1}: pick the target enemies")
        end = int(wv["endType"])
        if end not in END_TYPES:
            raise ValueError(f"mission {code} wave {i + 1}: endType must be 1, 2 or 3")
        need = int(wv["endVal"])
        if end == 1 and not 1 <= need <= sum(counts.values()):
            raise ValueError(f"mission {code} wave {i + 1}: kills to move on must be 1-{sum(counts.values())}")
        if end == 2 and not 1 <= need <= sum(counts.get(e, 0) for e in targets):
            raise ValueError(f"mission {code} wave {i + 1}: targets to destroy must be 1 to the number of targets")
        cells = {wh.index("endType"): end, wh.index("endVal"): int(wv["endVal"]),
                 wh.index("waveTotal"): sum(counts.values()),
                 wh.index("optTarget"): mode + sum(1 << (e - 1) for e in targets) if mode else 0}
        for e in range(1, 10):
            n = counts.get(e, 0)
            cells[wh.index(f"en{e}pop")] = n
            if n and not cur[wh.index(f"en{e}pop")]:  # newly spawned here: its own spawn point
                cells[wh.index(f"en{e}pos")] = e
            if not n:
                cells[wh.index(f"en{e}lv")] = 0
        pp = set_cells(pp, wave, i, cells)
    return pp


PERK_FIELDS = {"cond": 2, "cv1": 3, "cv2": 4, "time": 5}  # perk_param UNIQUE columns; effects at 6 + 2j (id), 7 + 2j
PERK_EFFECTS = 16


def perk_targets(cpk, get_file):
    """{skillTuning key: perk_param row}: skill codes, '#<skill row>' for every skill, 'part:<code>' for custom parts."""
    out = {}
    for i, r in enumerate(table_rows(get_file(cpk, "skill_param.bin"), "UNIQUE")):
        if isinstance(r[2], int):
            out[f"#{i}"] = r[2]
            if isinstance(r[0], str) and r[0] not in ("-", ""):
                out[r[0]] = r[2]
    for r in table_rows(get_file(cpk, "custom_parts_param.bin"), "UNIQUE"):
        if r[0] and isinstance(r[2], str) and r[2] not in ("-", "") and isinstance(r[5], int):
            out["part:" + r[2]] = r[5]
    return out


def perk_cells(t, key="skillTuning"):
    """One skillTuning entry -> {perk column: value}; raises ValueError on a bad entry."""
    cells = {}
    for k, c in PERK_FIELDS.items():
        if k in t:
            cells[c] = t[k]
    if "effects" in t:
        eff = t["effects"]
        if len(eff) > PERK_EFFECTS:
            raise ValueError(f"{key}: at most {PERK_EFFECTS} effects")
        for j in range(PERK_EFFECTS):
            e, v = eff[j] if j < len(eff) else (0, 0)
            cells[6 + 2 * j], cells[7 + 2 * j] = e, v
    for c, v in cells.items():
        if not isinstance(v, int) or not -32768 <= v <= 32767:
            raise ValueError(f"{key}: {v!r} must be a whole number from -32768 to 32767 (the game stores 16 bits)")
    return cells


def apply_skill_tuning(cpk, tuning, get_file, cpk_replace):
    """skillTuning -> perk_param UNIQUE rows (see the docstring at the top)."""
    targets = perk_targets(cpk, get_file)
    pb = get_file(cpk, "perk_param.bin")
    edits, owner = {}, {}
    for key, t in tuning.items():
        if key not in targets:
            raise ValueError(f"skillTuning: no skill or custom part {key!r}")
        row = targets[key]
        cells = perk_cells(t, f"skillTuning {key}")
        if row in edits and edits[row] != cells:
            raise ValueError(f"skillTuning: {owner[row]} and {key} share one perk row; tune only one of them")
        edits[row], owner[row] = cells, key
    return cpk_replace(cpk, "perk_param.bin", set_numbers(pb, "UNIQUE", edits))


def apply_weapon_tuning(cpk, tuning, get_file, cpk_replace):
    """weaponTuning (see the docstring at the top): weapon_param LEVEL / UNIQUE cells by column name."""
    wp = get_file(cpk, "weapon_param.bin")
    uh, lh = table_header(wp, "UNIQUE"), table_header(wp, "LEVEL")
    codes = [r[0] for r in table_rows(wp, "UNIQUE")]
    lrows = table_rows(wp, "LEVEL")

    def col(h, name, where):
        if name.startswith("#") and name[1:].isdigit() and int(name[1:]) < len(h):  # "#126": by position (repeated names)
            return int(name[1:])
        if h.count(name) != 1:
            raise ValueError(f"weaponTuning: {where} has no single column {name!r}")
        return h.index(name)
    uedits, ledits = {}, {}
    for code, t in tuning.items():
        if code not in codes:
            raise ValueError(f"weaponTuning: no weapon {code!r}")
        wid = codes.index(code)
        if t.get("unique"):
            uedits[wid] = {}
            for k, v in t["unique"].items():
                c = col(uh, k, "weapon UNIQUE")
                if "武器番号" in uh[c] and isinstance(v, str):  # a weapon code for a weapon row number
                    if v not in codes:
                        raise ValueError(f"weaponTuning {code} {k}: no weapon {v!r}")
                    v = codes.index(v)
                uedits[wid][c] = v
        lv = t.get("levels", {})
        mine = [(i, r[1]) for i, r in enumerate(lrows) if r[0] == wid]
        for key, cells in lv.items():
            if key != "*" and not any(str(l) == str(key) for _, l in mine):
                raise ValueError(f"weaponTuning {code}: no level {key}")
        for i, l in mine:
            cells = {**lv.get("*", {}), **lv.get(str(l), {})}
            if cells:
                ledits[i] = {col(lh, k, "weapon LEVEL"): v for k, v in cells.items()}
    if not uedits and not ledits:
        return cpk
    for i, cells in uedits.items():
        wp = set_cells(wp, "UNIQUE", i, cells)
    if ledits:
        ltypes = {x["name"]: x for x in _parse(wp)[1]}["LEVEL"]["ctypes"]
        if any(ltypes[c] == 27 for cells in ledits.values() for c in cells):
            for i, cells in ledits.items():
                wp = set_cells(wp, "LEVEL", i, cells)
        else:
            wp = set_numbers(wp, "LEVEL", ledits)
    return cpk_replace(cpk, "weapon_param.bin", wp)


def apply_monthly_ms(cpk, entries, get_file, cpk_replace):
    """Add bonus suits to reward_param SPMS_LIST ([code, level, start, end], JST "YYYY/M/D HH:MM"; live gave each new
    suit about five weeks from its release Thursday 14:00). entries = [{code, levels: [1, 2], start, end}]. The rows
    are appended to the live ones (the last live window ends 2027/1/10)."""
    from . import rotation as R
    rp = get_file(cpk, "reward_param.bin")
    codes = {r[0] for r in table_rows(get_file(cpk, "unit_param.bin"), "UNIQUE")}
    want = []
    for e in entries:
        if e["code"] not in codes:
            raise ValueError(f"monthlyMs: no suit {e['code']!r}")
        if parse_date(e["end"]) <= parse_date(e["start"]):
            raise ValueError(f"monthlyMs {e['code']}: ends before it starts")
        for lv in e.get("levels", [1]):
            want.append([e["code"], int(lv), e["start"], e["end"]])
    if not want:
        return cpk
    _, ds, hdr = _parse(rp)
    d = {x["name"]: x for x in ds}["SPMS_LIST"]
    raw = [rp[d["dataoff"] + i * d["stride"]:d["dataoff"] + (i + 1) * d["stride"]] for i in range(d["rows"])]
    n = len(raw)
    rp = R.csvb_replace(rp, {"SPMS_LIST": raw + [raw[-1]] * len(want)})
    for i, row in enumerate(want):
        rp = set_cells(rp, "SPMS_LIST", n + i, dict(enumerate(row)))
    return cpk_replace(cpk, "reward_param.bin", rp)


def validate(ev):
    """Raise ValueError with a readable message if something cannot go into the patch."""
    s = ev["startDash"]
    for k in ("days", "dp", "exp", "cp", "containers", "missions"):
        if not isinstance(s[k], int) or s[k] < 0:
            raise ValueError(f"Start Dash {k} must be a whole number >= 0")
    if s["missions"] < 1:
        raise ValueError("Start Dash daily mission multiplier must be at least 1")
    g = ev["gboDays"]
    if parse_date(g["end"]) <= parse_date(g["start"]):
        raise ValueError("Bonus Days ends before it starts")
    parse_date(ev["hangar"]["end"])
    lm = ev["limitedMissions"]
    if parse_date(lm["end"]) <= parse_date(lm["start"]):
        raise ValueError("Limited Missions end before they start")
    for t, entries in ev["banners"].items():
        for e in entries:
            if parse_date(e["lastday"]) <= parse_date(e["firstday"]):
                raise ValueError(f"{t}: banner ends before it starts")
            parse_date(e["displaylastday"])
            if e["banner"] and not re.fullmatch(r"camp_\d{4}", e["banner"]):
                raise ValueError(f"{t}: banner image must look like camp_0005")
            if e["price"] < 0 or e["price10"] < 0:
                raise ValueError(f"{t}: prices must be >= 0")
    for t, swap in ev.get("stepArt", {}).items():
        if not step_table(t):
            raise ValueError(f"stepArt: {t} is not a step-up banner")
        for new in swap.values():
            if not re.fullmatch(r"camp_\d{4}", new):
                raise ValueError(f"{t}: step image must look like camp_0040")
    for key, t in ev.get("skillTuning", {}).items():
        perk_cells(t, f"Skill Tuning {key}")
    seen = set()
    for u in ev.get("newUnits", []):
        if not NEW_UNIT_CODE.fullmatch(u.get("code", "")) or u["code"] in seen:
            raise ValueError(f"New suit {u.get('code')!r}: needs a unique code like sdg_00")
        seen.add(u["code"])
    for w in ev.get("newWeapons", []):
        if not NEW_WEAPON_CODE.fullmatch(w.get("code", "")) or w["code"] in seen:
            raise ValueError(f"New weapon {w.get('code')!r}: needs a unique code like wa_pxy_90_00")
        seen.add(w["code"])


def load(path=EVENTS):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save(ev, path=EVENTS):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(ev, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "defaults":
        import base64
        from . import rotation as R
        cpk = base64.b64decode(json.load(open(sys.argv[2], encoding="utf-8"))["downloadData"])
        save(defaults(lambda n: R.get_file(cpk, n)), sys.argv[3])
        print("wrote", sys.argv[3])
    else:
        print(__doc__)


# ---- shield bash (2026-12-17): a passive shield gets a handheld bash copy, styled after an existing bash shield
SHIELD_BASH_CLIPS = ["n0_atck", "n1_atck"]  # the bash chain (ground, space): the style, so it replaces
SHIELD_BASH_MOVES = ["n0_dash", "n1_dash", "n0_jump"]  # the shield-up moves: only the ones the bank lacks
SHIELD_BASH_FAMILIES = {304: "F91 family", 305: "F90", 308: "Heavygun family (quick shove)",
                        309: "Crossbone Vanguard", 310: "Dahgi Iris", 314: "Vigna-Ghina",
                        331: "Crossbone X (backhand)", 354: "Flint", 355: "Flint (limiter)", 358: "Destiny",
                        359: "Zanscare", 360: "V Gundam"}


def make_shield_bash(ev, shield, suit, donor, donor_suit, code, name, game_all, donor_row_own=True):
    """Give `suit` a new handheld bash weapon `code` beside its passive shield `shield`: a copy of the bash shield
    `donor` (its mechanics, bash skill, melee number) wearing the shield's own model, stow position and icons
    (newWeapons; icons it lacks, such as the battle HUD one, come from the donor). Its swing = donor_suit's own melee
    row (weaponRows melee {"from"}; donor_row_own False = the number's default row), its motions = donor_suit's bash
    chain and shield moves (animCopies, with their sounds on the suit's model). It goes into the suit's loadout right
    after the shield (Unit Changes equip "all"; game_all = the suit's list as the game has it). Every entry carries
    "shieldBash": code, so deleting the weapon takes them away (drop_shield_bash). -> None (ev changed)"""
    ev.setdefault("newWeapons", []).append(
        {"code": code, "from": donor, "name": name, "short": "SHIELD BASH", "suits": [suit],
         "model_from": shield, "icon_from": shield, "shieldBash": code})
    if donor_row_own:
        ev.setdefault("weaponRows", {})[code] = {"melee": {suit: {"from": donor_suit}}, "shieldBash": code}
    note = f"shield bash {code}: {donor_suit}'s style"
    ev.setdefault("animCopies", []).extend([
        {"from": donor_suit, "to": suit, "clips": list(SHIELD_BASH_CLIPS), "replace": True, "fcmd": True,
         "shieldBash": code, "_note": note},
        {"from": donor_suit, "to": suit, "clips": list(SHIELD_BASH_MOVES), "replace": False,
         "shieldBash": code, "_note": note}])
    units = ev.setdefault("units", [])
    u = (next((x for x in units if x["code"] == suit and "all" in x.get("equip", {})), None)
         or next((x for x in units if x["code"] == suit), None))
    if u is None:
        u = {"code": suit, "level": 1}
        units.append(u)
    eq = u.setdefault("equip", {})
    cur = [list(e) for e in eq.get("all", game_all)]
    # right after the shield; a shield outside the list (the Zaku II's) -> above the actions: a weapon below them
    # can be missing from the battle HUD
    at = next((i + 1 for i, e in enumerate(cur) if e[0] == shield), None)
    if at is None:
        at = next((i for i, e in enumerate(cur) if str(e[0]).startswith("at_all_")), len(cur))
    cur.insert(at, [code, 0, ""])
    eq["all"] = cur


def drop_shield_bash(ev, code):
    """Take a deleted weapon off everything: its weaponRows / weaponTuning, the motion copies made for it
    (make_shield_bash) and every suit's weapon lists."""
    ev.get("weaponRows", {}).pop(code, None)
    ev.get("weaponTuning", {}).pop(code, None)
    if "animCopies" in ev:
        ev["animCopies"] = [c for c in ev["animCopies"] if c.get("shieldBash") != code]
        if not ev["animCopies"]:
            ev.pop("animCopies")
    for k in ("weaponRows", "weaponTuning"):
        if k in ev and not ev[k]:
            ev.pop(k)
    for u in ev.get("units", []):
        for k, lst in list(u.get("equip", {}).items()):
            u["equip"][k] = [e for e in lst if e[0] != code]
