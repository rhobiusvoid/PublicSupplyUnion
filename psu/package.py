"""package.py - import packages (psu.package): a balance pass or a new suit in one file, reviewed change by change before import.

A package is a zip (.pmupkg):
    package.json    {"format": "pmu-package", "version": 1, "kind": "balance" | "unit", "title", "author", "made",
                     "notes", "base": {"master": hash, "made": ...}, "changes": [{"path": [...], "old": v, "new": v}]}
    files/...       unit packages only: files laid out like the game's (what the Blender add-on's Export writes)

Changes are leaf edits of the suite's events data. "old" is the value the author started from and "new" their value;
a missing key means "not there" (added or removed). Lists of records with a "code" are keyed by it (and by "level"
when the record has one: "psy_00@1"), so edits to different suits never collide; any other list is one leaf, shown
whole (a skill's effect list cannot hide an extra effect inside it).

Import is three-way: each change is compared with the owner's current value (clean, already there, or a conflict
when the owner changed it since the author's master). Nothing is applied until the owner ticks it.

Packages come from other people: they are data only (JSON + plain files), paths inside are checked, and a balance
package may only touch the balance sections.
"""
import copy
import hashlib
import io
import json
import posixpath
import zipfile
from datetime import datetime

FORMAT = "pmu-package"
VERSION = 1
EXT = ".pmupkg"

# events sections a balance pass may change (Unit Changes, Weapon Tuning, Skill Tuning, Game Data's table edits)
BALANCE = ("units", "weaponTuning", "weaponRows", "skillTuning", "tableEdits")
SECTION_TITLES = {"units": "Unit Changes", "weaponTuning": "Weapon Tuning", "weaponRows": "Weapon Tuning (melee hits)",
                  "skillTuning": "Skill Tuning", "tableEdits": "Game Data (table edits)"}

MAX_JSON = 32 << 20      # package.json
MAX_FILES = 512 << 20    # all files together, unpacked

CLEAN, ALREADY, CONFLICT = "clean", "already", "conflict"


class PackageError(ValueError):
    pass


class _Missing:
    def __repr__(self):
        return "<missing>"


MISSING = _Missing()


# ---------- keyed paths ----------

def record_key(rec):
    """the path segment of a record in a list of records, or None when the list is not keyed"""
    if not isinstance(rec, dict) or not isinstance(rec.get("code"), str):
        return None
    return f"{rec['code']}@{rec['level']}" if "level" in rec else rec["code"]


def keyed(lst):
    """{key: record} when every item of the list is a record with its own key, else None"""
    if not isinstance(lst, list) or not lst:
        return None
    out = {}
    for r in lst:
        k = record_key(r)
        if k is None or k in out:
            return None
        out[k] = r
    return out


def _new_record(key):
    code, _, lv = key.partition("@")
    rec = {"code": code}
    if lv:
        rec["level"] = int(lv) if lv.lstrip("-").isdigit() else lv
    return rec


def get(doc, path):
    cur = doc
    for seg in path:
        if isinstance(cur, dict):
            if seg not in cur:
                return MISSING
            cur = cur[seg]
        elif isinstance(cur, list):
            m = keyed(cur)
            if m is None or seg not in m:
                return MISSING
            cur = m[seg]
        else:
            return MISSING
    return cur


def set_(doc, path, value):
    """set (or with MISSING, remove) the leaf at path, making records and dicts on the way; prunes what it emptied"""
    trail = [doc]
    cur = doc
    for i, seg in enumerate(path[:-1]):
        if isinstance(cur, dict):
            if seg not in cur:
                if value is MISSING:
                    return
                cur[seg] = {}
            cur = cur[seg]
        elif isinstance(cur, list):
            m = keyed(cur) if cur else {}
            if m is None:
                raise PackageError(f"{'/'.join(map(str, path))}: not a keyed list")
            if seg not in m:
                if value is MISSING:
                    return
                rec = _new_record(seg)
                cur.append(rec)
                m[seg] = rec
            cur = m[seg]
        else:
            raise PackageError(f"{'/'.join(map(str, path))}: {path[i - 1] if i else 'root'} is a value, not a group")
        trail.append(cur)
    leaf = path[-1]
    if isinstance(cur, dict):
        if value is MISSING:
            cur.pop(leaf, None)
        else:
            cur[leaf] = copy.deepcopy(value)
    elif isinstance(cur, list):
        m = keyed(cur) if cur else {}
        if m is None:
            raise PackageError(f"{'/'.join(map(str, path))}: not a keyed list")
        if value is MISSING:
            if leaf in m:
                cur.remove(m[leaf])
        else:
            if not isinstance(value, dict) or record_key(value) != leaf:
                raise PackageError(f"{'/'.join(map(str, path))}: a record must carry its own code/level")
            if leaf in m:
                cur[cur.index(m[leaf])] = copy.deepcopy(value)
            else:
                cur.append(copy.deepcopy(value))
    else:
        raise PackageError(f"{'/'.join(map(str, path))}: parent is a value, not a group")
    # prune groups this left empty (a record with only its code/level counts as empty); sections stay
    for i in range(len(trail) - 1, 1, -1):
        node, parent, seg = trail[i], trail[i - 1], path[i - 1]
        empty = not node if not (isinstance(node, dict) and record_key(node) is not None and isinstance(parent, list)) \
            else not (set(node) - {"code", "level"})
        if not empty:
            break
        if isinstance(parent, dict):
            parent.pop(seg, None)
        else:
            parent.remove(node)


