"""
Plugins: small add-ons that extend the Division Toolkit.

A plugin is a folder with:
    plugin.json   {"id", "name", "version", "author", "description", "entry": "plugin.py",
                   "page": "index.html" (optional), "default_enabled": true/false (built-ins only),
                   "tool": {"title", "glyph", "description"} (optional: with a page, the add-on gets its
                   own row in the sidebar's ADD-ONS section and a tile on Home while it is switched on)}
    plugin.py     def register(api): ...      (see PluginAPI below for what api can do)
    index.html    optional page, opened in its own window from the launcher

Where plugins are found:
    <toolkit>/plugins/            built-in plugins shipped with the toolkit
    <settings folder>/plugins/    your own and downloaded plugins

Only plugin.json is read until a plugin is enabled: plugin code never runs without
your OK. Third-party plugins start disabled. A plugin in your folder with the same id as a
built-in one is "your copy" of it: switch it on and it replaces the built-in. A plugin runs with the same rights as the
toolkit itself, so only enable plugins whose source you trust.
"""
import collections
import importlib.util
import json
import os
import re
import shutil
import sys
import threading
import traceback

from . import settings
from .archive import Archive, Skip
from . import juice as juice_mod

ID_RX = re.compile(r"^[a-z0-9][a-z0-9_\-]{1,40}$")


def _tool(t, name, desc):
    """The add-on's tool card: title, one glyph, a line of text. Anything odd is dropped, not trusted."""
    if not isinstance(t, dict):
        return None
    glyph = str(t.get("glyph") or "◇")[:2]
    title = re.sub(r"\s+", " ", str(t.get("title") or name))[:40]
    line = re.sub(r"\s+", " ", str(t.get("description") or desc))[:140]
    return {"title": title, "glyph": glyph, "description": line}


class PluginAPI:
    """What a plugin's register(api) receives."""

    def __init__(self, manager, info):
        self._m = manager
        self.info = info
        self.id = info["id"]
        self.folder = info["folder"]

    # ---- data ---------------------------------------------------------------
    def game(self):
        """The Division install folder, or None."""
        return settings.load().get("game")

    def archive(self):
        """The main game archive (read-only). Raises if no game folder is set."""
        g = self.game()
        if not g:
            raise RuntimeError("Choose the game folder first.")
        return Archive.shared(g)

    def tile(self, world, tile):
        """A map tile archive, e.g. api.tile('nyc_manhattan', 'tile0000x0001x0000')."""
        from . import streaming
        return streaming.open_tile(self.game(), world, tile)

    def read(self, name, archive="main"):
        """Bytes of a game file. archive: "main" or "streaming:<world>/<tile>" for a map tile file."""
        a = self.archive() if archive in (None, "", "main") else self.tile(*archive.split(":", 1)[1].split("/", 1))
        return a.read(name)

    def read_text(self, name, archive="main"):
        """A game file as text (UTF-8, bad bytes replaced)."""
        return self.read(name, archive).decode("utf-8", errors="replace")

    def parse_juice(self, text):
        """Parse a game config (.juice/.rejuice/.mweapon/...) into Blocks with .type .name .parent .fields .children."""
        return juice_mod.parse_juice(text)

    def configs(self):
        """Index of every game config block (built on first use, takes a little while)."""
        return self._m.config_index()

    def out_dir(self, *sub):
        """This plugin's own output folder: <output>/plugins/<id>/..."""
        base = settings.load().get("out") or os.path.join(settings.app_dir(), "output")
        p = os.path.join(base, "plugins", self.id, *sub)
        os.makedirs(p, exist_ok=True)
        return p

    def project(self):
        """The open project (dtcore.project). Use project.update(fn) to change it."""
        from . import project
        return project

    def data_dir(self, *sub):
        """A private folder for this plugin's own data (settings, caches): <settings folder>/plugin-data/<id>/..."""
        p = os.path.join(settings.config_dir(), "plugin-data", self.id, *sub)
        os.makedirs(p, exist_ok=True)
        return p

    def load_data(self, name="data.json", default=None):
        """Read a JSON file from data_dir() (default if missing)."""
        p = os.path.join(self.data_dir(), name)
        if not os.path.exists(p):
            return default
        with open(p, encoding="utf-8") as f:
            return json.load(f)

    def save_data(self, value, name="data.json"):
        """Write a JSON file to data_dir()."""
        p = os.path.join(self.data_dir(), name)
        with open(p + ".tmp", "w", encoding="utf-8") as f:
            json.dump(value, f, indent=1)
        os.replace(p + ".tmp", p)
        return p

    def log(self, *args):
        """Print to the launcher log and this plugin's console in the Mod Workshop."""
        line = " ".join(str(a) for a in args)
        self._m.logs[self.id].append(line)
        print("[%s]" % self.info["name"], line)

    def on_unload(self, fn):
        """Call fn() when the plugin is switched off or reloaded (stop your threads here)."""
        self._m.unloaders[self.id].append(fn)

    def plugins(self):
        """The plugin manager itself, for plugins that extend other plugins. No limits: use with care."""
        return self._m

    def send(self, to, message):
        """Send a message to another tool's Inbox: to = 'toolkit' | 'textures' | 'audio' | 'maps'."""
        return settings.deliver(to, dict(message, **{"from": "toolkit"}))

    def job(self, fn):
        """Run fn(progress) in the background; the page polls /api/job for progress and the result."""
        return self._m.app.run_job(fn)

    # ---- extension points -----------------------------------------------------
    def route(self, method, path, fn):
        """Add an API route: GET/POST /api/plugins/<id>/<path>. fn(query_or_body) -> dict/list/str."""
        self._m.routes[(method.upper(), self.id, path.strip("/"))] = fn

    def viewer(self, title, exts, fn):
        """Add a preview for files with these extensions (e.g. ['.mbuilding']) in the Toolkit's Browse tab.
        fn(name, data) -> {"text": str} | {"html": str} | {"table": {"columns": [...], "rows": [[...]]}}"""
        self._m.viewers.append({"plugin": self.id, "title": title, "exts": [e.lower() for e in exts], "fn": fn})

    def action(self, title, fn, exts=None):
        """Add a button for selected files in Browse. fn(names, archive) -> dict (shown to the user)."""
        self._m.actions.append({"plugin": self.id, "title": title, "exts": [e.lower() for e in exts or []], "fn": fn})


