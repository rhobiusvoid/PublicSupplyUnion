"""Where the game is installed and where the library keeps its caches.

The game folder comes from, in order: the PSU_GAME_DIR environment variable, the user settings file
(<cache dir>/settings.json, key "game_dir"), then the usual Steam library locations.
"""
import json
import os

GAME_FOLDER_NAME = "MobileSuitGundamBattleOperation2"
_STEAM_ROOTS = (
    "C:/Program Files (x86)/Steam",
    "C:/Program Files/Steam",
    os.path.expanduser("~/.steam/steam"),
    os.path.expanduser("~/.local/share/Steam"),
)


def _steam_roots():
    roots = []
    try:
        import winreg
        for hive, key, name in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
                                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath")):
            try:
                with winreg.OpenKey(hive, key) as k:
                    roots.append(winreg.QueryValueEx(k, name)[0])
            except OSError:
                pass
    except ImportError:
        pass
    return roots + list(_STEAM_ROOTS)


def steam_libraries():
    """Every Steam library folder (steamapps/common), from Steam's own libraryfolders.vdf."""
    out = []
    for root in _steam_roots():
        vdf = os.path.join(root, "steamapps", "libraryfolders.vdf")
        paths = [root]
        try:
            with open(vdf, encoding="utf-8", errors="replace") as f:
                for line in f:
                    parts = line.strip().split('"')
                    if len(parts) >= 4 and parts[1] == "path":
                        paths.append(parts[3].replace("\\\\", "/"))
        except OSError:
            pass
        for p in paths:
            c = os.path.normpath(os.path.join(p, "steamapps", "common"))
            if c not in out:
                out.append(c)
    return out


def cache_dir():
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.cache")
    d = os.path.join(base, "PublicSupplyUnion", "cache")
    os.makedirs(d, exist_ok=True)
    return d


def _settings():
    p = os.path.join(cache_dir(), "settings.json")
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


_PATCH_GUESSES = (
    os.path.expanduser("~/Downloads/publicmilitaryunion/srv/fixtures/datadownload.json"),
)


def patch_path():
    """The server's data patch (datadownload JSON): PSU_PATCH, settings key "patch", or the Public Military Union
    server checkout next to this one."""
    cands = [os.environ.get("PSU_PATCH"), _settings().get("patch")] + list(_PATCH_GUESSES)
    for c in cands:
        if c and os.path.isfile(c):
            return c
    raise FileNotFoundError(
        "Could not find the server's data patch (datadownload.json). Set PSU_PATCH, or put "
        f"{{\"patch\": \"...\"}} in {os.path.join(cache_dir(), 'settings.json')}.")


def game_dir():
    """The game's install folder (the one holding game.cpk). Raises FileNotFoundError with advice if not found."""
    cands = [os.environ.get("PSU_GAME_DIR"), _settings().get("game_dir")]
    cands += [os.path.join(lib, GAME_FOLDER_NAME) for lib in steam_libraries()]
    for c in cands:
        if c and os.path.isfile(os.path.join(c, "game.cpk")):
            return c
    raise FileNotFoundError(
        "Could not find Gundam Battle Operation 2 (game.cpk). Set the PSU_GAME_DIR environment variable to the "
        f"game's folder, or put {{\"game_dir\": \"...\"}} in {os.path.join(cache_dir(), 'settings.json')}.")
