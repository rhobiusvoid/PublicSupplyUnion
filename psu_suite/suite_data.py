"""suite_data.py - the original data patch's tables, parsed once and cached (app.py)."""
import base64
import json

from . import events_build as E
from . import events_model as G
from . import rotation as R


class PatchData:
    """Every param file of srv/fixtures/datadownload.json: files(), tables(file), header(), rows()."""

    def __init__(self, path=None):
        self.path = path or G.capture()
        self.cpk = base64.b64decode(json.load(open(self.path, encoding="utf-8"))["downloadData"])
        self._files = None
        self._bin = {}
        self._tables = {}
        self._rows = {}
        self._hdr = {}

    def files(self):
        if self._files is None:
            _, _, fl = R._list(self.cpk)
            self._files = sorted(f[0].split("/")[-1] for f in fl if f[0].endswith(".bin") and f[0] != "boot_version.bin")
        return self._files

    def bin(self, fname):
        if fname not in self._bin:
            self._bin[fname] = R.get_file(self.cpk, fname)
        return self._bin[fname]

    def tables(self, fname):
        """[(table name, rows)] without the meta (name_) tables."""
        if fname not in self._tables:
            _, ds, _ = E._parse(self.bin(fname))
            self._tables[fname] = [(d["name"], d["rows"]) for d in ds if not d["name"].endswith("_")]
        return self._tables[fname]

    def rows(self, fname, table):
        k = (fname, table)
        if k not in self._rows:
            self._rows[k] = E.table_rows(self.bin(fname), table)
        return self._rows[k]

    def header(self, fname, table):
        """Column names (from the meta table), or col0, col1 ... when the file has none."""
        k = (fname, table)
        if k not in self._hdr:
            h = E.table_header(self.bin(fname), table)
            if not h:
                rows = self.rows(fname, table)
                h = [f"col{i}" for i in range(len(rows[0]) if rows else 0)]
            self._hdr[k] = [str(x) for x in h]
        return self._hdr[k]
