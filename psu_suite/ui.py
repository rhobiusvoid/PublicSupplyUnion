"""ui.py - Dear ImGui helpers for the PMU suite (app.py).

Every list here has a search box and a scrollbar; long lists only draw the rows on screen (ListClipper).
Number boxes accept blank where blank means "the game's value"; text that does not parse stays red in the box and
is not written until it does.
"""
from imgui_bundle import ImVec2, ImVec4, imgui

GRAY = ImVec4(0.62, 0.62, 0.62, 1)
WARN = ImVec4(1.0, 0.62, 0.25, 1)
BAD = ImVec4(1.0, 0.4, 0.4, 1)
EDITED = ImVec4(0.45, 0.72, 1.0, 1)
GOOD = ImVec4(0.45, 0.85, 0.45, 1)

_bad = {}     # widget id -> text that does not parse yet
_query = {}   # search box id -> text
_sel = {}     # multi-select lists: id -> anchor index


# ---------------------------------------------------------------- text

def colored(color, text):
    imgui.push_style_color(imgui.Col_.text, color)
    imgui.text_wrapped(text)
    imgui.pop_style_color()


def note(text):
    colored(GRAY, text)


def warn(text):
    colored(WARN, text)


def tip(text):
    """A (?) after the last item that shows text on hover."""
    imgui.same_line()
    imgui.text_disabled("(?)")
    if imgui.is_item_hovered():
        imgui.set_next_window_size_constraints(ImVec2(0, 0), ImVec2(520, 1e4))
        imgui.begin_tooltip()
        imgui.push_text_wrap_pos(500)
        imgui.text(text)
        imgui.pop_text_wrap_pos()
        imgui.end_tooltip()


def hover(text):
    if text and imgui.is_item_hovered():
        imgui.set_next_window_size_constraints(ImVec2(0, 0), ImVec2(620, 1e4))
        imgui.begin_tooltip()
        imgui.push_text_wrap_pos(600)
        imgui.text(text)
        imgui.pop_text_wrap_pos()
        imgui.end_tooltip()


def fmt(v):
    if v is None:
        return ""
    if isinstance(v, float):
        if v == int(v) and abs(v) < 1e15:
            return f"{v:.1f}"
        return ("%.6f" % v).rstrip("0").rstrip(".")
    return str(v)


# ---------------------------------------------------------------- search

def words(q):
    return q.lower().split()


def matches(ws, *texts):
    if not ws:
        return True
    t = " ".join(str(x) for x in texts).lower()
    return all(w in t for w in ws)


def search(sid, hint="Search", width=-1):
    """A search box; returns its words (lower case)."""
    imgui.set_next_item_width(width)
    ch, t = imgui.input_text_with_hint(sid, hint, _query.get(sid, ""))
    if ch:
        _query[sid] = t
    return words(_query.get(sid, ""))


def query(sid):
    return _query.get(sid, "")


def set_query(sid, text):
    _query[sid] = text


# ---------------------------------------------------------------- inputs

def text_input(label, value, width=200, hint=""):
    imgui.set_next_item_width(width)
    if hint:
        return imgui.input_text_with_hint(label, hint, value or "")
    return imgui.input_text(label, value or "")


def num_input(label, value, kind=int, lo=None, hi=None, blank=False, width=90):
    """-> (changed, value). blank=True: an empty box gives None. Bad text stays (red) and is not written."""
    key = imgui.get_id(label)
    bad = key in _bad
    shown = _bad[key] if bad else fmt(value)
    imgui.set_next_item_width(width)
    if bad:
        imgui.push_style_color(imgui.Col_.frame_bg, ImVec4(0.55, 0.12, 0.12, 1))
    ch, t = imgui.input_text(label, shown)
    if bad:
        imgui.pop_style_color()
        hover(_bad.get(("why", key), ""))
    if not ch:
        return False, value
    s = t.strip().replace(",", "")
    if s == "" and blank:
        _bad.pop(key, None)
        return True, None
    try:
        if kind is float:
            v = float(s)
            if v == int(v) and "." not in s and "e" not in s.lower():
                v = int(v)
        else:
            v = int(s, 0) if s.lower().startswith(("0x", "-0x")) else int(s)
        if (lo is not None and v < lo) or (hi is not None and v > hi):
            raise ValueError(f"must be between {lo} and {hi}")
    except ValueError as err:
        _bad[key] = t
        _bad[("why", key)] = str(err) if "between" in str(err) else f"{t!r} is not a {'number' if kind is float else 'whole number'}"
        return False, value
    _bad.pop(key, None)
    return True, v


