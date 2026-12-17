# Making a PMU package (a new suit, ready to send)

A PMU package (`.pmupkg`) is one file holding a new suit: its model, textures, paint and motions, plus its name,
levels, stats, skills and weapons. You make it in Blender with PSU alone and send it to the server owner, who
reviews it in the suite (every field has a tick box) and adds it to the server. Nothing in it is final until they
import it, so treat the stats as your proposal.

## 1. Make the look

1. Import the suit you want to start from (the **donor**): PSU > Suit > **Import suit**. Your new suit keeps
   everything you don't change from it: its skeleton, motions you don't touch, shields, IK pipes and shared actions
   (tackle, counter).
2. Edit meshes, textures and motions as in the [quickstart](QUICKSTART.md) (sections 3, 3a and 3b).
3. **Export** panel: set **Model name** to a new name of the same length (e.g. `zq9_00`; the server owner will
   tell you if it is taken), then **Export suit**. Read `export_report.txt` for warnings.

## 2. Fill in the suit details

Open **Suit details (PMU package)** (under Export; it appears once a Model name is set).

1. **Start from \<donor\>** fills everything with the donor's values: stats and skills at every level, and its
   weapons. Change only what you want.
2. **Name** (shown in game) and an optional one-line **Description**.
3. **Levels**: how many levels the suit has. Extra levels start as a copy of the highest one.
4. **Level** picks the level shown below. Its **stats** are the ones the game shows (cost, HP, the three
   resistances, ranged and melee boost, movement speed, thruster gauge, respawn time). **Every level** holds the
   two stats the game keeps once per suit: boost speed and turn speed. **Copy to higher levels** copies the shown
   level's stats and skills upwards.
5. **Skills**: up to 16 per level. Type part of a skill's name (`maneuver armor`, `quick boost lv2`) and pick it
   from the list.
6. **Weapons** apply to every level. Each row is **Main** (the suit switches between its main weapons), **Melee** or
   **Sub**; type part of a weapon's name to pick it. The donor's shields, IK helpers and shared actions are kept
   for you and don't need listing. A suit carries at most 16 weapons with those.
7. **Check details** checks it all the way the server owner's import will (unknown skills or weapons, too many
   skills, no main weapon, levels out of range...).

The lists come from the server's data, so they show what the server has today, new weapons included (**Get the
server's latest data** in the add-on preferences fetches it again).

## 3. Make the package

**Make PMU package** (in the Suit details panel or under Export) checks the details again and writes
`<model>.pmupkg` into the export folder. It also saves the details into that folder's `unit.json`. Only the suit's
own files go in (its model folder, paint pack and motion bank); reports and anything else stay out.

Send the `.pmupkg` to the server owner. If they ask for changes, edit, export again and make a new package.

## What the server owner sees

The suite's **Import package...** shows each part with a tick box: the new suit, each level's stats and skills,
the loadout and the files. It also works out the default paint colours from your colour maps and flags paint
regions the donor uses that your suit no longer has (painting them in game would do nothing). Fix those in the
**Paint regions** texture (Textures panel) and export again.

## Without Blender's form

The package is a zip; `unit.json` in the export folder is its unit block, so the same fields can be written by
hand (`name`, `brief`, `levels`, `stats` per level, `skills` per level, `weapons` with `main` / `melee` / `sub`).
Stat names: `cost hp ballistic_resist beam_resist melee_resist ranged_boost melee_boost speed thruster respawn`
per level, `boost_speed turn_speed` on level 1. Anything left out stays the donor's.
