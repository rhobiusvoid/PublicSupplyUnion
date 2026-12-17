"""tab_saves.py - the Saves tab of the PMU suite: a stored player save (data/<SteamID>/save.bin), everything mapped so far.

Uses savefile.py for the container (real checksum). Field map: the savefile.py docstring and
.scratch/save-map/research.md. Edit only while that player is offline: their next save upload overwrites the file,
and the game loads the server's copy at login. Every write keeps the previous file as save.bin.<time>.bak.

Ids in the save (checked 2026-12-08 against the owner's save): MS records' unit id = unit_param UNIQUE row; loadout
weapon ids and the owned-weapon table = weapon_param UNIQUE rows; loadout custom parts = custom_parts_param rows; the
owned-parts table = (custom part number, level); Expansion Skill id = skill_param row (1039 msskill_u4_04).
"""
import os
import shutil
import struct
import time

from imgui_bundle import ImVec2, imgui

from . import savefile as GS
from . import ui as U

from .workspace import ROOT
U32_MAX = 0xFFFFFFFF

MS_BASE, MS_SIZE, MS_CAP = 0x244, 0x114, 3474
WEAPONS, PARTS = 0xEA3AC, 0x106640
REWARD_BOX, REWARD_REC, HISTORY = 0x19AAC0, 0x19AAC8, 0x19FF28
HANGAR = 0x1D7628
TUTORIAL_CLEARED, BAN_WARN = 0x1A1000, 0x1DE168
SIM_SOLO, SIM_DUO, SIM_SLOT = 0x1DC028, 0x1DCF20, 0x750  # Battle Simulator records: index dword + pad, 2 slots each
COSTS = ["Unlimited", "200", "300", "400", "500", "600", "700", "250", "350", "450", "550", "650", "750"]
RULES = ["Basic", "ACE", "(hidden)", "Target Shuffling", "Simple", "Mix Up", "Brawl", "Duel", "Situation"]
MODES = ["Quick", "Rated", "Ranked", "Clan", "Custom"]
STARS = ["1-star", "2-star", "3-star", "4-star", "5-star"]
ENGINEERS = ["General", "Skilled", "Leona", "Mid-level", "Veteran", "Elite"]

# (label, offset, format, help) for the plain number fields, by section
WALLET = [("DP", 0x98, "<I", ""), ("Free G-Tokens", 0xF4, "<I", ""), ("Paid G-Tokens", 0xFC, "<I", ""),
          ("Recycle Tickets", 0x10C, "<I", ""), ("EX Coins", 0x1F8, "<I", "Expansion Facility currency"),
          ("EX Tickets", 0x200, "<I", "Expansion Skill level-up currency"),
          ("EX Tickets (paid)", 0x208, "<I", "Spent after the free ones"),
          ("Beauty Tickets (free)", 0x1DC, "<I", "Beauty Salon style changes; the game caps it at 999"),
          ("Beauty Tickets (paid)", 0x1E4, "<I", "Spent after the free ones; capped at 999")] + \
         [(f"Mechanic Tickets {s} (owned)", 0x1D75FC + 4 * i, "<I", "Hangar skips cost 14 of the suit's star level")
          for i, s in enumerate(STARS)] + \
         [(f"Modification Kits {s} (owned)", 0x1DCF0C + 4 * i, "<I", "Opening custom part slots 5/6") for i, s in enumerate(STARS)] + \
         [(f"Premium Medals {m}", 0x1CE50C + 4 * i, "<I", "") for i, m in enumerate(("bronze", "silver", "gold", "platinum"))]
ACCUM = {0xF4: 0xF0, 0xFC: 0xF8, 0x10C: 0x108, 0x1F8: 0x1F4, 0x200: 0x1FC,  # balance -> its "total ever received"
         0x1DC: 0x1D8, 0x1E4: 0x1E0,  # Beauty Tickets (exe adders 0x1409a3ac0 / 0x1409a54f0; memory = save + 0x30)
         0x208: 0x204}  # paid EX Tickets ("paid_eset", 0x1409a5680)
