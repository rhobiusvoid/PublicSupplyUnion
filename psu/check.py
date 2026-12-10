"""psu check: look over a unit's built files and the server's patched tables, and explain problems in plain words.

Each check comes from a Scopedog lesson (docs/DESIGN.md section 1). Findings have a level:
  problem   the game will misbehave (wrong clip, garbage texture, ignored table row)
  warning   probably not what you meant
  note      worth knowing
"""
import json
import os

from . import catalogue as K, config, fcmd, melee, model as M, tables
from .containers import cpk, fpk
from .motion.bank import Bank, bank_path, clip_key


class Report:
    def __init__(self):
        self.items = []

    def add(self, level, topic, text, details=()):
        self.items.append((level, topic, text, list(details)))

    def counts(self):
        return {lv: sum(1 for i in self.items if i[0] == lv) for lv in ("problem", "warning", "note")}

    def text(self, max_details=12):
        out = []
        for level in ("problem", "warning", "note"):
            for lv, topic, text, details in self.items:
                if lv != level:
                    continue
                out.append(f"[{level.upper()}] {topic}: {text}")
                out += [f"      {d}" for d in details[:max_details]]
                if len(details) > max_details:
                    out.append(f"      ... and {len(details) - max_details} more")
        c = self.counts()
        out.append(f"{c['problem']} problems, {c['warning']} warnings, {c['note']} notes")
        return "\n".join(out)


# ---------------------------------------------------------------- donor banks
def _bank_index(archive):
    """{stock bank: sorted clip keys}, cached per game.cpk"""
    st = os.stat(archive.cpk_path)
    p = os.path.join(config.cache_dir(), f"bank_clips_{st.st_size}_{int(st.st_mtime)}.json")
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        pass
    out = {}
    for path in archive.names(prefix="unit/ms/cmn_anim/", suffix="_anim.fpk"):
        name = path.split("/")[-1][:-len("_anim.fpk")]
        out[name] = sorted(clip_key(n) for n in fpk.read(archive.read_stock(path)).names() if K.parse(n))
    with open(p, "w", encoding="utf-8") as f:
        json.dump(out, f)
    return out


def guess_donor(bank, archive):
    """The stock bank this one was made from: the same name if it is a stock bank, else the one sharing the most
    clip names (ties: the larger)."""
    idx = _bank_index(archive)
    if bank.name in idx:
        return bank.name
    keys = {clip_key(n) for n in bank.clip_names()}
    return max(idx, key=lambda b: (len(keys & set(idx[b])), len(idx[b])))


