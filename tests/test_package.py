"""Import packages (psu_suite.package): diff, three-way review, apply, file checks."""
import copy
import io
import json
import os
import tempfile
import unittest
import zipfile

from psu_suite import package as K

BASE = {
    "seed": 1,
    "banners": {"x": [1]},
    "units": [
        {"code": "aaa_00", "level": 1, "level_cells": {"HP": 10000, "5": 0}, "skills_all_levels": [[3, 1]]},
        {"code": "aaa_00", "level": 2, "level_cells": {"HP": 11000}},
    ],
    "weaponTuning": {"wg_x_00_00": {"levels": {"1": {"威力": 2250}}}},
    "skillTuning": {"#1581": {"cond": 82, "effects": [[97, 30]]}},
}


class Diff(unittest.TestCase):
    def roundtrip(self, a, b):
        out = copy.deepcopy(a)
        for c in K.diff(a, b):
            K.set_(out, c["path"], K.new_of(c))
        self.assertEqual(out, b)

    def test_leaf_and_keyed_records(self):
        b = copy.deepcopy(BASE)
        b["units"][0]["level_cells"]["HP"] = 12000
        b["units"].append({"code": "bbb_00", "level": 1, "level_cells": {"HP": 9000}})
        ch = K.diff(BASE["units"], b["units"])
        self.assertIn({"path": ["aaa_00@1", "level_cells", "HP"], "old": 10000, "new": 12000}, ch)
        self.assertIn({"path": ["bbb_00@1", "level_cells", "HP"], "new": 9000}, ch)
        self.roundtrip(BASE, b)

    def test_lists_are_one_leaf(self):
        b = copy.deepcopy(BASE)
        b["skillTuning"]["#1581"]["effects"].append([459, 50])
        ch = K.diff(BASE, b)
        self.assertEqual(ch, [{"path": ["skillTuning", "#1581", "effects"], "old": [[97, 30]],
                               "new": [[97, 30], [459, 50]]}])

    def test_removals_prune(self):
        b = copy.deepcopy(BASE)
        del b["units"][1]
        del b["weaponTuning"]["wg_x_00_00"]
        self.roundtrip(BASE, b)
        out = copy.deepcopy(BASE)
        for c in K.diff(BASE, b):
            K.set_(out, c["path"], K.new_of(c))
        self.assertEqual(len(out["units"]), 1)
        self.assertEqual(out["weaponTuning"], {})  # the section itself stays

    def test_real_events(self):
        ev_path = os.path.join(os.path.expanduser("~/Downloads/publicmilitaryunion"), "tools", "events.json")
        if not os.path.isfile(ev_path):
            self.skipTest("no server workspace")
        ev = json.load(open(ev_path, encoding="utf-8"))
        b = copy.deepcopy(ev)
        b["units"][0].setdefault("level_cells", {})["HP"] = 1
        b["units"] = b["units"][1:] + b["units"][:1]  # order of records doesn't matter
        b["weaponTuning"].pop(next(iter(b["weaponTuning"])))
        pkg = K.make(ev, b)
        self.assertTrue(all(c["path"][0] in K.BALANCE for c in pkg["changes"]))
        items = K.review(pkg, ev)
        out, n = K.apply(ev, items)
        self.assertEqual(n, len(items))
        self.assertEqual(K.master_hash(out), K.master_hash(b))
        self.assertEqual(out["banners"], ev["banners"])


class Review(unittest.TestCase):
    def setUp(self):
        b = copy.deepcopy(BASE)
        b["units"][0]["level_cells"]["HP"] = 12000
        b["units"][1]["level_cells"]["HP"] = 13000
        b["units"][0]["level_cells"]["5"] = 7
        b["weaponTuning"]["wg_x_00_00"]["levels"]["1"]["威力"] = 2400
        self.pkg = K.make(BASE, b, title="t")

    def test_states(self):
        mine = copy.deepcopy(BASE)
        mine["units"][1]["level_cells"]["HP"] = 11500  # owner changed it since: conflict
        mine["weaponTuning"]["wg_x_00_00"]["levels"]["1"]["威力"] = 2400  # already there
        st = {"/".join(it.path): (it.state, it.ticked, it.hidden) for it in K.review(self.pkg, mine)}
        self.assertEqual(st["units/aaa_00@1/level_cells/HP"], (K.CLEAN, True, False))
        self.assertEqual(st["units/aaa_00@2/level_cells/HP"], (K.CONFLICT, False, False))
        self.assertEqual(st["weaponTuning/wg_x_00_00/levels/1/威力"], (K.ALREADY, False, False))
        self.assertEqual(st["units/aaa_00@1/level_cells/5"], (K.CLEAN, True, True))
        out, n = K.apply(mine, K.review(self.pkg, mine))
        self.assertEqual(n, 2)
        self.assertEqual(out["units"][1]["level_cells"]["HP"], 11500)
        self.assertEqual(mine["units"][0]["level_cells"]["HP"], 10000)  # apply copies

    def test_only_ticks(self):
        pkg = K.make(BASE, K.read_bytes(self.zip(self.pkg))[0] and BASE, title="none")
        self.assertEqual(pkg["changes"], [])
        b = copy.deepcopy(BASE)
        b["units"][0]["level_cells"]["HP"] = 1
        b["units"][1]["level_cells"]["HP"] = 2
        pkg = K.make(BASE, b, only=[["units", "aaa_00@2", "level_cells", "HP"]])
        self.assertEqual([c["path"][1] for c in pkg["changes"]], ["aaa_00@2"])

    def zip(self, pkg, extra=None):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("package.json", json.dumps(pkg, ensure_ascii=False))
            for n, d in (extra or {}).items():
                z.writestr(n, d)
        return buf.getvalue()


