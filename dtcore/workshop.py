"""
Mod Workshop: the modders' page (/workshop in the main toolkit).

Edit plugins in place, make your own copy of a built-in plugin, start new plugins from
templates, test their routes, read their console, browse the API, find where things live
in the game data, keep an ideas board, and share plugins as .zip files.

Everything the Workshop writes goes into YOUR plugins folder (<settings folder>/plugins).
Built-in plugins are never edited in place ("Make my copy" first), so updates never wipe
your work. The game folder is only ever read.
"""
import base64
import collections
import datetime
import inspect
import io
import json
import os
import pkgutil
import re
import shutil
import time
import traceback
import zipfile

from . import settings
from .archive import Archive

ID_RX = re.compile(r"^[a-z0-9][a-z0-9_\-]{1,40}$")
MAX_TEXT = 5 * 1024 * 1024
MAX_ZIP = 50 * 1024 * 1024
TEXT_EXT = (".py", ".json", ".html", ".htm", ".js", ".css", ".md", ".txt", ".csv", ".svg", ".xml", ".ini", ".cfg", ".toml", ".yaml", ".yml")


def user_dir():
    d = os.path.join(settings.config_dir(), "plugins")
    os.makedirs(d, exist_ok=True)
    return d


def trash_dir():
    d = os.path.join(settings.config_dir(), "plugins-trash")
    os.makedirs(d, exist_ok=True)
    return d


def ideas_path():
    d = os.path.join(settings.config_dir(), "workshop")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "ideas.json")


def slug(text):
    s = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")[:40]
    return s if len(s) >= 2 else "my-plugin"


def safe_rel(rel):
    rel = (rel or "").replace("\\", "/").strip("/")
    parts = rel.split("/")
    if not rel or any(p in ("", ".", "..") for p in parts) or ":" in rel or len(rel) > 300:
        raise ValueError("bad file path")
    return rel


def inside(folder, rel):
    full = os.path.realpath(os.path.join(folder, *safe_rel(rel).split("/")))
    if not full.startswith(os.path.realpath(folder) + os.sep):
        raise ValueError("bad file path")
    return full


# ------------------------------------------------------------------ starter templates
TEMPLATES = collections.OrderedDict()

TEMPLATES["page"] = {
    "label": "Page + API route",
    "description": "A page in its own window that asks your Python code for data. The best place to start.",
    "files": {
        "plugin.py": '''"""{name}"""


def register(api):
    def hello(q):
        a = api.archive()
        weapons = [n for n in a.names if n.endswith(".mweapon")]
        return {{"message": "Hello from {name}!", "files": len(a.names), "weapon_configs": len(weapons)}}

    api.route("GET", "hello", hello)          # GET /api/plugins/{id}/hello
''',
        "index.html": '''<!DOCTYPE html>
<html lang="en">
<head><meta charset="utf-8"><title>{name} - Division Toolkit</title><link rel="stylesheet" href="/static/common.css"></head>
<body class="dt-app">
<header><h1>{upper}</h1></header>
<div class="pad">
  <button class="btn" id="go">Ask the plugin</button>
  <pre id="out"></pre>
</div>
<script src="/static/common.js"></script>
<script>
$('#go').onclick = async () => $('#out').textContent = JSON.stringify(await api('/api/plugins/{id}/hello'), null, 2);
DT.mount('toolkit', $('header'), {{needsGame: true}});
</script>
</body>
</html>
''',
    },
    "manifest": {"page": "index.html"},
}

