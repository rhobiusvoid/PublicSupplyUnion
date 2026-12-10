"""yanm.py - research: VOTOMS PS2 motions (motion/at.mpc, read with dip.mpc_entries; 621 clips
"A000/00A" ... in 206 groups). PARTLY DECODED (2026-12-09); nothing here plays a motion yet.

    python psu/motion/ps2/yanm.py dump <clip, e.g. A000/00A> [bone filter]

Decoded (2026-12-09, checked by posing the PS2 model: B000/00A walks cleanly, front and side):
  file     "YANM", u32 size, u8 2, u8 ?, u16 0, u32 8; pointers in the file are relative to offset 8
  records  from 0x10, one per animated bone, until a non-record: u32 type, u32 bone name hash
           (h = rol(h, 7) ^ c over the name's bytes), then (u32 pointer, u32 key count) for channel 0, four floats,
           (pointer, count) for the remaining channels. Type byte 2 = record size (0x30: 3 channels, 0x38: 4),
           byte 1 = one bit per channel (0xc2 = 0x80|0x40|0x02; 0xd2 adds 0x10, the extra channel).
  keys     4 bytes: x, y, z (signed), then the frames since the previous key (u8; the first key 0).
  channel 0  translation; the root's (AT_Bip) moves every frame. The floats look like its per-axis scale
             (1e-6 on other bones, whose two keys are noise). Not applied yet.
  channel 1  ROTATION: Euler angles in byte units (256 = a full turn), applied R = Rz * Ry * Rx (the order the
             rest pose uses). Keys switch freely between equivalent Euler forms ((63, -128, 57) = (-62, 0, -71)),
             so they MUST be interpolated as rotations: quaternion per key, slerp between (rotation()).
  channel 2 of 0x38 records  large values that vary with channel 1: likely a fine residual (1/256 of a step);
             not applied (channel 1 alone is 1.4 degrees exact).
  last channel  values of +-1 in every record: unknown, ignored.
  AT_Bip's channel 1 is unlike the others (not understood): the root keeps its rest rotation.
Clips (motion/at.mpc, 621 in 206 groups): B000 = walk, 8 directions (00A..07A, 50 frames); B010 (8 x 55) looks like
the Grindwheel dash; the rest not identified yet (scratchpad renders, pose_ps2.py).
"""
import math
import os
import struct
import sys
from . import dip as V  # noqa: E402

M32 = 0xFFFFFFFF
BASE = 8  # pointers are relative to this file offset


def name_hash(name):
    h = 0
    for c in name.encode():
        h = (((h << 7) | (h >> 25)) & M32) ^ c
    return h


def records(d):
    """-> (frames, [(bone hash, type, [(pointer, count)], floats4)])"""
    assert d[:4] == b"YANM", d[:8]
    frames = d[9]
    out, o = [], 0x10
    while o + 8 <= len(d):
        t, h = struct.unpack_from("<2I", d, o)
        size = t >> 16
        if t & 0xFF or size not in (0x30, 0x38):
            break
        ch = [struct.unpack_from("<2I", d, o + 8)]
        floats = struct.unpack_from("<4f", d, o + 16)
        p = o + 32
        while p < o + size:
            ch.append(struct.unpack_from("<2I", d, p))
            p += 8
        out.append((h, t, ch, floats))
        o += size
    return frames, out


def quat(e):
    """Euler (x, y, z) radians, R = Rz Ry Rx -> quaternion (w, x, y, z)"""
    cx, sx = math.cos(e[0] / 2), math.sin(e[0] / 2)
    cy, sy = math.cos(e[1] / 2), math.sin(e[1] / 2)
    cz, sz = math.cos(e[2] / 2), math.sin(e[2] / 2)
    return (cz * cy * cx + sz * sy * sx, cz * cy * sx - sz * sy * cx, cz * sy * cx + sz * cy * sx,
            sz * cy * cx - cz * sy * sx)


def slerp(a, b, f):
    dot = sum(p * q for p, q in zip(a, b))
    if dot < 0:
        b, dot = tuple(-q for q in b), -dot
    if dot > 0.9995:
        r = tuple(p + (q - p) * f for p, q in zip(a, b))
    else:
        th = math.acos(dot)
        s1, s2 = math.sin((1 - f) * th) / math.sin(th), math.sin(f * th) / math.sin(th)
        r = tuple(p * s1 + q * s2 for p, q in zip(a, b))
    n = math.sqrt(sum(c * c for c in r))
    return tuple(c / n for c in r)


def length(d):
    """clip length in frames (the longest channel)"""
    _, recs = records(d)
    return max(sum(k[3] for k in keys(d, p, c)) for _, _, ch, _ in recs for p, c in ch)


def rotation(d, channel, frame):
    """a bone's rotation channel (pointer, count) at a frame -> quaternion (w, x, y, z)"""
    t, pts = 0, []
    for k in keys(d, *channel):
        t += k[3]
        pts.append((t, quat([v * 2 * math.pi / 256 for v in k[:3]])))
    prev = pts[0]
    for q in pts:
        if q[0] >= frame:
            return q[1] if q[0] == prev[0] else slerp(prev[1], q[1], (frame - prev[0]) / (q[0] - prev[0]))
        prev = q
    return pts[-1][1]


def pose(d, frame):
    """{bone name hash: quaternion} at a frame (every bone the clip animates, root included)"""
    _, recs = records(d)
    return {h: rotation(d, ch[1], frame) for h, _, ch, _ in recs}


def keys(d, pointer, count):
    """-> [(v0, v1, v2, duration in half-frames)] (signed value bytes)"""
    o = BASE + pointer
    return [struct.unpack_from("<bbbB", d, o + 4 * k) for k in range(count)]


def main(argv):
    if len(argv) < 2 or argv[0] != "dump":
        sys.exit(__doc__)
    root = os.path.join(os.path.expanduser("~"), "Downloads", "VOTOMS PS2", "_extract")
    clips = dict(V.mpc_entries(open(os.path.join(root, "motion", "at.mpc"), "rb").read()))
    from . import ymp as Y
    pack = dict(V.pac_entries(open(os.path.join(root, "at", "000_0.atp"), "rb").read()))
    names = {name_hash(b[0]): b[0] for b in Y.read(pack["a000.ymp"])["bones"]}
    d = clips[argv[1]]
    frames, recs = records(d)
    print(argv[1], "frames", frames, "records", len(recs))
    for h, t, ch, fl in recs:
        n = names.get(h, f"{h:#010x}")
        if len(argv) > 2 and argv[2].lower() not in n.lower():
            continue
        print(f"{n:16} {t:#x} floats {[round(x, 4) for x in fl]}")
        for i, (p, c) in enumerate(ch):
            ks = keys(d, p, c)
            print(f"   ch{i} {c:3} keys, {sum(k[3] for k in ks):4} half-frames: {ks[:8]}{' ...' if c > 8 else ''}")


if __name__ == "__main__":
    main(sys.argv[1:])
