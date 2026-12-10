import unittest

from psu import catalogue, check, model as M
from psu.motion.bank import Bank
from tests.gamefiles import archive


class Check(unittest.TestCase):
    def test_stock_files_are_clean(self):
        g = archive()
        rep = check.Report()
        b = Bank.from_game("ms_001", g)
        check.check_bank(rep, b, b)
        p = "weapon/ms/we_zk2_00/we_zk2_00"
        check.check_model(rep, "we_zk2_00", g.read(p + "_Mdl.bin"), g.read(p + "_Vtx.bin"), g.read(p + "_Tex.bin"))
        self.assertEqual([i for i in rep.items if i[0] != "note"], [])

    def test_texture_table_from_another_file_is_a_problem(self):
        g = archive()
        p, q = "weapon/ms/we_zk2_01/we_zk2_01", "weapon/ms/we_zk2_00/we_zk2_00"
        rep = check.Report()  # the HMG bug: we_zk2_01's model with we_zk2_00's textures
        check.check_model(rep, "hmg", g.read(p + "_Mdl.bin"), g.read(p + "_Vtx.bin"), g.read(q + "_Tex.bin"))
        self.assertTrue(any(i[0] == "problem" and "texture table" in i[2] for i in rep.items))

    def test_loop_twins_and_missing_masks(self):
        g = archive()
        donor = Bank.from_game("ms_001", g)
        b = Bank.from_game("ms_001", g)
        idle = "a0_base_fa0_ln_anim.bin"
        b.pack["a0_base_fa0_ll_anim.bin"] = b.pack[idle]  # a twin, and no has_anim entry for it
        rep = check.Report()
        check.check_bank(rep, b, donor)
        texts = [i[2] for i in rep.items if i[0] == "problem"]
        self.assertTrue(any("looping and the one-shot" in t for t in texts))
        self.assertTrue(any("has_anim" in t for t in texts))

    def test_catalogue(self):
        p = catalogue.parse("a1_base_fa0_ll_anim.bin")
        self.assertTrue(p["space"] and p["looping"] and not p["upper"])
        self.assertEqual(catalogue.describe("x0_atck_fd_un"),
                         "melee attack, forward d, ground, stance x, upper body, one-shot")


if __name__ == "__main__":
    unittest.main()
