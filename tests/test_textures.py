import os
import tempfile
import unittest

import numpy as np

from psu import check, dds, lod, textures
from psu.containers import fpk
from tests.gamefiles import archive


class Codec(unittest.TestCase):
    def test_synthetic_round_trips(self):
        rng = np.random.default_rng(1)
        flat = np.zeros((16, 16, 4), np.uint8)
        flat[...] = (200, 40, 90, 255)
        for fmt in ("DXT1", "DXT5", "RGBA"):  # flat blocks: one colour, to 5:6:5 precision
            got = dds.decode(dds.encode(flat, fmt)).astype(int)
            self.assertLessEqual(np.abs(got - flat).max(), 4, fmt)
            self.assertEqual(len(np.unique(got.reshape(-1, 4), axis=0)), 1, fmt)
        grad = np.zeros((64, 64, 4), np.uint8)
        grad[..., 0] = np.arange(64)[None, :] * 4
        grad[..., 1] = np.arange(64)[:, None] * 4
        grad[..., 3] = 255
        err = np.abs(dds.decode(dds.encode(grad, "DXT5")).astype(int) - grad).mean()
        self.assertLess(err, 3)
        noise = rng.integers(0, 256, (32, 32, 4), dtype=np.uint8)
        self.assertTrue((dds.decode(dds.encode(noise, "RGBA")) == noise).all())
        b = dds.encode(grad, "DXT1", mips=True)
        self.assertEqual(dds.info(b)[3], 7)  # 64 .. 1
        self.assertEqual(len(b), dds.size_of(b))
        self.assertEqual(dds.decode(b, 6).shape, (1, 1, 4))

    def test_categorical_resize_keeps_region_numbers(self):
        img = np.zeros((64, 64, 4), np.uint8)
        img[:, :32, 3], img[:, 32:, 3] = 96, 224
        small = dds.resize(img, 8, 8, categorical=True)
        self.assertEqual(set(np.unique(small[..., 3])), {96, 224})

    def test_png(self):
        img = np.random.default_rng(2).integers(0, 256, (20, 12, 4), dtype=np.uint8)
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "a.png")
            dds.write_png(p, img)
            self.assertTrue((dds.read_png(p) == img).all())


class SuitTextures(unittest.TestCase):
    def test_stock_images_re_encode_byte_for_byte_when_uncompressed(self):
        tx = textures.Textures(archive(), "zk2_00")
        self.assertEqual(tx.sets(), {"00": 9, "01": 6, "02": 13})
        self.assertEqual(tx.lod_sets()[2], ["02"])
        chg = tx.dds("00", "chg_n2")
        self.assertEqual(dds.like(chg, dds.decode(chg)), chg)
        bump = tx.get("01", "bump")
        self.assertEqual(bump.shape, (2048, 2048, 4))

    def test_put_and_files(self):
        g = archive()
        tx = textures.Textures(g, "zk2_00")
        red = np.zeros((256, 256, 4), np.uint8)
        red[...] = (255, 0, 0, 255)
        tx.put("00", "col", red)
        tx.put("00", "bump", np.full((256, 256, 4), 128, np.uint8))
        files = tx.files()
        self.assertEqual(set(files), {tx.pack_path, tx.tex_path})
        p = fpk.read(files[tx.pack_path])
        self.assertEqual(p.names(), fpk.read(g.read_stock(tx.pack_path)).names())  # order kept
        self.assertTrue((dds.decode(p["zk2_00_00_col.DDS"])[..., :3] == (255, 0, 0)).all())
        o, s = tx.model.texture_table()[tx._bump_record("00")]
        self.assertEqual(o % 0x100, 0)
        self.assertEqual(dds.info(files[tx.tex_path][o:o + s])[:3], (256, 256, b"DXT5"))
        rep = check.Report()
        check.check_paint_pack(rep, "zk2_00", files[tx.pack_path])
        self.assertEqual(rep.counts()["problem"], 0)

    def test_stock_paint_packs_pass_the_check(self):
        g = archive()
        for code in ("zk2_00", "gm__00", "sdg_00" if "color_change/bfcc/unit/sdg_00_bfcc.fpk" in g else "gf__00"):
            path = f"color_change/bfcc/unit/{code}_bfcc.fpk"
            if path not in g:
                continue
            rep = check.Report()
            check.check_paint_pack(rep, code, g.read_stock(path))
            self.assertEqual(rep.counts(), {"problem": 0, "warning": 0, "note": 0}, rep.text(5))


class FarModel(unittest.TestCase):
    def test_simplify_keeps_a_closed_surface_closed(self):
        # a UV-seamed cube grid: 6 faces of 8x8 quads, each face its own UV island (corners differ)
        P, T, pos = [], [], []
        key = {}
        for axis in range(3):
            for sign in (-1, 1):
                base = len(P)
                for i in range(9):
                    for j in range(9):
                        v = np.zeros(3)
                        v[axis] = sign
                        v[(axis + 1) % 3] = -1 + i / 4
                        v[(axis + 2) % 3] = -1 + j / 4
                        k = tuple(np.round(v, 6))
                        pos.append(key.setdefault(k, len(key)))
                        P.append(v)
                for i in range(8):
                    for j in range(8):
                        a, b, c, d = (base + i * 9 + j, base + (i + 1) * 9 + j, base + (i + 1) * 9 + j + 1,
                                      base + i * 9 + j + 1)
                        T += [(a, b, c), (a, c, d)] if sign > 0 else [(a, c, b), (a, d, c)]
        P, T, pos = np.array(P), np.array(T), np.array(pos)
        keep, tris = lod.simplify(P, T, 60, pos)
        self.assertLessEqual(len(tris), 200)
        edges = {}
        for t in tris:
            q = pos[t]
            for a, b in ((q[0], q[1]), (q[1], q[2]), (q[2], q[0])):
                edges[(min(a, b), max(a, b))] = edges.get((min(a, b), max(a, b)), 0) + 1
        self.assertTrue(all(n == 2 for n in edges.values()), "no holes, no cracks along the UV seams")
        corners = np.abs(P[np.unique(tris)]).max(1)
        self.assertTrue(np.allclose(corners, 1.0))  # every vertex left is a vertex of the cube surface

    def test_zaku_far_model(self):
        g = archive()
        tx = textures.Textures(g, "zk2_00")
        notes = lod.far_model(tx.model, tx, report=lambda m: None)
        far = [sm for sm in tx.model.submeshes if sm.mesh is not None and tx.model.meshes[sm.mesh].lod == 2][0]
        self.assertTrue(600 <= far.tri_count <= 2500, far.tri_count)
        self.assertFalse([n for n in notes if "not rebuilt" in n or "left as" in n])
        self.assertEqual(dds.info(tx.dds("02", "col"))[:2], (128, 128))
        with tempfile.TemporaryDirectory() as d:
            from psu import build
            build.write_files(d, build.model_files(g, "zk2_00", tx.model, changed=tx.files()))
            self.assertEqual(check.run(d, archive=g).counts()["problem"], 0)


if __name__ == "__main__":
    unittest.main()
