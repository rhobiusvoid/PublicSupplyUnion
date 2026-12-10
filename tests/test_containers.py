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
