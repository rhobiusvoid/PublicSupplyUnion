"""fcmdtool.py - a suit model's effect command file (unit/ms/<model>/<model>_fcmd.fcmd): read, change, write.

What the file does: for every body motion clip of the suit, the commands to run at given frames (effects, sounds,
bones to attach them to, offsets...). The game finds the commands by the clip's name, so a motion copied from another
suit plays THIS suit's commands for that name (the Scopedog's renamed Dozle swings drew the Zaku's heat hawk trails;
only sounds/effects: the Delta Kai's Blast Bolt clips fire nothing here; its second hit is code:
weapon アクション saber_burst_bolt looks up the weapon NAMED at_dkg_04_00 (at_dkg_05_00 when transformed) in the
suit's loadout, game exe 0x140f0f200; missing = slot 0 fires, e.g. a runaway main gun). Decoded 2026-12-08.

Format (CSVB v4.3, the param-table container, used as a command store):
  0x00 "CSVBv4.3", u32 table count, u32 type array, u32 string pool, u32 signature region, u32 command entries,
       u32 0x30 (descriptors), 16 zero bytes
  0x30 descriptors, 40 bytes each: name[16] (the clip, or f_* shared sub-lists), u32 3, u32 rows, u32 16 (stride),
       u32 2 (columns), u32 8*index (into the type array), u32 rows offset. Tables lie back to back in this order.
  rows, 16 bytes each: u64 offset of the row's command entry (from the entries region), u64 command id
  type array (16-aligned): u32 2, 2 per table (two int columns), padded to 16
  string pool: starts with 4 zero bytes; strings NUL-terminated, 4-aligned; padded to 16
  signature region: 640 bytes, identical in every suit's file (kept as is)
  command entries, in row order: f32 frame, then parameters. 16 bytes, or 8 for ids 34/35/44/45/54/55/94/95.
       String parameters are offsets into the pool (STRING_SLOTS, found over 65 suits: never anything else there).
Command ids seen: 0 label (e.g. 斬撃 "slash"), 10 bone ("Spine1"), 12/13/14 scale/rotation/position (3 floats),
50 sound ("SE_MS_WHOOSH"), 91 effect ("Walk_10E"), 110 run another table by name ("f_a0_stop_xg0"), 111 ?, 90 ?, 30/31 ?.

Copying a clip's commands from one suit's file to another (copy_tables): the entries come over with their strings
re-pointed into the target's pool (appended when missing), and tables they run (110/111 naming a table) come along when
the target has none of that name.
"""
import struct

MAGIC = b"CSVBv4.3"
HEADER = 0x30
SIG_LEN = 640
SHORT_IDS = {34, 35, 44, 45, 54, 55, 94, 95}  # 8-byte entries
STRING_SLOTS = {0: (8,), 10: (8,), 30: (8,), 31: (8,), 33: (8,), 38: (8,), 42: (4, 8), 44: (4,), 50: (8,), 51: (8,),
                53: (8,), 90: (8,), 91: (8,), 93: (8,), 110: (8,), 111: (8,)}
CALL_IDS = (110, 111)


def _align(n, a):
    return (n + a - 1) // a * a


