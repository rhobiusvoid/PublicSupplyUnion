"""legacy_tk.py - one window for everything the server and the data patch let us change.

    python tools/legacy_tk.py

Tabs that edit tools/events.json (the data patch players get at login; Save at the bottom rebuilds it):
  Campaigns, Banners, Battle Simulator   the events editor (events_model.py)
  Situation Battles                      custom situations (situations.py): rule, common stats, teams of suits
  Quick Events                           Limited / Special / Situation Battles in a Quick slot for a whole day
  Unit Changes                           per-suit table edits (cost, HP, shop fields, ...; events_build.apply_units)
  Skill Tuning                           any skill's or custom part's trigger and effects (perk_param; skillTuning)
  Shop & DLC                             everything in the DP shop, MS refusal list, announcers, sound packs
Tabs with their own Save button (separate files, read by the running server):
  Login Gifts   gifts.json: reward box items every player gets once (read at every login, no restart)
  Saves         a stored player save (tokens, DP, RT); only while that player is offline
  Server        config.json (needs a server restart) and maintenance.json (read per request)

Save at the bottom writes events.json, builds the data patch from srv/fixtures/datadownload.json into
fixtures/datadownload_events.json and points config.json at it. Players get it at their next login.
"""
import copy
import json
import os
import re
import sys
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

from .workspace import TOOLS as HERE  # the workspace's tools folder (events.json, data files)
from .workspace import ROOT
from . import events_build as E  # noqa: E402
from . import events_model as G  # noqa: E402

TITLE = "Editing suite (legacy)"
GRAY = "#555"
WARN = "#a40"

# unit_param LEVEL columns with English names (射撃/格闘補正 hold 100 + the strength the game shows)
LEVEL_NAMES = {"HP": "HP", "耐実弾装甲": "Ballistic resist", "耐ビーム装甲": "Beam resist", "耐格闘装甲": "Melee resist",
               "射撃補正": "Ranged strength", "格闘補正": "Melee strength", "スラスター最大値": "Thrusters",
               "走り速度": "Walk speed", "コスト": "Cost", "リスポーン時間": "Respawn time",
               "購入DP値": "DP price", "購入リサイクルポイント値": "RP price", "DP交換可能階級": "DP shop rank",
               "DP交換可能階級レベル": "DP shop rank level", "レアリティ": "Rarity", "年": "Sale year", "月": "Sale month",
               "日": "Sale day", "フラグ": "Shop flags (1 = DP shop)"}
UNIQUE_NAMES = {"出典タイトル": "Series", "所属": "Faction"}
STRENGTH = ("射撃補正", "格闘補正")
# unit_param column names in English (rough). （地上）/（宇宙） suffixes are added by en_col().
LEVEL_EXTRA = {"ユニットコード": "Unit", "レベル": "Level", "必要強化P": "Enhancement points needed",
               "近距離": "Short range rating", "中距離": "Mid range rating", "遠距離": "Long range rating",
               "強化可能階級": "Enhancement rank needed", "強化可能階級レベル": "Enhancement rank level needed",
               "強化解禁": "Enhancement unlocked", "最大強化P": "Max enhancement points", "強化補足情報": "Enhancement note",
               "購入リサイクルポイント値": "RP price"}
UNIQUE_EN = {
    "ユニットコード": "Unit code", "ユニット名ランゲージコード": "Name text key", "機体説明ランゲージコード": "Description text key",
    "出典タイトル": "Series", "所属": "Faction", "ユニットタイプ": "Unit type", "接触タイプ": "Contact type",
    "アクション": "Action set", "MSタイプ": "MS type", "頭頂高": "Height (m)", "ホバータイプ": "Hover type",
    "被カウンター不可": "Can't be countered", "半径": "Hit radius", "高さ": "Hit height", "胴回り率": "Torso size ratio",
    "巨大パーツ": "Giant parts", "地上適正": "Can sortie on ground", "宇宙適正": "Can sortie in space",
    "名前オーダー": "Name sort order", "変形後のユニット番号": "Transformed unit no.", "変形後のユニットか？": "Is a transformed form",
    "回復量": "Thruster recovery", "オーバーヒート時間": "Overheat time", "ダッシュ開始": "Thruster cost: boost start",
    "ダッシュ中": "Thruster cost: boosting", "ジャンプ": "Thruster cost: jump", "再ジャンプ": "Thruster cost: re-jump",
    "強制停止": "Thruster cost: hard stop", "離陸": "Thruster cost: take-off", "空中再噴射": "Thruster cost: air re-boost",
    "噴射中": "Thruster cost: hovering", "ドッキング可否": "Can dock", "搭乗距離": "Boarding distance",
    "ターゲットオフセット": "Target offset", "ターゲット補正閾値距離": "Target assist start distance",
    "ターゲット補正後距離": "Target assist distance", "足の上限界角度": "Leg angle limit (up)",
    "足の下限界角度": "Leg angle limit (down)", "足の奥行": "Leg depth", "足のスケール": "Leg scale",
    "歩き速度": "Walk speed", "歩き基準速度": "Walk base speed", "歩き加速フレーム": "Walk acceleration frames",
    "歩き制動フレーム": "Walk braking frames", "歩き登坂可能角度": "Walk max slope", "歩き登坂可能段差": "Walk max step",
    "走り基準速度": "Run base speed", "走り加速フレーム": "Run acceleration frames", "走り制動フレーム": "Run braking frames",
    "格闘制動フレーム": "Melee braking frames", "走り登坂可能角度": "Run max slope", "走り登坂可能段差": "Run max step",
    "速度補正前": "Speed factor forward", "速度補正後": "Speed factor backward", "速度補正横": "Speed factor sideways",
    "慣性レート": "Inertia rate", "ダッシュ速度": "Boost speed (HSM)", "ダッシュ加速フレーム": "Boost acceleration frames",
    "ダッシュ制動フレーム": "Boost braking frames", "ダッシュ最小継続フレーム": "Boost minimum frames",
    "ダッシュ後硬直フレーム": "Stiffness after boost (frames)", "ダッシュ登坂可能角度": "Boost max slope",
    "ダッシュ登坂可能段差": "Boost max step", "ジャンプチャージキャンセルフレーム": "Jump charge cancel frames",
    "ジャンプチャージ最小フレーム": "Jump charge min frames", "ジャンプチャージ最大フレーム": "Jump charge max frames",
    "ジャンプ上昇フレーム": "Jump rise frames", "ジャンプ滞空フレーム": "Jump hang frames", "ジャンプ上昇速度": "Jump rise speed",
    "ジャンプ上昇加速フレーム": "Jump rise acceleration frames", "ジャンプ下降速度": "Jump fall speed",
    "ジャンプ下降加速フレーム": "Jump fall acceleration frames", "ジャンプ移動速度": "Jump move speed",
    "ジャンプ急下降速度": "Jump fast-fall speed", "空中移動速度": "Air move speed", "空中移動加速フレーム": "Air move acceleration frames",
    "空中移動制動フレーム": "Air move braking frames", "空中移動補間レート": "Air move blend rate", "空中上昇速度": "Air rise speed",
    "空中上昇加速フレーム": "Air rise acceleration frames", "空中上昇制動フレーム": "Air rise braking frames",
    "空中下降速度": "Air fall speed", "空中下降加速フレーム": "Air fall acceleration frames", "空中下降制動フレーム": "Air fall braking frames",
    "空中上昇ダッシュ速度": "Air rising boost speed", "空中上昇ダッシュ加速フレーム": "Air rising boost acceleration frames",
    "空中下降ダッシュ速度": "Air diving boost speed", "空中下降ダッシュ加速フレーム": "Air diving boost acceleration frames",
    "空中と見なす高さ": "Height that counts as airborne", "着地制動フレーム": "Landing braking frames",
    "着地硬直フレーム": "Landing stiffness frames", "緊急回避タイプ": "Evasion type", "緊急回避速度": "Evasion speed",
    "緊急回避制動開始フレーム": "Evasion braking start frame", "緊急回避制動フレーム": "Evasion braking frames",
    "緊急回避キャンセルフレーム": "Evasion cancel frame", "後ろ緊急回避開始角度": "Back-evasion start angle",
    "後ろ緊急回避切替角度": "Back-evasion switch angle", "後ろ緊急回避切替フレーム": "Back-evasion switch frames",
    "通常旋回速度": "Turn speed", "しゃがみ旋回速度": "Crouching turn speed", "伏せ旋回速度": "Prone turn speed",
    "狙撃旋回速度": "Sniping turn speed", "停止旋回に移行する角度": "Angle for a standing turn", "停止旋回フレーム": "Standing turn frames",
    "旋回フレーム": "Turn frames", "急旋回フレーム": "Quick turn frames", "よろけ移動速度": "Stagger move speed",
    "よろけ移動フレーム": "Stagger move frames", "吹き飛び初速": "Knockdown launch speed", "吹き飛び速度": "Knockdown speed",
    "吹き飛び加速フレーム": "Knockdown acceleration frames", "吹き飛び制動フレーム": "Knockdown braking frames",
    "吹き飛び時間": "Knockdown time", "挌闘ダッシュ速度": "Melee lunge speed", "挌闘ダッシュ加速フレーム": "Melee lunge acceleration frames",
    "挌闘ダッシュ制動フレーム": "Melee lunge braking frames", "挌闘ダッシュ継続フレーム": "Melee lunge duration (frames)",
    "挌闘ダッシュ終了距離": "Melee lunge end distance", "タックル速度": "Tackle speed", "タックル加速フレーム": "Tackle acceleration frames",
    "タックル制動フレーム": "Tackle braking frames", "タックル継続フレーム": "Tackle duration (frames)",
    "爆散フレーム": "Explosion frames", "非表示フレーム": "Frames until the wreck disappears", "ロストフレーム": "Lost frames",
    "シリーズ戦指定": "Series battle tag"}


def en_col(name):
    """A unit_param column name in rough English; unknown names stay as they are."""
    import re
    m = re.fullmatch(r"(.*?)（(地上|宇宙|[１２３４５])）", name)
    base, tag = (m.group(1), m.group(2)) if m else (name, "")
    for pre, where in (("地上", "ground"), ("宇宙", "space")):  # 地上よろけ... / 宇宙吹き飛び...
        if base.startswith(pre) and base[len(pre):] in UNIQUE_EN:
            base, tag = base[len(pre):], pre
    en = LEVEL_NAMES.get(base) or LEVEL_EXTRA.get(base) or UNIQUE_EN.get(base)
    if not en:
        return name
    if tag in ("地上", "宇宙"):
        tag = "ground" if tag == "地上" else "space"
    elif tag:
        tag = "１２３４５".index(tag) + 1
    return f"{en} ({tag})" if tag else en

WEAPON_FIELDS = {"威力": "Main weapon power", "装弾数": "Magazine"}  # weapon_param LEVEL columns (situation suits)
SUIT_KEYS = {"unit", "from", "main", "melee", "stats", "skills", "parts", "meleeDamage", "rangedDamage",
             "reloadSeconds", "weapon"}
SIT_STATS = ["HP", "耐実弾装甲", "耐ビーム装甲", "耐格闘装甲", "射撃補正", "格闘補正", "スラスター最大値", "走り速度"]
GIFT_TYPES = {1: "Suit", 2: "Weapon", 3: "Custom part", 4: "Wear", 5: "Accessory", 7: "Marking", 8: "Ticket",
              12: "DP", 15: "G-Tokens", 21: "Ticket (21)", 23: "Announcer", 24: "Beauty Tickets",
              25: "Beauty Tickets (paid)"}  # 24/25: exe reward switch 0x1409a4a37 -> use_free_bt / use_paid_bt
METHODS = {13: "DLC Bonus (shows as Product Code Bonus)"}
DAYS = ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"]
SIZES = ["6v6", "5v5", "4v4", "3v3", "2v2", "1v1"]


# Shared actions (weapon_param kind 4 / category 3): every suit's built-in moves, never shown as weapons and not meant
# for the main/melee lists. Named from the owner's in-game check on Byarlant Custom (2026-12-07).
SHARED_ACTIONS = {"at_all_00_00": "Action: Tackle", "at_all_04_00": "Action: Counter",
                  "at_all_20_00": "Action: Special Counter (below 50% HP)"}


def code_of(text):
    return G.App.code_of(text)


def num(text, what, low=None, high=None, allow_float=False):
    t = str(text).strip().replace(",", "")
    try:
        v = float(t) if allow_float else int(t)
    except ValueError:
        raise ValueError(f"{what}: {text!r} is not a {'number' if allow_float else 'whole number'}")
    if allow_float and v == int(v):
        v = int(v)
    if (low is not None and v < low) or (high is not None and v > high):
        raise ValueError(f"{what} must be between {low} and {high}")
    return v


def write_json(path, data, indent=2):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=indent, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, path)


def wrap(label, pad=4):
    """Let a label wrap its text to whatever width the layout gives it (grid it with sticky "ew")."""
    label.bind("<Configure>", lambda e: e.widget.configure(wraplength=max(e.width - pad, 50)))
    return label


def wide_popdowns():
    """Open every combobox's list wide enough for its longest entry (by default it is only as wide as the box)."""
    import tkinter.font as tkfont
    if getattr(ttk.Combobox, "_wide", False):
        return
    init = ttk.Combobox.__init__

    def __init__(self, master=None, **kw):
        user = kw.pop("postcommand", None)
        init(self, master, **kw)

        def post(cb=self):
            if user:
                user()
            vals = cb.cget("values")
            if isinstance(vals, str):
                vals = cb.tk.splitlist(vals)
            longest = max((str(v) for v in vals), key=len, default="")
            font = tkfont.nametofont("TkTextFont")
            need = font.measure(longest + "    ") + 24  # text + scrollbar
            room = cb.winfo_screenwidth() - cb.winfo_rootx() - 8
            extra = max(0, min(need, room) - cb.winfo_width())
            ttk.Style(cb).configure("TCombobox", postoffset=(0, 0, extra, 0))

        self.configure(postcommand=post)

    ttk.Combobox.__init__ = __init__
    ttk.Combobox._wide = True


def note(parent, text, row, col=0, span=6, color=GRAY):
    ttk.Label(parent, text=text, foreground=color, justify="left").grid(
        row=row, column=col, columnspan=span, sticky="w", pady=(6, 0))


# ---------------------------------------------------------------- game data with English names

