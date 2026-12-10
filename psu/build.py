"""Package a suit model as game files, under its own name or a new one, into a mod folder laid out like the game's.

A new model name follows the recipe the Scopedog (sdg_00) uses in game: _Mdl / _Vtx / _Tex / _FWMdl / _collision /
_fcmd under the new name (the model's own node and material names renamed, same length), and the paint pack
color_change/bfcc/unit/<model>_bfcc.fpk with its entries renamed, order and 0x100 alignment kept (re-sorting it
crashed the game). The server then needs a unit that points at the model (newUnits; unit_json below).
"""
import json
import os
import re

from .containers import fpk

COMPANIONS = ("_Tex.bin", "_FWMdl.bin", "_collision.bin", "_fcmd.fcmd")
MODEL_NAME = re.compile(r"[a-z0-9_]{3}_\d\d")  # gm__00: underscores occur


def check_name(source, new):
    if not MODEL_NAME.fullmatch(new):
        raise ValueError(f"A model name looks like zk2_00 or gm__00 (three letters, digits or _, then _ and two "
                         f"digits), not {new!r}")
    if len(new) != len(source):
        raise ValueError(f"The new name must be as long as {source!r}")


def model_files(archive, source, model, new=None, kind="unit", changed=None):
    """{game path: bytes} for model (a psu.model.Model of `source`, possibly edited) under the name `new`
    (default: source, i.e. replacing the stock suit's look). changed: {stock game path: bytes} of edited
    companions (the _Tex.bin, the paint pack: psu.textures.Textures.files()), renamed along with the rest."""
    new = new or source
    check_name(source, new)
    changed = changed or {}
    base, nbase = f"{kind}/ms/{source}/{source}", f"{kind}/ms/{new}/{new}"
    if new != source:
        model.rename(source, new)
    mdl, vtx = model.to_bytes()
    out = {nbase + "_Mdl.bin": mdl, nbase + "_Vtx.bin": vtx}
    for suffix in COMPANIONS:
        if base + suffix in changed:
            out[nbase + suffix] = changed[base + suffix]
        elif new != source and base + suffix in archive:
            out[nbase + suffix] = archive.read_stock(base + suffix)
    pack_path = f"color_change/bfcc/{kind}/{source}_bfcc.fpk"
    if pack_path in changed or (new != source and pack_path in archive):
        p = fpk.read(changed.get(pack_path) or archive.read_stock(pack_path))
        if new != source:
            for name in p.names():
                p.rename(name, name.replace(source, new))
        out[f"color_change/bfcc/{kind}/{new}_bfcc.fpk"] = p.to_bytes()
    return out


def write_files(folder, files):
    written = []
    for path, data in files.items():
        dst = os.path.join(folder, *path.split("/"))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        tmp = dst + ".tmp"
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, dst)
        written.append(dst)
    return written


def unit_json(unit_code, source_unit, model, bank=None, note=""):
    """The server-side entry (Public Military Union events.json newUnits) that makes a playable suit of the model."""
    look = {"ユニットモデル": model}
    if bank:
        look["ユニットアニメ"] = bank
    return {"code": unit_code, "from": source_unit, "look": look, "_note": note or
            f"made with PublicSupplyUnion from {source_unit}: give this to the server admin"}


def write_unit_json(folder, entry):
    p = os.path.join(folder, "unit.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(entry, f, ensure_ascii=False, indent=2)
    return p
