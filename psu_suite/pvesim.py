"""pvesim.py - Battle Simulator (pve_param) data with English names, for the events editor's Battle Simulator tab.

    python tools/pvesim.py [mission code]     (prints the current missions, or one mission's suits)

Reads the original data patch (pve_param, unit_param, weapon_param) and the game's US English text from game.cpk.
Bosses have no English name in the game ("?"), so they use BOSS_NAMES (workspace suite_labels.json).
"""
import base64
import json
import os
import sys
import tempfile

from .workspace import TOOLS as HERE  # the workspace's tools folder (events.json, data files)
from . import events_build as E  # noqa: E402

KINDS = {1: "Trial", 2: "Survival", 3: "Boss"}
def _labels():
    """Our English labels for bosses (the game has none): the workspace's tools/suite_labels.json
    {"bossNames": {unit code: label}, "bossAI": {AI name: label}}."""
    try:
        with open(os.path.join(HERE, "suite_labels.json"), encoding="utf-8") as f:
            d = json.load(f)
        return d.get("bossNames", {}), d.get("bossAI", {})
    except (OSError, ValueError):
        return {}, {}


BOSS_NAMES, BOSS_AI = _labels()
AI_WORDS = [("汎用_格闘NTD", "Melee, NT-D"), ("汎用_万能", "All-rounder"), ("汎用_格闘", "Melee"), ("汎用_射撃", "Shooter"), ("支援2_定点", "Support, holds position"),
            ("支援2", "Support"), ("支援_定点", "Old support, holds position"), ("支援", "Old support"),
            ("強襲", "Old raid"), ("汎用", "Old general"), ("味方FF対策", "Ally, avoids friendly fire"),
            ("_スキル", ", uses skills"), ("Dウルフ", "Desert Wolf"),
            ("Gドーガ", "Geara Doga"), ("ガ・ゾウム", "Ga-Zowmn"), ("_弱", ", weak"), ("_中", ", medium"), ("_強", ", strong")]


def ai_label(key):
    """'AI:汎用_万能_スキル_強' -> 'All-rounder, uses skills, strong'."""
    name = key[3:] if key.startswith("AI:") else key
    if name in BOSS_AI:
        return BOSS_AI[name]
    out = name
    for jp, en in AI_WORDS:
        out = out.replace(jp, en)
    out = out.replace("_", ", ")
    return out if out.isascii() or "α" in out else key


def _english():
    """{'$ms_xxx_00': name, ...} from game.cpk's US text; {} when the game is not installed here."""
    try:
        from . import gachapool
        from . import gamecpk
        b = gamecpk.read("language/us/lang_01.bin")
    except Exception:  # no game folder: codes only
        return {}
    fd, p = tempfile.mkstemp(suffix=".bin")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(b)
        return gachapool.lang(p)
    finally:
        os.remove(p)


def wave_dict(w):
    """A wave table row -> the editor's wave {endType, endVal, target, targets, enemies} (see events_build.apply_pve)."""
    opt = w["optTarget"]
    mode = {v: k for k, v in E.TARGET_MODES.items()}.get(opt & 0xC00, "none")
    return {"endType": w["endType"], "endVal": w["endVal"], "target": mode,
            "targets": [e for e in range(1, 10) if mode != "none" and opt >> (e - 1) & 1],
            "enemies": {str(e): w[f"en{e}pop"] for e in range(1, 10) if w[f"en{e}pop"]}}


