"""unitpackage.py - a new suit as one import package (.pmupkg, kind "unit") for the server owner.

The package holds the suit's game files (files/: its model, textures, paint pack, motions, as the add-on's Export
writes them) and a "unit" block saying what to make of them. Everything in the block but the donor is optional:
whatever is left out is the donor suit's, and the server owner can change anything when importing.

    "unit": {
      "code": "abc_00",          the suit code asked for (the importer refuses one already taken)
      "from": "gfm_00",          the game suit everything not given is copied from (required)
      "model": "abc_00",         the model the files are (default: the donor's own model, unchanged)
      "bank": "ms_800",          a motion bank among the files (default: the donor's)
      "name": "...", "brief": "...",
      "levels": 1,               how many levels the suit has (1-5; default 1)
      "stats": {"1": {"cost": 300, "hp": 13000, ...}},   per level, the names in STATS (default: the donor's)
      "skills": {"1": ["msskill_02_01", ...]},             per level, skill codes in slot order (default: the donor's)
      "weapons": {"main": [...], "melee": [...], "sub": [...]},   game weapon codes (default: the donor's)
      "palette": {"colors": {"1": [r, g, b]}, "specular": {...}, "highlight": {...}, "weathering": 0.35},
                                 the paint screen's default set: paint regions 0-15 (default: the donor's)
      "emissive": {...}          light colours per material (the suite's newUnits "emissive"; default: the donor's)
    }

A unit package changes nothing else on the server: no stock suit or weapon, no shop. The importer shows every field
and every file with a tick box before anything is taken.
"""
import re

import numpy as np

from . import package as K

# friendly stat name -> (table, column, (to game, from game))
STATS = {
    "cost": ("LEVEL", "コスト", None),
    "hp": ("LEVEL", "HP", None),
    "ballistic_resist": ("LEVEL", "耐実弾装甲", None),
    "beam_resist": ("LEVEL", "耐ビーム装甲", None),
    "melee_resist": ("LEVEL", "耐格闘装甲", None),
    "ranged_boost": ("LEVEL", "射撃補正", (lambda v: v + 100, lambda v: v - 100)),  # the game stores 100 + boost
    "melee_boost": ("LEVEL", "格闘補正", (lambda v: v + 100, lambda v: v - 100)),
    "speed": ("LEVEL", "走り速度", None),
    "thruster": ("LEVEL", "スラスター最大値", None),
    "respawn": ("LEVEL", "リスポーン時間", None),
    "boost_speed": ("UNIQUE", "ダッシュ速度", None),  # top speed in high-speed movement
    "turn_speed": ("UNIQUE", "通常旋回速度", (lambda v: v / 60.0, lambda v: v * 60.0)),  # shown as degrees / s
}
STAT_LABELS = {"cost": "Cost", "hp": "HP", "ballistic_resist": "Ballistic resistance", "beam_resist": "Beam resistance",
               "melee_resist": "Melee resistance", "ranged_boost": "Ranged boost", "melee_boost": "Melee boost",
               "speed": "Movement speed", "thruster": "Thruster gauge", "respawn": "Respawn time",
               "boost_speed": "Top speed (HSM)", "turn_speed": "Turning speed"}
CODE = re.compile(r"[a-z0-9_]{3}_\d\d")
BANK = re.compile(r"ms_\d{3}")
KEYS = {"code", "from", "model", "bank", "name", "brief", "levels", "stats", "skills", "weapons", "palette", "emissive"}


def allowed_file(path, unit):
    """files a unit package may carry: its own model's folder and paint pack, its own motion bank"""
    model, bank = unit.get("model"), unit.get("bank")
    if model and (path.startswith(f"unit/ms/{model}/") or path == f"color_change/bfcc/unit/{model}_bfcc.fpk"):
        return True
    return bool(bank) and path in (f"unit/ms/cmn_anim/{bank}_anim.fpk", f"unit/ms/aim/{bank}_aim.fpk")