PILOT = [("Total EXP (sets the rank)", 0xA0, "<I", "The client computes the rank from this (atwiki promotion table)"),
         ("Rating now: ground", 0x1D79E6, "<H", ""), ("Rating now: space", 0x1D79E8, "<H", ""),
         ("Best rating: ground", 0x1D79F6, "<H", ""), ("Best rating: space", 0x1D79F8, "<H", ""),
         ("MS registered for ground (MS record #)", 0x84, "<I", "Index into the MS list below"),
         ("MS registered for space (MS record #)", 0x88, "<I", ""),
         ("Total days logged in", 0x18, "<I", ""), ("Successive days", 0x1C, "<I", ""),
         ("Friendly-fire penalty points", 0x1D9CD4, "<I", "The game's own team-damage penalty count (report key ff_penalty)"),
         ("Premium pilot stage", 0x1CE500, "<I", "Report key premium_stage"),
         ("Matches played to the end (good_end_pt)", 0x1D4, "<I", "Report key good_end_pt: likely matches finished without quitting (owner's reading, not confirmed)")]
TOTALS = [("Total DP acquired", 0x94, "<I"), ("Total sorties", 0xA4, "<I"), ("Total wins (probably)", 0xA8, "<I"),
          ("Times praised", 0x100, "<I"), ("Total free tokens received", 0xF0, "<I"), ("Total paid tokens received", 0xF8, "<I"),
          ("Total RT acquired", 0x108, "<I"), ("Gacha draws", 0x128, "<I"), ("EX Coins acquired", 0x1F4, "<I"),
          ("EX Tickets acquired", 0x1FC, "<I"), ("Free Beauty Tickets acquired", 0x1D8, "<I"),
          ("Paid Beauty Tickets acquired", 0x1E0, "<I"), ("Paid EX Tickets acquired", 0x204, "<I"),
          ("Monthly orders cleared", 0x1CE544, "<I")] + \
         [(f"Duel wins: type {k + 1} (1v1/2v2?) {g}", 0x1F184C + 200 * (4 + k) + (8 if g == "ground" else 0xC), "<I")
          for k in range(2) for g in ("ground", "space")] + \
         [(f"Mechanic Tickets {s} acquired", 0x1D75E4 + 4 * i, "<I") for i, s in enumerate(STARS)] + \
         [(f"Modification Kits {s} acquired", 0x1DCEF4 + 4 * i, "<I") for i, s in enumerate(STARS)] + \
         [(f"Completed {m} missions", 0x1C8928 + 8 * i, "<I") for i, m in enumerate(("daily", "limited", "promotion", "monthly"))] + \
         [(f"Sorties: {m}", 0x1C8958 + 4 * i, "<I") for i, m in enumerate(MODES)] + \
         [(f"Sorties: {r} rule", 0x1C8998 + 4 * i, "<I") for i, r in enumerate(RULES)] + \
         [(f"Sorties: cost {c}", 0x1C89BC + 4 * i, "<I") for i, c in enumerate(COSTS)]


def date_at(d, o):
    y, mo, dd, h, mi, s = struct.unpack_from("<H5B", d, o)
    return f"{y}-{mo:02}-{dd:02} {h:02}:{mi:02}" if y else "-"


