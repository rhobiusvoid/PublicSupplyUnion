import math
import os
import tempfile
import unittest

import numpy as np

from psu.motion import bonemaps, motionfile, retarget
from psu.motion.bank import Bank, bank_path
from tests.gamefiles import archive


def _rx(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])


class BoneMaps(unittest.TestCase):
    def test_presets(self):
        mixamo = ["mixamorig:Hips", "mixamorig:Spine", "mixamorig:Spine1", "mixamorig:Spine2", "mixamorig:Neck",
                  "mixamorig:Head", "mixamorig:LeftShoulder", "mixamorig:LeftArm", "mixamorig:LeftForeArm",
                  "mixamorig:LeftHand", "mixamorig:LeftUpLeg", "mixamorig:LeftLeg", "mixamorig:LeftFoot"]
        parents = [-1, 0, 1, 2, 3, 4, 3, 6, 7, 8, 0, 10, 11]
        m = bonemaps.guess(mixamo, parents)
        self.assertEqual(m["Hips"], "mixamorig:Hips")
        self.assertEqual(m["Spine1"], "mixamorig:Spine2")  # the chest: the shoulders hang from it
        self.assertEqual(m["LeftForeArm"], "mixamorig:LeftForeArm")
        unreal = bonemaps.guess(["pelvis", "spine_01", "spine_03", "clavicle_l", "upperarm_l", "lowerarm_l", "hand_l",
                                 "thigh_r", "calf_r", "foot_r"])
        self.assertEqual((unreal["Hips"], unreal["LeftArm"], unreal["RightLeg"]), ("pelvis", "upperarm_l", "calf_r"))
        biped = bonemaps.guess(["Bip01 Pelvis", "Bip01 Spine", "Bip01 L Thigh", "Bip01 L Calf", "Bip01 R UpperArm"])
        self.assertEqual((biped["LeftUpLeg"], biped["LeftLeg"], biped["RightArm"]),
                         ("Bip01 L Thigh", "Bip01 L Calf", "Bip01 R UpperArm"))
        at = bonemaps.guess(["AT_Bip", "AT_L_Thigh", "AT_L_Knee", "AT_R_Elbow"])
        self.assertEqual((at["Hips"], at["LeftLeg"], at["RightForeArm"]), ("AT_Bip", "AT_L_Knee", "AT_R_Elbow"))


class MotionFileRetarget(unittest.TestCase):
    def test_file_round_trip_and_convert(self):
        """A tiny synthetic leg rig in Blender axes: the thigh swings 30 degrees forward and back over 20 frames;
        the converted clip's LeftUpLeg follows (in game axes, about x), the right leg too, nothing crashes."""
        names = ["Hips", "LeftUpLeg", "LeftLeg", "LeftFoot", "RightUpLeg", "RightLeg", "RightFoot"]
        parents = [-1, 0, 1, 2, 0, 4, 5]
        rest_t = [[0, 0, 1.0], [0.1, 0, -0.1], [0, 0, -0.45], [0, 0, -0.45], [-0.1, 0, -0.1], [0, 0, -0.45],
                  [0, 0, -0.45]]
        rest = [np.eye(3)] * len(names)
        F = 21
        world = np.zeros((F, len(names), 3, 3))
        for f in range(F):
            a = math.radians(30) * math.sin(2 * math.pi * f / (F - 1))
            for i in range(len(names)):
                world[f, i] = np.eye(3)
            for i in (1, 2, 3):  # left leg swings about Blender x (sideways axis)
                world[f, i] = _rx(a)
            for i in (4, 5, 6):
                world[f, i] = _rx(-a)
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "walk.npz")
            motionfile.save(p, names, parents, rest, rest_t, {"walk": (world, np.zeros((F, 3)))},
                            bone_map=bonemaps.guess(names, parents))
            src = motionfile.MotionFile(p)
            self.assertEqual(src.clips(), ["walk"])
            self.assertEqual(len(src.frames("walk")), F)
            g = archive()
            files = retarget.bank_files(g.read_stock(bank_path("ms_001")))
            out = retarget.convert(src, {"from": "walk", "fit": "native", "smooth": 0}, "a0_walk_fa0", files)
        self.assertTrue(out)
        low = [n for n in out if n.startswith("a0_walk_fa0_l")]
        self.assertTrue(low)
        from psu.motion import clip as C
        c = C.read(out[low[0]])
        b = Bank.parse("ms_001", g.read_stock(bank_path("ms_001")))
        i = b.skeleton.find("LeftUpLeg")
        t = c.track_of(i)
        xs = [c.sample(t, 0, [f])[0] for f in range(int(round(c.length)) + 1)]
        self.assertGreater(max(xs) - min(xs), 50)  # a 60-degree swing
        rt = c.track_of(b.skeleton.find("RightUpLeg"))
        rs = [c.sample(rt, 0, [f])[0] for f in range(int(round(c.length)) + 1)]
        self.assertLess(np.corrcoef(xs, rs)[0, 1], -0.9)  # the legs swing opposite


if __name__ == "__main__":
    unittest.main()
