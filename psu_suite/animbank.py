"""animbank.py - copy body motions from one suit's animation bank to another's (retargeted by bone name).

A suit's motions live in game.cpk unit/ms/cmn_anim/<bank>_anim.fpk (bank = unit_view_param ユニットアニメ, e.g. Pixy
ms_016, Efreet Nacht ms_056). Clip names are <category letter><0|1>_<action>_<dir><n>_<un|ln>_anim.bin; the letter is
the weapon's アニメカテゴリ (a=0 ... k=10, o=14, q=16, x=23), un = upper body, ln = lower body. A weapon whose category
has no clips in the suit's bank plays no motion (why the Pixy's Cold Kunai did nothing).

Formats (all little-endian, found 2026-12-08):
  FPK      "FPK\\0", u32 count, u32 0x10, u32 data start; entries of 0x50: name[0x40], u32 offset (from data start),
           u32 size, u32 size padded to 16, u32 0. Entries sorted by name.
  _skel    "BFSKELH"; 0x30 u64 name block, 0x38 u64 parent table (s16 per bone), 0x40 u32 bone count; bone records
           of 0x60 from 0x90 (local matrix at +0x20, translation in its last row at +0x50). Name block: "STROS"
           header, u64 +0x20 strings start, u64 +0x28 a sorted table of (u32 string offset, u32 bone); strings are
           stored byte-reversed in 8-byte words.
  _anim    "BFANIMH"; 0x18 u64 file size, 0x28 u64 track records, 0x30 u64 key data, 0x40 u32 bone count, 0x44 u32
           track count; 0x90 one u16 per skeleton bone: track index (low 13 bits, 0x1fff = none) + flags (0x2000
           keyed, 0x4000 ...). Track record (0x50): u32 flags, u16 parent bone (root 0xffff), u16 0, rotation xyz (degrees), translation
           xyz, scale xyz, pad, 8 x (u16 key start, u16 key count) into the key data (slots 0-2 rotation, 3-5
           translation, 6-7 more). Key data offsets are relative, so tracks and data move freely.
  key data (2026-12-09, from ms_001 a0_walk_fa0_ll): each track slot (u16 start in 16-byte units from the key data,
           u16 count) is one scalar curve of 6-byte keys: u16 frame, half value, half slope (Hermite). Used slots:
           0, 1 on rotating bones (flags 0xffe00000; values in degrees, the record's rotation is the rest), 2, 3, 4 =
           translation x, y, z (flags 0xff600000, e.g. leftlegvector / rightlegvector / jointroot). Rotation tracks
           only ever use slots 0 and 1 (how a third axis is stored: unknown). The legs are IK: the leg-vector
           targets carry the walk, the leg bones barely rotate. Track flags low bits sometimes 0x201 / 0x804 / 0xe07.
  _has_anim an inner FPK ("FPK\\0", u32 0, u32 count, u32 entry start, u32 data start; entries of 0x28: name[0x20],
           u32 offset, u32 size) with 0x100 bytes per clip: one channel-mask byte per bone (0x02 rotation, 0x04/08/10
           translation x/y/z). Nearly every clip shares one of 2-3 masks.

Retargeting: every target bone gets the source track of the bone with the same name (none: no track, the bone
keeps its pose); the track's parent is the target's; a translation that the clip does not animate takes the target
skeleton's own bind translation, so the receiving suit keeps its proportions. Bones the target lacks are dropped.

    python tools/animbank.py list efn_00                          # categories / clips in a suit's bank
    python tools/animbank.py copy efn_00 pxy_00 k <out.fpk>       # copy every k* clip (k0_, k1_), write the bank
Delivery: upsteam002/unit/ms/cmn_anim/<bank>_anim.fpk through the launcher (newweapons.wanted, events.json
animCopies). UNTESTED in game: whether the game reads banks from upsteam002, and how the retargeted clips look.
"""
import json
import os
import struct
import sys

from .workspace import TOOLS as ROOT_TOOLS

from . import gamecpk as G

CATEGORY_LETTERS = "abcdefghijklmnopqrstuvwx"  # アニメカテゴリ 0 = a ... 23 = x


def bank_path(bank):
    return f"unit/ms/cmn_anim/{bank}_anim.fpk"


# ---------------------------------------------------------------- FPK
def fpk_read(b):
    assert b[:4] == b"FPK\0", "not an FPK"
    n, hsz, dstart = struct.unpack_from("<III", b, 4)
    out = {}
    for i in range(n):
        o = 0x10 + i * 0x50
        name = b[o:o + 0x40].split(b"\0")[0].decode()
        off, size = struct.unpack_from("<II", b, o + 0x40)
        out[name] = b[dstart + off:dstart + off + size]
    return out


