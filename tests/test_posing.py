import math
import unittest

import numpy as np

from psu import model as M, posing, suits
from psu.motion.bank import Bank
from tests.gamefiles import archive


class Posing(unittest.TestCase):
    def test_bind_locals_rebuild_bind_worlds(self):
        g = archive()
        m = M.Model.from_game(g, suits.model_path("zk2_00"))
        L, W = posing.bind_locals(m), posing.bind_worlds(m)
        for i, n in enumerate(m.nodes):
            w = (W[n.parent] @ L[i]) if n.parent >= 0 else L[i]
            self.assertTrue(np.allclose(w, W[i], atol=1e-5), n.name)

    def test_static_track_poses_its_rest_values(self):
        g = archive()
        m = M.Model.from_game(g, suits.model_path("zk2_00"))
        b = Bank.from_game("ms_001", g)
        c = b.clip(b.clip_names("a0_base_fa0")[0])
        p = posing.ClipPoser(m, b.skeleton, [c])
        S = p.sample([0])
        for ni, (clip, t) in p.tracks.items():
            r = t.rest
            want = posing.euler_zyx(*(clip.sample(t, s, [0])[0] for s in (0, 1, 2)))
            self.assertTrue(np.allclose(S[ni][0][:3, :3], want), m.nodes[ni].name)
            self.assertTrue(np.allclose(S[ni][0][:3, 3], [clip.sample(t, s, [0])[0] for s in (3, 4, 5)]))

    def test_euler_order_is_z_y_x(self):
        R = posing.euler_zyx(90, 0, 0)  # +90 about x takes y to z
        self.assertTrue(np.allclose(R @ [0, 1, 0], [0, 0, 1]))
        R = posing.euler_zyx(0, 90, 90)  # x first rotated about y, then z
        self.assertTrue(np.allclose(R @ [1, 0, 0], [0, 0, -1]))

    def test_euler_round_trip(self):
        rng = np.random.default_rng(3)
        for x, y, z in rng.uniform(-170, 170, (200, 3)):
            y = y / 2  # away from gimbal lock
            back = posing.matrix_to_euler_zyx(posing.euler_zyx(x, y, z))
            self.assertTrue(np.allclose(posing.euler_zyx(*back), posing.euler_zyx(x, y, z), atol=1e-9))

    def test_clip_rewritten_from_its_own_pose_reads_the_same(self):
        g = archive()
        m = M.Model.from_game(g, suits.model_path("zk2_00"))
        b = Bank.from_game("ms_001", g)
        name = b.clip_names("a0_walk_fa0")[0]
        c = b.clip(name)
        p = posing.ClipPoser(m, b.skeleton, [c])
        S = p.sample()
        for ni, (clip, t) in list(p.tracks.items())[:20]:
            bone = b.skeleton.find(m.nodes[ni].name)
            near = [clip.sample(t, s, [0])[0] for s in (0, 1, 2)]
            rot, _ = posing.locals_to_curves(S[ni], near)
            before = np.array([clip.sample(t, s, range(p.length + 1)) for s in (0, 1, 2)]).T
            self.assertLess(np.abs(rot - before).max(), 1e-6)
            c.set_dense(bone, 0, rot.tolist())
        c2 = type(c).parse(c.to_bytes())
        p2 = posing.ClipPoser(m, b.skeleton, [c2])
        S2 = p2.sample()
        for ni in list(p.tracks)[:20]:
            self.assertLess(np.abs(S2[ni][:, :3, :3] - S[ni][:, :3, :3]).max(), 0.02)

    def test_bank_rename(self):
        g = archive()
        b = Bank.from_game("ms_001", g)
        b.rename("ms_900")
        back = Bank.parse("ms_900", b.to_bytes())
        self.assertEqual(back.skel_name, "ms_900_skel.bin")
        self.assertEqual(len(back.clip_names()), len(Bank.from_game("ms_001", g).clip_names()))

    def test_clip_groups(self):
        g = posing.group_clips(["a0_walk_fa0_ul_anim.bin", "a0_walk_fa0_ll_anim.bin", "x0_atck_fd_un_anim.bin"])
        self.assertEqual(sorted(g), ["a0_walk_fa0", "x0_atck_fd"])


if __name__ == "__main__":
    unittest.main()
