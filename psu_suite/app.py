"""app.py - the PMU editing suite: one window for everything the server and the data patch let us change.

    pip install imgui-bundle        (once)
    python tools/app.py

The Dear ImGui version of legacy_tk.py (which still works). Same files, same Save:
  Tabs that edit tools/events.json (Save at the bottom rebuilds the data patch players get at login):
    Campaigns, Banners, Battle Simulator, Situation Battles, Rotation, Quick Events, Unit Changes, Weapon Tuning,
    Skill Tuning, Shop & DLC, DP Shop, Monthly MS
  Tabs with their own save button (separate files the running server reads):
    Login Gifts (gifts.json), Saves (data/<SteamID>/save.bin), Server (config.json, maintenance.json)
  Game Data: every table of the data patch with English column names, sorted into categories, plus the links
    between suits, weapons, skills and effects (read only; the editing tabs change things).
  Game Files: browse game.cpk, export files and pack members, save textures as PNG (read only).

Edits go straight into the record you have selected, so picking another row never carries values over.
Every list has a search box. Save writes events.json, builds the data patch from srv/fixtures/datadownload.json into
fixtures/datadownload_events.json and points config.json at it; players get it at their next login.
"""
import base64
import copy
import json
import os
import sys
import threading
import traceback
from datetime import datetime

from .workspace import TOOLS as HERE  # the workspace's tools folder (events.json, data files)
from .workspace import ROOT
try:
    from imgui_bundle import ImVec2, ImVec4, hello_imgui, imgui
except ImportError:
    print("The suite needs Dear ImGui for Python. Install it once with:\n\n    pip install imgui-bundle\n")
    sys.exit(1)

from . import events_build as E  # noqa: E402
from . import events_model as G  # noqa: E402
from . import ui as U  # noqa: E402

TITLE = "PMU editing suite"
OUT_PATCH = G.OUT_PATCH
OUT_GACHA = G.OUT_GACHA
CONFIG = G.CONFIG


def read_slots(ev):
    """[(slot, table, row in events)] in RNDMAP order, and each banner table's step images."""
    from . import rotation as R
    cpk = base64.b64decode(json.load(open(G.capture(), encoding="utf-8"))["downloadData"])
    gp = R.get_file(cpk, "gacha_param.bin")
    step_art = {t: E.step_images(gp, t) for t in E.BANNER_TABLES}
    order = [r[0] for r in E.table_rows(gp, "RNDMAP") if r[0]]
    out = []
    for slot, t in enumerate(order):
        for i in range(len(ev["banners"].get(t, []))):
            out.append((slot, t, i))
    return out, step_art


