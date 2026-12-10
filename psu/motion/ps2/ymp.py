"""ymp.py - research: read VOTOMS PS2 .ymp models (inside at/*.atp, weapon/*.pac, machine/*.pac of _DATA.DIP;
see dip.py) and export them as Wavefront OBJ, for the Scopedog's own model. Never commit the output.

    python psu/motion/ps2/ymp.py obj <pack.atp|.pac> <out folder> [part filter]

Format (little-endian). "DUMY" u32 0, "YOBJ" u32 size, then the object; every pointer is relative to 0x10 (the
object start); a POF0 pointer list follows the object (Sega Ninja style: 2-bit size code + offset/4 deltas).
  object +0x00  u32 0, u32 size, u32 0, u32 0
  +0x10 u32 mesh count, u32 bone count, u32 ?, ptr meshes, ptr bones, ptr names, ptr names, u32 1
  mesh (0x40):  u32 block count, u32 material group count, ptr blocks, ptr material groups
                u32 0, u32 1, ptr ?, ptr material groups (second pass, same groups)
                u32 flags, u32 0, u32 vertex count, u32 1, float4 bounding sphere (centre, radius)
  block (0x20): u32 vertex count, u32 1, ptr positions (float4, w 1), ptr normals (float4, w 0),
                i32 bone, -1, -1, -1   (each block = vertices rigidly bound to one bone)
  material group (0xd0): float4 colours, +0x28 u32 texture (index into the first name list), +0x58 u32 environment
                map (index of "enviroment" in the same list), ...,
                +0xc0 u32 flags (low byte = texture?), u32 strip count, ptr strip list, ptr ?
  strip (0x10): u32 3 (NREG), u32 3, u32 vertex count, ptr vertices; a GS GIF tag sits 0x10 before the vertices
                (PRIM 4 = triangle strip)
  strip vertex (0x20): float u, float v, float q (1.0), u32 vertex index (into the mesh's blocks, in order),
                float4 colour
  names (ptr at +0x24): 16-byte names: the textures used (by index), "enviroment", the part name
  bone (0x50, at ptr bones): name[16], float4 local translation, float4 rotation (Euler, radians), i32 parent, ...
Positions come out in the model's own space (Y down, PS2 units); see the notes in the export.
"""
import os
import struct
import sys
from . import dip as V  # noqa: E402

B = 0x10


def u32(d, o):
    return struct.unpack_from("<I", d, B + o)[0]


def i32(d, o):
    return struct.unpack_from("<i", d, B + o)[0]


def f4(d, o):
    return struct.unpack_from("<4f", d, B + o)


def read(d):
    """-> {"meshes": [{"verts": [(x,y,z)], "normals", "bones": [bone per vertex], "strips": [[(index,u,v)]]}],
    "bones": [(name, t, r)]}"""
    assert d[8:12] == b"YOBJ", "not a ymp"
    nmesh, nbone, _, pmesh, pbone = struct.unpack_from("<5I", d, B + 0x10)
    meshes = []
    for m in range(nmesh):
        mo = pmesh + 0x40 * m
        nblk, ngrp, pblk, pgrp = struct.unpack_from("<4I", d, B + mo)
        verts, norms, vb = [], [], []
        for k in range(nblk):
            bo = pblk + 0x20 * k
            nv, _, pp, pn = struct.unpack_from("<4I", d, B + bo)
            bone = i32(d, bo + 0x10)
            for j in range(nv):
                verts.append(f4(d, pp + 16 * j)[:3])
                norms.append(f4(d, pn + 16 * j)[:3])
                vb.append(bone)
        groups = []
        for g in range(ngrp):
            go = pgrp + 0xD0 * g
            flags, nstrip, pstrip = struct.unpack_from("<3I", d, B + go + 0xC0)
            tex = struct.unpack_from("<I", d, B + go + 0x28)[0]
            strips = []
            for s in range(nstrip):
                so = pstrip + 0x10 * s
                _, _, nv, pv = struct.unpack_from("<4I", d, B + so)
                prim = (struct.unpack_from("<Q", d, B + pv - 0x10)[0] >> 47) & 7
                sv = []
                for j in range(nv):
                    uu, vv, _, idx = struct.unpack_from("<3fI", d, B + pv + 0x20 * j)
                    sv.append((idx, uu, vv))
                strips.append((prim, sv))
            groups.append({"flags": flags, "strips": strips, "tex": tex})
        meshes.append({"verts": verts, "normals": norms, "bones": vb, "groups": groups})
    bones = []
    for k in range(nbone):
        bo = pbone + 0x50 * k
        name = d[B + bo:B + bo + 16].split(b"\0")[0].decode("ascii", "replace")
        bones.append((name, f4(d, bo + 0x10), f4(d, bo + 0x20), i32(d, bo + 0x30)))
    names = []
    pn = struct.unpack_from("<I", d, B + 0x24)[0]
    for k in range(64):
        e = d[B + pn + 16 * k:B + pn + 16 * k + 16]
        if not e.strip(b"\0") or not all(32 <= c < 127 or c == 0 for c in e):
            break
        names.append(e.split(b"\0")[0].decode())
    return {"meshes": meshes, "bones": bones, "textures": names}


