"""Where the game is installed and where the library keeps its caches.

The game folder comes from, in order: the PSU_GAME_DIR environment variable, the user settings file
(<cache dir>/settings.json, key "game_dir"), then the usual Steam library locations.
"""
import json
import os

STEAM_APP_ID = "1367080"  # the game, as Steam knows it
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


SERVER_PORT = 8443  # the Public Military Union server's HTTPS port (the game and the launcher use it too)
STUB_INI_GLOB = "*_stub.ini"  # written into the game folder by the PMU launcher: [stub] server=<address>


def server_address():
    """The game server to fetch the data patch from: PSU_SERVER, settings key "server", else the address the PMU
    launcher wrote into the game folder. "host", "host:port" or a full http(s) address -> base URL, or None."""
    v = os.environ.get("PSU_SERVER") or _settings().get("server")
    if not v:
        import glob
        try:
            inis = sorted(glob.glob(os.path.join(game_dir(), STUB_INI_GLOB)))
        except FileNotFoundError:
            return None
        for ini in inis:
            try:
                with open(ini, encoding="utf-8", errors="replace") as f:
                    text = f.read()
            except OSError:
                continue
            if "[stub]" not in text:
                continue
            for line in text.splitlines():
                k, _, val = line.partition("=")
                if k.strip().lower() == "server" and val.strip():
                    v = val.strip()
                    break
            if v:
                break
    if not v:
        return None
    v = v.strip().rstrip("/")
    if v.startswith(("http://", "https://")):  # a full address (tests, or a server behind a proxy)
        return v
    host, _, port = v.rpartition(":") if v.count(":") == 1 else (v, "", "")
    return f"https://{host}:{port}" if port.isdigit() else f"https://{v}:{SERVER_PORT}"


_FETCHED = {}  # one fetch per run: {"path": ..., "status": ...}


def server_patch_status():
    return _FETCHED.get("status", "")


def fetch_from_server(route, path, check=None, timeout=30, what="file"):
    """GET <server><route> into path when it changed (ETag kept next to it). check(body) raises ValueError for a reply
    that is not what was asked for. -> (path or None when nothing is cached, status text). A server that cannot be
    reached leaves the last copy in use."""
    import ssl
    import urllib.error
    import urllib.request
    tag_path = path + ".etag"
    have = os.path.isfile(path)
    addr = server_address()
    if addr is None:
        return (path if have else None), (f"{what}: cached copy" if have else f"{what}: no server known")
    req = urllib.request.Request(addr + route, headers={"User-Agent": "PublicSupplyUnion"})
    if have and os.path.isfile(tag_path):
        with open(tag_path, encoding="utf-8") as f:
            req.add_header("If-None-Match", f.read().strip())
    ctx = ssl.create_default_context()
    ctx.check_hostname = False  # the server's certificate is its own (as for the launcher)
    ctx.verify_mode = ssl.CERT_NONE
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
            body, tag = r.read(), r.headers.get("ETag", "")
        if check is not None:
            check(body)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".part", "wb") as f:
            f.write(body)
        os.replace(path + ".part", path)
        with open(tag_path, "w", encoding="utf-8") as f:
            f.write(tag)
        status = f"{what}: downloaded (updated)"
    except urllib.error.HTTPError as e:
        status = f"{what}: up to date" if e.code == 304 else f"{what}: server answered {e.code}"
    except (OSError, ValueError) as e:
        status = f"{what}: server not reachable ({e.__class__.__name__})"
    have = os.path.isfile(path)
    return (path if have else None), status + ("" if have or "up to date" in status else ", none cached")


def fetch_server_patch(force=False, timeout=30):
    """Download the server's current data patch (GET /launcher/datadownload) into the cache; only when it changed
    (ETag). -> the cached file's path, or None (no server known and nothing cached). A server that cannot be reached
    leaves the last copy in use."""
    if "path" in _FETCHED and not force:
        return _FETCHED["path"]

    def check(body):
        if not body.lstrip().startswith(b"{"):
            raise ValueError("the server's reply is not a data patch")
    path, status = fetch_from_server("/launcher/datadownload", os.path.join(cache_dir(), "server_patch.json"), check,
                                     timeout, "server patch")
    if status == "server patch: no server known":
        status = ""
    _FETCHED.update(path=path, status=status)
    return path


def patch_path():
    """The server's data patch (datadownload JSON): PSU_PATCH, settings key "patch", the server's current patch
    (fetched from the game server the PMU launcher set up, cached), or the server checkout next to this one."""
    cands = [os.environ.get("PSU_PATCH"), _settings().get("patch")]
    for c in cands:
        if c and os.path.isfile(c):
            return c
    if os.environ.get("PSU_NO_SERVER") != "1":
        c = fetch_server_patch()
        if c:
            return c
    for c in _PATCH_GUESSES:
        if os.path.isfile(c):
            return c
    raise FileNotFoundError(
        "Could not find the server's data patch. It is downloaded from the game server the PMU launcher set up "
        f"(its address is in the launcher's *_stub.ini in the game folder); or set PSU_PATCH / PSU_SERVER, or put "
        f"{{\"patch\": \"...\"}} or {{\"server\": \"...\"}} in {os.path.join(cache_dir(), 'settings.json')}.")


def _steam_installs():
    """The game's folder in every Steam library that has it, from Steam's app manifest (its installdir)."""
    out = []
    for lib in steam_libraries():
        acf = os.path.join(os.path.dirname(lib), f"appmanifest_{STEAM_APP_ID}.acf")
        try:
            with open(acf, encoding="utf-8", errors="replace") as f:
                for line in f:
                    parts = line.strip().split('"')
                    if len(parts) >= 4 and parts[1].lower() == "installdir":
                        out.append(os.path.join(lib, parts[3]))
                        break
        except OSError:
            pass
    return out


def game_dir():
    """The game's install folder (the one holding game.cpk). Raises FileNotFoundError with advice if not found."""
    cands = [os.environ.get("PSU_GAME_DIR"), _settings().get("game_dir")]
    cands += _steam_installs()
    for c in cands:
        if c and os.path.isfile(os.path.join(c, "game.cpk")):
            return c
    raise FileNotFoundError(
        "Could not find the game (game.cpk). Set the PSU_GAME_DIR environment variable to the "
        f"game's folder, or put {{\"game_dir\": \"...\"}} in {os.path.join(cache_dir(), 'settings.json')}.")
