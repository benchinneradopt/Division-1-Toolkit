# Changelog

## 1.5.0 (in progress)

### Play and Play vanilla (new)
- **▶ PLAY** now starts the game with your switched-on mods: it opens Play modded and its checklist. With no mods on it starts the game as before.
- **▷ PLAY VANILLA**, a smaller button under Play: starts the game with the original files only. Your mods stay in the toolkit and keep their on/off choices for next time. Leftover mods from an earlier session are put back to the originals first.

### Outfit Studio: parts and pieces (new)
- Pieces made of several parts list them under **Parts** (360 of the game's 1,217 clothing and gear models: almost every jacket, backpack and holster, some hats; such as the Ghost Recon helmet's headset or a backpack's SHD antenna).
- **👁 hide a part:** the part disappears in the 3D view at once; **Save hidden parts to look** adds it to a pack, and Play modded installs it like Slim backpack. The part's triangles are collapsed in the game's own model file (same size, nothing else changes); exports keep only the recipe (model and part names).
- **Colour a part:** the colour, pattern and patches apply only where that part sits on the texture. A part with a texture of its own opens that texture.
- **Pieces:** any part splits into its pieces (pouches, straps, plates, buckles), even one-part vests, gloves and kneepads. Each piece can be coloured on its own, and most can be **moved** (up to 20 cm each way, live on the agent) or **hidden**. On this game: movable pieces in 66 of 70 vests and in every backpack, holster, glove and kneepad model.
- A piece moves or hides in every distance version of the model, and in a vest's under-a-jacket version too. Pieces that a distance version joins to the rest are colour-only, so nothing pops back at a distance.
- Colours stack: each **Apply** adds to the last, so every piece or zone can have its own colour (the bag in camo, the straps in coyote). **Start over** goes back to the game's texture.
- **Save part edits to look** stores hidden parts, hidden pieces and moved pieces together; exports keep only the recipe (part names, piece numbers, distances).
- Limits: player clothing and gear only (no weapons, faces, NPCs or world models), at least one part of a piece stays, and pieces move at most 20 cm.

### Outfit Studio: patches and decals, whole outfit (new)
- **Patches and decals:** add your own image, a **US flag** (full colour or subdued), a **name tape** or a **tab** with your text, then click on the flat texture to place it; size, turn, strength, flip, and an option to follow the fabric's folds. Texture-only, checked like any edit (no new transparency, no glow). Use images you made or may use.
- **Whole outfit:** give hat, scarf, jacket, shirt, gloves, pants, shoes, vest, backpack, kneepads and holster the same colour and pattern in one go, previewed together on the agent, then **Save all to look**. Each piece is checked on its own.

### Showcase renders (new)
- Model Viewer and Animation Viewer: **Showcase…** saves a **transparent PNG** (twice the screen size), a **turntable GIF** with a see-through background, or a **turntable video** (MP4 or WebM). For mod pages and videos.

### Compare clips (new)
- Animation Viewer: **Compare…** plays a second clip on a second agent beside the first, on the same clock (for example the AK-47 reload next to the M4 reload). Each agent holds its own clip's weapon.

### Pack Manager: presets and Nexus page (new)
- **Presets:** save the packs that are on, in their order, under a name; **Use** switches to exactly that set in one click.
- **Nexus page…** writes the brief overview and the full BBCode description from what's in the pack (items it changes, sounds and emotes, how to install, a use-at-your-own-risk notice), with suggested tags and Copy buttons. The README and description in **Export for Nexus** use the same text, without an author line when you leave the author blank.

### Wardrobe: scan screenshots (new)
- **Scan screenshots…** reads the item names in screenshots of the game's inventory or appearance screens and suggests the matching Wardrobe items; you confirm before anything is ticked. Names match in any word order ("Hiking jacket - Green" is the Green hiking jacket); partial matches are left unticked.
- Text is read on your PC: Windows 10/11's built-in text recognition, or Tesseract on Linux. Works with the game in English.

### Weapon in hand (new)
- The **Animation Viewer** shows a weapon in the agent's hands. **Match the clip** picks the gun the clip was made for (the AK-47 reload holds an AK-47, the M4 reload an M4), or a common gun of the clip's class. Pick any other gun from the list, or switch **Weapon in hand** off to see the hands alone.
- Aim, reload and cover clips carry the gun on their own weapon bone, as the game does. Walking, running and other clips without that bone carry it in the right hand, at the grip taken from the same gun's aim reload.
- In the Model Viewer, a gun added with **+** next to an agent goes in the agent's hands when an animation plays, instead of staying on the floor at the scene's centre; **−** takes it away.
- View only: the weapon isn't part of Export .glb, emote swaps or edits. The magazine stays in the gun (the game moves it with its own logic, not with the clip). Emotes start with the weapon put away.

### Edit emotes in Blender (new)
- In the **Animation Viewer**, free emotes get an **Edit this emote** panel: **Export .glb**, change the poses in **Blender** (or any program that edits glTF .glb animations), then **Import edited .glb**. The edit plays as a preview with a report, then **Add to pack**; Play with mods puts it in the game and Restore takes it out.
- **Editing happens outside the toolkit.** Blender is free and open source; install it yourself from blender.org or Steam. The setup guide has a new optional **Blender** row (**Install…** opens the download page, **Locate…** finds it), and the Animation Viewer explains what's needed if it isn't found, with **Continue without Blender** for other programs.
- Only bone **rotations** are used. The emote keeps its length, frame count, timing events, movement (root motion and body height) and every bone you didn't change. Bones that don't move in that emote, and camera, aim and weapon bones, stay as they are; the report lists any edits it couldn't use.
- Blender can turn bone axes around when it imports a .glb; the toolkit compares your file's rest pose with the game skeleton's and turns every rotation back, so this doesn't matter. Different frame rates and lengths are fitted to the emote.
- Same rules as emote swaps: emotes only (other animations carry gameplay timing), store emotes can't be edited, and a motion that matches a store emote is refused (checked against all 135 store emote clips).
- Packs keep only a motion recipe: the rotations of the bones you changed. Exports share that and nothing else; the emote is rebuilt from each player's own game files, like swaps.

### Replace audio (new)
- In the **Audio Browser**, every sound has a **Replace audio** button (also in its right-click menu). Pick or drop a sound file of your own (.wav, or .mp3, .ogg, .flac, .m4a with ffmpeg installed). It is converted to the game's format and added to a mod pack; turn the pack on in the Pack Manager and use **Play with mods**. Restore puts the original back, like textures.
- The game's sounds must keep their size, so your sound is fitted to the original's space: quality steps down (High, Medium, Low), then the end is trimmed with a short fade if it is still too long. The result says what was done.
- Works on streamed sounds and on sounds inside banks; several replacements in one bank are merged, and the other sounds in it are untouched.
- Only Wwise Vorbis sounds can be replaced (almost all of them); the few in other formats say so instead of risking a crash.
- Packs with replaced sounds export only your converted file. A `.wem` given as is (most likely from the game) stays on your PC and is never exported. Use sounds you made or have the rights to.
- **Wwise is needed** (free, from Audiokinetic: it is the only tool that makes this format). The setup guide has a new optional **Wwise** row with **Install…** (opens Audiokinetic's download page and picks Wwise up once installed) and **Locate…**. If it isn't installed when you press Replace audio, a pop-up explains what's needed, with the same buttons.

### Animation Viewer (new tool)
- Its own tool under **Play with mods**: your agent in 3D with every animation in the game listed by what it does. **Walk, run and turn**, **Aim and shoot**, **Reloads**, **Draw, holster and switch weapons**, **Cover**, **Rolls and dodges**, **Vault, climb and ladders**, **Pick up, loot and interact**, **Grenades and skills**, **Melee and takedowns**, **Hits, downed and deaths**, **Idles and poses**, **Emotes**, and more, with counts.
- Readable names: weapon, stance (high cover right, ladder…), relaxed or combat, variant. Filter by rig (agent, NPCs, all) and weapon; search with several words (`reload smg cover`).
- Space to play or pause, ← → to step a frame, ↑ ↓ for the previous or next animation. Switch between the male and female agent and the clip carries over.
- The Model Viewer keeps its animation card, with a link to the new tool.
- **Every clip decodes now:** the 167 clips in the older formats (versions 5, 7 and 8, including some walks, runs and idles) read correctly, and so do 142 prop, vehicle and story clips whose sections are laid out differently. 13,686 of 13,689 (two NPC flamethrower idles and one prop still don't).
- **Runs, sprints and rolls stay on the floor:** positions past 1 m are stored with a scale the player ignored, so the hips dropped to a half, a quarter, an eighth of their height as the move went on and the agent sank through the floor in jerks. Checked on every clip: agent hips stay between 0.8 and 0.95 m in runs, and only go higher or lower where the move does (ledge drops, stairs, ladders, rolls).
- **No more head clipping in motion:** with a face on, the base body's own head was hidden by a cut at a fixed height. When the agent leaned or ran, its head dropped under that height and poked grey through the face and the crown of the hair. The cut is now made on the bones' rest pose, so it holds in every pose (and in exported .glb files). Hair and beards are also drawn just in front of the scalp, and the 3D view keeps more depth precision, so the shaved-scalp skin under the hair cap can't show through on real graphics cards.

### Faster, smoother app
- Clicking quickly through the sidebar no longer freezes the window. A tool's page now starts loading only when you stay on it for a moment, pages you left in the background for 20 seconds pause their timers until you come back, and Home's status refreshes less often while a tool is open.
- The animated background holds still behind tool pages and draws far less per frame on Home. Settings are read from disk only when they change.
- Measured on a slow test machine, clicking through all 15 tools: freezes went from about 16 seconds in total (up to 2 s at a time) to under 0.2 s.

### Fixes from the test run
- **Home no longer smears when it scrolls.** After switching to Ukrainian or Russian (longer text, so Home scrolls), the tiles were drawn over themselves in copies. Qt treated the scrolling area as painting its own background, so the animated background behind it was never repainted. The right column (Game, Cosmetic mods, Plugins) now scrolls too, so a short window no longer crushes the plugin list.
- **Hats, helmets, masks and glasses follow the head in animations.** They carry no skin in the game files; they now ride on their head joint (or the nearest body joint) instead of staying where the head was at rest.
- **A single wearable with an animation stays in view.** It bends with the clip but stays where it is, rather than being carried to the agent's height and out of the panel.
- **The base body no longer shows through clothes** (chest, shoulders, thighs, back of the ankles), most visible on the female agent and while animating. Under each worn piece the body is drawn a little inside itself; nothing is cut away, so short sleeves never leave holes.
- **Pieces built on an extra root bone** (some shirts, pants and boots, such as the Ambush set and the waterproof boots) can no longer collapse the hips to the floor: bone lengths come from the base body first, and every piece follows the body for bones a clip leaves out.
- **Outfit Studio colour and camo cover two-tone pieces.** Tint and patterns used to take the piece's own light and dark, so on a navy-and-white baseball jacket the camo came out nearly black on the navy. They now take only the fine detail (seams, folds, weave). New slider: *Keep original shading* brings the original panels back if you want them.
- **World-space hats sit right:** beanies, caps and helmets made at full height were drawn about 5 cm too far forward (over the eyes, back of the head bare). Like the game, they now ride on the face's Hat_Offset joint. Hats, masks and glasses also always cover hair and beards.
- **Shirts worn without a jacket** no longer have a hole in the chest: the part the game keeps visible under an open jacket was being hidden.
- **E3 models:** a button finds their textures in Texture Viewer. Parts still grey have no texture in the game files; that content was left unfinished.
- **E3 & Cut Content:** the holiday sweaters (and other event pieces whose palette isn't in the game data) show their colour zones in stand-in colours, with nothing worn over them, and a button opens their textures in Texture Viewer. Texture Viewer can be opened at given files from other tools.

### Model Viewer fixes
- The starting backpack no longer shows floating orange arcs on the agent's back: it was given an antenna texture; each model now gets the texture named after it.
- Hair: the cut-out only applies to hair, beards, brows and lashes, and the soft tips are blended on top, so the hairline sits right. Exported .glb hair uses alpha MASK.

### Animations (Model Viewer)
- **Animation player:** the game's own animations (`.anim`) on any skinned model or a whole agent, with its clothes and gear moving with the body. Pick by group (emotes, idles, moving, cover, weapons, skills, hits, climbing, cutscenes) and rig; play, pause, scrub, speed, loop, root motion on or off. The skeleton layer follows. All 13,689 clips decode (versions 5 to 13).
- **Emote swaps:** make one of your emote clips move like a **free** emote (Wave, Salute, Applaud, Surrender, Jumping jacks, Cutthroat, Request help). The new clip keeps the original's length, frame count, bones, root motion, body position, constant bones, IK and event data and its exact file size; only the rotations change, stretched to fit. Camera, aim, weapon, prop and IK bones are never touched. Preview it on your agent, then *Add to pack*: Play modded installs it like a texture and puts the original back.
- Store emotes (68 of the 77 emote items are sold for Premium Credits) can be viewed but never used as the motion. Clips no emote item uses can't be either, as they may be store emotes under another name. Only emote clips can be targets: other animations carry gameplay timing.
- Packs keep only the recipe (target and source clip) when exported; importing rebuilds the clip from the importer's own files.

### Add-ons
- Plugins with a page can now have their own tool card (`"tool"` in `plugin.json`): a row in a new **ADD-ONS** section of the sidebar and a tile on Home while switched on. The built-in Format Lab, Config Explorer, Recipes, Where Used and Script Console have one.
- The sidebar and Home scroll when there are more tools than fit.

### Play modded
- After the game closes, Texture Studio and Pack Manager count down the 90-second wait (Steam hands the game over to Ubisoft Connect, so it may start again). **Restore now** skips the rest of the wait when you have really quit.

### Ukrainian and Russian tool pages
- Every tool page follows the app's language: the player pages and the modder pages (Texture Studio, Texture Viewer, Toolkit, Mod Workshop, Debug Tracker, Audio Browser, Map Reader), about 550 lines. Tabs, buttons, headings and messages are translated; a few longer notes and technical names (formats, codecs, file paths) stay in English.

### Two sections: Play with mods and Make mods
- The tools are split in the sidebar and on Home: **Play with mods** (Pack Manager, Outfit Studio, Gear Visibility, Wardrobe, Loot Explorer, Gear & Intel, Model Viewer, E3 & Cut Content) and **Make mods** (Texture Studio, Texture Viewer, Toolkit, Mod Workshop, Debug Tracker, Audio Browser, Map Reader). Click a section title to fold it; the app remembers.
- **Pack Manager is the players' start page:** *Install a mod* takes a `.dtpack` or the `.zip` downloaded from Nexus as it is (no unzipping). A status box shows whether the game files are original, with *Play modded* and *Restore original files*.

### Loot Explorer (new tool)
- **Items:** every weapon, gear piece, clothing item, skin, mod, blueprint and cache with a name. Pick one to see every place the game's loot tables can give it: missions (by difficulty), named enemies, vendors, caches you open, Dark Zone events, assignments, other enemies.
- **Pool size** on every row: *1 of 4* is a good place to farm one item, *1 of 168* is the general pool. **Best places to look** lists the small pools first.
- Rarities each roll can give, drop chance of the roll, rolls that only happen during bonus events, backup lists.
- Exotics only count rolls aimed at exotics (the game's own exotic lists and exclusions), not every "any gun" roll.
- **Sources:** pick a mission, named enemy, vendor or cache to see every roll and the items in it. Item names link back.
- Clothing also shows where the Wardrobe says it comes from (commendations, collections, store bundles).
- Read-only. The first open reads the loot files (about 10 seconds), then it's cached.

### Gear & Intel (new tool)
- **Gear sets:** all 19 sets with their pieces and classified versions, bonuses at 2 to 6 pieces, set talents with their numbers filled in. Piece names open the Loot Explorer.
- **Talents:** character talents, weapon and exotic talents, gear talents, set talents, perks, signature skills and season modifiers, with the stat each needs.
- **Intel:** phone recordings (with episodes and full transcripts), ECHOs, missing agent files, incident reports, crashed drones, survival handbook, Underground audio logs and lore. A few only have placeholder text in the config files (the real text is in the language files): those are marked.
- **Loading tips:** all 457 loading-screen tips, with the levels they show at.

### Model Viewer: export .glb
- **Export .glb** saves what the view shows (one model or a whole agent, with the outfit colours baked into the textures) as a `.glb` file for Blender, Unreal and other 3D apps, in `output/models_gltf`. **Rigged:** one shared skeleton in its rest pose, every skinned piece bound to it with its skin weights, and the animation that is playing as a glTF animation. Checked against the viewer: the file re-skinned by the glTF rules lands within half a micrometre of what the view shows. For your own use: don't share game models.

### Pack Manager (new tool)
- **Load order:** every switched-on texture pack in the order it installs. Drag a pack or use the arrows; tick to switch a pack on or off. Packs install from top to bottom, so when two packs change the same texture, the one lower in the list wins.
- **Conflicts:** every texture that two or more switched-on packs change, with the outfit items that use it, the packs in order and the winner marked. *Make … win* moves a pack below the current winner. Each pack shows how many conflicts it wins and loses.
- **Export for Nexus:** checks every texture again, then saves a zip with the `.dtpack`, a README and a ready-made BBCode description. Refused if any texture fails a check or is an unchanged game file.
- Import, export, delete and *Open in Texture Studio* from the same page. The load order can't change while mods are installed.

### Debug Tracker (new tool)
- **Live feed:** what the toolkit does and what the game left behind, newest first. Red for errors and crashes, yellow for things worth a look, white for normal lines. Filter, search, and a plain-English note with what to do under every message the toolkit knows (Play modded steps, texture checks, Windows crash codes such as 0xc0000005, graphics driver crashes).
- **Status strip:** game running, game files original or modded, Play modded phase, game version (from the game's own settings file), load order, outfits owned.
- **Crash history:** every Play modded session with the setup it ran with (game version, toolkit version, load order, language), so a crash can be recreated.
- **Compare crashes:** what the crashed sessions share that the good ones don't: textures, packs, crash module and code, game and toolkit version. Things found only in crashes come first.
- **Scan for crashes:** looks for crash reports from the last 7 days, also from games started without mods.
- **Bug report:** a zip with a report in plain English, the session details and recent toolkit activity, or the same text copied for the Nexus Bugs tab. Your home folder and user name are removed; no game files or textures are included.
- Same limits as before: the game is only watched from outside. Nothing reads its memory or network traffic, and nothing attaches to it.

### Outfit Studio (new tool)
- Pick an **outfit piece, gear item or weapon** by its in-game name (male or female) and see your edit live on an agent wearing it, or on the weapon.
- **Zones:** recolor the whole piece or one of its three colour zones, taken from the piece's colour mask (the same areas the game colours separately).
- **Colour:** tint with strength, saturation and brightness.
- **Patterns:** woodland, digital, tiger stripe, urban and splinter camo, with your own colours, size and strength.
- **Current US issue patterns (look-alikes):** OCP-style (Army, Air Force, Space Force), Marine woodland and desert digital, Navy woodland digital, plus solid Coast Guard blue and coyote brown. Similar colours and scale, not copies of the official designs.
- **Use my colours:** switches the game's colour palette off in the chosen zone (by editing the piece's colour mask), so your colours and pattern show as they are.
- Every edit goes through the same checks as the Texture Studio, then **saves to a look**. A look is a texture pack: switch looks on and off, and set their order, in Pack Manager.

### Gear Visibility (unlocked)
- Hide the stowed weapon, pouches, knife, bottle, gas mask, skill items or grappling hook on player backpacks. Build and check the edit, then **Add to pack**: Play modded installs it like a texture and puts the original model back when the game closes.
- Only player backpack models and only their backpack bones and attach points. The edit is rebuilt from your game files and compared before every install.
- Exported packs keep only the recipe (which model, which bones): no game model is ever shared. Importing rebuilds the edit from the importer's own files.

### E3 & Cut Content (new tool)
- **Outfit pieces you can't get:** 44 pieces in the files with no way to get them in the game data (holiday sweaters and hats, Rave, Juggernaut's gear, Uplay backpack and more), each on an agent in 3D.
- **E3 leftovers:** E3 2014 agents and enemies, E3 civilians, an E3 arm patch, skies, clouds, lighting and props, placeholder icons, facial animations, E3 2015 cutscene cameras.
- **Cut features and test files:** the companion app, test and prototype art, test and prototype game rules.
- Every item has a verdict, **Yes**, **Later** or **No**, with the reason (whole model, world or lighting, UI, gameplay logic, store item, own model).
- **Yes items can be made:** a piece that shares its model with one you can get (for example a holiday sweater on a turtleneck sweater), or the E3 arm patch on one of your patches. The swap is built from your own files, checked, shown on the agent and saved to a pack marked **local**.
- **Local swaps never leave your PC:** packs holding them can't be exported or sent to Nexus. Store items stay look-only.

### Other
- The Model Viewer's live preview can show a texture and its colour mask together, and works on an agent wearing the piece.
- Pack Manager shows gear edits and local-only packs.
- Session reports now record the game version, toolkit version, load order and language.
- *Open in Texture Studio* from another page opens that pack.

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