class Fcmd:
    """tables: [(name, [[command id, entry bytes]])] in file order; pool: the string pool bytes; sig: 640 bytes."""

    def __init__(self, tables, pool, sig):
        self.tables, self.pool, self.sig = tables, bytearray(pool), sig
        self.index = {}
        for i, (n, _) in enumerate(tables):
            self.index.setdefault(n, i)

    # ---- strings
    def string(self, off):
        end = self.pool.index(0, off)
        return self.pool[off:end].decode("utf-8")

    def find_or_add(self, s):
        """Offset of s in the pool (an existing whole string, else appended, 4-aligned)."""
        enc = s.encode("utf-8") + b"\0"
        at = 0
        while True:
            at = self.pool.find(enc, at)
            if at < 0:
                break
            if at > 0 and self.pool[at - 1] == 0:
                return at
            at += 1
        while len(self.pool) % 4:
            self.pool.append(0)
        at = len(self.pool)
        self.pool += enc
        return at

    def strings_of(self, cid, ent):
        return {slot: self.string(struct.unpack_from("<I", ent, slot)[0]) for slot in STRING_SLOTS.get(cid, ())
                if slot < len(ent) and struct.unpack_from("<I", ent, slot)[0]}

    def calls(self, name):
        """Names of the tables a table runs (commands 110/111 naming a table of this file)."""
        out = []
        for cid, ent in self.tables[self.index[name]][1]:
            if cid in CALL_IDS:
                for s in self.strings_of(cid, ent).values():
                    if s in self.index and s not in out:
                        out.append(s)
        return out

    # ---- change
    def set_table(self, name, rows):
        if name in self.index:
            self.tables[self.index[name]] = (name, rows)
        else:
            if len(name.encode()) > 15:
                raise ValueError(f"fcmd table name too long: {name}")
            self.index[name] = len(self.tables)
            self.tables.append((name, rows))

    def drop_groups(self, labels, tables=None):
        """Remove command groups by label: a group is a label command (id 0, e.g. 斬撃 "slash") and the commands after
        it up to the next label (its bone, offsets and the effect itself). In all tables or only those whose name
        starts with one of `tables`. The Scopedog's pilebunker swings (Delta Kai clips renamed to letter d) ran the
        Zaku model's own d-swing slash trails. -> number of groups removed."""
        n = 0
        labels = set(labels)
        for i, (name, rows) in enumerate(self.tables):
            if tables and not name.startswith(tuple(tables)):
                continue
            keep, drop = [], False
            for row in rows:
                cid, ent = row
                if cid == 0:
                    drop = any(s in labels for s in self.strings_of(cid, ent).values())
                    n += drop
                if not drop:
                    keep.append(row)
            if len(keep) != len(rows):
                self.tables[i] = (name, keep)
        return n

    def add_group(self, table, label, bone, effect, cid=93, channel=5, pos=(0, 0, 0), rot=(0, 0, 0),
                  scale=(1, 1, 1), frame=0.0):
        """Append one effect group to a table, laid out like the game's own (a tank's track trail: label, bone,
        position 14, rotation 13 in degrees, scale 12, then the effect). cid 93 = a looping effect on `channel`,
        ended by the stop list the next clip runs (94 <channel>); 90 / 91 = one-shot effects."""
        if table not in self.index:
            raise KeyError(f"no table {table!r}")

        def ent(*parts):
            return (struct.pack("<f", frame) + b"".join(parts)).ljust(16, b"\0")

        def s(t):
            return struct.pack("<I", self.find_or_add(t))
        rows = [[0, ent(struct.pack("<I", 0), s(label))],
                [10, ent(struct.pack("<I", 0), s(bone))],
                [14, ent(struct.pack("<3f", *pos))],
                [13, ent(struct.pack("<3f", *rot))],
                [12, ent(struct.pack("<3f", *scale))],
                [cid, ent(struct.pack("<I", channel if cid == 93 else 0), s(effect))]]
        i = self.index[table]
        self.tables[i] = (table, list(self.tables[i][1]) + rows)

    def rename_strings(self, mapping, tables=None):
        """Point every string parameter equal to a key of mapping {old: new} at the new string (sounds, effects:
        a suit's own drive / step / landing sounds), in all tables or only those whose name starts with one of
        `tables`. Other files' strings are untouched (each suit has its own fcmd). -> number of commands changed."""
        n = 0
        for name, rows in self.tables:
            if tables and not name.startswith(tuple(tables)):
                continue
            for row in rows:
                cid, ent = row
                for slot, s in self.strings_of(cid, ent).items():
                    if s in mapping:
                        e = bytearray(ent)
                        struct.pack_into("<I", e, slot, self.find_or_add(mapping[s]))
                        row[1] = ent = bytes(e)
                        n += 1
        return n

    def copy_tables(self, src, names, rename=None, replace=True):
        """Copy tables `names` of Fcmd src into this one (rename {src name: new name}); tables they run come too when
        this file has none of that name. -> list of table names written."""
        rename = rename or {}
        done, todo = [], list(names)
        while todo:
            n = todo.pop(0)
            if n not in src.index or n in done:
                continue
            dst = rename.get(n, n)
            if dst in self.index and not replace and n not in names:
                continue
            rows = []
            for cid, ent in src.tables[src.index[n]][1]:
                ent = bytearray(ent)
                for slot, s in src.strings_of(cid, ent).items():
                    struct.pack_into("<I", ent, slot, self.find_or_add(s))
                rows.append([cid, bytes(ent)])
            self.set_table(dst, rows)
            done.append(n)
            for c in src.calls(n):
                if c not in self.index and c not in done:
                    todo.append(c)
        return [rename.get(n, n) for n in done]


