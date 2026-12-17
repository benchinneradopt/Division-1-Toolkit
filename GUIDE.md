# The Division (2016) Modding Guide

A map of how Tom Clancy's The Division stores its data and works out health and damage, and what a realism overhaul would change. Everything here was worked out by reading the PC game files with the Division Toolkit. This guide contains no game files.

## Ground rules

- **Study only, for now.** The Division is always online and has a PvP Dark Zone. Loading edited files into it risks a ban and is cheating from everyone else's point of view. In an online game the server usually decides health and damage anyway.
- **The always-online check stays untouched.** Getting around it is illegal in the US (DMCA Section 1201) unless the servers are shut down, and even then the exemptions are narrow.
- **Never share game files.** Share tools, notes, numbers and patch instructions. Every user extracts from their own copy.
- **When this changes:** if Ubisoft shuts down the servers, releases an offline mode or allows modding, the Repack tab gets built and the realism patch becomes a real mod.

## 1. Where the data lives

| Path (inside the game folder) | What it is |
| --- | --- |
| `rogue/sdf/pc/data/sdf.sdftoc` | The index: names and locations of 1,233,407 files |
| `rogue/sdf/pc/data/sdf-a-*.sdfdata`, `sdf-b-*`, `sdf-c-*` | The packages that hold file data (about 42 GB) |
| `rogue/sdf_streaming/pc/<world>/<tile>/data/` | Map tiles: each tile is its own small archive (same format) |
| `rogue/voice/windows/<language>/` (inside the archive) | Voice lines, 9 languages (.wem) |
| `rogue/sound/windows/` (inside the archive) | Sound banks (.bnk), streamed sounds (.wem) and Wwise name tables (.txt) |
| `thedivision.exe` | The game (25 MB) |
| `uplay_r1_loader64.dll` | Ubisoft Connect hook |

## 2. The archive format (TOC version 22)

**Index header:** the text `WEST`, then three 32-bit numbers: version (22), file tree size, compressed file tree size. The file tree is one zlib stream that ends 0x30 bytes before the end of the index.

**File tree.** A compact name tree. Each tag byte means:

| Tag byte | Meaning |
| --- | --- |
| `0x01`-`0x1F` | A piece of the file name, this many bytes long |
| `A`-`Z` | A file entry; the branch ends here |
| anything else | A branch: this character, then a 4-byte position of the other branch |

**File entry (`B`).** Tag, 4 bytes, a flags byte, one extra byte if `flags & 1`, two extra bytes if `flags & 2`, then a control byte, the size, the compressed size (only if compressed), the offset, a 2-byte package number and a 4-byte file id.

- Size width = `(control & 3) + 1` bytes; offset width = `(control >> 2) & 7` bytes; `control & 0x20` = compressed.
- Package number → file: under 1000 = `sdf-a-NNNN`, under 2000 = `sdf-b-NNNN`, under 3000 = `sdf-c-NNNN`, under 4000 = `sdf-d-NNNN` (baked maps, cutscenes and the large mips of 5,682 textures; earlier versions of this toolkit missed these files).

**Texture entry (`C`).** Tag, 4 bytes, flags, then a DDS header number: 1 byte if `flags & 1`, 2 bytes if `flags & 2`. Then two chunks, each laid out like a `B` entry's data part (control, size, compressed size, offset, package), followed by a page table (2 bytes per 64 KB page, 0 = 65,536) when the chunk is compressed and bigger than 64 KB, and a 4-byte id.

- The DDS headers live at the end of `sdf.sdftoc`: after the package records (48 bytes each, starting with `massive`) come 536 slots of 152 bytes: a 4-byte length (128, or 148 with a DX10 extension) and a normal DDS header.
- Chunk 1 + chunk 2 is the normal mip chain cut at a fixed point: chunk 2 is always the last 87 blocks (the size of a 32×32 chain), so header + chunk 1 + chunk 2 is a complete .dds. For square textures the cut lands on a mip boundary; for others it falls inside a mip.
- Formats used: BC1 (26,511), BC7 (11,514), BC3 (2,572), BC4 (7), BC2 (4). 253 `C` entries without a header number are `.mpointcloud` data, not textures.
- 5,682 textures keep their large mips in the `sdf-d` packages (3000+). They are complete like all the others.

