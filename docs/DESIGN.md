# PublicSupplyUnion: design

Draft, 2026-12-10. Written after the Scopedog (sdg_00 / sdg_01), the first custom unit on the Public Military
Union server. That unit took weeks of trial and error; this document turns what went wrong into what the tools
must do so the next unit doesn't repeat it.

## 1. What the Scopedog taught us

Each lesson names the failure, why it happened, and the tool feature that prevents it.

| # | What went wrong | Why | What the tools must do |
|---|---|---|---|
| 1 | GW stood and turned like it was in space; dodges were space dodges | Clip names encode stance, mode, body half and loop flag. Mode digit 1 is the **space** set, which we didn't know. The game never errors, it just plays something else | A **clip catalogue** that names every clip in plain words ("ground idle, legs, one-shot"), and a **coverage check** listing, per form and per weapon stance, every clip the game can ask for and where ours comes from |
| 2 | The GW idle played the ground upper body over the space legs | Missing clips fall back silently | Same coverage check: no clip may fall back without the project saying so |
| 3 | The HMG flickered white, black or garbage | Its model came from one donor and its textures from another; the model still held the first donor's texture positions | **Writers compute every derived field** (offsets, sizes, counts, bounds) from the content they write. Nothing derived is copied from a donor |
| 4 | Pile bunker did heat hawk swings with wrong hitboxes | A melee row's side attacks were switched from "strike" to "slash", so they read other suits' swing arcs by number | Melee is edited as **visible hitboxes** in Blender (arcs and thrust capsules per direction), never as table numbers. The checker flags cross-table references |
| 5 | Melee edits never showed up | The game reads the melee table sorted, and stops early on appended rows | The writer keeps every table in the order the game expects; the checker verifies it |
| 6 | Borrowed melee brought the Zaku's heat hawk trails / silence | Effects are tied to clip letters in the model's command file | **Provenance**: every borrowed piece records where it came from and drags its effects, sounds and table rows along, or the checker says what's missing |
| 7 | Blast Bolt behaviour only worked with the Delta Kai's real weapon names | The game's code hard-codes some names | A **known-quirks list** (hard-coded names, coded weapon actions) the checker consults |
| 8 | PS2 motions twisted, leaned and drifted; dozens of converter options | Motions were converted in Python by hand-tuned rules, with no way to see the result before playing | Motion work happens **in Blender**, on the GBO2 skeleton, previewed with the game's exact sampler. Python only exports |
| 9 | Gaps at the waist, hips and cockpit; a box filler that clipped | The PS2 model is rigid parts on single bones | Real **skin weights** (the game supports blended weights, verified on stock suits), painted in Blender; an automatic **see-through scan** in typical poses |
| 10 | One-shot clips (boost ends, transforms) bent 20–50° in game | Something in the engine re-poses legs in one-shot clips; still unexplained | Research item. Until solved, the **capture/replay** tool shows the truth, and the catalogue marks the affected clips |
| 11 | Each test took minutes and a human description | No preview; build, relaunch, play, describe | **Capture and replay** in Blender, a preview that matches the game, a fast incremental build, and one change per test |
| 12 | Settings scattered through a hand-edited, uncommitted events.json; hard to roll back | The server tools grew around the first unit | A **unit project folder** under version control; server data is generated from it |

## 2. Architecture

```
PublicSupplyUnion/
  psu/                 core library (Python): every game format, read + write, round-trip tested
  psu_blender/         Blender add-on (uses psu)
  cli/                 psu build / check / capture / replay
  catalogue/           generated knowledge: clips, stances, tables, known quirks
  docs/
  examples/            sample unit projects
```

### 2.1 Core library (`psu`)

Readers and writers for every format a unit touches, each tested by **round trip on the game's own files**
(read, write, byte-identical) across every stock suit:

- containers: FPK, CPK index, the server's data patch
- motion: animation banks (skeleton, clips, has-anim masks), aim packs, the clip key encoding
- models: Mdl / Vtx / Tex / FWMdl / collision, paint packs (bfcc), weapon models
- per-clip effect commands (fcmd)
- data tables (CSVB): unit_param, unit_view_param, weapon_param (incl. INFIGHT, SLASH, STRIKE), weapon_view_param
  (MOUNT, MOUNTPOS), equip lists

Most of this exists today in the Public Military Union `tools/` folder (gbo2_anim, gbo2_mdl, gbo2_fcmd,
gbo2_csvb, gbo2_votoms_model, gbo2_events ...). It moves here, gets cleaned up and gets tests; the server tools then
import it instead of keeping their own copies.