class Names:
    """Codes and English names from the base patch and the game's text (the Battle Simulator tab's PveData)."""

    def __init__(self, P, base):
        import base64
        from . import rotation as R
        self.P = P
        self.text = P.text
        cpk = base64.b64decode(json.load(open(base, encoding="utf-8"))["downloadData"])
        up = R.get_file(cpk, "unit_param.bin")
        self.unit_rows = [r[0] for r in E.table_rows(up, "UNIQUE")]
        self.level_cols = [c for c in E.table_header(up, "LEVEL") if c and not c.isdigit()]
        self.unique_cols = [c for c in E.table_header(up, "UNIQUE") if c]
        self.unique_header = E.table_header(up, "UNIQUE")
        self.unique_table = E.table_rows(up, "UNIQUE")
        lh = E.table_header(up, "LEVEL")
        self.lh = lh
        self.skill_cols = [h for h in lh[:lh.index("近距離")] if h.isdigit()]  # skill slots: 17-24 Enhancement, 25+ hidden
        self.level_rows = {(r[0], r[1]): r for r in E.table_rows(up, "LEVEL")}  # (unit row, level) -> row
        sk = R.get_file(cpk, "skill_param.bin")
        self.skill_rows = [r[0] for r in E.table_rows(sk, "UNIQUE")]  # skill id (row) -> code
        self.skills = [c for c in self.skill_rows if isinstance(c, str) and c not in ("-", "")]
        self.skill_index = {c: i for i, c in enumerate(self.skill_rows) if isinstance(c, str)}
        pk = E.table_rows(R.get_file(cpk, "perk_param.bin"), "UNIQUE")
        self.skill_effects = []  # skill id -> [(perk effect id, value)]
        for r in E.table_rows(sk, "UNIQUE"):
            p = pk[r[2]] if isinstance(r[2], int) and 0 <= r[2] < len(pk) else None
            self.skill_effects.append([(p[6 + 2 * j], p[7 + 2 * j]) for j in range(16) if p[6 + 2 * j]] if p else [])
        wp = R.get_file(cpk, "weapon_param.bin")
        wcodes = [r[0] for r in E.table_rows(wp, "UNIQUE")]
        wlh = E.table_header(wp, "LEVEL")
        self.weapon_lv = {}  # code -> {level: (power, magazine)}
        for r in E.table_rows(wp, "LEVEL"):
            if 0 <= r[0] < len(wcodes):
                self.weapon_lv.setdefault(wcodes[r[0]], {})[r[1]] = (r[wlh.index("威力")], r[wlh.index("装弾数")])
        we = R.get_file(cpk, "weapon_equip_param.bin")
        self.equip = {}  # unit row -> {"main": [...], "melee": [...], "all": [...]} (weapon codes)
        for tb, key in (("MAIN", "main"), ("INFIGHT", "melee"), ("UNIQUE", "all")):
            h = E.table_header(we, tb)
            cols = [i for i, x in enumerate(h) if x and not x.startswith(("装備可能", "リンク", "ユニット"))]
            for r in E.table_rows(we, tb):
                self.equip.setdefault(r[0], {})[key] = [wcodes[r[i]] for i in cols if 0 < r[i] < len(wcodes)]
        self.wcodes = wcodes
        self.equip_raw = {}  # unit row -> {"main": [[code, lv]], "melee": [[code, lv]], "all": [[code, lv, link]]}
        for tb, key, width in (("MAIN", "main", 2), ("INFIGHT", "melee", 2), ("UNIQUE", "all", 3)):
            for r in E.table_rows(we, tb):
                ents = []
                for k in range((len(r) - 1) // width):
                    w = r[1 + width * k]
                    if 0 < w < len(wcodes):
                        e = [wcodes[w], r[2 + width * k]]
                        if width == 3:
                            ln = r[3 + width * k]
                            e.append(wcodes[ln] if 0 < ln < len(wcodes) else "")
                        ents.append(e)
                self.equip_raw.setdefault(r[0], {})[key] = ents
        self.all_weapons = sorted(c for c in wcodes if c not in ("-", "") and isinstance(c, str))
        self.all_main = sorted({w for e in self.equip.values() for w in e.get("main", [])})
        self.all_melee = sorted({w for e in self.equip.values() for w in e.get("melee", [])})
        cp = R.get_file(cpk, "custom_parts_param.bin")
        self.parts = {}  # (no, lv) -> name
        for r in E.table_rows(cp, "UNIQUE"):
            if r[0] and r[2] not in ("-", ""):
                n = self.text.get(r[3], "")
                self.parts[(r[0], r[1])] = n if n not in ("", "?") else r[2]
        sp = R.get_file(cpk, "situation_battle_param.bin")
        self.situ = E.table_rows(sp, "SITUDEF")
        self.bases = sorted({r[1] for r in self.situ if r[1]} | {r[14] for r in self.situ if r[14]})
        self.avatars = sorted({r[c] for r in self.situ for c in list(range(3, 14, 2)) + list(range(16, 27, 2))
                               if isinstance(r[c], str) and r[c].startswith("ava")})

    def unit(self, code):
        return self.P.unit_label(code)

    def units(self):
        return [self.P.unit_label(u) for u in self.P.units()]

    def unit_by_row(self, no):
        return self.P.unit_label(self.unit_rows[no]) if 0 <= no < len(self.unit_rows) else str(no)

    def skill(self, code):
        fam, _, lv = code.rpartition("_")
        n = self.text.get("$skill_" + fam)
        return f"{n} Lv{int(lv)} [{code}]" if n and lv.isdigit() else code

    def skill_labels(self):
        return sorted((self.skill(c) for c in self.skills), key=str.lower)

    def part(self, no, lv):
        return f"{self.parts.get((no, lv), 'part ' + str(no))} Lv{lv} [{no}:{lv}]"

    def part_labels(self):
        return sorted((self.part(no, lv) for no, lv in self.parts), key=str.lower)

    def situation(self, sid):
        n = self.text.get(f"$uib_situationbattle_{sid:03d}", "")
        return f"{sid} {n}".strip()

    def situation_ids(self):
        return [r[0] for r in self.situ]

    def weapons(self, unit, melee, any_weapon=False):
        """A suit's own weapon choices, or (any_weapon) every main / melee weapon any suit can equip, by name."""
        if any_weapon:
            ws = self.all_melee if melee else self.all_main
            return sorted((self.weapon(w) for w in ws), key=lambda x: (x.startswith("("), x.lower()))
        return [self.weapon(w) for w in self.P.weapon_choices(unit, melee)]

    def weapon(self, code):
        """'Name [code]'; weapons without English text (bosses) say so."""
        n = self.P.weapon_label(code)
        if n != code:
            return n
        if code in SHARED_ACTIONS:
            return f"{SHARED_ACTIONS[code]} [{code}]"
        if code.startswith("at_all_20_"):
            return f"Action: Special Counter (variant) [{code}]"
        if code.startswith("at_all_"):
            return f"Action: shared move [{code}]"
        return f"(no English name) [{code}]"

    def row_of(self, code):
        return self.unit_rows.index(code)

    def skill_by_id(self, i):
        """A skill id as shown; skills without a name (boss mechanics, base handling) show their id and effects."""
        if not i or not 0 <= i < len(self.skill_rows):
            return ""
        c = self.skill_rows[i]
        if isinstance(c, str) and c not in ("-", ""):
            return self.skill(c)
        eff = "; ".join(f"{effect_name(e, 200)} = {v}" for e, v in self.skill_effects[i])
        return f"(unnamed) [{i}] {eff}" if eff else f"(unnamed, no effects) [{i}]"


_EFFECTS = None


def effect_name(e, width=48):
    """Perk effect id -> short name from perk_effects.json (the effect catalogue), or the bare id."""
    global _EFFECTS
    if _EFFECTS is None:
        try:
            _EFFECTS = json.load(open(os.path.join(HERE, "perk_effects.json"),
                                      encoding="utf-8"))["effects"]
        except (OSError, ValueError, KeyError):
            _EFFECTS = {}
    n = _EFFECTS.get(str(e), {}).get("name", "")
    if not n:
        return str(e)
    n = n if len(n) <= width else n[:width - 1] + "…"
    return f"{n} [{e}]"


_NAMES = {}


def names_for(app):
    """One Names per window (building it parses the big tables)."""
    if id(app) not in _NAMES:
        _NAMES[id(app)] = Names(app.P, G.capture())
    return _NAMES[id(app)]


def part_of(text):
    """'Name Lv4 [24:4]' or '24:4' -> [24, 4]."""
    t = code_of(text)
    no, _, lv = t.partition(":")
    return [num(no, "custom part number", 1), num(lv or "1", "custom part level", 1)]


class PickList:
    """A listbox of codes with a combobox to add from and a Remove button."""

    def __init__(self, parent, choices, label, width=46, height=4):
        self.f = ttk.Frame(parent)
        self.lb = tk.Listbox(self.f, height=height, width=width, exportselection=False)
        self.lb.grid(row=0, column=0, columnspan=3, sticky="ew")
        self.cb = ttk.Combobox(self.f, values=choices, width=width - 12, height=25)
        self.cb.grid(row=1, column=0, sticky="w", pady=(2, 0))
        ttk.Button(self.f, text="Add", width=6, command=self.add).grid(row=1, column=1, padx=2, pady=(2, 0))
        ttk.Button(self.f, text="Remove", width=8, command=self.remove).grid(row=1, column=2, pady=(2, 0))
        self.label = label

    def grid(self, **kw):
        self.f.grid(**kw)
        return self

    def set(self, labels):
        self.lb.delete(0, "end")
        for x in labels:
            self.lb.insert("end", x)

    def get(self):
        return list(self.lb.get(0, "end"))

    def add(self):
        t = self.cb.get().strip()
        if t and t not in self.get():
            self.lb.insert("end", t)
        self.cb.set("")

    def remove(self):
        for i in reversed(self.lb.curselection()):
            self.lb.delete(i)


class StatGrid:
    """Entries for SIT_STATS; blank = not set. Strengths are shown as the game shows them (stored + 100)."""

    def __init__(self, parent, cols=4):
        self.f = ttk.Frame(parent)
        self.v = {}
        for i, k in enumerate(SIT_STATS):
            r, c = divmod(i, cols)
            ttk.Label(self.f, text=LEVEL_NAMES[k]).grid(row=r, column=2 * c, sticky="w", padx=(0, 4), pady=1)
            self.v[k] = tk.StringVar()
            ttk.Entry(self.f, textvariable=self.v[k], width=7).grid(row=r, column=2 * c + 1, sticky="w", padx=(0, 12))

    def grid(self, **kw):
        self.f.grid(**kw)
        return self

    def set(self, stats):
        for k, var in self.v.items():
            x = stats.get(k)
            var.set("" if x is None else (x - 100 if k in STRENGTH else x))

    def get(self, what):
        out = {}
        for k, var in self.v.items():
            if var.get().strip():
                x = num(var.get(), f"{what} {LEVEL_NAMES[k]}", 0)
                out[k] = x + 100 if k in STRENGTH else x
        return out


# ---------------------------------------------------------------- Situation Battles

class SituationsTab:
    title = "Situation Battles"

    def tab(self, nb, app):
        self.app = app
        self.N = None
        self.cur = None
        outer = ttk.Frame(nb, padding=12)
        outer.rowconfigure(0, weight=1)
        outer.columnconfigure(0, weight=1)
        sc = Scrolled(outer)
        sc.grid(row=0, column=0, sticky="nsew")
        f = sc.body
        self.f = f
        top = ttk.Frame(f)
        top.grid(row=0, column=0, sticky="ew")
        ttk.Label(top, text="Situation").pack(side="left")
        self.pick = ttk.Combobox(top, state="readonly", width=30)
        self.pick.pack(side="left", padx=6)
        self.pick.bind("<<ComboboxSelected>>", lambda e: self.show(self.pick.current()))
        ttk.Button(top, text="New...", command=self.new).pack(side="left", padx=(8, 2))
        ttk.Button(top, text="Delete", command=self.delete).pack(side="left")

        gen = ttk.LabelFrame(f, text="Match", padding=8)
        gen.grid(row=1, column=0, sticky="ew", pady=(8, 0))
        self.v = {}
        ttk.Label(gen, text="Replaces the game's situation").grid(row=0, column=0, sticky="w")
        self.sid = ttk.Combobox(gen, width=34, height=25)
        self.sid.grid(row=0, column=1, sticky="w", padx=(4, 14))
        for i, (k, lab, w) in enumerate((("name", "Name (note only)", 16), ("minutes", "Match minutes", 5),
                                         ("level", "New unit level", 4), ("weaponLevel", "New weapon level", 4))):
            r, c = divmod(i, 2)
            ttk.Label(gen, text=lab).grid(row=1 + r, column=2 * c, sticky="w")
            self.v[k] = tk.StringVar()
            ttk.Entry(gen, textvariable=self.v[k], width=w).grid(row=1 + r, column=2 * c + 1, sticky="w", padx=(4, 14), pady=1)
        note(gen, "The match uses Simple Battle rules (free beacon spawns, bases can't be destroyed). Match minutes "
                  "apply to every Situation Battle.\nNew unit/weapon level: an unused level (80+) the suits get "
                  "copied into, so no normal suit changes.", 3, span=4)

        com = ttk.LabelFrame(f, text="Every suit gets", padding=8)
        com.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        self.common_stats = StatGrid(com).grid(row=0, column=0, columnspan=4, sticky="w")
        ttk.Label(com, text="Max boost speed (cap 250)").grid(row=1, column=0, sticky="w", pady=(4, 0))
        self.v["hsm"] = tk.StringVar()
        ttk.Entry(com, textvariable=self.v["hsm"], width=6).grid(row=1, column=1, sticky="w", pady=(4, 0))
        ttk.Label(com, text="Turning +").grid(row=1, column=2, sticky="w", pady=(4, 0))
        self.v["turn"] = tk.StringVar()
        ttk.Entry(com, textvariable=self.v["turn"], width=6).grid(row=1, column=3, sticky="w", pady=(4, 0))
        ttk.Label(com, text="Skills").grid(row=2, column=0, sticky="nw", pady=(6, 0))
        self.common_skills = PickList(com, [], "skill", width=40, height=3).grid(row=2, column=1, columnspan=1, sticky="w", pady=(6, 0))
        ttk.Label(com, text="Custom parts\n(replace the suit's part\nof the same kind)", justify="left").grid(row=2, column=2, sticky="nw", pady=(6, 0), padx=(10, 0))
        self.common_parts = PickList(com, [], "part", width=38, height=3).grid(row=2, column=3, sticky="w", pady=(6, 0))

        tf = ttk.Frame(f)
        tf.grid(row=3, column=0, sticky="nsew", pady=(8, 0))
        tf.columnconfigure(0, weight=1, uniform="team")
        tf.columnconfigure(1, weight=1, uniform="team")
        self.teams = []
        for t, name in enumerate(("Team A", "Team B")):
            lf = ttk.LabelFrame(tf, text=name, padding=6)
            lf.grid(row=0, column=t, sticky="nsew", padx=(0, 8) if t == 0 else 0)
            lf.columnconfigure(3, weight=1)
            w = {}
            ttk.Label(lf, text="Base").grid(row=0, column=0, sticky="w")
            w["base"] = ttk.Combobox(lf, width=10)
            w["base"].grid(row=0, column=1, sticky="w", padx=(4, 10))
            ttk.Label(lf, text="Pilot look").grid(row=0, column=2, sticky="w")
            w["avatar"] = ttk.Combobox(lf, width=10)
            w["avatar"].grid(row=0, column=3, sticky="w", padx=4)
            tv = ttk.Treeview(lf, columns=("suit", "weapons", "extra"), show="headings", height=6, selectmode="browse")
            for c, h, wd in (("suit", "Suit", 150), ("weapons", "Main / melee", 170), ("extra", "Changes", 110)):
                tv.heading(c, text=h)
                tv.column(c, width=wd, minwidth=60, stretch=True)
            tv.grid(row=1, column=0, columnspan=4, sticky="nsew", pady=(6, 4))
            tv.bind("<Double-1>", lambda e, t=t: self.edit_suit(t))
            w["tree"] = tv
            b = ttk.Frame(lf)
            b.grid(row=2, column=0, columnspan=4, sticky="w")
            for txt, cmd in (("Add...", self.add_suit), ("Edit...", self.edit_suit), ("Copy", self.copy_suit),
                             ("Remove", self.remove_suit), ("Up", lambda t: self.move(t, -1)), ("Down", lambda t: self.move(t, 1))):
                ttk.Button(b, text=txt, width=7, command=lambda c=cmd, t=t: c(t)).pack(side="left", padx=(0, 3))
            self.teams.append(w)
        note(f, "Up to 6 suits a team. Double-click a suit to edit it. Changes are saved with Save at the bottom "
                "(the patch is rebuilt; players get it at their next login).\nA situation only shows up in a Quick slot "
                "you give it on the Quick Events tab.", 4, span=1)
        return outer

    # ----- data

    def sits(self):
        return self.app.ev.setdefault("situations", [])

    def names(self):
        if self.N is None:
            self.N = names_for(self.app)
            skills, parts = self.N.skill_labels(), self.N.part_labels()
            self.common_skills.cb["values"] = skills
            self.common_parts.cb["values"] = parts
            self.sid["values"] = [self.N.situation(i) for i in self.N.situation_ids()]
            for w in self.teams:
                w["base"]["values"] = self.N.bases
                w["avatar"]["values"] = self.N.avatars
        return self.N

    def load(self):
        self.names()
        self.cur = None
        self.refresh_pick()
        self.show(0 if self.sits() else None)

    def refresh_pick(self):
        self.pick["values"] = [f"{s['id']} {s.get('name', '')}".strip() for s in self.sits()]

    def show(self, i):
        if self.cur is not None and i != self.cur:
            try:
                self.read()
            except ValueError as err:
                messagebox.showerror(TITLE, str(err))
                self.pick.current(self.cur)
                return
        self.cur = i
        s = self.sits()[i] if i is not None else None
        if i is not None:
            self.pick.current(i)
        else:
            self.pick.set("")
        N = self.names()
        s = s or {"id": "", "teams": [{}, {}], "common": {}}
        self.sid.set(N.situation(s["id"]) if s["id"] != "" else "")
        self.v["name"].set(s.get("name", ""))
        self.v["minutes"].set(round(s.get("rule", {}).get("secGame", 480) / 60, 2) if s["id"] != "" else "")
        self.v["level"].set(s.get("level", ""))
        self.v["weaponLevel"].set(s.get("weaponLevel", s.get("level", "")))
        c = s.get("common", {})
        self.common_stats.set(c.get("stats", {}))
        self.v["hsm"].set(c.get("hsm", ""))
        self.v["turn"].set(c.get("turn", ""))
        self.common_skills.set([N.skill(x) for x in c.get("skills", [])])
        self.common_parts.set([N.part(*p) for p in c.get("parts", [])])
        for t, w in enumerate(self.teams):
            team = (s.get("teams") or [{}, {}])[t] if len(s.get("teams", [])) > t else {}
            w["base"].set(team.get("base", ""))
            w["avatar"].set(team.get("avatar", ""))
            self.fill_team(t, team.get("suits", []))

    def fill_team(self, t, suits):
        tv = self.teams[t]["tree"]
        tv.delete(*tv.get_children())
        tv.suits = copy.deepcopy(suits)
        for u in tv.suits:
            tv.insert("", "end", values=self.suit_row(u))

    def suit_row(self, u):
        N = self.names()
        w = []
        for k in ("main", "melee"):
            if u.get(k):
                w.append(f"{N.P.weapon_label(u[k][0]).split(' [')[0]} {u[k][1]}")
            else:
                w.append("(from source)")
        extra = []
        if u.get("from", {}).get("situation"):
            extra.append(f"from situation {u['from']['situation']}")
        elif u.get("from", {}).get("level"):
            extra.append(f"from Lv{u['from']['level']}")
        for k, lab in (("meleeDamage", "melee +%"), ("rangedDamage", "ranged +%")):
            if u.get(k):
                extra.append(f"{lab.replace('%', str(u[k]) + '%')}")
        if u.get("reloadSeconds"):
            extra.append(f"reload {u['reloadSeconds']}s")
        if u.get("stats"):
            extra.append("stats")
        if u.get("weapon"):
            extra.append("weapon")
        if u.get("skills"):
            extra.append(f"{len(u['skills'])} skills")
        if u.get("parts"):
            extra.append(f"{len(u['parts'])} parts")
        return N.unit(u["unit"]), " / ".join(w), ", ".join(extra)

    def read(self):
        """Widgets -> the current situation (ValueError on bad input)."""
        if self.cur is None:
            return
        s = self.sits()[self.cur]
        sid = code_of(self.sid.get()).split(" ")[0]
        s["id"] = num(sid, "Situation id", 1)
        if self.v["name"].get().strip():
            s["name"] = self.v["name"].get().strip()
        else:
            s.pop("name", None)
        s["level"] = num(self.v["level"].get(), "New unit level", 1, 255)
        s["weaponLevel"] = num(self.v["weaponLevel"].get() or s["level"], "New weapon level", 1, 255)
        mins = num(self.v["minutes"].get(), "Match minutes", 1, 30, allow_float=True)
        s["rule"] = {"from": s.get("rule", {}).get("from", 7), "secGame": int(round(mins * 60))}
        c = {}
        stats = self.common_stats.get("Every suit:")
        if stats:
            c["stats"] = stats
        if self.v["hsm"].get().strip():
            c["hsm"] = num(self.v["hsm"].get(), "Max boost speed", 1, 250)
        if self.v["turn"].get().strip():
            c["turn"] = num(self.v["turn"].get(), "Turning", 0, 200)
        sk = [code_of(x) for x in self.common_skills.get()]
        if sk:
            c["skills"] = sk
        pa = [part_of(x) for x in self.common_parts.get()]
        if pa:
            c["parts"] = pa
        s["common"] = c
        teams = []
        for t, w in enumerate(self.teams):
            suits = w["tree"].suits
            if len(suits) > 6:
                raise ValueError(f"Situation {s['id']}: at most 6 suits a team")
            if not w["base"].get().strip() or not w["avatar"].get().strip():
                raise ValueError(f"Situation {s['id']}: team {'AB'[t]} needs a base and a pilot look")
            teams.append({"base": w["base"].get().strip(), "avatar": w["avatar"].get().strip(), "suits": suits})
        s["teams"] = teams
        self.refresh_pick()

    # ----- buttons

    def new(self):
        if self.cur is not None:
            try:
                self.read()
            except ValueError as err:
                messagebox.showerror(TITLE, str(err))
                return
        N = self.names()
        sid = simpledialog.askinteger(TITLE, "Which of the game's situations does it replace (its id)?\n"
                                      "Its name and picture stay the game's. 84 = Bizarre MS.", parent=self.f)
        if sid is None:
            return
        if sid not in N.situation_ids():
            messagebox.showerror(TITLE, f"The game has no situation {sid}.")
            return
        if any(s["id"] == sid for s in self.sits()):
            messagebox.showerror(TITLE, f"Situation {sid} is already in the list.")
            return
        r = [x for x in N.situ if x[0] == sid][0]
        lvl = max([s.get("level", 98) for s in self.sits()] + [98]) + 1
        self.sits().append({"id": sid, "level": lvl, "weaponLevel": lvl, "rule": {"from": 7, "secGame": 480},
                            "common": {}, "teams": [{"base": r[1], "avatar": "ava00006", "suits": []},
                                                    {"base": r[14], "avatar": "ava00004", "suits": []}]})
        self.cur = None
        self.refresh_pick()
        self.show(len(self.sits()) - 1)

    def delete(self):
        if self.cur is None:
            return
        s = self.sits()[self.cur]
        if not messagebox.askyesno(TITLE, f"Delete situation {s['id']}? The game's own version comes back."):
            return
        self.sits().pop(self.cur)
        self.cur = None
        self.refresh_pick()
        self.show(0 if self.sits() else None)

    def selected(self, t):
        tv = self.teams[t]["tree"]
        sel = tv.selection()
        return tv.index(sel[0]) if sel else None

    def add_suit(self, t):
        if self.cur is None:
            messagebox.showinfo(TITLE, "Make a situation first (New...).")
            return
        if len(self.teams[t]["tree"].suits) >= 6:
            messagebox.showerror(TITLE, "A team has at most 6 suits.")
            return
        u = SuitDialog(self.f, self.names(), {"unit": ""}).result
        if u:
            suits = self.teams[t]["tree"].suits + [u]
            self.fill_team(t, suits)

    def edit_suit(self, t):
        i = self.selected(t)
        if i is None:
            return
        suits = self.teams[t]["tree"].suits
        u = SuitDialog(self.f, self.names(), suits[i]).result
        if u:
            suits[i] = u
            self.fill_team(t, suits)

    def copy_suit(self, t):
        i = self.selected(t)
        suits = self.teams[t]["tree"].suits
        if i is None or len(suits) >= 6:
            return
        self.fill_team(t, suits[:i + 1] + [copy.deepcopy(suits[i])] + suits[i + 1:])

    def remove_suit(self, t):
        i = self.selected(t)
        if i is not None:
            suits = self.teams[t]["tree"].suits
            self.fill_team(t, suits[:i] + suits[i + 1:])

    def move(self, t, d):
        i = self.selected(t)
        suits = self.teams[t]["tree"].suits
        if i is None or not 0 <= i + d < len(suits):
            return
        suits[i], suits[i + d] = suits[i + d], suits[i]
        self.fill_team(t, suits)
        tv = self.teams[t]["tree"]
        tv.selection_set(tv.get_children()[i + d])


class SuitDialog:
    """Edit one situation suit; .result = the suit dict, or None when cancelled."""

    def __init__(self, parent, N, u):
        self.N, self.u, self.result = N, copy.deepcopy(u), None
        d = self.d = tk.Toplevel(parent)
        d.title("Situation suit")
        d.transient(parent.winfo_toplevel())
        f = ttk.Frame(d, padding=12)
        f.grid()
        ttk.Label(f, text="Suit").grid(row=0, column=0, sticky="w")
        self.unit = ttk.Combobox(f, values=N.units(), width=44, height=25)
        self.unit.grid(row=0, column=1, columnspan=3, sticky="w", pady=2)
        self.unit.bind("<<ComboboxSelected>>", lambda e: self.unit_changed())
        if u.get("unit"):
            self.unit.set(N.unit(u["unit"]))

        ttk.Label(f, text="Base stats from").grid(row=1, column=0, sticky="w")
        fr = u.get("from", {})
        self.src = tk.StringVar(value="situation" if fr.get("situation") else "level" if fr.get("level") else "top")
        sf = ttk.Frame(f)
        sf.grid(row=1, column=1, columnspan=3, sticky="w")
        ttk.Radiobutton(sf, text="its highest normal level", variable=self.src, value="top").pack(side="left")
        ttk.Radiobutton(sf, text="level", variable=self.src, value="level").pack(side="left", padx=(8, 0))
        self.src_lv = tk.StringVar(value=fr.get("level", ""))
        ttk.Entry(sf, textvariable=self.src_lv, width=4).pack(side="left")
        ttk.Radiobutton(sf, text="the game's situation", variable=self.src, value="situation").pack(side="left", padx=(8, 0))
        self.src_sit = tk.StringVar(value=fr.get("situation", ""))
        ttk.Entry(sf, textvariable=self.src_sit, width=4).pack(side="left")
        note(f, "From a situation: its weapons, custom parts and paint come along; main/melee below then may stay empty.",
             2, col=1, span=3)

        self.w = {}
        for r, (k, lab) in enumerate((("main", "Main weapon"), ("melee", "Melee weapon")), 3):
            ttk.Label(f, text=lab).grid(row=r, column=0, sticky="w")
            cb = ttk.Combobox(f, width=44, height=20)
            cb.grid(row=r, column=1, sticky="w", pady=2)
            ttk.Label(f, text="level").grid(row=r, column=2, sticky="e", padx=(6, 2))
            lv = ttk.Combobox(f, width=5, values=["max", 1, 2, 3, 4, 5, 6, 7])
            lv.grid(row=r, column=3, sticky="w")
            if u.get(k):
                cb.set(N.weapon(u[k][0]))
                lv.set(u[k][1])
            self.w[k] = (cb, lv)
        own = set(N.P.weapon_choices(u["unit"], False) + N.P.weapon_choices(u["unit"], True)) if u.get("unit") else set()
        self.any = tk.BooleanVar(value=any(u.get(k) and u[k][0] not in own for k in ("main", "melee")))
        ttk.Checkbutton(f, text="Any weapon (every main / melee weapon in the game, not just this suit's)",
                        variable=self.any, command=lambda: self.unit_changed(keep=True)).grid(
            row=5, column=1, columnspan=3, sticky="w")
        ttk.Label(f, text="Stats (blank = the source's or 'every suit')").grid(row=6, column=0, columnspan=4, sticky="w", pady=(8, 0))
        self.stats = StatGrid(f).grid(row=7, column=0, columnspan=4, sticky="w")
        self.stats.set(u.get("stats", {}))
        ex = ttk.Frame(f)
        ex.grid(row=8, column=0, columnspan=4, sticky="w", pady=(6, 0))
        self.x = {}
        for k, lab in (("meleeDamage", "Melee damage +%"), ("rangedDamage", "Ranged damage +%"),
                       ("reloadSeconds", "Main weapon reload (seconds)")):
            ttk.Label(ex, text=lab).pack(side="left")
            self.x[k] = tk.StringVar(value=u.get(k, ""))
            ttk.Entry(ex, textvariable=self.x[k], width=6).pack(side="left", padx=(4, 14))
        wx = ttk.Frame(f)
        wx.grid(row=9, column=0, columnspan=4, sticky="w", pady=(6, 0))
        self.wv = {}
        for k, lab in WEAPON_FIELDS.items():
            ttk.Label(wx, text=lab).pack(side="left")
            self.wv[k] = tk.StringVar(value=u.get("weapon", {}).get(k, ""))
            ttk.Entry(wx, textvariable=self.wv[k], width=6).pack(side="left", padx=(4, 14))
        ttk.Label(f, text="Extra skills").grid(row=10, column=0, sticky="nw", pady=(8, 0))
        self.skills = PickList(f, N.skill_labels(), "skill").grid(row=10, column=1, columnspan=3, sticky="w", pady=(8, 0))
        self.skills.set([N.skill(s) for s in u.get("skills", [])])
        ttk.Label(f, text="Extra custom parts").grid(row=11, column=0, sticky="nw", pady=(8, 0))
        self.parts = PickList(f, N.part_labels(), "part").grid(row=11, column=1, columnspan=3, sticky="w", pady=(8, 0))
        self.parts.set([N.part(*p) for p in u.get("parts", [])])
        note(f, "A skill replaces the suit's skill of the same family, else takes a free slot (not the Enhancement or hidden ones).\n"
                "At most 8 custom parts per suit in total.", 12, span=4)
        b = ttk.Frame(f)
        b.grid(row=13, column=0, columnspan=4, sticky="e", pady=(10, 0))
        ttk.Button(b, text="Cancel", command=d.destroy).pack(side="right")
        ttk.Button(b, text="OK", command=self.ok).pack(side="right", padx=6)
        self.unit_changed(keep=True)
        d.grab_set()
        d.wait_window()

    def unit_changed(self, keep=False):
        code = code_of(self.unit.get())
        if not code:
            return
        for k, (cb, lv) in self.w.items():
            cb["values"] = self.N.weapons(code, k == "melee", self.any.get())
            if not keep:
                cb.set("")

    def ok(self):
        try:
            code = code_of(self.unit.get())
            if code not in self.N.P.levels:
                raise ValueError(f"Unknown suit {self.unit.get()!r}")
            # fields this dialog has no box for are kept as they were
            u = {k: v for k, v in self.u.items() if k not in SUIT_KEYS}
            u["unit"] = code
            if self.src.get() == "level":
                u["from"] = {"level": num(self.src_lv.get(), "Source level", 1, 99)}
            elif self.src.get() == "situation":
                u["from"] = {"situation": num(self.src_sit.get(), "Source situation", 1)}
            for k, (cb, lv) in self.w.items():
                if cb.get().strip():
                    l = lv.get().strip() or "max"
                    u[k] = [code_of(cb.get()), "max" if l == "max" else num(l, "Weapon level", 1, 99)]
                elif "situation" not in u.get("from", {}):
                    raise ValueError("Pick a main and a melee weapon (or take the suit from a situation)")
            st = self.stats.get("Suit")
            if st:
                u["stats"] = st
            sk = [code_of(x) for x in self.skills.get()]
            if sk:
                u["skills"] = sk
            pa = [part_of(x) for x in self.parts.get()]
            if pa:
                u["parts"] = pa
            for k in ("meleeDamage", "rangedDamage"):
                if self.x[k].get().strip():
                    u[k] = num(self.x[k].get(), k, 0, 500)
            if self.x["reloadSeconds"].get().strip():
                u["reloadSeconds"] = num(self.x["reloadSeconds"].get(), "Reload", 0.1, 60, allow_float=True)
            wpn = {k: v for k, v in self.u.get("weapon", {}).items() if k not in WEAPON_FIELDS}
            for k, var in self.wv.items():
                if var.get().strip():
                    wpn[k] = num(var.get(), WEAPON_FIELDS[k], 0, allow_float=True)
            if wpn:
                u["weapon"] = wpn
        except ValueError as err:
            messagebox.showerror(TITLE, str(err), parent=self.d)
            return
        self.result = u
        self.d.destroy()


# ---------------------------------------------------------------- Quick Events

class RotationTab:
    """The normal Rated / Quick rotation (events.json "rotation" + "seed", rotation.rotation_config)."""
    title = "Rotation"
    DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]

    def tab(self, nb, app):
        from . import rotation as R
        self.R = R
        self.app = app
        outer = Scrolled(nb)
        f = outer.body
        f.configure(padding=12)
        f.columnconfigure(1, weight=1)

        g = ttk.LabelFrame(f, text="Brackets", padding=8)
        g.grid(row=0, column=0, sticky="nw")
        ttk.Label(g, text="Cost cycle").grid(row=0, column=0, sticky="w")
        self.costs = tk.StringVar()
        ttk.Entry(g, textvariable=self.costs, width=46).grid(row=0, column=1, columnspan=5, sticky="w", padx=4)
        wrap(ttk.Label(g, foreground=GRAY, justify="left", width=50, text=(
            "Every 2-hour block moves one step along this list: Rated shows the next 4 costs, Quick the 4 after "
            f"those (wrapping). Costs: {', '.join(str(c) for c in sorted(R.COST))}."))).grid(
            row=1, column=0, columnspan=6, sticky="ew")
        self.sizes, self.space = {}, {}
        for i, (p, lab) in enumerate((("RMPRM", "Rated"), ("QMPRM", "Quick"))):
            ttk.Label(g, text=lab + " team sizes").grid(row=2 + i, column=0, sticky="w", pady=2)
            self.sizes[p] = []
            for s in range(4):
                c = ttk.Combobox(g, values=list(R.SIZE_CODE), state="readonly", width=5)
                c.grid(row=2 + i, column=1 + s, padx=2)
                self.sizes[p].append(c)
            ttk.Label(g, text="space Bracket").grid(row=2 + i, column=5, padx=(10, 2))
            self.space[p] = ttk.Combobox(g, values=["none", "1", "2", "3", "4"], state="readonly", width=5)
            self.space[p].grid(row=2 + i, column=6)
        ttk.Label(g, text="Map seed").grid(row=4, column=0, sticky="w", pady=(6, 0))
        self.seed = tk.StringVar()
        ttk.Entry(g, textvariable=self.seed, width=12).grid(row=4, column=1, columnspan=2, sticky="w", pady=(6, 0))
        ttk.Button(g, text="New seed", command=lambda: self.seed.set(__import__("random").randint(1, 99999999))).grid(
            row=4, column=3, columnspan=2, sticky="w", pady=(6, 0))
        wrap(ttk.Label(g, foreground=GRAY, justify="left", width=50, text=(
            "Brackets read left to right (1-4). The seed picks the weighted map pools; the same seed always gives "
            "the same week. Quick Events replace a Quick Bracket on top of this."))).grid(
            row=5, column=0, columnspan=7, sticky="ew", pady=(4, 0))

        sp = ttk.LabelFrame(f, text="Space pool (8 entries at most)", padding=8)
        sp.grid(row=1, column=0, sticky="nw", pady=(8, 0))
        self.space_n = {}
        for i, (m, n) in enumerate(sorted(R.SPACE_NAMES.items())):
            ttk.Label(sp, text=n).grid(row=i, column=0, sticky="w")
            v = tk.StringVar()
            ttk.Spinbox(sp, from_=0, to=8, textvariable=v, width=4).grid(row=i, column=1, padx=4, pady=1)
            self.space_n[m] = v
        note(sp, "Times listed in the pool: 2 = twice as likely as 1, 0 = never.", 5, span=2)

        gm = ttk.LabelFrame(f, text="Ground maps", padding=8)
        gm.grid(row=0, column=1, rowspan=3, sticky="nw", padx=(12, 0))
        for c, t in enumerate(("Map", "Score", "Low 300-400", "Mid 450-550", "High 600-750")):
            ttk.Label(gm, text=t, foreground=GRAY).grid(row=0, column=c, sticky="w", padx=3)
        self.ground = {}
        for i, (m, v) in enumerate(R.GROUND.items()):
            ttk.Label(gm, text=f"{v[0]} [{m}]").grid(row=1 + i, column=0, sticky="w")
            ws = [ttk.Combobox(gm, values=["0", "1", "2", "3", "4", "5"], state="readonly", width=3)]
            ws += [ttk.Combobox(gm, values=["g", "o", "p"], state="readonly", width=3) for _ in range(3)]
            for c, w in enumerate(ws):
                w.grid(row=1 + i, column=1 + c, padx=3, pady=1, sticky="w")
            self.ground[m] = ws
        wrap(ttk.Label(gm, foreground=GRAY, justify="left", width=40, text=(
            "Weight = score x fit for the Bracket's cost: g (good) x2, o (ok) x1, p (poor) x0.5. Score 0 = never "
            "picked. Each ground Bracket draws 8 different maps by weight (at least 8 need a score)."))).grid(
            row=2 + len(R.GROUND), column=0, columnspan=5, sticky="ew", pady=(4, 0))

        pv = ttk.LabelFrame(f, text="Week preview (Japan time)", padding=8)
        pv.grid(row=3, column=0, columnspan=2, sticky="nsew", pady=(8, 0))
        pv.columnconfigure(0, weight=1)
        b = ttk.Frame(pv)
        b.grid(row=0, column=0, sticky="w")
        ttk.Button(b, text="Preview", command=self.preview).pack(side="left")
        self.pday = ttk.Combobox(b, values=self.DAYS, state="readonly", width=5)
        self.pday.set("Sun")
        self.pday.pack(side="left", padx=6)
        self.pday.bind("<<ComboboxSelected>>", lambda e: self.preview())
        self.perr = ttk.Label(b, text="", foreground=WARN)
        self.perr.pack(side="left", padx=6)
        self.tv = ttk.Treeview(pv, columns=("time", "mode", "br", "cost", "size", "maps"), show="headings", height=16)
        for c, t, w, s in (("time", "Time", 50, False), ("mode", "Mode", 55, False), ("br", "Bracket", 55, False),
                           ("cost", "Cost", 45, False), ("size", "Size", 45, False), ("maps", "Maps", 600, True)):
            self.tv.heading(c, text=t)
            self.tv.column(c, width=w, stretch=s)
        self.tv.grid(row=1, column=0, sticky="nsew", pady=(4, 0))
        return outer

    def load(self):
        cfg = self.R.rotation_config(self.app.ev)
        self.costs.set(", ".join(str(c) for c in cfg["costs"]))
        for p in ("RMPRM", "QMPRM"):
            for c, s in zip(self.sizes[p], cfg["sizes"][p]):
                c.set(s)
            self.space[p].set("none" if cfg["space"][p] is None else str(cfg["space"][p] + 1))
        self.seed.set(cfg["seed"])
        for m, v in self.space_n.items():
            v.set(cfg["spacePool"].count(m))
        for m, ws in self.ground.items():
            for w, x in zip(ws, cfg["ground"][m]):
                w.set(x)
        self.preview()

    def config(self):
        """The tab as {"seed", "rotation"} (rotation holds only what differs from the defaults)."""
        R = self.R
        costs = [num(x, "Rotation cost", 100, 800) for x in self.costs.get().replace(",", " ").split()]
        rot = {}
        if costs != R.COSTS:
            rot["costs"] = costs
        sizes = {k: [c.get() for c in self.sizes[p]] for k, p in (("rated", "RMPRM"), ("quick", "QMPRM"))}
        if sizes != {"rated": R.SLOT_SIZE["RMPRM"], "quick": R.SLOT_SIZE["QMPRM"]}:
            rot["sizes"] = sizes
        space = {k: None if self.space[p].get() == "none" else int(self.space[p].get()) - 1
                 for k, p in (("rated", "RMPRM"), ("quick", "QMPRM"))}
        if space != {"rated": 3, "quick": 3}:
            rot["spaceSlot"] = space
        counts = {m: num(v.get() or 0, "Space pool count", 0, 8) for m, v in self.space_n.items()}
        if counts != {m: R.SPACE_POOL.count(m) for m in self.space_n}:
            rot["spacePool"] = [m for m in sorted(counts) for _ in range(counts[m])]
        ground = {}
        for m, ws in self.ground.items():
            v = [int(ws[0].get())] + [w.get() for w in ws[1:]]
            if tuple(v) != R.GROUND[m][1:5]:
                ground[str(m)] = v
        if ground:
            rot["ground"] = ground
        seed = num(self.seed.get(), "Map seed", 0, 2 ** 31 - 1)
        cfg = R.rotation_config({"seed": seed, "rotation": rot})
        R.validate_rotation(cfg)
        return seed, rot, cfg

    def preview(self):
        self.tv.delete(*self.tv.get_children())
        try:
            _, _, cfg = self.config()
        except ValueError as err:
            self.perr["text"] = str(err)
            return
        self.perr["text"] = ""
        names = {**{m: v[0] for m, v in self.R.GROUND.items()}, **self.R.SPACE_NAMES}
        day = self.DAYS.index(self.pday.get()) + 1
        for d, hour, prefix, slot, cost, space, maps, size in self.R.week_plan(cfg=cfg):
            if d != day:
                continue
            pool = ", ".join(names.get(m, str(m)) for m in maps)
            self.tv.insert("", "end", values=(f"{hour:02d}:00", "Rated" if prefix == "RMPRM" else "Quick", slot + 1,
                                              cost, size, ("SPACE: " if space else "") + pool))

    def read(self):
        seed, rot, _ = self.config()
        self.app.ev["seed"] = seed
        if rot:
            self.app.ev["rotation"] = rot
        else:
            self.app.ev.pop("rotation", None)