class Suite:
    def __init__(self, balance=False):
        """balance: the balance suite (psu_suite.balance): balance tabs only, no Save, Export package instead"""
        from . import pvesim
        self.balance = balance
        self.dlg = U.Dialogs(TITLE)
        self.ev = E.load()
        self.ev_stamp = self.events_stamp()  # events.json as loaded: Save refuses if something else wrote it since
        self.saved = copy.deepcopy(self.ev)
        self.master = copy.deepcopy(self.ev) if balance else None  # what a balance package is measured against
        self.P = pvesim.PveData(G.capture())
        self.slots, self.step_art = read_slots(self.ev)
        self._N = None
        self.status = ""
        self.job = None
        self.want_tab = None
        self.exit_ok = False
        from . import tabs as T
        from . import tab_saves
        from . import tab_gamedata, tab_files
        from . import tab_launcher, tab_stickers
        if balance:
            self.tabs = [T.UnitsTab(self), T.WeaponTuningTab(self), T.SkillTuningTab(self),
                         tab_gamedata.GameDataTab(self)]
        else:
            self.tabs = [CampaignsTab(self), BannersTab(self), PveTab(self), T.SituationsTab(self), T.RotationTab(self),
                         T.QuickTab(self), T.UnitsTab(self), T.WeaponTuningTab(self), T.SkillTuningTab(self),
                         T.ShopTab(self), T.DPShopTab(self), T.MonthlyTab(self), tab_stickers.StickersTab(self),
                         tab_gamedata.GameDataTab(self), tab_files.FilesTab(self),
                         T.GiftsTab(self), tab_saves.SavesTab(self), tab_launcher.LauncherTab(self), T.ServerTab(self)]
        from . import tab_import
        self.packages = tab_import.Packages(self)

    @property
    def N(self):
        """Codes and English names (legacy_tk.Names; parsing the tables takes a few seconds, once)."""
        if self._N is None:
            from . import legacy_tk as S
            self._N = S.Names(self.P, G.capture())
            self._N.base_wcodes = list(self._N.wcodes)
            self._N.base_unit_rows = list(self._N.unit_rows)
            self._N.base_unique_table = list(self._N.unique_table)
            self.register_new_units()
            self.register_new_weapons()
        return self._N

    def register_new_weapons(self):
        """Make events.json newWeapons known to the name tables and pickers (weapon numbers follow the patch:
        appended after the game's weapons, in list order)."""
        N = self._N
        if N is None:
            return
        news = self.ev.get("newWeapons", [])
        N.wcodes = N.base_wcodes + [w["code"] for w in news]
        N.all_weapons = sorted({c for c in N.base_wcodes if isinstance(c, str) and c not in ("-", "")} |
                               {w["code"] for w in news})
        for w in news:
            c, src = w["code"], w["from"]
            self.P.text["$weapon_" + c] = w.get("name") or f"{N.weapon(src).split(' [')[0]} (new)"
            if src in N.weapon_lv:
                N.weapon_lv[c] = N.weapon_lv[src]
        for t in self.tabs:
            if t.title == "Weapon Tuning":
                t.add_new()
            elif t.title == "Unit Changes" and hasattr(t, "unit_opts"):
                t.prep()

    def register_new_units(self):
        """Make events.json newUnits known to the name tables and pickers (unit rows follow the patch: appended after
        the game's suits, in list order, so the first new suit is row 768: gifts use that number)."""
        N = self._N
        if N is None:
            return
        for c in getattr(self, "_new_unit_codes", []):  # forget the last registration
            self.P.levels.pop(c, None)
        N.unit_rows = list(N.base_unit_rows)
        N.unique_table = list(N.base_unique_table)
        N.level_rows = {k: r for k, r in N.level_rows.items() if k[0] < len(N.base_unit_rows)}
        self._new_unit_codes = []
        for u in self.ev.get("newUnits", []):
            c, src = u["code"], u["from"]
            if src not in N.base_unit_rows or c in N.unit_rows:
                continue
            si, ni = N.base_unit_rows.index(src), len(N.unit_rows)
            N.unit_rows.append(c)
            N.unique_table.append([c, c, "$brief_" + c] + list(N.base_unique_table[si][3:]))
            lvs = []
            for (row, lv), r in list(N.level_rows.items()):
                if row == si and lv <= int(u.get("levels", 1)):
                    N.level_rows[(ni, lv)] = [ni] + list(r[1:])
                    lvs.append(lv)
            self.P.levels[c] = sorted(lvs) or [1]
            self.P.text["$ms_" + c] = u.get("name") or f"{N.unit(src).split(' [')[0]} (new)"
            self._new_unit_codes.append(c)
        for t in self.tabs:
            if t.title == "Unit Changes" and hasattr(t, "unit_opts"):
                t.prep()

    def weapon_tuning_deleted(self, code):
        from . import events_build as E
        E.drop_shield_bash(self.ev, code)  # its rows, motion copies and every weapon list entry go with it
        self.P.text.pop("$weapon_" + code, None)
        self.register_new_weapons()

    @property
    def data(self):
        """Every table of the original data patch (suite_data.PatchData, parsed on first use)."""
        if getattr(self, "_data", None) is None:
            from . import suite_data
            self._data = suite_data.PatchData()
        return self._data

    def tab(self, title):
        return next(t for t in self.tabs if t.title == title)

    def goto(self, title):
        self.want_tab = title

    def open_weapon(self, code):
        """Weapon Tuning with this weapon selected."""
        t = self.tab("Weapon Tuning")
        t.cur = code
        self.goto(t.title)

    def open_melee(self, number, row=None):
        """Game Data > Melee motions for this melee number (and row)."""
        t = self.tab("Game Data")
        t.show_melee(number, row)
        self.goto(t.title)

    # ---------- events.json state ----------

    def tidy(self, ev):
        for t in self.tabs:
            if hasattr(t, "tidy"):
                t.tidy(ev)
        return ev

    def dirty(self, force=False):
        """events.json changed since the last save. Comparing means copying all of it (430 KB of JSON: about 70 ms),
        so the window asks at most twice a second, and the saved side is copied once per save, not every frame."""
        import time
        c = self.__dict__.setdefault("_dirty", {"t": float("-inf"), "v": False, "of": None, "saved": None})
        now = time.monotonic()
        if not force and now - c["t"] < 0.5:
            return c["v"]
        if c["of"] is not self.saved:
            c["of"], c["saved"] = self.saved, self.tidy(copy.deepcopy(self.saved))
        c["t"], c["v"] = now, self.tidy(copy.deepcopy(self.ev)) != c["saved"]
        return c["v"]

    def other_unsaved(self):
        return [t.title for t in self.tabs if hasattr(t, "changed") and t.changed()]

    # ---------- frame ----------

    def frame(self):
        self.poll_job()
        bar_h = imgui.get_frame_height_with_spacing() + 10
        imgui.begin_child("##body", ImVec2(0, -bar_h))
        if imgui.begin_tab_bar("##tabs", imgui.TabBarFlags_.fitting_policy_scroll | imgui.TabBarFlags_.tab_list_popup_button):
            for t in self.tabs:
                flags = imgui.TabItemFlags_.set_selected if self.want_tab == t.title else 0
                if imgui.begin_tab_item(t.title, None, flags)[0]:
                    imgui.begin_child("##tab", ImVec2(0, 0))
                    self.draw_tab(t)
                    imgui.end_child()
                    imgui.end_tab_item()
            imgui.end_tab_bar()
        self.want_tab = None
        imgui.end_child()
        imgui.separator()
        busy = self.job is not None
        dirty = self.dirty()
        imgui.align_text_to_frame_padding()
        if self.balance:
            self.balance_bar(dirty)
            return
        if busy:
            imgui.text_colored(U.WARN, "Building the data patch (about a minute)...")
        elif dirty:
            imgui.text_colored(U.EDITED, "Unsaved changes in events.json. " + self.status)
        else:
            imgui.text_disabled(self.status or "events.json is saved.")
        w = 110
        imgui.same_line(imgui.get_window_width() - 2 * w - 250)
        ch, v = imgui.checkbox("Uncompressed (fast)", bool(self.ev.get("uncompressedPatch")))
        if ch:
            if v:
                self.ev["uncompressedPatch"] = True
            else:
                self.ev.pop("uncompressedPatch", None)
        U.hover("Save without CRILAYLA compression: about 10 s instead of 35 s, patch about 14 MB. Needs the PMU launcher "
                "(its stub raises both of the game's 4 MiB patch limits to 64 MiB).")
        imgui.same_line(imgui.get_window_width() - 2 * w - 250 - 2 * 150 - 16)
        if U.button("Import package...", not busy, 150):
            self.packages.ask_import()
        U.hover("Review a balance package someone sent: every change with a tick box. Applying only changes this "
                "working copy; Save makes it live.")
        imgui.same_line()
        if U.button("Export package...", not busy, 150):
            self.packages.open_export()
        U.hover("Your balance changes since the last save, as a package file to send.")
        imgui.same_line(imgui.get_window_width() - 2 * w - 30)
        if U.button("Revert", not busy and dirty, w):
            self.dlg.ask("Undo every events.json change since the last save?", self.revert)
        imgui.same_line()
        if U.button("Save" if not busy else "Saving...", not busy, w):
            self.save()
        if imgui.is_key_chord_pressed(imgui.Key.mod_ctrl | imgui.Key.s) and not busy:
            self.save()
        self.packages.draw()
        self.dlg.draw()
        self.exit_check()

    def balance_bar(self, dirty):
        """the balance suite's bottom bar: no Save; changes leave as a package"""
        if dirty:
            imgui.text_colored(U.EDITED, "Changed since the master (not exported yet). " + self.status)
        else:
            imgui.text_disabled(self.status or "No changes since the master.")
        w = 110
        imgui.same_line(imgui.get_window_width() - w - 260 - 30)
        if U.button("Export balance package...", dirty, 260):
            self.packages.open_export()
        U.hover("Your changes since the master as a package file for the server owner, who reviews each change "
                "before taking it.")
        imgui.same_line()
        if U.button("Revert", dirty, w):
            self.dlg.ask("Undo every change since the master?", self.revert)
        self.packages.draw()
        self.dlg.draw()
        self.exit_check()

    def draw_tab(self, t):
        st = imgui.internal.ErrorRecoveryState()
        imgui.internal.error_recovery_store_state(st)
        try:
            t.draw()
        except Exception:
            imgui.internal.error_recovery_try_to_recover_state(st)
            err = traceback.format_exc()
            if getattr(t, "_last_err", None) != err:
                t._last_err = err
                print(err, file=sys.stderr)
            U.colored(U.BAD, "This tab hit an error (the rest of the suite still works):\n\n" + err)

    # ---------- closing ----------

    def confirm_exit(self):
        """hello_imgui: the window's close button. Returns True to close now."""
        if self.exit_ok:
            return True
        self._exit_asked = True
        return False

    def exit_check(self):
        if not getattr(self, "_exit_asked", False):
            return
        self._exit_asked = False
        if self.job is not None:
            self.dlg.info("The data patch is still being built. Close the window when Save is done.")
            return
        pending = (["events.json"] if self.dirty(force=True) else []) + self.other_unsaved()
        if not pending:
            self.quit()
            return
        self.dlg.ask("Unsaved changes on: " + ", ".join(pending) + ".\nClose anyway?", self.quit, "Close", "Keep editing")

    def quit(self):
        self.exit_ok = True
        hello_imgui.get_runner_params().app_shall_exit = True

    # ---------- revert / save ----------

    def revert(self):
        self.ev = copy.deepcopy(self.saved)
        for t in self.tabs:
            if hasattr(t, "reset"):
                t.reset()
        self.status = "Reverted."

    @staticmethod
    def events_stamp():
        try:
            st = os.stat(E.EVENTS)
            return st.st_mtime_ns, st.st_size
        except OSError:
            return None

    def save(self):
        if self.job is not None:
            return
        if self.events_stamp() != self.ev_stamp:
            self.dlg.error("events.json was changed outside this window since it was opened (a script, an import or "
                           "another suite). Saving now would undo that change, so nothing was saved. Close the "
                           "suite and open it again, then redo your unsaved edits.")
            return
        ev = self.tidy(copy.deepcopy(self.ev))
        try:
            for t in self.tabs:
                if hasattr(t, "check"):
                    t.check(ev)
            E.validate(ev)
        except ValueError as err:
            self.dlg.error(str(err))
            return
        result = {}

        def work():
            try:
                from . import rotation as R
                fx = os.path.join(ROOT, "fixtures")
                os.makedirs(fx, exist_ok=True)
                tmp_ev = E.EVENTS + ".building"
                E.save(ev, tmp_ev)  # build from a copy; events.json is only replaced once the patch is written
                tmp = os.path.join(fx, OUT_PATCH + ".building")
                R.main(G.capture(), tmp, events=tmp_ev)
                os.replace(tmp, os.path.join(fx, OUT_PATCH))
                os.replace(tmp_ev, E.EVENTS)
                result["prices"] = self.write_gacha_prices(ev)
                from . import newweapons
                result["files"] = newweapons.deliver(ev)
                try:  # the balance suite's master (served at /launcher/balance)
                    from . import balance
                    balance.write_master(ROOT)
                except OSError as err:
                    result["master"] = str(err)
            except (Exception, SystemExit) as err:  # the builders exit on bad specs: show it, keep the window open
                result["error"] = err
                for p in (E.EVENTS + ".building", os.path.join(ROOT, "fixtures", OUT_PATCH + ".building")):
                    if os.path.exists(p):
                        os.remove(p)

        th = threading.Thread(target=work, daemon=True)
        th.start()
        self.job = (th, result, ev)

    def poll_job(self):
        if self.job is None or self.job[0].is_alive():
            return
        _, result, ev = self.job
        self.job = None
        if "error" in result:
            self.status = "Saving failed."
            self.dlg.error(f"Saving failed (nothing was changed): {result['error']}")
            return
        restart = self.point_config(result["prices"])
        self.saved = copy.deepcopy(ev)
        self.ev_stamp = self.events_stamp()
        self.status = "Saved " + datetime.now().strftime("%H:%M:%S") + "."
        msg = "Saved. Players get the changes at their next login."
        size = os.path.getsize(os.path.join(ROOT, "fixtures", OUT_PATCH))
        if size > E.PATCH_CAP:  # the launcher stub's download limit
            msg += (f"\n\nWARNING: the patch is {size:,} bytes, over the launcher's {E.PATCH_CAP >> 20} MiB download "
                    "limit: players will not get it. Undo some table changes.")
        elif size > E.GAME_PATCH_CAP:
            msg += (f"\n\nNote: the patch is {size:,} bytes, over the game's own 4 MiB limit. Only players who start "
                    "through the PMU launcher can load it.")
        changed, removed, skipped, report = result.get("files", ([], [], [], []))
        if changed or removed:
            msg += (f"\n\nLauncher files: {len(changed)} delivered and {len(removed)} taken back (new weapons' icons and "
                    "texts, copied motions; Launcher Files lists them).")
        if report:
            msg += "\nMotions: " + "; ".join(report)
        if skipped and ev.get("newWeapons"):
            msg += f"\nNo room for new weapon names in: {', '.join(skipped)} (those players see them unnamed)."
        if restart:
            msg += "\n\nconfig.json was updated: restart the server once for it to use the new files."
        self.dlg.info(msg)

    def write_gacha_prices(self, ev):
        """Server-side prices per slot. Returns True when they differ from the built-in gacha.json."""
        g = json.load(open(os.path.join(ROOT, "srv", "gacha.json"), encoding="utf-8"))
        changed = False
        for slot, t, i in self.slots:
            if i or slot >= len(g["banners"]):
                continue
            e = ev["banners"][t][0]
            b = g["banners"][slot]
            if (b["price"], b["price10"]) != (e["price"], e["price10"]):
                b["price"], b["price10"] = e["price"], e["price10"]
                changed = True
        path = os.path.join(ROOT, OUT_GACHA)
        if changed:
            with open(path + ".tmp", "w", encoding="utf-8") as f:
                json.dump(g, f, ensure_ascii=False, separators=(",", ":"))
            os.replace(path + ".tmp", path)
        return changed

    def point_config(self, prices):
        """config.json: dataDownload -> our patch, gachaFile -> our prices (or back to built-in). True if changed."""
        c = json.load(open(CONFIG, encoding="utf-8"))
        want = {"dataDownload": OUT_PATCH}
        if prices:
            want["gachaFile"] = OUT_GACHA
        elif c.get("gachaFile") == OUT_GACHA:  # only undo our own setting, never a gachaFile set by hand
            want["gachaFile"] = ""
        if all(c.get(k, "") == v for k, v in want.items()):
            return False
        c.update(want)
        with open(CONFIG + ".tmp", "w", encoding="utf-8") as f:
            json.dump(c, f, indent=2)
        os.replace(CONFIG + ".tmp", CONFIG)
        return True