def opt_num(d, key, label, kind=int, lo=None, hi=None, width=90, to_ui=None, from_ui=None):
    """A blank-able number box bound to d[key] (blank removes the key). to_ui/from_ui convert (e.g. strength +100)."""
    v = d.get(key)
    if v is not None and to_ui:
        v = to_ui(v)
    ch, nv = num_input(label, v, kind, lo, hi, blank=True, width=width)
    if ch:
        if nv is None:
            d.pop(key, None)
        else:
            d[key] = from_ui(nv) if from_ui else nv
    return ch


def choice(label, current, options, width=160):
    """A plain combo. options: [value] or [(text, value)]. The list is as tall as the screen allows (ImGui's default
    showed 8 rows) and opens scrolled to the current value. -> (changed, value)"""
    opts = [o if isinstance(o, tuple) else (str(o), o) for o in options]
    preview = next((t for t, v in opts if v == current), "" if current is None else str(current))
    imgui.set_next_item_width(width)
    out = (False, current)
    if imgui.begin_combo(label, preview, imgui.ComboFlags_.height_largest):
        appearing = imgui.is_window_appearing()
        for i, (t, v) in enumerate(opts):
            sel = v == current
            if imgui.selectable(f"{t}##{i}", sel)[0]:
                out = (True, v)
            if sel:
                imgui.set_item_default_focus()
                if appearing:
                    imgui.set_scroll_here_y(0.5)
        imgui.end_combo()
    return out


_hi = {}  # pick() filter id -> highlighted row of the filtered list (Up/Down move it, Enter takes it)


def pick(label, preview, options, width=320, popup_width=560, free_text=False):
    """A combo with a filter box: type to narrow, Up/Down move the highlight, Enter picks it (or, with free_text and
    nothing matching, the typed text). Opens on the current value; the list uses most of the screen height and
    scrolls (mouse wheel or scrollbar) through every option.
    options: [(text, value)] or a callable giving them. -> (changed, value)"""
    imgui.set_next_item_width(width)
    line = imgui.get_text_line_height_with_spacing()
    rows = max(10, int(imgui.get_main_viewport().size.y * 0.6 / line))
    imgui.set_next_window_size_constraints(ImVec2(popup_width, 0), ImVec2(1600, 1e4))
    res = (False, None)
    if imgui.begin_combo(label, preview or "", imgui.ComboFlags_.height_largest):
        fid = f"{label}#filter"
        appearing = imgui.is_window_appearing()
        if appearing:
            _query[fid] = ""
            imgui.set_keyboard_focus_here()
        imgui.set_next_item_width(-1)
        ch, q = imgui.input_text_with_hint("##filter", "type to filter, Up/Down + Enter to pick" +
                                          (" (Enter with no match = use what you typed)" if free_text else ""),
                                          _query.get(fid, ""))
        opts = options() if callable(options) else options
        if ch:
            _query[fid] = q
            _hi[fid] = 0
        ws = words(_query.get(fid, ""))
        shown = [o for o in opts if matches(ws, o[0])] if ws else list(opts)
        scroll = None
        if appearing:
            _hi[fid] = next((i for i, o in enumerate(shown) if o[0] == preview), 0)
            scroll = _hi[fid]
        hi = min(_hi.get(fid, 0), max(len(shown) - 1, 0))
        if shown and imgui.is_key_pressed(imgui.Key.down_arrow):
            hi = scroll = min(hi + 1, len(shown) - 1)
        elif shown and imgui.is_key_pressed(imgui.Key.up_arrow):
            hi = scroll = max(hi - 1, 0)
        elif shown and imgui.is_key_pressed(imgui.Key.page_down):
            hi = scroll = min(hi + rows - 1, len(shown) - 1)
        elif shown and imgui.is_key_pressed(imgui.Key.page_up):
            hi = scroll = max(hi - rows + 1, 0)
        _hi[fid] = hi
        enter = imgui.is_key_pressed(imgui.Key.enter) or imgui.is_key_pressed(imgui.Key.keypad_enter)
        h = min(max(len(shown), 1), rows) * line + 6
        imgui.begin_child("##items", ImVec2(0, h))
        if scroll is not None:  # keep the highlighted row in view
            top, view = imgui.get_scroll_y(), h - 6
            if appearing:
                imgui.set_scroll_y(max(0.0, scroll * line - view / 2))
            elif scroll * line < top:
                imgui.set_scroll_y(scroll * line)
            elif (scroll + 1) * line > top + view:
                imgui.set_scroll_y((scroll + 1) * line - view)
        clip = imgui.ListClipper()
        clip.begin(len(shown))
        while clip.step():
            for i in range(clip.display_start, clip.display_end):
                t, v = shown[i]
                if imgui.selectable(f"{t}##{i}", i == hi or t == preview)[0]:
                    res = (True, v)
        imgui.end_child()
        if not shown:
            imgui.text_disabled("(nothing matches)")
        else:
            imgui.text_disabled(f"{len(shown)} of {len(opts)}" if ws else f"{len(opts)} options")
        if enter and not res[0]:
            if shown and (ws or shown[hi][0] != preview):  # Enter on the unchanged current value just closes
                res = (True, shown[hi][1])
            elif free_text and _query.get(fid, "").strip():
                res = (True, _query[fid].strip())
            imgui.close_current_popup()
        elif res[0]:
            imgui.close_current_popup()
        imgui.end_combo()
    return res