def fpk_write(files, keep_order=False, align=16):
    """keep_order: entries in the dict's order (paint packs: <model>_model.bfccbin must stay first, the game
    seems to read it as entry 0: viewing the Scopedog with a re-sorted pack crashed the game in a memmove,
    2026-12-09); align: entry and data-start alignment
    (paint packs use 0x100)."""
    names = list(files) if keep_order else sorted(files, key=str.upper)  # unit_defcol.fpk: gm__00 after gmg_00
    dstart = (0x10 + 0x50 * len(names) + align - 1) & ~(align - 1)
    head, data = bytearray(b"FPK\0" + struct.pack("<III", len(names), 0x10, dstart)), bytearray()
    for n in names:
        b = files[n]
        padded = (len(b) + align - 1) & ~(align - 1)
        ent = n.encode().ljust(0x40, b"\0")
        assert len(ent) == 0x40, n
        head += ent + struct.pack("<IIII", len(data), len(b), padded, 0)
        data += b + bytes(padded - len(b))
    return bytes(head.ljust(dstart, b"\0") + data)


def has_anim_read(b):
    n, eo, do = struct.unpack_from("<III", b, 8)
    out = []
    for i in range(n):
        o = eo + i * 0x28
        name = b[o:o + 0x20].split(b"\0")[0].decode()
        off, size = struct.unpack_from("<II", b, o + 0x20)
        out.append((name, b[do + off:do + off + size]))
    return out


def has_anim_write(entries):
    """entries [(name, 0x100 bytes)] in the order given (the game's files keep names sorted, '' last)."""
    eo = 0x14
    do = eo + 0x28 * len(entries)
    head, data = bytearray(b"FPK\0" + struct.pack("<IIII", 0, len(entries), eo, do)), bytearray()
    for name, d in entries:
        head += name.encode().ljust(0x20, b"\0") + struct.pack("<II", len(data) if d else 0, len(d))
        data += d
    return bytes(head + data)


# ---------------------------------------------------------------- skeleton
class Skel:
    def __init__(self, b):
        assert b[:7] == b"BFSKELH", "not a skeleton"
        self.n = nb = struct.unpack_from("<I", b, 0x40)[0]
        po = struct.unpack_from("<Q", b, 0x38)[0]
        self.parent = list(struct.unpack_from(f"<{nb}h", b, po))
        so = struct.unpack_from("<Q", b, 0x30)[0]
        start = so + struct.unpack_from("<Q", b, so + 0x20)[0]
        tab = so + struct.unpack_from("<Q", b, so + 0x28)[0]
        self.names = [None] * nb
        for i in range(nb):
            off, bone = struct.unpack_from("<II", b, tab + 8 * i)
            o, s = start + off, b""
            while True:
                w = b[o:o + 8][::-1]
                if b"\0" in w:
                    s += w.split(b"\0")[0]
                    break
                s, o = s + w, o + 8
            self.names[bone] = s.decode()
        # a name can repeat (Marasai: Root|Root ...): bones are matched by (name, n-th time it appears)
        self.key, seen = [], {}
        for n in self.names:
            k = n.split("|")[0].lower()  # some skeletons store Maya paths: "Ef_muzzle_00|Root|...|Ef_muzzle_00"
            self.key.append((k, seen.get(k, 0)))
            seen[k] = seen.get(k, 0) + 1
        self.index = {k: i for i, k in enumerate(self.key)}
        self.bind_t = [struct.unpack_from("<3f", b, 0x90 + 0x60 * i + 0x50) for i in range(nb)]


# ---------------------------------------------------------------- clips
POSED = ("jointroot", "leftlegvector", "rightlegvector")
"""Bones whose STATIC clip translation is part of the pose, not a length: JointRoot is the hip height (ms_001 idle
10.46, kneeling a0_crch_fa1 / a0_rest_fa1 6.53, skeleton 11.7), the LegVectors the leg IK targets. A copy or a
built model's new joints scale these with the bone (posed_ratio) instead of setting the skeleton's value: set, every
kneel and pilot-out clip of the Scopedog held the standing hip height and floated (2026-12-13)."""


def posed_ratio(new, old):
    import math
    n, o = math.sqrt(sum(v * v for v in new)), math.sqrt(sum(v * v for v in old))
    return n / o if o > 1e-6 else 1.0


