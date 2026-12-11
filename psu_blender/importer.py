"""Build a stock suit in Blender: armature (one bone per model node), skinned meshes, materials, motions as Actions.

Axes: game (x, y up, z forward) -> Blender (x, -z, y): the suit stands on Blender's ground facing -Y (Blender's
front view), its left on +X, at the game's scale (zk2_00 is about 18 units tall).
Bones: each bone's rest matrix is AXIS @ the node's bind matrix, so bones point up (+Z) like the game's frames and
a pose is exactly the game's local transform: pose basis = bind local^-1 @ clip local (posing.ClipPoser).
"""
import os

import bpy
import numpy as np
from bpy_extras import anim_utils
from mathutils import Matrix

from . import lib

AXIS = np.array([[1, 0, 0, 0], [0, 0, -1, 0], [0, 1, 0, 0], [0, 0, 0, 1]], dtype=np.float64)
A3 = AXIS[:3, :3]
BONE_LENGTH = 0.4


def _cache(*parts):
    d = os.path.join(lib("config").cache_dir(), *parts)
    os.makedirs(d, exist_ok=True)
    return d


def clean_triangles(tris):
    """Drop triangles Blender cannot hold: repeated corners (the game hides parts with all-zero triangles) and
    exact duplicates."""
    t = np.asarray(tris, dtype=np.int64).reshape(-1, 3)
    ok = (t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 0] != t[:, 2])
    t = t[ok]
    if len(t):
        key = np.sort(t, axis=1)
        _, first = np.unique(key, axis=0, return_index=True)
        t = t[np.sort(first)]
    return t


# ---------------------------------------------------------------- materials
def _texture_set(material_name, model):
    """'zk2_00_01_cgfxShader' -> '01'"""
    stem = material_name.replace("_cgfxShader", "")
    if stem.startswith(model + "_"):
        return stem[len(model) + 1:]
    return None


def _image(archive, model, tex_set, kind="col"):
    fpk = lib("containers.fpk")
    path = next((f"color_change/bfcc/{kind_dir}/{model}_bfcc.fpk" for kind_dir in ("unit", "weapon")
                 if f"color_change/bfcc/{kind_dir}/{model}_bfcc.fpk" in archive), None)
    if path is None:
        return None
    pack = fpk.read(archive.read(path))
    name = f"{model}_{tex_set}_{kind}.DDS"
    if name not in pack:
        return None
    out = os.path.join(_cache("textures", model), name.replace(".DDS", ".dds"))
    if not os.path.exists(out):
        with open(out, "wb") as f:
            f.write(pack[name])
    img = bpy.data.images.load(out, check_existing=True)
    if kind != "col":
        img.colorspace_settings.name = "Non-Color"
    if "psu_texture" not in img:
        from .textures import tag
        tag(img, model, tex_set, kind)
    return img


def _material(archive, model, name):
    mat = bpy.data.materials.get(f"{model}:{name}")
    if mat:
        return mat
    mat = bpy.data.materials.new(f"{model}:{name}")
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    tex_set = _texture_set(name, model)
    img = _image(archive, model, tex_set) if tex_set else None
    if img:
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = img
        tex.location = (-400, 200)
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        bsdf.inputs["Roughness"].default_value = 0.6
    elif name.startswith("emi_"):
        bsdf.inputs["Emission Color"].default_value = (1.0, 0.25, 0.6, 1.0)
        bsdf.inputs["Emission Strength"].default_value = 3.0
    elif name.startswith("mark_"):  # decals (emblems, numbers): drawn by the game from the player's choices
        bsdf.inputs["Alpha"].default_value = 0.0
        mat.blend_method = "BLEND" if hasattr(mat, "blend_method") else None
    elif name == "visor_type":
        bsdf.inputs["Base Color"].default_value = (0.05, 0.05, 0.06, 1.0)
    return mat


