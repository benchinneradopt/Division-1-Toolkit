# Changelog

## 1.4.0

### Launcher and programs
- **The Division Toolkit app** (`Division Toolkit.exe` / `division_app.py`): one window of its own, with no browser, built with Qt (PySide6).
  - Animated theme: falling snow in three depths over a dark city skyline with lit windows and drifting fog, a hex grid with cells that light up, holographic rings with a radar sweep, scan lines, and a HUD readout in the title bar. All drawn by the app (no game images or logos). It can be switched off or set to a lighter 15 fps in Settings, and it pauses behind open tools.
  - Its own title bar and frame (move, resize, maximise), a sidebar with every tool, and a Home screen with tool tiles and status, the game folder, cosmetic-mod status and plugin switches.
  - Every tool opens inside the window: links and buttons between tools open the right tool there, plugin pages get their own sidebar entry, downloads ask where to save (the output folder by default), and outside links open in your normal browser. ↗ opens a tool in the browser.
  - Settings (folders, animation, clearing page data) and Log pages.
  - **Languages: English, Ukrainian (Українська) and Russian (Русский)** for the app itself: sidebar, Home, Settings, setup guide, Play, Reset and every dialog. Pick it on the first step of the setup guide or in *Settings → Language*; the app restarts to switch. Tool pages stay English for now.
  - **Setup guide** the first time the app opens: (1) what the toolkit needs and what is already there, with an Install button for vgmstream that asks first (nothing downloads by itself); (2) the game folder, found automatically when possible and checked, and the output folder; (3) all set, then *Start using the toolkit*. *Settings → Run setup again* brings it back.
  - **Play button** in the sidebar and on Home: starts The Division through Steam. It shows when the game is starting or running, won't start a second copy, and if texture mods from an earlier session are still installed it offers to put the original files back first. Ubisoft Connect copies are pointed to Ubisoft Connect.
  - **Reset** (*Settings → Reset the toolkit…*): wipes everything the toolkit saved on this computer (settings, caches, page data, downloaded tools, reports) and the exported copies of game files in the output folder, then restarts into the setup guide. Your projects and saved looks, texture packs, and added plugins stay unless you tick them. It never touches the game folder, empties an output folder only if the toolkit made it, and is refused while cosmetic mods are installed.
  - `Build exe.bat` / `build_linux.sh` build the app and trim unused Qt parts (`prune_qt.py`).
- Classic launcher window (`launcher_gui.py`, Tkinter) still included: widescreen layout with every tool and its Open button, folders, project and plugins; tools in their own Edge/Chrome/Brave app windows.
- Toolkit error reports: any unhandled error in the toolkit is saved to `crashes/` in the settings folder with its traceback, and the launcher mentions it at the next start.
- `Build exe.bat` builds a windowed `Division Toolkit.exe` with an icon and a zip to share.
- Linux program (`division-toolkit`, x86_64) and `build_linux.sh` to build it; output folder opens in your file manager; Flatpak Steam installs are found automatically.

### Model Viewer
- **New tool: Model Viewer** (launcher → *Model Viewer*, or *◆ Models* at the top of every tool). The game's 3D models, decoded from the `.mmb` files: all 1,438 weapons and wearables open.
  - Weapons: pistols, SMGs, assault rifles, LMGs, marksman and sniper rifles, shotguns, melee, grenades, attachments (optics, muzzles, grips, magazines), NPC weapons.
  - Wearables (male and female): vests, backpacks, gloves, kneepads, holsters, masks, hats, jackets, shirts, pants, boots and shoes, scarves.
  - Textured 3D view you can orbit, move and zoom; side, front, back, top and ¾ views; wireframe; floor grid in 10 cm squares; turntable; screenshot to PNG.
  - Parts list (show or hide each part), detail levels, texture choice (tiers and skins), size in cm.
  - Attach points with positions in cm (muzzle, magazine, bolt, sights, grip on weapons; stowed weapon, holsters and hand joints on gear). Click one to centre on it.
  - Outfits: **+** adds wearables to the same scene; they share one body space, so a vest, backpack, gloves and boots line up.
  - *Edit texture in Texture Studio* opens the model's texture for a cosmetic pack.
  - **Characters tab:**
    - **Build an agent**, male or female, on the game's own player skeleton and base body. The agent starts in the look the game uses on its character screen (training hoodie, chinos, suede sneakers, gloves, vest). Pick a face (8 per sex), hair (5 styles, which switch to their "under a hat" cut when you wear a hat), beard, glasses or piercings, then any outfit piece for each slot: hat, mask, scarf, jacket, shirt, gloves, pants, shoes, vest, backpack, kneepads and holster. All 1,264 clothing and gear items are listed by their in-game names.
    - Items show their real colours: the palette from the item and the colour mask from the model, as the game's colour-overlay shader does (approximate).
    - Masks, glasses and piercings go on the head's own attach joints (`Gas_Mask_Offset`, `Glasses_Offset` and so on). A shirt under a jacket shows only the part the game shows.
    - *Random* outfit, and *Save look* into the open project (looks hold only item names).
    - Every NPC faction: Last Man Battalion, Cleaners, Rikers, Rioters, Hunters, JTF, Bratva, SOG, main characters, vendors, Underground, drones and civilians, each with a texture per body part.
    - Early player concept models (assault and shade-tech hacker) and every skeleton file.
  - **Skeleton layer:** *Skeleton* draws the bones and joints; *Model* off shows the skeleton only; *Bone names* labels the main joints; *Body* hides the agent's base body. 2,160 of the 2,167 character models decode.
  - **Where to get it:** for every outfit piece, the sources named in the game files, in plain words. These can be:
    - a collectible set (for example "Collect every Crashed Drone"), with the game's own hint;
    - an ISAC assignment, with its description;
    - Last Stand, mission and event rewards;
    - outfit caches and Global Events caches;
    - Premium Credits store bundles;
    - Survival crafting blueprints;
    - vendors, and the caches gear sets drop from.

    Items with no source in the files say so. Shown in the Characters tab and next to any wearable you open. The first time, it takes about 20 seconds to read the item files; after that it is cached.
  - Read-only. Nothing is written anywhere.

