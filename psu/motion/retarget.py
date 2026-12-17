"""Motion retargeting: animation from any source skeleton (a motion file saved from Blender, a PS2 game's motion
pack, ...) converted into the game's animation clips for a suit's motion bank. The algorithms come from the first
custom unit (the Scopedog, 2026-12-09/10), where each was checked in game.

The game's clip rotations: bind rotations are identity for the body bones, so a track's rotation is Euler angles in
degrees: angle = track rest + key, R = Rz Ry Rx (column vectors), slots 0, 1, 2 = x, y, z. Upper-body clips (_ul /
_un) carry the Spine side, lower-body clips (_ll / _ln) the Hips side plus the IK helpers (LeftLegVector,
RightLegVector, JointRoot translations).

Conversion: each mapped game bone's world rotation = the source bone's world rotation relative to its rest, turned
into game axes (Source.axes); unmapped bones in between keep identity. So the target suit's bind pose should match the
source's rest pose (a built model wears it), or the source's rest pose should be a neutral stance.

A Source gives: names, rest_world (3x3 per bone), frames(clip) (world rotations per frame), bone_map {game bone:
source bone}, axes (3x3: source axes -> game axes, x left, y up, z forward), unit_scale (game units per source unit),
and for the leg options root_path(clip) / feet(clip) / leg_height().

    convert(src, spec, base, bank_files, joints=...) -> {clip file: bytes}; apply(...) for a list of clips (the server's
    events.json motionImports). spec options: see convert().
"""
import json
import math
import os
import struct

from ..containers import fpk as _fpk
from .bank import Masks
from .skeleton import Skeleton

# ---------------------------------------------------------------- small matrix helpers (3x3, column vectors)
def mul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]


def tr(a):
    return [list(r) for r in zip(*a)]


def rot(axis, a):
    c, s = math.cos(a), math.sin(a)
    return ([[1, 0, 0], [0, c, -s], [0, s, c]], [[c, 0, s], [0, 1, 0], [-s, 0, c]],
            [[c, -s, 0], [s, c, 0], [0, 0, 1]])[axis]


def euler_zyx(r):
    """R = Rz Ry Rx -> (x, y, z) radians, rotations as 3 lists"""
    return mul(mul(rot(2, r[2]), rot(1, r[1])), rot(0, r[0]))


