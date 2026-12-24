"""
Debug Tracker: one colour-coded feed of what the toolkit did and what the game left behind,
with plain-English notes, crash history, a side-by-side comparison of crashes, and a bug
report players can send.

Same limits as the session reports (see diagnose.py): the game is only watched from outside.
The tracker reads the toolkit's own log, the saved session reports, and files Windows or the
game wrote (crash reports, dumps, the game's settings files). It never reads the game's memory
or network traffic, and never attaches to the running game.

/api/tracker/feed?since=N     feed lines after line N (red / yellow / white, with notes)
/api/tracker/status           game running, mods installed, Play modded phase, game version, outfit progress
/api/tracker/history          every saved session with its setup and outcome
/api/tracker/compare          what the crashed sessions share that the good ones don't
/api/tracker/scan             look for crash reports from the last N days (also games started without mods)
/api/tracker/bugreport?id=    zip: report.md (with the notes) + the session as JSON, home paths removed
/api/tracker/dictionary       every pattern the notes come from
"""
import collections
import glob
import io
import json
import os
import re
import threading
import time
import zipfile

from . import settings, diagnose

# (pattern, level, note, what to do). First match wins. level: error | warn | info
DICTIONARY = [
    # Play modded session
    (r"restore failed", "error", "The toolkit could not put the original game files back.",
     "Press Restore in Texture Studio, or use Verify integrity of game files in Steam."),
    (r"files are restored next time", "warn", "Putting the files back failed this time; the toolkit retries when it starts again.",
     "Open the toolkit again before you start the game."),
    (r"original files restored", "info", "The game folder is back to the way it was before the session.", ""),
    (r"game process ended - waiting", "warn", "The game's process stopped. When started through Steam the game hands over to "
     "Ubisoft Connect and starts again, so the toolkit waits before restoring.", "Nothing to do. If you really closed the game, press Restore now in Pack Manager or Texture Studio, or wait 90 seconds."),
    (r"game started again", "info", "The game came back after the Ubisoft Connect hand-over. Mods stay installed.", ""),
    (r"did not start within", "warn", "The game was not seen running, so the original files were put back.",
     "Start the game within 5 minutes after pressing Play modded, or check that Steam is running."),
    (r"session result: OK", "info", "The session ended normally.", ""),
    (r"session result: Crash found", "error", "Windows or the game left a crash report for this session.",
     "Open the session in Crash history. Try Split test to find which texture caused it."),
    (r"session result: Game froze", "error", "Windows recorded the game as not responding.",
     "Open the session in Crash history. Check whether it also freezes without mods."),
    (r"session result: Closed early", "warn", "The game closed within 90 seconds and left no crash report.",
     "Start it once without mods. If that works, the game may be refusing the changed index file."),
    (r"session result: Toolkit error", "error", "The toolkit itself stopped during the session.", "Send a bug report with this session."),
    (r"session result: Game did not start", "warn", "The game was never seen running.", "Check Steam, then try again."),
    (r"left out by the checks", "warn", "Some textures failed the safety checks and were not installed.", "Open the pack in Texture Studio to see why."),
    (r"crash check: 0 item", "info", "No crash reports were found after the game closed.", ""),
    (r"crash check: \d+ item", "warn", "Crash reports or dumps were found after the game closed.", "See the session in Crash history."),
    (r"installed and verified", "info", "Textures were written and read back to confirm they match.", ""),
    (r"installing \d+ pack", "info", "Play modded started: switched-on packs are being checked and installed in load order.", ""),
    (r"split test", "info", "Only half of the suspect textures are used, to find which one causes a problem.", ""),
    (r"Mods are already installed", "warn", "A previous session's mods are still in the game folder.", "Press Restore first."),
    (r"(The )?game is (already )?running", "warn", "The toolkit never changes files while the game runs.", "Close the game first."),
    (r"Accept the agreement", "warn", "Play modded needs the agreement accepted once.", "Open Texture Studio and accept it."),
    (r"Tick every item", "warn", "The Play modded checklist is not complete.", "Tick every item in the checklist."),
    (r"Switch on at least one", "warn", "No texture pack is switched on.", "Switch a pack on in Pack Manager."),
    (r"went wrong last time|in a session that crashed", "warn", "These textures were in a session that crashed or closed early.",
     "Use Split test, switch them off, or choose Play anyway."),
    # texture checks
    (r"Size is \d+x\d+", "warn", "The new texture is a different size from the game's.", "Export it at exactly the same size."),
    (r"Format is ", "warn", "The new texture uses a different compression format.", "Save it in the same format (for example BC1 or BC3)."),
    (r"mip levels", "warn", "The number of smaller copies (mipmaps) differs from the game's texture.", "Export with mipmaps, same count as the original."),
    (r"see-through", "warn", "The texture would make parts of a model transparent. Not allowed: it could show through walls or cover.", "Keep the alpha the same as the original."),
    (r"Much brighter|very bright pixels", "warn", "The texture is much brighter than the original. Not allowed: glowing gear stands out in fights.", "Tone it down."),
    (r"game's own texture, unchanged", "warn", "The file is an unchanged copy of a game texture. Packs only hold edited textures.", "Edit it first, or leave it out."),
    (r"Cubemaps and arrays", "warn", "This kind of texture can't be replaced.", ""),
    (r"cut short", "error", "The file is incomplete.", "Export it again."),
    # crash evidence (Windows)
    (r"0xc0000005", "error", "Access violation: the game read or wrote memory it should not have. Often a driver or a bad file.", "Try without mods; update the graphics driver."),
    (r"0xe06d7363", "error", "The game threw an error it did not handle.", "Check whether it also happens without mods."),
    (r"0xc0000374", "error", "Heap corruption: the game's memory got damaged.", "Try without mods."),
    (r"0xc0000017|out of memory", "error", "The game ran out of memory.", "Close other programs; lower texture quality."),
    (r"0xc0000409", "error", "The game stopped itself after a safety check failed.", "Try without mods."),
    (r"0x887a0006|DXGI_ERROR_DEVICE_HUNG|device hung", "error", "The graphics card stopped responding (device hung).", "Update the driver; lower settings; try without mods."),
    (r"0x887a0005|device removed", "error", "The graphics driver reset or crashed.", "Update the driver; check GPU temperatures and overclocks."),
    (r"nvwgf2um|nvlddmkm|nvd3dum", "error", "The crash happened inside the NVIDIA graphics driver.", "A replaced texture is a likely cause if it only happens with mods."),
    (r"atidxx|amdxx|aticfx", "error", "The crash happened inside the AMD graphics driver.", "A replaced texture is a likely cause if it only happens with mods."),
    (r"igd10|igd12|igdumd", "error", "The crash happened inside the Intel graphics driver.", "A replaced texture is a likely cause if it only happens with mods."),
    (r"APPHANG|Application Hang|not responding", "error", "Windows recorded the game as frozen.", ""),
    (r"Application Error|APPCRASH|BEX64", "error", "Windows recorded a crash of the game.", ""),
    (r"\.dmp\b|\.mdmp\b", "error", "A crash dump file was written.", "Attach the bug report; the dump itself stays on your PC."),
    # generic
    (r"\b(error|failed|fatal|exception|traceback)\b", "error", "", ""),
    (r"\b(warning|suspect|skipped|refused)\b", "warn", "", ""),
]
_DICT = [(re.compile(p, re.I), lvl, note, fix) for p, lvl, note, fix in DICTIONARY]


