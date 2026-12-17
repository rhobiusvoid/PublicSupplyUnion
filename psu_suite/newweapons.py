"""newweapons.py - game files the suite generates at Save, besides the data patch, written into the launcher's game
area (data/launcher/game/upsteam002/...) so every launcher installs them:

  bullet/b_pmu_NN/b_pmu_NN_*.bin           a new projectile look's model, copied from a weapon model
                                          (events.json newProjectiles)
  unit/ms/cmn_anim/<bank>_anim.fpk         a suit's animation bank with motions copied from other suits
                                          (events.json animCopies, animbank.py); also a new suit's own bank
                                          (newUnits look ユニットアニメ naming a bank the game lacks: the donor's,
                                          renamed) and its aim poses unit/ms/aim/<bank>_aim.fpk (the donor's)

and what a new weapon (events.json newWeapons) needs:

  ui/icon/WIN|WL|WM/<prefix>_<code>.gbo   copies of the donor's three icons (the game finds icons by weapon code)
  language/<lang>/lang_01.bin             the donor's texts under the new code ($weapon_ name, $wpind_ short name,
                                          $ruby_, $icon_ type line, $brief_ description), then the name / short name /
                                          description given, then tools/lang_overrides.json (langfile.py) on top.
                                          jp has no free room: its string pool is de-duplicated first
                                          (langfile.compact_pool frees ~54 KB).

  weapon/ms/<plain>/<plain>_*.bin         model_plain: a renamed copy of the held model without its fcmd
                                          (events_build.plain_model, e.g. wa_pxy_90), or every file of
                                          data/models/<plain>/ when that model was built (the model builder
                                          weapon: its own paint pack color_change/bfcc/weapon/<plain>_bfcc.fpk too)

and what a new suit (events.json newUnits) needs:

  ui/icon/UL|ULR|UM|UO|US/<prefix>_<code>.gbo   copies of the donor suit's icons
  color_change/palt/unit/unit_defcol.fpk         + <code>_palt.bin = the donor's default colours. The game looks this
                                                 up by suit code (Gelgoog Cannon cgl_00 has its own, on the Gelgoog's
                                                 model); without one the suit is white and its Default set empty.
                                                 Transformed forms have none in the game (they use the base suit's).
  (no paint file: color_change/bfcc/unit/<model>_bfcc.fpk belongs to the model, ~50 MB, and the suit keeps the
   donor's model through its unit_view_param row)
  unit/ms/<model>/... + color_change/bfcc/unit/<model>_bfcc.fpk   a model built outside the game, when a new suit's
                                                 look names it (ユニットモデル): every file of data/models/<model>/
                                                 (the model builder); fcmd copies onto that model start from its
                                                 built fcmd
  language/<lang>/lang_01.bin                    $ms_ name, $ruby_, $brief_ under the new code

data/launcher/generated.json lists what was written, so the files of a weapon that is gone are taken out again (each
launcher then deletes them, or restores the original language file).
"""
import hashlib
import json
import os

from . import events_build as E
from . import gamecpk as G
from . import langfile

from .workspace import ROOT
GAME_AREA = os.path.join(ROOT, "data", "launcher", "game")
STATE = os.path.join(ROOT, "data", "launcher", "generated.json")
MODELS = os.path.join(ROOT, "data", "models")  # built suit models (the model builder), never committed
ICONS = ("WIN", "WL", "WM")
UNIT_ICONS = ("UL", "ULR", "UM", "UO", "US")
UNIT_TEXT_KEYS = ("$ms_", "$ruby_", "$brief_")
TEXT_KEYS = ("$weapon_", "$wpind_", "$ruby_", "$icon_", "$brief_")
LANGS = ("us", "cn", "hk", "kr", "tw", "jp")