**Rest of `sdf.sdftoc` (TOC v22).** Header: `WEST`, version, tree size, packed tree size, 0, package count (3042), DDS slot count (536). Then the TOC's own 48-byte record, a 321-byte block (purpose unknown, left alone), a **package size table** (u32 per package: each `.sdfdata` file's exact size), one 48-byte record per package (`massive\0`, two u32 and 32 bytes), the DDS header slots, the zlib-packed tree, and a 48-byte trailer (a copy of the TOC's own record).

**Packages (`.sdfdata`).** Each starts with a 56-byte header: `BERG`, the version (22) and the package's 48-byte record from the TOC; data starts at offset 56. Unused package numbers have size 0 in the table and ship as 5-byte files containing `dummy` (100 of them have no file at all).

**Compressed data.** Stored in 64 KB pages. Each page is its own zlib stream, except pages that would not shrink, which are stored raw. A reader has to try zlib per page and fall back to raw.

**Counts in the PC version:** 1,233,407 entries: 1,233,154 readable (1,192,546 files and 40,608 complete textures); only the 253 `.mpointcloud` entries are not decoded yet.

### Map tiles

`rogue/sdf_streaming/pc/` holds three worlds: `nyc_manhattan` (main map), `sv_nyc_manhattan` (Survival DLC) and `nyc_brooklyn` (prologue). `tileconfig.txt` lists the tiles as `x y z` with `tileSize = 600` (metres). Folder names are `tile{x}x{z}x{y}` with four digits (`-001` for negatives), plus `global` (whole-map data) and one special tile `16666x16666`. Each `data` folder is a normal archive with one package `sdf-a-0000.sdfdata` and a patch history in `sdf.sdfver`.

Most map files (`.mbucket`, `.mbuilding`, `.mgraphobject`, `.mcompoundnode`) are **BVM** files: `FF 'BVM'`, a string table (count, then length + bytes; numbers use 6 bits in the first byte with `0x40` meaning "more bytes follow", then 7 bits per byte with `0x80`), then a binary value tree that is not decoded yet. The string table holds the field names and every linked file path (models `.mmb`, physics `.mphys`, textures, shaders, scripts). `.mphys` files start with `PHYS`, models with `MMB`.

**Where a tile is.** Tile `(x, z)` covers world X from `x × 600` to `(x + 1) × 600` metres and Z from `z × 600` to `(z + 1) × 600` (Z points north on the map). Checked on the full install: 99.7% of placed objects land inside their own tile's square; the rest are child objects stored relative to their parent (they sit near 0, 0).

**Object positions.** Placed objects store a 3×4 transform as three `0x07`-tagged rows of four floats; the fourth float of each row is the X, Y (height) and Z position.

**The in-game map.** Each world's map is drawn from `rogue/maps/<map id>/settings/<id>/mergedmesh.mmb` (map id = the folder under `rogue/baked_maps/` in the world's `global` tile: Manhattan `10e27958…`, Survival `4afb45fa…`, Brooklyn `668aa1a3…`). Layout: `MMB` 0x0B, file size, the name `MergedMesh`, a bounding box (six floats at 0x1C), vertex count at 0x9C, index count at 0xA0, then from 0xA8: positions as four int16 per vertex (`x, y, z, w`; world = value × w / 32768), a second 8-byte-per-vertex stream (normal/colour), and the triangle indices (16-bit up to 65,535 vertices, else 32-bit). Manhattan: 610,463 vertices, 360,380 triangles. Survival's own mesh is in an unshipped package, so the Map Reader shows the Manhattan map for it.

### Audio

Wwise. Every sound is Wwise Vorbis (format tag `0xFFFF`, sample count at offset 0x18 of the fmt chunk). Banks (`.bnk`) have `BKHD`, `DIDX` (id, offset, size per sound) and `DATA`. The `.txt` file next to each bank is Wwise's SoundbanksInfo table: sound id → name, source path and Wwise path, which also names the streamed `<id>.wem` files. Browsers can't play Wwise Vorbis, so the Audio Browser converts with vgmstream-cli.

