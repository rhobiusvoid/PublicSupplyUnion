"""make_balance_release.py - build the balance suite as a folder anyone can unzip and run (no Python install needed).

    python tools/make_balance_release.py [--server ADDRESS] [--name NAME]

Copies this machine's Python (the interpreter, its standard library, numpy, imgui_bundle, pefile) into python/,
isolated by a ._pth file so it never reads another Python's packages, plus psu and psu_suite into app/, a start file
and a README. Output: dist/<name>/ and dist/<name>.zip. No game files go in: the suite downloads the server's
balance master at start and reads the game from the player's own install.
"""
import argparse
import os
import shutil
import sys
import sysconfig
import zipfile
from datetime import date

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP_LIB = {"site-packages", "test", "idlelib", "ensurepip", "turtledemo", "lib2to3", "__pycache__", "pydoc_data",
            "venv", "unittest", "tkinter/test"}
SKIP_DLL = ("_test", "_ctypes_test", "xxlimited")
PACKAGES = ("numpy", "numpy.libs", "imgui_bundle", "pefile.py", "ordlookup")

START = r"""@echo off
rem PMU balance suite: starts without a console window. Problems are written to
rem %LOCALAPPDATA%\PublicSupplyUnion\cache\balance_suite.log
start "" "%~dp0python\pythonw.exe" -m psu_suite --balance
"""

START_CONSOLE = r"""@echo off
rem The balance suite with a console window (shows what goes wrong, for reporting problems).
"%~dp0python\python.exe" -m psu_suite --balance
pause
"""

README = """PMU balance suite
=================

Make a balance pass for the PMU server and send it to the server owner as one file.

Start:   double-click "PMU Balance Suite.cmd"
         ("PMU Balance Suite (console).cmd" does the same with a window that shows errors.)

Needs:   Windows, the game installed through Steam, and the PMU server online the first time you start it.
         Nothing else: Python and everything the suite uses are in this folder.

How it works
------------
1. At start the suite downloads the server's current balance ("the master"): unit stats, weapon tuning, skills.
   If the server is down it uses the last master it got and tells you how old it is.
2. Change what you want in Unit Changes, Weapon Tuning and Skill Tuning. Game Data shows every table (read-only
   except table edits made from the tuning tabs).
3. Press "Export balance package..." at the bottom. Every change is listed with a tick box; untick anything you
   didn't mean to send, give it a title, your name and notes (what and why), and save the .pmupkg file.
4. Send the .pmupkg file to the server owner. They see every change next to the current value and pick what
   goes in. Nothing you do here changes the server or the game.

"Revert" undoes everything since the master. Your edits are not kept when you close the suite: export first.

Which server
------------
The suite asks the server the PMU launcher set up for your game. Without the launcher it uses the address in
server.txt (this folder).

Files
-----
The downloaded master and the log live in %LOCALAPPDATA%\\PublicSupplyUnion\\cache (balance\\, balance_suite.log).
Delete this folder to remove the suite.
"""


def copytree(src, dst, skip=lambda rel: False, rel=""):
    os.makedirs(dst, exist_ok=True)
    for n in os.listdir(src):
        r = f"{rel}/{n}" if rel else n
        if n == "__pycache__" or skip(r):
            continue
        s, d = os.path.join(src, n), os.path.join(dst, n)
        if os.path.isdir(s):
            copytree(s, d, skip, r)
        else:
            shutil.copy2(s, d)


def find_package(name):
    for sp in (sysconfig.get_paths()["purelib"], sysconfig.get_paths()["platlib"],
               sysconfig.get_path("purelib", f"{os.name}_user")):
        p = os.path.join(sp, name)
        if os.path.exists(p):
            return p
    return None


def build(out_dir, server):
    if os.path.exists(out_dir):
        shutil.rmtree(out_dir)
    py = os.path.join(out_dir, "python")
    base = sys.base_prefix
    os.makedirs(py)
    ver = f"{sys.version_info.major}{sys.version_info.minor}"
    for n in ("python.exe", "pythonw.exe", "python3.dll", f"python{ver}.dll", "vcruntime140.dll",
              "vcruntime140_1.dll", "LICENSE.txt"):
        if os.path.isfile(os.path.join(base, n)):
            shutil.copy2(os.path.join(base, n), py)
    copytree(os.path.join(base, "DLLs"), os.path.join(py, "DLLs"), lambda r: r.startswith(SKIP_DLL))
    copytree(os.path.join(base, "Lib"), os.path.join(py, "Lib"), lambda r: r in SKIP_LIB)
    if os.path.isdir(os.path.join(base, "tcl")):
        copytree(os.path.join(base, "tcl"), os.path.join(py, "tcl"), lambda r: r.startswith(("tix", "tcl8/")))
    sp = os.path.join(py, "Lib", "site-packages")
    os.makedirs(sp)
    for name in PACKAGES:
        p = find_package(name)
        if p is None:
            if name in ("numpy", "imgui_bundle"):
                raise SystemExit(f"{name} is not installed for this Python")
            continue
        (copytree(p, os.path.join(sp, name)) if os.path.isdir(p) else shutil.copy2(p, sp))
    # isolated: only these folders, never the user's own site-packages or PYTHONPATH
    with open(os.path.join(py, f"python{ver}._pth"), "w", encoding="ascii") as f:
        f.write("Lib\nDLLs\nLib\\site-packages\n..\\app\n")
    app = os.path.join(out_dir, "app")
    for pkg in ("psu", "psu_suite"):
        copytree(os.path.join(REPO, pkg), os.path.join(app, pkg))
    with open(os.path.join(out_dir, "PMU Balance Suite.cmd"), "w", encoding="ascii", newline="\r\n") as f:
        f.write(START)
    with open(os.path.join(out_dir, "PMU Balance Suite (console).cmd"), "w", encoding="ascii", newline="\r\n") as f:
        f.write(START_CONSOLE)
    with open(os.path.join(out_dir, "README.txt"), "w", encoding="utf-8", newline="\r\n") as f:
        f.write(README)
    if server:
        with open(os.path.join(out_dir, "server.txt"), "w", encoding="ascii", newline="\r\n") as f:
            f.write(server + "\n")


def zip_dir(src, zpath):
    root = os.path.basename(src)
    with zipfile.ZipFile(zpath + ".part", "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for d, _, files in os.walk(src):
            for n in files:
                p = os.path.join(d, n)
                z.write(p, os.path.join(root, os.path.relpath(p, src)))
    os.replace(zpath + ".part", zpath)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--server", default="", help="address for server.txt (players without the PMU launcher's ini)")
    ap.add_argument("--name", default=f"PMU Balance Suite {date.today().isoformat()}")
    a = ap.parse_args()
    dist = os.path.join(REPO, "dist")
    out = os.path.join(dist, a.name)
    build(out, a.server)
    zpath = out + ".zip"
    zip_dir(out, zpath)
    print(f"{out}\n{zpath} ({os.path.getsize(zpath) / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
