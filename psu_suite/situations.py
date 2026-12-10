"""Custom Situation Battles (events.json "situations").

A situation (situation_battle_param SITUDEF row = its id) lists up to 6 suits per team; each is an MSDEF row naming a
unit code + unit level, main and melee weapon + level, up to 8 custom parts (type, level) and a paint. Everything else
comes from unit_param LEVEL (HP, armor, ranged/melee strength stored as 100 + the shown value, thrusters, run speed,
skill ids '0'..'31' = skill_param rows) and weapon_param LEVEL (power, ammo). Live keeps situation-only unit levels at
80+, so a custom situation gets its own new rows there and no normal suit changes.

Stats that are one value per suit or per weapon (HSM, turning, reload time) are reached through a per-suit bonus skill:
a new skill_param row (shown as Thruster Output Increase) pointing at a new perk_param row whose effects are plain
numbers. Perk effect ids used:
  61 HSM +N   43 turning +N   437 melee damage dealt +N%   438 ranged damage dealt +N%   45 reload N% faster

Spec (one entry per situation):
  id         SITUDEF id (its name is the client's $uib_situationbattle_NNN; 84 = "Bizarre MS")
  level      new unit LEVEL rows' level (unused by every suit used), weaponLevel likewise for weapon_param LEVEL
  rule       {"from": 7, "secGame": 480}: RULE2 row 13 (every Situation Battle) becomes a copy of rule 7 (Simple
             Battle: free beacon spawns, bases can't be destroyed) with this match length
  common     applied to every suit: stats {LEVEL column: value}, hsm (target, the cap is 250), turn (+N),
             skills [skill codes], parts [[type, level]] (a common part replaces the suit's part of the same type)
  teams      [{base, avatar, suits:[suit]}], team A first
  suit       unit, from {"situation": id} (copy that situation's MSDEF of this unit: weapons, parts, paint, level row)
             or {"level": n} (default: the highest normal level); main/melee [weapon code, level or "max"];
             stats, skills, parts (added); meleeDamage/rangedDamage (+%); reloadSeconds (main weapon);
             weapon {LEVEL column: value} (a new weaponLevel row of the main weapon)
"""
from .events_build import set_cells, set_rows, table_header, table_rows

BONUS_FAMILY = "msskill_74"  # Thruster Output Increase: the bonus skill's shown name


def _append(b, table, template_row, cells):
    n = len(table_rows(b, table))
    b = set_rows(b, table, n + 1, template_row)
    return set_cells(b, table, n, cells), n


