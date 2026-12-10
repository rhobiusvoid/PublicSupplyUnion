import unittest

from psu import config, tables
from psu.containers import cpk


def patch():
    try:
        return cpk.PatchArchive()
    except FileNotFoundError as e:
        raise unittest.SkipTest(str(e))


class _Other:
    """never equal to anything: forces a cell to be encoded from its value"""
    def __eq__(self, o):
        return False


class TableRoundTrip(unittest.TestCase):
    def test_every_row_reencodes_identically(self):
        p = patch()
        for name in p.names():
            if not name.endswith(".bin") or name.endswith("boot_version.bin"):
                continue
            b = p.read(name)
            if b[:8] != tables.MAGIC:
                continue
            f = tables.read(b)
            for t in f.tables.values():
                for i, (vals, raw) in enumerate(zip(t.rows, t.raw)):
                    keep_strings = [v if ct == tables.STRING else _Other() for v, ct in zip(vals, t.ctypes)]
                    with self.subTest(file=name, table=t.name, row=i):
                        self.assertEqual(t._encode(vals, raw, keep_strings), raw)

    def test_rebuilt_files_are_identical(self):
        p = patch()
        for name in p.names():
            b = p.read(name)
            if b[:8] != tables.MAGIC:
                continue
            f = tables.read(b)
            for t in f.tables.values():
                t.dirty = True
            with self.subTest(file=name):
                self.assertEqual(f.to_bytes(), b)

    def test_edit_touches_only_its_cells(self):
        f = tables.read(patch().read("weapon_param.bin"))
        inf = f["INFIGHT"]
        self.assertEqual(inf.columns[0], "格闘番号")
        sc = next(c for c, t in enumerate(inf.ctypes) if t == tables.STRING) if tables.STRING in inf.ctypes else None
        before = [list(r) for r in inf.rows]
        inf.set(5, "後挌闘移動速度", 123.5)
        if sc is not None:
            inf.set(6, sc, "psu-test")
        g = tables.read(f.to_bytes())
        after = g["INFIGHT"].rows
        self.assertEqual(after[5][inf.col("後挌闘移動速度")], 123.5)
        if sc is not None:
            self.assertEqual(after[6][sc], "psu-test")
        for i, (x, y) in enumerate(zip(before, after)):
            if i not in (5, 6):
                self.assertEqual(x, y, f"row {i} changed")
        for name in f.names():
            if name != "INFIGHT":
                self.assertEqual(f[name].rows, g[name].rows, name)


if __name__ == "__main__":
    unittest.main()
