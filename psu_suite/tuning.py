"""tuning.py - the value editors of the PMU suite: Weapon Tuning, Skill Tuning, and the shared
"game value | new value" grid with category tabs and search (also used by Unit Changes and Game Data)."""
import copy
import os
import re

from imgui_bundle import ImVec2, ImVec4, imgui

from . import events_build as E
from . import legacy_tk as S
from . import columns as C
from . import ui as U

_only = {}


def kind_of(v):
    return float if isinstance(v, float) else str if isinstance(v, str) else int


def value_input(label, game, new):
    """One "New" cell: blank = the game's value. -> (changed, value or None)."""
    k = kind_of(game)
    if k is str or isinstance(new, str):  # also a weapon code in a weapon-row column (weaponTuning takes those)
        ch, t = U.text_input(label, "" if new is None else new, -1, "(game's)")
        return ch, (t if t != "" else None)
    return U.num_input(label, new, k, blank=True, width=-1)


def cell_editor(sid, header, labels, game, edits, categories, explain=None, readonly=(), height=0):
    """The game's values beside editable new ones, in category tabs (a search shows matches from every tab).
    header: column names; labels: English labels; game: the game's row; edits: {column key: value} changed in place
    (key = columns.col_key); explain(i, value) -> extra text for a value (names of linked rows)."""
    imgui.push_id(sid)
    ws = U.search("##q", "Search these values (English or Japanese)", 340)
    imgui.same_line()
    ch, v = imgui.checkbox("Only changed", _only.get(sid, False))
    if ch:
        _only[sid] = v
    only = _only.get(sid, False)
    changed = False

    def grid(idx, tid):
        nonlocal changed
        rows = [i for i in idx if U.matches(ws, labels[i], header[i]) and (not only or C.col_key(header, i) in edits)]
        if U.begin_table(tid, 4, height):
            U.columns("Field", ("Column", 230), "In game", ("New", 150))
            for j in U.clipped(len(rows)):
                i = rows[j]
                key = C.col_key(header, i)
                g = game[i] if i < len(game) else ""
                imgui.table_next_row()
                imgui.table_set_column_index(0)
                imgui.align_text_to_frame_padding()
                if key in edits:
                    imgui.text_colored(U.EDITED, labels[i])
                else:
                    imgui.text_unformatted(labels[i])
                imgui.table_set_column_index(1)
                imgui.text_disabled(header[i] + (f"  #{i}" if key.startswith("#") else ""))
                imgui.table_set_column_index(2)
                extra = explain(i, g) if explain else ""
                imgui.text_unformatted(U.fmt(g) + (f"  {extra}" if extra else ""))
                if extra:
                    U.hover(extra)
                imgui.table_set_column_index(3)
                if i in readonly:
                    imgui.text_disabled("(fixed)")
                    continue
                ch, nv = value_input(f"##v{i}", g, edits.get(key))
                if ch:
                    changed = True
                    if nv is None or nv == g or (isinstance(g, float) and isinstance(nv, (int, float)) and abs(nv - g) < 1e-6):
                        edits.pop(key, None)
                    else:
                        edits[key] = float(nv) if isinstance(g, float) else nv
                if key in edits and explain:
                    x = explain(i, edits[key])
                    if x:
                        U.hover(f"New: {x}")
            imgui.end_table()

    if ws:
        grid([i for _, idx in categories for i in idx], "##all")
    elif imgui.begin_tab_bar("##cats"):
        for cat, idx in categories:
            n = sum(1 for i in idx if C.col_key(header, i) in edits)
            if imgui.begin_tab_item(f"{cat}{f' ({n})' if n else ''}###{cat}")[0]:
                grid(idx, "##g")
                imgui.end_tab_item()
        imgui.end_tab_bar()
    imgui.pop_id()
    return changed


def table_edits(app, fname, table, row, create=False):
    """events.json tableEdits cells for one row ({column key: value})."""
    te = app.ev.setdefault("tableEdits", {}) if create else app.ev.get("tableEdits", {})
    f = te.setdefault(fname, {}) if create else te.get(fname, {})
    t = f.setdefault(table, {}) if create else f.get(table, {})
    return t.setdefault(str(row), {}) if create else t.get(str(row), {})


def tidy_table_edits(ev):
    te = ev.get("tableEdits")
    if te is None:
        return
    for fname in list(te):
        for table in list(te[fname]):
            for row in [r for r, cells in te[fname][table].items() if not cells]:
                del te[fname][table][row]
            if not te[fname][table]:
                del te[fname][table]
        if not te[fname]:
            del te[fname]
    if not te:
        ev.pop("tableEdits")


def row_editor(app, sid, fname, table, row, categories=None, explain=None, height=0):
    """Edit one row of any table through tableEdits (blank = the game's value)."""
    D = app.data
    header = D.header(fname, table)
    game = D.rows(fname, table)[row]
    labels = C.table_names(fname, table, header)
    cur = table_edits(app, fname, table, row)
    edits = dict(cur)
    cats = categories or [("All", list(range(len(header))))]
    if cell_editor(sid, header, labels, game, edits, cats, explain, height=height):
        if edits:
            t = table_edits(app, fname, table, row, True)
            t.clear()
            t.update(edits)
        else:
            app.ev.get("tableEdits", {}).get(fname, {}).get(table, {}).pop(str(row), None)


# ---------------------------------------------------------------- Weapon Tuning

