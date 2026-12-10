"""PublicSupplyUnion for Blender: view, edit and export Gundam Battle Operation 2 suits from your own game install.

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

# the format library: bundled inside the add-on (release zip), or the PublicSupplyUnion folder next to this one (dev)
try:
    _PSU = importlib.import_module(".psu", __package__)
except ImportError:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    _PSU = importlib.import_module("psu")


def lib(name):
    """a psu module by dotted name: lib('motion.bank')"""
    return importlib.import_module(f"{_PSU.__name__}.{name}")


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
        description="Gundam Battle Operation 2's install folder (the one holding game.cpk). Empty: found "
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
                                                     new_bank=s.new_bank.strip() or None)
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


# ---------------------------------------------------------------- UI
class PSU_SceneSettings(bpy.types.PropertyGroup):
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
                    "2 minutes for a Zaku), empty for none")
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
        description="Copy your full-detail edits into the game's middle-distance model (the far model keeps the "
                    "stock shape: it uses its own small texture)")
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
        row = col.row()
        row.prop(s, "export_motions")
        row.prop(s, "new_bank", text="Bank")
        col.prop(s, "out_dir")
        col.operator("psu.export", icon="EXPORT")
        col.label(text="Edit Detail 0 meshes; new parts use this suit's own materials")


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


CLASSES = (PSU_Preferences, PSU_SceneSettings, PSU_OT_refresh_server, PSU_OT_import_suit, PSU_OT_play, PSU_OT_export, PSU_OT_check,
           PSU_OT_report, PSU_PT_main, PSU_PT_motions, PSU_PT_export, PSU_PT_check, PSU_PT_help)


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