def retarget(clip, src, dst, keep_lengths=True):
    """A clip made for skeleton src, rebuilt for skeleton dst."""
    assert clip[:7] == b"BFANIMH", "not a clip"
    nb, nt = struct.unpack_from("<II", clip, 0x40)
    assert nb == src.n, f"clip has {nb} bones, skeleton {src.n}"
    to, do = struct.unpack_from("<QQ", clip, 0x28)
    assert do == to + 0x50 * nt
    bmap = struct.unpack_from(f"<{nb}H", clip, 0x90)
    tracks, newmap = [], []
    for j in range(dst.n):
        i = src.index.get(dst.key[j])
        e = bmap[i] if i is not None else 0x1FFF
        t = e & 0x1FFF
        if t == 0x1FFF or t >= nt:
            newmap.append(0x1FFF)
            continue
        rec = bytearray(clip[to + 0x50 * t:to + 0x50 * (t + 1)])
        struct.pack_into("<H", rec, 4, dst.parent[j] & 0xFFFF)  # u16 parent (root: 0xffff), u16 0
        keys = struct.unpack_from("<16H", rec, 0x30)
        if keep_lengths and not any(keys[2 * s + 1] for s in (3, 4, 5)):
            if dst.key[j][0] in POSED:  # the clip's own pose (hip height...), to the receiving skeleton's size
                r = posed_ratio(dst.bind_t[j], src.bind_t[i])
                struct.pack_into("<3f", rec, 20, *(v * r for v in struct.unpack_from("<3f", rec, 20)))
            else:
                struct.pack_into("<3f", rec, 20, *dst.bind_t[j])
        newmap.append((e & ~0x1FFF) | len(tracks))
        tracks.append(bytes(rec))
    hdr = bytearray(clip[:0x90])
    mapb = struct.pack(f"<{dst.n}H", *newmap)
    nto = (0x90 + len(mapb) + 15) & ~15
    ndo = nto + 0x50 * len(tracks)
    out = hdr + mapb + bytes(nto - 0x90 - len(mapb)) + b"".join(tracks) + clip[do:]
    struct.pack_into("<Q", out, 0x18, len(out))
    struct.pack_into("<QQ", out, 0x28, nto, ndo)
    struct.pack_into("<II", out, 0x40, dst.n, len(tracks))
    return bytes(out)


_DATA = []


def bank_of(unit, data=None, new_units=None):
    """unit code -> bank name (unit_view_param UNIQUE ユニットアニメ, keyed by fnv1(code)). new_units: events.json
    newUnits, for a new suit (its look's ユニットアニメ, else its donor's bank)."""
    for u in new_units or ():
        if u.get("code") == unit:
            return (u.get("look") or {}).get("ユニットアニメ") or bank_of(u["from"], data)
    from . import columns as C
    from . import suite_data
    if data is None:
        if not _DATA:
            _DATA.append(suite_data.PatchData())
        data = _DATA[0]
    d = data
    h = d.header("unit_view_param.bin", "UNIQUE")
    col = h.index("ユニットアニメ")
    for r in d.rows("unit_view_param.bin", "UNIQUE"):
        if r[0] == C.fnv1(unit):
            return r[col]
    raise ValueError(f"{unit}: no animation bank")


def is_clip(name):
    return name.endswith("_anim.bin") and not name.endswith("_has_anim.bin")


def clip_names(bank_files, prefixes):
    return sorted(n for n in bank_files if is_clip(n) and n.startswith(tuple(prefixes)))


def copy_clips(dst_bank, src_bank, prefixes, keep_lengths=True, replace=False, rename=None, supersede=False):
    """dst/src: {name: bytes} of the two banks. -> (new dst bank files, copied names, skipped names).
    rename {source prefix: target prefix}: store a clip under another name, e.g. one suit's counter
    x0_dfnd_fj (its melee weapon's anim type j) as x0_dfnd_fc for a suit whose melee weapon has anim type c.
    supersede: a copied clip also removes the target's clip of the same base and body half that differs only in
    looping (copying a ground idle a?_base_fa0_ln over the space set drops the space a?_base_fa0_ll, so the game
    can't pick the old one)."""
    sb, db = src_bank, dict(dst_bank)
    sname = next(n for n in sb if n.endswith("_skel.bin"))
    dname = next(n for n in db if n.endswith("_skel.bin"))
    hname = next(n for n in db if n.endswith("_has_anim.bin"))
    shname = next(n for n in sb if n.endswith("_has_anim.bin"))
    src, dst = Skel(sb[sname]), Skel(db[dname])
    smask = dict(has_anim_read(sb[shname]))
    dmask_list = has_anim_read(db[hname])
    dmask = dict(dmask_list)
    copied, skipped = [], []
    for sn in clip_names(sb, prefixes):
        n = next((t + sn[len(f):] for f, t in (rename or {}).items() if sn.startswith(f)), sn)
        if n in db and not replace:
            skipped.append(n)
            continue
        db[n] = retarget(sb[sn], src, dst, keep_lengths)
        key, skey = n[:-len("_anim.bin")], sn[:-len("_anim.bin")]
        if supersede and len(key) > 3 and key[-3] == "_" and key[-2] in "ul" and key[-1] in "ln":
            other = key[:-1] + ("n" if key[-1] == "l" else "l")
            if other + "_anim.bin" in db and other + "_anim.bin" not in copied:
                del db[other + "_anim.bin"]
                dmask.pop(other, None)
                dmask_list = [e for e in dmask_list if e[0] != other]
        # the target mask: the one the target uses for a clip that shares the source clip's mask
        twin = next((k for k, v in smask.items() if v == smask.get(skey) and k in dmask and k != key), None)
        mask = dmask[twin] if twin else next(iter(dmask.values()))
        if key not in dmask:
            dmask_list.append((key, mask))
        dmask[key] = mask
        copied.append(n)
    empty = [e for e in dmask_list if e[0] == ""]
    named = sorted(((k, dmask[k]) for k, _ in dmask_list if k), key=lambda e: e[0])
    db[hname] = has_anim_write(named + empty)
    return db, copied, skipped


