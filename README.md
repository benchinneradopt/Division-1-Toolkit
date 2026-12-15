# Division Toolkit

A study and modding toolkit for Tom Clancy's The Division (2016, PC). It opens the game's Snowdrop archives so you can browse, search and extract all 1.2 million files, see the real gameplay numbers (weapons, enemies, gear-score scaling, survival rates, damage formulas), build a realism patch as edited copies of the config files, and check it with a damage calculator.

Version 1.3: one launcher for everything, plus a **Texture Viewer** (sorted into categories), an **Audio Browser** (one-click playback setup) and a **Map Reader** that draws the game's own map and highlights the area you pick.

It contains no game files. It only reads your own install and never changes it.

## Requirements

- Python 3.8 or newer ([python.org](https://www.python.org/downloads/); on Windows, tick "Add Python to PATH")
- Your own copy of The Division on PC (Steam or Ubisoft Connect)
- Windows or Linux. No extra packages needed.

## Start

Windows: double-click **`Division Toolkit.bat`**. Linux: `python3 launcher.py --game "/path/to/Tom Clancy's The Division"`.

One console window starts all four tools and opens the launcher page (`http://127.0.0.1:8787/launcher`). It only listens on your own computer. Close the window to stop everything. To get a single `Division Toolkit.exe` instead, run `build_exes.bat` once.


## Is it safe? What the files are

There is **no compiled code** in this download: every file is plain text you can read in Notepad (Python `.py`, web page `.html`/`.js`/`.css`, Markdown `.md`). There is nothing to build.

- `Division Toolkit.bat` is four lines: it changes to the toolkit folder and runs `launcher.py` with Python (`py -3` or `python`).
- `launcher.py` starts small web servers that only listen on your own computer (`127.0.0.1`, ports 8787-8790) and opens the launcher page in your browser. Nothing is reachable from other computers.
- The game folder is only ever read. Exports go to the `output` folder.
- The only internet access: the Audio Browser downloads vgmstream from its official GitHub release, and only when you click **Download vgmstream**.
- `build_exes.bat` is optional: it uses PyInstaller to make a single `Division Toolkit.exe` from the same source.

## The four tools

| Tool | What it does |
| --- | --- |
| Toolkit | Setup, browse and extract, gameplay data, realism patch, damage calculator, guide |
| Texture Viewer | All 56,980 textures in categories (buildings, characters, weapons, vehicles, props, UI, effects, materials, DLC areas, map LODs); viewer and grid, channels, mips, export .dds or .png |
| Audio Browser | Sounds, music, banks and voice lines (9 languages) with their Wwise names; play, export .wav or .wem |
| Map Reader | The game's own map of Manhattan, Survival and Brooklyn. Click an area to see it highlighted on the big map with its objects; tile contents and linked files |

The tools share the game folder setting, switch with the buttons at the top right, and send file lists to each other's **Inbox**. Playing audio needs vgmstream (free); the Audio Browser offers to download it from GitHub the first time you press Play.

## Tabs

| Tab | What it does |
| --- | --- |
| Setup | Pick the game and output folders; check the archive after game updates |
| Browse & Extract | Folder tree and search across every file; text preview; extract files, folders or all gameplay configs |
| Gameplay Data | Weapons, enemies, gear-score scaling, level-gap damage, survival rates, health/damage/armor formulas |
| Realism Patch | Twelve adjustable changes; writes edited copies, `REPORT.md` and `changes.csv` |
| Damage Calculator | Hits to kill and time to kill for every gun, yours and the enemy's |
| Guide | The full modding guide (also in `GUIDE.md`) |
| Repack | Locked: see below |

## Why Repack is locked

The Division is always online and has a PvP Dark Zone. Loading edited files into it risks a ban and is cheating from everyone else's point of view. Repack opens if Ubisoft shuts down the servers, releases an offline mode, or allows modding. The archive format is already documented in `GUIDE.md`.

Don't use this toolkit to get around the game's online checks or anti-cheat.

## Contributing

Open questions are listed at the end of `GUIDE.md`: survival switches, the unshipped 3000+ packages, the BVM value tree and more. Pull requests are welcome. Never commit or upload extracted game files.

## Legal

MIT license. Tom Clancy's The Division is a trademark of Ubisoft Entertainment. Not affiliated with or endorsed by Ubisoft or Massive Entertainment.