class PveData:
    def __init__(self, patch_json):
        from . import rotation as R
        cpk = base64.b64decode(json.load(open(patch_json, encoding="utf-8"))["downloadData"])
        pp = R.get_file(cpk, "pve_param.bin")
        up = R.get_file(cpk, "unit_param.bin")
        self.text = _english()
        self.ranking = E.table_rows(pp, "OTHER")[0][2]
        ph = E.table_header(pp, "PVEDEF")
        self.missions = {}
        self.unit_ai = {}  # unit -> {AI: missions using it}
        waves = {}
        ms = {r[0]: r for r in E.table_rows(pp, "MSDEF")}
        for r in E.table_rows(pp, "PVEDEF"):
            slots = []
            for k in range(12):
                m = ms.get(r[ph.index(f"msKey{k:02d}")])
                slots.append((m[1], m[2], m[3], m[5], r[ph.index(f"ai{k:02d}")]) if m else None)
            wt = r[ph.index("waveTblKey")]
            if wt not in waves:
                wh = E.table_header(pp, wt)
                waves[wt] = [wave_dict(dict(zip(wh, w))) for w in E.table_rows(pp, wt)]
            self.missions[r[1]] = {"map": r[ph.index("mapCodeNo")], "slots": slots, "time": r[ph.index("timeLimitSec")],
                                   "pops": [r[ph.index(f"popSet{k:02d}")] for k in range(12)],
                                   "music": r[ph.index("bgmCodeBattle")], "bossMusic": r[ph.index("bgmCodeBoss")],
                                   "multiHp": round(r[ph.index("multiEnemyHpRate")], 3), "waves": waves[wt],
                                   "navmesh": r[ph.index("fnNavMesh")]}
            for k, sl in enumerate(slots):
                if sl and sl[4]:
                    self.unit_ai.setdefault(sl[0], {}).setdefault(sl[4], 0)
                    self.unit_ai[sl[0]][sl[4]] += 1
        self.music = sorted({m["music"] for m in self.missions.values()} | {m["bossMusic"] for m in self.missions.values()})
        cur = E.table_rows(pp, "CURDEF")[0][0]
        self.current = [c for r in E.table_rows(pp, "SETDEF") if r[0] == cur for c in r[1:] if c]
        self.ais = [r[0] for r in E.table_rows(pp, "AIDEF")]
        uq = E.table_rows(up, "UNIQUE")
        self.levels = {}
        for r in E.table_rows(up, "LEVEL"):
            if 0 <= r[0] < len(uq):
                self.levels.setdefault(uq[r[0]][1], []).append(r[1])
        self.weapons = sorted(r[0] for r in E.table_rows(R.get_file(cpk, "weapon_param.bin"), "UNIQUE")
                              if isinstance(r[0], str) and r[0])
        self.used = {}  # unit -> ([main weapons], [melee weapons]) the game's own missions give it
        for m in ms.values():
            mains, melees = self.used.setdefault(m[1], ([], []))
            if m[3] not in mains:
                mains.append(m[3])
            if m[5] not in melees:
                melees.append(m[5])

    # ---------- names ----------

    def mission_label(self, code, mapcode=None):
        mp = mapcode or self.missions[code]["map"]
        return f"{code} {KINDS.get(code // 10000, 'Mission')} - {E.PVE_MAPS.get(mp, mp)}"

    def unit_name(self, code):
        n = self.text.get("$ms_" + code, "?")
        if n in ("?", ""):
            n = BOSS_NAMES.get(code, "(no English name)")
        return n

    def unit_label(self, code):
        return f"{self.unit_name(code)} [{code}]"

    def weapon_label(self, code):
        n = self.text.get("$weapon_" + code, "?")
        return code if n in ("?", "") else f"{n} [{code}]"

    def units(self):
        """Every unit that has levels, named ones first, by name."""
        return sorted(self.levels, key=lambda c: (self.unit_name(c).startswith("("), self.unit_name(c).lower(), c))

    def weapon_choices(self, unit, melee):
        """Weapons for a unit: the ones its own missions use, then every weapon with its code (wg_<unit>_...)."""
        own = list(self.used.get(unit, ([], []))[1 if melee else 0])
        tag = f"_{unit[:3]}_"
        more = sorted((w for w in self.weapons if tag in w and w.startswith("at_") == melee and w not in own),
                      key=lambda w: (not w.startswith("w"), w))  # guns (wg_, wj_, wl_ ...) before shields etc.
        return own + more

    def default_ai(self, unit):
        """The AI the game's own missions use most for this unit (bosses: their boss AI)."""
        used = self.unit_ai.get(unit)
        return max(used, key=used.get) if used else "AI:汎用_万能_強"

    def layout_label(self, code):
        """A layout choice: the mission, and whether it brings the giant navmesh that big bosses walk on."""
        nav = self.missions[code]["navmesh"]
        return self.mission_label(code) + (" + giant navmesh" if "giant" in nav else "")

    def layouts(self, mapcode):
        return [c for c, m in sorted(self.missions.items()) if m["map"] == mapcode]


def main(argv):
    from .events_model import capture
    d = PveData(capture())
    if not argv:
        for c in d.current:
            print(d.mission_label(c))
        return 0
    m = d.missions[int(argv[0])]
    for k, s in enumerate(m["slots"]):
        if s:
            print(k, d.unit_label(s[0]), s[1], d.weapon_label(s[2]), d.weapon_label(s[3]), ai_label(s[4]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
