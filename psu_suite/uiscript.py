"""uiscript.py - the game's menu screens: read, change and write them.

The out-of-battle menus are data: ui/json2data/all_ui_ingame_json.fpk holds screenNNNN.json (each screen's windows:
their parameters, models, cursors and texts) and ui/lua/all_ui_ingame_lua.fpk holds windowNNNN.lua (each window's
script, plain Lua 5.3 source run by the game; it talks to the game through SYSTEM / PARAMETER / SEND / GAME calls and
moves between screens with SYSTEM("NEXTSCREEN", window, number or "SCREENnnnn")). Decoded 2026-12-11.

Both archives store every file encrypted: u32 (seed + 3), then the text XORed 32 bits at a time (little-endian) with
the outputs of a Mersenne Twister (mt19937) seeded with that seed. Texts are padded to whole 4-byte words (the game's
own: a "--Salt..." comment at the end of a script, leading spaces before a screen's JSON).

    python -m psu_suite.uiscript show window0078.lua      # print a script (or screenNNNN.json) as the game has it
    python -m psu_suite.uiscript dump <dir>               # every script and screen, decrypted, into <dir>

Changes this module makes (newweapons.deliver writes them through the launcher, the whole archives, as the game reads
them as a unit; both are loaded at start, so a change needs a game restart):
  lobby_shortcuts(entries)   the lobby menu (screen 1041, window 0078) gets one more item, "Facilities", whose pop-up
                             lists the given facilities; choosing one opens that facility's screen as if its counter
                             had been walked up to (the launcher's stub DLL runs the game's own facility opener for
                             these, so leaving the facility works as usual; without the stub the screen still opens).
"""
import copy
import json
import os
import struct
import sys

from . import animbank
from . import gamecpk as G

LUA_PACK = "ui/lua/all_ui_ingame_lua.fpk"
JSON_PACK = "ui/json2data/all_ui_ingame_json.fpk"


# ---------------------------------------------------------------- encryption
class _MT:
    """mt19937 (the standard 32-bit Mersenne Twister)."""

    def __init__(self, seed):
        mt = [seed & 0xFFFFFFFF]
        for i in range(1, 624):
            mt.append((0x6C078965 * (mt[-1] ^ (mt[-1] >> 30)) + i) & 0xFFFFFFFF)
        self.mt, self.i = mt, 624

    def next(self):
        mt = self.mt
        if self.i >= 624:
            for k in range(624):
                y = (mt[k] & 0x80000000) | (mt[(k + 1) % 624] & 0x7FFFFFFF)
                mt[k] = mt[(k + 397) % 624] ^ (y >> 1) ^ (0x9908B0DF if y & 1 else 0)
            self.i = 0
        y = mt[self.i]
        self.i += 1
        y ^= y >> 11
        y ^= (y << 7) & 0x9D2C5680
        y ^= (y << 15) & 0xEFC60000
        y ^= y >> 18
        return y


def _xor(words, seed):
    g = _MT(seed)
    return [w ^ g.next() for w in words]


def decrypt(b):
    """An archived file -> its text (bytes)."""
    n = len(b) // 4
    w = struct.unpack_from(f"<{n}I", b)
    return struct.pack(f"<{n - 1}I", *_xor(w[1:], (w[0] - 3) & 0xFFFFFFFF))


def encrypt(text, seed=0x5053550B):
    """Text (bytes, a whole number of 4-byte words) -> an archived file."""
    assert len(text) % 4 == 0, "pad the text to whole 4-byte words first"
    n = len(text) // 4
    w = struct.unpack(f"<{n}I", text)
    return struct.pack(f"<I{n}I", (seed + 3) & 0xFFFFFFFF, *_xor(w, seed))


def pad_lua(text):
    """A script padded the game's way: a comment at the end, to whole 16 bytes."""
    text = text.rstrip(b"\0")
    tail = b"\r\n--Salt"
    out = text + tail
    return out + b"P" * (-len(out) % 16)


def pad_json(text):
    """A screen padded the game's way: spaces in front, to (4 + length) a multiple of 16."""
    text = text.strip(b"\0").lstrip()
    return b" " * (-(len(text) + 4) % 16) + text


# ---------------------------------------------------------------- archives
def read_pack(path, idx=None):
    return animbank.fpk_read(G.read(path, idx=idx, overrides=False))


def write_pack(files):
    return animbank.fpk_write(files, keep_order=True)


def read_lua(name, pack=None):
    pack = pack if pack is not None else read_pack(LUA_PACK)
    return decrypt(pack[name])