def drop_clips(bank_files, names):
    """bank {name: bytes} without the clips named (bases with half, e.g. a1_chng_fa0_ln) -> (files, dropped).
    For a seeded bank's leftovers the game would otherwise pick: the Zaku seed's ?1_ set is its SPACE set, and a
    form's ?1_ clip with no ground twin (a1_chng_fa0_ln: a0 has no lower half) plays the space pose (12-15)."""
    db = dict(bank_files)
    hname = next(n for n in db if n.endswith("_has_anim.bin"))
    lst = has_anim_read(db[hname])
    gone = [n for n in names if n + "_anim.bin" in db]
    for n in gone:
        del db[n + "_anim.bin"]
    db[hname] = has_anim_write([e for e in lst if e[0] not in gone])
    return db, gone


def transplant(src_unit, dst_unit, prefixes, idx=None, keep_lengths=True, base=None):
    """-> (bank name, new bank .fpk bytes, copied, skipped). base: the target bank's files to add to (default the
    game's own)."""
    idx = idx or G.index()
    sbank, dbank = bank_of(src_unit), bank_of(dst_unit)
    sb = fpk_read(G.read(bank_path(sbank), idx=idx, overrides=False))
    db = base or fpk_read(G.read(bank_path(dbank), idx=idx, overrides=False))
    db, copied, skipped = copy_clips(db, sb, prefixes, keep_lengths)
    return dbank, fpk_write(db), copied, skipped


def new_banks(new_units, idx, data=None):
    """{bank: donor bank} for the motion banks new suits name in look ユニットアニメ that the game does not have
    (a suit's own bank, so its motions can change without touching the donor's: ms_001 is shared by 27 suits)."""
    out = {}
    for u in new_units or ():
        b = (u.get("look") or {}).get("ユニットアニメ")
        if b and bank_path(b) not in idx:
            out.setdefault(b, bank_of(u["from"], data))
    return out


def seed_bank(bank, donor, idx):
    """A new bank's files: the donor bank's, with its <bank>_skel.bin / <bank>_has_anim.bin renamed."""
    f = fpk_read(G.read(bank_path(donor), idx=idx, overrides=False))
    return {(bank + n[len(donor):] if n.startswith(donor + "_") and not is_clip(n) else n): b for n, b in f.items()}


MODELS = os.path.join(os.path.dirname(ROOT_TOOLS), "data", "models")


LEGACY_PS2 = os.path.join(os.path.expanduser("~"), "Downloads", "VOTOMS PS2", "_extract")  # first unit's disc extract


def motion_source(spec):
    """A motionImports "source" -> a psu.motion.retarget Source.
      {"kind": "file", "path": "<motion file .npz>", "bone_map": {...}}: saved from Blender (PSU > Motions > Save
          motion file); a relative path is under the workspace's data/motions
      {"kind": "ps2", "pack": "<.atp>", "motions": "<.mpc>", "model": "a000.ymp", "bone_map": {...}}: a PS2 disc extract
      none: the first custom unit's PS2 extract (VOTOMS, ~/Downloads/VOTOMS PS2/_extract), its AT model and bone map"""
    spec = spec or {"kind": "ps2", "pack": os.path.join(LEGACY_PS2, "at", "000_0.atp"),
                    "motions": os.path.join(LEGACY_PS2, "motion", "at.mpc")}
    if spec.get("kind") == "ps2":
        from psu.motion.ps2 import Ps2Source
        return Ps2Source(spec["pack"], spec["motions"], model=spec.get("model", "a000.ymp"),
                         bone_map=spec.get("bone_map"))
    if spec.get("kind") == "file":
        from psu.motion.motionfile import MotionFile
        path = spec["path"] if os.path.isabs(spec["path"]) else os.path.join(os.path.dirname(ROOT_TOOLS), "data",
                                                                               "motions", spec["path"])
        return MotionFile(path, bone_map=spec.get("bone_map"))
    raise ValueError(f"motionImports source: unknown kind {spec.get('kind')!r} (file or ps2)")


def bank_joints(bank, new_units):
    """{bone name: local translation} for a new suit's own bank when its model was built outside the game with moved
    joints (data/models/<model>/joints.json, written by the model builder), else {}."""
    for u in new_units or ():
        look = u.get("look") or {}
        if look.get("ユニットアニメ") == bank and look.get("ユニットモデル"):
            p = os.path.join(MODELS, look["ユニットモデル"], "joints.json")
            if os.path.exists(p):
                return json.load(open(p, encoding="utf-8"))
    return {}