def explain(text):
    for rx, lvl, note, fix in _DICT:
        if rx.search(text or ""):
            return lvl, note, fix
    return "info", "", ""


# ------------------------------------------------------------------ the feed
FEED = collections.deque(maxlen=2000)      # dicts with a running number "n"
_N = [0]
_LOCK = threading.Lock()
_SEEN = {"mods_log": 0, "reports": {}, "reports_at": 0}


def _add(when, source, text, session=None, level=None):
    lvl, note, fix = explain(text)
    with _LOCK:
        _N[0] += 1
        FEED.append({"n": _N[0], "time": when, "source": source, "text": text, "level": level or lvl,
                     "note": note, "fix": fix, "session": session})


def _mods_log_path():
    from . import mods
    return os.path.join(mods.mods_dir(), "mods.log")


def _read_mods_log():
    """New lines of the toolkit's mod log (kept on disk across runs)."""
    p = _mods_log_path()
    try:
        size = os.path.getsize(p)
    except OSError:
        return
    start = _SEEN["mods_log"]
    if size < start:
        start = 0
    if start == 0 and size > 200000:
        start = size - 200000         # first look: only the recent part
    with open(p, "rb") as f:
        f.seek(start)
        data = f.read()
    if not data.endswith(b"\n"):            # a line still being written: read it next time
        data = data[:data.rfind(b"\n") + 1]
    _SEEN["mods_log"] = start + len(data)
    lines = data.decode("utf-8", "replace").splitlines()
    for line in lines:
        m = re.match(r"^(\d{4}-\d\d-\d\d) (\d\d:\d\d:\d\d)\s+(.*)$", line.strip())
        if m:
            _add("%s %s" % (m.group(1), m.group(2)), "toolkit", m.group(3))