class PluginManager:
    def __init__(self, app):
        self.app = app
        self.plugins = {}      # id -> info dict
        self.routes = {}       # (METHOD, id, path) -> fn
        self.viewers = []
        self.actions = []
        self.lock = threading.Lock()
        self.load_lock = threading.RLock()   # loading can start from more than one thread; without this a plugin registers twice
        self._configs = None
        self.copies = {}       # id -> built-in info shadowed by your copy, or your copy shadowed by the built-in
        self.logs = collections.defaultdict(lambda: collections.deque(maxlen=500))
        self.unloaders = collections.defaultdict(list)

    # ---- discovery ------------------------------------------------------------
    def folders(self):
        out = [("builtin", os.path.join(settings.resource_dir(), "plugins"))]
        user = [os.path.join(settings.app_dir(), "plugins"), os.path.join(settings.config_dir(), "plugins")]
        for u in user:
            if os.path.normcase(os.path.abspath(u)) != os.path.normcase(os.path.abspath(out[0][1])):
                out.append(("user", u))
        os.makedirs(user[-1], exist_ok=True)
        return out

    def discover(self):
        with self.load_lock:
            self._discover()

    def _discover(self):
        found, copies = {}, {}
        for kind, base in self.folders():
            if not os.path.isdir(base):
                continue
            for d in sorted(os.listdir(base)):
                folder = os.path.join(base, d)
                mf = os.path.join(folder, "plugin.json")
                if not os.path.isfile(mf):
                    continue
                try:
                    with open(mf, encoding="utf-8") as f:
                        m = json.load(f)
                    pid = m.get("id") or d
                    if not ID_RX.match(pid):
                        raise ValueError("bad plugin id %r" % pid)
                    entry = m.get("entry", "plugin.py")
                    if "/" in entry or "\\" in entry or not entry.endswith(".py"):
                        raise ValueError("bad entry file")
                    inj = m.get("inject") or {}
                    if not isinstance(inj, dict):
                        raise ValueError('inject must be an object like {"textures": "inject.js"}')
                    info = {"id": pid, "name": m.get("name", pid), "version": str(m.get("version", "")),
                            "author": m.get("author", ""), "description": m.get("description", ""),
                            "entry": entry, "page": m.get("page"), "folder": folder,
                            "builtin": kind == "builtin", "default_enabled": kind == "builtin" and bool(m.get("default_enabled", True)),  # added plugins always start off
                            "warning": m.get("warning", ""), "status": "off", "error": None,
                            "inject": {str(k): str(v) for k, v in inj.items()},
                            "tool": _tool(m.get("tool"), m.get("name", pid), m.get("description", ""))}
                except Exception as ex:
                    info = {"id": d, "name": d, "folder": folder, "builtin": kind == "builtin", "status": "error",
                            "error": "plugin.json: %s" % ex, "version": "", "author": "", "description": "",
                            "page": None, "default_enabled": False, "warning": ""}
                info.setdefault("inject", {})
                pid = info["id"]
                if pid in found:
                    first = found[pid]
                    if first["builtin"] and not info["builtin"]:
                        # your copy of a built-in plugin: used instead of it once you switch it on
                        info["overrides"] = True
                        if self.copy_active(pid):
                            found[pid], copies[pid] = info, first
                        else:
                            copies[pid] = info
                    continue
                found[pid] = info
        old = self.plugins
        for pid, info in found.items():
            if pid in old and old[pid]["status"] in ("on", "error") and old[pid].get("loaded") \
                    and old[pid].get("folder") == info.get("folder"):
                info.update({k: old[pid][k] for k in ("status", "error", "loaded")})
        self.plugins = found
        self.copies = copies
        return found

    @staticmethod
    def copy_active(pid):
        return bool(settings.load().get("plugin_copies", {}).get(pid))

    def use_copy(self, pid, on):
        """Use your copy of a built-in plugin (on) or go back to the built-in (off)."""
        state = dict(settings.load().get("plugin_copies", {}))
        state[pid] = bool(on)
        settings.update(plugin_copies=state)
        if pid in self.plugins:
            self.unload(pid)
        self.discover()
        if self.enabled(pid):
            self.load(pid)
        return self.plugins.get(pid)

    def enabled(self, pid):
        info = self.plugins[pid]
        s = settings.load()
        if info.get("overrides"):
            return self.copy_active(pid)
        if not info["builtin"]:
            return bool(s.get("plugins_user", {}).get(pid, False))   # added plugins: only after you say so
        return s.get("plugins", {}).get(pid, info["default_enabled"])

    # ---- loading --------------------------------------------------------------
    def load_enabled(self):
        with self.load_lock:
            self.discover()
            for pid in list(self.plugins):
                if self.enabled(pid) and self.plugins[pid]["status"] != "on":
                    self.load(pid)

    def load(self, pid):
        with self.load_lock:
            return self._load(pid)

    def _load(self, pid):
        info = self.plugins[pid]
        if info.get("error") and not info.get("entry"):
            return info
        self.unload(pid)
        try:
            path = os.path.join(info["folder"], info["entry"])
            if not info["builtin"]:
                # edits can keep the same size within the same second, which fools Python's .pyc check
                for root, dirs, _ in os.walk(info["folder"]):
                    if "__pycache__" in dirs:
                        shutil.rmtree(os.path.join(root, "__pycache__"), ignore_errors=True)
                        dirs.remove("__pycache__")
                importlib.invalidate_caches()
            # loaded as a package, so a plugin can have more files: "from . import helpers"
            spec = importlib.util.spec_from_file_location(self.modname(pid), path,
                                                          submodule_search_locations=[info["folder"]])
            mod = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = mod
            spec.loader.exec_module(mod)
            if not hasattr(mod, "register"):
                raise RuntimeError("plugin.py has no register(api) function")
            mod.register(PluginAPI(self, info))
            info.update(status="on", error=None, trace=None, loaded=True)
            print("Plugin loaded: %s %s" % (info["name"], info["version"]))
        except Exception as ex:
            self.unload(pid)
            trace = traceback.format_exc()
            info.update(status="error", error="%s: %s" % (type(ex).__name__, ex), trace=trace, loaded=False)
            self.logs[pid].append(trace)
            print("Plugin %s failed to load:" % info["name"])
            print(trace)
        return info

    @staticmethod
    def modname(pid):
        return "dtplugin_" + pid.replace("-", "_")

    def unload(self, pid):
        with self.load_lock:
            self._unload(pid)

    def _unload(self, pid):
        for fn in self.unloaders.pop(pid, []):
            try:
                fn()
            except Exception:
                self.logs[pid].append(traceback.format_exc())
        name = self.modname(pid)
        for k in [k for k in sys.modules if k == name or k.startswith(name + ".")]:
            del sys.modules[k]
        self.routes = {k: v for k, v in self.routes.items() if k[1] != pid}
        self.viewers = [v for v in self.viewers if v["plugin"] != pid]
        self.actions = [a for a in self.actions if a["plugin"] != pid]
        if pid in self.plugins:
            self.plugins[pid].update(status="off", loaded=False)

    def set_enabled(self, pid, on):
        self.discover()
        if pid not in self.plugins:
            raise KeyError("unknown plugin")
        info = self.plugins[pid]
        if info.get("overrides"):
            return self.use_copy(pid, on)
        key = "plugins" if info["builtin"] else "plugins_user"
        state = dict(settings.load().get(key, {}))
        state[pid] = bool(on)
        settings.update(**{key: state})
        return self.load(pid) if on else (self.unload(pid) or self.plugins[pid])

    def listing(self):
        out = []
        for pid, i in sorted(self.plugins.items(), key=lambda kv: (not kv[1]["builtin"], kv[1]["name"].lower())):
            d = {k: i.get(k) for k in ("id", "name", "version", "author", "description", "builtin", "status", "error", "warning", "tool")}
            d.update({"enabled": self.enabled(pid), "page": bool(i.get("page")) and i["status"] == "on",
                      "url": "/plugins/%s/" % pid if i.get("page") else None,
                      "overrides": bool(i.get("overrides")), "has_copy": pid in self.copies,
                      "inject": sorted(i.get("inject") or {}), "folder": i.get("folder")})
            out.append(d)
        return out

    # ---- serving --------------------------------------------------------------
    def handle(self, method, path, arg):
        """Called by the server for /api/plugins/<id>/<path> and /plugins/<id>/<file>."""
        if path.startswith("/api/plugins/"):
            parts = path[len("/api/plugins/"):].split("/", 1)
            pid, sub = parts[0], (parts[1] if len(parts) > 1 else "")
            fn = self.routes.get((method, pid, sub.strip("/")))
            if not fn:
                return None
            if self.plugins.get(pid, {}).get("status") != "on":
                raise RuntimeError("plugin is not enabled")
            return fn(arg)
        if path.startswith("/plugins/") and method == "GET":
            parts = path[len("/plugins/"):].split("/", 1)
            pid, rel = parts[0], (parts[1] if len(parts) > 1 else "")
            info = self.plugins.get(pid)
            if not info or info.get("status") != "on":
                return None
            rel = rel or info.get("page") or "index.html"
            if ".." in rel.split("/") or rel.startswith("/") or "\\" in rel:
                return None
            full = os.path.realpath(os.path.join(info["folder"], *rel.split("/")))
            if not full.startswith(os.path.realpath(info["folder"]) + os.sep) or not os.path.isfile(full):
                return None
            from .server import FileResponse
            import mimetypes
            ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
            if full.endswith(".js"):
                ctype = "text/javascript"
            return FileResponse(full, ctype)
        return None

    def injections(self, app_id):
        """Scripts that enabled plugins add to a tool page (plugin.json "inject": {"textures": "inject.js"})."""
        out = []
        for pid, i in sorted(self.plugins.items()):
            if i.get("status") != "on":
                continue
            inj = i.get("inject") or {}
            f = inj.get(app_id) or inj.get("*")
            if f:
                out.append({"plugin": pid, "url": "/plugins/%s/%s" % (pid, f.lstrip("/"))})
        return out

    def registrations(self, pid):
        return {"routes": sorted("%s /api/plugins/%s/%s" % (m, p, r) for (m, p, r) in self.routes if p == pid),
                "viewers": [{"title": v["title"], "exts": v["exts"]} for v in self.viewers if v["plugin"] == pid],
                "actions": [{"title": a["title"], "exts": a["exts"]} for a in self.actions if a["plugin"] == pid]}

    def views_for(self, name):
        n = name.lower()
        return [{"plugin": v["plugin"], "title": v["title"], "index": i} for i, v in enumerate(self.viewers)
                if not v["exts"] or any(n.endswith(e) for e in v["exts"])]

    def actions_for(self, name):
        n = name.lower()
        return [{"plugin": a["plugin"], "title": a["title"], "index": i} for i, a in enumerate(self.actions)
                if not a["exts"] or any(n.endswith(e) for e in a["exts"])]

    # ---- shared config index ----------------------------------------------------
    def config_index(self):
        with self.lock:
            g = settings.load().get("game")
            if self._configs is None or self._configs.game != g:
                from .configindex import ConfigIndex
                self._configs = ConfigIndex(Archive.shared(g), g)
            return self._configs
