# Division Toolkit

<img width="1920" height="1080" alt="00-Division-Toolkit-1 5" src="https://github.com/user-attachments/assets/9ad2d120-6bc3-418f-8216-33afef482fce" />

> **Use at your own risk.** Not made or approved by Ubisoft or Massive Entertainment. Ubisoft's terms don't allow changing game files, so using mods could get your account banned. Mods are cosmetic and for solo PvE only: never use them in the Dark Zone or with other players.

**All-in-one desktop modding toolkit for Tom Clancy's The Division (2016, PC).**
Customize your agent's look, manage cosmetic mod packs, and explore the game's files, models, animations, audio and loot data.

![Version](https://img.shields.io/badge/version-1.5.0-f28c28) ![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20Linux-555) ![License](https://img.shields.io/badge/license-MIT-555) ![Languages](https://img.shields.io/badge/languages-EN%20%7C%20UA%20%7C%20RU-555)

**[Download the latest release](https://github.com/benchinneradopt/Division-1-Toolkit/releases/latest)** · **[Nexus Mods](https://www.nexusmods.com/tomclancysthedivision/mods/29)** · **[Changelog](CHANGELOG.md)** · **[Modding guide](GUIDE.md)**

Division Toolkit 1.5.0 

<img width="280" height="336" alt="Division-Toolkit-part-and-piece-editing" src="https://github.com/user-attachments/assets/f804500f-f171-4c18-b295-d1d6281696f3" />

**[Mod Development](https://www.youtube.com/watch?v=VU7tzFm2nxc)** · **[Mod Install](https://www.youtube.com/watch?v=VGIBpbk45O8)** <-- **Video Guides**

The toolkit contains **no game files**. It reads your own install and changes nothing, except while you play with mods: then it installs your packs for that session and puts the original files back when the game closes.

## Features

The app has two sections: **Play with mods** for players and **Make mods** for modders.

### Play with mods

| Tool | What it does |
| --- | --- |
| Pack Manager | Install mods from Nexus (`.dtpack` or the downloaded `.zip`), load order, conflict warnings, presets, export for Nexus with a ready-made description |
| Outfit Studio | Recolors and camo patterns on outfits, gear and weapons, live on your agent. Patches and decals, whole-outfit edits, and per-part and per-piece editing (recolor, hide, or move pouches, headsets and antennas up to 20 cm) |
| Gear Visibility | Hide the stowed weapon and items on player backpacks |
| Wardrobe | Track the outfit pieces you own, scan inventory screenshots, see where to get the rest |
| Loot Explorer | Where every item drops (missions, named enemies, vendors, caches), with pool sizes |
| Gear & Intel | Gear sets, talents, phone recordings, ECHOs, intel and loading tips |
| Model Viewer | All 1,438 weapon and wearable models, agents and NPCs in 3D. Outfit builder, Showcase renders (PNG, GIF, video), rigged `.glb` export |
| Animation Viewer | All 13,689 animations on your agent, sorted by what they do. Weapon in hand, side-by-side compare, emote swaps, emote editing in Blender |
| E3 & Cut Content | E3 leftovers, cut features, and the 44 outfit pieces you can't get, each with a verdict |

### Make mods

| Tool | What it does |
| --- | --- |
| Texture Studio | Cosmetic texture packs with before/after preview, live 3D preview, session reports and crash checks |
| Texture Viewer | Every texture at full resolution by category; channels, mips, export `.dds` or `.png` |
| Toolkit | Browse, search and extract all 1.2 million files; gameplay data; realism patch; damage calculator |
| Mod Workshop | Plugins, recipes, formats, where-used, API reference and templates |
| Debug Tracker | Live feed with plain-English notes, crash history, crash comparison, one-click bug reports |
| Audio Browser | Sounds, music and voice lines in 9 languages; export `.wav`/`.wem`; **Replace audio** with your own sounds |
| Map Reader | The game's own map of Manhattan, Survival and Brooklyn, with tile contents |

**Play buttons:** **▶ Play** starts the game with your switched-on mods (through Play modded and its checklist). **▷ Play vanilla** starts it with the original files only.

## Getting started

**Requirements:** Windows 10/11 or Linux, and your own copy of The Division (Steam or Ubisoft Connect).

| | |
| --- | --- |
| **Windows** | Download `DivisionToolkit-windows.zip` from [Releases](https://github.com/benchinneradopt/Division-1-Toolkit/releases/latest), unzip, run `Division Toolkit.exe`. Keep `_internal` next to it. |
| **Linux** | Download the Linux tarball, unpack, run `division-toolkit`. Or build it with `./build_linux.sh`. |
| **From source** | Python 3.10+ and `pip install PySide6`, then `python3 division_app.py` (or `Division Toolkit.bat` on Windows). |

A setup guide runs on first launch: it finds your game folder, sets an output folder, and asks before installing anything optional. Settings are kept between versions.

**Optional extras** (only if you want them): **vgmstream** to play sounds (downloaded from its official GitHub release when you click Install), **Wwise** for Replace audio, **Blender** for emote edits. For Wwise and Blender the toolkit only opens the official download page.

**Build it yourself:** `Build exe.bat` (Windows) or `./build_linux.sh` (Linux) builds the program with PyInstaller from exactly these files.

## Safety

- **The game folder is only read**, except during Play modded. The toolkit backs up `sdf.sdftoc`, writes only into unused package slots, checks everything before switching, and restores byte for byte when the game closes. An interrupted session is restored at the next start. Steam's *Verify integrity of game files* also repairs everything.
- **Nothing is bypassed.** The game's program, memory, anti-cheat and online checks are never touched, and the game is never read while it runs. Crash checks only look at reports after it closes.
- **Cosmetic only.** Character, gear and weapon textures, backpack items, small part and piece edits on your own gear, emotes and sounds. No world, foliage, lighting, effects, vehicles, UI or HUD; no new transparency, much brighter or glowing textures. Weapons, faces, NPCs and the world can't be reshaped.
- **No game files are shared.** Gear, part and emote edits export as recipes, rebuilt from each player's own files. Unchanged game textures and models are never exported, store items (Premium Credits) can't be copied, and local swaps never leave your PC.
- **Local only.** The tools are small servers on `127.0.0.1` (ports 8787-8790), not reachable from other computers. Nothing is sent anywhere.
- **Readable source.** No compiled code in the repo: Python, HTML/JS/CSS and Markdown. Virus scanners sometimes flag PyInstaller builds; you can read and rebuild it yourself.
- **Plugins start switched off.** Only switch on plugins whose source you trust.

**Why Repack is locked:** The Division is always online and has a PvP Dark Zone, so loading edited game data into it would be cheating from everyone else's point of view. Repack opens only if Ubisoft shuts down the servers, releases an offline mode, or allows modding. The archive format is documented in [GUIDE.md](GUIDE.md).

## Plugins

Built-in plugins: **Recipes** (shareable balance rules), **Format Lab** (hex viewer with live templates), **Config Explorer** (configs with inheritance resolved), **Where Used**, **Script Console** (off by default: it runs code) and an **Example plugin** to copy. Plugins can add their own tool page under **Add-ons**. See [PLUGINS.md](PLUGINS.md).

## Roadmap: 1.6.0

- **Custom models:** import your own (or licensed) 3D models to replace outfit pieces: ACH helmets with NVGs, plate carriers, 5.11-style belts, holsters.
- **Tactical kits:** ready-made looks such as a Ranger kit.
- **Feedback round:** in-game fixes for 1.5.0 features.

## Contributing

Bug reports: use the Debug Tracker's **Bug report** and open an issue, or post it in the Nexus Bugs tab. Open research questions are listed in [GUIDE.md](GUIDE.md). Pull requests are welcome. **Never commit or upload extracted game files.**

## Legal

MIT license. Tom Clancy's The Division is a trademark of Ubisoft Entertainment. This project is not affiliated with or endorsed by Ubisoft or Massive Entertainment.