def read_screen(number, pack=None):
    pack = pack if pack is not None else read_pack(JSON_PACK)
    return decrypt(pack[f"screen{number:04d}.json"])


def parse_screen(text):
    return json.loads(text.decode("utf-8").strip().rstrip("\0"))


def dump_screen(j):
    return json.dumps(j, ensure_ascii=False, indent=0).replace("\n", "\r\n").encode("utf-8")


# ---------------------------------------------------------------- lobby menu: Facilities
# facility pop-up items: label text key (the game's own lobby facility names), the screen the facility's counter
# opens (the exe's facility opener 0x140bb5ab0, by npc_param NPCTBL facility type; the stub hooks these)
FACILITIES = {
    "sortie": ("$uip_lobby_facility_09", 1016),     # Sortie Counter (facility 9)
    "supply": ("$uip_lobby_facility_08", 1059),     # Supply Counter (8)
    "clanTerminal": ("$uip_lobby_facility_12", 1128),  # Clan Terminal (12; the opener checks clan membership)
    "clanCamp": ("$uip_lobby_facility_07", 1001),   # Clan Camp (7)
    "hangar": ("$uip_lobby_facility_05", 1144),     # Hangar (5)
    "simulator": ("$uip_lobby_facility_13", 1158),  # Battle Simulator (13)
    "salon": ("$uip_lobby_facility_06", 1176),      # Beauty / Style Salon (6)
    "rewards": ("$uip_lobby_facility_02", 1029),    # Rewards Center (2)
}
HOME_SCREEN = "SCREEN1043"          # the base camp lobby: the only screen the Facilities item works over
MENU_SCREEN, MENU_WINDOW = 1041, "WINDOW0078"
MENU_LABEL = "$uip_teikeibun_g008"  # "Facilities" (a quick-chat category; exists in every language)
MENU_TYPE = 9                       # the menu's types 1-8 are MS, Pilot, Mission, Database, Store, Options, Save, Clan
SUB_FIRST = 6                       # pop-up item types 1-5 are the MS and Pilot pop-ups' items
LIST_LIFT = 70                      # how far the HARO button list moves up to fit a ninth button
POPUP_LOWEST = 8                    # a pop-up hangs on this button at the lowest (7 rows of 54 fit on screen)
HEADER_MENU = 30                    # outgame_param HEADER cursor numbers for screen 1041 (the game's use 0-22)


def header_rows(entries):
    """outgame_param HEADER rows the menu's new items show: [title, screen, cursor number, text key]."""
    rows = [["$uib_header_11", MENU_SCREEN, HEADER_MENU, MENU_LABEL]]
    for k, e in enumerate(entries):
        rows.append(["$uib_header_11", MENU_SCREEN, HEADER_MENU + 1 + k, FACILITIES[e][0]])
    return rows


def _sub(text, old, new, count=1):
    n = text.count(old)
    if n != count:
        raise ValueError(f"lobby menu script: expected {count} of {old!r}, found {n} (another game version?)")
    return text.replace(old, new)


