"""Suit details for a unit package: what the add-on's "Suit details" form offers and checks.

Everything comes from the server's data patch (unit, skill and weapon tables) and, for English names, the installed
game's US text; nothing of the game is stored here.

    cat = Catalog()                       # the server's current data patch + the installed game's text
    cat.skills() / cat.weapons()          # [(code, "Name [code]")], sorted by name
    cat.donor_details(unit, levels)       # stats, skills and loadout of a game suit, as a unit block's fields
    cat.check(unit_block)                 # [problems]; an empty list means the server owner can import it
"""
from . import tables
from . import unitpackage as UP

HELPERS = ("sh_", "ik_", "at_all_")  # a suit's own shields, IK helpers and shared actions: the import keeps the donor's
MAX_SKILLS = 16
MAX_WEAPONS = 16  # a suit's weapon list (weapons + the donor's helpers)
MAX_LEVELS = 49   # level rows 50+ are the game's special rows
SLOTS = ("main", "melee", "sub")


class Catalog:
    def __init__(self, patch=None, archive=None):
        from .containers import cpk
        patch = patch or cpk.PatchArchive()
        self.text = {}
        try:
            archive = archive or cpk.game()
            lang = tables.read(archive.read("language/us/lang_01.bin"))["BF_LANGUAGE"]
            self.text = {r[0]: r[1] for r in lang.rows if isinstance(r[0], str) and isinstance(r[1], str)}
        except Exception:  # no game here: codes only
            pass
        up = tables.read(patch.read("unit_param.bin"))
        self.unique, self.level = up["UNIQUE"], up["LEVEL"]
        self.units = [r[0] for r in self.unique.rows]
        self.skill_codes = [r[0] if isinstance(r[0], str) and r[0] not in ("", "-") else None
                            for r in tables.read(patch.read("skill_param.bin"))["UNIQUE"].rows]
        self.weapon_codes = [r[0] if isinstance(r[0], str) and r[0] not in ("", "-") else None
                             for r in tables.read(patch.read("weapon_param.bin"))["UNIQUE"].rows]
        self.equip = tables.read(patch.read("weapon_equip_param.bin"))
        self._skill_set = {c for c in self.skill_codes if c}
        self._weapon_set = {c for c in self.weapon_codes if c}

    # ---------------------------------------------------------------- names
    def unit_name(self, code):
        return self.text.get(f"$ms_{code}") or code

    def skill_name(self, code):
        fam, _, lv = code.rpartition("_")
        n = self.text.get("$skill_" + fam)
        return f"{n} Lv{int(lv)}" if n and lv.isdigit() else code

    def weapon_name(self, code):
        return self.text.get("$weapon_" + code) or code

    def skills(self):
        """[(code, "Name LvN [code]")] of every skill, named ones first, by name"""
        out = [(c, f"{self.skill_name(c)} [{c}]") for c in sorted(self._skill_set)]
        return sorted(out, key=lambda e: (e[0] == self.skill_name(e[0]), e[1].startswith("("), e[1].lower()))

    def weapons(self):
        """[(code, "Name [code]")] of every weapon a suit can be given (not shields, IK helpers, shared actions)"""
        out = [(c, f"{self.weapon_name(c)} [{c}]") for c in sorted(self._weapon_set) if not c.startswith(HELPERS)]
        return sorted(out, key=lambda e: (e[0] == self.weapon_name(e[0]), e[1].startswith("("), e[1].lower()))

    def suits(self):
        """[(code, "Name [code]")] of the game's suits"""
        out = [(c, f"{self.unit_name(c)} [{c}]") for c in self.units if isinstance(c, str) and c not in ("", "-")]
        return sorted(out, key=lambda e: (e[0] == self.unit_name(e[0]), e[1].startswith("("), e[1].lower()))

    # ---------------------------------------------------------------- a donor's values
    def _unit_row(self, unit):
        if unit not in self.units:
            raise KeyError(f"{unit} is not one of the server's suits")
        return self.units.index(unit)

    def _level_row(self, unit, level):
        ui = self._unit_row(unit)
        for r in self.level.rows:
            if r[0] in (ui, unit) and r[1] == level:
                return r
        return None

    def levels(self, unit):
        ui = self._unit_row(unit)
        return sorted(r[1] for r in self.level.rows if r[0] in (ui, unit) and 1 <= r[1] <= MAX_LEVELS)

    def stats(self, unit, level):
        """{stat name (unitpackage.STATS): value as the package writes it} of a game suit at a level"""
        lr, ur = self._level_row(unit, level), self.unique.rows[self._unit_row(unit)]
        out = {}
        for name, (table, col, conv) in UP.STATS.items():
            t, row = (self.level, lr) if table == "LEVEL" else (self.unique, ur)
            if row is None:
                continue
            v = row[t.col(col)]
            v = conv[1](v) if conv else v
            out[name] = round(v, 3) if isinstance(v, float) else v
        return out

    def skill_list(self, unit, level):
        """the suit's skills at a level, slot order (slots 0-15), empty slots left out"""
        row = self._level_row(unit, level)
        if row is None:
            return []
        out = []
        for s in range(MAX_SKILLS):
            i = row[self.level.col(str(s))]
            if i and 0 < i < len(self.skill_codes) and self.skill_codes[i]:
                out.append(self.skill_codes[i])
        return out

    def loadout(self, unit):
        """{"main", "melee", "sub": [weapon codes]} the suit carries (helpers left out: the import keeps the donor's)"""
        ui = self._unit_row(unit)

        def row(t):
            return next((r for r in self.equip[t].rows if r[0] == ui), None)

        def code(i):
            return self.weapon_codes[i] if isinstance(i, int) and 0 < i < len(self.weapon_codes) else None

        main = [code(x) for x in (row("MAIN") or [])[1::2]]
        melee = [code(x) for x in (row("INFIGHT") or [])[1::2]]
        main, melee = [c for c in main if c], [c for c in melee if c]
        allw = row("UNIQUE") or []
        listed = [code(allw[k]) for k in range(1, len(allw), 3)]
        sub = [c for c in listed if c and not c.startswith(HELPERS) and c not in main and c not in melee]
        return {"main": main, "melee": melee, "sub": sub}

    def donor_details(self, unit, levels=None):
        """The unit block fields a new suit starts from: the donor's stats and skills per level and its loadout."""
        have = self.levels(unit)
        n = min(levels or len(have) or 1, MAX_LEVELS)
        stats, skills = {}, {}
        for lv in range(1, n + 1):
            src = lv if lv in have else (max(have) if have else 1)
            stats[str(lv)] = self.stats(unit, src)
            skills[str(lv)] = self.skill_list(unit, src)
        return {"levels": n, "stats": stats, "skills": skills, "weapons": self.loadout(unit)}

    # ---------------------------------------------------------------- checks
    def helpers(self, unit):
        ui = self._unit_row(unit)
        r = next((r for r in self.equip["UNIQUE"].rows if r[0] == ui), None) or []
        out = []
        for k in range(1, len(r), 3):
            i = r[k]
            c = self.weapon_codes[i] if isinstance(i, int) and 0 < i < len(self.weapon_codes) else None
            if c and c.startswith(HELPERS):
                out.append(c)
        return out

    def check(self, unit, new_weapons=()):
        """Problems that would stop the server owner's import (or surprise them), as plain sentences. new_weapons:
        weapon codes the server added that this data patch already lists (they count as known)."""
        out = []
        donor = unit.get("from")
        if donor not in self.units:
            out.append(f"Donor suit {donor!r} is not one of the server's suits")
            return out
        levels = unit.get("levels", 1)
        if not isinstance(levels, int) or not 1 <= levels <= MAX_LEVELS:
            out.append(f"Levels must be 1-{MAX_LEVELS}")
            levels = 1
        known_w = self._weapon_set | set(new_weapons)
        for lv, st in (unit.get("stats") or {}).items():
            if not lv.isdigit() or not 1 <= int(lv) <= levels:
                out.append(f"Stats for Lv{lv}, but the suit has {levels} level{'s' if levels > 1 else ''}")
                continue
            for name, v in st.items():
                if name not in UP.STATS:
                    out.append(f"Lv{lv}: unknown stat {name!r}")
                elif not isinstance(v, (int, float)) or isinstance(v, bool):
                    out.append(f"Lv{lv}: {UP.STAT_LABELS.get(name, name)} is not a number")
                elif v < 0 and name not in ("ranged_boost", "melee_boost"):
                    out.append(f"Lv{lv}: {UP.STAT_LABELS.get(name, name)} is below 0")
                elif name == "hp" and v <= 0:
                    out.append(f"Lv{lv}: HP must be above 0")
        for lv, sk in (unit.get("skills") or {}).items():
            if not lv.isdigit() or not 1 <= int(lv) <= levels:
                out.append(f"Skills for Lv{lv}, but the suit has {levels} level{'s' if levels > 1 else ''}")
                continue
            if len(sk) > MAX_SKILLS:
                out.append(f"Lv{lv}: {len(sk)} skills, a suit has {MAX_SKILLS} skill slots")
            for c in sk:
                if c not in self._skill_set:
                    out.append(f"Lv{lv}: unknown skill {c!r}")
        w = unit.get("weapons") or {}
        if w:
            for slot in w:
                if slot not in SLOTS:
                    out.append(f"Unknown weapon slot {slot!r} (main, melee or sub)")
            for c in [c for s in SLOTS for c in w.get(s, [])]:
                if c not in known_w:
                    out.append(f"Unknown weapon {c!r}")
            if not w.get("main"):
                out.append("The loadout has no main weapon")
            n = len(dict.fromkeys(c for s in SLOTS for c in w.get(s, []))) + len(self.helpers(donor))
            if n > MAX_WEAPONS:
                out.append(f"{n} weapons with the donor's shields and actions: a suit carries at most {MAX_WEAPONS}")
        return out
