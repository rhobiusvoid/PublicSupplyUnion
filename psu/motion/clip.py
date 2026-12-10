"""Animation clips ("BFANIMH", <name>_anim.bin inside a bank).

Header (little-endian, 0x90 bytes): 0x18 u64 file size, 0x28 u64 track records, 0x30 u64 key data, 0x40 u32 bone
count, 0x44 u32 track count, 0x50 f32 (unknown), 0x54 f32 length in frames, 0x58 f32 frames per second (30), 0x5c
f32 1.0, 0x60 build date string. At 0x90: one u16 per skeleton bone: track index (low 13 bits, 0x1fff = no track)
| 0x2000 rotation used | 0x4000 translation used. Track records (0x50) start at the next 16-byte boundary.

Track record: u32 flags, u16 parent bone (root 0xffff), u16 0, 9 x f32 rest values (rotation xyz in degrees,
translation xyz, scale xyz), u32 0, 8 x (u16 start, u16 count) curve slots: 0-2 rotation x/y/z, 3-5 translation
x/y/z, 6-7 not decoded. Record flags: 0xff200000 static, | 0x00c00000 with rotation, | 0x00400000 with translation;
a slot s has float keys when 0x400 << s is set (always with 2 << s).

Key data: each curve is `count` keys at key data + 16 * start. Half keys (6 bytes): u16 frame, f16 value, f16
slope; float keys (12 bytes): f32 frame, value, slope. Value = rest + key value; between keys a cubic Hermite with
the stored slopes (units per frame); before the first and after the last key the curve holds.
The game's key data is not tightly packed (it keeps unreferenced bytes between curves), so a clip keeps its key data
as read, and a changed curve is appended to the end. That way an unchanged clip rewrites byte-identical.
Rotations: R = Rz(z) @ Ry(y) @ Rx(x) (column vectors; the skeleton's row-vector matrix is its transpose).
"""
import struct

MAGIC = b"BFANIMH"
NO_TRACK = 0x1FFF
ROT_USED, TRANS_USED = 0x2000, 0x4000
ROTATION, TRANSLATION, SCALE = (0, 1, 2), (3, 4, 5), (6, 7)


def _up16(n):
    return (n + 15) & ~15


class Track:
    __slots__ = ("raw",)

    def __init__(self, raw):
        self.raw = bytearray(raw)

    @property
    def flags(self):
        return struct.unpack_from("<I", self.raw, 0)[0]

    @flags.setter
    def flags(self, v):
        struct.pack_into("<I", self.raw, 0, v & 0xFFFFFFFF)

    @property
    def parent(self):
        p = struct.unpack_from("<H", self.raw, 4)[0]
        return -1 if p == 0xFFFF else p

    @parent.setter
    def parent(self, p):
        struct.pack_into("<H", self.raw, 4, 0xFFFF if p is None or p < 0 else p)

    @property
    def rest(self):
        return list(struct.unpack_from("<9f", self.raw, 8))

    @rest.setter
    def rest(self, v):
        struct.pack_into("<9f", self.raw, 8, *v)

    def slot(self, s):
        return struct.unpack_from("<2H", self.raw, 0x30 + 4 * s)

    def set_slot(self, s, start, count):
        struct.pack_into("<2H", self.raw, 0x30 + 4 * s, start, count)

    def is_float(self, s):
        return bool(self.flags & (0x400 << s))

    def animated(self, s):
        return self.slot(s)[1] > 0


