import importlib
import os
import pkgutil
import tempfile
import unittest

import numpy as np

import psu_suite
from psu.motion import bonemaps, motionfile


class Suite(unittest.TestCase):
    def test_every_module_imports(self):
        try:
            import tkinter  # noqa: F401  (the legacy modules use it; Blender's own Python has none)
        except ImportError:
            raise unittest.SkipTest("no tkinter in this Python: the suite runs on a normal Python")
        try:
            import imgui_bundle  # noqa: F401
            gui = True
        except ImportError:
            gui = False
        for m in pkgutil.iter_modules(psu_suite.__path__):
            if m.name == "__main__":  # starts the app
                continue
            if not gui and m.name in ("app", "ui", "tabs", "tuning", "columns", "tab_gamedata", "tab_launcher",
                                      "tab_saves", "smoke"):
                continue
            importlib.import_module(f"psu_suite.{m.name}")

    def test_motion_import_from_a_motion_file(self):
        """events.json motionImports {"source": {"kind": "file", "path"}}: the server path builds the clip"""
        from psu_suite import animbank
        from psu.motion import retarget
        from tests.gamefiles import archive
        names = ["Hips", "LeftUpLeg", "LeftLeg", "LeftFoot", "RightUpLeg", "RightLeg", "RightFoot"]
        parents = [-1, 0, 1, 2, 0, 4, 5]
        rest_t = [[0, 0, 1], [0.1, 0, -0.1], [0, 0, -0.45], [0, 0, -0.45], [-0.1, 0, -0.1], [0, 0, -0.45],
                  [0, 0, -0.45]]
        world = np.tile(np.eye(3), (11, len(names), 1, 1))
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "m.npz")
            motionfile.save(p, names, parents, [np.eye(3)] * len(names), rest_t, {"stand": (world, np.zeros((11, 3)))},
                            bone_map=bonemaps.guess(names, parents))
            src = animbank.motion_source({"kind": "file", "path": p})
            from psu.motion.bank import bank_path
            files = retarget.bank_files(archive().read_stock(bank_path("ms_001")))
            out = retarget.apply(files, {"a0_base_fa0": {"from": "stand", "fit": "native"}}, src)
        self.assertTrue(any(out[n] != files[n] for n in out if n.startswith("a0_base_fa0_")))
        with self.assertRaises(ValueError):
            animbank.motion_source({"kind": "nope"})


class SecondFormAim(unittest.TestCase):
    def test_second_form_gets_the_2_and_3_sets(self):
        from psu_suite import animbank
        clip = b"BFANIMH" + bytes(9)
        files = {"a0_base_fa0_t5_anim.bin": clip, "x1_atck_fa0_t1_anim.bin": clip + b"x",
                 "a2_run__fa0_t5_anim.bin": b"own", "ms_768_has_anim.bin": b"h"}
        out = animbank.form2_aim(files)
        self.assertEqual(out["a2_base_fa0_t5_anim.bin"], clip)
        self.assertEqual(out["x3_atck_fa0_t1_anim.bin"], clip + b"x")
        self.assertEqual(out["a2_run__fa0_t5_anim.bin"], b"own")  # a clip the pack has stays
        self.assertNotIn("m2_768_has_anim.bin", out)
        self.assertEqual(len(out), 6)

    def test_only_banks_with_a_second_form(self):
        from psu_suite import animbank
        units = [{"code": "a", "look": {"ユニットアニメ": "b1"}},
                 {"code": "b", "form_of": "a", "look": {"ユニットアニメ": "b1"}},
                 {"code": "c", "look": {"ユニットアニメ": "b2"}}]
        self.assertTrue(animbank.has_second_form("b1", units))
        self.assertFalse(animbank.has_second_form("b2", units))