def qmat(q):
    w, x, y, z = q
    return [[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]


def to_euler(R):
    """R = Rz Ry Rx -> (x, y, z) degrees"""
    sy = max(-1.0, min(1.0, -R[2][0]))
    y = math.asin(sy)
    if abs(sy) < 0.99999:
        x = math.atan2(R[2][1], R[2][2])
        z = math.atan2(R[1][0], R[0][0])
    else:  # gimbal lock: put it all on x
        x = math.atan2(-R[1][2], R[1][1])
        z = 0.0
    return [math.degrees(v) for v in (x, y, z)]


ARMS = ("Shoulder", "Arm", "Hand")  # LeftShoulder, LeftArm, LeftForeArm, LeftHand (and Right)


# ---------------------------------------------------------------- bank access (psu containers)
class Skel:
    """The skeleton view the converter uses: names, parent, n, bind_t."""

    def __init__(self, b):
        s = Skeleton(b)
        self.n, self.parent, self.names = s.n, list(s.parent), list(s.names)
        self.bind_t = [tuple(s.bind_translation(i)) for i in range(s.n)]


def has_anim_read(b):
    return list(Masks.parse(b).entries)


def has_anim_write(entries):
    return Masks(entries).to_bytes()


def bank_files(bank_bytes):
    """a bank .fpk -> {member name: bytes} (in file order)"""
    p = _fpk.read(bank_bytes)
    return {n: p[n] for n in p.names()}


# ---------------------------------------------------------------- sources
class Source:
    """Base for motion sources. Subclasses set names, parents, rest_world, rest_t (local rest translations, source
    units), bone_map, axes, unit_scale and implement clips() / frames(clip)."""
    axes = ((1, 0, 0), (0, 1, 0), (0, 0, 1))
    unit_scale = 1.0
    bone_map = {}

    def world(self, local):
        """{bone index: 3x3 local rotation} (others: rest) -> [world rotation]"""
        W = []
        for i, p in enumerate(self.parents):
            R = local.get(i) or self.rest_local[i]
            W.append(R if p < 0 else mul(W[p], R))
        return W

    def positions(self, Wf):
        """world rotations of one frame -> bone positions (source units and axes), the root at its rest place"""
        P = []
        for i, p in enumerate(self.parents):
            t = self.rest_t[i]
            P.append(list(t) if p < 0 else [P[p][k] + sum(Wf[p][k][j] * t[j] for j in range(3)) for k in range(3)])
        return P

    def _bone(self, game_bone):
        return self.names.index(self.bone_map[game_bone])

    def feet(self, clip):
        """{"Left" / "Right": [(x, y, z) per frame]}: each ankle from the pelvis, game axes, source units"""
        C = self.axes
        hips = self._bone("Hips")
        out = {"Left": [], "Right": []}
        for Wf in self.frames(clip):
            P = self.positions(Wf)
            for side in ("Left", "Right"):
                d = [P[self._bone(side + "Foot")][k] - P[hips][k] for k in range(3)]
                out[side].append(tuple(sum(C[k][j] * d[j] for j in range(3)) for k in range(3)))
        return out

    def leg_height(self):
        """rest: pelvis above the ankles (source units, along the game's up axis)"""
        P = self.positions(self.rest_world)
        up = self.axes[1]
        h = lambda p: sum(up[j] * p[j] for j in range(3))
        return abs(h(P[self._bone("Hips")]) - h(P[self._bone("LeftFoot")]))

    def root_path(self, clip):
        """[(x, y, z)] per frame: the root's movement in source units and axes (default: no travel)"""
        return [(0.0, 0.0, 0.0)] * (len(self.frames(clip)))

def curves(src, clip, sk):
    """-> ({game bone index: [(x, y, z) degrees per frame]}, frame count). World targets from the source frames."""
    pi = {n: src.names.index(b) for n, b in src.bone_map.items() if b in src.names}
    C = src.axes
    gi = {sk.names[i]: i for i in range(sk.n)}
    if clip == "rest":  # test pose: the built model's own stance, held for 50 frames
        return {gi[n]: [(0.0, 0.0, 0.0)] * 51 for n in pi if n in gi}, 50
    if clip.startswith("test:"):  # test pose: "test:LeftUpLeg=-45,0,0;LeftLeg=60,0,0" (degrees), others at rest
        out = {gi[n]: [(0.0, 0.0, 0.0)] * 51 for n in pi if n in gi}
        for part in clip[5:].split(";"):
            n, v = part.split("=")
            out[gi[n]] = [tuple(float(x) for x in v.split(","))] * 51
        return out, 50
    out = {gi[n]: [] for n in pi if n in gi}
    frames = src.frames(clip)
    for Wf in frames:
        G_ = [None] * sk.n
        for i in range(sk.n):
            p = sk.parent[i]
            parent = G_[p] if p >= 0 else [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
            n = sk.names[i]
            if n in pi and i in out:
                b = pi[n]
                D = mul(Wf[b], tr(src.rest_world[b]))  # world rotation relative to rest (source axes)
                G_[i] = mul(mul(C, D), tr(C))
                out[i].append(to_euler(mul(tr(parent), G_[i])))
            else:
                G_[i] = parent
    for i, seq in out.items():  # unwrap: no 360-degree jumps between frames
        for f in range(1, len(seq)):
            seq[f] = [v + 360.0 * round((p - v) / 360.0) for v, p in zip(seq[f], seq[f - 1])]
    return out, len(frames) - 1


LOOP_BONES = ("Hips", "LeftUpLeg", "LeftLeg", "LeftFoot", "RightUpLeg", "RightLeg", "RightFoot")


def best_loop(rots, sk, min_len=12):
    """(a, b): the frame span whose ends match best (rms degrees over the hips and legs): a PS2 move clip is a lead-in
    followed by its cycle (B000 walk: 0-17 start, 18-50 cycle; B010 dash: 0-26 start, 27-52 cycle)"""
    bones = [sk.names.index(n) for n in LOOP_BONES if sk.names.index(n) in rots]
    n = len(next(iter(rots.values()))) - 1

    def dist(a, b):
        return math.sqrt(sum((rots[k][a][x] - rots[k][b][x]) ** 2 for k in bones for x in range(3)) / len(bones))
    return min(((dist(a, b), a, b) for a in range(0, n // 2 + 1) for b in range(a + min_len, n + 1)))[1:]


def shape(rots, length, span=None, loop=False, fit="stretch", smooth=1.5):
    """Dense per-frame curves -> a game clip's curves of `length` frames (length + 1 samples):
    span (a, b) cuts the PS2 frames; loop makes the last sample equal the first (the seam error spread over the clip,
    so the cycle repeats without a jump); fit "stretch" resamples the span to the length, "hold" keeps the PS2
    timing and holds the last pose; smooth = Gaussian sigma in frames (the PS2 keys are byte angles: steps of 1.4
    degrees that jiggle when keyed every frame)."""
    out = {}
    for b, seq in rots.items():
        a0, b0 = span or (0, len(seq) - 1)
        s = [list(v) for v in seq[a0:b0 + 1]]
        m = len(s) - 1
        if loop and m > 0:
            err = [s[m][x] - s[0][x] for x in range(3)]
            s = [[v[x] - err[x] * f / m for x in range(3)] for f, v in enumerate(s)]
        if fit == "stretch":
            r = []
            for f in range(length + 1):
                t = f * m / length if length else 0
                i = min(int(t), m - 1) if m else 0
                u = t - i
                r.append([s[i][x] + (s[min(i + 1, m)][x] - s[i][x]) * u for x in range(3)])
        else:  # hold
            r = [s[min(f, m)] for f in range(length + 1)]
        if smooth:
            w = [math.exp(-0.5 * (k / smooth) ** 2) for k in range(-3 * int(smooth + 1), 3 * int(smooth + 1) + 1)]
            h = len(w) // 2
            n = len(r)
            sm = []
            for f in range(n):
                acc, tw = [0.0, 0.0, 0.0], 0.0
                for k, wk in enumerate(w):
                    j = f + k - h
                    if loop:
                        j %= n - 1  # the last sample repeats the first
                    else:
                        j = max(0, min(n - 1, j))
                    acc = [acc[x] + wk * r[j][x] for x in range(3)]
                    tw += wk
                sm.append([v / tw for v in acc])
            if loop:
                sm[-1] = list(sm[0])
            r = sm
        out[b] = [tuple(v) for v in r]
    return out


POLE = 5.0  # LegVector: this far in front of the knee


def fk(sk, bind_t, rot):
    """{bone: 3x3 local rotation} -> [(world rotation, world position)] (other bones: identity, bind translation)"""
    W = []
    for i in range(sk.n):
        R = rot.get(i) or [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
        p = sk.parent[i]
        if p < 0:
            W.append((R, list(bind_t[i])))
        else:
            PR, PT = W[p]
            W.append((mul(PR, R), [PT[k] + sum(PR[k][j] * bind_t[i][j] for j in range(3)) for k in range(3)]))
    return W


MOVE_DIRS = {"f": (0.0, 1.0), "b": (0.0, -1.0), "r": (-1.0, 0.0), "l": (1.0, 0.0)}  # (x, z): the suit faces +z, right = -x


def _norm(v):
    n = math.sqrt(sum(c * c for c in v)) or 1.0
    return [c / n for c in v]


def _cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def _frame(down, xhint):
    """columns X, Y (= -down), Z of a bone frame whose bone points along `down`, hinge near xhint"""
    y = [-c for c in _norm(down)]
    d = sum(a * b for a, b in zip(xhint, y))
    x = _norm([a - d * b for a, b in zip(xhint, y)])
    z = _cross(x, y)
    return [[x[i], y[i], z[i]] for i in range(3)]


def gait(sk, rots, length, g, intro=False, joints=None):
    """Planted-foot legs (the game's leg IK, which plants the Zaku's feet, is off for the Scopedog, and the PS2
    leg angles slide the feet back and forth: the "jiggy"). Each foot is on the ground for `duty` of the cycle and
    moves back along the travel direction at a steady speed (stride `stride`, units), then swings forward lifted
    `lift`; thigh and knee are solved (two-bone IK, knee towards the front) under the hips the PS2 motion gives,
    the foot stays flat. g = {"dir": f|b|l|r, "stride", "lift", "duty", "bob"}. intro: the stride grows from 0 (run
    start). -> rots with UpLeg / Leg / Foot replaced; JointRoot's height then follows the planted foot
    (lower_body), plus a small bob at each footfall."""
    import json
    joints = joints or {}
    bind_t = [list(joints.get(sk.names[i], sk.bind_t[i])) for i in range(sk.n)]
    gi = {sk.names[i]: i for i in range(sk.n)}
    dx, dz = MOVE_DIRS[g.get("dir", "f")]
    S, lift, duty = g.get("stride", 8.0), g.get("lift", 1.5), g.get("duty", 0.6)
    # skating stance (2026-12-10: the PS2 roller dash's wide, knees-out crouch read as "stanky leg" in game):
    # stride 0 keeps both feet planted under the hips, "stagger" puts the left foot that far ahead of the right,
    # "crouch" = hip height as a share of the leg's length (bent knees, pointing forward); "ramp": "pingpong"
    # eases stagger and crouch in and out over the clip (transform clips), "in" eases them in
    stagger, crouch, ramp = g.get("stagger", 0.0), g.get("crouch"), g.get("ramp")
    rots = dict(rots)
    out = {}
    for side, ph0 in (("Left", 0.0), ("Right", 0.5)):
        up, kn, ft = gi[side + "UpLeg"], gi[side + "Leg"], gi[side + "Foot"]
        L1, L2 = math.dist((0, 0, 0), bind_t[kn]), math.dist((0, 0, 0), bind_t[ft])
        b1, b2 = _norm(bind_t[kn]), _norm(bind_t[ft])
        F1, F2 = _frame(b1, [1, 0, 0]), _frame(b2, [1, 0, 0])
        reach = 0.96 * (L1 + L2)
        hipH0 = math.sqrt(max(1e-6, reach ** 2 - (S / 2) ** 2))
        seqs = {up: [], kn: [], ft: []}
        for f in range(length + 1):
            t = f / length
            k = math.sin(math.pi * t) if ramp == "pingpong" else (0.5 - 0.5 * math.cos(math.pi * t))                 if ramp == "in" else 1.0
            hipH = hipH0 if crouch is None else hipH0 + (crouch * (L1 + L2) - hipH0) * k
            ahead = (stagger / 2 if side == "Left" else -stagger / 2) * k
            s = S * (t if intro else 1.0)
            p = (t + ph0) % 1.0
            if p < duty:  # planted: back along the travel direction
                along, h = s / 2 - s * p / duty, 0.0
            else:
                q = (p - duty) / (1 - duty)
                along, h = -s / 2 + s * (1 - math.cos(math.pi * q)) / 2, lift * math.sin(math.pi * q) * (s / S if S else 1)
            hipr = rots.get(gi["Hips"], [(0.0, 0.0, 0.0)] * (length + 1))[f]
            Hw = euler_zyx([math.radians(a) for a in hipr])
            P = [sum(Hw[k][j] * bind_t[up][j] for j in range(3)) for k in range(3)]  # hip joint, from Hips
            T = [bind_t[up][0] + dx * along, bind_t[up][1] - hipH + h, dz * along + ahead]  # ground level fixed
            D = [T[i] - P[i] for i in range(3)]
            dist = min(math.sqrt(sum(c * c for c in D)), 0.999 * (L1 + L2))
            u = _norm(D)
            fw = [0.0, 0.0, 1.0]
            w = _norm([fw[i] - sum(a * b for a, b in zip(fw, u)) * u[i] for i in range(3)])
            ca = max(-1.0, min(1.0, (L1 ** 2 + dist ** 2 - L2 ** 2) / (2 * L1 * dist)))
            a = math.acos(ca)
            K = [P[i] + L1 * (math.cos(a) * u[i] + math.sin(a) * w[i]) for i in range(3)]
            T2 = [P[i] + dist * u[i] for i in range(3)]
            d1, d2 = _norm([K[i] - P[i] for i in range(3)]), _norm([T2[i] - K[i] for i in range(3)])
            X = _norm(_cross(w, u))
            Rt = mul(_frame(d1, X), tr(F1))
            Rs = mul(_frame(d2, X), tr(F2))
            loc = {up: mul(tr(Hw), Rt), kn: mul(tr(Rt), Rs), ft: tr(Rs)}  # foot: flat (world = bind)
            for b, R in loc.items():
                v = to_euler(R)
                if seqs[b]:
                    v = [c + 360.0 * round((q2 - c) / 360.0) for c, q2 in zip(v, seqs[b][-1])]
                seqs[b].append(tuple(v))
        out.update(seqs)
    rots.update(out)
    return rots


def _rot_between(a, b):
    """the smallest rotation taking unit vector a onto unit vector b"""
    a, b = _norm(a), _norm(b)
    v = _cross(a, b)
    c = sum(x * y for x, y in zip(a, b))
    s = math.sqrt(sum(x * x for x in v))
    if s < 1e-9:
        return [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
    k = [x / s for x in v]
    K = [[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]]
    KK = mul(K, K)
    return [[(i == j) + s * K[i][j] + (1 - c) * KK[i][j] for j in range(3)] for i in range(3)]


def plant_legs(sk, rots, length, hips=None, feet=None, joints=None):
    """Both feet on the ground, the pelvis at the template's angle (2026-12-10 diagnosis of the "stanky leg"):
    the PS2 angles copied onto our legs, whose proportions differ, leave the bent front foot of the roller-dash
    lunge 1.3-1.8 units above the other (in the PS2 both are level), and the PS2 root tilt on Hips (+23-34 degrees;
    the Zaku's -4..0) plus the thighs' counter-turn made every blend with the Zaku's start / stop / turn / idle clips
    swing the left thigh ~110 degrees (the Zaku's own hand-offs: ~50-80).
    hips: the template's Hips curve [(x, y, z)] -> Hips takes it and both thighs turn so they keep their world
    direction (the hip joints move a little with the pelvis). Then per frame the higher foot is lowered to the lower
    one's height: two-bone IK on thigh + knee in the leg's own bend plane, the foot keeps its world angle.
    feet (plant "ps2"): {"Left" / "Right": [(x, y, z) per frame]} = each ankle's place from the pelvis, already scaled
    to our legs: both legs reach there instead (the PS2 crouch depth and stance; lower_body then drops the body so
    the lower foot is on the ground). Without it the PS2 angles' pelvis height stays and only the higher foot comes
    down, which stretched the lunge's front leg into a stiff kick (2026-12-10 boost test).
    -> rots with Hips / UpLeg / Leg / Foot replaced (JointRoot and SubRoot taken as at rest, as lower_body does)."""
    import json
    joints = joints or {}
    bind_t = [list(joints.get(sk.names[i], sk.bind_t[i])) for i in range(sk.n)]
    gi = {sk.names[i]: i for i in range(sk.n)}
    E = lambda v: euler_zyx([math.radians(x) for x in v])
    rots = dict(rots)
    for n in ("SubRoot", "JointRoot"):
        rots.pop(gi[n], None)
    h = gi["Hips"]
    legs = {s: (gi[s + "UpLeg"], gi[s + "Leg"], gi[s + "Foot"]) for s in ("Left", "Right")}
    zero = [(0.0, 0.0, 0.0)] * (length + 1)
    out = {b: [] for b in [h] + [b for t in legs.values() for b in t]}
    for f in range(length + 1):
        loc = {b: E(seq[f]) for b, seq in rots.items() if f < len(seq)}
        if hips is not None:
            Hn = E(hips[min(f, len(hips) - 1)])
            Ho = loc.get(h, E(zero[0]))
            for up, _, _ in legs.values():
                loc[up] = mul(mul(tr(Hn), Ho), loc.get(up, E(zero[0])))
            loc[h] = Hn
        W = fk(sk, bind_t, loc)
        low = min(W[legs[s][2]][1][1] for s in legs)
        for s, (up, kn, ft) in legs.items():
            P, K, F = W[up][1], W[kn][1], W[ft][1]
            if feet is not None:
                hp = W[h][1]
                T = [hp[k] + feet[s][min(f, len(feet[s]) - 1)][k] for k in range(3)]
            elif F[1] - low > 1e-3:
                T = [F[0], low, F[2]]
            else:
                T = None
            if T is not None:
                L1, L2 = math.dist(P, K), math.dist(K, F)
                d = min(math.dist(P, T), 0.999 * (L1 + L2))
                u = _norm([T[i] - P[i] for i in range(3)])
                kp = [K[i] - P[i] for i in range(3)]
                w = _norm([kp[i] - sum(a * b for a, b in zip(kp, u)) * u[i] for i in range(3)])  # knee side
                a = math.acos(max(-1.0, min(1.0, (L1 ** 2 + d ** 2 - L2 ** 2) / (2 * L1 * d))))
                K2 = [P[i] + L1 * (math.cos(a) * u[i] + math.sin(a) * w[i]) for i in range(3)]
                T2 = [P[i] + d * u[i] for i in range(3)]
                Rup = mul(_rot_between([K[i] - P[i] for i in range(3)], [K2[i] - P[i] for i in range(3)]), W[up][0])
                Rkn = mul(_rot_between([F[i] - K[i] for i in range(3)], [T2[i] - K2[i] for i in range(3)]), W[kn][0])
                parent = W[sk.parent[up]][0]
                loc[up] = mul(tr(parent), Rup)
                loc[kn] = mul(tr(Rup), Rkn)
                loc[ft] = mul(tr(Rkn), W[ft][0])  # the foot keeps its world angle
        for b in out:
            v = to_euler(loc.get(b, E(zero[0])))
            if out[b]:
                v = [c + 360.0 * round((q - c) / 360.0) for c, q in zip(v, out[b][-1])]
            out[b].append(tuple(v))
    rots.update(out)
    return rots


def lower_body(sk, rots, length, joints=None, waist=None):
    """The game's own leg helpers, made from our curves instead of the template's (the Zaku's): JointRoot gets no
    rotation, SubRoot neither rotation nor offset (the Zaku's run leans JointRoot 18 degrees forward, which tilted the whole suit; Hips follows the PS2 root, see
    bone map), LegVector (the knee aim point the game's leg IK bends towards) goes
    POLE straight ahead of our knee, and JointRoot drops so the lower foot stays at its standing height.
    -> (rots, trans) for build_clip."""
    import json
    joints = joints or {}
    bind_t = [list(joints.get(sk.names[i], sk.bind_t[i])) for i in range(sk.n)]
    gi = {sk.names[i]: i for i in range(sk.n)}
    zero = [(0.0, 0.0, 0.0)] * (length + 1)
    rots = dict(rots)
    for n in ("SubRoot", "JointRoot", "LeftLegVector", "RightLegVector"):
        rots[gi[n]] = zero
    if waist:
        # the template's waist lean (JointRoot: Zaku run 18, dash 30 degrees forward; side dash leans and rolls):
        # every weapon stance's upper-body clips (a0, c0 bazooka, ...) aim from it, so without it the gun pointed
        # off. Hips (also on JointRoot) takes the inverse, so the legs stay where the PS2 motion puts them.
        rots[gi["JointRoot"]] = waist
        h = gi["Hips"]
        if h in rots:
            seq = []
            for wv, hv in zip(waist, rots[h]):
                W = euler_zyx([math.radians(x) for x in wv])
                H = euler_zyx([math.radians(x) for x in hv])
                v = to_euler(mul([list(r) for r in zip(*W)], H))
                if seq:
                    v = [c + 360.0 * round((q - c) / 360.0) for c, q in zip(v, seq[-1])]
                seq.append(tuple(v))
            rots[h] = seq
    stand = fk(sk, bind_t, {})
    ground = min(stand[gi["LeftFoot"]][1][1], stand[gi["RightFoot"]][1][1])
    jr = gi["JointRoot"]
    # SubRoot at rest: the Zaku's templates move the whole body with it (evasion: a 180-degree roll; boost stop:
    # 9.5 up while JointRoot drops), which would land on top of our motion
    trans = {gi["SubRoot"]: [tuple(bind_t[gi["SubRoot"]])] * (length + 1), jr: [], gi["LeftLegVector"]: [],
             gi["RightLegVector"]: []}
    for f in range(length + 1):
        W = fk(sk, bind_t, {b: euler_zyx([math.radians(a) for a in seq[f]]) for b, seq in rots.items()})
        drop = min(W[gi["LeftFoot"]][1][1], W[gi["RightFoot"]][1][1]) - ground
        trans[jr].append((bind_t[jr][0], bind_t[jr][1] - drop, bind_t[jr][2]))
        for side in ("Left", "Right"):
            K = W[gi[side + "Leg"]][1]  # straight ahead of the knee, like the Zaku's (z 7.3, knee z 1.7)
            trans[gi[side + "LegVector"]].append((K[0], K[1], K[2] + POLE))
    return rots, trans


ROT_TOL, POS_TOL = 0.4, 0.02  # degrees / units: how far a thinned curve may stray from the dense one


def sparse(vals, tol):
    """Frames to key (Ramer-Douglas-Peucker on the curve): the game's clips key a curve sparsely (Zaku walk thigh:
    11 keys over 50 frames) and interpolate with slopes, so a dense curve is thinned to the frames that matter."""
    keep = {0, len(vals) - 1}
    todo = [(0, len(vals) - 1)]
    while todo:
        a, b = todo.pop()
        worst, at = 0.0, None
        for f in range(a + 1, b):
            lin = vals[a] + (vals[b] - vals[a]) * (f - a) / (b - a)
            if abs(vals[f] - lin) > worst:
                worst, at = abs(vals[f] - lin), f
        if at is not None and worst > tol:
            keep.add(at)
            todo += [(a, at), (at, b)]
    return sorted(keep)


def half_ok(v):
    return max(-60000.0, min(60000.0, v))


def build_clip(template, rots, length, trans=None):
    """template clip bytes + {bone: [(x, y, z) deg per frame]} (+ trans {bone: [(x, y, z) per frame]}) -> clip
    bytes. Those curves of the given bones are replaced (keyed every frame, slopes from neighbours, centred like the
    game's; a constant curve becomes the track's rest value); every other track and the key data stay as they
    were."""
    assert template[:7] == b"BFANIMH"
    nb, nt = struct.unpack_from("<II", template, 0x40)
    to, do = struct.unpack_from("<QQ", template, 0x28)
    bmap = list(struct.unpack_from(f"<{nb}H", template, 0x90))
    recs = [bytearray(template[to + 0x50 * t:to + 0x50 * (t + 1)]) for t in range(nt)]
    keys = bytearray(template[do:])
    keys += bytes((-len(keys)) % 16)
    jobs = [(b, 0, seq) for b, seq in rots.items()] + [(b, 3, seq) for b, seq in (trans or {}).items()]
    for b, base, seq in jobs:
        e = bmap[b]
        if e & 0x1FFF == 0x1FFF:
            continue  # this clip does not carry the bone (upper / lower split)
        rec = recs[e & 0x1FFF]
        # track flags (all 2405 Zaku clips): bone-map bit 0x2000 = rotation used, 0x4000 = translation used;
        # record flags 0xFF200000 static, | 0x00C00000 with rotation, | 0x00400000 with translation
        # low bits: curve slot s (0-2 rotation, 3-5 translation) has float keys (12 bytes f32 frame / value /
        # slope, e.g. the Zaku's evasion spin on SubRoot yaw) when 0x400 << s is set, always with 2 << s (0x402 =
        # slot 0, 0x804 = slot 1, 0x4020 = slot 4; checked on a0_snip_fa0_un). We write half keys: only the bits of
        # the slots rewritten here are cleared (clearing all made the game read a kept float curve as half keys);
        # other bits (0x201 on curveless records: unknown) stay
        fl = struct.unpack_from("<I", rec, 0)[0]
        for ax in range(base, base + 3):
            fl &= ~((0x400 << ax) | (2 << ax))
        struct.pack_into("<I", rec, 0, fl | (0xFFE00000 if base == 0 else 0xFF600000))
        slots = list(struct.unpack_from("<16H", rec, 0x30))
        rest = list(struct.unpack_from("<9f", rec, 8))
        for ax in range(base, base + 3):
            vals = [v[ax - base] for v in seq]
            mid = (max(vals) + min(vals)) / 2
            rest[ax] = mid
            if max(vals) - min(vals) < 1e-3:
                slots[2 * ax], slots[2 * ax + 1] = 0, 0
                continue
            start = len(keys) // 16
            assert start < 0x10000, "key data too large"
            kept = sparse(vals, ROT_TOL if base == 0 else POS_TOL)
            for f in kept:
                a = vals[max(0, f - 1)]
                c = vals[min(len(vals) - 1, f + 1)]
                slope = (c - a) / max(1, min(len(vals) - 1, f + 1) - max(0, f - 1))
                keys += struct.pack("<H2e", f, half_ok(vals[f] - mid), half_ok(slope))
            keys += bytes((-len(keys)) % 16)
            slots[2 * ax], slots[2 * ax + 1] = start, len(kept)
        struct.pack_into("<9f", rec, 8, *rest)
        struct.pack_into("<16H", rec, 0x30, *slots)
        bmap[b] |= 0x2000 if base == 0 else 0x4000  # keep the other bit (LegVector, JointRoot: both)
    hdr = bytearray(template[:0x90])
    mapb = struct.pack(f"<{nb}H", *bmap)
    nto = (0x90 + len(mapb) + 15) & ~15
    ndo = nto + 0x50 * nt
    out = hdr + mapb + bytes(nto - 0x90 - len(mapb)) + b"".join(bytes(r) for r in recs) + keys
    struct.pack_into("<Q", out, 0x18, len(out))
    struct.pack_into("<QQ", out, 0x28, nto, ndo)
    struct.pack_into("<f", out, 0x54, float(length))
    return bytes(out)


def template_curve(clip, bone, length, trans=False):
    """A template clip's rotation of one bone, sampled per frame [(x, y, z) degrees] (None if the clip has no track
    for it). Keys: half (u16 frame, f16 value, f16 slope) or, when the record's flag bit 0x400 << slot (with 2 << slot)
    is set, float
    (f32 frame, value, slope); value = rest + key; cubic Hermite between keys with the stored slopes (per frame)."""
    nb = struct.unpack_from("<I", clip, 0x40)[0]
    to, do = struct.unpack_from("<QQ", clip, 0x28)
    e = struct.unpack_from("<H", clip, 0x90 + 2 * bone)[0] if bone < nb else 0x1FFF
    if e & 0x1FFF == 0x1FFF:
        return None
    o = to + 0x50 * (e & 0x1FFF)
    fl = struct.unpack_from("<I", clip, o)[0]
    if trans and not e & 0x4000:
        return None
    sb = 3 if trans else 0  # trans: the translation curves (slots 3-5)
    rest = struct.unpack_from("<6f", clip, o + 8)[sb:sb + 3]
    slots = struct.unpack_from("<12H", clip, o + 0x30)[2 * sb:2 * sb + 6]
    axes = []
    for s in range(3):
        start, n = slots[2 * s], slots[2 * s + 1]
        if not n:
            axes.append([rest[s]] * (length + 1))
            continue
        k = do + 16 * start
        if fl & (0x400 << (s + sb)):
            keys = [struct.unpack_from("<3f", clip, k + 12 * i) for i in range(n)]
        else:
            keys = [struct.unpack_from("<H2e", clip, k + 6 * i) for i in range(n)]
        vals = []
        for f in range(length + 1):
            if f <= keys[0][0]:
                v = keys[0][1]
            elif f >= keys[-1][0]:
                v = keys[-1][1]
            else:
                j = max(i for i in range(len(keys)) if keys[i][0] <= f)
                (f0, v0, m0), (f1, v1, m1) = keys[j], keys[j + 1]
                h = f1 - f0
                t = (f - f0) / h
                v = ((2 * t ** 3 - 3 * t ** 2 + 1) * v0 + (t ** 3 - 2 * t ** 2 + t) * h * m0 +
                     (-2 * t ** 3 + 3 * t ** 2) * v1 + (t ** 3 - t ** 2) * h * m1)
            vals.append(rest[s] + v)
        axes.append(vals)
    return [tuple(axes[s][f] for s in range(3)) for f in range(length + 1)]




def split_heading(rots, sk):
    """Take the body's heading (yaw of Hips' forward) out of Hips and Spine1 (both hang from unrotated parents) ->
    (rots, [yaw degrees per frame]). A PS2 turn-around (B231) comes out of to_euler as x and z near 180 at once;
    mid-turn that pose depends on the Euler order and in game the suit lay flat. As one yaw on SubRoot the turn is
    the same in any order."""
    hips, sp1 = sk.names.index("Hips"), sk.names.index("Spine1")
    yaws = []
    for e in rots[hips]:
        R = euler_zyx([math.radians(a) for a in e])
        y = math.degrees(math.atan2(R[0][2], R[2][2]))
        if yaws:
            y += 360.0 * round((yaws[-1] - y) / 360.0)
        yaws.append(y)
    out = dict(rots)
    for b in (hips, sp1):
        if b not in rots:
            continue
        seq = []
        for e, y in zip(rots[b], yaws):
            R = mul(rot(1, -math.radians(y)), euler_zyx([math.radians(a) for a in e]))
            v = to_euler(R)
            if seq:
                v = [c + 360.0 * round((p - c) / 360.0) for c, p in zip(v, seq[-1])]
            seq.append(tuple(v))
        out[b] = seq
    return out, yaws


# the Zaku's evasion roll (a0_avid_ra0: SubRoot yaw -180 -> 180, float keys): (frame, share of the turn done)
SPIN_TIMING = ((0, 0.0), (1, 0.147), (2, 0.183), (3, 0.202), (6, 0.314), (9, 0.477), (12, 0.636), (16, 0.782),
               (23, 1.0))


def spin_curve(degrees, frames, length):
    """[(0, yaw, 0)] per frame: a turn of `degrees` over `frames` frames with the game's evasion timing, then held"""
    out = []
    for f in range(length + 1):
        t = min(f * 23.0 / frames, 23.0)
        for (a, va), (b, vb) in zip(SPIN_TIMING, SPIN_TIMING[1:]):
            if a <= t <= b:
                share = va + (vb - va) * (t - a) / (b - a)
                break
        else:
            share = 1.0
        out.append((0.0, degrees * share, 0.0))
    return out


def scaled_waist(files, base, sk, length, k):
    """(template waist curve, waist curve scaled by k) for a base, from its lower-body template (None if none)"""
    def lows(b):
        return [tb for n, tb in sorted(files.items()) if n.startswith(b + "_") and
                n[len(b) + 1:len(b) + 3] in ("ll", "ln") and tb[:7] == b"BFANIMH"]
    low = lows(base)
    if not low and len(base) == 11 and base[3:8] == "dash_":
        # upper-only boost clips (s = straight shooting, t = crooked shooting) play over the same direction's lower
        # body: the 'a' one (or 'h' in hover form, which has its own lower body)
        for v in ("a", "h"):
            low = lows(base[:9] + v + base[10:])
            if low:
                break
    if not low:
        return None, None
    full = template_curve(low[0], sk.names.index("JointRoot"), length)
    if not full:
        return None, None
    return full, [tuple(k * x for x in v) for v in full]


def keep_arms_aim(clip, sk, full, scaled, length):
    """An upper-body clip whose arms aim from the template's waist lean (`full`), re-aimed for a waist leaning only
    `scaled`: the shoulders (on Spine1) turn by the difference, so the arms and the gun point where the template
    put them while the torso stands straighter. Shoulder' = P^-1 Wk^-1 W P Shoulder, P = Spine Spine1."""
    names = ("Spine", "Spine1", "LeftShoulder", "RightShoulder")
    cv = {n: template_curve(clip, sk.names.index(n), length) for n in names}
    if not cv["LeftShoulder"] and not cv["RightShoulder"]:
        return clip
    E = lambda v: euler_zyx([math.radians(x) for x in v])
    I = [(0.0, 0.0, 0.0)] * (length + 1)
    new = {}
    for side in ("LeftShoulder", "RightShoulder"):
        if not cv[side]:
            continue
        seq = []
        for f in range(length + 1):
            P = mul(E((cv["Spine"] or I)[f]), E((cv["Spine1"] or I)[f]))
            D = mul(tr(E(scaled[f])), E(full[f]))
            v = to_euler(mul(mul(mul(tr(P), D), P), E(cv[side][f])))
            if seq:
                v = [c + 360.0 * round((q - c) / 360.0) for c, q in zip(v, seq[-1])]
            seq.append(tuple(v))
        new[sk.names.index(side)] = seq
    return build_clip(clip, new, length)


def convert(src, spec, base, files, src_arms=False, orig=None, joints=None):
    """PS2 motion -> {game clip file name: bytes} for every template file of `base` (e.g. a0_dash_fa0 -> _ul, _ll).
    spec: a PS2 clip name, or {"from": clip, "span": [a, b] | "loop" | "intro", "loop": bool, "fit": "stretch" |
    "hold" | "native", "smooth": sigma, "arms": bool, "spin": extra degrees | "auto" (the PS2 heading moves to SubRoot yaw,
    plus this much more turn; auto = finish a whole turn), "spin_frames": n,
    "pingpong": bool (span there and back), "gait": {"dir", "stride", "lift", "duty", "bob"} (planted-foot legs, see gait()), "reverse": bool, "heading": "drop" (footwork only), "waist_scale": k (the template's lean x k, arms re-aimed), "waist": "template" (default: the template's JointRoot lean,
    Hips compensated) | "none",
    "bob": scale of the PS2 root's bob and sway (on JointRoot), "plant": bool (both feet on the ground, see
    plant_legs), "hips": "template" (with plant: the pelvis at the template's angle), "torso": "template" (default: the template's torso posture + the PS2 torso's movement) | "ps2", "knees": "template" (the template's
    unkeyed knees: the game bends them itself), "hips_from": "<template clip base>" (with "hips": "template": that clip's
    pelvis, e.g. "a0_base_fa0"), "hold": true (frame 0 held: a still pose)}. "loop" = the clip's repeating cycle (best_loop), "intro" =
    the lead-in before it. Each template file keeps its own length (the Zaku's: dash cycle 25, dash start 59, ...);
    "native" keeps the PS2 length instead."""
    if isinstance(spec, str):
        spec = {"from": spec, "fit": "native"}
    sk = Skel([v for k, v in files.items() if k.endswith("_skel.bin")][0])
    rots, n = curves(src, spec["from"], sk)
    if not spec.get("arms", src_arms):  # the template's arms carry and aim the weapon (the PS2 swing fights aiming)
        rots = {b: v for b, v in rots.items() if not any(k in sk.names[b] for k in ARMS)}
    if spec.get("reverse"):  # played backwards (e.g. the PS2 stand-up as a crouch-down)
        rots = {k: v[::-1] for k, v in rots.items()}
    spec_pp = None
    if spec.get("pingpong"):  # there and back (a dip that starts and ends on the same pose): span [a, b] first
        a0, b0 = spec.get("span") if isinstance(spec.get("span"), list) else (0, n)
        spec_pp = (a0, b0)
        rots = {k: v[a0:b0 + 1] + v[a0:b0][::-1] for k, v in rots.items()}
        n = 2 * (b0 - a0)
        spec = dict(spec, span=None)
    heading = None
    if spec.get("spin") is not None:
        rots, heading = split_heading(rots, sk)
    elif spec.get("heading") == "drop":  # the game turns the suit itself (turn-in-place clips): footwork only
        rots, _ = split_heading(rots, sk)
    feet = None
    if spec.get("plant") in ("ps2", "source") and heading is None and isinstance(spec["from"], str) and ":" not in spec["from"]:
        import json as _json
        fp = src.feet(spec["from"])
        bt = [list((joints or {}).get(sk.names[i], sk.bind_t[i])) for i in range(sk.n)]
        st = fk(sk, bt, {})
        g_ = {sk.names[i]: i for i in range(sk.n)}
        ours = st[g_["Hips"]][1][1] - min(st[g_["LeftFoot"]][1][1], st[g_["RightFoot"]][1][1])
        k = ours / src.leg_height()  # source units -> ours, by leg height
        feet = {s: [tuple(k * c for c in v) for v in seq] for s, seq in fp.items()}
        if spec.get("reverse"):
            feet = {s: v[::-1] for s, v in feet.items()}
        if spec.get("pingpong"):
            a0, b0 = spec_pp
            feet = {s: v[a0:b0 + 1] + v[a0:b0][::-1] for s, v in feet.items()}
    span = spec.get("span")
    loop = spec.get("loop", span == "loop")
    if span in ("loop", "intro"):
        a, b = best_loop(rots, sk)
        span = (a, b) if span == "loop" else (0, a)
    fit = spec.get("fit", "stretch")
    built = {}
    out = {}
    for name, tb in files.items():
        if not (name.startswith(base + "_") and name.endswith("_anim.bin") and tb[:7] == b"BFANIMH"):
            continue
        length = n if fit == "native" else int(round(struct.unpack_from("<f", tb, 0x54)[0]))
        if length not in built:
            shaped = shape(rots, length, span, loop, "stretch" if fit == "native" else fit, spec.get("smooth", 3.0))
            waist = None
            if heading is None and spec.get("waist", "template") == "template":
                _, waist = scaled_waist(orig or files, base, sk, length, spec.get("waist_scale", 1.0))
            if spec.get("gait"):
                shaped = gait(sk, shaped, length, spec["gait"], intro=spec.get("span") == "intro", joints=joints)
            if spec.get("plant"):  # both feet down; "hips": "template" also gives Hips the template's angle
                hc = None
                if spec.get("hips") == "template":
                    # "hips_from": another template clip's pelvis (e.g. the ground idle a0_base_fa0 for the GW set:
                    # the template's a1_ clips are its SPACE set, pelvis +7 deg against -4 on the ground)
                    hb = spec.get("hips_from", base)
                    low = [x for nm, x in sorted((orig or files).items()) if nm.startswith(hb + "_")
                           and nm[len(hb) + 1:len(hb) + 3] in ("ll", "ln") and x[:7] == b"BFANIMH"]
                    hc = template_curve(low[0], sk.names.index("Hips"), length) if low else None
                    if hc and waist:  # lower_body then gives Hips waist^-1 x this: the template's own angle
                        hc = [tuple(to_euler(mul(euler_zyx([math.radians(x) for x in wv]),
                                                 euler_zyx([math.radians(x) for x in hv]))))
                              for wv, hv in zip(waist, hc)]
                fs = None
                if feet is not None:
                    fs = shape({0: feet["Left"], 1: feet["Right"]}, length, span, loop,
                               "stretch" if fit == "native" else fit, spec.get("smooth", 3.0))
                    fs = {"Left": fs[0], "Right": fs[1]}
                shaped = plant_legs(sk, shaped, length, hips=hc, feet=fs, joints=joints)
            r, t = lower_body(sk, shaped, length, waist=waist, joints=joints)
            if spec.get("gait") and spec["gait"].get("bob"):  # dip at each footfall (two per cycle)
                jr0 = sk.names.index("JointRoot")
                d = spec["gait"].get("duty", 0.6)
                t[jr0] = [(v[0], v[1] - spec["gait"]["bob"] * 0.5 * (1 + math.cos(4 * math.pi * (f / length - (1 - d) / 2))), v[2])
                          for f, v in enumerate(t[jr0])]
            # the hip height follows whichever foot is lower, so it kinks when they swap and picks up every wobble
            # of the legs: a hop on top of the stride. Smoothed hard.
            jr = sk.names.index("JointRoot")
            t[jr] = shape({jr: t[jr]}, length, None, loop, "stretch", spec.get("smooth_height", 4.0))[jr]
            if spec.get("bob") and loop:  # the source root's up-down movement (source units) on JointRoot
                path = src.root_path(spec["from"])
                up = src.axes[1]  # the game's up axis in source axes (PS2: y points down)
                seg = [(p[0], up[0] * p[0] + up[1] * p[1] + up[2] * p[2], 0.0) for p in path]
                bob = shape({0: seg}, length, span, loop, "stretch", spec.get("smooth_bob", 1.5))[0]
                mx = [sum(v[x] for v in bob) / len(bob) for x in range(2)]
                cm = src.unit_scale * spec["bob"]
                # vertical only: the sideways channel also carries the travel of a side dash (B010/02A: 128 cm
                # left over after the loop seam correction)
                t[jr] = [(tv[0], tv[1] + (bv[1] - mx[1]) * cm, tv[2]) for tv, bv in zip(t[jr], bob)]
            if heading is not None:  # the PS2 turn plus an extra turn, as one yaw on SubRoot (see split_heading)
                hd = shape({0: [(0.0, h, 0.0) for h in heading]}, length, span, False,
                           "stretch" if fit == "native" else fit, spec.get("smooth", 3.0))[0]
                extra = spec["spin"]
                if extra == "auto":  # finish a whole turn in the PS2 turn's direction, ending facing forward
                    end = hd[-1][1]
                    extra = math.copysign(360.0, end or 1.0) - end
                sc = spin_curve(extra, spec.get("spin_frames", 23), length)
                r = dict(r)
                r[sk.names.index("SubRoot")] = [(0.0, hv[1] + sv[1], 0.0) for hv, sv in zip(hd, sc)]
            built[length] = (r, t)
        r, t = built[length]
        sp1 = sk.names.index("Spine1")
        upper = name[len(base) + 1:len(base) + 3] in ("ul", "un")
        if upper and sp1 in r and spec.get("torso", "template") == "template":
            # the arms are the template's and aim from its torso: keep the template's torso posture (the PS2 dash
            # crouch leans it forward and tipped the gun down when boost-firing) and add only the PS2 torso's
            # movement around its average (the sway and bob)
            tc = template_curve(tb, sp1, length)
            if tc:
                mine = r[sp1]
                mean = [sum(v[x] for v in mine) / len(mine) for x in range(3)]
                r = dict(r)
                r[sp1] = [tuple(tc[f][x] + mine[f][x] - mean[x] for x in range(3)) for f in range(length + 1)]
        if spec.get("hold"):  # a still pose, like the game's own idles (single-frame clips): every frame = frame 0
            r = {k: [v[0]] * len(v) for k, v in r.items()}
            t = {k: [v[0]] * len(v) for k, v in t.items()}
        if spec.get("knees") == "template":
            # the knees as the template has them (the Zaku keys no knee in any of its 749 lower clips: the game bends
            # them itself, and in one-shot clips it overrides keyed knees, which looked wrong; 2026-12-10)
            kn = {sk.names.index(n) for n in ("LeftLeg", "RightLeg") if n in sk.names}
            r = {k: v for k, v in r.items() if k not in kn}
        out[name] = build_clip(tb, r, length, t)
        if upper and spec.get("waist_scale", 1.0) != 1.0 and heading is None:
            full, sc = scaled_waist(orig or files, base, sk, length, spec["waist_scale"])
            if full:
                out[name] = keep_arms_aim(out[name], sk, full, sc, length)
    if not out:
        raise ValueError(f"no clip {base}_* in the template bank")
    return out


BAKES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "motion_bakes")


def bake_clips(new, sk, bake):
    """events.json motionImports option "bake": "<file>.json" (data/motion_bakes, made by the IK bake tool from the
    IK-on game): the baked bones' rotations (Euler ZYX degrees per frame) replace those tracks in every file of
    `new` that carries them; the clip length stays the clip's own (the bake was made against it)."""
    path = bake if os.path.isabs(bake) else os.path.join(BAKES, bake)
    data = json.load(open(path, encoding="utf-8"))
    out = {}
    for name, tb in new.items():
        nb = struct.unpack_from("<I", tb, 0x40)[0]
        bmap = struct.unpack_from(f"<{nb}H", tb, 0x90)
        L = max(0, int(round(struct.unpack_from("<f", tb, 0x54)[0])))
        r = {}
        for bone, seq in data["rots"].items():
            i = sk.names.index(bone)
            if i < nb and bmap[i] & 0x1FFF != 0x1FFF:
                if len(seq) != L + 1:
                    raise ValueError(f"bake {bake}: {len(seq) - 1} frames, clip {name} has {L}")
                r[i] = [tuple(v) for v in seq]
        out[name] = build_clip(tb, r, L) if r else tb
    return out


def mark_clips(new, sk, marks, trans_marks=None):
    """Test markers: {bone: (x, y, z) degrees} held for the whole clip in every file of `new` that carries the bone
    (e.g. the upper half: an arm pose that tells, in game, which clip is playing; the legs stay as they are).
    events.json motionImports clip option "mark" (with "from": on the converted clip; without: on the bank's own);
    "mark_trans" {bone: (x, y, z)} holds a translation the same way (e.g. a LegVector moved to test the leg IK)."""
    out = {}
    for name, tb in new.items():
        nb = struct.unpack_from("<I", tb, 0x40)[0]
        bmap = struct.unpack_from(f"<{nb}H", tb, 0x90)
        L = max(0, int(round(struct.unpack_from("<f", tb, 0x54)[0])))
        def held(m):
            return {sk.names.index(n): [tuple(float(x) for x in v)] * (L + 1) for n, v in (m or {}).items()
                    if sk.names.index(n) < nb and bmap[sk.names.index(n)] & 0x1FFF != 0x1FFF}
        r, t = held(marks), held(trans_marks)
        out[name] = build_clip(tb, r, L, trans=t) if r or t else tb
    return out


def level_hips(new, sk, target, legs=("LeftUpLeg", "RightUpLeg")):
    """motionImports clip option "level_hips": (x, y, z) degrees: Hips held at that rotation in every file of `new`
    that carries it, the difference folded into the upper legs frame by frame (their world pose unchanged). For a
    stance whose lean rides the hips (a hover glide): the aim pose rides the hips too, so the lean tilted the gun;
    levelled, the legs keep the lean and the upper body aims from the stance's usual hips."""
    hi = sk.names.index("Hips")
    H1 = euler_zyx([math.radians(v) for v in target])
    out = {}
    for name, tb in new.items():
        nb = struct.unpack_from("<I", tb, 0x40)[0]
        L = max(0, int(round(struct.unpack_from("<f", tb, 0x54)[0])))
        hc = template_curve(tb, hi, L) if hi < nb else None
        if not hc:
            out[name] = tb
            continue
        r = {hi: [tuple(float(v) for v in target)] * (L + 1)}
        for leg in legs:
            li = sk.names.index(leg)
            lc = template_curve(tb, li, L) if li < nb else None
            if not lc:
                continue
            seq = []
            for f in range(L + 1):
                H0 = euler_zyx([math.radians(v) for v in hc[f]])
                U0 = euler_zyx([math.radians(v) for v in lc[f]])
                seq.append(tuple(to_euler(mul(tr(H1), mul(H0, U0)))))
            r[li] = seq
        out[name] = build_clip(tb, r, L)
    return out


def rot_add(new, sk, adds):
    """motionImports clip option "rot_add": {bone: (x, y, z) degrees} added to the bone's Euler keys in every frame
    of every file of `new` that animates it (e.g. a recovery pose's root lean taken back toward the idle's)."""
    out = {}
    for name, tb in new.items():
        nb = struct.unpack_from("<I", tb, 0x40)[0]
        L = max(0, int(round(struct.unpack_from("<f", tb, 0x54)[0])))
        r = {}
        for bone, v in adds.items():
            i = sk.names.index(bone)
            c = template_curve(tb, i, L) if i < nb else None
            if c:
                r[i] = [tuple(a + float(d) for a, d in zip(k, v)) for k in c]
        out[name] = build_clip(tb, r, L) if r else tb
    return out


HALF_TWIN = {"ln": ("ln", "ll"), "un": ("un", "ul"), "ll": ("ll", "ln"), "ul": ("ul", "un")}


def knee_dip(sk, rots, trans, L, depth, span=(0.0, 1.0)):
    """r13: the hips dip by depth * sin(pi t) (JointRoot height) while both ankles stay where they were: two-bone IK
    per leg (thigh + shin in the leg's own bend plane, the knee bending toward where it already points), each foot
    keeping its world angle. span (s0, s1): the part of the dip this clip plays, t running s0 -> s1 (12-17: a
    transform's two clips share one dip, (0, 0.5) down and (0.5, 1) back up). -> (rots, trans) with Hips' children
    UpLeg / Leg / Foot and JointRoot's height replaced."""
    import math
    gi = {n: i for i, n in enumerate(sk.names)}
    jr = gi["JointRoot"]
    E = lambda v: euler_zyx([math.radians(x) for x in v])
    legs = [(gi[s + "UpLeg"], gi[s + "Leg"], gi[s + "Foot"]) for s in ("Left", "Right")]
    I3 = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
    new = {b: [] for t in legs for b in t}
    base_t = trans.get(jr) or [tuple(sk.bind_t[jr])] * (L + 1)
    jt = []
    for f in range(L + 1):
        d = depth * math.sin(math.pi * (span[0] + (span[1] - span[0]) * f / max(1, L)))
        loc = {b: E(seq[f]) for b, seq in rots.items() if f < len(seq)}
        W = fk(sk, sk.bind_t, loc)
        for up, kn, ft in legs:
            P, K, F = W[up][1], W[kn][1], W[ft][1]
            P2 = [P[0], P[1] - d, P[2]]
            K0 = [K[0], K[1] - d, K[2]]
            L1, L2 = math.dist(P, K), math.dist(K, F)
            dd = min(math.dist(P2, F), 0.999 * (L1 + L2))
            u = _norm([F[i] - P2[i] for i in range(3)])
            kp = [K0[i] - P2[i] for i in range(3)]
            w = _norm([kp[i] - sum(a * b for a, b in zip(kp, u)) * u[i] for i in range(3)])
            a = math.acos(max(-1.0, min(1.0, (L1 ** 2 + dd ** 2 - L2 ** 2) / (2 * L1 * dd))))
            K2 = [P2[i] + L1 * (math.cos(a) * u[i] + math.sin(a) * w[i]) for i in range(3)]
            T2 = [P2[i] + dd * u[i] for i in range(3)]
            dup = _rot_between([K[i] - P[i] for i in range(3)], [K2[i] - P2[i] for i in range(3)])
            Rup = mul(dup, W[up][0])
            shin = [sum(dup[r][c] * (F[c] - K[c]) for c in range(3)) for r in range(3)]
            dkn = _rot_between(shin, [T2[i] - K2[i] for i in range(3)])
            Rkn = mul(dkn, mul(dup, W[kn][0]))
            parent = W[sk.parent[up]][0] if sk.parent[up] >= 0 else I3
            for b, R in ((up, mul(tr(parent), Rup)), (kn, mul(tr(Rup), Rkn)), (ft, mul(tr(Rkn), W[ft][0]))):
                v = to_euler(R)
                if new[b]:
                    v = [c + 360.0 * round((q - c) / 360.0) for c, q in zip(v, new[b][-1])]
                new[b].append(tuple(v))
        bt = base_t[min(f, len(base_t) - 1)]
        jt.append((bt[0], bt[1] - d, bt[2]))
    rots = dict(rots)
    rots.update(new)
    trans = dict(trans)
    trans[jr] = jt
    return rots, trans


def blend_clips(files, sk, base, spec):
    """{"blend": [clip A, clip B], "ease": true, "dip": y} -> every template file of `base` rebuilt as a pose blend:
    each bone A's frame 0 -> B's frame 0 over the template's own length (eased), hip height (JointRoot y) dipping by
    `dip` half way. {"blend": [A, A]} holds A. For a transform (12-15: the PS2 dip started and ended on the standing
    pose, so entering GW snapped into the hover pose at the end): into the form = blend [normal idle, form idle],
    the form's hold clips = blend [form idle, form idle], back = blend [form idle, normal idle].
    "dip_span": [s0, s1] (default [0, 1]): the part of the dip / lean / knee_dip curve (sin pi t) this clip plays.
    12-17: the game holds a transform's first clip on its last frame while it swaps the unit, then plays the
    second, so one dip split over the pair ([0, 0.5] down, [0.5, 1] up) holds the crouch during the swap and
    meets at the bottom with no jump (a whole dip in the 9-frame first clip read as a hiccup, then a freeze)."""
    import math
    a_base, b_base = spec["blend"]
    s0, s1 = (float(x) for x in spec.get("dip_span", (0.0, 1.0)))
    phase = lambda t: math.sin(math.pi * (s0 + (s1 - s0) * t))
    out = {}
    jr = sk.names.index("JointRoot") if "JointRoot" in sk.names else -1
    for name, tb in files.items():
        if not (name.startswith(base + "_") and name.endswith("_anim.bin") and tb[:7] == b"BFANIMH"):
            continue
        half = name[len(base) + 1:len(base) + 3]

        def pick(cb):
            for h in HALF_TWIN.get(half, (half,)):
                n2 = f"{cb}_{h}_anim.bin"
                if n2 in files:
                    return files[n2]
            raise ValueError(f"blend: no {cb}_{half} (or twin) in the bank")
        fa, fb = pick(a_base), pick(b_base)
        L = int(round(struct.unpack_from("<f", tb, 0x54)[0]))
        nb = struct.unpack_from("<I", tb, 0x40)[0]
        rots, trans = {}, {}
        upper = half[:1] == "u"

        def weight(t):
            """eased 0 -> 1; r13: the upper body starts `upper_lag` of the clip late and settles past its target
            by a little (easeOutBack `upper_back`), so the torso follows the legs instead of moving in lockstep"""
            if upper and spec.get("upper_lag"):
                t = min(1.0, max(0.0, (t - spec["upper_lag"]) / (1.0 - spec["upper_lag"])))
            if upper and spec.get("upper_back"):
                c = float(spec["upper_back"])
                x = t - 1.0
                return 1.0 + (c + 1.0) * x ** 3 + c * x ** 2
            return 0.5 - 0.5 * math.cos(math.pi * t) if spec.get("ease", True) else t
        for i in range(min(nb, sk.n)):
            for is_t, dst in ((False, rots), (True, trans)):
                ca, cbv = template_curve(fa, i, 1, is_t), template_curve(fb, i, 1, is_t)
                if ca is None and cbv is None:
                    continue
                va, vb = (ca or cbv)[0], (cbv or ca)[0]
                d = [vb[x] - va[x] for x in range(3)]
                if not is_t:
                    d = [(x + 180.0) % 360.0 - 180.0 for x in d]
                seq = []
                for f in range(L + 1):
                    k = weight(f / max(1, L))
                    v = [va[x] + d[x] * k for x in range(3)]
                    if is_t and i == jr and spec.get("dip"):
                        v[1] -= spec["dip"] * phase(f / max(1, L))
                    seq.append(tuple(v))
                dst[i] = seq
        # r13: translation channels the template carries but neither idle has (the old transform clips' SubRoot /
        # JointRoot / LegVector / shield moves: the body sat 1-2 units low and slid sideways, the IK targets lifted
        # the feet) -> held at the rest, the way the idles leave them
        for i in range(min(nb, sk.n)):
            if i not in trans and template_curve(tb, i, 1, True) is not None:
                trans[i] = [tuple(sk.bind_t[i])] * (L + 1)
        if spec.get("lean") and upper and "Spine" in sk.names:  # forward lean riding the dip, the torso a beat late
            si = sk.names.index("Spine")
            if si in rots:
                lag = spec.get("upper_lag", 0.0)
                rots[si] = [(v[0] + spec["lean"] * phase(min(1.0, max(0.0, (f / max(1, L) - lag) / (1 - lag)))),
                             v[1], v[2]) for f, v in enumerate(rots[si])]
        if spec.get("knee_dip") and not upper and jr >= 0:
            rots, trans = knee_dip(sk, rots, trans, L, spec["knee_dip"], (s0, s1))
        if spec.get("plant") and jr in trans and not upper and not spec.get("knee_dip"):
            # r13: the lower foot kept on the line between its heights in A and B (both idles stand on the ground):
            # per frame FK of the blended legs, JointRoot's height takes up the difference (the plain blend let the
            # ankles dip below the floor going into the crouch and lift coming out of it)
            feet = [sk.names.index(n) for n in ("LeftFoot", "RightFoot") if n in sk.names]
            E = lambda v: euler_zyx([math.radians(x) for x in v])
            gs = []
            for f in range(L + 1):
                W = fk(sk, sk.bind_t, {b: E(seq[f]) for b, seq in rots.items()})
                gs.append(min(W[ft][1][1] for ft in feet))
            ty = [v[1] for v in trans[jr]]
            y0, y1 = ty[0] + gs[0], ty[-1] + gs[-1]
            trans[jr] = [(v[0], y0 + (y1 - y0) * (f / max(1, L)) - gs[f], v[2]) for f, v in enumerate(trans[jr])]
        out[name] = build_clip(tb, rots, L, trans)
    if not out:
        raise ValueError(f"no clip {base}_* in the template bank")
    return out


def apply(files, clips, src, report=None, joints=None):
    """A bank's files with clips {game clip base: PS2 clip} converted in (events.json motionImports): each base's
    template files (the bank's own clips of that name, e.g. _ul and _ll) are rebuilt, and the bank's has_anim
    masks get the rotation bit (0x02) of every bone the new clips key."""
    sk = Skel([v for k, v in files.items() if k.endswith("_skel.bin")][0])
    hname = next((n for n in files if n.endswith("_has_anim.bin")), None)
    masks = dict(has_anim_read(files[hname])) if hname else {}
    order = [n for n, _ in has_anim_read(files[hname])] if hname else []
    files = dict(files)
    orig = dict(files)  # the templates as they came: the waist lean is read from these, not from clips rebuilt here
    for base, clip in clips.items():
        marks = clip.get("mark", {}) if isinstance(clip, dict) else {}
        tmarks = clip.get("mark_trans", {}) if isinstance(clip, dict) else {}
        if isinstance(clip, dict) and clip.get("blend"):
            new = blend_clips(orig, sk, base, clip)
        elif isinstance(clip, dict) and "from" not in clip:  # mark / bake only: the bank's own clip
            new = {n: tb for n, tb in files.items() if n.startswith(base + "_") and n.endswith("_anim.bin")}
            if not new:
                raise ValueError(f"no clip {base}_* in the template bank")
            if clip.get("bake"):
                new = bake_clips(new, sk, clip["bake"])
        else:
            new = convert(src, clip, base, files, orig=orig, joints=joints)
            if clip.get("bake"):  # e.g. a the leg pre-correction tool counter-correction of the converted clip's legs
                new = bake_clips(new, sk, clip["bake"])
        if marks or tmarks:
            new = mark_clips(new, sk, marks, tmarks)
        if isinstance(clip, dict) and clip.get("level_hips") is not None:
            new = level_hips(new, sk, clip["level_hips"])
        if isinstance(clip, dict) and clip.get("rot_add"):
            new = rot_add(new, sk, clip["rot_add"])
        if isinstance(clip, dict) and clip.get("waist_scale", 1.0) != 1.0:
            # the other weapon stances' upper-body clips (c0 bazooka, ...) ride on the same lower body: re-aim them too
            for n2, tb in list(files.items()):
                if (n2[0] != base[0] and n2[1:].startswith(base[1:] + "_u") and n2.endswith("_anim.bin")
                        and tb[:7] == b"BFANIMH"):
                    L2 = int(round(struct.unpack_from("<f", tb, 0x54)[0]))
                    full, sc = scaled_waist(orig, base, sk, L2, clip["waist_scale"])
                    if full:
                        new[n2] = keep_arms_aim(orig[n2], sk, full, sc, L2)
        files.update(new)
        rots_bones = {sk.names.index(n) for n in src.bone_map if n in sk.names} | {sk.names.index(n) for n in marks}
        if isinstance(clip, dict) and clip.get("level_hips") is not None:
            rots_bones |= {sk.names.index(n) for n in ("Hips", "LeftUpLeg", "RightUpLeg")}
        if isinstance(clip, dict) and clip.get("rot_add"):
            rots_bones |= {sk.names.index(n) for n in clip["rot_add"]}
        if isinstance(clip, dict) and clip.get("blend"):  # every bone the idles key
            rots_bones |= set(range(sk.n))
        if isinstance(clip, dict) and clip.get("bake"):
            bp = clip["bake"] if os.path.isabs(clip["bake"]) else os.path.join(BAKES, clip["bake"])
            rots_bones |= {sk.names.index(n) for n in json.load(open(bp, encoding="utf-8"))["rots"]}
        for name, b in new.items():
            key = name[:-len("_anim.bin")]
            if key in masks:
                m = bytearray(masks[key])
                nb = struct.unpack_from("<I", b, 0x40)[0]
                bmap = struct.unpack_from(f"<{nb}H", b, 0x90)
                for i in rots_bones:
                    if i < len(m) and bmap[i] & 0x1FFF != 0x1FFF:
                        m[i] |= 0x02
                masks[key] = bytes(m)
        if report is not None:
            report.append(f"motion {clip} -> {', '.join(sorted(new))}")
    if hname:
        files[hname] = has_anim_write([(n, masks[n]) for n in order])
    return files
