import unittest

import numpy as np

from psu import model as M
from tests.gamefiles import archive, sample


def models(default=40):
    g = archive()
    paths = [n[:-len("_Mdl.bin")] for n in g.names(suffix="_Mdl.bin") if n.startswith(("unit/ms/", "weapon/ms/"))]
    return g, sample(paths, default=default)


class ModelRoundTrip(unittest.TestCase):
    def test_relayout_rebuilds_game_models_identically(self):
        g, paths = models()
        for p in paths:
            with self.subTest(model=p):
                m = M.Model.from_game(g, p)
                before = m.to_bytes()
                m.relayout()
                self.assertEqual(m.to_bytes(), before)

    def test_geometry_is_sane(self):
        g, paths = models()
        for p in paths:
            m = M.Model.from_game(g, p)
            for sm in m.submeshes:
                with self.subTest(model=p, submesh=sm.index):
                    geo = m.geometry(sm)
                    if not sm.vert_count:
                        continue
                    pos = geo["positions"]
                    lo, hi = np.array(sm.aabb[0::2]), np.array(sm.aabb[1::2])
                    self.assertTrue(np.allclose(pos.min(0), lo, atol=1e-2) and np.allclose(pos.max(0), hi, atol=1e-2),
                                    "positions do not match the submesh bounds")
                    if sm.tri_count:
                        self.assertLess(geo["triangles"].max(), sm.vert_count)
                    if sm.skinned or sm.node >= 0:
                        self.assertLess(np.abs(geo["weights"].sum(1) - 1).max(), 0.01)
                        used = geo["bones"][geo["weights"] > 0]
                        self.assertTrue(((used >= 0) & (used < len(m.nodes))).all(), "weight on a missing node")
                    self.assertLess(np.abs(np.linalg.norm(geo["normals"], axis=1) - 1).max(), 0.05)

    def test_texture_table_matches_tex_file(self):
        g = archive()
        for p in ("unit/ms/zk2_00/zk2_00", "weapon/ms/we_zk2_00/we_zk2_00"):
            m = M.Model.from_game(g, p)
            dds = M.dds_entries(g.read(p + "_Tex.bin"))
            used = [r for r in m.texture_table() if r[1]]
            self.assertTrue(set(dds) <= set(used) | {d for d in dds if d[1] < 0x200}, p)

    def test_rigid_parts_ride_their_palette_bone(self):
        g = archive()
        m = M.Model.from_game(g, "unit/ms/zk2_00/zk2_00")
        visor = next(sm for sm in m.submeshes if m.material_names.get(sm.material) == "visor_type"
                     and m.meshes[sm.mesh].lod == 0)
        self.assertEqual(m.nodes[visor.node].name, "Head")

    def test_rewriting_unchanged_geometry_is_identical(self):
        g, paths = models(default=8)
        for p in paths:
            m = M.Model.from_game(g, p)
            before = m.to_bytes()
            for sm in m.submeshes:
                if not sm.vert_count:
                    continue
                with self.subTest(model=p, submesh=sm.index):
                    geo = m.geometry(sm)
                    m.replace_geometry(sm.index, geo["positions"], geo["normals"], geo["uvs"], geo["triangles"],
                                       geo["bones"], geo["weights"])
            self.assertEqual(m.to_bytes(), before, p)

    def test_edited_geometry_reads_back(self):
        g = archive()
        m = M.Model.from_game(g, "unit/ms/zk2_00/zk2_00")
        sm = max(m.submeshes, key=lambda x: x.vert_count)
        geo = m.geometry(sm)
        P = geo["positions"] * 1.1
        tris = geo["triangles"][: len(geo["triangles"]) // 2]
        m.replace_geometry(sm.index, P, geo["normals"], geo["uvs"], tris, geo["bones"], geo["weights"])
        back = M.Model(*m.to_bytes())
        g2 = back.geometry(sm.index)
        self.assertTrue(np.allclose(g2["positions"], P, atol=1e-4))
        self.assertEqual(len(g2["triangles"]), len(tris))
        self.assertLess(np.abs(g2["weights"] - geo["weights"]).max(), 0.01)
        self.assertTrue(np.allclose(back.submeshes[sm.index].aabb[1::2], P.max(0), atol=1e-4))

    def test_rename(self):
        g = archive()
        m = M.Model.from_game(g, "unit/ms/zk2_00/zk2_00")
        self.assertGreater(m.rename("zk2_00", "psu_00"), 0)
        self.assertTrue(any("psu_00" in n for n in m.material_names.values()))
        self.assertIn("Spine1", m.node_names.values())


if __name__ == "__main__":
    unittest.main()


class BoneLists(unittest.TestCase):
    def test_extend_palette_keeps_everything_else(self):
        g = archive()
        p = "unit/ms/gfm_00/gfm_00"
        if p + "_Mdl.bin" not in set(g.names(suffix="_Mdl.bin")):
            self.skipTest("no gfm_00 in this game")
        m = M.Model.from_game(g, p)
        before = {sm.index: m.geometry(sm) for sm in m.submeshes if sm.vert_count}
        names, mats = dict(m.node_names), dict(m.material_names)
        mesh = next(me.index for me in m.meshes if m.nodes[me.node].name == "obj_00_up")
        others = {me.index: me.palette for me in m.meshes if me.index != mesh}
        old = m.meshes[mesh].palette
        new = m.extend_palette(mesh, ["LeftFinger1", "LeftFinger2", "LeftFinger3", "LeftHand"])
        self.assertEqual(new[:len(old)], old)
        self.assertEqual([m.nodes[b].name for b in new[len(old):]], ["LeftFinger1", "LeftFinger2", "LeftFinger3"])
        m2 = M.Model(*m.to_bytes())  # read back from the bytes
        self.assertEqual(m2.meshes[mesh].palette, new)
        self.assertEqual({me.index: me.palette for me in m2.meshes if me.index != mesh}, others)
        self.assertEqual((m2.node_names, m2.material_names), (names, mats))
        for sm in m2.submeshes:
            if sm.vert_count:
                a, b = before[sm.index], m2.geometry(sm)
                for k in ("positions", "bones", "weights", "triangles"):
                    np.testing.assert_array_equal(a[k], b[k])
        self.assertEqual(m.extend_palette(mesh, ["LeftFinger1"]), new)  # already there: no change
