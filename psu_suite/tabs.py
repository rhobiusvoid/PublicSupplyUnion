"""tabs.py - the PMU suite's editing tabs (app.py): Situation Battles, Rotation, Quick Events, Unit Changes,
Shop & DLC, DP Shop, Monthly MS, Login Gifts, Server. Weapon / Skill Tuning live in tuning.py."""
import copy
import json
import os
import random
import re

from imgui_bundle import ImVec2, imgui

from . import events_build as E
from . import events_model as G
from . import legacy_tk as S
from . import columns as C
from . import ui as U
from .tuning import SkillTuningTab, WeaponTuningTab, cell_editor  # noqa: F401  (re-exported for app)

from .workspace import ROOT
code_of = S.code_of


def loading(tab, what, fn):
    """Show 'Loading...' for one frame, then run fn (parsing tables takes a few seconds). True when ready."""
    if getattr(tab, "_ready", False):
        return True
    if getattr(tab, "_loading", False):
        fn()
        tab._ready = True
        return True
    tab._loading = True
    imgui.text(f"Loading {what}...")
    return False


def strength_ui(k):
    return (lambda v: v - 100) if k in S.STRENGTH else None


def strength_store(k):
    return (lambda v: v + 100) if k in S.STRENGTH else None


def stat_grid(sid, stats, cols=4):
    """SIT_STATS boxes bound to the stats dict (blank = not set; strengths as the game shows them)."""
    if imgui.begin_table(sid, cols * 2, imgui.TableFlags_.sizing_fixed_fit):
        for i, k in enumerate(S.SIT_STATS):
            if i % cols == 0:
                imgui.table_next_row()
            imgui.table_set_column_index((i % cols) * 2)
            imgui.align_text_to_frame_padding()
            imgui.text(S.LEVEL_NAMES[k])
            imgui.table_set_column_index((i % cols) * 2 + 1)
            U.opt_num(stats, k, f"##{sid}{k}", int, 0, None, 80, strength_ui(k), strength_store(k))
        imgui.end_table()


def code_list(sid, items, label_of, options, add_label="Add"):
    """A small list with a picker to add and a remove button per entry. items is changed in place."""
    imgui.push_id(sid)
    for i, x in enumerate(list(items)):
        imgui.push_id(str(i))
        if imgui.small_button("x"):
            items.pop(i)
            imgui.pop_id()
            break
        imgui.same_line()
        imgui.text(label_of(x))
        imgui.pop_id()
    ch, v = U.pick(f"##{add_label}", "", options, 380)
    imgui.same_line()
    imgui.text_disabled(add_label)
    if ch and v not in items:
        items.append(v)
    imgui.pop_id()


# ---------------------------------------------------------------- Situation Battles

class SituationsTab:
    title = "Situation Battles"

    def __init__(self, app):
        self.app = app
        self.cur = None
        self.suit = None  # (team, index)
        self.any_weapon = {}

    def sits(self):
        return self.app.ev.setdefault("situations", [])

    def opts(self):
        N = self.app.N
        if not hasattr(self, "_skills"):
            self._skills = [(lab, code_of(lab)) for lab in N.skill_labels()]
            self._parts = [(N.part(no, lv), [no, lv]) for no, lv in sorted(N.parts)]
            self._units = [(lab, code_of(lab)) for lab in N.units()]
            self._sits = [(N.situation(i), i) for i in N.situation_ids()]
        return self._skills, self._parts, self._units, self._sits

    def draw(self):
        if not loading(self, "names", lambda: self.app.N):
            return
        skills, parts, units, sits = self.opts()
        N = self.app.N
        imgui.begin_child("##left", ImVec2(300, 0))
        ws = U.search("##sitq", "Search situations")
        items = [(f"{s['id']} {s.get('name', '')}".strip(), i) for i, s in enumerate(self.sits())
                 if U.matches(ws, s["id"], s.get("name", ""))]
        new = U.select_list("##sits", items, self.cur, -imgui.get_frame_height_with_spacing() * 2)
        if new != self.cur:
            self.cur, self.suit = new, None
        ch, v = U.pick("##newsit", "", sits, 200)
        imgui.same_line()
        imgui.text("New")
        if ch:
            self.new(v)
        if U.button("Delete", self.cur is not None):
            s = self.sits()[self.cur]
            self.app.dlg.ask(f"Delete situation {s['id']}? The game's own version comes back.", self.delete)
        imgui.end_child()
        imgui.same_line()
        imgui.begin_child("##right", ImVec2(0, 0))
        if self.cur is None or self.cur >= len(self.sits()):
            U.note("Pick a situation, or make one with New (it replaces one of the game's situations; its name and "
                   "picture stay the game's). A situation only shows up in a Quick slot you give it on the Quick Events tab.")
        else:
            self.draw_sit(self.sits()[self.cur], skills, parts, units, sits)
        imgui.end_child()

    def new(self, sid):
        N = self.app.N
        if any(s["id"] == sid for s in self.sits()):
            self.app.dlg.error(f"Situation {sid} is already in the list.")
            return
        r = [x for x in N.situ if x[0] == sid][0]
        lvl = max([s.get("level", 98) for s in self.sits()] + [98]) + 1
        self.sits().append({"id": sid, "level": lvl, "weaponLevel": lvl, "rule": {"from": 7, "secGame": 480},
                            "common": {}, "teams": [{"base": r[1], "avatar": "ava00006", "suits": []},
                                                    {"base": r[14], "avatar": "ava00004", "suits": []}]})
        self.cur, self.suit = len(self.sits()) - 1, None

    def delete(self):
        self.sits().pop(self.cur)
        self.cur, self.suit = None, None

    def draw_sit(self, s, skills, parts, units, sits):
        N = self.app.N
        imgui.push_id(f"sit{self.cur}")
        imgui.separator_text("Match")
        if U.form("match", 230):
            U.row("Replaces the game's situation")
            ch, v = U.pick("##sid", N.situation(s["id"]), sits, 360)
            if ch:
                s["id"] = v
            U.row("Name (note only)")
            ch, v = U.text_input("##name", s.get("name", ""), 240)
            if ch:
                if v.strip():
                    s["name"] = v
                else:
                    s.pop("name", None)
            U.row("Match minutes", "Applies to every Situation Battle")
            ch, v = U.num_input("##min", round(s.get("rule", {}).get("secGame", 480) / 60, 2), float, 1, 30)
            if ch:
                s.setdefault("rule", {"from": 7})["secGame"] = int(round(v * 60))
            U.row("New unit level", "An unused level (80+) the suits get copied into, so no normal suit changes.")
            ch, v = U.num_input("##lvl", s.get("level"), int, 1, 255)
            if ch:
                s["level"] = v
            U.row("New weapon level")
            ch, v = U.num_input("##wlvl", s.get("weaponLevel", s.get("level")), int, 1, 255)
            if ch:
                s["weaponLevel"] = v
            imgui.end_table()
        U.note("The match uses Simple Battle rules (free beacon spawns, bases can't be destroyed).")
        imgui.separator_text("Every suit gets")
        c = s.setdefault("common", {})
        stats = c.setdefault("stats", {})
        stat_grid("cstats", stats)
        if U.form("common2", 230):
            U.row("Max boost speed (cap 250)")
            U.opt_num(c, "hsm", "##hsm", int, 1, 250)
            U.row("Turning +")
            U.opt_num(c, "turn", "##turn", int, 0, 200)
            U.row("Skills")
            code_list("cskills", c.setdefault("skills", []), N.skill, skills, "add a skill")
            U.row("Custom parts", "They replace the suit's part of the same kind.")
            code_list("cparts", c.setdefault("parts", []), lambda p: N.part(*p), parts, "add a part")
            imgui.end_table()
        for t, name in enumerate(("Team A", "Team B")):
            teams = s.setdefault("teams", [{}, {}])
            while len(teams) < 2:
                teams.append({})
            team = teams[t]
            imgui.separator_text(name)
            imgui.push_id(f"team{t}")
            imgui.text("Base")
            imgui.same_line()
            ch, v = U.pick("##base", team.get("base", ""), [(b, b) for b in N.bases], 140, free_text=True)
            if ch:
                team["base"] = v
            imgui.same_line()
            imgui.text("Pilot look")
            imgui.same_line()
            ch, v = U.pick("##ava", team.get("avatar", ""), [(a, a) for a in N.avatars], 140, free_text=True)
            if ch:
                team["avatar"] = v
            suits = team.setdefault("suits", [])
            if U.begin_table("##suits", 3, 7 * imgui.get_text_line_height_with_spacing() + 30):
                U.columns("Suit", "Main / melee", "Changes")
                for i, u in enumerate(suits):
                    a, b, x = self.suit_row(u)
                    imgui.table_next_row()
                    imgui.table_set_column_index(0)
                    if imgui.selectable(f"{a}##{i}", self.suit == (t, i), imgui.SelectableFlags_.span_all_columns)[0]:
                        self.suit = (t, i)
                    imgui.table_set_column_index(1)
                    imgui.text_unformatted(b)
                    imgui.table_set_column_index(2)
                    imgui.text_unformatted(x)
                imgui.end_table()
            sel = self.suit[1] if self.suit and self.suit[0] == t and self.suit[1] < len(suits) else None
            if U.button("Add", len(suits) < 6):
                suits.append({"unit": ""})
                self.suit = (t, len(suits) - 1)
            imgui.same_line()
            if U.button("Copy", sel is not None and len(suits) < 6):
                suits.insert(sel + 1, copy.deepcopy(suits[sel]))
                self.suit = (t, sel + 1)
            imgui.same_line()
            if U.button("Remove", sel is not None):
                suits.pop(sel)
                self.suit = None
            imgui.same_line()
            if U.button("Up", sel is not None and sel > 0):
                suits[sel - 1], suits[sel] = suits[sel], suits[sel - 1]
                self.suit = (t, sel - 1)
            imgui.same_line()
            if U.button("Down", sel is not None and sel + 1 < len(suits)):
                suits[sel + 1], suits[sel] = suits[sel], suits[sel + 1]
                self.suit = (t, sel + 1)
            imgui.same_line()
            imgui.text_disabled(f"{len(suits)}/6 suits")
            if sel is not None:
                imgui.indent()
                self.draw_suit(suits[sel], skills, parts, units, f"{self.cur}_{t}_{sel}")
                imgui.unindent()
            imgui.pop_id()
        imgui.pop_id()

    def suit_row(self, u):
        N = self.app.N
        w = []
        for k in ("main", "melee"):
            w.append(f"{N.P.weapon_label(u[k][0]).split(' [')[0]} {u[k][1]}" if u.get(k) else "(from source)")
        extra = []
        fr = u.get("from", {})
        if fr.get("situation"):
            extra.append(f"from situation {fr['situation']}")
        elif fr.get("level"):
            extra.append(f"from Lv{fr['level']}")
        for k, lab in (("meleeDamage", "melee +"), ("rangedDamage", "ranged +")):
            if u.get(k):
                extra.append(f"{lab}{u[k]}%")
        if u.get("reloadSeconds"):
            extra.append(f"reload {u['reloadSeconds']}s")
        for k in ("stats", "weapon"):
            if u.get(k):
                extra.append(k)
        for k in ("skills", "parts"):
            if u.get(k):
                extra.append(f"{len(u[k])} {k}")
        return (N.unit(u["unit"]) if u.get("unit") else "(pick a suit)"), " / ".join(w), ", ".join(extra)

    def draw_suit(self, u, skills, parts, units, sid):
        N = self.app.N
        imgui.push_id("suit" + sid)
        imgui.separator_text("Selected suit")
        if U.form("suit", 200):
            U.row("Suit")
            ch, v = U.pick("##unit", N.unit(u["unit"]) if u.get("unit") else "", units, 420)
            if ch:
                u["unit"] = v
            U.row("Base stats from")
            fr = u.get("from", {})
            mode = "situation" if fr.get("situation") else "level" if fr.get("level") else "top"
            for m, lab in (("top", "its highest normal level"), ("level", "level"), ("situation", "the game's situation")):
                if imgui.radio_button(lab, mode == m) and mode != m:
                    u.pop("from", None)
                    if m == "level":
                        u["from"] = {"level": 1}
                    elif m == "situation":
                        u["from"] = {"situation": 1}
                    mode = m
                if m != "top" and mode == m:
                    imgui.same_line()
                    ch, v = U.num_input(f"##from{m}", u["from"][m], int, 1, 999, width=60)
                    if ch:
                        u["from"][m] = v
                imgui.same_line()
            imgui.new_line()
            any_w = self.any_weapon.get(sid, any(u.get(k) and u[k][0] not in set(
                N.P.weapon_choices(u.get("unit", ""), False) + N.P.weapon_choices(u.get("unit", ""), True))
                for k in ("main", "melee")) if u.get("unit") else False)
            for k, lab in (("main", "Main weapon"), ("melee", "Melee weapon")):
                U.row(lab)
                cur = u.get(k)
                opts = [(x, code_of(x)) for x in N.weapons(u.get("unit", ""), k == "melee", any_w)] if u.get("unit") else []
                ch, v = U.pick(f"##{k}", N.weapon(cur[0]) if cur else "", [("(from the source)", None)] + opts, 380)
                if ch:
                    if v is None:
                        u.pop(k, None)
                    else:
                        u[k] = [v, cur[1] if cur else "max"]
                if cur:
                    imgui.same_line()
                    ch, v = U.choice(f"level##{k}lv", cur[1], ["max", 1, 2, 3, 4, 5, 6, 7], 70)
                    if ch:
                        cur[1] = v
            U.row("")
            ch, v = imgui.checkbox("Any weapon (every main / melee weapon in the game, not just this suit's)", any_w)
            if ch:
                self.any_weapon[sid] = v
            for k, lab, kind, lo, hi in (("meleeDamage", "Melee damage +%", int, 0, 500),
                                         ("rangedDamage", "Ranged damage +%", int, 0, 500),
                                         ("reloadSeconds", "Main weapon reload (seconds)", float, 0.1, 60)):
                U.row(lab)
                U.opt_num(u, k, f"##{k}", kind, lo, hi)
            wpn = u.setdefault("weapon", {})
            for k, lab in S.WEAPON_FIELDS.items():
                U.row(lab)
                U.opt_num(wpn, k, f"##w{k}", float, 0)
            U.row("Extra skills", "A skill replaces the suit's skill of the same family, else takes a free slot.")
            code_list("skills", u.setdefault("skills", []), N.skill, skills, "add a skill")
            U.row("Extra custom parts", "At most 8 custom parts per suit in total.")
            code_list("parts", u.setdefault("parts", []), lambda p: N.part(*p), parts, "add a part")
            imgui.end_table()
        imgui.text("Stats (blank = the source's or 'every suit')")
        stat_grid("sstats", u.setdefault("stats", {}))
        imgui.pop_id()

    def tidy(self, ev):
        for s in ev.get("situations", []):
            c = s.get("common", {})
            for k in ("stats", "skills", "parts"):
                if k in c and not c[k]:
                    del c[k]
            for team in s.get("teams", []):
                for u in team.get("suits", []):
                    for k in ("stats", "skills", "parts", "weapon"):
                        if k in u and not u[k]:
                            del u[k]
        if "situations" in ev and not ev["situations"]:
            ev.pop("situations")

    def check(self, ev):
        N = self.app.N
        for s in ev.get("situations", []):
            if "level" not in s:
                raise ValueError(f"Situation {s['id']}: set the new unit level")
            for t, team in enumerate(s.get("teams", [])):
                if not team.get("base") or not team.get("avatar"):
                    raise ValueError(f"Situation {s['id']}: team {'AB'[t]} needs a base and a pilot look")
                if len(team.get("suits", [])) > 6:
                    raise ValueError(f"Situation {s['id']}: at most 6 suits a team")
                for u in team.get("suits", []):
                    if u.get("unit") not in N.P.levels:
                        raise ValueError(f"Situation {s['id']} team {'AB'[t]}: a suit has no unit picked")
                    if "situation" not in u.get("from", {}) and not (u.get("main") and u.get("melee")):
                        raise ValueError(f"Situation {s['id']} {N.unit(u['unit'])}: pick a main and a melee weapon "
                                         "(or take the suit from a situation)")

    def reset(self):
        self.cur = self.suit = None