def check_unit(pkg, files=None):
    """raises package.PackageError when the unit block or the file list is out of bounds"""
    u = pkg.get("unit")
    err = lambda m: K.PackageError("unit package: " + m)  # noqa: E731
    if not isinstance(u, dict):
        raise err("no unit block")
    extra = set(u) - KEYS
    if extra:
        raise err(f"unknown fields {sorted(extra)}")
    if not isinstance(u.get("from"), str) or not CODE.fullmatch(u["from"]):
        raise err("'from' (the donor suit's code) is required")
    for k in ("code", "model"):
        if k in u and not (isinstance(u[k], str) and CODE.fullmatch(u[k])):
            raise err(f"{k} {u.get(k)!r} does not look like abc_00")
    if "bank" in u and not (isinstance(u["bank"], str) and BANK.fullmatch(u["bank"])):
        raise err(f"bank {u['bank']!r} does not look like ms_123")
    lv = u.get("levels", 1)
    if not isinstance(lv, int) or not 1 <= lv <= 5:
        raise err("levels must be 1 to 5")
    for k in ("stats", "skills"):
        for level, v in (u.get(k) or {}).items():
            if not (level.isdigit() and 1 <= int(level) <= lv):
                raise err(f"{k} for level {level}, but the suit has {lv} level(s)")
            if k == "stats":
                bad = set(v) - set(STATS)
                if bad:
                    raise err(f"unknown stats {sorted(bad)} (known: {', '.join(STATS)})")
                if not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v.values()):
                    raise err(f"stats for level {level} must be numbers")
            elif not (isinstance(v, list) and len(v) <= 16 and all(isinstance(x, str) for x in v)):
                raise err(f"skills for level {level}: up to 16 skill codes")
    w = u.get("weapons") or {}
    if set(w) - {"main", "melee", "sub"} or not all(isinstance(x, list) and all(isinstance(c, str) for c in x)
                                                     for x in w.values()):
        raise err("weapons: {main, melee, sub} lists of weapon codes")
    if len(w.get("main", [])) > 16 or len(w.get("melee", [])) > 4:
        raise err("at most 16 main and 4 melee weapons")
    if files is not None:
        bad = [p for p in files if not allowed_file(p, u)]
        if bad:
            raise err(f"files outside the suit's own model and motions: {bad[:5]}")
    return u


def make(unit, title="", author="", notes=""):
    """the package dict (write it with package.write(path, pkg, files))"""
    pkg = K.make({}, {}, kind="unit", title=title or unit.get("name", ""), author=author, notes=notes)
    pkg["base"] = {}
    pkg["unit"] = unit
    check_unit(pkg)
    return pkg


def write(path, unit, files, title="", author="", notes=""):
    pkg = make(unit, title, author, notes)
    check_unit(pkg, files)
    K.write(path, pkg, files)
    return pkg


# ---------------------------------------------------------------- paint
def palette_from_textures(donor_palt, regions_and_colours):
    """The default paint set for recoloured textures: each paint region's donor colour moved by how much that
    region's colour map changed. regions_and_colours: [(chg_n2 rgba, old col rgba, new col rgba)] per texture set.
    -> {"colors": {region: [r, g, b]}} for the regions that changed."""
    sums = {}
    for chg, old, new in regions_and_colours:
        reg = chg[..., 3] >> 4
        for r in np.unique(reg):
            m = reg == r
            n = int(m.sum())
            o, w = np.median(old[m][:, :3], 0), np.median(new[m][:, :3], 0)
            s = sums.setdefault(int(r), [0, np.zeros(3), np.zeros(3)])
            s[0] += n
            s[1] += n * o
            s[2] += n * w
    out = {}
    for r, (n, o, w) in sorted(sums.items()):
        delta = (w - o) / n
        if np.abs(delta).max() < 3:
            continue
        base = np.array(list(donor_palt[4 * r:4 * r + 3]), float)
        out[str(r)] = [int(v) for v in np.clip(np.round(base + delta), 0, 255)]
    return {"colors": out} if out else {}


# ---------------------------------------------------------------- from an export folder
def unit_from_json(entry):
    """unit.json as the add-on's Export writes it ({code, from, look: {ユニットモデル, ユニットアニメ}}, maybe with
    name / stats / skills / weapons / palette added by hand) -> a unit block"""
    u = {k: v for k, v in entry.items() if k in KEYS}
    look = entry.get("look") or {}
    if look.get("ユニットモデル") and "model" not in u:
        u["model"] = look["ユニットモデル"]
    if look.get("ユニットアニメ") and "bank" not in u:
        u["bank"] = look["ユニットアニメ"]
    return u


def from_folder(folder, out=None, author="", notes="", details=None):
    """Pack an export folder (its game files + unit.json) into <folder>/<code>.pmupkg (or out).
    Only the suit's own files go in (its model, paint pack and motion bank); reports and other files stay out.
    details: name / brief / levels / stats / skills / weapons (the add-on's Suit details form) over unit.json's;
    they are written into unit.json too. -> (package path, [files left out])"""
    import json
    import os
    jp = os.path.join(folder, "unit.json")
    with open(jp, encoding="utf-8") as f:
        entry = json.load(f)
    if details:
        entry.update({k: v for k, v in details.items() if k in KEYS})
        with open(jp, "w", encoding="utf-8") as f:
            json.dump(entry, f, ensure_ascii=False, indent=2)
    unit = unit_from_json(entry)
    files, left = {}, []
    for d, _, names in os.walk(folder):
        for n in names:
            p = os.path.join(d, n)
            rel = os.path.relpath(p, folder).replace(os.sep, "/")
            if rel in ("unit.json", "export_report.txt", "psu_check.txt") or rel.endswith(K.EXT):
                continue  # the export's own reports and earlier packages are not part of the suit
            if allowed_file(rel, unit):
                with open(p, "rb") as f:
                    files[rel] = f.read()
            else:
                left.append(rel)
    out = out or os.path.join(folder, f"{unit.get('code') or unit.get('model') or 'suit'}{K.EXT}")
    write(out, unit, files, title=unit.get("name", ""), author=author, notes=notes)
    return out, left