class Clip:
    def __init__(self, header, bone_map, tracks, keys):
        self.header = bytearray(header)  # 0x90 bytes
        self.bone_map = list(bone_map)
        self.tracks = tracks
        self.keys = bytearray(keys)

    # ---------------------------------------------------------------- bytes
    @classmethod
    def parse(cls, b):
        b = bytes(b)
        if b[:7] != MAGIC:
            raise ValueError("not an animation clip (BFANIMH)")
        nb, nt = struct.unpack_from("<II", b, 0x40)
        to, do = struct.unpack_from("<QQ", b, 0x28)
        if to != _up16(0x90 + 2 * nb) or do != to + 0x50 * nt:
            raise ValueError("clip with an unexpected layout (please report the file)")
        if struct.unpack_from("<Q", b, 0x18)[0] != len(b):
            raise ValueError("clip size field does not match its length")
        bmap = struct.unpack_from(f"<{nb}H", b, 0x90)
        tracks = [Track(b[to + 0x50 * t:to + 0x50 * (t + 1)]) for t in range(nt)]
        return cls(b[:0x90], bmap, tracks, b[do:])

    def to_bytes(self):
        nb, nt = len(self.bone_map), len(self.tracks)
        to = _up16(0x90 + 2 * nb)
        do = to + 0x50 * nt
        out = bytearray(self.header)
        out += struct.pack(f"<{nb}H", *self.bone_map)
        out += bytes(to - len(out))
        for t in self.tracks:
            out += t.raw
        out += self.keys
        struct.pack_into("<Q", out, 0x18, len(out))
        struct.pack_into("<QQ", out, 0x28, to, do)
        struct.pack_into("<II", out, 0x40, nb, nt)
        return bytes(out)

    # ---------------------------------------------------------------- header values
    @property
    def length(self):
        """Length in frames."""
        return struct.unpack_from("<f", self.header, 0x54)[0]

    @length.setter
    def length(self, frames):
        struct.pack_into("<f", self.header, 0x54, float(frames))

    @property
    def fps(self):
        return struct.unpack_from("<f", self.header, 0x58)[0]

    @property
    def date(self):
        return bytes(self.header[0x60:0x90]).split(b"\0")[0].decode("ascii", "replace")

    # ---------------------------------------------------------------- bones and tracks
    def track_of(self, bone):
        """The Track that animates skeleton bone `bone`, or None."""
        if bone >= len(self.bone_map):
            return None
        t = self.bone_map[bone] & NO_TRACK
        return None if t == NO_TRACK or t >= len(self.tracks) else self.tracks[t]

    def bones(self):
        """Skeleton bones that have a track."""
        return [i for i in range(len(self.bone_map)) if self.track_of(i) is not None]

    # ---------------------------------------------------------------- curves
    def curve_keys(self, track, s):
        """[(frame, value, slope)] of slot s (values relative to the rest value), [] if not animated."""
        start, n = track.slot(s)
        if not n:
            return []
        o = 16 * start
        if track.is_float(s):
            return [struct.unpack_from("<3f", self.keys, o + 12 * i) for i in range(n)]
        return [tuple(float(x) for x in struct.unpack_from("<H2e", self.keys, o + 6 * i)) for i in range(n)]

    def set_curve_keys(self, track, s, keys, use_float=False):
        """Replace slot s's keys [(frame, value, slope)], values relative to the rest value. [] = not animated.
        The keys are appended to the key data; the old ones stay (unreferenced)."""
        fl = track.flags & ~((0x400 << s) | (2 << s))
        if not keys:
            track.set_slot(s, 0, 0)
            track.flags = fl
            return
        self.keys += bytes(_up16(len(self.keys)) - len(self.keys))
        start = len(self.keys) // 16
        if start >= 0x10000:
            raise ValueError("clip key data is full (over 1 MiB)")
        for f, v, m in keys:
            if use_float:
                self.keys += struct.pack("<3f", f, v, m)
            else:
                self.keys += struct.pack("<H2e", int(round(f)), _half(v), _half(m))
        self.keys += bytes(_up16(len(self.keys)) - len(self.keys))
        track.set_slot(s, start, len(keys))
        track.flags = fl | (((0x400 << s) | (2 << s)) if use_float else 0)

    def sample(self, track, s, frames):
        """Absolute values of slot s (rest + curve) at the given frames."""
        rest = track.rest[s] if s < 9 else 0.0
        return [rest + v for v in hermite(self.curve_keys(track, s), frames)]

    def set_dense(self, bone, s0, per_frame, tol=None):
        """Replace a bone's three rotation (s0 = 0) or translation (s0 = 3) curves from per-frame (x, y, z) values
        (as the game's own clips: thinned to the frames that matter, slopes from neighbours, rest = mid-range, a
        constant curve = no keys). The bone must already have a track in this clip."""
        t = self.track_of(bone)
        if t is None:
            raise KeyError(f"bone {bone} has no track in this clip")
        tol = tol if tol is not None else (0.4 if s0 == 0 else 0.02)
        rest = t.rest
        for ax in range(3):
            vals = [v[ax] for v in per_frame]
            mid = (max(vals) + min(vals)) / 2
            rest[s0 + ax] = mid
            t.rest = rest
            if max(vals) - min(vals) < 1e-3:
                self.set_curve_keys(t, s0 + ax, [])
                continue
            keys = []
            for f in thin(vals, tol):
                a, c = max(0, f - 1), min(len(vals) - 1, f + 1)
                keys.append((f, vals[f] - mid, (vals[c] - vals[a]) / max(1, c - a)))
            self.set_curve_keys(t, s0 + ax, keys)
        t.flags = t.flags | (0xFFE00000 if s0 == 0 else 0xFF600000)
        self.bone_map[bone] |= ROT_USED if s0 == 0 else TRANS_USED