# ---------------------------------------------------------------- motion checks
def check_bank(rep, bank, donor_bank, fc=None, donor_fc=None):
    topic = f"motions {bank.name}"
    keys = {clip_key(n) for n in bank.clip_names()}
    dkeys = {clip_key(n) for n in donor_bank.clip_names()}
    parsed = {k: K.parse(k) for k in keys}

    # lesson 1/2: the game silently plays something else for a clip it cannot find
    missing = sorted(dkeys - keys)
    if missing:
        by_set = {}
        for k in missing:
            p = K.parse(k)
            by_set.setdefault(p["set"] if p else "?", []).append(k)
        rep.add("warning", topic,
                f"{len(missing)} clips that {donor_bank.name} has are missing here: when the game asks for one it "
                "silently plays another",
                [f"{s} ({'space' if s.endswith('1') else 'ground'} set, stance {s[0]}): {len(v)} missing, "
                 f"e.g. {v[0]} = {K.describe(v[0])}" for s, v in sorted(by_set.items())])
    extra = sorted(keys - dkeys)
    if extra:
        rep.add("note", topic, f"{len(extra)} clips that {donor_bank.name} does not have (new or renamed)",
                [f"{k} = {K.describe(k)}" for k in extra])

    # loop twins: no stock bank has both _?l and _?n of one clip (checked on 60 banks)
    twins = sorted(k for k in keys if k.endswith("l") and k[:-1] + "n" in keys)
    if twins:
        rep.add("problem", topic,
                "both the looping and the one-shot version of a clip are present (no stock bank has that): the game "
                "may pick either, e.g. a space idle over a ground one", [f"{k} and {k[:-1]}n" for k in twins])

    # space/ground mix within one action: a copied ground set next to leftover space clips of the same group
    mixed = []
    for k, p in parsed.items():
        if p and p["mode"] == 0:
            other = k[:1] + "1" + k[2:]
            if other in keys and p["looping"] != parsed[other]["looping"] and p["action"] == "base":
                mixed.append(f"{k} ({'looping' if p['looping'] else 'one-shot'}) vs {other}")
    if mixed:
        rep.add("note", topic, "ground and space idles differ in looping (normal for stock suits; listed so you can "
                "check which one a form uses)", mixed)

    # masks and clip structure
    masks = set(bank.masks.keys())
    no_mask = sorted(keys - masks)
    if no_mask:
        rep.add("problem", topic, "clips without a has_anim entry: the game does not know they exist", no_mask)
    stale = sorted(masks - keys)
    if stale:
        rep.add("warning", topic, "has_anim entries for clips that are not in the bank", stale)
    bad = []
    for n in bank.clip_names():
        c = bank.clip(n)
        if len(c.bone_map) != bank.skeleton.n:
            bad.append(f"{n}: made for {len(c.bone_map)} bones, the skeleton has {bank.skeleton.n}")
        elif not c.length >= 0:  # 0 is normal (static poses: 121 of zk2_00's stock clips)
            bad.append(f"{n}: length {c.length}")
        else:
            wrong = [bank.skeleton.names[i] for i in c.bones() if c.track_of(i).parent != bank.skeleton.parent[i]]
            if wrong:
                bad.append(f"{n}: tracks with the wrong parent bone: {', '.join(wrong[:4])}")
    if bad:
        rep.add("problem", topic, "clips that do not fit the bank's skeleton", bad)

    # lesson 6: effects and sounds come from the model's command file, by clip name
    if fc is not None:
        tabs = set(fc.index)
        if donor_fc is not None:  # most stock clips have no commands (zk2_00: 1,668 of 2,405); compare with the donor
            silent = sorted(k for k in keys if k not in tabs and k in donor_fc.index)
            if silent:
                rep.add("warning", topic, "clips the donor suit gives sounds or effects, but this unit's command "
                        "file does not: they play silently here", [f"{k} = {K.describe(k)}" for k in silent])
        melee_fx = []
        for k in sorted(keys & tabs):
            p = parsed.get(k)
            if p and p["stance"] == "x" and p["action"] in ("atck", "dfnd", "tckl"):
                fx = sorted({s for cid, e in fc.tables[fc.index[k]][1] if cid in (91, 50)
                             for s in fc.strings_of(cid, e).values()})
                if fx:
                    melee_fx.append(f"{k}: {', '.join(fx[:6])}")
        if melee_fx:
            rep.add("note", topic, "effects and sounds the melee clips trigger (check they suit your weapon: borrowed "
                    "clips keep their donor's names here)", melee_fx)


# ---------------------------------------------------------------- model checks
def check_model(rep, name, mdl, vtx, tex=None):
    topic = f"model {name}"
    try:
        m = M.Model(mdl, vtx)
    except Exception as e:  # noqa: BLE001 - report, don't crash
        rep.add("problem", topic, f"the model does not parse: {e}")
        return
    if len(vtx) != int.from_bytes(mdl[0x1C:0x20], "little"):
        rep.add("problem", topic, f"the model says its vertex file is {int.from_bytes(mdl[0x1C:0x20], 'little')} "
                f"bytes, it is {len(vtx)}")
    probe = M.Model(mdl, vtx)
    probe.relayout()
    if probe.to_bytes() != m.to_bytes():
        rep.add("warning", topic, "vertex data is not packed the way the game packs its own models (some built "
                "guns did not show until it was): rebuild with relayout")
    if tex is not None:  # lesson 3
        dds = set(M.dds_entries(tex))
        bad = [f"record {i}: offset {o:#x}, size {s:#x}" for i, (o, s) in enumerate(m.texture_table())
               if s and (o, s) not in dds and s >= 0x200]
        if bad:
            rep.add("problem", topic, "the texture table points at places that are not textures in its _Tex.bin "
                    "(white, black or garbage textures that change between loads)", bad)
    off = []
    for sm in m.submeshes:
        if not sm.vert_count or not sm.tri_count:
            continue
        g = m.geometry(sm)
        lo, hi = g["positions"].min(0), g["positions"].max(0)
        box = sm.aabb
        if max(abs(lo[0] - box[0]), abs(hi[0] - box[1]), abs(lo[1] - box[2]), abs(hi[1] - box[3]),
               abs(lo[2] - box[4]), abs(hi[2] - box[5])) > 0.05:
            off.append(f"submesh {sm.index}")
        if g["triangles"].max() >= sm.vert_count:
            rep.add("problem", topic, f"submesh {sm.index} has triangles pointing past its vertices")
    if off:
        rep.add("warning", topic, "bounding boxes that do not match their vertices (the game may cull the part "
                "while it is on screen)", off)