# Quick rule descriptions ($game_rule_* in the game's UI text): what the lobby says about the match
RULE_TEXTS = ["$game_rule_01  Basic, 8 min", "$game_rule_01_6m  Basic, 6 min", "$game_rule_01_5m  Basic, 5 min",
              "$game_rule_02  ACE (no bases or captures), 8 min", "$game_rule_03_05m  ACE, 5 min",
              "$game_rule_03_06m  ACE, 6 min", "$game_rule_03_07m  ACE, 7 min", "$game_rule_03_08m  ACE, 8 min",
              "$game_rule_04_05m  Simple Battle (beacon sortie), 5 min", "$game_rule_04_06m  Simple Battle, 6 min",
              "$game_rule_04_07m  Simple Battle, 7 min", "$game_rule_04_08m  Simple Battle, 8 min",
              "$game_rule_05  Battle Power Gauge, 8 min", "$game_rule_06  Free-for-all, 8 min",
              "$game_rule_07  1v1/2v2 Haro Points, 8 min", "$game_rule_08  Situation (points, bases), 8 min"]


class QuickTab:
    title = "Quick Events"

    def tab(self, nb, app):
        self.app = app
        f = ttk.Frame(nb, padding=12)
        self.tv = ttk.Treeview(f, columns=("day", "slot", "what", "map"), show="headings", height=8, selectmode="browse")
        for c, h, w in (("day", "Day", 90), ("slot", "Quick slot", 70), ("what", "Battle", 360), ("map", "Map", 200)):
            self.tv.heading(c, text=h)
            self.tv.column(c, width=w, stretch=False)
        self.tv.grid(row=0, column=0, columnspan=2, sticky="nsew")
        self.tv.bind("<<TreeviewSelect>>", lambda e: self.pick())
        b = ttk.Frame(f)
        b.grid(row=1, column=0, sticky="w", pady=4)
        ttk.Button(b, text="Add", command=self.add).pack(side="left")
        ttk.Button(b, text="Remove", command=self.remove).pack(side="left", padx=4)

        ed = ttk.LabelFrame(f, text="Selected event", padding=8)
        ed.grid(row=2, column=0, sticky="w", pady=(6, 0))
        self.w = {}

        def cb(r, c, key, lab, vals, width=14, state="readonly"):
            ttk.Label(ed, text=lab).grid(row=r, column=c, sticky="w", padx=(0, 4), pady=2)
            w = ttk.Combobox(ed, values=vals, width=width, state=state, height=25)
            w.grid(row=r, column=c + 1, sticky="w", padx=(0, 14))
            w.bind("<<ComboboxSelected>>", lambda e: self.commit())
            w.bind("<FocusOut>", lambda e: self.commit())
            self.w[key] = w

        from . import rotation as R
        self.maps = {**{m: v[0] for m, v in R.GROUND.items()}, **R.SPACE_NAMES}
        cb(0, 0, "day", "Day", [d.capitalize() for d in DAYS])
        cb(0, 2, "slot", "Quick slot", [1, 2, 3, 4], 4)
        cb(0, 4, "type", "Kind", ["limited", "special", "situation"])
        cb(1, 0, "map", "Map", [f"{n} [{m}]" for m, n in sorted(self.maps.items())], 28)
        cb(1, 2, "cost", "Cost", sorted(R.COST), 6)
        cb(1, 4, "size", "Team size", SIZES, 6)
        cb(2, 0, "restriction", "Restriction", ["general", "raid", "support"])
        cb(2, 2, "situation", "Situation", [], 24, "normal")
        cb(2, 4, "ruleLabel", "Rule text shown", [""] + RULE_TEXTS, 40, "normal")
        note(ed, "The event replaces that Quick slot all day (every 2-hour block), Japan time.\n"
                 "Limited/Special: cost, size and restriction apply. Situation: the situation id; team size there is "
                 "optional and untested (blank = the game's).\nThe kind sets the real rules: Limited = Basic rule, "
                 "Special = the game's Special rule (4v4, 6 min), Situation = the Situation rule (a custom situation's "
                 "\"rule\" can copy Simple Battle).\nRule text shown only changes the description in the lobby "
                 "(blank = the kind's own); the Bizarre MS slot uses $game_rule_04_08m to match its 8-minute Simple "
                 "Battle.", 3, span=6)
        self.events = []
        return f

    def load(self):
        self.events = copy.deepcopy(self.app.ev.get("quickEvents", []))
        try:
            N = names_for(self.app)
            self.w["situation"]["values"] = [N.situation(i) for i in N.situation_ids()]
        except Exception:
            pass
        self.fill()

    def label(self, e):
        if e["type"] == "situation":
            return f"Situation Battle {e.get('situation')}" + (f" ({e['size']})" if e.get("size") else "")
        return f"{e['type'].capitalize()} {e.get('size', '')} {e.get('restriction', '')} cost {e.get('cost')}"

    def fill(self, sel=None):
        self.tv.delete(*self.tv.get_children())
        for e in self.events:
            self.tv.insert("", "end", values=(e["day"].capitalize(), e["slot"], self.label(e),
                                              self.maps.get(e.get("map"), e.get("map"))))
        if sel is not None and sel < len(self.events):
            self.tv.selection_set(self.tv.get_children()[sel])

    def index(self):
        s = self.tv.selection()
        return self.tv.index(s[0]) if s else None

    def pick(self):
        i = self.index()
        if i is None:
            return
        e = self.events[i]
        self._loading = True
        self.w["day"].set(e["day"].capitalize())
        self.w["slot"].set(e["slot"])
        self.w["type"].set(e["type"])
        self.w["map"].set(f"{self.maps.get(e['map'], e['map'])} [{e['map']}]")
        for k in ("cost", "size", "restriction", "situation"):
            self.w[k].set(e.get(k, ""))
        rl = e.get("ruleLabel", "")
        self.w["ruleLabel"].set(next((t for t in RULE_TEXTS if t.split()[0] == rl), rl))
        self._loading = False

    def commit(self):
        i = self.index()
        if i is None or getattr(self, "_loading", False):
            return
        e = {"day": self.w["day"].get().lower(), "slot": int(self.w["slot"].get() or 1), "type": self.w["type"].get()}
        try:
            e["map"] = int(code_of(self.w["map"].get()))
        except ValueError:
            e["map"] = self.events[i].get("map", 10800)
        if e["type"] == "situation":
            s = self.w["situation"].get().split(" ")[0]
            if s.isdigit():
                e["situation"] = int(s)
            if self.w["size"].get():
                e["size"] = self.w["size"].get()
        else:
            if self.w["cost"].get():
                e["cost"] = int(self.w["cost"].get())
            e["size"] = self.w["size"].get() or "5v5"
            e["restriction"] = self.w["restriction"].get() or "general"
        if self.w["ruleLabel"].get().strip():
            e["ruleLabel"] = self.w["ruleLabel"].get().split()[0]
        self.events[i] = e
        self.fill(i)

    def add(self):
        self.events.append({"day": "sunday", "slot": 3, "type": "limited", "restriction": "general", "cost": 550,
                            "size": "5v5", "map": 10800})
        self.fill(len(self.events) - 1)
        self.pick()

    def remove(self):
        i = self.index()
        if i is not None:
            self.events.pop(i)
            self.fill()

    def read(self):
        seen = set()
        for e in self.events:
            k = (e["day"], e["slot"])
            if k in seen:
                raise ValueError(f"Quick Events: two events in {e['day'].capitalize()} slot {e['slot']}")
            seen.add(k)
            if e["type"] == "situation" and not e.get("situation"):
                raise ValueError(f"Quick Events: {e['day'].capitalize()} slot {e['slot']} needs a situation")
            if e["type"] != "situation" and not e.get("cost"):
                raise ValueError(f"Quick Events: {e['day'].capitalize()} slot {e['slot']} needs a cost")
        if self.events:
            self.app.ev["quickEvents"] = copy.deepcopy(self.events)
        else:
            self.app.ev.pop("quickEvents", None)