# ---------------------------------------------------------------- armature
def build_armature(model, name, collection):
    arm = bpy.data.armatures.new(name)
    ob = bpy.data.objects.new(name, arm)
    collection.objects.link(ob)
    ob.show_in_front = True
    arm.display_type = "STICK"
    view_layer = bpy.context.view_layer
    view_layer.update()
    view_layer.objects.active = ob
    bpy.ops.object.mode_set(mode="EDIT")
    W = lib("posing").bind_worlds(model)
    names = []
    for i, n in enumerate(model.nodes):
        eb = arm.edit_bones.new(n.name)
        eb.head, eb.tail = (0, 0, 0), (0, BONE_LENGTH, 0)
        m = AXIS @ W[i]
        r = m[:3, :3]
        m[:3, :3] = r / np.maximum(np.linalg.norm(r, axis=0, keepdims=True), 1e-9)  # bone matrices are orthonormal
        eb.matrix = Matrix(m.tolist())
        names.append(eb.name)  # Blender makes repeated names unique (".001")
    for i, n in enumerate(model.nodes):
        if n.parent >= 0:
            arm.edit_bones[names[i]].parent = arm.edit_bones[names[n.parent]]
    bpy.ops.object.mode_set(mode="OBJECT")
    for pb in ob.pose.bones:
        pb.rotation_mode = "QUATERNION"
    ob["psu_bone_names"] = names
    return ob, names


# ---------------------------------------------------------------- meshes
def build_mesh(model, sm, archive, rig, bone_names, collection, model_code):
    geo = model.geometry(sm)
    geo["triangles"] = clean_triangles(geo["triangles"])
    n, t = len(geo["positions"]), len(geo["triangles"])
    if not n or not t:
        return None
    mat_name = model.material_names.get(sm.material, f"material{sm.material}")
    name = f"{model_code}_sub{sm.index:02d}_{mat_name.replace('_cgfxShader', '')}"
    me = bpy.data.meshes.new(name)
    me.vertices.add(n)
    me.vertices.foreach_set("co", (geo["positions"] @ A3.T).astype(np.float32).ravel())
    tris = geo["triangles"]
    me.loops.add(3 * t)
    me.loops.foreach_set("vertex_index", tris.ravel().astype(np.int32))
    me.polygons.add(t)
    me.polygons.foreach_set("loop_start", np.arange(0, 3 * t, 3, dtype=np.int32))
    me.polygons.foreach_set("use_smooth", np.ones(t, dtype=bool))
    uv = me.uv_layers.new(name="UVMap")
    uvs = geo["uvs"][tris.ravel()].copy()
    uvs[:, 1] = 1.0 - uvs[:, 1]
    uv.data.foreach_set("uv", uvs.astype(np.float32).ravel())
    me.update()
    me.validate(clean_customdata=False)
    me.normals_split_custom_set_from_vertices([tuple(v) for v in (geo["normals"] @ A3.T)])
    me.materials.append(_material(archive, model_code, mat_name))
    ob = bpy.data.objects.new(name, me)
    collection.objects.link(ob)
    ob.parent = rig
    groups = {}
    bones, weights = geo["bones"], geo["weights"]
    for k in range(4):
        for node in np.unique(bones[:, k]):
            if node < 0:
                continue
            vg = groups.get(node) or ob.vertex_groups.new(name=bone_names[node])
            groups[node] = vg
            sel = np.nonzero((bones[:, k] == node) & (weights[:, k] > 0))[0]
            w = weights[sel, k]
            for value in np.unique(w):
                vg.add(sel[w == value].tolist(), float(value), "ADD")
    mod = ob.modifiers.new("Armature", "ARMATURE")
    mod.object = rig
    ob["psu_submesh"] = sm.index
    ob["psu_model"] = model_code
    ob["psu_lod"] = model.meshes[sm.mesh].lod if sm.mesh is not None else -1
    from .exporter import mesh_hash
    ob["psu_hash"] = mesh_hash(ob)
    return ob


# ---------------------------------------------------------------- motions
def channelbag_for_slot(act, slot):
    """The action's channel bag for `slot`, made if missing. bpy_extras.anim_utils has a helper for this from Blender
    4.5 only; 4.4 (the oldest we support) already has layered actions, so there the layer, keyframe strip and channel
    bag are made by hand (user report 2026-12-10: import failed on 4.4.3)."""
    ensure = getattr(anim_utils, "action_ensure_channelbag_for_slot", None)
    if ensure is not None:
        return ensure(act, slot)
    layer = act.layers[0] if act.layers else act.layers.new("Layer")
    strip = layer.strips[0] if layer.strips else layer.strips.new(type="KEYFRAME")
    return strip.channelbag(slot, ensure=True)