### 2.2 Unit project

```
my_unit/
  unit.toml        the unit in plain terms
  my_unit.blend    model, rig, motions, hitboxes
  textures/
```

`unit.toml` describes: names and codes, forms (and which form is the transformed one), stats, the weapon list
per form, melee per direction, and a **motion plan**: for each clip group, either "stock clips from suit X", "this
Blender action", or "same as group Y". Anything borrowed carries its source. The build turns this into game files
and table changes for the server's launcher delivery.

### 2.3 Blender add-on

- **Import a stock suit**: skinned mesh, armature at the real joint positions, every clip as an action (named
  through the catalogue), hitboxes as visible gizmos, muzzles and mount points as empties. Useful on its own for
  learning how Bandai built a suit.
- **Kitbash**: import several suits, take parts, re-bind them to the target skeleton.
- **Outsider units**: import FBX / glTF / OBJ, fit it to the GBO2 skeleton, paint weights, retarget motions with
  Blender's own tools.
- **Animate**: actions on the GBO2 skeleton; the viewport shows what the game adds (aim layers, leg IK where the
  suit uses it).
- **Export** into the unit project.

### 2.4 Build, check, capture

- `psu build`: project -> game files + table changes, delivered through the launcher folder.
- `psu check`: the plain-language checker (coverage, references, table order, texture tables, holes, quirks).
- `psu capture` / replay: record the game's real pose and clip list in Free Practice (our own server only), replay
  it in Blender beside the authored action, with a per-bone difference report.

## 3. Milestones

| | Goal | Done when |
|---|---|---|
| M0 | Core library + tests | Every format round-trips byte-identical on all stock suits |
| M1 | Blender import (read-only) | Any stock suit opens in Blender with mesh, skeleton, all clips, hitboxes |
| M2 | Unit project + build + check | The Scopedog rebuilt from a `unit.toml` gives the same files as today; the checker reports its known problems |
| M3 | Kitbash export | A refit (e.g. a Zaku variant) goes from Blender to Free Practice with no hand edits |
| M4 | Motion export + capture/replay | A new Blender action plays in game; its capture replays in Blender |
| M5 | Outsider workflow | The Scopedog redone through Blender (import, weights, retarget); then a Patlabor-type unit |

### M0 plan: the core library

Constraint: the add-on runs the library inside Blender 5.2 LTS (bundled Python 3.13.13, numpy 2.3.4), so `psu`
uses **only the standard library and numpy**. OpenCV and other extras stay in the command-line tools.

