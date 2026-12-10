"""Clip names in plain words.

<stance letter><mode digit>_<action>_<direction>_<half><loop>
  stance  the weapon's アニメカテゴリ (weapon_param): a = 0 ... x = 23 (x: melee weapons)
  mode    0 ground, 1 space (Scopedog lesson: a1_ is the SPACE set, not a second ground set)
  action  four letters, see ACTIONS (meanings marked "?" are guesses)
  direction  f / b / l / r / u / d (forward, back, left, right, up, down) + a variant letter + a number
  half    u upper body, l lower body (the game layers an upper over a lower clip)
  loop    l looping, n one-shot (our reading: the ground idle is _ln and still, the space idle _ll and bobbing)
The game never reports a missing clip: it silently plays another one. psu.check compares a bank with its donor.
"""
import re

ACTIONS = {
    "base": "idle", "walk": "walk", "run": "run", "dash": "boost dash", "jump": "jump / hover",
    "land": "landing", "strt": "start moving", "stop": "stop", "turn": "turn on the spot", "qtrn": "quick turn",
    "slip": "slide", "avid": "evasion (dodge roll)", "crch": "crouch", "pron": "prone", "flit": "flight?",
    "atck": "melee attack", "tckl": "tackle", "dfnd": "counter", "gurd": "guard (shield)", "grpl": "grapple",
    "shot": "shoot", "snip": "aim / snipe", "spat": "special attack?", "relo": "reload", "draw": "draw weapon",
    "chng": "switch weapon", "trns": "transform", "purg": "purge (armour off)", "awak": "awakening",
    "dmgl": "hit reaction (light?)", "dmgm": "hit reaction (medium?)", "dmgb": "blown back", "dmgx": "hit reaction?",
    "dmgr": "hit reaction?", "dmgd": "knocked down?", "dmgg": "hit reaction?", "dmgs": "stagger?", "dmg": "hit?",
    "stun": "stunned", "dead": "destroyed", "rest": "rest / kneel?", "clos": "close hatch?", "open": "open hatch",
    "win": "victory pose", "lose": "defeat pose", "pose": "pose", "sgnl": "signal (emote)", "ride": "ride (SFS)",
    "boss": "boss action",
}
DIRECTIONS = {"f": "forward", "b": "back", "l": "left", "r": "right", "u": "up", "d": "down"}
_RX = re.compile(r"^([a-x])(\d)_([a-z0-9]+)_(.+)_([ul])([ln])$")


def parse(name):
    """'a0_walk_fa0_ll_anim.bin' -> dict, or None for names that do not follow the pattern"""
    k = name[:-len("_anim.bin")] if name.endswith("_anim.bin") else name
    m = _RX.match(k)
    if not m:
        return None
    letter, mode, action, direction, half, loop = m.groups()
    return {"key": k, "base": k[:-3], "stance": letter, "category": ord(letter) - ord("a"),
            "space": mode == "1", "mode": int(mode), "action": action, "direction": direction,
            "upper": half == "u", "looping": loop == "l", "set": letter + mode}


def describe(name):
    p = parse(name)
    if not p:
        q = parse(name + "_un")  # a clip base (a0_walk_fa0): every half of it
        if not q:
            return name
        act = ACTIONS.get(q["action"], q["action"] + "?")
        d = q["direction"].lstrip("_")
        where = DIRECTIONS.get(d[:1], d[:1]) + (f" {d[1:]}" if len(d) > 1 else "")
        return f"{act}, {where}, {'space' if q['space'] else 'ground'}, stance {q['stance']}"
    act = ACTIONS.get(p["action"], p["action"] + "?")
    d = p["direction"].lstrip("_")
    where = DIRECTIONS.get(d[:1], d[:1]) + (f" {d[1:]}" if len(d) > 1 else "")
    return (f"{act}, {where}, {'space' if p['space'] else 'ground'}, stance {p['stance']}, "
            f"{'upper' if p['upper'] else 'lower'} body, {'looping' if p['looping'] else 'one-shot'}")