def new_fcurve(cb, data_path, index, group):
    """cb.fcurves.new in the bone's channel group. group_name= is 4.5+; on 4.4 the group is made and set here."""
    try:
        return cb.fcurves.new(data_path, index=index, group_name=group)
    except TypeError:
        fc = cb.fcurves.new(data_path, index=index)
        fc.group = cb.groups.get(group) or cb.groups.new(group)
        return fc


def build_action(rig, bone_names, poser, name):
    basis = poser.pose_basis()
    act = bpy.data.actions.new(name)
    act.use_fake_user = True
    slot = act.slots.new(id_type="OBJECT", name=rig.name)
    cb = channelbag_for_slot(act, slot)
    frames = np.arange(poser.length + 1, dtype=np.float64)
    for node, M in basis.items():
        bone = bone_names[node]
        loc = M[:, :3, 3]
        quats = np.array([Matrix(m.tolist()).to_quaternion()[:] for m in M])
        for k in range(1, len(quats)):  # keep quaternions continuous
            if np.dot(quats[k], quats[k - 1]) < 0:
                quats[k] = -quats[k]
        for path, data in (("location", loc), ("rotation_quaternion", quats)):
            for axis in range(data.shape[1]):
                fc = new_fcurve(cb, f'pose.bones["{bone}"].{path}', axis, bone)
                fc.keyframe_points.add(len(frames))
                co = np.empty(2 * len(frames))
                co[0::2], co[1::2] = frames, data[:, axis]
                fc.keyframe_points.foreach_set("co", co)
                fc.keyframe_points.foreach_set("interpolation", np.ones(len(frames), dtype=np.int32))
                fc.update()
    act.frame_range = (0, max(1, poser.length))
    act["psu_clip"] = name
    from .exporter import action_hash
    act["psu_hash"] = action_hash(act)
    return act, slot


def play(rig, act):
    ad = rig.animation_data or rig.animation_data_create()
    ad.action = act
    if act.slots:
        ad.action_slot = act.slots[0]
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end = int(act.frame_range[0]), int(act.frame_range[1])
    scene.frame_set(scene.frame_start)


def wanted_clips(bank, spec):
    """spec: '*' = every clip, else comma-separated prefixes (a0_walk_f, a0_base_f ...)"""
    names = bank.clip_names()
    if spec.strip() == "*":
        return names
    prefixes = tuple(p.strip() for p in spec.split(",") if p.strip())
    return [n for n in names if n.startswith(prefixes)] if prefixes else []


# ---------------------------------------------------------------- weapons
def build_weapon_mesh(wmodel, model_code, G, rig, group, collection, name):
    """All full-detail submeshes of a weapon model as one mesh, placed by G (game, column matrix) and riding the
    suit bone `group` whole."""
    pos, nrm, uvs, tris, mats = [], [], [], [], []
    base = 0
    for sm in wmodel.submeshes:
        if sm.mesh is None or wmodel.meshes[sm.mesh].lod != 0:
            continue
        geo = wmodel.geometry(sm)
        geo["triangles"] = clean_triangles(geo["triangles"])
        if not len(geo["positions"]) or not len(geo["triangles"]):
            continue
        pos.append(geo["positions"])
        nrm.append(geo["normals"])
        uvs.append(geo["uvs"])
        tris.append(geo["triangles"] + base)
        mats += [wmodel.material_names.get(sm.material, "material")] * len(geo["triangles"])
        base += len(geo["positions"])
    if not pos:
        return None
    P = np.vstack(pos)
    P = (np.c_[P, np.ones(len(P))] @ (AXIS @ G).T)[:, :3]
    N = np.vstack(nrm) @ (AXIS[:3, :3] @ G[:3, :3]).T
    N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-9)
    T, UV = np.vstack(tris), np.vstack(uvs)
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(P))
    me.vertices.foreach_set("co", P.astype(np.float32).ravel())
    me.loops.add(3 * len(T))
    me.loops.foreach_set("vertex_index", T.ravel().astype(np.int32))
    me.polygons.add(len(T))
    me.polygons.foreach_set("loop_start", np.arange(0, 3 * len(T), 3, dtype=np.int32))
    me.polygons.foreach_set("use_smooth", np.ones(len(T), dtype=bool))
    uv = UV[T.ravel()].copy()
    uv[:, 1] = 1.0 - uv[:, 1]
    me.uv_layers.new(name="UVMap").data.foreach_set("uv", uv.astype(np.float32).ravel())
    me.update()
    me.validate(clean_customdata=False)
    me.normals_split_custom_set_from_vertices([tuple(v) for v in N])
    order = list(dict.fromkeys(mats))
    for mn in order:
        me.materials.append(_material(lib("containers.cpk").game(), model_code, mn))
    me.polygons.foreach_set("material_index", np.array([order.index(x) for x in mats], dtype=np.int32))
    ob = bpy.data.objects.new(name, me)
    collection.objects.link(ob)
    ob.parent = rig
    ob.vertex_groups.new(name=group).add(list(range(len(P))), 1.0, "REPLACE")
    ob.modifiers.new("Armature", "ARMATURE").object = rig
    return ob