## 3. The config language ("juice")

Gameplay settings are plain text under `rogue/game system data/` (13,918 files):

| Extension | Holds |
| --- | --- |
| `.fruit` | Definitions: which fields a type has, with defaults |
| `.juice`, `.rejuice` | Values |
| `.mweapon` | Weapons |
| `.mattrib` | Enemy stat progressions |
| `.mdict` | Attribute dictionaries: the formulas for health, damage, armor and more |
| `.mstatuseffect` | Status effects such as bleeding |
| `.mitem` | Items |

The syntax: an `include` line, then blocks like `Weapon player_weapon_assaultrifle_M4 < uid=... > : weapon_assaultrifle_v2`, opened and closed with braces. The part after the colon is the parent block; anything the child doesn't set comes from the parent. Inside a block, each line is `myFieldName value`.

## 4. How health and damage work

These formulas are quoted from the attribute dictionaries (open the Formulas view in Gameplay Data to see them in full).

**Your gun's damage** (`weapon_dictionary.mdict`, `PhysicalDamageMinFinal` / `MaxFinal`): the gun's base damage times your firearms stat (`PrimaryOffensiveFinal * 0.01`), plus weapon-type damage, times all damage bonuses from gear and talents.

**Headshots** (`DamageMultiplierHeadFinal`): the weapon's head multiplier plus bonuses, capped at 10 (`WeaponDamageHeadCAP`). Assault rifles use 1.75.

**Your health** (`attribute_dictionary.mdict`, `HealthFinal`): stamina × 30 (`PrimaryDefensiveCalc`), plus a bracket base (`HealthDefaultByBracket`), plus bonuses. It is split into 3 segments that refill by themselves (`HealthSegmentsFinal`, regen after `HealthRegenDelayFinal` = 6 seconds).

**Enemy health:** each enemy type's base health (`juice/attribute/progression/*.mattrib`, e.g. a Rikers gunner has 6,000 health and 6,000 special-role armor), multiplied by co-op scaling (`ScalingDifficultyHealthMod`: ×1.35 with 2 players, higher with more) and by gear-score bracket.

**Armor** (`ArmorMitigationPercentageCalc`): your armor rating divided by a divisor that grows with gear score, capped at 70% blocked (90% with bonuses).

## 5. Why it feels like a bullet sponge

1. **Gear-score brackets** (`rejuice/difficultybracketscaling.rejuice`): from gear score 182 up, enemy health is multiplied by 63,023, then 75,042, 92,939 and 110,191. Armor divisors climb from 8,200 to 23,906 and beyond.
2. **Level gap** (`juice/combat/levelbalancing.juice`): enemies 5 levels above you hit 3.05× harder.
3. **Co-op scaling:** enemy health rises with each extra player (×1.35 with 2 players).
4. **Stat scaling:** your damage and health both grow with gear, so fights stay long at every level.

## 6. Survival and medical systems already in the game

- **Survival needs** (`rejuice/survivalmechanicssettings.rejuice`, used by the Survival DLC): hunger rate −0.1, thirst −0.1, disease −0.027, cold +0.055. The base game never switches this system on. How it gets switched on is not mapped yet.
- **Bleeding:** `juice/statuseffects/bleed.mstatuseffect`.
- **Downed and bleeding out:** downed health is 50% of full health (`DownedHealthFinal`).
- **Healing items:** first aid, stim packs and medkits, with skill mods in `rejuice/player_firstaid_mods.rejuice` and others.

## 7. The realism patch

Built by the Realism Patch tab. It writes edited copies of the files plus `REPORT.md` and `changes.csv`. All values can be changed in the app.

