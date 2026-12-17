"""
Projects (.dtproject): a modder's own setup, saved as a small JSON file.

Holds only names and notes - never game data - so a project can be shared freely:
pinned files (from any tool), saved searches, notes per file, map tiles, realism recipes,
Format Lab templates and Model Viewer looks (outfits, as item names). Every tool reads and writes the same open project.
Default folder: <settings folder>/projects/. The open project is remembered in settings.
"""
import json
import os
import re
import threading
import time

from . import settings

LOCK = threading.Lock()
KINDS = ("pins", "searches", "tiles")
FIELDS = {"pins": ("tool", "archive", "name", "label"), "searches": ("tool", "query", "label"),
          "tiles": ("world", "tile", "label")}


def projects_dir():
    d = os.path.join(settings.config_dir(), "projects")
    os.makedirs(d, exist_ok=True)
    return d


def blank(name):
    return {"format": "dtproject", "version": 1, "name": name, "description": "", "created": time.strftime("%Y-%m-%d %H:%M"),
            "updated": "", "pins": [], "searches": [], "tiles": [], "notes": {}, "recipes": {}, "templates": {}, "looks": {}}


def safe_filename(name):
    s = re.sub(r"[^\w .\-]", "", name).strip(" .") or "Project"
    return s[:60]


def current_path():
    p = settings.load().get("project")
    if p and os.path.isfile(p):
        return p
    p = os.path.join(projects_dir(), "My project.dtproject")
    if not os.path.exists(p):
        _write(p, blank("My project"))
    settings.update(project=p)
    return p


def _read(path):
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    if d.get("format") != "dtproject":
        raise ValueError("not a Division Toolkit project file")
    base = blank(d.get("name") or "Project")
    base.update(d)
    for k in KINDS:
        if not isinstance(base.get(k), list):
            base[k] = []
    for k in ("notes", "recipes", "templates", "looks"):
        if not isinstance(base.get(k), dict):
            base[k] = {}
    return base


def _write(path, data):
    data["updated"] = time.strftime("%Y-%m-%d %H:%M")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
    os.replace(tmp, path)


def load():
    with LOCK:
        p = current_path()
        d = _read(p)
        d["_path"] = p
        return d


def update(fn):
    """fn(project_dict) changes it in place; saved atomically. Returns the new project."""
    with LOCK:
        p = current_path()
        d = _read(p)
        fn(d)
        d.pop("_path", None)
        _write(p, d)
        d["_path"] = p
        return d


def clean_item(kind, item):
    if kind not in FIELDS:
        raise ValueError("unknown kind")
    out = {}
    for k in FIELDS[kind]:
        v = item.get(k)
        if v is not None:
            if not isinstance(v, str) or len(v) > 600:
                raise ValueError("bad value for %s" % k)
            out[k] = v
    if kind == "pins" and not out.get("name"):
        raise ValueError("a pin needs a file name")
    out["added"] = time.strftime("%Y-%m-%d %H:%M")
    return out


def add(kind, item):
    item = clean_item(kind, item)
    key = tuple(item.get(k) for k in FIELDS[kind][:3])

    def fn(d):
        if not any(tuple(x.get(k) for k in FIELDS[kind][:3]) == key for x in d[kind]):
            d[kind].append(item)
    return update(fn)


def remove(kind, index):
    def fn(d):
        if 0 <= index < len(d[kind]):
            d[kind].pop(index)
    return update(fn)


def set_note(key, text):
    if not isinstance(key, str) or not key or len(key) > 600 or not isinstance(text, str) or len(text) > 20000:
        raise ValueError("bad note")

    def fn(d):
        if text.strip():
            d["notes"][key] = text
        else:
            d["notes"].pop(key, None)
    return update(fn)


def set_named(section, name, value):
    """recipes / templates / looks: name -> JSON object (None deletes)."""
    if section not in ("recipes", "templates", "looks") or not isinstance(name, str) or not name.strip() or len(name) > 80:
        raise ValueError("bad name")
    if value is not None and (not isinstance(value, (dict, list)) or len(json.dumps(value)) > 200000):
        raise ValueError("bad value")

    def fn(d):
        if value is None:
            d[section].pop(name, None)
        else:
            d[section][name] = value
    return update(fn)


def new(name):
    name = (name or "").strip() or "New project"
    p = os.path.join(projects_dir(), safe_filename(name) + ".dtproject")
    i = 2
    while os.path.exists(p):
        p = os.path.join(projects_dir(), "%s %d.dtproject" % (safe_filename(name), i))
        i += 1
    _write(p, blank(name))
    settings.update(project=p)
    return load()


def open_path(path):
    path = os.path.abspath(path)
    _read(path)                       # validates
    settings.update(project=path)
    return load()


def import_data(data):
    """Save a project received as JSON (e.g. an uploaded .dtproject) into the projects folder and open it."""
    if not isinstance(data, dict) or data.get("format") != "dtproject":
        raise ValueError("not a Division Toolkit project file")
    d = blank(str(data.get("name") or "Imported project")[:80])
    for k in KINDS:
        for it in data.get(k) or []:
            try:
                d[k].append(clean_item(k, it))
            except (ValueError, AttributeError):
                pass
    for k in ("notes", "recipes", "templates", "looks"):
        v = data.get(k) or {}
        if isinstance(v, dict):
            d[k] = {str(a)[:600]: b for a, b in list(v.items())[:5000]}
    d["description"] = str(data.get("description") or "")[:4000]
    p = os.path.join(projects_dir(), safe_filename(d["name"]) + ".dtproject")
    i = 2
    while os.path.exists(p):
        p = os.path.join(projects_dir(), "%s %d.dtproject" % (safe_filename(d["name"]), i))
        i += 1
    _write(p, d)
    settings.update(project=p)
    return load()


def listing():
    out = []
    cur = os.path.normcase(current_path())
    for fn in sorted(os.listdir(projects_dir())):
        if fn.endswith(".dtproject"):
            p = os.path.join(projects_dir(), fn)
            try:
                d = _read(p)
                out.append({"path": p, "name": d["name"], "updated": d.get("updated", ""),
                            "pins": len(d["pins"]), "current": os.path.normcase(p) == cur})
            except Exception:
                continue
    return out
