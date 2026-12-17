"""Detail levels: rebuild a suit's far model (detail 2) from its full-detail parts.

The far model is one skinned part with its own small texture set. After the full-detail parts change (new shapes,
new parts), the stock far model no longer matches: far_model() simplifies the full-detail geometry and paints it
from a small atlas of the full-detail texture sets (psu.textures.far_atlas).

The simplifier collapses edges onto one of their ends (quadric error metric), so every vertex left keeps its own
position, UV, normal and bone weights exactly. It never opens a hole: an edge is only collapsed when the surface
stays manifold and no triangle flips, and open edges (UV seams, part outlines) are held by boundary planes.
"""
import heapq

import numpy as np

from .textures import far_atlas


def _weld(P, UV, tol=1e-5):
    """-> (corner of each vertex: same position and UV = one corner, kept vertex per corner,
    position id of each corner: same position = one, even across UV seams)"""
    pk = np.round(P / tol).astype(np.int64)
    key = np.c_[pk, np.round(UV / 1e-4).astype(np.int64)]
    _, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
    _, pos = np.unique(pk[first], axis=0, return_inverse=True)
    return inv.reshape(-1), first, pos.reshape(-1)


def simplify(P, T, target, pos_of=None, report=None):
    """Simplify triangles T (corner indices; P: corner positions) to about `target` triangles. Corners that share a
    position (pos_of: position id per corner; UV seams) move together, so seams never crack: an edge collapse moves
    one position onto a neighbour, each of its corners onto the neighbour's corner on the same side of the seam.
    -> (kept corner indices, triangles indexing them by the original corner numbers)"""
    P = np.asarray(P, np.float64)
    nc = len(P)
    pos_of = np.arange(nc) if pos_of is None else np.asarray(pos_of)
    npos = int(pos_of.max()) + 1 if nc else 0
    X = np.zeros((npos, 3))
    X[pos_of] = P
    faces = {}
    for i, t in enumerate(np.asarray(T)):
        t = tuple(int(c) for c in t)
        if len({int(pos_of[c]) for c in t}) == 3:
            faces[i] = t
    pf = [set() for _ in range(npos)]  # faces around each position
    for i, t in faces.items():
        for c in t:
            pf[pos_of[c]].add(i)

    def ppos(t):
        return [int(pos_of[c]) for c in t]

    def plane(t):
        a, b, c = (X[q] for q in ppos(t))
        n = np.cross(b - a, c - a)
        ln = np.linalg.norm(n)
        if ln < 1e-12:
            return None, 0.0
        n /= ln
        return np.append(n, -n @ a), ln / 2

    Q = np.zeros((npos, 4, 4))
    for t in faces.values():
        p, area = plane(t)
        if p is not None:
            K = np.outer(p, p) * area
            for q in ppos(t):
                Q[q] += K
    edge_faces = {}
    for i, t in faces.items():
        q = ppos(t)
        for a, b in ((q[0], q[1]), (q[1], q[2]), (q[2], q[0])):
            edge_faces.setdefault((min(a, b), max(a, b)), []).append(i)
    scale = float(np.ptp(X, axis=0).max()) if npos else 1.0
    for (a, b), fs in edge_faces.items():  # open edges: a plane through the edge across its face, heavily weighted
        if len(fs) != 1:
            continue
        p, _ = plane(faces[fs[0]])
        if p is None:
            continue
        e = X[b] - X[a]
        n = np.cross(e, p[:3])
        ln = np.linalg.norm(n)
        if ln < 1e-12:
            continue
        n /= ln
        bp = np.append(n, -n @ X[a])
        K = np.outer(bp, bp) * 1000.0 * (np.linalg.norm(e) ** 2 + 1e-6 * scale ** 2)
        Q[a] += K
        Q[b] += K

    def cost(v, u):
        h = np.append(X[u], 1.0)
        return float(h @ (Q[u] + Q[v]) @ h)

    heap, alive, version = [], np.ones(npos, bool), np.zeros(npos, np.int64)

    def push(a, b):
        for v, u in ((a, b), (b, a)):
            heapq.heappush(heap, (cost(v, u), v, u, version[v], version[u]))

    for (a, b) in edge_faces:
        push(a, b)

    def normal(q):
        a, b, c = X[q[0]], X[q[1]], X[q[2]]
        n = np.cross(b - a, c - a)
        ln = np.linalg.norm(n)
        return n / ln if ln > 1e-12 else None

    n_faces = len(faces)
    while n_faces > target and heap:
        _, v, u, vv, vu = heapq.heappop(heap)
        if not (alive[v] and alive[u]) or version[v] != vv or version[u] != vu:
            continue
        shared = pf[v] & pf[u]
        if not shared:
            continue
        nb = lambda x: {q for f in pf[x] for q in ppos(faces[f])} - {x}
        opposite = {q for f in shared for q in ppos(faces[f])} - {u, v}
        if (nb(v) & nb(u)) != opposite:  # link condition: stays manifold
            continue
        # each corner of v goes to u's corner in a shared face on the same side of any seam
        to = {}
        for f in shared:
            t = faces[f]
            cv = next(c for c in t if pos_of[c] == v)
            cu = next(c for c in t if pos_of[c] == u)
            if to.setdefault(cv, cu) != cu:
                to = None
                break
        if to is None or any(c not in to for f in pf[v] for c in faces[f] if pos_of[c] == v):
            continue  # v's corner on one side of a seam has no edge to u on that side: would tear the seam
        moved, ok = [], True
        for f in pf[v] - shared:
            t = faces[f]
            t2 = tuple(to[c] if pos_of[c] == v else c for c in t)
            n0, n1 = normal(ppos(t)), normal(ppos(t2))
            if n1 is None or (n0 is not None and n0 @ n1 < 0.3):
                ok = False
                break
            moved.append((f, t2))
        if not ok:
            continue
        for f in shared:
            for q in ppos(faces[f]):
                pf[q].discard(f)
            del faces[f]
            n_faces -= 1
        for f, t2 in moved:
            faces[f] = t2
            pf[u].add(f)
        pf[v] = set()
        alive[v] = False
        Q[u] += Q[v]
        version[u] += 1
        for w in nb(u):
            push(u, w)
    tris = np.array(list(faces.values()), np.int64).reshape(-1, 3)
    if report:
        report(f"simplified {len(T)} -> {len(tris)} triangles")
    return np.unique(tris), tris