# ---------------------------------------------------------------- Campaigns

def mult_input(label, d, key, what):
    """A percent-on-top field shown as a multiplier (900 -> 10)."""
    ch, v = U.num_input(label, 1 + d[key] / 100, float, 1, 1000, width=80)
    if ch:
        d[key] = int(round((v - 1) * 100))


def date_input(label, d, key, width=170):
    """A JST date text field; red while it does not parse."""
    try:
        E.parse_date(d.get(key, ""))
        ok = True
    except ValueError:
        ok = False
    if not ok:
        imgui.push_style_color(imgui.Col_.frame_bg, ImVec4(0.55, 0.12, 0.12, 1))
    ch, t = U.text_input(label, d.get(key, ""), width, "YYYY/M/D HH:MM")
    if not ok:
        imgui.pop_style_color()
        U.hover("Not a date: use YYYY/M/D HH:MM (Japan time)")
    if ch:
        d[key] = t.strip()


class CampaignsTab:
    title = "Campaigns"

    def __init__(self, app):
        self.app = app

    def draw(self):
        ev = self.app.ev
        s, g, h, lm = ev["startDash"], ev["gboDays"], ev["hangar"], ev["limitedMissions"]
        imgui.separator_text("Start Dash (every player; multipliers, 1 = normal)")
        if U.form("sd"):
            U.row("On")
            ch, v = imgui.checkbox("##sd_on", bool(s["on"]))
            if ch:
                s["on"] = 1 if v else 0
            U.row("Days shown")
            ch, v = U.num_input("##sd_days", s["days"], int, 1, 99, width=80)
            if ch:
                s["days"] = v
            for k, n in (("dp", "DP x"), ("exp", "EXP x"), ("cp", "CP x"), ("containers", "Containers x")):
                U.row(n)
                mult_input(f"##sd_{k}", s, k, n)
            U.row("Daily missions x")
            ch, v = U.num_input("##sd_missions", s["missions"], int, 1, 99, width=80)
            if ch:
                s["missions"] = v
            imgui.end_table()
        U.note("The server keeps everyone on day 1-2 of the count, so it never runs out.")

        imgui.separator_text("Hangar Enhancement (3x recycle points, better Great/Howling odds)")
        if U.form("hg"):
            U.row("On")
            ch, v = imgui.checkbox("##hg_on", bool(h["on"]))
            if ch:
                h["on"] = v
            U.row("Ends")
            date_input("##hg_end", h, "end")
            imgui.end_table()

        imgui.separator_text("Progression (paint unlock, hangar time, Expansion Facility engineers, badges, quit penalty)")
        pr = {**E.PROGRESSION_STOCK, **ev.get("progression", {})}
        changed = False
        if U.form("pr"):
            U.row("Paint unlocks at rank")
            ch, v = U.num_input("##pr_paint", pr["paintFromRank"], int, 1, 15, width=80)
            if ch:
                pr["paintFromRank"], changed = v, True
            imgui.same_line()
            imgui.text_disabled("1 = from the start, 3 = Lance Corporal (stock)")
            U.row("Hangar hours")
            ch, v = U.num_input("##pr_hangar", pr["hangarHours"], int, 5, 70, width=80)
            if ch:
                pr["hangarHours"], changed = v, True
            imgui.same_line()
            imgui.text_disabled(f"stock 70; skip = {max(1, -(-int(pr['hangarHours']) // 5))} Mechanic Tickets (5 h each)")
            U.row("Hangar boost steps max")
            ch, v = U.num_input("##pr_boost", pr["hangarBoostMax"], int, 9, 999, width=80)
            if ch:
                pr["hangarBoostMax"], changed = v, True
            imgui.same_line()
            imgui.text_disabled("stock 9 (= 10x); the game still stops at what fills the MS. Needs the launcher's stub")
            U.row("Engineers give Lv5 only")
            ch, v = imgui.checkbox("##pr_lv5", bool(pr["engineersLv5Only"]))
            if ch:
                pr["engineersLv5Only"], changed = v, True
            U.row("Engineer use goals %")
            ch, v = U.num_input("##pr_goals", pr["engineerGoalPercent"], int, 1, 100, width=80)
            if ch:
                pr["engineerGoalPercent"], changed = v, True
            imgui.same_line()
            imgui.text_disabled("uses needed for each engineer's DP / coin / Great Success bonus; 100 = stock")
            U.row("Every outfit in battle")
            ch, v = imgui.checkbox("##pr_clothes", bool(pr["clothesEverywhere"]))
            if ch:
                pr["clothesEverywhere"], changed = v, True
            imgui.same_line()
            imgui.text_disabled("T-shirts, event hats etc. wearable in ground and space battles (balaclava in space)")
            U.row("Badges in one match")
            ch, v = imgui.checkbox("##pr_badges", bool(pr["badgesEasy"]))
            if ch:
                pr["badgesEasy"], changed = v, True
            imgui.same_line()
            imgui.text_disabled("Badge Challenge: one saved match earns a badge (a win for Wins badges, any match for score ones)")
            U.row("Quit penalty")
            ch, v = imgui.checkbox("##pr_quit", bool(pr["quitPenalty"]))
            if ch:
                pr["quitPenalty"], changed = v, True
            imgui.same_line()
            imgui.text_disabled("off = no retire points, sortie bans or reward cuts in the game (system_param BR_ENABLE)")
            U.row("Group sortie in Quick Match")
            ch, v = imgui.checkbox("##pr_qgroups", bool(pr["quickGroups"]))
            if ch:
                pr["quickGroups"], changed = v, True
            imgui.same_line()
            imgui.text_disabled("off = Quick is solo like Rated: no \"with friends\" at the Sortie Counter (menu script via the launcher)")
            imgui.end_table()
        if changed:
            ev["progression"] = pr
        U.note("Paint unlock = force_class_unlock_param; the 0-255 paint sliders come from the launcher's stub DLL.")

        imgui.separator_text("Global skills (every suit, every level, new suits too)")
        gs = dict(ev.get("globalSkills") or {})
        skills = list(gs.get("skills") or [])
        enh = bool(gs.get("enhancement78"))
        gchanged = False
        N = self.app.N
        ch, v = imgui.checkbox("Use Hangar Enhancement stages 7 and 8##gs_enh", enh)
        if ch:
            enh, gchanged = v, True
        imgui.same_line()
        imgui.text_disabled("empties stages 7-8 on every suit (never reachable in the stock game) and makes them free")
        cap = 5 if enh else 3
        for k, code in enumerate(skills):
            where = ("Enhancement stage " + str(7 + k)) if enh and k < 2 else                     (f"hidden slot {30 + (k - 2 if enh else k)}" if k < cap else "over the limit: not used")
            imgui.bullet_text(f"{N.skill(code) if not str(code).startswith('#') else N.skill_by_id(int(code[1:]))}")
            imgui.same_line()
            imgui.text_disabled(where)
            imgui.same_line()
            if imgui.small_button(f"remove##gs{k}"):
                skills.pop(k)
                gchanged = True
                break
        if len(skills) < cap:
            ch, v = U.pick("##gs_add", "add a skill ...", lambda: [(N.skill(c), c) for c in N.skills], 380)
            if ch and v and v not in skills:
                skills.append(v)
                gchanged = True
        if gchanged:
            gs = {"skills": skills, "enhancement78": enh}
            if skills or enh:
                ev["globalSkills"] = gs
            else:
                ev.pop("globalSkills", None)
        U.note("Stages 7-8: the game turns each enhancement slot on by itself when its cost is within the suit's points "
               "(Forced Deploy on 5-star suits is stage 1 at 0 points), so these are on from the start and show in the "
               "enhancement list (untested how the screen shows them). Hidden slots 30-32: always on, never shown. A skill "
               "of the same family as one the suit already has may replace it or be replaced (higher level wins): pick "
               "skills suits don't carry, or tune a copy in Skill Tuning. Every carrier of a skill shares its tuning.")

        imgui.separator_text("HARO Facilities menu (lobby only; gray in queues, rooms and inside facilities)")
        from . import uiscript
        cur = [e for e in ev.get("lobbyShortcuts") or [] if e in uiscript.FACILITIES]
        names = {"sortie": "Sortie Counter", "supply": "Supply Counter", "clanTerminal": "Clan Terminal",
                 "clanCamp": "Clan Camp", "hangar": "Hangar", "simulator": "Battle Simulator", "salon": "Beauty Salon",
                 "rewards": "Rewards Center"}
        for i, key in enumerate(uiscript.FACILITIES):
            if i % 4:
                imgui.same_line()
            ch, v = imgui.checkbox(f"{names.get(key, key)}##fac_{key}", key in cur)
            if ch:
                cur = cur + [key] if v else [e for e in cur if e != key]
                ev["lobbyShortcuts"] = cur
        U.note("Rows appear in the order they were ticked. The stub opens them as if the NPC was talked to.")

        imgui.separator_text("Bonus Days (also runs the Limited Missions below)")
        if U.form("gd"):
            U.row("Starts")
            date_input("##gd_start", g, "start")
            U.row("Ends")
            date_input("##gd_end", g, "end")
            imgui.same_line()
            if imgui.button("Next first Thu-Sun"):
                a, b = G.next_gbo_days(G.jst_now())
                g["start"], g["end"] = G.fmt(a), G.fmt(b)
            for k, n in (("dp", "DP x"), ("exp", "EXP x"), ("cp", "CP x")):
                U.row(n)
                mult_input(f"##gd_{k}", g, k, n)
            imgui.end_table()

        imgui.separator_text("Limited Missions")
        if U.form("lm"):
            U.row("Mission set")
            ch, v = U.num_input("##lm_set", lm["set"], int, 1, 999, width=80)
            if ch:
                lm["set"] = v
            U.row("Starts")
            date_input("##lm_start", lm, "start")
            U.row("Ends")
            date_input("##lm_end", lm, "end")
            imgui.end_table()
        U.note("Dates are Japan time (JST), YYYY/M/D HH:MM.")

    def check(self, ev):
        for what, d, keys in (("Hangar Enhancement", ev["hangar"], ["end"]), ("Bonus Days", ev["gboDays"], ["start", "end"]),
                              ("Limited Missions", ev["limitedMissions"], ["start", "end"])):
            for k in keys:
                try:
                    E.parse_date(d[k])
                except ValueError:
                    raise ValueError(f"{what}: {d[k]!r} is not a date (YYYY/M/D HH:MM)")


