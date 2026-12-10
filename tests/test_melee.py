import math
import unittest

from psu import melee
from psu.containers import cpk


class Melee(unittest.TestCase):
    def test_zaku_heat_hawk(self):
        try:
            p = cpk.PatchArchive()
        except FileNotFoundError as e:
            raise unittest.SkipTest(str(e))
        rows = melee.suit_melee(p, "zk2_00")
        self.assertTrue(rows)
        front = rows[0]["directions"]["front"]
        self.assertEqual(front["type"], "slash")
        e = front["rows"][0]
        pts = melee.arc_points(e)
        r = e["半径"]
        for x, y, z in pts:  # every point lies on the arc's circle around its centre
            dx, dy, dz = x - e["左右オフセット"], y - e["高さ"], z - e["前後オフセット"]
            self.assertAlmostEqual(math.sqrt(dx * dx + dy * dy + dz * dz), r, places=4)
        self.assertGreater(pts[0][2], 0, "a front swing starts in front of the suit")

    def test_strike_length(self):
        e = {"X": 1.0, "Y": 2.0, "Z": 3.0, "ヨー": 30.0, "ピッチ": -10.0, "射程": 20.0}
        a, b = melee.strike_points(e)
        self.assertAlmostEqual(math.dist(a, b), 20.0, places=4)


if __name__ == "__main__":
    unittest.main()
