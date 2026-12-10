"""Blender -> game files: the meshes of an imported suit, edited or added to, written back into its model.

Each imported mesh object remembers its submesh (psu_submesh). On export:
  - an object whose geometry is unchanged keeps the game's bytes exactly;
  - an edited object replaces its submesh (vertices split per UV / normal seam, triangulated, up to 4 bone weights
    from its vertex groups, named after the suit's bones);
  - a new mesh object parented to the suit joins the full-detail part that uses its material (one of this suit's
    own texture sets); other materials are not supported yet and are reported;
  - a deleted object empties its part.
Middle-distance parts (detail 1) get the edited full-detail geometry of their material (meshes matched by name,
obj_up00 -> obj_up01); the far model (detail 2) uses its own small texture set and stays as the game has it.
"""
import hashlib

import bpy
import numpy as np

from . import lib
from .importer import A3


def mesh_hash(ob):
    me = ob.data
    h = hashlib.blake2b(digest_size=16)
    co = np.empty(len(me.vertices) * 3, dtype=np.float32)
    me.vertices.foreach_get("co", co)
    h.update(co.tobytes())
    lv = np.empty(len(me.loops), dtype=np.int32)
    me.loops.foreach_get("vertex_index", lv)
    h.update(lv.tobytes())
    if me.uv_layers:
        uv = np.empty(len(me.loops) * 2, dtype=np.float32)
        me.uv_layers[0].data.foreach_get("uv", uv)
        h.update(uv.tobytes())
    h.update(np.asarray(ob.matrix_local, dtype=np.float32).tobytes())
    for vg in ob.vertex_groups:
        h.update(vg.name.encode())
    w = [round(g.weight, 4) for v in me.vertices for g in v.groups]
    h.update(np.asarray(w, dtype=np.float32).tobytes())
    return h.hexdigest()


def object_geometry(ob, rig, node_of):
    """-> positions, normals, uvs, triangles, bones (N x 4 node numbers), weights (N x 4), in game space"""
    me = ob.data
    me.calc_loop_triangles()
    M = np.array(rig.matrix_world.inverted() @ ob.matrix_world)
    R = M[:3, :3]
    nv = len(me.vertices)
    co = np.empty(nv * 3)
    me.vertices.foreach_get("co", co)
    co = co.reshape(nv, 3) @ R.T + M[:3, 3]
    nl = len(me.loops)
    lv = np.empty(nl, dtype=np.int64)
    me.loops.foreach_get("vertex_index", lv)
    cn = np.array([tuple(c.vector) for c in me.corner_normals]) if nl else np.zeros((0, 3))
    cn = cn @ np.linalg.inv(R).T
    cn /= np.maximum(np.linalg.norm(cn, axis=1, keepdims=True), 1e-12)
    uv = np.zeros((nl, 2))
    if me.uv_layers:
        u = np.empty(nl * 2)
        me.uv_layers[0].data.foreach_get("uv", u)
        uv = u.reshape(nl, 2)
    tri_loops = np.empty(len(me.loop_triangles) * 3, dtype=np.int64)
    me.loop_triangles.foreach_get("loops", tri_loops)
    # one game vertex per (vertex, uv, normal) corner combination
    key = np.c_[lv, np.round(uv * 4096), np.round(cn * 1024)]
    uniq, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
    order = np.argsort(first)  # keep the vertices in the order their corners appear
    rank = np.empty_like(order)
    rank[order] = np.arange(len(order))
    corner_vertex = rank[inv.ravel()]
    src = first[order]  # a corner for each game vertex
    P = co[lv[src]] @ A3  # Blender -> game: A3 is orthogonal, so its inverse is its transpose
    N = cn[src] @ A3
    UV = uv[src].copy()
    UV[:, 1] = 1.0 - UV[:, 1]
    T = corner_vertex[tri_loops].reshape(-1, 3)
    # skin weights from vertex groups named after the suit's bones
    gname = {g.index: g.name for g in ob.vertex_groups}
    B = np.full((len(src), 4), -1, dtype=np.int64)
    W = np.zeros((len(src), 4))
    unknown = set()
    for i, v in enumerate(lv[src]):
        ws = []
        for g in me.vertices[int(v)].groups:
            name = gname.get(g.group)
            if g.weight <= 0 or name is None:
                continue
            if name not in node_of:
                unknown.add(name)
                continue
            ws.append((g.weight, node_of[name]))
        ws.sort(reverse=True)
        for k, (w, b) in enumerate(ws[:4]):
            B[i, k], W[i, k] = b, w
    return P, N, UV, T, B, W, unknown