# ---------- diff ----------

def diff(a, b, path=()):
    """leaf changes from a to b: [{"path", "old"?, "new"?}] (a missing key = not there)"""
    out = []
    if a == b:
        return out
    if isinstance(a, dict) and isinstance(b, dict):
        for k in list(a) + [k for k in b if k not in a]:
            out += diff(a.get(k, MISSING), b.get(k, MISSING), path + (k,))
        return out
    ka, kb = keyed(a), keyed(b)
    if ka is not None and kb is not None:
        for k in list(ka) + [k for k in kb if k not in ka]:
            out += _record_diff(ka.get(k, MISSING), kb.get(k, MISSING), path + (k,))
        return out
    if a is MISSING and isinstance(b, dict) and b:
        for k in b:
            out += diff(MISSING, b[k], path + (k,))
        return out
    if b is MISSING and isinstance(a, dict) and a:
        for k in a:
            out += diff(a[k], MISSING, path + (k,))
        return out
    if a is MISSING and kb is not None:
        for k, r in kb.items():
            out += _record_diff(MISSING, r, path + (k,))
        return out
    if b is MISSING and ka is not None:
        for k, r in ka.items():
            out += _record_diff(r, MISSING, path + (k,))
        return out
    ch = {"path": list(path)}
    if a is not MISSING:
        ch["old"] = copy.deepcopy(a)
    if b is not MISSING:
        ch["new"] = copy.deepcopy(b)
    return [ch]


def _record_diff(a, b, path):
    """a record of a keyed list: its code/level are the key, so only the other fields are changes"""
    strip = lambda r: r if r is MISSING else {k: v for k, v in r.items() if k not in ("code", "level")}  # noqa: E731
    return diff(strip(a), strip(b), path)


def old_of(ch):
    return ch["old"] if "old" in ch else MISSING


def new_of(ch):
    return ch["new"] if "new" in ch else MISSING


# ---------- masters ----------

def balance_part(ev):
    return {k: copy.deepcopy(ev[k]) for k in BALANCE if k in ev}


def canonical(x):
    """x with keyed lists in key order (their order means nothing), for comparing whole documents"""
    if isinstance(x, dict):
        return {k: canonical(v) for k, v in x.items()}
    m = keyed(x)
    if m is not None:
        return [canonical(m[k]) for k in sorted(m)]
    return x