def build_weapons(rig, model, bone_names, unit_code, collection, patch=None):
    """The suit's weapons: the main one in its hand, the others where the suit stows them, the rest (no stow
    place) in a hidden collection at their hand bone. -> number of weapon meshes"""
    if patch is None:
        try:
            patch = lib("containers.cpk").PatchArchive()
        except FileNotFoundError:
            return 0
    W = lib("weapons")
    P = lib("posing")
    archive = lib("containers.cpk").game()
    worlds = P.bind_worlds(model)
    node = {n.name: i for i, n in reversed(list(enumerate(model.nodes)))}
    shown = bpy.data.collections.new(f"{unit_code} weapons")
    spare = bpy.data.collections.new(f"{unit_code} weapons (other hand-held)")
    collection.children.link(shown)
    collection.children.link(spare)
    n = 0
    for w in W.suit_weapons(patch, unit_code):
        for k, (wm, bone) in enumerate(w["models"]):
            path = W.weapon_model_path(wm)
            if path + "_Mdl.bin" not in archive:
                continue
            place = None
            if w["slot"] != "main" and k < len(w["stow"]) and w["stow"][k][0] in node:
                j, t, r, sc = w["stow"][k]
                G = np.eye(4)
                G[:3, :3] = P.euler_zyx(*r) * sc
                G[:3, 3] = t
                place, G, col = j, worlds[node[j]] @ G, shown
            elif bone in node:
                place, G = bone, worlds[node[bone]]
                col = shown if w["slot"] == "main" else spare
            if place is None:
                continue
            wmodel = lib("model").Model.from_game(archive, path)
            ob = build_weapon_mesh(wmodel, wm, G, rig, bone_names[node[place]], col, f"{w['code']}_{wm}")
            if ob:
                ob["psu_weapon"], ob["psu_slot"], ob["psu_on"] = w["code"], w["slot"], place
                n += 1
    lc = bpy.context.view_layer.layer_collection.children[collection.name].children[spare.name]
    lc.hide_viewport = True
    spare.hide_render = True
    return n


# ---------------------------------------------------------------- melee hit shapes
DIR_COLOURS = {"front": (1.0, 0.25, 0.2, 1.0), "back": (0.2, 0.5, 1.0, 1.0), "left": (0.25, 0.9, 0.3, 1.0),
               "right": (1.0, 0.85, 0.2, 1.0)}


def _poly(name, pts, colour, collection, parent, bevel=0.12):
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = bevel
    sp = cu.splines.new("POLY")
    sp.points.add(len(pts) - 1)
    for k, p in enumerate(pts):
        x, y, z = (AXIS[:3, :3] @ np.array(p)).tolist()
        sp.points[k].co = (x, y, z, 1.0)
    ob = bpy.data.objects.new(name, cu)
    ob.color = colour
    collection.objects.link(ob)
    ob.parent = parent
    return ob


def _sphere(name, p, radius, colour, collection, parent):
    ob = bpy.data.objects.new(name, None)
    ob.empty_display_type = "SPHERE"
    ob.empty_display_size = radius
    ob.location = (AXIS[:3, :3] @ np.array(p)).tolist()
    ob.color = colour
    collection.objects.link(ob)
    ob.parent = parent
    return ob