# ---------------------------------------------------------------- Unit Changes

class Scrolled(ttk.Frame):
    """A frame with a vertical scrollbar; put widgets in .body."""

    def __init__(self, parent, height=560):
        super().__init__(parent)
        c = tk.Canvas(self, highlightthickness=0, height=height)
        sb = ttk.Scrollbar(self, orient="vertical", command=c.yview)
        hb = ttk.Scrollbar(self, orient="horizontal", command=c.xview)
        self.body = ttk.Frame(c)
        win = c.create_window((0, 0), window=self.body, anchor="nw")
        # the body is as wide as the window (so its contents can stretch and wrap), never narrower than it needs
        self.body.bind("<Configure>", lambda e: c.configure(scrollregion=c.bbox("all")))
        c.bind("<Configure>", lambda e: c.itemconfigure(win, width=max(e.width, self.body.winfo_reqwidth())))
        self.body.columnconfigure(0, weight=1)
        c.configure(yscrollcommand=sb.set, xscrollcommand=hb.set)
        c.grid(row=0, column=0, sticky="nsew")
        sb.grid(row=0, column=1, sticky="ns")
        hb.grid(row=1, column=0, sticky="ew")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        wheel = lambda e: c.yview_scroll(int(-e.delta / 120), "units")
        self.body.bind("<Enter>", lambda e: c.bind_all("<MouseWheel>", wheel))
        self.body.bind("<Leave>", lambda e: c.unbind_all("<MouseWheel>"))


# Stats shown side by side (unit_param LEVEL columns); strengths in the game's own numbers (stored - 100)
UNIT_STATS = ["HP", "耐実弾装甲", "耐ビーム装甲", "耐格闘装甲", "射撃補正", "格闘補正", "コスト", "リスポーン時間",
              "スラスター最大値", "走り速度", "購入DP値", "DP交換可能階級", "DP交換可能階級レベル", "フラグ"]
KEEP = "(no change)"
REMOVE = "(remove)"


class UnitsTab:
    """A suit's game values on the left, the changes on the right (events.json units, events_build.apply_units)."""
    title = "Unit Changes"

    def tab(self, nb, app):
        self.app = app
        self.N = None
        self.units = []
        self.cur = None
        f = ttk.Frame(nb, padding=12)
        left = ttk.Frame(f)
        left.grid(row=0, column=0, sticky="ns")
        self.lb = tk.Listbox(left, width=36, height=30, exportselection=False)
        self.lb.grid(row=0, column=0, columnspan=2, sticky="ns")
        self.lb.bind("<<ListboxSelect>>", lambda e: self.pick())
        ttk.Button(left, text="Add suit...", command=self.add).grid(row=1, column=0, sticky="w", pady=4)
        ttk.Button(left, text="Remove", command=self.remove).grid(row=1, column=1, sticky="e", pady=4)
        left.rowconfigure(0, weight=1)
        f.rowconfigure(0, weight=1)
        f.columnconfigure(1, weight=1)

        sc = Scrolled(f)
        sc.grid(row=0, column=1, sticky="nsew", padx=(12, 0))
        r = self.body = sc.body
        head = ttk.Frame(r)
        head.grid(row=0, column=0, sticky="w")
        self.title_l = ttk.Label(head, text="Add a suit to change it", font=("TkDefaultFont", 11, "bold"))
        self.title_l.pack(side="left")
        ttk.Label(head, text="Level row").pack(side="left", padx=(20, 4))
        self.level = ttk.Combobox(head, width=5, state="readonly")
        self.level.pack(side="left")
        self.level.bind("<<ComboboxSelected>>", lambda e: self.level_changed())
        self.level_note = ttk.Label(head, text="", foreground=GRAY)
        self.level_note.pack(side="left", padx=8)

        # stats: field | in game | new
        st = ttk.LabelFrame(r, text="Stats (left: the game's value, right: yours; blank = no change)", padding=8)
        st.grid(row=1, column=0, sticky="ew", pady=(8, 0))
        for c, h in enumerate(("", "In game", "New")):
            ttk.Label(st, text=h, font=("TkDefaultFont", 9, "bold")).grid(row=0, column=c, sticky="w", padx=(0, 12))
        self.stat_game, self.stat_new = {}, {}
        for i, k in enumerate(UNIT_STATS, 1):
            ttk.Label(st, text=LEVEL_NAMES[k]).grid(row=i, column=0, sticky="w", padx=(0, 12))
            self.stat_game[k] = ttk.Label(st, text="", width=10)
            self.stat_game[k].grid(row=i, column=1, sticky="w")
            self.stat_new[k] = tk.StringVar()
            ttk.Entry(st, textvariable=self.stat_new[k], width=10).grid(row=i, column=2, sticky="w")
        note(st, "Ranged/Melee strength are the numbers the game shows. Shop flags: 1 = sold for DP.", len(UNIT_STATS) + 1, span=3)

        # skills: slot | in game | new
        self.sk_frame = ttk.LabelFrame(r, text="Skills (17-24: Hangar Enhancement upgrades; 25+: hidden base handling; "
                                               "(unnamed) = skills the game never shows, e.g. boss mechanics)", padding=8)
        self.sk_frame.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        self.sk_rows = []

        # weapons: what the game equips; hide boxes are the change
        wf = ttk.LabelFrame(r, text="Weapons in game (power / magazine at their first level). Tick to hide one from the suit.", padding=8)
        wf.grid(row=3, column=0, sticky="ew", pady=(8, 0))
        self.wf = ttk.Frame(wf)
        self.wf.grid(row=0, column=0, columnspan=4, sticky="ew")
        self.wf.columnconfigure(1, weight=1)
        wf.columnconfigure(3, weight=1)
        self.hide_vars = {}
        ttk.Label(wf, text="Melee weapon power x (blank = normal)").grid(row=1, column=0, sticky="w", pady=(6, 0))
        self.melee = tk.StringVar()
        ttk.Entry(wf, textvariable=self.melee, width=6).grid(row=1, column=1, sticky="w", pady=(6, 0))
        self.pve = tk.BooleanVar()
        ttk.Checkbutton(wf, text="Keep the Battle Simulator boss as it was (PvE moves to a copy of the old Lv1)",
                        variable=self.pve).grid(row=2, column=0, columnspan=4, sticky="w", pady=(4, 0))
        eb = ttk.Frame(wf)
        eb.grid(row=3, column=0, columnspan=4, sticky="w", pady=(6, 0))
        ttk.Button(eb, text="Edit weapon lists...", command=self.edit_equip).pack(side="left")
        self.equip_note = ttk.Label(eb, text="", foreground=GRAY)
        self.equip_note.pack(side="left", padx=8)

        # anything else: generic column editor
        self.cells = {}
        for t, (key, lab) in enumerate((("level_cells", "Other level row values"), ("unique_cells", "Suit-wide values"))):
            lf = ttk.LabelFrame(r, text=lab, padding=6)
            lf.grid(row=4 + t, column=0, sticky="ew", pady=(8, 0))
            tv = ttk.Treeview(lf, columns=("name", "col", "game", "value"), show="headings", height=4)
            for c, h, w in (("name", "Field", 170), ("col", "Table column", 170), ("game", "In game", 80), ("value", "New", 80)):
                tv.heading(c, text=h)
                tv.column(c, width=w, minwidth=60, stretch=True)
            tv.grid(row=0, column=0, columnspan=5, sticky="ew")
            lf.columnconfigure(4, weight=1)
            tv.bind("<Double-1>", lambda e, k=key: self.edit_cell(k))
            cb = ttk.Combobox(lf, width=36, height=25)
            cb.grid(row=1, column=0, sticky="w", pady=(4, 0))
            val = tk.StringVar()
            ttk.Entry(lf, textvariable=val, width=10).grid(row=1, column=1, sticky="w", padx=4, pady=(4, 0))
            ttk.Button(lf, text="Set", command=lambda k=key: self.set_cell(k)).grid(row=1, column=2, pady=(4, 0))
            ttk.Button(lf, text="Remove", command=lambda k=key: self.del_cell(k)).grid(row=1, column=3, padx=4, pady=(4, 0))
            self.cells[key] = (tv, cb, val)
        note(r, "Suits on this list are also taken off the MS refusal list. Changes go out with Save at the bottom.", 6, span=1)
        return f

    # ----- data

    def names(self):
        if self.N is None:
            self.N = names_for(self.app)
            shown = set(UNIT_STATS) | set(self.N.skill_cols)
            lv = [c for c in self.N.level_cols if c not in shown]
            self.cells["level_cells"][1]["values"] = [f"{en_col(c)} [{c}]" for c in lv]
            self.cells["unique_cells"][1]["values"] = [f"{self.unique_label(c)} [{c}]" for c in self.N.unique_cols]
            self.skill_choices = [KEEP, REMOVE] + self.N.skill_labels()
        return self.N

    def load(self):
        self.names()
        self.units = copy.deepcopy(self.app.ev.get("units", []))
        self.cur = None
        self.fill()

    def fill(self, sel=None):
        self.lb.delete(0, "end")
        for u in self.units:
            self.lb.insert("end", f"{self.N.unit(u['code'])} Lv{u.get('level', 1)}")
        if sel is not None:
            self.lb.selection_set(sel)
            self.pick()

    def game_row(self, code, level):
        try:
            return self.N.level_rows.get((self.N.row_of(code), level))
        except ValueError:
            return None

    def game_value(self, row, col):
        if row is None or col not in self.N.lh:
            return ""
        v = row[self.N.lh.index(col)]
        if col in STRENGTH:
            v -= 100
        return round(v, 3) if isinstance(v, float) else v

    # ----- one suit -> widgets

    def pick(self):
        s = self.lb.curselection()
        if not s:
            return
        if self.cur is not None and self.cur != s[0]:
            try:
                self.commit()
            except ValueError as err:
                messagebox.showerror(TITLE, str(err))
                self.lb.selection_clear(0, "end")
                self.lb.selection_set(self.cur)
                return
            self.lb.delete(self.cur)
            u = self.units[self.cur]
            self.lb.insert(self.cur, f"{self.N.unit(u['code'])} Lv{u.get('level', 1)}")
            self.lb.selection_set(s[0])
        self.cur = s[0]
        self.show()

    def show(self):
        N, u = self.N, self.units[self.cur]
        code, level = u["code"], u.get("level", 1)
        self.title_l["text"] = N.unit(code)
        levels = sorted(N.P.levels.get(code, [level]))
        self.level["values"] = levels
        self.level.set(level)
        row = self.game_row(code, level)
        self.level_note["text"] = "" if row else "(the game has no such level row)"
        lc = u.get("level_cells", {})
        for k in UNIT_STATS:
            self.stat_game[k]["text"] = self.game_value(row, k)
            v = lc.get(k, "")
            self.stat_new[k].set(v - 100 if v != "" and k in STRENGTH else v)
        self.show_skills(row, lc)
        self.show_weapons(code, u)
        self.melee.set(u.get("melee_power", ""))
        self.pve.set(bool(u.get("pve_moves")))
        shown = set(UNIT_STATS) | set(N.skill_cols)
        for key, (tv, cb, val) in self.cells.items():
            tv.delete(*tv.get_children())
            for c, v in u.get(key, {}).items():
                if key == "level_cells" and c in shown:
                    continue
                tv.insert("", "end", values=(self.label(key, c), c, self.cell_game(key, code, row, c), v))

    def unique_label(self, col):
        return en_col(col)

    def label(self, key, col):
        return en_col(col) if key == "level_cells" else self.unique_label(col)

    def cell_game(self, key, code, row, col):
        if key == "level_cells":
            return self.game_value(row, col)
        h = self.N.unique_header
        if col not in h:
            return ""
        try:
            return self.N.unique_table[self.N.row_of(code)][h.index(col)]
        except (ValueError, IndexError):
            return ""

    def show_skills(self, row, lc):
        for w in self.sk_frame.winfo_children():
            w.destroy()
        N = self.N
        for c, h in enumerate(("Slot", "In game", "New")):
            ttk.Label(self.sk_frame, text=h, font=("TkDefaultFont", 9, "bold")).grid(row=0, column=c, sticky="w", padx=(0, 10))
        game = {col: (row[N.lh.index(col)] if row else 0) for col in N.skill_cols}
        self.sk_frame.columnconfigure(1, weight=3)
        self.sk_frame.columnconfigure(2, weight=2)
        self.sk_rows = []
        for i, col in enumerate(N.skill_cols):
            n = int(col)
            kind = " (Enhancement)" if 16 <= n <= 23 else " (hidden)" if n >= 24 else ""
            ttk.Label(self.sk_frame, text=f"{n + 1}{kind}").grid(row=i + 1, column=0, sticky="w", padx=(0, 10))
            wrap(ttk.Label(self.sk_frame, text=N.skill_by_id(game[col]) or "-", width=40)).grid(
                row=i + 1, column=1, sticky="ew", padx=(0, 8))
            cb = ttk.Combobox(self.sk_frame, values=self.skill_choices, width=40, height=25)
            if col in lc:
                cb.set(REMOVE if lc[col] == 0 else N.skill_by_id(lc[col]))
            else:
                cb.set(KEEP)
            cb.grid(row=i + 1, column=2, sticky="ew", pady=1)
            self.sk_rows.append((col, cb))

    def show_weapons(self, code, u):
        for w in self.wf.winfo_children():
            w.destroy()
        N = self.N
        eq = dict(N.equip.get(N.row_of(code), {}))
        for k, ents in u.get("equip", {}).items():
            eq[k] = [e[0] for e in ents]
        self.equip_note["text"] = ("edited: " + ", ".join(sorted(u["equip"])) if u.get("equip") else
                                   "pick any weapon in the game data as a main, melee or carried weapon")
        hidden = set(u.get("hide_weapons", []))
        self.hide_vars = {}
        main, melee = eq.get("main", []), eq.get("melee", [])
        other = [w for w in eq.get("all", []) if w not in main and w not in melee]
        r = 0
        for title, ws in (("Main weapons", main), ("Melee weapons", melee), ("Other equipment (sub weapons, shields, ...)", other)):
            ttk.Label(self.wf, text=title, font=("TkDefaultFont", 9, "bold")).grid(row=r, column=0, columnspan=3, sticky="w", pady=(4 if r else 0, 0))
            r += 1
            if not ws:
                ttk.Label(self.wf, text="-", foreground=GRAY).grid(row=r, column=0, sticky="w")
                r += 1
            for w in ws:
                lv = N.weapon_lv.get(w, {})
                first = lv[min(lv)] if lv else ("", "")
                self.hide_vars[w] = tk.BooleanVar(value=w in hidden)
                ttk.Checkbutton(self.wf, variable=self.hide_vars[w]).grid(row=r, column=0, sticky="w")
                wrap(ttk.Label(self.wf, text=N.weapon(w), width=40)).grid(row=r, column=1, sticky="ew")
                ttk.Label(self.wf, text=f"{first[0]} / {first[1]}", foreground=GRAY).grid(row=r, column=2, sticky="w")
                r += 1
        for w in sorted(hidden - set(self.hide_vars)):  # hidden weapons the lists no longer show: keep them
            self.hide_vars[w] = tk.BooleanVar(value=True)

    def edit_equip(self):
        """Dialog: the suit's three weapon lists (weapon_equip_param MAIN / INFIGHT / UNIQUE) -> u["equip"]."""
        if self.cur is None:
            return
        u = self.units[self.cur]
        N = self.N
        game = N.equip_raw.get(N.row_of(u["code"]), {})
        cur = {k: [list(e) for e in u.get("equip", {}).get(k, game.get(k, []))] for k in ("main", "melee", "all")}
        limits = {"main": 16, "melee": 4, "all": 16}
        d = tk.Toplevel(self.body)
        d.title(f"Weapon lists: {N.unit(u['code'])}")
        d.transient(self.body.winfo_toplevel())
        note(d, "Main = the main weapons the player can pick. Melee = the melee choices. All equipment = every weapon "
                "the suit carries (sub weapons, shields, linked parts); a main or melee weapon must also be in it.\n"
                "Unlock = the suit level that unlocks it (0 = from the start). Link = a weapon that comes with it. "
                "Hidden weapons are ones in the game data that no list offers: add them here.", 0, span=3)
        trees = {}
        for col, (key, title) in enumerate((("main", "Main weapons"), ("melee", "Melee weapons"), ("all", "All equipment"))):
            lf = ttk.LabelFrame(d, text=f"{title} (max {limits[key]})", padding=6)
            lf.grid(row=1, column=col, sticky="nsew", padx=6, pady=6)
            cols = ("w", "lv", "link") if key == "all" else ("w", "lv")
            tv = ttk.Treeview(lf, columns=cols, show="headings", height=14, selectmode="browse")
            for c, h, wd in (("w", "Weapon", 260), ("lv", "Unlock", 50), ("link", "Link", 150)):
                if c in cols:
                    tv.heading(c, text=h)
                    tv.column(c, width=wd, anchor="w" if c != "lv" else "center")
            tv.grid(row=0, column=0, columnspan=4, sticky="nsew")
            trees[key] = tv
        def fill():
            for key, tv in trees.items():
                tv.delete(*tv.get_children())
                for i, e in enumerate(cur[key]):
                    vals = [N.weapon(e[0]), e[1]] + ([N.weapon(e[2]) if e[2] else ""] if key == "all" else [])
                    tv.insert("", "end", iid=str(i), values=vals)
        def sel(key):
            s = trees[key].selection()
            return int(s[0]) if s else None
        ctl = ttk.Frame(d, padding=6)
        ctl.grid(row=2, column=0, columnspan=3, sticky="ew")
        ttk.Label(ctl, text="Weapon (type to filter)").grid(row=0, column=0, sticky="w")
        pick = ttk.Combobox(ctl, width=50, values=[N.weapon(c) for c in N.all_weapons])
        pick.grid(row=0, column=1, columnspan=3, sticky="w", padx=4)
        def filt(ev=None):
            q = pick.get().lower()
            pick["values"] = [N.weapon(c) for c in N.all_weapons if q in N.weapon(c).lower()][:400]
        pick.bind("<KeyRelease>", filt)
        target = ttk.Combobox(ctl, values=["main", "melee", "all"], state="readonly", width=7)
        target.set("main")
        ttk.Label(ctl, text="List").grid(row=1, column=0, sticky="w", pady=(4, 0))
        target.grid(row=1, column=1, sticky="w", padx=4, pady=(4, 0))
        lvv = tk.StringVar(value="0")
        ttk.Label(ctl, text="Unlock level").grid(row=1, column=2, sticky="e", pady=(4, 0))
        ttk.Entry(ctl, textvariable=lvv, width=5).grid(row=1, column=3, sticky="w", padx=4, pady=(4, 0))
        def code_pick():
            c = code_of(pick.get())
            if c not in N.all_weapons:
                raise ValueError(f"Pick a weapon from the list (got {pick.get()!r})")
            return c
        def guard(fn):
            def run():
                try:
                    fn()
                except ValueError as err:
                    messagebox.showerror(TITLE, str(err), parent=d)
                fill()
            return run
        def add():
            k, c = target.get(), code_pick()
            if len(cur[k]) >= limits[k]:
                raise ValueError(f"{k}: at most {limits[k]} weapons")
            lv = num(lvv.get() or "0", "Unlock level", 0, 255)
            cur[k].append([c, lv] + ([""] if k == "all" else []))
            if k != "all" and c not in [e[0] for e in cur["all"]] and len(cur["all"]) < 16:
                cur["all"].append([c, lv, ""])
        def remove():
            k = target.get()
            i = sel(k)
            if i is not None:
                cur[k].pop(i)
        def move(dlt):
            k = target.get()
            i = sel(k)
            if i is not None and 0 <= i + dlt < len(cur[k]):
                cur[k][i], cur[k][i + dlt] = cur[k][i + dlt], cur[k][i]
                fill()
                trees[k].selection_set(str(i + dlt))
        def set_lv():
            k = target.get()
            i = sel(k)
            if i is not None:
                cur[k][i][1] = num(lvv.get() or "0", "Unlock level", 0, 255)
        def set_link():
            i = sel("all")
            if i is not None:
                cur["all"][i][2] = code_pick() if pick.get().strip() else ""
        def reset():
            for k in cur:
                cur[k] = [list(e) for e in game.get(k, [])]
        bf = ttk.Frame(ctl)
        bf.grid(row=2, column=0, columnspan=6, sticky="w", pady=(6, 0))
        for t, fn in (("Add to list", guard(add)), ("Remove selected", guard(remove)), ("Up", lambda: move(-1)),
                      ("Down", lambda: move(1)), ("Set unlock level", guard(set_lv)),
                      ("Set link (All: weapon above, blank = none)", guard(set_link)), ("Back to game lists", guard(reset))):
            ttk.Button(bf, text=t, command=fn).pack(side="left", padx=(0, 4))
        for key, tv in trees.items():
            tv.bind("<<TreeviewSelect>>", lambda e, k=key: target.set(k))
        def ok():
            changed = {k: v for k, v in cur.items() if v != [list(e) for e in game.get(k, [])]}
            for k in ("main", "melee"):
                missing = [e[0] for e in cur[k] if e[0] not in [a[0] for a in cur["all"]]]
                if missing:
                    messagebox.showerror(TITLE, f"Add {', '.join(missing)} to All equipment too", parent=d)
                    return
            if changed:
                u["equip"] = changed
            else:
                u.pop("equip", None)
            d.destroy()
            self.show_weapons(u["code"], u)
        b2 = ttk.Frame(d, padding=6)
        b2.grid(row=3, column=0, columnspan=3, sticky="e")
        ttk.Button(b2, text="OK", command=ok).pack(side="left", padx=4)
        ttk.Button(b2, text="Cancel", command=d.destroy).pack(side="left")
        fill()

    def level_changed(self):
        if self.cur is None:
            return
        try:
            self.commit()
        except ValueError as err:
            messagebox.showerror(TITLE, str(err))
            return
        self.units[self.cur]["level"] = int(self.level.get())
        self.lb.delete(self.cur)
        u = self.units[self.cur]
        self.lb.insert(self.cur, f"{self.N.unit(u['code'])} Lv{u['level']}")
        self.lb.selection_set(self.cur)
        self.show()

    # ----- generic cells

    def table(self, key):
        tv = self.cells[key][0]
        return {str(tv.item(i)["values"][1]): num(tv.item(i)["values"][3], str(tv.item(i)["values"][1]), allow_float=True)
                for i in tv.get_children()}

    def set_cell(self, key):
        if self.cur is None:
            return
        tv, cb, val = self.cells[key]
        col = code_of(cb.get())
        if not col:
            return
        try:
            v = num(val.get(), col, allow_float=True)
        except ValueError as err:
            messagebox.showerror(TITLE, str(err))
            return
        u = self.units[self.cur]
        game = self.cell_game(key, u["code"], self.game_row(u["code"], u.get("level", 1)), col)
        for i in tv.get_children():
            if str(tv.item(i)["values"][1]) == col:
                tv.item(i, values=(self.label(key, col), col, game, v))
                break
        else:
            tv.insert("", "end", values=(self.label(key, col), col, game, v))

    def edit_cell(self, key):
        tv, cb, val = self.cells[key]
        s = tv.selection()
        if s:
            name, col, game, v = tv.item(s[0])["values"]
            cb.set(f"{self.label(key, str(col))} [{col}]")
            val.set(v)

    def del_cell(self, key):
        tv = self.cells[key][0]
        for i in tv.selection():
            tv.delete(i)

    # ----- widgets -> the suit

    def commit(self):
        if self.cur is None:
            return
        u = self.units[self.cur]
        name = self.N.unit(u["code"])
        lc = self.table("level_cells")
        for k, var in self.stat_new.items():
            if var.get().strip():
                v = num(var.get(), f"{name}: {LEVEL_NAMES[k]}", allow_float=k in ("スラスター最大値", "走り速度"))
                lc[k] = v + 100 if k in STRENGTH else v
        for col, cb in self.sk_rows:
            t = cb.get().strip()
            if t in ("", KEEP):
                continue
            if t == REMOVE:
                lc[col] = 0
                continue
            m = re.match(r"\(unnamed[^\[]*\[(\d+)\]", t)  # "(unnamed) [1582] effects..." = skill row 1582
            if t.isdigit() or m:
                lc[col] = int(t if t.isdigit() else m.group(1))
                continue
            c = code_of(t)
            if c not in self.N.skill_index:
                raise ValueError(f"{name}: unknown skill {t!r} in slot {int(col) + 1}")
            lc[col] = self.N.skill_index[c]
        if self.melee.get().strip():
            u["melee_power"] = num(self.melee.get(), f"{name}: melee power", 0, 10, allow_float=True)
        else:
            u.pop("melee_power", None)
        hw = [w for w, v in self.hide_vars.items() if v.get()]
        if hw:
            u["hide_weapons"] = hw
        else:
            u.pop("hide_weapons", None)
        if self.pve.get():
            u.setdefault("pve_moves", {"1": 3})
        else:
            u.pop("pve_moves", None)
        for key, t in (("level_cells", lc), ("unique_cells", self.table("unique_cells"))):
            if t:
                u[key] = t
            else:
                u.pop(key, None)

    def add(self):
        N = self.names()
        d = tk.Toplevel(self.lb)
        d.title("Add suit")
        cb = ttk.Combobox(d, values=N.units(), width=44, height=25)
        cb.grid(row=0, column=0, padx=12, pady=12)
        out = []

        def ok():
            c = code_of(cb.get())
            if c in N.P.levels:
                out.append(c)
                d.destroy()

        ttk.Button(d, text="Add", command=ok).grid(row=0, column=1, padx=(0, 12))
        d.grab_set()
        d.wait_window()
        if out:
            try:
                self.commit()
            except ValueError as err:
                messagebox.showerror(TITLE, str(err))
                return
            self.units.append({"code": out[0], "level": min(N.P.levels[out[0]])})
            self.cur = None
            self.fill(len(self.units) - 1)

    def remove(self):
        if self.cur is None:
            return
        if messagebox.askyesno(TITLE, f"Stop changing {self.N.unit(self.units[self.cur]['code'])}?"):
            self.units.pop(self.cur)
            self.cur = None
            self.fill()

    def read(self):
        self.commit()
        if self.units:
            self.app.ev["units"] = copy.deepcopy(self.units)
        else:
            self.app.ev.pop("units", None)


