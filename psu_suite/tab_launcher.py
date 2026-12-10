"""tab_launcher.py - the suite's Launcher Files tab: files the server hands to every player through the PMU launcher.

The server serves <data>/launcher/ (srv/launcher.go):
    game/<path>   copied into each player's game folder at <path> at their next Play (or Files > Repair). Loose
                  overrides of game.cpk go under game/upsteam002/<path inside game.cpk> (the game reads upsteam002
                  first; memory: loose files). Taking a file out here undoes it on every PC at their next sync: the
                  launcher deletes a file it added, or puts the original back from its pmu_backup folder.
    app/<name>    the launcher's own folder: PMULauncher.exe (self-update) and EOSSDK-Win64-Shipping.dll (the stub).

Nothing here touches the data patch (that is Save). Files apply at once: no Save needed, no server restart.
"""
import hashlib
import os
import shutil
import threading
import time

from imgui_bundle import imgui

from . import ui as U

from .workspace import ROOT
LROOT = os.path.join(ROOT, "data", "launcher")
GAME_AREA = os.path.join(LROOT, "game")
APP_AREA = os.path.join(LROOT, "app")
BG_EXTS = (".jpg", ".png", ".webp")  # launcher order: the first one found is shown
OVERRIDE = "upsteam002"
BUILDS = {"PMULauncher.exe": os.path.join(ROOT, "tools", "launcher", "out", "PMULauncher.exe"),
          "EOSSDK-Win64-Shipping.dll": os.path.join(ROOT, "tools", "eosstub", "out", "EOSSDK-Win64-Shipping.dll")}

_hashes = {}


