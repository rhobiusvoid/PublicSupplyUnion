"""acbfile.py - research: read and write CRI @UTF tables (ACB sound banks; the same table format as the CPK
TOCs), the AFS2 archives (AWB) inside them, and the cue -> waveform chain, toward the Scopedog's own sounds
(VOTOMS PS2 sounds, tools/votoms_snd.py). Writes nothing into the game: callers deliver loose files.

    python tools/acbfile.py check <acb path in game.cpk, e.g. sound/se_action.acb>   (round-trip every table)
    python tools/acbfile.py cues <acb path> [filter]                                  (cue -> waveforms)

@UTF (big-endian): "@UTF", u32 size (from +8), then u16 version (1), u16 rows offset, u32 strings offset, u32 data
offset, u32 table-name offset (into strings), u16 column count, u16 row length, u32 row count (offsets from +8).
Column: u8 flags (high nibble storage: 0x10 zero, 0x30 constant (value follows), 0x50 per row; low nibble type:
0/1 u8/s8, 2/3 u16/s16, 4/5 u32/s32, 6/7 u64/s64, 8 float, 9 double, 0xa string (u32 offset), 0xb blob (u32
offset, u32 size, from the data area)), u32 name offset.
The game's sound banks (2026-12-09): sound/se_action.acb holds 849 cues (CueNameTable) over 651 waveforms, every one
HCA (EncodeType 2) in the memory AWB (Header AwbFile blob, AFS2), none streamed.
"""
import os
import struct
import sys
FMT = {0: ">B", 1: ">b", 2: ">H", 3: ">h", 4: ">I", 5: ">i", 6: ">Q", 7: ">q", 8: ">f", 9: ">d"}


class Table:
    """name, cols [(name, storage, type, constant)], rows [[value per column]] (values: int / float / str /
    bytes for blobs); per-row values of constant / zero columns are None."""

    def __init__(self, name, cols, rows, extra=None):
        self.name, self.cols, self.rows = name, cols, rows
        self.extra = extra or {}

    def col(self, name):
        return next(i for i, c in enumerate(self.cols) if c[0] == name)

    def get(self, r, name):
        i = self.col(name)
        c = self.cols[i]
        return c[3] if c[1] == 0x30 else (self.rows[r][i] if c[1] == 0x50 else None)

    def set(self, r, name, v):
        i = self.col(name)
        assert self.cols[i][1] == 0x50, f"{name} is not stored per row"
        self.rows[r][i] = v


def read_utf(buf, off=0):
    assert buf[off:off + 4] == b"@UTF", buf[off:off + 8]
    size = struct.unpack_from(">I", buf, off + 4)[0]
    base = off + 8
    ver, rows_off, str_off, data_off, name_off, ncols, rowlen, nrows = struct.unpack_from(">HHIIIHHI", buf, base)
    sbase, dbase = base + str_off, base + data_off

    def cstr(o):
        e = buf.index(b"\0", sbase + o)
        return buf[sbase + o:e].decode("utf-8", "surrogateescape")

    def val(p, typ):
        if typ in FMT:
            n = struct.calcsize(FMT[typ])
            return struct.unpack_from(FMT[typ], buf, p)[0], p + n
        if typ == 0xA:
            return cstr(struct.unpack_from(">I", buf, p)[0]), p + 4
        if typ == 0xB:
            o, s = struct.unpack_from(">II", buf, p)
            return bytes(buf[dbase + o:dbase + o + s]), p + 8
        raise ValueError(f"type {typ:#x}")

    p = base + 24
    cols = []
    for _ in range(ncols):
        flags = buf[p]
        noff = struct.unpack_from(">I", buf, p + 1)[0]
        p += 5
        const = None
        if flags & 0xF0 == 0x30:
            const, p = val(p, flags & 0x0F)
        cols.append((cstr(noff), flags & 0xF0, flags & 0x0F, const))
    rows = []
    for r in range(nrows):
        q = base + rows_off + r * rowlen
        row = []
        for _, stor, typ, _ in cols:
            if stor == 0x50:
                v, q = val(q, typ)
            else:
                v = None
            row.append(v)
        rows.append(row)
    return Table(cstr(name_off), cols, rows, {"version": ver, "size": size})