# ---------------------------------------------------------------- Shop & DLC

class ShopTab:
    title = "Shop & DLC"

    def tab(self, nb, app):
        self.app = app
        f = ttk.Frame(nb, padding=12)
        dp = ttk.LabelFrame(f, text="DP shop", padding=8)
        dp.grid(row=0, column=0, sticky="ew")
        self.dp_on = tk.BooleanVar()
        ttk.Checkbutton(dp, text="Sell everything in the DP shop from the first rank, at", variable=self.dp_on).grid(row=0, column=0, sticky="w")
        self.dp_price = tk.StringVar()
        ttk.Entry(dp, textvariable=self.dp_price, width=7).grid(row=0, column=1, padx=4)
        ttk.Label(dp, text="DP each").grid(row=0, column=2, sticky="w")
        note(dp, "Every level below 50 of every real suit and weapon (any shop flag set: no placeholders, NPC units, "
                 "vehicles or suit-only sub weapons;\nsuits on Unit Changes count, so the bosses stay), every custom part, "
                 "wear, accessory, mark and pattern (cosmetics go in the DP shop;\nones with no RT price get this price in "
                 "RT too). Situation/special levels (50+) and transforming halves stay as they are.",
             1, span=3)
        rf = ttk.LabelFrame(f, text="MS refusal list", padding=8)
        rf.grid(row=1, column=0, sticky="ew", pady=(8, 0))
        self.refusal = tk.BooleanVar()
        ttk.Checkbutton(rf, text="Empty the client's MS refusal list (37 collab/unreleased suits that can be neither "
                                 "bought nor claimed while listed)", variable=self.refusal).grid(row=0, column=0, sticky="w")
        op = ttk.LabelFrame(f, text="Announcers (VR Operators)", padding=8)
        op.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        self.op_on = tk.BooleanVar()
        ttk.Checkbutton(op, text="Let the reward box give announcers", variable=self.op_on).grid(row=0, column=0, sticky="w")
        self.op_lo, self.op_hi = tk.StringVar(), tk.StringVar()
        ttk.Label(op, text="from").grid(row=0, column=1, padx=(10, 2))
        ttk.Entry(op, textvariable=self.op_lo, width=4).grid(row=0, column=2)
        ttk.Label(op, text="to").grid(row=0, column=3, padx=2)
        ttk.Entry(op, textvariable=self.op_hi, width=4).grid(row=0, column=4)
        note(op, "This only makes them claimable; the gift itself is on the Login Gifts tab (type Announcer). "
                 "7-10 have no PC voice lines.", 1, span=5)
        sp = ttk.LabelFrame(f, text="Premium Sound Packs", padding=8)
        sp.grid(row=3, column=0, sticky="ew", pady=(8, 0))
        self.packs = {}
        for i, (bit, name) in enumerate(((1, "Vol. 1"), (2, "Vol. 2"), (4, "Vol. 3"))):
            self.packs[bit] = tk.BooleanVar()
            ttk.Checkbutton(sp, text=f"{name} tracks free for everyone", variable=self.packs[bit]).grid(row=0, column=i, sticky="w", padx=(0, 14))
        note(sp, "The game re-checks Steam DLC ownership at every boot, so this is the only way to unlock them. "
                 "Side effect: they no longer show under the pack filter.", 1, span=3)
        return f

    def load(self):
        ev = self.app.ev
        self.dp_on.set("dpShopAll" in ev)
        self.dp_price.set(ev.get("dpShopAll", {}).get("price", 10))
        self.refusal.set(bool(ev.get("clearRefusal")))
        self.op_on.set("giftOperators" in ev)
        lo, hi = ev.get("giftOperators", [5, 33])
        self.op_lo.set(lo)
        self.op_hi.set(hi)
        bits = ev.get("freeSoundPacks", [])
        for b, v in self.packs.items():
            v.set(b in bits)

    def read(self):
        ev = self.app.ev
        if self.dp_on.get():
            ev["dpShopAll"] = {"price": num(self.dp_price.get(), "DP shop price", 0, 9999999)}
        else:
            ev.pop("dpShopAll", None)
        if self.refusal.get():
            ev["clearRefusal"] = True
        else:
            ev.pop("clearRefusal", None)
        if self.op_on.get():
            lo, hi = num(self.op_lo.get(), "First announcer", 1, 99), num(self.op_hi.get(), "Last announcer", 1, 99)
            if hi < lo:
                raise ValueError("Announcers: the last is before the first")
            ev["giftOperators"] = [lo, hi]
        else:
            ev.pop("giftOperators", None)
        bits = [b for b, v in self.packs.items() if v.get()]
        if bits:
            ev["freeSoundPacks"] = bits
        else:
            ev.pop("freeSoundPacks", None)


# ---------------------------------------------------------------- Skill Tuning

SHOP_KIND_LABELS = {"Suits": "units", "Weapons": "weapons", "Custom parts": "parts", "Wears": "wears",
                    "Accessories": "accessories", "Marks": "marks", "Patterns": "patterns"}
COSMETIC_TEXT = {"wears": "$wear_", "accessories": "$wear_", "marks": "$marking_", "patterns": "$pattern_"}
KEEP_SOLD = "(keep)"


class ShopData:
    """Every DP shop item row of the base patch: {kind: [(key, name, level, game values)]} plus the rank names."""

    def __init__(self, N, base, extra_units=(), ev=None):
        import base64
        from . import rotation as R
        cpk = base64.b64decode(json.load(open(base, encoding="utf-8"))["downloadData"])
        # 2026-12-16: the suits and weapons the build adds (New Suits / New Weapons, then Unit Changes) are listed
        # too, the way the build sees them: the DP shop is applied after those steps
        ev = ev or {}
        for k, f in (("newProjectiles", E.apply_new_projectiles), ("newUnits", E.apply_new_units),
                     ("newWeapons", E.apply_new_weapons), ("units", E.apply_units)):
            if ev.get(k):
                cpk = f(cpk, ev[k], R.get_file, R.cpk_replace)
        new_units = {u["code"]: u.get("name", "") for u in ev.get("newUnits", []) if not u.get("form_of")}
        new_weapons = {w["code"]: w.get("name", "") for w in ev.get("newWeapons", [])}
        self.items = {}
        self.game = {}
        self.released = {}  # (kind, key) -> sale year (3000 or 0 = never released)
        up = R.get_file(cpk, "unit_param.bin")
        uq = E.table_rows(up, "UNIQUE")
        tcol = E.table_header(up, "UNIQUE").index("変形後のユニットか？")
        halves = {r[0] for r in uq if r[tcol] == 1}
        for kind in E.SHOP_KINDS:
            b, table, keys, rows, c = E.shop_index(cpk, kind, R.get_file)
            real = None
            if kind in ("units", "weapons"):  # like dpShopAll: only items live flags on some level (+ Unit Changes suits)
                real = {k.rpartition(":")[0] for k, i in keys.items() if rows[i][c["flag"]]} | set(extra_units)
                real |= set(new_units) if kind == "units" else set(new_weapons)
                real -= {u["code"] for u in ev.get("newUnits", []) if u.get("form_of")}  # a form is not bought
            if kind == "units":  # + unreleased suits (a player level dated 3000), e.g. Jegan Escort jde_00
                real |= {k.rpartition(":")[0] for k, i in keys.items()
                         if rows[i][c["year"]] >= 3000 and 1 <= rows[i][1] < 50 and k.rpartition(":")[0] not in halves
                         and not k.startswith("ava_")}
            out = []
            for key, i in keys.items():
                r = rows[i]
                self.game[(kind, key)] = E.shop_game(r, c, kind)
                self.released[(kind, key)] = r[c["year"]]
                if real is not None:
                    code, _, lv = key.rpartition(":")
                    if code not in real or not 1 <= int(lv) < 50:
                        continue
                    name = N.unit(code) if kind == "units" else N.weapon(code)
                    own = (new_units if kind == "units" else new_weapons).get(code)
                    if own and (name == code or name.startswith("(no English name)") or code not in name):
                        name = f"{own} [{code}]"
                    out.append((key, name, int(lv)))
                elif kind == "parts":
                    out.append((key, f"{N.parts.get((r[0], r[1]), key)} [{key}]", r[1]))
                else:
                    n = N.text.get(COSMETIC_TEXT[kind] + key, "")
                    out.append((key, f"{n} [{key}]" if n not in ("", "?") else f"[{key}]", ""))
            self.items[kind] = sorted(out, key=lambda x: (x[1].lower(), str(x[2])))
        try:  # rank names live in the UI text (lang_00), not the item text the suite loads
            from . import gamecpk
            ui = {r[0]: r[1] for r in E.table_rows(gamecpk.read("language/us/lang_00.bin"), "BF_LANGUAGE")
                  if isinstance(r[0], str) and r[0].startswith("$ui_class_")}
        except Exception:
            ui = {}
        self.ranks = ["0 (none)"] + [f"{i} {ui.get(f'$ui_class_{i:02d}') or 'rank ' + str(i)}" for i in range(1, 16)]

    def rank_label(self, v):
        return self.ranks[v] if 0 <= v < len(self.ranks) else str(v)


def parse_shop_query(q):
    """DP shop search: plain words (all must match the name or code) and filters field:value, field=value,
    field<value, field>value, field<=value, field>=value on lv, price, rank, ranklevel, rt, year, sold (yes/no);
    'unreleased' / 'released' alone. Returns (words, [predicate(fields)])."""
    import operator
    import re
    ops = {":": operator.eq, "=": operator.eq, "<": operator.lt, ">": operator.gt, "<=": operator.le, ">=": operator.ge}
    words, filters = [], []
    for tok in q.lower().split():
        m = re.fullmatch(r"(lv|price|rank|ranklevel|rt|year|sold)(<=|>=|:|=|<|>)(\w+)", tok)
        if tok in ("unreleased", "released"):
            want = tok == "unreleased"
            filters.append(lambda f, want=want: f["unreleased"] == want)
        elif m:
            field, op, val = m.groups()
            if field == "sold":
                filters.append(lambda f, v=val: f["sold"] == ("yes" if v in ("yes", "y", "1", "true") else "no"))
            elif val.isdigit():
                filters.append(lambda f, k=field, o=ops[op], v=int(val): f[k] is not None and o(f[k], v))
            else:
                words.append(tok)
        else:
            words.append(tok)
    return words, filters