def sha256(path):
    """sha256 of a file, cached by size and time (None if it doesn't exist)."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    k = (path, st.st_size, st.st_mtime_ns)
    if k not in _hashes:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for b in iter(lambda: f.read(1 << 20), b""):
                h.update(b)
        _hashes[k] = h.hexdigest()
    return _hashes[k]


def walk(root):
    """[relative path with / separators] of every file under root."""
    out = []
    for d, _, fs in os.walk(root):
        for f in fs:
            if not f.endswith(".tmp"):
                out.append(os.path.relpath(os.path.join(d, f), root).replace("\\", "/"))
    return sorted(out)


def safe_rel(rel):
    rel = rel.replace("\\", "/").strip().strip("/")
    if not rel or ".." in rel.split("/") or ":" in rel:
        raise ValueError(f"not a path inside the game folder: {rel!r}")
    return rel


def put(src, dst):
    """Copy src to dst through a temp file (the server may be serving dst right now)."""
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copyfile(src, dst + ".tmp")
    os.replace(dst + ".tmp", dst)


def human(n):
    for u in ("B", "KB", "MB", "GB"):
        if n < 1024 or u == "GB":
            return f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}"
        n /= 1024


class LauncherTab:
    title = "Launcher Files"

    def __init__(self, app):
        self.app = app
        self.sel = set()        # delivered files picked in the list
        self.local_sel = set()  # this PC's overrides picked
        self.rows = None
        self.local = None
        self.cpk = None         # game.cpk index (loaded on demand)
        self.cpk_loading = False
        self.cpk_pick = ""      # path inside game.cpk
        self.add_target = ""    # path in the game folder for the next added file
        self.also_local = True
        self.dialog = None
        self.dialog_kind = None

    # ------------------------------------------------------------ data
    def game_dir(self):
        from . import gamecpk
        return gamecpk.GAME_DIR

    def refresh(self):
        gd = self.game_dir()
        rows = []
        for rel in walk(GAME_AREA):
            p = os.path.join(GAME_AREA, rel)
            st = os.stat(p)
            mine = os.path.join(gd, rel)
            state = ("same on this PC" if os.path.isfile(mine) and sha256(mine) == sha256(p)
                     else "differs on this PC" if os.path.isfile(mine) else "not on this PC yet")
            rows.append((rel, st.st_size, st.st_mtime, state))
        self.rows = rows
        delivered = {r[0]: r for r in rows}
        local = []
        ov = os.path.join(gd, OVERRIDE)
        for rel in walk(ov) if os.path.isdir(ov) else []:
            full = OVERRIDE + "/" + rel
            p = os.path.join(ov, rel)
            if full in delivered:
                if sha256(p) == sha256(os.path.join(GAME_AREA, full)):
                    continue
                state = "newer than the delivered copy" if os.path.getmtime(p) > delivered[full][2] else "differs"
            else:
                state = "only on this PC"
            local.append((full, os.path.getsize(p), state))
        self.local = local
        self.sel &= set(delivered)
        self.local_sel &= {r[0] for r in local}

    def publish(self, src, rel, also_local):
        rel = safe_rel(rel)
        put(src, os.path.join(GAME_AREA, rel))
        if also_local:
            dst = os.path.join(self.game_dir(), rel)
            if os.path.abspath(dst) != os.path.abspath(src):
                put(src, dst)

    def remove(self, rels):
        for rel in rels:
            p = os.path.join(GAME_AREA, safe_rel(rel))
            if os.path.isfile(p):
                os.remove(p)
            d = os.path.dirname(p)
            while d != GAME_AREA and os.path.isdir(d) and not os.listdir(d):  # tidy empty folders
                os.rmdir(d)
                d = os.path.dirname(d)
        self.refresh()

    def load_cpk(self):
        def job():
            try:
                from . import gamecpk
                self.cpk = [(n, n) for n in sorted(gamecpk.index())]
            except (OSError, KeyError, ValueError) as err:
                self.cpk = []
                self.app.dlg.error(f"Could not read game.cpk's index: {err}")
            self.cpk_loading = False
        self.cpk_loading = True
        threading.Thread(target=job, daemon=True).start()

    def export_cpk(self, name, folder):
        from . import gamecpk
        data = gamecpk.read(name, overrides=False)
        dst = os.path.join(folder, os.path.basename(name))
        with open(dst, "wb") as f:
            f.write(data)
        self.app.dlg.info(f"The game's original {name} ({human(len(data))}) is in\n{dst}\n\nEdit it, then add it back "
                          f"here with target {OVERRIDE}/{name}.")

    # ------------------------------------------------------------ draw
    def draw(self):
        if self.rows is None:
            self.refresh()
        U.note("Files here go to every player through the PMU launcher at their next Play (or Files > Repair), straight "
               "away: no Save and no server restart. Taking a file out undoes it on every PC at their next sync. "
               f"Server folder: {LROOT}")
        if imgui.button("Refresh"):
            self.refresh()
        imgui.same_line()
        if imgui.button("Open the server folder"):
            os.makedirs(GAME_AREA, exist_ok=True)
            os.startfile(LROOT)
        self.poll_dialog()
        if imgui.begin_tab_bar("##lt"):
            for name, fn in (("Delivered game files", self.draw_delivered), ("Add a file", self.draw_add),
                             ("This PC's overrides", self.draw_local), ("Launcher and stub", self.draw_app)):
                if imgui.begin_tab_item(name)[0]:
                    fn()
                    imgui.end_tab_item()
            imgui.end_tab_bar()

    def poll_dialog(self):
        if self.dialog is None or not self.dialog.ready(0):
            return
        res, kind = self.dialog.result(), self.dialog_kind
        self.dialog = self.dialog_kind = None
        if not res:
            return
        try:
            if kind == "add":
                self.publish(res[0], self.add_target, self.also_local)
                self.refresh()
                self.app.dlg.info(f"Delivered as {safe_rel(self.add_target)}.")
            elif kind == "export":
                self.export_cpk(self.cpk_pick, res)
            elif kind == "bg":
                ext = os.path.splitext(res[0])[1].lower()
                if ext not in BG_EXTS:
                    raise ValueError("The launcher reads .jpg, .png or .webp backgrounds.")
                put(res[0], os.path.join(APP_AREA, "background" + ext))
                for e in BG_EXTS:  # one background at a time: launchers delete the ones the server stops sending
                    if e != ext and os.path.exists(os.path.join(APP_AREA, "background" + e)):
                        os.remove(os.path.join(APP_AREA, "background" + e))
                self.refresh()
                self.app.dlg.info("Delivered. Every launcher shows it from its next Play.")
        except (OSError, ValueError, KeyError) as err:
            self.app.dlg.error(str(err))

    def draw_delivered(self):
        rows = list(self.rows)
        ws = U.search("##lq", "Search delivered files", 300)
        imgui.same_line()
        if U.button(f"Remove {len(self.sel)} selected...", bool(self.sel)):
            picked = sorted(self.sel)
            self.app.dlg.ask(f"Stop delivering {len(picked)} file(s)?\n\n" + "\n".join(picked[:15]) +
                             ("\n..." if len(picked) > 15 else "") +
                             "\n\nEach player's launcher puts their original back (or deletes the file if the game "
                             "had none) at their next sync. Your own game folder is left as it is.",
                             lambda: self.remove(picked), yes="Stop delivering")
        rows = [r for r in rows if U.matches(ws, r[0], r[3])]
        if not rows:
            U.note("Nothing delivered yet." if not self.rows else "No match.")
            return
        if U.begin_table("##ld", 4, -1, sortable=True):
            U.columns("Path in the game folder", ("Size", 80), ("Changed", 130), ("On this PC", 150))
            U.table_sort(rows, [lambda r: r[0].lower(), lambda r: r[1], lambda r: r[2], lambda r: r[3]])
            keys = [r[0] for r in rows]
            for i in U.clipped(len(rows)):
                rel, size, mt, state = rows[i]
                imgui.table_next_row()
                imgui.table_set_column_index(0)
                if imgui.selectable(f"{rel}##d{i}", rel in self.sel, imgui.SelectableFlags_.span_all_columns)[0]:
                    U.multi_click("ld", keys, i, self.sel)
                imgui.table_set_column_index(1)
                imgui.text(human(size))
                imgui.table_set_column_index(2)
                imgui.text(time.strftime("%Y-%m-%d %H:%M", time.localtime(mt)))
                imgui.table_set_column_index(3)
                imgui.text_colored(U.GOOD if state.startswith("same") else U.WARN, state)
            imgui.end_table()

    def draw_add(self):
        U.note("Pick a file of game.cpk (or type a path), then choose your edited copy. It goes to "
               f"{OVERRIDE}/<path>, which the game reads before game.cpk.")
        imgui.text("File in game.cpk:")
        imgui.same_line()
        if self.cpk is None:
            if U.button("Load game.cpk's file list", not self.cpk_loading):
                self.load_cpk()
            if self.cpk_loading:
                imgui.same_line()
                imgui.text("Reading the index...")
        else:
            ch, v = U.pick("##cpkpick", self.cpk_pick or "(pick a file)", self.cpk, width=520, popup_width=720)
            if ch:
                self.cpk_pick = v
                self.add_target = f"{OVERRIDE}/{v}"
            imgui.same_line()
            if U.button("Export the original...", bool(self.cpk_pick) and self.dialog is None):
                from imgui_bundle import portable_file_dialogs as pfd
                self.dialog, self.dialog_kind = pfd.select_folder("Export to which folder?", ""), "export"
        imgui.text("Target in the game folder:")
        imgui.same_line()
        ch, v = U.text_input("##tgt", self.add_target, 520, f"{OVERRIDE}/unit/ms/cmn_anim/ms_016_anim.fpk")
        if ch:
            self.add_target = v
        ch, v = imgui.checkbox("Also put it in my own game folder", self.also_local)
        if ch:
            self.also_local = v
        ok = bool(self.add_target.strip()) and self.dialog is None
        if U.button("Choose the file and deliver it...", ok):
            try:
                safe_rel(self.add_target)
            except ValueError as err:
                self.app.dlg.error(str(err))
            else:
                from imgui_bundle import portable_file_dialogs as pfd
                self.dialog, self.dialog_kind = pfd.open_file("File to deliver", "", ["All files", "*"]), "add"
        if self.add_target and not self.add_target.replace("\\", "/").startswith(OVERRIDE + "/"):
            U.warn(f"This target is outside {OVERRIDE}: the file replaces one in the game folder itself (the "
                   "launcher keeps the original in pmu_backup).")

    def draw_local(self):
        U.note(f"Files in this PC's {OVERRIDE} folder that players don't get yet, or whose delivered copy is different "
               "(for example banner art set in the Banners tab, or a file you edited by hand).")
        rows = list(self.local or [])
        if U.button(f"Deliver {len(self.local_sel)} selected", bool(self.local_sel)):
            gd = self.game_dir()
            try:
                for rel in sorted(self.local_sel):
                    self.publish(os.path.join(gd, rel), rel, False)
            except (OSError, ValueError) as err:
                self.app.dlg.error(str(err))
            self.local_sel.clear()
            self.refresh()
        if not rows:
            U.note("Everything in this PC's overrides is delivered.")
            return
        if U.begin_table("##ll", 3, -1, sortable=True):
            U.columns("Path", ("Size", 80), ("State", 200))
            U.table_sort(rows, [lambda r: r[0].lower(), lambda r: r[1], lambda r: r[2]])
            keys = [r[0] for r in rows]
            for i in U.clipped(len(rows)):
                rel, size, state = rows[i]
                imgui.table_next_row()
                imgui.table_set_column_index(0)
                if imgui.selectable(f"{rel}##l{i}", rel in self.local_sel, imgui.SelectableFlags_.span_all_columns)[0]:
                    U.multi_click("ll", keys, i, self.local_sel)
                imgui.table_set_column_index(1)
                imgui.text(human(size))
                imgui.table_set_column_index(2)
                imgui.text(state)
            imgui.end_table()

    def draw_app(self):
        U.note("The launcher updates itself and the stub DLL from here at every start. Build them first "
               "(python tools/launcher/build.py, python tools/eosstub/build.py), then deliver.")
        stale = []
        if U.begin_table("##la", 4, 120):
            U.columns(("File", 220), "Delivered", "Newest build", ("", 120))
            for name, build in BUILDS.items():
                cur = os.path.join(APP_AREA, name)
                hc, hb = sha256(cur), sha256(build)
                U.row_cells(name,
                            f"{human(os.path.getsize(cur))}, {time.strftime('%Y-%m-%d %H:%M', time.localtime(os.path.getmtime(cur)))}" if hc else "none",
                            f"{human(os.path.getsize(build))}, {time.strftime('%Y-%m-%d %H:%M', time.localtime(os.path.getmtime(build)))}" if hb else "not built")
                imgui.table_set_column_index(3)
                if hb and hb == hc:
                    imgui.text_colored(U.GOOD, "up to date")
                elif hb:
                    imgui.text_colored(U.WARN, "newer build")
                    stale.append(name)
            imgui.end_table()
        if U.button(f"Deliver the newest builds ({len(stale)})", bool(stale)):
            self.app.dlg.ask("Every player's launcher updates to these at its next start:\n\n" + "\n".join(stale),
                             lambda: [put(BUILDS[n], os.path.join(APP_AREA, n)) for n in stale], yes="Deliver")
        imgui.separator()
        imgui.text("Launcher background")
        U.note("A 16:9 picture (1920x1080 is best) behind the launcher window. Players get it at their next Play; "
               "launchers without one show the plain gradient.")
        cur = [e for e in BG_EXTS if os.path.exists(os.path.join(APP_AREA, "background" + e))]
        if cur:
            p = os.path.join(APP_AREA, "background" + cur[0])
            imgui.text_colored(U.GOOD, f"Delivered: background{cur[0]} ({human(os.path.getsize(p))})")
        else:
            imgui.text_disabled("None delivered.")
        if U.button("Choose a background and deliver it...", self.dialog is None):
            from imgui_bundle import portable_file_dialogs as pfd
            self.dialog, self.dialog_kind = pfd.open_file("Launcher background", "", ["Images", "*.jpg *.jpeg *.png *.webp"]), "bg"
        if cur:
            imgui.same_line()
            if U.button("Stop delivering it..."):
                self.app.dlg.ask("Launchers delete their background at their next Play and go back to the gradient.",
                                 lambda: [os.remove(os.path.join(APP_AREA, "background" + e)) for e in cur], yes="Stop")
