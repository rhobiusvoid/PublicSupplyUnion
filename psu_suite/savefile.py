"""savefile.py - read and edit a game save.bin (the blob tus/load hands to the client; data/<SteamID>/save.bin).

Layout (all little-endian):
  0x000  u8 2, u8 0xc9, 3 x 0, then the pilot name (NUL-padded)
  0x05d  save time: 01 00, month, day, hour, minute, second ... (JST)
  ls-8   u32 0xc9, u32 ls2b block size = 32 + compressed size + 128 (ls = 0x1aa in a full save)
  0x1aa  "ls2b" header (32 bytes): u32 version 1, u32 checksum = CRC-32 (zlib) of the compressed data + the 128-byte icag block, u32 header size 32,
         u32 compressed size, u32 trailer size 128, u32 inflated size (0x280000), u32 0
  0x1ca  zlib stream (the save struct, 2,621,440 bytes inflated)
  end    "icag" trailer (24 bytes, its u32 at +8 is the same in every save) + zeros: file length = align4(zlib end + 129)

Inflated struct (2,621,440 bytes). Dates are 8 bytes: u16 year, u8 month, day, hour, minute, second, 0x80 (JST).
  0x010 date  last save                  0x020 date  pilot created          0x028 date  (later than 0x010; last write?)
  0x094 u32   ? (86.9M, total DP earned?) 0x098 u32   DP                     0x09c/0x0a0 u32 ? (14.0M/13.4M)
  0x0f0 u32   accumulated free tokens    0x0f4 u32   free tokens
  0x0f8 u32   accumulated paid tokens    0x0fc u32   paid tokens
  0x108 u32   accumulated RT             0x10c u32   RT (recycle tickets)
  0x128 u32   total gacha draws (+10 per 10-pull)
  0x1f4 u32   EX Coins acquired        0x1f8 u32   EX Coins               0x1fc u32 EX Tickets acquired
  0x200 u32   EX Tickets                 0x20c 6 x u32 Expansion Facility engineers rolled today (once per daily reset);
              order 1 General, 2 Skilled, 3 Leona, 4 Mid-level, 5 Veteran, 6 Elite (atwiki pages/1354)
  0x240 u32   MS count, then 0x244: MS records, 0x114 bytes each (capacity 3474):
        +0 u32 unit id (= row of unit_param UNIQUE, e.g. 82 m2t_00 Mk-II Titans)  +4 u8 level  +5 u8 tag (0 none, 1-3)
        +8 u32 enhancement points  +0xc u32 sorties with this MS
        +0x10 + 0x48*set (3 loadout sets): +0 main weapon, +4 sub weapon (weapon table ids), +0x10 4 x u8 levels,
              +0x14 8 x u32 custom parts, +0x3c u8 x4, +0x44 bind bytes
        +0xe8 date obtained  +0xf0 u8 equipment set in use (0-2), +0xf2 u8 Expansion Skill slot open (10,000 DP + 50 EX Coins)
        +0x6 u8 custom part slots open as a bitmask (0x0f = 4, 0x1f = 5th open, 0x3f = 6th open; 150 / 300 kits of the suit's stars + DP by rarity)
        +0x108 u32 Expansion Skill id (e.g. 1039 -> 1040 = Custom Part Expansion [Attack] Lv4 -> Lv5 for 2 EX Tickets)
  0xea3ac u32 weapon count, then 16-byte records (u32 weapon id, u32 level, date), capacity ~7207
  0x106640 u32 custom part count, then 16-byte records (u32 part id, u32 level, date), capacity 320
  0x107a44 u32 owned count + bitset + 8-byte purchase dates per item: pilot clothing (bit 34 = the piece bought)
  0x10bb88 same for accessories
  0x10fcac same for markings, 0x1104d8 same for camo patterns
  0x110d04 u32 paint count, then 0x514-byte records: u32 unit id, u32 selected set (255 = default), colours (RGBA) + gloss floats
  Totals (HARO Database, confirmed 2026-12-06): 0x018/0x01c total/successive login days, 0x094 total DP acquired,
        0x0a0 total EXP acquired (= rank EXP; the rank comes from it, see RANK_STEPS), 0x0a4 total sorties, 0x100 times praised, 0x108 total RT acquired,
        0x1d75e4 Mechanic Tickets 1-5 star acquired (5 x u32), 0x1dcef4 Modification Kits 1-5 star acquired, 0x1dcf0c owned now (5 x u32 each),
        0x1ce50c Premium Medals bronze/silver/gold/platinum
  Ratings: 0x1d79e6 u16 ground, 0x1d79e8 space; bests 0x1d79f6 / 0x1d79f8, best dates 0x1d7a0c / 0x1d7a14
  Pilot record: 0x1c8928 completed daily/limited/promotion/monthly missions (stride 8); 0x1c8958 sorties per game mode
        (Quick, Rated, Ranked, Clan, Custom); 0x1c8998 sorties per rule (Basic, ACE, ?, Target Shuffling, Simple, Mix Up,
        Brawl, Duel, Situation); 0x1c89bc sorties per cost index (Unlimited, 200, 300, 400, 500, 600, 700, 250, 350,
        450, 550, 650, 750); 0x1c89f4 map count + map ids; 0x224f68 lifetime per-map sorties (ids, counts at +0x100)
  Per-rule blocks (0x414 each, Basic 0x1c8ad8, ACE 0x1c8eec): sorties, wins, last 5, per-cost sorties/wins, rival wins,
        then 0x30-byte stat records (f32 average, last 5, best, best date) from +0xf4
  0x084 / 0x088 MS record index registered for ground / space sortie
  0x1cd4e4 Simple Chat: 4 lists (CHAT1-3, SIGNAL) x 16 u8 message ids
  0x224ed0 6 x u32 Expansion Facility engineer lifetime uses; 0x224f10 u32 roll state (0 none, 1 rolled, 2 waiting
        keep/replace), 0x224f14 u32 rolled skill id, 0x224f18 u32 previous skill id, 0x224f34 u32 target unit id,
        0x224f3c u32 last engineer (1-6), 0x224f40 u32 its EX Coin cost (100/100/75/50/50/25 seen); cleared after a Lv up
        (kept until then so a crash mid-roll keeps the result)
  0x1de43c Badge Challenge favorites: 3 x 0x740 slots, u32 MS record index (-1 empty) then its badge progress (?)
  0x1d75e4 Mechanic Tickets acquired 1-5 star, 0x1d75fc Mechanic Tickets owned now 1-5 star (5 x u32 each)
  0x1d7628 hangar slots, 16 x 0x30: u32 MS record index (-1 = empty), u32 1 or 2 (Great Success), u32 points (100 / 200), u32 0, start date,
        end date (70 h later). Slot 0/1 = Hangar 1/2, 3/4/5 = Silver/Gold/Platinum Medal (2 = an unreleased Bronze Medal hangar), 6+ = the
        login-bonus and campaign hangars
  0x1a1448 communication list: 12 categories x 200 u32 message ids (-1 = empty), stride 0x320
  0x19ff28 reward history: the last 50 rewards received (0x48 records like the reward box)
  0x19a8f0 116 x u32 mission state (ffff + state)
  0x19aac0 u32 reward box count, 0x19aac8 72-byte reward box records (see srv/savebox.go)
  0x1a1128 6 lists of 200 u32 unit ids (-1 = empty), meaning unknown
  0x1e1e40.. mission progress blocks (0x2bc each, dated)
  0x1f1ed4 paint, table 2: u32 count, then 0x514 records like table 1 (table 1 holds 434; new MS get a record here)

Usage:
  python savefile.py info  <save.bin>
  python savefile.py units <save.bin> [UNIQUE.csv from unit_param]
  python savefile.py set   <save.bin> <out.bin> field=value ... [--keep-checksum]
       fields: dp, rt, free_tokens, paid_tokens, accum_*, gacha_draws, or 0xOFFSET:u32 / 0xOFFSET:u16 / 0xOFFSET:u8
Edit the save only while the player is offline (the next tus/save overwrites it), and keep the original.
The game also checks the inflated size (at most 0x280400) and validates the icag block (kept unchanged here).
--keep-checksum writes the old checksum (the game then reports the save as corrupted; for testing only).
"""
import struct, sys, zlib

