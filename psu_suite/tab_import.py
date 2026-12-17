"""tab_import.py - Import package / Export package windows (psu_suite.package does the work; this draws it).

Import: open a .pmupkg, see every change it would make (grouped by section and suit/weapon/skill, with the author's
start value, your current value and theirs), tick what you want, Apply ticked. Applying only changes the suite's
working copy: Save makes it live, Revert undoes it. Each import is logged in <workspace>/data/imports/.

Export: the changes since a base (the last save, or in the balance suite the master it started from), each with a
tick box, written as a package to send to the server owner.
"""
import copy
import json
import os
import re
from datetime import datetime

from imgui_bundle import ImVec2, imgui

from . import package as K
from . import ui as U
from .workspace import ROOT

STATE_COLOR = {K.CLEAN: None, K.ALREADY: "dim", K.CONFLICT: "warn"}
TITLES = dict(K.SECTION_TITLES, newUnits="New suit")


def required(it):
    """fields a new suit can't do without once it is taken at all (its donor and level count)"""
    return it.path[0] == "newUnits" and len(it.path) == 3 and it.path[2] in ("from", "levels")


def model_item(it):
    """the line that makes the suit wear the package's model: its files go in exactly when this is ticked"""
    return it.path[0] == "newUnits" and it.path[2:] == ["look", "ユニットモデル"]


