# Changelog

## 0.2.3 (2026-12-17)

- Add-on: **Suit details (PMU package)** panel. A new suit's name, description, levels, stats and skills per level
  and weapons, filled in a form instead of by hand: **Start from <donor>** copies the donor's values, skills and
  weapons are picked by name from the server's data, **Check details** checks them the way the server owner's import
  will, and **Make PMU package** writes them into the package (and unit.json). Guide: docs/PACKAGES.md.
  Library: psu/unitdetails.py (the lists, a donor's values, the checks).
- Packages leave the export's own reports (export_report.txt, psu_check.txt) out without a warning.
- Exporter: a part left out for using another suit's textures says which materials it may use and what to do.
- Textures panel: the far-set note is no longer cut off.
- Suite import of a unit package: works out the default paint colours from the changed colour maps when the package
  has none, and flags paint regions the donor paints that no part of the new suit has. Save writes the list of new
  suits that keep their donor's IK pipes (the server makes those pipes move).
- Suite: Lv2+ no longer gets +1 on every skill when levels are filled; dropdowns list every option (arrow keys,
  Enter, open on the current value); Save refuses when events.json changed on disk since it was loaded.
- Decompression caches keep the most recently used blocks only (crilayla 512 MB, suite 256 MB).
- Suite, import packages (.pmupkg): "Import package..." reviews a balance package change by change (started from /
  yours now / theirs, conflicts unticked, unnamed fields marked, shared skills show who carries them) and applies only
  what is ticked; "Export package..." writes your balance changes as one. The format is psu/package.py.
- Unit packages (a new suit in one .pmupkg, psu/unitpackage.py): its model files plus a unit block (donor suit,
  code, name, levels, stats in plain names such as hp / ranged_boost / turn_speed, skills, weapons, default paint).
  Anything left out is the donor's. The add-on's Export panel has "Make PMU package" for a new model (unit.json in
  the export folder can be filled in by hand first). Suite Import takes them: every field has a tick box, the files
  go to data/models/<model>/ with the model line, and a taken suit code or model is refused.
  `python -m psu_suite --import PKG [--save]` does the same without the window.
- Import review: raw table edits (tableEdits) say what they touch: a melee row names its melee weapon and the suit
  it is for, columns get their English names, and a cell you never edited shows its game value as the old value.
- Library: Model.extend_palette adds bones to a part's bone list (e.g. finger bones a stock part lacks), so a new
  hand's finger weights no longer fold onto the hand. Existing slots keep their numbers; the name blocks move down.
- Library: copy_to_middle_distance moved from the add-on's exporter to psu/lod.py (scripts can use it).
- Balance suite: `python -m psu_suite --balance` (or the release built by tools/make_balance_release.py, Python
  included): Unit Changes, Weapon Tuning, Skill Tuning, Game Data, working from the server's balance master
  (GET /launcher/balance; the full suite's Save writes it); Export balance package instead of Save.
- Suite: GW-style second forms get their transformed aim poses; table strings already in the pool are reused.

## 0.2.2 (2026-12-12)

- Suite, built models (a new suit whose model was built outside the game, data/models/<model>/joints.json):
  - Clips that slide the weapon joints (shooting, reloading, melee, getting hit: 193 of the template bank's clips)
    now slide them about the built model's grip. Before, the gun sat at the template suit's hand offset in those
    clips, about a unit away from the built hand.
  - The suit's aim poses (unit/ms/aim/<bank>_aim.fpk) are made like its bank: scaled with the model, its joints
    moved and the held finger bones kept still. Before, they kept the template's size and finger grips, so the
    fingers left the built grip whenever the suit aimed.
  - joints.json "_melee" {bone: [x, y, z] degrees}: rotations those bones hold in the melee stance's clips
    (x0_ / x1_, a melee weapon drawn), e.g. a fist for a hand built round a gun grip.
- Suite: Stickers tab (the 256 sticker slots; your own art in a slot), menu screen data (uiscript), sound cues can
  be muted by name, a whole motion bank can be resized (Bank.scale).
- Suite: new weapons get table rows of their own (newWeapons own_rows, on by default): a melee copy a new melee
  number with every swing row of the donor's copied under it, a projectile copy its own projectile row. Tuning a copy
  no longer changes the weapon it was made from. Builds are otherwise unchanged (every weapon swings the same on
  every suit).
- Suite: Weapon Tuning > "Melee swings, suit by suit" edits a melee weapon's swings on one suit (events.json
  weaponRows): a suit without a row of its own gets one, so no other suit changes. It shows the rows as Save builds
  them, so new suits' and new weapons' rows can be edited too; a new weapon's projectile row is edited there as well.
- Suite: much lower CPU use. The unsaved-changes check copied all of events.json twice every frame (about 140 ms a
  frame); it now runs twice a second against a saved copy made once per save. The rows preview builds in a process
  of its own (in a thread it crawled behind the window).

## 0.2.1 (2026-12-11)

- Blender 4.4: importing a suit with motions failed ("module 'bpy_extras.anim_utils' has no attribute
  'action_ensure_channelbag_for_slot'"), and with it the weapons never came in. Two calls the importer used exist
  from Blender 4.5 only; on 4.4 the add-on now makes the motion's channels another way. Every add-on action (import,
  play, export, check, textures, retarget, save motion, report) was run on Blender 4.4.3 and 5.2.5: both write
  the same game files.
- Problem reports showed the version as 0.1.0 on every release; they now show the real version.

## 0.2.0 (2026-12-10)

Brings in the useful parts of Chlore's Preservation Studio (used with permission), rewritten for PSU, and
the Public Military Union server suite.

- Textures (PSU > Textures): paint a suit's colour maps in Blender, or save any texture of its sets (colour, gloss,
  paint regions, bump) as PNG and replace it; export encodes them in the game's own formats (DXT5 / 32-bit, the
  paint pack's member order and alignment kept, bump maps appended to the _Tex.bin).
- Far model: rebuilt at export when the full-detail parts or textures changed. The full-detail parts are simplified
  (edge collapse onto existing vertices: no holes, UV seams stay closed) to about 1,200 triangles and painted from a
  small atlas of the suit's texture sets. Before, the far model kept the stock shape.
- Another imported suit can be the source for Retarget animation (the studio's donor-motion workshop).
- New motion banks and model names also avoid the ones the server's units already use (e.g. ms_768, sdg_00).
- Checker: paint packs (binding first, every bound set present and decodable, formats and sizes as the game's).
- Command line: `files`, `extract`, `textures` (save every texture as PNG; replace from PNG into a mod folder,
  `--far` rebuilds the far model).
- Suite: Game Files tab (browse game.cpk, export files and pack members, save textures as PNG); Game Data tables
  export to CSV and import back as table edits.
- `psu.dds` (DDS and PNG, numpy only), `psu.textures`, `psu.lod`.
- Suite fix: Situation Battle stat rows (unit / weapon levels 50+) are never sold. A situation's Lv99 weapon rows
  were copied with their normal level's shop flag and prices, so the Recycle Ticket shop offered Lv99 weapons and
  the game crashed opening the shop when its lineup drew one.

- The server suite moved into PublicSupplyUnion (`psu_suite`, docs/SUITE.md); same app, builds the same data patch
  and launcher files byte for byte.
- Retarget any animation onto a suit (PSU > Motions > Retarget animation): any armature Blender imports, bones
  matched automatically (Mixamo / HumanIK, Unreal, 3ds Max Biped, CMU BVH ...), converted exactly as the server would,
  previewed, and exported into the motion bank. Save motion file for the server's motionImports.
- `psu.motion.retarget`: the first custom unit's motion converter, generalised to any source (motion files, PS2
  YANM); the same output as before for the existing imports (byte-identical).

Not ported from the studio: its map and terrain editors (no server or game test for custom maps yet), and its
whole-file exports (a full datadownload, language and palette files) and boot version change, which would
overwrite the server's own data: the suite and the server's events pipeline stay the one place units are
registered.

## 0.1.2 (2026-12-10)

- The game is found through its Steam app manifest (any library), and the launcher's stub file by pattern.
- Wording: the docs and the add-on no longer name the game.

## 0.1.1 (2026-12-10)

- The server's data patch now comes from the game server itself: the add-on reads the address the PMU launcher
  wrote into the game folder, downloads `/launcher/datadownload` once, and afterwards only when the server's copy
  changed. Works offline from the last copy. Preferences: **Game server** (optional address), **Get the server's
  latest data**. A local file still overrides it (**Data patch file**).

## 0.1.0 (2026-12-10): first community test release

- Blender add-on (PSU tab): import any stock suit with its armature, meshes and colours, weapons (in hand and
  stowed), melee hit shapes and motions; play motions with a plain-words description; export edited meshes back to
  game files (untouched parts byte-identical; new model names with `unit.json` for the server); check any mod
  folder; Report a problem.
- Export also writes the middle-distance model, and edited motions (changed bones only; a new model gets its own
  bank, ms_9xx).
- Finds the game through Steam's own library list.
- Works without the server data patch: suits by model name, motion bank guessed from the skeleton and the
  suit's effect commands (right for 200 of 240 suits tested).
- `psu` library: game archive, FPK packs, CSVB tables, skeletons, clips, banks, models (read and write), effect
  commands, clip catalogue, checker. Tested byte-identical against the game's own files.
- Command line: `python -m psu check <folder> [--patch ...] [--unit ...]`, `python -m psu clip <name>`.
