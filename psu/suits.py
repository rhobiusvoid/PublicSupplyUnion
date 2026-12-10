"""The game's suits: unit code -> model, motion bank (unit_view_param UNIQUE, keyed by FNV-1 of the unit code)."""
import math

from . import tables
from .containers import cpk


def fnv1(text):
    """FNV-1 32-bit, the game's table hash."""
    h = 0x811C9DC5
    for b in text.encode():
        h = ((h * 0x01000193) & 0xFFFFFFFF) ^ b
    return h


def model_path(model):
    return f"unit/ms/{model}/{model}"


def catalogue(patch=None, archive=None):
    """[{"unit", "model", "bank", "height"}] for every unit whose model and bank are in the installed game,
    sorted by unit code."""
    archive = archive or cpk.game()
    if patch is None:
        try:
            patch = cpk.PatchArchive()
        except FileNotFoundError:  # no server data patch: every model, bank unknown
            return [{"unit": m, "model": m, "bank": None, "height": None} for m in models(archive)]
    view = tables.read(patch.read("unit_view_param.bin"))["UNIQUE"]
    units = tables.read(patch.read("unit_param.bin"))["UNIQUE"]
    by_hash = {r[0]: r for r in view.rows}
    cm, ca = view.col("ユニットモデル"), view.col("ユニットアニメ")
    hcol = units.col("頭頂高")
    out = []
    for r in units.rows:
        code = r[0]
        v = by_hash.get(fnv1(code))
        if not v or v[cm] in ("", "-") or v[ca] in ("", "-"):
            continue
        if model_path(v[cm]) + "_Mdl.bin" not in archive:
            continue
        out.append({"unit": code, "model": v[cm], "bank": v[ca], "height": r[hcol]})
    known = {e["model"] for e in out}
    for m in models(archive):  # models the server has no unit for yet (e.g. from a viewed mod folder)
        if m not in known and archive._overlay(model_path(m) + "_Mdl.bin"):
            out.append({"unit": m, "model": m, "bank": None, "height": None})
    return sorted(out, key=lambda e: e["unit"])


def server_names(patch=None):
    """(models, banks) the server's data patch gives units: custom ones too (e.g. sdg_00, ms_768), which are not
    in the installed game. Empty without a data patch."""
    try:
        patch = patch or cpk.PatchArchive()
        view = tables.read(patch.read("unit_view_param.bin"))["UNIQUE"]
    except (FileNotFoundError, KeyError, ValueError, OSError):
        return set(), set()
    cm, ca = view.col("ユニットモデル"), view.col("ユニットアニメ")
    return ({r[cm] for r in view.rows if r[cm] not in ("", "-")},
            {r[ca] for r in view.rows if r[ca] not in ("", "-")})


def models(archive=None):
    """Every suit model in the installed game (unit/ms/<model>/<model>_Mdl.bin)."""
    archive = archive or cpk.game()
    return sorted({n.split("/")[2] for n in archive.names(prefix="unit/ms/", suffix="_Mdl.bin")
                   if n.count("/") == 3 and n.split("/")[2] != "cmn_anim"})


def banks(archive=None):
    archive = archive or cpk.game()
    return sorted(n.split("/")[-1][:-len("_anim.fpk")] for n in archive.names(prefix="unit/ms/cmn_anim/",
                                                                                  suffix="_anim.fpk"))


def _bank_skeletons(archive):
    """{bank: [bone names]}, cached per game.cpk"""
    import json
    import os
    from . import config
    from .containers import fpk
    from .motion.skeleton import Skeleton
    st = os.stat(archive.cpk_path)
    p = os.path.join(config.cache_dir(), f"bank_skeletons2_{st.st_size}_{int(st.st_mtime)}.json")
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        pass
    out = {}
    for b in banks(archive):
        pack = fpk.read(archive.read_stock(f"unit/ms/cmn_anim/{b}_anim.fpk"))
        sk = next((n for n in pack.names() if n.endswith("_skel.bin")), None)
        if sk:
            k = Skeleton(pack[sk])
            out[b] = {"names": k.names, "parent": k.parent,
                      "t": [[round(x, 4) for x in k.bind_translation(i)] for i in range(k.n)]}
    with open(p, "w", encoding="utf-8") as f:
        json.dump(out, f)
    return out


def guess_banks(model, archive=None, top=5):
    """Motion banks whose skeleton best fits a model (for when the server data patch is not at hand):
    [(bank, score 0..1)], best first. Score: how many bone names the two share (both ways), times how close the
    shared joints sit (local offsets compared; many banks share names but not proportions)."""
    import numpy as np
    from .model import Model
    archive = archive or cpk.game()
    m = Model.from_game(archive, model_path(model))
    W = [n.world for n in m.nodes]
    mine = {}
    for i, n in enumerate(m.nodes):
        local = W[i][3, :3] - (W[n.parent][3, :3] if n.parent >= 0 else 0)
        mine.setdefault(n.name.split("|")[0].lower(), local)
    scale = max(1.0, float(np.ptp(np.array([w[3, :3] for w in W])[:, 1])))
    scored = []
    for b, sk in _bank_skeletons(archive).items():
        theirs = {}
        for name, t in zip(sk["names"], sk["t"]):
            theirs.setdefault(name.split("|")[0].lower(), np.array(t))
        common = [k for k in mine if k in theirs]
        if not common:
            continue
        names_fit = (len(common) / len(mine)) * (len(common) / len(theirs))
        d = float(np.mean([np.linalg.norm(mine[k] - theirs[k]) for k in common])) / scale
        scored.append((b, names_fit * math.exp(-20.0 * d)))
    # the model's effect command file is keyed by the clip names of its own bank: a strong hint
    fc_path = model_path(model) + "_fcmd.fcmd"
    if fc_path in archive:
        from . import fcmd
        from .check import _bank_index
        tabs = set(fcmd.read(archive.read(fc_path)).index)
        idx = _bank_index(archive)
        best = sorted(scored, key=lambda x: -x[1])[:40]
        rescored = []
        for b, sc in best:
            keys = set(idx.get(b, ()))
            hit = len(tabs & keys)
            miss = len({t for t in tabs if t[:1].isalpha() and "_" in t and not t.startswith("f_")} - keys)
            rescored.append((b, sc * (hit + 1) / (hit + miss + 1)))
        scored = rescored
    scored.sort(key=lambda x: -x[1])
    return scored[:top]