class Labels:
    """English names for paths and values (suits, weapons, skills, columns); falls back to the raw keys."""

    def __init__(self, app):
        self.app = app
        self._tune = None
        self._data = None
        self._rowcache = {}

    @property
    def data(self):
        """the game's tables (the data patch without the server's edits): what a raw table row is, its unedited cells"""
        if self._data is None:
            try:
                from . import suite_data
                self._data = suite_data.PatchData()
            except Exception:
                self._data = False
        return self._data or None

    def table_row(self, fname, table, row):
        """what a raw table row is, in words: a melee row names its melee weapons and the suit it is for; a row keyed
        by a code names that suit or weapon"""
        key = (fname, table, row)
        if key in self._rowcache:
            return self._rowcache[key]
        out = f"{fname} {table} row {row}"
        d = self.data
        try:
            i = int(row)
            rows = d.rows(fname, table) if d else []
            if d and i >= len(rows):
                out += " (a row the server added: a new suit's or weapon's)"
            elif d:
                r = rows[i]
                N = self.app.N
                if fname == "weapon_param.bin" and table == "INFIGHT":
                    out = self._melee_row(d, r, i)
                elif isinstance(r[0], str) and r[0] not in ("", "-"):
                    name = N.weapon(r[0]) if fname.startswith("weapon") else N.unit(r[0])
                    out += f": {name} [{r[0]}]" if name != r[0] else f": {r[0]}"
        except (ValueError, KeyError, IndexError, TypeError):
            pass
        self._rowcache[key] = out
        return out

    def _melee_row(self, d, r, i):
        """INFIGHT row = (melee number, suit row; 0 = any suit): the melee weapons with that number (弾タイプ 11,
        個別パラメータID = the number), those the suit carries first"""
        N = self.app.N
        h = d.header("weapon_param.bin", "INFIGHT")
        num, unit_row = r[h.index("格闘番号")], r[h.index("ユニットコード")]
        uh = d.header("weapon_param.bin", "UNIQUE")
        ct, cp = uh.index("弾タイプ"), uh.index("個別パラメータID")
        wrows = d.rows("weapon_param.bin", "UNIQUE")
        melee = [w[0] for w in wrows if w[ct] == 11 and w[cp] == num]
        units = [u[0] for u in d.rows("unit_param.bin", "UNIQUE")]
        suit = units[unit_row] if unit_row and unit_row < len(units) else None
        if suit:
            carried = set()
            for e in d.rows("weapon_equip_param.bin", "UNIQUE"):
                if e[0] == unit_row:
                    carried |= {wrows[e[1 + 3 * k]][0] for k in range(16) if e[1 + 3 * k]}
            mine = [w for w in melee if w in carried]
            melee = mine or melee
        names = ", ".join(N.weapon(w) for w in melee[:3]) + (f" +{len(melee) - 3} more" if len(melee) > 3 else "")
        who = f"on {N.unit(suit)}" if suit else "on any suit without its own row"
        return f"Melee row {i}: melee #{num} ({names or 'no weapon uses it'}) {who}"

    def table_cell(self, path):
        """the unedited game value of a tableEdits cell, or None"""
        d = self.data
        if not d or len(path) != 5:
            return None
        try:
            fname, table, row, col = path[1], path[2], int(path[3]), path[4]
            h = d.header(fname, table)
            m = re.fullmatch(r"#(\d+)", col)
            c = int(m.group(1)) if m else h.index(col)
            return d.rows(fname, table)[row][c]
        except (ValueError, KeyError, IndexError, TypeError):
            return None

    @property
    def tune(self):
        if self._tune is None:
            try:
                from . import events_model as G
                from .legacy_tk import TuningData
                self._tune = TuningData(self.app.N, G.capture())
            except Exception:
                self._tune = False
        return self._tune or None

    @staticmethod
    def col(name, header=None):
        from . import columns as C
        m = re.fullmatch(r"#(\d+)", name)
        if m and header is not None and int(m.group(1)) < len(header):
            name = str(header[int(m.group(1))])
        en = C.WEAPON_EN.get(name) or C.SUB_EN.get(name) or C._unit_en(name)
        return en if en == name else f"{en} ({name})"

    def group(self, path):
        """(key, label) of the suit / weapon / skill / table row a change belongs to"""
        s = path[0]
        N = self.app.N
        if s == "units" and len(path) > 1:
            code, _, lv = path[1].partition("@")
            return tuple(path[:2]), f"{N.unit(code)}" + (f" Lv{lv}" if lv else "")
        if s in ("weaponTuning", "weaponRows") and len(path) > 1:
            return tuple(path[:2]), N.weapon(path[1])
        if s == "skillTuning" and len(path) > 1:
            t = self.tune
            lab = t.key_label.get(path[1], path[1]) if t else path[1]
            return tuple(path[:2]), lab
        if s == "tableEdits" and len(path) > 3:
            return tuple(path[:4]), self.table_row(path[1], path[2], path[3])
        if s == "newUnits" and len(path) > 1:
            return tuple(path[:2]), f"New suit {path[1]}"
        return tuple(path[:1]), s

    def field(self, path, gkey):
        rest = path[len(gkey):]
        s = path[0]
        N = self.app.N
        if s == "units" and rest:
            if rest[0] == "level_cells" and len(rest) == 2 and rest[1].isdigit() and int(rest[1]) < 16:
                return f"Skill slot {int(rest[1]) + 1}"
            hdr = {"level_cells": N.lh, "unique_cells": N.unique_header}.get(rest[0])
            if hdr is not None and len(rest) == 2:
                return ("Lv " if rest[0] == "level_cells" else "") + self.col(rest[1], hdr)
            return {"skills_all_levels": "Skills (all levels)", "equip": "Loadout", "melee_power": "Melee power",
                    "hide_weapons": "Hidden weapons", "pve_moves": "Battle Simulator moves"}.get(rest[0], "/".join(rest))
        if s == "weaponTuning" and rest:
            if rest[0] == "levels" and len(rest) == 3:
                return f"Lv{rest[1]} " + self.col(rest[2])
            if rest[0] == "unique" and len(rest) == 2:
                return self.col(rest[1])
        if s == "skillTuning" and rest:
            return {"cond": "Condition", "cv1": "Condition value 1", "cv2": "Condition value 2", "time": "Duration",
                    "effects": "Effects"}.get(rest[0], "/".join(rest))
        if s == "newUnits" and rest:
            return {"from": "Copied from (donor)", "levels": "Levels", "name": "Name", "brief": "Description",
                    "look": "Wears model (its files go in with this)"}.get(rest[0], "/".join(rest)) \
                if len(rest) <= 2 and rest[0] != "palette" else (
                    f"Default paint, region {rest[2]}" if rest[:2] == ["palette", "colors"] else "/".join(rest))
        if s == "tableEdits" and rest:
            from . import columns as C
            m = re.fullmatch(r"#(\d+)", rest[0])
            idx = int(m.group(1)) if m else None
            if idx is None and self.data:  # a named column: its position finds the same English name
                try:
                    idx = list(self.data.header(path[1], path[2])).index(rest[0])
                except (ValueError, KeyError, TypeError):
                    idx = None
            if idx is not None and path[1] == "weapon_param.bin":
                en = {"INFIGHT": C.INFIGHT_EN, "SLASH": C.SLASH_EN, "STRIKE": C.STRIKE_EN}.get(path[2], {})
                if idx in en:
                    return f"{en[idx]} ({rest[0]})"
            return self.col(rest[0])
        return "/".join(rest) or "(whole entry)"

    def value(self, path, v):
        if v is K.MISSING:
            if path[0] == "tableEdits":
                g = self.table_cell(path)
                if g is not None:
                    return f"game: {g}"
            return "(not set)"
        t = self.tune
        if path[0] == "skillTuning" and path[-1] == "effects" and isinstance(v, list) and t:
            return "; ".join(f"{t.effects.get(str(e[0]), {}).get('name', '?')} [{e[0]}] {e[1]}"
                             for e in v if isinstance(e, list) and len(e) == 2) or "(none)"
        if (path[0] == "units" and len(path) == 4 and path[2] == "level_cells" and path[3].isdigit()
                and int(path[3]) < 16 and isinstance(v, int)):
            return self.skill_name(v)
        if path[0] == "newUnits" and path[2:3] == ["from"] and isinstance(v, str):
            return self.app.N.unit(v)
        if path[0] == "units" and path[2:3] == ["equip"] and isinstance(v, list):
            return ", ".join(self.app.N.weapon(w[0]) if isinstance(w, list) and w else str(w) for w in v)
        if path[0] == "skillTuning" and path[-1] == "cond" and isinstance(v, int) and t:
            return f"{t.conds.get(str(v), {}).get('name', 'Always on' if v == 0 else '?')} [{v}]"
        s = json.dumps(v, ensure_ascii=False) if not isinstance(v, str) else v
        return s if len(s) <= 160 else s[:157] + "..."

    def skill_name(self, row):
        if not row:
            return "(empty)"
        if getattr(self, "_skill_codes", None) is None:
            try:
                from . import suite_data
                self._skill_codes = [r[0] for r in suite_data.PatchData().rows("skill_param.bin", "UNIQUE")]
            except Exception:
                self._skill_codes = []
        code = self._skill_codes[row] if row < len(self._skill_codes) else None
        return self.app.N.skill(code) if isinstance(code, str) else f"skill row {row}"

    def carriers(self, path):
        """who else a skill change reaches (skills are shared rows: one edit buffs every suit carrying it)"""
        t = self.tune
        if path[0] != "skillTuning" or not t:
            return ""
        row = t.skill_row.get(path[1])
        on = sorted(t.holders.get(row, [])) if row is not None else []
        return f"carried by {len(on)}: " + ", ".join(on[:4]) + (" ..." if len(on) > 4 else "") if on else ""


