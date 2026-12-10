"""Game Files tab: browse the game's game.cpk without unpacking it.

  folders on the left, files on the right (search any part of a path); size stored / unpacked
  Export the selected files (folders kept), look inside an FPK pack and export its members, save any DDS texture
  (loose or in a pack, or in a model's _Tex.bin) as PNG, copy a path for the Launcher Files tab.
Read-only: nothing here changes the game folder.
"""
import os
import threading

from imgui_bundle import ImVec2, imgui

from . import ui as U


def _size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


class FilesTab:
    title = "Game Files"

    def __init__(self, app):
        self.app = app
        self.index = None
        self.loading = False
        self.error = None
        self.folder = ""
        self.sel = set()
        self.inner = None       # (path, [(member name, size)]) of the opened pack
        self.inner_sel = set()
        self.dialog = None
        self.dialog_kind = None
        self.pending = None
        self.tree = {}

    # ------------------------------------------------------------ data
    def archive(self):
        from psu.containers.cpk import game
        return game()

    def load(self):
        def run():
            try:
                idx = self.archive().index()
                tree = {}
                for p in idx:
                    parts = p.split("/")[:-1]
                    for k in range(len(parts) + 1):
                        tree.setdefault("/".join(parts[:k]), set())
                        if k < len(parts):
                            tree["/".join(parts[:k])].add("/".join(parts[:k + 1]))
                self.tree = {k: sorted(v) for k, v in tree.items()}
                self.index = idx
            except (OSError, ValueError) as e:
                self.error = f"Could not read game.cpk: {e}"
            self.loading = False
        self.loading = True
        threading.Thread(target=run, daemon=True).start()

    def files_in(self, folder):
        pre = folder + "/" if folder else ""
        return sorted(p for p in self.index if p.startswith(pre) and "/" not in p[len(pre):])

    # ------------------------------------------------------------ actions
    def export(self, paths, dest):
        A = self.archive()
        for p in paths:
            out = os.path.join(dest, *p.split("/"))
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with open(out, "wb") as f:
                f.write(A.read_stock(p))
        self.app.dlg.info(f"Exported {len(paths)} file(s) to {dest} (folders kept).")

    def open_pack(self, path):
        from psu.containers import fpk
        try:
            p = fpk.read(self.archive().read_stock(path))
        except ValueError as e:
            self.app.dlg.error(f"{path}: {e}")
            return
        self.inner = (path, [(n, len(d)) for n, d in p.items()])
        self.inner_sel = set()

    def export_members(self, dest):
        from psu.containers import fpk
        path, _ = self.inner
        p = fpk.read(self.archive().read_stock(path))
        for n in sorted(self.inner_sel):
            with open(os.path.join(dest, n), "wb") as f:
                f.write(p[n])
        self.app.dlg.info(f"Exported {len(self.inner_sel)} member(s) of {path} to {dest}.")

    def textures(self, dest):
        """every DDS among the selected files / pack members / _Tex.bin contents -> PNG"""
        from psu import dds as D
        from psu import model as M
        from psu.containers import fpk
        A, n = self.archive(), 0
        jobs = []
        if self.inner and self.inner_sel:
            p = fpk.read(A.read_stock(self.inner[0]))
            jobs += [(m, p[m]) for m in sorted(self.inner_sel)]
        for path in sorted(self.sel):
            b = A.read_stock(path)
            base = path.split("/")[-1]
            if base.endswith("_Tex.bin"):  # several DDS back to back (it starts like one)
                jobs += [(f"{base[:-8]}_tex{k:02d}.dds", b[o:o + s]) for k, (o, s) in enumerate(M.dds_entries(b))]
            elif b[:4] == b"DDS ":
                jobs.append((base, b))
            elif b[:4] == fpk.MAGIC or base.endswith(".fpk"):
                try:
                    jobs += [(m, d) for m, d in fpk.read(b).items() if d[:4] == b"DDS "]
                except ValueError:
                    pass
        bad = []
        for name, b in jobs:
            if b[:4] != b"DDS ":
                continue
            try:
                D.write_png(os.path.join(dest, os.path.splitext(name)[0] + ".png"), D.decode(b))
                n += 1
            except ValueError as e:
                bad.append(f"{name}: {e}")
        self.app.dlg.info(f"Saved {n} texture(s) as PNG in {dest}." + ("\n\nNot saved:\n" + "\n".join(bad[:10])
                                                                       if bad else ""))

    def poll(self):
        if self.dialog is None or not self.dialog.ready(0):
            return
        res, kind = self.dialog.result(), self.dialog_kind
        self.dialog = self.dialog_kind = None
        if not res:
            return
        try:
            if kind == "files":
                self.export(sorted(self.sel), res)
            elif kind == "members":
                self.export_members(res)
            elif kind == "png":
                self.textures(res)
        except (OSError, ValueError, KeyError) as e:
            self.app.dlg.error(str(e))

    def ask_folder(self, kind):
        from imgui_bundle import portable_file_dialogs as pfd
        self.dialog, self.dialog_kind = pfd.select_folder("Export to which folder?", ""), kind

    # ------------------------------------------------------------ drawing
    def draw(self):
        self.poll()
        U.note("The game's own files, read straight from game.cpk (nothing is unpacked or changed). Export copies "
               "files out with their folders; packs (.fpk) open to show their members; textures save as PNG.")
        if self.error:
            U.colored(U.BAD, self.error)
            return
        if self.index is None:
            if not self.loading:
                self.load()
            imgui.text("Reading the game.cpk index (the first time takes a moment)...")
            return
        ws = U.search("##gfq", "Search paths (any words, e.g. zk2 bfcc)", 360)
        imgui.same_line()
        imgui.text_disabled(f"{len(self.index)} files")
        busy = self.dialog is not None
        if U.button(f"Export {len(self.sel)} selected...", bool(self.sel) and not busy):
            self.ask_folder("files")
        imgui.same_line()
        if U.button("Save textures as PNG...", bool(self.sel or self.inner_sel) and not busy):
            self.ask_folder("png")
        imgui.same_line()
        if U.button("Clear selection", bool(self.sel)):
            self.sel.clear()
        avail = imgui.get_content_region_avail()
        lower = 230 if self.inner else 0
        if not ws:
            imgui.begin_child("##tree", ImVec2(300, avail.y - lower), imgui.ChildFlags_.borders)
            self.draw_tree("")
            imgui.end_child()
            imgui.same_line()
            rows = self.files_in(self.folder)
        else:
            words = [w for w in ws if w]
            rows = sorted(p for p in self.index if all(w in p.lower() for w in words))[:5000]
        imgui.begin_child("##files", ImVec2(0, avail.y - lower), imgui.ChildFlags_.borders)
        self.draw_files(rows)
        imgui.end_child()
        if self.inner:
            self.draw_inner()

    def draw_tree(self, node):
        for child in self.tree.get(node, []):
            name = child.split("/")[-1]
            leaf = not self.tree.get(child)
            flags = imgui.TreeNodeFlags_.open_on_arrow | (imgui.TreeNodeFlags_.leaf if leaf else 0)
            if self.folder == child:
                flags |= imgui.TreeNodeFlags_.selected
            opened = imgui.tree_node_ex(f"{name}##{child}", flags)
            if imgui.is_item_clicked() and not imgui.is_item_toggled_open():
                self.folder = child
            if opened:
                self.draw_tree(child)
                imgui.tree_pop()

    def draw_files(self, rows):
        if imgui.begin_table("##gf", 4, imgui.TableFlags_.row_bg | imgui.TableFlags_.scroll_y |
                             imgui.TableFlags_.resizable | imgui.TableFlags_.borders_inner_v, ImVec2(0, 0)):
            imgui.table_setup_column("Path", imgui.TableColumnFlags_.width_stretch)
            imgui.table_setup_column("Stored", imgui.TableColumnFlags_.width_fixed, 80)
            imgui.table_setup_column("Size", imgui.TableColumnFlags_.width_fixed, 80)
            imgui.table_setup_column("", imgui.TableColumnFlags_.width_fixed, 60)
            imgui.table_setup_scroll_freeze(0, 1)
            imgui.table_headers_row()
            for k in U.clipped(len(rows)):
                p = rows[k]
                off, stored, size = self.index[p]
                imgui.table_next_row()
                imgui.table_set_column_index(0)
                if imgui.selectable(f"{p}##f", p in self.sel)[0]:
                    if imgui.get_io().key_ctrl:
                        self.sel ^= {p}
                    else:
                        self.sel = {p}
                if imgui.begin_popup_context_item(f"##ctx{p}"):
                    if imgui.menu_item("Copy path", "", False)[0]:
                        imgui.set_clipboard_text(p)
                    imgui.end_popup()
                imgui.table_set_column_index(1)
                imgui.text_disabled(_size(stored))
                imgui.table_set_column_index(2)
                imgui.text(_size(size))
                imgui.table_set_column_index(3)
                if p.endswith(".fpk") and imgui.small_button(f"Open##{p}"):
                    self.open_pack(p)
            imgui.end_table()

    def draw_inner(self):
        path, members = self.inner
        imgui.separator_text(f"Inside {path} ({len(members)} members)")
        if U.button(f"Export {len(self.inner_sel)} selected...", bool(self.inner_sel) and self.dialog is None):
            self.ask_folder("members")
        imgui.same_line()
        if U.button("Select all"):
            self.inner_sel = {n for n, _ in members}
        imgui.same_line()
        if U.button("Close"):
            self.inner, self.inner_sel = None, set()
            return
        imgui.begin_child("##inner", ImVec2(0, 0), imgui.ChildFlags_.borders)
        for k in U.clipped(len(members)):
            n, size = members[k]
            if imgui.selectable(f"{n}  ({_size(size)})##m", n in self.inner_sel)[0]:
                if imgui.get_io().key_ctrl:
                    self.inner_sel ^= {n}
                else:
                    self.inner_sel = {n}
        imgui.end_child()