# ---------------------------------------------------------------- Banners

class BannersTab:
    title = "Banners"

    def __init__(self, app):
        self.app = app
        self.sel = None
        self.art = ""
        self.swap_to = ""
        self.dialog = None  # pending file dialog

    def entry(self):
        if self.sel is None:
            return None, None
        slot, t, i = self.app.slots[self.sel]
        return self.app.ev["banners"][t][i], t

    def art_list(self):
        e, t = self.entry()
        if not e:
            return []
        swap = self.app.ev.get("stepArt", {}).get(t, {})
        out = [e["banner"]] if e["banner"] else []
        for x in self.app.step_art.get(t, []):
            x = swap.get(x, x)
            if x not in out:
                out.append(x)
        return out

    def draw(self):
        app = self.app
        ws = U.search("##bsearch", "Search banners (table, id, image, status)")
        now = G.jst_now()
        rows = []
        for k, (slot, t, i) in enumerate(app.slots):
            e = app.ev["banners"][t][i]
            try:
                a, b = E.parse_date(e["firstday"]), E.parse_date(e["lastday"])
                st = "live" if a <= now < b else "upcoming" if now < a else "ended"
            except ValueError:
                st = "bad date"
            kind = E.SLOT_TYPES[slot] if slot < len(E.SLOT_TYPES) else "never shown"
            vals = (slot, kind, t, e["uid"], e["firstday"], e["lastday"], e["banner"] or "-", e["price"], e["price10"], st)
            if U.matches(ws, *vals):
                rows.append((k, vals))
        if U.begin_table("##banners", 10, 260):
            U.columns(("Slot", 40), ("Shown as", 130), ("Table", 110), ("Banner id", 80), "Starts", "Ends",
                      ("Image", 90), ("1 pull", 55), ("10 pulls", 65), ("", 75))
            for k, vals in rows:
                imgui.table_next_row()
                imgui.table_set_column_index(0)
                if imgui.selectable(f"{vals[0]}##b{k}", self.sel == k, imgui.SelectableFlags_.span_all_columns)[0]:
                    self.sel = k
                    arts = self.art_list()
                    self.art = arts[0] if arts else ""
                for c, v in enumerate(vals[1:], 1):
                    imgui.table_set_column_index(c)
                    if c == 9:
                        imgui.text_colored(U.GOOD if v == "live" else U.BAD if v == "bad date" else U.GRAY, v)
                    else:
                        imgui.text_unformatted(str(v))
            imgui.end_table()
        e, t = self.entry()
        imgui.separator_text("Selected banner")
        if not e:
            U.note("Pick a banner in the list.")
        else:
            if U.form("bed", 160):
                U.row("Starts")
                date_input("##firstday", e, "firstday")
                U.row("Ends")
                date_input("##lastday", e, "lastday")
                imgui.same_line()
                if imgui.small_button("End = Shown end"):
                    e["displaylastday"] = e["lastday"]
                U.row("Shown end")
                date_input("##displaylastday", e, "displaylastday")
                U.row("Image", "camp_NNNN, or empty")
                ch, v = U.text_input("##banner", e["banner"], 120)
                if ch:
                    e["banner"] = v.strip()
                U.row("1 pull (tokens)")
                ch, v = U.num_input("##price", e["price"], int, 0, 99999)
                if ch:
                    e["price"] = v
                U.row("10 pulls (tokens)")
                ch, v = U.num_input("##price10", e["price10"], int, 0, 999999)
                if ch:
                    e["price10"] = v
                imgui.end_table()
            self.draw_art(t)
        imgui.spacing()
        U.note("The game has 11 banner slots, and the slot decides how a banner is shown (Shown as). Step-ups show one "
               "image per step: pick it in the art list.")
        if imgui.collapsing_header("What to expect (notes)"):
            U.note(G.NOTES)

    def draw_art(self, t):
        imgui.separator_text("Banner art (1280x720)")
        arts = self.art_list()
        ch, v = U.choice("Image##art", self.art, arts, 160)
        if ch:
            self.art = v
        imgui.same_line()
        if U.button("Preview", bool(self.art)):
            self.preview()
        imgui.same_line()
        if U.button("Set art from PNG/DDS...", bool(self.art) and self.dialog is None):
            from imgui_bundle import portable_file_dialogs as pfd
            self.dialog = pfd.open_file("1280x720 image", "", ["PNG or DDS image", "*.png *.dds", "All files", "*"])
        imgui.same_line()
        if U.button("Remove my art", bool(self.art)):
            self.remove_art()
        if self.dialog is not None and self.dialog.ready(0):
            files = self.dialog.result()
            self.dialog = None
            if files:
                self.set_art(files[0])
        imgui.text("Step image ->")
        imgui.same_line()
        ch, v = U.text_input("##swapto", self.swap_to, 110, "camp_NNNN")
        if ch:
            self.swap_to = v
        imgui.same_line()
        if imgui.button("Use"):
            self.swap_step_art(t)

    def art_path(self, name, loose=True):
        from . import gamecpk
        rel = f"ui/icon/MON/MON_{name}_US.gbo"
        return os.path.join(gamecpk.GAME_DIR, gamecpk.OVERRIDE, rel) if loose else rel

    def preview(self):
        import tempfile
        try:
            from . import gamecpk
            from . import iconfile
            data = iconfile.xor(gamecpk.read(self.art_path(self.art, False)), iconfile.load_key())
            if data[:4] == b"DDS ":
                data = iconfile.dds_to_png(data, 2)
        except (OSError, KeyError, AssertionError, ImportError, ValueError) as err:
            self.app.dlg.error(f"Could not read {self.art}: {err}")
            return
        p = os.path.join(tempfile.gettempdir(), f"pmu_{self.art}.png")
        with open(p, "wb") as f:
            f.write(data)
        os.startfile(p)

    def set_art(self, src):
        import struct
        from . import iconfile
        data = open(src, "rb").read()
        if data[:8] == b"\x89PNG\r\n\x1a\n":
            w, h = struct.unpack(">II", data[16:24])
            fmt_ok = True
        elif data[:4] == b"DDS ":
            w, h, cc = iconfile.dds_info(data)
            fmt_ok = cc in (b"DXT1", b"DXT5")
        else:
            self.app.dlg.error("That file is not a PNG or DDS image.")
            return
        dst = self.art_path(self.art)

        def write():
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with open(dst + ".tmp", "wb") as f:
                f.write(iconfile.xor(data, iconfile.load_key()))
            os.replace(dst + ".tmp", dst)
            self.app.dlg.info(f"Written to\n{dst}\n\nThe game shows it after a restart. To give it to every player, "
                              "deliver it in Launcher Files > This PC's overrides.")

        warnings = []
        if not fmt_ok:
            warnings.append("This DDS is not DXT1/DXT5 (the game's own banners are DXT1).")
        if (w, h) != (1280, 720):
            warnings.append(f"The image is {w}x{h}, banners are 1280x720.")
        if os.path.isfile(dst):
            warnings.append(f"You already have art for {self.art}; it gets replaced.")
        if warnings:
            self.app.dlg.ask("\n".join(warnings) + "\nUse it anyway?", write)
        else:
            write()

    def remove_art(self):
        p = self.art_path(self.art)
        if not os.path.isfile(p):
            self.app.dlg.info(f"{self.art} has no art of yours (it uses the game's).")
            return
        self.app.dlg.ask(f"Delete your art for {self.art}? The game's own image comes back.", lambda: os.remove(p))

    def swap_step_art(self, t):
        ev, old, new = self.app.ev, self.art, self.swap_to.strip()
        if not t or not E.step_table(t):
            self.app.dlg.info("Only step-up banners have step images. For the others use the Image field.")
            return
        if not new.startswith("camp_") or len(new) != 9 or not new[5:].isdigit():
            self.app.dlg.error("Enter the new image as camp_NNNN, e.g. camp_0040.")
            return
        swap = ev.setdefault("stepArt", {}).setdefault(t, {})
        originals = [k for k in self.app.step_art.get(t, []) if swap.get(k, k) == old]
        if not originals:
            self.app.dlg.info(f"{old} is the banner's own image, not a step image: use the Image field.")
            return
        for k in originals:
            if new == k:
                swap.pop(k, None)
            else:
                swap[k] = new
        self.art = new

    def tidy(self, ev):
        sa = ev.get("stepArt")
        if sa is not None:
            for t in [t for t, v in sa.items() if not v]:
                del sa[t]
            if not sa:
                ev.pop("stepArt")

    def check(self, ev):
        for slot, t, i in self.app.slots:
            e = ev["banners"][t][i]
            for c in ("firstday", "lastday", "displaylastday"):
                try:
                    E.parse_date(e[c])
                except ValueError:
                    raise ValueError(f"Banner {e['uid']} ({t}): {e[c]!r} is not a date")
            if E.parse_date(e["lastday"]) <= E.parse_date(e["firstday"]):
                raise ValueError(f"Banner {e['uid']} ({t}) ends before it starts.")
            if e["banner"] and not e["banner"].startswith("camp_"):
                raise ValueError(f"Banner {e['uid']} ({t}): Image must look like camp_0005 (or be empty).")

    def reset(self):
        self.sel = None