FIELDS = {"dp": (0x98, "<I"),
          "accum_free_tokens": (0xF0, "<I"), "free_tokens": (0xF4, "<I"),
          "accum_paid_tokens": (0xF8, "<I"), "paid_tokens": (0xFC, "<I"),
          "accum_rt": (0x108, "<I"), "rt": (0x10C, "<I"), "gacha_draws": (0x128, "<I")}
UNITS, UNIT_SIZE, UNIT_CAP = 0x240, 0x114, 3474
TABLES = {"ms": 0x240, "weapons": 0xEA3AC, "custom parts": 0x106640, "pilot clothing": 0x107A44,
          "markings": 0x10FCAC, "camo patterns": 0x1104D8, "paint records": 0x110D04, "reward box items": 0x19AAC0}
FMT = {"u32": "<I", "u16": "<H", "u8": "<B", "i32": "<i"}


# Pilot rank from total EXP (0x0a0): EXP to go up one level, per rank (atwiki "昇格必要EXP", pages/649; the client
# computes the rank, the save keeps only the EXP). Lt General 16 = 13,403,725 + 82,668 matched the owner's save.
RANK_STEPS = [
    ("Private 2nd Class", [350, 350, 350, 350, 350, 650, 650, 650, 650, 1000]),
    ("Private 1st Class", [1350, 1350, 1350, 1350, 1650, 1650, 2000, 2000, 2000, 2350]),
    ("Lance Corporal", [2700, 3000, 3000, 3350, 3700, 3700, 4000, 4000, 4350, 4700]),
    ("Corporal", [5000, 5350, 5700, 5700, 6000, 6000, 6350, 6350, 6350, 6700, 7000, 7000, 7350, 7350, 8350]),
    ("Sergeant", [8700, 9050, 9050, 9050, 9350, 9350, 9700, 10050, 10050, 10350, 10700, 10700, 11050, 11350, 12350]),
    ("Master Sergeant", [12700, 13050, 13400, 13400, 13700, 13700, 14050, 14050, 14400, 14700, 15050, 15400, 15400,
                         15700, 17050]),
    ("Ensign", [17050, 17050, 17400, 17400, 17400, 17700, 17700, 17700, 17700, 18050, 18050, 18050, 18400, 18400, 18750,
                18750, 19050, 19050, 19400, 20050]),
    ("Lieutenant", [20050, 20050, 20050, 20400, 20400, 20750, 21050, 21050, 21400, 21750, 21750, 22050, 22050, 22400,
                    22400, 22750, 23050, 23050, 23400, 27750]),
    ("Captain", [28400, 29100, 29750, 30450, 31100, 32100, 33100, 34100, 35100, 36100, 37100, 38450, 39800, 41150, 42450,
                 43800, 45150, 46500, 47800, 51500]),
    ("Major", [51500, 51500, 51850, 51850, 52150, 52500, 52500, 52850, 52850, 53150, 53150, 53500, 53500, 53850, 54150,
               54150, 54500, 54500, 54850, 54850, 55200, 55200, 55500, 55850, 59500]),
    ("Lt Colonel", [60200, 60850, 61200, 61850, 62200, 62850, 63550, 64200, 64900, 65550, 66550, 67200, 68200, 68900,
                    69900, 70550, 71250, 72250, 72900, 73900, 74550, 75600, 76900, 78250, 83250]),
    ("Colonel", [83250, 83600, 83950, 83950, 84250, 84250, 84600, 85250, 85600, 85950, 86300, 86300, 86600, 86600, 86950,
                 86950, 87300, 87300, 87600, 87950, 87950, 88300, 88600, 88600, 88600]),
    ("Major General", [124875, 125400, 125925, 125925, 126375, 126375, 126900, 127875, 128400, 128925, 129450, 129450,
                       129900, 129900, 130425, 130425, 130950, 130950, 131400, 131925, 131925, 132450, 132900, 132900,
                       132900]),
    ("Lt General", [187313, 188100, 188887, 188888, 189562, 189563, 190350, 191812, 192600, 193388, 194175, 194175,
                    194850, 194850, 195637, 195638, 196425, 196425, 197100, 197887, 197888, 198675, 199350, 199350,
                    199350]),
    ("General", [280969, 282150, 283331, 283331]),  # the wiki lists only General 1-4
]


