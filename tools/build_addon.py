"""Build the Blender add-on zip: dist/psu_blender-<version>.zip = psu_blender/ with the psu library inside.

    python tools/build_addon.py
Install: Blender > Edit > Preferences > Get Extensions > (menu) Install from Disk, or
    blender --command extension install-file -r user_default --enable dist/psu_blender-<version>.zip
"""
import os
import re
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    manifest = open(os.path.join(ROOT, "psu_blender", "blender_manifest.toml"), encoding="utf-8").read()
    version = re.search(r'^version = "([^"]+)"', manifest, re.M).group(1)
    os.makedirs(os.path.join(ROOT, "dist"), exist_ok=True)
    out = os.path.join(ROOT, "dist", f"psu_blender-{version}.zip")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for src, prefix in (("psu_blender", ""), ("psu", "psu/")):
            for d, dirs, files in os.walk(os.path.join(ROOT, src)):
                dirs[:] = [x for x in dirs if x != "__pycache__"]
                for f in files:
                    if f.endswith(".pyc"):
                        continue
                    p = os.path.join(d, f)
                    z.write(p, prefix + os.path.relpath(p, os.path.join(ROOT, src)).replace(os.sep, "/"))
    print("wrote", out)
    return out


if __name__ == "__main__":
    main()