# ---------------------------------------------------------------- Rotation

class RotationTab:
    """The normal Rated / Quick rotation (events.json "rotation" + "seed")."""
    title = "Rotation"
    DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]

    def __init__(self, app):
        from . import rotation as R
        self.R = R
        self.app = app
        self.day = 0
        self.reset()

    def reset(self):
        """Tab state <- events.json."""
        cfg = self.R.rotation_config(self.app.ev)
        self.st = {"costs": ", ".join(str(c) for c in cfg["costs"]),
                   "sizes": {p: list(cfg["sizes"][p]) for p in ("RMPRM", "QMPRM")},
                   "space": {p: cfg["space"][p] for p in ("RMPRM", "QMPRM")},
                   "seed": cfg["seed"], "pool": {m: cfg["spacePool"].count(m) for m in self.R.SPACE_NAMES},
                   "ground": {m: list(cfg["ground"][m]) for m in self.R.GROUND}}
        self.err = ""
        self.plan = None

    def config(self):
        R, st = self.R, self.st
        costs = [S.num(x, "Rotation cost", 100, 800) for x in st["costs"].replace(",", " ").split()]
        rot = {}
        if costs != R.COSTS:
            rot["costs"] = costs
        sizes = {k: list(st["sizes"][p]) for k, p in (("rated", "RMPRM"), ("quick", "QMPRM"))}
        if sizes != {"rated": R.SLOT_SIZE["RMPRM"], "quick": R.SLOT_SIZE["QMPRM"]}:
            rot["sizes"] = sizes
        space = {k: st["space"][p] for k, p in (("rated", "RMPRM"), ("quick", "QMPRM"))}
        if space != {"rated": 3, "quick": 3}:
            rot["spaceSlot"] = space
        if st["pool"] != {m: R.SPACE_POOL.count(m) for m in st["pool"]}:
            rot["spacePool"] = [m for m in sorted(st["pool"]) for _ in range(st["pool"][m])]
        ground = {str(m): v for m, v in st["ground"].items() if tuple(v) != R.GROUND[m][1:5]}
        if ground:
            rot["ground"] = ground
        cfg = R.rotation_config({"seed": st["seed"], "rotation": rot})
        R.validate_rotation(cfg)
        return rot, cfg

    def write(self):
        try:
            rot, cfg = self.config()
        except ValueError as err:
            self.err = str(err)
            return
        self.err = ""
        self.app.ev["seed"] = self.st["seed"]
        if rot:
            self.app.ev["rotation"] = rot
        else:
            self.app.ev.pop("rotation", None)
        self.plan = None

    def draw(self):
        R, st = self.R, self.st
        changed = False
        imgui.separator_text("Brackets")
        if U.form("br", 170):
            U.row("Cost cycle", "Every 2-hour block moves one step along this list: Rated shows the next 4 costs, Quick "
                                f"the 4 after those (wrapping). Costs: {', '.join(str(c) for c in sorted(R.COST))}.")
            ch, v = U.text_input("##costs", st["costs"], 420)
            if ch:
                st["costs"], changed = v, True
            for p, lab in (("RMPRM", "Rated"), ("QMPRM", "Quick")):
                U.row(f"{lab} team sizes")
                for i in range(4):
                    ch, v = U.choice(f"##{p}{i}", st["sizes"][p][i], list(R.SIZE_CODE), 70)
                    if ch:
                        st["sizes"][p][i], changed = v, True
                    imgui.same_line()
                imgui.text("space Bracket")
                imgui.same_line()
                ch, v = U.choice(f"##{p}sp", st["space"][p], [("none", None)] + [(str(i + 1), i) for i in range(4)], 70)
                if ch:
                    st["space"][p], changed = v, True
            U.row("Map seed", "The seed picks the weighted map pools; the same seed always gives the same week.")
            ch, v = U.num_input("##seed", st["seed"], int, 0, 2 ** 31 - 1, width=120)
            if ch:
                st["seed"], changed = v, True
            imgui.same_line()
            if imgui.button("New seed"):
                st["seed"], changed = random.randint(1, 99999999), True
            imgui.end_table()
        imgui.columns(2, "##rotcols", False)
        imgui.separator_text("Space pool (8 entries at most)")
        for m, n in sorted(R.SPACE_NAMES.items()):
            ch, v = U.num_input(f"{n}##pool{m}", st["pool"][m], int, 0, 8, width=60)
            if ch:
                st["pool"][m], changed = v, True
        U.note("Times listed in the pool: 2 = twice as likely as 1, 0 = never.")
        imgui.next_column()
        imgui.separator_text("Ground maps")
        ws = U.search("##gq", "Search maps", 200)
        if U.begin_table("##ground", 5, 300):
            U.columns("Map", ("Score", 60), ("Low 300-400", 90), ("Mid 450-550", 90), ("High 600-750", 90))
            for m, v in R.GROUND.items():
                if not U.matches(ws, v[0], m):
                    continue
                imgui.table_next_row()
                imgui.table_set_column_index(0)
                imgui.text(f"{v[0]} [{m}]")
                g = st["ground"][m]
                imgui.table_set_column_index(1)
                ch, x = U.choice(f"##s{m}", g[0], [0, 1, 2, 3, 4, 5], 50)
                if ch:
                    g[0], changed = x, True
                for j in range(3):
                    imgui.table_set_column_index(2 + j)
                    ch, x = U.choice(f"##f{m}{j}", g[1 + j], ["g", "o", "p"], 50)
                    if ch:
                        g[1 + j], changed = x, True
            imgui.end_table()
        U.note("Weight = score x fit for the Bracket's cost: g (good) x2, o (ok) x1, p (poor) x0.5. Score 0 = never "
               "picked. Each ground Bracket draws 8 different maps by weight (at least 8 need a score).")
        imgui.columns(1)
        if changed:
            self.write()
        if self.err:
            U.colored(U.BAD, self.err)
        imgui.separator_text("Week preview (Japan time)")
        for i, d in enumerate(self.DAYS):
            if imgui.radio_button(d, self.day == i):
                self.day = i
            imgui.same_line()
        imgui.new_line()
        if self.plan is None and not self.err:
            try:
                self.plan = list(R.week_plan(cfg=self.config()[1]))
            except ValueError as err:
                self.err = str(err)
                self.plan = []
        names = {**{m: v[0] for m, v in R.GROUND.items()}, **R.SPACE_NAMES}
        ws = U.search("##pq", "Search the preview (mode, cost, map)", 300)
        if U.begin_table("##plan", 6, 0):
            U.columns(("Time", 50), ("Mode", 60), ("Bracket", 60), ("Cost", 50), ("Size", 50), "Maps")
            for d, hour, prefix, slot, cost, space, maps, size in self.plan or []:
                if d != self.day + 1:
                    continue
                pool = ("SPACE: " if space else "") + ", ".join(names.get(m, str(m)) for m in maps)
                mode = "Rated" if prefix == "RMPRM" else "Quick"
                if U.matches(ws, mode, cost, size, pool):
                    U.row_cells(f"{hour:02d}:00", mode, slot + 1, cost, size, pool)
            imgui.end_table()

    def check(self, ev):
        if self.err:
            raise ValueError("Rotation: " + self.err)


# ---------------------------------------------------------------- Quick Events

RULE_TEXTS = S.RULE_TEXTS