def menu_lua(src, entries):
    """window0078.lua with the Facilities item. The game's script keys its pop-ups by cursor position (only the
    first two items have one); here they are keyed by item type so a ninth item can carry one too."""
    t = src.decode("utf-8").replace("\r\n", "\n")
    subs = list(range(SUB_FIRST, SUB_FIRST + len(entries)))
    screens = ",".join(f"[{SUB_FIRST + k}]={FACILITIES[e][1]}" for k, e in enumerate(entries))
    t = _sub(t, "local SUB_TYPE_LIST = {{1,2,3},{4,5},{},{},{},{},{},{}}",
             "local SUB_TYPE_LIST = {{1,2,3},{4,5},{},{},{},{},{},{},{" + ",".join(map(str, subs)) + "}}\n"
             "local FACILITY_SCREEN = {" + screens + "}")
    t = _sub(t, 'SEND("LOCATOR",window,"CT_SUB1","CT_CURSOR"..oldIndex,"l_popup_next")',
             f'SEND("LOCATOR",window,"CT_SUB1","CT_CURSOR"..((oldIndex > {POPUP_LOWEST}) and {POPUP_LOWEST} or oldIndex),'
             '"l_popup_next")')  # no math library: the game's scripts never use it
    t = _sub(t, "local HEADER_INDEX_LIST = {0,3,6,7,14,15,17,19}",
             f"local HEADER_INDEX_LIST = {{0,3,6,7,14,15,17,19,{HEADER_MENU}}}")
    t = _sub(t, "local HEADER_SUB_NUMBER_LIST = {1,2,21,22,23}",
             "local HEADER_SUB_NUMBER_LIST = {1,2,21,22,23,"
             + ",".join(str(HEADER_MENU + 1 + k) for k in range(len(entries))) + "}")
    t = _sub(t, "local MAX_SUB_INDEX = 3", f"local MAX_SUB_INDEX = {max(3, len(entries))}")
    t = _sub(t, "local TYPE_LIST = {{1,2,3,4,8,5,6,7},{1,2,3,4,5,6,7}}",
             f"local TYPE_LIST = {{{{1,2,3,4,8,5,6,7,{MENU_TYPE}}},{{1,2,3,4,5,6,7,{MENU_TYPE}}}}}")
    # the gray-out list has the game's 8 types only. Facilities is gray when Store (type 5) and Save (type 7) both are:
    # the game grays those two in a queue or a room, where a facility can't be left the way it came (user, 2026-12-11).
    # It is also gray when the menu was opened over anything but the base camp lobby (HOME_SCREEN), i.e. inside a
    # facility or one of its screens, so facilities can't be chained or looped (user, 2026-12-12)
    t = _sub(t, "local CheckKey,CheckKeySub,IsDisableX\n",
             "local CheckKey,CheckKeySub,IsDisableX\n"
             f"local haroOver = \"{HOME_SCREEN}\"\n"
             f"local IsGray = function(t) if (t > 8) then return haroOver ~= \"{HOME_SCREEN}\" or "
             "(PARAMETER(\"GETVALUE\",isgrayListObject,4) and PARAMETER(\"GETVALUE\",isgrayListObject,6)) end "
             "return PARAMETER(\"GETVALUE\",isgrayListObject,t - 1) end\n"
             "local SubTypes = function(index) return SUB_TYPE_LIST[typeList[index]] or {} end\n")
    t = _sub(t, 'local prevScreenName = SYSTEM("GETPREVSCREENNAME")\n',
             'local prevScreenName = SYSTEM("GETPREVSCREENNAME")\nharoOver = prevScreenName\n')
    t = _sub(t, 'PARAMETER("GETVALUE",isgrayListObject,typeList[cursorIndex] - 1)', "IsGray(typeList[cursorIndex])")
    t = _sub(t, 'PARAMETER("GETVALUE",isgrayListObject,typeList[oldIndex] - 1)', "IsGray(typeList[oldIndex])")
    t = _sub(t, 'PARAMETER("GETVALUE",isgrayListObject,typeList[i] - 1)', "IsGray(typeList[i])")
    # pop-ups by item type
    t = _sub(t, "if (#SUB_TYPE_LIST[typeList[oldIndex]] > 0) then", "if (#SubTypes(oldIndex) > 0) then")
    t = _sub(t, "SUB_TYPE_LIST[cursorIndex]", "SubTypes(cursorIndex)", count=t.count("SUB_TYPE_LIST[cursorIndex]"))
    t = _sub(t, '"TEXT"..cursorIndex..i', '"TEXT"..typeList[cursorIndex]..i', count=2)
    t = _sub(t, "if (cursorIndex == 1 and subCursorIndex == 2 and isGraySubList[2]) then",
             "if (typeList[cursorIndex] == 1 and subCursorIndex == 2 and isGraySubList[2]) then")
    t = _sub(t, "elseif (cursorIndex == 1 and subCursorIndex == 3 and isGraySubList[3]) then",
             "elseif (typeList[cursorIndex] == 1 and subCursorIndex == 3 and isGraySubList[3]) then")
    # a facility item: its screen. PREVSCREEN (where the menu was opened from: the lobby or a queue screen) is kept,
    # so the menu, back after the facility, closes to the right place
    t = _sub(t, "elseif (SubTypes(cursorIndex)[subCursorIndex] == 4) then\n"
                "SYSTEM(\"NEXTSCREEN\",window,\"SCREEN1022\")\n",
             "elseif (SubTypes(cursorIndex)[subCursorIndex] == 4) then\n"
             "SYSTEM(\"NEXTSCREEN\",window,\"SCREEN1022\")\n"
             "elseif (FACILITY_SCREEN[SubTypes(cursorIndex)[subCursorIndex]] ~= nil) then\n"
             "SYSTEM(\"NEXTSCREEN\",window,FACILITY_SCREEN[SubTypes(cursorIndex)[subCursorIndex]])\n"
             # ask once, then back to the pop-up: a facility that refuses (the clan terminal without a clan shows its
             # own message) leaves the menu usable instead of being asked for again every frame
             "step = 4\n")
    return pad_lua(t.replace("\n", "\r\n").encode("utf-8"))


