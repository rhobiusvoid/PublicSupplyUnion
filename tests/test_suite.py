import importlib
import os
import pkgutil
import tempfile
import unittest

import numpy as np

import psu_suite
from psu.motion import bonemaps, motionfile


class Suite(unittest.TestCase):
    def test_every_module_imports(self):
        try:
            import tkinter  # noqa: F401  (the legacy modules use it; Blender's own Python has none)
        except ImportError:
            raise unittest.SkipTest("no tkinter in this Python: the suite runs on a normal Python")
        try:
            import imgui_bundle  # noqa: F401
            gui = True
        except ImportError:
            gui = False
        for m in pkgutil.iter_modules(psu_suite.__path__):
            if m.name == "__main__":  # starts the app
                continue
            if not gui and m.name in ("app", "ui", "tabs", "tuning", "columns", "tab_gamedata", "tab_launcher",
                                      "tab_saves", "smoke"):
                continue
            importlib.import_module(f"psu_suite.{m.name}")

    def test_motion_import_from_a_motion_file(self):
        """events.json motionImports {"source": {"kind": "file", "path"}}: the server path builds the clip"""
        from psu_suite import animbank
        from psu.motion import retarget
        from tests.gamefiles import archive
        names = ["Hips", "LeftUpLeg", "LeftLeg", "LeftFoot", "RightUpLeg", "RightLeg", "RightFoot"]
        parents = [-1, 0, 1, 2, 0, 4, 5]
        rest_t = [[0, 0, 1], [0.1, 0, -0.1], [0, 0, -0.45], [0, 0, -0.45], [-0.1, 0, -0.1], [0, 0, -0.45],
                  [0, 0, -0.45]]
        world = np.tile(np.eye(3), (11, len(names), 1, 1))
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "m.npz")
            motionfile.save(p, names, parents, [np.eye(3)] * len(names), rest_t, {"stand": (world, np.zeros((11, 3)))},
                            bone_map=bonemaps.guess(names, parents))
            src = animbank.motion_source({"kind": "file", "path": p})
            from psu.motion.bank import bank_path
            files = retarget.bank_files(archive().read_stock(bank_path("ms_001")))
            out = retarget.apply(files, {"a0_base_fa0": {"from": "stand", "fit": "native"}}, src)
        self.assertTrue(any(out[n] != files[n] for n in out if n.startswith("a0_base_fa0_")))
        with self.assertRaises(ValueError):
            animbank.motion_source({"kind": "nope"})


if __name__ == "__main__":
    unittest.main()