def rank(exp):
    """(rank name, level, EXP into the level, EXP to the next level or None) for a total EXP."""
    for name, steps in RANK_STEPS:
        for lv, need in enumerate(steps, 1):
            if exp < need:
                return name, lv, exp, need
            exp -= need
    return "General", len(RANK_STEPS[-1][1]) + 1, exp, None


class Save:
    def __init__(self, raw):
        self.raw = raw
        self.ls = raw.find(b"ls2b")
        assert self.ls > 0 and raw[self.ls - 8:self.ls - 4] == raw[1:2] + b"\0\0\0", "not a game save (no ls2b block)"
        (self.ver, self.chk, self.hs, self.cs, self.ts, self.isz, self.zero) = struct.unpack_from("<7I", raw, self.ls + 4)
        self.pre = raw[:self.ls]
        self.hdr = raw[self.ls:self.ls + self.hs]
        self.comp = raw[self.ls + self.hs:self.ls + self.hs + self.cs]
        self.tail = raw[self.ls + self.hs + self.cs:]
        self.data = bytearray(zlib.decompress(self.comp))
        assert len(self.data) == self.isz and self.tail[:4] == b"icag", "sizes do not add up"
        assert self.tail == self.trailer(self.ls + self.hs + self.cs), "unexpected trailer"

    def trailer(self, zend):
        # "icag" block, zero-padded so the file length is a multiple of 4 and at least 129 bytes follow the zlib data
        core = self.tail[:24]
        n = -(-(zend + 129) // 4) * 4 - zend
        return core + b"\0" * (n - len(core))

    def valid(self):
        return zlib.crc32(self.comp + self.tail[:self.ts]) == self.chk

    def pilot(self):
        return self.raw[5:45].split(b"\0")[0].decode("utf-8", "replace")

    def saved_at(self):
        b = self.raw[0x5d:0x64]
        return "%02d-%02d %02d:%02d:%02d JST" % (b[2], b[3], b[4], b[5], b[6])

    def pack(self, keep_checksum=False):
        comp = zlib.compress(bytes(self.data), 9)
        hdr = bytearray(self.hdr)
        struct.pack_into("<I", hdr, 16, len(comp))
        pre = bytearray(self.pre)
        tail = self.trailer(len(pre) + len(hdr) + len(comp))
        if not keep_checksum:  # CRC-32 of the compressed data + the 128-byte icag block (exe 0x140a225ab -> 0x141042430)
            struct.pack_into("<I", hdr, 8, zlib.crc32(comp + tail[:self.ts]))
        body = bytes(hdr) + comp + tail
        struct.pack_into("<I", pre, self.ls - 4, len(hdr) + len(comp) + self.ts)   # ls2b header + data + trailer size
        return bytes(pre) + body


def get(s, off, fmt):
    return struct.unpack_from(fmt, s.data, off)[0]


def main(argv):
    if len(argv) >= 2 and argv[0] == "info":
        s = Save(open(argv[1], "rb").read())
        print(f"pilot {s.pilot()}  saved {s.saved_at()}  ls2b v{s.ver} checksum {s.chk:#010x} ({'ok' if s.valid() else 'BAD'})  "
              f"compressed {s.cs}  inflated {s.isz}")
        name, lv, into, need = rank(get(s, 0xA0, "<I"))
        print(f"  {'rank':18} {name} Lv{lv} ({into:,} / {need:,} EXP)" if need else f"  {'rank':18} {name} Lv{lv}+")
        for k, (o, f) in FIELDS.items():
            print(f"  {k:18} {get(s, o, f)}")
        for k, o in TABLES.items():
            print(f"  {k:18} {get(s, o, '<I')}")
        return 0
    if len(argv) >= 2 and argv[0] == "units":
        # python savefile.py units <save.bin> [unit_param UNIQUE.csv]: id, code, level, tag, date obtained
        s = Save(open(argv[1], "rb").read())
        codes = {}
        if len(argv) >= 3:
            import csv
            codes = {i - 1: r[0] for i, r in enumerate(csv.reader(open(argv[2], encoding="utf-8"))) if i}
        for k in range(get(s, UNITS, "<I")):
            r = UNITS + 4 + UNIT_SIZE * k
            uid, lv, tag = get(s, r, "<I"), s.data[r + 4], s.data[r + 5]
            y, mo, d, h, mi, se = struct.unpack_from("<H5B", s.data, r + 0xE8)
            print(f"{k:5} {uid:4} {codes.get(uid, ''):8} lv{lv} tag{tag}  {y}-{mo:02}-{d:02} {h:02}:{mi:02}:{se:02}")
        return 0
    if len(argv) >= 3 and argv[0] == "set":
        s = Save(open(argv[1], "rb").read())
        for a in argv[3:]:
            if a == "--keep-checksum":
                continue
            k, v = a.split("=", 1)
            if k in FIELDS:
                o, f = FIELDS[k]
            else:
                o, t = k.split(":")
                o, f = int(o, 0), FMT[t]
            before = get(s, o, f)
            struct.pack_into(f, s.data, o, int(v, 0))
            print(f"{k}: {before} -> {int(v, 0)}")
        keep = "--keep-checksum" in argv
        out = s.pack(keep_checksum=keep)
        check = Save(out)
        assert check.data == s.data and (keep or check.valid())
        open(argv[2], "wb").write(out)
        print(f"wrote {argv[2]} ({len(out)} bytes; checksum {check.chk:#010x})")
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