# ---------------------------------------------------------------- table checks
def check_tables(rep, patch, units):
    w = tables.read(patch.read("weapon_param.bin"))
    inf = w["INFIGHT"]
    nums = [r[0] for r in inf.rows]
    if nums != sorted(nums):  # lesson 5
        at = next(i for i in range(1, len(nums)) if nums[i] < nums[i - 1])
        rep.add("problem", "tables weapon_param INFIGHT", "melee rows are not sorted by 格闘番号: the game stops "
                f"reading at the first one out of order (row {at})")
    # lesson 4: a direction block reading an arc row that other suits read with the other type
    users = {}
    for r in inf.rows:
        for k in range(4):
            users.setdefault((r[21 + 5 * k], r[22 + 5 * k]), set()).add(r[1])
    ut = tables.read(patch.read("unit_param.bin"))["UNIQUE"]
    for code in units:
        ui = next((i for i, r in enumerate(ut.rows) if r[0] == code), None)
        if ui is None:
            rep.add("warning", f"tables {code}", "the unit is not in unit_param")
            continue
        rows = [r for r in inf.rows if r[1] == ui]
        if not rows:
            rep.add("note", f"melee {code}", "no melee rows (weapon_param INFIGHT)")
        for r in rows:
            for k, d in enumerate(melee.DIRECTIONS):
                typ, arc = r[21 + 5 * k], r[22 + 5 * k]
                other = users.get((1 - typ, arc), set()) - {ui}
                mine = users.get((typ, arc), set()) - {ui}
                if other and not mine:
                    rep.add("warning", f"melee {code} #{r[0]} {d}",
                            f"reads {'SLASH' if typ == 0 else 'STRIKE'} row {arc}, which other suits only use as a "
                            f"{'STRIKE' if typ == 0 else 'SLASH'} row: probably the wrong type (the pile bunker "
                            "did axe swings this way)")