def build_hitboxes(rig, unit_code, collection, patch=None):
    """One sub-collection per melee motion, the four directions' hit shapes in it (our reading of the tables, see
    psu.melee: compare with the game before trusting a shape). -> number of shapes"""
    melee = lib("melee")
    if patch is None:
        try:
            patch = lib("containers.cpk").PatchArchive()
        except FileNotFoundError:
            return 0
    n = 0
    top = bpy.data.collections.new(f"{unit_code} melee hit shapes (best guess)")
    collection.children.link(top)
    for m in melee.suit_melee(patch, unit_code):
        col = bpy.data.collections.new(f"{unit_code} melee {m['number']}")
        top.children.link(col)
        for d, info in m["directions"].items():
            colour = DIR_COLOURS[d]
            for k, e in enumerate(info["rows"]):
                tag = f"{unit_code}_melee{m['number']}_{d}_{k}"
                if info["type"] == "slash":
                    pts = melee.arc_points(e)
                    ob = _poly(tag, pts, colour, col, rig)
                    _sphere(tag + "_hit_start", pts[0], e["当たり半径"], colour, col, rig).parent = ob
                    _sphere(tag + "_hit_end", pts[-1], e["当たり半径"], colour, col, rig).parent = ob
                    for sph in ob.children:
                        sph.matrix_parent_inverse = ob.matrix_world.inverted()
                else:
                    a, b = melee.strike_points(e)
                    ob = _poly(tag, [a, b], colour, col, rig)
                    _sphere(tag + "_hit", a, e["当たり半径"], colour, col, rig)
                for key, v in e.items():
                    if not key.startswith("_") and isinstance(v, (int, float)):
                        ob[key] = v
                ob["psu_table"] = "SLASH" if info["type"] == "slash" else "STRIKE"
                ob["psu_row"] = e["_row"]
                ob["psu_damage_percent"] = info["damage"]
                n += 1
    return n


# ---------------------------------------------------------------- the whole suit
def import_suit(model_code, bank_name, lod=0, clips="", report=print, unit_code=None, hitboxes=True, weapons=True):
    archive = lib("containers.cpk").game()
    M = lib("model")
    model = M.Model.from_game(archive, lib("suits").model_path(model_code))
    collection = bpy.data.collections.new(f"{model_code} ({bank_name or 'no motions'})")
    bpy.context.scene.collection.children.link(collection)
    rig, bone_names = build_armature(model, f"{model_code}_rig", collection)
    rig["psu_model"], rig["psu_bank"] = model_code, bank_name or ""
    rig["psu_unit"] = unit_code or model_code
    meshes = [build_mesh(model, sm, archive, rig, bone_names, collection, model_code)
              for sm in model.submeshes if sm.mesh is not None and model.meshes[sm.mesh].lod == lod]
    meshes = [m for m in meshes if m]
    # emblem / number decals and glow strips are filled in by the game from the player's choices: kept, hidden
    extras = bpy.data.collections.new(f"{model_code} decals")
    collection.children.link(extras)
    for ob in meshes:
        if "_mark_" in ob.name or "_emi_" in ob.name:
            collection.objects.unlink(ob)
            extras.objects.link(ob)
    lc = bpy.context.view_layer.layer_collection.children[collection.name].children[extras.name]
    lc.hide_viewport = True
    extras.hide_render = True
    actions = []
    if bank_name and clips:
        bank = lib("motion.bank").Bank.from_game(bank_name, archive)
        P = lib("posing")
        groups = P.group_clips(wanted_clips(bank, clips))
        for base, files in sorted(groups.items()):
            poser = P.ClipPoser(model, bank.skeleton, [bank.clip(f) for f in sorted(files)])
            act, _ = build_action(rig, bone_names, poser, base)
            act["psu_files"] = ",".join(sorted(files))
            actions.append(act)
        if actions:
            play(rig, actions[0])
    shapes = build_hitboxes(rig, unit_code or model_code, collection) if hitboxes else 0
    arms = build_weapons(rig, model, bone_names, unit_code or model_code, collection) if weapons else 0
    bpy.context.scene.render.fps = 30
    report(f"{model_code}: {len(meshes)} meshes, {len(bone_names)} bones, {len(actions)} motions, "
           f"{shapes} melee hit shapes, {arms} weapon models")
    return rig, meshes, actions