def palette_edit(palt, edit):
    """a <code>_palt.bin (the paint screen's DEFAULT set: 16 RGBA bytes, entry n = paint region n, i.e. chg_n2
    alpha >> 4; then 16 RGBA second colours, 16 f32 specular, 16 f32 highlight, weathering...) with newUnits
    "palette": {"colors": {"7": [r, g, b] | [r, g, b, a]}, "specular": {"7": 0.3}, "highlight": {"7": 0.5},
    "weathering": 0.5}.
    Without it the copy keeps the donor's colours (12-15: the Scopedog's DEFAULT showed the Zaku's)."""
    if not edit:
        return palt
    import struct
    b = bytearray(palt)
    for k, c in (edit.get("colors") or {}).items():
        i = int(k)
        b[4 * i:4 * i + len(c)] = bytes(int(max(0, min(255, round(x)))) for x in c)
    for key, base in (("specular", 128), ("highlight", 192)):
        for k, v in (edit.get(key) or {}).items():
            struct.pack_into("<f", b, base + 4 * int(k), float(v))
    if edit.get("weathering") is not None:  # the default set's WEATHERING slider (0-1; the Zaku's 0.35)
        struct.pack_into("<f", b, 256, float(edit["weathering"]))
    return bytes(b)

def unit_model(code, ev):
    """The model a suit wears (unit_view_param ユニットモデル; a new suit's look or its donor's)."""
    from . import columns as C
    from . import suite_data
    for u in ev.get("newUnits", []):
        if u["code"] == code:
            return (u.get("look") or {}).get("ユニットモデル") or unit_model(u["from"], ev)
    d = suite_data.PatchData()
    h = d.header("unit_view_param.bin", "UNIQUE")
    row = next(r for r in d.rows("unit_view_param.bin", "UNIQUE") if r[0] == C.fnv1(code))
    return row[h.index("ユニットモデル")]


def built_models(ev):
    """Models built outside the game (data/models/<model>/, e.g. the model builder) that a new suit wears
    (newUnits look ユニットモデル): {game path: bytes} for every file in the model's folder."""
    out = {}
    for u in ev.get("newUnits", []):
        model = (u.get("look") or {}).get("ユニットモデル")
        base = os.path.join(MODELS, model) if model else None
        if not base or not os.path.isdir(base):
            continue
        for dirpath, _, files in os.walk(base):
            for f in files:
                p = os.path.join(dirpath, f)
                out[os.path.relpath(p, base).replace(os.sep, "/")] = open(p, "rb").read()
    return out


def read_game_or_built(path):
    """A game file, or the same path inside a built model's folder (data/models/<model>/<path>)."""
    if os.path.isdir(MODELS):
        for model in os.listdir(MODELS):
            p = os.path.join(MODELS, model, *path.split("/"))
            if os.path.exists(p):
                return open(p, "rb").read()
    return G.read(path, overrides=False)


def fcmd_renames(ev, built):
    """events.json fcmdRenames [{model, strings: {old: new}, tables: [name prefixes] (optional), clone: {new table:
    source table} (optional), drop: [labels] (optional)}]: a suit model's own sounds and effects, changed in its fcmd,
    applied in list order after fcmd_copies (built: the files built so far, by game-folder path).
      strings  renamed (fcmdtool.Fcmd.rename_strings). The Scopedog: SE_MS_DRIVE_ZE_* -> its own servo cues, Walk_10Z
               / Run_10Z -> its own step effects (newEffects copies), SE_MS_JET_START in the dash tables -> the
               Grindwheel start. New cue names come from newSounds, new effect names from newEffects.
      clone    copies of whole tables under new names (at most 15 bytes), made first, e.g. a sub-list the clip
               tables run (command 110/111) that is then changed for one mode only.
      drop     command groups removed by label (fcmdtool.Fcmd.drop_groups), e.g. 斬撃 = a swing's slash trail.
      add      {table: [{label, bone, effect, cid 93, channel 5, pos, rot, scale, frame}]}: new effect groups
               appended (fcmdtool.Fcmd.add_group), done last, e.g. track trails at the feet like a tank's
               (cid 93 loops on `channel` until the next clip's stop list: 94 <channel>).
    `tables` limits strings and drop to tables whose names start with one of the prefixes. -> {game path: bytes}"""
    from . import fcmdtool as F
    out = {}
    for r in ev.get("fcmdRenames", []):
        path = f"unit/ms/{r['model']}/{r['model']}_fcmd.fcmd"
        if path not in out:
            prev = built.get(f"{G.OVERRIDE}/{path}")
            out[path] = F.read(prev if prev is not None else read_game_or_built(path))
        f = out[path]
        for new, src in (r.get("clone") or {}).items():
            if src not in f.index:
                raise ValueError(f"fcmdRenames {r['model']}: no table {src!r} to clone")
            f.set_table(new, [[cid, ent] for cid, ent in f.tables[f.index[src]][1]])
        if r.get("strings"):
            f.rename_strings(r["strings"], r.get("tables"))
        if r.get("drop"):
            f.drop_groups(r["drop"], r.get("tables"))
        for table, groups in (r.get("add") or {}).items():
            if table not in f.index:
                raise ValueError(f"fcmdRenames {r['model']}: no table {table!r} to add to")
            for g in groups:
                f.add_group(table, **{k: v for k, v in g.items() if not k.startswith("_")})
    return {p: F.write(f) for p, f in out.items()}