class PooledStrings(unittest.TestCase):
    def test_rows_given_one_new_string_share_its_offset(self):
        # the game groups a model's unit_emissive rows by the modelCode cells' string pointers
        from psu.containers import cpk
        from psu_suite import csvb, events_build as E
        try:
            b = cpk.PatchArchive().read("unit_emissive.bin")
        except FileNotFoundError as e:
            raise unittest.SkipTest(str(e))
        n = len(E.table_rows(b, "UNIQUE"))
        b = E.set_rows(b, "UNIQUE", n + 2, template_row=0)
        for k in (n, n + 1):
            b = E.set_cells(b, "UNIQUE", k, {0: "psu_zz", 2: "emi_id01"})
        _, ds, hdr = csvb.parse_bytes(bytes(b))
        d = {x["name"]: x for x in ds}["UNIQUE"]
        offs, _ = csvb.layout(d)
        cell = lambda r, c: bytes(b[d["dataoff"] + r * d["stride"] + offs[c]:][:8])
        self.assertEqual(cell(n, 0), cell(n + 1, 0))
        self.assertEqual(cell(n, 2), cell(0, 2) if E.table_rows(b, "UNIQUE")[0][2] == "emi_id01" else cell(n + 1, 2))
        self.assertEqual(E.table_rows(b, "UNIQUE")[n + 1][:3], ["psu_zz", E.table_rows(b, "UNIQUE")[0][1], "emi_id01"])


if __name__ == "__main__":
    unittest.main()


class NoQuickGroups(unittest.TestCase):
    """uiscript.no_quick_groups on a script shaped like the game's window0109.lua (no game files needed)"""

    def test_group_check_becomes_false(self):
        from psu_suite import uiscript as U
        check = ('return ((PARAMETER("GETVALUE",matchTypeObject) == 1) and PARAMETER("GETVALUE",selModeIdObject,'
                 'cursorIndex - 1) ~= 11 and not PARAMETER("GETVALUE",disableGroupListObject,cursorIndex - 1))')
        src = ("local x = 1\r\nIsEnableGroup = function ()\r\n" + check + "\r\nend\r\nMain()\r\n").encode()
        out = U.no_quick_groups(src)
        self.assertIn(b"IsEnableGroup = function ()\r\nreturn false\r\nend\r\n", out)
        self.assertNotIn(b"matchTypeObject", out)
        self.assertEqual(len(out) % 16, 0)
        with self.assertRaises(ValueError):  # another game version: refuse rather than ship a half-edited script
            U.no_quick_groups(b"IsEnableGroup = function ()\r\nreturn true\r\nend\r\n")


class ShieldBash(unittest.TestCase):
    def test_make_and_drop(self):
        from psu_suite import events_build as E
        game_all = [["wg_x_00_00", 0, ""], ["sh_x_00_00", 0, ""], ["at_all_00_00", 0, ""]]
        ev = {"units": [{"code": "x_00", "level": 2, "level_cells": {"HP": 1}}], "animCopies": [{"from": "a", "to": "b", "clips": ["k"]}]}
        E.make_shield_bash(ev, "sh_x_00_00", "x_00", "sh_hvg_00_00", "hvg_00", "sh_x_90_00", "X Shield Bash", game_all)
        w = ev["newWeapons"][0]
        self.assertEqual((w["from"], w["model_from"], w["icon_from"]), ("sh_hvg_00_00", "sh_x_00_00", "sh_x_00_00"))
        self.assertEqual(ev["weaponRows"]["sh_x_90_00"]["melee"], {"x_00": {"from": "hvg_00"}})
        self.assertEqual([e[0] for e in ev["units"][0]["equip"]["all"]],
                         ["wg_x_00_00", "sh_x_00_00", "sh_x_90_00", "at_all_00_00"])  # right after the shield
        self.assertEqual(len([c for c in ev["animCopies"] if c.get("shieldBash")]), 2)
        E.drop_shield_bash(ev, "sh_x_90_00")
        ev["newWeapons"].pop()
        self.assertNotIn("weaponRows", ev)
        self.assertEqual(ev["animCopies"], [{"from": "a", "to": "b", "clips": ["k"]}])
        self.assertNotIn("sh_x_90_00", [e[0] for e in ev["units"][0]["equip"]["all"]])

    def test_default_row_style(self):
        from psu_suite import events_build as E
        ev = {}
        E.make_shield_bash(ev, "sh_x_00_00", "x_00", "sh_c1k_00_00", "c1k_00", "sh_x_90_00", "B", [], donor_row_own=False)
        self.assertNotIn("weaponRows", ev)
        self.assertEqual(ev["units"], [{"code": "x_00", "level": 1, "equip": {"all": [["sh_x_90_00", 0, ""]]}}])

    def test_shield_outside_the_list_goes_above_the_actions(self):
        from psu_suite import events_build as E
        ev = {}
        E.make_shield_bash(ev, "sh_x_00_00", "x_00", "sh_hvg_00_00", "hvg_00", "sh_x_90_00", "B",
                           [["wg_x_00_00", 0, ""], ["at_all_00_00", 0, ""], ["at_all_04_00", 0, ""]])
        self.assertEqual([e[0] for e in ev["units"][0]["equip"]["all"]], ["wg_x_00_00", "sh_x_90_00", "at_all_00_00", "at_all_04_00"])


