# The suite (server editing app)

`psu_suite` is the Public Military Union server's editing app: events, rotation, banners, quick events, situation
battles, the battle simulator, unit changes, new suits and weapons, weapon and skill tuning, shop and DLC, DP shop,
monthly suits, login gifts, game data, player saves, launcher files and server settings. Save builds the server's
data patch (`fixtures/datadownload_events.json`) and the launcher's files from `tools/events.json`.

    pip install imgui-bundle numpy
    python -m psu_suite                  # the app
    python -m psu_suite --save           # what Save does, without a window
    PMU_SMOKE=1 python -m psu_suite      # smoke test: every tab for a few frames, then quit

Besides the server's own tabs: **Game Files** browses the game's game.cpk (search, export files with their
folders, open .fpk packs and export members, save textures as PNG), and every table in **Game Data > All tables**
exports to CSV and imports back (cells that differ from the game become table edits, applied at Save).

It edits a **server workspace** (a server checkout with `tools/events.json`): `PSU_WORKSPACE`, or `"workspace"` in
the PSU settings file, or `~/Downloads/publicmilitaryunion`. Nothing from a workspace is part of PublicSupplyUnion. The
server checkout's own `tools/pmu_suite.py` starts this app on itself.

Moved here from the server's tools on 2026-12-10; the data patch and the launcher files it builds were compared with
the old tools' byte for byte (identical).

## Motion imports (any animation)

`events.json` `motionImports` entries convert animation into a suit's motion bank when Save runs:

    {"unit": "sdg_00",
     "source": {"kind": "file", "path": "walk.npz"},          # a motion file (data/motions/ when relative)
     "clips": {"a0_walk_fa0": {"from": "walk_cycle", "span": "loop", "loop": true}}}

A motion file is saved from Blender (PSU > Motions > Retarget animation > Save motion file) from any armature Blender
imports (FBX, BVH, glTF ...). `{"kind": "ps2", "pack", "motions", "model", "bone_map"}` reads a PS2 disc extract
(YANM motions); an entry without a source uses the first custom unit's VOTOMS extract. Clip options: see
`psu.motion.retarget.convert`.
