"""PublicSupplyUnion for Blender: view, edit and export the game's suits from your own install.

3D view > Sidebar (N) > PSU: Import a suit (with motions, weapons, melee hit shapes), play its motions, edit its
meshes, Export them back to game files, Check a mod folder, and Report a problem.
"""
import datetime
import importlib
import logging
import logging.handlers
import os
import platform
import sys
import traceback

import bpy
import numpy as np

# the format library: bundled inside the add-on (release zip), or the PublicSupplyUnion folder next to this one (dev)
try:
    _PSU = importlib.import_module(".psu", __package__)
except ImportError:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    _PSU = importlib.import_module("psu")


def lib(name):
    """a psu module by dotted name: lib('motion.bank')"""
    return importlib.import_module(f"{_PSU.__name__}.{name}")


def lib_blender(name):
    """a module of this add-on: lib_blender('motion_source')"""
    return importlib.import_module(f"{__package__}.{name}")


# ---------------------------------------------------------------- logging and errors
LOG = logging.getLogger("psu")


def log_path():
    return os.path.join(lib("config").cache_dir(), "psu_blender.log")


def _setup_log():
    if LOG.handlers:
        return
    h = logging.handlers.RotatingFileHandler(log_path(), maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    LOG.addHandler(h)
    LOG.setLevel(logging.INFO)


def _friendly(e):
    if isinstance(e, FileNotFoundError):
        return str(e)
    if isinstance(e, ValueError):
        return str(e)
    return f"Unexpected error ({type(e).__name__}: {e})"


def guarded(op, what, fn):
    """Run fn(); on an error log the traceback, tell the user in plain words, and point at Report a problem."""
    LOG.info("%s: start", what)
    try:
        result = fn()
        LOG.info("%s: done", what)
        return result
    except Exception as e:  # noqa: BLE001 - every failure must reach the user and the log
        LOG.error("%s failed:\n%s", what, traceback.format_exc())
        op.report({"ERROR"}, f"{what} failed: {_friendly(e)}. Details are in the log: use PSU > Help > Report a "
                             "problem to make a report file you can send.")
        return None


# ---------------------------------------------------------------- settings
_CATALOGUE = []


def catalogue():
    if not _CATALOGUE:
        _CATALOGUE.extend(lib("suits").catalogue())
        LOG.info("catalogue: %d suits; %s", len(_CATALOGUE), lib("config").server_patch_status() or "no server patch")
    return _CATALOGUE


_SET_BY_PREFS = set()


def _apply_prefs():
    prefs = bpy.context.preferences.addons.get(__package__)
    if prefs:
        p = prefs.preferences
        for key, env in (("game_dir", "PSU_GAME_DIR"), ("patch", "PSU_PATCH"), ("view_mods", "PSU_OVERLAY"),
                         ("server", "PSU_SERVER")):
            v = getattr(p, key)
            if v:
                os.environ[env] = bpy.path.abspath(v)
                _SET_BY_PREFS.add(env)
            elif env in _SET_BY_PREFS:  # only clear what a preference set (an outside value stays)
                os.environ.pop(env, None)
                _SET_BY_PREFS.discard(env)
    _CATALOGUE.clear()
    cpk = lib("containers.cpk")
    cpk._DEFAULT = None


class PSU_Preferences(bpy.types.AddonPreferences):
    bl_idname = __package__
    game_dir: bpy.props.StringProperty(
        name="Game folder", subtype="DIR_PATH", update=lambda s, c: _apply_prefs(),
        description="The game's install folder (the one holding game.cpk). Empty: found "
                    "automatically in the usual Steam libraries")
    server: bpy.props.StringProperty(
        name="Game server", update=lambda s, c: _apply_prefs(),
        description="Optional: the game server's address. Empty: the one the PMU launcher set up for your game. "
                    "Its data patch (unit codes, motion banks, weapons, melee) is downloaded and kept up to date")
    patch: bpy.props.StringProperty(
        name="Data patch file", subtype="FILE_PATH", update=lambda s, c: _apply_prefs(),
        description="Optional: a datadownload json file to use instead of the server's (for testing a patch "
                    "before it goes live)")

    view_mods: bpy.props.StringProperty(
        name="Mod folder to view", subtype="DIR_PATH", update=lambda s, c: _apply_prefs(),
        description="Optional: a mod folder (yours or someone else's, laid out like the game's). Its files are "
                    "shown instead of the stock ones when you import. Export always starts from the stock files")

    def draw(self, context):
        self.layout.prop(self, "game_dir")
        self.layout.prop(self, "server")
        self.layout.prop(self, "patch")
        self.layout.prop(self, "view_mods")
        self.layout.label(text=_status())
        self.layout.operator("psu.refresh_server", icon="FILE_REFRESH")


def _status():
    cfg = lib("config")
    try:
        g = cfg.game_dir()
    except FileNotFoundError:
        return "Game: NOT FOUND - set the game folder"
    if os.environ.get("PSU_PATCH") or cfg._settings().get("patch"):
        p = os.path.basename(os.environ.get("PSU_PATCH") or cfg._settings().get("patch"))
    elif cfg._FETCHED:
        p = cfg.server_patch_status().replace("server patch: ", "") or ("cached" if cfg._FETCHED.get("path") else "none")
        if not cfg._FETCHED.get("path"):
            p += " (suits by model, banks guessed, no weapons or hit shapes)"
    else:
        p = ("from " + cfg.server_address()) if cfg.server_address() else "no server set up (PMU launcher not used?)"
        p += ", fetched at the first search or import"
    return f"Game: {g}   Server data: {p}"


class PSU_OT_refresh_server(bpy.types.Operator):
    bl_idname = "psu.refresh_server"
    bl_label = "Get the server's latest data"
    bl_description = "Download the game server's data patch now if it changed (new units, weapons, motion banks)"

    def execute(self, context):
        def run():
            cfg = lib("config")
            cfg.fetch_server_patch(force=True)
            _DETAILS_CAT.clear()  # the suit details' skill / weapon lists come from the patch
            _apply_prefs()
            msg = cfg.server_patch_status() or "no game server set up"
            LOG.info(msg)
            self.report({"INFO"}, msg)
            return {"FINISHED"}
        return guarded(self, "Getting the server's data", run) or {"CANCELLED"}


# ---------------------------------------------------------------- import
def _suit_search(self, context, edit_text):
    t = edit_text.lower().split("  ")[0]
    try:
        cat = catalogue()
    except FileNotFoundError:
        return ["(game not found: set it in the add-on preferences)"]
    return [f"{e['unit']}  ({e['model']}, {e['bank'] or 'bank guessed'})" for e in cat if t in e["unit"]][:300]


def _bank_search(self, context, edit_text):
    return [b for b in lib("suits").banks() if edit_text in b][:300]


class PSU_OT_import_suit(bpy.types.Operator):
    """Import a stock suit from your game: armature, meshes, materials, weapons, melee hit shapes and the chosen
    motions"""
    bl_idname = "psu.import_suit"
    bl_label = "Import suit"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        s = context.scene.psu

        def run():
            unit = s.suit.split("  ")[0].strip()
            entry = next((e for e in catalogue() if e["unit"] == unit), None)
            if not entry:
                raise ValueError(f"no suit {unit!r}: type part of a unit code and pick one from the list")
            bank = s.bank.strip() or entry["bank"]
            if not bank and s.clips.strip():
                guesses = lib("suits").guess_banks(entry["model"])
                bank = guesses[0][0]
                self.report({"INFO"}, f"Motion bank guessed from the skeleton: {bank} (others that fit: "
                            f"{', '.join(b for b, _ in guesses[1:4])}). Set Bank to choose another.")
            from . import importer
            importer.import_suit(entry["model"], bank, lod=s.lod, clips=s.clips, unit_code=entry["unit"],
                                 hitboxes=s.hitboxes, weapons=s.weapons,
                                 report=lambda m: self.report({"INFO"}, m))
            return True

        return {"FINISHED"} if guarded(self, "Import", run) else {"CANCELLED"}


class PSU_OT_play(bpy.types.Operator):
    """Show this motion on the selected suit"""
    bl_idname = "psu.play"
    bl_label = "Play"
    action: bpy.props.StringProperty()

    def execute(self, context):
        from . import importer
        rig = _active_rig(context)
        act = bpy.data.actions.get(self.action)
        if not rig or not act:
            return {"CANCELLED"}
        importer.play(rig, act)
        if not context.screen.is_animation_playing:
            bpy.ops.screen.animation_play()
        return {"FINISHED"}


_CLIP_BASES = {}


def _clip_base_search(self, context, edit_text):
    rig = _active_rig(context)
    if rig is None or not rig.get("psu_bank"):
        return []
    bank = rig["psu_bank"]
    if bank not in _CLIP_BASES:
        B = lib("motion.bank")
        b = B.Bank.parse(bank, lib("containers.cpk").game().read(B.bank_path(bank)))
        _CLIP_BASES[bank] = sorted({lib("posing").clip_base(n) for n in b.clip_names()})
    cat = lib("catalogue")
    t = edit_text.split("  ")[0]
    return [f"{c}  ({cat.describe(c)})" for c in _CLIP_BASES[bank] if t in c][:300]


def _source_poll(self, obj):
    """any armature but the suit being retargeted onto: another imported suit works too (its motions, any suit)"""
    try:
        target = _active_rig(bpy.context)
    except AttributeError:
        target = None
    return obj.type == "ARMATURE" and obj != target


def _retarget_spec(s):
    spec = {"fit": "native" if s.rt_native else "stretch", "smooth": s.rt_smooth, "arms": s.rt_arms}
    if s.rt_cycle:
        spec.update(span="loop", loop=True)
    if s.rt_plant:
        spec["plant"] = "source"
    if s.rt_knees:
        spec["knees"] = "template"
    return spec


class PSU_OT_retarget(bpy.types.Operator):
    """Convert the source armature's action into this suit's motion, exactly as the server would build it, and
    preview it (Export writes it into the motion bank)"""
    bl_idname = "psu.retarget"
    bl_label = "Retarget onto suit"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        s = context.scene.psu
        rig = _active_rig(context)

        def run():
            if rig is None:
                raise ValueError("import a suit first and select it")
            if s.rt_source is None or s.rt_action is None:
                raise ValueError("pick the source armature and its action")
            base = s.rt_base.split("  ")[0].strip()
            if not base:
                raise ValueError("pick the suit motion to replace (e.g. a0_walk_fa0)")
            msgs = []
            act = lib_blender("motion_source").retarget_onto(rig, s.rt_source, s.rt_action, base, _retarget_spec(s),
                                                             report=msgs.append)
            for m in msgs:
                LOG.info(m)
            self.report({"INFO"}, msgs[-1] if msgs else f"retargeted onto {act.name}")
            return {"FINISHED"}
        return guarded(self, "Retarget", run) or {"CANCELLED"}


class PSU_OT_save_motion(bpy.types.Operator):
    """Save the source armature's action (or all its actions) as a motion file, for the server's motionImports
    (events.json: {"unit", "source": {"kind": "file", "path"}, "clips": {suit motion: action name}})"""
    bl_idname = "psu.save_motion"
    bl_label = "Save motion file"
    filepath: bpy.props.StringProperty(subtype="FILE_PATH")
    filter_glob: bpy.props.StringProperty(default="*.npz", options={"HIDDEN"})
    all_actions: bpy.props.BoolProperty(name="Every action of this armature", default=False)

    def invoke(self, context, event):
        s = context.scene.psu
        name = (s.rt_action.name if s.rt_action else "motion").replace("|", "_").replace(" ", "_")
        self.filepath = os.path.join(os.path.expanduser("~/Documents/PSU mods/motions"), name + ".npz")
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        s = context.scene.psu

        def run():
            if s.rt_source is None:
                raise ValueError("pick the source armature")
            arm = s.rt_source
            if self.all_actions:
                acts = [a for a in bpy.data.actions if a.slots and any(sl.name_display == arm.name for sl in a.slots)]
            else:
                acts = [s.rt_action] if s.rt_action else []
            if not acts:
                raise ValueError("no action to save: pick one (or tick Every action)")
            path = bpy.path.ensure_ext(self.filepath, ".npz")
            os.makedirs(os.path.dirname(path), exist_ok=True)
            bone_map, missing = lib_blender("motion_source").save_motion_file(arm, acts, path,
                                                                              target_rig=_active_rig(context))
            LOG.info("motion file %s: %d actions, bone map %s", path, len(acts), bone_map)
            note = f", not found: {', '.join(missing)}" if missing else ""
            self.report({"INFO"}, f"Saved {len(acts)} motions to {path} ({len(bone_map)} bones mapped{note})")
            return {"FINISHED"}
        return guarded(self, "Save motion file", run) or {"CANCELLED"}


def _active_rig(context):
    ob = context.active_object
    while ob is not None and ob.type != "ARMATURE":
        ob = ob.parent
    return ob if ob is not None and "psu_model" in ob else None


# ---------------------------------------------------------------- export and check
def _default_folder():
    return os.path.join(os.path.expanduser("~"), "Documents", "PSU mods")


def _write_report(folder, name, lines):
    os.makedirs(folder, exist_ok=True)
    p = os.path.join(folder, name)
    with open(p, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return p


def _run_check(folder, units=()):
    check = lib("check")
    try:
        patch = lib("config").patch_path()
    except FileNotFoundError:
        patch = None
    return check.run(folder, list(units) if patch else [], patch)


class PSU_OT_export(bpy.types.Operator):
    """Write the selected suit's meshes back into game files (untouched parts keep the game's bytes), then check
    the result"""
    bl_idname = "psu.export"
    bl_label = "Export suit"

    def execute(self, context):
        s = context.scene.psu
        rig = _active_rig(context)
        if not rig:
            self.report({"ERROR"}, "Select an imported suit (its armature or one of its meshes) first")
            return {"CANCELLED"}

        def run():
            from . import exporter
            source = rig["psu_model"]
            new = s.new_model.strip() or source
            folder = bpy.path.abspath(s.out_dir) if s.out_dir else os.path.join(_default_folder(), new)
            written, warnings = exporter.export_suit(rig, folder, new, s.new_unit.strip() or None,
                                                     report=lambda m: self.report({"INFO"}, m),
                                                     middle_distance=s.middle_distance, motions=s.export_motions,
                                                     new_bank=s.new_bank.strip() or None,
                                                     far_distance=s.far_distance)
            rep = _run_check(folder)
            lines = [f"PublicSupplyUnion export {datetime.datetime.now():%Y-%m-%d %H:%M}",
                     f"suit {source} -> model {new}", "", "files:"] + [f"  {w}" for w in written]
            lines += ["", "export warnings:"] + [f"  {w}" for w in warnings] + ["", "check:", rep.text(40)]
            if new != source:
                lines += ["", "This is a NEW model: give unit.json and the files to the server admin. It becomes "
                              "playable once the server adds the unit (Public Military Union: events.json newUnits)."]
            else:
                lines += ["", "This REPLACES the stock suit's look for everyone who gets these files."]
            p = _write_report(folder, "export_report.txt", lines)
            for w in warnings[:5]:
                self.report({"WARNING"}, w)
            c = rep.counts()
            self.report({"INFO"}, f"Exported to {folder}. Check: {c['problem']} problems, {c['warning']} warnings. "
                                  f"Full report: {p}")
            return True

        return {"FINISHED"} if guarded(self, "Export", run) else {"CANCELLED"}


class PSU_OT_make_package(bpy.types.Operator):
    """Pack the export folder of a new model (its files and unit.json) into one .pmupkg for the server owner, with
    the name, levels, stats, skills and weapons from the Suit details panel"""
    bl_idname = "psu.make_package"
    bl_label = "Make PMU package"

    def execute(self, context):
        s = context.scene.psu
        rig = _active_rig(context)
        new = s.new_model.strip() or (rig["psu_model"] if rig else "")
        folder = bpy.path.abspath(s.out_dir) if s.out_dir else os.path.join(_default_folder(), new)
        if not os.path.isfile(os.path.join(folder, "unit.json")):
            self.report({"ERROR"}, f"No unit.json in {folder}: export a new model (Model name set) first")
            return {"CANCELLED"}

        def run():
            unitpackage = lib("unitpackage")
            details = details_block(s)
            if details:
                try:
                    probs = details_problems(s, rig)
                except Exception as e:  # no server data here: pack anyway, the server owner's import checks again
                    probs = []
                    self.report({"WARNING"}, f"Suit details not checked ({_friendly(e)})")
                if probs:
                    for p in probs[:8]:
                        self.report({"WARNING"}, p)
                    raise ValueError(f"{len(probs)} problem{'s' if len(probs) > 1 else ''} in the suit details "
                                     "(Suit details panel > Check details)")
            path, left = unitpackage.from_folder(folder, details=details)
            if left:
                self.report({"WARNING"}, f"Left out (not the suit's own files): {', '.join(left[:5])}")
            self.report({"INFO"}, f"Package written: {path}")
            return True

        return {"FINISHED"} if guarded(self, "Package", run) else {"CANCELLED"}


class PSU_OT_check(bpy.types.Operator):
    """Check a mod folder (laid out like the game's: unit/ms/..., weapon/ms/...) and write psu_check.txt into it"""
    bl_idname = "psu.check"
    bl_label = "Check folder"

    def execute(self, context):
        s = context.scene.psu
        folder = bpy.path.abspath(s.check_dir) if s.check_dir else ""
        if not folder or not os.path.isdir(folder):
            self.report({"ERROR"}, "Pick the mod folder to check")
            return {"CANCELLED"}

        def run():
            units = [u.strip() for u in s.check_units.split(",") if u.strip()]
            rep = _run_check(folder, units)
            p = _write_report(folder, "psu_check.txt", [rep.text(200)])
            c = rep.counts()
            self.report({"WARNING" if c["problem"] else "INFO"},
                        f"{c['problem']} problems, {c['warning']} warnings, {c['note']} notes. Report: {p}")
            return True

        return {"FINISHED"} if guarded(self, "Check", run) else {"CANCELLED"}


class PSU_OT_report(bpy.types.Operator):
    """Make a text file describing your setup and the last errors, to send with a problem report"""
    bl_idname = "psu.report"
    bl_label = "Report a problem"
    what: bpy.props.StringProperty(name="What happened", description="What you did and what went wrong")

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=500)

    def execute(self, context):
        try:
            with open(log_path(), encoding="utf-8") as f:
                log = f.read().splitlines()[-400:]
        except OSError:
            log = ["(no log yet)"]
        s = context.scene.psu
        rig = _active_rig(context)
        lines = [
            "PublicSupplyUnion problem report",
            f"time: {datetime.datetime.now():%Y-%m-%d %H:%M}",
            f"what happened: {self.what or '(not filled in)'}",
            "",
            f"add-on: {_PSU.__version__}   Blender: {bpy.app.version_string}   Python: {sys.version.split()[0]}",
            f"system: {platform.platform()}",
            f"setup: {_status()}",
            f"panel: suit={s.suit!r} bank={s.bank!r} detail={s.lod} motions={s.clips!r} weapons={s.weapons} "
            f"hit shapes={s.hitboxes}",
            f"selected suit: {rig['psu_model'] + ' / ' + rig.get('psu_bank', '') if rig else '(none)'}",
            "",
            "last log lines:",
        ] + log
        # the user's name in paths is not needed for a report
        home = os.path.expanduser("~")
        for h in {home, home.replace("\\", "/"), home.replace("/", "\\")}:
            lines = [ln.replace(h, "~") for ln in lines]
        folder = os.path.join(_default_folder(), "reports")
        p = _write_report(folder, f"psu_report_{datetime.datetime.now():%Y%m%d_%H%M%S}.txt", lines)
        self.report({"INFO"}, f"Report written: {p} - send it with a screenshot if you can")
        if not bpy.app.background:
            bpy.ops.wm.path_open(filepath=folder)
        return {"FINISHED"}


# ---------------------------------------------------------------- suit details (a unit package's name, stats, skills, weapons)
_DETAILS_CAT = []
INT_STATS = {"cost", "hp", "ballistic_resist", "beam_resist", "melee_resist", "ranged_boost", "melee_boost", "respawn"}
SLOT_ITEMS = [("main", "Main", "A main weapon (the suit can switch between its main weapons)"),
              ("melee", "Melee", "A melee weapon"),
              ("sub", "Sub", "A sub weapon")]


def details_catalog():
    """psu.unitdetails.Catalog of the server's data patch (cached; the Refresh button clears it)"""
    if not _DETAILS_CAT:
        _DETAILS_CAT.append(lib("unitdetails").Catalog())
    return _DETAILS_CAT[0]


def _code(label):
    """'Name [code]' (or a bare code typed in) -> code"""
    t = label.strip()
    if t.endswith("]") and "[" in t:
        return t[t.rindex("[") + 1:-1].strip()
    return t


def _search(items, edit_text):
    words = edit_text.lower().split()
    out = [lab for _, lab in items if all(w in lab.lower() for w in words)]
    return out[:300]


def _skill_search(self, context, edit_text):
    try:
        return _search(details_catalog().skills(), edit_text)
    except Exception as e:  # no server data patch yet
        return [f"(no server data: {_friendly(e)})"]


def _weapon_search(self, context, edit_text):
    try:
        return _search(details_catalog().weapons(), edit_text)
    except Exception as e:
        return [f"(no server data: {_friendly(e)})"]


class PSU_SkillItem(bpy.types.PropertyGroup):
    label: bpy.props.StringProperty(name="", search=_skill_search,
                                    description="A skill (type part of its name or code to search)")


class PSU_WeaponItem(bpy.types.PropertyGroup):
    label: bpy.props.StringProperty(name="", search=_weapon_search,
                                    description="A weapon (type part of its name or code to search)")
    slot: bpy.props.EnumProperty(name="", items=SLOT_ITEMS, default="sub")


def _level_annotations():
    UP = lib("unitpackage")
    ann = {}
    for name in UP.STATS:
        label = UP.STAT_LABELS.get(name, name)
        if name in INT_STATS:
            ann[name] = bpy.props.IntProperty(name=label, min=-100 if name.endswith("_boost") else 0)
        else:
            ann[name] = bpy.props.FloatProperty(name=label, min=0.0, precision=2)
    ann["skills"] = bpy.props.CollectionProperty(type=PSU_SkillItem)
    return ann


PSU_LevelDetails = type("PSU_LevelDetails", (bpy.types.PropertyGroup,), {"__annotations__": _level_annotations()})


def _levels_changed(self, context):
    """keep one entry per level; new levels start as a copy of the highest one so far"""
    while len(self.d_level_list) < self.d_levels:
        new = self.d_level_list.add()
        if len(self.d_level_list) > 1:
            _copy_level(self.d_level_list[len(self.d_level_list) - 2], new)
    if self.d_show_level > self.d_levels:
        self.d_show_level = self.d_levels


def _copy_level(src, dst):
    for name in lib("unitpackage").STATS:
        setattr(dst, name, getattr(src, name))
    dst.skills.clear()
    for sk in src.skills:
        dst.skills.add().label = sk.label


def details_block(s):
    """The unit block fields the form holds ({} until it was filled)"""
    if not s.d_filled:
        return {}
    UP = lib("unitpackage")
    out = {"levels": s.d_levels}
    if s.d_name.strip():
        out["name"] = s.d_name.strip()
    if s.d_brief.strip():
        out["brief"] = s.d_brief.strip()
    stats, skills = {}, {}
    for i in range(min(s.d_levels, len(s.d_level_list))):
        lv = s.d_level_list[i]
        stats[str(i + 1)] = {n: (int(getattr(lv, n)) if n in INT_STATS else round(float(getattr(lv, n)), 3))
                             for n, (table, _, _) in UP.STATS.items() if table == "LEVEL" or i == 0}
        skills[str(i + 1)] = [_code(x.label) for x in lv.skills if x.label.strip()]
    out["stats"], out["skills"] = stats, skills
    weapons = {slot: [] for slot, _, _ in SLOT_ITEMS}
    for w in s.d_weapons:
        if w.label.strip():
            weapons[w.slot].append(_code(w.label))
    out["weapons"] = {k: v for k, v in weapons.items() if v}
    return out


def details_problems(s, rig):
    """[problems] of the form's details for the importing server ([] when it has nothing to say)"""
    block = details_block(s)
    if not block:
        return []
    block["from"] = (rig.get("psu_unit") or rig["psu_model"]) if rig else s.d_donor
    return details_catalog().check(block)


class PSU_OT_details_from_donor(bpy.types.Operator):
    """Fill the suit details with the suit you imported: its stats and skills at every level and its weapons
    (then change what you want)"""
    bl_idname = "psu.details_from_donor"
    bl_label = "Start from the imported suit"

    def execute(self, context):
        s = context.scene.psu
        rig = _active_rig(context)
        if not rig:
            self.report({"ERROR"}, "Select the imported suit (its armature or one of its meshes) first")
            return {"CANCELLED"}

        def run():
            cat = details_catalog()
            donor = rig.get("psu_unit") or rig["psu_model"]
            d = cat.donor_details(donor)
            s.d_donor = donor
            s.d_level_list.clear()
            s.d_levels = d["levels"]
            s.d_level_list.clear()
            for lv in range(1, d["levels"] + 1):
                item = s.d_level_list.add()
                for name, v in d["stats"][str(lv)].items():
                    setattr(item, name, v)
                for c in d["skills"][str(lv)]:
                    item.skills.add().label = f"{cat.skill_name(c)} [{c}]"
            s.d_weapons.clear()
            for slot in ("main", "melee", "sub"):
                for c in d["weapons"].get(slot, []):
                    w = s.d_weapons.add()
                    w.slot, w.label = slot, f"{cat.weapon_name(c)} [{c}]"
            if not s.d_name.strip():
                s.d_name = cat.unit_name(donor) + " (custom)"
            s.d_show_level = 1
            s.d_filled = True
            self.report({"INFO"}, f"Details filled from {cat.unit_name(donor)} [{donor}]: {d['levels']} levels")
            return True

        return {"FINISHED"} if guarded(self, "Suit details", run) else {"CANCELLED"}


class PSU_OT_details_copy_up(bpy.types.Operator):
    """Copy the shown level's stats and skills to every higher level"""
    bl_idname = "psu.details_copy_up"
    bl_label = "Copy to higher levels"

    def execute(self, context):
        s = context.scene.psu
        i = s.d_show_level - 1
        for k in range(i + 1, min(s.d_levels, len(s.d_level_list))):
            _copy_level(s.d_level_list[i], s.d_level_list[k])
        return {"FINISHED"}


class PSU_OT_details_skill(bpy.types.Operator):
    """Add a skill slot to the shown level, or remove one"""
    bl_idname = "psu.details_skill"
    bl_label = "Skill"
    index: bpy.props.IntProperty(default=-1)  # -1 = add

    def execute(self, context):
        s = context.scene.psu
        lv = s.d_level_list[s.d_show_level - 1]
        if self.index < 0:
            if len(lv.skills) >= 16:
                self.report({"WARNING"}, "A suit has 16 skill slots")
                return {"CANCELLED"}
            lv.skills.add()
        elif self.index < len(lv.skills):
            lv.skills.remove(self.index)
        return {"FINISHED"}


class PSU_OT_details_weapon(bpy.types.Operator):
    """Add a weapon to the loadout, or remove one"""
    bl_idname = "psu.details_weapon"
    bl_label = "Weapon"
    index: bpy.props.IntProperty(default=-1)  # -1 = add
    slot: bpy.props.EnumProperty(items=SLOT_ITEMS, default="sub")

    def execute(self, context):
        s = context.scene.psu
        if self.index < 0:
            s.d_weapons.add().slot = self.slot
        elif self.index < len(s.d_weapons):
            s.d_weapons.remove(self.index)
        return {"FINISHED"}


class PSU_OT_details_check(bpy.types.Operator):
    """Check the suit details the way the server owner's import will"""
    bl_idname = "psu.details_check"
    bl_label = "Check details"

    def execute(self, context):
        s = context.scene.psu

        def run():
            probs = details_problems(s, _active_rig(context))
            for p in probs[:8]:
                self.report({"WARNING"}, p)
            if probs:
                self.report({"ERROR"}, f"{len(probs)} problem{'s' if len(probs) > 1 else ''} in the suit details")
            else:
                self.report({"INFO"}, "Suit details: no problems")
            return not probs

        return {"FINISHED"} if guarded(self, "Check details", run) else {"CANCELLED"}


# ---------------------------------------------------------------- UI
class PSU_SceneSettings(bpy.types.PropertyGroup):
    rt_source: bpy.props.PointerProperty(
        name="Source", type=bpy.types.Object, poll=_source_poll,
        description="Any armature with animation (an imported FBX, BVH, glTF ...): its bones are matched to the "
                    "suit's by name (Mixamo, Unreal, 3ds Max Biped, HumanIK and similar rigs are recognised)")
    rt_action: bpy.props.PointerProperty(name="Action", type=bpy.types.Action,
                                         description="The source animation to convert")
    rt_base: bpy.props.StringProperty(name="Suit motion", search=_clip_base_search,
                                      description="The suit's motion it replaces (the game only plays the motions it "
                                                  "asks for by name: walk, run, boost, idle ...)")
    rt_native: bpy.props.BoolProperty(name="Keep source length", default=False,
                                      description="Off: stretched to the game clip's own length (its timing stays "
                                                  "in step with the game). On: the source's length")
    rt_cycle: bpy.props.BoolProperty(name="Loop: use its cycle", default=False,
                                     description="Find the repeating cycle in the source (a walk that starts from "
                                                 "standing) and loop it seamlessly")
    rt_arms: bpy.props.BoolProperty(name="Source arms", default=False,
                                    description="Off: the arms keep the game clip's pose, so weapons still aim. On: "
                                                "the source's arm motion")
    rt_plant: bpy.props.BoolProperty(name="Plant feet", default=False,
                                     description="Place the feet where the source's feet are (legs re-solved)")
    rt_knees: bpy.props.BoolProperty(name="Game knees", default=False,
                                     description="Leave the knees to the game (its leg IK bends them)")
    rt_smooth: bpy.props.FloatProperty(name="Smoothing", default=1.5, min=0.0, max=10.0,
                                       description="Smoothing over frames (0 = none)")
    suit: bpy.props.StringProperty(name="Suit", search=_suit_search,
                                   description="Unit code (type to search: zk2, gm_, ...)")
    bank: bpy.props.StringProperty(name="Bank", search=_bank_search,
                                   description="Motion bank. Empty: the suit's own (server data patch), or the "
                                               "best fit for its skeleton")
    lod: bpy.props.IntProperty(name="Detail", default=0, min=0, max=2,
                               description="0 = full detail (the one you can edit and export), 1 and 2 = the "
                                           "game's distance models")
    clips: bpy.props.StringProperty(
        name="Motions", default="a0_base_f,a0_walk_f,a0_dash_f",
        description="Which motions to bring in: clip name prefixes separated by commas, * for all (slow: about "
                    "2 minutes for zk2_00), empty for none")
    weapons: bpy.props.BoolProperty(name="Weapons", default=True,
                                    description="The suit's weapons: the main one in hand, the others where the "
                                                "suit stows them (needs the server data patch)")
    hitboxes: bpy.props.BoolProperty(name="Melee hit shapes", default=True,
                                     description="Melee arcs and hit spheres from the server data patch (our "
                                                 "reading of the tables, not yet confirmed in game)")
    filter: bpy.props.StringProperty(name="Filter", description="Show motions containing this text")
    new_model: bpy.props.StringProperty(
        name="Model name", description="Empty: replace the stock suit's look. A new name (same length, e.g. "
                                       "zk9_00) makes a new model; the server then adds a unit for it")
    new_unit: bpy.props.StringProperty(name="Unit code", description="For a new model: the unit code the server "
                                                                     "should give it (default: the model name)")
    middle_distance: bpy.props.BoolProperty(
        name="Also at middle distance", default=True,
        description="Copy your full-detail edits into the game's middle-distance model")
    far_distance: bpy.props.BoolProperty(
        name="Rebuild the far model", default=True,
        description="When the full-detail parts or the textures changed: simplify them into the far model and paint "
                    "it from a small copy of the suit's textures (the stock far model would show the old shape)")
    export_motions: bpy.props.BoolProperty(
        name="Motions", default=True,
        description="Also export motions you changed (only changed bones are re-keyed). A new model gets its own "
                    "motion bank; for a stock suit they go into its bank, which other suits may share")
    new_bank: bpy.props.StringProperty(
        name="Bank name", description="Motion bank to write (default: a free ms_9xx for a new model, the suit's "
                                      "own bank otherwise)")
    out_dir: bpy.props.StringProperty(name="Folder", subtype="DIR_PATH",
                                      description="Where to write the files (default: Documents/PSU mods/<model>)")
    check_dir: bpy.props.StringProperty(name="Folder", subtype="DIR_PATH", description="A mod folder to check")
    check_units: bpy.props.StringProperty(name="Units", description="Unit codes to check tables for, comma "
                                                                    "separated (needs the server data patch)")
    # suit details (a new suit's package): name, levels, stats and skills per level, weapons
    d_filled: bpy.props.BoolProperty(default=False)
    d_donor: bpy.props.StringProperty()
    d_name: bpy.props.StringProperty(name="Name", description="The suit's name in game (English)")
    d_brief: bpy.props.StringProperty(name="Description", description="One line about the suit (optional)")
    d_levels: bpy.props.IntProperty(name="Levels", default=1, min=1, max=49, update=_levels_changed,
                                    description="How many levels the suit has (each has its own stats and skills)")
    d_show_level: bpy.props.IntProperty(name="Level", default=1, min=1, max=49,
                                        description="The level whose stats and skills are shown")
    d_level_list: bpy.props.CollectionProperty(type=PSU_LevelDetails)
    d_weapons: bpy.props.CollectionProperty(type=PSU_WeaponItem)


class _Panel:
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "PSU"


class PSU_PT_main(_Panel, bpy.types.Panel):
    bl_label = "PublicSupplyUnion"

    def draw(self, context):
        s = context.scene.psu
        col = self.layout.column()
        col.label(text=_status(), icon="INFO")
        col.prop(s, "suit")
        col.prop(s, "bank")
        col.prop(s, "lod")
        col.prop(s, "clips")
        row = col.row()
        row.prop(s, "weapons")
        row.prop(s, "hitboxes")
        col.operator("psu.import_suit", icon="IMPORT")


class PSU_PT_motions(_Panel, bpy.types.Panel):
    bl_label = "Motions"
    bl_parent_id = "PSU_PT_main"

    @classmethod
    def poll(cls, context):
        return _active_rig(context) is not None

    def draw(self, context):
        s = context.scene.psu
        rig = _active_rig(context)
        box = self.layout.column()
        box.label(text=f"{rig['psu_model']}, bank {rig['psu_bank'] or 'none'}")
        box.prop(s, "filter", icon="VIEWZOOM", text="")
        current = rig.animation_data.action if rig.animation_data else None
        if current is not None:
            box.label(text=lib("catalogue").describe(current.name), icon="PLAY")
        acts = [a for a in bpy.data.actions if "psu_clip" in a and a.slots and a.slots[0].name_display == rig.name
                and s.filter in a.name]
        for a in acts[:60]:
            box.operator("psu.play", text=a.name, depress=a == current).action = a.name
        if len(acts) > 60:
            box.label(text=f"... {len(acts) - 60} more: narrow the filter")
        box.label(text="Legs: the game's leg IK is not simulated yet", icon="ERROR")
        rt = self.layout.box()
        rt.label(text="Retarget animation", icon="ARMATURE_DATA")
        rt.prop(s, "rt_source")
        rt.prop(s, "rt_action")
        rt.prop(s, "rt_base")
        row = rt.row()
        row.prop(s, "rt_cycle")
        row.prop(s, "rt_native")
        row = rt.row()
        row.prop(s, "rt_arms")
        row.prop(s, "rt_plant")
        row.prop(s, "rt_knees")
        rt.prop(s, "rt_smooth")
        row = rt.row()
        row.operator("psu.retarget", icon="CON_ARMATURE")
        row.operator("psu.save_motion", icon="FILE_TICK")


_TEXTURE_SETS = {}


def _texture_sets(model):
    """{set: [detail levels]} of a suit's texture sets (cached: reading the paint pack takes a moment)"""
    if model not in _TEXTURE_SETS:
        tx = lib("textures").Textures(lib("containers.cpk").game(), model)
        out = {}
        for lod, sets in tx.lod_sets().items():
            for t in sets:
                out.setdefault(t, []).append(lod)
        _TEXTURE_SETS[model] = out
    return _TEXTURE_SETS[model]


_ROLE_ITEMS = [("col", "Colour", "col: the colour map (DXT5)"),
               ("gloss", "Gloss", "gloss: the gloss map (DXT5)"),
               ("chg_n2", "Paint regions", "chg_n2: alpha = which paint region a texel is (keep its values: they "
                                           "are region numbers, not shades); RGB = paint detail"),
               ("bump", "Bump", "bump: packed normal map in _Tex.bin (R = normal x, G = surface detail, B = 255, "
                                "A = normal y): not an ordinary RGB normal map")]


class PSU_OT_texture_save(bpy.types.Operator):
    """Save one of the suit's textures as a PNG (to paint in any image editor, then Replace)"""
    bl_idname = "psu.texture_save"
    bl_label = "Save texture as PNG"
    filepath: bpy.props.StringProperty(subtype="FILE_PATH")
    filter_glob: bpy.props.StringProperty(default="*.png", options={"HIDDEN"})
    tex_set: bpy.props.StringProperty()
    role: bpy.props.EnumProperty(items=_ROLE_ITEMS)

    def invoke(self, context, event):
        rig = _active_rig(context)
        self.filepath = os.path.join(_default_folder(), "textures", f"{rig['psu_model']}_{self.tex_set}_{self.role}.png")
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        rig = _active_rig(context)

        def run():
            tx = lib("textures").Textures(lib("containers.cpk").game(), rig["psu_model"])
            rgba = tx.get(self.tex_set, self.role)
            if rgba is None:
                raise ValueError(f"texture set {self.tex_set} has no {self.role} image")
            path = bpy.path.ensure_ext(bpy.path.abspath(self.filepath), ".png")
            os.makedirs(os.path.dirname(path), exist_ok=True)
            lib("dds").write_png(path, rgba)
            self.report({"INFO"}, f"Saved {rgba.shape[1]}x{rgba.shape[0]} to {path}")
            return {"FINISHED"}
        return guarded(self, "Save texture", run) or {"CANCELLED"}


class PSU_OT_texture_replace(bpy.types.Operator):
    """Use a PNG for one of the suit's textures (export writes it in the game's format)"""
    bl_idname = "psu.texture_replace"
    bl_label = "Replace texture"
    filepath: bpy.props.StringProperty(subtype="FILE_PATH")
    filter_glob: bpy.props.StringProperty(default="*.png", options={"HIDDEN"})
    tex_set: bpy.props.StringProperty()
    role: bpy.props.EnumProperty(items=_ROLE_ITEMS)
    clear: bpy.props.BoolProperty(default=False, options={"HIDDEN"})

    def invoke(self, context, event):
        if self.clear:
            return self.execute(context)
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        rig = _active_rig(context)
        key = f"psu_tex_{self.tex_set}_{self.role}"
        if self.clear:
            rig.pop(key, None)
            return {"FINISHED"}

        def run():
            rgba = lib("dds").read_png(bpy.path.abspath(self.filepath))  # readable now, not only at export
            rig[key] = self.filepath
            if self.role == "col":  # show it on the suit
                for img in bpy.data.images:
                    if img.get("psu_texture") == f"{rig['psu_model']}:{self.tex_set}:col":
                        h, w = rgba.shape[:2]
                        img.scale(w, h)
                        img.pixels.foreach_set((rgba[::-1].astype(np.float32) / 255.0).ravel())
                        img.update()
            self.report({"INFO"}, f"Set {self.tex_set} {self.role}: {self.filepath} ({rgba.shape[1]}x{rgba.shape[0]})")
            return {"FINISHED"}
        return guarded(self, "Replace texture", run) or {"CANCELLED"}


class PSU_PT_textures(_Panel, bpy.types.Panel):
    bl_label = "Textures"
    bl_parent_id = "PSU_PT_main"
    bl_options = {"DEFAULT_CLOSED"}

    @classmethod
    def poll(cls, context):
        return _active_rig(context) is not None

    def draw(self, context):
        rig = _active_rig(context)
        col = self.layout.column()
        col.label(text="Paint the colour maps in Texture Paint, or save any texture as PNG and replace it.")
        try:
            sets = _texture_sets(rig["psu_model"])
        except Exception as e:  # noqa: BLE001
            col.label(text=f"No texture sets: {e}", icon="ERROR")
            return
        where = {0: "full detail", 1: "middle", 2: "far"}
        for t, lods in sorted(sets.items()):
            box = col.box()
            box.label(text=f"Set {t}: " + ", ".join(where.get(x, str(x)) for x in sorted(lods)), icon="TEXTURE")
            for role, label, _ in _ROLE_ITEMS:
                row = box.row(align=True)
                row.label(text=label)
                op = row.operator("psu.texture_save", text="", icon="EXPORT")
                op.tex_set, op.role = t, role
                op = row.operator("psu.texture_replace", text="", icon="FILEBROWSER")
                op.tex_set, op.role, op.clear = t, role, False
                path = rig.get(f"psu_tex_{t}_{role}")
                if path:
                    row.label(text=os.path.basename(path))
                    op = row.operator("psu.texture_replace", text="", icon="X")
                    op.tex_set, op.role, op.clear = t, role, True
        col.label(text="Far set: rebuilt from the full-detail sets at export", icon="INFO")
        col.label(text="whenever a texture or the mesh changed. Leave it empty.")


class PSU_PT_export(_Panel, bpy.types.Panel):
    bl_label = "Export"
    bl_parent_id = "PSU_PT_main"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        s = context.scene.psu
        col = self.layout.column()
        rig = _active_rig(context)
        col.label(text=f"Suit: {rig['psu_model']}" if rig else "Select an imported suit", icon="ARMATURE_DATA")
        col.prop(s, "new_model")
        if s.new_model.strip():
            col.prop(s, "new_unit")
        col.prop(s, "middle_distance")
        col.prop(s, "far_distance")
        row = col.row()
        row.prop(s, "export_motions")
        row.prop(s, "new_bank", text="Bank")
        col.prop(s, "out_dir")
        col.operator("psu.export", icon="EXPORT")
        if s.new_model.strip():
            col.operator("psu.make_package", icon="PACKAGE")
        col.label(text="Edit Detail 0 meshes; new parts use this suit's own materials")
        col.label(text="Painted / replaced textures go in too (Textures panel)")


class PSU_PT_suit_details(_Panel, bpy.types.Panel):
    bl_label = "Suit details (PMU package)"
    bl_parent_id = "PSU_PT_main"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        s = context.scene.psu
        col = self.layout.column()
        if not s.new_model.strip():
            col.label(text="For a new suit: set a Model name in Export", icon="INFO")
            return
        rig = _active_rig(context)
        donor = (rig.get("psu_unit") or rig["psu_model"]) if rig else s.d_donor
        col.operator("psu.details_from_donor", icon="IMPORT",
                     text=f"Start from {donor}" if donor else "Start from the imported suit")
        if not s.d_filled:
            col.label(text="Fills stats, skills and weapons from the suit you imported", icon="INFO")
            return
        col.prop(s, "d_name")
        col.prop(s, "d_brief")
        col.prop(s, "d_levels")
        if len(s.d_level_list) < s.d_levels:
            col.label(text="Change Levels once more to add the new levels", icon="ERROR")
            return
        row = col.row(align=True)
        row.prop(s, "d_show_level")
        row.operator("psu.details_copy_up", icon="SORT_ASC")
        lv = s.d_level_list[min(s.d_show_level, s.d_levels) - 1]
        box = col.box()
        box.label(text=f"Lv{s.d_show_level} stats", icon="PROPERTIES")
        grid = box.grid_flow(columns=2, even_columns=True)
        stats = lib("unitpackage").STATS
        for name, (table, _, _) in stats.items():
            if table == "LEVEL":
                grid.prop(lv, name)
        box.label(text="Every level:")
        grid = box.grid_flow(columns=2, even_columns=True)
        for name, (table, _, _) in stats.items():
            if table != "LEVEL":
                grid.prop(s.d_level_list[0], name)
        box = col.box()
        box.label(text=f"Lv{s.d_show_level} skills ({len(lv.skills)}/16)", icon="MODIFIER")
        for i, sk in enumerate(lv.skills):
            row = box.row(align=True)
            row.prop(sk, "label")
            row.operator("psu.details_skill", text="", icon="X").index = i
        box.operator("psu.details_skill", text="Add skill", icon="ADD").index = -1
        box = col.box()
        box.label(text="Weapons (every level)", icon="TOOL_SETTINGS")
        for i, w in enumerate(s.d_weapons):
            row = box.row(align=True)
            row.prop(w, "slot")
            row.prop(w, "label")
            row.operator("psu.details_weapon", text="", icon="X").index = i
        row = box.row(align=True)
        for slot, label, _ in SLOT_ITEMS:
            op = row.operator("psu.details_weapon", text=f"Add {label.lower()}", icon="ADD")
            op.index, op.slot = -1, slot
        box.label(text="Shields, IK helpers and shared actions come from the donor")
        col.operator("psu.details_check", icon="CHECKMARK")
        col.operator("psu.make_package", icon="PACKAGE")


class PSU_PT_check(_Panel, bpy.types.Panel):
    bl_label = "Check a mod folder"
    bl_parent_id = "PSU_PT_main"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        s = context.scene.psu
        col = self.layout.column()
        col.prop(s, "check_dir")
        col.prop(s, "check_units")
        col.operator("psu.check", icon="CHECKMARK")


class PSU_PT_help(_Panel, bpy.types.Panel):
    bl_label = "Help"
    bl_parent_id = "PSU_PT_main"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        col = self.layout.column()
        col.label(text=f"PublicSupplyUnion {_PSU.__version__}")
        col.operator("psu.report", icon="HELP")
        col.label(text="Reports go to Documents/PSU mods/reports")


CLASSES = (PSU_Preferences, PSU_SkillItem, PSU_WeaponItem, PSU_LevelDetails, PSU_SceneSettings,
           PSU_OT_refresh_server, PSU_OT_retarget, PSU_OT_save_motion, PSU_OT_texture_save, PSU_OT_texture_replace,
           PSU_OT_import_suit, PSU_OT_play, PSU_OT_export, PSU_OT_make_package, PSU_OT_details_from_donor,
           PSU_OT_details_copy_up, PSU_OT_details_skill, PSU_OT_details_weapon, PSU_OT_details_check, PSU_OT_check,
           PSU_OT_report, PSU_PT_main, PSU_PT_motions, PSU_PT_textures, PSU_PT_export, PSU_PT_suit_details,
           PSU_PT_check, PSU_PT_help)


def register():
    _setup_log()
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.Scene.psu = bpy.props.PointerProperty(type=PSU_SceneSettings)
    _apply_prefs()
    LOG.info("registered, add-on %s, Blender %s", _PSU.__version__, bpy.app.version_string)


def unregister():
    del bpy.types.Scene.psu
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