def master_hash(ev):
    """identity of the balance sections of an events document (what a balance package was made against)"""
    blob = json.dumps(canonical(balance_part(ev)), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


# ---------- making ----------

def make(base, edited, kind="balance", title="", author="", notes="", only=None):
    """a package of the changes from base to edited. only: a list of change paths to keep (the author's ticks)."""
    if kind not in ("balance", "unit"):
        raise PackageError(f"unknown package kind {kind!r}")
    sections = BALANCE if kind == "balance" else None
    a = balance_part(base) if sections else base
    b = balance_part(edited) if sections else edited
    changes = diff(a, b)
    if only is not None:
        keep = {json.dumps(p, ensure_ascii=False) for p in only}
        changes = [c for c in changes if json.dumps(c["path"], ensure_ascii=False) in keep]
    return {"format": FORMAT, "version": VERSION, "kind": kind, "title": title, "author": author,
            "made": datetime.now().isoformat(timespec="seconds"), "notes": notes,
            "base": {"master": master_hash(base)}, "changes": changes}


def write(path, pkg, files=None):
    """files: {path inside files/: bytes}"""
    check(pkg)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("package.json", json.dumps(pkg, ensure_ascii=False, indent=1))
        for name, data in sorted((files or {}).items()):
            z.writestr("files/" + _safe_name(name), data)


# ---------- reading ----------

def _safe_name(name):
    n = name.replace("\\", "/")
    if not n or n.startswith("/") or ":" in n or any(p in ("", ".", "..") for p in n.split("/")):
        raise PackageError(f"bad file name in package: {name!r}")
    return posixpath.normpath(n)


def check(pkg):
    """the package is well formed and stays in its lane; raises PackageError"""
    if not isinstance(pkg, dict) or pkg.get("format") != FORMAT:
        raise PackageError("not a PMU package")
    if not isinstance(pkg.get("version"), int) or pkg["version"] > VERSION:
        raise PackageError(f"package version {pkg.get('version')} is newer than this suite understands ({VERSION})")
    kind = pkg.get("kind")
    if kind not in ("balance", "unit"):
        raise PackageError(f"unknown package kind {kind!r}")
    changes = pkg.get("changes")
    if not isinstance(changes, list):
        raise PackageError("package has no change list")
    seen = set()
    for i, c in enumerate(changes):
        p = c.get("path") if isinstance(c, dict) else None
        if not isinstance(p, list) or not p or not all(isinstance(s, str) for s in p):
            raise PackageError(f"change {i + 1}: bad path")
        if "old" not in c and "new" not in c:
            raise PackageError(f"change {i + 1} ({'/'.join(p)}): neither old nor new value")
        key = json.dumps(p, ensure_ascii=False)
        if key in seen:
            raise PackageError(f"change {i + 1} ({'/'.join(p)}): the same field twice")
        seen.add(key)
        if kind == "balance" and p[0] not in BALANCE:
            raise PackageError(f"change {i + 1} ({'/'.join(p)}): a balance package may only change "
                               f"{', '.join(dict.fromkeys(SECTION_TITLES[s] for s in BALANCE))}")
    if kind == "unit":
        if changes:
            raise PackageError("a unit package carries its suit in its unit block, not as changes")
        from .unitpackage import check_unit
        check_unit(pkg)
    return pkg


def read(path):
    """-> (package, {name: bytes}) from a .pmupkg; checks every name and the total size first"""
    try:
        z = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as err:
        raise PackageError(f"not a package file: {err}") from None
    with z:
        names = z.namelist()
        if "package.json" not in names:
            raise PackageError("not a PMU package (no package.json)")
        info = z.getinfo("package.json")
        if info.file_size > MAX_JSON:
            raise PackageError("package.json is too big")
        total = 0
        files = {}
        for n in names:
            if n == "package.json" or n.endswith("/"):
                continue
            if not n.startswith("files/"):
                raise PackageError(f"unexpected entry in package: {n!r}")
            total += z.getinfo(n).file_size
            if total > MAX_FILES:
                raise PackageError("package files are too big")
            files[_safe_name(n[len("files/"):])] = None
        try:
            pkg = json.loads(z.read("package.json").decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as err:
            raise PackageError(f"package.json is not valid JSON: {err}") from None
        check(pkg)
        if pkg["kind"] == "unit":
            from .unitpackage import check_unit
            check_unit(pkg, list(files))
        elif files:
            raise PackageError("a balance package carries no files")
        for n in files:
            files[n] = z.read("files/" + n)
    return pkg, files


# ---------- review and import ----------

class Item:
    """one change in the review: its state against the owner's current data and whether it is ticked"""
    __slots__ = ("change", "path", "old", "new", "current", "state", "ticked", "hidden")

    def __init__(self, change, current):
        self.change = change
        self.path = list(change["path"])
        self.old, self.new, self.current = old_of(change), new_of(change), current
        if current == self.new:
            self.state = ALREADY
        elif current == self.old:
            self.state = CLEAN
        else:
            self.state = CONFLICT
        self.ticked = self.state == CLEAN
        self.hidden = is_hidden(self.path)


def is_hidden(path):
    """fields a reviewer can't read at a glance: columns without a name (#28, 5), skill conditions/effects, raw tables"""
    last = path[-1]
    if path[0] == "tableEdits":
        return True
    if path[0] == "skillTuning" and last in ("effects", "cond", "cv1", "cv2", "time"):
        return True
    return last.startswith("#") or last.isdigit()


def review(pkg, ev):
    """[Item] for every change of the package against the owner's events document"""
    check(pkg)
    return [Item(c, get(ev, c["path"])) for c in pkg["changes"]]


def apply(ev, items):
    """a copy of ev with the ticked items' new values; -> (new ev, number applied)"""
    out = copy.deepcopy(ev)
    n = 0
    for it in items:
        if it.ticked and it.state != ALREADY:
            set_(out, it.path, it.new)
            n += 1
    return out, n


def log_entry(pkg, items):
    """what to keep after an import: the package's header and which changes were taken"""
    return {k: pkg.get(k) for k in ("kind", "title", "author", "made", "notes", "base")} | {
        "imported": datetime.now().isoformat(timespec="seconds"),
        "taken": [it.change for it in items if it.ticked and it.state != ALREADY],
        "left": [it.change for it in items if not (it.ticked and it.state != ALREADY)]}


def read_bytes(data):
    """read() for a package already in memory (the server route, tests)"""
    return read(io.BytesIO(data))
