"""events_model.py - window for the campaigns and banners in tools/events.json.

    python tools/events_model.py

Save writes events.json, builds the data patch into fixtures/datadownload_events.json (read by the server at every
login, so no rebuild) and points config.json at it. Banner prices go to fixtures/gacha_events.json (config
gachaFile) so the server charges what the game shows. A changed config.json needs a server restart; after that,
saves reach players at their next login.
Banner art: "Set art from PNG" writes the 1280x720 image as <game>/upsteam002/ui/icon/MON/MON_camp_NNNN_US.gbo
on this PC (players need the same file in their own upsteam002 folder).
Battle Simulator tab: the current missions' map and 12 suits (unit, level, weapons, AI), English names from the
game's text (pvesim.py), and the Steam leaderboard switch (keep off).
What to expect from the game (11 slots, fixed slot types, art, step-ups): tools/EVENTS_EDITOR.md.
"""
import base64
import copy
import glob
import json
import os
import sys
import tkinter as tk
from datetime import datetime, timedelta
from tkinter import filedialog, messagebox, ttk

from .workspace import TOOLS as HERE  # the workspace's tools folder (events.json, data files)
from .workspace import ROOT
from . import events_build as E  # noqa: E402
from . import gamecpk  # noqa: E402

CONFIG = os.path.join(ROOT, "config.json")
OUT_PATCH = "datadownload_events.json"
OUT_GACHA = "fixtures/gacha_events.json"
TITLE = "Events editor"
NOTES = """What to expect (full guide: tools/EVENTS_EDITOR.md)

- The game has 11 banner slots and never shows more. Slot 2 is the tutorial banner and is hidden from players
  who have finished the tutorial, so at most 10 banners are on the Supply Counter at once.
- The slot decides how a banner is shown: slot 0 = "Supply Drop", slot 1 = "Limited Supply Drop",
  slots 3-10 = "Boosted Supply Drop" with a step track. A normal banner can't go in a step-up slot.
- A banner is only listed between Starts and Ends. To hide a banner, end it (set Ends in the past).
- Art is 1280x720 (PNG, or DDS DXT1/DXT5). Players need the same art file in their own upsteam002 folder,
  or they see the game's original picture for that camp_NNNN.
- Step-ups show one image per step; the banner's own image is the one in the list.
- Save rebuilds the data patch; players get it at their next login. If Save changed config.json
  (first save, or prices changed), restart the server once."""


def capture():
    """The original data patch the rotation and events are applied to: srv/fixtures/datadownload.json (the one the
    command-line build uses), else the newest boot_param capture."""
    fixture = os.path.join(ROOT, "srv", "fixtures", "datadownload.json")
    if os.path.isfile(fixture):
        return fixture
    found = sorted(glob.glob(os.path.join(ROOT, "claudedrive", "Extracted Game Files", "boot_param version *",
                                          "datadownload_response.json")))
    if not found:
        raise FileNotFoundError("no claudedrive/Extracted Game Files/boot_param version */datadownload_response.json")
    return found[-1]


def jst_now():
    return datetime.utcnow() + timedelta(hours=9)


def fmt(d, seconds=False):
    return f"{d.year}/{d.month}/{d.day} {d.hour}:{d.minute:02d}" + (f":{d.second:02d}" if seconds else "")


def next_gbo_days(after):
    """First Thursday 14:00 to Monday 04:59 JST of the next month that has not started yet."""
    y, m = after.year, after.month
    for _ in range(3):
        first = datetime(y, m, 1)
        thu = first + timedelta(days=(3 - first.weekday()) % 7)
        start = thu.replace(hour=14)
        if start > after:
            return start, start + timedelta(days=3, hours=14, minutes=59)
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    raise AssertionError


def mult(pct):
    """percent on top -> multiplier text (900 -> 10)"""
    x = 1 + pct / 100
    return str(int(x)) if x == int(x) else f"{x:g}"


def pct(text, what):
    try:
        x = float(text)
    except ValueError:
        raise ValueError(f"{what}: enter a multiplier like 1, 3 or 10")
    if x < 1:
        raise ValueError(f"{what}: the multiplier must be at least 1")
    return int(round((x - 1) * 100))


def whole(text, what, low=0):
    try:
        v = int(text)
    except ValueError:
        raise ValueError(f"{what}: enter a whole number")
    if v < low:
        raise ValueError(f"{what}: must be at least {low}")
    return v