class QuickTab:
    """Quick Events. Every box edits the selected event itself, so clicking another day never carries values over
    (the Tk suite wrote the previous day's settings onto the newly clicked one)."""
    title = "Quick Events"

    def __init__(self, app):
        from . import rotation as R
        self.app = app
        self.sel = None
        self.R = R
        self.maps = {**{m: v[0] for m, v in R.GROUND.items()}, **R.SPACE_NAMES}

    def events(self):
        return self.app.ev.setdefault("quickEvents", [])

    def label(self, e):
        if e["type"] == "situation":
            return f"Situation Battle {e.get('situation')}" + (f" ({e['size']})" if e.get("size") else "")
        return f"{e['type'].capitalize()} {e.get('size', '')} {e.get('restriction', '')} cost {e.get('cost')}"

    def draw(self):
        evs = self.events()
        dup = {}
        for e in evs:
            dup[(e["day"], e["slot"])] = dup.get((e["day"], e["slot"]), 0) + 1
        ws = U.search("##qq", "Search events (day, kind, map)", 300)
        if U.begin_table("##qev", 4, 250, sortable=True):
            U.columns(("Day", 110), ("Quick slot", 80), "Battle", "Map")
            rows = [(i, e) for i, e in enumerate(evs)
                    if U.matches(ws, e["day"], self.label(e), self.maps.get(e.get("map"), e.get("map")))]
            U.table_sort(rows, [lambda x: S.DAYS.index(x[1]["day"]), lambda x: x[1]["slot"], lambda x: self.label(x[1]),
                                lambda x: str(self.maps.get(x[1].get("map"), ""))])
            for i, e in rows:
                imgui.table_next_row()
                imgui.table_set_column_index(0)
                bad = dup[(e["day"], e["slot"])] > 1
                if bad:
                    imgui.push_style_color(imgui.Col_.text, U.BAD)
                if imgui.selectable(f"{e['day'].capitalize()}##{i}", self.sel == i, imgui.SelectableFlags_.span_all_columns)[0]:
                    self.sel = i
                if bad:
                    imgui.pop_style_color()
                    U.hover("Two events in the same day and slot")
                imgui.table_set_column_index(1)
                imgui.text(str(e["slot"]))
                imgui.table_set_column_index(2)
                imgui.text(self.label(e))
                imgui.table_set_column_index(3)
                imgui.text(str(self.maps.get(e.get("map"), e.get("map"))))
            imgui.end_table()
        if imgui.button("Add"):
            evs.append({"day": "sunday", "slot": 3, "type": "limited", "restriction": "general", "cost": 550,
                        "size": "5v5", "map": 10800})
            self.sel = len(evs) - 1
        imgui.same_line()
        if U.button("Copy", self.sel is not None and self.sel < len(evs)):
            evs.append(copy.deepcopy(evs[self.sel]))
            self.sel = len(evs) - 1
        imgui.same_line()
        if U.button("Remove", self.sel is not None and self.sel < len(evs)):
            evs.pop(self.sel)
            self.sel = None
        if self.sel is not None and self.sel < len(evs):
            self.draw_event(evs[self.sel])
        imgui.spacing()
        U.note("The event replaces that Quick slot all day (every 2-hour block), Japan time. Limited/Special: cost, size "
               "and restriction apply. Situation: the situation id; team size there is optional and untested (blank = the "
               "game's). The kind sets the real rules: Limited = Basic rule, Special = the game's Special rule (4v4, "
               "6 min), Situation = the Situation rule. Rule text shown only changes the lobby description (blank = the "
               "kind's own); the Bizarre MS slot uses $game_rule_04_08m to match its 8-minute Simple Battle.")

    def draw_event(self, e):
        R, N = self.R, self.app.N
        imgui.separator_text("Selected event")
        imgui.push_id(f"qe{self.sel}")
        if U.form("qef", 160):
            U.row("Day")
            ch, v = U.choice("##day", e["day"], [(d.capitalize(), d) for d in S.DAYS], 140)
            if ch:
                e["day"] = v
            U.row("Quick slot")
            ch, v = U.choice("##slot", e["slot"], [1, 2, 3, 4], 80)
            if ch:
                e["slot"] = v
            U.row("Kind")
            ch, v = U.choice("##type", e["type"], ["limited", "special", "situation"], 140)
            if ch and v != e["type"]:
                e["type"] = v
                if v == "situation":
                    for k in ("cost", "restriction"):
                        e.pop(k, None)
                    e.setdefault("situation", N.situation_ids()[0] if N.situation_ids() else 1)
                else:
                    e.pop("situation", None)
                    e.setdefault("cost", 550)
                    e.setdefault("size", "5v5")
                    e.setdefault("restriction", "general")
            U.row("Map")
            mp = e.get("map", 10800)
            ch, v = U.pick("##map", f"{self.maps.get(mp, mp)} [{mp}]", [(f"{n} [{m}]", m) for m, n in sorted(self.maps.items())], 300)
            if ch:
                e["map"] = v
            if e["type"] == "situation":
                U.row("Situation")
                ch, v = U.pick("##sit", N.situation(e.get("situation", 0)), [(N.situation(i), i) for i in N.situation_ids()], 300)
                if ch:
                    e["situation"] = v
                U.row("Team size (optional)")
                ch, v = U.choice("##size", e.get("size"), [("(the game's)", None)] + [(x, x) for x in S.SIZES], 140)
                if ch:
                    if v:
                        e["size"] = v
                    else:
                        e.pop("size", None)
            else:
                U.row("Cost")
                ch, v = U.choice("##cost", e.get("cost"), sorted(R.COST), 100)
                if ch:
                    e["cost"] = v
                U.row("Team size")
                ch, v = U.choice("##size", e.get("size", "5v5"), S.SIZES, 100)
                if ch:
                    e["size"] = v
                U.row("Restriction")
                ch, v = U.choice("##res", e.get("restriction", "general"), ["general", "raid", "support"], 140)
                if ch:
                    e["restriction"] = v
            U.row("Rule text shown")
            rl = e.get("ruleLabel", "")
            ch, v = U.pick("##rule", next((t for t in RULE_TEXTS if t.split()[0] == rl), rl) or "(the kind's own)",
                           [("(the kind's own)", "")] + [(t, t.split()[0]) for t in RULE_TEXTS], 420, free_text=True)
            if ch:
                v = v.split()[0] if v else ""
                if v:
                    e["ruleLabel"] = v
                else:
                    e.pop("ruleLabel", None)
            imgui.end_table()
        imgui.pop_id()

    def tidy(self, ev):
        if "quickEvents" in ev and not ev["quickEvents"]:
            ev.pop("quickEvents")

    def check(self, ev):
        seen = set()
        for e in ev.get("quickEvents", []):
            k = (e["day"], e["slot"])
            if k in seen:
                raise ValueError(f"Quick Events: two events in {e['day'].capitalize()} slot {e['slot']}")
            seen.add(k)
            if e["type"] == "situation" and not e.get("situation"):
                raise ValueError(f"Quick Events: {e['day'].capitalize()} slot {e['slot']} needs a situation")
            if e["type"] != "situation" and not e.get("cost"):
                raise ValueError(f"Quick Events: {e['day'].capitalize()} slot {e['slot']} needs a cost")

    def reset(self):
        self.sel = None


# ---------------------------------------------------------------- Unit Changes

UNIT_STATS = S.UNIT_STATS
KEEP, REMOVE = S.KEEP, S.REMOVE


def is_action(code):
    return code.startswith("at_all_")


def equip_problems(cur, hidden=frozenset()):
    """[(weapon, what is wrong)] against the rules every suit in the game follows (checked on all 693 suits,
    2026-12-08): loadout slot 1 (weapon_equip_param UNIQUE 主兵装) = the first main weapon; the first melee weapon
    is a loadout slot; the other main / melee choices are not slots (else they take a sub weapon slot).
    Order: in the game's suits every usable weapon comes before the actions (at_all_*: tackle, counter ...); only
    hidden helpers (装備セットで表示しない, e.g. focused shots, partner shots) follow them. A usable weapon after
    the actions is listed in the loadout screen but got no button in battle: another weapon took its place (the
    Slave Wraith's Beam Rifle and Visor Unit, 2026-12-08). hidden: codes of hidden weapons."""
    mains = [e[0] for e in cur["main"]]
    melees = [e[0] for e in cur["melee"]]
    slots = [e[0] for e in cur["all"]]
    out = []
    if mains and (not slots or slots[0] != mains[0]):
        out.append((mains[0], "should be loadout slot 1 (the main weapon slot)"))
    if melees and melees[0] not in slots:
        out.append((melees[0], "the default melee needs a loadout slot"))
    for i, w in enumerate(slots):
        if (w in mains[1:] and w != (mains[0] if mains else None)) or (w in melees[1:] and w != (melees[0] if melees else None)):
            out.append((w, f"an alternative choice in loadout slot {i + 1} (shows as a sub weapon)"))
        elif i and mains and w == mains[0]:
            out.append((w, f"the main weapon again in loadout slot {i + 1}"))
    first_act = next((i for i, w in enumerate(slots) if is_action(w)), None)
    if first_act is not None:
        for i, w in enumerate(slots[first_act:], first_act):
            if not is_action(w) and w not in hidden:
                out.append((w, f"after the actions (slot {i + 1}): may get no button in battle, or take another "
                               "weapon's; move it above the at_all_ actions"))
    return out


def tidy_equip(cur, hidden=frozenset()):
    """Make the lists follow equip_problems' rules, keeping everything else in order."""
    mains = [e[0] for e in cur["main"]]
    melees = [e[0] for e in cur["melee"]]
    al = cur["all"]
    if mains:
        keep = next((e for e in al if e[0] == mains[0]), None)
        slot1 = [mains[0], cur["main"][0][1], keep[2] if keep else ""]
        if al and (al[0][0] in mains or al[0][0] not in melees):
            al[0] = slot1  # slot 1 is the main slot: the old default main gives way
        else:
            al.insert(0, slot1)
    alt = set(mains[1:] + melees[1:]) - set(mains[:1] + melees[:1])
    seen_main = False
    out = []
    for e in al:
        if e[0] in alt:
            continue
        if mains and e[0] == mains[0]:
            if seen_main:
                continue
            seen_main = True
        out.append(e)
    if melees and melees[0] not in [e[0] for e in out]:
        out.insert(1 if mains else 0, [melees[0], cur["melee"][0][1], ""])
    acts = [e for e in out if is_action(e[0])]  # usable weapons first, then the actions, then hidden helpers
    out = [e for e in out if not is_action(e[0]) and e[0] not in hidden] + acts +         [e for e in out if not is_action(e[0]) and e[0] in hidden]
    al[:] = out[:16]