def far_model(model, tx, target=None, cell=64, report=print):
    """Rebuild model's far part (detail 2) from its full-detail parts, and its texture set from theirs (tx: a
    psu.textures.Textures of the same model, changed in place). -> [warnings]"""
    warnings = []
    far = [sm for sm in model.submeshes if sm.mesh is not None and model.meshes[sm.mesh].lod == 2 and sm.vert_count]
    if len(far) != 1:
        return [f"the far model has {len(far)} parts (one expected): left as the game has it"]
    far = far[0]
    far_set = tx.set_of_material(far.material)
    if far_set is None or not far.skinned:
        return ["the far model has no texture set of its own, or no bone weights: left as the game has it"]
    near_sets = [s for s in sorted(tx.sets()) if s != far_set]
    atlas, uv_map = far_atlas(tx, near_sets, cell)
    parts = []
    for sm in model.submeshes:
        if sm.mesh is None or model.meshes[sm.mesh].lod != 0 or not sm.tri_count:
            continue
        name = model.material_names.get(sm.material, "")
        if name.startswith("mark_"):  # decals: drawn from the player's choices, too small to matter far away
            continue
        g = model.geometry(sm)
        parts.append((g, uv_map(tx.set_of_material(sm.material), g["uvs"])))
    if not parts:
        return ["no full-detail parts to build a far model from"]
    P = np.concatenate([g["positions"] for g, _ in parts])
    N = np.concatenate([g["normals"] for g, _ in parts])
    UV = np.concatenate([uv for _, uv in parts])
    B = np.concatenate([g["bones"] for g, _ in parts])
    W = np.concatenate([g["weights"] for g, _ in parts])
    T, base = [], 0
    for g, _ in parts:
        T.append(g["triangles"] + base)
        base += len(g["positions"])
    T = np.concatenate(T)
    inv, first, pos_of = _weld(P, UV)
    T = inv[T]
    P, N, UV, B, W = P[first], N[first], UV[first], B[first], W[first]
    if target is None:
        target = max(5 * far.tri_count, 1200)
    keep, tris = simplify(P, T, target, pos_of)
    remap = -np.ones(len(P), np.int64)
    remap[keep] = np.arange(len(keep))
    tris = remap[tris]
    report(f"far model: {len(T)} full-detail triangles -> {len(tris)} (the game's own far model had "
           f"{far.tri_count})")
    if len(tris) > 3 * target:
        warnings.append(f"far model: only got down to {len(tris)} triangles (open edges and seams are kept)")
    warnings += model.replace_geometry(far.index, P[keep], N[keep], UV[keep], tris, B[keep], W[keep])
    for role in ("col", "gloss", "chg_n2", "bump"):
        if tx.dds(far_set, role) is not None:
            tx.put(far_set, role, atlas[role])
    return [w for w in warnings if "moved to" not in w] + (
        [f"far model: {sum('moved to' in w for w in warnings)} bones it has no slot for ride their parents"]
        if any("moved to" in w for w in warnings) else [])