TEMPLATES["table"] = {
    "label": "Data report (background job + table + CSV)",
    "description": "Scans the game data in the background with a progress bar and shows a sortable table you can download as CSV.",
    "files": {
        "plugin.py": '''"""{name}: a background scan that builds a table."""


def register(api):
    def scan(b):
        def job(progress):
            idx = api.configs().ensure(progress)          # every game config, inheritance resolved on demand
            rows = []
            for k, block_id in enumerate(idx.by_type.get("Weapon", [])):
                if k % 50 == 0:
                    progress("reading weapons %d" % k)
                f = {{x["field"]: x["value"] for x in idx.resolved(block_id)["fields"]}}
                rows.append([idx.blocks[block_id][4], f.get("myRPM", ""), f.get("myDamageMin", ""),
                             f.get("myDamageMax", ""), f.get("myClipSize", "")])
            return {{"columns": ["weapon", "rpm", "damage min", "damage max", "magazine"], "rows": rows}}
        return api.job(job)

    api.route("POST", "scan", scan)
''',
        "index.html": '''<!DOCTYPE html>
<html lang="en">
<head><meta charset="utf-8"><title>{name} - Division Toolkit</title><link rel="stylesheet" href="/static/common.css">
<style>th{{cursor:pointer}}</style></head>
<body class="dt-app">
<header><h1>{upper}</h1></header>
<div class="pad">
  <div class="row"><button class="btn" id="go">Scan</button><button class="btn sec" id="csv" disabled>Download CSV</button><span id="msg" class="muted"></span></div>
  <div id="out" style="margin-top:12px"></div>
</div>
<script src="/static/common.js"></script>
<script>
let T = null;
$('#go').onclick = async () => {{
  await api('/api/plugins/{id}/scan', {{}});
  const tick = async () => {{
    const j = await api('/api/job');
    if (j.running) {{ $('#msg').textContent = j.message; return setTimeout(tick, 400); }}
    if (j.error) {{ $('#msg').textContent = j.error; return; }}
    T = j.result; $('#msg').textContent = T.rows.length + ' rows'; $('#csv').disabled = false; draw();
  }};
  tick();
}};
function draw() {{
  $('#out').innerHTML = `<table><tr>${{T.columns.map((c, i) => `<th data-i="${{i}}">${{esc(c)}}</th>`).join('')}}</tr>` +
    T.rows.map(r => `<tr>${{r.map(v => `<td>${{esc(v)}}</td>`).join('')}}</tr>`).join('') + '</table>';
  $$('#out th').forEach(th => th.onclick = () => {{ const i = +th.dataset.i;
    T.rows.sort((a, b) => (parseFloat(b[i]) || 0) - (parseFloat(a[i]) || 0) || String(a[i]).localeCompare(String(b[i]))); draw(); }});
}}
$('#csv').onclick = () => {{
  const csv = [T.columns].concat(T.rows).map(r => r.map(v => /[",\\n]/.test(String(v)) ? '"' + String(v).replace(/"/g, '""') + '"' : v).join(',')).join('\\n');
  const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([csv], {{type: 'text/csv'}})); a.download = '{id}.csv'; a.click();
}};
DT.mount('toolkit', $('header'), {{needsGame: true}});
</script>
</body>
</html>
''',
    },
    "manifest": {"page": "index.html"},
}

TEMPLATES["viewer"] = {
    "label": "Browse preview for a file type",
    "description": "Adds a preview button in the Toolkit's Browse tab for the file types you pick. Returns text, a table or HTML.",
    "files": {
        "plugin.py": '''"""{name}: a preview for some file types in Browse."""
import re


def register(api):
    def preview(name, data):
        # data is the file's bytes. Return {{"text": ...}}, {{"html": ...}} or {{"table": {{"columns": [...], "rows": [[...]]}}}}
        words = sorted(set(re.findall(rb"[A-Za-z_][A-Za-z0-9_]{{5,}}", data)))[:500]
        return {{"table": {{"columns": ["readable names in " + name.rsplit("/", 1)[-1]],
                           "rows": [[w.decode("latin-1")] for w in words]}}}}

    api.viewer("Readable names", [".mgraphobject", ".mbuilding", ".mmb"], preview)
''',
    },
    "manifest": {},
}

TEMPLATES["action"] = {
    "label": "Browse button for selected files",
    "description": "A button that appears in Browse when you preview matching files. Works on the whole selection.",
    "files": {
        "plugin.py": '''"""{name}: a button for selected files in Browse."""
import os


def register(api):
    def export_list(names, archive):
        out = os.path.join(api.out_dir(), "file-list.txt")
        with open(out, "w", encoding="utf-8") as f:
            f.write("\\n".join(names))
        api.log("wrote", len(names), "names to", out)
        return {{"message": "Saved %d names to %s" % (len(names), out)}}

    api.action("Save names to a list", export_list, exts=[])     # exts=[] means every file type
''',
    },
    "manifest": {},
}

