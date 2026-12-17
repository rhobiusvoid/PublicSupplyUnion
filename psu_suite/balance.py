"""balance.py - the balance suite: the editing suite limited to balance, working from the server's master copy.

    python -m psu_suite --balance

The full suite's Save also writes <workspace>/data/balance/master.zip: the files the suite needs to show and edit
balance (events.json, the original data patch, the perk effect names, labels). The server hands it out at
GET /launcher/balance (ETag, like /launcher/datadownload). The balance suite downloads it when it changed, unpacks it
into its own cache folder and uses that folder as its workspace, so it needs no server checkout. When the server
can't be reached it uses the last master it got, and says how old it is.

It shows only Unit Changes, Weapon Tuning, Skill Tuning and Game Data. There is no Save: Export package writes the
changes since the master as a balance package (psu_suite.package) for the server owner to review and import.
"""
import io
import json
import os
import zipfile
from datetime import datetime

from psu import config

# workspace-relative files in a master, and whether each must be there
MASTER_FILES = (("tools/events.json", True), ("srv/fixtures/datadownload.json", True),
                ("tools/perk_effects.json", True), ("tools/suite_labels.json", False),
                ("tools/lang_overrides.json", False))
MASTER_INFO = "master.json"
ROUTE = "/launcher/balance"
TABS = ("Unit Changes", "Weapon Tuning", "Skill Tuning", "Game Data")


def master_path(root):
    return os.path.join(root, "data", "balance", "master.zip")


def write_master(root, out=None):
    """zip the master files of a server workspace (the full suite's Save calls this) -> path written"""
    out = out or master_path(root)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    tmp = out + ".part"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for rel, need in MASTER_FILES:
            p = os.path.join(root, *rel.split("/"))
            if os.path.isfile(p):
                z.write(p, rel)
            elif need:
                raise FileNotFoundError(f"master: {p} is missing")
        z.writestr(MASTER_INFO, json.dumps({"made": datetime.now().isoformat(timespec="seconds")}))
    os.replace(tmp, out)
    return out


def check_master(body):
    """the server's reply is a master zip (raises ValueError otherwise)"""
    try:
        with zipfile.ZipFile(io.BytesIO(body)) as z:
            names = set(z.namelist())
    except zipfile.BadZipFile:
        raise ValueError("the server's reply is not a balance master") from None
    missing = [rel for rel, need in MASTER_FILES if need and rel not in names]
    if missing:
        raise ValueError(f"the balance master lacks {', '.join(missing)}")


def unpack(zip_path, dest):
    """the master's files into dest (a workspace folder); only the known names are taken"""
    allowed = {rel for rel, _ in MASTER_FILES} | {MASTER_INFO}
    with zipfile.ZipFile(zip_path) as z:
        for n in z.namelist():
            if n not in allowed:
                continue
            p = os.path.join(dest, *n.split("/"))
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p + ".part", "wb") as f:
                f.write(z.read(n))
            os.replace(p + ".part", p)
    try:
        with open(os.path.join(dest, MASTER_INFO), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def prepare(timeout=30):
    """fetch (or reuse) the master and point the suite at it; call before the suite's modules load the workspace.
    -> status text for the window. Raises FileNotFoundError when there is no master at all."""
    home = os.path.join(config.cache_dir(), "balance")
    zpath, status = config.fetch_from_server(ROUTE, os.path.join(home, "master.zip"), check_master, timeout,
                                             "balance master")
    if zpath is None:
        raise FileNotFoundError("No balance master: the server could not be reached and none was downloaded before. "
                                "Start the balance suite again while the server is up. (" + status + ")")
    ws = os.path.join(home, "workspace")
    info = unpack(zpath, ws)
    os.environ["PSU_WORKSPACE"] = ws
    if "downloaded" not in status and "up to date" not in status and info.get("made"):
        status += f"; using the master from {info['made'].replace('T', ' ')}"
    elif info.get("made"):
        status += f" (master saved by the server owner {info['made'].replace('T', ' ')})"
    return status