def _stem(model, me):
    """mesh node name without its detail digits: obj_up00 / obj_up01 -> obj_up"""
    return model.nodes[me.node].name.rstrip("0123456789")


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


def export_suit(rig, folder, new_model=None, unit_code=None, report=print, middle_distance=True, motions=True,
                new_bank=None, far_distance=True, textures=True):
    """Write the suit's model into folder (laid out like the game's). far_distance: rebuild the far model from the
    full-detail parts when they or the textures changed. textures: painted / replaced textures. -> (written paths,
    warnings)"""
    archive = lib("containers.cpk").game()
    source = rig["psu_model"]
    mp = lib("suits").model_path(source)
    model = lib("model").Model(archive.read_stock(mp + "_Mdl.bin"), archive.read_stock(mp + "_Vtx.bin"))
    names = list(rig["psu_bone_names"])
    node_of = {n: i for i, n in enumerate(names)}
    warnings = []
    by_sub, extra = {}, []
    for ob in rig.children_recursive:
        if ob.type != "MESH" or "psu_weapon" in ob:
            continue
        if "psu_submesh" in ob and ob.get("psu_model", source) == source:
            by_sub.setdefault(int(ob["psu_submesh"]), []).append(ob)
        else:
            extra.append(ob)
    lod0 = [sm for sm in model.submeshes if sm.mesh is not None and model.meshes[sm.mesh].lod == 0
            and sm.vert_count and sm.tri_count]
    mat_of = {sm.index: f"{source}:{model.material_names.get(sm.material, '')}" for sm in lod0}
    for ob in extra:  # new parts join the biggest full-detail part with their material
        mats = {s.material.name for s in ob.material_slots if s.material}
        target = [sm for sm in sorted(lod0, key=lambda x: -x.vert_count) if mat_of[sm.index] in mats]
        if not target:
            warnings.append(f"{ob.name}: its material is not one of {source}'s texture sets, so it was left out "
                            "(parts with another suit's textures are not supported yet)")
            continue
        by_sub.setdefault(target[0].index, []).append(ob)
    changed, changed_subs = 0, set()
    for sm in lod0:
        obs = by_sub.get(sm.index, [])
        if obs and all("psu_hash" in ob and ob["psu_hash"] == mesh_hash(ob) for ob in obs) and len(obs) == 1:
            continue  # untouched: the game's own bytes
        if not obs:
            warnings.append(f"part {sm.index} ({model.material_names.get(sm.material)}) was deleted: it will be empty")
            model.replace_geometry(sm.index, np.zeros((0, 3)), np.zeros((0, 3)), np.zeros((0, 2)),
                                   np.zeros((0, 3), int), np.zeros((0, 4), int), np.zeros((0, 4)))
            changed += 1
            changed_subs.add(sm.index)
            continue
        parts, base = [], 0
        for ob in obs:
            P, N, UV, T, B, W, unknown = object_geometry(ob, rig, node_of)
            if unknown:
                warnings.append(f"{ob.name}: vertex groups that are not bones of {source} were ignored: "
                                f"{', '.join(sorted(unknown)[:6])}")
            unweighted = int((W.sum(1) == 0).sum())
            if unweighted and sm.skinned:
                warnings.append(f"{ob.name}: {unweighted} vertices have no bone weights; they follow "
                                f"{names[model.meshes[sm.mesh].palette[0]]}")
            parts.append((P, N, UV, T + base, B, W))
            base += len(P)
        P, N, UV, T, B, W = (np.concatenate([p[k] for p in parts]) for k in range(6))
        warnings += model.replace_geometry(sm.index, P, N, UV, T, B, W)
        changed += 1
        changed_subs.add(sm.index)
    if middle_distance and changed_subs:
        warnings += copy_to_middle_distance(model, changed_subs)
    tx = lib("textures").Textures(archive, source, model=model)
    n_tex = 0
    if textures:
        from .textures import apply_edits
        n_tex, tw = apply_edits(rig, tx, report)
        warnings += tw
    if far_distance and (changed_subs or n_tex):
        try:
            warnings += lib("lod").far_model(model, tx, report=report)
        except ValueError as e:
            warnings.append(f"far model not rebuilt: {e}")
    build = lib("build")
    new = new_model or source
    if new != source and (new in lib("suits").server_names()[0] or new in lib("suits").models(archive)):
        warnings.append(f"model name {new} is already used by the game or by one of the server's units: exporting "
                        "over it replaces that suit's look. Pick another name for a new suit")
    edited = tx.files()
    files = build.model_files(archive, source, model, new, changed=edited) if (changed or new != source or edited)         else {}
    bank_out = rig.get("psu_bank") or None
    if motions:
        if new != source and bank_out:
            bank_out = new_bank or free_bank_name(archive)  # a new unit gets its own bank: stock banks are shared
        elif new_bank:
            bank_out = new_bank
        mfiles, mwarn, nclips = export_motions(rig, bank_out, report)
        warnings += mwarn
        if nclips and new == source and bank_out == rig.get("psu_bank"):
            warnings.append(f"motions were written into stock bank {bank_out}: every suit that uses it gets them")
        if not nclips:
            bank_out = rig.get("psu_bank") or None
        files.update(mfiles)
    written = build.write_files(folder, files)
    if new != source:
        entry = build.unit_json(unit_code or new, rig.get("psu_unit") or source, new, bank_out)
        written.append(build.write_unit_json(folder, entry))
    report(f"{source}: {changed} parts rewritten, {n_tex} textures, {len(written)} files written to {folder}")
    return written, warnings


