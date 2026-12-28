<div align="center">

# Division Toolkit

<a href="https://github.com/benchinneradopt/Division-1-Toolkit/releases/latest"><img alt="Version 1.5.0" src="https://img.shields.io/badge/version-1.5.0-f28c28"></a>
<a href="#how-to-install"><img alt="Platform: Windows | Linux" src="https://img.shields.io/badge/platform-Windows%20%7C%20Linux-555"></a>
<a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-555"></a>
<a href="#features"><img alt="Languages: EN | UA | RU" src="https://img.shields.io/badge/languages-EN%20%7C%20UA%20%7C%20RU-555"></a>

<a href="https://github.com/benchinneradopt/Division-1-Toolkit/releases/latest"><img src="docs/readme/btn-download.png" alt="Download the latest release" width="200"></a>
<a href="https://www.nexusmods.com/tomclancysthedivision/mods/29"><img src="docs/readme/btn-nexus.png" alt="Nexus Mods page" width="200"></a>
<a href="CHANGELOG.md"><img src="docs/readme/btn-changelog.png" alt="Changelog" width="200"></a>
<a href="GUIDE.md"><img src="docs/readme/btn-guide.png" alt="Modding guide" width="200"></a>

<img width="1920" height="1080" alt="Division Toolkit 1.5" src="https://github.com/user-attachments/assets/9ad2d120-6bc3-418f-8216-33afef482fce" />

### Explore every asset in Tom Clancy's The Division (PC)

Browse weapons, outfits, textures, audio, maps and game data in one desktop app. Create texture mods, inspect gameplay values, preview 3D models and research the Snowdrop engine without reverse-engineering tools.

✅ No game files included<br>
✅ Works with your own installation<br>
✅ Windows and Linux<br>
✅ One-click download from Releases

</div>

> **Use at your own risk.** Not made or approved by Ubisoft or Massive Entertainment. Ubisoft's terms don't allow changing game files, so using mods could get your account banned. Mods are cosmetic and for solo PvE only: never use them in the Dark Zone or with other players.

<div align="center">

<img width="280" height="336" alt="Part and piece editing in Outfit Studio" src="https://github.com/user-attachments/assets/f804500f-f171-4c18-b295-d1d6281696f3" />

### Video guides

<table>
<tr>
<td align="center" width="50%">
<a href="https://www.youtube.com/watch?v=VU7tzFm2nxc"><img src="docs/readme/video-mod-development.jpg" alt="Watch the Mod Development video guide (for modders)" width="400"></a>
<br><b><a href="https://www.youtube.com/watch?v=VU7tzFm2nxc">Mod Development</a></b><br>For modders: make texture, sound and emote mods
</td>
<td align="center" width="50%">
<a href="https://www.youtube.com/watch?v=VGIBpbk45O8"><img src="docs/readme/video-mod-install.jpg" alt="Watch the Mod Install video guide (for players)" width="400"></a>
<br><b><a href="https://www.youtube.com/watch?v=VGIBpbk45O8">Mod Install</a></b><br>For players: install mods from Nexus and play
</td>
</tr>
</table>

</div>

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

## How to install

**You need:** Windows 10/11 or Linux, and your own copy of The Division (Steam or Ubisoft Connect).

**Windows**
1. Download `DivisionToolkit-windows.zip` from [Releases](https://github.com/benchinneradopt/Division-1-Toolkit/releases/latest).
2. Unzip it anywhere. Keep the `_internal` folder next to the program.
3. Run `Division Toolkit.exe`. On first launch the setup guide finds your game folder, sets an output folder, and asks before installing anything optional. Settings are kept between versions.

**Linux:** download the Linux tarball from [Releases](https://github.com/benchinneradopt/Division-1-Toolkit/releases/latest), unpack it and run `division-toolkit`. Or build it with `./build_linux.sh`.

**From source:** [Python](https://www.python.org/downloads/) 3.10+ and `pip install PySide6` ([PySide6](https://pypi.org/project/PySide6/)), then `python3 division_app.py` (or `Division Toolkit.bat` on Windows).

### Install a mod from Nexus

Prefer video? Watch the [Mod Install guide](https://www.youtube.com/watch?v=VGIBpbk45O8).

1. Download the mod's `.zip` from Nexus. No need to unzip it.
2. In the toolkit, open **Pack Manager**, click **Install a mod** and pick the file.
3. Make sure the pack is ticked in the load order, then press **▶ Play**. The original files are put back when the game closes.

**Optional extras** (only if you want them): [vgmstream](https://github.com/vgmstream/vgmstream) to play sounds (downloaded from its official GitHub release when you click Install), [Wwise](https://www.audiokinetic.com/) for Replace audio, [Blender](https://www.blender.org/download/) for emote edits. For Wwise and Blender the toolkit only opens the official download page.

**Build it yourself:** `Build exe.bat` (Windows) or `./build_linux.sh` (Linux) builds the program with [PyInstaller](https://pyinstaller.org/) from exactly these files.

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