def _read_reports():
    """Crash evidence and results of saved sessions not shown yet."""
    for r in reversed(diagnose.list_reports()[:20]):
        if r["outcome"] == "running" or _SEEN["reports"].get(r["id"]) == r["outcome"]:
            continue
        _SEEN["reports"][r["id"]] = r["outcome"]
        try:
            d = diagnose.load_report(r["id"])
        except Exception:
            continue
        for e in d.get("evidence", []):
            bits = [e.get("source", "")] + ["%s %s" % (k, e[k]) for k in ("event", "module", "code", "meaning") if e.get(k)]
            if e.get("path"):
                bits.append(os.path.basename(e["path"]))
            _add(d.get("ended") or d["started"], "crash", diagnose._redact(" · ".join(b for b in bits if b)), r["id"],
                 "error" if e.get("kind") in ("crash", "hang", "dump") else None)


def refresh():
    try:
        _read_mods_log()
    except Exception as ex:
        _add(time.strftime("%Y-%m-%d %H:%M:%S"), "tracker", "could not read the toolkit log: %s" % ex)
    try:
        if time.time() - _SEEN["reports_at"] > 10:      # session files change rarely: look every 10 s
            _SEEN["reports_at"] = time.time()
            _read_reports()
    except Exception as ex:
        _add(time.strftime("%Y-%m-%d %H:%M:%S"), "tracker", "could not read session reports: %s" % ex)


def feed(since=0):
    refresh()
    with _LOCK:
        items = [x for x in FEED if x["n"] > since]
    return {"items": items[-800:], "last": _N[0]}


# ------------------------------------------------------------------ status and setup
def _mygames():
    return diagnose._folders(settings.load().get("game")).get("mygames", [])


def game_version():
    for d in _mygames():
        try:
            with open(os.path.join(d, "persistent_settings.cfg"), encoding="utf-8", errors="replace") as f:
                m = re.search(r'LastStoredGameVersion\s+"([^"]+)"', f.read())
            if m:
                return m.group(1)
        except OSError:
            continue
    return None


def outfit_progress():
    try:
        with open(os.path.join(settings.config_dir(), "wardrobe.json"), encoding="utf-8") as f:
            owned = len((json.load(f) or {}).get("owned", []))
    except Exception:
        owned = 0
    total = None
    for p in glob.glob(os.path.join(settings.config_dir(), "cache", "outfits-*.json")):
        try:
            with open(p, encoding="utf-8") as f:
                total = len(json.load(f).get("items", []))
            break
        except Exception:
            continue
    return {"owned": owned, "total": total}