class DPShopTab:
    """DP shop items one by one (events.json dpShop, events_build.apply_dp_shop_items)."""
    title = "DP Shop"

    def tab(self, nb, app):
        self.app = app
        self.D = None
        self.shop = {}
        f = ttk.Frame(nb, padding=12)
        f.columnconfigure(0, weight=1)
        f.rowconfigure(1, weight=1)
        top = ttk.Frame(f)
        top.grid(row=0, column=0, sticky="ew")
        ttk.Label(top, text="Kind").grid(row=0, column=0, sticky="w")
        self.kind = ttk.Combobox(top, values=list(SHOP_KIND_LABELS), state="readonly", width=14)
        self.kind.set("Suits")
        self.kind.grid(row=0, column=1, padx=(4, 12))
        self.kind.bind("<<ComboboxSelected>>", lambda e: self.fill())
        ttk.Label(top, text="Search").grid(row=0, column=2, sticky="w")
        self.q = tk.StringVar()
        e = ttk.Entry(top, textvariable=self.q, width=30)
        e.grid(row=0, column=3, padx=(4, 12))
        e.bind("<KeyRelease>", lambda ev: self.fill())
        self.sort = ("item", False)
        self.show_mode = ttk.Combobox(top, state="readonly", width=24,
                                      values=["Everything", "Sold in the game", "Not sold in the game", "Only what I've edited",
                                              "Unreleased only"])
        self.show_mode.set("Everything")
        self.show_mode.grid(row=0, column=4)
        self.show_mode.bind("<<ComboboxSelected>>", lambda e: self.fill())
        self.count = ttk.Label(top, text="", foreground=GRAY)
        self.count.grid(row=0, column=5, padx=12, sticky="w")
        ttk.Label(top, foreground=GRAY, text=(
            "Search: words match the name or code; filters lv:1  lv<3  price>5000  rank:0  sold:no  rt:25  unreleased  "
            "(combine with spaces). Click a column heading to sort.")).grid(row=1, column=0, columnspan=6, sticky="w", pady=(4, 0))

        tf = ttk.Frame(f)
        tf.grid(row=1, column=0, sticky="nsew", pady=(6, 0))
        tf.columnconfigure(0, weight=1)
        tf.rowconfigure(0, weight=1)
        cols = ("item", "lv", "sold", "price", "rank", "rt", "rel")
        self.tv = ttk.Treeview(tf, columns=cols, show="headings", selectmode="extended", height=18)
        for c, t, w, s in (("item", "Item", 380, True), ("lv", "Lv", 40, False), ("sold", "Sold", 60, False),
                           ("price", "DP price", 80, False), ("rank", "Rank needed", 200, False), ("rt", "RT price", 70, False),
                           ("rel", "Released", 80, False)):
            self.tv.heading(c, text=t, command=lambda c=c: self.sort_by(c))
            self.tv.column(c, width=w, stretch=s, anchor="w" if c in ("item", "rank") else "center")
        self.tv.grid(row=0, column=0, sticky="nsew")
        sb = ttk.Scrollbar(tf, orient="vertical", command=self.tv.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self.tv.configure(yscrollcommand=sb.set)
        self.tv.tag_configure("edited", foreground="#1a5fb4")
        self.tv.bind("<<TreeviewSelect>>", lambda e: self.pick())
        self.tv.bind("<Control-a>", lambda e: (self.tv.selection_set(self.tv.get_children()), "break")[1])

        ed = ttk.LabelFrame(f, text="Set on the selected rows (blank = leave as it is)", padding=8)
        ed.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        ttk.Label(ed, text="Sold").grid(row=0, column=0, sticky="w")
        self.sold = ttk.Combobox(ed, values=[KEEP_SOLD, "yes", "no"], state="readonly", width=7)
        self.sold.set(KEEP_SOLD)
        self.sold.grid(row=0, column=1, padx=(4, 12), sticky="w")
        ttk.Label(ed, text="DP price").grid(row=0, column=2, sticky="w")
        self.price = tk.StringVar()
        ttk.Entry(ed, textvariable=self.price, width=9).grid(row=0, column=3, padx=(4, 12))
        ttk.Label(ed, text="Rank needed").grid(row=0, column=4, sticky="w")
        self.rank = ttk.Combobox(ed, width=22, height=17)
        self.rank.grid(row=0, column=5, padx=(4, 4))
        ttk.Label(ed, text="level").grid(row=0, column=6, sticky="w")
        self.rank_lv = tk.StringVar()
        ttk.Entry(ed, textvariable=self.rank_lv, width=4).grid(row=0, column=7, padx=(4, 12))
        ttk.Label(ed, text="RT price").grid(row=0, column=8, sticky="w")
        self.rt = tk.StringVar()
        self.rt_entry = ttk.Entry(ed, textvariable=self.rt, width=7)
        self.rt_entry.grid(row=0, column=9, padx=(4, 0))
        b = ttk.Frame(ed)
        b.grid(row=1, column=0, columnspan=10, sticky="w", pady=(6, 0))
        ttk.Button(b, text="Apply to selected", command=self.apply_sel).grid(row=0, column=0)
        ttk.Button(b, text="Reset selected to game values", command=self.reset_sel).grid(row=0, column=1, padx=6)
        ttk.Button(b, text="Select every level of these items", command=self.select_levels).grid(row=0, column=2)
        self.sel_info = ttk.Label(b, text="", foreground=GRAY)
        self.sel_info.grid(row=0, column=3, padx=12)
        ed.columnconfigure(9, weight=1)
        wrap(ttk.Label(ed, foreground=GRAY, justify="left", width=40, text=(
            "Blue rows are edited. Ctrl+A selects every row shown, Shift/Ctrl+click picks several. The game sells "
            "a suit or weapon level only once the levels below it are owned, so a gate on Lv1 gates the whole "
            "suit. Rank needed = the pilot rank (and its level) from which the item can be bought; the game's "
            "own items mostly use 1 / 1. These apply after Unit Changes and after \"Sell everything\" on the "
            "Shop & DLC tab (turn that off to see only these)."))).grid(row=2, column=0, columnspan=10, sticky="ew", pady=(6, 0))
        return f

    def load(self):
        if self.D is None:
            try:
                extra = [u["code"] for u in self.app.ev.get("units", [])]
                self.D = ShopData(names_for(self.app), G.capture(), extra)
            except Exception as err:
                self.count["text"] = f"DP shop unavailable: {err}"
                return
            self.rank["values"] = self.D.ranks
        self.shop = copy.deepcopy(self.app.ev.get("dpShop", {}))
        self.fill()

    def kind_key(self):
        return SHOP_KIND_LABELS[self.kind.get()]

    def value(self, kind, key):
        return {**self.D.game[(kind, key)], **self.shop.get(kind, {}).get(key, {})}

    def fill(self):
        if self.D is None:
            return
        kind = self.kind_key()
        self.rt_entry.configure(state="normal" if kind not in ("units", "weapons", "parts") else "disabled")
        words, filters = parse_shop_query(self.q.get())
        mode = self.show_mode.get()
        edited = self.shop.get(kind, {})
        keep = set(self.tv.selection())
        self.tv.delete(*self.tv.get_children())
        n = 0
        rows = []
        for key, name, lv in self.D.items[kind]:
            if any(w not in name.lower() and w not in key.lower() for w in words):
                continue
            game = self.D.game[(kind, key)]
            year = self.D.released.get((kind, key), 0)
            unrel = not 0 < year < 3000 and kind in ("units", "weapons")
            if (mode == "Sold in the game" and not game["sell"]) or (mode == "Not sold in the game" and game["sell"]) \
                    or (mode == "Only what I've edited" and key not in edited) or (mode == "Unreleased only" and not unrel):
                continue
            v = self.value(kind, key)
            fields = {"lv": lv if isinstance(lv, int) else None, "price": v["price"], "rank": v["rank"],
                      "ranklevel": v["rankLevel"], "rt": v.get("rt"), "sold": "yes" if v["sell"] else "no",
                      "unreleased": unrel, "year": year}
            if not all(f(fields) for f in filters):
                continue
            rows.append((key, name, lv, v, unrel, year))
        col, rev = self.sort
        sk = {"item": lambda x: x[1].lower(), "lv": lambda x: (x[2] if isinstance(x[2], int) else -1),
              "sold": lambda x: x[3]["sell"], "price": lambda x: x[3]["price"],
              "rank": lambda x: (x[3]["rank"], x[3]["rankLevel"]), "rt": lambda x: x[3].get("rt") or 0,
              "rel": lambda x: (not x[4], x[5])}[col]
        rows.sort(key=lambda x: (sk(x), x[1].lower(), str(x[2])), reverse=rev)
        for key, name, lv, v, unrel, year in rows:
            self.tv.insert("", "end", iid=key, tags=("edited",) if key in edited else (),
                           values=(name, lv, "yes" if v["sell"] else "no", v["price"], self.D.rank_label(v["rank"]) +
                                   (f" / {v['rankLevel']}" if v["rank"] else ""), v.get("rt", ""),
                                   "unreleased" if unrel else (year or "")))
            n += 1
        sel = [k for k in keep if self.tv.exists(k)]
        if sel:
            self.tv.selection_set(sel)
        self.count["text"] = f"{n} rows, {len(edited)} edited"

    def sort_by(self, col):
        c, rev = self.sort
        self.sort = (col, not rev if c == col else False)
        self.fill()

    def pick(self):
        s = self.tv.selection()
        if not s:
            self.sel_info["text"] = ""
            return
        kind = self.kind_key()
        g = self.D.game[(kind, s[0])]
        self.sel_info["text"] = (f"{len(s)} selected. Game values of the first: sold {'yes' if g['sell'] else 'no'}, "
                                 f"{g['price']} DP, rank {self.D.rank_label(g['rank'])} / {g['rankLevel']}" +
                                 (f", {g['rt']} RT" if "rt" in g else ""))

    def apply_sel(self):
        s = self.tv.selection()
        if not s:
            return
        kind = self.kind_key()
        try:
            new = {}
            if self.sold.get() != KEEP_SOLD:
                new["sell"] = self.sold.get() == "yes"
            if self.price.get().strip():
                new["price"] = num(self.price.get(), "DP price", 0, 99999999)
            if self.rank.get().strip():
                new["rank"] = num(self.rank.get().split(" ")[0], "Rank", 0, 15)
            if self.rank_lv.get().strip():
                new["rankLevel"] = num(self.rank_lv.get(), "Rank level", 0, 99)
            if self.rt.get().strip() and kind not in ("units", "weapons", "parts"):
                new["rt"] = num(self.rt.get(), "RT price", 0, 99999999)
        except ValueError as err:
            messagebox.showerror(TITLE, str(err))
            return
        items = self.shop.setdefault(kind, {})
        for key in s:
            e = {**items.get(key, {}), **new}
            game = self.D.game[(kind, key)]
            e = {k: v for k, v in e.items() if game.get(k) != v}
            if e:
                items[key] = e
            else:
                items.pop(key, None)
        self.fill()

    def reset_sel(self):
        items = self.shop.get(self.kind_key(), {})
        for key in self.tv.selection():
            items.pop(key, None)
        self.fill()

    def select_levels(self):
        codes = {k.rpartition(":")[0] or k for k in self.tv.selection()}
        rows = [k for k in self.tv.get_children() if (k.rpartition(":")[0] or k) in codes]
        self.tv.selection_set(rows)

    def read(self):
        shop = {k: v for k, v in self.shop.items() if v}
        if shop:
            self.app.ev["dpShop"] = copy.deepcopy(shop)
        else:
            self.app.ev.pop("dpShop", None)


WT_LEVEL = [("威力", "Damage"), ("よろけ蓄積値", "Stagger build-up"), ("射程", "Range (m)"), ("装弾数", "Magazine (heat weapons: 100 = full bar)"),
            ("消費弾数", "Ammo / heat % per shot"), ("HP", "HP (shields, funnels)")]
WT_UNIQUE = [  # weapon-wide fields shown first; times in frames (60 = 1 s)
    ("リロード時間", "Reload time (frames)"), ("収束完了フレーム", "Focus time (frames)"), ("チャージ時間", "Charge time (frames)"),
    ("使用後クールタイム", "Cooldown after use (frames)"), ("武器変更クールタイム", "Weapon switch cooldown (frames)"),
    ("発射待ち時間", "Fire delay (frames)"), ("連射速度", "Rate of fire"), ("連射限界数", "Burst limit"),
    ("同時発射数", "Shots per trigger"), ("ヒット回数", "Hits per attack"), ("ヒット間隔", "Hit interval"),
    ("対MS補正", "Damage vs MS (%)"), ("対拠点補正", "Damage vs bases (%)"), ("対ビークル補正", "Damage vs vehicles (%)"),
    ("対小型ビークル補正", "Damage vs small vehicles (%)"), ("対歩兵補正", "Damage vs infantry (%)"),
    ("対MS頭部補正", "Head hit (%)"), ("対MS脚部補正", "Leg hit (%)"), ("対MS背部補正", "Back hit (%)"),
    ("対MSシールド補正", "Vs shield (%)"), ("ダメージ属性", "Damage type (1 ballistic, 2 beam, 3 melee, thrown melee too)"),
    ("リロードタイプ", "Ammo style (0 none, 1 magazine/rounds, 2 heat bar %)"),
    ("弾消費タイプの表示変更", "Show a beam weapon's ammo as rounds (1 = yes)"),
    ("兵装種別", "Weapon kind (1 fired/thrown, 2 swung melee, 3-4 other)"),
    ("速度", "Projectile speed"), ("宇宙速度", "Projectile speed in space"), ("爆発半径", "Blast radius"),
    ("消滅時間", "Projectile lifetime (frames)"), ("ブレ最小半径（100m地点）", "Spread min (at 100 m)"),
    ("ブレ最大半径（100m地点）", "Spread max (at 100 m)"), ("射撃時ブレ最大半径（100m地点）", "Spread max while firing"),
    ("スキル0", "Weapon skill 1 (skill row)"), ("スキル1", "Weapon skill 2"), ("スキル2", "Weapon skill 3"),
    ("スキル3", "Weapon skill 4")]


WT_MORE = {'弾番号': 'Projectile id',
    'アクション': 'Action (hash)',
    'サイズ': 'Size',
    '装備セットで表示しない': 'Hide in loadout screen',
    'カテゴリ': 'Category (1 main, 2 sub, 3 shared action)',
    'アニメカテゴリ': 'Animation category',
    'アニメタイプ': 'Animation type',
    '装備可能ユニット': 'Who can equip',
    '弾タイプ': 'Projectile type',
    '個別パラメータID': 'Special parameter id',
    'ヒット半径': 'Hit radius',
    '宇宙ヒット半径': 'Hit radius in space',
    '対マップヒット半径有効': 'Use a separate terrain hit radius',
    '対マップヒット半径': 'Terrain hit radius',
    '弾を1回分のみ消費する': 'Uses ammo once per trigger (bursts)',
    '散弾か': 'Shotgun',
    '狙撃可能か': 'Can use sniper mode',
    'ヘッドショット可能か': 'Can headshot',
    '伏せ射撃可能か': 'Can fire prone',
    '貫通するか': 'Pierces',
    'ユニットを貫通するか': 'Pierces units',
    '消音するか': 'Silenced',
    '平行撃ちするか': 'Fires parallel shots',
    '拡散撃ちするか': 'Fires a spread',
    '単マズル拡散撃ちするか': 'Spread from one muzzle',
    '拡散同期弾数': 'Shots in the spread',
    '拡散角度': 'Spread angle',
    'フレンドリーファイア有効': 'Friendly fire',
    'ASL画面比率': 'ASL (lock-on) screen ratio',
    '発射許容角度': 'Allowed firing angle',
    '効果': 'Effect on hit (status)',
    '効果時間': 'Effect duration (frames)',
    '効果間隔': 'Effect tick interval (frames)',
    'ダメージ': 'Effect damage per tick',
    'マズルブレするか': 'Muzzle sway',
    '仮想連装砲幅': 'Virtual twin-barrel width',
    '左右で撃ち分けするか': 'Alternates left/right',
    '発射時の抜け防止処理を行わない': 'Skip the anti-clip check when firing',
    '弾ダメージ無し': 'Projectile deals no damage',
    '爆発視線チェック角度': 'Blast line-of-sight angle',
    'ユニット視線チェック角度': 'Unit line-of-sight angle',
    '弾消費タイプ': 'Ammo use type',
    '発射時にエフェクト再生待ちを行うか': 'Wait for the firing effect',
    'FF判定無効': 'No friendly-fire check',
    'FF低弾速特殊判定を行うか': 'Slow-projectile friendly-fire check',
    'ダミーバルーンか': 'Dummy balloon',
    '水面に着弾するか': 'Hits the water surface',
    '水中使用不可': 'Not usable underwater',
    'シールドか': 'Is a shield',
    'シールドタックルか': 'Is a shield tackle',
    'ファンネルか': 'Is a funnel/bit',
    'ファンネルパラメータID': 'Funnel parameter id',
    '共有するファンネル': 'Shares funnels with weapon',
    'リアクション': 'Reaction on MS (melee stagger/knockdown)',
    '歩兵リアクション': 'Reaction on infantry',
    '収束後の武器番号': 'Weapon after focus',
    '同時発射する武器番号': 'Weapon fired at the same time',
    '停止して射撃するか': 'Stops to fire',
    '停止射撃待ちフレーム': 'Stop-to-fire wait (frames)',
    'ダッシュ中の射撃タイプ': 'Firing while boosting',
    'ジャンプ中の射撃タイプ': 'Firing while jumping',
    '射撃ダッシュLv': 'Boost-firing level',
    '射撃タイプ': 'Firing type',
    '発射時のブレ加算値': 'Sway added per shot',
    'ブレ最大への移行フレーム': 'Frames to reach max sway',
    'ブレ制動速度': 'Sway recovery speed',
    '連射中にブレを制動するか': 'Recover sway while firing',
    '同時発射時にブレるか': 'Sway on simultaneous shots',
    'ブレ最低保証距離': 'Minimum sway distance',
    '移動時加算ブレ半径（100m地点）': 'Extra spread while moving (at 100 m)',
    'ジャンプ時加算ブレ半径（100m地点）': 'Extra spread while jumping (at 100 m)',
    '移動ブレ制動速度': 'Moving sway recovery speed',
    'リコイルフレーム(最高点)': 'Recoil frames (peak)',
    'リコイルフレーム(終了点)': 'Recoil frames (end)',
    '最高点の角度差': 'Recoil angle at peak',
    '終了角度差': 'Recoil angle at end',
    '振動': 'Vibration',
    '射程到達後処理': 'At max range (0 vanish, 1-3 other)',
    '自分に当たるか': 'Can hit yourself',
    '爆発が弾とヒットするか': 'Blast hits projectiles',
    'ヒット時のみ爆発する弾': 'Explodes only on hit',
    '分離後の武器番号00': 'Splits into weapon 1',
    '分離後の武器番号01': 'Splits into weapon 2',
    '分離開始距離': 'Split distance',
    'ポンプアクションするか': 'Pump action',
    '武器変更禁止時間': 'Weapon switch lock (frames)',
    'リロードアニメ開始時間': 'Reload animation start',
    'リロードモデル接続時間': 'Reload model attach time',
    'マズル数': 'Muzzle count'}  # the other weapon_param UNIQUE columns (advanced)


class WeaponTuningTab:
    """Weapon stats one by one (events.json weaponTuning, events_build.apply_weapon_tuning)."""
    title = "Weapon Tuning"

    def tab(self, nb, app):
        self.app = app
        self.N = None
        self.tune = {}
        self.cur = None
        f = ttk.Frame(nb, padding=12)
        f.columnconfigure(1, weight=1)
        f.rowconfigure(0, weight=1)
        left = ttk.Frame(f)
        left.grid(row=0, column=0, sticky="ns")
        left.rowconfigure(2, weight=1)
        ttk.Label(left, text="Search (name or code; * = tuned only)").grid(row=0, column=0, sticky="w")
        self.q = tk.StringVar()
        e = ttk.Entry(left, textvariable=self.q, width=40)
        e.grid(row=1, column=0, sticky="ew")
        e.bind("<KeyRelease>", lambda ev: self.fill())
        self.lb = tk.Listbox(left, width=48, height=30, exportselection=False)
        self.lb.grid(row=2, column=0, sticky="ns", pady=(4, 0))
        self.lb.bind("<<ListboxSelect>>", lambda e: self.pick())
        right = ttk.Frame(f)
        right.grid(row=0, column=1, sticky="nsew", padx=(12, 0))
        right.columnconfigure(0, weight=1)
        right.rowconfigure(3, weight=1)
        self.title_l = ttk.Label(right, text="Pick a weapon", font=("TkDefaultFont", 11, "bold"))
        self.title_l.grid(row=0, column=0, sticky="w")
        lf = ttk.LabelFrame(right, text="Per level (double-click a cell; blank = the game's value)", padding=6)
        lf.grid(row=1, column=0, sticky="ew", pady=(6, 0))
        cols = ["lv"] + [k for k, _ in WT_LEVEL]
        self.lv_tv = ttk.Treeview(lf, columns=cols, show="headings", height=6, selectmode="browse")
        self.lv_tv.heading("lv", text="Level")
        self.lv_tv.column("lv", width=50, anchor="center")
        for k, lab in WT_LEVEL:
            self.lv_tv.heading(k, text=lab)
            self.lv_tv.column(k, width=110, anchor="center")
        self.lv_tv.grid(row=0, column=0, sticky="ew")
        self.lv_tv.tag_configure("edited", foreground="#1a5fb4")
        self.lv_tv.bind("<Double-1>", self.edit_level)
        self.all_lv = tk.BooleanVar()
        ttk.Checkbutton(lf, text="An edit applies to every level", variable=self.all_lv).grid(row=1, column=0, sticky="w", pady=(4, 0))
        uf = ttk.LabelFrame(right, text="Whole weapon (double-click to edit; blank = the game's value)", padding=6)
        uf.grid(row=3, column=0, sticky="nsew", pady=(8, 0))
        uf.columnconfigure(0, weight=1)
        uf.rowconfigure(0, weight=1)
        self.u_tv = ttk.Treeview(uf, columns=("lab", "col", "game", "new"), show="headings", height=14, selectmode="browse")
        for c, h, w in (("lab", "Field", 240), ("col", "Table column", 200), ("game", "In game", 80), ("new", "New", 80)):
            self.u_tv.heading(c, text=h)
            self.u_tv.column(c, width=w, anchor="w" if c in ("lab", "col") else "center")
        self.u_tv.grid(row=0, column=0, sticky="nsew")
        sb = ttk.Scrollbar(uf, orient="vertical", command=self.u_tv.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self.u_tv.configure(yscrollcommand=sb.set)
        self.u_tv.tag_configure("edited", foreground="#1a5fb4")
        self.u_tv.bind("<Double-1>", self.edit_unique)
        self.show_all = tk.BooleanVar()
        ttk.Checkbutton(uf, text="Show every column (advanced)", variable=self.show_all,
                        command=lambda: self.show()).grid(row=1, column=0, sticky="w", pady=(4, 0))
        b = ttk.Frame(right)
        b.grid(row=4, column=0, sticky="w", pady=(6, 0))
        ttk.Button(b, text="Reset this weapon to the game's values", command=self.reset).pack(side="left")
        note(right, "Times are frames (60 = 1 second). Damage vs ... are percent. A weapon level is what the suit level "
                    "uses (suit Lv2 = weapon Lv2). Shared weapons (e.g. at_all_*, used by many suits) change for all of "
                    "them. Applied after Unit Changes.", 5, span=1)
        return f

    def load(self):
        if self.N is None:
            import base64
            from . import rotation as R
            self.N = names_for(self.app)
            cpk = base64.b64decode(json.load(open(G.capture(), encoding="utf-8"))["downloadData"])
            wp = R.get_file(cpk, "weapon_param.bin")
            self.uh, self.lh = E.table_header(wp, "UNIQUE"), E.table_header(wp, "LEVEL")
            self.urows = E.table_rows(wp, "UNIQUE")
            self.codes = [r[0] for r in self.urows]
            self.levels = {}
            for r in E.table_rows(wp, "LEVEL"):
                if 0 <= r[0] < len(self.codes):
                    self.levels.setdefault(self.codes[r[0]], []).append(r)
            self.items = sorted(((self.N.weapon(c), c) for c in self.codes if c in self.levels),
                                key=lambda x: x[0].lower())
        self.tune = copy.deepcopy(self.app.ev.get("weaponTuning", {}))
        self.fill()

    def fill(self):
        if self.N is None:
            return
        q = self.q.get().strip().lower()
        self.lb.delete(0, "end")
        self.shown = []
        for name, c in self.items:
            if q == "*" and c not in self.tune:
                continue
            if q and q != "*" and q not in name.lower():
                continue
            self.lb.insert("end", ("★ " if c in self.tune else "") + name)
            self.shown.append(c)

    def pick(self):
        s = self.lb.curselection()
        if not s:
            return
        self.cur = self.shown[s[0]]
        self.show()

    def show(self):
        c = self.cur
        if c is None:
            return
        self.title_l["text"] = self.N.weapon(c)
        t = self.tune.get(c, {})
        self.lv_tv.delete(*self.lv_tv.get_children())
        for r in sorted(self.levels[c], key=lambda r: r[1]):
            mine = {**t.get("levels", {}).get("*", {}), **t.get("levels", {}).get(str(r[1]), {})}
            vals = [r[1]] + [f"{mine[k]} ({r[self.lh.index(k)]})" if k in mine else r[self.lh.index(k)] for k, _ in WT_LEVEL]
            self.lv_tv.insert("", "end", iid=str(r[1]), values=vals, tags=("edited",) if mine else ())
        self.u_tv.delete(*self.u_tv.get_children())
        row = self.urows[self.codes.index(c)]
        known = [k for k, _ in WT_UNIQUE]
        fields = list(WT_UNIQUE)
        if self.show_all.get():
            fields += [(k, WT_MORE.get(k, "")) for k in self.uh if k and k not in known and self.uh.count(k) == 1 and k != "武器コード"]
        mine = t.get("unique", {})
        for k, lab in fields:
            if k not in self.uh:
                continue
            g = row[self.uh.index(k)]
            self.u_tv.insert("", "end", iid=k, values=(lab or k, k, g, mine.get(k, "")),
                             tags=("edited",) if k in mine else ())

    def ask(self, title, current):
        v = simpledialog.askstring(TITLE, f"{title}\n(blank = the game's value)", initialvalue="" if current is None else str(current))
        if v is None:
            return None, False
        v = v.strip()
        if v == "":
            return None, True
        try:
            return (float(v) if "." in v else int(v)), True
        except ValueError:
            messagebox.showerror(TITLE, f"{v!r} is not a number")
            return None, False

    def edit_level(self, ev):
        if self.cur is None:
            return
        row, colid = self.lv_tv.identify_row(ev.y), self.lv_tv.identify_column(ev.x)
        ci = int(colid[1:]) - 1
        if not row or ci < 1:
            return
        k, lab = WT_LEVEL[ci - 1]
        key = "*" if self.all_lv.get() else row
        t = self.tune.setdefault(self.cur, {})
        lv = t.setdefault("levels", {})
        cur = lv.get(key, {}).get(k)
        v, ok = self.ask(f"{lab}, {'every level' if key == '*' else 'Lv' + key}", cur)
        if not ok:
            return
        if v is None:
            lv.get(key, {}).pop(k, None)
            if key == "*":
                for d in lv.values():
                    d.pop(k, None)
        else:
            lv.setdefault(key, {})[k] = v
        self.clean()
        self.show()
        self.fill()

    def edit_unique(self, ev):
        if self.cur is None:
            return
        k = self.u_tv.identify_row(ev.y)
        if not k:
            return
        t = self.tune.setdefault(self.cur, {})
        u = t.setdefault("unique", {})
        row = self.urows[self.codes.index(self.cur)]
        g = row[self.uh.index(k)]
        v, ok = self.ask(f"{k} (game: {g})", u.get(k))
        if not ok:
            return
        if v is None:
            u.pop(k, None)
        else:
            u[k] = float(v) if isinstance(g, float) else int(v)
        self.clean()
        self.show()
        self.fill()

    def clean(self):
        for c in list(self.tune):
            t = self.tune[c]
            t["levels"] = {k: v for k, v in t.get("levels", {}).items() if v}
            for k in ("levels", "unique"):
                if not t.get(k):
                    t.pop(k, None)
            if not t:
                del self.tune[c]

    def reset(self):
        if self.cur in self.tune:
            del self.tune[self.cur]
            self.show()
            self.fill()

    def read(self):
        self.clean()
        if self.tune:
            self.app.ev["weaponTuning"] = copy.deepcopy(self.tune)
        else:
            self.app.ev.pop("weaponTuning", None)


class TuningData:
    """Every tunable perk row (skills, unnamed skills, custom parts) with its game values and who uses it."""

    def __init__(self, N, base):
        import base64
        from . import rotation as R
        cpk = base64.b64decode(json.load(open(base, encoding="utf-8"))["downloadData"])
        g = R.get_file
        self.perks = E.table_rows(g(cpk, "perk_param.bin"), "UNIQUE")
        self.targets = E.perk_targets(cpk, g)
        cat = json.load(open(os.path.join(HERE, "perk_effects.json"), encoding="utf-8"))
        self.effects = cat["effects"]
        self.conds = cat["conditions"]
        self.effect_labels = ["(none)"] + [f"{v['name']} [{k}]" for k, v in sorted(self.effects.items(), key=lambda x: int(x[0]))]
        self.cond_labels = ["Always on [0]"] + [f"{v['name']} [{k}]" for k, v in sorted(self.conds.items(), key=lambda x: int(x[0]))]
        # who holds each skill row: suits (unit_param LEVEL skill slots) and weapons (weapon_param UNIQUE スキル0-3)
        holders = {}
        lh = N.lh
        cols = [lh.index(c) for c in N.skill_cols]
        for (unit, _lv), r in N.level_rows.items():
            for c in cols:
                if r[c]:
                    holders.setdefault(r[c], set()).add(N.unit_by_row(unit))
        wp = g(cpk, "weapon_param.bin")
        wh = E.table_header(wp, "UNIQUE")
        wcols = [wh.index(f"スキル{k}") for k in range(4)]
        for r in E.table_rows(wp, "UNIQUE"):
            for c in wcols:
                if r[c]:
                    holders.setdefault(r[c], set()).add("weapon " + N.weapon(r[0]))
        self.holders = holders
        # list labels -> keys
        self.labels = {}
        self.desc = {}
        sk = E.table_rows(g(cpk, "skill_param.bin"), "UNIQUE")
        for i, r in enumerate(sk):
            if not isinstance(r[2], int) or not 0 <= r[2] < len(self.perks):
                continue
            if isinstance(r[0], str) and r[0] not in ("-", ""):
                self.labels[N.skill(r[0])] = r[0]
                self.desc[r[0]] = N.text.get("$brief_" + r[0], "")
            elif any(self.perks[r[2]][6 + 2 * j] for j in range(16)):
                on = sorted(holders.get(i, []))
                where = (" on " + ", ".join(on[:2]) + (f" +{len(on) - 2}" if len(on) > 2 else "")) if on else ""
                self.labels[f"(unnamed skill #{i}){where}"] = f"#{i}"
        for r in E.table_rows(g(cpk, "custom_parts_param.bin"), "UNIQUE"):
            key = "part:" + str(r[2])
            if key in self.targets:
                self.labels[f"Part: {N.part(r[0], r[1])}"] = key
                self.desc[key] = N.text.get(r[4], "")
        self.key_label = {k: lab for lab, k in self.labels.items()}
        self.skill_row = {}  # key -> skill row, for holders
        for i, r in enumerate(sk):
            self.skill_row[f"#{i}"] = i
            if isinstance(r[0], str) and r[0] not in ("-", ""):
                self.skill_row[r[0]] = i
        by_row = {}
        for k, row in self.targets.items():
            if not k.startswith("#") or self.key_label.get(k):
                by_row.setdefault(row, []).append(k)
        self.sharing = by_row  # perk row -> keys using it

    def game(self, key):
        """{cond, cv1, cv2, time, effects} as the game has them."""
        p = self.perks[self.targets[key]]
        return {"cond": p[2], "cv1": p[3], "cv2": p[4], "time": p[5],
                "effects": [[p[6 + 2 * j], p[7 + 2 * j]] for j in range(16) if p[6 + 2 * j]]}

    def effect_label(self, e):
        v = self.effects.get(str(e))
        return f"{v['name']} [{e}]" if v else f"? [{e}]"

    def cond_label(self, c):
        if not c:
            return "Always on [0]"
        v = self.conds.get(str(c))
        return f"{v['name']} [{c}]" if v else f"? [{c}]"


def id_of(label):
    """'Name [123]' -> 123; '(none)' or '' -> 0."""
    import re
    m = re.search(r"\[(-?\d+)\]\s*$", label.strip())
    if m:
        return int(m.group(1))
    if label.strip() in ("", "(none)"):
        return 0
    return num(label, "Effect or condition id", -32768, 32767)


class SkillTuningTab:
    """Rewrite any skill's or custom part's perk row (events.json skillTuning, events_build.apply_skill_tuning)."""
    title = "Skill Tuning"

    def tab(self, nb, app):
        self.app = app
        self.D = None
        self.cur = None
        self.tuning = {}
        f = ttk.Frame(nb, padding=12)
        f.columnconfigure(1, weight=1)
        f.rowconfigure(0, weight=1)
        left = ttk.Frame(f)
        left.grid(row=0, column=0, sticky="ns")
        left.rowconfigure(3, weight=1)
        ttk.Label(left, text="Search skills and custom parts").grid(row=0, column=0, sticky="w")
        self.q = tk.StringVar()
        e = ttk.Entry(left, textvariable=self.q, width=40)
        e.grid(row=1, column=0, sticky="w")
        e.bind("<KeyRelease>", lambda ev: self.fill())
        self.only = tk.BooleanVar()
        ttk.Checkbutton(left, text="Only what I've tuned", variable=self.only, command=self.fill).grid(row=2, column=0, sticky="w")
        self.lb = tk.Listbox(left, width=48, height=30, exportselection=False)
        self.lb.grid(row=3, column=0, sticky="ns")
        self.lb.bind("<<ListboxSelect>>", lambda ev: self.pick())
        note(left, "★ = tuned. Unnamed skills are the hidden ones\n(boss mechanics, base handling, weapon skills).", 4, span=1)

        sc = Scrolled(f)
        sc.grid(row=0, column=1, sticky="nsew", padx=(14, 0))
        r = sc.body
        r.columnconfigure(5, weight=1)
        self.head = ttk.Label(r, text="Pick a skill or part on the left", font=("TkDefaultFont", 10, "bold"))
        self.head.grid(row=0, column=0, columnspan=6, sticky="w")
        self.info = wrap(ttk.Label(r, text="", foreground=GRAY, justify="left", width=60))
        self.info.grid(row=1, column=0, columnspan=6, sticky="ew")
        self.warn = wrap(ttk.Label(r, text="", foreground=WARN, justify="left", width=60))
        self.warn.grid(row=2, column=0, columnspan=6, sticky="ew")
        self.desc = tk.Text(r, width=60, height=5, wrap="word", relief="flat", background="#f4f4f4", font="TkDefaultFont")
        self.desc.grid(row=3, column=0, columnspan=6, sticky="ew", pady=(4, 6))
        self.desc.configure(state="disabled")

        tr = ttk.LabelFrame(r, text="Trigger", padding=6)
        tr.grid(row=4, column=0, columnspan=6, sticky="ew")
        tr.columnconfigure(5, weight=1)
        self.cond = ttk.Combobox(tr, width=36, height=25)
        ttk.Label(tr, text="Condition").grid(row=0, column=0, sticky="w")
        self.cond.grid(row=0, column=1, columnspan=5, sticky="ew", padx=4)
        self.cond_game = ttk.Label(tr, text="", foreground=GRAY)
        self.cond_game.grid(row=1, column=1, columnspan=5, sticky="w", padx=4)
        self.tv = {}
        self.tv_game = {}
        for i, (k, lab) in enumerate((("cv1", "Value 1"), ("cv2", "Value 2"), ("time", "Duration (frames, 60 = 1 s; -1 = until it ends)"))):
            ttk.Label(tr, text=lab).grid(row=2 + i, column=0, sticky="w")
            self.tv[k] = tk.StringVar()
            ttk.Entry(tr, textvariable=self.tv[k], width=8).grid(row=2 + i, column=1, sticky="w", padx=4)
            self.tv_game[k] = ttk.Label(tr, text="", foreground=GRAY)
            self.tv_game[k].grid(row=2 + i, column=2, sticky="w")

        ef = ttk.LabelFrame(r, text="Effects (blank or (none) = empty slot)", padding=6)
        ef.grid(row=5, column=0, columnspan=6, sticky="ew", pady=(6, 0))
        ef.columnconfigure(0, weight=1)
        ttk.Label(ef, text="Effect", foreground=GRAY).grid(row=0, column=0, sticky="w")
        ttk.Label(ef, text="Value", foreground=GRAY).grid(row=0, column=1, sticky="w")
        ttk.Label(ef, text="In game", foreground=GRAY).grid(row=0, column=2, sticky="w")
        self.ev_rows = []
        for j in range(E.PERK_EFFECTS):
            cb = ttk.Combobox(ef, width=34, height=25)
            cb.grid(row=1 + j, column=0, sticky="ew", pady=1)
            v = tk.StringVar()
            ttk.Entry(ef, textvariable=v, width=8).grid(row=1 + j, column=1, sticky="w", padx=4)
            g = ttk.Label(ef, text="", foreground=GRAY)
            g.grid(row=1 + j, column=2, sticky="w")
            self.ev_rows.append((cb, v, g))
        b = ttk.Frame(r)
        b.grid(row=6, column=0, columnspan=6, sticky="w", pady=(6, 0))
        ttk.Button(b, text="Apply to the description preview", command=self.preview).grid(row=0, column=0)
        ttk.Button(b, text="Reset to game values", command=self.reset).grid(row=0, column=1, padx=6)
        note(r, "Changes go into the data patch when you Save; every suit with this skill (or part) gets them.\n"
                "Names come from tools/perk_effects.json: \"N\" is the value, \"flag\" means 1 = on. Values are whole "
                "numbers from -32768 to 32767.\nThe description fills $0, $1... with the effects in order and $a/$b "
                "with values 1/2, the way the game seems to.", 7)
        return f

    def load(self):
        if self.D is None:
            try:
                self.D = TuningData(names_for(self.app), G.capture())
            except Exception as err:  # no base patch etc.
                self.head["text"] = f"Skill Tuning unavailable: {err}"
                return
            self.cond["values"] = self.D.cond_labels
            for cb, _, _ in self.ev_rows:
                cb["values"] = self.D.effect_labels
        self.tuning = copy.deepcopy(self.app.ev.get("skillTuning", {}))
        self.cur = None
        self.fill()

    def fill(self):
        if self.D is None:
            return
        q = self.q.get().strip().lower()
        self.shown = []
        self.lb.delete(0, "end")
        for lab, key in sorted(self.D.labels.items(), key=lambda x: x[0].lower()):
            if self.only.get() and key not in self.tuning:
                continue
            if q and q not in lab.lower() and q not in key.lower():
                continue
            self.shown.append(key)
            self.lb.insert("end", ("★ " if key in self.tuning else "") + lab)
            if key == self.cur:
                self.lb.selection_set("end")

    def pick(self):
        s = self.lb.curselection()
        if not s:
            return
        key = self.shown[s[0]]
        if key == self.cur:
            return
        try:
            self.commit()
        except ValueError as err:
            messagebox.showerror(TITLE, str(err))
            self.fill()
            return
        self.cur = key
        self.show()
        self.fill()

    def show(self):
        D, key = self.D, self.cur
        game = D.game(key)
        t = {**game, **self.tuning.get(key, {})}
        self.head["text"] = D.key_label.get(key, key)
        row = D.skill_row.get(key)
        on = sorted(D.holders.get(row, [])) if row is not None else []
        self.info["text"] = (f"Key {key}, perk row {D.targets[key]}." +
                             (f" Carried by: {', '.join(on[:8])}" + (f" and {len(on) - 8} more" if len(on) > 8 else "") + "." if on else ""))
        others = [k for k in D.sharing.get(D.targets[key], []) if k != key]
        self.warn["text"] = (f"Shared: this perk row is also used by {len(others)} other skill(s)/part(s), e.g. "
                             f"{', '.join(D.key_label.get(k, k) for k in others[:3])}. Tuning it changes all of them."
                             if others else "")
        self.cond.set(D.cond_label(t["cond"]))
        self.cond_game["text"] = f"In game: {D.cond_label(game['cond'])}"
        for k in ("cv1", "cv2", "time"):
            self.tv[k].set(t[k])
            self.tv_game[k]["text"] = f"in game {game[k]}" + (f"  ({game[k] / 60:g} s)" if k == "time" and game[k] > 0 else "")
        eff = t["effects"]
        for j, (cb, v, g) in enumerate(self.ev_rows):
            e, x = eff[j] if j < len(eff) else (0, "")
            cb.set(D.effect_label(e) if e else "(none)")
            v.set(x if e else "")
            ge = game["effects"][j] if j < len(game["effects"]) else None
            g["text"] = f"{ge[0]} = {ge[1]}" if ge else ""
        self.preview()

    def current(self):
        """The editor's values as a skillTuning entry (full row)."""
        what = self.D.key_label.get(self.cur, self.cur)
        out = {"cond": id_of(self.cond.get())}
        for k in ("cv1", "cv2", "time"):
            out[k] = num(self.tv[k].get() or 0, f"{what} {k}", -32768, 32767)
        eff = []
        for j, (cb, v, _) in enumerate(self.ev_rows):
            e = id_of(cb.get())
            if e:
                eff.append([e, num(v.get() or 0, f"{what} effect {j + 1} value", -32768, 32767)])
        out["effects"] = eff
        return out

    def commit(self):
        if self.cur is None or self.D is None:
            return
        cur = self.current()
        if cur == self.D.game(self.cur):
            self.tuning.pop(self.cur, None)
        else:
            self.tuning[self.cur] = cur

    def preview(self):
        import re
        if self.cur is None:
            return
        try:
            t = self.current()
        except ValueError:
            t = self.D.game(self.cur)
        text = self.D.desc.get(self.cur, "")
        if text in ("", "?") or text.startswith("@"):
            text = "(no description in the game)"
        text = re.sub(r"\s*\n\s*", " ", text)  # the game's own line breaks fit its narrow box
        vals = [v for _, v in t["effects"]]
        text = re.sub(r"\$(\d)", lambda m: str(vals[int(m.group(1))]) if int(m.group(1)) < len(vals) else m.group(0), text)
        text = text.replace("$a", str(t["cv1"])).replace("$b", str(t["cv2"])).replace("%%", "%")
        self.desc.configure(state="normal")
        self.desc.delete("1.0", "end")
        self.desc.insert("1.0", text)
        self.desc.configure(state="disabled")

    def reset(self):
        if self.cur is not None:
            self.tuning.pop(self.cur, None)
            self.show()
            self.fill()

    def read(self):
        self.commit()
        if self.tuning:
            self.app.ev["skillTuning"] = copy.deepcopy(self.tuning)
        else:
            self.app.ev.pop("skillTuning", None)


# ---------------------------------------------------------------- Login Gifts (gifts.json)

class GiftsTab:
    def __init__(self, nb, N):
        self.N = N
        self.path = os.path.join(ROOT, self.config_name())
        f = self.f = ttk.Frame(nb, padding=12)
        left = ttk.Frame(f)
        left.grid(row=0, column=0, sticky="ns")
        self.lb = tk.Listbox(left, width=40, height=18, exportselection=False)
        self.lb.grid(row=0, column=0, columnspan=3)
        self.lb.bind("<<ListboxSelect>>", lambda e: self.pick())
        ttk.Button(left, text="New gift...", command=self.new).grid(row=1, column=0, sticky="w", pady=4)
        ttk.Button(left, text="Copy...", command=self.dup).grid(row=1, column=1, pady=4)
        ttk.Button(left, text="Delete", command=self.delete).grid(row=1, column=2, sticky="e", pady=4)
        r = ttk.Frame(f)
        r.grid(row=0, column=1, sticky="nw", padx=(12, 0))
        self.head = ttk.Label(r, text="", font=("TkDefaultFont", 10, "bold"))
        self.head.grid(row=0, column=0, columnspan=6, sticky="w")
        ttk.Label(r, text="Note").grid(row=1, column=0, sticky="w")
        self.note_v = tk.StringVar()
        ttk.Entry(r, textvariable=self.note_v, width=80).grid(row=1, column=1, columnspan=5, sticky="w", pady=2)
        self.tv = ttk.Treeview(r, columns=("type", "item", "lv", "value", "method"), show="headings", height=12)
        for c, h, w in (("type", "Type", 100), ("item", "Item", 300), ("lv", "Lv", 40), ("value", "Amount", 70),
                        ("method", "Shown as", 120)):
            self.tv.heading(c, text=h)
            self.tv.column(c, width=w, stretch=False)
        self.tv.grid(row=2, column=0, columnspan=6, pady=(6, 4))
        self.tv.bind("<<TreeviewSelect>>", lambda e: self.pick_item())
        self.iw = {}
        for i, (k, lab, w) in enumerate((("type", "Type", 14), ("no", "Item no", 30), ("lv", "Lv", 4),
                                         ("value", "Amount", 7), ("methodType", "Method", 5))):
            ttk.Label(r, text=lab).grid(row=3, column=i, sticky="w")
            if k == "type":
                e = ttk.Combobox(r, values=[f"{n} [{t}]" for t, n in GIFT_TYPES.items()], width=w, state="readonly")
                e.bind("<<ComboboxSelected>>", lambda ev: self.type_changed())
            elif k == "no":
                e = ttk.Combobox(r, width=w, height=25)
            else:
                e = ttk.Entry(r, width=w)
            e.grid(row=4, column=i, sticky="w", padx=(0, 6))
            self.iw[k] = e
        b = ttk.Frame(r)
        b.grid(row=5, column=0, columnspan=6, sticky="w", pady=4)
        ttk.Button(b, text="Add item", command=lambda: self.put_item(new=True)).pack(side="left")
        ttk.Button(b, text="Update item", command=self.put_item).pack(side="left", padx=4)
        ttk.Button(b, text="Remove item", command=self.del_item).pack(side="left")
        note(r, "Every player gets each gift once, at login (a gift that doesn't fit the box waits). A gift already "
                "delivered is not sent again when its items change: make a new gift (new id) instead.\n"
                "Suit: item no = the suit (pick from the list). Amount is for DP / tokens / tickets. Method 13 shows "
                "as 'Product Code Bonus'. Announcers need Shop & DLC > Announcers on.\n"
                "Owned cosmetics recycle into tickets when claimed again.", 6, span=6)
        sb = ttk.Frame(f)
        sb.grid(row=1, column=0, columnspan=2, sticky="e", pady=(10, 0))
        self.status = ttk.Label(sb, text="", foreground=GRAY)
        self.status.pack(side="left", padx=8)
        ttk.Button(sb, text="Reload", command=self.load).pack(side="left", padx=4)
        ttk.Button(sb, text="Save gifts", command=self.save).pack(side="left")
        self.cur = None
        self.load()

    @staticmethod
    def config_name():
        try:
            return json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8")).get("giftsFile") or "gifts.json"
        except (OSError, ValueError):
            return "gifts.json"

    def load(self):
        try:
            self.data = json.load(open(self.path, encoding="utf-8"))
        except FileNotFoundError:
            self.data = {"gifts": []}
        self.saved = copy.deepcopy(self.data)
        self.cur = None
        self.fill()
        self.status["text"] = os.path.basename(self.path)

    def gifts(self):
        return self.data.setdefault("gifts", [])

    def fill(self, sel=None):
        self.lb.delete(0, "end")
        for g in self.gifts():
            self.lb.insert("end", g["id"])
        if sel is not None:
            self.lb.selection_set(sel)
            self.pick()

    def commit_note(self):
        if self.cur is not None:
            n = self.note_v.get().strip()
            g = self.gifts()[self.cur]
            if n:
                g["_note"] = n
            else:
                g.pop("_note", None)

    def pick(self):
        s = self.lb.curselection()
        if not s:
            return
        self.commit_note()
        self.cur = s[0]
        g = self.gifts()[self.cur]
        self.head["text"] = g["id"]
        self.note_v.set(g.get("_note", ""))
        self.fill_items()

    def item_label(self, it):
        t, no = it.get("type"), it.get("no")
        if t == 1:
            return self.N.unit_by_row(no)
        if t == 3:
            return f"part {no}"
        return str(no)

    def fill_items(self, sel=None):
        self.tv.delete(*self.tv.get_children())
        for it in self.gifts()[self.cur].get("items", []):
            self.tv.insert("", "end", values=(GIFT_TYPES.get(it.get("type"), it.get("type")), self.item_label(it),
                                              it.get("lv", 1), it.get("value", ""),
                                              METHODS.get(it.get("methodType"), it.get("methodType", ""))))
        if sel is not None and sel < len(self.tv.get_children()):
            self.tv.selection_set(self.tv.get_children()[sel])

    def type_changed(self):
        t = int(code_of(self.iw["type"].get()))
        self.iw["no"]["values"] = [f"{self.N.unit(c)}".replace(f"[{c}]", f"[{i}]")
                                   for i, c in enumerate(self.N.unit_rows) if c in self.N.P.levels] if t == 1 else []

    def pick_item(self):
        s = self.tv.selection()
        if not s or self.cur is None:
            return
        it = self.gifts()[self.cur]["items"][self.tv.index(s[0])]
        self.iw["type"].set(f"{GIFT_TYPES.get(it['type'], it['type'])} [{it['type']}]")
        self.type_changed()
        self.iw["no"].set(self.N.unit_by_row(it["no"]).replace(
            f"[{self.N.unit_rows[it['no']]}]", f"[{it['no']}]") if it["type"] == 1 and 0 <= it["no"] < len(self.N.unit_rows) else it["no"])
        for k, d in (("lv", 1), ("value", ""), ("methodType", "")):
            self.iw[k].delete(0, "end")
            self.iw[k].insert(0, it.get(k, d))

    def put_item(self, new=False):
        if self.cur is None:
            return
        try:
            it = {"type": int(code_of(self.iw["type"].get())), "no": num(code_of(self.iw["no"].get()), "Item no", -1),
                  "lv": num(self.iw["lv"].get() or 1, "Lv", 1, 99)}
            if self.iw["value"].get().strip():
                it["value"] = num(self.iw["value"].get(), "Amount", 1)
            if self.iw["methodType"].get().strip():
                it["methodType"] = num(self.iw["methodType"].get(), "Method", 0)
        except ValueError as err:
            messagebox.showerror(TITLE, str(err))
            return
        items = self.gifts()[self.cur].setdefault("items", [])
        s = self.tv.selection()
        if new or not s:
            items.append(it)
            sel = len(items) - 1
        else:
            sel = self.tv.index(s[0])
            items[sel] = it
        self.fill_items(sel)

    def del_item(self):
        s = self.tv.selection()
        if s and self.cur is not None:
            self.gifts()[self.cur]["items"].pop(self.tv.index(s[0]))
            self.fill_items()

    def ask_id(self, default=""):
        gid = simpledialog.askstring(TITLE, "Gift id (unique; players get each id once):", initialvalue=default,
                                     parent=self.f)
        if not gid:
            return None
        gid = gid.strip()
        if any(g["id"] == gid for g in self.gifts()):
            messagebox.showerror(TITLE, f"There is already a gift {gid!r}.")
            return None
        return gid

    def new(self):
        gid = self.ask_id()
        if gid:
            self.commit_note()
            self.gifts().append({"id": gid, "items": []})
            self.cur = None
            self.fill(len(self.gifts()) - 1)

    def dup(self):
        if self.cur is None:
            return
        g = self.gifts()[self.cur]
        gid = self.ask_id(g["id"] + "-2")
        if gid:
            self.commit_note()
            n = copy.deepcopy(g)
            n["id"] = gid
            self.gifts().append(n)
            self.cur = None
            self.fill(len(self.gifts()) - 1)

    def delete(self):
        if self.cur is None:
            return
        g = self.gifts()[self.cur]
        if messagebox.askyesno(TITLE, f"Delete gift {g['id']!r}? Players who already got it keep it; nobody else gets it."):
            self.gifts().pop(self.cur)
            self.cur = None
            self.fill()

    def changed(self):
        self.commit_note()
        return self.data != self.saved

    def save(self):
        self.commit_note()
        for g in self.gifts():
            if not g.get("items"):
                messagebox.showerror(TITLE, f"Gift {g['id']!r} has no items.")
                return
        if os.path.exists(self.path):
            import shutil
            shutil.copy2(self.path, self.path + ".bak")
        write_json(self.path, self.data)
        self.saved = copy.deepcopy(self.data)
        self.status["text"] = "Saved (players get new gifts at their next login; the old file is gifts.json.bak)"


# ---------------------------------------------------------------- Server (config.json, maintenance.json)

CONFIG_BOOLS = [("wordFilter", False, "Chat/name censorship (off: nothing censored; moderate with bans)"),
                ("gachaWeapons", False, "Supply Drops can also give main weapons"),
                ("requireSpecInfo", True, "Ban system: matchmaking only after the client's PC info arrived"),
                ("bindMachine", True, "Tie accounts to their PCs (another PC waits for the server's approve command)"),
                ("banSharedIP", False, "Auto-ban new accounts on a banned account's exact IP (else only logged)"),
                ("npcSeatTest", False, "Bots research: mark empty custom room seats as AI (test only)"),
                ("rewardReplay", False, "Diagnostic: serve the captured reward list")]
CONFIG_TEXT = [("lobbyIP", "Lobby IP given to players (blank = from the command line)"),
               ("listen", "HTTPS listen address, e.g. :443"),
               ("startDash", "Start Dash for (comma separated SteamID64s, or all)"),
               ("allowedSteamIds", "Only these SteamID64s may connect (comma separated; blank = everyone)")]


class ServerTab:
    def __init__(self, nb):
        self.cfg_path = os.path.join(ROOT, "config.json")
        self.mt_path = os.path.join(ROOT, "maintenance.json")
        f = self.f = ttk.Frame(nb, padding=12)
        cf = ttk.LabelFrame(f, text="Server settings (config.json, read at start: restart the server after saving)", padding=8)
        cf.grid(row=0, column=0, sticky="ew")
        self.b = {}
        for i, (k, d, lab) in enumerate(CONFIG_BOOLS):
            self.b[k] = tk.BooleanVar()
            ttk.Checkbutton(cf, text=lab, variable=self.b[k]).grid(row=i, column=0, columnspan=2, sticky="w")
        self.t = {}
        for i, (k, lab) in enumerate(CONFIG_TEXT, len(CONFIG_BOOLS)):
            ttk.Label(cf, text=lab).grid(row=i, column=0, sticky="w", pady=2)
            self.t[k] = tk.StringVar()
            ttk.Entry(cf, textvariable=self.t[k], width=50).grid(row=i, column=1, sticky="w", padx=6)
        cb = ttk.Frame(cf)
        cb.grid(row=20, column=0, columnspan=2, sticky="e", pady=(6, 0))
        self.cfg_status = ttk.Label(cb, text="", foreground=GRAY)
        self.cfg_status.pack(side="left", padx=8)
        ttk.Button(cb, text="Reload", command=self.load_cfg).pack(side="left", padx=4)
        ttk.Button(cb, text="Save settings", command=self.save_cfg).pack(side="left")

        mf = ttk.LabelFrame(f, text="Maintenance notice (maintenance.json, read at every request: no restart)", padding=8)
        mf.grid(row=1, column=0, sticky="ew", pady=(10, 0))
        self.m = {}
        for i, (k, lab) in enumerate((("start", "Starts (JST, YYYY/MM/DD HH:MM:SS)"), ("end", "Ends"))):
            ttk.Label(mf, text=lab).grid(row=i, column=0, sticky="w", pady=2)
            self.m[k] = tk.StringVar()
            ttk.Entry(mf, textvariable=self.m[k], width=22).grid(row=i, column=1, sticky="w", padx=6)
        self.m_show = tk.BooleanVar()
        ttk.Checkbutton(mf, text="Show it to players", variable=self.m_show).grid(row=2, column=0, columnspan=2, sticky="w")
        mb = ttk.Frame(mf)
        mb.grid(row=3, column=0, columnspan=2, sticky="e", pady=(6, 0))
        self.mt_status = ttk.Label(mb, text="", foreground=GRAY)
        self.mt_status.pack(side="left", padx=8)
        ttk.Button(mb, text="Remove notice", command=self.clear_mt).pack(side="left", padx=4)
        ttk.Button(mb, text="Save notice", command=self.save_mt).pack(side="left")
        note(f, "Ban and machine approvals are done with the server's own commands (ban / approve).", 2, span=1)
        self.load_cfg()
        self.load_mt()

    def load_cfg(self):
        try:
            self.cfg = json.load(open(self.cfg_path, encoding="utf-8"))
        except FileNotFoundError:
            self.cfg = {}
        for k, d, _ in CONFIG_BOOLS:
            self.b[k].set(bool(self.cfg.get(k, d)))
        for k, _ in CONFIG_TEXT:
            v = self.cfg.get(k, ["all"] if k == "startDash" else "")
            self.t[k].set(", ".join(v) if isinstance(v, list) else v)
        self.cfg_status["text"] = ""

    def new_cfg(self):
        c = copy.deepcopy(self.cfg)
        for k, d, _ in CONFIG_BOOLS:
            if self.b[k].get() != bool(c.get(k, d)):
                c[k] = self.b[k].get()
        for k, _ in CONFIG_TEXT:
            raw = self.t[k].get().strip()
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

    def save_cfg(self):
        try:
            c = self.new_cfg()
        except ValueError as err:
            messagebox.showerror(TITLE, str(err))
            return
        if c == self.cfg:
            self.cfg_status["text"] = "Nothing changed"
            return
        write_json(self.cfg_path, c)
        self.cfg = c
        self.cfg_status["text"] = "Saved: restart the server for it to take effect"

    def load_mt(self):
        try:
            m = json.load(open(self.mt_path, encoding="utf-8"))
        except (OSError, ValueError):
            m = {}
        self.m["start"].set(m.get("start", ""))
        self.m["end"].set(m.get("end", ""))
        self.m_show.set(bool(m.get("display", True)))
        self.mt_status["text"] = "No notice set" if not m else ""

    def save_mt(self):
        from datetime import datetime
        try:
            st, en = (datetime.strptime(self.m[k].get().strip(), "%Y/%m/%d %H:%M:%S") for k in ("start", "end"))
        except ValueError:
            messagebox.showerror(TITLE, "Use YYYY/MM/DD HH:MM:SS (Japan time), e.g. 2026/12/10 15:00:00")
            return
        if en <= st:
            messagebox.showerror(TITLE, "The maintenance ends before it starts.")
            return
        write_json(self.mt_path, {"start": self.m["start"].get().strip(), "end": self.m["end"].get().strip(),
                                  "display": self.m_show.get()})
        self.mt_status["text"] = "Saved (live right away)"

    def clear_mt(self):
        if os.path.exists(self.mt_path) and messagebox.askyesno(TITLE, "Remove the maintenance notice?"):
            os.remove(self.mt_path)
            self.load_mt()

    def changed(self):
        try:
            return self.new_cfg() != self.cfg
        except ValueError:
            return True


# ---------------------------------------------------------------- Saves (save_model)

class _Host(ttk.Frame):
    """A frame the save editor can treat as its window."""

    def title(self, *a):
        pass

    def resizable(self, *a):
        pass


# ---------------------------------------------------------------- window

def main():
    wide_popdowns()
    root = tk.Tk()
    exts = [SituationsTab(), RotationTab(), QuickTab(),UnitsTab(), WeaponTuningTab(), SkillTuningTab(), ShopTab(), DPShopTab()]
    try:
        app = G.App(root, extensions=exts, title=TITLE)
    except (OSError, ValueError, KeyError) as err:
        root.withdraw()
        messagebox.showerror(TITLE, f"Could not start: {err}")
        return
    nb = app.nb
    N = exts[0].names()
    gifts = GiftsTab(nb, N)
    nb.add(gifts.f, text="Login Gifts")
    from . import save_model
    host = _Host(nb)
    try:
        save_model.App(host, os.path.join(ROOT, "data"))
    except Exception as err:  # no data folder etc.: show why instead of the tab
        ttk.Label(host, text=f"Save editor unavailable: {err}", foreground=WARN).grid(padx=12, pady=12)
    nb.add(host, text="Saves")
    server = ServerTab(nb)
    nb.add(server.f, text="Server")

    events_close = app.close

    def close():
        pending = [n for n, x in (("Login Gifts", gifts), ("Server settings", server)) if x.changed()]
        if pending and not messagebox.askyesno(TITLE, "Unsaved changes on: " + ", ".join(pending) + ". Close anyway?"):
            return
        events_close()

    root.protocol("WM_DELETE_WINDOW", close)
    root.mainloop()


if __name__ == "__main__":
    main()