class UnitsTab:
    """A suit's game values beside the changes (events.json units)."""
    title = "Unit Changes"

    def __init__(self, app):
        self.app = app
        self.cur = None
        self.equip_target = "main"
        self.equip_sel = {}
        self.sel = set()        # list indices picked with Ctrl / Shift (cur is the one shown on the right)
        self.anchor = None      # Shift-click range start
        self.sort = 0           # SORTS index
        self.add_code = None    # suit waiting in the "Add which levels" popup
        self.add_pick = {}

    def units(self):
        return self.app.ev.setdefault("units", [])

    def prep(self):
        N = self.app.N
        self.unit_opts = [(lab, code_of(lab)) for lab in N.units()]
        self.skill_opts = [(KEEP, None), (REMOVE, 0)] + [(lab, N.skill_index[code_of(lab)]) for lab in N.skill_labels()]
        self.weapon_opts = [(N.weapon(c), c) for c in N.all_weapons]
        self.ulabels = [S.en_col(c) for c in N.unique_header]
        self.llabels = [S.en_col(c) for c in N.lh]
        skill_cols = set(N.skill_cols)
        lskip = {i for i, h in enumerate(N.lh) if h in skill_cols or i < 2}
        self.lcats = C.categorize(N.lh, C.LEVEL_CATEGORIES, skip=lskip)
        self.ucats = C.categorize(N.unique_header, C.UNIT_CATEGORIES, skip=(0,))

    def draw(self):
        if not loading(self, "the suit tables", lambda: (self.app.N, self.prep())):
            return
        N = self.app.N
        units = self.units()
        imgui.begin_child("##left", ImVec2(340, 0))
        ws = U.search("##uq", "Search changed suits", 200)
        imgui.same_line()
        imgui.set_next_item_width(-1)
        ch, v = imgui.combo("##usort", self.sort, [lab for lab, _ in self.SORTS])
        if ch:
            self.sort = v
        # other buttons (new suit, delete, carry) move cur or shrink the list: keep the selection valid and on cur
        self.sel = {i for i in self.sel if i < len(units)}
        if self.cur is not None and (self.cur >= len(units) or self.cur not in self.sel):
            self.sel = {self.cur} if self.cur < len(units) else set()
        order = self.sorted_indices(units)
        order = [i for i in order if U.matches(ws, N.unit(units[i]["code"]))]
        self.draw_unit_list(units, order, -imgui.get_frame_height_with_spacing() * 2.2)
        ch, v = U.pick("##add", "", self.unit_opts, 250)
        imgui.same_line()
        imgui.text("Add suit")
        if ch:
            self.add_code = v
            have = {u.get("level", 1) for u in units if u["code"] == v}
            self.add_pick = {lv: lv not in have for lv in self.normal_levels(v)}
            imgui.open_popup("##addlv")
        self.draw_add_levels()
        picked = sorted(i for i in (self.sel or ({self.cur} if self.cur is not None else set())) if i < len(units))
        if U.button(f"Remove ({len(picked)})" if len(picked) > 1 else "Remove", bool(picked)):
            names = ", ".join(f"{N.unit(units[i]['code']).split(' [')[0]} Lv{units[i].get('level', 1)}" for i in picked[:6])
            more = f" and {len(picked) - 6} more" if len(picked) > 6 else ""
            self.app.dlg.ask(f"Stop changing {names}{more}? Their changes are thrown out.",
                             lambda: self.remove_entries(picked))
        imgui.same_line()
        if U.button("Make a new suit"):
            imgui.open_popup("##newsuit")
        self.draw_new_form()
        imgui.end_child()
        imgui.same_line()
        imgui.begin_child("##right", ImVec2(0, 0))
        if self.cur is None or self.cur >= len(units):
            U.note("Add a suit to change it, or pick one on the left. Suits on this list are also taken off the MS refusal "
                   "list. Changes go out with Save at the bottom.")
        else:
            self.draw_unit(units[self.cur])
        imgui.end_child()

    # list order: mobile armors and bosses (unit_param UNIQUE ユニットタイプ 2 with no MSタイプ, i.e. not General /
    # Raid / Support) always first, then the chosen order. The events list itself keeps the order suits were added.
    SORTS = [("Added: oldest first", "added"), ("Added: newest first", "added-"), ("Name: A-Z", "name"),
             ("Name: Z-A", "name-"), ("Level", "level"), ("Cost: low to high", "cost"), ("Cost: high to low", "cost-")]

    def is_ma(self, code):
        N = self.app.N
        try:
            r = N.unique_table[N.row_of(code)]
            h = N.unique_header
            return r[h.index("ユニットタイプ")] == 2 and r[h.index("MSタイプ")] == 0
        except (ValueError, IndexError):
            return False

    def entry_cost(self, u):
        c = (u.get("level_cells") or {}).get("コスト")
        if c is None:
            row = self.game_row(u["code"], u.get("level", 1))
            c = row[self.app.N.lh.index("コスト")] if row else 0
        return c if isinstance(c, (int, float)) else 0

    def sorted_indices(self, units):
        N = self.app.N
        key = self.SORTS[self.sort][1]
        desc = key.endswith("-")
        key = key.rstrip("-")

        def k(i):
            u = units[i]
            name, lv = N.unit(u["code"]).lower(), u.get("level", 1)
            return {"added": (i,), "name": (name, lv), "level": (lv, name),
                    "cost": (self.entry_cost(u), name, lv)}[key]
        idx = sorted(range(len(units)), key=k, reverse=desc)
        if key == "name" and desc:  # Z-A by name, but each suit's levels still Lv1 upwards
            idx = sorted(idx, key=lambda i: (N.unit(units[i]["code"]).lower(), -units[i].get("level", 1)), reverse=True)
        return sorted(idx, key=lambda i: not self.is_ma(units[i]["code"]))  # stable: pinned group first

    def draw_unit_list(self, units, order, height):
        """The changed-suit list: click = show it, Ctrl+click = add / take out of the selection, Shift+click = the
        range from the last click (as shown, in the current order). Up / Down move one entry."""
        N = self.app.N
        io = imgui.get_io()
        imgui.begin_child("##ulist", ImVec2(0, height), imgui.ChildFlags_.borders)
        if imgui.is_window_focused() and order and self.cur in order:
            j = order.index(self.cur)
            step = (imgui.is_key_pressed(imgui.Key.down_arrow) and j + 1 < len(order)) - \
                   (imgui.is_key_pressed(imgui.Key.up_arrow) and j > 0)
            if step:
                self.cur = self.anchor = order[j + step]
                self.sel = {self.cur}
        ma_shown = False
        for i in order:
            u = units[i]
            ma = self.is_ma(u["code"])
            if not ma and ma_shown:
                imgui.separator()
                ma_shown = False
            ma_shown = ma_shown or ma
            lab = f"{N.unit(u['code'])} Lv{u.get('level', 1)}"
            picked = i in self.sel or (not self.sel and i == self.cur)
            if imgui.selectable(f"{lab}##ue{i}", picked)[0]:
                if io.key_ctrl:
                    self.sel = set(self.sel or ({self.cur} if self.cur is not None else set()))
                    self.sel ^= {i}
                    self.anchor = i
                    self.cur = i if i in self.sel else (max(self.sel) if self.sel else None)
                elif io.key_shift and self.anchor in order:
                    a, b = sorted((order.index(self.anchor), order.index(i)))
                    self.sel = set(order[a:b + 1])
                    self.cur = i
                else:
                    self.sel, self.cur, self.anchor = {i}, i, i
        imgui.end_child()

    def remove_entries(self, picked):
        units = self.units()
        for i in sorted(picked, reverse=True):
            if i < len(units):
                units.pop(i)
        self.sel, self.cur, self.anchor = set(), None, None

    def draw_add_levels(self):
        """Popup after picking a suit to add: tick the levels to put on the list (levels already there are shown
        ticked and greyed)."""
        N = self.app.N
        if not imgui.begin_popup("##addlv"):
            return
        code = self.add_code
        units = self.units()
        have = {u.get("level", 1) for u in units if u["code"] == code}
        imgui.text(f"Add {N.unit(code)}: which levels?")
        for lv in sorted(self.add_pick):
            if lv in have:
                imgui.begin_disabled()
                imgui.checkbox(f"Lv{lv} (already on the list)##al{lv}", True)
                imgui.end_disabled()
                continue
            ch, v = imgui.checkbox(f"Lv{lv}##al{lv}", self.add_pick[lv])
            if ch:
                self.add_pick[lv] = v
        new = [lv for lv, on in self.add_pick.items() if on and lv not in have]
        if imgui.small_button("All"):
            self.add_pick = {lv: True for lv in self.add_pick}
        imgui.same_line()
        if imgui.small_button("None"):
            self.add_pick = {lv: False for lv in self.add_pick}
        if U.button(f"Add {len(new)} level{'s' if len(new) != 1 else ''}", bool(new)):
            for lv in sorted(new):
                units.append({"code": code, "level": lv})
            self.cur = next(i for i, u in enumerate(units) if u["code"] == code and u.get("level", 1) == min(new))
            self.sel, self.anchor = {self.cur}, self.cur
            imgui.close_current_popup()
        imgui.same_line()
        if imgui.button("Cancel"):
            imgui.close_current_popup()
        imgui.end_popup()

    def new_units(self):
        return self.app.ev.setdefault("newUnits", [])

    def normal_levels(self, code):
        """The suit's ordinary levels (Lv1-49; 50+ are Situation / special rows)."""
        return [lv for lv in sorted(self.app.N.P.levels.get(code, [1])) if lv < 50] or [1]

    def add_levels(self, code):
        """Put every ordinary level of the suit on the list (those not there yet); returns the list index of the
        lowest one, so the page opens on Lv1."""
        units = self.units()
        have = {(u["code"], u.get("level", 1)) for u in units}
        for lv in self.normal_levels(code):
            if (code, lv) not in have:
                units.append({"code": code, "level": lv})
        return min(i for i, u in enumerate(units) if u["code"] == code)

    def fill_levels(self, code, only_new=False):
        """Lv2+ entries of a suit from its Lv1 entry: every value changed on Lv1 goes to each higher level, moved by the
        donor's own step between Lv1 and that level (HP, cost, corrections ... keep the game's progression). Skills:
        a slot changed on Lv1 carries over exactly as on Lv1; every other slot keeps the game's own value for that
        level. (Until 12-17 every skill was also raised one skill level per suit level, which gave e.g. Dom Heavy
        Arms Lv2 Resist Move Lv2: dropped at the owner's request.) only_new: leave levels that already have
        changes alone."""
        N = self.app.N
        units = self.units()
        base = next((u for u in units if u["code"] == code and u.get("level", 1) == 1), None)
        if base is None:
            return 0
        lc1 = base.get("level_cells", {})
        row1 = self.game_row(code, 1)
        skill_cols = set(N.skill_cols)
        done = 0
        for u in units:
            lv = u.get("level", 1)
            if u["code"] != code or lv <= 1 or lv >= 50 or (only_new and u.get("level_cells")):
                continue
            rowl = self.game_row(code, lv)
            if not rowl or not row1:
                continue
            lc = {}
            for col in N.skill_cols:  # Lv1's skill changes only, never raised
                i = N.lh.index(col)
                if col in lc1 and lc1[col] != rowl[i]:
                    lc[col] = lc1[col]
            for col, v in lc1.items():
                if col in skill_cols or col not in N.lh:
                    continue
                i = N.lh.index(col)
                g1, gl = row1[i], rowl[i]
                if isinstance(v, (int, float)) and isinstance(g1, (int, float)) and isinstance(gl, (int, float)):
                    nv = v + (gl - g1)
                    nv = int(round(nv)) if isinstance(v, int) and isinstance(gl, int) else nv
                else:
                    nv = v
                if nv != gl:
                    lc[col] = nv
            u["level_cells"] = lc
            if base.get("skills_all_levels"):
                u.pop("skills_all_levels", None)
            done += 1
        return done

    def skill_up(self, sid, steps):
        """Skill row id `steps` skill levels higher (code <family>_<NN>), as far as the game has levels for it."""
        N = self.app.N
        if not sid or steps <= 0 or not (0 <= sid < len(N.skill_rows)) or not isinstance(N.skill_rows[sid], str):
            return sid
        fam, _, lv = N.skill_rows[sid].rpartition("_")
        if not lv.isdigit():
            return sid
        best = sid
        for k in range(1, steps + 1):
            nxt = N.skill_index.get(f"{fam}_{int(lv) + k:0{len(lv)}d}")
            if nxt is None:
                break
            best = nxt
        return best

    def draw_new_form(self):
        """Popup: a new suit = a full copy of a game suit (stats, look, weapons, melee) under a new code."""
        N = self.app.N
        if not imgui.begin_popup("##newsuit"):
            return
        imgui.separator_text("Make a new suit")
        ch, v = U.pick("##nsfrom", N.unit(self._ns_from) if getattr(self, "_ns_from", None) else "", self.unit_opts, 360)
        if ch:
            self._ns_from = v
        U.hover("The suit to start from. The new one wears its model and motions until it has its own.")
        taken = set(N.unit_rows)
        if not getattr(self, "_ns_code", ""):
            self._ns_code = next(f"pm{i}_00" for i in range(10) if f"pm{i}_00" not in taken)
        ch, v = U.text_input("Code##nscode", self._ns_code, 120, "3 letters/digits, _, 2 digits")
        if ch:
            self._ns_code = v.strip().lower()
        ok = bool(E.NEW_UNIT_CODE.fullmatch(self._ns_code)) and self._ns_code not in taken
        if not ok:
            U.warn("needs a free code like sdg_00")
        if U.button("Create", ok and bool(getattr(self, "_ns_from", None))):
            src = self._ns_from
            self.new_units().append({"code": self._ns_code, "from": src, "levels": max(self.normal_levels(src)),
                                     "name": N.unit(src).split(" [")[0] + " (new)"})
            self.app.register_new_units()
            self.cur = self.add_levels(self._ns_code)
            self._ns_code = ""
            imgui.close_current_popup()
        U.note("It gets every level its base has (each on the list to balance). Its row number (for gifts) is on its page.")
        imgui.end_popup()

    def draw_new_unit(self, code):
        """The New suit section of a suit made with Make a new suit: names, base, row number, delete."""
        N = self.app.N
        nu = next((x for x in self.new_units() if x["code"] == code), None)
        if nu is None:
            return
        imgui.separator_text("New suit")
        row = N.unit_rows.index(code) if code in N.unit_rows else "?"
        U.note(f"Made from {N.unit(nu['from'])}: its model, motions, weapons and melee until you change them. Row number "
               f"{row} (Gifts: MS, no {row}). Save delivers its name, description and icons (every language) through "
               "the launcher.")
        for key, label, hint in (("name", "Name", "hangar, lists, kill feed"), ("brief", "Description", "the info text")):
            ch, v = U.text_input(f"{label}##ns{key}", nu.get(key, ""), 520, hint)
            if ch:
                if v:
                    nu[key] = v
                else:
                    nu.pop(key, None)
                if key == "name":
                    self.app.register_new_units()
        donor = self.normal_levels(nu["from"])
        ch, v = U.choice("Levels##nslv", int(nu.get("levels", 1)), list(range(1, max(donor) + 1)), 80)
        if ch:
            nu["levels"] = v
            for x in self.new_units():  # a transformed form keeps the same levels
                if x.get("form_of") == code:
                    x["levels"] = v
            self.app.register_new_units()
            for c in [code] + [x["code"] for x in self.new_units() if x.get("form_of") == code]:
                self.add_levels(c)
                self.fill_levels(c, only_new=True)
        U.hover("How many levels it has (its base has Lv1-%d). New levels start as Lv1's changes on the base's own level "
                "steps; skills as on Lv1." % max(donor))
        imgui.same_line()
        if U.button("Rebuild Lv2+ from Lv1"):
            self.app.dlg.ask("Replace every change on this suit's Lv2+ with Lv1's (base level steps, skills as on Lv1)?",
                             lambda: [self.fill_levels(c) for c in
                                      [code] + [x["code"] for x in self.new_units() if x.get("form_of") == code]])
        news = self.new_units()
        form = next((x for x in news if x.get("form_of") == code), None)
        if nu.get("form_of"):
            imgui.text(f"Transformed form of {N.unit(nu['form_of'])}")
        elif form:
            imgui.text(f"Transforms into {N.unit(form['code'])}")
        elif U.button("Make its transformed form"):
            taken = set(N.unit_rows)
            fc = code[:-2] + next(f"{i:02d}" for i in range(int(code[-2:]) + 1, 100) if code[:-2] + f"{i:02d}" not in taken)
            news.append({"code": fc, "from": nu["from"], "levels": nu.get("levels", 1), "form_of": code,
                         "name": (nu.get("name") or N.unit(code).split(" [")[0]) + " (Transformed)"})
            self.app.register_new_units()
            self.add_levels(fc)
            self.give_transform(code)
            self.give_transform(fc)
        U.hover("A second suit row the transform button switches to (like Baund Doc, the SFS of the GM Ground Type-C "
                "[CB] or a tank form): its own speeds, skills and weapons; same model and motions.")
        look = nu.setdefault("look", {})
        tanks = [("0: normal", 0), ("1: Guntank-style legs", 1), ("2: tank drive (forward/back, crouch drifts)", 2),
                 ("3: vehicle (Type 61)", 3)]
        cur = look.get("戦車タイプ", 0)
        ch, v = U.choice("Movement##nstank", cur, tanks, 300)
        if ch:
            if v:
                look["戦車タイプ"] = v
                if v == 2:  # the transformed tank forms' box
                    look.setdefault("幅", 3.0)
                    look.setdefault("奥行き", 13.5)
            else:
                for k in ("戦車タイプ", "幅", "奥行き"):
                    look.pop(k, None)
        U.hover("unit_view_param 戦車タイプ. Transformed tank forms (Loto, GF-Tank, Hildolfr) are 2 with a 3 x 13.5 box "
                "and boost speed 0.")
        if not look:
            nu.pop("look")
        if U.button("Delete this new suit"):
            def gone():
                drop = {code} | {x["code"] for x in self.new_units() if x.get("form_of") == code}
                self.app.ev["newUnits"] = [x for x in self.new_units() if x["code"] not in drop]
                self.app.ev["units"] = [u for u in self.units() if u["code"] not in drop]
                self.cur = None
                self.app.register_new_units()
            self.app.dlg.ask(f"Delete the new suit {N.unit(code)} and its changes?", gone)
        imgui.separator()

    def give_transform(self, code):
        """Put the Transform skill (msskill_39_01, what the tank forms have on both rows) in the suit's first free
        skill slot at level 1, unless it already has a transform skill."""
        N = self.app.N
        tid = N.skill_index.get("msskill_39_01")
        u = next((x for x in self.units() if x["code"] == code and x.get("level", 1) == 1), None)
        if u is None:
            u = {"code": code, "level": 1}
            self.units().append(u)
        lc = u.setdefault("level_cells", {})
        row = self.game_row(code, 1) or []
        slots = [str(i) for i in range(16)]
        have = [lc.get(c, row[N.lh.index(c)] if c in N.lh and row else 0) for c in slots]
        names = [N.skill_rows[h] if isinstance(h, int) and 0 < h < len(N.skill_rows) else "" for h in have]
        if tid is None or any(str(n).startswith(("msskill_39_", "msskill_m7_", "msskill_b2_", "msskill_k5_")) for n in names):
            return
        free = next((c for c, h in zip(slots, have) if not h), None)
        if free is not None:
            lc[free] = tid

    def game_row(self, code, level):
        N = self.app.N
        try:
            return N.level_rows.get((N.row_of(code), level))
        except ValueError:
            return None

    def draw_unit(self, u):
        N = self.app.N
        code, level = u["code"], u.get("level", 1)
        imgui.push_id(f"unit{self.cur}")
        imgui.text(N.unit(code))
        imgui.same_line()
        ch, v = U.choice("Level row", level, sorted(N.P.levels.get(code, [level])), 80)
        if ch:
            u["level"] = v
            level = v
        row = self.game_row(code, level)
        if not row:
            imgui.same_line()
            U.warn("(the game has no such level row)")
        if level == 1 and len(self.normal_levels(code)) > 1:
            imgui.same_line()
            if U.button("Carry Lv1 changes to every level"):
                def go(code=code):
                    self.add_levels(code)
                    n = self.fill_levels(code)
                    self.app.status = f"Lv2+ of {N.unit(code)} rebuilt from Lv1 ({n} levels)"
                self.app.dlg.ask("Replace every change on this suit's other levels with Lv1's (the game's own steps "
                                 "between levels kept; skills changed on Lv1 carry over as they are)?", go)
            U.hover("For balancing a whole suit at once: Lv2+ get Lv1's values plus the game's step from Lv1 to that "
                    "level. Skills you changed on Lv1 carry over unchanged; the other skills stay as the game has them.")
        self.draw_new_unit(code)
        lc = u.setdefault("level_cells", {})
        if imgui.begin_tab_bar("##utabs"):
            if imgui.begin_tab_item("Stats")[0]:
                self.draw_stats(u, row, lc)
                imgui.end_tab_item()
            if imgui.begin_tab_item("Skills")[0]:
                self.all_levels_box(u)
                self.draw_skills(row, lc)
                imgui.end_tab_item()
            if imgui.begin_tab_item("Weapons")[0]:
                self.draw_weapons(u)
                imgui.end_tab_item()
            if imgui.begin_tab_item("Weapon lists")[0]:
                self.draw_equip(u)
                imgui.end_tab_item()
            if imgui.begin_tab_item("All level values")[0]:
                if row:
                    cell_editor(f"lv{self.cur}", N.lh, self.llabels, row, lc, self.lcats)
                imgui.end_tab_item()
            if imgui.begin_tab_item("All suit values (movement, boost, ...)")[0]:
                uc = u.setdefault("unique_cells", {})
                try:
                    urow = N.unique_table[N.row_of(code)]
                    cell_editor(f"uq{self.cur}", N.unique_header, self.ulabels, urow, uc, self.ucats)
                except ValueError:
                    U.warn("Unknown suit code.")
                imgui.end_tab_item()
            if imgui.begin_tab_item("Melee motions")[0]:
                self.draw_melee(code)
                imgui.end_tab_item()
            if imgui.begin_tab_item("Body motions")[0]:
                self.draw_motions(u)
                imgui.end_tab_item()
            imgui.end_tab_bar()
        imgui.pop_id()

    # ---- body motions (events.json animCopies, animbank.py)
    def bank_info(self, unit):
        """(bank, {category letter: clip count}) of a suit's animation bank, read once from game.cpk."""
        from . import animbank as A
        from . import gamecpk
        cache = self.__dict__.setdefault("_banks", {})
        if unit not in cache:
            try:
                bank = A.bank_of(unit, self.app.data, self.app.ev.get("newUnits"))
                cache[unit] = (bank, A.categories(A.fpk_read(gamecpk.read(A.bank_path(bank)))))
            except (ValueError, KeyError, OSError) as err:
                cache[unit] = (None, str(err))
        return cache[unit]

    def weapon_category(self, code):
        D = self.app.data
        if not hasattr(self, "_wcat"):
            h = D.header("weapon_param.bin", "UNIQUE")
            i = h.index("アニメカテゴリ")
            self._wcat = {r[0]: r[i] for r in D.rows("weapon_param.bin", "UNIQUE")}
            for w in self.app.ev.get("newWeapons", []):
                self._wcat.setdefault(w["code"], self._wcat.get(w["from"]))
        tuned = self.app.ev.get("weaponTuning", {}).get(code, {}).get("unique", {}).get("アニメカテゴリ")
        return tuned if tuned is not None else self._wcat.get(code)

    def draw_motions(self, u):
        from . import animbank as A
        N = self.app.N
        code = u["code"]
        bank, cats = self.bank_info(code)
        if bank is None:
            U.warn(f"No animation bank: {cats}")
            return
        L = A.CATEGORY_LETTERS
        copies = [c for c in self.app.ev.get("animCopies", []) if c["to"] == code]
        added = {p[0] for c in copies for p in c["clips"] if p}
        imgui.text(f"Animation bank {bank}: " + ", ".join(f"{k} ({L.index(k)}) {v}" for k, v in cats.items()))
        U.note("A weapon plays the clips of its animation category (Weapon Tuning > Whole weapon > Kind & animation): "
               "category 10 = the k clips. A category the bank lacks = no motion.")
        # which of the suit's weapons have no motions here
        eq = dict(N.equip.get(N.row_of(code), {}))
        for k, ents in u.get("equip", {}).items():
            eq[k] = [e[0] for e in ents]
        bad = []
        for w in sorted(set(eq.get("all", []) + eq.get("main", []) + eq.get("melee", []))):
            cat = self.weapon_category(w)
            if isinstance(cat, int) and 0 <= cat < len(L) and L[cat] not in cats and L[cat] not in added:
                bad.append(f"{N.weapon(w).split(' [')[0]} (category {cat} = {L[cat]})")
        if bad:
            U.warn("No motions on this suit for: " + "; ".join(bad))
        imgui.separator_text("Copy motions from another suit")
        st = self.__dict__.setdefault("_mot", {"from": None, "clips": "", "replace": False})
        ch, v = U.pick("##motfrom", N.unit(st["from"]) if st["from"] else "", self.unit_opts, 340)
        if ch:
            st["from"] = v
        imgui.same_line()
        imgui.text("from this suit")
        if st["from"]:
            sbank, scats = self.bank_info(st["from"])
            if sbank:
                missing = [k for k in scats if k not in cats]
                imgui.text_disabled(f"{sbank}: " + ", ".join(f"{k} ({L.index(k)}) {n}" for k, n in scats.items()))
                if missing:
                    imgui.text_colored(U.WARN, "This suit lacks: " + ", ".join(f"{k} ({L.index(k)})" for k in missing))
        ch, v = U.text_input("##motclips", st["clips"], 340, "clips: k  or  k,q  or  x0_atck_ba (name starts)")
        if ch:
            st["clips"] = v
        imgui.same_line()
        ch, v = imgui.checkbox("Replace clips this suit already has", st["replace"])
        if ch:
            st["replace"] = v
        clips = [p.strip() for p in st["clips"].split(",") if p.strip()]
        if U.button("Add", bool(st["from"]) and bool(clips) and st["from"] != code):
            self.app.ev.setdefault("animCopies", []).append(
                {"from": st["from"], "to": code, "clips": clips, "replace": st["replace"]})
            st["clips"] = ""
        U.note("A letter copies that whole category (both the 0 and 1 sets); a longer start copies matching clips, e.g. "
               "x0_atck_ba = one melee swing (x = melee, atck = attack, ba = back / down swing). Bones are matched by "
               "name; the suit keeps its own proportions. Save builds the bank (about 6 MB) and delivers it through "
               "the launcher. Not yet tried in game.")
        if copies:
            imgui.separator_text("Copies into this suit (applied in this order at Save)")
            for i, c in enumerate(copies):
                imgui.bullet_text(f"{N.unit(c['from']).split(' [')[0]}: {', '.join(c['clips'])}"
                                  + (" (replacing)" if c.get("replace") else ""))
                imgui.same_line()
                if imgui.small_button(f"Remove##mot{i}"):
                    self.app.ev["animCopies"].remove(c)
                    if not self.app.ev["animCopies"]:
                        self.app.ev.pop("animCopies")
                    break

    def draw_stats(self, u, row, lc):
        N = self.app.N
        # sized to its rows: a table that fills the panel hides Turning and Terrain below it
        rows_h = (len(UNIT_STATS) + 1) * imgui.get_frame_height_with_spacing() + 8
        if U.begin_table("##stats", 3, rows_h, flags=imgui.TableFlags_.sizing_fixed_fit):
            U.columns(("Field", 220), ("In game", 110), ("New", 130))
            for k in UNIT_STATS:
                imgui.table_next_row()
                imgui.table_set_column_index(0)
                imgui.align_text_to_frame_padding()
                imgui.text_colored(U.EDITED, S.LEVEL_NAMES[k]) if k in lc else imgui.text(S.LEVEL_NAMES[k])
                imgui.table_set_column_index(1)
                g = row[N.lh.index(k)] if row else ""
                imgui.text(U.fmt(g - 100 if k in S.STRENGTH and g != "" else g))
                imgui.table_set_column_index(2)
                U.opt_num(lc, k, f"##{k}", float if k in ("スラスター最大値", "走り速度") else int, None, None, 120,
                          strength_ui(k), strength_store(k))
            imgui.end_table()
        U.note("Ranged/Melee strength are the numbers the game shows. Shop flags: 1 = sold for DP. Blank = no change.")
        self.draw_turning(u)
        self.draw_terrain(u, row, lc)

    # 2026-12-16 (community balance passes: "turn speed 1.0" said nothing): unit_param UNIQUE 通常旋回速度 etc. are
    # degrees per frame; the game's MS stat shows value x 60 (1.0 -> 60, 1.1 -> 66) = degrees per second at 60 fps
    # (terrain compatibility's "turning +6" = +0.1 here).
    TURNING = (("通常旋回速度", "Turn speed"), ("しゃがみ旋回速度", "Crouching"), ("伏せ旋回速度", "Prone"),
               ("狙撃旋回速度", "Sniping (scoped)"))

    def draw_turning(self, u):
        N = self.app.N
        try:
            urow = N.unique_table[N.row_of(u["code"])]
        except ValueError:
            return
        uc = u.get("unique_cells", {})  # created only when a value is typed (looking changes nothing)
        imgui.separator_text("Turning")
        if U.begin_table("##turn", 5, (len(self.TURNING) + 1) * imgui.get_frame_height_with_spacing() + 8,
                         flags=imgui.TableFlags_.sizing_fixed_fit):
            U.columns(("Turning", 150), ("In game", 110), ("180 deg turn", 110), ("New (in-game stat)", 140), ("Raw value", 90))
            for col, label in self.TURNING:
                if col not in N.unique_header:
                    continue
                g = urow[N.unique_header.index(col)]
                cur = uc.get(col, g)
                imgui.table_next_row()
                imgui.table_set_column_index(0)
                imgui.align_text_to_frame_padding()
                imgui.text_colored(U.EDITED, label) if col in uc else imgui.text(label)
                imgui.table_set_column_index(1)
                imgui.text(f"{g * 60:.0f} deg/s")
                U.hover(f"The game's MS stat: raw {U.fmt(g)} x 60. Raw = degrees per frame.")
                imgui.table_set_column_index(2)
                imgui.text(f"{180 / (cur * 60):.2f} s" if cur else "-")
                U.hover("Time to turn around on the spot at the value in use (new if set), ignoring the stop-turn "
                        "animation.")
                imgui.table_set_column_index(3)
                ch, nv = U.num_input(f"##t{col}", round(uc[col] * 60, 3) if col in uc else None, float, 0, 600,
                                     blank=True, width=120)
                if ch:
                    if nv is None or abs(nv / 60 - g) < 1e-6:
                        uc.pop(col, None)
                    else:
                        uc = u.setdefault("unique_cells", uc)
                        uc[col] = round(nv / 60, 6)
                U.hover("Type the number the game shows (deg/s); it is stored as that / 60. Blank = the game's.")
                imgui.table_set_column_index(4)
                imgui.text_disabled(U.fmt(cur))
            imgui.end_table()
        U.note("Turning = degrees per second (the stat the game shows = raw value x 60). Crouching / prone / sniping "
               "apply in those stances.")

    # Terrain compatibility = hidden skills (2026-12-08, from which suits carry what): 13 ground compatibility (flag 75,
    # turning +6; GM Sniper, Ez8, Pixy, G-Qux), 12 space compatibility (flag 74, turning +6, landing cancel; Rick Dom,
    # G-Qux), 14 + 15 underwater (flag 76; the 32 water suits, in place of the usual 10 + 11). 9 = the space baseline
    # every space-capable suit has, 10 (empty) / 11 = ground / underwater baselines. Where they can sortie at all is
    # unit_param UNIQUE 地上適正 / 宇宙適正.
    HIDDEN = [str(i) for i in range(24, 32)]
    GROUND, SPACE, WATER = 13, 12, ((10, 14), (11, 15))

    def hidden_skills(self, row, lc):
        N = self.app.N
        return [lc[c] if c in lc else (row[N.lh.index(c)] if row else 0) for c in self.HIDDEN]

    def set_hidden(self, row, lc, ids):
        N = self.app.N
        for c, v in zip(self.HIDDEN, ids):
            game = row[N.lh.index(c)] if row else 0
            if v == game:
                lc.pop(c, None)
            else:
                lc[c] = v

    def all_levels_box(self, u):
        ch, v = imgui.checkbox("Skill changes go on every level of this suit", bool(u.get("skills_all_levels")))
        if ch:
            if v:
                u["skills_all_levels"] = True
            else:
                u.pop("skills_all_levels", None)
        U.hover("The skill slots you change here (including terrain compatibility) are written to all of the suit's level "
                "rows, not only the level picked above. Other values (HP, cost ...) stay per level.")

    def draw_compat(self, row, lc):
        imgui.separator_text("Terrain compatibility (bonuses there)")
        ids = self.hidden_skills(row, lc)
        new = list(ids)

        def put(x, instead=None):
            """x into the slot of `instead` if the suit has it, else into the first free hidden slot."""
            if x in new:
                return
            at = new.index(instead) if instead in new else next((i for i, v in enumerate(new) if v == 0), None)
            if at is None:
                self.app.dlg.error("All 8 hidden skill slots are full.")
            else:
                new[at] = x

        def swap(old, x):
            new[:] = [x if v == old else v for v in new]

        ch, on = imgui.checkbox("Ground compatibility", self.GROUND in ids)
        if ch:
            put(self.GROUND) if on else swap(self.GROUND, 0)
        imgui.same_line(0, 24)
        ch, on = imgui.checkbox("Space compatibility", self.SPACE in ids)
        if ch:
            put(self.SPACE) if on else swap(self.SPACE, 0)
        imgui.same_line(0, 24)
        ch, on = imgui.checkbox("Underwater compatibility", all(w in ids for _, w in self.WATER))
        if ch:
            for base, w in self.WATER:
                put(w, base) if on else swap(w, base)
        if new != ids:
            self.set_hidden(row, lc, new)
        U.note("Hidden skills 13 (ground), 12 (space), 14 + 15 (underwater, replacing the usual 10 + 11), as the game's "
               "own suits carry them (G-Qux: ground and space). Tick \"every level\" below, or they apply to this level "
               "row only. Bonus sizes are on Skill Tuning. Untested in game.")

    def draw_terrain(self, u, row, lc):
        N = self.app.N
        self.draw_compat(row, lc)
        self.all_levels_box(u)
        imgui.separator_text("Where it can sortie at all")
        uc = u.setdefault("unique_cells", {})
        try:
            urow = N.unique_table[N.row_of(u["code"])]
        except ValueError:
            return
        for col, label in (("地上適正", "Ground"), ("宇宙適正", "Space")):
            game = urow[N.unique_header.index(col)]
            now = uc.get(col, game)
            ch, on = imgui.checkbox(label, bool(now))
            if ch:
                if int(on) == game:
                    uc.pop(col, None)
                else:
                    uc[col] = int(on)
            imgui.same_line(0, 24)
        imgui.new_line()
        U.note("Whether the suit is allowed on ground / space maps at all (the whole suit, every level). A space-capable "
               "suit also needs the space baseline, hidden skill 9, which every such suit in the game has.")

    def draw_skills(self, row, lc):
        N = self.app.N
        U.note("17-24: Hangar Enhancement upgrades; 25+: hidden base handling; (unnamed) = skills the game never shows, e.g. "
               "boss mechanics. Type a skill row number in the filter and press Enter to use a skill by its number.")
        if U.begin_table("##skills", 3, 0):
            U.columns(("Slot", 110), "In game", "New")
            for col in N.skill_cols:
                n = int(col)
                imgui.table_next_row()
                imgui.table_set_column_index(0)
                imgui.align_text_to_frame_padding()
                kind = " (Enhancement)" if 16 <= n <= 23 else " (hidden)" if n >= 24 else ""
                imgui.text_colored(U.EDITED, f"{n + 1}{kind}") if col in lc else imgui.text(f"{n + 1}{kind}")
                imgui.table_set_column_index(1)
                g = row[N.lh.index(col)] if row else 0
                imgui.text_wrapped(N.skill_by_id(g) or "-")
                imgui.table_set_column_index(2)
                cur = KEEP if col not in lc else REMOVE if lc[col] == 0 else N.skill_by_id(lc[col])
                ch, v = U.pick(f"##sk{col}", cur, self.skill_opts, -1, free_text=True)
                if ch:
                    if v is None:
                        lc.pop(col, None)
                    elif isinstance(v, str):
                        m = re.match(r"\s*(\d+)\s*$", v)
                        if m and 0 <= int(m.group(1)) < len(N.skill_rows):
                            lc[col] = int(m.group(1))
                        else:
                            self.app.dlg.error(f"Unknown skill {v!r}")
                    else:
                        lc[col] = v
            imgui.end_table()

    def draw_weapons(self, u):
        N = self.app.N
        code = u["code"]
        eq = dict(N.equip.get(N.row_of(code), {}))
        for k, ents in u.get("equip", {}).items():
            eq[k] = [e[0] for e in ents]
        hidden = set(u.get("hide_weapons", []))
        main, melee = eq.get("main", []), eq.get("melee", [])
        other = [w for w in eq.get("all", []) if w not in main and w not in melee]
        U.note("Tick a weapon to hide it from the suit. Power / magazine are at the weapon's first level.")
        for title, ws in (("Main weapons", main), ("Melee weapons", melee), ("Other equipment (sub weapons, shields, ...)", other)):
            imgui.separator_text(title)
            if not ws:
                imgui.text_disabled("-")
            for w in ws:
                lv = N.weapon_lv.get(w, {})
                first = lv[min(lv)] if lv else ("", "")
                ch, v = imgui.checkbox(f"{N.weapon(w)}##h{w}", w in hidden)
                if ch:
                    hidden ^= {w}
                    if hidden:
                        u["hide_weapons"] = sorted(hidden)
                    else:
                        u.pop("hide_weapons", None)
                imgui.same_line()
                imgui.text_disabled(f"{first[0]} / {first[1]}")
                imgui.same_line()
                if imgui.small_button(f"tune##t{w}"):
                    self.app.open_weapon(w)
        imgui.separator()
        imgui.text("Melee weapon power x")
        imgui.same_line()
        U.opt_num(u, "melee_power", "##mp", float, 0, 10)
        ch, v = imgui.checkbox("Keep the Battle Simulator boss as it was (PvE moves to a copy of the old Lv1)",
                               bool(u.get("pve_moves")))
        if ch:
            if v:
                u.setdefault("pve_moves", {"1": 3})
            else:
                u.pop("pve_moves", None)

    def hidden_weapons(self):
        """Codes of weapons the loadout screen never shows (weapon_param 装備セットで表示しない), incl. new ones."""
        if not hasattr(self, "_hidden_w"):
            D = self.app.data
            h = D.header("weapon_param.bin", "UNIQUE")
            c = h.index("装備セットで表示しない")
            hid = {r[0] for r in D.rows("weapon_param.bin", "UNIQUE") if r[c]}
            for w in self.app.ev.get("newWeapons", []):
                if w.get("from") in hid:
                    hid.add(w["code"])
            self._hidden_w = frozenset(hid)
        return self._hidden_w

    def draw_equip(self, u):
        N = self.app.N
        game = N.equip_raw.get(N.row_of(u["code"]), {})
        cur = {k: [list(e) for e in u.get("equip", {}).get(k, game.get(k, []))] for k in ("main", "melee", "all")}
        before = copy.deepcopy(cur)
        limits = {"main": 16, "melee": 4, "all": 16}
        U.note("Main weapons = the choices for the main weapon slot (the first is the default). Melee weapons = the "
               "melee choices (the first is the default). Loadout slots = the suit's slots in order: slot 1 is the main "
               "weapon slot (always the first main weapon), then the default melee, sub weapons, shields, actions. Other "
               "main / melee choices are never slots (as in every suit in the game): the suite keeps these rules when "
               "you edit. Unlock = the suit level that unlocks it (0 = from the start). Link = a weapon that comes with "
               "it. This is how you put any weapon on any suit. ORDER MATTERS: keep usable weapons above the actions "
               "(at_all_*), as every suit in the game does; one below them can be missing from the battle HUD or "
               "have its button taken by another weapon even though the loadout screen lists it.")
        imgui.columns(3, "##eqcols", True)
        for key, title in (("main", "Main weapons"), ("melee", "Melee weapons"), ("all", "Loadout slots")):
            # the title picks the list too: an empty list (a new suit's) has no entry to click
            if imgui.radio_button(f"{title} ({len(cur[key])}/{limits[key]})##eqt{key}", self.equip_target == key):
                self.equip_target = key
            imgui.begin_child(f"##eq{key}", ImVec2(0, 300), imgui.ChildFlags_.borders)
            for i, e in enumerate(cur[key]):
                lab = f"{N.weapon(e[0])}  (unlock {e[1]})" + (f"  + {N.weapon(e[2])}" if key == "all" and e[2] else "")
                if imgui.selectable(f"{lab}##{key}{i}", self.equip_target == key and self.equip_sel.get(key) == i)[0]:
                    self.equip_target, self.equip_sel[key] = key, i
            imgui.end_child()
            imgui.next_column()
        imgui.columns(1)
        k = self.equip_target
        i = self.equip_sel.get(k)
        i = i if i is not None and i < len(cur[k]) else None
        imgui.text(f"List: {k}")
        imgui.same_line()
        ch, w = U.pick("##addw", "", self.weapon_opts, 420)
        imgui.same_line()
        imgui.text("Add to the list")
        if ch:
            if len(cur[k]) >= limits[k]:
                self.app.dlg.error(f"{k}: at most {limits[k]} weapons")
            else:
                cur[k].append([w, 0] + ([""] if k == "all" else []))
        if U.button("Remove selected", i is not None):
            cur[k].pop(i)
        imgui.same_line()
        if U.button("Up", i is not None and i > 0):
            cur[k][i - 1], cur[k][i] = cur[k][i], cur[k][i - 1]
            self.equip_sel[k] = i - 1
        imgui.same_line()
        if U.button("Down", i is not None and i + 1 < len(cur[k])):
            cur[k][i + 1], cur[k][i] = cur[k][i], cur[k][i + 1]
            self.equip_sel[k] = i + 1
        if i is not None and i < len(cur[k]):
            imgui.same_line()
            ch, v = U.num_input("Unlock level##ul", cur[k][i][1], int, 0, 255, width=60)
            if ch:
                cur[k][i][1] = v
            if k == "all":
                imgui.same_line()
                ln = cur[k][i][2]
                ch, v = U.pick("Link##ln", N.weapon(ln) if ln else "(none)", [("(none)", "")] + self.weapon_opts, 300)
                if ch:
                    cur[k][i][2] = v
        imgui.same_line()
        if imgui.button("Back to the game's lists"):
            cur = {kk: [list(e) for e in game.get(kk, [])] for kk in cur}
        hidden = self.hidden_weapons()
        if cur != before:
            tidy_equip(cur, hidden)
        problems = equip_problems(cur, hidden)
        if problems:
            U.warn("; ".join(N.weapon(w).split(" [")[0] + ": " + p for w, p in problems))
            if U.button("Fix the loadout slots"):
                tidy_equip(cur, hidden)
        if cur != before:
            changed = {kk: v for kk, v in cur.items() if v != [list(e) for e in game.get(kk, [])]}
            if changed:
                u["equip"] = changed
            else:
                u.pop("equip", None)

    def draw_melee(self, code):
        N, D = self.app.N, self.app.data
        urow = N.row_of(code)
        rows = D.rows("weapon_param.bin", "INFIGHT")
        mine = [(i, r) for i, r in enumerate(rows) if r[1] == urow]
        U.note("This suit's own melee motions (weapon_param INFIGHT rows for this suit). A melee weapon whose number has no "
               "row for this suit uses the default row (suit 0). Damage factor per direction: forward (N) / back (down "
               "swing) / left / right side swings; the game's usual 100 / 130 / 75 / 75. Edit them on Game Data > "
               "Melee motions.")
        if not mine:
            imgui.text_disabled("No rows of its own: every melee weapon uses the default motions.")
        if U.begin_table("##mm", 7, 0):
            U.columns(("Row", 60), ("Melee no", 70), "Weapons with this number", ("N %", 50), ("Down %", 60),
                      ("Side %", 90), ("Combo 2/3/4", 100))
            wix = self.app.tab("Weapon Tuning")
            for i, r in mine:
                ws = []
                if getattr(wix, "_ready", False) or getattr(wix, "ready", False):
                    ws = [c for c, x in zip(wix.codes, wix.urows) if x[wix.ix["弾タイプ"]] == 11 and x[wix.ix["個別パラメータID"]] == r[0]]
                imgui.table_next_row()
                imgui.table_set_column_index(0)
                if imgui.selectable(f"{i}##m{i}", False, imgui.SelectableFlags_.span_all_columns)[0]:
                    self.app.open_melee(r[0], i)
                for j, v in enumerate((r[0], ", ".join(N.weapon(w).split(" [")[0] for w in ws[:3]) or "-", r[23], r[28],
                                       f"{r[33]} / {r[38]}", f"{r[18]}/{r[19]}/{r[20]}"), 1):
                    imgui.table_set_column_index(j)
                    imgui.text_unformatted(str(v))
            imgui.end_table()

    def tidy(self, ev):
        for u in ev.get("units", []):
            for k in ("level_cells", "unique_cells", "hide_weapons", "equip"):
                if k in u and not u[k]:
                    del u[k]
        if "units" in ev and not ev["units"]:
            ev.pop("units")

    def reset(self):
        self.cur = None


