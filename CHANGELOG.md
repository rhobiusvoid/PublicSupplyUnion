# Changelog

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
