"""Bone maps {game bone: source bone} for retargeting (psu.motion.retarget), with presets for common rigs and a guess.

The game's suits use HumanIK-style names: Hips, Spine, Spine1 (the chest: the shoulders hang from it), Neck, Head,
Left/Right Shoulder, Arm, ForeArm, Hand, UpLeg, Leg, Foot, ToeBase. Only these are retargeted; mechanical extras
(skirts, pipes, verniers) keep the template clip's motion unless mapped by hand.
"""
import re

BODY = ["Hips", "Spine", "Spine1", "Neck", "Head",
        "LeftShoulder", "LeftArm", "LeftForeArm", "LeftHand", "RightShoulder", "RightArm", "RightForeArm", "RightHand",
        "LeftUpLeg", "LeftLeg", "LeftFoot", "LeftToeBase", "RightUpLeg", "RightLeg", "RightFoot", "RightToeBase"]

# source names per game bone; the first name the source has wins
_CANDIDATES = {
    "Hips": ["Hips", "pelvis", "Pelvis", "Bip01 Pelvis", "Bip001 Pelvis", "hip", "root_pelvis", "AT_Bip"],
    "Spine": ["Spine", "spine_01", "Bip01 Spine", "Bip001 Spine", "LowerBack", "abdomen", "spine"],
    "Neck": ["Neck", "neck_01", "Bip01 Neck", "Bip001 Neck", "neck"],
    "Head": ["Head", "head", "Bip01 Head", "Bip001 Head"],
}
_SIDE = {  # game bone (without side) -> source patterns with {L} = Left/left/L/l/_l variants
    "Shoulder": ["{Side}Shoulder", "clavicle_{s}", "Bip01 {S} Clavicle", "Bip001 {S} Clavicle", "{s}Collar",
                 "{s}_clavicle", "AT_{S}_Clavicle"],
    "Arm": ["{Side}Arm", "upperarm_{s}", "Bip01 {S} UpperArm", "Bip001 {S} UpperArm", "{s}Shldr", "{s}_upperarm",
            "AT_{S}_UpperArm"],
    "ForeArm": ["{Side}ForeArm", "lowerarm_{s}", "Bip01 {S} Forearm", "Bip001 {S} Forearm", "{s}Forearm",
                "{s}_forearm", "AT_{S}_Elbow"],
    "Hand": ["{Side}Hand", "hand_{s}", "Bip01 {S} Hand", "Bip001 {S} Hand", "{s}Hand", "{s}_hand", "AT_{S}_Hand"],
    "UpLeg": ["{Side}UpLeg", "thigh_{s}", "Bip01 {S} Thigh", "Bip001 {S} Thigh", "{s}Thigh", "{s}_thigh",
              "AT_{S}_Thigh"],
    "Leg": ["{Side}Leg", "calf_{s}", "Bip01 {S} Calf", "Bip001 {S} Calf", "{s}Shin", "{s}_shin", "AT_{S}_Knee"],
    "Foot": ["{Side}Foot", "foot_{s}", "Bip01 {S} Foot", "Bip001 {S} Foot", "{s}Foot", "{s}_foot", "AT_{S}_Foot"],
    "ToeBase": ["{Side}ToeBase", "ball_{s}", "Bip01 {S} Toe0", "Bip001 {S} Toe0", "{s}_toe"],
}


def _strip(name):
    """'mixamorig:LeftArm' / 'Armature|LeftArm' -> 'LeftArm'"""
    return re.split(r"[:|]", name)[-1]


def guess(source_names, parents=None):
    """{game bone: source bone} for the bones found. With parents (source parent index per bone), the game's chest
    (Spine1) maps to the bone the source's left shoulder hangs from (Mixamo: Spine2), else to a source Spine1."""
    by = {}
    for n in source_names:
        by.setdefault(_strip(n), n)
        by.setdefault(_strip(n).lower(), n)
    out = {}

    def pick(game, cands):
        for c in cands:
            if c in by or c.lower() in by:
                out[game] = by.get(c, by.get(c.lower()))
                return

    for game, cands in _CANDIDATES.items():
        pick(game, cands)
    for side, s, S in (("Left", "l", "L"), ("Right", "r", "R")):
        for part, pats in _SIDE.items():
            pick(side + part, [p.format(Side=side, s=s, S=S, L=S) for p in pats])
    if parents is not None and "LeftShoulder" in out:
        i = list(source_names).index(out["LeftShoulder"])
        if parents[i] >= 0:
            out["Spine1"] = source_names[parents[i]]
    elif "Spine1" not in out:
        pick("Spine1", ["Spine1", "spine_03", "Bip01 Spine1", "Bip001 Spine1", "chest"])
    if out.get("Spine1") == out.get("Spine"):
        out.pop("Spine", None)
    return out