# ---------------------------------------------------------------- lists

def select_list(sid, items, selected, height=0, width=0):
    """A scrolling list. items: [(text, key)] or [(text, key, color)]. Up/Down move the selection while the list has
    focus. -> the selected key (changed or not)."""
    new = selected
    imgui.begin_child(sid, ImVec2(width, height), imgui.ChildFlags_.borders)
    keys = [it[1] for it in items]
    if imgui.is_window_focused() and items:
        i = keys.index(selected) if selected in keys else -1
        if imgui.is_key_pressed(imgui.Key.down_arrow) and i + 1 < len(keys):
            new = keys[i + 1]
            _scroll_to[sid] = i + 1
        elif imgui.is_key_pressed(imgui.Key.up_arrow) and i > 0:
            new = keys[i - 1]
            _scroll_to[sid] = i - 1
    line = imgui.get_text_line_height_with_spacing()
    if sid in _scroll_to:
        j = _scroll_to.pop(sid)
        top, h = imgui.get_scroll_y(), imgui.get_window_height()
        if j * line < top or (j + 1) * line > top + h - line:
            imgui.set_scroll_y(max(0, j * line - h / 2))
    clip = imgui.ListClipper()
    clip.begin(len(items))
    while clip.step():
        for i in range(clip.display_start, clip.display_end):
            it = items[i]
            if len(it) > 2 and it[2] is not None:
                imgui.push_style_color(imgui.Col_.text, it[2])
            if imgui.selectable(f"{it[0]}##{i}", it[1] == selected)[0]:
                new = it[1]
            if len(it) > 2 and it[2] is not None:
                imgui.pop_style_color()
    imgui.end_child()
    return new


_scroll_to = {}


def scroll_to(sid, index):
    _scroll_to[sid] = index


def multi_click(sid, keys, i, selection):
    """Click handling for a multi-select row i: plain = only it, Ctrl = toggle, Shift = range from the last click."""
    io = imgui.get_io()
    k = keys[i]
    if io.key_shift and sid in _sel and _sel[sid] < len(keys):
        a, b = sorted((_sel[sid], i))
        if not io.key_ctrl:
            selection.clear()
        selection.update(keys[a:b + 1])
        return
    if io.key_ctrl:
        selection.symmetric_difference_update({k})
    else:
        selection.clear()
        selection.add(k)
    _sel[sid] = i


def table_sort(rows, keyfuncs, default=0):
    """Sort rows in place by the current table's sort specs (keyfuncs[i] for column i). Call right after
    table_setup_column / table_headers_row."""
    spec = imgui.table_get_sort_specs()
    if spec is None or not spec.specs_count:
        return rows
    s = spec.get_specs(0)
    col = s.column_index
    if col < len(keyfuncs) and keyfuncs[col]:
        rows.sort(key=keyfuncs[col], reverse=s.sort_direction == imgui.SortDirection.descending)
    return rows


def begin_table(sid, ncols, height=0, sortable=False, flags=0):
    f = (imgui.TableFlags_.borders | imgui.TableFlags_.row_bg | imgui.TableFlags_.resizable |
         imgui.TableFlags_.scroll_y | imgui.TableFlags_.sizing_stretch_prop | flags)
    if sortable:
        f |= imgui.TableFlags_.sortable
    return imgui.begin_table(sid, ncols, f, ImVec2(0, height))