def to_bytes(t, align=1):
    """the whole table: "@UTF", u32 size, body, padded (nested tables to 4 bytes; an ACB's top table: align=32,
    which also aligns its data area and blobs to 32, as the game's banks are)"""
    body = write_utf(t, align)
    pad = (-(8 + len(body) + 1)) % align + 1 if align > 1 else (-(8 + len(body))) % 4  # align(end + 1), as blobs
    body += bytes(pad)
    return b"@UTF" + struct.pack(">I", len(body)) + body


def write_utf(t, align=1):
    """-> bytes. Strings: table name, column names, then values, each string once except that names are stored
    as met (the game's tables repeat a column name equal to the table name); blobs in the data area in order,
    empty blobs at offset 0."""
    strings = bytearray()
    soff = {}

    def s(x, dedup=False):  # the game's tables store every string where met
        o = len(strings)
        strings.extend(x.encode("utf-8", "surrogateescape") + b"\0")
        return o

    data = bytearray()

    def blob(b):
        if not b:
            return 0, 0
        if data and align > 1:  # the game's banks: next blob at align(end + 1), so a blob ending on a boundary
            data.extend(bytes((-(len(data) + 1)) % align + 1))  # is followed by a whole empty slot
        o = len(data)
        data.extend(b)
        return o, len(b)

    def enc(typ, v):
        if typ in FMT:
            return struct.pack(FMT[typ], v)
        if typ == 0xA:
            return struct.pack(">I", s(v))
        if typ == 0xB:
            return struct.pack(">II", *blob(v))
        raise ValueError(typ)

    name_off = s(t.name, dedup=False)
    colb = bytearray()
    for name, stor, typ, const in t.cols:
        colb += bytes([stor | typ]) + struct.pack(">I", s(name, dedup=False))
        if stor == 0x30:
            colb += enc(typ, const)
    rowb = bytearray()
    for row in t.rows:
        for (name, stor, typ, _), v in zip(t.cols, row):
            if stor == 0x50:
                rowb += enc(typ, v)
    nrows = len(t.rows)
    rowlen = len(rowb) // nrows if nrows else sum(_size(c[2]) for c in t.cols if c[1] == 0x50)
    rows_off = 24 + len(colb)
    str_off = rows_off + len(rowb)
    strings += bytes((-(8 + str_off + len(strings))) % align)
    data_off = str_off + len(strings)
    body =(struct.pack(">HHIIIHHI", t.extra.get("version", 1), rows_off, str_off, data_off, name_off, len(t.cols),
                        rowlen, nrows) + colb + rowb + strings + data)
    return body


def _size(typ):
    return struct.calcsize(FMT[typ]) if typ in FMT else (4 if typ == 0xA else 8)


def read_afs2(b):
    """AFS2 (AWB): "AFS2", u8 version, u8 offset size, u16 id size, u32 count, u16 alignment, u16 subkey, ids,
    then count + 1 offsets (each file starts at its offset rounded up to the alignment; the last = the end).
    -> {"head": (version, offset size, id size, alignment, subkey), "files": [(id, bytes)]}"""
    assert b[:4] == b"AFS2", b[:8]
    ver, osz, isz, n, align, key = struct.unpack_from("<BBHIHH", b, 4)
    p = 16
    ids = [int.from_bytes(b[p + isz * i:p + isz * (i + 1)], "little") for i in range(n)]
    p += isz * n
    offs = [int.from_bytes(b[p + osz * i:p + osz * (i + 1)], "little") for i in range(n + 1)]
    files = []
    for i in range(n):
        s = offs[i] + (-offs[i]) % align
        files.append((ids[i], bytes(b[s:offs[i + 1]])))
    return {"head": (ver, osz, isz, align, key), "files": files}