### Wardrobe
- **New page: Wardrobe** (sidebar → *Wardrobe*, or *Wardrobe checklist* in the Characters tab). All 1,264 outfit pieces by slot: tick what you own, filter by Missing or Owned, by slot or by source, and see where to get each piece. Progress per slot. *Try it on an agent* opens the piece on an agent in the Model Viewer. Saved in `wardrobe.json` in the settings folder.

### Texture Studio and archive
- **Before / after slider:** drag across the texture to compare the game's version with yours.
- **Preview on 3D model:** shows your version on the model in the Model Viewer, and updates live as you edit. *Your version / Game texture* switches between them on the model. Nothing is written to the game for this.
- **Texture Studio** (Texture Viewer → *Replace in Texture Studio*, or *Texture Studio* in the launcher): cosmetic texture packs for character, gear and weapon textures.
  - Drop in a PNG, JPG or DDS, or use *Quick recolor* (hue, saturation, brightness, tint). It is encoded in the game's format (BC1, BC3, BC4, BC7, uncompressed) with every mip level, right in the window.
  - Every texture is checked: same size, format and mips; no new transparency; not much brighter; no glow textures; nothing outside characters, gear and weapons.
  - Packs: create, order, export and import `.dtpack` files (imports are checked again).
  - **Play modded waits for Ubisoft Connect:** started through Steam, the game's first process hands over to Ubisoft Connect and the game starts again a few seconds later. The session now waits up to 90 s for that before it puts the original files back (before, it restored them too early and the game loaded unmodded).
  - **Play modded (experimental):** marked *Experimental* in the Texture Studio until it has been confirmed in game; treat the first sessions as tests. Agreement + checklist (solo PvE, no Dark Zone/PvP, no groups), installs the packs, starts the game through Steam (or waits for you to start it), and restores the original files when the game closes.
  - **Session reports and crash checks:** every modded session records each step with its time and how long the game ran. After the game closes, the toolkit looks for crash evidence (Windows event log, Windows Error Reporting, crash dumps, new log files from the game; the Proton prefix on Linux) and labels the session *OK*, *Closed early*, *Crash found*, *Game froze*, *Game did not start* or *Toolkit error*, with a short explanation. The game is only watched from outside, after it has closed.
  - **No repeat crashes:** textures from a session that crashed or closed early are marked suspect. *Play modded* won't reuse the exact set that went wrong, or suspect textures, unless you choose *Play anyway*. *Split test* tries half the suspects; repeat it and the toolkit names the likely cause.
  - *Session history* in the Texture Studio, with *Copy report* for GitHub issues (no texture data; home folder shortened to `~`).
  - Safety: `sdf.sdftoc` backed up with its SHA-1; new data only in unused package slots (the game's own packages are never changed); the new index is checked before it is used; restore is byte for byte; the launcher offers to restore after an interrupted session; nothing runs while the game is running; the game's program, memory and anti-cheat are never touched.
- **Found: the `sdf-d` packages.** 113,490 entries the toolkit called "not shipped" (baked maps, cutscenes and the large mips of 5,682 textures) are in the `sdf-d-3000…3041` files. All 1,233,154 non-point-cloud entries are now readable and all 40,608 textures are full resolution.
- GUIDE: the rest of the `sdf.sdftoc` layout (package size table, package records, `BERG` package headers, `dummy` slots) and a section on cosmetic mods.

- **Gear Visibility (research, locked):** backpack models carry their own skeleton, including the point the stowed weapon hangs from (`Backpack_Weapon_Attach`). The new page (Texture Studio → *Gear Visibility*) shows that skeleton, lets you pick parts to hide (stowed weapon, pouch, knife, bottle, gas mask, skill items, the whole backpack bone), builds an edited copy for study and runs the installer's check without touching the game. Using it in game is locked in this version.

### Map Reader
- **No more freezing.** The map is now drawn in the background: it used to trace about 160,000 rooftop shapes on the page itself, which froze the Map Reader for 15 seconds or much longer. It now appears in under a second and the page stays usable.
- The Manhattan map is prepared when the app starts, so the Map Reader opens straight away.
- **Linked files** runs in the background with progress, time left and a Stop button, and you can keep using the map meanwhile. The global tile (52,600 files) takes about a minute and a half the first time. Results are saved, so it opens at once after that.
- The dots for a tile are worked out from a smaller sample (2–3 s instead of 5–9 s) and saved, so they are instant next time. Saved results are kept per game version and rebuilt after a game update.
- Smaller fixes: the world list is no longer re-read on every status check, and loading the game index no longer holds up other map requests.

### Plugins and projects
- **Plugins.** Folders with a `plugin.json` and `plugin.py` that add pages, Browse previews, buttons and API routes (see `PLUGINS.md`). Built-in plugins can be switched off; plugins you add start switched off and ask before they run. Manage them in the launcher or the Toolkit's new Plugins tab.
- **Projects** (`.dtproject`). Pin files, textures, sounds and map tiles with ☆ in any tool, save searches, write notes, keep recipes and templates. Projects hold only names and notes, never game files, so they can be shared. New Project tab; the launcher shows the open project.
- **Recipes** (plugin). Shareable JSON balance rules ("player guns x3 damage", "enemy health x0.35"), stacked and previewed change by change before edited copies are written to the output folder with `REPORT.md` and `changes.csv`. Three examples included.
- **Format Lab** (plugin). Hex viewer with templates you write in JSON; the template is decoded live over the bytes. Templates for DDS headers, map meshes, model headers, BVM and Wwise files included.
- **Config Explorer** (plugin). Every config block with inheritance resolved, who inherits from what, where any field is set and its most common values, text search, and a generated wiki of the game's classes.
- **Where Used** (plugin). Index of which files point to which, so you can click a texture, model, material or config and see everything that uses it. Quick index by default; world files and map tiles optional.
- **Script Console** (plugin, off by default). Short Python scripts over the game data with tables you can export to CSV. Examples included.
- **Example plugin** to copy when making your own.
- Launcher: Project & plugins card; the log moved to its own window (Log button).
- Fixed: plugin buttons in Browse ("Open in Format Lab", "Where is this used?") could show twice when two tools loaded plugins at the same moment.

### Mod Workshop
- **Mod Workshop**: a page for making plugins (🛠 Workshop in every tool, or *Mod Workshop* in the launcher).
  - Edit any plugin's files with line numbers, auto-indent and Ctrl+S, then Save & reload. Python and JSON mistakes are shown with their line.
  - Console with each plugin's `api.log` output and full error tracebacks.
  - Try a route: call a plugin's API from the Workshop and see the result or the error.
  - New plugin from 6 starters: page + route, data report with CSV, Browse preview, Browse button, button in another tool, blank.
  - **Make my copy** of any built-in plugin. Your copy replaces the built-in when you use it and toolkit updates never overwrite it.
  - Export any plugin as a .zip and import plugins (they start switched off).
  - Ideas board with 10 starter ideas and the data each one needs; turn an idea into a plugin in one click.
  - Game data map: what lives in each folder of the game's 1.2 million files and which tool reads it, plus file and setting search.
  - API reference generated from the code, including every `dtcore` module.
- Plugins can now add scripts to any tool page (`"inject"` in plugin.json), have several Python files (`from . import helpers`), keep their own data (`api.data_dir`, `api.load_data`, `api.save_data`) and clean up on reload (`api.on_unload`).
- The example plugin adds a "Copy texture path" button to the Texture Viewer.

## 1.3.0
- One launcher: `Division Toolkit.bat` starts all four tools in one window and opens a launcher page.
- Texture Viewer: textures sorted into categories (buildings, characters & gear, weapons, vehicles, props, UI, effects, materials, DLC areas, map LODs, ...).
- Audio Browser: pressing Play the first time offers a one-click download of vgmstream from its official GitHub release.
- Map Reader: draws the game's own map from your install with the 600 m streaming tiles on top; clicking an area opens a big map with that tile highlighted and its objects shown.

## 1.2.0
- Texture format decoded: textures are rebuilt as normal .dds files.
- New tools: Texture Viewer, Audio Browser, Map Reader; tools can send file lists to each other.

## 1.0.1
- First release: archive browser and extractor, gameplay data, realism patch, damage calculator, guide.