# ---------------------------------------------------------------- Battle Simulator

class PveTab:
    title = "Battle Simulator"

    def __init__(self, app):
        from . import pvesim
        self.app = app
        self.pvesim = pvesim
        P = app.P
        self.code = P.current[0] if P.current else None
        self.waves = None  # the wave editor's working copy
        a = P.ais
        new = [k for k in a if k.startswith(("AI:汎用_万能", "AI:汎用_格闘", "AI:汎用_射撃", "AI:支援2"))]
        boss = [k for k in a if pvesim.ai_label(k).startswith("Boss")]
        self.ai_order = new + boss + [k for k in a if k not in new and k not in boss]
        self.unit_opts = [(P.unit_label(u), u) for u in P.units()]

    def m(self, create=False):
        pv = self.app.ev.setdefault("pve", {}) if create else self.app.ev.get("pve", {})
        ms = pv.setdefault("missions", {}) if create else pv.get("missions", {})
        return ms.setdefault(str(self.code), {}) if create else ms.get(str(self.code), {})

    def put(self, key, value, base):
        if value == base or (isinstance(base, float) and isinstance(value, (int, float)) and abs(value - base) < 1e-6):
            self.m(True).pop(key, None)
        else:
            self.m(True)[key] = value

    def draw(self):
        app, P = self.app, self.app.P
        ev = app.ev
        rank = bool(ev.get("pve", {}).get("rankingUpload", P.ranking))
        ch, v = imgui.checkbox("Send Battle Simulator times to the Steam leaderboards (keep off)", rank)
        if ch:
            ev.setdefault("pve", {})["rankingUpload"] = 1 if v else 0
        codes = P.current + sorted(int(c) for c in ev.get("pve", {}).get("missions", {})
                                   if int(c) not in P.current and int(c) in P.missions)
        ms = ev.get("pve", {}).get("missions", {})
        opts = [(P.mission_label(c, int(ms.get(str(c), {}).get("map", 0)) or None) + ("  (edited)" if str(c) in ms else ""), c)
                for c in codes]
        if self.code not in codes and codes:
            self.code = codes[0]
        if self.code is None:
            U.note("No Battle Simulator missions in the data.")
            return
        ch, v = U.pick("Mission", next((t for t, c in opts if c == self.code), ""), opts, 420)
        if ch:
            self.code, self.waves = v, None
        imgui.same_line()
        if imgui.button("Reset mission"):
            ev.get("pve", {}).get("missions", {}).pop(str(self.code), None)
            self.waves = None
            app.status = "Mission back to the game's own (not saved yet)."
        base, m = P.missions[self.code], self.m()

        if U.form("pvem", 200):
            U.row("Time limit (seconds)", "The game's own: 480 = 8 min")
            ch, v = U.num_input(f"##time{self.code}", m.get("timeLimit", base["time"]), int, 30, 3600)
            if ch:
                self.put("timeLimit", v, base["time"])
            U.row("Map")
            mp = int(m.get("map", base["map"]))
            ch, v = U.pick("##map", f"{E.PVE_MAPS.get(mp, mp)} [{mp}]", [(f"{n} [{c}]", c) for c, n in E.PVE_MAPS.items()], 300)
            if ch and v != mp:
                self.set_map(v, None)
            U.row("Layout from", "Which mission's spawn layout the map uses (big bosses need the giant navmesh).")
            lays = P.layouts(mp)
            cur_lay = int(m.get("layoutFrom", self.code if mp == base["map"] else (lays[0] if lays else 0)))
            ch, v = U.choice("##layout", cur_lay, [(P.layout_label(c), c) for c in lays], 480)
            if ch:
                self.set_map(mp, v)
            U.row("Music")
            ch, v = U.pick("##music", m.get("music", base["music"]), [(x, x) for x in P.music], 220, free_text=True)
            if ch:
                self.put("music", v, base["music"])
            U.row("Boss music")
            ch, v = U.pick("##bmusic", m.get("bossMusic", base["bossMusic"]), [(x, x) for x in P.music], 220, free_text=True)
            if ch:
                self.put("bossMusic", v, base["bossMusic"])
            U.row("Enemy HP with 2+ players x")
            ch, v = U.num_input(f"##hp{self.code}", m.get("multiHp", base["multiHp"]), float, 0.1, 20)
            if ch:
                self.put("multiHp", float(v), base["multiHp"])
            U.row("Waves")
            waves = m.get("waves", base["waves"])
            imgui.text(f"{len(waves)} wave(s)" + (" (edited)" if "waves" in m else ""))
            imgui.same_line()
            if imgui.small_button("Edit waves..." if self.waves is None else "Close the wave editor"):
                self.waves = copy.deepcopy(waves) if self.waves is None else None
            imgui.end_table()

        if self.waves is not None:
            self.draw_waves(base)

        imgui.separator_text("Suits")
        spawned = {int(e) for w in m.get("waves", base["waves"]) for e in w["enemies"]}
        if U.begin_table("##pvesuits", 6, 12 * (imgui.get_frame_height_with_spacing() + 2) + 30,
                         flags=imgui.TableFlags_.sizing_fixed_fit):
            U.columns(("Slot", 140), "Suit", ("Level", 70), "Main weapon", "Melee weapon", "AI")
            for k in range(12):
                imgui.push_id(f"s{self.code}_{k}")
                self.draw_slot(k, base, m, spawned)
                imgui.pop_id()
            imgui.end_table()
        U.note("Slots 1-3 are the suits players pick (AI allies fill empty ones). Enemies 1-9 are the enemy types the "
               "mission's waves spawn (the wave editor sets how many of each, per wave). Level: 1-3 = full player stats; "
               "50 and up = the weaker versions enemies normally use. Bosses, flight suits and space-only suits need the "
               "right map (bosses: the PvE maps). AI allies can't use Flight Mode or flap boosting.")

    def set_map(self, mp, lay):
        P, base = self.app.P, self.app.P.missions[self.code]
        lays = P.layouts(mp)
        if lay is None:
            lay = self.code if mp == base["map"] else (lays[0] if lays else None)
        m = self.m(True)
        if mp == base["map"] and lay == self.code:
            m.pop("map", None)
            m.pop("layoutFrom", None)
            return
        m["map"] = mp
        if lay is not None and lay != (lays[0] if lays else None):
            m["layoutFrom"] = lay
        else:
            m.pop("layoutFrom", None)

    def slot_now(self, k, base, m):
        s = base["slots"][k]
        if str(k) in m.get("suits", {}):
            u, lv, main, melee, ai = m["suits"][str(k)]
            return [u, lv, main, melee, E.ai_key(ai) if ai else (s[4] if s else "")]
        return list(s) if s else ["", "", "", "", ""]

    def set_slot(self, k, now, base):
        s = base["slots"][k]
        m = self.m(True)
        suits = m.setdefault("suits", {})
        if s and tuple(now) == tuple(s):
            suits.pop(str(k), None)
        else:
            suits[str(k)] = now
        if not suits:
            m.pop("suits")

    def draw_slot(self, k, base, m, spawned):
        P, sim = self.app.P, self.pvesim
        imgui.table_next_row()
        imgui.table_set_column_index(0)
        imgui.align_text_to_frame_padding()
        name = f"Player/ally {k + 1}" if k < 3 else f"Enemy {k - 2}"
        if k >= 3 and (k - 2) not in spawned:
            name += " (no wave)"
        edited = str(k) in m.get("suits", {})
        imgui.text_colored(U.EDITED, name) if edited else imgui.text(name)
        u, lv, main, melee, ai = self.slot_now(k, base, m)
        imgui.table_set_column_index(1)
        ch, v = U.pick("##unit", P.unit_label(u) if u else "", self.unit_opts, -1)
        if ch and v != u:
            lvs = sorted(P.levels.get(v, []))
            pk = [x for x in lvs if (x <= 3 if k < 3 else x >= 50)] or lvs
            lv = lv if lv in lvs else (pk[0] if pk else 1)
            mains, melees = P.weapon_choices(v, False), P.weapon_choices(v, True)
            main = main if main in mains else (mains[0] if mains else "")
            melee = melee if melee in melees else (melees[0] if melees else "")
            if not ai or ai.startswith(tuple("AI:" + n for n in sim.BOSS_AI)) or v in sim.BOSS_NAMES:
                ai = P.default_ai(v)
            self.set_slot(k, [v, lv, main, melee, ai], base)
            return
        if not u:
            return
        imgui.table_set_column_index(2)
        ch, v = U.choice("##lv", lv, sorted(P.levels.get(u, [])), -1)
        if ch:
            self.set_slot(k, [u, v, main, melee, ai], base)
        imgui.table_set_column_index(3)
        ch, v = U.pick("##main", P.weapon_label(main), [(P.weapon_label(w), w) for w in P.weapon_choices(u, False)], -1,
                       free_text=True)
        if ch:
            self.set_slot(k, [u, lv, v, melee, ai], base)
        imgui.table_set_column_index(4)
        ch, v = U.pick("##melee", P.weapon_label(melee), [(P.weapon_label(w), w) for w in P.weapon_choices(u, True)], -1,
                       free_text=True)
        if ch:
            self.set_slot(k, [u, lv, main, v, ai], base)
        imgui.table_set_column_index(5)
        ch, v = U.pick("##ai", sim.ai_label(ai) if ai else "", [(sim.ai_label(a), a) for a in self.ai_order], -1)
        if ch:
            self.set_slot(k, [u, lv, main, melee, v], base)

    def draw_waves(self, base):
        P = self.app.P
        waves = self.waves
        m = self.m()
        imgui.separator_text("Waves")
        ends = {1: "Kill count", 2: "Targets destroyed", 3: "Boss destroyed"}
        modes = {"none": "No targets", "all": "All ticked are targets", "random": "One ticked = random boss"}
        names = []
        for e in range(1, 10):
            sl = base["slots"][e + 2]
            su = m.get("suits", {}).get(str(e + 2))
            u = su[0] if su else sl[0] if sl else ""
            names.append(f"E{e} {P.unit_name(u)}" if u else f"E{e} (empty)")
        if imgui.begin_table("##waves", 13, imgui.TableFlags_.borders | imgui.TableFlags_.sizing_fixed_fit |
                             imgui.TableFlags_.scroll_x, ImVec2(0, 0)):
            for h in ["Wave", "Ends when", "Value", "Targets"] + names:
                imgui.table_setup_column(h)
            imgui.table_headers_row()
            for i, w in enumerate(waves):
                imgui.push_id(f"w{i}")
                imgui.table_next_row()
                imgui.table_set_column_index(0)
                imgui.text(str(i + 1))
                imgui.table_set_column_index(1)
                ch, v = U.choice("##end", w["endType"], [(t, k) for k, t in ends.items()], 140)
                if ch:
                    w["endType"] = v
                imgui.table_set_column_index(2)
                ch, v = U.num_input("##val", w["endVal"], int, 0, 999, width=50)
                if ch:
                    w["endVal"] = v
                imgui.table_set_column_index(3)
                ch, v = U.choice("##mode", w["target"], [(t, k) for k, t in modes.items()], 190)
                if ch:
                    w["target"] = v
                    if v == "none":
                        w["targets"] = []
                for e in range(1, 10):
                    imgui.table_set_column_index(3 + e)
                    n = int(w["enemies"].get(str(e), 0))
                    ch, v = U.num_input(f"##n{e}", n, int, 0, 99, width=44)
                    if ch:
                        if v:
                            w["enemies"][str(e)] = v
                        else:
                            w["enemies"].pop(str(e), None)
                    if w["target"] != "none":
                        imgui.same_line()
                        ch, t = imgui.checkbox(f"##t{e}", e in w["targets"])
                        if ch:
                            w["targets"] = sorted(set(w["targets"]) ^ {e})
                        U.hover("target")
                imgui.pop_id()
            imgui.end_table()
        if imgui.button("Add wave"):
            waves.append(copy.deepcopy(waves[-1]))
        imgui.same_line()
        if U.button("Remove last wave", len(waves) > 1):
            waves.pop()
        imgui.same_line()
        if imgui.button("Game's own waves"):
            waves[:] = copy.deepcopy(base["waves"])
        imgui.same_line()
        if imgui.button("OK##waves"):
            self.waves_ok(base)
        imgui.same_line()
        if imgui.button("Cancel##waves"):
            self.waves = None
        U.note("Kill count: Value = kills needed to move on (the game's Survival: 4, 4, 7). Targets destroyed: Value = how "
               "many targets. Boss destroyed: Value 1. 'One ticked = random boss' is how the Boss mission picks a random "
               "boss each wave. Ticks next to a count mark that enemy as a target. (empty) enemies need a suit below first.")

    def waves_ok(self, base):
        m = self.m()
        for i, w in enumerate(self.waves, 1):
            if not w["enemies"]:
                self.app.dlg.error(f"Wave {i} spawns nobody")
                return
            if w["target"] != "none" and not w["targets"]:
                self.app.dlg.error(f"Wave {i}: tick the target enemies")
                return
            for e in w["enemies"]:
                k = int(e) + 2
                if not base["slots"][k] and str(k) not in m.get("suits", {}):
                    self.app.dlg.error(f"Wave {i}: Enemy {e} has no suit yet (set one below)")
                    return
        if self.waves == base["waves"]:
            self.m(True).pop("waves", None)
        else:
            self.m(True)["waves"] = self.waves
        self.waves = None

    def tidy(self, ev):
        ms = ev.get("pve", {}).get("missions")
        if ms is None:
            return
        for c in [c for c, m in ms.items() if not any(not k.startswith("_") for k in m)]:
            del ms[c]

    def reset(self):
        self.waves = None