# ---------------------------------------------------------------- Shop & DLC

class ShopTab:
    title = "Shop & DLC"

    def __init__(self, app):
        self.app = app

    def draw(self):
        ev = self.app.ev
        imgui.separator_text("DP shop")
        on = "dpShopAll" in ev
        ch, v = imgui.checkbox("Sell everything in the DP shop from the first rank, at", on)
        if ch:
            if v:
                ev["dpShopAll"] = {"price": 10}
            else:
                ev.pop("dpShopAll", None)
        imgui.same_line()
        if "dpShopAll" in ev:
            ch, v = U.num_input("DP each##dpall", ev["dpShopAll"].get("price", 10), int, 0, 9999999, width=90)
            if ch:
                ev["dpShopAll"]["price"] = v
        U.note("Every level below 50 of every real suit and weapon (any shop flag set: no placeholders, NPC units, "
               "vehicles or suit-only sub weapons; suits on Unit Changes count, so the bosses stay), every custom part, "
               "wear, accessory, mark and pattern (cosmetics go in the DP shop; ones with no RT price get this price in "
               "RT too). Situation/special levels (50+) and transforming halves stay as they are.")
        imgui.separator_text("MS refusal list")
        ch, v = imgui.checkbox("Empty the client's MS refusal list (37 collab/unreleased suits that can be neither bought "
                               "nor claimed while listed)", bool(ev.get("clearRefusal")))
        if ch:
            if v:
                ev["clearRefusal"] = True
            else:
                ev.pop("clearRefusal", None)
        imgui.separator_text("Announcers (VR Operators)")
        ch, v = imgui.checkbox("Let the reward box give announcers", "giftOperators" in ev)
        if ch:
            if v:
                ev["giftOperators"] = [5, 33]
            else:
                ev.pop("giftOperators", None)
        if "giftOperators" in ev:
            lo, hi = ev["giftOperators"]
            imgui.same_line()
            ch, v = U.num_input("from##oplo", lo, int, 1, 99, width=60)
            if ch:
                ev["giftOperators"][0] = v
            imgui.same_line()
            ch, v = U.num_input("to##ophi", hi, int, 1, 99, width=60)
            if ch:
                ev["giftOperators"][1] = v
        U.note("This only makes them claimable; the gift itself is on the Login Gifts tab (type Announcer). 7-10 have no "
               "PC voice lines.")
        imgui.separator_text("Premium Sound Packs")
        bits = set(ev.get("freeSoundPacks", []))
        for bit, name in ((1, "Vol. 1"), (2, "Vol. 2"), (4, "Vol. 3")):
            ch, v = imgui.checkbox(f"{name} tracks free for everyone", bit in bits)
            if ch:
                bits ^= {bit}
                if bits:
                    ev["freeSoundPacks"] = sorted(bits)
                else:
                    ev.pop("freeSoundPacks", None)
            imgui.same_line()
        imgui.new_line()
        U.note("The game re-checks Steam DLC ownership at every boot, so this is the only way to unlock them. Side effect: "
               "they no longer show under the pack filter.")

    def check(self, ev):
        if "giftOperators" in ev and ev["giftOperators"][1] < ev["giftOperators"][0]:
            raise ValueError("Announcers: the last is before the first")


