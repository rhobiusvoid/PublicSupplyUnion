"""The server workspace the suite edits: a Public Military Union server checkout (events.json in tools/, config.json,
fixtures/, srv/, data/ ...). Only paths: nothing from a workspace is part of PublicSupplyUnion.

Found from, in order: the PSU_WORKSPACE environment variable, the PSU settings file key "workspace"
(<cache dir>/settings.json), then a checkout named publicmilitaryunion in Downloads.
"""
import os

from psu import config

_GUESSES = (os.path.expanduser("~/Downloads/publicmilitaryunion"),)


def find():
    for c in (os.environ.get("PSU_WORKSPACE"), config._settings().get("workspace")) + _GUESSES:
        if c and os.path.isfile(os.path.join(c, "tools", "events.json")):
            return os.path.abspath(c)
    raise FileNotFoundError(
        "No server workspace: set PSU_WORKSPACE (or \"workspace\" in "
        f"{os.path.join(config.cache_dir(), 'settings.json')}) to the server checkout that holds tools/events.json.")


try:
    ROOT = find()
except FileNotFoundError:  # importable without one (the format modules don't need it); the app reports it
    ROOT = os.path.abspath(os.environ.get("PSU_WORKSPACE") or _GUESSES[0])
TOOLS = os.path.join(ROOT, "tools")
