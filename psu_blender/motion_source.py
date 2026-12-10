"""Any armature's animation -> a motion file (psu.motion.motionfile), and retargeting it onto an imported suit."""
import base64
import json
import os
import tempfile

import bpy
import numpy as np

from . import lib


def _rot(m):
    """3x3 rotation of a mathutils matrix with scale removed (columns normalised)"""
    a = np.array(m.to_3x3(), dtype=float)
    return a / np.linalg.norm(a, axis=0, keepdims=True)


def source_armatures(context):
    return [o for o in context.scene.objects if o.type == "ARMATURE" and "psu_model" not in o]


def sample(arm, actions, report=print):
    """-> (names, parents, rest_world, rest_t, {action name: (world (F, B, 3, 3), hips (F, 3))}, bone map), sampled at
    30 frames a second in the source's own world space."""
    bones = list(arm.data.bones)
    names = [b.name for b in bones]
    parents = [names.index(b.parent.name) if b.parent else -1 for b in bones]
    M = arm.matrix_world
    rest_world = [_rot(M @ b.matrix_local) for b in bones]
    head = [np.array(M @ b.head_local) for b in bones]
    rest_t = [head[i] if p < 0 else rest_world[p].T @ (head[i] - head[p]) for i, p in enumerate(parents)]
    bone_map = lib("motion.bonemaps").guess(names, parents)
    hips = names.index(bone_map["Hips"]) if "Hips" in bone_map else 0
    scene = bpy.context.scene
    ad = arm.animation_data or arm.animation_data_create()
    keep = (ad.action, scene.frame_current, scene.frame_subframe)
    fps = scene.render.fps / scene.render.fps_base
    clips = {}
    try:
        for act in actions:
            ad.action = act
            if act.slots and ad.action_slot is None:
                ad.action_slot = act.slots[0]
            a, b = act.frame_range
            n = max(1, int(round((b - a) / fps * 30.0)))
            world = np.zeros((n + 1, len(bones), 3, 3))
            hp = np.zeros((n + 1, 3))
            pbs = [arm.pose.bones[nm] for nm in names]
            for k in range(n + 1):
                t = a + (b - a) * k / n
                scene.frame_set(int(np.floor(t)), subframe=float(t - np.floor(t)))
                for i, pb in enumerate(pbs):
                    world[k, i] = _rot(M @ pb.matrix)
                hp[k] = np.array(M @ pbs[hips].head)
            clips[act.name] = (world, hp)
            report(f"{act.name}: {n + 1} frames at 30 fps")
    finally:
        ad.action = keep[0]
        scene.frame_set(keep[1], subframe=keep[2])
    return names, parents, rest_world, rest_t, clips, bone_map


def leg_height_blender(names, heads, bone_map):
    up = lambda i: heads[i][2]
    try:
        return abs(up(names.index(bone_map["Hips"])) - up(names.index(bone_map["LeftFoot"])))
    except (KeyError, ValueError):
        return 0.0


def save_motion_file(arm, actions, path, target_rig=None, report=print):
    """Write a motion file; with target_rig (an imported suit), unit_scale = the suit's leg height / the source's."""
    names, parents, rest_world, rest_t, clips, bone_map = sample(arm, actions, report)
    scale = 1.0
    if target_rig is not None:
        M = arm.matrix_world
        src_h = leg_height_blender(names, [M @ b.head_local for b in arm.data.bones], bone_map)
        tb = target_rig.data.bones
        tw = target_rig.matrix_world
        try:
            dst_h = abs((tw @ tb["Hips"].head_local).z - (tw @ tb["LeftFoot"].head_local).z)
        except KeyError:
            dst_h = 0.0
        if src_h > 1e-6 and dst_h > 1e-6:
            scale = dst_h / src_h
    lib("motion.motionfile").save(path, names, parents, rest_world, rest_t, clips, unit_scale=scale,
                                  bone_map=bone_map)
    missing = [b for b in ("Hips", "LeftUpLeg", "LeftLeg", "LeftFoot", "RightUpLeg", "RightLeg", "RightFoot")
               if b not in bone_map]
    return bone_map, missing


def retarget_onto(rig, arm, action, base, spec, report=print):
    """The source armature's action converted into the suit's clips of `base` (e.g. a0_walk_fa0) exactly as the
    server's motionImports would: -> the new Blender action (named base) on the suit."""
    R = lib("motion.retarget")
    P = lib("posing")
    archive = lib("containers.cpk").game()
    bank_name = rig.get("psu_bank")
    if not bank_name:
        raise ValueError("this suit was imported without a motion bank: set Bank and import it again")
    bank_bytes = archive.read(lib("motion.bank").bank_path(bank_name))
    files = R.bank_files(bank_bytes)
    if not any(n.startswith(base + "_") and n.endswith("_anim.bin") for n in files):
        raise ValueError(f"bank {bank_name} has no clip {base}: retarget onto one of its own motions "
                         "(the game only plays the names it asks for)")
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "source.npz")
        bone_map, missing = save_motion_file(arm, [action], path, target_rig=rig, report=report)
        if missing:
            report(f"source bones not found for {', '.join(missing)}: those keep the template's motion")
        src = lib("motion.motionfile").MotionFile(path)
        spec = dict(spec, **{"from": action.name})
        out_files = R.apply(files, {base: spec}, src, report=None)
    changed = {n: b for n, b in out_files.items() if n.startswith(base + "_") and n.endswith("_anim.bin")
               and b != files.get(n)}
    masks = dict(R.has_anim_read(out_files[next(n for n in out_files if n.endswith("_has_anim.bin"))]))
    # preview: the converted clips on the suit, sampled the way the game samples them
    mp = lib("suits").model_path(rig["psu_model"])
    model = lib("model").Model(archive.read(mp + "_Mdl.bin"), archive.read(mp + "_Vtx.bin"))
    skel = lib("motion.bank").Bank.parse(bank_name, bank_bytes).skeleton
    C = lib("motion.clip")
    poser = P.ClipPoser(model, skel, [C.read(b) for _, b in sorted(changed.items())])
    old = bpy.data.actions.get(base)
    if old is not None and old.slots and old.slots[0].name_display == rig.name:
        bpy.data.actions.remove(old)
    from .importer import build_action, play
    act, _ = build_action(rig, list(rig["psu_bone_names"]), poser, base)
    act["psu_files"] = ",".join(sorted(changed))
    act["psu_retarget"] = json.dumps({n: [base64.b64encode(b).decode(), base64.b64encode(
        masks.get(n[:-len("_anim.bin")], b"")).decode()] for n, b in changed.items()})
    act["psu_source"] = f"{arm.name}:{action.name}"
    play(rig, act)
    report(f"{action.name} -> {base}: {len(changed)} clip files ({', '.join(sorted(changed))})")
    return act
