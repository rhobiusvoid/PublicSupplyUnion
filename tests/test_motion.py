import struct
import unittest

from psu.containers import fpk
from psu.motion import bank as B, clip as C, skeleton as S
from tests.gamefiles import archive, sample


def banks(default=6):
    g = archive()
    return g, sample(g.names(prefix="unit/ms/cmn_anim/", suffix="_anim.fpk"), default=default)


class MotionRoundTrip(unittest.TestCase):
    def test_clips_masks_skeletons_rewrite_identically(self):
        g, names = banks()
        for path in names:
            p = fpk.read(g.read(path))
            for n, b in p.items():
                with self.subTest(bank=path, file=n):
                    if B.is_clip(n):
                        c = C.read(b)
                        self.assertEqual(c.to_bytes(), b)
                        for t in c.tracks:  # every curve decodes and re-encodes to the same keys
                            for s in range(8):
                                keys = c.curve_keys(t, s)
                                if keys and not t.is_float(s):
                                    st = 16 * t.slot(s)[0]
                                    self.assertEqual(b"".join(struct.pack("<H2e", int(f), v, m) for f, v, m in keys),
                                                     c.keys[st:st + 6 * len(keys)])
                    elif n.endswith("_has_anim.bin"):
                        self.assertEqual(B.Masks.parse(b).to_bytes(), b)
                    elif n.endswith("_skel.bin"):
                        self.assertEqual(S.read(b).to_bytes(), b)

    def test_bank_rewrites_identically(self):
        g, names = banks(default=3)
        for path in names:
            b = g.read(path)
            name = path.split("/")[-1][:-len("_anim.fpk")]
            with self.subTest(bank=path):
                self.assertEqual(B.Bank.parse(name, b).to_bytes(), b)

    def test_set_dense_keeps_the_curve(self):
        g = archive()
        bank = B.Bank.from_game("ms_001", g)
        name = bank.clip_names("a0_walk_fa0")[0]
        c = bank.clip(name)
        bone = next(i for i in c.bones() if c.track_of(i).animated(0))
        t = c.track_of(bone)
        n = int(c.length)
        frames = list(range(n + 1))
        before = list(zip(*(c.sample(t, s, frames) for s in (0, 1, 2))))
        c.set_dense(bone, 0, before)
        c2 = C.read(c.to_bytes())
        after = list(zip(*(c2.sample(c2.track_of(bone), s, frames) for s in (0, 1, 2))))
        worst = max(abs(a - b) for x, y in zip(before, after) for a, b in zip(x, y))
        self.assertLess(worst, 0.6, "re-keyed curve strays from the original")

    def test_copy_clips_between_banks(self):
        g = archive()
        dst = B.Bank.from_game("ms_016", g)
        src = B.Bank.from_game("ms_056", g)
        names = src.clip_names("k0_")[:3]
        copied, _ = dst.copy_from(src, names, replace=True)
        back = B.Bank.parse("ms_016", dst.to_bytes())
        for n in copied:
            c = back.clip(n)
            self.assertEqual(len(c.bone_map), back.skeleton.n)
            self.assertIsNotNone(back.masks.get(B.clip_key(n)))


if __name__ == "__main__":
    unittest.main()