# ---------------------------------------------------------------- middle distance
def _stem(model, me):
    """mesh node name without its detail digits: obj_up00 / obj_up01 -> obj_up, obj_00_up / obj_01_up -> obj__up"""
    import re
    return re.sub(r"\d+", "", model.nodes[me.node].name)


def copy_to_middle_distance(model, changed_subs):
    """Give the detail-1 parts the full-detail geometry of the parts that changed: per matched mesh and material,
    the biggest detail-1 part of that material gets all the detail-0 geometry of that material, the others are
    emptied. -> warnings"""
    warnings, moved = [], 0
    lod0 = {_stem(model, me): me for me in model.meshes if me.lod == 0}
    for me1 in [me for me in model.meshes if me.lod == 1]:
        me0 = lod0.get(_stem(model, me1))
        if me0 is None:
            continue
        for mat in sorted({model.submeshes[k].material for k in me0.submeshes if k in changed_subs}):
            src = [k for k in me0.submeshes if model.submeshes[k].material == mat and model.submeshes[k].vert_count]
            dst = sorted((k for k in me1.submeshes if model.submeshes[k].material == mat),
                         key=lambda k: -model.submeshes[k].vert_count)
            name = model.material_names.get(mat, mat)
            if not dst:
                warnings.append(f"middle distance: no {name} part in {model.nodes[me1.node].name}; it keeps the "
                                "game's shape")
                continue
            if not model.submeshes[dst[0]].skinned and any(model.submeshes[k].skinned for k in src):
                warnings.append(f"middle distance: {name} in {model.nodes[me1.node].name} is a rigid part; it keeps "
                                "the game's shape")
                continue
            geos = [model.geometry(k) for k in src]
            base, tris = 0, []
            for gm in geos:
                tris.append(gm["triangles"] + base)
                base += len(gm["positions"])
            cat = lambda key: np.concatenate([gm[key] for gm in geos]) if geos else np.zeros((0, 3))
            w = model.replace_geometry(dst[0], cat("positions"), cat("normals"), cat("uvs"),
                                       np.concatenate(tris) if tris else np.zeros((0, 3), int), cat("bones"),
                                       cat("weights"))
            moved += len(w)
            for k in dst[1:]:
                model.replace_geometry(k, np.zeros((0, 3)), np.zeros((0, 3)), np.zeros((0, 2)), np.zeros((0, 3), int),
                                       np.zeros((0, 4), int), np.zeros((0, 4)))
    if moved:
        warnings.append(f"middle distance: {moved} bones the distance model does not have were folded into parents "
                        "(fine at that range)")
    return warnings
