# Division Toolkit

https://www.youtube.com/watch?v=7Sy88euPYqE

Nexusmods: https://www.nexusmods.com/tomclancysthedivision/mods/29

A study and modding toolkit for Tom Clancy's The Division (2016, PC). It opens the game's Snowdrop archives so you can browse, search and extract all 1.2 million files, see the real gameplay numbers (weapons, enemies, gear-score scaling, survival rates, damage formulas), build a realism patch as edited copies of the config files, and check it with a damage calculator.

Tools, all in one app window with an animated theme: a **Texture Viewer**, a **Model Viewer** (weapons, wearables, agents and NPCs in 3D, with skeletons, an outfit builder and where to get each piece), an **Audio Browser**, a **Map Reader** that draws the game's own map, plugins with a **Mod Workshop** for making your own, and a **Texture Studio** for cosmetic texture packs.

It contains no game files. It only reads your install, except when you choose *Play modded* in the Texture Studio: then it installs your texture packs for that session and puts the original files back when the game closes (see below).

## Requirements

- The built program (`Division Toolkit.exe` or the Linux program) needs nothing else.
- From source: Python 3.10 or newer ([python.org](https://www.python.org/downloads/); on Windows, tick "Add Python to PATH") and `pip install PySide6` for the app. Without PySide6 the classic launcher (Python 3.8+, Tk) still works.
- Your own copy of The Division on PC (Steam or Ubisoft Connect)
- Windows 10/11 or Linux

## Start

- **Windows, program:** run `Division Toolkit.exe` (built with `Build exe.bat`, see below).
- **Windows, from source:** double-click `Division Toolkit.bat`. It starts the app if PySide6 is installed, otherwise the classic launcher.
- **Linux, program:** unpack `DivisionToolkit-linux-x86_64.tar.gz` and run `division-toolkit/division-toolkit` (double-click it in your file manager, or `./division-toolkit/division-toolkit` in a terminal). Unpacking with `tar -xzf` keeps it executable; if your archive tool dropped that, run `chmod +x division-toolkit/division-toolkit`. Built on glibc 2.39, so it runs on current distros (Arch/Omarchy, Fedora 40+, Ubuntu 24.04+, Mint 22+, Debian 13). On older ones, build it yourself with `./build_linux.sh`.
- **Linux, from source:** `python3 division_app.py` (after `pip install PySide6`), or `python3 launcher_gui.py` for the classic launcher, or `python3 launcher.py` for a console-only version.

**The app** is one window of its own, with no browser: an animated theme (falling snow over a dark city, a hex grid and holographic rings), a sidebar with every tool, and a Home screen with tool tiles, your game folder, cosmetic-mod status and plugins. Every tool opens **inside the window**; ↗ on a tool's bar opens it in your normal browser if you want. *Settings* has the folders and the animation switches (off, or a lighter 15 fps version for laptops). Closing the window stops everything.

**Languages:** the app is in English, Ukrainian and Russian (Settings → Language). Tool pages are English for now.

**First launch:** a setup guide checks what the toolkit needs (and offers to install vgmstream for audio, only if you say yes), finds your game folder, sets the output folder, and then opens the tools. **▶ Play** in the sidebar starts the game through Steam. **Settings → Reset the toolkit** wipes everything the toolkit saved and starts the setup guide again; the game's files are never touched.

**Build the Linux program yourself:** `./build_linux.sh` makes `dist/division-toolkit/division-toolkit` and `dist/DivisionToolkit-linux-x86_64.tar.gz`.

**Build the .exe yourself:** double-click `Build exe.bat` once (needs Python 3.10+). It installs PyInstaller and PySide6 (Qt), builds `dist\Division Toolkit\Division Toolkit.exe`, removes the Qt parts the app doesn't use, and makes a ready-to-share `dist\DivisionToolkit-windows.zip`. Keep the `_internal` folder next to the .exe. The program is large (about 400 MB unpacked) because it carries its own page engine.

## Is it safe? What the files are

The source download has **no compiled code**: every file is plain text you can read in Notepad (Python `.py`, page `.html`/`.js`/`.css`, Markdown `.md`) plus the icon. The Windows `.exe` is built from exactly these files with PyInstaller and the official PySide6 (Qt) packages by `Build exe.bat`, so anyone can rebuild it and compare.

- `launcher_gui.py` is the launcher window. It starts small web servers that only listen on your own computer (`127.0.0.1`, ports 8787-8790). Nothing is reachable from other computers.
- On Linux, tool windows use Chromium, Chrome, Brave or Edge if installed, otherwise your default browser.
- Tool windows are your own Edge/Chrome/Brave started in app mode with a separate profile in the settings folder, so they don't share your browser's history, logins or extensions.
- `Division Toolkit.bat` just starts `launcher_gui.py` with Python.
- The game folder is only ever read. Exports go to the output folder you choose.
- The only internet access: the Audio Browser downloads vgmstream from its official GitHub release, and only when you click **Download vgmstream**.

## The tools

| Tool | What it does |
| --- | --- |
| Toolkit | Setup, browse and extract, gameplay data, realism patch, damage calculator, guide |
| Texture Viewer | All 56,980 textures (now all at full resolution) in categories (buildings, characters, weapons, vehicles, props, UI, effects, materials, DLC areas, map LODs); viewer and grid, channels, mips, export .dds or .png |
| Model Viewer | All 1,438 weapon and wearable models in 3D with their textures: every weapon type and attachment, vests, backpacks, gloves, kneepads, holsters, masks, clothing and boots. Parts, detail levels, attach points with positions, outfits, screenshots. **Characters:** build a male or female agent (face, hair, beard, and every clothing and gear slot with the game's item names and colours), every NPC faction, early player concepts, and a skeleton layer (skeleton only, bone names). **Where to get it** for each outfit piece, from the game files: collectibles, assignments, rewards, caches, store bundles, crafting and vendors |
| Wardrobe | Tick the outfit pieces you own; filter what's missing; where to get each one; try it on an agent |
| Texture Studio | Cosmetic texture packs for gear and weapons, before/after slider, live preview on the 3D model, *Play modded* (experimental), session reports and crash checks |
| Mod Workshop | Everything for modders: plugins, recipes, formats, where-used, ideas |
| Audio Browser | Sounds, music, banks and voice lines (9 languages) with their Wwise names; play, export .wav or .wem |
| Map Reader | The game's own map of Manhattan, Survival and Brooklyn. Click an area to see it highlighted on the big map with its objects; tile contents and linked files |

The tools share the game folder setting, switch with the buttons at the top right, and send file lists to each other's **Inbox**. Playing audio needs vgmstream (free); the Audio Browser offers to download it from GitHub the first time you press Play.

## Plugins and projects

| Plugin | What it does |
| --- | --- |
| Recipes | Shareable balance rules; preview every change, then write edited copies of the configs |
| Format Lab | Hex viewer with live templates for any file format |
| Config Explorer | Every config with inheritance resolved; where any field is set; class wiki |
| Where Used | Click any file and see what uses it and what it uses |
| Script Console | Python over the game data, results as tables and CSV (off by default: it runs code) |
| Example plugin | A template to copy when making your own |

Switch plugins on and off in the launcher or the Plugins tab. Plugins you add start switched off; only switch on plugins whose source you trust.

**Mod Workshop** (🛠 Workshop in every tool) is the page for modders: edit any plugin's code, make your own copy of a built-in plugin, start new plugins from templates, test their routes, read their console, browse the API and a map of the game data, keep an ideas board, and import or export plugins as .zip files. Plugins are not limited: they can use all of Python and every toolkit module and add buttons to any tool. See [PLUGINS.md](PLUGINS.md).

A **project** (`.dtproject`) keeps your pinned files, map tiles, saved searches, notes, recipes and templates. Use ☆ in any tool to add things and the Project tab to export and share. Projects contain only names and notes, never game files.

## Cosmetic texture mods (experimental)

*Play modded* is **experimental** in 1.4.0: it has not been confirmed in game yet. Treat the first sessions as tests, keep them short, and read the session report afterwards.

The **Texture Studio** makes texture packs for **character, gear and weapon** textures (camo, colours, your own designs) and plays the game with them.

- **Cosmetic only.** No world, foliage, smoke, lighting, vehicle, UI or HUD textures. Every replacement must keep the game texture's size and format, can't turn anything see-through or much brighter, and can't be a glow texture. That keeps mods from giving anyone an advantage, even by accident.
- **Only while you play modded.** *Play modded* installs your packs, starts the game through Steam, and puts the original files back when you close the game. Started any other way, the game is unmodded.
- **Safe to undo.** The toolkit backs up `sdf.sdftoc`, writes new data only into unused package slots, checks everything before switching, and restores byte for byte. If a session is interrupted, the launcher offers to restore at its next start. Steam's *Verify integrity of game files* also repairs everything.
- **Crash checks.** After every modded session the toolkit looks for crash reports, saves a session report, and marks the textures used if the game crashed, so the same crash isn't repeated. *Split test* finds the texture at fault.
- **Nothing is bypassed.** The game's program, memory, anti-cheat and online checks are never touched. If the game refuses modified files, that's the end of it.
- **Agreement and checklist.** Before playing modded: you agree not to use it to cheat or spoil the game for others, and confirm solo PvE, no Dark Zone or PvP, no groups.

**Can I get banned?** Possibly. Ubisoft's rules for The Division don't allow modding, cosmetic mods included. It's your decision and your risk. Never use mods in the Dark Zone or with other players.

## Tabs

| Tab | What it does |
| --- | --- |
| Setup | Pick the game and output folders; check the archive after game updates |
| Browse & Extract | Folder tree and search across every file; text preview; extract files, folders or all gameplay configs |
| Gameplay Data | Weapons, enemies, gear-score scaling, level-gap damage, survival rates, health/damage/armor formulas |
| Realism Patch | Twelve adjustable changes; writes edited copies, `REPORT.md` and `changes.csv` |
| Damage Calculator | Hits to kill and time to kill for every gun, yours and the enemy's |
| Project | Your pinned files, tiles, searches and notes; open, import and export projects |
| Plugins | Switch plugins on and off, open their pages, read the plugin guide |
| Guide | The full modding guide (also in `GUIDE.md`) |
| Repack | Locked: see below |

## Why Repack is locked

The Division is always online and has a PvP Dark Zone. Loading edited files into it risks a ban and is cheating from everyone else's point of view. Repack opens if Ubisoft shuts down the servers, releases an offline mode, or allows modding. The archive format is already documented in `GUIDE.md`.

Don't use this toolkit to get around the game's online checks or anti-cheat.

## Contributing

Open questions are listed in `GUIDE.md`: survival switches, the Survival map mesh, the BVM value tree and more. Pull requests are welcome. Never commit or upload extracted game files.

## Legal

MIT license. Tom Clancy's The Division is a trademark of Ubisoft Entertainment. Not affiliated with or endorsed by Ubisoft or Massive Entertainment.
