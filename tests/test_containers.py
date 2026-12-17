import unittest

from psu.containers import fpk
from tests.gamefiles import archive, sample


class FpkRoundTrip(unittest.TestCase):
    def test_game_packs_rewrite_identically(self):
        g = archive()
        names = [n for n in g.names(suffix=".fpk")]
        for n in sample(names, default=80):
            with self.subTest(pack=n):
                b = g.read(n)
                self.assertEqual(fpk.read(b).to_bytes(), b)

    def test_new_entry_follows_the_pack_order(self):
        p = fpk.Fpk([("a_x", b"1"), ("c_x", b"3")])
        p["B_x"] = b"2"
        self.assertEqual(p.names(), ["a_x", "B_x", "c_x"])
        q = fpk.Fpk([("z_model.bfccbin", b"1"), ("a_col.DDS", b"2")], align=256, sort=False)
        q["b_gloss.DDS"] = b"3"
        self.assertEqual(q.names(), ["z_model.bfccbin", "a_col.DDS", "b_gloss.DDS"])
        self.assertEqual(fpk.read(q.to_bytes()).names(), q.names())


if __name__ == "__main__":
    unittest.main()


class CachePrune(unittest.TestCase):
    def test_least_recently_used_go_first(self):
        import os
        import tempfile
        from psu.containers import cpk
        with tempfile.TemporaryDirectory() as d:
            for i in range(5):
                p = os.path.join(d, f"f{i}")
                with open(p, "wb") as f:
                    f.write(b"x" * 100)
                os.utime(p, (1000 + i, 1000 + i))  # f0 oldest
            os.utime(os.path.join(d, "f0"), (5000, 5000))  # f0 used recently
            self.assertEqual(cpk.prune_cache(d, cap=250), (3, 300))
            self.assertEqual(sorted(os.listdir(d)), ["f0", "f4"])
