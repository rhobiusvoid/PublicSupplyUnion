"""smoke.py - smoke test for app.py: draws every tab and sub-view for a few frames in a hidden window, then
quits and prints what failed. Nothing is saved (Save is never pressed; edits stay in memory).

    PMU_SMOKE=1 python tools/app.py
"""
import copy
import os
import sys
import traceback

from imgui_bundle import ImVec2, hello_imgui, imgui

FRAMES = 3


def steps(app):
    """[(name, fn)]: fn() draws something inside a window."""
    byname = {t.title: t for t in app.tabs}
    out = [(f"tab {t.title}", (lambda t=t: app.draw_tab_strict(t))) for t in app.tabs]
    wt = byname.get("Weapon Tuning")
    gd = byname.get("Game Data")
    ut = byname.get("Unit Changes")
    sv = byname.get("Saves")
    sit = byname.get("Situation Battles")
    qt = byname.get("Quick Events")
    pv = byname.get("Battle Simulator")

    def wt_all():
        for c in ("wg_gng_00_00", "at_gng_00_00", "wf_smb_02_00", "wc_gm3_00_00"):
            if c in wt.index:
                wt.draw_levels(c)
                wt.draw_firerate(c)
                wt.draw_unique(c)
                wt.draw_links(c)
                wt.draw_transplant(c)
        # a new weapon, made and drawn like the user would, then taken out again (in memory only)
        wt.nw_from, wt.nw_suit = "wa_efn_00_00", "pxy_00"
        before = list(app.ev.get("newWeapons", []))
        app.ev.setdefault("newWeapons", []).append({"code": "wa_pxy_99_99", "from": "wa_efn_00_00", "name": "Smoke",
                                                    "suits": ["pxy_00"]})
        app.register_new_weapons()
        wt.draw_new_form()
        wt.draw_weapon("wa_pxy_99_99")
        wt.draw_new("wa_pxy_99_99", wt.new_entry("wa_pxy_99_99"))
        wt.draw_levels("wa_pxy_99_99")
        wt.draw_firerate("wa_pxy_99_99")
        wt.draw_look("wa_pxy_99_99")
        wt.draw_links("wa_pxy_99_99")
        wt.draw_unique("wa_pxy_99_99")
        assert "wa_pxy_99_99" in app.N.all_weapons and app.N.weapon("wa_pxy_99_99").startswith("Smoke")
        app.ev["newWeapons"] = before
        if not before:
            app.ev.pop("newWeapons")
        app.weapon_tuning_deleted("wa_pxy_99_99")
        # shield bash tab (2026-12-17): a listed passive shield, one outside every loadout; the styles list
        for c in ("sh_gm__00_00", "sh_zk2_00_00"):
            assert wt.is_passive_shield(c)
            wt.draw_shield_bash(c)
        assert not wt.is_passive_shield("sh_hvg_00_00") and len(wt.bash_styles()) >= 20, len(wt.bash_styles())

    def wt_rows():
        """weaponRows editor on the built tables: a stock melee weapon on one suit (edited, then undone)"""
        import time
        t0 = time.time()
        while wt.preview()["data"] is None and wt.preview()["err"] is None and time.time() - t0 < 120:
            time.sleep(0.5)
        assert wt.preview()["err"] is None, wt.preview()["err"]
        before = copy.deepcopy(app.ev.get("weaponRows"))
        wt._rowsuit = {"at_gng_00_00": "gng_00"}
        wt.draw_own_rows("at_gng_00_00")
        wt.rows_entry("at_gng_00_00", True).setdefault("melee", {})["gng_00"] = {"#23": 120}
        wt.draw_own_rows("at_gng_00_00")
        wt.drop_rows_entry("at_gng_00_00", "melee", "gng_00")
        assert app.ev.get("weaponRows") == before, app.ev.get("weaponRows")
        for c in [w["code"] for w in app.ev.get("newWeapons", [])][:3]:
            wt.draw_own_rows(c)

    def gd_all():
        gd.unit = "gng_00" if "gng_00" in app.P.levels else app.P.units()[0]
        gd.draw_suits()
        gd.weapon = "wg_gng_00_00"
        gd.draw_weapons()
        gd.skill = 1039
        gd.draw_skills()
        gd.draw_effects()
        gd.melee_no, gd.melee_row = 1, 1
        gd.draw_melee()
        gd.melee_no, gd.melee_row = None, 525  # Marasai #70 <- GM II Weapon Tester row 530, down swing
        gd._swing = {"src": 530, "dirs": {1}, "motion": True}
        by_no = {}
        for c, x in zip(gd.wt.codes, gd.wt.urows):
            if x[gd.wt.ix["弾タイプ"]] == 11:
                by_no.setdefault(x[gd.wt.ix["個別パラメータID"]], []).append(c)
        imgui.set_next_item_open(True)
        gd.draw_swing_copy(525, gd.infight[525], by_no)
        assert gd.row_now(525)[0] == gd.infight[525][0]
        gd.file, gd.table, gd.row = "unit_param.bin", "COMMON", 0
        gd.draw_tables()

    def ut_all():
        units = ut.units()
        if not units:
            units.append({"code": "gng_00", "level": 1})
        ut.cur = 0
        u = units[0]
        row = ut.game_row(u["code"], u.get("level", 1))
        lc = u.setdefault("level_cells", {})
        ut.draw_stats(u, row, lc)
        ut.draw_skills(row, lc)
        ut.draw_weapons(u)
        ut.draw_equip(u)
        ut.draw_melee(u["code"])
        ut.draw_motions({"code": "pxy_00"})
        ut._mot = {"from": "efn_00", "clips": "k", "replace": False}
        ut.draw_motions({"code": "pxy_00"})
        # a new suit (Make a new suit), drawn like any other, then taken out again
        app.ev.setdefault("newUnits", []).append({"code": "zzz_98", "from": "zk2_00", "levels": 1, "name": "Smoke"})
        app.ev["newUnits"].append({"code": "zzz_99", "from": "zk2_00", "levels": 1, "form_of": "zzz_98",
                                   "look": {"戦車タイプ": 2, "幅": 3.0, "奥行き": 13.5}})
        app.register_new_units()
        assert app.N.unit_rows[-1] == "zzz_99" and app.N.P.levels["zzz_99"] == [1]
        nu = {"code": "zzz_99", "level": 1}
        row = ut.game_row("zzz_99", 1)
        assert row is not None
        ut.draw_unit(nu)
        ut.draw_unit({"code": "zzz_98", "level": 1})
        n_units = len(ut.units())
        ut.give_transform("zzz_98")
        t = next(x for x in ut.units() if x["code"] == "zzz_98")
        assert app.N.skill_index["msskill_39_01"] in t["level_cells"].values(), t
        ut.give_transform("zzz_98")  # a second call adds nothing
        assert list(t["level_cells"].values()).count(app.N.skill_index["msskill_39_01"]) == 1
        app.ev["units"] = [x for x in ut.units() if x["code"] != "zzz_98"]
        assert len(ut.units()) == n_units
        app.ev["newUnits"] = [x for x in app.ev["newUnits"] if x["code"] not in ("zzz_98", "zzz_99")]
        if not app.ev["newUnits"]:
            app.ev.pop("newUnits")
        app.register_new_units()
        assert "zzz_99" not in app.N.unit_rows

    def sv_all():
        if sv.list is None:
            sv.refresh()
        if sv.list:
            sv.load(sv.list[0][0])
            sv.ms_sel = 0
            for fn in (sv.draw_wallet, sv.draw_ms, sv.draw_owned, sv.draw_hangar, sv.draw_totals, sv.draw_box,
                       sv.draw_lists, sv.draw_raw):
                fn()
            sv.save.data[:] = sv.orig  # leave nothing changed

    def sit_all():
        if sit.sits():
            sit.cur, sit.suit = 0, (0, 0)
            sit.draw()

    def qt_all():
        if qt.events():
            qt.sel = 0
            qt.draw()

    def pv_all():
        pv.waves = list(pv.app.P.missions[pv.code]["waves"]) if pv.code is not None else None
        pv.draw()
        pv.waves = None

    def ban_all():
        bt = app.tab("Banners")
        bt.sel = 0
        bt.draw()

    def lf_all():
        lt = app.tab("Launcher Files")
        lt.refresh()
        lt.draw_delivered()
        lt.draw_local()
        lt.draw_app()
        lt.cpk = [("unit/ms/cmn_anim/ms_016_anim.fpk",) * 2]
        lt.draw_add()
        lt.cpk = None

    pk = {"f": 0}

    def pkg_all():
        """Import/Export package windows: a package made from edits of the real data, reviewed, applied, undone"""
        import tempfile
        from . import package as K
        P = app.packages
        if pk["f"] == 0:
            pk["before"] = copy.deepcopy(app.ev)
            theirs = copy.deepcopy(app.ev)
            u = theirs["units"][0]
            u.setdefault("level_cells", {})["HP"] = 1234
            theirs.setdefault("weaponTuning", {}).setdefault("wg_gng_00_00", {}).setdefault("levels", {})                 .setdefault("1", {})["威力"] = 9999
            theirs.setdefault("skillTuning", {})["#1582"] = {"cond": 0, "cv1": 0, "cv2": 0, "time": 0,
                                                             "effects": [[459, 99]]}
            theirs.setdefault("tableEdits", {}).setdefault("weapon_param.bin", {}).setdefault("INFIGHT", {})                 .setdefault("333", {})["#28"] = 1
            pk["dir"] = tempfile.mkdtemp()
            path = os.path.join(pk["dir"], "smoke" + K.EXT)
            K.write(path, K.make(app.ev, theirs, title="smoke"))
            app.ev["units"][0].setdefault("level_cells", {})["HP"] = 4321  # owner changed it since: a conflict
            P.log_dir = pk["dir"]
            P.open_import(path)
            assert P.imp is not None, "package did not open"
            st = {"/".join(it.path[:1]): it.state for it in P.imp["items"]}
            assert st["units"] == K.CONFLICT and st["weaponTuning"] == K.CLEAN, st
        pk["f"] += 1
        if P.imp is not None:
            P.filter["hidden"] = pk["f"] == 2
            P.draw_import()
        if pk["f"] == FRAMES + 1:
            P.apply_import()
            assert app.ev["weaponTuning"]["wg_gng_00_00"]["levels"]["1"]["威力"] == 9999
            assert app.ev["units"][0]["level_cells"]["HP"] == 4321  # the conflict stayed unticked
            assert os.listdir(pk["dir"]) and any(n.endswith(".json") for n in os.listdir(pk["dir"]))
            P.open_export()  # the import is now a change since the last save
            assert P.exp is not None and P.exp["items"], "export found nothing"
            P.draw_export()
            P.exp = None
            P.filter["hidden"] = False
            app.ev = pk["before"]
            for t in app.tabs:
                if hasattr(t, "reset"):
                    t.reset()

    if getattr(app, "balance", False):  # the balance suite: its four tabs and the export
        def bal_export():
            from . import package as K
            P = app.packages
            before = copy.deepcopy(app.ev)
            app.ev.setdefault("weaponTuning", {}).setdefault("wg_gng_00_00", {}).setdefault("levels", {})                 .setdefault("1", {})["威力"] = 9999
            app.ev.setdefault("newWeapons", []).append({"code": "wa_x_99_99", "from": "wa_efn_00_00"})
            P.open_export()
            assert P.exp and [it.path for it in P.exp["items"]] == [
                ["weaponTuning", "wg_gng_00_00", "levels", "1", "威力"]], P.exp and P.exp["items"]
            assert P.exp["left"] == ["newWeapons"], P.exp["left"]
            P.draw_export()
            assert K.master_hash(app.master) == K.master_hash(before)
            P.exp = None
            app.ev = before
        return out + [("Weapon Tuning views", wt_all), ("Game Data views", gd_all), ("Unit Changes views", ut_all),
                      ("Balance export", bal_export)]
    out += [("Launcher Files views", lf_all), ("Import/Export package", pkg_all)]
    out += [("Weapon Tuning views", wt_all), ("Weapon Tuning own rows", wt_rows), ("Game Data views", gd_all), ("Unit Changes views", ut_all),
            ("Saves views", sv_all), ("Situation suit editor", sit_all), ("Quick Events editor", qt_all),
            ("Battle Simulator waves", pv_all), ("Banners editor", ban_all)]
    return out


