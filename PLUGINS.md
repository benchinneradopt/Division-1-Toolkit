# Writing plugins for the Division Toolkit

Plugins are how you make the toolkit your own. There are no limits on what a plugin can do: it is ordinary Python with the full standard library and every toolkit module, plus its own pages and scripts that it can add to any of the four tools. Every built-in plugin is plain source you can read, copy and change.

The easiest way to work on plugins is the **Mod Workshop** (the 🛠 Workshop button at the top of every tool, or *Mod Workshop* in the launcher). It has an editor, a console, a route tester, starter templates, an API reference generated from the code, a map of the game data, and an ideas board.

## Where plugins live

| Folder | What is there |
| --- | --- |
| `plugins/` next to the toolkit (inside the program for the .exe) | Built-in plugins |
| `%APPDATA%\DivisionToolkit\plugins` (Linux: `~/.config/DivisionToolkit/plugins`) | Your plugins and downloaded ones |

A plugin in your folder with the **same id as a built-in plugin** is your copy of it. Switch it on (*Use my copy* in the Workshop) and it replaces the built-in; switch it off and the built-in comes back. The Workshop's **Make my copy** button does the copying. Your folder is never touched by toolkit updates.

Plugins you add start switched off, and so does a plugin you import or replace. A plugin runs with the same rights as the toolkit, so only switch on plugins whose source you trust, and publish your source when you share one.

## plugin.json

```json
{
  "id": "my-plugin",
  "name": "My Plugin",
  "version": "1.0",
  "author": "you",
  "description": "One or two sentences shown in the launcher and the Workshop.",
  "entry": "plugin.py",
  "page": "index.html",
  "inject": {"textures": "textures.js", "toolkit": "toolkit.js"},
  "tool": {"title": "My Tool", "glyph": "◇", "description": "One line for the sidebar tooltip and the Home tile."},
  "warning": ""
}
```

- `id`: lowercase letters, digits, `-` and `_`.
- `entry`: the Python file with `register(api)` (default `plugin.py`).
- `page`: optional page served at `/plugins/<id>/` and opened in its own window.
- `tool`: optional. With a `page`, the add-on gets its own row in the sidebar's **ADD-ONS** section and a tile on Home while it is switched on, like the built-in tools. `glyph` is one or two characters; `title` up to 40 characters; `description` up to 140.
- `inject`: optional scripts added to tool pages. Keys: `toolkit`, `textures`, `audio`, `maps`, or `*` for all of them.
- `warning`: shown before the plugin is switched on.

## plugin.py

```python
from . import helpers          # other .py files in your folder work too


def register(api):
    api.route("GET", "hello", lambda q: {"files": len(api.archive().names)})
```

Your plugin is loaded as a package, so it can have as many files and sub-folders as you like. Switching it off or pressing *Save & reload* in the Workshop loads everything fresh.

### Reading game data

| Call | What it gives you |
| --- | --- |
| `api.game()` | the game folder (or None) |
| `api.archive()` | the main archive: `.names` (sorted list), `.entry(name)`, `.read(name)`, `.read_text(name)`, `.search(regex)`, `.under(prefix)` |
| `api.tile(world, tile)` | one map tile archive, e.g. `api.tile("nyc_manhattan", "tile0000x0001x0000")` |
| `api.read(name, archive="main")` | bytes of a file; archive can be `"streaming:<world>/<tile>"` |
| `api.parse_juice(text)` | parse a game config into Blocks (`.type .name .parent .fields .children`) |
| `api.configs()` | the config index: `.ensure()`, `.find()`, `.field_search()`, `.resolved(block_id)`, `.by_type`, `.blocks` |
| `api.project()` | the open project (`load()`, `update(fn)`, `add(kind, item)`) |

You can also import any toolkit module directly, for example `from dtcore import textures, audio, streaming, mapmesh, bvm`. The Workshop's API reference lists all of them.

### Adding things

| Call | Adds |
| --- | --- |
| `api.route(method, path, fn)` | `GET`/`POST /api/plugins/<id>/<path>`; `fn(query_or_body)` returns a dict, list or string |
| `api.viewer(title, exts, fn)` | a preview in Browse for those extensions; `fn(name, data)` returns `{"text"}`, `{"html"}` or `{"table": {"columns", "rows"}}` |
| `api.action(title, fn, exts=None)` | a button for selected files in Browse; `fn(names, archive)` returns `{"message"}` or `{"open_url": "/plugins/<id>/?..."}` |
| `api.job(fn)` | run `fn(progress)` in the background; pages poll `/api/job` |
| `api.send(to, message)` | send a list or search to another tool's Inbox (`"toolkit"`, `"textures"`, `"audio"`, `"maps"`) |
| `api.on_unload(fn)` | call `fn()` when the plugin is switched off or reloaded |

### Your own files and settings

| Call | What it is |
| --- | --- |
| `api.out_dir(*sub)` | output folder for things you make: `<output>/plugins/<id>/...` |
| `api.data_dir(*sub)` | private folder for settings and caches: `<settings folder>/plugin-data/<id>/...` |
| `api.load_data(name, default)` / `api.save_data(value, name)` | read and write a JSON file in `data_dir()` |
| `api.log(...)` | the launcher log and your console in the Workshop |
| `api.plugins()` | the plugin manager itself, for plugins that extend other plugins |

## Pages

`index.html` in your folder is served at `/plugins/<id>/`, and any other file in the folder at `/plugins/<id>/<path>`. Include `/static/common.css` and `/static/common.js` to get the toolkit's look and these helpers: `api(path, body)`, `$`, `$$`, `esc`, `fmt`, `DT.mount`, `DT.toast`, `DT.send`, `DT.addToProject`, `DT.openPage`. Give the page the title `Your Name - Division Toolkit` so the launcher can bring its window to the front.

## Adding to the other tools

Scripts listed under `inject` run inside that tool's page after it starts, with everything the page has: its elements, its functions and variables (in the Texture Viewer `CUR` is the open texture, in the Audio Browser `CUR` is the selected sound, in the Map Reader `W` is the world and `T` the tile), plus `api()` and `DT`. Your routes work from there too (`/api/plugins/<id>/...`). To follow a background job from an injected script, poll `/api/pluginjob`. The example plugin and the *Add a button to another tool* template show how.

## Sharing

In the Workshop, **Export .zip** packs a plugin and **Import plugin .zip** installs one (switched off until you switch it on). Recipes and Format Lab templates are plain JSON and can also be shared on their own or inside a `.dtproject` file.

## Ground rules

The toolkit only reads the game folder and has no repack feature (it stays locked). Please keep plugins that way too: The Division is always online, and loading edited files into it risks bans and spoils the game for other players. Don't share extracted game files.