# ---------------------------------------------------------------- motions
def action_hash(act):
    h = hashlib.blake2b(digest_size=16)
    for layer in act.layers:
        for strip in layer.strips:
            for cb in strip.channelbags:
                for fc in cb.fcurves:
                    h.update(f"{fc.data_path}[{fc.array_index}]".encode())
                    co = np.empty(len(fc.keyframe_points) * 2, dtype=np.float32)
                    fc.keyframe_points.foreach_get("co", co)
                    h.update(co.tobytes())
    h.update(np.asarray(act.frame_range, dtype=np.float32).tobytes())
    return h.hexdigest()


def _animated_bones(act):
    out = set()
    for layer in act.layers:
        for strip in layer.strips:
            for cb in strip.channelbags:
                for fc in cb.fcurves:
                    if fc.data_path.startswith('pose.bones["'):
                        out.add(fc.data_path.split('"')[1])
    return out


def suit_actions(rig):
    return [a for a in bpy.data.actions if "psu_clip" in a and a.slots and a.slots[0].name_display == rig.name]


def free_bank_name(archive):
    """the first ms_9xx neither the game nor the server's units use"""
    have = set(lib("suits").banks(archive)) | lib("suits").server_names()[1]
    for k in range(900, 1000):
        if f"ms_{k}" not in have:
            return f"ms_{k}"
    raise ValueError("no free bank name between ms_900 and ms_999")


