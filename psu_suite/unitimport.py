"""unitimport.py - a unit package (psu.unitpackage) as suite changes: a newUnits entry, Unit Changes rows for its
levels (stats, skills, weapons) and the model files for data/models/<model>/, which Save delivers to players.

plan() makes the changes without touching anything; the Import window shows them with tick boxes.
"""
import copy

from psu import package as K
from psu import unitpackage as UP

SECTIONS = ("newUnits", "units")
HELPERS = ("sh_", "ik_", "at_all_")  # donor weapon-list entries a new loadout keeps: shields, IK helpers, actions


class Plan:
    def __init__(self):
        self.ev = None          # the events document with the suit added
        self.changes = []       # leaf changes (package format) from the current document to self.ev
        self.files = {}         # {game path: bytes} for data/models/<model>/
        self.model = None
        self.code = None
        self.notes = []         # what the importer decided (shown in the window)


def _data():
    from . import suite_data
    return suite_data.PatchData()


def taken_codes(ev, data):
    units = {r[0] for r in data.rows("unit_param.bin", "UNIQUE")}
    return units | {u["code"] for u in ev.get("newUnits", [])}


def taken_models(ev, data):
    from . import columns as C  # noqa: F401
    h = data.header("unit_view_param.bin", "UNIQUE")
    c = h.index("ユニットモデル")
    out = {r[c] for r in data.rows("unit_view_param.bin", "UNIQUE")}
    return out | {(u.get("look") or {}).get("ユニットモデル") for u in ev.get("newUnits", [])}


def plan(pkg, files, ev, data=None):
    """-> Plan; raises package.PackageError when the package can't go in (taken code, unknown weapon...)"""
    UP.check_unit(pkg, list(files))
    u = pkg["unit"]
    data = data or _data()
    p = Plan()
    donor = u["from"]
    codes = [r[0] for r in data.rows("unit_param.bin", "UNIQUE")]
    if donor not in codes:
        raise K.PackageError(f"the donor suit {donor} is not in the game")
    code = u.get("code") or u.get("model")
    if not code:
        raise K.PackageError("the package names no suit code")
    if code in taken_codes(ev, data):
        raise K.PackageError(f"suit code {code} is already used (a game suit or one of the server's new suits)")
    model = u.get("model")
    if model and model in taken_models(ev, data):
        raise K.PackageError(f"model {model} is already worn by a suit: importing would change that suit's look")
    if model and not any(f.startswith(f"unit/ms/{model}/{model}_Mdl.bin") for f in files):
        raise K.PackageError(f"the package names model {model} but has no unit/ms/{model}/{model}_Mdl.bin")
    p.code, p.model = code, model
    levels = int(u.get("levels", 1))
    nu = {"code": code, "from": donor, "levels": levels}
    for k in ("name", "brief", "palette", "emissive"):
        if u.get(k):
            nu[k] = copy.deepcopy(u[k])
    look = {}
    if model:
        look["ユニットモデル"] = model
    if u.get("bank"):
        look["ユニットアニメ"] = u["bank"]
    if look:
        nu["look"] = look
    # Unit Changes rows: stats per level, skills, and the loadout on Lv1
    lh = data.header("unit_param.bin", "LEVEL")
    skill_rows = {r[0]: i for i, r in enumerate(data.rows("skill_param.bin", "UNIQUE")) if isinstance(r[0], str)}
    wcodes = {r[0] for r in data.rows("weapon_param.bin", "UNIQUE")} | {w["code"] for w in ev.get("newWeapons", [])}
    rows = []
    for lv in range(1, levels + 1):
        cells, unique = {}, {}
        for name, v in (u.get("stats") or {}).get(str(lv), {}).items():
            table, col, conv = UP.STATS[name]
            gv = conv[0](v) if conv else v
            (cells if table == "LEVEL" else unique)[col] = gv
        sk = (u.get("skills") or {}).get(str(lv))
        if sk is not None:
            slots = [str(i) for i in range(16)]
            if any(s not in lh for s in slots):
                raise K.PackageError("this game's suit table has no skill slots 0-15")
            for i, s in enumerate(slots):
                if i < len(sk):
                    if sk[i] not in skill_rows:
                        raise K.PackageError(f"unknown skill {sk[i]}")
                    cells[s] = skill_rows[sk[i]]
                else:
                    cells[s] = 0
        row = {"code": code, "level": lv}
        if cells:
            row["level_cells"] = cells
        if unique and lv == 1:
            row["unique_cells"] = unique
        elif unique:
            p.notes.append(f"Lv{lv}: suit-wide stats ({', '.join(unique)}) are taken from Lv1 only")
        if lv == 1 and u.get("weapons"):
            row["equip"] = equip(u["weapons"], donor, data, wcodes)
        if len(row) > 2:
            rows.append(row)
    p.ev = copy.deepcopy(ev)
    p.ev.setdefault("newUnits", []).append(nu)
    p.ev.setdefault("units", []).extend(rows)
    before = {k: ev.get(k, []) for k in SECTIONS}
    after = {k: p.ev.get(k, []) for k in SECTIONS}
    p.changes = K.diff(before, after)
    p.files = dict(files)
    return p


def equip(weapons, donor, data, wcodes):
    """events units "equip" for a loadout of game weapon codes; the donor's shields, IK helpers and actions stay"""
    for c in weapons.get("main", []) + weapons.get("melee", []) + weapons.get("sub", []):
        if c not in wcodes:
            raise K.PackageError(f"unknown weapon {c}")
    wrows = [r[0] for r in data.rows("weapon_param.bin", "UNIQUE")]
    uid = [r[0] for r in data.rows("unit_param.bin", "UNIQUE")].index(donor)
    keep = []
    for r in data.rows("weapon_equip_param.bin", "UNIQUE"):
        if r[0] == uid:
            for k in range(16):
                wid, lv, link = r[1 + 3 * k:4 + 3 * k]
                if wid and wrows[wid].startswith(HELPERS):
                    keep.append([wrows[wid], lv, wrows[link] if link else ""])
    main, melee, sub = weapons.get("main"), weapons.get("melee"), weapons.get("sub", [])
    out = {}
    if main:
        out["main"] = [[c, 0] for c in main]
    if melee:
        out["melee"] = [[c, 0] for c in melee]
    usable = list(dict.fromkeys((main or []) + (melee or []) + sub))
    shields = [k for k in keep if k[0].startswith("sh_")]
    rest = [k for k in keep if not k[0].startswith("sh_")]
    out["all"] = [[c, 0, ""] for c in usable] + shields + rest
    if len(out["all"]) > 16:
        raise K.PackageError(f"{len(out['all'])} weapons with the donor's helpers: a suit carries at most 16")
    return out
