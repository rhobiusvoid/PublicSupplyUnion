"""Stickers tab: every sticker the game has (256 slots), with a preview, and your own art in a slot (stickers.py)."""
import os
import shutil

from imgui_bundle import imgui

from . import gamecpk as G
from . import stickers as S
from . import ui as U


class StickersTab:
    title = "Stickers"

    def __init__(self, app):
        self.app = app
        self.sel = None
        self.dialog = None
        self.cache = {}  # (code, source) -> RGBA preview
        self.rgb_set = False

    def rows(self):
        """marking_param UNIQUE of the game's own patch (read once)."""
        if getattr(self, "_rows", None) is None:
            import base64
            import json
            from . import events_build as E
            from . import rotation as R
            from . import events_model as EM
            cpk = base64.b64decode(json.load(open(EM.capture(), encoding="utf-8"))["downloadData"])
            b = R.get_file(cpk, S.TABLE[0])
            self._rows = E.table_header(b, S.TABLE[1]), E.table_rows(b, S.TABLE[1])
        return self._rows

    def preview(self, code):
        mine = S.art_path(code)
        key = (code, os.path.getmtime(mine) if code in S.entries(self.app.ev) and os.path.isfile(mine) else None)
        if key not in self.cache:
            from psu import dds as D
            try:
                if key[1] is not None:
                    img = S.square(D.read_png(mine))
                else:
                    img = D.decode(G.read(f"decal/{code}.dds", overrides=False))
            except Exception:  # noqa: BLE001 - a free slot has no image
                img = None
            self.cache = {k: v for k, v in self.cache.items() if k[0] != code}
            self.cache[key] = img
        return self.cache[key]

    def draw(self):
        ev = self.app.ev
        mine = ev.get("stickers") or {}
        U.note("Stickers are 256x256 DXT5 (decal/dec_NNN.dds) plus two icons made from it (300x300 and 160x132). "
               "The save keeps a placed sticker as one byte, so the game can't have more than 256: put new ones in a "
               "free slot (dec_187, dec_255) or over one of the game's. Players get your art through the launcher; "
               "a free slot also goes on sale in the shop (1000 DP / 10 RT).")
        h, rows = self.rows()
        ix = {k: h.index(k) for k in ("rarity", "dpTradePrice", "rcTradePrice", "releaseFlag")}
        text = self.app.P.text
        ws = U.search("##stq", "Search", 300)
        imgui.begin_child("##stlist", imgui.ImVec2(560, 0))
        if U.begin_table("##stk", 5):
            U.columns(("#", 40), "Name", ("Rarity", 50), ("DP / RT", 90), ("State", 110))
            for i, r in enumerate(rows):
                c = r[0]
                name = (mine.get(c) or {}).get("name") or text.get("$marking_" + c, "")
                state = "yours" if c in mine else ("free slot" if not r[ix["releaseFlag"]] else "")
                if not U.matches(ws, c, name, state):
                    continue
                imgui.table_next_row()
                imgui.table_set_column_index(0)
                if imgui.selectable(f"{i}##st{i}", self.sel == i, imgui.SelectableFlags_.span_all_columns)[0]:
                    self.sel = i
                for j, v in enumerate((name or "-", str(r[ix["rarity"]]),
                                       f"{r[ix['dpTradePrice']]} / {r[ix['rcTradePrice']]}", state), 1):
                    imgui.table_set_column_index(j)
                    imgui.text(v)
            imgui.end_table()
        imgui.end_child()
        imgui.same_line()
        imgui.begin_group()
        if self.sel is not None and self.sel < len(rows):
            self.draw_one(rows[self.sel][0], text)
        imgui.end_group()
        if self.dialog is not None and self.dialog.ready(0):
            files = self.dialog.result()
            self.dialog = None
            if files and self.sel is not None:
                self.set_art(rows[self.sel][0], files[0], text)

    def draw_one(self, code, text):
        ev = self.app.ev
        mine = ev.get("stickers") or {}
        imgui.text(f"{code}  {text.get('$marking_' + code, '')}")
        img = self.preview(code)
        if img is None:
            imgui.text_disabled("(no image: a free slot)")
        else:
            try:
                from imgui_bundle import immvision
                if not self.rgb_set:
                    immvision.use_rgb_color_order()
                    self.rgb_set = True
                immvision.image_display(f"##stimg_{code}", img, (256, 256), refresh_image=False)
            except Exception as e:  # noqa: BLE001
                imgui.text_disabled(f"(no preview: {e})")
        if code in mine:
            U.colored((0.5, 0.9, 0.5, 1), "Your art (data/stickers/%s.png)" % code)
            ch, v = U.text_input("Name##stname", mine[code].get("name", ""), 260)
            if ch:
                mine[code]["name"] = v
            if U.button("Go back to the game's sticker"):
                mine.pop(code)
                if not mine:
                    ev.pop("stickers", None)
        if U.button("Use my picture for this sticker...", self.dialog is None):
            from imgui_bundle import portable_file_dialogs as pfd
            self.dialog = pfd.open_file("Sticker image", "", ["PNG image", "*.png", "All files", "*"])
        U.hover("Any size: it's fitted into a 256x256 square (transparent where empty). Transparent PNGs look best. "
                "The icons are made from it.")

    def set_art(self, code, src, text):
        from psu import dds as D
        try:
            D.read_png(src)
        except Exception as e:  # noqa: BLE001
            self.app.dlg.error(f"Can't read that image: {e}")
            return
        os.makedirs(S.ART_DIR, exist_ok=True)
        shutil.copyfile(src, S.art_path(code) + ".tmp")
        os.replace(S.art_path(code) + ".tmp", S.art_path(code))
        st = self.app.ev.setdefault("stickers", {})
        st.setdefault(code, {"name": text.get("$marking_" + code, "") or "New sticker"})