class WeaponTuningTab:
    """Weapon stats one by one (events.json weaponTuning; links and projectile / melee rows through tableEdits)."""
    title = "Weapon Tuning"

    def __init__(self, app):
        self.app = app
        self.ready = False
        self.cur = None
        self.donor = None
        self.donor_cats = set()
        self.show_shop = False

    def load(self):
        D, N = self.app.data, self.app.N
        self.uh = D.header("weapon_param.bin", "UNIQUE")
        self.lh = D.header("weapon_param.bin", "LEVEL")
        self.urows = D.rows("weapon_param.bin", "UNIQUE")
        self.codes = [r[0] for r in self.urows]
        self.index = {c: i for i, c in enumerate(self.codes)}
        self.levels = {}
        for r in D.rows("weapon_param.bin", "LEVEL"):
            if 0 <= r[0] < len(self.codes):
                self.levels.setdefault(self.codes[r[0]], []).append(r)
        # focused / split versions have no English name of their own: name them after the weapon they come from
        ix0 = {h: i for i, h in enumerate(self.uh)}
        self.alias = {}
        for r in self.urows:
            for col, word in (("収束後の武器番号", "focused"), ("分離後の武器番号00", "split"), ("分離後の武器番号01", "split")):
                t = r[ix0[col]]
                if 0 < t < len(self.codes) and N.weapon(self.codes[t]).startswith("(no English name)")                         and not N.weapon(r[0]).startswith("("):
                    self.alias.setdefault(self.codes[t], f"{N.weapon(r[0]).split(' [')[0]} ({word}) [{self.codes[t]}]")
        self.items = sorted(((self.name(c), c) for c in self.codes if c in self.levels), key=lambda x: x[0].lower())
        self.labels = C.table_names("weapon_param.bin", "UNIQUE", self.uh)
        self.cats = C.categorize(self.uh, C.WEAPON_CATEGORIES, skip=(0,))
        ix = {h: i for i, h in enumerate(self.uh)}
        self.ix = ix
        # reverse links: who focuses into / fires with / splits into this weapon; which suits carry it
        self.from_links = {}
        for r in self.urows:
            for col in C.WEAPON_LINK_COLS:
                t = r[ix[col]]
                if col != "共有するファンネル" and 0 < t < len(self.codes):
                    self.from_links.setdefault(self.codes[t], []).append((col, r[0]))
        self.carriers = {}
        for urow, lists in N.equip.items():
            for w in set(lists.get("all", []) + lists.get("main", []) + lists.get("melee", [])):
                self.carriers.setdefault(w, set()).add(N.unit_by_row(urow))
        self.infight = {}
        for i, r in enumerate(D.rows("weapon_param.bin", "INFIGHT")):
            self.infight.setdefault(r[0], []).append((i, r[1]))
        self.base_items = self.items
        self.ready = True
        self.add_new()

    # ---- new weapons (events.json newWeapons): shown with their donor's game values as "In game"
    def new_weapons(self):
        return self.app.ev.get("newWeapons", [])

    def new_entry(self, c):
        return next((w for w in self.new_weapons() if w["code"] == c), None)

    def add_new(self):
        """Put the new weapons in the list (call after newWeapons changes)."""
        if not self.ready:
            return
        news = []
        for w in self.new_weapons():
            c, src = w["code"], w["from"]
            if src in self.index:
                self.index[c] = self.index[src]
                self.levels[c] = self.levels.get(src, [])
                self.carriers.setdefault(c, set())
                news.append((self.name(c), c))
        self.items = sorted(self.base_items + news, key=lambda x: x[0].lower())

    def draw_new_form(self):
        N = self.app.N
        imgui.separator_text("Make a new weapon")
        ch, v = U.pick("##nwfrom", N.weapon(self.nw_from) if getattr(self, "nw_from", None) else "", self.base_items, -1)
        if ch:
            self.nw_from = v
        U.hover("The weapon to start from: the new one is a full copy (stats, projectile, model, icons, texts).")
        ch, v = U.pick("##nwsuit", N.unit(self.nw_suit) if getattr(self, "nw_suit", None) else "",
                       [(lab, S.code_of(lab)) for lab in N.units()], -1)
        if ch:
            self.nw_suit = v
        U.hover("The suit it is for: names the code and gives the weapon a stow position on that suit.")
        if U.button("Create", bool(getattr(self, "nw_from", None))):
            from . import newweapons as NW
            taken = set(self.index) | set(N.all_weapons)
            suit = getattr(self, "nw_suit", None)
            code = NW.suggest_code(self.nw_from, suit, taken)
            self.app.ev.setdefault("newWeapons", []).append(
                {"code": code, "from": self.nw_from, "name": N.weapon(self.nw_from).split(" [")[0] + " (new)",
                 "suits": [suit] if suit else []})
            self.app.register_new_weapons()
            self.cur = code
        U.note("Then give it to a suit on Unit Changes > Weapon lists.")

    def draw_new(self, c, w):
        N = self.app.N
        U.note(f"A new weapon, made from {N.weapon(w['from'])}. \"In game\" values are the donor's; change them on the "
               "other tabs. Save delivers its icons and texts (every language) through the launcher.")
        for key, label, hint in (("name", "Name", "shown in the hangar and loadout"), ("short", "Short name",
                                 "HUD / weapon wheel (blank = the name)"), ("brief", "Description", "the info text")):
            ch, v = U.text_input(f"{label}##nw{key}", w.get(key, ""), 520, hint)
            if ch:
                if v:
                    w[key] = v
                else:
                    w.pop(key, None)
                if key == "name":
                    self.app.register_new_weapons()
        imgui.separator_text("Model in the hands")
        cur = w.get("model_from")
        ch, v = U.pick("##nwlook", N.weapon(cur) if cur else f"(the donor's: {N.weapon(w['from']).split(' [')[0]})",
                       [("(the donor's)", None)] + self.base_items, 420)
        if ch:
            if v:
                w["model_from"] = v
            else:
                w.pop("model_from", None)
        imgui.same_line()
        imgui.text("held model and stow positions from this weapon")
        n = w.get("model_count")
        ch, v = U.num_input("How many of its models##nwcount", n, int, 0, 12, width=80, blank=True)
        if ch:
            if v is None:
                w.pop("model_count", None)
            else:
                w["model_count"] = v
        ch, v = imgui.checkbox("Hidden when not in use (no stow position, like the Pixy's grenade)", bool(w.get("no_stow")))
        if ch:
            if v:
                w["no_stow"] = True
            else:
                w.pop("no_stow", None)
        U.note("A copied weapon floats on another suit when it keeps the donor's stow positions: take the model from a "
               "weapon the suit already carries (e.g. the Pixy's Double Beam Daggers, 1 model = only the right one). "
               "Blank = all its models, 0 = empty hands. The thrown object is the projectile look, a separate setting.")
        imgui.text("Stow position also on: " + (", ".join(N.unit(s).split(" [")[0] for s in w.get("suits", [])) or "-"))
        ch, v = U.pick("##nwaddsuit", "", [(lab, S.code_of(lab)) for lab in N.units()], 300)
        imgui.same_line()
        imgui.text("add a suit")
        if ch and v not in w.setdefault("suits", []):
            w["suits"].append(v)
        later = self.new_weapons()[self.new_weapons().index(w) + 1:]
        if U.button("Delete this weapon..."):
            msg = f"Delete {w['code']}? Take it off every suit's weapon lists first."
            if later:
                msg += ("\n\nThe new weapons made after it change their weapon numbers, so players who own or equip them "
                        "lose them: " + ", ".join(x["code"] for x in later))
            self.app.dlg.ask(msg, lambda: (self.new_weapons().remove(w), self.app.weapon_tuning_deleted(w["code"])),
                             yes="Delete")

    def name(self, c):
        return self.alias.get(c) or self.app.N.weapon(c)

    def tune(self):
        return self.app.ev.get("weaponTuning", {})

    def entry(self, code, create=False):
        t = self.app.ev.setdefault("weaponTuning", {}) if create else self.app.ev.get("weaponTuning", {})
        return t.setdefault(code, {}) if create else t.get(code, {})

    def wname(self, i):
        return self.name(self.codes[i]) if 0 < i < len(self.codes) else "-"

    def explain(self, i, v):
        h = self.uh[i]
        N = self.app.N
        if not isinstance(v, int):
            return ""
        if h in C.WEAPON_LINK_COLS:
            return self.wname(v) if v else ""
        if h in C.WEAPON_SKILL_COLS:
            return N.skill_by_id(v) if v else ""
        if h == "弾タイプ":
            return C.PROJECTILE_NAMES.get(v, "")
        if h == "兵装種別":
            return C.WEAPON_KINDS.get(v, "")
        if h == "ダメージ属性":
            return C.DAMAGE_TYPES.get(v, "")
        if h == "効果":
            return C.STATUS_EFFECTS.get(v, "") if v else ""
        if h in ("リアクション", "歩兵リアクション"):
            return C.REACTIONS.get(v, "")
        if h == "個別パラメータID":
            return ""
        notes = C.WEAPON_VALUE_NOTES.get(h)
        if notes:
            return notes.get(v, "(unknown value)")
        return ""

    def draw(self):
        if not self.ready:
            if getattr(self, "_shown_loading", False):
                self.load()
            self._shown_loading = True
            imgui.text("Loading the weapon tables...")
            return
        tune = self.tune()
        imgui.begin_child("##left", ImVec2(380, 0))
        ws = U.search("##wsearch", "Search weapons (name or code)")
        ch, only = imgui.checkbox("Only tuned (★)", getattr(self, "only", False))
        if ch:
            self.only = only
        items = [("★ " + n if c in tune else n, c, U.EDITED if c in tune else None) for n, c in self.items
                 if (not getattr(self, "only", False) or c in tune) and U.matches(ws, n, c)]
        imgui.text_disabled(f"{len(items)} weapons")
        self.cur = U.select_list("##wlist", items, self.cur, -imgui.get_frame_height_with_spacing() * 5.6)
        self.draw_new_form()
        imgui.end_child()
        imgui.same_line()
        imgui.begin_child("##right", ImVec2(0, 0))
        if self.cur is None:
            U.note("Pick a weapon on the left. Times are frames (60 = 1 second). Damage vs ... are percent. A weapon "
                   "level is what the suit level uses (suit Lv2 = weapon Lv2). Shared weapons (at_all_*, used by many "
                   "suits) change for all of them.")
        else:
            self.draw_weapon(self.cur)
        imgui.end_child()

    def draw_weapon(self, c):
        N, app = self.app.N, self.app
        t = self.entry(c)
        imgui.text(self.name(c))
        imgui.same_line()
        if U.button("Reset this weapon", bool(t)):
            app.ev.get("weaponTuning", {}).pop(c, None)
        if c not in self.index:
            U.warn("This weapon is gone.")
            return
        if imgui.begin_tab_bar("##wtabs"):
            nw = self.new_entry(c)
            if nw and imgui.begin_tab_item("New weapon")[0]:
                self.draw_new(c, nw)
                imgui.end_tab_item()
            if imgui.begin_tab_item("Stats per level")[0]:
                self.draw_levels(c)
                imgui.end_tab_item()
            if imgui.begin_tab_item("Fire rate")[0]:
                self.draw_firerate(c)
                imgui.end_tab_item()
            if imgui.begin_tab_item("Whole weapon")[0]:
                self.draw_unique(c)
                imgui.end_tab_item()
            if imgui.begin_tab_item("Links & motions")[0]:
                self.draw_links(c)
                imgui.end_tab_item()
            if imgui.begin_tab_item("Projectile look")[0]:
                self.draw_look(c)
                imgui.end_tab_item()
            if imgui.begin_tab_item("Copy from another weapon")[0]:
                self.draw_transplant(c)
                imgui.end_tab_item()
            if self.is_passive_shield(c) and imgui.begin_tab_item("Shield bash")[0]:
                self.draw_shield_bash(c)
                imgui.end_tab_item()
            imgui.end_tab_bar()

    # ---- shield bash (2026-12-17): a passive shield -> a new handheld bash weapon beside it (make_shield_bash)
    def is_passive_shield(self, c):
        r = self.urows[self.index[c]]
        return bool(r[self.ix["シールドか"]]) and r[self.ix["弾タイプ"]] != 11

    def bash_styles(self):
        """[(label, (donor weapon, donor suit, own row))]: every bash shield of a named suit, grouped by its melee
        number (the swing's feel); the motions are that suit's own."""
        if not hasattr(self, "_bash_styles"):
            from . import events_build as E
            N, ix = self.app.N, self.ix
            sk = [ix[f"スキル{i}"] for i in range(4)]
            bash = {1516, 1535}  # skill_param bash_00, bash_01
            out = []
            for c, r in zip(self.codes, self.urows):
                if not isinstance(c, str) or r[ix["弾タイプ"]] != 11 or not r[ix["シールドか"]]:
                    continue
                if not any(r[k] in bash for k in sk):
                    continue
                pid = r[ix["個別パラメータID"]]
                for suit in sorted(S.code_of(x) for x in self.carriers.get(c, ())):  # carriers holds labels
                    sname = N.unit(suit).split(" [")[0]
                    wname = N.weapon(c).split(" [")[0]
                    if sname.startswith("(") or wname.startswith("("):
                        continue
                    own = any(s == N.row_of(suit) for _, s in self.infight.get(pid, []))
                    fam = E.SHIELD_BASH_FAMILIES.get(pid, f"melee {pid}")
                    out.append((f"{fam}: {sname} ({wname})", (c, suit, own)))
            self._bash_styles = sorted(out, key=lambda x: x[0].lower())
        return self._bash_styles

    def draw_shield_bash(self, c):
        N = self.app.N
        U.note("Makes a NEW weapon: a handheld shield bash that looks like this shield, put right after it in the "
               "suit's loadout. The shield itself stays as it is. Pick the style: the bash shield it copies (its "
               "swing speed and reach, bash power, durability and hidden shield skills) and that suit's bash motions "
               "and sounds. The motions go into the suit's motion set, which other suits may share; only a suit "
               "holding a bash shield plays them. Tune the new weapon afterwards like any other.")
        suits = sorted((S.code_of(x) for x in self.carriers.get(c, ())), key=lambda s: N.unit(s).lower())
        if not suits:  # shields outside the loadout lists (the Zaku II's): any suit, the right one is up to you
            U.note("No suit lists this shield in its loadout (some suits wear theirs outside it): pick its suit.")
            suits = sorted((S.code_of(lab) for lab in N.units()), key=lambda s: N.unit(s).lower())
        if getattr(self, "sb_suit", None) not in suits:
            self.sb_suit = suits[0]
        ch, v = U.pick("##sbsuit", N.unit(self.sb_suit), [(N.unit(s), s) for s in suits], 360)
        if ch:
            self.sb_suit = v
        imgui.same_line()
        imgui.text("the suit")
        styles = self.bash_styles()
        cur = getattr(self, "sb_style", None)
        lab = next((l for l, x in styles if x == cur), "(pick a style)")
        ch, v = U.pick("##sbstyle", lab, styles, 360)
        if ch:
            self.sb_style = v
        imgui.same_line()
        imgui.text("the style")
        U.hover("Heavygun family: a quick forward shove. Crossbone X: a backhand swing with a long recovery. Each suit "
                "in a family moves a little differently: they share the swing's timing, not the motion.")
        if U.button("Make the shield bash", cur is not None):
            from . import events_build as E, newweapons as NW
            donor, dsuit, own = cur
            taken = set(self.index) | set(N.all_weapons)
            code = NW.suggest_code(c, self.sb_suit, taken)
            game_all = [list(e) for e in N.equip_raw.get(N.row_of(self.sb_suit), {}).get("all", [])]
            E.make_shield_bash(self.app.ev, c, self.sb_suit, donor, dsuit, code,
                               N.weapon(c).split(" [")[0] + " Bash", game_all, own)
            self.app.register_new_weapons()
            self.cur = code
        U.note("Known issue (2026-12-17 test): the new weapon works and can be reached with weapon switch, but the "
               "battle HUD does not list it yet.")

    # ---- fire rate (2026-12-16, community balance passes): 連射速度 = frames between shots, 60 frames = 1 s, so
    # RPM = 3600 / value (6 -> 600 RPM, the Zaku MG's 15 -> 240). 0 = one shot per press.
    def uval(self, c, col):
        i = self.index[c]
        k = C.col_key(self.uh, self.uh.index(col))
        return self.entry(c).get("unique", {}).get(k, self.urows[i][self.uh.index(col)])

    def lval(self, c, r, col):
        lv = self.entry(c).get("levels", {})
        return lv.get(str(r[1]), {}).get(col, lv.get("*", {}).get(col, r[self.lh.index(col)]))

    def draw_firerate(self, c):
        g = lambda col: self.uval(c, col) if col in self.uh else 0
        f, burst, per, delay, reload_ = g("連射速度"), g("連射限界数"), max(1, g("同時発射数") or 1), g("発射待ち時間"), g("リロード時間")
        hits = max(1, g("ヒット回数") or 1)
        if f and f > 0:
            imgui.text(f"Rate of fire {U.fmt(f)} = one shot every {f:g} frames ({f / 60:.3f} s) = {3600 / f:.0f} RPM, "
                       f"{60 / f:.2f} shots per second")
        else:
            imgui.text("Rate of fire 0: one shot per trigger press (the fire delay / cooldown set the pace).")
        bits = []
        if per > 1:
            bits.append(f"{per} projectiles per shot")
        if burst:
            bits.append(f"burst limit {burst} shots per press")
        if delay:
            bits.append(f"fire delay {delay:g} frames ({delay / 60:.2f} s) before the first shot")
        if reload_:
            bits.append(f"reload {reload_:g} frames ({reload_ / 60:.2f} s)")
        if bits:
            imgui.text_disabled("; ".join(bits))
        # try a number
        ch, v = U.num_input("##rofx", getattr(self, "_rof_try", None), float, 0, 9999, blank=True, width=80)
        if ch:
            self._rof_try = v
        imgui.same_line()
        t = getattr(self, "_rof_try", None)
        imgui.text(f"try a value: {3600 / t:.0f} RPM ({60 / t:.2f}/s)" if t else "try a value (frames) -> RPM")
        ch, v = U.num_input("##rpmx", getattr(self, "_rpm_try", None), float, 0, 99999, blank=True, width=80)
        if ch:
            self._rpm_try = v
        imgui.same_line()
        t = getattr(self, "_rpm_try", None)
        imgui.text(f"RPM wanted: rate of fire {3600 / t:.2f} frames (the game needs whole frames: {round(3600 / t)} = "
                   f"{3600 / max(1, round(3600 / t)):.0f} RPM)" if t else "RPM wanted -> rate of fire value")
        # timeline: the first 3 seconds of holding the trigger with a full magazine (Lv1)
        rows = sorted(self.levels[c], key=lambda r: r[1])
        if not rows:
            return
        mag0 = self.lval(c, rows[0], "装弾数") if "装弾数" in self.lh else 0
        use0 = max(1, self.lval(c, rows[0], "消費弾数") or 1) if "消費弾数" in self.lh else 1
        shots_mag = int(mag0 // use0) if mag0 else 999
        secs = 3.0
        W, H = max(300.0, imgui.get_content_region_avail().x - 20), 46.0
        p0 = imgui.get_cursor_screen_pos()
        dl = imgui.get_window_draw_list()
        col = lambda r, g_, b, a=1.0: imgui.get_color_u32(ImVec4(r, g_, b, a))
        dl.add_rect_filled(p0, ImVec2(p0.x + W, p0.y + H), col(0.12, 0.12, 0.14))
        for k in range(int(secs) + 1):
            x = p0.x + W * k / secs
            dl.add_line(ImVec2(x, p0.y), ImVec2(x, p0.y + H), col(0.4, 0.4, 0.45), 1.0)
            dl.add_text(ImVec2(x + 3, p0.y + H - 15), col(0.6, 0.6, 0.65), f"{k} s")
        t, n, shown = float(delay or 0), 0, 0
        step = f if f and f > 0 else 0
        while t <= secs * 60 and n < shots_mag and shown < 400:
            x = p0.x + W * t / (secs * 60)
            dl.add_line(ImVec2(x, p0.y + 4), ImVec2(x, p0.y + H - 18), col(1.0, 0.75, 0.25), 2.0)
            n += 1
            shown += 1
            if not step or (burst and n % burst == 0 and step):
                break
            t += step
        imgui.dummy(ImVec2(W, H + 4))
        imgui.text_disabled(f"Holding the trigger from a full Lv1 magazine: {n} shot(s) in the first {secs:g} s"
                            + (" (stops at the burst limit; press again)" if burst and step else "")
                            + (" (magazine empty)" if n >= shots_mag else ""))
        # per level: damage over time
        if U.begin_table("##rof", 7, 0, flags=imgui.TableFlags_.sizing_fixed_fit):
            U.columns(("Level", 60), ("Damage", 80), ("Magazine", 80), ("Shots / mag", 90), ("Empties in", 90),
                      ("DPS (firing)", 100), ("DPS (with reload)", 130))
            for r in rows:
                dmg = self.lval(c, r, "威力") if "威力" in self.lh else 0
                mag = self.lval(c, r, "装弾数") if "装弾数" in self.lh else 0
                use = max(1, self.lval(c, r, "消費弾数") or 1) if "消費弾数" in self.lh else 1
                shots = int(mag // use) if mag else 0
                hit = dmg * per * hits
                empt = ((shots - 1) * step + (delay or 0)) / 60 if shots and step else None
                dps = hit * 60 / step if step else None
                cyc = (empt or 0) + (reload_ or 0) / 60
                dpsr = hit * shots / cyc if shots and cyc > 0 else None
                U.row_cells(f"Lv{r[1]}", U.fmt(dmg), U.fmt(mag), str(shots) if shots else "-",
                            f"{empt:.2f} s" if empt is not None else "-", f"{dps:.0f}" if dps else "-",
                            f"{dpsr:.0f}" if dpsr else "-")
            imgui.end_table()
        U.note("Raw numbers before the target's defence and the hit-location / vs-MS corrections. Edits from the other "
               "tabs count. Common values: 5 = 720 RPM, 6 = 600, 8 = 450, 10 = 360, 12 = 300, 15 = 240, 20 = 180.")

    # ---- projectile looks: weapon_param 弾番号 = a bullet_view_param UNIQUE row (model, trail, hit effects, spin)
    def looks(self):
        """[(label, row)] of every projectile look, game's then new ones (events.json newProjectiles)."""
        D, N = self.app.data, self.app.N
        if not hasattr(self, "_brows"):
            self._brows = D.rows("bullet_view_param.bin", "UNIQUE")
            bi = self.ix["弾番号"]
            self._busers = {}
            for r in self.urows:
                self._busers.setdefault(r[bi], []).append(r[0])
        out = []
        for i, r in enumerate(self._brows):
            users = [self.name(w).split(" [")[0] for w in self._busers.get(i, [])[:2]]
            bits = [f"model {r[1]}" if r[1] not in ("-", "") else "", f"trail {r[12]}" if r[12] not in ("-", "") else "",
                    f"hit {r[17]}" if r[17] not in ("-", "") else ""]
            out.append((f"{i}: {', '.join(users) if users else '(no weapon) ' + r[0]}  [{'; '.join(b for b in bits if b)}]", i))
        for k, p in enumerate(self.app.ev.get("newProjectiles", [])):
            out.append((f"{len(self._brows) + k}: NEW look {k} (from {p['from']}" + (f", model {p['model']})" if p.get("model") else ")"),
                        len(self._brows) + k))
        return out

    def weapon_models(self):
        """[(label, model name)] of every held weapon model, from weapon_view_param."""
        if not hasattr(self, "_wmodels"):
            vr = self.app.data.rows("weapon_view_param.bin", "UNIQUE")
            byhash = {C.fnv1(c): c for c in self.codes if isinstance(c, str)}
            seen = {}
            for r in vr:
                for k in range(18, 42, 2):
                    m = r[k]
                    if m not in ("-", "") and m not in seen and r[0] in byhash:
                        seen[m] = f"{m}  ({self.name(byhash[r[0]]).split(' [')[0]})"
            self._wmodels = sorted(((v, k) for k, v in seen.items()), key=lambda x: x[0])
        return self._wmodels

    def draw_look(self, c):
        i = self.index[c]
        e = self.entry(c).get("unique", {})
        cur = e.get("弾番号", self.urows[i][self.ix["弾番号"]])
        looks = self.looks()
        label = next((t for t, v in looks if v == cur), str(cur))
        U.note("What flies when the weapon fires: model, trail, hit effects, spin. Many weapons share a look; changing which "
               "look this weapon uses changes only this weapon. Damage and speed stay on the other tabs.")
        ch, v = U.pick("##look", label, looks, 640)
        if ch and v is not None:
            u = dict(e)
            if v == self.urows[i][self.ix["弾番号"]]:
                u.pop("弾番号", None)
            else:
                u["弾番号"] = v
            t = self.entry(c, True)
            if u:
                t["unique"] = u
            else:
                t.pop("unique", None)
        imgui.separator_text("Make a new look")
        st = self.__dict__.setdefault("_newlook", {"from": cur, "model": None})
        ch, v = U.pick("##nlfrom", next((t for t, x in looks if x == st["from"]), str(st["from"])), looks, 640)
        if ch:
            st["from"] = v
        imgui.same_line()
        imgui.text("based on")
        ch, v = U.pick("##nlmodel", st["model"] or "(keep its model)", [("(keep its model)", None)] + self.weapon_models(), 640)
        if ch:
            st["model"] = v
        imgui.same_line()
        imgui.text("model")
        if U.button("Create and use it here"):
            nps = self.app.ev.setdefault("newProjectiles", [])
            nps.append({"from": st["from"], **({"model": st["model"]} if st["model"] else {})})
            u = dict(e)
            u["弾番号"] = len(self._brows) + len(nps) - 1
            self.entry(c, True)["unique"] = u
        U.note("A new look copies the base look's trail, hit effects and spin and can fly any weapon's held model (e.g. "
               "at_pxy_00 = the Pixy's beam dagger). Save delivers the model through the launcher.")
        nps = self.app.ev.get("newProjectiles", [])
        if nps:
            imgui.separator_text("New looks")
            bh = self.app.data.header("bullet_view_param.bin", "UNIQUE")
            if not hasattr(self, "_blabels"):
                self._blabels = C.table_names("bullet_view_param.bin", "UNIQUE", bh)
            for k, p in enumerate(nps):
                imgui.bullet_text(f"{len(self._brows) + k}: from {p['from']}" + (f", model {p['model']}" if p.get("model") else ""))
                if imgui.tree_node(f"Values of this look##nlv{k}"):
                    base = self._brows[p["from"]] if p["from"] < len(self._brows) else self._brows[0]
                    edits = dict(p.get("cells", {}))
                    if cell_editor(f"nlc{k}", bh, self._blabels, base, edits, [("All", list(range(2, len(bh))))], height=300):
                        if edits:
                            p["cells"] = edits
                        else:
                            p.pop("cells", None)
                    U.note("追従SFX = the effect that follows it in flight (GrpBD_R5 = the Pixy's beam dagger blade), "
                           "回転X/Y/Z = spin per axis (degrees per second), scale = size.")
                    imgui.tree_pop()
                if k == len(nps) - 1:  # only the last: removing another would renumber the ones after it
                    imgui.same_line()
                    if imgui.small_button("Remove##nl"):
                        nps.pop()
                        if not nps:
                            self.app.ev.pop("newProjectiles")

    def draw_levels(self, c):
        lh = self.lh
        cols = [k for k, _ in S.WT_LEVEL]
        ch, v = imgui.checkbox("Show the shop columns too (rarity, DP price, rank, sale date, flags)", self.show_shop)
        if ch:
            self.show_shop = v
        if self.show_shop:
            cols += [h for h in lh[2:] if h not in cols and h not in ("0", "1")]
        names = dict(S.WT_LEVEL)
        rows = sorted(self.levels[c], key=lambda r: r[1])
        lv = self.entry(c).get("levels", {})
        if imgui.begin_table("##lv", len(cols) + 1, imgui.TableFlags_.borders | imgui.TableFlags_.row_bg |
                             imgui.TableFlags_.scroll_x | imgui.TableFlags_.sizing_fixed_fit, ImVec2(0, 0)):
            imgui.table_setup_column("Level", imgui.TableColumnFlags_.width_fixed, 90)
            for k in cols:
                imgui.table_setup_column(names.get(k) or C.WEAPON_EN.get(k, k), imgui.TableColumnFlags_.width_fixed, 120)
            imgui.table_headers_row()
            for key, label, game in [("*", "Every level", None)] + [(str(r[1]), f"Lv{r[1]}", r) for r in rows]:
                imgui.push_id(key)
                imgui.table_next_row()
                imgui.table_set_column_index(0)
                imgui.align_text_to_frame_padding()
                mine = lv.get(key, {})
                imgui.text_colored(U.EDITED, label) if mine else imgui.text(label)
                for j, k in enumerate(cols, 1):
                    imgui.table_set_column_index(j)
                    ci = lh.index(k)
                    g = game[ci] if game else (rows[0][ci] if rows else 0)
                    if game is None:
                        ch, nv = value_input(f"##{k}", g, mine.get(k))
                        U.hover("A value here applies to every level (a level's own value wins).")
                    else:
                        ch, nv = value_input(f"##{k}", g, mine.get(k))
                        eff = mine.get(k, lv.get("*", {}).get(k))
                        U.hover(f"In game: {U.fmt(g)}" + (f"   now: {U.fmt(eff)}" if eff is not None else ""))
                    if ch:
                        e = self.entry(c, True).setdefault("levels", {}).setdefault(key, {})
                        if nv is None or (game is not None and nv == g):
                            e.pop(k, None)
                        else:
                            e[k] = float(nv) if isinstance(g, float) else nv
                imgui.pop_id()
            imgui.end_table()
        U.note("Blank = the game's value (hover a box to see it). Times are frames, 60 = 1 s.")

    # melee that sends the target flying: the exe checks 13 hard-coded weapon codes (0x140f3e330); the launcher's stub
    # DLL adds events.json knockbackMelee (pmu/knockback.txt). Found 2026-12-11 (Scopedog pilebunkers).
    GAME_KNOCKBACK = ("at_ght_00_00", "at_dkg_01_00", "at_dkg_03_00", "at_tg3_01_00", "at_t6s_01_01", "at_src_01_00",
                      "at_zla_02_00", "at_x1f_02_00", "at_hjb_02_00", "at_v2g_01_01", "at_rd2_00_00", "at_kpc_02_00",
                      "at_sul_01_00")

    def draw_knockback(self, c):
        i = self.index[c]
        if self.urows[i][self.ix["弾タイプ"]] != 11:
            return
        imgui.separator_text("Blowback")
        if c in self.GAME_KNOCKBACK:
            imgui.text_disabled("Sends targets flying (the game's own list; can't be taken off)")
            return
        kb = self.app.ev.get("knockbackMelee") or []
        on = c in kb
        ch, v = imgui.checkbox("Hits send the target flying (like the Gouf Hover's knuckle)##kb", on)
        if ch:
            kb = [x for x in kb if x != c] + ([c] if v else [])
            if kb:
                self.app.ev["knockbackMelee"] = kb
            else:
                self.app.ev.pop("knockbackMelee", None)
        U.hover("The game decides this by weapon code, not data: the launcher's stub DLL adds these codes to its list "
                "(pmu/knockback.txt). Players need the PMU launcher.")

    # a focused shot that focuses again switches to a partner weapon; the exe's pairs are hard-coded (rva 0xf2d200,
    # 2026-12-12); the stub DLL adds events.json focus2 {base: partner} (pmu/focus2.txt)
    GAME_FOCUS2 = {"wg_nig_00_00": "wg_nig_00_02", "wg_djt_01_00": "wg_djt_02_00", "wg_ngh_00_00": "wg_ngh_00_02",
                   "wz_pa2_00_00": "wz_pa2_00_01", "wg_gm__00_00": "wg_gm__00_01", "wg_dir_00_00": "wg_dir_00_02",
                   "wz_zzg_00_00": "wz_zzg_00_01", "wg_qxt_00_00": "wg_qxt_00_02", "wg_gp2_00_00": "wg_gp2_00_02",
                   "wz_zza_00_00": "wz_zza_00_01", "wg_sup_00_00": "wg_sup_00_02", "sh_hmm_01_00": "sh_hmm_01_01",
                   "wg_abm_00_00": "wg_abm_00_02", "wg_cfg_00_00": "wg_cfg_00_02"}

    def draw_focus2(self, c):
        i = self.index[c]
        if self.urows[i][self.ix["弾タイプ"]] == 11:
            return
        imgui.separator_text("2nd-stage focus")
        f2 = self.app.ev.get("focus2") or {}
        cur = f2.get(c) or self.GAME_FOCUS2.get(c)
        ch, v = U.pick("##f2", self.name(cur) if cur else "(none)", [("(none)", "")] + self.items, 420)
        if ch:
            f2 = dict(f2)
            if v and v != self.GAME_FOCUS2.get(c):
                f2[c] = v
            else:
                f2.pop(c, None)
            if f2:
                self.app.ev["focus2"] = f2
            else:
                self.app.ev.pop("focus2", None)
        U.hover("Focusing a second time switches to this weapon (GM [White Dingo]: Early Prototype Beam Rifle -> its "
                "2nd stage). The game's 14 pairs are fixed in the exe; the launcher's stub DLL adds yours "
                "(pmu/focus2.txt). The partner also has to be on the suit's weapon list, hidden (Unit Changes > "
                "Weapon lists), and it needs its own focus time (収束完了フレーム) on the base weapon.")
        if c in self.GAME_FOCUS2 and c not in f2:
            imgui.same_line()
            imgui.text_disabled("(the game's pair)")

    def draw_unique(self, c):
        self.draw_knockback(c)
        self.draw_focus2(c)
        i = self.index[c]
        u = dict(self.entry(c).get("unique", {}))
        if cell_editor(f"wu_{c}", self.uh, self.labels, self.urows[i], u, self.cats, self.explain):
            e = self.entry(c, True)
            if u:
                e["unique"] = u
            else:
                e.pop("unique", None)

    def draw_links(self, c):
        N, D = self.app.N, self.app.data
        i = self.index[c]
        r = self.urows[i]
        ix = self.ix
        imgui.separator_text("This weapon")
        for col in C.WEAPON_LINK_COLS:
            v = r[ix[col]]
            if v and col != "共有するファンネル":
                imgui.bullet_text(f"{C.WEAPON_EN[col]}: ")
                imgui.same_line()
                if imgui.small_button(f"{self.wname(v)}##{col}"):
                    self.cur = self.codes[v]
                    self.app.tab("Game Data").weapon = self.codes[v]
                t2 = self.urows[v][ix["弾タイプ"]]
                if t2 != r[ix["弾タイプ"]]:
                    imgui.same_line()
                    imgui.text_colored(U.WARN, f"fires {C.PROJECTILE_NAMES.get(t2, t2)} instead")
        for col, src in self.from_links.get(c, []):
            imgui.bullet_text({"収束後の武器番号": "Focusing", "同時発射する武器番号": "Fired together with",
                               "分離後の武器番号00": "Split from", "分離後の武器番号01": "Split from"}.get(col, col) + ": ")
            imgui.same_line()
            if imgui.small_button(f"{self.name(src)}##from{src}{col}"):
                self.cur = src
                self.app.tab("Game Data").weapon = src
        on = sorted(self.carriers.get(c, []))
        imgui.bullet_text(f"Carried by {len(on)} suit(s)" + (": " + ", ".join(on[:12]) + (" ..." if len(on) > 12 else "") if on else ""))
        bt, pid = r[ix["弾タイプ"]], r[ix["個別パラメータID"]]
        imgui.bullet_text(f"Projectile type {bt} ({C.PROJECTILE_NAMES.get(bt, '?')}), table row {pid}")
        act = r[ix["アクション"]]
        same = [x[0] for x in self.urows if x[ix["アクション"]] == act]
        imgui.bullet_text(f"Action hash {act}" + (" (none)" if act == C.fnv1("0") else f": shared by {len(same)} weapons"))
        imgui.bullet_text(f"Animation category {r[ix['アニメカテゴリ']]}, type {r[ix['アニメタイプ']]} "
                          f"(how a suit holds and fires it; suits share their motions per category)")
        if not hasattr(self, "views"):
            self.views = {r[0]: (i, r) for i, r in enumerate(D.rows("weapon_view_param.bin", "UNIQUE"))}
            self.mounts = {}
            for r in D.rows("weapon_view_param.bin", "MOUNT"):
                self.mounts.setdefault(r[1], []).append(r[0])
            self.unit_hash = {C.fnv1(code): code for code in N.unit_rows if isinstance(code, str)}
        nw = self.new_entry(c)
        vcode = (nw.get("model_from") or nw["from"]) if nw else c  # a new weapon has no row in the game's data yet
        vi = self.views.get(C.fnv1(vcode))
        if vi:
            vr = vi[1]
            models = [(vr[k], vr[k + 1]) for k in range(18, 42, 2) if vr[k] not in ("-", "")]
            imgui.bullet_text(f"Model: " + ", ".join(f"{m} on {j}" for m, j in models) +
                              f" (weapon_view_param row {vi[0]}; reticle type {vr[16]}, trigger {vr[17]})")
        stow = [self.unit_hash.get(h, h) for h in self.mounts.get(C.fnv1(vcode), [])]
        if stow:
            imgui.bullet_text("Stowed positions defined on: " + ", ".join(N.unit(x).split(" [")[0] if isinstance(x, str) else str(x)
                                                                    for x in stow[:8]) + (" ..." if len(stow) > 8 else ""))
        if nw or bt == 11:  # rows by weapon and suit (weaponRows), as the build makes them
            self.draw_own_rows(c)
        sub = None if nw else C.PROJECTILE_TABLES.get(bt)  # a new weapon's row is its own (above), not the donor's
        if sub:
            rows = D.rows("weapon_param.bin", sub)
            if 0 <= pid < len(rows):
                imgui.separator_text(f"Projectile row: {sub} #{pid} (shared with every weapon using this row)")
                users = [x[0] for x in self.urows if x[ix["弾タイプ"]] == bt and x[ix["個別パラメータID"]] == pid]
                U.note(f"Used by {len(users)} weapon(s): " + ", ".join(users[:8]) + (" ..." if len(users) > 8 else ""))
                row_editor(self.app, f"sub_{sub}_{pid}", "weapon_param.bin", sub, pid, height=260)
        if bt == 11 and not nw:
            imgui.separator_text(f"Melee motions: melee number {pid}")
            rows = self.infight.get(pid, [])
            U.note("Each suit can have its own swing for this melee number (row with that suit); suits without one use "
                   "the default row (suit 0). Edit them on the Game Data tab > Melee motions.")
            for ri, unit in rows:
                imgui.bullet_text(f"INFIGHT row {ri}: " + ("default (every other suit)" if unit == 0 else N.unit_by_row(unit)))
            if imgui.button("Open these in Game Data"):
                self.app.open_melee(pid)

    # ---- the weapon's own table rows (events.json weaponRows): edited by weapon and suit on the rows as built, so
    # a change reaches only this weapon (new weapons have rows of their own) and only the suit picked
    def preview(self):
        """weapon_param as Save builds it before weaponRows, made by a process of its own (preview_job: about 10 s)
        and kept until newUnits, newWeapons, Unit Changes or Weapon Tuning change (looked at once a second)."""
        import json
        import pickle
        import subprocess
        import sys
        import tempfile
        import time
        p = self.__dict__.setdefault("_pv", {"key": None, "data": None, "busy": None, "err": None, "seen": 0.0,
                                             "want": None})
        now = time.monotonic()
        job = p["busy"]
        if job is not None:  # a build running: done?
            rc = job["proc"].poll()
            if rc is None:
                return p
            p["busy"] = None
            if rc == 0 and os.path.exists(job["out"]):
                with open(job["out"], "rb") as f:
                    p["data"] = pickle.load(f)
                p["err"], p["key"] = None, job["key"]
            else:
                job["log"].seek(0)
                err = job["log"].read().decode("utf-8", "replace").strip().splitlines()
                p["err"], p["key"] = (err[-1] if err else f"exit code {rc}"), job["key"]
            job["log"].close()
            for f in (job["out"], job["ev"], job["log"].name):
                if os.path.exists(f):
                    os.remove(f)
            os.rmdir(os.path.dirname(job["out"]))
        if now - p["seen"] < 1.0 and p["want"] is not None:
            key = p["want"]
        else:
            ev = self.app.ev
            key = json.dumps({k: ev.get(k) for k in E.PREVIEW_SECTIONS}, sort_keys=True, ensure_ascii=False,
                             default=str)
            p["seen"], p["want"] = now, key
        if p["key"] != key and p["busy"] is None:
            tmp = tempfile.mkdtemp(prefix="psu_preview_")
            evp, out = os.path.join(tmp, "sections.json"), os.path.join(tmp, "rows.pickle")
            with open(evp, "w", encoding="utf-8") as f:
                f.write(key)
            here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            log = open(os.path.join(tmp, "log.txt"), "w+b")  # a file, not a pipe: a full pipe would stall it
            proc = subprocess.Popen([sys.executable, "-m", "psu_suite.preview_job", self.app.data.path, evp, out],
                                    cwd=here, stdout=log, stderr=log,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            p["busy"] = {"proc": proc, "out": out, "ev": evp, "key": key, "log": log}
        return p

    def rows_entry(self, c, create=False):
        wr = self.app.ev.setdefault("weaponRows", {}) if create else self.app.ev.get("weaponRows", {})
        return wr.setdefault(c, {}) if create else wr.get(c, {})

    def drop_rows_entry(self, c, kind, who=None):
        e = self.rows_entry(c)
        if kind == "melee":
            e.get("melee", {}).pop(who, None)
            if not e.get("melee"):
                e.pop("melee", None)
        else:
            e.pop(kind, None)
        wr = self.app.ev.get("weaponRows", {})
        if c in wr and not wr[c]:
            del wr[c]
        if "weaponRows" in self.app.ev and not wr:
            del self.app.ev["weaponRows"]

    def draw_own_rows(self, c):
        N = self.app.N
        p = self.preview()
        if p["err"]:
            imgui.separator_text("Rows of its own")
            imgui.text_colored(U.WARN, f"Could not build the preview: {p['err']}")
            return
        d = p["data"]
        if d is None:
            imgui.separator_text("Rows of its own")
            imgui.text_disabled("Building the tables as Save makes them (about 10 seconds)...")
            return
        codes = d.get("codes") or d.setdefault("codes", [x[0] for x in d["rows"]])
        if c not in codes:
            imgui.text_disabled("(not in the built tables yet: wait for the preview to update)")
            return
        bc, pc = d["bc"], d["pc"]
        mine = self.rows_entry(c).get("melee", {})
        ck = (id(d), c, tuple(mine))  # per weapon and preview: these lists cost milliseconds, so not every frame
        cache = self.__dict__.setdefault("_rowcache", {})
        if cache.get("key") != ck:
            r = d["rows"][codes.index(c)]
            bt, pid = r[bc], r[pc]
            users = [x[0] for x in d["rows"] if x[bc] == bt and x[pc] == pid and x[0] != c]
            carriers = sorted({S.code_of(x) for x in self.carriers.get(c, set())} |
                              set((self.new_entry(c) or {}).get("suits", [])) | set(mine) - {"default"})
            opts = [("default (every suit without its own row)", "default")] +                    [(N.unit(u) + ("  (carries it)" if u in carriers else ""), u) for u in carriers] +                    [(lab, S.code_of(lab)) for lab in N.units() if S.code_of(lab) not in carriers]
            cache.clear()
            cache.update(key=ck, bt=bt, pid=pid, users=users, carriers=carriers, opts=opts,
                         labels={b: a for a, b in opts},
                         others=", ".join(N.weapon(u).split(" [")[0] for u in users[:4]) + (" ..." if len(users) > 4 else ""))
        bt, pid, users, others = cache["bt"], cache["pid"], cache["users"], cache["others"]
        busy = "  (updating...)" if p["busy"] else ""
        if bt != 11:
            t = C.PROJECTILE_TABLES.get(bt)
            if not t or not 0 <= pid < len(d["tables"][t]):
                return
            imgui.separator_text(f"Projectile row: {t} #{pid}{busy}")
            U.note("This weapon's own row." if not users else f"Shared with {len(users)} other weapon(s): {others}. "
                   "A change here changes them too.")
            h = d["headers"][t]
            edits = dict(self.rows_entry(c).get("projectile", {}))
            if cell_editor(f"wrp{c}", h, C.table_names("weapon_param.bin", t, h), d["tables"][t][pid], edits,
                           [("All", list(range(len(h))))], height=260):
                if edits:
                    self.rows_entry(c, True)["projectile"] = edits
                else:
                    self.drop_rows_entry(c, "projectile")
            return
        imgui.separator_text(f"Melee swings, suit by suit: melee number {pid}{busy}")
        U.note(("Only this weapon has this melee number. " if not users else
                f"Also used by {len(users)} other weapon(s): {others}. ") +
               "Pick a suit: a change makes that suit's own row (a copy of the one it uses now), so no other suit "
               "changes. \"default\" changes every suit without a row of its own.")
        carriers, opts = cache["carriers"], cache["opts"]
        st = self.__dict__.setdefault("_rowsuit", {})
        who = st.get(c) or (next(iter(mine)) if mine else (carriers[0] if carriers else None))
        ch, v = U.pick(f"##wrs{c}", (cache["labels"].get(who, "") if who else "(pick a suit)"), opts, 460)
        if ch:
            st[c] = who = v
        if mine:
            imgui.same_line()
            imgui.text_disabled("Changed: " + ", ".join("default" if w == "default" else N.unit(w).split(" [")[0]
                                                       for w in mine))
        if not who:
            return
        inf = d["tables"]["INFIGHT"]
        if who == "default":
            at = E.generic_default_row(inf, pid)
        elif who in d["units"]:
            ui = d["units"].index(who)
            at = E.infight_row(inf, pid, ui, d["banks"].get(ui))
        else:
            at = None
        if at is None:
            imgui.text_disabled("No row for this melee number on that suit.")
            return
        if who != "default":
            own = inf[at][1] == d["units"].index(who)
            imgui.text_disabled("Its own row." if own else ("Uses the default row now: a change gives it a row of its own."
                                                            if who not in mine else "Gets a row of its own (a copy of "
                                                            "the default) at Save."))
        h = d["headers"]["INFIGHT"]
        edits = dict(mine.get(who, {}))
        if cell_editor(f"wrm{c}{who}", h, C.table_names("weapon_param.bin", "INFIGHT", h), inf[at], edits,
                       C.INFIGHT_CATEGORIES, height=300):
            if edits:
                self.rows_entry(c, True).setdefault("melee", {})[who] = edits
            elif who in mine:
                self.drop_rows_entry(c, "melee", who)
        if who in mine and imgui.small_button(f"Back to the row it used before##wrb{c}"):
            self.drop_rows_entry(c, "melee", who)

    def draw_transplant(self, c):
        N = self.app.N
        U.note("Copies the chosen groups of whole-weapon values from another weapon into this one (as tuning: blank them "
               "to undo). To put a weapon on another suit, add it to that suit's weapon lists on Unit Changes; "
               "\"Kind & animation\" decides how the suit holds and fires it, \"Projectile\" what it shoots.")
        ch, v = U.pick("Donor weapon", N.weapon(self.donor) if self.donor else "", [(n, k) for n, k in self.items], 420)
        if ch:
            self.donor = v
        for cat, idx in self.cats:
            ch, on = imgui.checkbox(cat, cat in self.donor_cats)
            if ch:
                self.donor_cats ^= {cat}
            imgui.same_line()
        imgui.new_line()
        lv = getattr(self, "donor_levels", False)
        ch, lv = imgui.checkbox("Also copy the per-level stats (damage, stagger, range, magazine, ammo, HP) level by level", lv)
        if ch:
            self.donor_levels = lv
        if U.button("Copy", bool(self.donor) and self.donor != c and (self.donor_cats or lv)):
            self.copy_from(c, self.donor)

    def copy_from(self, c, donor):
        di, ti = self.index[donor], self.index[c]
        dr, tr = self.urows[di], self.urows[ti]
        e = self.entry(c, True)
        u = e.setdefault("unique", {})
        n = 0
        for cat, idx in self.cats:
            if cat not in self.donor_cats:
                continue
            for i in idx:
                key = C.col_key(self.uh, i)
                if dr[i] != tr[i]:
                    u[key] = dr[i]
                    n += 1
                else:
                    u.pop(key, None)
        if not u:
            e.pop("unique")
        if getattr(self, "donor_levels", False):
            dl = {r[1]: r for r in self.levels.get(donor, [])}
            lv = e.setdefault("levels", {})
            for r in self.levels[c]:
                d = dl.get(r[1]) or (dl[max(dl)] if dl else None)
                if not d:
                    continue
                cells = lv.setdefault(str(r[1]), {})
                for k, _ in S.WT_LEVEL:
                    ci = self.lh.index(k)
                    if d[ci] != r[ci]:
                        cells[k] = d[ci]
                        n += 1
        self.app.status = f"Copied {n} value(s) from {donor} to {c} (not saved yet)."

    def tidy(self, ev):
        wt = ev.get("weaponTuning")
        if wt is None:
            return
        for c in list(wt):
            t = wt[c]
            t["levels"] = {k: v for k, v in t.get("levels", {}).items() if v}
            for k in ("levels", "unique"):
                if not t.get(k):
                    t.pop(k, None)
            if not t:
                del wt[c]
        if not wt:
            ev.pop("weaponTuning")
        tidy_table_edits(ev)


# ---------------------------------------------------------------- Skill Tuning

class SkillTuningTab:
    """Rewrite any skill's or custom part's perk row (events.json skillTuning)."""
    title = "Skill Tuning"

    def __init__(self, app):
        self.app = app
        self.D = None
        self.cur = None

    def draw(self):
        if self.D is None:
            if getattr(self, "_shown_loading", False):
                from . import events_model as G
                self.D = S.TuningData(self.app.N, G.capture())
                self.effect_opts = [("(none)", 0)] + [(f"{v['name']} [{k}]", int(k)) for k, v in
                                                     sorted(self.D.effects.items(), key=lambda x: int(x[0]))]
                self.cond_opts = [("Always on [0]", 0)] + [(f"{v['name']} [{k}]", int(k)) for k, v in
                                                          sorted(self.D.conds.items(), key=lambda x: int(x[0]))]
            self._shown_loading = True
            imgui.text("Loading skills...")
            return
        D = self.D
        tuning = self.app.ev.get("skillTuning", {})
        imgui.begin_child("##left", ImVec2(400, 0))
        ws = U.search("##ssearch", "Search skills and custom parts")
        ch, v = imgui.checkbox("Only what I've tuned (★)", getattr(self, "only", False))
        if ch:
            self.only = v
        items = [("★ " + lab if key in tuning else lab, key, U.EDITED if key in tuning else None)
                 for lab, key in sorted(D.labels.items(), key=lambda x: x[0].lower())
                 if (not getattr(self, "only", False) or key in tuning) and U.matches(ws, lab, key)]
        imgui.text_disabled(f"{len(items)} shown. Unnamed skills are the hidden ones (boss mechanics, base handling, "
                            "weapon skills).")
        self.cur = U.select_list("##slist", items, self.cur)
        imgui.end_child()
        imgui.same_line()
        imgui.begin_child("##right", ImVec2(0, 0))
        if self.cur is None:
            U.note("Pick a skill or part on the left.")
        else:
            self.draw_skill(self.cur)
        imgui.end_child()

    def draw_skill(self, key):
        D = self.D
        game = D.game(key)
        tuning = self.app.ev.get("skillTuning", {})
        t = copy.deepcopy(tuning.get(key, game))
        before = copy.deepcopy(t)
        imgui.text(D.key_label.get(key, key))
        row = D.skill_row.get(key)
        on = sorted(D.holders.get(row, [])) if row is not None else []
        U.note(f"Key {key}, perk row {D.targets[key]}." + (f" Carried by: {', '.join(on[:10])}" +
                                                          (f" and {len(on) - 10} more" if len(on) > 10 else "") + "." if on else ""))
        others = [k for k in D.sharing.get(D.targets[key], []) if k != key]
        if others:
            U.warn(f"Shared: this perk row is also used by {len(others)} other skill(s)/part(s), e.g. "
                   f"{', '.join(D.key_label.get(k, k) for k in others[:3])}. Tuning it changes all of them.")
        imgui.separator_text("Description (with your values)")
        U.colored(U.GRAY, self.preview(key, t))
        imgui.separator_text("Trigger")
        if U.form("trig", 200):
            U.row("Condition")
            ch, v = U.pick("##cond", D.cond_label(t["cond"]), self.cond_opts, 460)
            if ch:
                t["cond"] = v
            imgui.same_line()
            imgui.text_disabled(f"game: {D.cond_label(game['cond'])}")
            for k, lab in (("cv1", "Value 1"), ("cv2", "Value 2"), ("time", "Duration (frames, -1 = until it ends)")):
                U.row(lab)
                ch, v = U.num_input(f"##{k}{key}", t[k], int, -32768, 32767)
                if ch:
                    t[k] = v
                imgui.same_line()
                imgui.text_disabled(f"game: {game[k]}" + (f" ({game[k] / 60:g} s)" if k == "time" and game[k] > 0 else ""))
            imgui.end_table()
        imgui.separator_text("Effects (empty slots are left out)")
        if U.begin_table("##eff", 4, 0, flags=imgui.TableFlags_.sizing_fixed_fit):
            U.columns(("#", 30), "Effect", ("Value", 100), "In game")
            eff = t["effects"]
            for j in range(E.PERK_EFFECTS):
                imgui.push_id(f"e{j}")
                imgui.table_next_row()
                imgui.table_set_column_index(0)
                imgui.align_text_to_frame_padding()
                imgui.text(str(j + 1))
                e, x = eff[j] if j < len(eff) else (0, 0)
                imgui.table_set_column_index(1)
                ch, v = U.pick("##e", D.effect_label(e) if e else "(none)", self.effect_opts, 420)
                if ch:
                    if j < len(eff):
                        if v:
                            eff[j][0] = v
                        else:
                            eff.pop(j)
                    elif v:
                        eff.append([v, 0])
                imgui.table_set_column_index(2)
                if e:
                    ch, v = U.num_input(f"##x{key}{j}", x, int, -32768, 32767, width=90)
                    if ch:
                        eff[j][1] = v
                imgui.table_set_column_index(3)
                ge = game["effects"][j] if j < len(game["effects"]) else None
                imgui.text_disabled(f"{D.effect_label(ge[0])} = {ge[1]}" if ge else "")
                imgui.pop_id()
            imgui.end_table()
        if U.button("Reset to game values", key in tuning):
            tuning.pop(key, None)
            return
        U.note("Every suit with this skill (or part) gets the change. Names come from tools/perk_effects.json: \"N\" is "
               "the value, \"flag\" means 1 = on. Values are whole numbers from -32768 to 32767.")
        if t != before:
            if t == game:
                self.app.ev.get("skillTuning", {}).pop(key, None)
            else:
                self.app.ev.setdefault("skillTuning", {})[key] = t

    def preview(self, key, t):
        text = self.D.desc.get(key, "")
        if text in ("", "?") or text.startswith("@"):
            return "(no description in the game)"
        text = re.sub(r"\s*\n\s*", " ", text)
        vals = [v for _, v in t["effects"]]
        text = re.sub(r"\$(\d)", lambda m: str(vals[int(m.group(1))]) if int(m.group(1)) < len(vals) else m.group(0), text)
        return text.replace("$a", str(t["cv1"])).replace("$b", str(t["cv2"])).replace("%%", "%")

    def tidy(self, ev):
        if "skillTuning" in ev and not ev["skillTuning"]:
            ev.pop("skillTuning")