| # | Change | File | Default target |
| --- | --- | --- | --- |
| 1 | Gear-score health multiplier | `rejuice/difficultybracketscaling.rejuice` | ×1 in every bracket |
| 2 | Armor divisor | same | 8,200 everywhere |
| 3 | Level-gap damage | `juice/combat/levelbalancing.juice` | ×1.0 |
| 4 | Co-op health scaling | `juice/attribute/dictionary/mp_scaling_dictionary.mdict` | ×1.0 |
| 5 | Gun damage = listed base damage | `juice/attribute/dictionary/weapon_dictionary.mdict` | on |
| 6 | Player health | `juice/attribute/dictionary/attribute_dictionary.mdict` | 300 |
| 7 | Enemy health | `juice/attribute/progression/*.mattrib` | 300 regular, 450 heavy/elite, 600 named |
| 8 | Enemy armor and armor cap | progression files, `attribute_dictionary.mdict` | 0 base, 35% cap |
| 9 | Headshot multiplier | player `juice/weapon/*.mweapon` | 6.0 |
| 10 | Enemy gun damage | `juice/weapon/npc_weapon_*.mweapon` | ×1.25 |
| 11 | Health regen | `attribute_dictionary.mdict` | 1 segment, no regen in cover |
| 12 | Survival needs everywhere | not mapped yet | not changed |

**Result with the defaults:** an M4 (50-125 damage) drops a regular enemy in 4 body hits, and one headshot kills. Enemy rifles kill you in 4-5 hits. Drones, turrets, vehicles, targets, civilians and animals are left alone.

**Untested:** none of this has run in the game. The Damage Calculator tab checks the numbers on paper.

## 8. Cosmetic texture mods (Texture Studio)

The Texture Studio (in the Texture Viewer, or *Texture Studio* in the launcher) makes **texture packs** for character, gear and weapon textures, and plays the game with them.

