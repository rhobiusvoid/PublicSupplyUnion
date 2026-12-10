"""Motion files (.npz): animation from any skeleton, for retargeting onto a suit (psu.motion.retarget). The Blender
add-on writes them from any armature Blender can import (FBX, BVH, glTF ...): PSU > Motions > Save motion file. The
server uses them through events.json motionImports {"source": {"kind": "file", "path": ...}}.

Arrays (numpy .npz, no pickles):
    names (B,) str, parents (B,) int (-1 = root), rest_world (B, 3, 3) world rotation of each bone at rest,
    rest_t (B, 3) each bone's rest offset from its parent in the parent's rest frame (source units),
    axes (3, 3) source axes -> game axes (game: x left, y up, z forward), unit_scale () game units per source unit,
    bone_map () JSON {game bone: source bone}, fps () (always 30: sampled at the game's rate),
    clips (C,) str, and per clip i: world_<i> (F, B, 3, 3) world rotations, hips_<i> (F, 3) pelvis position.
"""
import json

import numpy as np

from . import retarget as R

BLENDER_AXES = ((1, 0, 0), (0, 0, 1), (0, -1, 0))  # Blender (z up, -y forward) -> game (y up, z forward)


class MotionFile(R.Source):
    def __init__(self, path, bone_map=None):
        with np.load(path, allow_pickle=False) as z:
            self.names = [str(n) for n in z["names"]]
            self.parents = [int(p) for p in z["parents"]]
            rw = z["rest_world"].astype(float)
            self.rest_t = z["rest_t"].astype(float).tolist()
            self.axes = tuple(tuple(float(v) for v in row) for row in z["axes"])
            self.unit_scale = float(z["unit_scale"])
            self.bone_map = json.loads(str(z["bone_map"])) if bone_map is None else dict(bone_map)
            self._clips = {str(c): (z[f"world_{i}"].astype(float), z[f"hips_{i}"].astype(float))
                           for i, c in enumerate(z["clips"])}
        self.rest_local = []
        for i, p in enumerate(self.parents):
            self.rest_local.append((rw[i] if p < 0 else rw[p].T @ rw[i]).tolist())
        self.rest_world = self.world({})

    def clips(self):
        return list(self._clips)

    def frames(self, clip):
        return [[m.tolist() for m in f] for f in self._clips[clip][0]]

    def root_path(self, clip):
        h = self._clips[clip][1]
        return [tuple(v) for v in (h - h[0])]


def save(path, names, parents, rest_world, rest_t, clips, axes=BLENDER_AXES, unit_scale=1.0, bone_map=None):
    """clips {name: (world (F, B, 3, 3), hips (F, 3))}, sampled at 30 frames a second."""
    arrays = {"names": np.array(names, dtype=str), "parents": np.array(parents, dtype=np.int32),
              "rest_world": np.asarray(rest_world, dtype=np.float32), "rest_t": np.asarray(rest_t, dtype=np.float32),
              "axes": np.asarray(axes, dtype=np.float32), "unit_scale": np.float32(unit_scale),
              "bone_map": np.array(json.dumps(bone_map or {})), "fps": np.float32(30.0),
              "clips": np.array(list(clips), dtype=str)}
    for i, (world, hips) in enumerate(clips.values()):
        arrays[f"world_{i}"] = np.asarray(world, dtype=np.float32)
        arrays[f"hips_{i}"] = np.asarray(hips, dtype=np.float32)
    with open(path, "wb") as f:
        np.savez_compressed(f, **arrays)