# ---------------------------------------------------------------- window

def load_fonts():
    """Segoe UI with Yu Gothic merged in (the tables' column names are Japanese)."""
    size = 16.0
    for path, merge in (("C:/Windows/Fonts/segoeui.ttf", False), ("C:/Windows/Fonts/YuGothM.ttc", True),
                        ("C:/Windows/Fonts/seguisym.ttf", True)):
        if not os.path.isfile(path):
            if not merge:
                hello_imgui.imgui_default_settings.load_default_font_with_font_awesome_icons()
                return
            continue
        p = hello_imgui.FontLoadingParams()
        p.inside_assets = False
        p.merge_to_last_font = merge
        hello_imgui.load_font(path, size, p)


def save_headless(app):
    """python tools/app.py --save: what the Save button does (checks, data patch, gacha prices, launcher files,
    config.json), without a window, for scripts. Messages go to stdout; exit 1 when nothing was saved."""
    out = []
    app.dlg.error = app.dlg.info = lambda msg, *a, **k: out.append(str(msg))
    app.save()
    if app.job is None:  # refused before building (a check failed)
        print("\n".join(out) or "Not saved.")
        return 1
    app.job[0].join()
    app.poll_job()
    print("\n".join(out))
    return 1 if app.status == "Saving failed." else 0


