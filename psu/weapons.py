"""A suit's weapons and where they sit (server data patch).

weapon_equip_param UNIQUE (by unit row): 主兵装 + 装備NN = rows of weapon_param UNIQUE (weapon codes); INFIGHT:
  格闘兵装NN = the melee weapons.
weapon_view_param UNIQUE (by FNV-1 of the weapon code): up to six (武器モデル, 接続先) = model and the suit bone it is
  held on. MOUNT (unit hash, weapon hash, 格納位置NN) = rows of MOUNTPOS (ジョイント名, X Y Z, X Y Z degrees, スケール):
  where the weapon is stowed while another one is drawn.
"""
from . import tables
from .suits import fnv1


def weapon_model_path(model):
    return f"weapon/ms/{model}/{model}"


def suit_weapons(patch, unit_code):
    """[{"code", "slot": main / sub / melee, "anim_category", "models": [(model, bone)], "stow": [(joint, t, r, s)]}]"""
    units = tables.read(patch.read("unit_param.bin"))["UNIQUE"]
    ui = next((i for i, r in enumerate(units.rows) if r[0] == unit_code), None)
    if ui is None:
        return []
    eq = tables.read(patch.read("weapon_equip_param.bin"))
    wp = tables.read(patch.read("weapon_param.bin"))["UNIQUE"]
    wv = tables.read(patch.read("weapon_view_param.bin"))
    view = {r[0]: r for r in wv["UNIQUE"].rows}
    vcols = wv["UNIQUE"].columns
    mpos = wv["MOUNTPOS"].rows
    mount = {(r[0], r[1]): r for r in wv["MOUNT"].rows}
    picks = []
    row = next((r for r in eq["UNIQUE"].rows if r[0] == ui), None)
    if row:
        picks.append((row[1], "main"))
        picks += [(row[k], "sub") for k in range(4, len(row), 3) if row[k]]
    row = next((r for r in eq["INFIGHT"].rows if r[0] == ui), None)
    if row:
        picks += [(x, "melee") for x in row[1::2] if x]
    out, seen = [], set()
    uh = fnv1(unit_code)
    for wi, slot in picks:
        if wi in seen or wi >= len(wp.rows):
            continue
        seen.add(wi)
        code = wp.rows[wi][0]
        v = view.get(fnv1(code))
        models = []
        if v:
            for k, name in enumerate(vcols):
                if name == "武器モデル" and v[k] not in ("", "-"):
                    models.append((v[k], v[k + 1]))
        stow = []
        m = mount.get((uh, fnv1(code)))
        if m:
            for x in m[2:]:
                if x and x < len(mpos) and mpos[x][0] not in ("", "-"):
                    r = mpos[x]
                    stow.append((r[0], tuple(r[1:4]), tuple(r[4:7]), r[7]))
        out.append({"code": code, "slot": slot, "anim_category": wp.rows[wi][wp.col("アニメカテゴリ")],
                    "models": models, "stow": stow})
    return out