class Packages:
    """the Import and Export windows; draw() once per frame from the app"""

    def __init__(self, app):
        self.app = app
        self.labels = Labels(app)
        self.imp = None     # {"pkg", "items", "groups", "path"}
        self.exp = None     # {"items", "title", "author", "notes"}
        self.dialog = None  # (portable file dialog, what for)
        self.filter = {"conflicts": False, "hidden": False}
        self.log_dir = os.path.join(ROOT, "data", "imports")

    # ---------- opening ----------

    def ask_import(self):
        from imgui_bundle import portable_file_dialogs as pfd
        self.dialog = (pfd.open_file("Import package", "", ["PMU package", "*" + K.EXT, "All files", "*"]), "import")

    def open_import(self, path):
        try:
            pkg, files = K.read(path)
        except K.PackageError as err:
            self.app.dlg.error(f"Can't import {os.path.basename(path)}: {err}")
            return
        plan = None
        if pkg["kind"] == "unit":
            from . import unitimport
            try:
                plan = unitimport.plan(pkg, files, self.app.ev)
            except K.PackageError as err:
                self.app.dlg.error(f"Can't import {os.path.basename(path)}: {err}")
                return
            items = [K.Item(c, K.get(self.app.ev, c["path"])) for c in plan.changes]
        else:
            items = K.review(pkg, self.app.ev)
        self.imp = {"pkg": pkg, "items": items, "groups": self.group(items), "path": path, "files": files,
                    "plan": plan}

    def group(self, items):
        """[(section, [(group key, label, [items])])] in package order"""
        secs = {}
        for it in items:
            gkey, lab = self.labels.group(it.path)
            g = secs.setdefault(it.path[0], {}).setdefault(gkey, [lab, []])
            g[1].append(it)
        return [(s, [(k, v[0], v[1]) for k, v in gs.items()]) for s, gs in secs.items()]

    def base(self):
        """what an export is measured against: the master (balance suite) or the last save"""
        return getattr(self.app, "master", None) or self.app.saved

    def open_export(self):
        ev = self.app.tidy(copy.deepcopy(self.app.ev))
        base = self.app.tidy(copy.deepcopy(self.base()))
        pkg = K.make(base, ev)
        if not pkg["changes"]:
            self.app.dlg.info("Nothing to export: no balance changes since "
                              + ("the master you started from." if getattr(self.app, "master", None) else "the last save."))
            return
        items = K.review(pkg, base)  # against the base every change is "clean": all ticked
        old = self.exp or {}
        left = sorted(k for k in set(ev) | set(base) if k not in K.BALANCE and ev.get(k) != base.get(k))
        self.exp = {"pkg": pkg, "base": base, "ev": ev, "items": items, "groups": self.group(items), "left": left,
                    "title": old.get("title", ""), "author": old.get("author", ""), "notes": old.get("notes", "")}

    # ---------- frame ----------

    def draw(self):
        if self.dialog is not None and self.dialog[0].ready(0):
            d, kind = self.dialog
            self.dialog = None
            res = d.result()
            if kind == "import" and res:
                self.open_import(res[0])
            elif kind == "export" and res:
                self.write_export(res)
        if self.imp is not None:
            self.draw_import()
        if self.exp is not None:
            self.draw_export()

    def window(self, pid):
        if not imgui.is_popup_open(pid):
            imgui.open_popup(pid)
        vp = imgui.get_main_viewport()
        imgui.set_next_window_size(ImVec2(vp.size.x * 0.9, vp.size.y * 0.88), imgui.Cond_.appearing)
        imgui.set_next_window_pos(vp.get_center(), imgui.Cond_.appearing, ImVec2(0.5, 0.5))
        return imgui.begin_popup_modal(pid, None, 0)[0]

    def draw_import(self):
        imp = self.imp
        pkg, items = imp["pkg"], imp["items"]
        if not self.window("Import package##import"):
            return
        imgui.text(f"{pkg.get('title') or os.path.basename(imp['path'])}")
        U.note(f"{'Unit' if pkg['kind'] == 'unit' else 'Balance'} package by {pkg.get('author') or '(no name)'}, "
               f"made {pkg.get('made', '?')}.")
        if pkg.get("notes"):
            imgui.push_text_wrap_pos(0)
            imgui.text_disabled("Notes: " + pkg["notes"])
            imgui.pop_text_wrap_pos()
        plan = imp.get("plan")
        if plan is not None:
            U.note(f"New suit {plan.code}" + (f", wearing its own model {plan.model}" if plan.model else "") +
                   f". Files for data/models/{plan.model or plan.code}/ (Save delivers them to players):")
            for n, b in sorted(imp["files"].items()):
                imgui.bullet_text(f"{n}  ({len(b):,} bytes)")
            for n in plan.notes:
                U.warn(n)
        elif pkg.get("base", {}).get("master") != K.master_hash(self.app.ev):
            U.warn("It was made from different balance data than yours now (an older master, or you changed things "
                   "since). Changes where your value is not the one they started from are conflicts: orange, unticked.")
        n = {s: sum(1 for it in items if it.state == s) for s in (K.CLEAN, K.CONFLICT, K.ALREADY)}
        hidden = sum(1 for it in items if it.hidden)
        U.note(f"{len(items)} changes: {n[K.CLEAN]} new, {n[K.CONFLICT]} conflicts, {n[K.ALREADY]} you already have; "
               f"{hidden} in fields without a plain name (marked ⚑: unnamed columns, skill effects, raw tables).")
        self.draw_filters("##imp")
        self.draw_groups(imp["groups"], show_current=True)
        imgui.separator()
        ticked = sum(1 for it in items if it.ticked and it.state != K.ALREADY)
        if U.button(f"Apply {ticked} ticked", ticked > 0, 160):
            self.apply_import()
            imgui.close_current_popup()
        imgui.same_line()
        if imgui.button("Cancel", ImVec2(110, 0)):
            self.imp = None
            imgui.close_current_popup()
        imgui.same_line()
        U.note("Applying changes the suite's working copy only: Save makes it live, Revert undoes it.")
        imgui.end_popup()

    def draw_filters(self, sid):
        f = self.filter
        ch, v = imgui.checkbox("Only conflicts" + sid, f["conflicts"])
        if ch:
            f["conflicts"] = v
        imgui.same_line()
        ch, v = imgui.checkbox("Only ⚑ fields" + sid, f["hidden"])
        if ch:
            f["hidden"] = v
        imgui.same_line()
        U.search(sid + "search", "Search suits, weapons, skills, fields", 320)

    def shown(self, it, gl, ws):
        f = self.filter
        if f["conflicts"] and it.state != K.CONFLICT or f["hidden"] and not it.hidden:
            return False
        return not ws or U.matches(ws, gl, self.labels.field(it.path, self.labels.group(it.path)[0]))

    def draw_groups(self, groups, show_current):
        ws = U.words(U.query("##impsearch" if show_current else "##expsearch"))
        imgui.begin_child("##groups", ImVec2(0, -imgui.get_frame_height_with_spacing() - 8))
        for sec, gs in groups:
            vis = [(k, lab, [it for it in its if self.shown(it, lab, ws)]) for k, lab, its in gs]
            vis = [g for g in vis if g[2]]
            if not vis:
                continue
            if not imgui.collapsing_header(f"{TITLES.get(sec, sec)} ({sum(len(g[2]) for g in vis)})##{sec}",
                                           imgui.TreeNodeFlags_.default_open):
                continue
            for gkey, lab, its in vis:
                self.draw_group(gkey, lab, its, show_current)
        imgui.end_child()

    def draw_group(self, gkey, lab, its, show_current):
        live = [it for it in its if it.state != K.ALREADY]
        on = sum(1 for it in live if it.ticked)
        imgui.push_id("/".join(gkey))
        mixed = 0 < on < len(live)
        if mixed:
            imgui.push_item_flag(imgui.ItemFlags_.mixed_value, True)
        ch, v = imgui.checkbox("##all", bool(live) and on == len(live))
        if mixed:
            imgui.pop_item_flag()
        if ch:
            for it in live:
                it.ticked = v
        imgui.same_line()
        badge = ""
        if any(it.state == K.CONFLICT for it in its):
            badge += "  conflict"
        if any(it.hidden for it in its):
            badge += "  ⚑"
        carr = self.labels.carriers(list(gkey))
        opened = imgui.tree_node_ex(f"{lab}  ({on}/{len(live)} ticked){badge}###g",
                                    imgui.TreeNodeFlags_.default_open if len(its) <= 6 else 0)
        if carr:
            U.hover("This skill row is shared: " + carr + ". Changing it changes every one of them.")
        if opened:
            ncol = 5 if show_current else 4
            if U.begin_table("##rows", ncol):
                U.columns(("", 24), ("Field", 280), "Started from" if show_current else "Was",
                          *(["Yours now"] if show_current else []), "Theirs" if show_current else "Now")
                for it in its:
                    self.draw_row(it, gkey, show_current)
                imgui.end_table()
            imgui.tree_pop()
        imgui.pop_id()

    def draw_row(self, it, gkey, show_current):
        L = self.labels
        imgui.table_next_row()
        imgui.table_next_column()
        imgui.push_id("/".join(it.path))
        if it.state == K.ALREADY:
            imgui.text_disabled("=")
            U.hover("You already have this value.")
        elif required(it):
            it.ticked = any(o.ticked for o in self.imp["items"] if o.path[:2] == it.path[:2]) if self.imp else True
            imgui.text_disabled("•")
            U.hover("Needed by the new suit: it goes in when anything of the suit does.")
        else:
            ch, v = imgui.checkbox("##t", it.ticked)
            if ch:
                it.ticked = v
        imgui.pop_id()
        col = {K.CONFLICT: U.WARN, K.ALREADY: None}.get(it.state)
        imgui.table_next_column()
        name = ("⚑ " if it.hidden else "") + L.field(it.path, gkey)
        if col is not None:
            imgui.text_colored(col, name)
        elif it.state == K.ALREADY:
            imgui.text_disabled(name)
        else:
            imgui.text(name)
        U.hover("/".join(it.path) + ("\nConflict: your current value is not the one they started from." if
                                    it.state == K.CONFLICT else ""))
        vals = [it.old] + ([it.current] if show_current else []) + [it.new]
        for v in vals:
            imgui.table_next_column()
            imgui.push_text_wrap_pos(0)
            imgui.text(L.value(it.path, v))
            imgui.pop_text_wrap_pos()

    def apply_import(self):
        imp = self.imp
        self.imp = None
        items = imp["items"]
        plan = imp.get("plan")
        if plan is not None:
            for it in items:
                if required(it):
                    it.ticked = any(o.ticked for o in items if o.path[:2] == it.path[:2])
        try:
            ev, n = K.apply(self.app.ev, items)
        except K.PackageError as err:
            self.app.dlg.error(f"Import failed (nothing was changed): {err}")
            return
        written = []
        if plan is not None and plan.model and any(model_item(it) and it.ticked for it in items):
            from .newweapons import MODELS
            base = os.path.join(MODELS, plan.model)
            try:
                for name, data in sorted(imp["files"].items()):
                    dst = os.path.join(base, *name.split("/"))
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    with open(dst + ".part", "wb") as f:
                        f.write(data)
                    os.replace(dst + ".part", dst)
                    written.append(dst)
            except OSError as err:
                self.app.dlg.error(f"Import failed writing {name}: {err} (nothing was changed in the suite)")
                return
        self.app.ev = ev
        for t in self.app.tabs:
            if hasattr(t, "reset"):
                t.reset()
        self.app.register_new_units()
        self.app.register_new_weapons()
        try:
            d = self.log_dir
            os.makedirs(d, exist_ok=True)
            stem = re.sub(r"[^\w\- ]+", "_", imp["pkg"].get("title") or "package")[:60]
            with open(os.path.join(d, datetime.now().strftime("%Y-%m-%d %H%M%S ") + stem + ".json"), "w",
                      encoding="utf-8") as f:
                json.dump(K.log_entry(imp["pkg"], items), f, ensure_ascii=False, indent=1)
        except OSError:
            pass
        self.app.status = (f"Imported {n} change(s)" + (f" and {len(written)} file(s)" if written else "") +
                           f" from {imp['pkg'].get('title') or 'a package'}: not saved yet.")

    # ---------- export ----------

    def draw_export(self):
        exp = self.exp
        if not self.window("Export package##export"):
            return
        U.note("Every change since " + ("the master you started from" if getattr(self.app, "master", None)
                                        else "the last save") + ". Untick what you don't want to send.")
        if exp["left"]:
            U.warn("Not in the package (a balance package carries only unit, weapon and skill changes): "
                   + ", ".join(exp["left"]) + ".")
        for key, label, hint in (("title", "Title", "e.g. Federation melee pass"), ("author", "Your name", ""),):
            imgui.set_next_item_width(420)
            ch, v = imgui.input_text_with_hint(label + "##exp" + key, hint, exp[key])
            if ch:
                exp[key] = v
        ch, v = imgui.input_text_multiline("Notes##expnotes", exp["notes"], ImVec2(600, 60))
        if ch:
            exp["notes"] = v
        self.draw_filters("##exp")
        self.draw_groups(exp["groups"], show_current=False)
        imgui.separator()
        ticked = [it for it in exp["items"] if it.ticked]
        if U.button(f"Save {len(ticked)} change(s) as package...", bool(ticked) and self.dialog is None, 260):
            from imgui_bundle import portable_file_dialogs as pfd
            stem = re.sub(r"[^\w\- ]+", "_", exp["title"] or "balance")[:60]
            self.dialog = (pfd.save_file("Save package", stem + K.EXT, ["PMU package", "*" + K.EXT]), "export")
        imgui.same_line()
        if imgui.button("Close", ImVec2(110, 0)):
            self.exp = None
            imgui.close_current_popup()
        imgui.end_popup()

    def write_export(self, path):
        exp = self.exp
        if exp is None:
            return
        if not path.lower().endswith(K.EXT):
            path += K.EXT
        only = [it.path for it in exp["items"] if it.ticked]
        pkg = K.make(exp["base"], exp["ev"], title=exp["title"], author=exp["author"], notes=exp["notes"], only=only)
        try:
            K.write(path, pkg)
        except (OSError, K.PackageError) as err:
            self.app.dlg.error(f"Couldn't write the package: {err}")
            return
        self.exp = None
        self.app.dlg.info(f"Wrote {len(pkg['changes'])} change(s) to {path}.")
