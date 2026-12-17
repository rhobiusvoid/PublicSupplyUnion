"""tab_gamedata.py - the Game Data tab of the PMU suite: everything in the data patch, with English names and links.

  Suits          every suit: its level rows (stats, skills by name), weapon lists, melee motions and all its values
  Weapons        every weapon value in categories, what it focuses / splits into, its projectile or melee rows
  Skills         every skill row: perk row, trigger condition and effects by name, who carries it
  Effects        the effect and condition catalogue (tools/perk_effects.json) with search
  Melee motions  weapon_param INFIGHT: each suit's swings per melee number (N / down / side damage factors, cancel
                 frames, combo factors) and the SLASH / STRIKE trajectory rows they use; editable
  All tables     any table of any file; pick a row to edit it (events.json tableEdits, applied at Save)
Read-only views link to the editing tabs (Unit Changes, Weapon Tuning, Skill Tuning).
"""
import json
import os

from imgui_bundle import ImVec2, imgui

from . import columns as C
from . import ui as U
from .tuning import cell_editor, row_editor, table_edits

from .workspace import TOOLS as HERE  # the workspace's tools folder (events.json, data files)
WP = "weapon_param.bin"


class GameDataTab:
    title = "Game Data"

    def __init__(self, app):
        self.app = app
        self.ready = False
        self.sub = None
        self.unit = None
        self.weapon = None
        self.skill = None
        self.melee_no = None
        self.melee_row = None
        self.file = "weapon_param.bin"
        self.table = "INFIGHT"
        self.row = None
        self.want_sub = None

    def show_melee(self, number, row=None):
        self.melee_no, self.melee_row = number, row
        self.want_sub = "Melee motions"

    def load(self):
        app, D, N = self.app, self.app.data, self.app.N
        wt = app.tab("Weapon Tuning")
        if not wt.ready:
            wt.load()
        self.wt = wt
        self.cat = json.load(open(os.path.join(HERE, "perk_effects.json"), encoding="utf-8"))
        self.perks = D.rows("perk_param.bin", "UNIQUE")
        self.skills = D.rows("skill_param.bin", "UNIQUE")
        self.infight = D.rows(WP, "INFIGHT")
        self.unit_items = [(N.unit(c), c) for c in N.P.units()]
        self.weapon_items = wt.items
        self.skill_items = []
        for i, r in enumerate(self.skills):
            lab = N.skill_by_id(i) if i else ""
            if lab:
                self.skill_items.append((f"{lab}" if not lab.startswith("(unnamed") else lab, i))
        self.ready = True

    def draw(self):
        if not self.ready:
            if getattr(self, "_shown", False):
                self.load()
            self._shown = True
            imgui.text("Loading every table...")
            return
        if imgui.begin_tab_bar("##gd"):
            for name, fn in (("Suits", self.draw_suits), ("Weapons", self.draw_weapons), ("Skills", self.draw_skills),
                             ("Effects & conditions", self.draw_effects), ("Melee motions", self.draw_melee),
                             ("All tables", self.draw_tables)):
                flags = imgui.TabItemFlags_.set_selected if self.want_sub == name else 0
                if imgui.begin_tab_item(name, None, flags)[0]:
                    fn()
                    imgui.end_tab_item()
            self.want_sub = None
            imgui.end_tab_bar()

    # ---------------------------------------------------------------- suits

    def draw_suits(self):
        N = self.app.N
        imgui.begin_child("##l", ImVec2(330, 0))
        ws = U.search("##uq", "Search suits (name or code)")
        items = [(n, c) for n, c in self.unit_items if U.matches(ws, n, c)]
        imgui.text_disabled(f"{len(items)} suits")
        self.unit = U.select_list("##ul", items, self.unit)
        imgui.end_child()
        imgui.same_line()
        imgui.begin_child("##r", ImVec2(0, 0))
        if self.unit:
            self.draw_suit(self.unit)
        else:
            U.note("Pick a suit. Everything here is read-only; \"Change this suit\" adds it to Unit Changes.")
        imgui.end_child()

    def draw_suit(self, code):
        N, D = self.app.N, self.app.data
        urow = N.row_of(code)
        uq = N.unique_table[urow]
        imgui.text(N.unit(code))
        imgui.same_line()
        if imgui.button("Change this suit (Unit Changes)"):
            units = self.app.ev.setdefault("units", [])
            ut = self.app.tab("Unit Changes")
            idx = next((i for i, u in enumerate(units) if u["code"] == code), None)
            if idx is None:
                units.append({"code": code, "level": min(N.P.levels.get(code, [1]))})
                idx = len(units) - 1
            ut.cur = idx
            self.app.goto(ut.title)
        lh = N.lh
        levels = sorted(lv for (u, lv) in N.level_rows if u == urow)
        imgui.separator_text("Level rows")
        cols = ["HP", "耐実弾装甲", "耐ビーム装甲", "耐格闘装甲", "射撃補正", "格闘補正", "コスト", "リスポーン時間", "スラスター最大値",
                "走り速度", "購入DP値", "年"]
        if U.begin_table("##lv", len(cols) + 1, min(len(levels), 8) * imgui.get_text_line_height_with_spacing() + 30):
            U.columns(("Lv", 40), *[(C.WEAPON_EN.get(k) or __import__("psu_suite.legacy_tk", fromlist=["x"]).en_col(k), 90) for k in cols])
            for lv in levels:
                r = N.level_rows[(urow, lv)]
                U.row_cells(lv, *[r[lh.index(k)] - (100 if k in ("射撃補正", "格闘補正") else 0) for k in cols])
            imgui.end_table()
        imgui.separator_text("Skills by level")
        for lv in levels:
            r = N.level_rows[(urow, lv)]
            sk = [N.skill_by_id(r[lh.index(c)]) for c in N.skill_cols if r[lh.index(c)]]
            if imgui.tree_node(f"Lv{lv}: {len(sk)} skills##sk{lv}"):
                for s in sk:
                    imgui.bullet_text(s)
                imgui.tree_pop()
        imgui.separator_text("Weapons")
        eq = N.equip_raw.get(urow, {})
        for k, title in (("main", "Main"), ("melee", "Melee"), ("all", "All equipment")):
            imgui.text(f"{title}:")
            for e in eq.get(k, []):
                imgui.same_line()
                if imgui.small_button(f"{N.weapon(e[0]).split(' [')[0]} (Lv{e[1]})##{k}{e[0]}"):
                    self.weapon = e[0]
                    self.want_sub = "Weapons"
        imgui.separator_text("Melee motions of its own")
        own = [(i, r) for i, r in enumerate(self.infight) if r[1] == urow]
        if not own:
            imgui.text_disabled("None in the game's data: its melee weapons use the default rows (a new suit's "
                                "rows are made at Save; Weapon Tuning > Melee swings edits them).")
        for i, r in own:
            if imgui.small_button(f"INFIGHT row {i}: melee no {r[0]}, N {r[23]}% / down {r[28]}% / side {r[33]}%, {r[38]}%##m{i}"):
                self.show_melee(r[0], i)
        imgui.separator_text("Every suit-wide value")
        header = N.unique_header
        labels = [__import__("psu_suite.legacy_tk", fromlist=["x"]).en_col(h) for h in header]
        cats = C.categorize(header, C.UNIT_CATEGORIES)
        cell_editor(f"gdu{code}", header, labels, uq, {}, cats, readonly=set(range(len(header))), height=320)

    # ---------------------------------------------------------------- weapons

    def draw_weapons(self):
        N, wt = self.app.N, self.wt
        imgui.begin_child("##l", ImVec2(360, 0))
        ws = U.search("##wq", "Search weapons (name or code)")
        kinds = getattr(self, "wkind", None)
        ch, v = U.choice("Kind##wk", kinds, [("all kinds", None)] + [(f"{n}", k) for k, n in C.WEAPON_KINDS.items()], 200)
        if ch:
            self.wkind = v
        ix = wt.ix
        items = [(n, c) for n, c in self.weapon_items if U.matches(ws, n, c) and
                 (getattr(self, "wkind", None) is None or wt.urows[wt.index[c]][ix["兵装種別"]] == self.wkind)]
        imgui.text_disabled(f"{len(items)} weapons")
        self.weapon = U.select_list("##wl", items, self.weapon)
        imgui.end_child()
        imgui.same_line()
        imgui.begin_child("##r", ImVec2(0, 0))
        if self.weapon:
            c = self.weapon
            imgui.text(wt.name(c))
            imgui.same_line()
            if imgui.button("Tune this weapon (Weapon Tuning)"):
                self.app.open_weapon(c)
            wt.draw_links(c)
            if wt.cur != c and wt.cur in wt.index and getattr(self, "_follow", None) != wt.cur:
                pass
            imgui.separator_text("Every value")
            i = wt.index[c]
            cell_editor(f"gdw{c}", wt.uh, wt.labels, wt.urows[i], {}, wt.cats, wt.explain,
                        readonly=set(range(len(wt.uh))), height=340)
            imgui.separator_text("Levels")
            rows = sorted(wt.levels.get(c, []), key=lambda r: r[1])
            if U.begin_table("##wlv", len(wt.lh), 200, flags=imgui.TableFlags_.scroll_x):
                U.columns(*[(C.WEAPON_EN.get(h, h), 90) for h in wt.lh])
                for r in rows:
                    U.row_cells(*r)
                imgui.end_table()
        else:
            U.note("Pick a weapon. Links: what it turns into when focused, what fires with it, what it splits into, its "
                   "projectile row and its melee motions.")
        imgui.end_child()

    # ---------------------------------------------------------------- skills

    def draw_skills(self):
        N = self.app.N
        imgui.begin_child("##l", ImVec2(420, 0))
        ws = U.search("##sq", "Search skills (name, code, row, effect)")
        eff_names = self.cat["effects"]
        items = []
        for lab, i in self.skill_items:
            p = self.perks[self.skills[i][2]] if 0 <= self.skills[i][2] < len(self.perks) else None
            extra = " ".join(eff_names.get(str(p[6 + 2 * j]), {}).get("name", "") for j in range(16) if p and p[6 + 2 * j]) if ws else ""
            if U.matches(ws, lab, i, extra):
                items.append((f"[{i}] {lab}", i))
        imgui.text_disabled(f"{len(items)} skills")
        self.skill = U.select_list("##sl", items, self.skill)
        imgui.end_child()
        imgui.same_line()
        imgui.begin_child("##r", ImVec2(0, 0))
        if self.skill is not None:
            self.draw_skill(self.skill)
        else:
            U.note("Pick a skill row. Skill Tuning changes them.")
        imgui.end_child()

    def draw_skill(self, i):
        N = self.app.N
        r = self.skills[i]
        imgui.text(N.skill_by_id(i))
        pr = r[2]
        imgui.text_disabled(f"skill_param row {i}, code {r[0]}, perk row {pr}")
        if imgui.button("Tune this skill (Skill Tuning)"):
            st = self.app.tab("Skill Tuning")
            key = r[0] if isinstance(r[0], str) and r[0] not in ("-", "") else f"#{i}"
            st.cur = key
            self.app.goto(st.title)
        if not 0 <= pr < len(self.perks):
            return
        p = self.perks[pr]
        conds, effs = self.cat["conditions"], self.cat["effects"]
        imgui.separator_text("Trigger")
        imgui.bullet_text(f"Condition {p[2]}: {conds.get(str(p[2]), {}).get('name', 'always on' if not p[2] else '?')}")
        imgui.bullet_text(f"Value 1 = {p[3]}, value 2 = {p[4]}, duration {p[5]} frames" + (f" ({p[5] / 60:g} s)" if p[5] > 0 else ""))
        imgui.bullet_text(f"Type {p[0]}, category {p[1]}")
        imgui.separator_text("Effects")
        for j in range(16):
            e, v = p[6 + 2 * j], p[7 + 2 * j]
            if e:
                imgui.bullet_text(f"{effs.get(str(e), {}).get('name', '?')} [{e}] = {v}")
        holders = []
        lh = N.lh
        cols = [lh.index(c) for c in N.skill_cols]
        for (unit, lv), row in N.level_rows.items():
            if any(row[c] == i for c in cols):
                holders.append(f"{N.unit_by_row(unit)} Lv{lv}")
        wt = self.wt
        for c, x in zip(wt.codes, wt.urows):
            if i and i in (x[wt.ix[k]] for k in C.WEAPON_SKILL_COLS):
                holders.append("weapon " + N.weapon(c))
        imgui.separator_text(f"Carried by ({len(holders)})")
        for h in holders[:200]:
            imgui.bullet_text(h)

    # ---------------------------------------------------------------- effects

    def draw_effects(self):
        ws = U.search("##eq", "Search effects and conditions (name, id, skill)")
        imgui.columns(2, "##ec", True)
        for kind, title in (("effects", "Effects"), ("conditions", "Trigger conditions")):
            d = self.cat[kind]
            rows = [(k, v) for k, v in sorted(d.items(), key=lambda x: int(x[0]))
                    if U.matches(ws, k, v.get("name", ""), " ".join(v.get("used_by", [])))]
            imgui.text(f"{title} ({len(rows)})")
            if U.begin_table(f"##{kind}", 3, 0):
                U.columns(("Id", 50), "Name", ("Used", 50))
                for j in U.clipped(len(rows)):
                    k, v = rows[j]
                    imgui.table_next_row()
                    imgui.table_set_column_index(0)
                    imgui.text(k)
                    imgui.table_set_column_index(1)
                    imgui.text_unformatted(v.get("name", ""))
                    ub = v.get("used_by", [])
                    U.hover(("Values seen: " + ", ".join(str(x) for x in v.get("values", [])) + "\n" if v.get("values") else "") +
                            ("Used by: " + "; ".join(ub[:30]) + (" ..." if len(ub) > 30 else "") if ub else ""))
                    imgui.table_set_column_index(2)
                    imgui.text(str(v.get("users", len(ub))))
                imgui.end_table()
            imgui.next_column()
        imgui.columns(1)

    # ---------------------------------------------------------------- melee motions

    def draw_melee(self):
        N, D = self.app.N, self.app.data
        rows = self.infight
        imgui.begin_child("##l", ImVec2(470, 0))
        ws = U.search("##mq", "Search (suit name, melee number, weapon)")
        wt = self.wt
        ix = wt.ix
        by_no = {}
        for c, x in zip(wt.codes, wt.urows):
            if x[ix["弾タイプ"]] == 11:
                by_no.setdefault(x[ix["個別パラメータID"]], []).append(c)
        items = []
        for i, r in enumerate(rows):
            if self.melee_no is not None and r[0] != self.melee_no:
                continue
            suit = "default" if r[1] == 0 else N.unit_by_row(r[1])
            ws_names = ", ".join(N.weapon(c).split(" [")[0] for c in by_no.get(r[0], [])[:2])
            lab = f"#{i}  no {r[0]}  {suit}  ({ws_names})"
            if U.matches(ws, lab):
                edited = bool(table_edits(self.app, WP, "INFIGHT", i))
                items.append((lab, i, U.EDITED if edited else None))
        if self.melee_no is not None:  # set by "Open these in Game Data" on Weapon Tuning
            imgui.text_colored(U.WARN, f"Showing only melee number {self.melee_no}")
            imgui.same_line()
            if imgui.small_button("Show all"):
                self.melee_no = None
        imgui.text_disabled(f"{len(items)} rows")
        new = U.select_list("##ml", items, self.melee_row)
        if new != self.melee_row:
            self.melee_row = new
        imgui.end_child()
        imgui.same_line()
        imgui.begin_child("##r", ImVec2(0, 0))
        if self.melee_row is None:
            U.note("Each row is one suit's motions with one melee number (the weapon's \"Projectile / melee table row\"). "
                   "Suit 0 = the default for suits without their own row. The four directions are forward (N), back "
                   "(the down swing), left and right (side swings); damage factor in percent (the game's 100 / 130 / 75 / "
                   "75), cancel frames per direction, the down swing's move, the combo factors for hits 2-4 and melee "
                   "priority. Changes go into events.json tableEdits and the patch at Save. A row is shared by every "
                   "weapon with that melee number on that suit. " +
                   "Only the game's own rows are listed here. To change "
                   "one suit's swings with one weapon, or a new suit's or new weapon's, use Weapon Tuning > the weapon > "
                   "\"Melee swings, suit by suit\": that makes the suit a row of its own, so no other suit changes.")
        else:
            i = self.melee_row
            r = rows[i]
            imgui.text(f"INFIGHT row {i}: melee number {r[0]}, " + ("default (every suit without its own row)" if r[1] == 0
                                                                     else N.unit_by_row(r[1])))
            ws_ = by_no.get(r[0], [])
            imgui.text_disabled("Weapons with this number: " + (", ".join(N.weapon(c) for c in ws_[:6]) or "-") +
                                (" ..." if len(ws_) > 6 else ""))
            cats = C.INFIGHT_CATEGORIES
            row_editor(self.app, f"inf{i}", WP, "INFIGHT", i, cats, height=300)
            self.draw_swing_copy(i, r, by_no)
            imgui.separator_text("Trajectories (the swing's hit shape and timing)")
            for d, name in enumerate(C.MELEE_DIRECTIONS):
                mtype, traj = r[21 + 5 * d], r[22 + 5 * d]
                table = "SLASH" if mtype == 0 else "STRIKE" if mtype == 1 else None
                if not table or not traj:
                    continue
                n = len(D.rows(WP, table))
                if 0 <= traj < n and imgui.tree_node(f"{name}: {table} row {traj}##tr{d}"):
                    U.note("Shared by every motion that uses this trajectory row.")
                    row_editor(self.app, f"tr{table}{traj}", WP, table, traj, height=220)
                    nxt = D.rows(WP, table)[traj][-1]
                    if nxt:
                        imgui.text_disabled(f"Continues in {table} row {nxt}")
                    imgui.tree_pop()
        imgui.end_child()

    # ---- copy one swing (a direction) from another suit's row: hit values + timing into this row (tableEdits) and
    # the motion clips x0/x1_atck_<dir><variant> into this suit's bank (animCopies). The variant letter is the melee
    # weapon's アニメタイプ (0 a, 1 b, 2 c, 3 d: both Fedayeen sabers are 3 = the bd clips).
    DIR_LETTERS = "fblr"
    BACK_COLS = (10, 11, 12, 13, 14)  # the down swing's own move: speed, start, end, braking ground / space

    def row_now(self, i):
        """An INFIGHT row as it will be: the game's values with this row's tableEdits on top."""
        header = self.app.data.header(WP, "INFIGHT")
        r = list(self.infight[i])
        ed = table_edits(self.app, WP, "INFIGHT", i)
        for c in range(len(header)):
            k = C.col_key(header, c)
            if k in ed:
                r[c] = ed[k]
        return r

    def draw_swing_copy(self, i, r, by_no):
        N = self.app.N
        rows = self.infight
        if not imgui.tree_node("Copy a swing from another suit##swing"):
            return
        st = self.__dict__.setdefault("_swing", {"src": None, "dirs": {1}, "motion": True})
        same = sorted(((f"#{j}  no {x[0]}  {('default' if x[1] == 0 else N.unit_by_row(x[1]))}", j)
                       for j, x in enumerate(rows) if j != i), key=lambda o: rows[o[1]][0] != r[0])
        ch, v = U.pick("##swsrc", next((t for t, j in same if j == st["src"]), "(pick the row to copy from)"), same, 420)
        if ch:
            st["src"] = v
        imgui.same_line()
        imgui.text_disabled(f"same melee number ({r[0]}) listed first")
        for d, name in enumerate(C.MELEE_DIRECTIONS):
            ch, on = imgui.checkbox(name, d in st["dirs"])
            if ch:
                st["dirs"] ^= {d}
            imgui.same_line()
        imgui.new_line()
        target_suit = N.unit_rows[r[1]] if 0 < r[1] < len(N.unit_rows) else None
        src = st["src"]
        src_suit = N.unit_rows[rows[src][1]] if src is not None and 0 < rows[src][1] < len(N.unit_rows) else None
        can_motion = bool(target_suit and src_suit)
        ch, v = imgui.checkbox("Also copy the motion (the swing's animation clips)", st["motion"] and can_motion)
        if ch:
            st["motion"] = v
        def anim_types(no):
            return sorted({self.wt.urows[self.wt.index[c]][self.wt.ix["アニメタイプ"]] for c in by_no.get(no, [])
                           if c in self.wt.index})
        types = anim_types(r[0])
        if src is not None and anim_types(rows[src][0]) != types:
            imgui.text_colored(U.WARN, f"The weapons' animation types differ ({anim_types(rows[src][0])} there, {types} "
                                       "here): the copied clips may not be the ones this weapon plays.")
        clips = [f"x{h}_atck_{self.DIR_LETTERS[d]}{chr(97 + t)}" for d in sorted(st["dirs"]) for t in types for h in (0, 1)]
        if st["motion"] and can_motion:
            imgui.text_disabled("Clips: " + ", ".join(clips) + (f"  from {N.unit(src_suit)}" if src_suit else ""))
        elif not can_motion:
            imgui.text_disabled("Motion copy needs two real suits (not the default row).")
        if U.button("Copy", src is not None and bool(st["dirs"])):
            header = self.app.data.header(WP, "INFIGHT")
            s = self.row_now(src)
            cols = [c for d in st["dirs"] for c in [6 + d] + list(range(21 + 5 * d, 26 + 5 * d))]
            if 1 in st["dirs"]:
                cols += list(self.BACK_COLS)
            ed = table_edits(self.app, WP, "INFIGHT", i, create=True)
            game = rows[i]
            for c in cols:
                k = C.col_key(header, c)
                if s[c] == game[c]:
                    ed.pop(k, None)
                else:
                    ed[k] = s[c]
            if st["motion"] and can_motion and clips:
                self.app.ev.setdefault("animCopies", []).append(
                    {"from": src_suit, "to": target_suit, "clips": clips, "replace": True})
            self.app.dlg.info(f"Copied {len(cols)} values" + (f" and {len(clips)} clip sets (Unit Changes > Body motions "
                                                              "lists them)" if st["motion"] and can_motion else "") + ".")
        U.note("Copies the chosen directions' hit values (type, trajectory, damage factor, cut, frames), their cancel "
               "frame and, for the down swing, its move, so the hits line up with the copied motion. A slash "
               "trajectory that chains (次の軌跡) brings its later hits with it.")
        imgui.tree_pop()

    # ---------------------------------------------------------------- all tables

    # ---- CSV: a whole table out to a spreadsheet and back (changed cells become tableEdits)
    def draw_csv(self):
        dlg = getattr(self, "csv_dialog", None)
        if dlg is not None and dlg.ready(0):
            res, kind = dlg.result(), self.csv_kind
            self.csv_dialog = None
            if res:
                try:
                    if kind == "export":
                        self.app.dlg.info(self.csv_export(res if res.lower().endswith(".csv") else res + ".csv"))
                    else:
                        self.app.dlg.info(self.csv_import(res[0]))
                except (OSError, ValueError, UnicodeError) as e:
                    self.app.dlg.error(f"CSV {kind}: {e}")
        busy = getattr(self, "csv_dialog", None) is not None
        if U.button("Export CSV...", not busy):
            from imgui_bundle import portable_file_dialogs as pfd
            self.csv_dialog, self.csv_kind = pfd.save_file("Save the table as CSV", f"{self.file}_{self.table}.csv",
                                                           ["CSV", "*.csv"]), "export"
        imgui.same_line()
        if U.button("Import CSV...", not busy and not getattr(self.app, "balance", False)):
            from imgui_bundle import portable_file_dialogs as pfd
            self.csv_dialog, self.csv_kind = pfd.open_file("CSV to apply to this table", "", ["CSV", "*.csv"]), "import"
        U.tip("Export: the table as it will be after Save (your changes in). Import: a CSV of this table (first "
              "column #, the row number); every cell that differs from the game becomes a change, like editing it "
              "below. Rows left out of the CSV are not touched.")

    def csv_export(self, path):
        import csv
        D = self.app.data
        header, rows = D.header(self.file, self.table), D.rows(self.file, self.table)
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["#"] + list(header))
            for i, r in enumerate(rows):
                e = table_edits(self.app, self.file, self.table, i)
                w.writerow([i] + [e.get(C.col_key(header, j), r[j]) for j in range(len(r))])
        return f"Saved {len(rows)} rows of {self.file} {self.table} to {path}."

    def csv_import(self, path):
        import csv
        D = self.app.data
        header, rows = D.header(self.file, self.table), D.rows(self.file, self.table)
        with open(path, newline="", encoding="utf-8-sig") as f:
            data = list(csv.reader(f))
        if not data or data[0][:1] != ["#"] or len(data[0]) != len(header) + 1:
            raise ValueError(f"the first line must be # and this table's {len(header)} column names (use Export CSV "
                             "to get the layout)")

        def parse(text, game):
            if isinstance(game, bool):
                return text.strip().lower() in ("1", "true", "yes")
            if isinstance(game, int):
                return int(float(text))
            if isinstance(game, float):
                return float(text)
            return text
        changed = rows_touched = 0
        for line in data[1:]:
            if not line or not line[0].strip():
                continue
            i = int(line[0])
            if not 0 <= i < len(rows):
                raise ValueError(f"row {i}: the table has rows 0 to {len(rows) - 1}")
            edits = dict(table_edits(self.app, self.file, self.table, i))
            before = dict(edits)
            for j, text in enumerate(line[1:len(header) + 1]):
                key, game = C.col_key(header, j), rows[i][j]
                try:
                    v = parse(text, game)
                except ValueError:
                    raise ValueError(f"row {i} column {header[j]}: {text!r} is not a {type(game).__name__}") from None
                if v == game:
                    edits.pop(key, None)
                else:
                    edits[key] = v
            if edits != before:
                rows_touched += 1
                changed += len(set(edits.items()) ^ set(before.items()))
                t = table_edits(self.app, self.file, self.table, i, True)
                t.clear()
                t.update(edits)
        from .tuning import tidy_table_edits
        tidy_table_edits(self.app.ev)
        return (f"{rows_touched} rows changed from {path}. They are in events.json tableEdits once you Save "
                "(and win over the other tabs).")

    def draw_tables(self):
        D = self.app.data
        files = D.files()
        ch, v = U.pick("File", self.file, [(f, f) for f in files], 260)
        if ch:
            self.file, self.table, self.row = v, None, None
        tables = D.tables(self.file)
        if self.table not in [t for t, _ in tables]:
            self.table = tables[0][0] if tables else None
        imgui.same_line()
        ch, v = U.pick("Table", f"{self.table}", [(f"{t} ({n} rows)", t) for t, n in tables], 300)
        if ch:
            self.table, self.row = v, None
        if not self.table:
            return
        header = D.header(self.file, self.table)
        rows = D.rows(self.file, self.table)
        labels = C.table_names(self.file, self.table, header)
        ws = U.search("##tq", "Search rows (any cell)", 400)
        imgui.same_line()
        self.draw_csv()
        imgui.same_line()
        imgui.text_disabled(f"{len(rows)} rows x {len(header)} columns. Click a row to edit it below (blank = game value).")
        shown = [i for i, r in enumerate(rows) if U.matches(ws, i, *r)] if ws else list(range(len(rows)))
        ncols = min(len(header), 200) + 1
        if imgui.begin_table("##raw", ncols, imgui.TableFlags_.borders | imgui.TableFlags_.row_bg | imgui.TableFlags_.scroll_x |
                             imgui.TableFlags_.scroll_y | imgui.TableFlags_.resizable | imgui.TableFlags_.sizing_fixed_fit,
                             ImVec2(0, 320)):
            imgui.table_setup_column("#", imgui.TableColumnFlags_.width_fixed, 50)
            for j in range(ncols - 1):
                imgui.table_setup_column(f"{labels[j]}##{j}", imgui.TableColumnFlags_.width_fixed, 110)
            imgui.table_setup_scroll_freeze(1, 1)
            imgui.table_headers_row()
            for k in U.clipped(len(shown)):
                i = shown[k]
                r = rows[i]
                imgui.table_next_row()
                imgui.table_set_column_index(0)
                edited = bool(table_edits(self.app, self.file, self.table, i))
                if edited:
                    imgui.push_style_color(imgui.Col_.text, U.EDITED)
                if imgui.selectable(f"{i}##r{i}", self.row == i, imgui.SelectableFlags_.span_all_columns)[0]:
                    self.row = i
                if edited:
                    imgui.pop_style_color()
                for j in range(ncols - 1):
                    imgui.table_set_column_index(j + 1)
                    imgui.text_unformatted(U.fmt(r[j]) if j < len(r) else "")
            imgui.end_table()
        if self.row is not None and self.row < len(rows):
            imgui.separator_text(f"{self.file} {self.table} row {self.row}")
            U.note("Changes go into events.json tableEdits and are applied last at Save (after every other tab), so they "
                   "win. Know what a value does before changing it: some tables are read by the server too.")
            row_editor(self.app, f"raw{self.file}{self.table}{self.row}", self.file, self.table, self.row)