def setup():
    """What a session runs with: recorded in every session report so a crash can be recreated."""
    from . import mods
    s = settings.load()
    packs = []
    for pid in s.get("mod_packs_enabled", []):
        try:
            m = mods.load_pack(pid)
            packs.append({"id": pid, "name": m.get("name", pid), "textures": len(m.get("textures", []))})
        except Exception:
            packs.append({"id": pid, "name": pid, "textures": None})
    return {"game_version": game_version(), "toolkit": diagnose._toolkit_version(), "language": s.get("lang") or "en",
            "load_order": packs}


def status():
    from . import mods
    st = mods.load_state()
    return {"game_running": mods.game_running(), "mods_installed": bool(st.get("installed")),
            "phase": mods.SESSION.get("phase"), "message": mods.SESSION.get("message"),
            "setup": setup(), "outfits": outfit_progress()}


# ------------------------------------------------------------------ history and comparison
def history():
    out = []
    for r in diagnose.list_reports():
        try:
            d = diagnose.load_report(r["id"])
        except Exception:
            continue
        out.append({"id": d["id"], "started": d["started"], "outcome": d["outcome"], "label": r["label"],
                    "seconds": (d.get("game") or {}).get("seconds"), "textures": len(d.get("textures", [])),
                    "packs": d.get("packs", []), "setup": d.get("setup") or {}, "hints": d.get("hints", []),
                    "evidence": len(d.get("evidence", [])), "bad": d["outcome"] in diagnose.BAD})
    return out


def compare():
    """What every crashed session had in common, and whether good sessions had it too."""
    bad, good = [], []
    for r in diagnose.list_reports():
        try:
            d = diagnose.load_report(r["id"])
        except Exception:
            continue
        if d["outcome"] in diagnose.BAD:
            bad.append(d)
        elif d["outcome"] == "ok":
            good.append(d)
    def features(d):
        f = set()
        for t in d.get("textures", []):
            f.add(("texture", t["target"]))
        for p in d.get("packs", []):
            f.add(("pack", p))
        su = d.get("setup") or {}
        if su.get("game_version"):
            f.add(("game version", su["game_version"]))
        if d.get("toolkit"):
            f.add(("toolkit", d["toolkit"]))
        for e in d.get("evidence", []):
            if e.get("module"):
                f.add(("crash module", e["module"]))
            if e.get("code"):
                f.add(("crash code", e["code"]))
        return f
    if not bad:
        return {"bad": 0, "good": len(good), "shared": [], "note": "No crashed or early-closed sessions yet."}
    fb = [features(d) for d in bad]
    fg = [features(d) for d in good]
    counts = collections.Counter(x for f in fb for x in f)
    rows = []
    for (kind, val), n in counts.most_common():
        if n < 2 and len(bad) > 1:
            continue
        in_good = sum(1 for f in fg if (kind, val) in f)
        rows.append({"kind": kind, "value": val, "in_bad": n, "in_good": in_good,
                     "verdict": "only in crashes" if in_good == 0 else "also in good sessions"})
    rows.sort(key=lambda r: (r["in_good"] > 0, -r["in_bad"], r["kind"]))
    return {"bad": len(bad), "good": len(good), "shared": rows[:200], "likely": diagnose.likely_causes()}