# ---------------------------------------------------------------- DP Shop

class DPShopTab:
    """DP shop items one by one (events.json dpShop)."""
    title = "DP Shop"

    def __init__(self, app):
        self.app = app
        self.D = None
        self.kind = "Suits"
        self.mode = "Everything"
        self.selection = set()
        self.form = {"sold": S.KEEP_SOLD, "price": None, "rank": None, "rankLevel": None, "rt": None}

    def shop(self):
        return self.app.ev.setdefault("dpShop", {})

    def draw(self):
        # 2026-12-16: a suit or weapon added in New Suits / New Weapons gets its rows here: reload when they change
        sig = json.dumps([self.app.ev.get(k) for k in ("newUnits", "newWeapons", "units")], sort_keys=True, default=str)
        if sig != getattr(self, "_sig", None):
            self._sig, self.D = sig, None
        if self.D is None:
            def ld():
                extra = [u["code"] for u in self.app.ev.get("units", [])]
                self.D = S.ShopData(self.app.N, G.capture(), extra, self.app.ev)
            if not loading(self, "the shop tables", ld):
                return
        D = self.D
        kind = S.SHOP_KIND_LABELS[self.kind]
        ch, v = U.choice("Kind", self.kind, list(S.SHOP_KIND_LABELS), 140)
        if ch:
            self.kind, self.selection = v, set()
            kind = S.SHOP_KIND_LABELS[v]
        imgui.same_line()
        ws_raw = U.search("##dq", "Search: words, or lv:1 lv<3 price>5000 rank:0 sold:no rt:25 unreleased", 520)
        imgui.same_line()
        ch, v = U.choice("Show", self.mode, ["Everything", "Sold in the game", "Not sold in the game",
                                              "Only what I've edited", "Unreleased only"], 200)
        if ch:
            self.mode = v
        words, filters = S.parse_shop_query(U.query("##dq"))
        edited = self.shop().get(kind, {})
        rows = []
        for key, name, lv in D.items[kind]:
            if any(w not in name.lower() and w not in key.lower() for w in words):
                continue
            game = D.game[(kind, key)]
            year = D.released.get((kind, key), 0)
            unrel = not 0 < year < 3000 and kind in ("units", "weapons")
            m = self.mode
            if (m == "Sold in the game" and not game["sell"]) or (m == "Not sold in the game" and game["sell"]) \
                    or (m == "Only what I've edited" and key not in edited) or (m == "Unreleased only" and not unrel):
                continue
            val = {**game, **edited.get(key, {})}
            fields = {"lv": lv if isinstance(lv, int) else None, "price": val["price"], "rank": val["rank"],
                      "ranklevel": val["rankLevel"], "rt": val.get("rt"), "sold": "yes" if val["sell"] else "no",
                      "unreleased": unrel, "year": year}
            if all(f(fields) for f in filters):
                rows.append((key, name, lv, val, unrel, year))
        imgui.text_disabled(f"{len(rows)} rows, {len(edited)} edited, {len(self.selection)} selected. Click a heading to "
                            "sort; Ctrl/Shift+click picks several; Ctrl+A selects every row shown.")
        if U.begin_table("##dp", 7, -230, sortable=True):
            U.columns("Item", ("Lv", 40), ("Sold", 50), ("DP price", 90), ("Rank needed", 200), ("RT price", 70), ("Released", 90))
            U.table_sort(rows, [lambda x: x[1].lower(), lambda x: x[2] if isinstance(x[2], int) else -1,
                                lambda x: x[3]["sell"], lambda x: x[3]["price"], lambda x: (x[3]["rank"], x[3]["rankLevel"]),
                                lambda x: x[3].get("rt") or 0, lambda x: (not x[4], x[5])])
            keys = [r[0] for r in rows]
            if imgui.is_window_focused(imgui.FocusedFlags_.child_windows) and imgui.is_key_chord_pressed(imgui.Key.mod_ctrl | imgui.Key.a):
                self.selection = set(keys)
            for i in U.clipped(len(rows)):
                key, name, lv, val, unrel, year = rows[i]
                imgui.table_next_row()
                imgui.table_set_column_index(0)
                if key in edited:
                    imgui.push_style_color(imgui.Col_.text, U.EDITED)
                if imgui.selectable(f"{name}##{key}", key in self.selection, imgui.SelectableFlags_.span_all_columns)[0]:
                    U.multi_click("dp", keys, i, self.selection)
                if key in edited:
                    imgui.pop_style_color()
                for j, x in enumerate((lv, "yes" if val["sell"] else "no", val["price"],
                                       D.rank_label(val["rank"]) + (f" / {val['rankLevel']}" if val["rank"] else ""),
                                       val.get("rt", ""), "unreleased" if unrel else (year or "")), 1):
                    imgui.table_set_column_index(j)
                    imgui.text_unformatted(str(x))
            imgui.end_table()
        self.draw_form(kind)

    def draw_form(self, kind):
        D, f = self.D, self.form
        imgui.separator_text("Set on the selected rows (blank = leave as it is)")
        ch, v = U.choice("Sold", f["sold"], [S.KEEP_SOLD, "yes", "no"], 90)
        if ch:
            f["sold"] = v
        imgui.same_line()
        ch, v = U.num_input("DP price##fp", f["price"], int, 0, 99999999, blank=True, width=100)
        if ch:
            f["price"] = v
        imgui.same_line()
        ch, v = U.choice("Rank needed", f["rank"], [("(keep)", None)] + [(r, i) for i, r in enumerate(D.ranks)], 200)
        if ch:
            f["rank"] = v
        imgui.same_line()
        ch, v = U.num_input("level##frl", f["rankLevel"], int, 0, 99, blank=True, width=50)
        if ch:
            f["rankLevel"] = v
        if kind not in ("units", "weapons", "parts"):
            imgui.same_line()
            ch, v = U.num_input("RT price##frt", f["rt"], int, 0, 99999999, blank=True, width=80)
            if ch:
                f["rt"] = v
        if U.button("Apply to selected", bool(self.selection)):
            self.apply(kind)
        imgui.same_line()
        if U.button("Reset selected to game values", bool(self.selection)):
            items = self.shop().get(kind, {})
            for k in self.selection:
                items.pop(k, None)
        imgui.same_line()
        if U.button("Select every level of these items", bool(self.selection)):
            codes = {k.rpartition(":")[0] or k for k in self.selection}
            self.selection = {k for k, _, _ in D.items[kind] if (k.rpartition(":")[0] or k) in codes}
        if len(self.selection) >= 1:
            k0 = sorted(self.selection)[0]
            g = D.game.get((kind, k0))
            if g:
                imgui.text_disabled(f"Game values of {k0}: sold {'yes' if g['sell'] else 'no'}, {g['price']} DP, rank "
                                    f"{D.rank_label(g['rank'])} / {g['rankLevel']}" + (f", {g['rt']} RT" if "rt" in g else ""))
        U.note("The game sells a suit or weapon level only once the levels below it are owned, so a gate on Lv1 gates the "
               "whole suit. Rank needed = the pilot rank (and its level) from which the item can be bought; the game's own "
               "items mostly use 1 / 1. These apply after Unit Changes and after \"Sell everything\" on the Shop & DLC tab.")

    def apply(self, kind):
        f, D = self.form, self.D
        new = {}
        if f["sold"] != S.KEEP_SOLD:
            new["sell"] = f["sold"] == "yes"
        for k in ("price", "rank", "rankLevel"):
            if f[k] is not None:
                new[k] = f[k]
        if f["rt"] is not None and kind not in ("units", "weapons", "parts"):
            new["rt"] = f["rt"]
        items = self.shop().setdefault(kind, {})
        for key in self.selection:
            e = {**items.get(key, {}), **new}
            game = D.game[(kind, key)]
            e = {k: v for k, v in e.items() if game.get(k) != v}
            if e:
                items[key] = e
            else:
                items.pop(key, None)

    def tidy(self, ev):
        s = ev.get("dpShop")
        if s is not None:
            for k in [k for k, v in s.items() if not v]:
                del s[k]
            if not s:
                ev.pop("dpShop")

    def reset(self):
        self.selection = set()


