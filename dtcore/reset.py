"""
Reset: wipe what the toolkit has saved on this computer and start fresh with the setup guide.

What it removes lives in two places only:
  - the toolkit's settings folder (config_dir(): settings, caches, page data, downloaded tools,
    reports), and
  - the output folder, but only when the toolkit made that folder itself (exports there are
    copies of game files).
The user's own work (projects and saved looks, texture packs, added plugins and Workshop
drafts) is only removed when they tick it.

It never touches the game folder: any path inside the game folder, or that contains it, is
refused, and so is a drive root or the home folder. While cosmetic mods are installed the
reset is refused too, because the backup of the game's index lives in the settings folder.

The wipe runs at the next start, before anything else opens these files (the app restarts
itself for it), so nothing is locked or half-written.
"""
import json
import os
import shutil
import time

from dtcore import settings

MARKER = ".divisiontoolkit-output"          # put in output folders the toolkit created
PENDING = "reset-pending.json"
RESULT = "reset-result.json"

# the toolkit's own data: always removed
OWN = [
    ("settings.json", "Settings (game and output folders, choices)"),
    ("cache", "Caches (outfit index, map data, config index)"),
    ("audio_cache", "Audio cache"),
    ("appdata", "Page data (saved filters and drafts in the tool pages)"),
    ("appwindows", "Page data of the separate tool windows"),
    ("tools", "Downloaded tools (vgmstream)"),
    ("crashes", "Toolkit error reports"),
    ("plugin-data", "Plugin settings"),
    ("plugins-trash", "Deleted plugins"),
    ("running", "Running-app records"),
    ("mailbox", "Messages between the tools"),
    (os.path.join("mods", "reports"), "Modded session reports"),
    (os.path.join("mods", "backup"), "Backup of the game's index (only kept while mods are installed)"),
    (os.path.join("mods", "state.json"), "Mod state"),
    (os.path.join("mods", "suspects.json"), "Suspect textures list"),
]
# the user's own work: only when ticked
OPTIONAL = {
    "projects": ([("projects", "Projects and saved looks"), ("wardrobe.json", "Wardrobe checklist")], "Projects, saved looks and wardrobe"),
    "packs": ([(os.path.join("mods", "packs"), "Texture packs")], "Texture packs you made"),
    "plugins": ([("plugins", "Plugins you added"), ("workshop", "Workshop drafts")], "Plugins you added and Workshop drafts"),
}


def _size(p):
    if os.path.isfile(p):
        return os.path.getsize(p)
    n = 0
    for root, _, files in os.walk(p):
        for f in files:
            try:
                n += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return n


def _norm(p):
    return os.path.normcase(os.path.realpath(os.path.abspath(p)))


def _inside(child, parent):
    c, p = _norm(child), _norm(parent)
    return c == p or c.startswith(p.rstrip(os.sep) + os.sep)


def is_safe(path, game=None):
    """A folder the reset may remove: not a drive root, not the home folder, not the game, not around it."""
    if not path:
        return False
    p = _norm(path)
    if os.path.dirname(p) == p:                      # drive root or /
        return False
    if p in (_norm(os.path.expanduser("~")), _norm(settings.app_dir())):
        return False
    if game and (_inside(p, game) or _inside(game, p)):
        return False
    return True


def output_is_ours(out):
    """True when the toolkit made the output folder, so its whole content is the toolkit's exports."""
    if not out or not os.path.isdir(out):
        return False
    if os.path.exists(os.path.join(out, MARKER)):
        return True
    return _norm(out) == _norm(os.path.join(settings.app_dir(), "output"))


def mark_output(out):
    """Called when the toolkit creates an output folder (or one that is still empty is chosen)."""
    try:
        new = not os.path.exists(out)
        if new or not os.listdir(out):
            os.makedirs(out, exist_ok=True)
            with open(os.path.join(out, MARKER), "w", encoding="utf-8") as f:
                f.write("This folder was made by the Division Toolkit for its exports. Reset may empty it.\n")
    except OSError:
        pass


def mods_installed():
    try:
        with open(os.path.join(settings.config_dir(), "mods", "state.json"), encoding="utf-8") as f:
            return bool(json.load(f).get("installed"))
    except (OSError, ValueError):
        return False