def export_motions(rig, out_bank=None, report=print):
    """Edited motions (actions changed since import) back into clips: per clip file, only the bones whose motion
    changed are re-keyed; everything else keeps the game's keys. -> ({game path: bytes}, warnings, clips changed)"""
    P = lib("posing")
    archive = lib("containers.cpk").game()
    stock = rig.get("psu_bank")
    acts = [a for a in suit_actions(rig) if a.get("psu_hash") != action_hash(a)]
    # retargeted motions not edited since: their converted clips go in exactly as the converter made them
    retargeted = [a for a in suit_actions(rig) if a.get("psu_retarget") and a.get("psu_hash") == action_hash(a)]
    if not acts and not retargeted:
        return {}, [], 0
    if not stock:
        return {}, ["motions were edited, but this suit was imported without a motion bank"], 0
    Bank, bank_path = lib("motion.bank").Bank, lib("motion.bank").bank_path
    bank = Bank.parse(stock, archive.read_stock(bank_path(stock)))
    mp = lib("suits").model_path(rig["psu_model"])
    model = lib("model").Model(archive.read_stock(mp + "_Mdl.bin"), archive.read_stock(mp + "_Vtx.bin"))
    L = P.bind_locals(model)
    names = list(rig["psu_bone_names"])
    node_of = {n: i for i, n in enumerate(names)}
    scene = bpy.context.scene
    ad = rig.animation_data or rig.animation_data_create()
    prev = (ad.action, ad.action_slot, scene.frame_current, scene.frame_start, scene.frame_end)
    warnings, changed = [], 0
    import base64
    import json as _json
    for act in retargeted:
        for fname, (clip64, mask64) in _json.loads(act["psu_retarget"]).items():
            mask = base64.b64decode(mask64) or None
            bank.set_clip(fname, base64.b64decode(clip64), mask=mask)
            changed += 1
    from .importer import play
    try:
        for act in acts:
            files = [f for f in act.get("psu_files", "").split(",") if f in bank.pack] or \
                [f for f in bank.clip_names(act.name + "_") if lib("posing").clip_base(f) == act.name]
            if not files:
                warnings.append(f"motion {act.name}: no clip of that name in bank {stock} (new motions must take the "
                                "name of the clip they replace)")
                continue
            n = int(round(act.frame_range[1]))
            play(rig, act)
            nodes = [node_of[b] for b in _animated_bones(act) if b in node_of]
            mats = {k: np.zeros((n + 1, 4, 4)) for k in nodes}
            for f in range(n + 1):
                scene.frame_set(f)
                for k in nodes:
                    mats[k][f] = np.array(rig.pose.bones[names[k]].matrix_basis)
            frames = list(range(n + 1))
            moved = set()
            for fname in files:
                c = bank.clip(fname)
                dirty = False
                for k in nodes:
                    bb = bank.skeleton.find(model.nodes[k].name)
                    t = c.track_of(bb) if bb is not None else None
                    if t is None:
                        continue
                    near = [c.sample(t, s, [0])[0] for s in (0, 1, 2)]
                    rot, tr = P.locals_to_curves(L[k] @ mats[k], near)
                    orig_r = np.array([c.sample(t, s, frames) for s in (0, 1, 2)]).T
                    orig_t = np.array([c.sample(t, s, frames) for s in (3, 4, 5)]).T
                    if np.abs(rot - orig_r).max() > 0.05:
                        c.set_dense(bb, 0, rot.tolist())
                        dirty = True
                        moved.add(model.nodes[k].name)
                    if np.abs(tr - orig_t).max() > 1e-4:
                        c.set_dense(bb, 3, tr.tolist())
                        dirty = True
                        moved.add(model.nodes[k].name)
                if abs(c.length - n) > 0.5:
                    c.length = n
                    dirty = True
                if dirty:
                    bank.set_clip(fname, c)
                    changed += 1
            legs = moved & {"LeftLeg", "RightLeg", "LeftUpLeg", "RightUpLeg", "LeftFoot", "RightFoot"}
            if legs:
                warnings.append(f"motion {act.name}: suits with leg IK move their legs from LeftLegVector / "
                                "RightLegVector in game; leg bone keys may be overridden")
    finally:
        ad.action, ad.action_slot = prev[0], prev[1]
        scene.frame_start, scene.frame_end = prev[3], prev[4]
        scene.frame_set(prev[2])
    if not changed:
        return {}, warnings, 0
    out_bank = out_bank or stock
    if out_bank != stock:
        bank.rename(out_bank)
    report(f"motions: {changed} clip files changed, bank {out_bank}")
    return {bank_path(out_bank): bank.to_bytes()}, warnings, changed