def _ctrl(items, name):
    for i, it in enumerate(items):
        if it.get("CtrlName") == name:
            return i
    raise ValueError(f"lobby menu screen: no {name} (another game version?)")


def _renamed(item, old, new):
    it = copy.deepcopy(item)
    it["CtrlName"] = it["CtrlName"].replace(old, new)
    return it


def menu_screen(src, entries):
    """screen1041.json with a ninth menu button (CT_CURSOR9 + its two texts) and pop-up rows 4.. (CT_SUBn, its texts,
    CT_SUB_CURSORn), copies of the game's last ones, chained below them by their locators."""
    j = parse_screen(src)
    body = j[f"SCREEN{MENU_SCREEN}"]
    win = next(w for w in body if isinstance(w, dict) and MENU_WINDOW in w)[MENU_WINDOW]
    # every menu button's text list gets TEXT9, every pop-up text list TEXT9n
    for it in win:
        name = it.get("CtrlName", "")
        if it.get("Type") == "FONT" and name.startswith("CT_NORMAL1"):
            it["Text"] += [f"TEXT{MENU_TYPE}", MENU_LABEL]
        if it.get("Type") == "FONT" and name.startswith("CT_SUB_TEXT1"):
            for k, e in enumerate(entries):
                it["Text"] += [f"TEXT{MENU_TYPE}{k + 1}", FACILITIES[e][0]]
    # button 9 after button 8's texts
    at = _ctrl(win, "CT_NORMAL28") + 1
    new = [_renamed(win[_ctrl(win, "CT_CURSOR8")], "8", "9"), _renamed(win[_ctrl(win, "CT_NORMAL18")], "18", "19"),
           _renamed(win[_ctrl(win, "CT_NORMAL28")], "28", "29")]
    win[at:at] = new
    # pop-up rows after row 3
    at = _ctrl(win, "CT_SUB_CURSOR3") + 1
    rows = []
    for n in range(4, len(entries) + 1):
        rows += [_renamed(win[_ctrl(win, "CT_SUB3")], "3", str(n)),
                 _renamed(win[_ctrl(win, "CT_SUB_TEXT13")], "13", f"1{n}"),
                 _renamed(win[_ctrl(win, "CT_SUB_TEXT23")], "23", f"2{n}"),
                 _renamed(win[_ctrl(win, "CT_SUB_CURSOR3")], "3", str(n))]
    win[at:at] = rows
    # nine buttons where eight were: the list starts one row (70 units, ui_o_wide_menu l_next_button_menu) higher,
    # into the gap under the header, so button 9 lands where Save was instead of on the currency counters (button 1
    # hangs on ui_o_haro_menu_locator at y 322; a model's OffsetY is y-up and carries down the locator chain)
    win[_ctrl(win, "CT_CURSOR1")]["OffsetY"] = str(LIST_LIFT)
    for it in win:
        if it.get("Type") == "PARAMETER" and it.get("Name") == "CURSOR_INDEX" and "MinMaxS32" in it:
            it["MinMaxS32"] = [it["MinMaxS32"][0], "9"]
    return pad_json(dump_screen(j))


# ---------------------------------------------------------------- hangar: Mechanic Ticket boost cap
# The hangar's ticket window (WINDOW0288, in screens 1020 and 1030) lets a boost go up to TICKET_BOOST_MAX, which the
# exe sets to the smallest boost that fills the MS, capped by the enhance facility param's +0x4c (9, hard-coded in its
# loader; read only by rva 0x9aaac0, which the stub DLL makes return the cap from pmu/hangar_boost.txt). The screens
# clamp the window's values too: TICKET_BOOST_MAX 0-9, TICKET_INDEX_BOOST (boost + 1) 1-11, TICKET_INDEX (time
# tickets + boost + 1) 1-100. Found 2026-12-12.
HANGAR_SCREENS = (1020, 1030)
HANGAR_WINDOW = "WINDOW0288"
STOCK_BOOST_MAX = 9