def apply_situations(cpk, sits, get_file, cpk_replace):
    up = get_file(cpk, "unit_param.bin")
    wp = get_file(cpk, "weapon_param.bin")
    sp = get_file(cpk, "situation_battle_param.bin")
    sk = get_file(cpk, "skill_param.bin")
    pk = get_file(cpk, "perk_param.bin")
    gr = get_file(cpk, "gamerule_param.bin")
    lh = table_header(up, "LEVEL")
    codes = [r[0] for r in table_rows(up, "UNIQUE")]
    hsm_col = table_header(up, "UNIQUE").index("ダッシュ速度")  # HSM / boost speed (zk1_00 175, rx2_00 180)
    idcols = [i for i, h in enumerate(lh[:lh.index("近距離")]) if h.isdigit()]
    wh, wlh = table_header(wp, "UNIQUE"), table_header(wp, "LEVEL")
    wcodes = [r[0] for r in table_rows(wp, "UNIQUE")]
    reload_col = wh.index("リロード時間")  # frames: GM Cold MG 480 (8 s)
    mh = table_header(sp, "MSDEF")
    sh = table_header(sp, "SITUDEF")
    skrows = table_rows(sk, "UNIQUE")
    skidx = {r[0]: i for i, r in enumerate(skrows)}
    fam = lambda code: str(code).rsplit("_", 1)[0]
    bonus_tpl = skidx[BONUS_FAMILY + "_05"]
    perk_tpl = skrows[bonus_tpl][2]
    bonus_no = 10
    for s in sits:
        lvl, wlvl, common = s["level"], s.get("weaponLevel", s["level"]), s.get("common", {})
        msdef = {r[0]: r for r in table_rows(sp, "MSDEF")}
        situ = {r[0]: r for r in table_rows(sp, "SITUDEF")}
        sitrow = [i for i, r in enumerate(table_rows(sp, "SITUDEF")) if r[0] == s["id"]][0]
        scells = {}
        n = 0
        for t, team in enumerate(s["teams"]):
            base = 1 if t == 0 else 14
            scells[base] = team["base"]
            if len(team["suits"]) > 6:
                raise SystemExit(f"situation {s['id']}: at most 6 suits a team")
            for k in range(6):
                scells[base + 1 + 2 * k], scells[base + 2 + 2 * k] = "", ""
            for k, u in enumerate(team["suits"]):
                n += 1
                key = f"ms{s['id']:03d}{n:03d}"
                uid = codes.index(u["unit"])
                lrows = table_rows(up, "LEVEL")
                mine = [(i, r) for i, r in enumerate(lrows) if r[0] == uid]
                if any(r[1] == lvl for _, r in mine):
                    raise SystemExit(f"{u['unit']} already has a Lv{lvl}")
                src = None
                fr = u.get("from", {})
                if "situation" in fr:
                    r = situ[fr["situation"]]
                    keys = [r[c] for c in list(range(2, 14, 2)) + list(range(15, 27, 2)) if r[c]]
                    src = [msdef[x] for x in keys if msdef[x][1] == u["unit"]][0]
                    from_lv = src[2]
                else:
                    from_lv = fr.get("level") or max(r[1] for _, r in mine if r[1] < 50)
                from_row = [r for _, r in mine if r[1] == from_lv][0]
                tpl_i = min((r[1], i) for i, r in mine if r[1] >= 80)[1] if any(r[1] >= 80 for _, r in mine) else \
                    [i for i, r in mine if r[1] == from_lv][0]
                # unit LEVEL: the situation-only template row, with the source's stats and skills
                cells = {1: lvl}
                cells.update({c: from_row[c] for c in range(2, 12)})
                cells.update({c: from_row[c] for c in idcols})
                for name, v in {**common.get("stats", {}), **u.get("stats", {})}.items():
                    cells[lh.index(name)] = v
                ids = [cells[c] for c in idcols]
                want = common.get("skills", []) + u.get("skills", [])
                bonus = {61: max(0, int(common.get("hsm", 0) - table_rows(up, "UNIQUE")[uid][hsm_col])) if
                         common.get("hsm") else 0, 43: common.get("turn", 0),
                         437: u.get("meleeDamage", 0), 438: u.get("rangedDamage", 0)}
                # main weapon
                mcode, mlv = (u.get("main") or [src[3], src[4]])
                icode, ilv = (u.get("melee") or [src[5], src[6]])
                wl = table_rows(wp, "LEVEL")
                wmax = lambda code: max(r[1] for r in wl if r[0] == wcodes.index(code) and r[1] < 50)
                mlv = wmax(mcode) if mlv == "max" else mlv
                ilv = wmax(icode) if ilv == "max" else ilv
                if u.get("reloadSeconds"):
                    cur = table_rows(wp, "UNIQUE")[wcodes.index(mcode)][reload_col] / 60.0
                    bonus[45] = max(0, round((1 - u["reloadSeconds"] / cur) * 100))
                if u.get("weapon"):
                    wid = wcodes.index(mcode)
                    tpl = [i for i, r in enumerate(wl) if r[0] == wid and r[1] == mlv][0]
                    if any(r[0] == wid and r[1] == wlvl for r in wl):
                        raise SystemExit(f"{mcode} already has a Lv{wlvl}")
                    wp, _ = _append(wp, "LEVEL", tpl, {1: wlvl, **{wlh.index(c): v for c, v in u["weapon"].items()}})
                    mlv = wlvl
                # bonus skill -> perk
                effects = [(e, v) for e, v in bonus.items() if v]
                if effects:
                    pr = table_rows(pk, "UNIQUE")[perk_tpl]
                    pc = {6 + 2 * j: 0 for j in range(16)}
                    pc.update({7 + 2 * j: 0 for j in range(16)})
                    for j, (e, v) in enumerate(effects):
                        pc[6 + 2 * j], pc[7 + 2 * j] = e, v
                    pk, pidx = _append(pk, "UNIQUE", perk_tpl, pc)
                    code = f"{BONUS_FAMILY}_{bonus_no:02d}"
                    bonus_no += 1
                    sk, sidx = _append(sk, "UNIQUE", bonus_tpl, {0: code, 1: "$skill_" + code, 2: pidx})
                    skidx[code] = sidx
                    want.append(code)
                skrows = table_rows(sk, "UNIQUE")
                for code in want:
                    if code not in skidx:
                        raise SystemExit(f"unknown skill {code}")
                    f = fam(code)
                    slot = [j for j, x in enumerate(ids) if x and fam(skrows[x][0]) == f]
                    if not slot:
                        slot = [j for j, x in enumerate(ids[:16]) if not x]  # 17-24 = Hangar Enhancement upgrades, 25+ hidden
                        if not slot:
                            raise SystemExit(f"{key}: no free skill slot")
                    ids[slot[0]] = skidx[code]
                cells.update(dict(zip(idcols, ids)))
                up, _ = _append(up, "LEVEL", tpl_i, cells)
                # parts
                parts = [[src[7 + 2 * j], src[8 + 2 * j]] for j in range(8) if src and src[7 + 2 * j]]
                parts += [list(p) for p in u.get("parts", [])]
                for p in common.get("parts", []):
                    parts = [q for q in parts if q[0] != p[0]] + [list(p)]
                if len(parts) > 8:
                    raise SystemExit(f"{key}: {len(parts)} parts, the most is 8")
                parts += [[0, 1]] * (8 - len(parts))
                mc = {0: key, 1: u["unit"], 2: lvl, 3: mcode, 4: mlv, 5: icode, 6: ilv,
                      23: (src[23] if src else ""), 24: (src[24] if src else "")}
                for j, (no, pl) in enumerate(parts):
                    mc[7 + 2 * j], mc[8 + 2 * j] = no, pl
                if key in msdef:
                    raise SystemExit(f"MSDEF {key} exists")
                sp, _ = _append(sp, "MSDEF", 0 if not msdef else len(msdef) - 1, mc)
                scells[base + 1 + 2 * k], scells[base + 2 + 2 * k] = key, team["avatar"]
        sp = set_cells(sp, "SITUDEF", sitrow, {sh.index(c) if isinstance(c, str) else c: v for c, v in scells.items()})
        if s.get("rule"):
            rh = table_header(gr, "RULE2")
            rr = table_rows(gr, "RULE2")
            src = [r for r in rr if r[0] == s["rule"]["from"]][0]
            i13 = [i for i, r in enumerate(rr) if r[0] == 13][0]
            rc = {c: v for c, v in enumerate(src) if c > 0}
            rc[rh.index("secGame")] = float(s["rule"].get("secGame", src[1]))
            gr = set_cells(gr, "RULE2", i13, rc)
    for name, b in (("unit_param.bin", up), ("weapon_param.bin", wp), ("situation_battle_param.bin", sp),
                    ("skill_param.bin", sk), ("perk_param.bin", pk), ("gamerule_param.bin", gr)):
        if b != get_file(cpk, name):
            cpk = cpk_replace(cpk, name, b)
    return cpk