# ---------------------------------------------------------------- the whole unit
def run(mod_dir, units=(), patch_path=None, archive=None):
    """mod_dir: the delivered files, laid out like the game's (unit/ms/..., weapon/ms/...)."""
    archive = archive or cpk.game()
    rep = Report()

    def local(path):
        p = os.path.join(mod_dir, path)
        if not os.path.isfile(p):
            return None
        with open(p, "rb") as f:
            return f.read()

    def read(path):
        b = local(path)
        return b if b is not None else (archive.read_stock(path) if path in archive.index() else None)

    patch = cpk.PatchArchive(patch_path) if patch_path else None
    banks, models = set(), set()
    if patch is not None and units:
        view = tables.read(patch.read("unit_view_param.bin"))["UNIQUE"]
        from .suits import fnv1
        for code in units:
            v = next((r for r in view.rows if r[0] == fnv1(code)), None)
            if v is None:
                rep.add("problem", f"unit {code}", "no unit_view_param row")
                continue
            models.add(v[view.col("ユニットモデル")])
            banks.add(v[view.col("ユニットアニメ")])
    root = os.path.join(mod_dir, "unit", "ms", "cmn_anim")
    if not banks and os.path.isdir(root):
        banks = {f[:-len("_anim.fpk")] for f in os.listdir(root) if f.endswith("_anim.fpk")}
    for bname in sorted(banks):
        b = read(bank_path(bname))
        if b is None:
            rep.add("problem", f"motions {bname}", "the bank is neither delivered nor in the game")
            continue
        bank = Bank.parse(bname, b)
        donor = guess_donor(bank, archive)
        dbank = Bank.parse(donor, archive.read_stock(bank_path(donor))) if donor != bname or local(bank_path(bname)) else bank
        rep.add("note", f"motions {bname}", f"compared with stock bank {donor}")
        fc = donor_fc = None
        for mname in sorted(models):
            raw = read(f"unit/ms/{mname}/{mname}_fcmd.fcmd")
            if raw:
                fc = fcmd.read(raw)
        if patch is not None:
            from .suits import catalogue
            cands = sorted({e["model"] for e in catalogue(patch, archive) if e["bank"] == donor
                            and f"unit/ms/{e['model']}/{e['model']}_fcmd.fcmd" in archive})
            mine = set(fc.index) if fc else set()
            best = None
            for cm in cands:  # the stock suit whose command file is most like this one's
                cf = fcmd.read(archive.read_stock(f"unit/ms/{cm}/{cm}_fcmd.fcmd"))
                score = len(mine & set(cf.index))
                if best is None or score > best[0]:
                    best = (score, cm, cf)
            if best:
                dm, donor_fc = best[1], best[2]
                rep.add("note", f"motions {bname}", f"effect commands compared with stock model {dm}")
        check_bank(rep, bank, dbank, fc, donor_fc)
    for base in ("unit/ms", "weapon/ms"):
        d = os.path.join(mod_dir, *base.split("/"))
        if not os.path.isdir(d):
            continue
        for name in sorted(os.listdir(d)):
            mdl = local(f"{base}/{name}/{name}_Mdl.bin")
            if mdl is None:
                continue
            check_model(rep, name, mdl, read(f"{base}/{name}/{name}_Vtx.bin") or b"",
                        read(f"{base}/{name}/{name}_Tex.bin"))
    for kind in ("unit", "weapon"):
        d = os.path.join(mod_dir, "color_change", "bfcc", kind)
        if os.path.isdir(d):
            for f in sorted(os.listdir(d)):
                if f.endswith("_bfcc.fpk"):
                    check_paint_pack(rep, f[:-len("_bfcc.fpk")], local(f"color_change/bfcc/{kind}/{f}"))
    if patch is not None:
        check_tables(rep, patch, units)
    return rep


def check_paint_pack(rep, model, raw):
    """color_change/bfcc/<kind>/<model>_bfcc.fpk: its binding names sets that exist, images decode, sizes agree"""
    from . import dds
    from .containers import fpk
    topic = f"paint pack {model}"
    try:
        p = fpk.read(raw)
    except ValueError as e:
        rep.add("problem", topic, f"the pack does not parse: {e}")
        return
    names = p.names()
    if not names or not names[0].endswith("_model.bfccbin"):
        rep.add("problem", topic, "the first member must be <model>_model.bfccbin (the game reads the binding "
                "first)")
        return
    b = p[names[0]]
    n = int.from_bytes(b[:4], "little")
    if len(b) != 4 + 3 * n:
        rep.add("problem", topic, f"the binding is {len(b)} bytes; {n} materials need {4 + 3 * n}")
        return
    stem = names[0][:-len("_model.bfccbin")]
    if stem != model:
        rep.add("problem", topic, f"its members are named {stem}_..., the model is {model}: the game finds no "
                "paint textures (rename them with the model)")
    for k in range(n):
        s = f"{b[5 + 2 * k]:02d}"
        sizes, bad = {}, []
        for role in ("col", "gloss", "chg_n2"):
            m = f"{stem}_{s}_{role}.DDS"
            if m not in p:
                bad.append(f"{m} is missing")
                continue
            try:
                w, h, fmt, _ = dds.info(p[m])
                if len(p[m]) < dds.size_of(p[m]):
                    bad.append(f"{m} is cut short")
                sizes[role] = (w, h, fmt)
            except ValueError as e:
                bad.append(f"{m}: {e}")
        if bad:
            rep.add("problem", topic, f"texture set {s}: images missing or broken (black or garbage paint)", bad)
        want = {"col": b"DXT5", "gloss": b"DXT5", "chg_n2": b"RGBA"}
        odd = [f"{r}: {f.decode()}, the game uses {want[r].decode()}" for r, (_, _, f) in sizes.items() if f != want[r]]
        if odd:
            rep.add("warning", topic, f"texture set {s}: formats the game's own sets don't use", odd)
        if len({(w, h) for w, h, _ in sizes.values()}) > 1:
            rep.add("warning", topic, f"texture set {s}: its images differ in size (the game's own sets never do; "
                    "untested in game)", [f"{r}: {w}x{h}" for r, (w, h, _) in sizes.items()])
