"""Models: <path>/<model>_Mdl.bin ("BFMDLH") + _Vtx.bin (vertex and index data) + _Tex.bin (DDS textures).

_Mdl.bin header (little-endian):
  +0x18 u32 ?, u32 _Vtx.bin size; +0x30 u64 nodes, +0x38 meshes, +0x40 submeshes, +0x68 u32 flags, u32 compact
  stream size, +0x78 u64 texture table, +0x88 bone palettes (u16 node numbers), +0x90 node names, +0x98 material
  names (SORT name blocks); +0xa0 u32 counts: nodes, meshes, submeshes, materials; +0xbc u32 texture records.
node "BFMDLNODE" (0xd0): +0x40 u16 parent, child, sibling, ?; +0x50 local matrix, +0x90 inverse bind matrix (4x4,
  row vectors, translation in the last row).
mesh "BFMDLMESH" (0x40): +0x10 u16 -1, node, first submesh, submesh count, palette size, palette BYTE offset into
  the palette array, LOD (0 near, 1, 2 far), node; +0x20 AABB (min x, max x, min y, max y, min z, max z), radius.
submesh "BFMDLSUBMESH" (0x90): +0x10 u32 vertex format, +0x14 flags, +0x18 shader flags, +0x20 AABB (6 floats),
  +0x38 u16 triangles, u16 vertices, +0x3c u8 stride | u8 material | u8 material, +0x40 index offset and +0x44
  vertex offset in _Vtx.bin, +0x48 u16 palette slot (rigid formats: the bone the whole submesh rides
  is the mesh palette's entry at this slot; zk2_00 visor slot 2 = Head, mono-eye slot 3 = Eye), +0x50 attribute pointers (absolute in _Vtx.bin: [0] weights, or the
  position for rigid formats; [1] UV; [2] packed normal tail), +0x70 / +0x74 the same data's offsets in a compact
  stream the game builds itself (12 bytes a vertex for 0x20xx formats, 16 for the rest; 0x80-aligned regions;
  total at header +0x6c), +0x78 bone-index pointer (0x2803 32-byte only), +0x80 u32 triangles, u32 vertices again.
Vertex (all formats): float3 position at 0; then, by the pointers: u8x4 palette slots (+0x78; absent = slots 0-3),
  u8x4 weights (sum 255), half2 UV (0..1, top-left origin), half normal x, half normal y at UV + 4, and a 4-byte
  tail whose top bit of the first byte is the normal's z sign (the other 31 bits: not decoded, likely tangent).
  Positions are in model space in every format (checked 2026-12-10 against the mesh bounds on 400+ rigid
  submeshes: transformed by their node they fall outside); a rigid submesh rides its palette slot's bone (+0x48) whole. Formats
  with 0x0400 / 0x0800 carry weights; 0x12007 (maps, avatar items) is not decoded beyond position, UV, normal.
Texture table (+0x78): 16-byte records (u32 offset in _Tex.bin, u32 size, u64 0), count at +0xbc; size 0 = an
  empty slot.
"""
import struct

import numpy as np

from . import names

NODE, MESH, SUB = 0xD0, 0x40, 0x90


def _align(x, a=0x80):
    return (x + a - 1) & ~(a - 1)


def compact_stride(fmt):
    """compact-stream bytes per vertex (measured on the game's models)"""
    return 12 if fmt & 0xFF00 == 0x2000 else 16


class Node:
    def __init__(self, m, i):
        o = m.p_nodes + NODE * i
        self.index = i
        self.parent, self.child, self.sibling, _ = struct.unpack_from("<4h", m.mdl, o + 0x40)
        self.local = np.array(struct.unpack_from("<16f", m.mdl, o + 0x50), dtype=np.float64).reshape(4, 4)
        self.inv_bind = np.array(struct.unpack_from("<16f", m.mdl, o + 0x90), dtype=np.float64).reshape(4, 4)
        self.name = m.node_names.get(i, f"node{i}")

    @property
    def world(self):
        """bind (world) matrix, row vectors"""
        return np.linalg.inv(self.inv_bind)


