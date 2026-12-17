# PublicSupplyUnion

Modding tools for a certain 6v6 game: a way to make a
custom unit, whether a kitbash or refit of suits already in the game or an outsider such as a Patlabor or a
Scopedog, without re-learning the engine's traps each time.

**Version 0.2.3: community test release.** Start with [docs/QUICKSTART.md](docs/QUICKSTART.md);
report problems as in [docs/REPORTING.md](docs/REPORTING.md); limits in [docs/KNOWN_ISSUES.md](docs/KNOWN_ISSUES.md);
the plan in [docs/DESIGN.md](docs/DESIGN.md).

What it does (Blender add-on, PSU tab in the 3D view sidebar):

- **Import** any stock suit from your own game install: armature, meshes with the game's colours, weapons, melee
  hit shapes, motions (each one an Action, described in plain words).
- **Export** edited meshes and edited motions back to game files, replacing a suit's look or as a new model with
  a `unit.json` for the server admin. Untouched parts keep the game's exact bytes. The middle-distance model gets
  your edits and the far model is rebuilt from them (simplified, painted from a small copy of the suit's textures).
- **Textures**: paint the colour maps in Blender, or save any texture (colour, gloss, paint regions, bump) as PNG
  and replace it from a PNG; export writes them in the game's formats.
- **PMU packages**: a new suit in one file, with its name, stats, skills and weapons filled in a form
  ([docs/PACKAGES.md](docs/PACKAGES.md)), ready for the server owner to review and import.
- **Check** any mod folder for the problems the first custom unit ran into, explained in plain words.
- **Server data from the server**: unit codes, motion banks, weapons and melee tables come from the game server
  your PMU launcher uses, kept up to date automatically.
- **Retarget animation**: any animation Blender can import, matched to the suit's bones and converted the way
  the server builds it.
- **The server suite** (`python -m psu_suite`, [docs/SUITE.md](docs/SUITE.md)): the editing app for a server
  workspace, with a game-file browser and CSV export / import of any table.
- **Report a problem**: a text file with your setup and the log, ready to send.

Download the add-on zip from Releases, or build it with `python tools/build_addon.py` (-> `dist/`).

Licence: GPL-3.0-or-later (as Blender requires of add-ons). Nothing from the game is in this repository: the tools
read each user's own installation.

## Check a unit's built files from the command line

    python -m psu check <folder with the built files> --patch <the server's built datadownload json> --unit <code>

The folder is laid out like the game's (unit/ms/..., weapon/ms/...); for Public Military Union that is
`data/launcher/game/upsteam002`, with `fixtures/datadownload_events.json` as the patch. It explains, in plain
words, what the Scopedog taught us to look for: clips the game would silently replace, looping and one-shot
twins, clips the game doesn't know about, clips that don't fit the skeleton, sounds and effects the melee clips
borrow, texture tables that point at the wrong place, vertex data packed differently from the game's, melee rows
out of order or reading arcs of the wrong type.

    python -m psu clip a1_base_fa0_ll

says what a clip name means ("idle, forward a0, space, stance a, lower body, looping").

    python -m psu files zk2 bfcc                      # search the game's file paths
    python -m psu extract <game path> ... --out <folder>
    python -m psu textures zk2_00 --out <folder>      # every texture of a suit as PNG
    python -m psu textures zk2_00 --replace 00 col my_col.png --mod <mod folder> --far

## Run the tests

    python -m unittest discover -s tests -t .

They read your own game files (nothing is stored in the repo); `PSU_TEST_SAMPLE=all` checks every file instead of
a sample.

## The workflow it is built for

1. **Start a unit project**: one folder per unit, with a readable `unit.toml` (name, forms, stats, weapons,
   melee, which motions come from where) and a `.blend` file.
2. **Work in Blender**: import stock suits (mesh, skeleton, every motion clip, hitboxes, muzzles, mount points),
   kitbash parts or bring in an outside model, weight-paint it to the game's skeleton, animate on that skeleton.
3. **Build and check**: one command turns the project into game files. Before anything ships, a checker explains
   every problem in plain words (a missing clip the game will ask for, a borrowed melee effect, a texture table
   that doesn't match its textures, and so on).
4. **Test and compare**: play it in Free Practice; the capture tool records what the game really drew, and Blender
   replays it next to what you authored.

## Ground rules

- The tools never ship game files. They read from your own installation and write only your own work.
- Everything a unit needs lives in its project folder under version control, never hand-edited into server files.
