# PublicSupplyUnion quickstart

For anyone on the Public Military Union server who wants to look inside the game's suits, edit them, or make a new
one. You need:

- **Gundam Battle Operation 2** installed through Steam (the tools read your own copy; nothing from the game is
  ever included in the tools).
- **Blender 4.4 or newer.** Made and tested on 5.2 LTS: <https://www.blender.org/download/lts/> (the portable zip
  is fine).
- The game set up through the **PMU launcher** (the add-on gets the server's data from the same server).
- The add-on file `psu_blender-<version>.zip` (from the repository's Releases page or the server's modding
  channel; or build it yourself, see the end of this page).

## 1. Install

1. Blender > Edit > Preferences > Get Extensions > the small menu at the top right > **Install from Disk** >
   pick `psu_blender-<version>.zip`.
2. Open the add-on's preferences (Preferences > Add-ons > PublicSupplyUnion):
   - **Game folder**: leave empty: the add-on asks Steam where the game is. Only if that fails, pick the folder
     that holds `game.cpk`.
   - **Game server**: leave empty. The add-on downloads the server's data (unit codes, each suit's motions,
     weapons and melee hit shapes) from the server your PMU launcher is set up for, and fetches it again only when
     it changes (**Get the server's latest data** checks now). Without it (game not set up through the launcher,
     server unreachable and nothing cached) you get suits by model name with a guessed motion bank.
   - **Data patch file** (optional): a datadownload json to use instead, e.g. to try a patch before it goes live.
   - **Mod folder to view** (optional): someone's mod folder, to look at their work.
   The line at the bottom says whether the game was found.

## 2. Look at a suit

3D view > press **N** > the **PSU** tab.

1. **Suit**: start typing a unit code (`zk2` for Zaku II, `gm_` for GM ...) and pick one.
2. **Motions**: which motions to bring in, as name prefixes. The default brings idle, walk and boost. `*` brings
   all of them (a couple of minutes). Leave it empty for none.
3. **Import suit**.

You get the armature (every bone the game has, including effect and weapon mounts), the meshes with the game's
colours, the weapons (main one in hand, the rest where the suit stows them) and the melee hit shapes (red front,
blue back, green left, yellow right). Under **Motions**, click a motion to play it; the line with the play icon
says what it is in plain words ("evasion (dodge roll), back, ground, stance a, upper body, one-shot").

Hidden by default: decals (emblems and numbers the game fills in) and the suit's other hand-held weapons. They
are in their own collections in the Outliner.

## 3. Edit and export

1. Edit the **full-detail** meshes (Detail 0): move, sculpt, delete, add geometry. Keep the vertex groups: each
   is a bone of the suit, and a vertex follows up to 4 of them. Export copies your edits into the middle-distance
   model too; the far model stays stock.
   Motions: pose bones in an imported motion's action and keyframe them. Export writes the changed bones back into
   that clip (only edits to motions that exist; their names say which clip they are).
2. To add a part: make a mesh, give it one of the suit's own materials (`zk2_00:zk2_00_00_cgfxShader` ...),
   give it vertex groups named after bones (e.g. `Head`), parent it to the suit's armature.
3. **Export** panel:
   - **Model name** empty: your files replace the stock suit's look.
   - **Model name** set (same length, e.g. `zk9_00`): a new model. You also get `unit.json` for the server admin,
     who adds the unit to the server. Edited motions go into a new bank of its own (ms_9xx, or the **Bank** you
     set), so other suits are not affected.
   - **Motions** off: only meshes are exported. With a stock model name, edited motions go into the suit's own
     bank, which other suits may share (the export report says so).
   - **Export suit**. The files go to `Documents/PSU mods/<model>` (or the folder you pick), laid out like the
     game's. Parts you did not touch keep the game's exact bytes.
4. Read `export_report.txt` in that folder: the files, any warnings (weights moved to a parent bone because a part
   cannot use that bone, vertex groups that are not bones ...) and the automatic check.
5. Look at the result: set that folder as **Mod folder to view** and import the model again.
6. Send the folder to the server admin to test in game.

## 4. Check a mod folder

**Check a mod folder** runs the checker on any folder laid out like the game's and writes `psu_check.txt` into it.
It explains, in plain words, the problems the first custom unit (the Scopedog) ran into: clips the game would
silently swap, a texture table that points at the wrong place, melee rows the game would ignore, and more.

## 5. When something goes wrong

**Help > Report a problem**: describe what you did, press OK. It writes a text file (your setup and the add-on's
log, with your user name removed) to `Documents/PSU mods/reports` and opens that folder. Send it, with a
screenshot if you can, in the server's modding channel. See [REPORTING.md](REPORTING.md).

## Known limits (0.1)

See [KNOWN_ISSUES.md](KNOWN_ISSUES.md). The big ones: walks and runs look stiff-legged in Blender (the game's leg IK
is not simulated yet); melee hit shapes are our reading of the tables; the far-distance model stays stock; new parts
must use the suit's own texture sets; motion export edits existing motions only.

## Building the add-on yourself

    git clone https://github.com/rhobiusvoid/PublicSupplyUnion
    python tools/build_addon.py       # -> dist/psu_blender-<version>.zip
    python -m unittest discover -s tests -t .   # needs the game installed; Python 3.11+ with numpy