def clip_set_lengths(clip, lengths, ratios=None):
    """lengths {bone index: (x, y, z)}: those bones' static track translation (a track that animates translation
    keeps its keys). Clips never animate limb translations (ms_001: none of 2405 do) and their static values equal
    the skeleton's, so this gives the clip the skeleton's new lengths. ratios {bone index: factor}: POSED bones,
    whose static value is the clip's own (hip height), scaled by the factor instead."""
    ratios = ratios or {}
    if clip[:7] != b"BFANIMH":
        return clip
    b = bytearray(clip)
    nb, nt = struct.unpack_from("<II", b, 0x40)
    to = struct.unpack_from("<Q", b, 0x28)[0]
    bmap = struct.unpack_from(f"<{nb}H", b, 0x90)
    for i, t3 in lengths.items():
        t = bmap[i] & 0x1FFF if i < nb else 0x1FFF
        if t == 0x1FFF or t >= nt:
            continue
        o = to + 0x50 * t
        keys = struct.unpack_from("<16H", b, o + 0x30)
        if not any(keys[2 * s + 1] for s in (3, 4, 5)):
            if i in ratios:
                struct.pack_into("<3f", b, o + 20, *(v * ratios[i] for v in struct.unpack_from("<3f", b, o + 20)))
            else:
                struct.pack_into("<3f", b, o + 20, *t3)
    return bytes(b)


def clip_rebase(clip, shifts):
    """shifts {bone index: (dx, dy, dz)}: those bones' ANIMATED translation tracks moved by the shift. Such a track's
    keys are offsets from its rest value (a Zaku II shooting clip: rest = the weapon joint's offset, keys within a few
    hundredths), so moving the rest value moves the whole slide: a clip that slides a weapon joint about the donor's
    offset slides it about the built model's (the gun stays in the hand). Static tracks: clip_set_lengths."""
    if clip[:7] != b"BFANIMH" or not shifts:
        return clip
    b = bytearray(clip)
    nb, nt = struct.unpack_from("<II", b, 0x40)
    to = struct.unpack_from("<Q", b, 0x28)[0]
    bmap = struct.unpack_from(f"<{nb}H", b, 0x90)
    for i, d in shifts.items():
        t = bmap[i] & 0x1FFF if i < nb else 0x1FFF
        if t == 0x1FFF or t >= nt:
            continue
        o = to + 0x50 * t
        slots = struct.unpack_from("<16H", b, o + 0x30)
        if any(slots[2 * s + 1] for s in (3, 4, 5)):
            rest = struct.unpack_from("<3f", b, o + 20)
            struct.pack_into("<3f", b, o + 20, *(rest[k] + d[k] for k in range(3)))
    return bytes(b)


REBASE = ("RightWeapon", "LeftWeapon")  # joints whose clips slide them about their offset (the weapons in the hands)


def set_joints(files, joints, skel_files=None):
    """A bank's (or an aim pack's) files with these bones ({name: local translation}) moved: in the skeleton and in
    every clip. skel_files: the bank whose skeleton names the bones (an aim pack has none of its own)."""
    sname = next(n for n in (skel_files or files) if n.endswith("_skel.bin"))
    sb = (skel_files or files)[sname]
    sk = Skel(sb)
    lengths = {sk.index[(n.lower(), 0)]: tuple(t) for n, t in joints.items()
               if (n.lower(), 0) in sk.index}  # model-only nodes (effect points, extras) have no bone
    shifts = {}
    for n in REBASE:
        i = sk.index.get((n.lower(), 0))
        if i in lengths:
            old = struct.unpack_from("<3f", sb, 0x90 + 0x60 * i + 0x50)
            shifts[i] = tuple(lengths[i][k] - old[k] for k in range(3))
    ratios = {i: posed_ratio(t, struct.unpack_from("<3f", sb, 0x90 + 0x60 * i + 0x50)) for i, t in lengths.items()
              if sk.key[i][0] in POSED}
    out = {n: (clip_rebase(clip_set_lengths(c, lengths, ratios), shifts) if is_clip(n) else c)
           for n, c in files.items()}
    if skel_files is None:
        b = bytearray(sb)
        for i, t in lengths.items():
            struct.pack_into("<3f", b, 0x90 + 0x60 * i + 0x50, *t)
        out[sname] = bytes(b)
    return out


