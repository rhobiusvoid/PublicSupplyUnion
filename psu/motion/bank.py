"""Motion banks: unit/ms/cmn_anim/<bank>_anim.fpk, one per animation set (unit_view_param ユニットアニメ; ms_001
is shared by 27 suits). A bank holds <bank>_skel.bin, <bank>_has_anim.bin and the clips <name>_anim.bin.

<bank>_has_anim.bin is an inner FPK of its own layout: "FPK\\0", u32 0, u32 count, u32 entry start, u32 data start;
entries of 0x28: name[0x20], u32 offset, u32 size. One entry per clip (name without "_anim.bin"), 0x100 bytes: a
channel-mask byte per bone (0x02 rotation, 0x04 / 0x08 / 0x10 translation x / y / z). Names sorted, an unnamed
entry last. A clip without an entry here is not known to the game.
"""
import struct

from ..containers import fpk
from . import clip as C
from .skeleton import Skeleton


def bank_path(bank):
    return f"unit/ms/cmn_anim/{bank}_anim.fpk"


def is_clip(name):
    return name.endswith("_anim.bin") and not name.endswith("_has_anim.bin")


def clip_key(name):
    """'a0_walk_fa0_ll_anim.bin' -> 'a0_walk_fa0_ll' (the has_anim name)"""
    return name[:-len("_anim.bin")] if name.endswith("_anim.bin") else name


class Masks:
    """<bank>_has_anim.bin: [(clip key, 0x100 mask bytes)] in file order."""

    def __init__(self, entries):
        self.entries = list(entries)

    @classmethod
    def parse(cls, b):
        if b[:4] != b"FPK\0":
            raise ValueError("not a has_anim table")
        n, eo, do = struct.unpack_from("<III", b, 8)
        out = []
        for i in range(n):
            o = eo + i * 0x28
            name = bytes(b[o:o + 0x20]).split(b"\0")[0].decode()
            off, size = struct.unpack_from("<II", b, o + 0x20)
            out.append((name, bytes(b[do + off:do + off + size])))
        return cls(out)

    def to_bytes(self):
        eo = 0x14
        do = eo + 0x28 * len(self.entries)
        head, data = bytearray(b"FPK\0" + struct.pack("<IIII", 0, len(self.entries), eo, do)), bytearray()
        for name, d in self.entries:
            head += name.encode().ljust(0x20, b"\0") + struct.pack("<II", len(data) if d else 0, len(d))
            data += d
        return bytes(head + data)

    def get(self, key):
        return next((d for n, d in self.entries if n == key), None)

    def keys(self):
        return [n for n, _ in self.entries if n]

    def set(self, key, mask):
        for i, (n, _) in enumerate(self.entries):
            if n == key:
                self.entries[i] = (key, mask)
                return
        self.entries.append((key, mask))
        self._resort()

    def remove(self, key):
        self.entries = [e for e in self.entries if e[0] != key]

    def _resort(self):
        named = sorted((e for e in self.entries if e[0]), key=lambda e: e[0])
        self.entries = named + [e for e in self.entries if not e[0]]


class Bank:
    def __init__(self, name, pack):
        self.name = name
        self.pack = pack  # Fpk
        self.skel_name = next(n for n in pack.names() if n.endswith("_skel.bin"))
        self.mask_name = next(n for n in pack.names() if n.endswith("_has_anim.bin"))
        self.skeleton = Skeleton(pack[self.skel_name])
        self.masks = Masks.parse(pack[self.mask_name])

    @classmethod
    def parse(cls, name, b):
        return cls(name, fpk.read(b))

    @classmethod
    def from_game(cls, name, archive):
        return cls.parse(name, archive.read(bank_path(name)))

    def clip_names(self, prefix=""):
        return [n for n in self.pack.names() if is_clip(n) and n.startswith(prefix)]

    def clip(self, name):
        return C.read(self.pack[name])

    def set_clip(self, name, c, mask=None):
        """Store a clip (a Clip or bytes). mask: its has_anim mask; new clips need one."""
        self.pack[name] = c.to_bytes() if isinstance(c, C.Clip) else bytes(c)
        key = clip_key(name)
        if mask is not None:
            self.masks.set(key, mask)
        elif self.masks.get(key) is None:
            raise ValueError(f"{name}: a new clip needs a has_anim mask")

    def remove_clip(self, name):
        del self.pack[name]
        self.masks.remove(clip_key(name))

    def to_bytes(self):
        self.pack[self.mask_name] = self.masks.to_bytes()
        return self.pack.to_bytes()

    def rename(self, new):
        """A bank under a new name (its own <bank>_skel.bin / <bank>_has_anim.bin entries), e.g. so a unit can have
        its motions changed without touching the stock bank other suits share."""
        for old_entry in (self.skel_name, self.mask_name):
            new_entry = new + old_entry[len(self.name):]
            self.pack.rename(old_entry, new_entry)
        self.skel_name = new + self.skel_name[len(self.name):]
        self.mask_name = new + self.mask_name[len(self.name):]
        self.name = new

    def scale(self, factor):
        """Resize every motion for a suit `factor` times the size (a smaller or bigger suit on this bank): the
        skeleton's bind translations and every clip's translations (rest values, keys and slopes) are multiplied;
        rotations stay. Clips keep their own key data otherwise (a changed curve is appended). -> clips changed."""
        sk = self.skeleton
        for i in range(sk.n):
            sk.set_bind_translation(i, [v * factor for v in sk.bind_translation(i)])
        self.pack[self.skel_name] = sk.to_bytes()
        changed = 0
        for name in self.clip_names():
            c = self.clip(name)
            for t in c.tracks:
                r = t.rest
                r[3:6] = [v * factor for v in r[3:6]]
                t.rest = r
                for s in C.TRANSLATION:
                    keys = c.curve_keys(t, s)
                    if keys:
                        c.set_curve_keys(t, s, [(f, v * factor, m * factor) for f, v, m in keys],
                                         use_float=t.is_float(s))
            self.pack[name] = c.to_bytes()
            changed += 1
        return changed

    # ---------------------------------------------------------------- copying between banks
    def copy_from(self, src, names, rename=None, replace=False, keep_lengths=True, supersede=False):
        """Copy clips from Bank src, retargeted to this bank's skeleton. -> (copied, skipped) names.
        rename {source prefix: target prefix}; replace: overwrite clips this bank has; supersede: a copied clip
        also removes this bank's clip that differs from it only in the loop letter (last letter l / n), so the
        game cannot pick the old one (copying ground idles a?_base_fa0_ln over a space bank's _ll)."""
        copied, skipped = [], []
        for sn in names:
            n = next((t + sn[len(f):] for f, t in (rename or {}).items() if sn.startswith(f)), sn)
            if n in self.pack and not replace:
                skipped.append(n)
                continue
            c = C.retarget(src.clip(sn), src.skeleton, self.skeleton, keep_lengths)
            key, skey = clip_key(n), clip_key(sn)
            if supersede and len(key) > 3 and key[-3] == "_" and key[-2] in "ul" and key[-1] in "ln":
                other = key[:-1] + ("n" if key[-1] == "l" else "l") + "_anim.bin"
                if other in self.pack and other not in copied:
                    self.remove_clip(other)
            # the mask: the one this bank uses for a clip that shares the source clip's mask
            smask = src.masks.get(skey)
            twin = next((k for k in src.masks.keys() if k != key and src.masks.get(k) == smask
                         and self.masks.get(k) is not None), None)
            mask = self.masks.get(twin) if twin else (self.masks.get(key) or self.masks.entries[0][1])
            self.set_clip(n, c, mask)
            copied.append(n)
        return copied, skipped