def _half(v):
    return max(-65504.0, min(65504.0, v))


def hermite(keys, frames):
    """Evaluate a curve [(frame, value, slope)] at frames (cubic Hermite, slopes per frame, held outside)."""
    if not keys:
        return [0.0 for _ in frames]
    out, j = [], 0
    for f in frames:
        if f <= keys[0][0]:
            out.append(keys[0][1])
            continue
        if f >= keys[-1][0]:
            out.append(keys[-1][1])
            continue
        while not (keys[j][0] <= f < keys[j + 1][0]):
            j = j + 1 if f >= keys[j + 1][0] else 0
        (f0, v0, m0), (f1, v1, m1) = keys[j], keys[j + 1]
        h = f1 - f0
        t = (f - f0) / h
        t2, t3 = t * t, t * t * t
        out.append((2 * t3 - 3 * t2 + 1) * v0 + (t3 - 2 * t2 + t) * h * m0 + (-2 * t3 + 3 * t2) * v1
                   + (t3 - t2) * h * m1)
    return out


def thin(vals, tol):
    """Frames to key so a linear reading of the curve stays within tol (Ramer-Douglas-Peucker)."""
    keep, todo = {0, len(vals) - 1}, [(0, len(vals) - 1)]
    while todo:
        a, b = todo.pop()
        worst, at = 0.0, None
        for f in range(a + 1, b):
            d = abs(vals[f] - (vals[a] + (vals[b] - vals[a]) * (f - a) / (b - a)))
            if d > worst:
                worst, at = d, f
        if at is not None and worst > tol:
            keep.add(at)
            todo += [(a, at), (at, b)]
    return sorted(keep)


def retarget(clip, src, dst, keep_lengths=True):
    """A Clip made for skeleton src, rebuilt for skeleton dst (bones matched by Skeleton.key). Bones dst lacks are
    dropped; a dst bone src lacks gets no track. keep_lengths: a track that does not animate translation takes
    dst's bind translation, so the receiving suit keeps its proportions."""
    if len(clip.bone_map) != src.n:
        raise ValueError(f"clip has {len(clip.bone_map)} bones, skeleton {src.n}")
    tracks, bmap = [], []
    for j in range(dst.n):
        i = src.index.get(dst.key[j])
        t = clip.track_of(i) if i is not None else None
        if t is None:
            bmap.append(NO_TRACK)
            continue
        nt = Track(t.raw)
        nt.parent = dst.parent[j]
        if keep_lengths and not any(nt.animated(s) for s in TRANSLATION):
            r = nt.rest
            r[3:6] = dst.bind_translation(j)
            nt.rest = r
        bmap.append((clip.bone_map[i] & ~NO_TRACK) | len(tracks))
        tracks.append(nt)
    return Clip(clip.header, bmap, tracks, clip.keys)


def read(b):
    return Clip.parse(b)
