"""
Example plugin - copy this folder to start your own.

1. Copy the 'example' folder into your plugins folder (the launcher's Plugins tab has a button
   that opens it), rename it, and change "id" and "name" in plugin.json.
2. Edit register(api) below. Everything you can use is listed in PLUGINS.md.
3. Enable it in the launcher's Plugins tab. Changes take effect when you switch it off and on.
"""
import re

PATH_RX = re.compile(rb"(?:rogue|modules)/[A-Za-z0-9_\-/\[\]\(\)\. &+,]{2,200}?\.[a-z0-9]{2,16}(?![A-Za-z0-9])", re.I)


def register(api):
    # 1) A preview shown in the Toolkit's Browse tab for these file types.
    def linked_files(name, data):
        refs = sorted({m.group(0).decode("latin-1") for m in PATH_RX.finditer(data)})
        return {"table": {"columns": ["linked file"], "rows": [[r] for r in refs]}}
    api.viewer("Linked files", [".mmaterial", ".mgraphobject"], linked_files)

    # 2) A button for selected files in Browse.
    def count_lines(names, archive):
        total = sum(api.read_text(n, archive).count("\n") + 1 for n in names[:200])
        return {"message": "%d lines in %d file(s)" % (total, min(len(names), 200))}
    api.action("Count lines", count_lines, exts=[".juice", ".rejuice", ".mweapon", ".fruit"])

    # 3) An API route your page can call: GET /api/plugins/example/hello
    api.route("GET", "hello", lambda q: {"message": "Hello from a plugin!", "game": api.game(),
                                         "files": len(api.archive().names) if api.game() else 0})