class Mesh:
    def __init__(self, m, i):
        o = m.p_meshes + MESH * i
        self.index = i
        _, self.node, self.first_sub, self.sub_count, self.pal_size, self.pal_off, self.lod, _ = \
            struct.unpack_from("<8H", m.mdl, o + 0x10)
        self.aabb = struct.unpack_from("<6f", m.mdl, o + 0x20)
        self.radius = struct.unpack_from("<f", m.mdl, o + 0x38)[0]
        self.palette = list(struct.unpack_from(f"<{self.pal_size}H", m.mdl, m.p_palette + self.pal_off))

    @property
    def submeshes(self):
        return range(self.first_sub, self.first_sub + self.sub_count)


class Submesh:
    def __init__(self, m, i):
        o = m.p_subs + SUB * i
        self.index = i
        self.format, self.flags, self.shader = struct.unpack_from("<3I", m.mdl, o + 0x10)
        self.aabb = struct.unpack_from("<6f", m.mdl, o + 0x20)
        self.tri_count, self.vert_count = struct.unpack_from("<2H", m.mdl, o + 0x38)
        self.stride, self.material, self.material2 = m.mdl[o + 0x3C], m.mdl[o + 0x3D], m.mdl[o + 0x3E]
        self.index_off, self.vert_off = struct.unpack_from("<2I", m.mdl, o + 0x40)
        self.slot = struct.unpack_from("<H", m.mdl, o + 0x48)[0]
        self.attrs = struct.unpack_from("<8I", m.mdl, o + 0x50)
        bi = struct.unpack_from("<I", m.mdl, o + 0x78)[0]
        rel = lambda a: a - self.vert_off if self.vert_off < a < self.vert_off + self.stride else None
        self.weights_at = rel(self.attrs[0])
        self.uv_at = self.attrs[1] - self.vert_off
        self.tail_at = self.attrs[2] - self.vert_off
        self.indices_at = rel(bi)
        self.mesh = next((k for k, me in enumerate(m.meshes) if i in me.submeshes), None)
        pal = m.meshes[self.mesh].palette if self.mesh is not None else []
        self.node = pal[self.slot] if self.slot < len(pal) else -1  # the bone a rigid submesh rides

    @property
    def skinned(self):
        return bool(self.format & 0x0C00) and self.weights_at is not None


def unorm8(v):
    """-1..1 -> the game's byte (v * 127 + 128)"""
    return np.clip(np.round(np.asarray(v) * 127.0 + 128.0), 0, 255).astype(np.uint8)


def bitangents(P, N, UV, T):
    """per-vertex unit bitangent (direction of +v in UV space, rows down), orthogonal to the normal; vertices on
    no triangle or with degenerate UVs get any perpendicular"""
    bt = np.zeros_like(P, dtype=np.float64)
    if len(T):
        p0, p1, p2 = P[T[:, 0]], P[T[:, 1]], P[T[:, 2]]
        u0, u1, u2 = UV[T[:, 0]], UV[T[:, 1]], UV[T[:, 2]]
        e1, e2, d1, d2 = p1 - p0, p2 - p0, u1 - u0, u2 - u0
        r = d1[:, 0] * d2[:, 1] - d2[:, 0] * d1[:, 1]
        r = np.where(np.abs(r) < 1e-12, np.inf, r)
        b = (e2 * d1[:, 0:1] - e1 * d2[:, 0:1]) / r[:, None]
        for k in range(3):
            np.add.at(bt, T[:, k], b)
    bt -= N * (bt * N).sum(1, keepdims=True)
    ln = np.linalg.norm(bt, axis=1)
    bad = ln < 1e-9
    if bad.any():  # any perpendicular
        a = np.where(np.abs(N[bad, 0:1]) < 0.9, [[1.0, 0, 0]], [[0, 1.0, 0]])
        bt[bad] = np.cross(N[bad], a)
        ln[bad] = np.linalg.norm(bt[bad], axis=1)
    return bt / np.maximum(ln, 1e-12)[:, None]


