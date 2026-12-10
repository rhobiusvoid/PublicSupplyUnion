"""Clips -> bone poses, the way the game samples them (no IK, aim poses or blending).

Conventions (checked against poses read from game memory, 2026-12-10):
  - a bone's bind pose: model node world matrices (body bones have identity rotation; mounts such as muzzles do not);
  - a clip track gives the bone's absolute LOCAL transform: R = Rz(z) Ry(y) Rx(x) (degrees, column vectors),
    translation = the track's (rest + curve), applied whether or not the track flags translation;
  - a bone without a track keeps its bind local transform.
All matrices here are 4x4 column-vector (p' = M @ p); the game files store the transpose.
"""
import math

import numpy as np

from .motion import clip as C


def euler_zyx(x, y, z):
    x, y, z = math.radians(x), math.radians(y), math.radians(z)
    cx, sx, cy, sy, cz, sz = math.cos(x), math.sin(x), math.cos(y), math.sin(y), math.cos(z), math.sin(z)
    Rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    Ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    Rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    return Rz @ Ry @ Rx


def bind_worlds(model):
    """[4x4] node bind world matrices (column convention)"""
    return [n.world.T.copy() for n in model.nodes]


def bind_locals(model):
    W = bind_worlds(model)
    out = []
    for n, w in zip(model.nodes, W):
        out.append(np.linalg.inv(W[n.parent]) @ w if n.parent >= 0 else w.copy())
    return out


def clip_base(name):
    """'a0_walk_fa0_ul_anim.bin' -> 'a0_walk_fa0' (the files that play together: _ul/_un upper, _ll/_ln lower)"""
    k = name[:-len("_anim.bin")] if name.endswith("_anim.bin") else name
    return k[:-3] if len(k) > 3 and k[-3] == "_" and k[-2] in "ul" and k[-1] in "ln" else k


def group_clips(names):
    """{base: [clip file names]} for a bank's clip files"""
    out = {}
    for n in names:
        out.setdefault(clip_base(n), []).append(n)
    return out


class ClipPoser:
    """Samples one or more clip files (e.g. a base's upper + lower halves) onto a model's nodes, matched by name
    against the bank skeleton."""

    def __init__(self, model, skeleton, clips):
        self.model = model
        self.locals = bind_locals(model)
        self.clips = clips
        self.length = max(int(round(c.length)) for c in clips)
        self.tracks = {}  # model node -> (clip, Track)
        for ni, node in enumerate(model.nodes):
            b = skeleton.find(node.name)
            if b is None:
                continue
            for c in clips:
                t = c.track_of(b)
                if t is not None:
                    self.tracks[ni] = (c, t)
                    break

    def sample(self, frames=None):
        """-> {node: array (F, 4, 4) of local transforms} for the animated nodes, frames 0..length by default."""
        frames = list(range(self.length + 1)) if frames is None else list(frames)
        out = {}
        for ni, (c, t) in self.tracks.items():
            f = [min(x, c.length) for x in frames]
            r = [c.sample(t, s, f) for s in (0, 1, 2)]
            p = [c.sample(t, s, f) for s in (3, 4, 5)]
            M = np.zeros((len(frames), 4, 4))
            for k in range(len(frames)):
                M[k, :3, :3] = euler_zyx(r[0][k], r[1][k], r[2][k])
                M[k, :3, 3] = (p[0][k], p[1][k], p[2][k])
                M[k, 3, 3] = 1.0
            out[ni] = M
        return out

    def pose_basis(self, frames=None):
        """Blender pose-bone basis matrices for a rig whose bone rest matrices are AXIS @ bind world (any fixed
        axis change): basis = bind_local^-1 @ animated_local. -> {node: (F, 4, 4)}"""
        return {ni: np.linalg.inv(self.locals[ni]) @ M for ni, M in self.sample(frames).items()}


def matrix_to_euler_zyx(R):
    """R = Rz(z) Ry(y) Rx(x) -> (x, y, z) degrees (the clip convention; inverse of euler_zyx)."""
    sy = max(-1.0, min(1.0, -R[2][0]))
    y = math.asin(sy)
    if abs(sy) < 0.999999:
        x = math.atan2(R[2][1], R[2][2])
        z = math.atan2(R[1][0], R[0][0])
    else:  # gimbal lock: all on x
        x = math.atan2(-R[1][2], R[1][1])
        z = 0.0
    return math.degrees(x), math.degrees(y), math.degrees(z)


def locals_to_curves(mats, near=None):
    """(F, 4, 4) local transforms -> (rotation (F, 3) degrees, translation (F, 3)); angles unwrapped across frames
    and, if `near` (3 degrees) is given, shifted by whole turns to start close to it (the clip's own values)."""
    rot = np.array([matrix_to_euler_zyx(m[:3, :3]) for m in mats])
    rot = np.degrees(np.unwrap(np.radians(rot), axis=0))
    if near is not None and len(rot):
        rot += 360.0 * np.round((np.asarray(near) - rot[0]) / 360.0)
    return rot, np.array([m[:3, 3] for m in mats])
