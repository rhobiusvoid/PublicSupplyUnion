"""A suit's texture sets: read and replace col / gloss / chg_n2 (the paint pack) and the bump map (_Tex.bin).

Material records (_Mdl.bin header +0x70 u64, +0xb8 u32 count, 0x210 bytes each): +0x10 i16 slot 0 texture
record (colour for emissive parts and decals), +0x30 i16 slot 1 texture record (the packed bump map of a texture
set; the visor's tint map). -1 = none. Texture records are the model's texture table (psu.model).

Paint pack color_change/bfcc/<kind>/<model>_bfcc.fpk: <model>_model.bfccbin binds materials to texture sets
(u32 n, n x (u8 material, u8 set), then the n set numbers again), then per set NN <model>_NN_chg_n2.DDS /
_col.DDS / _gloss.DDS (psu.dds for the formats). Its member order and 0x100 alignment are kept.

Sets are named "00", "01", ...: the full-detail and middle-distance parts use the low ones, the far model (detail
2) its own small one.
"""
import struct

import numpy as np

from . import dds as D
from .containers import fpk
from .model import Model

MAT_TABLE, MAT_COUNT, MAT_SIZE = 0x70, 0xB8, 0x210
ROLES = ("col", "gloss", "chg_n2", "bump")
PACK_ROLES = ("col", "gloss", "chg_n2")


class Textures:
    def __init__(self, archive, code, model=None, kind="unit"):
        self.code, self.kind = code, kind
        base = f"{kind}/ms/{code}/{code}"
        self.model = model if model is not None else Model(archive.read_stock(base + "_Mdl.bin"),
                                                           archive.read_stock(base + "_Vtx.bin"))
        self.tex_path, self.pack_path = base + "_Tex.bin", f"color_change/bfcc/{kind}/{code}_bfcc.fpk"
        self.tex = bytearray(archive.read_stock(self.tex_path)) if self.tex_path in archive else bytearray()
        self.pack = fpk.read(archive.read_stock(self.pack_path)) if self.pack_path in archive else None
        self.binding = {}  # material -> set number
        if self.pack is not None:
            b = self.pack.get(f"{code}_model.bfccbin")
            if b is not None:
                n = struct.unpack_from("<I", b, 0)[0]
                self.binding = {b[4 + 2 * i]: b[5 + 2 * i] for i in range(n)}
        self.tex_changed = self.pack_changed = False

    # ---------------------------------------------------------------- reading
    def materials(self):
        """[(index, name, slot0 record, slot1 record)]"""
        m = self.model
        at, n = struct.unpack_from("<Q", m.mdl, MAT_TABLE)[0], struct.unpack_from("<I", m.mdl, MAT_COUNT)[0]
        return [(i, m.material_names.get(i, ""), struct.unpack_from("<h", m.mdl, at + MAT_SIZE * i + 0x10)[0],
                 struct.unpack_from("<h", m.mdl, at + MAT_SIZE * i + 0x30)[0]) for i in range(n)]

    def sets(self):
        """{"00": material index, ...}"""
        return {f"{s:02d}": mat for mat, s in sorted(self.binding.items(), key=lambda kv: kv[1])}

    def set_of_material(self, mat):
        s = self.binding.get(mat)
        return None if s is None else f"{s:02d}"

    def lod_sets(self):
        """{detail level: [sets its parts use]}"""
        out = {}
        for sm in self.model.submeshes:
            if sm.mesh is None or not sm.tri_count:
                continue
            s = self.set_of_material(sm.material)
            if s is not None:
                lod = self.model.meshes[sm.mesh].lod
                if s not in out.setdefault(lod, []):
                    out[lod].append(s)
        return {k: sorted(v) for k, v in out.items()}

    def _member(self, s, role):
        return f"{self.code}_{s}_{role}.DDS"

    def _bump_record(self, s):
        mat = self.sets()[s]
        rec = next(r1 for i, _, _, r1 in self.materials() if i == mat)
        return rec if rec >= 0 else None

    def dds(self, s, role):
        """the DDS bytes of a set's image (None if it has none)"""
        if role in PACK_ROLES:
            return self.pack.get(self._member(s, role)) if self.pack is not None else None
        rec = self._bump_record(s)
        if rec is None:
            return None
        o, size = self.model.texture_table()[rec]
        return bytes(self.tex[o:o + size]) if size else None

    def get(self, s, role):
        b = self.dds(s, role)
        return None if b is None else D.decode(b)

    # ---------------------------------------------------------------- writing
    def put(self, s, role, rgba):
        """Replace a set's image (any size, multiples of 4 work best); the format and mip layout stay the game's."""
        rgba = np.asarray(rgba, np.uint8)
        old = self.dds(s, role)
        if old is None:
            raise ValueError(f"{self.code} texture set {s} has no {role} image to replace")
        new = D.like(old, rgba)
        if role in PACK_ROLES:
            self.pack[self._member(s, role)] = new
            self.pack_changed = True
            return
        rec = self._bump_record(s)
        users = [i for i, _, r0, r1 in self.materials() if rec in (r0, r1)]
        if len(users) > 1:
            raise ValueError(f"{self.code}: texture record {rec} is shared by materials {users}; not replaced")
        at = (len(self.tex) + 0xFF) & ~0xFF  # appended (stock data stays where it is), 0x100-aligned like the game's
        self.tex += bytes(at - len(self.tex)) + new
        recs = self.model.texture_table()
        recs[rec] = (at, len(new))
        self.model.set_texture_table(recs)
        self.tex_changed = True

    def files(self):
        """{game path: bytes} of what changed (the _Mdl.bin comes from the model, written by the caller)"""
        out = {}
        if self.pack_changed:
            out[self.pack_path] = self.pack.to_bytes()
        if self.tex_changed:
            out[self.tex_path] = bytes(self.tex)
        return out


