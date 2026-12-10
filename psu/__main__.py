"""Command line: python -m psu <command>

    python -m psu check <mod folder> [--patch <datadownload json>] [--unit <code> ...]
        look over a unit's built files (laid out like the game's: unit/ms/..., weapon/ms/...) and, with the
        server's patched data, its tables; explains problems in plain words
    python -m psu clip <clip name> ...
        what a clip name means
"""
import argparse
import sys


def main(argv=None):
    ap = argparse.ArgumentParser(prog="psu")
    sub = ap.add_subparsers(dest="cmd")
    c = sub.add_parser("check", help="check a unit's built files")
    c.add_argument("mods")
    c.add_argument("--patch")
    c.add_argument("--unit", action="append", default=[])
    c.add_argument("--details", type=int, default=12)
    k = sub.add_parser("clip", help="explain clip names")
    k.add_argument("names", nargs="+")
    a = ap.parse_args(argv)
    if a.cmd == "check":
        from . import check
        rep = check.run(a.mods, a.unit, a.patch)
        print(rep.text(a.details))
        return 1 if rep.counts()["problem"] else 0
    if a.cmd == "clip":
        from . import catalogue
        for n in a.names:
            print(f"{n}: {catalogue.describe(n)}")
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