- **Make:** pick a texture, then drop in your PNG, JPG or DDS, or use *Quick recolor*. It is resized to the game's size and encoded in the game's format (BC1, BC3, BC4, BC7 or uncompressed) with every mip level. For the best quality, make the `.dds` yourself with the same format, size and mip count.
- **Checks** (every texture, every time): same format, size and mip count; not the unchanged original; no new transparency (at most 2% of pixels may turn see-through); not much brighter (average brightness up by at most 25 points, very bright pixels up by at most 25 points); glow/emissive and test textures, and everything outside characters, gear and weapons, can't be replaced. Normal maps skip the brightness and transparency checks.
- **Share:** *Export .dtpack* (a zip of your `.dds` files and a manifest). Imported packs are checked again. Share only your own work, never unchanged game textures (the checks refuse those).
- **Play modded:** tick packs, press *Play modded*, accept the agreement and the checklist (solo PvE, no Dark Zone or PvP, no groups). The toolkit backs up `sdf.sdftoc` with its SHA-1, writes the new texture data into unused package slots (never into the game's own packages), points the replaced textures' index entries at it, checks the new index (the replaced textures read back exactly; 3,000 other entries unchanged), starts the game, and puts the original files back when the game closes.
- **If something goes wrong:** the launcher offers to restore at its next start; *Restore original files* in the Texture Studio does it any time; Steam's *Verify integrity of game files* also repairs everything. If a game update replaced `sdf.sdftoc` meanwhile, it is left alone.
- **Session reports:** each modded session is saved in `mods/sessions/` in the settings folder: every step with its time, how long the game ran, and crash evidence found after it closed. Evidence comes from the Windows event log (Application Error 1000, Windows Error Reporting 1001, Application Hang 1002 for `thedivision.exe`), the Windows Error Reporting folders, `CrashDumps`, and new `.dmp`/`.log`/`.txt` files in the game folder and `Documents\My Games`; on Linux, the same places in the Proton prefix and `~/steam-365590.log`. A game that closes within 90 seconds with no crash report counts as *Closed early*: it may have refused the changed index. The game is never attached to or read while it runs.
- **Suspects and Split test:** textures from a session that crashed or closed early are suspect until a later session with them runs fine. *Play modded* refuses the exact set that went wrong, and suspect textures, unless you choose *Play anyway*. *Split test* runs half of the suspects; a clean run clears them, a crash narrows it down. When one texture is left from a bad session, it is shown as the likely cause.
- **Not touched, ever:** the game's program, memory, anti-cheat and online checks. Nothing is bypassed. If the game refuses modified files, restore and play without mods.

Ubisoft's rules for The Division don't allow modding, and accounts can be banned for it, cosmetic mods included. Whether to use mods is your decision, at your own risk.

### Gear Visibility (research)

Character gear models (`.mmb`, version 11) start with `MMB` 0x0B, a u32, the bone count, then one record per bone: u16 name length, the name, a 4×4 local matrix (16 floats, row-major, translation in the last row, relative to the parent) and an i16 parent index. All 1,217 player gear and vanity models follow this layout. The mesh parts after the bones are described under *Model files* below.

Backpack models carry attach points: `Backpack`, `Backpack_Weapon_Attach` (the stowed weapon), `Backpack_Pouch`, `_Knife`, `_Bottle`, `_Gasmask_Attach`, `_HazmatBag_Attach`, `_SkillItem1/2_Attach`, `_GrapplingHook_Attach`. The Gear Visibility page shrinks chosen attach bones to 1/1000 (only the 9 rotation/scale numbers change; position and file size stay the same), saves the edited copy for study and checks that the installer could place it. Installing gear edits is locked in this version: it unlocks once texture packs are confirmed to work in game.

### Model files (.mmb) and the Model Viewer

After the bones comes a u32 part count, then one header per part:

- u16 name length, name; 12 floats (bounding box min and max, radius, centre, two more)
- vertex layout: u8, u8, u8 attribute count, u8, then 4 bytes per attribute: format, 0, usage, stream (0x80 = second stream)
- the bones the part is skinned to (skipped by the viewer)
- u8 detail-level count, then 40 bytes per level, most detailed first: f32, u32 vertices, u32, u32 indices, u32, u32 stream-0 offset, u32 stream-1 offset, u32 index offset (relative to the part's data), u32 file offset, u32 size
- 37 or more bytes: two floats, a short list, flags, and one more detail level that is not stored in the file

The vertex and index data follow all headers, per part from least to most detailed. Formats seen: `0x0b` position as 4 × int16 (x, y, z × w / 32768 metres, so w is a scale: 1 for pistols, 2 for rifles), `0x0f` 4 bone indices, `0x0e` 4 bytes normalised (normal, tangent), `0x13` UV as 2 × int16 / 32767, `0x06` 3 floats (cloth positions and normals), `0x05` 4 floats, `0x08` 2 floats (second UV set). Indices are u16 triangle lists. Weapon parts are stored assembled in one model space (Y up, barrel along +Z). Gear is in body space, so separate gear models line up as an outfit. All 1,438 weapon and wearable models decode with this layout.

### Characters, skeletons and outfit items

- **Skeletons:** `[characters]/[generic]/skeleton_male_player.mmb` and `skeleton_female_player.mmb` hold the player skeleton: 95 bones in an A-pose, from `Hips` through every finger, plus the holster, backpack and weapon attach joints. They also hold a base body mesh. NPCs, heavies and civilians have their own skeleton files, and every NPC model carries its own 77 to 95 bones.
- **Agent heads:** `[heads]/[player]/[male|female]/ch_pm_01..08` and `ch_pf_01..08`. Each has five hairstyles (`hair/…_hh_01..05`, plus a `_hat` cut for wearing under a hat), and the men have beards (`_hb_01..04`). The head carries attach joints for what goes on it: `Glasses_Offset`, `Gas_Mask_Offset`, `Hat_Offset`, `Nose_Ring_Offset`, `Ear_Left/Right_Ring_Offset`, `Brow_Left_Ring_Offset` and `Chin_Ring_Offset`. Glasses and piercings (`[accessories_shared]`) and face-gear masks are made relative to those joints. Everything else (heads, hair, clothes, gear) is in body space.
- **Items:** wearables are `ArmorItem` (and `SurvivalItem`) blocks in `game system data/juice/item/*.mitem`. Each one has:
  - an English name (`myUIName`);
  - a male and a female graph object (`myMaleVisualGearName`, `myFemaleVisualGearName`), which names the `.mmb` and its textures;
  - tags (slot, tier, set);
  - sometimes a colour palette (`myGearColorOverride`).

  The slot comes from the template the item inherits from (`myEquipmentSlot`).
- **Colours:** clothing textures (`_d.dds`) are a neutral grey. The `blinn-phong cloth 3coloroverlay` shader tints them with the item's palette (`rejuice/gearcolorpalettes_vanity.rejuice`, `myColor1..4`), using the red, green and blue channels of the model's `_c.dds` as masks. Items without a palette override have no colour constants in their graph object; where their colour comes from is an open question.
- **The character-screen look** is set in `juice/class/global_character_settings.juice` (`myFEDefaultChest/Shirt/Pants/Shoes/HandsGraphObject`).
- **Where items come from** is spread over the files that name an item in their body. `include` lines at the top only load other files and say nothing about rewards. The sources:
  - outfit sets (`juice/vanity`);
  - store bundles and the Premium Credits stock (`juice/vendors/hardcurrency`);
  - outfit cache collections (`juice/mysterybox`);
  - reward groups (`juice/rewards`), which are granted by collectible types (`juice/collectables/collectabletypes.juice`, `myCompletionReward`), ISAC assignments (`juice/assignment`) and other rewards;
  - Survival crafting blueprints (`myCraftedItem`);
  - loot tables that pick items by tag (`myIncludeTags` lists alternatives; `myExcludeTags` rules items out). Those tables are handed out by rewards, vendors and cache items.


**Wardrobe:** every outfit piece with a tick box for "I own this", progress per slot, filters (missing, owned, slot, source) and the sources. Saved in `wardrobe.json` in the settings folder (Reset removes it only when *projects* is ticked).

**Live preview:** in the Texture Studio, *Preview on 3D model* finds the model that uses the texture and shows your version on it. The Studio keeps the current version in memory and the Model Viewer checks for a new one every second. Only colour textures (`_d`) show on the model.

## 9. Open questions for the community

- How Survival mode switches on hunger, thirst, cold and disease, and whether it can be applied everywhere.
- Which values the server enforces and which the client uses.
- The Survival map's `mergedmesh.mmb` uses a different layout from Manhattan's and Brooklyn's (the Map Reader shows the Manhattan map for it).
- The BVM value tree (map data) after the string table.
- The `.mpointcloud` entries (`C` entries without a DDS header).
- First-person camera: the camera files (`juice/camera/`) only have over-the-shoulder modes.
- Shotgun pellet counts (not in the weapon files).
- Model files name one more, more detailed level per part that is not stored in the file itself; where it lives (if anywhere) is unknown.
- Which material each model part uses (the viewer picks textures by name).
- The colours of clothing items that have no palette override.
- Seven character models use an older layout (`MUCM` or a different `MMB` version, and the early "TGF" head).

## 10. Using the toolkit

**Start:** run `Division Toolkit.exe` (or double-click `Division Toolkit.bat` to run from the source with Python and PySide6). The app is one window with an animated theme, a sidebar and a Home screen: tool tiles with their status, your game folder, the cosmetic-mod status and the plugins. Every tool (Toolkit, Texture Viewer, Model Viewer, Texture Studio, Mod Workshop, Audio Browser, Map Reader) opens inside the window; links between tools open the right tool there too, and downloads ask where to save (the output folder by default). ↗ on a tool's bar opens it in your normal browser. *Settings* holds the folders and the animation options; *Log* shows what the tools print. Closing the window stops everything. The game folder is only ever read (Texture Studio's *Play modded* is the one exception). The classic launcher (`launcher_gui.py`, opening tools in Edge/Chrome/Brave app windows) is still included.

**First launch:** a three-step setup guide. *Tools* shows what the toolkit needs and what is already there; vgmstream (for audio) has an Install button that asks before it downloads anything. *Folders* finds the game folder when it can, checks it, and sets the output folder (a new, empty one is best, so Reset can clear it later). *All set* sums it up, and *Start using the toolkit* opens the app. *Settings → Run setup again* shows it again.

**Play:** ▶ Play in the sidebar (or on Home) starts the game through Steam, the same as Steam's own Play button. It won't start a second copy, and if texture mods from an earlier session are still installed it offers to put the original files back first. A Ubisoft Connect copy is started from Ubisoft Connect.

**Reset:** *Settings → Reset the toolkit…* removes everything the toolkit saved on this computer (settings, caches, page data, downloaded tools, reports) and, ticked by default, the exported copies of game files in the output folder. Projects and saved looks, texture packs, and plugins you added stay unless you tick them. The app restarts, wipes them before anything opens them, and starts the setup guide. It never touches the game folder, only empties an output folder that the toolkit made itself, and is refused while cosmetic mods are installed (restore first).

| Tool | What it does |
| --- | --- |
| Toolkit | Setup, browse and extract every file, gameplay data, realism patch, damage calculator, this guide |
| Texture Viewer | All 56,980 textures by category (buildings, characters, weapons, vehicles, props, UI, effects, materials, DLC areas, map LODs…), viewer and grid, channels, mips, export .dds or .png |
| Audio Browser | Sound effects, music, 103 banks and voice lines in 9 languages with their Wwise names; play, export .wav or .wem |
| Map Reader | The game's own map of each world with the 600 m streaming tiles on top. Click an area: a big map opens with that tile highlighted and its objects shown as dots. Tile contents, field names, linked files, search across tiles |

**Switching tools:** the buttons at the top right of every tool, or the Open buttons in the launcher. A tool that is already open is brought to the front instead of opening twice.

**Sending between tools:** "Send to Toolkit", "Textures → Texture Viewer" and similar buttons put a file list or a search into another tool's **Inbox** (top right), with actions such as *Extract all* or *Show these textures*. Lists can also be saved as `.dtlist.json` files and loaded with *Import list…*. Example: in the Map Reader open a tile, click **Linked files**, then send its textures to the Texture Viewer.

**Playing audio:** the game's audio is Wwise Vorbis, which browsers can't play. The first time you press Play, the Audio Browser offers to download vgmstream (free, open source) from its official GitHub release and saves it in the settings folder. You can also point it at a `vgmstream-cli.exe` you already have.

**Plugins:** the launcher's *Project & plugins* card and the Toolkit's Plugins tab list them; tick a plugin to switch it on and press Open for its page. Recipes, Format Lab, Config Explorer and Where Used are on by default. Script Console is off by default because it runs the Python you type. Plugins you add (to the folder that *Plugins folder* opens) always start switched off and ask before their code runs. Plugin buttons also appear in Browse when you preview a file: *Open in Config Explorer*, *Open in Format Lab*, *Where is this used?*. Write your own in the **Mod Workshop** (🛠 Workshop at the top of every tool): it has an editor, starters, a console, a route tester, the API reference, a map of the game data and an ideas board. Built-in plugins open read-only there; *Make my copy* gives you an editable copy that replaces the built-in. Details in `PLUGINS.md`.

**Projects:** press ☆ in Browse, the Texture Viewer, the Audio Browser, the Map Reader (tile), Config Explorer or Where Used to pin something. The Project tab lists pins with notes, map tiles and saved searches, and opens each one in the right tool. *Export / share* saves a `.dtproject` file; *Import…* opens one from someone else. Projects hold names, notes, recipes and templates only, never game files.

**Recipes:** a recipe is a list of rules: which files (regex), which block or type, which field, and `set`, `mul`, `add`, `min` or `max`. Tick several to stack them, press *Preview changes* to see every edit, then *Write edited copies*. Share recipes as `.json` files or inside a project.

**Settings and outputs:** settings are in `%APPDATA%\DivisionToolkit\` (Linux: `~/.config/DivisionToolkit/`). Exports go to the output folder (default `output` next to the toolkit): `extracted/`, `extracted_maps/`, `textures/`, `textures_png/`, `audio/`, `realism_patch/`, `plugins/<plugin>/` (recipes, wiki, script exports).

**Building the .exe:** double-click `Build exe.bat` once (needs Python from python.org with tcl/tk). It installs PyInstaller and builds `dist\Division Toolkit\Division Toolkit.exe` (keep the `_internal` folder next to it) and `dist\DivisionToolkit-windows.zip` to share. It is a normal windowed program with its own icon, built from the same source files. Some antivirus programs flag new PyInstaller programs by mistake; running from source with the `.bat` avoids that.

For developers: `launcher.py` is a console-only launcher (no window, opens the launcher page in the browser), and each tool can still run alone (`python texture_viewer.py`, `audio_browser.py`, `map_reader.py`, `division_toolkit.py`). Everything needs only Python 3.8+ and runs on Windows and Linux. All tools listen on 127.0.0.1 only.