def plan(opts=None):
    """What a reset with these options would remove. opts: {"output": bool, "projects": bool, ...}"""
    opts = opts or {}
    s = settings.load()
    game, out = s.get("game"), s.get("out")
    cfg = settings.config_dir()
    items, kept = [], []
    for rel, label in OWN:
        p = os.path.join(cfg, rel)
        if os.path.exists(p):
            items.append({"label": label, "path": p, "bytes": _size(p)})
    for key, (parts, title) in OPTIONAL.items():
        for rel, label in parts:
            p = os.path.join(cfg, rel)
            if not os.path.exists(p):
                continue
            if opts.get(key):
                items.append({"label": label, "path": p, "bytes": _size(p), "optional": key})
            else:
                kept.append(label)
    if out and os.path.isdir(out):
        if not opts.get("output", True):
            kept.append("Output folder")
        elif output_is_ours(out) and is_safe(out, game):
            items.append({"label": "Exported and extracted files in the output folder", "path": out,
                          "bytes": _size(out), "empty_only": True, "optional": "output"})
        else:
            kept.append("Output folder (you chose an existing folder, so empty it yourself)")
    blocked = None
    if mods_installed():
        blocked = ("Cosmetic mods are installed right now. Restore the original files in the Texture Studio first: "
                   "the backup of the game's index is part of what a reset removes.")
    items = [x for x in items if is_safe(x["path"], game) or x["path"].startswith(cfg)]
    return {"items": items, "kept": kept, "blocked": blocked, "bytes": sum(x["bytes"] for x in items),
            "game": game, "config_dir": cfg}


def schedule(opts):
    """Ask for a reset at the next start. Returns the plan, or raises if it is blocked."""
    p = plan(opts)
    if p["blocked"]:
        raise RuntimeError(p["blocked"])
    with open(os.path.join(settings.config_dir(), PENDING), "w", encoding="utf-8") as f:
        json.dump({"opts": opts, "time": time.strftime("%Y-%m-%d %H:%M"), "game": p["game"]}, f)
    return p


def _remove(path, empty_only=False, tries=20):
    for i in range(tries):
        try:
            if empty_only:                      # keep the folder (and its marker), remove what is in it
                for name in os.listdir(path):
                    if name == MARKER:
                        continue
                    q = os.path.join(path, name)
                    shutil.rmtree(q) if os.path.isdir(q) and not os.path.islink(q) else os.remove(q)
            elif os.path.isdir(path) and not os.path.islink(path):
                shutil.rmtree(path)
            elif os.path.exists(path):
                os.remove(path)
            return None
        except FileNotFoundError:
            return None
        except OSError as ex:                   # the old window may still be closing
            if i == tries - 1:
                return str(ex)
            time.sleep(0.5)


def run_pending():
    """At start-up, before anything opens the settings folder: do a reset that was asked for."""
    cfg = settings.config_dir()
    pend = os.path.join(cfg, PENDING)
    if not os.path.exists(pend):
        return None
    try:
        with open(pend, encoding="utf-8") as f:
            req = json.load(f)
    except (OSError, ValueError):
        req = {"opts": {}}
    os.remove(pend)
    result = {"time": time.strftime("%Y-%m-%d %H:%M"), "removed": [], "failed": [], "bytes": 0}
    if mods_installed():
        result["failed"].append("Reset skipped: cosmetic mods are installed. Restore the original files first.")
    else:
        p = plan(req.get("opts") or {})
        game = req.get("game") or p["game"]
        for x in p["items"]:
            if not (_inside(x["path"], cfg) or is_safe(x["path"], game)):
                result["failed"].append("%s: refused (not a toolkit folder)" % x["label"])
                continue
            err = _remove(x["path"], x.get("empty_only"))
            if err:
                result["failed"].append("%s: %s" % (x["label"], err))
            else:
                result["removed"].append(x["label"])
                result["bytes"] += x["bytes"]
    with open(os.path.join(cfg, RESULT), "w", encoding="utf-8") as f:
        json.dump(result, f, indent=1)
    return result


def take_result():
    p = os.path.join(settings.config_dir(), RESULT)
    try:
        with open(p, encoding="utf-8") as f:
            r = json.load(f)
        os.remove(p)
        return r
    except (OSError, ValueError):
        return None
