"""Build the gacha suit list for srv/gacha.json: every gacha suit released in this client, each equally likely.

    python gachapool.py <unit_param.bin> <jp lang_01.bin> <atwiki cost.txt> <gacha.json> <weapon_param.bin> [us lang_01.bin]

Decided 2026-12-04: G-Tokens are a random progression skip (main progression = DP shop), so a pull is one
suit picked uniformly from all gacha suits, at a uniformly random released level of that suit. No rarities,
no pickups. Weapons are off by default (config gachaWeapons); when on, they join the same uniform pool.

Which suits and levels:
  - the level exists in unit_param LEVEL with a real release date (year 2001..2999; 0 = never scheduled,
    3000 = unreleased) on or before RELEASED_BY, and is < 50 (50+ are NPC/event variants);
  - the suit is on the atwiki cost table (コスト一覧表, pages/499.html; transformed forms, NPC/boss units and
    '?' placeholders are not), matched by its Japanese name;
  - the wiki marks that level (matched by cost) gacha or gacha+DP, not event/limited mission (E),
    early-release/recycle-only (R) or training (T). A dated level the wiki does not list follows the rest of
    the suit: in if the suit has any gacha level. The wiki is the console version, which runs ahead of PC;
    the client's own release dates keep anything PC does not have yet out.

cost.txt lines: <jp name>|<lv>@<cost><kind>,...  kind: '' = gacha+DP, G = gacha, E, R, T.
Weapons: the ids already in gacha.json "weapons" (exported from gacha_param), with their released levels from
weapon_param (LV2 and up: LV1 comes with the suit); ids with none are dropped.

Writes gacha.json "suits" and "weaponPool": [[id, [levels]], ...].
"""
import collections
import json
import re
import sys
import unicodedata

from . import csvb

RELEASED_BY = (2026, 12, 3)


def lang(path):
    b, ds, h = csvb.parse(path)
    return {r[0]: r[1] for r in csvb.rows(b, h, ds[0]) if isinstance(r[0], str)}


def norm(s):
    s = unicodedata.normalize("NFKC", s).lower().replace("ζ", "z").replace("【", "[").replace("】", "]")
    s = re.sub(r"(?<=[a-z0-9])ー|ー(?=[a-z0-9])", "", s)  # Ex-S written with ー; keep it elsewhere (カプル vs カプール)
    return re.sub(r"[\s・\-‐･]", "", s)


def read_wiki(path):
    wiki = {}
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if not line:
            continue
        name, cells = line.split("|")
        d = {}
        for c in cells.split(","):
            m = re.match(r"(\d+)@(\d+)([GERT]?)", c)
            d[int(m[2])] = m[3] or "D"  # cost -> kind
        wiki[name] = d
    return wiki


def released(r):
    return 2000 < r[65] < 3000 and (r[65], r[66], r[67]) <= RELEASED_BY


def build(unit_param, jp_lang, wiki_path):
    jp = lang(jp_lang)
    b, ds, hdr = csvb.parse(unit_param)
    by = {d["name"]: d for d in ds}
    uq = csvb.rows(b, hdr, by["UNIQUE"])
    levels = collections.defaultdict(dict)
    for r in csvb.rows(b, hdr, by["LEVEL"]):
        if r[1] < 50:
            levels[r[0]][r[1]] = r
    byname = collections.defaultdict(list)
    for i, u in enumerate(uq):
        n = jp.get("$ms_" + u[1])
        if n and n not in ("?", ""):
            byname[norm(n)].append(i)

    suits, missing = {}, []
    for name, kinds in read_wiki(wiki_path).items():
        ids = byname.get(norm(name))
        if not ids:
            missing.append(name)
            continue
        i = max(ids, key=lambda k: sum(1 for r in levels[k].values() if r[8] in kinds))  # best cost fit
        gacha_suit = any(k in "DG" for k in kinds.values())
        ok = [lv for lv, r in sorted(levels[i].items())
              if released(r) and (kinds.get(r[8]) in ("D", "G") or (r[8] not in kinds and gacha_suit))]
        if ok:
            suits[i] = ok
    return suits, missing, uq


def weapon_levels(weapon_param, ids):
    b, ds, hdr = csvb.parse(weapon_param)
    by = {d["name"]: d for d in ds}
    lv = collections.defaultdict(list)
    for r in csvb.rows(b, hdr, by["LEVEL"]):
        if r[1] >= 2 and 2000 < r[13] < 3000 and (r[13], r[14], r[15]) <= RELEASED_BY:
            lv[r[0]].append(r[1])
    return {i: sorted(lv[i]) for i in ids if lv.get(i)}


def main(argv):
    sys.stdout.reconfigure(encoding="utf-8")
    unit_param, jp_lang, wiki_path, gacha_json = argv[:4]
    suits, missing, uq = build(unit_param, jp_lang, wiki_path)
    g = json.load(open(gacha_json, encoding="utf-8"))
    for k in ("pool", "unitMax", "weaponMax", "unitLevels", "tiers"):
        g.pop(k, None)
    g["suits"] = [[i, v] for i, v in sorted(suits.items())]
    weapons = weapon_levels(argv[4], g.get("weapons", []))
    g["weaponPool"] = [[i, v] for i, v in sorted(weapons.items())]
    with open(gacha_json, "w", encoding="utf-8") as f:
        json.dump(g, f, ensure_ascii=False, separators=(",", ":"))
    print(f"{len(suits)} suits, {sum(len(v) for v in suits.values())} suit levels; {len(weapons)} weapons (of {len(g.get('weapons', []))})")
    if len(argv) > 5:
        us = lang(argv[5])
        print("sample:", [(us.get("$ms_" + uq[i][1]), v) for i, v in list(sorted(suits.items()))[:8]])
    print("wiki names not in this client:", missing)


if __name__ == "__main__":
    main(sys.argv[1:])