def fcmd_copies(ev):
    """animCopies entries with "fcmd": true also copy the clips' model commands (sounds, effects per clip: the suit
    model's unit/ms/<model>/<model>_fcmd.fcmd, fcmdtool.py) from the source suit's model to the target's, renamed like
    the clips; tables the target already has are kept unless "replace". Without them a copied clip is silent (the
    Pixy's borrowed Efreet kunai throw had no whoosh). -> {game path: bytes}. Every suit on that model gets them."""
    from . import fcmdtool as F
    out = {}
    for c in ev.get("animCopies", []):
        if not c.get("fcmd"):
            continue
        sm, dm = unit_model(c["from"], ev), unit_model(c["to"], ev)
        dpath = f"unit/ms/{dm}/{dm}_fcmd.fcmd"
        if dpath not in out:
            out[dpath] = F.read(read_game_or_built(dpath))
        src = F.read(read_game_or_built(f"unit/ms/{sm}/{sm}_fcmd.fcmd"))
        dst, rename = out[dpath], c.get("rename") or {}
        names = [t for t, _ in src.tables if t.startswith(tuple(c["clips"]))]
        if not c.get("replace"):
            names = [t for t in names if next((r + t[len(f):] for f, r in rename.items() if t.startswith(f)), t)
                     not in dst.index]
        ren = {t: next((r + t[len(f):] for f, r in rename.items() if t.startswith(f)), t) for t in names}
        dst.copy_tables(src, names, rename=ren)
    return {p: F.write(f) for p, f in out.items()}


