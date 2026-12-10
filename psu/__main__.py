"""Command line: python -m psu <command>

    python -m psu check <mod folder> [--patch <datadownload json>] [--unit <code> ...]
        look over a unit's built files (laid out like the game's: unit/ms/..., weapon/ms/...) and, with the
        server's patched data, its tables; explains problems in plain words
    python -m psu clip <clip name> ...
        what a clip name means
    python -m psu files <words> ...
        list game.cpk paths containing every word
    python -m psu extract <game path> ... --out <folder>
        copy files out of game.cpk (folders kept)
    python -m psu textures <model> --out <folder>
        save every texture of a suit's texture sets as PNG (<model>_<set>_<col|gloss|chg_n2|bump>.png)
    python -m psu textures <model> --replace <set> <role> <png> ... --mod <mod folder> [--far]
        write replaced textures into a mod folder (laid out like the game's); --far rebuilds the far model too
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
    f = sub.add_parser("files", help="search game.cpk paths")
    f.add_argument("words", nargs="*")
    e = sub.add_parser("extract", help="copy files out of game.cpk")
    e.add_argument("paths", nargs="+")
    e.add_argument("--out", required=True)
    t = sub.add_parser("textures", help="save or replace a suit's textures")
    t.add_argument("model")
    t.add_argument("--out")
    t.add_argument("--replace", nargs=3, action="append", default=[], metavar=("SET", "ROLE", "PNG"))
    t.add_argument("--mod")
    t.add_argument("--far", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "files":
        from .containers.cpk import game
        for n in sorted(game().index()):
            if all(w.lower() in n.lower() for w in a.words):
                print(n)
        return 0
    if a.cmd == "extract":
        import os
        from .containers.cpk import game
        g = game()
        for p in a.paths:
            dst = os.path.join(a.out, *p.split("/"))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with open(dst, "wb") as fh:
                fh.write(g.read_stock(p))
            print(dst)
        return 0
    if a.cmd == "textures":
        import os
        from . import dds, textures
        from .containers.cpk import game
        tx = textures.Textures(game(), a.model)
        if a.out:
            os.makedirs(a.out, exist_ok=True)
            for s in sorted(tx.sets()):
                for role in textures.ROLES:
                    img = tx.get(s, role)
                    if img is not None:
                        p = os.path.join(a.out, f"{a.model}_{s}_{role}.png")
                        dds.write_png(p, img)
                        print(p)
        if a.replace:
            if not a.mod:
                ap.error("--replace needs --mod <folder>")
            for s, role, png in a.replace:
                tx.put(s, role, dds.read_png(png))
            if a.far:
                from . import lod
                for w in lod.far_model(tx.model, tx):
                    print("note:", w)
            from . import build
            files = build.model_files(game(), a.model, tx.model, changed=tx.files())
            for p in build.write_files(a.mod, files):
                print(p)
        return 0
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