def to_obj(model, name, mtl=None):
    lines, vbase, tbase = [f"# {name}"] + ([f"mtllib {mtl}.mtl"] if mtl else []), 1, 1
    for mi, m in enumerate(model["meshes"]):
        lines.append(f"o {name}_{mi}")
        lines += [f"v {x:.4f} {-y:.4f} {z:.4f}" for x, y, z in m["verts"]]  # flip Y (PS2 data is Y-down)
        lines += [f"vn {x:.4f} {-y:.4f} {z:.4f}" for x, y, z in m["normals"]]
        for g in m["groups"]:
            if g["tex"] < len(model["textures"]):
                lines.append(f"usemtl {model['textures'][g['tex']]}")
            for prim, sv in g["strips"]:
                for idx, uu, vv in sv:
                    lines.append(f"vt {uu:.5f} {1 - vv:.5f}")
                tris = []
                if prim == 4:  # strip
                    for j in range(2, len(sv)):
                        a, b, c = j - 2, j - 1, j
                        tris.append((a, b, c) if j % 2 == 0 else (b, a, c))
                else:  # plain triangles
                    tris = [(j, j + 1, j + 2) for j in range(0, len(sv) - 2, 3)]
                for t in tris:
                    ids = [sv[k][0] for k in t]
                    if len(set(ids)) < 3:
                        continue  # degenerate (strip joins)
                    lines.append("f " + " ".join(f"{vbase + sv[k][0]}/{tbase + k}/{vbase + sv[k][0]}" for k in t[::-1]))
                tbase += len(sv)
        vbase += len(m["verts"])
    return "\n".join(lines) + "\n"


def main(argv):
    if len(argv) < 3 or argv[0] != "obj":
        sys.exit(__doc__)
    ents = V.pac_entries(open(argv[1], "rb").read())
    os.makedirs(argv[2], exist_ok=True)
    flt = argv[3] if len(argv) > 3 else ""
    for n, d in ents:
        if not n.endswith(".ymp") or flt not in n:
            continue
        m = read(d)
        base = os.path.join(argv[2], n[:-4])
        open(base + ".obj", "w").write(to_obj(m, n[:-4], "tex"))
        with open(os.path.join(argv[2], "tex.mtl"), "a") as f:
            for t in m["textures"]:
                f.write(f"newmtl {t}\nKd 1 1 1\nmap_Kd tex/{t}.png\n\n")
        nv = sum(len(x["verts"]) for x in m["meshes"])
        print(f"{n}: {len(m['meshes'])} meshes, {nv} vertices, {len(m['bones'])} bones")


if __name__ == "__main__":
    main(sys.argv[1:])