def write_afs2(a):
    ver, osz, isz, align, key = a["head"]
    files = a["files"]
    n = len(files)
    head = b"AFS2" + struct.pack("<BBHIHH", ver, osz, isz, n, align, key)
    head += b"".join(i.to_bytes(isz, "little") for i, _ in files)
    pos = len(head) + osz * (n + 1)
    offs, body = [], bytearray()
    for _, d in files:
        offs.append(pos)
        pad = (-pos) % align
        body += bytes(pad) + d
        pos += pad + len(d)
    offs.append(pos)
    return head + b"".join(o.to_bytes(osz, "little") for o in offs) + body


# ---------------------------------------------------------------- ADX (the game links "CRI ADX Decoder/PCx64
# Ver.1.00.08", so a waveform can be ADX, EncodeType 0, instead of HCA; untested in game)
def _adx_coefs(rate, cutoff=500):
    import math
    x = math.sqrt(2.0) - math.cos(2.0 * math.pi * cutoff / rate)
    y = math.sqrt(2.0) - 1.0
    z = (x - math.sqrt((x + y) * (x - y))) / y
    return int(math.floor(z * 8192)), int(math.floor(-(z * z) * 4096))


def adx_encode(channels, rate):
    """channels: [[s16 samples]] (same length) -> a standard ADX file (type 3, 18-byte frames of 32 samples,
    4 bits, 500 Hz prediction, no loop, end frame 0x8001)"""
    nch, n = len(channels), len(channels[0])
    c1, c2 = _adx_coefs(rate)
    data_off = 0x24  # copyright offset (header bytes before the data, after the first 4)
    head = struct.pack(">HHBBBBIIHBB", 0x8000, data_off, 3, 18, 4, nch, rate, n, 500, 3, 0)
    head += bytes(data_off + 4 - 6 - len(head)) + b"(c)CRI"
    hist = [[0, 0] for _ in range(nch)]
    body = bytearray()
    for f in range(0, n, 32):
        for ch in range(nch):
            src = channels[ch][f:f + 32]
            src = list(src) + [0] * (32 - len(src))
            h1, h2 = hist[ch]
            # scale from the unquantised residual, then quantise against the decoder's own history
            p1, p2, peak = h1, h2, 0
            for s in src:
                pred = (c1 * p1 + c2 * p2) >> 12
                peak = max(peak, abs(s - pred))
                p1, p2 = s, p1
            scale = max(1, min(0x1FFF, -(-peak // 7)))
            nib = []
            for s in src:
                pred = (c1 * h1 + c2 * h2) >> 12
                q = max(-8, min(7, int(round((s - pred) / scale))))
                out = max(-32768, min(32767, q * scale + pred))
                nib.append(q & 15)
                h1, h2 = out, h1
            hist[ch] = [h1, h2]
            body += struct.pack(">H", scale - 1) + bytes((nib[i] << 4) | nib[i + 1] for i in range(0, 32, 2))
    body += struct.pack(">HH", 0x8001, 0x000E) + bytes(14)
    return head + bytes(body)


def adx_decode(b):
    """-> (channels [[s16]], rate)"""
    assert b[0:2] == b"\x80\x00", b[:4]
    data_off, enc, bs, bits, nch, rate, n, cutoff = struct.unpack_from(">HBBBBIIH", b, 2)
    c1, c2 = _adx_coefs(rate, cutoff)
    p = data_off + 4
    out = [[] for _ in range(nch)]
    hist = [[0, 0] for _ in range(nch)]
    while len(out[0]) < n:
        for ch in range(nch):
            scale = (struct.unpack_from(">H", b, p)[0] & 0x1FFF) + 1
            h1, h2 = hist[ch]
            for k in range(32):
                v = b[p + 2 + k // 2]
                q = (v >> 4) if k % 2 == 0 else (v & 15)
                q = q - 16 if q > 7 else q
                s = max(-32768, min(32767, q * scale + ((c1 * h1 + c2 * h2) >> 12)))
                out[ch].append(s)
                h1, h2 = s, h1
            hist[ch] = [h1, h2]
            p += bs
    return [o[:n] for o in out], rate


# ---------------------------------------------------------------- HCA (what the game plays from memory)
# The in-memory sound effects play through CRI's HCA-MX mixer: HCA only, one rate (44100 Hz in se_action). An
# in-memory ADX waveform stays silent (tested 2026-12-09: the new cue on an existing HCA waveform played, the ADX
# ones did not). The HCA itself comes from VGAudioCli (github.com/Thealexbarney/VGAudio v2.2.1, downloaded with
# the user's go-ahead to tools/.cache/vgaudio, never committed): HCA 2.0, 128 bands, no encryption, like the game's.
HCA_RATE = 44100
VGAUDIO = os.path.join(__import__("psu_suite.workspace", fromlist=["x"]).TOOLS, ".cache", "vgaudio", "VGAudioCli.exe")


def resample(ch, rate, to=HCA_RATE, taps=16):
    """Windowed-sinc (Blackman) resampling of [[s16]] channels -> [[s16]]."""
    import math
    if rate == to:
        return ch
    ratio = to / rate
    cut = min(1.0, ratio)  # low-pass at the lower Nyquist
    out = []
    for c in ch:
        n = int(len(c) * ratio)
        r = []
        for i in range(n):
            x = i / ratio
            k0 = int(math.floor(x))
            acc = 0.0
            for k in range(k0 - taps + 1, k0 + taps + 1):
                if 0 <= k < len(c):
                    t = x - k
                    w = 0.42 + 0.5 * math.cos(math.pi * t / taps) + 0.08 * math.cos(2 * math.pi * t / taps)
                    sinc = 1.0 if t == 0 else math.sin(math.pi * cut * t) / (math.pi * cut * t)
                    acc += c[k] * cut * sinc * w
            r.append(max(-32768, min(32767, int(round(acc)))))
        out.append(r)
    return out


def write_wav(path, ch, rate):
    n = len(ch[0])
    data = struct.pack(f"<{n * len(ch)}h", *(ch[c][i] for i in range(n) for c in range(len(ch))))
    head = struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + len(data), b"WAVE", b"fmt ", 16, 1, len(ch), rate,
                       rate * 2 * len(ch), 2 * len(ch), 16, b"data", len(data))
    open(path, "wb").write(head + data)


def hca_encode(ch, rate):
    """[[s16]] at any rate -> (HCA bytes at HCA_RATE, sample count) via VGAudioCli."""
    import subprocess
    import tempfile
    if not os.path.exists(VGAUDIO):
        raise ValueError(f"New sounds need {VGAUDIO} (VGAudioCli v2.2.1, see acbfile.py)")
    ch = resample(ch, rate)
    with tempfile.TemporaryDirectory() as d:
        wav, hca = os.path.join(d, "in.wav"), os.path.join(d, "out.hca")
        write_wav(wav, ch, HCA_RATE)
        r = subprocess.run([VGAUDIO, "-c", wav, "-o", hca, "--no-loop"], capture_output=True, text=True)
        if r.returncode or not os.path.exists(hca):
            raise ValueError(f"VGAudioCli failed: {r.stdout[-300:]} {r.stderr[-300:]}")
        b = open(hca, "rb").read()
    return b, hca_samples(b)


def hca_samples(b):
    """Playable samples of an HCA file: frames x 1024 - encoder delay - padding (fmt chunk)."""
    p = b.index(b"fmt\x00")
    frames, delay, pad = struct.unpack_from(">IHH", b, p + 8)
    return frames * 1024 - delay - pad


def read_wav(path):
    """16-bit PCM WAV -> (channels [[s16]], rate)"""
    b = open(path, "rb").read()
    assert b[:4] == b"RIFF" and b[8:12] == b"WAVE", path
    p, fmt, data = 12, None, None
    while p + 8 <= len(b):
        cid, size = b[p:p + 4], struct.unpack_from("<I", b, p + 4)[0]
        if cid == b"fmt ":
            fmt = struct.unpack_from("<HHIIHH", b, p + 8)
        elif cid == b"data":
            data = b[p + 8:p + 8 + size]
        p += 8 + size + (size & 1)
    tag, nch, rate, _, _, bits = fmt
    assert tag == 1 and bits == 16, f"{path}: only 16-bit PCM"
    s = struct.unpack(f"<{len(data) // 2}h", data[:len(data) // 2 * 2])
    return [list(s[c::nch]) for c in range(nch)], rate


def commands(blob):
    """a command blob -> [(code, payload)]: u16 code, u8 size, payload (big-endian); code 0 ends it"""
    out, p = [], 0
    while p + 3 <= len(blob):
        code, size = struct.unpack_from(">HB", blob, p)
        out.append((code, blob[p + 3:p + 3 + size]))
        p += 3 + size
        if code == 0:
            break
    return out


class Bank:
    """an ACB with its tables parsed: .top, .t(name) -> Table, .cue_waveforms() -> {cue name: [waveform rows]}"""

    def __init__(self, data):
        self.top = read_utf(data)
        self._t = {}

    def t(self, name):
        if name not in self._t:
            v = self.top.rows[0][self.top.col(name)]
            self._t[name] = read_utf(v) if v else None
        return self._t[name]

    def synth_waveforms(self, s, seen=()):
        st = self.t("SynthTable")
        items = st.get(s, "ReferenceItems") or b""
        out = []
        for k in range(0, len(items) - 3, 4):
            typ, idx = struct.unpack_from(">HH", items, k)
            if typ == 1:
                out.append(idx)
            elif typ == 2 and idx not in seen:
                out += self.synth_waveforms(idx, seen + (s,))
            elif typ == 3:
                out += self.sequence_waveforms(idx)
        return out

    def sequence_waveforms(self, q):
        seq, tr, ev = self.t("SequenceTable"), self.t("TrackTable"), self.t("TrackEventTable")
        idx = seq.get(q, "TrackIndex") or b""
        out = []
        for k in range(0, len(idx) - 1, 2):
            track = struct.unpack_from(">H", idx, k)[0]
            e = tr.get(track, "EventIndex")
            if e is None or e == 0xFFFF:
                continue
            for code, pl in commands(ev.get(e, "Command") or b""):
                if code == 0x07D0 and len(pl) >= 4:  # note on: target type (2 = synth), index
                    typ, i = struct.unpack_from(">HH", pl)
                    if typ == 2:
                        out += self.synth_waveforms(i)
        return out

    def cue_waveforms(self):
        ct, cn = self.t("CueTable"), self.t("CueNameTable")
        out = {}
        for r in range(len(cn.rows)):
            name, ci = cn.get(r, "CueName"), cn.get(r, "CueIndex")
            rtype, ref = ct.get(ci, "ReferenceType"), ct.get(ci, "ReferenceIndex")
            if rtype == 3:
                out[name] = self.sequence_waveforms(ref)
            elif rtype == 2:
                out[name] = self.synth_waveforms(ref)
            elif rtype == 1:
                out[name] = [ref]
        return out


def per_row(t, name):
    """turn a constant (or zero) column into a per-row one, every row keeping the old value"""
    i = t.col(name)
    cname, stor, typ, const = t.cols[i]
    if stor == 0x50:
        return
    v = const if stor == 0x30 else (0 if typ in FMT else ("" if typ == 0xA else b""))
    t.cols[i] = (cname, 0x50, typ, None)
    for r in t.rows:
        r[i] = v


def _put(bank, name, table):
    bank.top.rows[0][bank.top.col(name)] = to_bytes(table)


def _copy_row(t, r):
    t.rows.append(list(t.rows[r]))
    return len(t.rows) - 1


MUTED = "_muted_"


def mute_cues(bank_bytes, names):
    """Silence cues by name: each listed cue (an exact name, or a name ending in * for every cue starting with the
    rest) is renamed _muted_<name> in the bank's CueNameTable, so a lookup by the old name finds nothing and plays
    nothing; the audio and every other cue stay as they are. -> (the whole bank, names muted)."""
    bank = Bank(bank_bytes)
    cn = bank.t("CueNameTable")
    col = cn.col("CueName")
    exact = {n for n in names if not n.endswith("*")}
    prefixes = tuple(n[:-1] for n in names if n.endswith("*"))
    done = []
    for row in cn.rows:
        name = row[col]
        if name in exact or (prefixes and name.startswith(prefixes)):
            row[col] = MUTED + name
            done.append(name)
    missing = sorted(exact - set(done))
    if missing:
        raise ValueError(f"muteCues: no cue {', '.join(missing[:5])} in the bank")
    _put(bank, "CueNameTable", cn)
    return to_bytes(bank.top, align=32), done


def add_cue(bank, new_name, from_cue, adx, rate, nsamples, nch=1, wave=None):
    """A new cue `new_name` that plays `adx` (an ADX file, adx_encode) the way `from_cue` plays its sound: the
    source cue's sequence -> first track -> its note-on synth are copied, the synth's items replaced by one new
    waveform (EncodeType 2 = HCA, in the memory AWB under a new id; `adx` is the encoded file, HCA since
    2026-12-09: in-memory ADX stays silent) or, with wave=, an existing waveform. Returns the new cue id."""
    ct, cn, seq, tr, ev, st, wt = (bank.t(n) for n in ("CueTable", "CueNameTable", "SequenceTable", "TrackTable",
                                                      "TrackEventTable", "SynthTable", "WaveformTable"))
    names = [cn.get(r, "CueName") for r in range(len(cn.rows))]
    assert new_name not in names, f"{new_name} exists"
    src = cn.get(names.index(from_cue), "CueIndex")
    assert ct.get(src, "ReferenceType") == 3, "only sequence cues"
    sq = ct.get(src, "ReferenceIndex")
    track = struct.unpack_from(">H", seq.get(sq, "TrackIndex"), 0)[0]
    e = tr.get(track, "EventIndex")
    cmd = ev.get(e, "Command")
    synth = next(struct.unpack_from(">HH", pl)[1] for code, pl in commands(cmd) if code == 0x07D0)
    wave0 = bank.synth_waveforms(synth)[0]
    if wave is not None:  # play an existing waveform (a test that the bank and the new cue load at all)
        w = wave
        nsamples, rate = wt.get(w, "NumSamples"), wt.get(w, "SamplingRate")
    else:
        w = _new_waveform(bank, wt, wave0, adx, rate, nsamples, nch)
    return _add_chain(bank, ct, cn, seq, tr, ev, st, wt, src, sq, track, e, cmd, synth, w, new_name, rate, nsamples)


def _new_waveform(bank, wt, wave0, adx, rate, nsamples, nch):
    awb = read_afs2(bank.top.rows[0][bank.top.col("AwbFile")])
    awb_id = max(i for i, _ in awb["files"]) + 1
    awb["files"].append((awb_id, adx))
    bank.top.rows[0][bank.top.col("AwbFile")] = write_afs2(awb)
    w = _copy_row(wt, wave0)
    # LoopFlag is kept from the source waveform: every game waveform has 1, one-shots too (0 was written before
    # 2026-12-09, when the new sounds were silent)
    for k, v in (("MemoryAwbId", awb_id), ("EncodeType", 2), ("Streaming", 0), ("NumChannels", nch),
                 ("SamplingRate", rate), ("NumSamples", nsamples)):
        if wt.get(w, k) != v:
            per_row(wt, k)  # e.g. EncodeType: a constant 2 (HCA) in the game's banks
            wt.set(w, k, v)
    return w


def _add_chain(bank, ct, cn, seq, tr, ev, st, wt, src, sq, track, e, cmd, synth, w, new_name, rate, nsamples):
    s = _copy_row(st, synth)
    st.set(s, "ReferenceItems", struct.pack(">HH", 1, w))
    # event: the source's commands with the note-on pointed at the new synth
    out = bytearray()
    for code, pl in commands(cmd):
        if code == 0x07D0:
            pl = struct.pack(">HH", 2, s) + pl[4:]
        out += struct.pack(">HB", code, len(pl)) + pl
    e2 = _copy_row(ev, e)
    ev.set(e2, "Command", bytes(out))
    t2 = _copy_row(tr, track)
    tr.set(t2, "EventIndex", e2)
    q2 = _copy_row(seq, sq)
    seq.set(q2, "TrackIndex", struct.pack(">H", t2))
    seq.set(q2, "NumTracks", 1)
    c2 = _copy_row(ct, src)
    cue_id = max(ct.get(r, "CueId") for r in range(len(ct.rows) - 1)) + 1
    ct.set(c2, "CueId", cue_id)
    ct.set(c2, "ReferenceIndex", q2)
    ct.set(c2, "Length", int(nsamples * 1000 / rate))
    # names stay sorted (by UTF-8 bytes, as the game's)
    row = [None] * len(cn.cols)
    row[cn.col("CueName")], row[cn.col("CueIndex")] = new_name, c2
    cn.rows.append(row)
    cn.rows.sort(key=lambda r: r[cn.col("CueName")].encode("utf-8", "surrogateescape"))
    for n, t in (("WaveformTable", wt), ("SynthTable", st), ("TrackEventTable", ev), ("TrackTable", tr),
                 ("SequenceTable", seq), ("CueTable", ct), ("CueNameTable", cn)):
        _put(bank, n, t)
    return cue_id


SE_BANK = "sound/se_action.acb"


def shape(ch, rate, s):
    """newSounds shaping options -> channels: start / end (seconds: keep only that part), gain (linear) or gain_db,
    fade_in / fade_out (seconds, linear ramps at the kept part's ends), then a peak limiter (ceiling -0.5 dBFS, 1.5 ms
    look-ahead, 80 ms release) so a boost does not clip. The game's own effects are compressed hard (peaks at 0 dBFS,
    loudest 100 ms around -7.5 dB RMS); the VOTOMS sounds came in 2-5 dB quieter (measured 2026-12-09)."""
    n = len(ch[0])
    a = int(float(s.get("start", 0)) * rate)
    b = min(n, int(float(s["end"]) * rate)) if s.get("end") else n
    ch = [c[a:b] for c in ch]
    n = b - a
    g = float(s["gain"]) if "gain" in s else 10 ** (float(s.get("gain_db", 0)) / 20)
    fi, fo = int(float(s.get("fade_in", 0)) * rate), int(float(s.get("fade_out", 0)) * rate)
    env = [g] * n
    for i in range(min(fi, n)):
        env[i] *= i / fi
    for i in range(min(fo, n)):
        env[n - 1 - i] *= i / fo
    x = [[v * e for v, e in zip(c, env)] for c in ch]
    ceil = 32767 * 10 ** (-0.5 / 20)
    blk = max(1, int(rate * 0.0015))
    peaks = [max(abs(c[i]) for c in x for i in range(k, min(n, k + blk))) for k in range(0, n, blk)]
    need = [min(1.0, ceil / p) if p else 1.0 for p in peaks]
    need = [min(need[j], need[j + 1] if j + 1 < len(need) else 1.0) for j in range(len(need))]  # look-ahead
    rel = blk / (rate * 0.08)
    gains, cur = [], 1.0
    for q in need:
        cur = q if q < cur else min(q, cur + rel)
        gains.append(cur)
    out = []
    for c in x:
        o = []
        for i, v in enumerate(c):
            j = i // blk
            f = (i % blk) / blk
            gg = gains[j] + (gains[j + 1] - gains[j]) * f if j + 1 < len(gains) else gains[j]
            gg = min(gg, gains[j])  # never above the block's own need
            o.append(max(-32768, min(32767, int(round(v * gg)))))
        out.append(o)
    return out


def new_sounds(bank_bytes, sounds):
    """events.json newSounds [{name, from, wav, gain}]: each a new cue `name` playing the 16-bit PCM WAV `wav` (a
    path on this PC, e.g. a VOTOMS sound exported by votoms_snd.py; never committed or shared as a file: the
    launcher delivers the built bank) the way cue `from` plays (its sequence / track / synth settings: volume,
    category, voice limits). gain: optional linear factor. A weapon plays it through an effect: newEffects copy
    of its muzzle effect with groups {from: name} (sound names sit in the same column as particle groups).
    -> the whole bank (bytes)."""
    bank = Bank(bank_bytes)
    names = set(bank.cue_waveforms())
    for s in sounds:
        if not s.get("name") or not s.get("from") or not (s.get("wav") or s.get("wave_from")):
            raise ValueError(f"New sound {s}: needs name, from and wav (or wave_from)")
        if s["name"] in names:
            raise ValueError(f"New sound {s['name']}: that cue already exists")
        if s["from"] not in names:
            raise ValueError(f"New sound {s['name']}: no cue {s['from']!r} to copy")
        names.add(s["name"])
        if s.get("wave_from"):  # test: the new cue plays an existing cue's waveform (no new audio)
            if s["wave_from"] not in names:
                raise ValueError(f"New sound {s['name']}: no cue {s['wave_from']!r} for wave_from")
            add_cue(bank, s["name"], s["from"], None, 0, 0, wave=bank.cue_waveforms()[s["wave_from"]][0])
            continue
        if not os.path.exists(s["wav"]):
            raise ValueError(f"New sound {s['name']}: no file {s['wav']}")
        ch, rate = read_wav(s["wav"])
        ch = shape(ch, rate, s)
        hca, n = hca_encode(ch, rate)
        add_cue(bank, s["name"], s["from"], hca, HCA_RATE, n, len(ch))
    return to_bytes(bank.top, align=32)


def check(path):
    from . import gamecpk as G
    b = G.read(path, overrides=False)
    top = read_utf(b)
    print(top.name, len(top.cols), "columns")
    for i, (name, stor, typ, _) in enumerate(top.cols):
        v = top.rows[0][i]
        if typ == 0xB and isinstance(v, bytes) and v[:4] == b"@UTF":
            t = read_utf(v)
            w = write_utf(t)
            size = t.extra["size"]
            same = w == v[8:8 + len(w)]
            print(f"  {name:28} rows {len(t.rows):5}  size {size:#x} built {len(w):#x}  body same {same}"
                  + ("" if same else f" first diff {next((k for k in range(min(len(w), len(v) - 8)) if w[k] != v[8 + k]), None)}"))


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["check"]:
        check(a[1])
    elif a[:1] == ["cues"]:
        from . import gamecpk as G
        bank = Bank(G.read(a[1], overrides=False))
        wt = bank.t("WaveformTable")
        for name, ws in bank.cue_waveforms().items():
            if len(a) < 3 or a[2].lower() in name.lower():
                print(name, [(w, wt.get(w, "MemoryAwbId"), wt.get(w, "NumSamples")) for w in ws])
    else:
        sys.exit(__doc__)