| `psu` module | Comes from (Public Military Union `tools/`) | Round-trip test |
|---|---|---|
| `psu.containers.cpk` | gbo2_gamecpk (game.cpk index and reads) | read every entry of the index |
| `psu.containers.fpk` | gbo2_anim fpk_read / fpk_write | every .fpk of the game rewrites byte-identical |
| `psu.containers.patch` | gbo2_rotation (the server's data patch: list, get, replace) | the captured patch rewrites byte-identical |
| `psu.tables` | gbo2_csvb + table helpers in gbo2_events / gbo2_rotation | every .bin table file rewrites byte-identical; named columns from the meta tables |
| `psu.motion.skeleton`, `.clip`, `.bank` | gbo2_anim (Skel, has-anim masks, copy_clips, retarget), votoms_motion (key decoding, build_clip), gbo2_animpreview (translation tracks) | every clip of every bank decodes and re-encodes to identical keys |
| `psu.model` | gbo2_mdl (reader), gbo2_votoms_model (vertex formats, submesh writer, relayout, texture table), DDS helpers | every stock suit and weapon model rewrites byte-identical; derived fields recomputed, never copied |
| `psu.fcmd` | gbo2_fcmd | every model's .fcmd rewrites byte-identical |

The Scopedog-specific converters (votoms_*, PS2 import) stay in the server repo: they become one importer among
others later, not part of the core.

### Progress

- **M0 done 2026-12-10.** `psu` = containers (cpk, fpk), tables, motion (skeleton, clip, bank), model, fcmd, names,
  suits, posing. 19 tests, also run in Blender's Python. Checked byte-identical: all 3,885 game packs; every table
  file of the data patch; sampled clips, masks, skeletons, banks, fcmd files; `relayout` rebuilds 149 of 150
  sampled models exactly (the odd one is a 0x12007 avatar item). The PMU server tools still use their own copies:
  switching them to `psu` waits until the Scopedog build is next touched, with a byte-for-byte check of its output.
- **M1 first pass 2026-12-10.** `psu_blender` imports any stock suit (armature, skinned meshes with normals and UVs,
  colour textures, decals hidden) and its motions as Actions; pose math equals the game-verified preview renderer
  (body bones identical to 1e-15). Full Zaku bank: 1,900 motions in about 2 minutes. Melee hit shapes drawn from
  INFIGHT / SLASH / STRIKE (`psu.melee`, geometry unconfirmed). Weapons from
  weapon_equip_param / weapon_view_param: the main one in hand, others at their stow places (MOUNT / MOUNTPOS),
  textures from color_change/bfcc/weapon. Still to do for M1: leg IK.
- **M2 started 2026-12-10**: `psu.catalogue` (clip names in plain words, 53 actions from all 486 banks) and
  `python -m psu check` (bank vs its donor, loop twins, has_anim, clip/skeleton fit, effect commands vs the donor
  suit's, model packing / texture table / bounds, INFIGHT order and arc types). Calibrated on stock files (length-0
  clips and clips without commands are normal: 121 and 1,668 of the Zaku's). On today's Scopedog: 0 problems, the
  7 missing space idles (the GW ground-set swap) as a warning. On the HMG from before its fix: the texture table
  problem. Not yet: unit.toml and `psu build`.
- **0.1.0 community test release 2026-12-10**: geometry writer (`Model.replace_geometry`: any edit, counts / bounds
  / offsets recomputed; unchanged geometry rewrites byte-identical on 60 sampled models), `psu.build` (same name, or
  a new name the Scopedog way + `unit.json` for newUnits), Blender Export / Check / Report a problem, error capture
  with a log, bank guessing without the server patch (top-1 78 %, top-5 90 % on 60 suits), mod folders to view
  (PSU_OVERLAY; builders always read stock). Every suit of the catalogue imports (degenerate game triangles crashed
  Blender's custom normals: filtered). Community docs: QUICKSTART, REPORTING, KNOWN_ISSUES, CHANGELOG.
  Then: middle-distance export (detail-1 parts get the edited detail-0 geometry per material), motion export
  (actions -> clips via posing.locals_to_curves, changed bones only, Bank.rename for a unit's own bank), bank guess
  with joint offsets + fcmd table names (200/240 top-1), Steam library lookup via libraryfolders.vdf.
- Research 2026-12-10, not yet usable: leg IK. In stock walks the clip moves LeftLegVector / RightLegVector (sideways
  and up, never forward; feet barely move); in posecap recordings the knee bends toward LegVector (cos 0.999), so
  it acts as the knee pole; foot placement while walking comes from the engine. Melee arcs: no reading of the SLASH
  row puts the arc near the hand path of 99 stock swings (all ~1.5 radii), so swings cannot settle the convention.
- Found on the way: model vertices are in **model space in every format** (the node transform the old reader
  applied to rigid parts was wrong; checked on 400+ submeshes against the mesh bounds). Rigid submeshes ride the bone at
  their mesh palette's slot +0x48 (not a node number: zk2_00's visor said LeftLegVector when read as one). Texture
  table = header +0x78, 16-byte records, count at +0xbc. Body bones bind with identity rotation; mounts (muzzles, weapon slots) do
  not. The unit tables (unit_param, unit_view_param ...) are only in the server's data patch, not in game.cpk.

## 4. Open research

- What re-poses legs in one-shot clips (boost ends, transforms): needed for an exact preview.
- The leg IK itself (UnitIkSystem, when unit_view_param IKを使用するか？ is set). `LeftLegVector` / `RightLegVector`
  are children of SubRoot, bound in front of the knee (zk2_00: 1.32, 6, 5); the Zaku walk swings them about +-3
  units in x with z fixed, while the leg bones barely rotate. Until the solver is known, Blender shows FK legs.
- Which clips each form and weapon stance can request, from the game's own tables, to generate the coverage list.
- Melee shape geometry: which way 開始角度 / 区間角度 run, what 傾き rolls about, whether 半径 is measured from the
  suit's centre, what the three hit slots (１つ目 ２つ目 ３つ目, twice) are. Check by capturing a swing in Free
  Practice (our server) next to the drawn shape.
- Collision (`_collision.bin`) layout: hurtboxes for units with a different body.