def wanted(ev, report=None):
    """{game-folder path: bytes} for every new suit, new weapon and motion copy, and the languages that had no room."""
    nws = ev.get("newWeapons", [])
    nus = ev.get("newUnits", [])
    out, skipped = {}, []
    for path, b in built_models(ev).items():  # before the fcmd copies, which may extend the model's fcmd
        out[f"{G.OVERRIDE}/{path}"] = b
    if ev.get("animCopies") or ev.get("motionImports") or             any((u.get("look") or {}).get("ユニットアニメ") for u in ev.get("newUnits", [])):
        from . import animbank
        banks, lines = animbank.build_banks(ev.get("animCopies", []), new_units=ev.get("newUnits"),
                                             imports=ev.get("motionImports"))
        for bank, b in banks.items():
            out[f"{G.OVERRIDE}/{animbank.bank_path(bank)}"] = b
        # a new bank also needs its aim poses (unit/ms/aim/<bank>_aim.fpk, clips <clip>_t1.._t9, no bank name
        # inside): without them the suit's arms don't follow the reticle
        for bank, donor in animbank.new_banks(ev.get("newUnits"), G.index()).items():
            aim = G.read(f"unit/ms/aim/{donor}_aim.fpk", overrides=False)
            if animbank.bank_joints(bank, ev.get("newUnits")):  # a built model: scaled, joints, still fingers
                aim = animbank.fpk_write(animbank.built_aim(
                    animbank.fpk_read(aim), bank, ev.get("newUnits"), animbank.fpk_read(banks[bank]),
                    animbank.fpk_read(G.read(animbank.bank_path(donor), overrides=False))))
            if animbank.has_second_form(bank, ev.get("newUnits")):  # the transformed form aims with the ?2_/?3_ set
                aim = animbank.fpk_write(animbank.form2_aim(animbank.fpk_read(aim)))
            out[f"{G.OVERRIDE}/unit/ms/aim/{bank}_aim.fpk"] = aim
        if report is not None:
            report += lines
        for path, b in fcmd_copies(ev).items():
            out[f"{G.OVERRIDE}/{path}"] = b
    for path, b in fcmd_renames(ev, out).items():
        out[f"{G.OVERRIDE}/{path}"] = b
    if ev.get("newEffects"):  # new effect names (E.add_effects), built from the game's own table
        out[f"{G.OVERRIDE}/{E.SFX_FILE}"] = E.add_effects(G.read(E.SFX_FILE, overrides=False), ev["newEffects"])
    if ev.get("newSounds"):  # new cues in the sound-effects bank (acbfile.new_sounds), from the game's own bank
        from . import acbfile
        out[f"{G.OVERRIDE}/{acbfile.SE_BANK}"] = acbfile.new_sounds(G.read(acbfile.SE_BANK, overrides=False),
                                                                     ev["newSounds"])
    if ev.get("stickers"):  # your sticker art (stickers.py): decal + both icons per slot
        from . import stickers
        for path, b in stickers.files(ev, report).items():
            out[f"{G.OVERRIDE}/{path}"] = b
    knock = [c for c in ev.get("knockbackMelee") or [] if not c.startswith("_")]
    if knock:  # melee weapon codes whose hits send the target flying; the launcher's stub DLL reads this list
        out[f"{G.OVERRIDE}/pmu/knockback.txt"] = ("\n".join(knock) + "\n").encode("ascii")
    focus2 = {a: b for a, b in (ev.get("focus2") or {}).items() if not a.startswith("_")}
    if focus2:  # 2nd-stage focus pairs "<base> <partner>"; the stub DLL hooks the exe's pair function with them
        out[f"{G.OVERRIDE}/pmu/focus2.txt"] = "".join(f"{a} {b}\n" for a, b in focus2.items()).encode("ascii")
    alias = ik_aliases(ev)
    if alias:  # new suits on a pipe-IK donor (the Gouf's hoses): the stub DLL runs their IK as the donor's
        out[f"{G.OVERRIDE}/pmu/ik_alias.txt"] = "".join(f"{a} {b}\n" for a, b in alias).encode("ascii")
    shortcuts = [e for e in ev.get("lobbyShortcuts") or [] if not e.startswith("_")]
    boost = int((ev.get("progression") or {}).get("hangarBoostMax", 9))
    quick_groups = (ev.get("progression") or {}).get("quickGroups", True) is not False
    if shortcuts or boost > 9 or not quick_groups:  # UI archives: the lobby menu's Facilities item, the hangar's
        from . import uiscript                       # boost limits, no group sortie in Quick (uiscript)
        out.update(uiscript.ui_packs(shortcuts, boost, quick_groups=quick_groups))
    if shortcuts:  # the stub DLL hooks the Facilities item with this file
        out[f"{G.OVERRIDE}/pmu/haro_facilities.txt"] = ("\n".join(shortcuts) + "\n").encode("ascii")
    if boost > 9:  # the stub DLL raises the exe's boost cap (rva 0x9aaac0) to this
        out[f"{G.OVERRIDE}/pmu/hangar_boost.txt"] = f"{boost}\n".encode("ascii")
    for bank_path, names in (ev.get("muteCues") or {}).items():  # {"sound/voice.acb": [cue names, "prefix*"]}
        if bank_path.startswith("_"):
            continue
        from . import acbfile
        prev = out.get(f"{G.OVERRIDE}/{bank_path}")
        out[f"{G.OVERRIDE}/{bank_path}"] = acbfile.mute_cues(
            prev if prev is not None else G.read(bank_path, overrides=False), names)[0]
    idx = G.index() if (nws or nus or ev.get("newProjectiles")) else None
    for k, p in enumerate(ev.get("newProjectiles", [])):
        if p.get("model"):
            name = E.projectile_model(k)
            for part in ("Mdl", "FWMdl", "Vtx", "Tex"):
                out[f"{G.OVERRIDE}/bullet/{name}/{name}_{part}.bin"] = G.read(
                    f"weapon/ms/{p['model']}/{p['model']}_{part}.bin", idx=idx, overrides=False)
    if not nws and not nus:
        return out, []
    defcol = "color_change/palt/unit/unit_defcol.fpk"
    if any(not u.get("form_of") for u in nus):
        from . import animbank
        pal = animbank.fpk_read(G.read(defcol, idx=idx, overrides=False))
        n = len(pal)
        for u in nus:
            src = pal.get(f"{u['from']}_palt.bin")
            if src is not None and not u.get("form_of"):
                pal[f"{u['code']}_palt.bin"] = palette_edit(src, u.get("palette"))
        if len(pal) > n:
            out[f"{G.OVERRIDE}/{defcol}"] = animbank.fpk_write(pal)
    for u in nus:
        for d in UNIT_ICONS:
            src = f"ui/icon/{d}/{d}_{u['from']}.gbo"
            if src in idx:
                out[f"{G.OVERRIDE}/ui/icon/{d}/{d}_{u['code']}.gbo"] = G.read(src, idx=idx, overrides=False)
    plain = [w for w in nws if w.get("model_plain")]
    if plain:
        from . import columns
        from . import suite_data
        d = suite_data.PatchData()
        views = {r[0]: r for r in d.rows("weapon_view_param.bin", "UNIQUE")}
        by_code = {x["code"]: x for x in nws}
        for w in plain:
            new = E.plain_model(w["code"])
            built = os.path.join(MODELS, new)
            if os.path.isdir(built):  # a model built outside the game (the model builder weapon): all its files
                for dirpath, _, fs in os.walk(built):
                    for f in fs:
                        p = os.path.join(dirpath, f)
                        out[f"{G.OVERRIDE}/" + os.path.relpath(p, built).replace(os.sep, "/")] = open(p, "rb").read()
                continue
            look, seen = w.get("model_from") or w["from"], set()
            while look in by_code and look not in seen:  # model_from naming another new weapon: its source
                seen.add(look)
                look = by_code[look].get("model_from") or by_code[look]["from"]
            row = views.get(columns.fnv1(look))
            models = {row[c] for c in range(18, 42, 2) if row[c] not in ("-", "")} if row else set()
            if len(models) != 1:
                raise ValueError(f"{w['code']}: model_plain needs exactly one held model, found {sorted(models)}")
            m = models.pop()
            for part in ("Mdl", "FWMdl", "Vtx", "Tex", "collision"):
                src = f"weapon/ms/{m}/{m}_{part}.bin"
                if src in idx:
                    out[f"{G.OVERRIDE}/weapon/ms/{new}/{new}_{part}.bin"] = G.read(src, idx=idx, overrides=False)
            anim = weapon_anim(m, new, idx)  # rigged guns (bazookas...): without their skeleton the game crashes
            if anim:
                out[f"{G.OVERRIDE}/weapon/ms/{new}/{new}_anim.fpk"] = anim
    for w in nws:
        for d in ICONS:
            # icon_from: donors without icons. An icon it lacks comes from `from` instead: passive shields have no
            # WIN (battle HUD) icon, and a weapon without one is left off the HUD (reachable only by weapon switch;
            # Gundam Shield Bash, 2026-12-17)
            for c in dict.fromkeys((w.get("icon_from") or w["from"], w["from"])):
                src = f"ui/icon/{d}/{d}_{c}.gbo"
                if src in idx:
                    out[f"{G.OVERRIDE}/ui/icon/{d}/{d}_{w['code']}.gbo"] = G.read(src, idx=idx, overrides=False)
                    break
    ov = json.load(open(langfile.OVERRIDES, encoding="utf-8")) if os.path.exists(langfile.OVERRIDES) else {}
    for lang in LANGS:
        b = G.read(f"language/{lang}/{langfile.FILE}", idx=idx, overrides=False)
        have = {r[0]: r[1] for r in E.table_rows(b, langfile.TABLE)}
        texts = {}
        for u in nus:
            c = u["code"]
            for k in UNIT_TEXT_KEYS:
                if k + u["from"] in have:
                    texts[k + c] = have[k + u["from"]]
            if u.get("name"):
                texts["$ms_" + c] = u["name"]
                texts["$ruby_" + c] = u["name"].lower().replace(" ", "")
            if u.get("brief"):
                texts["$brief_" + c] = u["brief"]
        for w in nws:
            c = w["code"]
            for k in TEXT_KEYS:
                if k + w["from"] in have:
                    texts[k + c] = have[k + w["from"]]
            if w.get("name"):
                texts["$weapon_" + c] = w["name"]
                texts["$ruby_" + c] = w["name"].lower().replace(" ", "")
                texts["$wpind_" + c] = w.get("short") or w["name"]
            if w.get("brief"):
                texts["$brief_" + c] = w["brief"]
        if ev.get("stickers"):
            from . import stickers
            texts.update(stickers.texts(ev))
        texts.update({k: v for k, v in ov.get(lang, {}).items() if not k.startswith("_")})
        try:
            out[f"{G.OVERRIDE}/language/{lang}/{langfile.FILE}"] = langfile.apply(b, texts)[0]
        except AssertionError:  # no room even after de-duplicating (langfile.compact_pool)
            skipped.append(lang)
    return out, skipped