def clip_scale(clip, f, animated_only=False):
    """every translation of a clip (rest values, keys, slopes) times f: the clip for a suit f times the size.
    animated_only: only tracks that animate translation (a clip copied in with keep_lengths has the static ones at
    the receiving skeleton's lengths already). Keys are rewritten in place; a key run two curves share is scaled
    once."""
    if clip[:7] != b"BFANIMH" or f == 1.0:
        return clip
    b = bytearray(clip)
    nt = struct.unpack_from("<I", b, 0x44)[0]
    to, ko = struct.unpack_from("<2Q", b, 0x28)
    done = set()
    for t in range(nt):
        o = to + 0x50 * t
        flags = struct.unpack_from("<I", b, o)[0]
        slots = struct.unpack_from("<16H", b, o + 0x30)
        animated = any(slots[2 * s + 1] for s in (3, 4, 5))
        if animated_only and not animated:
            continue
        struct.pack_into("<3f", b, o + 20, *(v * f for v in struct.unpack_from("<3f", b, o + 20)))
        for s in (3, 4, 5):
            start, n = slots[2 * s], slots[2 * s + 1]
            if not n or start in done:
                continue
            done.add(start)
            k0 = ko + 16 * start
            if flags & (0x400 << s):
                for i in range(n):
                    fr, v, m = struct.unpack_from("<3f", b, k0 + 12 * i)
                    struct.pack_into("<3f", b, k0 + 12 * i, fr, v * f, m * f)
            else:
                for i in range(n):
                    fr, v, m = struct.unpack_from("<H2e", b, k0 + 6 * i)
                    struct.pack_into("<H2e", b, k0 + 6 * i, fr, v * f, m * f)
    return bytes(b)


def scale_bank(files, f):
    """a bank's files for a suit f times the size: skeleton bind translations and every clip's translations"""
    out = {n: clip_scale(c, f) if is_clip(n) else c for n, c in files.items()}
    sname = next(n for n in files if n.endswith("_skel.bin"))
    b = bytearray(files[sname])
    for i in range(Skel(files[sname]).n):
        o = 0x90 + 0x60 * i + 0x50
        struct.pack_into("<3f", b, o, *(v * f for v in struct.unpack_from("<3f", b, o)))
    out[sname] = bytes(b)
    return out


def clip_still(clip, bones):
    """a clip with these bones (skeleton indices) held at their rest rotation (0, 0, 0) all through: rotation rest
    values zeroed, rotation curves dropped (their keys stay, unreferenced). Translations untouched."""
    if clip[:7] != b"BFANIMH" or not bones:
        return clip
    b = bytearray(clip)
    nb, nt = struct.unpack_from("<2I", b, 0x40)
    to = struct.unpack_from("<Q", b, 0x28)[0]
    bmap = struct.unpack_from(f"<{nb}H", b, 0x90)
    for i in bones:
        t = bmap[i] & 0x1FFF if i < nb else 0x1FFF
        if t == 0x1FFF or t >= nt:
            continue
        o = to + 0x50 * t
        flags = struct.unpack_from("<I", b, o)[0]
        for s in (0, 1, 2):
            flags &= ~((0x400 << s) | (2 << s))
            struct.pack_into("<2H", b, o + 0x30 + 4 * s, 0, 0)
        struct.pack_into("<I", b, o, flags)
        struct.pack_into("<3f", b, o + 8, 0.0, 0.0, 0.0)
    return bytes(b)


def still_bank(files, names):
    """every clip of a bank with these bones (names) held at rest rotation (a built model whose rest pose is the pose
    they should keep, e.g. fingers built closed round a grip)"""
    sname = next(n for n in files if n.endswith("_skel.bin"))
    sk = Skel(files[sname])
    idx = [sk.index[(n.lower(), 0)] for n in names if (n.lower(), 0) in sk.index]
    return {n: clip_still(c, idx) if is_clip(n) else c for n, c in files.items()}


def model_joints(bank, new_units):
    """bank_joints split: ({bone: local translation}, size factor "_scale", bones held at rest "_still")"""
    j = dict(bank_joints(bank, new_units))
    j.pop("_melee", None)
    j.pop("_fist_always", None)
    return j, float(j.pop("_scale", 1.0)), list(j.pop("_still", []))


MELEE_STANCE = ("x0_", "x1_")  # clips of the melee stance (weapon アニメカテゴリ 23 = x: a melee weapon drawn)


def melee_pose(bank, new_units):
    """joints.json "_melee" {bone: [rx, ry, rz] degrees}: rotations those bones hold in the melee stance's clips (a
    built model's fist: its fingers otherwise keep the gun grip, _still). With "_fist_always": true they hold it in
    every clip (the gun stances too: a closed fist round the grip, no trigger finger; the Scopedog, 2026-12-13)."""
    return dict(bank_joints(bank, new_units).get("_melee") or {})


def fist_always(bank, new_units):
    return bool(bank_joints(bank, new_units).get("_fist_always"))


def clip_pose(clip, rots):
    """a clip with these bones (skeleton index: (rx, ry, rz) degrees) held at that rotation all through (as
    clip_still, which holds 0)"""
    if clip[:7] != b"BFANIMH" or not rots:
        return clip
    b = bytearray(clip_still(clip, list(rots)))
    nb, nt = struct.unpack_from("<2I", b, 0x40)
    to = struct.unpack_from("<Q", b, 0x28)[0]
    bmap = struct.unpack_from(f"<{nb}H", b, 0x90)
    for i, r in rots.items():
        t = bmap[i] & 0x1FFF if i < nb else 0x1FFF
        if t == 0x1FFF or t >= nt:
            continue
        struct.pack_into("<3f", b, to + 0x50 * t + 8, *(float(v) for v in r))
    return bytes(b)