class Files(unittest.TestCase):
    def pkg(self, **kw):
        return K.make(BASE, BASE, **kw)

    def test_roundtrip(self):
        from psu import unitpackage as UP
        unit = {"code": "abc_00", "from": "gfm_00", "model": "abc_00", "name": "A", "levels": 1,
                "stats": {"1": {"cost": 300, "hp": 13000}}, "weapons": {"main": ["we_zk2_00_00"]}}
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "a" + K.EXT)
            UP.write(p, unit, {"unit/ms/abc_00/abc_00_Mdl.bin": b"abc"})
            pkg, files = K.read(p)
            self.assertEqual(files, {"unit/ms/abc_00/abc_00_Mdl.bin": b"abc"})
            self.assertEqual((pkg["kind"], pkg["unit"]), ("unit", unit))
            for bad_unit, bad_files in (({**unit, "from": "x"}, {}), ({**unit, "stats": {"2": {"hp": 1}}}, {}),
                                        ({**unit, "stats": {"1": {"luck": 1}}}, {}),
                                        (unit, {"unit/ms/zk2_00/zk2_00_Mdl.bin": b"x"}),  # someone else's model
                                        (unit, {"ui/icon/x.gbo": b"x"})):
                with self.assertRaises(K.PackageError):
                    UP.write(os.path.join(d, "b" + K.EXT), bad_unit, bad_files)

    def test_from_folder(self):
        from psu import build, unitpackage as UP
        with tempfile.TemporaryDirectory() as d:
            build.write_files(d, {"unit/ms/abc_00/abc_00_Mdl.bin": b"m", "unit/ms/cmn_anim/ms_901_anim.fpk": b"a",
                                  "unit/ms/zk2_00/zk2_00_Mdl.bin": b"x"})
            entry = build.unit_json("abc_00", "zk2_00", "abc_00", "ms_901")
            entry["stats"] = {"1": {"hp": 12000}}
            build.write_unit_json(d, entry)
            path, left = UP.from_folder(d)
            pkg, files = K.read(path)
            self.assertEqual(sorted(files), ["unit/ms/abc_00/abc_00_Mdl.bin", "unit/ms/cmn_anim/ms_901_anim.fpk"])
            self.assertEqual(left, ["unit/ms/zk2_00/zk2_00_Mdl.bin"])
            self.assertEqual((pkg["unit"]["model"], pkg["unit"]["bank"], pkg["unit"]["stats"]),
                             ("abc_00", "ms_901", {"1": {"hp": 12000}}))

    def test_palette(self):
        import numpy as np
        from psu import unitpackage as UP
        chg = np.zeros((4, 4, 4), np.uint8)
        chg[:2, :, 3] = 1 << 4
        chg[2:, :, 3] = 7 << 4
        old = np.zeros((4, 4, 4), np.uint8)
        old[...] = (66, 81, 132, 255)
        new = old.copy()
        new[:2] = (153, 152, 134, 255)  # region 1 recoloured, region 7 kept
        palt = bytes(range(64))
        out = UP.palette_from_textures(palt, [(chg, old, new)])
        self.assertEqual(out, {"colors": {"1": [4 + 87, 5 + 71, 6 + 2]}})

    def test_refusals(self):
        good = self.pkg()
        bad = []
        for n in ("files/../x", "files//abs", "files/c:/x", "other.txt"):
            bad.append(Review.zip(None, good, {n: b"x"}))
        bal = copy.deepcopy(good)
        bal["changes"] = [{"path": ["banners", "x"], "old": [1], "new": [2]}]
        bad.append(Review.zip(None, bal))
        newer = dict(good, version=K.VERSION + 1)
        bad.append(Review.zip(None, newer))
        dup = copy.deepcopy(good)
        dup["changes"] = [{"path": ["units", "a"], "new": 1}] * 2
        bad.append(Review.zip(None, dup))
        bad.append(b"not a zip")
        for data in bad:
            with self.assertRaises(K.PackageError):
                K.read_bytes(data)


