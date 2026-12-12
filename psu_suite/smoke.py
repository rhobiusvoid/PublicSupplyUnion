"""smoke.py - smoke test for app.py: draws every tab and sub-view for a few frames in a hidden window, then
quits and prints what failed. Nothing is saved (Save is never pressed; edits stay in memory).

    PMU_SMOKE=1 python tools/app.py
"""
import copy
import sys
import traceback

from imgui_bundle import ImVec2, hello_imgui, imgui

FRAMES = 3


def steps(app):
    """[(name, fn)]: fn() draws something inside a window."""
    out = [(f"tab {t.title}", (lambda t=t: app.draw_tab_strict(t))) for t in app.tabs]
    wt = app.tab("Weapon Tuning")
    gd = app.tab("Game Data")
    ut = app.tab("Unit Changes")
    sv = app.tab("Saves")
    sit = app.tab("Situation Battles")
    qt = app.tab("Quick Events")
    pv = app.tab("Battle Simulator")

    def wt_all():
        for c in ("wg_gng_00_00", "at_gng_00_00", "wf_smb_02_00", "wc_gm3_00_00"):
            if c in wt.index:
                wt.draw_levels(c)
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
        wt.draw_look("wa_pxy_99_99")
        wt.draw_links("wa_pxy_99_99")
        wt.draw_unique("wa_pxy_99_99")
        assert "wa_pxy_99_99" in app.N.all_weapons and app.N.weapon("wa_pxy_99_99").startswith("Smoke")
        app.ev["newWeapons"] = before
        if not before:
            app.ev.pop("newWeapons")
        app.weapon_tuning_deleted("wa_pxy_99_99")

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

    out += [("Launcher Files views", lf_all)]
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