def attach(app, rp):
    import copy
    rp.app_window_params.hidden = True
    rp.fps_idling.enable_idling = False
    ev0 = copy.deepcopy(app.ev)
    st = {"i": 0, "f": 0, "fails": [], "list": None}

    def draw_tab_strict(t):
        t.draw()
    app.draw_tab_strict = draw_tab_strict

    def frame():
        if st["list"] is None:
            st["list"] = steps(app)
        lst = st["list"]
        if st["i"] >= len(lst):
            print(f"\nsmoke: {len(lst)} steps, {len(st['fails'])} failed")
            for name, err in st["fails"]:
                print(f"--- {name}\n{err}")
            changed = app.ev != ev0
            print("smoke: events changed in memory by the views:", changed)
            if changed:
                print("  differing keys:", [k for k in set(app.ev) | set(ev0) if app.ev.get(k) != ev0.get(k)])
            hello_imgui.get_runner_params().app_shall_exit = True
            return
        if st["i"] == len(app.tabs) and st["f"] == 0:
            print("smoke: unsaved changes after only looking at every tab:", app.dirty(force=True), file=sys.stderr)
            if app.dirty(force=True):
                import json
                a, b = app.tidy(copy.deepcopy(app.ev)), app.tidy(copy.deepcopy(app.saved))
                print("  differing keys:", [k for k in set(a) | set(b) if a.get(k) != b.get(k)], file=sys.stderr)
        name, fn = lst[st["i"]]
        imgui.begin_child("##smoke", ImVec2(0, 0))
        s = imgui.internal.ErrorRecoveryState()
        imgui.internal.error_recovery_store_state(s)
        try:
            fn()
        except Exception:
            imgui.internal.error_recovery_try_to_recover_state(s)
            err = traceback.format_exc()
            if not any(n == name for n, _ in st["fails"]):
                st["fails"].append((name, err))
        imgui.end_child()
        app.dlg.queue.clear()
        st["f"] += 1
        if st["f"] >= FRAMES + 2:  # loading screens take a frame or two
            print(f"smoke: {name} ok" if not any(n == name for n, _ in st["fails"]) else f"smoke: {name} FAILED",
                  file=sys.stderr)
            st["i"] += 1
            st["f"] = 0

    rp.callbacks.show_gui = frame