class PaintRegions(unittest.TestCase):
    def test_lost_regions(self):
        from psu import textures as T
        donor = {"00": {0: 500.0, 3: 200.0}, "01": {9: 100.0, 7: 300.0}}
        new = {"00": {0: 500.0, 3: 200.0, 12: 90.0}, "01": {7: 300.0}}
        self.assertEqual(T.lost_regions(donor, new), ([9], [12]))
        self.assertEqual(T.lost_regions(donor, donor), ([], []))


class IkAliases(unittest.TestCase):
    def test_new_suits_with_ik_helpers(self):
        from psu_suite import newweapons as W
        ev = {"newUnits": [{"code": "gfe_00", "from": "gfm_00"}, {"code": "sdg_00", "from": "zk2_00"},
                           {"code": "abc_00", "from": "gfm_00"}],
              "units": [{"code": "gfe_00", "level": 1, "equip": {"all": [["we_zk2_00_00", 0, ""], ["ik_gfm_00_00", 0, ""]]}},
                        {"code": "sdg_00", "level": 1, "equip": {"all": [["we_sdg_90_00", 0, ""]]}}]}
        self.assertEqual(W.ik_aliases(ev), [("gfe_00", "gfm_00"), ("abc_00", "gfm_00")])


class UnitDetails(unittest.TestCase):
    """psu.unitdetails.Catalog.check on a hand-made catalogue (no game or server data needed)"""

    def cat(self):
        from psu import unitdetails as D
        c = D.Catalog.__new__(D.Catalog)
        c.units = ["-", "gfm_00"]
        c.weapon_codes = [None, "we_gfm_00_00", "at_gfm_00_00", "sh_gfm_00_00", "ik_gfm_00_00", "at_all_05_00"]
        c._weapon_set = {w for w in c.weapon_codes if w}
        c._skill_set = {"msskill_01_01", "msskill_36_01"}

        class Equip:
            rows = [[1, 1, 0, 0, 3, 0, 0, 4, 0, 0, 5, 0, 0]]
        c.equip = {"UNIQUE": Equip}
        return c

    def test_check(self):
        c = self.cat()
        good = {"from": "gfm_00", "levels": 2, "stats": {"1": {"hp": 12000, "ranged_boost": -5, "turn_speed": 60.0},
                                                         "2": {"hp": 13000}},
                "skills": {"1": ["msskill_01_01"], "2": ["msskill_01_01", "msskill_36_01"]},
                "weapons": {"main": ["we_gfm_00_00"], "melee": ["at_gfm_00_00"]}}
        self.assertEqual(c.check(good), [])
        self.assertEqual(c.helpers("gfm_00"), ["sh_gfm_00_00", "ik_gfm_00_00", "at_all_05_00"])
        bad = copy.deepcopy(good)
        bad["stats"]["3"] = {"hp": 1}
        bad["stats"]["1"]["hp"] = 0
        bad["stats"]["1"]["luck"] = 3
        bad["skills"]["1"] = ["msskill_zz_01"] * 17
        bad["weapons"] = {"sub": ["we_nope_00"]}
        probs = c.check(bad)
        for text in ("Lv3", "HP must be above 0", "unknown stat 'luck'", "17 skills", "unknown skill 'msskill_zz_01'",
                     "Unknown weapon 'we_nope_00'", "no main weapon"):
            self.assertTrue(any(text in p for p in probs), (text, probs))
        self.assertTrue(c.check({**good, "from": "zzz_00"}))
        many = {**good, "weapons": {"main": ["we_gfm_00_00"], "sub": [f"w{i}" for i in range(14)]}}
        self.assertTrue(any("at most 16" in p for p in c.check(many, new_weapons=[f"w{i}" for i in range(14)])))

    def test_from_folder_details(self):
        from psu import unitpackage as UP
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "unit", "ms", "abc_00"))
            open(os.path.join(d, "unit", "ms", "abc_00", "abc_00_Mdl.bin"), "wb").write(b"m")
            open(os.path.join(d, "export_report.txt"), "w").write("r")
            json.dump({"code": "abc_00", "from": "gfm_00", "look": {"ユニットモデル": "abc_00"}},
                      open(os.path.join(d, "unit.json"), "w", encoding="utf-8"))
            path, left = UP.from_folder(d, details={"name": "A", "levels": 1, "stats": {"1": {"hp": 9}}, "x": 1})
            self.assertEqual(left, [])
            pkg, files = K.read(path)
            self.assertEqual(pkg["unit"]["name"], "A")
            self.assertEqual(pkg["unit"]["stats"], {"1": {"hp": 9}})
            self.assertNotIn("x", pkg["unit"])
            self.assertEqual(json.load(open(os.path.join(d, "unit.json"), encoding="utf-8"))["name"], "A")


if __name__ == "__main__":
    unittest.main()
