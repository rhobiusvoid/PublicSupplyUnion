"""Melee hit shapes (weapon_param INFIGHT, SLASH, STRIKE in the server's data patch).

INFIGHT: one row per melee motion of a suit (col 0 格闘番号 = melee number, col 1 = the suit's row in unit_param
UNIQUE). Columns 21-40 are four direction blocks, in order front, back, left, right:
  [タイプ 0 = SLASH (a swept arc) / 1 = STRIKE (a thrust), 軌跡 = row in that table, 補正値 = damage %, 死亡時切断,
   格闘中フレーム数]
SLASH row: １つ目 ２つ目 ３つ目 (x2: hit start frames, then hit lengths, for up to three hits), 当たり半径 (hit
  sphere radius), 半径 (arc radius), 高さ (height), 前後オフセット (forward offset), 左右オフセット (side offset),
  傾き (tilt of the swing plane, degrees), 開始角度 (start angle), 区間角度 (sweep), 次の軌跡 (next row, 0 = end).
STRIKE row: 発生フレーム (start), 継続フレーム (length), 当たり半径 (radius), 射程 (range), 当たりの最大長さ (max length),
  X Y Z (start point), ヨー ピッチ (aim, degrees), 速度 (speed), 次の軌跡.

The geometry below (arc_points, strike_points) is our reading of those numbers, NOT confirmed in game: the swing plane
is the horizontal plane rolled by 傾き about the forward axis, angles run from forward towards the suit's right,
around (左右オフセット, 高さ, 前後オフセット); a strike runs from X Y Z along yaw / pitch for 射程. Units are the game's
(zk2_00 is about 19 tall). Compare with the game before trusting a shape.
"""
import math

from . import tables

DIRECTIONS = ("front", "back", "left", "right")
SLASH, STRIKE = 0, 1


def _named(row, columns, start, end):
    return {columns[k]: row[k] for k in range(start, end)}


def suit_melee(patch, unit_code):
    """[{"number", "row", "directions": {dir: {"type", "rows": [chain of SLASH/STRIKE dicts], "damage", ...}}}]"""
    w = tables.read(patch.read("weapon_param.bin"))
    units = tables.read(patch.read("unit_param.bin"))["UNIQUE"]
    ui = next((i for i, r in enumerate(units.rows) if r[0] == unit_code), None)
    if ui is None:
        return []
    inf, sl, st = w["INFIGHT"], w["SLASH"], w["STRIKE"]
    out = []
    for ri, r in enumerate(inf.rows):
        if r[1] != ui:
            continue
        dirs = {}
        for k, d in enumerate(DIRECTIONS):
            typ, arc, dmg, sever, frames = r[21 + 5 * k:26 + 5 * k]
            table = sl if typ == SLASH else st
            chain, i, seen = [], arc, set()
            while i and i not in seen and i < len(table.rows):
                seen.add(i)
                e = dict(zip(table.columns, table.rows[i]))
                e["_row"] = i
                e["_slash"] = [table.rows[i][c] for c in range(6)] if typ == SLASH else None
                chain.append(e)
                i = table.rows[i][-1]
            dirs[d] = {"type": "slash" if typ == SLASH else "strike", "first_row": arc, "rows": chain,
                       "damage": dmg, "sever_on_kill": sever, "frames": frames}
        out.append({"number": r[0], "row": ri, "settings": _named(r, inf.columns, 3, 21), "directions": dirs})
    return out


def arc_points(e, steps=24):
    """A SLASH row -> [(x, y, z)] along the arc, game space (x = the suit's left, y up, z forward)."""
    r, h = e["半径"], e["高さ"]
    fwd, side = e["前後オフセット"], e["左右オフセット"]
    tilt, a0, sweep = (math.radians(e[k]) for k in ("傾き", "開始角度", "区間角度"))
    pts = []
    for k in range(steps + 1):
        a = a0 + sweep * k / steps
        # Unconfirmed reading. Tried 2026-12-10 against the hand paths of 99 stock swings in their hit windows: no
        # reading of angle zero / direction / tilt axis puts the arc near the hand (all ~1.5 radii away), so the
        # swings cannot settle it; this one keeps front attacks in front of the suit (tilt ~-90 = overhead chop).
        x, z = -r * math.sin(a), r * math.cos(a)  # angle from forward towards the suit's right (-x)
        x, y = x * math.cos(tilt), -x * math.sin(tilt)  # roll the plane about the forward axis
        pts.append((x + side, y + h, z + fwd))
    return pts


def strike_points(e):
    """A STRIKE row -> (start, end) in game space."""
    yaw, pitch = math.radians(e["ヨー"]), math.radians(e["ピッチ"])
    d = (math.sin(yaw) * math.cos(pitch), math.sin(pitch), math.cos(yaw) * math.cos(pitch))
    p = (e["X"], e["Y"], e["Z"])
    return p, tuple(p[i] + d[i] * e["射程"] for i in range(3))