def hangar_screen(src, boost_max):
    """screenNNNN.json with WINDOW0288's boost limits raised for a cap of boost_max."""
    j = parse_screen(src)
    limits = {"TICKET_BOOST_MAX": (0, boost_max), "TICKET_INDEX_BOOST": (1, boost_max + 2),
              "TICKET_INDEX": (1, max(100, boost_max + 100))}
    seen = set()

    def walk(o, win):
        if isinstance(o, dict):
            if win == HANGAR_WINDOW and o.get("Type") == "PARAMETER" and o.get("Name") in limits \
                    and "MinMaxS32" in o:
                lo, hi = limits[o["Name"]]
                o["MinMaxS32"] = [str(lo), str(hi)]
                seen.add(o["Name"])
            for k, v in o.items():
                walk(v, k if k.startswith("WINDOW") else win)
        elif isinstance(o, list):
            for x in o:
                walk(x, win)
    walk(j, None)
    if seen != set(limits):
        raise ValueError(f"hangar screen: {sorted(set(limits) - seen)} not found (another game version?)")
    return pad_json(dump_screen(j))


# ---------------------------------------------------------------- Sortie Counter: no group sortie in Quick Match
# The Sortie Counter's mode list (screen 1047, window0109.lua) offers "with friends" (Left: PRIVATESELECT, a private
# room the group fills and then matchmakes from, "Group Matchmake") only where IsEnableGroup() is true: match type 1
# (Quick), mode not 11, the slot's DISABLE_GROUP_LIST off. Rated never offers it (match type 2). no_quick_groups makes
# Quick the same. Found 2026-12-17; the details screen's "Invite Friend" line is only a label (SMPRM_BASE col 2).
GROUP_WINDOW = "window0109.lua"


def no_quick_groups(src):
    """window0109.lua whose IsEnableGroup() is always false: no private / group sortie from the mode list."""
    t = src.decode("utf-8").replace("\r\n", "\n")
    t = _sub(t, 'return ((PARAMETER("GETVALUE",matchTypeObject) == 1) and PARAMETER("GETVALUE",selModeIdObject,'
                'cursorIndex - 1) ~= 11 and not PARAMETER("GETVALUE",disableGroupListObject,cursorIndex - 1))',
             'return false')
    return pad_lua(t.replace("\n", "\r\n").encode("utf-8"))


def ui_packs(entries, boost_max=STOCK_BOOST_MAX, idx=None, quick_groups=True):
    """{game path: bytes} for the UI archives: the lobby menu's Facilities item (menu_lua / menu_screen), the
    hangar's boost limits (hangar_screen) and, with quick_groups False, no group sortie in Quick (no_quick_groups);
    only what is asked for."""
    bad = [e for e in entries if e not in FACILITIES]
    if bad:
        raise ValueError(f"lobbyShortcuts: unknown facilities {bad}; known: {', '.join(FACILITIES)}")
    out = {}
    if entries or not quick_groups:
        lua = read_pack(LUA_PACK, idx)
        if entries:
            name = f"window{MENU_WINDOW[-4:]}.lua"
            lua[name] = encrypt(menu_lua(decrypt(lua[name]), entries))
        if not quick_groups:
            lua[GROUP_WINDOW] = encrypt(no_quick_groups(decrypt(lua[GROUP_WINDOW])))
        out[f"{G.OVERRIDE}/{LUA_PACK}"] = write_pack(lua)
    if entries or boost_max > STOCK_BOOST_MAX:
        scr = read_pack(JSON_PACK, idx)
        if entries:
            sname = f"screen{MENU_SCREEN:04d}.json"
            scr[sname] = encrypt(menu_screen(decrypt(scr[sname]), entries))
        if boost_max > STOCK_BOOST_MAX:
            for n in HANGAR_SCREENS:
                sname = f"screen{n:04d}.json"
                scr[sname] = encrypt(hangar_screen(decrypt(scr[sname]), boost_max))
        out[f"{G.OVERRIDE}/{JSON_PACK}"] = write_pack(scr)
    return out


def lobby_shortcuts(entries, idx=None):
    """{game path: bytes} for the two archives with the lobby menu's Facilities item (see menu_lua / menu_screen)."""
    return ui_packs(entries, STOCK_BOOST_MAX, idx)


def main(argv):
    if argv[:1] == ["show"] and len(argv) == 2:
        pack = read_pack(LUA_PACK if argv[1].endswith(".lua") else JSON_PACK)
        sys.stdout.buffer.write(decrypt(pack[argv[1]]))
        return 0
    if argv[:1] == ["dump"] and len(argv) == 2:
        os.makedirs(argv[1], exist_ok=True)
        for p in (LUA_PACK, JSON_PACK):
            for n, b in read_pack(p).items():
                open(os.path.join(argv[1], n), "wb").write(decrypt(b))
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
