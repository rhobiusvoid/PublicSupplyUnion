import os
import tempfile
import unittest

from psu import build, model as M
from psu.containers import cpk, fpk
from tests.gamefiles import archive


class Build(unittest.TestCase):
    def test_new_model_name_package(self):
        g = archive()
        m = M.Model(g.read_stock("unit/ms/zk2_00/zk2_00_Mdl.bin"), g.read_stock("unit/ms/zk2_00/zk2_00_Vtx.bin"))
        files = build.model_files(g, "zk2_00", m, "zk9_00")
        for suffix in ("_Mdl.bin", "_Vtx.bin", "_Tex.bin", "_FWMdl.bin", "_collision.bin", "_fcmd.fcmd"):
            self.assertIn("unit/ms/zk9_00/zk9_00" + suffix, files)
        back = M.Model(files["unit/ms/zk9_00/zk9_00_Mdl.bin"], files["unit/ms/zk9_00/zk9_00_Vtx.bin"])
        self.assertTrue(any(n.startswith("zk9_00_") for n in back.material_names.values()))
        stock = fpk.read(g.read_stock("color_change/bfcc/unit/zk2_00_bfcc.fpk"))
        pack = fpk.read(files["color_change/bfcc/unit/zk9_00_bfcc.fpk"])
        self.assertEqual(pack.names(), [n.replace("zk2_00", "zk9_00") for n in stock.names()])  # order kept
        self.assertEqual(pack.align, stock.align)

    def test_same_name_is_just_the_model(self):
        g = archive()
        m = M.Model(g.read_stock("unit/ms/zk2_00/zk2_00_Mdl.bin"), g.read_stock("unit/ms/zk2_00/zk2_00_Vtx.bin"))
        files = build.model_files(g, "zk2_00", m)
        self.assertEqual(sorted(files), ["unit/ms/zk2_00/zk2_00_Mdl.bin", "unit/ms/zk2_00/zk2_00_Vtx.bin"])

    def test_every_stock_model_name_is_accepted(self):
        from psu import suits
        for m in suits.models():
            build.check_name(m, m)

    def test_names_are_checked(self):
        for bad in ("zk9_0", "ZK9_00", "zk9-00", "zk9_000"):
            with self.assertRaises(ValueError):
                build.check_name("zk2_00", bad)

    def test_viewed_mod_folder_wins_but_not_for_builders(self):
        g = archive()
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "unit", "ms", "zk2_00")
            os.makedirs(p)
            with open(os.path.join(p, "zk2_00_fcmd.fcmd"), "wb") as f:
                f.write(b"mod")
            a = cpk.GameArchive(g.game_dir, overlays=[d])
            self.assertEqual(a.read("unit/ms/zk2_00/zk2_00_fcmd.fcmd"), b"mod")
            self.assertNotEqual(a.read_stock("unit/ms/zk2_00/zk2_00_fcmd.fcmd"), b"mod")


if __name__ == "__main__":
    unittest.main()