def scan(days=7):
    """Crash reports from the last few days, also from games started without mods."""
    days = max(1, min(30, int(days)))
    now = time.time()
    ev = diagnose.collect_evidence(now - days * 86400, now, settings.load().get("game"))
    for e in ev:
        bits = [e.get("source", "")] + ["%s %s" % (k, e[k]) for k in ("event", "module", "code", "meaning") if e.get(k)]
        if e.get("path"):
            bits.append(os.path.basename(e["path"]))
        _add(e.get("time") or time.strftime("%Y-%m-%d %H:%M:%S"), "scan", diagnose._redact(" · ".join(b for b in bits if b)),
             None, "error" if e.get("kind") in ("crash", "hang", "dump") else None)
    return {"found": len(ev), "items": [{k: (diagnose._redact(v) if isinstance(v, str) else v) for k, v in e.items() if k != "lines"} for e in ev]}


# ------------------------------------------------------------------ bug report
def bug_report(rid=None, user_note=""):
    """A zip a player can attach on Nexus: report.md with plain-English notes, the session JSON
    and the recent feed. Home folder and user name are removed. No game files, no textures."""
    refresh()
    L = ["# Division Toolkit bug report", "", "Created: %s" % time.strftime("%Y-%m-%d %H:%M:%S"), ""]
    if user_note:
        L += ["## What happened (from the player)", "", user_note.strip()[:4000], ""]
    su = setup()
    L += ["## Setup", "", "- Toolkit: %s" % (su["toolkit"] or "?"), "- Game version: %s" % (su["game_version"] or "unknown"),
          "- Language: %s" % su["language"],
          "- Load order: %s" % (", ".join("%s (%s)" % (p["name"], p["textures"]) for p in su["load_order"]) or "no packs switched on"), ""]
    files = {}
    if rid:
        d = diagnose.load_report(rid)
        L.append(diagnose.report_text(d))
        L.append("")
        notes = []
        for s in d.get("steps", []):
            lvl, note, fix = explain(s["step"])
            if note and lvl != "info":
                notes.append("- **%s**: %s%s" % (s["step"], note, (" " + fix) if fix else ""))
        for e in d.get("evidence", []):
            for k in ("code", "module"):
                lvl, note, fix = explain(e.get(k) or "")
                if note:
                    notes.append("- **%s**: %s%s" % (e[k], note, (" " + fix) if fix else ""))
        if notes:
            L += ["## What the messages mean", ""] + list(dict.fromkeys(notes)) + [""]
        files["session-%s.json" % rid] = diagnose._redact(json.dumps(d, indent=1))
    with _LOCK:
        recent = list(FEED)[-150:]
    L += ["## Recent toolkit activity", "", "```"]
    for x in recent:
        L.append("%s  %-5s %s" % (x["time"], {"error": "ERROR", "warn": "WARN"}.get(x["level"], ""), x["text"]))
    L += ["```", ""]
    text = diagnose._redact("\n".join(L))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("report.md", text)
        for n, v in files.items():
            z.writestr(n, v)
    name = "DivisionToolkit-bugreport-%s.zip" % (rid or time.strftime("%Y%m%d-%H%M%S"))
    return name, buf.getvalue(), text


# ------------------------------------------------------------------ HTTP
class Handler:
    def handle(self, method, path, arg):
        if not path.startswith("/api/tracker/"):
            return None
        from .server import Response
        op = path[len("/api/tracker/"):]
        try:
            if op == "feed":
                return feed(int(arg.get("since") or 0))
            if op == "status":
                return status()
            if op == "history":
                return {"items": history()}
            if op == "compare":
                return compare()
            if op == "scan":
                return scan(arg.get("days") or 7)
            if op == "dictionary":
                return {"items": [{"pattern": p, "level": l, "note": n, "fix": f} for p, l, n, f in DICTIONARY if n]}
            if op == "bugreport":
                name, data, text = bug_report(arg.get("id") or None, arg.get("note") or "")
                if arg.get("as") == "text":
                    return Response(text.encode("utf-8"), "text/plain; charset=utf-8")
                return Response(data, "application/zip", headers={"Content-Disposition": 'attachment; filename="%s"' % name})
        except (ValueError, OSError) as ex:
            return Response({"error": str(ex)}, code=400)
        return None
