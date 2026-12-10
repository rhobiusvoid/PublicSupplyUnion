"""Suit textures in Blender: the colour maps are images you can paint (Texture Paint) or swap; any texture of a set
can be saved as PNG and replaced from a PNG. Export writes what changed (psu.textures)."""
import hashlib
import os

import bpy
import numpy as np

from . import lib


def image_rgba(img):
    """Blender image -> (h, w, 4) uint8, top row first (the game's order)"""
    w, h = img.size
    px = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(px)
    return np.ascontiguousarray(np.rint(np.clip(px.reshape(h, w, 4)[::-1], 0, 1) * 255).astype(np.uint8))


def pixel_hash(img):
    return hashlib.sha256(image_rgba(img).tobytes()).hexdigest()[:24]


def tag(img, model, tex_set, role):
    """mark an imported texture so export can tell when it was painted"""
    img["psu_texture"] = f"{model}:{tex_set}:{role}"
    img["psu_hash"] = pixel_hash(img)


def replacements(rig):
    """{(set, role): PNG path} chosen with Replace texture"""
    out = {}
    for k, v in rig.items():
        if k.startswith("psu_tex_") and v:
            _, _, s, role = k.split("_", 3)
            out[(s, role)] = bpy.path.abspath(v)
    return out


def painted(rig):
    """{(set, role): rgba} of imported textures of this suit changed in Blender"""
    model = rig["psu_model"]
    seen, out = set(), {}
    for ob in rig.children_recursive:
        if ob.type != "MESH":
            continue
        for slot in ob.material_slots:
            mat = slot.material
            if not (mat and mat.use_nodes):
                continue
            for node in mat.node_tree.nodes:
                img = getattr(node, "image", None)
                if img is None or img.name in seen or "psu_texture" not in img:
                    continue
                seen.add(img.name)
                m, s, role = img["psu_texture"].split(":")
                if m != model:
                    continue
                if img.is_dirty or pixel_hash(img) != img.get("psu_hash"):
                    out[(s, role)] = image_rgba(img)
    return out


def apply_edits(rig, tx, report=print):
    """Put painted and replaced textures into tx (psu.textures.Textures). -> (count, warnings)"""
    D = lib("dds")
    edits = painted(rig)
    warnings = []
    for (s, role), path in replacements(rig).items():
        if not os.path.exists(path):
            warnings.append(f"texture set {s} {role}: {path} is missing; the game's own is kept")
            continue
        edits[(s, role)] = D.read_png(path)
    for (s, role), rgba in sorted(edits.items()):
        h, w = rgba.shape[:2]
        if h % 4 or w % 4:
            warnings.append(f"texture set {s} {role}: {w}x{h} is not a multiple of 4; it was resized")
            rgba = D.resize(rgba, max(4, w // 4 * 4), max(4, h // 4 * 4), categorical=role == "chg_n2")
        try:
            tx.put(s, role, rgba)
            report(f"texture set {s} {role}: {w}x{h} written")
        except ValueError as e:
            warnings.append(str(e))
    return len(edits), warnings