class InfightOrder(unittest.TestCase):
    def test_suit_rows_stay_above_the_generic_default(self):
        """2026-12-17: a new suit's row after its number's generic default row became every other suit's swing"""
        from psu_suite import events_build as E, suite_data
        try:
            wp = suite_data.PatchData().bin("weapon_param.bin")  # the server's captured data patch
        except (OSError, ValueError, KeyError) as e:
            raise unittest.SkipTest(f"no data patch: {e}")
        rows = E.table_rows(wp, "INFIGHT")
        h0 = E.fnv1("0")
        src = next(i for i, r in enumerate(rows) if r[0] == 1 and r[1] != 0)
        b = E.set_rows(wp, "INFIGHT", len(rows) + 1, template_row=src)
        b = E.set_numbers(b, "INFIGHT", {len(rows): {1: 768}})
        out = E.table_rows(E.sort_infight(b), "INFIGHT")
        ones = [r for r in out if r[0] == 1]
        self.assertEqual((ones[-1][1], ones[-1][2]), (0, h0))
        self.assertIn(768, [r[1] for r in ones])
        for no in {r[0] for r in out}:  # every number: no suit row after its generic default
            grp = [r for r in out if r[0] == no]
            d = [i for i, r in enumerate(grp) if r[1] == 0 and r[2] == h0]
            self.assertTrue(not d or all(r[1] == 0 for r in grp[d[-1]:]), no)

    def test_guard_catches_a_row_after_the_default(self):
        """the 2026-12-17 bug: a new suit's row after the generic default -> stock suits flagged; sorted -> clean"""
        from psu_suite import events_build as E, suite_data
        try:
            d = suite_data.PatchData()
            wp, eq = d.bin("weapon_param.bin"), d.bin("weapon_equip_param.bin")
        except (OSError, ValueError, KeyError) as e:
            raise unittest.SkipTest(f"no data patch: {e}")
        rows = E.table_rows(wp, "INFIGHT")
        ucodes = [r[0] for r in E.table_rows(d.bin("unit_param.bin"), "UNIQUE")]
        src = next(i for i, r in enumerate(rows) if r[0] == 1 and r[1] != 0)
        b = E.set_rows(wp, "INFIGHT", len(rows) + 1, template_row=src)
        h = E.table_header(b, "INFIGHT")
        b = E.set_numbers(b, "INFIGHT", {len(rows): {1: 768, h.index("後挌闘移動速度"): 220.0}})  # appended = after
        from psu_suite import rotation as R
        old_sort = R.csvb_replace  # the old key: number only (stable) = the row lands after the default
        _, ds, hdr = E._parse(b)
        dd = {x["name"]: x for x in ds}["INFIGHT"]
        raw = [b[dd["dataoff"] + i * dd["stride"]:dd["dataoff"] + (i + 1) * dd["stride"]] for i in range(dd["rows"])]
        rr = E.table_rows(b, "INFIGHT")
        bad_b = old_sort(b, {"INFIGHT": [raw[i] for i in sorted(range(len(raw)), key=lambda i: rr[i][0])]})
        bad = E.melee_guard(wp, bad_b, eq, eq, ucodes, {}, {})
        self.assertTrue(any(w == "at_gm__00_00" for _, w, _, _ in bad), bad[:3])
        self.assertEqual(E.melee_guard(wp, E.sort_infight(b), eq, eq, ucodes, {}, {}), [])
        self.assertEqual(E.melee_guard(wp, wp, eq, eq, ucodes, {}, {}), [])
