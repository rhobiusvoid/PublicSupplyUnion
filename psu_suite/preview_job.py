"""preview_job.py - builds events_build.preview_weapon_tables in a process of its own, for Weapon Tuning's rows
editor (a thread would share the window's interpreter lock: the build crawled and the window kept a core busy).

    python -m psu_suite.preview_job <patch json> <sections json> <out pickle>
"""
import base64
import json
import os
import pickle
import sys


def main(argv):
    patch, sections, out = argv
    from . import events_build as E
    cpk = base64.b64decode(json.load(open(patch, encoding="utf-8"))["downloadData"])
    ev = json.load(open(sections, encoding="utf-8"))
    data = E.preview_weapon_tables(cpk, ev)
    with open(out + ".tmp", "wb") as f:
        pickle.dump(data, f, protocol=pickle.HIGHEST_PROTOCOL)
    os.replace(out + ".tmp", out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