def columns(*specs):
    """specs: "Name" or ("Name", width) (fixed width) -> setup + frozen header row."""
    for s in specs:
        if isinstance(s, tuple):
            imgui.table_setup_column(s[0], imgui.TableColumnFlags_.width_fixed, s[1])
        else:
            imgui.table_setup_column(s, imgui.TableColumnFlags_.width_stretch)
    imgui.table_setup_scroll_freeze(0, 1)
    imgui.table_headers_row()


def row_cells(*texts, color=None):
    imgui.table_next_row()
    for i, t in enumerate(texts):
        imgui.table_set_column_index(i)
        if color is not None:
            imgui.text_colored(color, str(t))
        else:
            imgui.text_unformatted(str(t))


def clipped(n):
    """Indices of the rows on screen (inside a table or child)."""
    clip = imgui.ListClipper()
    clip.begin(n)
    while clip.step():
        yield from range(clip.display_start, clip.display_end)


def form(sid, label_width=220):
    """A two-column layout: call row(label) before each widget (labels left), end with imgui.end_table()."""
    ok = imgui.begin_table(sid, 2, imgui.TableFlags_.sizing_fixed_fit)
    if ok:
        imgui.table_setup_column("l", imgui.TableColumnFlags_.width_fixed, label_width)
        imgui.table_setup_column("v", imgui.TableColumnFlags_.width_stretch)
    return ok


def row(label, help_text=""):
    imgui.table_next_row()
    imgui.table_set_column_index(0)
    imgui.align_text_to_frame_padding()
    imgui.text(label)
    if help_text:
        tip(help_text)
    imgui.table_set_column_index(1)


def button(label, enabled=True, width=0):
    if not enabled:
        imgui.begin_disabled()
    r = imgui.button(label, ImVec2(width, 0))
    if not enabled:
        imgui.end_disabled()
    return r and enabled


# ---------------------------------------------------------------- dialogs

class Dialogs:
    """Message boxes, yes/no questions and text prompts, one at a time. Call draw() once per frame."""

    def __init__(self, title):
        self.title = title
        self.queue = []

    def info(self, text):
        self.queue.append({"kind": "info", "text": text})

    def error(self, text):
        self.queue.append({"kind": "error", "text": text})

    def ask(self, text, on_yes, yes="Yes", no="No", on_no=None):
        self.queue.append({"kind": "ask", "text": text, "yes": on_yes, "no": on_no, "labels": (yes, no)})

    def prompt(self, text, on_ok, initial=""):
        self.queue.append({"kind": "prompt", "text": text, "ok": on_ok, "value": initial, "focus": True})

    def busy(self):
        return bool(self.queue)

    def draw(self):
        if not self.queue:
            return
        d = self.queue[0]
        pid = f"{self.title}##dialog"
        if not imgui.is_popup_open(pid):
            imgui.open_popup(pid)
        vp = imgui.get_main_viewport()
        imgui.set_next_window_pos(vp.get_center(), imgui.Cond_.appearing, ImVec2(0.5, 0.5))
        if imgui.begin_popup_modal(pid, None, imgui.WindowFlags_.always_auto_resize)[0]:
            imgui.push_text_wrap_pos(640)
            if d["kind"] == "error":
                imgui.text_colored(BAD, d["text"])
            else:
                imgui.text(d["text"])
            imgui.pop_text_wrap_pos()
            imgui.spacing()
            done, call = False, None
            if d["kind"] == "prompt":
                if d.pop("focus", False):
                    imgui.set_keyboard_focus_here()
                imgui.set_next_item_width(420)
                ch, v = imgui.input_text("##prompt", d["value"], imgui.InputTextFlags_.enter_returns_true)
                d["value"] = v
                if imgui.button("OK", ImVec2(90, 0)) or ch:
                    done, call = True, lambda: d["ok"](d["value"])
                imgui.same_line()
                if imgui.button("Cancel", ImVec2(90, 0)) or imgui.is_key_pressed(imgui.Key.escape):
                    done = True
            elif d["kind"] == "ask":
                if imgui.button(d["labels"][0], ImVec2(110, 0)):
                    done, call = True, d["yes"]
                imgui.same_line()
                if imgui.button(d["labels"][1], ImVec2(110, 0)) or imgui.is_key_pressed(imgui.Key.escape):
                    done, call = True, d["no"]
            else:
                if imgui.button("OK", ImVec2(90, 0)) or imgui.is_key_pressed(imgui.Key.enter) or \
                        imgui.is_key_pressed(imgui.Key.escape):
                    done = True
            if done:
                self.queue.pop(0)
                imgui.close_current_popup()
            imgui.end_popup()
            if done and call:
                try:
                    call()
                except ValueError as err:
                    self.error(str(err))