class SavesTab:
    title = "Saves"

    def __init__(self, app):
        self.app = app
        self.data_dir = os.path.join(ROOT, "data")
        self.list = None
        self.sid = None
        self.save = None
        self.ms_sel = None
        self.raw_off, self.raw_fmt = 0x98, "<I"

    def refresh(self):
        from . import save_model
        try:
            self.list = save_model.players(self.data_dir)
        except OSError:
            self.list = []

    def load(self, sid):
        p = next(x[2] for x in self.list if x[0] == sid)
        try:
            self.save = GS.Save(open(p, "rb").read())
        except Exception as err:
            self.save = None
            self.app.dlg.error(f"Cannot read this save: {err}")
            return
        self.sid, self.path = sid, p
        self.orig = bytes(self.save.data)
        self.ms_sel = None

    def changed(self):
        return self.save is not None and self.save.data != self.orig

    # ---------- field helpers ----------

    def get(self, o, f):
        return struct.unpack_from(f, self.save.data, o)[0]

    def put(self, o, f, v):
        struct.pack_into(f, self.save.data, o, v)

    def num_field(self, label, o, f, help_text="", accum=None):
        lim = {"<I": U32_MAX, "<H": 0xFFFF, "<B": 0xFF, "<i": 0x7FFFFFFF}[f]
        old = self.get(o, f)
        edited = old != struct.unpack_from(f, self.orig, o)[0]
        U.row(label, help_text)
        if edited:
            imgui.push_style_color(imgui.Col_.text, U.EDITED)
        ch, v = U.num_input(f"##{o:x}", old, int, -0x80000000 if f == "<i" else 0, lim, width=140)
        if edited:
            imgui.pop_style_color()
        imgui.same_line()
        imgui.text_disabled(f"0x{o:x}")
        if ch:
            self.put(o, f, v)
            if accum is not None and v > old:
                self.put(accum, "<I", min(self.get(accum, "<I") + v - old, U32_MAX))
        return ch

    # ---------- draw ----------

    def draw(self):
        if self.list is None:
            self.refresh()
        N = self.app.N
        imgui.begin_child("##l", ImVec2(300, 0))
        ws = U.search("##pq", "Search players (pilot name or SteamID)")
        items = [(f"{name}  ({sid})", sid) for sid, name, _ in self.list if U.matches(ws, name, sid)]
        new = U.select_list("##pl", items, self.sid, -imgui.get_frame_height_with_spacing() * 1.2)
        if new != self.sid:
            if self.changed():
                self.app.dlg.ask("Throw away the unwritten changes to this save?", lambda: self.load(new))
            else:
                self.load(new)
        if imgui.button("Refresh list"):
            self.refresh()
        imgui.end_child()
        imgui.same_line()
        imgui.begin_child("##r", ImVec2(0, 0))
        if self.save is None:
            U.note(f"Saves in {self.data_dir}. Pick a player. Only edit a player who is offline: their next save upload "
                   "overwrites this file, and the game loads the server's copy at login.")
            imgui.end_child()
            return
        s = self.save
        mtime = time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(self.path)))
        imgui.text(f"{s.pilot()}  ({self.sid})")
        imgui.same_line()
        imgui.text_disabled(f"uploaded {mtime} (file time), game time {s.saved_at()}, "
                            + ("checksum ok" if s.valid() else "CHECKSUM BAD"))
        if U.button("Write save", self.changed()):
            self.write()
        imgui.same_line()
        if U.button("Undo my changes", self.changed()):
            self.save.data[:] = self.orig
        imgui.same_line()
        U.warn("Only edit a player who is offline.")
        if imgui.begin_tab_bar("##st"):
            for name, fn in (("Wallet & pilot", self.draw_wallet), ("Mobile suits", self.draw_ms),
                             ("Weapons & parts", self.draw_owned), ("Hangar & facility", self.draw_hangar),
                             ("Record & totals", self.draw_totals), ("Progress & flags", self.draw_progress),
                             ("Reward box", self.draw_box),
                             ("Chat & lists", self.draw_lists), ("Raw", self.draw_raw)):
                if imgui.begin_tab_item(name)[0]:
                    imgui.begin_child("##tab", ImVec2(0, 0))
                    fn()
                    imgui.end_child()
                    imgui.end_tab_item()
            imgui.end_tab_bar()
        imgui.end_child()

    def draw_wallet(self):
        if not hasattr(self, "accum"):
            self.accum = True
        ch, v = imgui.checkbox("Raise the 'total ever received' counters by the same amount", self.accum)
        if ch:
            self.accum = v
        if U.form("wallet", 260):
            for lab, o, f, h in WALLET:
                self.num_field(lab, o, f, h, ACCUM.get(o) if self.accum else None)
                if o in (0x98, 0xF4, 0xFC, 0x10C):
                    imgui.same_line()
                    if imgui.small_button(f"+10,000##{o:x}"):
                        old = self.get(o, f)
                        self.put(o, f, min(old + 10000, U32_MAX))
                        if self.accum and o in ACCUM:
                            self.put(ACCUM[o], "<I", min(self.get(ACCUM[o], "<I") + 10000, U32_MAX))
            imgui.end_table()
        imgui.separator_text("Pilot")
        exp = self.get(0xA0, "<I")
        name, lv, into, need = GS.rank(exp)
        imgui.text(f"Rank: {name} {lv}" + (f"  ({into:,} / {need:,} EXP into the level)" if need else ""))
        if U.form("pilot", 260):
            for lab, o, f, h in PILOT:
                self.num_field(lab, o, f, h)
                if o in (0x84, 0x88):
                    k = self.get(o, f)
                    imgui.same_line()
                    imgui.text_disabled(self.ms_name(k))
            imgui.end_table()
        imgui.text_disabled(f"Pilot created {date_at(self.save.data, 0x20)}, last save {date_at(self.save.data, 0x10)}, "
                            f"best ratings set {date_at(self.save.data, 0x1D7A0C)} / {date_at(self.save.data, 0x1D7A14)}")

    def ms_name(self, k):
        N = self.app.N
        n = self.get(0x240, "<I")
        if not 0 <= k < n:
            return "-"
        r = MS_BASE + MS_SIZE * k
        return f"{N.unit_by_row(self.get(r, '<I'))} Lv{self.save.data[r + 4]}"

    def draw_ms(self):
        N, d = self.app.N, self.save.data
        n = self.get(0x240, "<I")
        ws = U.search("##mq", "Search (suit name, code, Lv4, tag 1)", 360)
        imgui.same_line()
        imgui.text_disabled(f"{n} MS records (capacity {MS_CAP})")
        rows = []
        for k in range(n):
            r = MS_BASE + MS_SIZE * k
            uid = self.get(r, "<I")
            name = N.unit_by_row(uid)
            lv, tag = d[r + 4], d[r + 5]
            if U.matches(ws, name, f"lv{lv}", f"tag {tag}", k):
                rows.append((k, name, lv, tag, self.get(r + 8, "<I"), self.get(r + 0xC, "<I"), bin(d[r + 6]).count("1"),
                             d[r + 0xF2], date_at(d, r + 0xE8)))
        if U.begin_table("##ms", 9, 300, sortable=True):
            U.columns(("#", 50), "Suit", ("Lv", 35), ("Tag", 35), ("Enh. points", 90), ("Sorties", 70), ("Part slots", 70),
                      ("Exp. slot", 65), ("Obtained", 130))
            U.table_sort(rows, [lambda x: x[i] for i in range(9)])
            for j in U.clipped(len(rows)):
                row = rows[j]
                imgui.table_next_row()
                imgui.table_set_column_index(0)
                if imgui.selectable(f"{row[0]}##ms{row[0]}", self.ms_sel == row[0], imgui.SelectableFlags_.span_all_columns)[0]:
                    self.ms_sel = row[0]
                for c, v in enumerate(row[1:], 1):
                    imgui.table_set_column_index(c)
                    imgui.text_unformatted(str(v))
            imgui.end_table()
        if self.ms_sel is not None and self.ms_sel < n:
            self.draw_ms_record(self.ms_sel)

    def draw_ms_record(self, k):
        N, d = self.app.N, self.save.data
        r = MS_BASE + MS_SIZE * k
        imgui.separator_text(f"MS record #{k}: {self.ms_name(k)}")
        if U.form("msr", 250):
            self.num_field("Level", r + 4, "<B", "1-4 (5+ for special levels)")
            self.num_field("Tag (0 none, 1-3)", r + 5, "<B")
            self.num_field("Enhancement points", r + 8, "<I")
            self.num_field("Sorties with this MS", r + 0xC, "<I")
            U.row("Custom part slots", "0x0f = 4 slots, 0x1f = 5th open, 0x3f = 5th and 6th")
            cur = d[r + 6]
            ch, v = U.choice("##slots", cur, [("4 slots (0x0f)", 0x0F), ("5 slots (0x1f)", 0x1F), ("6 slots (0x3f)", 0x3F)] +
                             ([] if cur in (0x0F, 0x1F, 0x3F) else [(f"other (0x{cur:02x})", cur)]), 200)
            if ch:
                d[r + 6] = v
            U.row("Expansion Skill slot open")
            ch, v = imgui.checkbox("##exp", bool(d[r + 0xF2]))
            if ch:
                d[r + 0xF2] = 1 if v else 0
            self.num_field("Expansion Skill (skill row)", r + 0x108, "<I", "e.g. 1039 = Custom Part Expansion [Attack] Lv4")
            imgui.same_line()
            sk = self.get(r + 0x108, "<I")
            imgui.text_disabled(N.skill_by_id(sk) if sk else "-")
            self.num_field("Equipment set in use (0-2)", r + 0xF0, "<B")
            U.row("Unit (unit_param row)")
            uid = self.get(r, "<I")
            ch, v = U.pick("##unit", N.unit_by_row(uid), [(N.unit(c), N.row_of(c)) for c in N.P.units()], 360)
            if ch:
                self.put(r, "<I", v)
            imgui.end_table()
        parts = self.app.data.rows("custom_parts_param.bin", "UNIQUE")
        for st in range(3):
            b = r + 0x10 + 0x48 * st
            if imgui.tree_node(f"Loadout set {st + 1}" + (" (in use)" if d[r + 0xF0] == st else "") + f"##set{st}"):
                if U.form(f"set{st}", 200):
                    for j, lab in enumerate(("Main weapon", "Sub weapon / melee", "Weapon 3", "Weapon 4")):
                        U.row(lab)
                        w = self.get(b + 4 * j, "<I")
                        ch, v = U.pick(f"##w{st}{j}", N.weapon(N.wcodes[w]) if 0 < w < len(N.wcodes) else str(w),
                                       [("(none)", 0)] + [(N.weapon(c), i) for i, c in enumerate(N.wcodes)
                                                         if isinstance(c, str) and c not in ("-", "")], 380)
                        if ch:
                            self.put(b + 4 * j, "<I", v)
                        imgui.same_line()
                        ch, v = U.num_input(f"Lv##wl{st}{j}", d[b + 0x10 + j], int, 0, 255, width=50)
                        if ch:
                            d[b + 0x10 + j] = v
                    for j in range(8):
                        U.row(f"Custom part {j + 1}")
                        p = self.get(b + 0x14 + 4 * j, "<I")
                        lab = (f"{self.app.N.part(parts[p][0], parts[p][1])}" if 0 < p < len(parts) else "(empty)")
                        ch, v = U.pick(f"##p{st}{j}", lab, [("(empty)", 0)] +
                                       [(self.app.N.part(x[0], x[1]), i) for i, x in enumerate(parts) if x[0]], 380)
                        if ch:
                            self.put(b + 0x14 + 4 * j, "<I", v)
                    imgui.end_table()
                imgui.text_disabled(f"weapon bind bytes {d[b + 0x3C:b + 0x48].hex(' ')}")
                imgui.tree_pop()

    def draw_owned(self):
        N, d = self.app.N, self.save.data
        parts = self.app.data.rows("custom_parts_param.bin", "UNIQUE")
        imgui.columns(2, "##own", True)
        for title, base, label in (("Weapons owned", WEAPONS, lambda i, lv: N.weapon(N.wcodes[i]) if 0 <= i < len(N.wcodes) else str(i)),
                                   ("Custom parts owned", PARTS, lambda i, lv: N.part(i, lv))):
            n = self.get(base, "<I")
            imgui.text(f"{title}: {n}")
            ws = U.search(f"##oq{base}", "Search", -1)
            rows = [k for k in range(n) if U.matches(ws, label(self.get(base + 4 + 16 * k, "<I"), self.get(base + 8 + 16 * k, "<I")))]
            if U.begin_table(f"##own{base}", 3, 0):
                U.columns("Item", ("Lv", 60), ("Obtained", 130))
                for j in U.clipped(len(rows)):
                    k = rows[j]
                    o = base + 4 + 16 * k
                    i, lv = self.get(o, "<I"), self.get(o + 4, "<I")
                    imgui.table_next_row()
                    imgui.table_set_column_index(0)
                    imgui.text_unformatted(label(i, lv))
                    imgui.table_set_column_index(1)
                    ch, v = U.num_input(f"##lv{o:x}", lv, int, 0, 99, width=50)
                    if ch:
                        self.put(o + 4, "<I", v)
                    imgui.table_set_column_index(2)
                    imgui.text_unformatted(date_at(d, o + 8))
                imgui.end_table()
            imgui.next_column()
        imgui.columns(1)
        U.note("Cosmetics (clothing 0x107a44, accessories 0x10bb88, markings 0x10fcac, camo 0x1104d8) are counts + bitsets "
               "+ purchase dates; they are listed on the Raw tab.")

    def draw_hangar(self):
        N, d = self.app.N, self.save.data
        names = ["Hangar 1", "Hangar 2", "(Bronze Medal, unused)", "Silver Medal", "Gold Medal", "Platinum Medal"]
        imgui.separator_text("Hangar slots")
        if U.begin_table("##hg", 7, 16 * imgui.get_frame_height_with_spacing() + 30):
            U.columns(("Slot", 160), "MS", ("Great success", 100), ("Points", 60), ("Starts", 130), ("Ends", 130), ("", 90))
            for k in range(16):
                o = HANGAR + 0x30 * k
                idx = struct.unpack_from("<i", d, o)[0]
                imgui.table_next_row()
                imgui.table_set_column_index(0)
                imgui.text(names[k] if k < len(names) else f"Slot {k} (bonus/campaign)")
                imgui.table_set_column_index(1)
                imgui.text(self.ms_name(idx) if idx >= 0 else "(empty)")
                if idx < 0:
                    continue
                imgui.table_set_column_index(2)
                imgui.text("yes" if self.get(o + 4, "<I") == 2 else "no")
                imgui.table_set_column_index(3)
                imgui.text(str(self.get(o + 8, "<I")))
                imgui.table_set_column_index(4)
                imgui.text(date_at(d, o + 0x10))
                imgui.table_set_column_index(5)
                imgui.text(date_at(d, o + 0x18))
                imgui.table_set_column_index(6)
                if d[o + 0x18:o + 0x20] != d[o + 0x10:o + 0x18]:
                    if imgui.small_button(f"Finish now##hf{k}"):
                        d[o + 0x18:o + 0x20] = d[o + 0x10:o + 0x18]
                    U.hover("Sets the end to the start, like a Mechanic Ticket skip (without spending tickets).")
            imgui.end_table()
        if U.form("hgflags", 300):  # one byte per slot (report keys hgr_rls / hgr_use, 0x1409ad2d0)
            for k, n in enumerate(names):
                self.num_field(f"{n} unlocked (0/1)", 0x1D7610 + k, "<B")
            imgui.end_table()
        imgui.separator_text("Expansion Facility")
        if U.form("fac", 300):
            for i, e in enumerate(ENGINEERS):
                self.num_field(f"{e} engineer rolled today (0/1)", 0x20C + 4 * i, "<I", "Once per daily reset")
            for i, e in enumerate(ENGINEERS):
                self.num_field(f"{e} engineer lifetime uses", 0x224ED0 + 4 * i, "<I")
            self.num_field("Roll state (0 none, 1 rolled, 2 keep/replace)", 0x224F10, "<I")
            self.num_field("Rolled skill (skill row)", 0x224F14, "<I")
            self.num_field("Previous skill (skill row)", 0x224F18, "<I")
            self.num_field("Target unit (unit row)", 0x224F34, "<I")
            self.num_field("Last engineer (1-6)", 0x224F3C, "<I")
            self.num_field("Its EX Coin cost", 0x224F40, "<I")
            imgui.end_table()
        imgui.separator_text("Badge Challenge favorites")
        for k in range(3):
            idx = struct.unpack_from("<i", d, 0x1DE43C + 0x740 * k)[0]
            imgui.bullet_text(f"Slot {k + 1}: " + (self.ms_name(idx) if idx >= 0 else "(empty)"))

    def draw_totals(self):
        ws = U.search("##tq", "Search totals", 300)
        if U.form("tot", 300):
            for lab, o, f in TOTALS:
                if U.matches(ws, lab):
                    self.num_field(lab, o, f)
            imgui.end_table()
        imgui.separator_text("Per-rule detail (Basic and ACE)")
        for name, base in (("Basic", 0x1C8AD8), ("ACE", 0x1C8EEC)):
            s, w = self.get(base, "<I"), self.get(base + 4, "<I")
            imgui.bullet_text(f"{name}: {s} sorties, {w} wins ({w / s * 100:.1f}%)" if s else f"{name}: no sorties")
        imgui.separator_text("Lifetime sorties per map")
        n = self.get(0x224F68, "<I")
        rows = []
        for k in range(min(n, 64)):
            mp = self.get(0x224F6C + 4 * k, "<I")
            rows.append((mp, self.get(0x224F6C + 0x100 + 4 * k, "<I")))
        names = {}
        try:
            from . import rotation as R
            names = {**{m: v[0] for m, v in R.GROUND.items()}, **R.SPACE_NAMES}
        except Exception:
            pass
        if U.begin_table("##maps", 2, 260, sortable=True):
            U.columns("Map", ("Sorties", 80))
            U.table_sort(rows, [lambda x: str(names.get(x[0], x[0])), lambda x: x[1]])
            for mp, c in rows:
                U.row_cells(f"{names.get(mp, mp)} [{mp}]", c)
            imgui.end_table()

    def draw_progress(self):
        """Fields named by the exe's routine report and login sync (mapped 2026-12-17; game memory = save + 0x30)."""
        d = self.save.data
        imgui.separator_text("Tutorial")
        if U.form("tut", 300):
            for lab, o, h in (("Tutorial battle id", 0x1A0FF0, "login sync key inGame"),
                              ("Tutorial menu id", 0x1A0FF4, "login sync key outGame"),
                              ("Tutorial step", 0x1A0FF8, "login sync key step"),
                              ("Tutorial achievements (bits)", 0x1A0FFC, "login sync key ach")):
                self.num_field(lab, o, "<I", h)
            imgui.end_table()
        flags = d[TUTORIAL_CLEARED:TUTORIAL_CLEARED + 40]
        imgui.text(f"Tutorial cleared flags (report key tuto_clr): {sum(1 for x in flags if x)} of 40 set")
        imgui.same_line()
        if imgui.small_button("Set all##tutclr"):
            d[TUTORIAL_CLEARED:TUTORIAL_CLEARED + 40] = b"" * 40
        imgui.same_line()
        if imgui.small_button("Clear all##tutclr"):
            d[TUTORIAL_CLEARED:TUTORIAL_CLEARED + 40] = bytes(40)
        imgui.separator_text("Other")
        if U.form("prog", 300):
            self.num_field("Selected operator voice", 0x1DDEA0, "<I", "report key voice_select")
            for i in range(4):
                self.num_field(f"Clan token counter {i + 1}", 0x1CE7D4 + 4 * i, "<I", "routine report, clan token keys")
            imgui.end_table()
        imgui.text(f"Ban warning date: {date_at(d, BAN_WARN)}")
        imgui.same_line()
        if U.button("Clear##banwarn", any(d[BAN_WARN:BAN_WARN + 8])):
            d[BAN_WARN:BAN_WARN + 8] = bytes(8)
        imgui.separator_text("Battle Simulator records")
        U.note("Each keeps this ranking period's and the last one's (period id = the schedule's event id). The record "
               "layout inside is not decoded; Clear empties one period so the player starts it over.")
        for name, base in (("Solo", SIM_SOLO), ("2-person", SIM_DUO)):
            for k in range(2):
                o = base + 8 + SIM_SLOT * k
                pid = self.get(o, "<I")
                used = sum(1 for i in range(4, SIM_SLOT, 4) if struct.unpack_from("<I", d, o + i)[0])
                imgui.bullet_text(f"{name}, slot {k + 1}: period {pid or '-'}, {used} fields set")
                imgui.same_line()
                if U.button(f"Clear##sim{base:x}{k}", bool(pid or used)):
                    d[o:o + SIM_SLOT] = bytes(SIM_SLOT)

    def draw_box(self):
        N, d = self.app.N, self.save.data
        from . import legacy_tk as S
        for title, base, count in (("Reward box", REWARD_REC, self.get(REWARD_BOX, "<I")), ("Last 50 rewards received", HISTORY, 50)):
            imgui.separator_text(f"{title} ({count})")
            if U.begin_table(f"##rb{base}", 7, 260):
                U.columns(("#", 40), ("Type", 120), "Item", ("Lv", 35), ("Amount", 70), ("Method", 60), ("Added", 130))
                for k in U.clipped(min(count, 300)):
                    o = base + 0x48 * k
                    rt, no = struct.unpack_from("<2i", d, o + 0x24)
                    item = N.unit_by_row(no) if rt == 1 else (N.weapon(N.wcodes[no]) if rt == 2 and 0 <= no < len(N.wcodes) else str(no))
                    U.row_cells(k, S.GIFT_TYPES.get(rt, rt), item, d[o + 0x2C], struct.unpack_from("<i", d, o + 0x30)[0],
                                struct.unpack_from("<i", d, o + 0x14)[0], date_at(d, o + 4))
                imgui.end_table()
        U.note("Read only: the server rebuilds its reward box from the save, so edit gifts on the Login Gifts tab instead.")

    def draw_lists(self):
        d = self.save.data
        imgui.separator_text("Simple Chat (message ids)")
        for i, name in enumerate(("CHAT1", "CHAT2", "CHAT3", "SIGNAL")):
            imgui.text(f"{name}: " + " ".join(str(x) for x in d[0x1CD4E4 + 16 * i:0x1CD4E4 + 16 * i + 16]))
        imgui.separator_text("Communication List (12 categories, message ids)")
        for c in range(12):
            ids = [struct.unpack_from("<i", d, 0x1A1448 + 0x320 * c + 4 * j)[0] for j in range(200)]
            ids = [x for x in ids if x != -1]
            if imgui.tree_node(f"Category {c + 1}: {len(ids)} entries##cl{c}"):
                imgui.text_wrapped(" ".join(str(x) for x in ids))
                imgui.tree_pop()
        imgui.separator_text("Cosmetics owned")
        for name, o in (("Pilot clothing", 0x107A44), ("Accessories", 0x10BB88), ("Markings", 0x10FCAC), ("Camo patterns", 0x1104D8)):
            imgui.bullet_text(f"{name}: {self.get(o, '<I')} owned")
        imgui.bullet_text(f"Paint records: {self.get(0x110D04, '<I')} (table 1), {self.get(0x1F1ED4, '<I')} (table 2)")

    def draw_raw(self):
        U.note("Any field by offset (inflated save). Known offsets: the savefile.py docstring and .scratch/save-map/research.md.")
        if U.form("raw", 120):
            U.row("Offset")
            ch, v = U.num_input("##off", self.raw_off, int, 0, len(self.save.data) - 4, width=140)
            if ch:
                self.raw_off = v
            imgui.same_line()
            imgui.text_disabled(f"0x{self.raw_off:x}")
            U.row("Type")
            ch, v = U.choice("##fmt", self.raw_fmt, [("u32", "<I"), ("i32", "<i"), ("u16", "<H"), ("u8", "<B")], 100)
            if ch:
                self.raw_fmt = v
            self.num_field("Value", self.raw_off, self.raw_fmt)
            imgui.end_table()
        d = self.save.data
        base = self.raw_off - self.raw_off % 16
        imgui.separator_text("Bytes")
        for line in range(16):
            o = base + 16 * line
            if o + 16 > len(d):
                break
            chunk = d[o:o + 16]
            diff = chunk != self.orig[o:o + 16]
            txt = f"{o:08x}  " + " ".join(f"{b:02x}" for b in chunk)
            imgui.text_colored(U.EDITED, txt) if diff else imgui.text(txt)

    # ---------- write ----------

    def write(self):
        cur = GS.Save(open(self.path, "rb").read())
        if bytes(cur.data) != self.orig:
            self.app.dlg.error("The save changed on disk since it was loaded (is the player online?). Your changes are "
                               "kept here; Refresh and pick the player again to start over from the new file.")
            return
        changed = sum(1 for a, b in zip(self.orig, self.save.data) if a != b)

        def go():
            cur.data[:] = self.save.data
            out = cur.pack()
            check = GS.Save(out)
            if check.data != cur.data or not check.valid():
                self.app.dlg.error("The rebuilt save did not read back correctly. Nothing was written.")
                return
            backup = self.path + time.strftime(".%Y%m%d-%H%M%S.bak")
            shutil.copy2(self.path, backup)
            tmp = self.path + ".tmp"
            with open(tmp, "wb") as f:
                f.write(out)
            os.replace(tmp, self.path)
            self.load(self.sid)
            self.app.dlg.info(f"Written ({changed} bytes changed). Previous save kept as {os.path.basename(backup)}.")
        self.app.dlg.ask(f"Write {changed} changed byte(s) to {self.save.pilot()}'s save? Only do this while they are offline.",
                         go, "Write", "Cancel")