TEMPLATES["inject"] = {
    "label": "Add a button to another tool",
    "description": "Adds your own buttons and code to the Texture Viewer, Audio Browser, Map Reader or the Toolkit page itself.",
    "files": {
        "plugin.py": '''"""{name}: adds a button to the Texture Viewer (see textures.js)."""


def register(api):
    def note(b):
        notes = api.load_data("notes.json", {{}})
        notes[b["name"]] = b.get("text", "")
        api.save_data(notes, "notes.json")
        return {{"saved": len(notes)}}

    api.route("POST", "note", note)
''',
        "textures.js": '''// Runs inside the Texture Viewer page. You can use everything that page has:
// $, $$, api(), esc(), DT, and the viewer's own variables such as CUR (the open texture).
(function () {{
  const bar = document.querySelector('header');
  const b = document.createElement('button');
  b.className = 'btn sec'; b.textContent = 'Note on this texture';
  b.style.marginLeft = '8px';
  b.onclick = async () => {{
    if (typeof CUR === 'undefined' || !CUR) return DT.toast('Open a texture first', true);
    const text = prompt('Note for ' + CUR);
    if (text === null) return;
    const r = await api('/api/plugins/{id}/note', {{name: CUR, text}});
    DT.toast('Saved (' + r.saved + ' notes)');
  }};
  bar.appendChild(b);
}})();
''',
    },
    "manifest": {"inject": {"textures": "textures.js"}},
}

TEMPLATES["blank"] = {
    "label": "Blank",
    "description": "Just plugin.json and an empty register(api).",
    "files": {"plugin.py": '''"""{name}"""


def register(api):
    api.log("{name} loaded")
'''},
    "manifest": {},
}