# ---------------------------------------------------------------- Monthly MS

class MonthlyTab:
    """Extra monthly bonus suits (events.json monthlyMs, reward_param SPMS_LIST)."""
    title = "Monthly MS"

    def __init__(self, app):
        self.app = app
        self.sel = None

    def draw(self):
        if not loading(self, "names", lambda: self.app.N):
            return
        N = self.app.N
        lst = self.app.ev.setdefault("monthlyMs", [])
        U.note("Monthly MS earn bonus rewards in battle and count for the \"own the monthly MS\" mission. These are added "
               "to the game's own list (its last window ends 2027/1/10). Live gave each new suit about five weeks from its "
               "release Thursday 14:00. Dates are Japan time, YYYY/M/D HH:MM.")
        ws = U.search("##mq", "Search", 300)
        if U.begin_table("##mm", 4, 260):
            U.columns("Suit", ("Levels", 90), ("Starts", 150), ("Ends", 150))
            for i, e in enumerate(lst):
                if not U.matches(ws, N.unit(e["code"]), e["start"], e["end"]):
                    continue
                imgui.table_next_row()
                imgui.table_set_column_index(0)
                if imgui.selectable(f"{N.unit(e['code'])}##{i}", self.sel == i, imgui.SelectableFlags_.span_all_columns)[0]:
                    self.sel = i
                for j, v in enumerate((", ".join(str(x) for x in e.get("levels", [1])), e["start"], e["end"]), 1):
                    imgui.table_set_column_index(j)
                    imgui.text(v)
            imgui.end_table()
        ch, v = U.pick("##addm", "", [(lab, code_of(lab)) for lab in N.units()], 320)
        imgui.same_line()
        imgui.text("Add a suit")
        if ch:
            from datetime import timedelta
            a = G.jst_now().replace(hour=14, minute=0, second=0, microsecond=0)
            lst.append({"code": v, "levels": [1], "start": G.fmt(a), "end": G.fmt(a + timedelta(days=35))})
            self.sel = len(lst) - 1
        if U.button("Remove", self.sel is not None and self.sel < len(lst)):
            lst.pop(self.sel)
            self.sel = None
        if self.sel is not None and self.sel < len(lst):
            e = lst[self.sel]
            imgui.separator_text(N.unit(e["code"]))
            from .app import date_input
            if U.form("mf", 120):
                U.row("Levels")
                ch, v = U.text_input("##lv", ", ".join(str(x) for x in e.get("levels", [1])), 120, "1, 2")
                if ch:
                    try:
                        e["levels"] = [int(x) for x in v.replace(",", " ").split()] or [1]
                    except ValueError:
                        pass
                U.row("Starts")
                date_input("##st", e, "start")
                U.row("Ends")
                date_input("##en", e, "end")
                imgui.end_table()

    def tidy(self, ev):
        if "monthlyMs" in ev and not ev["monthlyMs"]:
            ev.pop("monthlyMs")

    def check(self, ev):
        for e in ev.get("monthlyMs", []):
            try:
                if E.parse_date(e["end"]) <= E.parse_date(e["start"]):
                    raise ValueError(f"Monthly MS {e['code']}: ends before it starts")
            except ValueError as err:
                raise ValueError(f"Monthly MS {e['code']}: {err}")