class App:
    def __init__(self, root, extensions=(), title=TITLE):
        """extensions: extra tabs on the same events.json (the editing suite, legacy_tk.py). Each has a title,
        tab(nb, app) -> frame, load() (events -> widgets) and read() (widgets -> events, ValueError on bad input)."""
        self.root = root
        self.extensions = list(extensions)
        root.title(title)
        self.ev = E.load()
        self.saved = copy.deepcopy(self.ev)
        self.slots = self.read_slots()
        nb = ttk.Notebook(root)
        nb.grid(row=0, column=0, sticky="nsew", padx=10, pady=(10, 0))
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=1)
        nb.add(self.campaigns_tab(nb), text="Campaigns")
        nb.add(self.banners_tab(nb), text="Banners")
        nb.add(self.pve_tab(nb), text="Battle Simulator")
        for x in self.extensions:
            nb.add(x.tab(nb, self), text=x.title)
        self.nb = nb
        bar = ttk.Frame(root, padding=10)
        bar.grid(row=1, column=0, sticky="ew")
        self.status = ttk.Label(bar, text="", foreground="#555")
        self.status.pack(side="left")
        self.save_btn = ttk.Button(bar, text="Save", command=self.save)
        self.save_btn.pack(side="right")
        self.revert_btn = ttk.Button(bar, text="Revert", command=self.revert)
        self.revert_btn.pack(side="right", padx=6)
        self.building = False
        self.load_fields()
        root.protocol("WM_DELETE_WINDOW", self.close)

    # ---------- layout ----------

    def entry(self, parent, row, col, label, width=18):
        ttk.Label(parent, text=label).grid(row=row, column=col, sticky="w", padx=(0, 6), pady=2)
        v = tk.StringVar()
        ttk.Entry(parent, textvariable=v, width=width).grid(row=row, column=col + 1, sticky="w", pady=2, padx=(0, 14))
        return v

    def campaigns_tab(self, nb):
        f = ttk.Frame(nb, padding=12)
        self.v = {}

        sd = ttk.LabelFrame(f, text="Start Dash (every player; multipliers, 1 = normal)", padding=8)
        sd.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        self.sd_on = tk.BooleanVar()
        ttk.Checkbutton(sd, text="On", variable=self.sd_on).grid(row=0, column=0, sticky="w")
        self.v["sd_days"] = self.entry(sd, 0, 2, "Days shown", 6)
        self.v["sd_dp"] = self.entry(sd, 1, 0, "DP x", 6)
        self.v["sd_exp"] = self.entry(sd, 1, 2, "EXP x", 6)
        self.v["sd_cp"] = self.entry(sd, 1, 4, "CP x", 6)
        self.v["sd_containers"] = self.entry(sd, 2, 0, "Containers x", 6)
        self.v["sd_missions"] = self.entry(sd, 2, 2, "Daily missions x", 6)
        ttk.Label(sd, text="The server keeps everyone on day 1-2 of the count, so it never runs out.",
                  foreground="#555").grid(row=3, column=0, columnspan=6, sticky="w", pady=(4, 0))

        hg = ttk.LabelFrame(f, text="Hangar Enhancement (3x recycle points, better Great/Howling odds)", padding=8)
        hg.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        self.hg_on = tk.BooleanVar()
        ttk.Checkbutton(hg, text="On", variable=self.hg_on).grid(row=0, column=0, sticky="w", padx=(0, 14))
        self.v["hg_end"] = self.entry(hg, 0, 1, "Ends")

        gd = ttk.LabelFrame(f, text="Bonus Days (also runs the Limited Missions below)", padding=8)
        gd.grid(row=2, column=0, sticky="ew", pady=(0, 8))
        self.v["gd_start"] = self.entry(gd, 0, 0, "Starts")
        self.v["gd_end"] = self.entry(gd, 0, 2, "Ends")
        ttk.Button(gd, text="Next first Thu-Sun", command=self.fill_gbo_days).grid(row=0, column=4)
        self.v["gd_dp"] = self.entry(gd, 1, 0, "DP x", 6)
        self.v["gd_exp"] = self.entry(gd, 1, 2, "EXP x", 6)
        self.v["gd_cp"] = self.entry(gd, 2, 0, "CP x", 6)

        lm = ttk.LabelFrame(f, text="Limited Missions", padding=8)
        lm.grid(row=3, column=0, sticky="ew")
        self.v["lm_set"] = self.entry(lm, 0, 0, "Mission set", 6)
        self.v["lm_start"] = self.entry(lm, 0, 2, "Starts")
        self.v["lm_end"] = self.entry(lm, 0, 4, "Ends")

        ttk.Label(f, text="Dates are Japan time (JST), YYYY/M/D HH:MM.", foreground="#555").grid(
            row=4, column=0, sticky="w", pady=(8, 0))
        return f

    def banners_tab(self, nb):
        f = ttk.Frame(nb, padding=12)
        cols = ("slot", "type", "table", "uid", "start", "end", "image", "price", "price10", "status")
        heads = ("Slot", "Shown as", "Table", "Banner id", "Starts", "Ends", "Image", "1 pull", "10 pulls", "")
        widths = (40, 120, 100, 80, 140, 140, 80, 50, 60, 80)
        self.tree = ttk.Treeview(f, columns=cols, show="headings", height=14, selectmode="browse")
        for c, h, w in zip(cols, heads, widths):
            self.tree.heading(c, text=h)
            self.tree.column(c, width=w, anchor="w")
        self.tree.grid(row=0, column=0, columnspan=2, sticky="nsew")
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.pick_banner())
        f.columnconfigure(0, weight=1)
        f.rowconfigure(0, weight=1)

        ed = ttk.LabelFrame(f, text="Selected banner", padding=8)
        ed.grid(row=1, column=0, sticky="ew", pady=(8, 0))
        self.b = {}
        self.b["firstday"] = self.entry(ed, 0, 0, "Starts", 20)
        self.b["lastday"] = self.entry(ed, 0, 2, "Ends", 20)
        self.b["displaylastday"] = self.entry(ed, 1, 0, "Shown end", 20)
        self.b["banner"] = self.entry(ed, 1, 2, "Image", 12)
        self.b["price"] = self.entry(ed, 2, 0, "1 pull (tokens)", 6)
        self.b["price10"] = self.entry(ed, 2, 2, "10 pulls (tokens)", 6)
        bb = ttk.Frame(ed)
        bb.grid(row=3, column=0, columnspan=4, sticky="w", pady=(6, 0))
        ttk.Button(bb, text="Apply", command=self.apply_banner).pack(side="left")
        ttk.Button(bb, text="End = Shown end", command=lambda: self.b["displaylastday"].set(
            self.b["lastday"].get())).pack(side="left", padx=6)

        art = ttk.LabelFrame(f, text="Banner art (1280x720)", padding=8)
        art.grid(row=1, column=1, sticky="nsew", pady=(8, 0), padx=(8, 0))
        self.art_pick = ttk.Combobox(art, state="readonly", width=14)
        self.art_pick.pack(fill="x", pady=(0, 4))
        ttk.Button(art, text="Preview", command=self.preview).pack(fill="x")
        ttk.Button(art, text="Set art from PNG/DDS...", command=self.set_art).pack(fill="x", pady=4)
        ttk.Button(art, text="Remove my art", command=self.remove_art).pack(fill="x")
        sw = ttk.Frame(art)
        sw.pack(fill="x", pady=(8, 0))
        ttk.Label(sw, text="Step image ->").pack(side="left")
        self.swap_to = tk.StringVar()
        ttk.Entry(sw, textvariable=self.swap_to, width=10).pack(side="left", padx=4)
        ttk.Button(sw, text="Use", command=self.swap_step_art, width=5).pack(side="left")
        tip = ttk.Frame(f)
        tip.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        ttk.Label(tip, text="The game has 11 banner slots, and the slot decides how a banner is shown (Shown as). "
                            "Step-ups show one image per step: pick it in the art list.",
                  foreground="#555").pack(side="left")
        ttk.Button(tip, text="Notes...", command=self.notes).pack(side="right")
        return f

    def pve_tab(self, nb):
        from . import pvesim
        self.P = P = pvesim.PveData(capture())
        self.pve_code = None
        f = ttk.Frame(nb, padding=12)
        top = ttk.Frame(f)
        top.grid(row=0, column=0, sticky="ew")
        self.pve_rank = tk.BooleanVar()
        ttk.Checkbutton(top, text="Send Battle Simulator times to the Steam leaderboards (keep off)",
                        variable=self.pve_rank, command=self.pve_commit).pack(side="left")
        mrow = ttk.Frame(f)
        mrow.grid(row=1, column=0, sticky="ew", pady=(8, 4))
        ttk.Label(mrow, text="Mission").pack(side="left")
        self.pve_mission = ttk.Combobox(mrow, state="readonly", width=40)
        self.pve_mission.pack(side="left", padx=(6, 14))
        self.pve_mission.bind("<<ComboboxSelected>>", lambda e: self.pve_show())
        ttk.Label(mrow, text="Map").pack(side="left")
        self.pve_map = ttk.Combobox(mrow, state="readonly", width=28,
                                    values=[f"{n} [{c}]" for c, n in E.PVE_MAPS.items()])
        self.pve_map.pack(side="left", padx=(6, 14))
        self.pve_map.bind("<<ComboboxSelected>>", lambda e: self.pve_map_changed())
        ttk.Label(mrow, text="Layout from").pack(side="left")
        self.pve_layout = ttk.Combobox(mrow, state="readonly", width=48)
        self.pve_layout.pack(side="left", padx=6)
        self.pve_layout.bind("<<ComboboxSelected>>", lambda e: self.pve_commit())
        ttk.Button(mrow, text="Reset mission", command=self.pve_reset).pack(side="right")
        ttk.Label(top, text="Time limit (seconds)").pack(side="left", padx=(30, 6))
        self.pve_time = tk.StringVar()
        te = ttk.Entry(top, textvariable=self.pve_time, width=6)
        te.pack(side="left")
        te.bind("<FocusOut>", lambda e: self.pve_commit())
        ttk.Label(top, text="(the game's own: 480 = 8 min)", foreground="#555").pack(side="left", padx=6)

        xrow = ttk.Frame(f)
        xrow.grid(row=2, column=0, sticky="ew", pady=(0, 6))
        ttk.Label(xrow, text="Music").pack(side="left")
        self.pve_music = ttk.Combobox(xrow, width=14, values=P.music)
        self.pve_music.pack(side="left", padx=(6, 14))
        ttk.Label(xrow, text="Boss music").pack(side="left")
        self.pve_boss_music = ttk.Combobox(xrow, width=14, values=P.music)
        self.pve_boss_music.pack(side="left", padx=(6, 14))
        ttk.Label(xrow, text="Enemy HP with 2+ players x").pack(side="left")
        self.pve_hp = tk.StringVar()
        he = ttk.Entry(xrow, textvariable=self.pve_hp, width=6)
        he.pack(side="left", padx=(6, 14))
        for w in (self.pve_music, self.pve_boss_music, he):
            w.bind("<FocusOut>", lambda e: self.pve_commit())
            w.bind("<<ComboboxSelected>>", lambda e: self.pve_commit())
        ttk.Button(xrow, text="Waves...", command=self.pve_waves).pack(side="left")
        self.pve_wave_info = ttk.Label(xrow, foreground="#555")
        self.pve_wave_info.pack(side="left", padx=8)

        g = ttk.Frame(f)
        g.grid(row=3, column=0, sticky="nsew")
        for c, h in enumerate(("Slot", "Suit", "Level", "Main weapon", "Melee weapon", "AI")):
            ttk.Label(g, text=h, font=("TkDefaultFont", 9, "bold")).grid(row=0, column=c, sticky="w", padx=2)
        units = [P.unit_label(u) for u in P.units()]
        ai_labels = [pvesim.ai_label(a) for a in self.pve_ai_order()]
        self.pve_rows = []
        for k in range(12):
            r = {"name": ttk.Label(g, width=16)}
            r["name"].grid(row=k + 1, column=0, sticky="w", padx=2)
            r["unit"] = ttk.Combobox(g, state="readonly", width=38, values=units, height=25)
            r["lv"] = ttk.Combobox(g, state="readonly", width=5)
            r["main"] = ttk.Combobox(g, width=38, height=20)
            r["melee"] = ttk.Combobox(g, width=34, height=20)
            r["ai"] = ttk.Combobox(g, state="readonly", width=34, values=ai_labels, height=25)
            for c, key in enumerate(("unit", "lv", "main", "melee", "ai"), 1):
                r[key].grid(row=k + 1, column=c, sticky="w", padx=2, pady=1)
                r[key].bind("<<ComboboxSelected>>", lambda e, k=k, key=key: self.pve_changed(k, key))
            for key in ("main", "melee"):  # typed weapon codes
                r[key].bind("<FocusOut>", lambda e: self.pve_commit())
            self.pve_rows.append(r)
        ttk.Label(f, foreground="#555", justify="left", text=(
            "Slots 1-3 are the suits players pick (AI allies fill empty ones). Enemies 1-9 are the enemy types the "
            "mission's waves spawn (Waves... sets how many of each, per wave).\nLevel: 1-3 = full player stats; 50 and up = the weaker versions enemies normally "
            "use. Bosses, flight suits and space-only suits need the right map (bosses: the PvE maps).\nAI allies "
            "can't use Flight Mode or flap boosting. Missions here are the current Battle Simulator set."
        )).grid(row=4, column=0, sticky="w", pady=(8, 0))
        return f

    def pve_ai_order(self):
        """Newer AIs first (the ones the current missions use), then bosses, then the old ones."""
        a = self.P.ais
        new = [k for k in a if k.startswith(("AI:汎用_万能", "AI:汎用_格闘", "AI:汎用_射撃", "AI:支援2"))]
        boss = [k for k in a if __import__("psu_suite.pvesim", fromlist=["x"]).ai_label(k).startswith("Boss")]
        return new + boss + [k for k in a if k not in new and k not in boss]

    @staticmethod
    def code_of(text):
        """'Name [code]' or a bare code -> code."""
        t = text.strip()
        return t[t.rindex("[") + 1:-1] if t.endswith("]") and "[" in t else t

    def pve_ev(self):
        return self.ev.get("pve", {}).get("missions", {}).get(str(self.pve_code), {})

    def pve_load(self):
        P = self.P
        self.pve_rank.set(bool(self.ev.get("pve", {}).get("rankingUpload", P.ranking)))
        codes = P.current + sorted(int(c) for c in self.ev.get("pve", {}).get("missions", {})
                                   if int(c) not in P.current and int(c) in P.missions)
        ms = self.ev.get("pve", {}).get("missions", {})
        self.pve_mission["values"] = [P.mission_label(c, int(ms.get(str(c), {}).get("map", 0))) for c in codes]
        self.pve_codes = codes
        if self.pve_code not in codes:
            self.pve_code = codes[0] if codes else None
        if self.pve_code is not None:
            self.pve_mission.current(codes.index(self.pve_code))
        self.pve_fill()

    def pve_show(self):
        self.pve_commit()
        self.pve_code = self.pve_codes[self.pve_mission.current()]
        self.pve_load()

    def pve_fill(self):
        """Widgets <- the mission as events.json makes it (else as the game has it)."""
        from . import pvesim
        P, code = self.P, self.pve_code
        if code is None:
            return
        base, m = P.missions[code], self.pve_ev()
        self.pve_time.set(m.get("timeLimit", base["time"]))
        self.pve_music.set(m.get("music", base["music"]))
        self.pve_boss_music.set(m.get("bossMusic", base["bossMusic"]))
        self.pve_hp.set(m.get("multiHp", base["multiHp"]))
        waves = m.get("waves", base["waves"])
        spawned = {int(e) for w in waves for e in w["enemies"]}
        self.pve_wave_info["text"] = f"{len(waves)} wave(s)" + (" (edited)" if "waves" in m else "")
        mp = int(m.get("map", base["map"]))
        self.pve_map.set(f"{E.PVE_MAPS.get(mp, mp)} [{mp}]")
        self.pve_fill_layouts(mp, int(m.get("layoutFrom", code if mp == base["map"] else 0)))
        for k, r in enumerate(self.pve_rows):
            s = base["slots"][k]
            r["name"]["text"] = f"Player/ally {k + 1}" if k < 3 else f"Enemy {k - 2}"
            if k >= 3 and (k - 2) not in spawned:
                r["name"]["text"] += " (no wave)"
            if str(k) in m.get("suits", {}):
                u, lv, main, melee, ai = m["suits"][str(k)]
                ai = E.ai_key(ai) if ai else s[4]
            else:
                u, lv, main, melee, ai = s if s else ("", "", "", "", "")
            for key in ("unit", "lv", "main", "melee", "ai"):
                r[key].configure(state="readonly" if key in ("unit", "lv", "ai") else "normal")
            if u:
                r["unit"].set(P.unit_label(u))
                self.pve_unit_lists(k, u)
                r["lv"].set(lv)
                r["main"].set(P.weapon_label(main))
                r["melee"].set(P.weapon_label(melee))
                r["ai"].set(pvesim.ai_label(ai) if ai else "")
            else:
                for key in ("unit", "lv", "main", "melee", "ai"):
                    r[key].set("")

    def pve_fill_layouts(self, mp, want):
        P = self.P
        opts = P.layouts(mp)
        self.pve_layout_codes = opts
        self.pve_layout["values"] = [P.layout_label(c) for c in opts]
        if opts:
            self.pve_layout.current(opts.index(want) if want in opts else 0)
        else:
            self.pve_layout.set("")

    def pve_unit_lists(self, k, u):
        P, r = self.P, self.pve_rows[k]
        r["lv"]["values"] = sorted(P.levels.get(u, []))
        r["main"]["values"] = [P.weapon_label(w) for w in P.weapon_choices(u, False)]
        r["melee"]["values"] = [P.weapon_label(w) for w in P.weapon_choices(u, True)]

    def pve_changed(self, k, key):
        if key == "unit":  # a new suit: its levels and weapons
            P, r = self.P, self.pve_rows[k]
            u = self.code_of(r["unit"].get())
            self.pve_unit_lists(k, u)
            lvs = sorted(P.levels.get(u, []))
            pick = [x for x in lvs if (x <= 3 if k < 3 else x >= 50)] or lvs
            if lvs and (not r["lv"].get() or int(r["lv"].get()) not in lvs):
                r["lv"].set(pick[0])
            for wk, melee in (("main", False), ("melee", True)):
                ch = P.weapon_choices(u, melee)
                if ch and self.code_of(r[wk].get()) not in ch:
                    r[wk].set(P.weapon_label(ch[0]))
            from . import pvesim
            cur = {pvesim.ai_label(a): a for a in P.ais}.get(r["ai"].get(), "")
            if not cur or cur.startswith(tuple("AI:" + n for n in pvesim.BOSS_AI)) or u in pvesim.BOSS_NAMES:
                r["ai"].set(pvesim.ai_label(P.default_ai(u)))
        self.pve_commit()

    def pve_map_changed(self):
        mp = int(self.code_of(self.pve_map.get()))
        base = self.P.missions[self.pve_code]
        self.pve_fill_layouts(mp, self.pve_code if mp == base["map"] else 0)
        self.pve_commit()

    def pve_commit(self, strict=False):
        """Widgets -> self.ev["pve"]: only what differs from the game's own mission is kept.
        strict (Save): a bad time limit is an error; otherwise the stored one is kept until it is fixed."""
        P, code = self.P, self.pve_code
        pv = self.ev.get("pve")
        rank = 1 if self.pve_rank.get() else 0
        if pv is None and rank == P.ranking:
            pv = {}
        else:
            pv = self.ev.setdefault("pve", {})
            pv["rankingUpload"] = rank
        if code is None:
            return
        from . import pvesim
        base = P.missions[code]
        old = pv.get("missions", {}).get(str(code), {})
        m = {k: v for k, v in old.items() if k.startswith("_")}  # keep notes
        try:
            t = whole(self.pve_time.get(), "Battle Simulator time limit", 30)
        except ValueError:
            if strict:
                raise
            t = old.get("timeLimit", base["time"])
        if t != base["time"]:
            m["timeLimit"] = t
        for key, w in (("music", self.pve_music), ("bossMusic", self.pve_boss_music)):
            v = w.get().strip()
            if v and v != base[key]:
                m[key] = v
        try:
            hp = float(self.pve_hp.get())
            if not 0.1 <= hp <= 20:
                raise ValueError
        except ValueError:
            if strict:
                raise ValueError("Enemy HP with 2+ players: a number from 0.1 to 20")
            hp = old.get("multiHp", base["multiHp"])
        if abs(hp - base["multiHp"]) > 1e-6:
            m["multiHp"] = hp
        if "waves" in old:
            m["waves"] = old["waves"]
        mp = int(self.code_of(self.pve_map.get()))
        lay = self.pve_layout_codes[self.pve_layout.current()] if self.pve_layout_codes else None
        if mp != base["map"] or (lay is not None and lay != code):
            m["map"] = mp
            default = P.layouts(mp)[0] if P.layouts(mp) else None
            if lay is not None and (lay != default or "layoutFrom" in old):
                m["layoutFrom"] = lay
        labels = {pvesim.ai_label(a): a for a in P.ais}
        suits = {}
        for k, r in enumerate(self.pve_rows):
            s = base["slots"][k] or ("", 0, "", "", "")
            if not r["unit"].get():
                continue
            ai = labels.get(r["ai"].get(), s[4])
            lv = r["lv"].get()
            now = [self.code_of(r["unit"].get()), int(lv) if lv else s[1], self.code_of(r["main"].get()),
                   self.code_of(r["melee"].get()), ai]
            had = old.get("suits", {}).get(str(k))
            if had and list(had[:4]) + [E.ai_key(had[4]) if had[4] else s[4]] == now:
                suits[str(k)] = had  # unchanged: keep it as written (AI aliases like skill_allround_strong)
            elif tuple(now) != tuple(s):
                suits[str(k)] = now
        if suits:
            m["suits"] = suits
        missions = pv.setdefault("missions", {}) if (m or str(code) in pv.get("missions", {})) else {}
        if any(not k.startswith("_") for k in m):
            missions[str(code)] = m
        elif str(code) in missions:
            del missions[str(code)]

    def pve_waves(self):
        """A window with the mission's waves: how each ends, the targets, and how many of each enemy spawn."""
        from . import pvesim
        self.pve_commit()
        P, code = self.P, self.pve_code
        base = P.missions[code]
        waves = copy.deepcopy(self.pve_ev().get("waves", base["waves"]))
        win = tk.Toplevel(self.root)
        win.title(f"Waves - {P.mission_label(code)}")
        win.transient(self.root)
        body = ttk.Frame(win, padding=10)
        body.pack(fill="both", expand=True)
        ends = {1: "Kill count", 2: "Targets destroyed", 3: "Boss destroyed"}
        modes = {"none": "No targets", "all": "All ticked are targets", "random": "One ticked = random boss"}
        names = []
        for e in range(1, 10):
            sl = base["slots"][e + 2]
            su = self.pve_ev().get("suits", {}).get(str(e + 2))
            u = su[0] if su else sl[0] if sl else ""
            names.append(f"E{e}: {P.unit_name(u)}" if u else f"E{e}: (empty)")
        rows = []

        def draw():
            for c in body.winfo_children():
                c.destroy()
            rows.clear()
            heads = ["Wave", "Ends when", "Value", "Targets"] + names
            for c, h in enumerate(heads):
                ttk.Label(body, text=h, font=("TkDefaultFont", 8, "bold"), wraplength=90).grid(row=0, column=c, padx=2)
            for i, w in enumerate(waves):
                r = {"end": ttk.Combobox(body, state="readonly", width=16, values=list(ends.values())),
                     "val": tk.StringVar(value=w["endVal"]),
                     "mode": ttk.Combobox(body, state="readonly", width=26, values=list(modes.values())),
                     "n": [], "t": []}
                ttk.Label(body, text=str(i + 1)).grid(row=1 + 2 * i, column=0, rowspan=2)
                r["end"].set(ends.get(w["endType"], ends[1]))
                r["end"].grid(row=1 + 2 * i, column=1, padx=2)
                ttk.Entry(body, textvariable=r["val"], width=5).grid(row=1 + 2 * i, column=2, padx=2)
                r["mode"].set(modes[w["target"]])
                r["mode"].grid(row=1 + 2 * i, column=3, padx=2)
                for e in range(1, 10):
                    n = tk.StringVar(value=w["enemies"].get(str(e), 0))
                    t = tk.BooleanVar(value=e in w["targets"])
                    ttk.Spinbox(body, from_=0, to=99, textvariable=n, width=4).grid(row=1 + 2 * i, column=3 + e)
                    ttk.Checkbutton(body, text="target", variable=t).grid(row=2 + 2 * i, column=3 + e)
                    r["n"].append(n)
                    r["t"].append(t)
                rows.append(r)
            bb = ttk.Frame(body)
            bb.grid(row=2 + 2 * len(waves), column=0, columnspan=13, sticky="ew", pady=(10, 0))
            ttk.Button(bb, text="Add wave", command=lambda: (read(), waves.append(copy.deepcopy(waves[-1])),
                                                             draw())).pack(side="left")
            ttk.Button(bb, text="Remove last wave", command=lambda: (read(), len(waves) > 1 and waves.pop(),
                                                                     draw())).pack(side="left", padx=6)
            ttk.Button(bb, text="Game's own waves", command=lambda: (waves.clear(), waves.extend(
                copy.deepcopy(base["waves"])), draw())).pack(side="left")
            ttk.Button(bb, text="OK", command=ok).pack(side="right")
            ttk.Button(bb, text="Cancel", command=win.destroy).pack(side="right", padx=6)
            ttk.Label(body, foreground="#555", justify="left", text=(
                "Kill count: Value = kills needed to move on (the game's Survival: 4, 4, 7). Targets destroyed: "
                "Value = how many targets.\nBoss destroyed: Value 1. 'One ticked = random boss' is how the "
                "Boss mission picks a random boss each wave. (empty) enemies need a suit on the main tab first."
            )).grid(row=3 + 2 * len(waves), column=0, columnspan=13, sticky="w", pady=(6, 0))

        def read():
            inv_end = {v: k for k, v in ends.items()}
            inv_mode = {v: k for k, v in modes.items()}
            for w, r in zip(waves, rows):
                w["endType"] = inv_end[r["end"].get()]
                w["endVal"] = whole(r["val"].get(), "Wave value", 0)
                w["target"] = inv_mode[r["mode"].get()]
                w["enemies"] = {str(e): whole(n.get(), "Enemy count", 0)
                                for e, n in enumerate(r["n"], 1) if n.get().strip() not in ("", "0")}
                w["targets"] = [e for e, t in enumerate(r["t"], 1) if t.get()] if w["target"] != "none" else []

        def ok():
            try:
                read()
                for i, w in enumerate(waves, 1):
                    if not w["enemies"]:
                        raise ValueError(f"Wave {i} spawns nobody")
                    if w["target"] != "none" and not w["targets"]:
                        raise ValueError(f"Wave {i}: tick the target enemies")
                    for e in w["enemies"]:
                        k = int(e) + 2
                        if not base["slots"][k] and str(k) not in self.pve_ev().get("suits", {}):
                            raise ValueError(f"Wave {i}: Enemy {e} has no suit yet (set one on the main tab)")
            except ValueError as err:
                messagebox.showerror(TITLE, str(err), parent=win)
                return
            pv = self.ev.setdefault("pve", {"rankingUpload": 0})
            ms = pv.setdefault("missions", {})
            m = ms.setdefault(str(code), {})
            if waves == base["waves"]:
                m.pop("waves", None)
                if not any(not k.startswith("_") for k in m):
                    ms.pop(str(code))
            else:
                m["waves"] = waves
            win.destroy()
            self.pve_fill()

        draw()

    def pve_reset(self):
        if self.pve_code is None:
            return
        self.ev.get("pve", {}).get("missions", {}).pop(str(self.pve_code), None)
        self.pve_fill()
        self.status["text"] = "Mission back to the game's own (not saved yet)"

    # ---------- data <-> fields ----------

    def read_slots(self):
        """[(slot, table, row in events)] in RNDMAP order (slot = the client's blk = the server's banner index)."""
        from . import rotation as R
        cpk = base64.b64decode(json.load(open(capture(), encoding="utf-8"))["downloadData"])
        gp = R.get_file(cpk, "gacha_param.bin")
        self.step_art = {t: E.step_images(gp, t) for t in E.BANNER_TABLES}
        order = [r[0] for r in E.table_rows(gp, "RNDMAP") if r[0]]
        out = []
        for slot, t in enumerate(order):
            for i in range(len(self.ev["banners"].get(t, []))):
                out.append((slot, t, i))
        return out

    def load_fields(self):
        s, g, h, lm = self.ev["startDash"], self.ev["gboDays"], self.ev["hangar"], self.ev["limitedMissions"]
        self.sd_on.set(bool(s["on"]))
        self.v["sd_days"].set(s["days"])
        for k in ("dp", "exp", "cp", "containers"):
            self.v["sd_" + k].set(mult(s[k]))
        self.v["sd_missions"].set(s["missions"])
        self.hg_on.set(h["on"])
        self.v["hg_end"].set(h["end"])
        self.v["gd_start"].set(g["start"])
        self.v["gd_end"].set(g["end"])
        for k in ("dp", "exp", "cp"):
            self.v["gd_" + k].set(mult(g[k]))
        self.v["lm_set"].set(lm["set"])
        self.v["lm_start"].set(lm["start"])
        self.v["lm_end"].set(lm["end"])
        self.fill_tree()
        self.pve_load()
        for x in self.extensions:
            x.load()

    def read_fields(self):
        """Campaign fields -> self.ev (ValueError with a message on bad input)."""
        s = self.ev["startDash"]
        s["on"] = 1 if self.sd_on.get() else 0
        s["days"] = whole(self.v["sd_days"].get(), "Start Dash days", 1)
        for k, n in (("dp", "DP"), ("exp", "EXP"), ("cp", "CP"), ("containers", "Containers")):
            s[k] = pct(self.v["sd_" + k].get(), "Start Dash " + n)
        s["missions"] = whole(self.v["sd_missions"].get(), "Start Dash daily missions", 1)
        self.ev["hangar"] = {"on": self.hg_on.get(), "end": self.v["hg_end"].get().strip()}
        g = self.ev["gboDays"]
        g["start"], g["end"] = self.v["gd_start"].get().strip(), self.v["gd_end"].get().strip()
        for k, n in (("dp", "DP"), ("exp", "EXP"), ("cp", "CP")):
            g[k] = pct(self.v["gd_" + k].get(), "Bonus Days " + n)
        self.ev["limitedMissions"] = {"set": whole(self.v["lm_set"].get(), "Limited Missions set", 1),
                                      "start": self.v["lm_start"].get().strip(),
                                      "end": self.v["lm_end"].get().strip()}
        self.pve_commit(strict=True)
        for x in self.extensions:
            x.read()

    def fill_tree(self):
        sel = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        now = jst_now()
        for k, (slot, t, i) in enumerate(self.slots):
            e = self.ev["banners"][t][i]
            try:
                a, b = E.parse_date(e["firstday"]), E.parse_date(e["lastday"])
                st = "live" if a <= now < b else "upcoming" if now < a else "ended"
            except ValueError:
                st = "bad date"
            kind = E.SLOT_TYPES[slot] if slot < len(E.SLOT_TYPES) else "never shown"
            self.tree.insert("", "end", iid=str(k), values=(slot, kind, t, e["uid"], e["firstday"], e["lastday"],
                                                            e["banner"] or "-", e["price"], e["price10"], st))
        if sel and self.tree.exists(sel[0]):
            self.tree.selection_set(sel[0])

    def current(self):
        sel = self.tree.selection()
        if not sel:
            return None
        slot, t, i = self.slots[int(sel[0])]
        return self.ev["banners"][t][i]

    def current_table(self):
        sel = self.tree.selection()
        return self.slots[int(sel[0])][1] if sel else None

    def art_list(self):
        """Images the selected banner shows: its own, then its steps' (after stepArt swaps)."""
        e, t = self.current(), self.current_table()
        if not e:
            return []
        swap = self.ev.get("stepArt", {}).get(t, {})
        out = [e["banner"]] if e["banner"] else []
        for x in self.step_art.get(t, []):
            x = swap.get(x, x)
            if x not in out:
                out.append(x)
        return out

    def pick_banner(self):
        e = self.current()
        if e:
            for c in E.BANNER_COLS:
                self.b[c].set(e[c])
            arts = self.art_list()
            self.art_pick["values"] = arts
            self.art_pick.set(arts[0] if arts else "")

    def apply_banner(self):
        e = self.current()
        if not e:
            messagebox.showinfo(TITLE, "Pick a banner in the list first.")
            return
        new = {c: self.b[c].get().strip() for c in E.BANNER_COLS}
        try:
            for c in ("firstday", "lastday", "displaylastday"):
                E.parse_date(new[c])
            if E.parse_date(new["lastday"]) <= E.parse_date(new["firstday"]):
                raise ValueError("The banner ends before it starts.")
            new["price"] = whole(new["price"], "1 pull")
            new["price10"] = whole(new["price10"], "10 pulls")
            if new["banner"] and not new["banner"].startswith("camp_"):
                raise ValueError("Image must look like camp_0005 (or be empty).")
        except ValueError as err:
            messagebox.showerror(TITLE, str(err))
            return
        e.update(new)
        self.fill_tree()
        self.status["text"] = "Banner changed (not saved yet)"

    def fill_gbo_days(self):
        a, b = next_gbo_days(jst_now())
        self.v["gd_start"].set(fmt(a))
        self.v["gd_end"].set(fmt(b))

    # ---------- banner art ----------

    def art_path(self, name, loose=True):
        rel = f"ui/icon/MON/MON_{name}_US.gbo"
        return os.path.join(gamecpk.GAME_DIR, gamecpk.OVERRIDE, rel) if loose else rel

    def picked_art(self):
        name = self.art_pick.get()
        if not name:
            messagebox.showinfo(TITLE, "Pick a banner that has an image (give it one in the Image field first).")
        return name

    def preview(self):
        name = self.picked_art()
        if not name:
            return
        try:
            from . import iconfile
            data = iconfile.xor(gamecpk.read(self.art_path(name, False)), iconfile.load_key())
            if data[:4] == b"DDS ":
                self.root.config(cursor="watch")
                self.root.update()
                data = iconfile.dds_to_png(data, 2)
                half = False
            else:
                half = True
        except (OSError, KeyError, AssertionError, ImportError, ValueError) as err:
            messagebox.showerror(TITLE, f"Could not read {name}: {err}")
            return
        finally:
            self.root.config(cursor="")
        w = tk.Toplevel(self.root)
        src = "your art (upsteam002)" if os.path.isfile(self.art_path(name)) else "game.cpk"
        w.title(f"{name} - {src}")
        img = tk.PhotoImage(data=base64.b64encode(data).decode())
        if half:
            img = img.subsample(2)
        lbl = ttk.Label(w, image=img)
        lbl.image = img
        lbl.pack()

    def set_art(self):
        name = self.picked_art()
        if not name:
            return
        src = filedialog.askopenfilename(title="1280x720 image",
                                         filetypes=[("PNG or DDS image", "*.png *.dds"), ("All files", "*.*")])
        if not src:
            return
        import struct
        from . import iconfile
        data = open(src, "rb").read()
        if data[:8] == b"\x89PNG\r\n\x1a\n":
            w, h = struct.unpack(">II", data[16:24])
        elif data[:4] == b"DDS ":
            w, h, cc = iconfile.dds_info(data)
            if cc not in (b"DXT1", b"DXT5"):
                if not messagebox.askyesno(TITLE, f"This DDS is {cc.decode('latin1')}; the game's own banners are "
                                                  "DXT1 and this window can only preview DXT1/DXT5. Use it anyway?"):
                    return
        else:
            messagebox.showerror(TITLE, "That file is not a PNG or DDS image.")
            return
        if (w, h) != (1280, 720) and not messagebox.askyesno(TITLE, f"The image is {w}x{h}, banners are 1280x720. "
                                                                    "Use it anyway?"):
            return
        dst = self.art_path(name)
        if os.path.isfile(dst) and not messagebox.askyesno(TITLE, f"Replace your existing art for {name}?"):
            return
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        with open(dst + ".tmp", "wb") as f:
            f.write(iconfile.xor(data, iconfile.load_key()))
        os.replace(dst + ".tmp", dst)
        messagebox.showinfo(TITLE, f"Written to\n{dst}\n\nThe game shows it after a restart. Other players need the "
                                   "same file in their upsteam002 folder.")

    def remove_art(self):
        name = self.picked_art()
        if not name:
            return
        if not os.path.isfile(self.art_path(name)):
            messagebox.showinfo(TITLE, f"{name} has no art of yours (it uses the game's).")
            return
        if messagebox.askyesno(TITLE, f"Delete your art for {name}? The game's own image comes back."):
            os.remove(self.art_path(name))

    def swap_step_art(self):
        t, old, new = self.current_table(), self.art_pick.get(), self.swap_to.get().strip()
        if not t or not E.step_table(t):
            messagebox.showinfo(TITLE, "Only step-up banners have step images. For the others use the Image field.")
            return
        if not new.startswith("camp_") or len(new) != 9 or not new[5:].isdigit():
            messagebox.showerror(TITLE, "Enter the new image as camp_NNNN, e.g. camp_0040.")
            return
        swap = self.ev.setdefault("stepArt", {}).setdefault(t, {})
        originals = [k for k in self.step_art.get(t, []) if swap.get(k, k) == old]
        if not originals:
            messagebox.showinfo(TITLE, f"{old} is the banner's own image, not a step image: use the Image field.")
            return
        for k in originals:
            if new == k:
                swap.pop(k, None)
            else:
                swap[k] = new
        if not swap:
            self.ev["stepArt"].pop(t)
        if not self.ev["stepArt"]:
            self.ev.pop("stepArt")
        self.pick_banner()
        self.art_pick.set(new)
        self.status["text"] = "Step image changed (not saved yet)"

    # ---------- save ----------

    def save(self):
        if self.building:
            return
        try:
            self.read_fields()
            E.validate(self.ev)
        except ValueError as err:
            messagebox.showerror(TITLE, str(err))
            return
        # The build takes about a minute: run it on a thread so the window keeps responding, then finish here.
        import threading
        ev = copy.deepcopy(self.ev)
        result = {}

        def work():
            try:
                from . import rotation as R
                fx = os.path.join(ROOT, "fixtures")
                os.makedirs(fx, exist_ok=True)
                tmp_ev = E.EVENTS + ".building"
                E.save(ev, tmp_ev)  # build from a copy; events.json is only replaced once the patch is written
                tmp = os.path.join(fx, OUT_PATCH + ".building")
                R.main(capture(), tmp, events=tmp_ev)
                os.replace(tmp, os.path.join(fx, OUT_PATCH))
                os.replace(tmp_ev, E.EVENTS)
                result["prices"] = self.write_gacha_prices(ev)
            except (Exception, SystemExit) as err:  # the builders exit on bad specs: show it, keep the window open
                result["error"] = err
                for p in (E.EVENTS + ".building", os.path.join(ROOT, "fixtures", OUT_PATCH + ".building")):
                    if os.path.exists(p):
                        os.remove(p)

        self.building = True
        self.save_btn.state(["disabled"])
        self.revert_btn.state(["disabled"])
        self.status["text"] = "Building the data patch (about a minute)..."
        self.root.config(cursor="watch")
        t = threading.Thread(target=work, daemon=True)
        t.start()

        def poll():
            if t.is_alive():
                self.root.after(300, poll)
                return
            self.building = False
            self.save_btn.state(["!disabled"])
            self.revert_btn.state(["!disabled"])
            self.root.config(cursor="")
            if "error" in result:
                self.status["text"] = "Saving failed"
                messagebox.showerror(TITLE, f"Saving failed (nothing was changed): {result['error']}")
                return
            self.finish_save(ev, result["prices"])

        self.root.after(300, poll)

    def finish_save(self, ev, prices):
        restart = self.point_config(prices)
        self.saved = copy.deepcopy(ev)
        self.status["text"] = "Saved " + datetime.now().strftime("%H:%M:%S")
        msg = "Saved. Players get the changes at their next login."
        if restart:
            msg += "\n\nconfig.json was updated: restart the server once for it to use the new files."
        messagebox.showinfo(TITLE, msg)

    def write_gacha_prices(self, ev=None):
        """Server-side prices per slot. Returns True when they differ from the built-in gacha.json."""
        ev = ev or self.ev
        g = json.load(open(os.path.join(ROOT, "srv", "gacha.json"), encoding="utf-8"))
        changed = False
        for slot, t, i in self.slots:
            if i or slot >= len(g["banners"]):
                continue
            e = ev["banners"][t][0]
            b = g["banners"][slot]
            if (b["price"], b["price10"]) != (e["price"], e["price10"]):
                b["price"], b["price10"] = e["price"], e["price10"]
                changed = True
        path = os.path.join(ROOT, OUT_GACHA)
        if changed:
            with open(path + ".tmp", "w", encoding="utf-8") as f:
                json.dump(g, f, ensure_ascii=False, separators=(",", ":"))
            os.replace(path + ".tmp", path)
        return changed

    def point_config(self, prices):
        """config.json: dataDownload -> our patch, gachaFile -> our prices (or back to built-in). True if changed."""
        c = json.load(open(CONFIG, encoding="utf-8"))
        want = {"dataDownload": OUT_PATCH}
        if prices:
            want["gachaFile"] = OUT_GACHA
        elif c.get("gachaFile") == OUT_GACHA:  # only undo our own setting, never a gachaFile set by hand
            want["gachaFile"] = ""
        if all(c.get(k, "") == v for k, v in want.items()):
            return False
        c.update(want)
        with open(CONFIG + ".tmp", "w", encoding="utf-8") as f:
            json.dump(c, f, indent=2)
        os.replace(CONFIG + ".tmp", CONFIG)
        return True

    def notes(self):
        messagebox.showinfo(TITLE, NOTES)

    def revert(self):
        if messagebox.askyesno(TITLE, "Undo every change since the last save?"):
            self.ev = copy.deepcopy(self.saved)
            self.load_fields()
            self.status["text"] = ""

    def close(self):
        if self.building:
            messagebox.showinfo(TITLE, "The data patch is still being built. Close the window when Save is done.")
            return
        try:
            self.read_fields()
        except ValueError:
            pass
        if self.ev != self.saved and not messagebox.askyesno(TITLE, "Close without saving your changes?"):
            return
        self.root.destroy()


def main():
    root = tk.Tk()
    try:
        App(root)
    except (OSError, ValueError, KeyError) as err:
        root.withdraw()
        messagebox.showerror(TITLE, f"Could not start: {err}")
        return
    root.mainloop()


if __name__ == "__main__":
    main()