def import_headless(app, path):
    """python -m psu_suite --import PKG [--save]: what Import package + Apply does with every clean change ticked"""
    out = []
    app.dlg.error = app.dlg.info = lambda msg, *a, **k: out.append(str(msg))
    P = app.packages
    P.open_import(path)
    if P.imp is None:
        print("\n".join(out) or "Not imported.")
        return 1
    items = P.imp["items"]
    from psu import package as K
    print(f"{len(items)} changes: " + ", ".join(f"{sum(1 for i in items if i.state == s)} {s}"
                                            for s in (K.CLEAN, K.CONFLICT, K.ALREADY)))
    P.apply_import()
    print("\n".join(out + [app.status]))
    return 0 if P.imp is None and "failed" not in app.status.lower() else 1


def main():
    balance = "--balance" in sys.argv[1:]
    try:
        app = Suite(balance=balance)
    except (OSError, ValueError, KeyError) as err:
        print(f"Could not start: {err}")
        traceback.print_exc()
        return 1
    if "--import" in sys.argv[1:]:  # take a package's clean changes (the Import window's defaults), for scripts
        rc = import_headless(app, sys.argv[sys.argv.index("--import") + 1])
        if rc or "--save" not in sys.argv[1:]:
            if not rc:
                from . import events_build as _E
                _E.save(app.ev)  # without --save: events.json only, the patch is built at the next Save
                print("events.json written; Save builds the patch.")
            return rc
    if "--save" in sys.argv[1:]:
        return save_headless(app)
    rp = hello_imgui.RunnerParams()
    rp.app_window_params.window_title = TITLE if not balance else "PMU balance suite"
    if balance:
        app.status = os.environ.get("PSU_BALANCE_STATUS", "")
    rp.app_window_params.window_geometry.size = (1600, 980)
    rp.app_window_params.restore_previous_geometry = True
    rp.imgui_window_params.default_imgui_window_type = hello_imgui.DefaultImGuiWindowType.provide_full_screen_window
    rp.callbacks.show_gui = app.frame
    rp.callbacks.load_additional_fonts = load_fonts
    rp.callbacks.confirm_exit = app.confirm_exit
    rp.ini_folder_type = hello_imgui.IniFolderType.app_user_config_folder
    rp.ini_filename = "app.ini" if not balance else "balance.ini"
    if os.environ.get("PMU_SMOKE"):  # test: open every tab for a few frames, then quit (see tools/smoke.py)
        from . import smoke
        smoke.attach(app, rp)
    hello_imgui.run(rp)
    return 0


if __name__ == "__main__":
    sys.exit(main())