def melee_bank(files, pose, skel_files=None, every=False):
    """every melee-stance clip of a bank (or aim pack: skel_files names the bones) with pose {bone: rotation};
    every: all clips"""
    sb = skel_files or files
    sk = Skel(sb[next(n for n in sb if n.endswith("_skel.bin"))])
    rots = {sk.index[(n.lower(), 0)]: r for n, r in pose.items() if (n.lower(), 0) in sk.index}
    return {n: clip_pose(c, rots) if is_clip(n) and (every or n.startswith(MELEE_STANCE)) else c
            for n, c in files.items()}


def built_aim(aim_files, bank, new_units, bank_files, donor_files):
    """A new suit's aim pack (the donor's unit/ms/aim/<donor>_aim.fpk files) made like its bank (build_banks): for a
    built model, every clip scaled with it (_scale), its joints moved (weapon tracks rebased) and its _still bones
    (fingers) held at rest. The aim clips carry the upper body's finger poses too, so without this the fingers took
    the donor's grip whenever the suit aimed. bank_files: the built bank (its skeleton names the bones); donor_files:
    the donor's bank (weapon tracks slide about its offsets, scaled)."""
    joints, f, still = model_joints(bank, new_units)
    files = dict(aim_files)
    if f != 1.0:
        files = {n: clip_scale(c, f) if is_clip(n) else c for n, c in files.items()}
    if joints:
        sk = Skel(bank_files[next(n for n in bank_files if n.endswith("_skel.bin"))])
        dsb = donor_files[next(n for n in donor_files if n.endswith("_skel.bin"))]
        dsk = Skel(dsb)
        lengths = {sk.index[(n.lower(), 0)]: tuple(t) for n, t in joints.items() if (n.lower(), 0) in sk.index}
        shifts = {}
        for n in REBASE:
            i, j = sk.index.get((n.lower(), 0)), dsk.index.get((n.lower(), 0))
            if i in lengths and j is not None:
                old = struct.unpack_from("<3f", dsb, 0x90 + 0x60 * j + 0x50)
                shifts[i] = tuple(lengths[i][k] - old[k] * f for k in range(3))
        ratios = {}
        for i, t in lengths.items():
            j = dsk.index.get(sk.key[i])
            if sk.key[i][0] in POSED and j is not None:  # the pack is scaled by f already
                ratios[i] = posed_ratio(t, [v * f for v in struct.unpack_from("<3f", dsb, 0x90 + 0x60 * j + 0x50)])
        files = {n: clip_rebase(clip_set_lengths(c, lengths, ratios), shifts) if is_clip(n) else c
                 for n, c in files.items()}
    if still:
        sk = Skel(bank_files[next(n for n in bank_files if n.endswith("_skel.bin"))])
        idx = [sk.index[(n.lower(), 0)] for n in still if (n.lower(), 0) in sk.index]
        files = {n: clip_still(c, idx) if is_clip(n) else c for n, c in files.items()}
    pose = melee_pose(bank, new_units)
    if pose:
        files = melee_bank(files, pose, bank_files, every=fist_always(bank, new_units))
    return files


def has_second_form(bank, new_units):
    """a new suit with a second form (newUnits "form_of") uses this bank"""
    return any(u.get("form_of") and (u.get("look") or {}).get("ユニットアニメ") == bank for u in new_units or ())


def form2_aim(files):
    """An aim pack's poses for a second form. In its transformed form a suit aims with the clips whose form digit is
    2 (or 3 for the 1-variants): <letter>2_..._t5 instead of <letter>0_..._t5. A pack with only the 0/1 sets leaves
    the transformed form's upper body still (the reticle moves, the torso doesn't). Adds a copy of every <letter>0_
    clip as <letter>2_ and <letter>1_ as <letter>3_; clips the pack already has stay as they are."""
    out = dict(files)
    for n, c in files.items():
        if is_clip(n) and len(n) > 3 and n[1] in "01" and n[2] == "_":
            twin = n[0] + ("2" if n[1] == "0" else "3") + n[2:]
            out.setdefault(twin, c)
    return out


