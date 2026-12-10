import unittest

from psu import fcmd
from tests.gamefiles import archive, sample


class FcmdRoundTrip(unittest.TestCase):
    def test_game_files_rewrite_identically(self):
        g = archive()
        for n in sample(g.names(prefix="unit/ms/", suffix="_fcmd.fcmd"), default=40):
            with self.subTest(file=n):
                b = g.read(n)
                self.assertEqual(fcmd.write(fcmd.read(b)), b)

    def test_copy_tables_brings_called_tables(self):
        g = archive()
        src = fcmd.read(g.read("unit/ms/zk2_00/zk2_00_fcmd.fcmd"))
        dst = fcmd.read(g.read("unit/ms/gm__00/gm__00_fcmd.fcmd"))
        name = next(n for n, _ in src.tables if src.calls(n))
        written = dst.copy_tables(src, [name], rename={name: "psu_test"})
        back = fcmd.read(fcmd.write(dst))
        self.assertIn("psu_test", back.index)
        for c in src.calls(name):
            self.assertIn(c, back.index)
        self.assertEqual(len(written), len(set(written)))


if __name__ == "__main__":
    unittest.main()
