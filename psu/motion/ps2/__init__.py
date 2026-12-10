"""PS2 motion source: a PS2 game's motion pack (YANM clips in an .mpc) on the skeleton of one of its models (.ymp in
an .atp pack), read from the user's own disc extract. Used for the first custom unit (the Scopedog, from VOTOMS on
PS2); any game using these formats works with its own bone map.

    src = Ps2Source(pack="<extract>/at/000_0.atp", motions="<extract>/motion/at.mpc")   # VOTOMS's AT model
    retarget.convert(src, "B000/00A", "a0_walk_fa0", bank_files)
"""
from .. import retarget as R
from . import dip as V
from . import yanm as Y
from . import ymp as YM

# game bone <- VOTOMS AT bone (the Scopedog build rigs the same parts on these)
VOTOMS_AT_MAP = {
    "Hips": "AT_Bip", "Spine1": "AT_Spine",
    "LeftShoulder": "AT_L_Clavicle", "LeftArm": "AT_L_UpperArm", "LeftForeArm": "AT_L_Elbow", "LeftHand": "AT_L_Hand",
    "RightShoulder": "AT_R_Clavicle", "RightArm": "AT_R_UpperArm", "RightForeArm": "AT_R_Elbow",
    "RightHand": "AT_R_Hand",
    "LeftUpLeg": "AT_L_Thigh", "LeftLeg": "AT_L_Knee", "LeftFoot": "AT_L_Foot",
    "RightUpLeg": "AT_R_Thigh", "RightLeg": "AT_R_Knee", "RightFoot": "AT_R_Foot",
    "BackSkirt": "AT_WA_B", "LeftSideSkirt": "AT_WA_L", "RightSideSkirt": "AT_WA_R",
    "LeftFrontSkirt": "AT_WA_FL", "RightFrontSkirt": "AT_WA_FR"}
PS2_AXES = ((1, 0, 0), (0, -1, 0), (0, 0, -1))  # PS2 (y down, z back) -> game (y up, z forward)
VOTOMS_SCALE = 10.0 / 212.3  # PS2 cm -> game units (the Scopedog build: its hip height 212.3 cm = 10)


class Ps2Source(R.Source):
    def __init__(self, pack, motions, model="a000.ymp", bone_map=None, axes=PS2_AXES, unit_scale=VOTOMS_SCALE,
                 root_bone="AT_Bip"):
        p = dict(V.pac_entries(open(pack, "rb").read()))
        self.bones = YM.read(p[model])["bones"]  # (name, translation, rotation (radians), parent)
        self.names = [b[0] for b in self.bones]
        self.parents = [b[3] for b in self.bones]
        self.rest_local = [R.euler_zyx(b[2][:3]) for b in self.bones]
        self.rest_t = [list(b[1][:3]) for b in self.bones]
        self.by_hash = {Y.name_hash(n): i for i, n in enumerate(self.names)}
        self._clips = dict(V.mpc_entries(open(motions, "rb").read()))
        self.bone_map = dict(VOTOMS_AT_MAP if bone_map is None else bone_map)
        self.axes, self.unit_scale, self.root_bone = axes, unit_scale, root_bone
        self.rest_world = self.world({})

    def clips(self):
        return sorted(self._clips)

    def frames(self, clip):
        d = self._clips[clip]
        n = Y.length(d)
        return [self.world({self.by_hash[h]: R.qmat(q) for h, q in Y.pose(d, f).items() if h in self.by_hash})
                for f in range(n + 1)]

    def root_path(self, clip):
        """[(x, y, z)] per frame: the root's position (source units and axes), summed from its translation channel,
        which holds per-frame steps"""
        d = self._clips[clip]
        n = Y.length(d)
        _, recs = Y.records(d)
        rec = [r for r in recs if r[0] == Y.name_hash(self.root_bone)]
        pos, out = [0.0, 0.0, 0.0], [(0.0, 0.0, 0.0)]
        if rec and rec[0][2][0][1]:
            for k in Y.keys(d, *rec[0][2][0])[1:]:
                for _ in range(k[3]):
                    pos = [pos[i] + k[i] for i in range(3)]
                    out.append(tuple(pos))
        return (out + [out[-1]] * (n + 1))[:n + 1]