def make_plugin(name, pid, template, description=""):
    t = TEMPLATES.get(template) or TEMPLATES["page"]
    pid = pid or slug(name)
    if not ID_RX.match(pid):
        raise ValueError("The id may use lowercase letters, digits, - and _ (2-41 characters).")
    folder = os.path.join(user_dir(), pid)
    if os.path.exists(folder):
        raise ValueError("You already have a plugin folder called %s." % pid)
    os.makedirs(folder)
    fmt = {"name": name.replace("{", "(").replace("}", ")"), "id": pid, "upper": name.upper().replace("{", "(").replace("}", ")")}
    for rel, text in t["files"].items():
        with open(os.path.join(folder, rel), "w", encoding="utf-8", newline="\n") as f:
            f.write(text.format(**fmt))
    manifest = {"id": pid, "name": name, "version": "0.1", "author": "", "description": description or t["description"]}
    manifest.update(t["manifest"])
    with open(os.path.join(folder, "plugin.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(manifest, f, indent=2)
    return pid


# ------------------------------------------------------------------ game data map
NOTES = {
    "rogue/game system data": ("Gameplay configs", "Every gameplay number, in the game's config language (see Guide §3).", "config"),
    "rogue/game system data/juice": ("Configs (juice)", "The main gameplay configs, one folder per system.", "config"),
    "rogue/game system data/juice/weapon": ("Weapon stats", ".mweapon: damage, RPM, magazine, spread, recoil. Player guns are player_weapon_*.", "config"),
    "rogue/game system data/juice/item": ("Items", ".mitem: every item (guns, gear, mods, consumables) and what it points to.", "config"),
    "rogue/game system data/juice/ai": ("Enemies and AI", "ai/npc/*.mnpc: enemy types; their weapons, archetypes and behaviour.", "config"),
    "rogue/game system data/juice/attribute": ("Health, armor, damage", "attribute/progression/*.mattrib: base values per enemy class; gear-score brackets.", "config"),
    "rogue/game system data/juice/loot": ("Loot tables", "What can drop and how often.", "config"),
    "rogue/game system data/juice/rewards": ("Rewards", "Reward groups for missions and activities.", "config"),
    "rogue/game system data/juice/mission": ("Missions", "Mission definitions.", "config"),
    "rogue/game system data/juice/talent": ("Talents", "Talents and their effects.", "config"),
    "rogue/game system data/juice/collectables": ("Collectables", "Intel, phone recordings, echoes and other collectables.", "config"),
    "rogue/game system data/juice/base of operation": ("Base of Operations", "Wings, upgrades and perks.", "config"),
    "rogue/game system data/rejuice": ("Tuning (rejuice)", "Global settings such as survivalmechanicssettings.rejuice (hunger, thirst, cold).", "config"),
    "rogue/game system data/fruit": ("Schema (fruit)", "Class and enum definitions: what fields each config type can have. Config Explorer turns it into a wiki.", "config"),
    "rogue/global variables": ("Global variables", ".mvar: named numbers used across systems.", "browse"),
    "rogue/skillscript": ("Skills", ".mskillscriptgraph + .mskillscriptjuice: how skills work.", "browse"),
    "rogue/graph objects": ("Prefabs (graph objects)", ".mgraphobject: props, gear, weapons and characters put together from models, materials and logic. Where Used shows what each one uses.", "whereused"),
    "rogue/baked/art": ("Art", "Textures (.dds), models (.mmb), physics (.mphys) and animation.", "textures"),
    "rogue/baked/art/[assets]": ("World assets", "Textures, models and physics for the world and props.", "textures"),
    "rogue/baked/art/[characters]": ("Characters", "Character textures and models.", "textures"),
    "rogue/baked/art/[animation]": ("Animation", "Animations (.fanim, .seqanim) and cameras.", "browse"),
    "rogue/voice/windows": ("Voice lines", "One folder per language, .wem files plus name lists.", "audio"),
    "rogue/sound/windows": ("Sound", "Sound banks (.bnk), streamed sounds (.wem) and the bank name lists (.txt).", "audio"),
    "rogue/maps": ("Maps", "Map settings per world; settings/<id>/mergedmesh.mmb is the low-detail map mesh.", "maps"),
    "rogue/maps/10e279585118e646000001c4dcc53b5a": ("Manhattan", "The main map.", "maps"),
    "rogue/maps/4afb45fa57025cb40001d4cd9dd8a33f": ("Survival", "The Survival DLC map.", "maps"),
    "rogue/maps/668aa1a3511a3230000001e20ed454f6": ("Brooklyn", "Brooklyn (start area).", "maps"),
    "rogue/baked_maps": ("Baked map data", "Data baked per map.", "browse"),
    "rogue/leveltemplate": ("Level templates", "Layouts used by missions and areas.", "whereused"),
    "rogue/ui": ("UI", "Images, sprite sheets, icons and UI graphs.", "textures"),
    "rogue/sequence": ("Sequences", ".msequence: scripted scenes.", "browse"),
    "rogue/materials": ("Materials", ".mmaterial definitions.", "whereused"),
    "rogue/shadercache": ("Shader cache", "Compiled shaders. Not useful for modding.", "browse"),
}
_MAP_CACHE = {}


def data_map(archive):
    key = id(archive)
    if key in _MAP_CACHE:
        return _MAP_CACHE[key]
    count = collections.Counter()
    exts = collections.defaultdict(collections.Counter)
    for n in archive.names:
        d = n.split("/")
        base = d[-1]
        ext = base.rsplit(".", 1)[1] if "." in base else ""
        for k in range(1, min(6, len(d))):
            p = "/".join(d[:k])
            count[p] += 1
            if k >= 2:
                exts[p][ext] += 1
    nodes = []
    for p, c in count.items():
        depth = p.count("/")
        if c < 20 and p not in NOTES:
            continue
        if depth >= 3 and c < 60 and p not in NOTES:
            continue
        note = NOTES.get(p)
        nodes.append({"path": p, "files": c, "depth": depth, "exts": exts[p].most_common(5),
                      "title": note[0] if note else "", "note": note[1] if note else "", "tool": note[2] if note else ""})
    nodes.sort(key=lambda x: x["path"])
    res = {"nodes": nodes, "total": len(archive.names)}
    _MAP_CACHE.clear()
    _MAP_CACHE[key] = res
    return res


# ------------------------------------------------------------------ API reference
JS_HELPERS = [
    ("api(path, body)", "Call the toolkit. GET without body, POST (JSON) with a body. Returns the JSON or text; throws with the error message."),
    ("$(selector), $$(selector)", "querySelector and querySelectorAll (as an array)."),
    ("esc(text)", "Escape text for HTML."),
    ("fmt(number, decimals)", "Format a number with thousands separators."),
    ("DT.mount(app, headerElement, {needsGame})", "Adds the toolkit's app bar (tool switcher, Inbox) to your page. Use app 'toolkit' for plugin pages."),
    ("DT.toast(text, isError)", "Small message at the bottom of the page."),
    ("DT.send(tool, message)", "Send to another tool's Inbox: tool 'toolkit' | 'textures' | 'audio' | 'maps'; message e.g. {kind: 'files', names: [...]}, {kind: 'open', name}, {kind: 'search', query}."),
    ("DT.addToProject(kind, item)", "Add to the open project: kind 'pins' {tool, archive, name, label} | 'tiles' {world, tile, label} | 'searches' {tool, query, label}."),
    ("DT.openPage(key, path)", "Open a plugin page (path '/plugins/<id>/...') in its own window."),
    ("fetch('/api/job')", "Progress and result of the background job started with api.job() (from an injected script on another tool use '/api/pluginjob')."),
]
MANIFEST_KEYS = [
    ("id", "Unique id: lowercase letters, digits, - and _. The same id as a built-in plugin makes yours a copy that replaces it."),
    ("name, version, author, description", "Shown in the launcher, the Plugins tab and the Workshop."),
    ("entry", "Python file with register(api). Default plugin.py. Other .py files in the folder can be imported with 'from . import name'."),
    ("page", "HTML page served at /plugins/<id>/ and opened in its own window."),
    ("inject", 'Scripts added to tool pages: {"toolkit": "a.js", "textures": "b.js", "audio": "c.js", "maps": "d.js", "*": "all.js"}.'),
    ("warning", "Shown before the plugin is switched on (say it if your plugin does something risky)."),
]


def reference():
    from .plugins import PluginAPI
    api = []
    for name, fn in inspect.getmembers(PluginAPI, inspect.isfunction):
        if name.startswith("_"):
            continue
        sig = str(inspect.signature(fn)).replace("(self, ", "(").replace("(self)", "()")
        api.append({"name": "api.%s%s" % (name, sig), "doc": inspect.getdoc(fn) or ""})
    api.append({"name": "api.id, api.folder, api.info", "doc": "This plugin's id, its folder, and its plugin.json values."})
    mods = []
    import dtcore
    for m in pkgutil.iter_modules(dtcore.__path__):
        if m.name in ("workshop",):
            continue
        try:
            mod = __import__("dtcore." + m.name, fromlist=["x"])
        except Exception:
            continue
        items = []
        for n, obj in inspect.getmembers(mod, lambda o: inspect.isfunction(o) or inspect.isclass(o)):
            if n.startswith("_") or getattr(obj, "__module__", "") != mod.__name__:
                continue
            doc = (inspect.getdoc(obj) or "").split("\n")[0]
            try:
                sig = str(inspect.signature(obj)) if inspect.isfunction(obj) else ""
            except (TypeError, ValueError):
                sig = ""
            items.append({"name": n + sig, "doc": doc})
        mods.append({"module": "dtcore." + m.name, "doc": (inspect.getdoc(mod) or "").split("\n\n")[0], "items": items})
    return {"api": api, "js": [{"name": a, "doc": b} for a, b in JS_HELPERS],
            "manifest": [{"name": a, "doc": b} for a, b in MANIFEST_KEYS], "modules": mods}


# ------------------------------------------------------------------ ideas board
SEED_IDEAS = [
    {"title": "Weapon stat sheet", "text": "Every gun's resolved stats in one sortable table and CSV, with DPS and time-to-kill columns.",
     "data": "rogue/game system data/juice/weapon", "template": "table", "seed": True},
    {"title": "Loot table explorer", "text": "Pick an item and see every loot table and reward group that can drop it, and the odds.",
     "data": "rogue/game system data/juice/loot, juice/rewards", "template": "page", "seed": True},
    {"title": "Talent browser", "text": "All talents with their numbers, searchable, with which gear can roll them.",
     "data": "rogue/game system data/juice/talent", "template": "table", "seed": True},
    {"title": "Enemy roster", "text": "Every enemy type with health and armor per class and level, side by side.",
     "data": "juice/ai/npc, juice/attribute/progression", "template": "table", "seed": True},
    {"title": "Texture tags", "text": "Add a Tag button to the Texture Viewer and keep your own collections (e.g. 'reference for my retexture').",
     "data": "rogue/baked/art", "template": "inject", "seed": True},
    {"title": "Voice line finder", "text": "Search voice lines by Wwise name across the 9 languages and compare them in the Audio Browser.",
     "data": "rogue/voice/windows", "template": "page", "seed": True},
    {"title": "Map object heatmap", "text": "Count placed objects per 600 m tile and draw a heatmap of where the world is densest.",
     "data": "map tiles (api.tile)", "template": "page", "seed": True},
    {"title": "Patch diff", "text": "Compare the file lists of two patches in sdf.sdfver and list what a game update changed.",
     "data": "sdf.sdfver", "template": "table", "seed": True},
    {"title": "Prop catalogue", "text": "Browse rogue/graph objects/prop with the models and textures each prop uses (via Where Used).",
     "data": "rogue/graph objects/prop", "template": "page", "seed": True},
    {"title": "Realism recipe pack", "text": "A set of Recipes (one per system: guns, armor, survival) to share as one .dtproject.",
     "data": "Recipes plugin", "template": "blank", "seed": True},
]


def load_ideas():
    p = ideas_path()
    if os.path.exists(p):
        try:
            with open(p, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return [dict(i, id="seed-%d" % k, status="idea") for k, i in enumerate(SEED_IDEAS)]


def save_ideas(items):
    if not isinstance(items, list) or len(items) > 2000:
        raise ValueError("bad ideas list")
    clean = []
    for i in items:
        if not isinstance(i, dict):
            continue
        clean.append({k: str(i.get(k, ""))[:20000] for k in ("id", "title", "text", "data", "template", "status", "plugin")})
    p = ideas_path()
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(clean, f, indent=1)
    os.replace(p + ".tmp", p)
    return clean


# ------------------------------------------------------------------ handler
class Workshop:
    def __init__(self, manager, app):
        self.m = manager
        self.app = app

    # which = "active" | "builtin" | "copy"
    def entries(self):
        self.m.discover()
        out = []
        for pid, info in self.m.plugins.items():
            out.append(self.describe(info, active=True))
        for pid, info in self.m.copies.items():
            out.append(self.describe(info, active=False))
        out.sort(key=lambda e: (e["name"].lower(), not e["active"]))
        return out

    def describe(self, info, active):
        pid = info["id"]
        return {"id": pid, "name": info.get("name", pid), "version": info.get("version", ""), "builtin": info["builtin"],
                "overrides": bool(info.get("overrides")), "active": active, "folder": info["folder"],
                "editable": not info["builtin"], "status": info.get("status") if active else "inactive",
                "enabled": self.m.enabled(pid) if active and pid in self.m.plugins else False,
                "error": info.get("error") if active else None, "description": info.get("description", ""),
                "page": bool(info.get("page")), "inject": sorted(info.get("inject") or {}),
                "has_copy": pid in self.m.copies or bool(info.get("overrides"))}

    def find(self, pid, which="auto"):
        a = self.m.plugins.get(pid)
        c = self.m.copies.get(pid)
        cands = [x for x in (a, c) if x]
        if not cands:
            self.m.discover()
            a, c = self.m.plugins.get(pid), self.m.copies.get(pid)
            cands = [x for x in (a, c) if x]
        if not cands:
            raise KeyError("unknown plugin %s" % pid)
        if which == "builtin":
            for x in cands:
                if x["builtin"]:
                    return x
        if which in ("copy", "user", "editable"):
            for x in cands:
                if not x["builtin"]:
                    return x
            raise KeyError("no copy of %s in your plugins folder yet" % pid)
        if which == "auto":
            for x in cands:
                if not x["builtin"]:
                    return x
        return cands[0]

    def editable(self, pid):
        info = self.find(pid, "copy")
        return info["folder"]

    def files(self, folder):
        out = []
        for root, dirs, files in os.walk(folder):
            dirs[:] = sorted(d for d in dirs if d not in ("__pycache__", ".git"))
            for f in sorted(files):
                p = os.path.join(root, f)
                rel = os.path.relpath(p, folder).replace(os.sep, "/")
                out.append({"path": rel, "size": os.path.getsize(p), "text": f.lower().endswith(TEXT_EXT)})
                if len(out) >= 800:
                    return out
        return out

    def handle(self, method, path, arg):
        if not path.startswith("/api/workshop/"):
            return None
        op = path[len("/api/workshop/"):]
        fn = getattr(self, ("get_" if method == "GET" else "post_") + op.replace("-", "_"), None)
        if not fn:
            return None
        return fn(arg)

    # ---- GET
    def get_list(self, q):
        return {"plugins": self.entries(), "user_dir": user_dir(), "templates":
                [{"id": k, "label": v["label"], "description": v["description"]} for k, v in TEMPLATES.items()]}

    def get_files(self, q):
        info = self.find(q["id"], q.get("which", "auto"))
        e = self.describe(info, info is self.m.plugins.get(info["id"]))
        e["files"] = self.files(info["folder"])
        e["registered"] = self.m.registrations(info["id"]) if e["active"] else {}
        return e

    def get_file(self, q):
        info = self.find(q["id"], q.get("which", "auto"))
        full = inside(info["folder"], q["path"])
        if os.path.getsize(full) > MAX_TEXT:
            raise ValueError("file is larger than 5 MB")
        with open(full, "rb") as f:
            data = f.read()
        try:
            return {"path": q["path"], "text": data.decode("utf-8"), "editable": not info["builtin"]}
        except UnicodeDecodeError:
            return {"path": q["path"], "binary": True, "size": len(data), "editable": False}

    def get_console(self, q):
        pid = q["id"]
        info = self.m.plugins.get(pid) or {}
        return {"lines": list(self.m.logs.get(pid, [])), "status": info.get("status"), "error": info.get("error"),
                "trace": info.get("trace"), "registered": self.m.registrations(pid)}

    def get_reference(self, q):
        return reference()

    def get_datamap(self, q):
        g = settings.load().get("game")
        if not g:
            raise RuntimeError("Choose the game folder first.")
        return data_map(Archive.shared(g))

    def get_ideas(self, q):
        return load_ideas()

    def get_export(self, q):
        info = self.find(q["id"], q.get("which", "auto"))
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for f in self.files(info["folder"]):
                z.write(os.path.join(info["folder"], *f["path"].split("/")), info["id"] + "/" + f["path"])
        from .server import Response
        name = "%s-%s.zip" % (info["id"], info.get("version") or "plugin")
        return Response(buf.getvalue(), "application/zip", headers={"Content-Disposition": 'attachment; filename="%s"' % name})

    # ---- POST
    def post_save(self, b):
        folder = self.editable(b["id"])
        rel = safe_rel(b["path"])
        text = b.get("text", "")
        if not isinstance(text, str) or len(text) > MAX_TEXT:
            raise ValueError("text too long")
        full = inside(folder, rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full + ".tmp", "w", encoding="utf-8", newline="") as f:
            f.write(text)
        os.replace(full + ".tmp", full)
        check = None
        if rel.endswith(".py"):
            try:
                compile(text, rel, "exec")
            except SyntaxError as ex:
                check = {"line": ex.lineno, "message": "%s: %s" % (type(ex).__name__, ex.msg)}
        elif rel.endswith(".json"):
            try:
                json.loads(text)
            except ValueError as ex:
                check = {"line": getattr(ex, "lineno", None), "message": "JSON: %s" % ex}
        return {"saved": rel, "problem": check, "time": time.strftime("%H:%M:%S")}

    def post_newfile(self, b):
        folder = self.editable(b["id"])
        full = inside(folder, b["path"])
        if os.path.exists(full):
            raise ValueError("that file already exists")
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as f:
            f.write(b.get("text", ""))
        return {"created": safe_rel(b["path"])}

    def post_rename(self, b):
        folder = self.editable(b["id"])
        src, dst = inside(folder, b["path"]), inside(folder, b["to"])
        if os.path.exists(dst):
            raise ValueError("a file with that name exists")
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        os.replace(src, dst)
        return {"renamed": safe_rel(b["to"])}

    def post_deletefile(self, b):
        folder = self.editable(b["id"])
        full = inside(folder, b["path"])
        if os.path.basename(full) == "plugin.json" and os.path.dirname(full) == os.path.realpath(folder):
            raise ValueError("plugin.json is needed; remove the whole plugin instead")
        dst = os.path.join(trash_dir(), "%s-%s-%s" % (b["id"], time.strftime("%Y%m%d-%H%M%S"), os.path.basename(full)))
        shutil.move(full, dst)
        return {"moved_to": dst}

    def post_create(self, b):
        pid = make_plugin((b.get("name") or "My plugin").strip()[:80], (b.get("id") or "").strip() or None,
                          b.get("template", "page"), (b.get("description") or "").strip()[:500])
        self.m.discover()
        return {"id": pid}

    def post_copy(self, b):
        """Make your own editable copy of a built-in plugin (it replaces the built-in once switched on)."""
        pid = b["id"]
        src = self.find(pid, "builtin")
        dst = os.path.join(user_dir(), pid)
        if os.path.exists(dst):
            raise ValueError("You already have a copy: %s" % dst)
        shutil.copytree(src["folder"], dst, ignore=shutil.ignore_patterns("__pycache__"))
        self.m.discover()
        return {"id": pid, "folder": dst}

    def post_usecopy(self, b):
        info = self.m.use_copy(b["id"], bool(b.get("on")))
        return {"status": info.get("status") if info else None, "error": info.get("error") if info else None}

    def post_enable(self, b):
        info = self.m.set_enabled(b["id"], bool(b.get("on")))
        return {"status": info.get("status"), "error": info.get("error")}

    def post_reload(self, b):
        pid = b["id"]
        self.m.discover()
        if pid not in self.m.plugins:
            raise KeyError("unknown plugin")
        if not self.m.enabled(pid):
            return {"status": "off", "note": "Switch the plugin on to run it."}
        info = self.m.load(pid)
        return {"status": info.get("status"), "error": info.get("error"), "trace": info.get("trace"),
                "registered": self.m.registrations(pid)}

    def post_call(self, b):
        """Try one of the plugin's routes from the Workshop and see the result or the full error."""
        pid, method, sub = b["id"], (b.get("method") or "GET").upper(), (b.get("path") or "").strip("/")
        fn = self.m.routes.get((method, pid, sub))
        if not fn:
            raise KeyError("No %s route '%s' (is the plugin on and reloaded?)" % (method, sub))
        arg = b.get("body") if method == "POST" else (b.get("query") or {})
        t = time.time()
        try:
            r = fn(arg if arg is not None else {})
            if hasattr(r, "body"):
                r = {"response": "%s, %d bytes" % (r.ctype, len(r.body))}
            elif hasattr(r, "path") and hasattr(r, "ctype"):
                r = {"file": r.path}
            return {"ok": True, "ms": round((time.time() - t) * 1000), "result": r}
        except Exception:
            tb = traceback.format_exc()
            self.m.logs[pid].append(tb)
            return {"ok": False, "ms": round((time.time() - t) * 1000), "error": tb}

    def post_remove(self, b):
        """Move one of YOUR plugins to the trash folder (built-ins can't be removed)."""
        folder = self.editable(b["id"])
        pid = b["id"]
        if pid in self.m.plugins and self.m.plugins[pid]["folder"] == folder:
            self.m.unload(pid)
        dst = os.path.join(trash_dir(), "%s-%s" % (pid, time.strftime("%Y%m%d-%H%M%S")))
        shutil.move(folder, dst)
        state = dict(settings.load().get("plugin_copies", {}))
        if state.pop(pid, None) is not None:
            settings.update(plugin_copies=state)
        self.m.discover()
        if pid in self.m.plugins and self.m.enabled(pid):
            self.m.load(pid)
        return {"moved_to": dst}

    def post_import(self, b):
        """Install a plugin .zip into your plugins folder. It starts switched off."""
        data = base64.b64decode(b["data"])
        if len(data) > MAX_ZIP:
            raise ValueError("zip larger than 50 MB")
        z = zipfile.ZipFile(io.BytesIO(data))
        names = [n for n in z.namelist() if not n.endswith("/")]
        manifests = [n for n in names if n.rsplit("/", 1)[-1] == "plugin.json"]
        if not manifests:
            raise ValueError("No plugin.json in that zip")
        root = min(manifests, key=lambda n: n.count("/")).rsplit("plugin.json", 1)[0]
        m = json.loads(z.read(root + "plugin.json").decode("utf-8"))
        pid = m.get("id") or slug(m.get("name"))
        if not ID_RX.match(pid):
            raise ValueError("bad plugin id in plugin.json")
        dst = os.path.join(user_dir(), pid)
        if os.path.exists(dst):
            if not b.get("replace"):
                return {"exists": True, "id": pid}
            shutil.move(dst, os.path.join(trash_dir(), "%s-%s" % (pid, time.strftime("%Y%m%d-%H%M%S"))))
        for key in ("plugin_copies", "plugins_user"):      # a new or replaced plugin never runs before you switch it on
            state = dict(settings.load().get(key, {}))
            if state.get(pid):
                state[pid] = False
                settings.update(**{key: state})
        count = 0
        for n in names:
            if not n.startswith(root):
                continue
            rel = n[len(root):]
            full = inside(dst, rel)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "wb") as f:
                f.write(z.read(n))
            count += 1
        self.m.discover()
        return {"id": pid, "files": count, "name": m.get("name", pid)}

    def post_ideas(self, b):
        return save_ideas(b.get("items"))