def read(b):
    assert b[:8] == MAGIC, "not an fcmd (CSVB v4.3)"
    nt, toff, e1, e2, e3, doff = struct.unpack_from("<6I", b, 8)
    assert doff == HEADER and e3 - e2 == SIG_LEN, "unexpected fcmd layout"
    descs = []
    for i in range(nt):
        o = doff + 40 * i
        name = b[o:o + 16].split(b"\0")[0].decode("utf-8")
        typ, rows, stride, ncol, coloff, dataoff = struct.unpack_from("<6I", b, o + 16)
        assert (typ, stride, ncol, coloff) == (3, 16, 2, 8 * i), f"unexpected table {name}"
        descs.append((name, rows, dataoff))
    flat = []  # (table index, entry offset, command id); a name can occur twice (the first one wins at lookup)
    for t, (name, rows, dataoff) in enumerate(descs):
        for k in range(rows):
            off, cid = struct.unpack_from("<QQ", b, dataoff + 16 * k)
            flat.append((t, off, cid))
    tables = [(name, []) for name, _, _ in descs]
    for k, (t, off, cid) in enumerate(flat):
        end = flat[k + 1][1] if k + 1 < len(flat) else len(b) - e3
        tables[t][1].append([cid, b[e3 + off:e3 + end]])
    return Fcmd(tables, b[e1:e2], b[e2:e3])


def write(f):
    nt = len(f.tables)
    data, ents, pos = bytearray(), bytearray(), HEADER + 40 * nt
    descs = bytearray()
    for i, (name, rows) in enumerate(f.tables):
        descs += name.encode("utf-8").ljust(16, b"\0") + struct.pack("<6I", 3, len(rows), 16, 2, 8 * i, pos + len(data))
        for cid, ent in rows:
            data += struct.pack("<QQ", len(ents), cid)
            ents += ent
    toff = _align(pos + len(data), 16)
    pool = bytes(f.pool) + bytes(_align(len(f.pool), 16) - len(f.pool))
    e1 = _align(toff + 8 * nt, 16)
    e2 = e1 + len(pool)
    e3 = e2 + len(f.sig)
    head = MAGIC + struct.pack("<6I", nt, toff, e1, e2, e3, HEADER) + bytes(16)
    body = head + descs + data
    body += bytes(toff - len(body)) + struct.pack("<I", 2) * (2 * nt)
    body += bytes(e1 - len(body)) + pool + f.sig + ents
    return bytes(body)


if __name__ == "__main__":
    import sys
    from . import gamecpk as G
    idx = G.index()
    names = sys.argv[1:] or sorted(n for n in idx if n.startswith("unit/ms/") and n.endswith("_fcmd.fcmd"))
    bad = 0
    for n in names:
        b = G.read(n, idx=idx, overrides=False)
        if write(read(b)) != b:
            bad += 1
            print("differs:", n)
    print(f"{len(names)} files, {bad} not byte-identical")