# ---------------------------------------------------------------- Login Gifts (gifts.json)

class GiftsTab:
    title = "Login Gifts"

    def __init__(self, app):
        self.app = app
        self.path = os.path.join(ROOT, S.GiftsTab.config_name())
        self.cur = None
        self.item = None
        self.load()

    def load(self):
        try:
            self.data = json.load(open(self.path, encoding="utf-8"))
        except FileNotFoundError:
            self.data = {"gifts": []}
        self.saved = copy.deepcopy(self.data)
        self.cur = self.item = None
        self.status = os.path.basename(self.path)

    def gifts(self):
        return self.data.setdefault("gifts", [])

    def changed(self):
        return self.data != self.saved

    def item_label(self, it):
        N = self.app.N
        t, no = it.get("type"), it.get("no")
        if t == 1:
            return N.unit_by_row(no)
        if t == 2 and isinstance(no, int) and 0 < no < len(N.wcodes):
            return N.weapon(N.wcodes[no])
        if t == 3:
            return f"part {no}"
        return str(no)

    def draw(self):
        if not loading(self, "names", lambda: self.app.N):
            return
        N = self.app.N
        gifts = self.gifts()
        imgui.begin_child("##left", ImVec2(300, 0))
        ws = U.search("##gq", "Search gifts (id, note, item)")
        items = [(g["id"], i, None) for i, g in enumerate(gifts)
                 if U.matches(ws, g["id"], g.get("_note", ""), *[self.item_label(it) for it in g.get("items", [])])]
        new = U.select_list("##gifts", items, self.cur, -imgui.get_frame_height_with_spacing() * 3.3)
        if new != self.cur:
            self.cur, self.item = new, None
        if imgui.button("New gift..."):
            self.app.dlg.prompt("Gift id (unique; players get each id once):", self.new)
        imgui.same_line()
        if U.button("Copy...", self.cur is not None):
            self.app.dlg.prompt("Id of the copy:", lambda gid: self.new(gid, copy_of=self.cur), gifts[self.cur]["id"] + "-2")
        imgui.same_line()
        if U.button("Delete", self.cur is not None):
            g = gifts[self.cur]
            self.app.dlg.ask(f"Delete gift {g['id']!r}? Players who already got it keep it; nobody else gets it.",
                             lambda: (gifts.pop(self.cur), setattr(self, "cur", None)))
        imgui.text_disabled(self.status)
        if U.button("Save gifts", self.changed()):
            self.save()
        imgui.same_line()
        if imgui.button("Reload"):
            if self.changed():
                self.app.dlg.ask("Throw away your unsaved gift changes?", self.load)
            else:
                self.load()
        imgui.end_child()
        imgui.same_line()
        imgui.begin_child("##right", ImVec2(0, 0))
        if self.cur is None or self.cur >= len(gifts):
            U.note("Every player gets each gift once, at login (a gift that doesn't fit the box waits). A gift already "
                   "delivered is not sent again when its items change: make a new gift (new id) instead. Saved with its "
                   "own button (gifts.json is read at every login, no restart).")
        else:
            self.draw_gift(gifts[self.cur])
        imgui.end_child()

    def new(self, gid, copy_of=None):
        gid = gid.strip()
        if not gid:
            return
        if any(g["id"] == gid for g in self.gifts()):
            raise ValueError(f"There is already a gift {gid!r}.")
        g = copy.deepcopy(self.gifts()[copy_of]) if copy_of is not None else {"items": []}
        g["id"] = gid
        self.gifts().append(g)
        self.cur, self.item = len(self.gifts()) - 1, None

    def draw_gift(self, g):
        N = self.app.N
        imgui.text(g["id"])
        ch, v = U.text_input("Note##gnote", g.get("_note", ""), 520)
        if ch:
            if v.strip():
                g["_note"] = v
            else:
                g.pop("_note", None)
        its = g.setdefault("items", [])
        if U.begin_table("##items", 5, 260):
            U.columns(("Type", 120), "Item", ("Lv", 40), ("Amount", 80), ("Shown as", 200))
            for i, it in enumerate(its):
                imgui.table_next_row()
                imgui.table_set_column_index(0)
                if imgui.selectable(f"{S.GIFT_TYPES.get(it.get('type'), it.get('type'))}##{i}", self.item == i,
                                    imgui.SelectableFlags_.span_all_columns)[0]:
                    self.item = i
                for j, v in enumerate((self.item_label(it), it.get("lv", 1), it.get("value", ""),
                                       S.METHODS.get(it.get("methodType"), it.get("methodType", ""))), 1):
                    imgui.table_set_column_index(j)
                    imgui.text_unformatted(str(v))
            imgui.end_table()
        if imgui.button("Add item"):
            its.append({"type": 12, "no": 0, "lv": 1, "value": 1000})
            self.item = len(its) - 1
        imgui.same_line()
        if U.button("Remove item", self.item is not None and self.item < len(its)):
            its.pop(self.item)
            self.item = None
        if self.item is not None and self.item < len(its):
            it = its[self.item]
            imgui.separator_text("Selected item")
            if U.form("gi", 120):
                U.row("Type")
                ch, v = U.choice("##type", it.get("type"), [(f"{n} [{t}]", t) for t, n in S.GIFT_TYPES.items()], 220)
                if ch:
                    it["type"] = v
                U.row("Item no")
                if it.get("type") == 1:
                    opts = [(N.unit(c).replace(f"[{c}]", f"[{i}]"), i) for i, c in enumerate(N.unit_rows) if c in N.P.levels]
                    ch, v = U.pick("##no", self.item_label(it), opts, 380)
                elif it.get("type") == 2:
                    opts = [(N.weapon(c), i) for i, c in enumerate(N.wcodes) if isinstance(c, str) and c not in ("-", "")]
                    ch, v = U.pick("##no", self.item_label(it), opts, 380)
                    U.tip("Weapon item numbers are taken as weapon_param rows (untested).")
                else:
                    ch, v = U.num_input("##no", it.get("no", 0), int, -1, None, width=100)
                if ch:
                    it["no"] = v
                U.row("Lv")
                ch, v = U.num_input("##lv", it.get("lv", 1), int, 1, 99, width=60)
                if ch:
                    it["lv"] = v
                U.row("Amount", "For DP / tokens / tickets")
                U.opt_num(it, "value", "##val", int, 1, None, 100)
                U.row("Method", "13 shows as 'Product Code Bonus'")
                U.opt_num(it, "methodType", "##meth", int, 0, None, 60)
                imgui.end_table()
        U.note("Suit: item no = the suit (pick from the list). Announcers need Shop & DLC > Announcers on. Owned cosmetics "
               "recycle into tickets when claimed again.")

    def save(self):
        for g in self.gifts():
            if not g.get("items"):
                self.app.dlg.error(f"Gift {g['id']!r} has no items.")
                return
        if os.path.exists(self.path):
            import shutil
            shutil.copy2(self.path, self.path + ".bak")
        S.write_json(self.path, self.data)
        self.saved = copy.deepcopy(self.data)
        self.status = "Saved (players get new gifts at their next login; the old file is gifts.json.bak)"


# ---------------------------------------------------------------- Server

class ServerTab:
    title = "Server"

    def __init__(self, app):
        self.app = app
        self.cfg_path = os.path.join(ROOT, "config.json")
        self.mt_path = os.path.join(ROOT, "maintenance.json")
        self.load_cfg()
        self.load_mt()

    def load_cfg(self):
        try:
            self.cfg = json.load(open(self.cfg_path, encoding="utf-8"))
        except FileNotFoundError:
            self.cfg = {}
        self.form = {k: bool(self.cfg.get(k, d)) for k, d, _ in S.CONFIG_BOOLS}
        for k, _ in S.CONFIG_TEXT:
            v = self.cfg.get(k, ["all"] if k == "startDash" else "")
            self.form[k] = ", ".join(v) if isinstance(v, list) else v
        self.cfg_status = ""

    def load_mt(self):
        try:
            m = json.load(open(self.mt_path, encoding="utf-8"))
        except (OSError, ValueError):
            m = {}
        self.mt = {"start": m.get("start", ""), "end": m.get("end", ""), "display": bool(m.get("display", True))}
        self.mt_status = "No notice set" if not m else ""

    def new_cfg(self):
        c = copy.deepcopy(self.cfg)
        for k, d, _ in S.CONFIG_BOOLS:
            if self.form[k] != bool(c.get(k, d)):
                c[k] = self.form[k]
        for k, _ in S.CONFIG_TEXT:
            raw = self.form[k].strip()
            if k in ("startDash", "allowedSteamIds"):
                v = [x.strip() for x in raw.split(",") if x.strip()]
                if any(x != "all" and not x.isdigit() for x in v):
                    raise ValueError(f"{k}: use SteamID64 numbers (or all)")
                old = c.get(k, ["all"] if k == "startDash" else [])
            else:
                v, old = raw, c.get(k, "")
            if v != old:
                c[k] = v
        return c

    def changed(self):
        try:
            return self.new_cfg() != self.cfg
        except ValueError:
            return True

    def draw(self):
        imgui.separator_text("Server settings (config.json, read at start: restart the server after saving)")
        for k, d, lab in S.CONFIG_BOOLS:
            ch, v = imgui.checkbox(f"{lab}##{k}", self.form[k])
            if ch:
                self.form[k] = v
        if U.form("cfgt", 380):
            for k, lab in S.CONFIG_TEXT:
                U.row(lab)
                ch, v = U.text_input(f"##{k}", self.form[k], 420)
                if ch:
                    self.form[k] = v
            imgui.end_table()
        if U.button("Save settings", self.changed()):
            try:
                c = self.new_cfg()
                S.write_json(self.cfg_path, c)
                self.cfg = c
                self.cfg_status = "Saved: restart the server for it to take effect"
            except ValueError as err:
                self.app.dlg.error(str(err))
        imgui.same_line()
        if imgui.button("Reload##cfg"):
            self.load_cfg()
        imgui.same_line()
        imgui.text_disabled(self.cfg_status)
        imgui.separator_text("Maintenance notice (maintenance.json, read at every request: no restart)")
        if U.form("mt", 300):
            U.row("Starts (JST, YYYY/MM/DD HH:MM:SS)")
            ch, v = U.text_input("##mts", self.mt["start"], 200)
            if ch:
                self.mt["start"] = v
            U.row("Ends")
            ch, v = U.text_input("##mte", self.mt["end"], 200)
            if ch:
                self.mt["end"] = v
            U.row("Show it to players")
            ch, v = imgui.checkbox("##mtd", self.mt["display"])
            if ch:
                self.mt["display"] = v
            imgui.end_table()
        if imgui.button("Save notice"):
            self.save_mt()
        imgui.same_line()
        if imgui.button("Remove notice") and os.path.exists(self.mt_path):
            self.app.dlg.ask("Remove the maintenance notice?", lambda: (os.remove(self.mt_path), self.load_mt()))
        imgui.same_line()
        imgui.text_disabled(self.mt_status)
        U.note("Ban and machine approvals are done with the server's own commands (ban / approve).")

    def save_mt(self):
        from datetime import datetime
        try:
            st, en = (datetime.strptime(self.mt[k].strip(), "%Y/%m/%d %H:%M:%S") for k in ("start", "end"))
        except ValueError:
            self.app.dlg.error("Use YYYY/MM/DD HH:MM:SS (Japan time), e.g. 2026/12/10 15:00:00")
            return
        if en <= st:
            self.app.dlg.error("The maintenance ends before it starts.")
            return
        S.write_json(self.mt_path, {"start": self.mt["start"].strip(), "end": self.mt["end"].strip(),
                                    "display": self.mt["display"]})
        self.mt_status = "Saved (live right away)"