def build_banks(copies, idx=None, data=None, new_units=None, imports=None):
    """events.json animCopies [{from, to, clips: [prefixes], replace, rename: {from prefix: to prefix}, supersede}]
    -> ({bank: .fpk bytes}, [report lines]).
    Copies into the same suit (or suits sharing a bank) stack in list order. New suits' own banks (new_banks) are
    always built, copies or not."""
    idx = idx or G.index()
    files, report, scale, still = {}, [], {}, {}  # game files are read without the game folder's loose overrides
    seeds = new_banks(new_units, idx, data)

    def bank(b):
        if b not in files:
            files[b] = (seed_bank(b, seeds[b], idx) if b in seeds
                        else fpk_read(G.read(bank_path(b), idx=idx, overrides=False)))
            joints, scale[b], still[b] = model_joints(b, new_units) if b in seeds else ({}, 1.0, [])
            if scale[b] != 1.0:  # a model built at another size: every motion scaled with it
                files[b] = scale_bank(files[b], scale[b])
                report.append(f"{b}: motions scaled x{scale[b]:.4f} for the built model")
            if joints:  # before any copy, so copied clips take the new lengths too (retarget keep_lengths)
                files[b] = set_joints(files[b], joints)
                report.append(f"{b}: joints of the built model ({', '.join(joints)})")
        return files[b]

    for b in seeds:
        bank(b)
        report.append(f"new bank {b}: a copy of {seeds[b]}")
    for c in copies:
        if "from" not in c:  # a drop-only entry
            continue
        sbank, dbank = bank_of(c["from"], data, new_units), bank_of(c["to"], data, new_units)
        bank(dbank)
        sb = bank(sbank) if sbank in seeds else fpk_read(G.read(bank_path(sbank), idx=idx, overrides=False))
        files[dbank], copied, skipped = copy_clips(files[dbank], sb, c["clips"], replace=c.get("replace", False),
                                                   rename=c.get("rename"), supersede=c.get("supersede", False))
        f = scale.get(dbank, 1.0) / scale.get(sbank, 1.0)
        if f != 1.0:  # copied clips keep the source's moving translations (hips height...): to this suit's size
            for n in copied:
                files[dbank][n] = clip_scale(files[dbank][n], f, animated_only=True)
        if dbank in seeds:  # clips sliding the weapon joints: about the built model's offsets, not the source's
            dsb = files[dbank][next(n for n in files[dbank] if n.endswith("_skel.bin"))]
            ssb = sb[next(n for n in sb if n.endswith("_skel.bin"))]
            dsk, ssk = Skel(dsb), Skel(ssb)
            shifts = {}
            for bn in REBASE:
                i, j = dsk.index.get((bn.lower(), 0)), ssk.index.get((bn.lower(), 0))
                if i is not None and j is not None:
                    dt = struct.unpack_from("<3f", dsb, 0x90 + 0x60 * i + 0x50)
                    st = struct.unpack_from("<3f", ssb, 0x90 + 0x60 * j + 0x50)
                    shifts[i] = tuple(dt[k] - st[k] * f for k in range(3))
            for n in copied:
                files[dbank][n] = clip_rebase(files[dbank][n], shifts)
        report.append(f"{c['from']} -> {c['to']} ({dbank}): {len(copied)} clips" +
                      (f", {len(skipped)} kept (already there)" if skipped else ""))
    for c in copies:  # {"to": unit, "drop": [clip names]}: after every copy
        if c.get("drop"):
            b = bank_of(c["to"], data, new_units)
            files[b], gone = drop_clips(bank(b), c["drop"])
            report.append(f"{b}: dropped {len(gone)} clips ({', '.join(gone)})")
    if imports:  # events.json motionImports [{unit, clips: {game clip base: source clip}, source}] (psu.motion.retarget)
        from psu.motion import retarget
        sources = {}
        for imp in imports:
            b = bank_of(imp["unit"], data, new_units)
            key = json.dumps(imp.get("source"), sort_keys=True)
            if key not in sources:
                sources[key] = motion_source(imp.get("source"))
            files[b] = retarget.apply(bank(b), imp["clips"], sources[key], report,
                                      joints=model_joints(b, new_units)[0] or None)
    for b, names in still.items():  # last: copied and imported clips too
        if names:
            files[b] = still_bank(files[b], names)
            report.append(f"{b}: {', '.join(names)} held at rest in every clip (the built model's pose)")
        pose = melee_pose(b, new_units) if names else {}
        if pose:
            files[b] = melee_bank(files[b], pose, every=fist_always(b, new_units))
            report.append(f"{b}: melee stance clips: {', '.join(pose)} posed (the built model's fist)")
    return {b: fpk_write(f) for b, f in files.items()}, report


def categories(files):
    """{category letter: clip count} of a bank."""
    out = {}
    for n in files:
        if n.endswith("_anim.bin") and n[1] in "01" and n[2] == "_":
            out[n[0]] = out.get(n[0], 0) + 1
    return dict(sorted(out.items()))


def main(argv):
    if argv[:1] == ["list"] and len(argv) == 2:
        bank = bank_of(argv[1])
        files = fpk_read(G.read(bank_path(bank)))
        print(bank, {f"{k} ({CATEGORY_LETTERS.index(k)})": v for k, v in categories(files).items()})
    elif argv[:1] == ["copy"] and len(argv) == 5:
        bank, b, copied, skipped = transplant(argv[1], argv[2], argv[3].split(","))
        open(argv[4], "wb").write(b)
        print(f"{bank}: {len(copied)} clips copied, {len(skipped)} already there -> {argv[4]}")
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