def frame_tail(P, N, UV, T):
    """the vertex's 4-byte tangent-frame tail: [normal z, -bitangent x, -bitangent y, -bitangent z] as unorm8
    (decoded 2026-12-15 on zk2_00: byte 0 = n.z within 0.03; bytes 1-3 = the bitangent negated, 3.5 deg median;
    the normal's x and y are the halves after the UV). Before that only byte 0's top bit (the z sign) was written
    and the rest copied from a template vertex: built suits had wrong normal z and garbage tangents."""
    B = bitangents(np.asarray(P, float), np.asarray(N, float), np.asarray(UV, float), np.asarray(T, np.int64))
    return np.c_[unorm8(N[:, 2]), unorm8(-B)]


class Model:
    def __init__(self, mdl, vtx):
        if mdl[:6] != b"BFMDLH":
            raise ValueError("not a model (BFMDLH)")
        self.mdl, self.vtx = bytearray(mdl), bytearray(vtx)
        q = lambda o: struct.unpack_from("<Q", mdl, o)[0]
        self.p_nodes, self.p_meshes, self.p_subs = q(0x30), q(0x38), q(0x40)
        self.p_textures, self.p_palette = q(0x78), q(0x88)
        n_nodes, n_meshes, n_subs, self.n_materials = struct.unpack_from("<4I", mdl, 0xA0)
        self.n_textures = struct.unpack_from("<I", mdl, 0xBC)[0]
        self.node_names = names.read_block(mdl, q(0x90))
        self.material_names = names.read_block(mdl, q(0x98))
        self.nodes = [Node(self, i) for i in range(n_nodes)]
        self.meshes = [Mesh(self, i) for i in range(n_meshes)]
        self.submeshes = [Submesh(self, i) for i in range(n_subs)]

    @classmethod
    def from_game(cls, archive, path):
        """path without the suffix, e.g. 'unit/ms/zk2_00/zk2_00'"""
        return cls(archive.read(path + "_Mdl.bin"), archive.read(path + "_Vtx.bin"))

    # ---------------------------------------------------------------- geometry
    def geometry(self, s):
        """A submesh's data as numpy arrays: positions (model space, N x 3), normals (N x 3), uvs (N x 2, top-left
        origin), bones (N x 4 node numbers, -1 = none), weights (N x 4, 0..1), triangles (T x 3)."""
        sm = self.submeshes[s] if isinstance(s, int) else s
        n, st = sm.vert_count, sm.stride
        raw = np.frombuffer(bytes(self.vtx[sm.vert_off:sm.vert_off + n * st]), dtype=np.uint8).reshape(n, st)
        pos = raw[:, 0:12].copy().view("<f4").reshape(n, 3).astype(np.float64)
        uv = raw[:, sm.uv_at:sm.uv_at + 4].copy().view("<f2").reshape(n, 2).astype(np.float64)
        nxy = raw[:, sm.uv_at + 4:sm.uv_at + 8].copy().view("<f2").reshape(n, 2).astype(np.float64)
        nz = np.sqrt(np.clip(1.0 - (nxy ** 2).sum(1), 0.0, 1.0))
        nz = np.where(raw[:, sm.tail_at] & 0x80, nz, -nz)
        nrm = np.column_stack([nxy, nz])
        tris = np.frombuffer(bytes(self.vtx[sm.index_off:sm.index_off + 6 * sm.tri_count]), dtype="<u2")
        tris = tris.reshape(-1, 3).astype(np.int64)
        mesh = self.meshes[sm.mesh] if sm.mesh is not None else None
        if sm.skinned:
            w = raw[:, sm.weights_at:sm.weights_at + 4].astype(np.float64) / 255.0
            slots = (raw[:, sm.indices_at:sm.indices_at + 4].astype(np.int64) if sm.indices_at is not None
                     else np.tile(np.arange(4), (n, 1)))
            pal = np.array((mesh.palette if mesh else []) + [-1] * 256, dtype=np.int64)
            bones = np.where(w > 0, pal[slots], -1)
        else:
            w = np.zeros((n, 4))
            w[:, 0] = 1.0
            bones = np.full((n, 4), -1, dtype=np.int64)
            bones[:, 0] = sm.node
            if sm.node < 0:
                w[:, 0] = 0.0
        return {"positions": pos, "normals": nrm, "uvs": uv, "bones": bones, "weights": w, "triangles": tris}

    # ---------------------------------------------------------------- textures
    def texture_table(self):
        return [struct.unpack_from("<2I", self.mdl, self.p_textures + 16 * i) for i in range(self.n_textures)]

    def set_texture_table(self, records):
        if len(records) != self.n_textures:
            raise ValueError(f"the model has {self.n_textures} texture records, got {len(records)}")
        for i, (o, s) in enumerate(records):
            struct.pack_into("<2I", self.mdl, self.p_textures + 16 * i, o, s)

    # ---------------------------------------------------------------- names
    def rename(self, old, new):
        """Same-length rename in the node and material names (e.g. 'zk2_00' -> 'sdg_00')."""
        q = lambda o: struct.unpack_from("<Q", self.mdl, o)[0]
        n = names.rename_in_block(self.mdl, q(0x90), old, new) + names.rename_in_block(self.mdl, q(0x98), old, new)
        self.node_names = names.read_block(self.mdl, q(0x90))
        self.material_names = names.read_block(self.mdl, q(0x98))
        return n

    # ---------------------------------------------------------------- bone lists
    def extend_palette(self, mesh, bones):
        """Add bones (node names) to a mesh's bone list (palette), e.g. finger bones a part didn't have: weights on a
        bone outside the list fold onto a parent (replace_geometry). The slots already there keep their numbers (the
        vertices point at them), so nothing else in the model changes. The longer list goes at the end of the palette
        array; the name blocks right after it move down to make room (the header's two pointers to them follow; the
        blocks only hold offsets relative to themselves). The old list's bytes stay, unused.
        Call before replace_geometry. -> the mesh's new palette (node numbers)"""
        me = self.meshes[mesh]
        by_name = {n.name: n.index for n in self.nodes}
        missing = [b for b in bones if b not in by_name]
        if missing:
            raise ValueError(f"the model has no bones {missing}")
        add = [by_name[b] for b in bones if by_name[b] not in me.palette]
        if not add:
            return me.palette
        new = me.palette + add
        if len(new) > 255:
            raise ValueError("a bone list holds at most 255 bones")
        q = lambda o: struct.unpack_from("<Q", self.mdl, o)[0]  # noqa: E731
        end = self.p_palette + max(m.pal_off + 2 * m.pal_size for m in self.meshes)
        names_at = min(q(0x90), q(0x98))
        if names_at < end:
            raise ValueError("unexpected layout: names before the end of the bone lists")
        if end + 2 * len(new) > names_at:
            delta = (end + 2 * len(new) - names_at + 15) & ~15  # the blocks stay 16-byte aligned
            self.mdl[names_at:names_at] = bytes(delta)
            for o in (0x90, 0x98):
                struct.pack_into("<Q", self.mdl, o, q(o) + delta)
        if end - self.p_palette > 0xFFFF:
            raise ValueError("the bone lists are too long for a 16-bit offset")
        struct.pack_into(f"<{len(new)}H", self.mdl, end, *new)
        struct.pack_into("<2H", self.mdl, self.p_meshes + MESH * mesh + 0x18, len(new), end - self.p_palette)
        self.node_names = names.read_block(self.mdl, q(0x90))
        self.material_names = names.read_block(self.mdl, q(0x98))
        self.meshes[mesh] = Mesh(self, mesh)
        for i in range(me.first_sub, me.first_sub + me.sub_count):
            self.submeshes[i] = Submesh(self, i)
        return self.meshes[mesh].palette

    # ---------------------------------------------------------------- writing geometry
    def replace_geometry(self, s, positions, normals, uvs, triangles, bones=None, weights=None):
        """Give submesh s new geometry (model space, game axes), in the submesh's own vertex format.
        bones: N x 4 node numbers (-1 = none), weights: N x 4 (0..1) for skinned formats; a rigid submesh rides
        its bone whole. Every byte of the common formats is written (position, bones, weights, UV, normal, tangent
        frame: frame_tail, except on vertices left unchanged, which keep their own); bytes of other formats are copied from the closest original vertex. Counts, bounds and offsets are recomputed (relayout). -> [warnings]"""
        sm = self.submeshes[s]
        P = np.asarray(positions, dtype=np.float64).reshape(-1, 3)
        N = np.asarray(normals, dtype=np.float64).reshape(-1, 3)
        UV = np.asarray(uvs, dtype=np.float64).reshape(-1, 2)
        T = np.asarray(triangles, dtype=np.int64).reshape(-1, 3)
        n, warnings = len(P), []
        if n > 0xFFFF:
            raise ValueError(f"submesh {s}: {n} vertices, the game allows 65535 per part: split it")
        if len(T) > 0xFFFF:
            raise ValueError(f"submesh {s}: {len(T)} triangles, the game allows 65535 per part: split it")
        if len(T) and (T.min() < 0 or T.max() >= n):
            raise ValueError(f"submesh {s}: triangles point at missing vertices")
        st = sm.stride
        old = np.frombuffer(bytes(self.vtx[sm.vert_off:sm.vert_off + sm.vert_count * st]), dtype=np.uint8)
        old = old.reshape(sm.vert_count, st)
        geo = self.geometry(sm)
        # template vertex for each new one: the same index when the vertex is unchanged, else the closest
        covered = set(range(12)) | set(range(sm.uv_at, sm.uv_at + 8)) | set(range(sm.tail_at, sm.tail_at + 4))
        if sm.skinned:
            covered |= set(range(sm.weights_at, sm.weights_at + 4))
            if sm.indices_at is not None:
                covered |= set(range(sm.indices_at, sm.indices_at + 4))
        if n == sm.vert_count and np.array_equal(P.astype(np.float32), geo["positions"].astype(np.float32)):
            tpl = np.arange(n)
        elif sm.vert_count and covered >= set(range(st)):  # every byte is written below: no template needed
            tpl = np.zeros(n, dtype=np.int64)
        elif sm.vert_count:
            ref = np.c_[geo["positions"], geo["uvs"] * 4.0]
            q = np.c_[P, UV * 4.0]
            tpl = np.empty(n, dtype=np.int64)
            for a in range(0, n, 2048):
                d = ((q[a:a + 2048, None, :] - ref[None, :, :]) ** 2).sum(-1)
                tpl[a:a + 2048] = d.argmin(1)
        else:
            raise ValueError(f"submesh {s} has no vertices to take a vertex layout from")
        raw = old[tpl].copy() if sm.vert_count else np.zeros((n, st), np.uint8)
        raw[:, 0:12] = P.astype("<f4").view(np.uint8).reshape(n, 12)
        raw[:, sm.uv_at:sm.uv_at + 4] = UV.astype("<f2").view(np.uint8).reshape(n, 4)
        ln = np.linalg.norm(N, axis=1, keepdims=True)
        Nn = np.where(np.abs(ln - 1) > 0.01, N / np.maximum(ln, 1e-12), N)  # the game's own are a hair off unit
        raw[:, sm.uv_at + 4:sm.uv_at + 8] = Nn[:, :2].astype("<f2").view(np.uint8).reshape(n, 4)
        raw[:, sm.tail_at:sm.tail_at + 4] = frame_tail(P, Nn, UV, T)
        if n == sm.vert_count:  # 12-17: a vertex the edit left as it was keeps the game's own tangent frame
            # (the computed one is ~3.5 deg off it; re-saving an untouched part should change nothing)
            keep = ((P.astype(np.float32) == geo["positions"].astype(np.float32)).all(1)
                    & (UV.astype(np.float16) == geo["uvs"].astype(np.float16)).all(1)
                    & (Nn[:, :2].astype(np.float16) == geo["normals"][:, :2].astype(np.float16)).all(1)
                    & ((Nn[:, 2] >= 0) == (geo["normals"][:, 2] >= 0)))
            raw[keep, sm.tail_at:sm.tail_at + 4] = old[keep, sm.tail_at:sm.tail_at + 4]
        if sm.skinned:
            mesh = self.meshes[sm.mesh]
            pal = list(mesh.palette)
            B = np.asarray(bones, dtype=np.int64).reshape(-1, 4)
            W = np.clip(np.asarray(weights, dtype=np.float64).reshape(-1, 4), 0, None)
            fixed_slots = sm.indices_at is None  # formats without bone indices use palette slots 0-3
            usable = pal[:4] if fixed_slots else pal
            moved = set()
            B2 = B.copy()
            for b in np.unique(B[W > 0]):
                if b not in usable:  # the palette is fixed: hand the weight to the nearest ancestor it has
                    a = int(b)
                    while a >= 0 and a not in usable:
                        a = self.nodes[a].parent
                    if a < 0:
                        raise ValueError(f"submesh {s}: bone {self.nodes[int(b)].name} and none of its parents "
                                         f"are in this part's bone list")
                    B2[B == b] = a
                    moved.add((self.nodes[int(b)].name, self.nodes[a].name))
            for b_from, b_to in sorted(moved):
                warnings.append(f"submesh {s}: weights on {b_from} moved to {b_to} (not in this part's bone list)")
            slot_of = {node: k for k, node in reversed(list(enumerate(usable)))}
            S = np.zeros((n, 4), dtype=np.int64)
            Wq = np.zeros((n, 4), dtype=np.int64)
            for i in range(n):  # merge duplicate bones, keep the 4 heaviest, weights summing to 255
                acc = {}
                for k in range(4):
                    if W[i, k] > 0 and B2[i, k] >= 0:
                        acc[int(B2[i, k])] = acc.get(int(B2[i, k]), 0.0) + W[i, k]
                if not acc:
                    acc = {usable[0]: 1.0}
                top = sorted(acc.items(), key=lambda kv: -kv[1])[:4]
                tot = sum(w for _, w in top)
                q = [int(round(255 * w / tot)) for _, w in top]
                q[0] += 255 - sum(q)
                for k, ((node, _), wq) in enumerate(zip(top, q)):
                    S[i, k], Wq[i, k] = slot_of[node], wq
            # a vertex whose bones and weights did not change keeps its bytes (the game's order is not by weight)
            tb, tw = geo["bones"][tpl], np.rint(geo["weights"][tpl] * 255).astype(np.int64)
            node_new = np.where(Wq > 0, np.array(usable + [-1])[np.where(Wq > 0, S, len(usable))], -1)
            def _same(i):  # same bones, weights within 1/255 (the game's sometimes add up to 256)
                a = sorted((int(x), int(w)) for x, w in zip(node_new[i], Wq[i]) if w > 0)
                c = sorted((int(x), int(w)) for x, w in zip(tb[i], tw[i]) if w > 0)
                return len(a) == len(c) and all(x == y and abs(v - u) <= 1 for (x, v), (y, u) in zip(a, c))
            same = np.array([_same(i) for i in range(n)], dtype=bool) if sm.vert_count else np.zeros(n, bool)
            keep = raw.copy()
            if fixed_slots:
                full = np.zeros((n, 4), dtype=np.int64)
                for k in range(4):
                    np.add.at(full, (np.arange(n), S[:, k]), Wq[:, k])
                full[:, 0] += 255 - full.sum(1)
                Wq = full
            else:
                raw[:, sm.indices_at:sm.indices_at + 4] = S.astype(np.uint8)
            raw[:, sm.weights_at:sm.weights_at + 4] = Wq.astype(np.uint8)
            raw[same] = keep[same]
        self._pending = getattr(self, "_pending", {})
        self._pending[s] = (T.astype("<u2").tobytes(), raw.tobytes())
        o = self.p_subs + SUB * s
        struct.pack_into("<2H", self.mdl, o + 0x38, len(T), n)
        struct.pack_into("<2I", self.mdl, o + 0x80, len(T), n)
        lo, hi = (P.min(0), P.max(0)) if n else (np.zeros(3), np.zeros(3))
        struct.pack_into("<6f", self.mdl, o + 0x20, lo[0], hi[0], lo[1], hi[1], lo[2], hi[2])
        self._fix_mesh_bounds()
        self.relayout()
        return warnings

    def _fix_mesh_bounds(self):
        for me in self.meshes:
            boxes = [struct.unpack_from("<6f", self.mdl, self.p_subs + SUB * k + 0x20) for k in me.submeshes]
            boxes = [b for b in boxes if any(b)]
            if not boxes:
                continue
            old = struct.unpack_from("<7f", self.mdl, self.p_meshes + MESH * me.index + 0x20)
            lo = [min(min(b[2 * a] for b in boxes), old[2 * a]) for a in range(3)]
            hi = [max(max(b[2 * a + 1] for b in boxes), old[2 * a + 1]) for a in range(3)]
            r = max(old[6], 0.5 * float(np.linalg.norm(np.array(hi) - np.array(lo))))
            struct.pack_into("<7f", self.mdl, self.p_meshes + MESH * me.index + 0x20,
                             lo[0], hi[0], lo[1], hi[1], lo[2], hi[2], r)

    # ---------------------------------------------------------------- layout
    def relayout(self):
        """Pack every submesh's data as the game's own models are: in submesh order, indices then vertices, each
        region 0x80-aligned, in _Vtx.bin and in the compact stream; offsets, attribute pointers and the header
        sizes follow. Needed after any geometry change (the game shows nothing, or garbage, otherwise)."""
        out, compact = bytearray(), 0
        pending = getattr(self, "_pending", {})
        for sm in self.submeshes:
            o = self.p_subs + SUB * sm.index
            w = list(struct.unpack_from("<28I", self.mdl, o + 0x10))
            ntri, nv, stride = w[10] & 0xFFFF, w[10] >> 16, w[11] & 0xFF
            old_io, old_vo = w[12], w[13]
            ib, vb = pending.get(sm.index, (self.vtx[old_io:old_io + ntri * 6], self.vtx[old_vo:old_vo + nv * stride]))
            io = _align(len(out))
            out += bytes(io - len(out)) + ib
            vo = _align(len(out))
            out += bytes(vo - len(out)) + vb
            for k in list(range(16, 24)) + [26]:
                if old_vo <= w[k] < old_vo + stride:
                    w[k] = vo + (w[k] - old_vo)
            ci = _align(compact)
            cv = _align(ci + ntri * 6)
            compact = cv + compact_stride(w[0] & 0xFFFF) * nv
            w[12], w[13], w[24], w[25] = io, vo, ci, cv
            struct.pack_into("<28I", self.mdl, o + 0x10, *w)
        out += bytes(_align(len(out)) - len(out))
        struct.pack_into("<I", self.mdl, 0x1C, len(out))
        struct.pack_into("<I", self.mdl, 0x6C, _align(compact))
        self.vtx = out
        self._pending = {}
        self.submeshes = [Submesh(self, i) for i in range(len(self.submeshes))]

    def to_bytes(self):
        """-> (_Mdl.bin, _Vtx.bin)"""
        return bytes(self.mdl), bytes(self.vtx)


def dds_entries(tex):
    """[(offset, byte size)] of the DDS files in a _Tex.bin (header + every mip level), in file order."""
    out, o = [], 0
    while True:
        o = tex.find(b"DDS |\x00\x00\x00", o)
        if o < 0:
            return out
        h, w = struct.unpack_from("<2I", tex, o + 12)
        mips = max(1, struct.unpack_from("<I", tex, o + 28)[0])
        fcc, bpp = tex[o + 84:o + 88], struct.unpack_from("<I", tex, o + 88)[0]
        size = 128
        for i in range(mips):
            bw, bh = max(1, ((w >> i) + 3) // 4), max(1, ((h >> i) + 3) // 4)
            if fcc == b"DXT1":
                size += bw * bh * 8
            elif fcc in (b"DXT3", b"DXT5"):
                size += bw * bh * 16
            else:
                size += max(1, w >> i) * max(1, h >> i) * bpp // 8
        out.append((o, size))
        o += size


def read(mdl, vtx):
    return Model(mdl, vtx)