# ---------------------------------------------------------------- far-model atlas
def far_atlas(tx, near_sets, cell=64):
    """One small texture set holding every near set side by side (each downscaled to cell x cell) and a plain
    cell for parts without a set (emissive parts, the visor): -> ({role: rgba}, uv_map(set or None, uvs) -> uvs)"""
    n = len(near_sets) + 1
    cols = int(np.ceil(np.sqrt(n)))
    rows = int(np.ceil(n / cols))
    W, H = cols * cell, rows * cell
    out = {}
    for role in ROLES:
        img = np.zeros((H, W, 4), np.uint8)
        cells = []
        for k, s in enumerate(near_sets):
            src = tx.get(s, role)
            if src is None:
                continue
            y, x = divmod(k, cols)
            small = D.resize(src, cell, cell, categorical=role == "chg_n2")
            img[y * cell:(y + 1) * cell, x * cell:(x + 1) * cell] = small
            cells.append(small.reshape(-1, 4))
        y, x = divmod(len(near_sets), cols)
        if role == "chg_n2":
            plain = (128, 128, 128, 0)  # alpha 0: no paint region, the colour map shows as it is
        elif role == "bump":
            mean = np.concatenate(cells).mean(0) if cells else np.array([128, 200, 255, 128])
            plain = (128, int(mean[1]), 255, 128)  # flat normal, the sets' average surface detail
        elif role == "gloss":
            plain = tuple(int(v) for v in (np.concatenate(cells).mean(0) if cells else (64, 64, 64, 255)))
        else:
            plain = (90, 90, 96, 255)
        img[y * cell:(y + 1) * cell, x * cell:(x + 1) * cell] = plain
        out[role] = img

    def uv_map(s, uv):
        k = near_sets.index(s) if s in near_sets else len(near_sets)
        y, x = divmod(k, cols)
        u = np.clip(np.mod(uv[:, 0], 1.0) if s in near_sets else np.full(len(uv), 0.5), 0, 1)
        v = np.clip(np.mod(uv[:, 1], 1.0) if s in near_sets else np.full(len(uv), 0.5), 0, 1)
        pad = 1.0  # one texel in from the cell's edge: no bleeding from the neighbour cell
        return np.column_stack([(x * cell + pad + u * (cell - 2 * pad)) / W,
                                (y * cell + pad + v * (cell - 2 * pad)) / H])
    return out, uv_map


# ---------------------------------------------------------------- paint regions in use
class MemoryFiles:
    """{game path: bytes} that Textures / Model can read like the game's archive (a package's files, a folder)."""

    def __init__(self, files):
        self.files = files

    def __contains__(self, path):
        return path in self.files

    def read_stock(self, path):
        return self.files[path]


def region_use(tx, lod=0, per_tri=6):
    """{set: {paint region: weight}} - how much of each paint region (chg_n2 alpha >> 4) the parts of one detail level
    cover, sampled at points inside every triangle (weighted by its UV area). A region a suit's parts never cover
    does nothing when a player paints it."""
    m = tx.model
    rng = np.random.default_rng(0)
    bary = rng.dirichlet((1.0, 1.0, 1.0), per_tri)  # the same sample points in every triangle
    imgs, out = {}, {}
    for sm in m.submeshes:
        if sm.mesh is None or not sm.tri_count or m.meshes[sm.mesh].lod != lod:
            continue
        s = tx.set_of_material(sm.material)
        if s is None:
            continue
        if s not in imgs:
            imgs[s] = tx.get(s, "chg_n2")
        chg = imgs[s]
        if chg is None:
            continue
        h, w = chg.shape[:2]
        g = m.geometry(sm)
        tri = np.mod(g["uvs"], 1.0)[g["triangles"]]  # T x 3 x 2
        e1, e2 = tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]
        area = np.abs(e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]) * 0.5 * w * h
        pts = np.einsum("kj,tjc->tkc", bary, tri)  # T x per_tri x 2
        x = np.clip((pts[..., 0] * w).astype(int), 0, w - 1)
        y = np.clip((pts[..., 1] * h).astype(int), 0, h - 1)
        reg = chg[y, x, 3] >> 4
        wt = np.repeat(area[:, None] / per_tri, per_tri, 1)
        d = out.setdefault(s, {})
        for r in np.unique(reg):
            d[int(r)] = d.get(int(r), 0.0) + float(wt[reg == r].sum())
    return out


def lost_regions(donor_use, new_use, min_share=0.002):
    """Paint regions the donor's parts cover and the new parts don't (painting them would do nothing), and regions
    only the new parts use. -> (lost, gained) sorted lists of region numbers, over all sets."""
    def total(use):
        t = {}
        for d in use.values():
            for r, v in d.items():
                t[r] = t.get(r, 0.0) + v
        s = sum(t.values()) or 1.0
        return {r: v / s for r, v in t.items() if v / s >= min_share}
    a, b = total(donor_use), total(new_use)
    return sorted(set(a) - set(b)), sorted(set(b) - set(a))
