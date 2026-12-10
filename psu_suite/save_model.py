"""save_model.py - window for editing the server's stored saves (data/<SteamID>/save.bin): tokens, DP, RT.

    python tools/save_model.py [data folder]      (default: the data folder next to tools/)

Uses savefile.py for the format (it writes the real checksum, so the game accepts the save).
Edit only while that player is offline: their next save upload overwrites the file, and the game loads the
server's copy at login. Every write keeps the previous file as save.bin.<time>.bak in the same folder.
"""
import os
import shutil
import struct
import sys
import time
import tkinter as tk
from tkinter import messagebox, ttk
from .savefile import FIELDS, Save  # noqa: E402

EDIT = [("free_tokens", "Free G-Tokens"), ("paid_tokens", "Paid G-Tokens"),
        ("dp", "DP"), ("rt", "Recycle Tickets")]
ACCUM = {"free_tokens": "accum_free_tokens", "paid_tokens": "accum_paid_tokens", "rt": "accum_rt"}
U32_MAX = 0xFFFFFFFF


def players(data_dir):
    out = []
    for sid in sorted(os.listdir(data_dir)):
        p = os.path.join(data_dir, sid, "save.bin")
        if sid.isdigit() and os.path.isfile(p):
            try:
                name = Save(open(p, "rb").read()).pilot()
            except Exception:  # not a readable save: list it so the user sees it, but it will not load
                name = "(unreadable save)"
            out.append((sid, name, p))
    return out


class App:
    def __init__(self, root, data_dir):
        self.root, self.data_dir = root, data_dir
        self.save = self.path = None
        root.title("Save editor")
        root.resizable(False, False)
        f = ttk.Frame(root, padding=12)
        f.grid()

        ttk.Label(f, text="Player").grid(row=0, column=0, sticky="w")
        self.pick = ttk.Combobox(f, state="readonly", width=44)
        self.pick.grid(row=0, column=1, columnspan=2, sticky="we", pady=(0, 8))
        self.pick.bind("<<ComboboxSelected>>", lambda e: self.load())
        ttk.Button(f, text="Refresh", command=self.refresh).grid(row=0, column=3, padx=(6, 0), pady=(0, 8))

        self.info = ttk.Label(f, text="", foreground="#555")
        self.info.grid(row=1, column=0, columnspan=4, sticky="w", pady=(0, 8))

        self.vars = {}
        for i, (key, label) in enumerate(EDIT):
            ttk.Label(f, text=label).grid(row=2 + i, column=0, sticky="w", pady=2)
            v = tk.StringVar()
            ttk.Entry(f, textvariable=v, width=14, justify="right").grid(row=2 + i, column=1, sticky="w", pady=2)
            self.vars[key] = v
            ttk.Button(f, text="+1,000", width=7,
                       command=lambda k=key: self.add(k, 1000)).grid(row=2 + i, column=2, sticky="w", padx=(6, 0))
            ttk.Button(f, text="+10,000", width=8,
                       command=lambda k=key: self.add(k, 10000)).grid(row=2 + i, column=3, sticky="w", padx=(6, 0))

        self.accum = tk.BooleanVar(value=True)
        ttk.Checkbutton(f, text="Raise the 'total ever received' counters by the same amount",
                        variable=self.accum).grid(row=7, column=0, columnspan=4, sticky="w", pady=(8, 0))
        ttk.Label(f, text="Only edit a player who is offline: their next save upload overwrites this file.",
                  foreground="#a40").grid(row=8, column=0, columnspan=4, sticky="w", pady=(8, 0))

        b = ttk.Frame(f)
        b.grid(row=9, column=0, columnspan=4, sticky="e", pady=(12, 0))
        ttk.Button(b, text="Reload", command=self.load).grid(row=0, column=0, padx=(0, 6))
        ttk.Button(b, text="Write save", command=self.write).grid(row=0, column=1)
        self.refresh()

    def refresh(self):
        self.list = players(self.data_dir)
        self.pick["values"] = [f"{name}  ({sid})" for sid, name, _ in self.list]
        if self.list:
            self.pick.current(0)
            self.load()
        else:
            self.info["text"] = f"No saves found in {self.data_dir}"

    def load(self):
        i = self.pick.current()
        if i < 0:
            return
        _, _, self.path = self.list[i]
        try:
            self.save = Save(open(self.path, "rb").read())
        except Exception as e:
            self.save = None
            self.info["text"] = f"Cannot read this save: {e}"
            return
        for key, _ in EDIT:
            o, fmt = FIELDS[key]
            self.vars[key].set(str(struct.unpack_from(fmt, self.save.data, o)[0]))
        mtime = time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(self.path)))
        ok = "checksum ok" if self.save.valid() else "CHECKSUM BAD"
        self.info["text"] = f"Last uploaded {mtime} (file time)  ·  game time {self.save.saved_at()}  ·  {ok}"

    def value(self, key):
        s = self.vars[key].get().replace(",", "").strip()
        v = int(s)
        if not 0 <= v <= U32_MAX:
            raise ValueError
        return v

    def add(self, key, n):
        try:
            self.vars[key].set(str(min(self.value(key) + n, U32_MAX)))
        except ValueError:
            pass

    def write(self):
        if not self.save:
            return
        try:
            new = {key: self.value(key) for key, _ in EDIT}
        except ValueError:
            messagebox.showerror("Save editor", "Every field must be a whole number from 0 to 4,294,967,295.")
            return
        # re-read the file: it may have changed since it was loaded (the player saved in the meantime)
        current = Save(open(self.path, "rb").read())
        if current.data != self.save.data:
            messagebox.showwarning("Save editor", "The save changed on disk since it was loaded "
                                   "(is the player online?). Reloaded it: check the values and write again.")
            self.load()
            return
        changes = []
        for key, label in EDIT:
            o, fmt = FIELDS[key]
            old = struct.unpack_from(fmt, current.data, o)[0]
            if new[key] == old:
                continue
            struct.pack_into(fmt, current.data, o, new[key])
            changes.append(f"{label}: {old:,} -> {new[key]:,}")
            if self.accum.get() and key in ACCUM and new[key] > old:
                ao, af = FIELDS[ACCUM[key]]
                a = struct.unpack_from(af, current.data, ao)[0]
                struct.pack_into(af, current.data, ao, min(a + new[key] - old, U32_MAX))
        if not changes:
            messagebox.showinfo("Save editor", "Nothing changed.")
            return
        name = self.pick.get()
        if not messagebox.askyesno("Save editor", f"Write these changes for {name}?\n\n" + "\n".join(changes)):
            return
        out = current.pack()
        check = Save(out)
        if check.data != current.data or not check.valid():
            messagebox.showerror("Save editor", "The rebuilt save did not read back correctly. Nothing was written.")
            return
        backup = self.path + time.strftime(".%Y%m%d-%H%M%S.bak")
        shutil.copy2(self.path, backup)
        tmp = self.path + ".tmp"
        with open(tmp, "wb") as f:
            f.write(out)
        os.replace(tmp, self.path)
        self.load()
        messagebox.showinfo("Save editor", "Written.\n\n" + "\n".join(changes) +
                            f"\n\nPrevious save kept as {os.path.basename(backup)}")


def main():
    from .workspace import ROOT
    data_dir = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "data")
    root = tk.Tk()
    App(root, os.path.abspath(data_dir))
    root.mainloop()


if __name__ == "__main__":
    main()