def ik_aliases(ev):
    """[(new suit, donor)] for the stub DLL's pipe IK (pmu/ik_alias.txt). The exe switches IK hoses on (the Gouf's
    ik_gfm_00_00/01 between Pipe_start_* and Pipe_end_*) only for a hard-coded list of unit codes, so a new suit
    hangs its donor's hoses still. Every new suit that keeps IK helpers (ik_ weapons; a suit with no equip of its
    own keeps the donor's) is listed with its donor; a donor that has no pipe IK changes nothing."""
    out = []
    lv1 = {u["code"]: u for u in ev.get("units", []) if u.get("level", 1) == 1}
    for nu in ev.get("newUnits", []):
        code, donor = nu.get("code", ""), nu.get("from", "")
        if code.startswith("_") or len(code) != 6 or len(donor) != 6:
            continue
        equip = (lv1.get(code) or {}).get("equip") or {}
        allw = equip.get("all")
        if allw is None or any(str(w[0] if isinstance(w, list) else w).startswith("ik_") for w in allw):
            out.append((code, donor))
    return out


def deliver(ev):
    """Write wanted(ev) into the launcher's game area, take out what an earlier Save wrote and is no longer wanted.
    -> (written or changed paths, removed paths, skipped languages, report lines)."""
    report = []
    files, skipped = wanted(ev, report)
    old = json.load(open(STATE, encoding="utf-8")) if os.path.exists(STATE) else []
    changed, removed = [], []
    for rel, b in files.items():
        p = os.path.join(GAME_AREA, *rel.split("/"))
        if os.path.exists(p) and hashlib.sha256(open(p, "rb").read()).digest() == hashlib.sha256(b).digest():
            continue
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p + ".tmp", "wb") as f:
            f.write(b)
        os.replace(p + ".tmp", p)  # the server may be serving the old one right now
        changed.append(rel)
    for rel in old:
        p = os.path.join(GAME_AREA, *rel.split("/"))
        if rel not in files and os.path.exists(p):
            os.remove(p)
            removed.append(rel)
    if files or old:
        os.makedirs(os.path.dirname(STATE), exist_ok=True)
        with open(STATE, "w", encoding="utf-8") as f:
            json.dump(sorted(files), f, indent=1)
    return changed, removed, skipped, report


def weapon_anim(model, new, idx=None):
    """A rigged gun's weapon/ms/<model>/<model>_anim.fpk (its skeleton <model>_skel.bin + part clips) renamed for
    <new>, or None when the gun has none. No names are stored inside the files (checked on wj_zk2_00, 2026-12-09)."""
    src = f"weapon/ms/{model}/{model}_anim.fpk"
    if src not in (idx or G.index()):
        return None
    files = animbank.fpk_read(G.read(src, idx=idx, overrides=False))
    return animbank.fpk_write({n.replace(model, new): b for n, b in files.items()}, keep_order=True)


def suggest_code(donor, suit, taken):
    """A free code for a copy of donor on suit: same kind prefix, the suit's 3 letters, numbers from 90."""
    kind = donor.split("_")[0]
    s = suit.split("_")[0] if suit else donor.split("_")[1]
    for n in range(90, 100):
        c = f"{kind}_{s}_{n:02d}_00"
        if c not in taken:
            return c
    return f"{kind}_{s}_99_99"
