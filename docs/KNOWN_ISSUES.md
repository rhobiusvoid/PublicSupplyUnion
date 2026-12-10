# Known issues and limits (0.1.0)

| Area | What | Why / status |
|---|---|---|
| Motions | Walks and runs look stiff-legged | Blender shows a clip exactly as the game draws it with a suit's leg IK switched off. With IK on, the game places the feet itself while walking (not from the clip) and bends each knee towards `LeftLegVector` / `RightLegVector` (measured: knee bends toward it in 99 % of recorded frames). The foot placement is not decoded yet |
| Motions | Some one-shot motions (boost ends, transforms) bend the legs in game in ways Blender doesn't show | Something in the engine re-poses legs in one-shot clips; under research |
| Motions | Aim poses and the blending between motions are not shown | The game layers these at run time |
| Melee | Hit shapes are our best reading of the tables | Angle zero, direction, tilt axis and the three hit slots are not confirmed in game. Comparing with the hand paths of 99 stock swings did not settle it (no reading puts the arc near the hand). The table numbers are on each shape (custom properties): reports from game testing are very welcome |
| Suits | Without the server's data (game not set up through the PMU launcher and nothing cached), the motion bank is guessed | From the skeleton's bone names and proportions and the suit's effect-command file: right for 200 of 240 suits tested, in the top five for 220. Pick another in **Bank** |
| Suits | Without the server's data: no weapons and no melee hit shapes | They come from the server's tables. The add-on downloads them from the server the launcher set up (it needs the server's `/launcher/datadownload`, added 2026-12-10) |
| Export | Edit the full-detail meshes (Detail 0) | Export copies them into the middle-distance model too (option on by default); the far model (Detail 2) keeps the stock shape, as it uses its own small texture |
| Export | New parts must use one of the suit's own materials | Parts with another suit's textures need texture packing; planned |
| Export | Each part can only use the bones in its own bone list | Weights on other bones move to the nearest parent the part has; the export report lists them |
| Export | New units need the server admin | A new model name makes `unit.json`; the server adds the unit (Public Military Union: events.json newUnits) |
| Export | Motions: edit existing ones, don't add new ones | An edited action is written back into the clip of the same name; only bones you changed are re-keyed. New motion names are not added. A new model gets its own bank (ms_9xx, or the name you set) so suits sharing the stock bank are not changed. Leg keys may be overridden in game on suits with leg IK |
| Export | Two new models may both get bank ms_900 | Each export picks the first ms_9xx the game does not have; it cannot see other people's mods. Set **Bank** to something agreed with the admin, or the admin renames one |
| Models | Map props and avatar items (format 0x12007) are read only partly | Not needed for suits |
| Check | Table checks need the server data patch | Without it the checker looks at files only |
