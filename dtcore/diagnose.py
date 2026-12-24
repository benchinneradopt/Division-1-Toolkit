"""
Session reports and crash detection for "Play modded".

Every modded session writes a report: each toolkit step with its time, how long the game
ran, and any crash evidence found afterwards. Textures used in a session that crashed or
closed early are marked "suspect", and the next Play modded asks before using them again.

How the game is watched
  * Only from the outside, and only after it has closed. The toolkit never attaches to the
    game, never reads or changes its memory, and never injects anything.
  * While the game runs, the toolkit only checks whether thedivision.exe is in the process
    list (as before).
  * After it closes, the toolkit reads what Windows and the game left behind:
      - Windows event log: "Application Error" (1000), "Windows Error Reporting" (1001) and
        "Application Hang" (1002) events for thedivision.exe
      - Windows Error Reporting folders (ReportArchive / ReportQueue) and CrashDumps
      - new .dmp / .log / .txt files in the game folder and in Documents\\My Games
      - on Linux (Proton), the same folders inside the game's Proton prefix, and
        ~/steam-365590.log if PROTON_LOG was on
  * Reports never include texture data. Home folder paths are shortened to ~ in the text
    you copy for a bug report.
"""
import glob
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import time

from . import settings

EARLY_EXIT = 90           # a game that closes within this many seconds "closed early"
KEEP_REPORTS = 50
GAME_EXE = "thedivision.exe"
STEAM_APP_ID = 365590

OUTCOMES = {
    "ok": "OK",
    "closed_early": "Closed early",
    "crash": "Crash found",
    "hang": "Game froze",
    "toolkit_error": "Toolkit error",
    "not_started": "Game did not start",
    "running": "Running",
}
BAD = ("crash", "hang", "closed_early")

EXCEPTION_CODES = {
    "0xc0000005": "access violation (read or write to a bad address)",
    "0xc0000409": "fail-fast / stack buffer check",
    "0xc00000fd": "stack overflow",
    "0xc0000374": "heap corruption",
    "0xc000001d": "illegal instruction",
    "0x80000003": "breakpoint / assert",
    "0xe06d7363": "unhandled C++ exception",
    "0xc0000017": "out of memory",
    "0xc0000142": "failed to start (DLL init)",
}
GPU_MODULES = re.compile(r"nvwgf2um|nvlddmkm|nvd3dum|atidxx|amdxx|aticfx|igd10|igd12|igdumd|d3d11\.dll|dxgi\.dll", re.I)
LOG_HINT = re.compile(r"error|fatal|crash|assert|exception|failed|corrupt|invalid|mismatch|signature", re.I)


# ------------------------------------------------------------------ folders
def _dir(*sub):
    d = os.path.join(settings.config_dir(), "mods", *sub)
    os.makedirs(d, exist_ok=True)
    return d


def _db_path():
    return os.path.join(_dir(), "diagnostics.json")


def load_db():
    try:
        with open(_db_path(), encoding="utf-8") as f:
            db = json.load(f)
    except Exception:
        db = {}
    db.setdefault("textures", {})
    db.setdefault("bad_sets", [])
    return db


def save_db(db):
    p = _db_path()
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(db, f, indent=1)
    os.replace(p + ".tmp", p)


def tex_key(target, sha1):
    return "%s@%s" % (target, sha1[:16])


# ------------------------------------------------------------------ the report
def _toolkit_version():
    try:
        from division_toolkit import VERSION
        return VERSION
    except Exception:
        return None


class Report:
    """One Play modded session. Saved to disk after every change, so a toolkit crash keeps it."""

    def __init__(self, packs, how, only=None):
        self.data = {
            "id": time.strftime("%Y%m%d-%H%M%S"),
            "started": time.strftime("%Y-%m-%d %H:%M:%S"),
            "ended": None,
            "outcome": "running",
            "toolkit": _toolkit_version(),
            "system": "%s %s (%s), Python %s" % (platform.system(), platform.release(), platform.machine(),
                                                platform.python_version()),
            "how": how, "packs": list(packs), "only": sorted(only) if only else None,
            "toc_sha1": None, "textures": [], "packages": [],
            "steps": [], "game": {}, "evidence": [], "hints": [], "error": None, "restore": None,
        }
        try:
            from . import tracker
            self.data["setup"] = tracker.setup()     # game version, load order, language: to recreate a crash
        except Exception:
            self.data["setup"] = {}
        self._t0 = time.time()
        self._last = self._t0
        self.save()

    @property
    def id(self):
        return self.data["id"]

    def path(self):
        return os.path.join(_dir("sessions"), self.id + ".json")

    def save(self):
        try:
            with open(self.path() + ".tmp", "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=1)
            os.replace(self.path() + ".tmp", self.path())
        except OSError:
            pass

    def step(self, text, ok=True):
        now = time.time()
        self.data["steps"].append({"t": round(now - self._t0, 2), "took": round(now - self._last, 2),
                                   "step": text, "ok": ok})
        self._last = now
        self.save()

    def last_step(self):
        return self.data["steps"][-1]["step"] if self.data["steps"] else "start"

    def fail(self, ex, tb=None):
        self.data["error"] = {"step": self.last_step(), "type": type(ex).__name__, "message": str(ex),
                              "traceback": tb}
        self.step("%s: %s" % (type(ex).__name__, ex), ok=False)

    def finish(self, outcome=None):
        d = self.data
        if outcome:
            d["outcome"] = outcome
        d["ended"] = time.strftime("%Y-%m-%d %H:%M:%S")
        d["hints"] = hints(d)
        self.save()
        _prune()
        return d


def _prune():
    files = sorted(glob.glob(os.path.join(_dir("sessions"), "*.json")))
    for p in files[:-KEEP_REPORTS]:
        try:
            os.remove(p)
        except OSError:
            pass


def list_reports():
    out = []
    for p in sorted(glob.glob(os.path.join(_dir("sessions"), "*.json")), reverse=True):
        try:
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
        except Exception:
            continue
        out.append({"id": d["id"], "started": d["started"], "outcome": d["outcome"],
                    "label": OUTCOMES.get(d["outcome"], d["outcome"]),
                    "textures": len(d.get("textures", [])), "seconds": d.get("game", {}).get("seconds"),
                    "summary": (d.get("hints") or [""])[0]})
    return out


def load_report(rid):
    if not re.match(r"^\d{8}-\d{6}$", rid or ""):
        raise ValueError("bad report id")
    with open(os.path.join(_dir("sessions"), rid + ".json"), encoding="utf-8") as f:
        return json.load(f)


def mark_interrupted():
    """At start-up: a report still 'running' means the toolkit itself stopped mid-session."""
    for p in glob.glob(os.path.join(_dir("sessions"), "*.json")):
        try:
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
            if d.get("outcome") != "running":
                continue
            d["outcome"] = "toolkit_error"
            d["error"] = d.get("error") or {"step": (d["steps"][-1]["step"] if d["steps"] else "start"),
                                            "type": "Interrupted",
                                            "message": "the toolkit closed during the session (crash, power cut or closed window)",
                                            "traceback": None}
            d["ended"] = d.get("ended") or "unknown"
            d["hints"] = hints(d)
            with open(p, "w", encoding="utf-8") as f:
                json.dump(d, f, indent=1)
        except Exception:
            continue


# ------------------------------------------------------------------ crash evidence (read-only, after the game closed)
def _in_window(path, t_from, t_to):
    try:
        m = os.path.getmtime(path)
    except OSError:
        return False
    return t_from <= m <= t_to


def _tail_lines(path, limit=15):
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - 65536))
            text = f.read().decode("utf-8", "replace")
    except OSError:
        return []
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    hits = [l[:240] for l in lines if LOG_HINT.search(l)][-limit:]
    last = [l[:240] for l in lines[-5:]]
    return hits + [l for l in last if l not in hits]


def _windows_events(since):
    """Application Error / WER / Hang events for the game since a time (epoch)."""
    if os.name != "nt":
        return []
    ms = int(max(60, time.time() - since) * 1000)
    q = ("*[System[(EventID=1000 or EventID=1001 or EventID=1002) and TimeCreated[timediff(@SystemTime) <= %d]]]" % ms)
    try:
        out = subprocess.run(["wevtutil", "qe", "Application", "/q:" + q, "/f:text", "/rd:true", "/c:30"],
                             capture_output=True, text=True, timeout=20, creationflags=0x08000000,
                             errors="replace").stdout
    except Exception as ex:
        return [{"kind": "note", "source": "Windows event log", "text": "could not read: %s" % ex}]
    found = []
    for block in re.split(r"\n(?=Event\[\d+\])", out):
        if GAME_EXE not in block.lower():
            continue
        eid = re.search(r"Event ID:\s*(\d+)", block)
        eid = eid.group(1) if eid else "?"
        when = re.search(r"Date:\s*(\S+)", block)
        fields = {}
        for key, rx in (("module", r"Faulting module name:\s*([^,\r\n]+)"),
                        ("code", r"Exception code:\s*(0x[0-9a-fA-F]+)"),
                        ("offset", r"Fault offset:\s*(0x[0-9a-fA-F]+)"),
                        ("event", r"Event Name:\s*(\S+)")):
            m = re.search(rx, block)
            if m:
                fields[key] = m.group(1).strip()
        kind = {"1000": "crash", "1002": "hang"}.get(eid, "wer")
        if eid == "1001" and fields.get("event", "").upper().startswith("APPHANG"):
            kind = "hang"
        elif eid == "1001" and "CRASH" in fields.get("event", "").upper():
            kind = "crash"
        found.append(dict(fields, kind=kind, source="Windows event log (event %s)" % eid,
                          time=when.group(1) if when else None))
    return found


def _wer_folders(roots, since, until):
    found = []
    for root in roots:
        for sub in ("ReportArchive", "ReportQueue"):
            for d in glob.glob(os.path.join(root, sub, "*")):
                name = os.path.basename(d).lower()
                if GAME_EXE[:-4] not in name or not _in_window(d, since, until):
                    continue
                item = {"kind": "hang" if "apphang" in name else "crash", "source": "Windows Error Reporting",
                        "path": d}
                wer = os.path.join(d, "Report.wer")
                try:
                    with open(wer, "rb") as f:
                        raw = f.read(200000)
                    txt = raw.decode("utf-16", "replace") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("utf-8", "replace")
                    for key, rx in (("event", r"EventType=(.+)"), ("module", r"Sig\[3\]\.Value=(.+)"),
                                    ("code", r"Sig\[6\]\.Value=(.+)"), ("offset", r"Sig\[7\]\.Value=(.+)")):
                        m = re.search(rx, txt)
                        if m:
                            item[key] = m.group(1).strip()
                    if item.get("code") and not item["code"].startswith("0x"):
                        item["code"] = "0x" + item["code"].lower()
                except OSError:
                    pass
                found.append(item)
    return found


def _new_files(folders, since, until, exts=(".dmp", ".mdmp", ".log", ".txt", ".crash", ".err"), depth=3):
    found = []
    for base in folders:
        if not base or not os.path.isdir(base):
            continue
        base = os.path.abspath(base)
        for root, dirs, files in os.walk(base):
            rel = os.path.relpath(root, base)
            lvl = 0 if rel == "." else rel.count(os.sep) + 1
            # never walk into the game's data packages
            dirs[:] = [x for x in dirs if lvl < depth and x.lower() not in ("sdf", "data", "shadercache", "__pycache__")]
            for fn in files:
                if not fn.lower().endswith(exts):
                    continue
                p = os.path.join(root, fn)
                if not _in_window(p, since, until):
                    continue
                item = {"kind": "dump" if fn.lower().endswith((".dmp", ".mdmp")) else "log",
                        "source": "new file", "path": p, "size": os.path.getsize(p)}
                if item["kind"] == "log":
                    item["lines"] = _tail_lines(p)
                found.append(item)
                if len(found) > 40:
                    return found
    return found


def _folders(game):
    """Folders the game (or Windows / Proton) may write crash files and logs to."""
    home = os.path.expanduser("~")
    docs = [os.path.join(home, "Documents"), os.path.join(home, "OneDrive", "Documents")]
    wer, dumps, extra = [], [], []
    if os.name == "nt":
        local = os.environ.get("LOCALAPPDATA") or os.path.join(home, "AppData", "Local")
        progdata = os.environ.get("ProgramData") or r"C:\ProgramData"
        wer = [os.path.join(local, "Microsoft", "Windows", "WER"), os.path.join(progdata, "Microsoft", "Windows", "WER")]
        dumps = [os.path.join(local, "CrashDumps")]
    elif game:
        # Proton prefix: <library>/steamapps/compatdata/365590/pfx/drive_c/users/steamuser
        parts = os.path.abspath(game).split(os.sep)
        if "steamapps" in parts:
            lib = os.sep.join(parts[:parts.index("steamapps") + 1])
            user = os.path.join(lib, "compatdata", str(STEAM_APP_ID), "pfx", "drive_c", "users", "steamuser")
            docs += [os.path.join(user, "Documents"), os.path.join(user, "My Documents")]
            wer = [os.path.join(user, "AppData", "Local", "Microsoft", "Windows", "WER")]
            dumps = [os.path.join(user, "AppData", "Local", "CrashDumps")]
        extra = [os.path.join(home, "steam-%d.log" % STEAM_APP_ID)]
    mygames = []
    for d in docs:
        mygames += glob.glob(os.path.join(d, "My Games", "Tom Clancy*Division*"))
    return {"wer": wer, "dumps": dumps, "game": [game] if game else [], "mygames": mygames, "extra": extra}


def collect_evidence(game_start, game_end, game=None):
    """Everything Windows / Proton / the game left behind between game_start-60 s and now."""
    since, until = game_start - 60, max(game_end, time.time()) + 5
    f = _folders(game)
    ev = []
    ev += _windows_events(since)
    ev += _wer_folders(f["wer"], since, until)
    for item in _new_files(f["dumps"], since, until, exts=(".dmp", ".mdmp"), depth=1):
        if GAME_EXE[:-4] in os.path.basename(item["path"]).lower():
            item.update(kind="crash", source="crash dump")
            ev.append(item)
    ev += _new_files(f["game"] + f["mygames"], since, until)
    for p in f["extra"]:
        if os.path.isfile(p) and _in_window(p, since, until):
            ev.append({"kind": "log", "source": "Proton log", "path": p, "size": os.path.getsize(p),
                       "lines": [l for l in _tail_lines(p, 25) if "err:" in l.lower()][-12:]})
    for e in ev:
        if e.get("code"):
            e["code"] = e["code"].lower()
            e["meaning"] = EXCEPTION_CODES.get(e["code"])
    return ev


def classify(report):
    d = report
    if d.get("error"):
        return "toolkit_error"
    g = d.get("game") or {}
    if not g.get("started"):
        return "not_started"
    kinds = {e["kind"] for e in d.get("evidence", [])}
    if "crash" in kinds:
        return "crash"
    if "hang" in kinds:
        return "hang"
    if "dump" in kinds:
        return "crash"
    if (g.get("seconds") or 0) < EARLY_EXIT:
        return "closed_early"
    return "ok"


def hints(d):
    o = d.get("outcome")
    out = []
    if o == "ok":
        out.append("The game ran for %s with %d modded texture(s) and closed normally."
                   % (_dur(d.get("game", {}).get("seconds")), len(d.get("textures", []))))
    elif o == "toolkit_error":
        e = d.get("error") or {}
        out.append("The toolkit stopped at \"%s\": %s" % (e.get("step"), e.get("message")))
        r = d.get("restore")
        if r is None:
            out.append("Nothing was left changed in the game folder (the install was rolled back).")
        elif r.get("ok"):
            out.append("The original game files were put back.")
        else:
            out.append("Putting the original files back was NOT confirmed: press Restore, or Verify in Steam.")
    elif o == "not_started":
        out.append("The game was not seen running within 5 minutes, so the original files were put back.")
    elif o in ("crash", "hang"):
        e = next((x for x in d.get("evidence", []) if x["kind"] in ("crash", "hang")), {})
        what = "froze" if o == "hang" else "crashed"
        line = "The game %s after %s" % (what, _dur(d.get("game", {}).get("seconds")))
        if e.get("module"):
            line += " in %s" % e["module"]
        if e.get("code"):
            line += " (%s%s)" % (e["code"], ", " + e["meaning"] if e.get("meaning") else "")
        out.append(line + ".")
        mod = e.get("module") or ""
        if GPU_MODULES.search(mod):
            out.append("The crash was in the graphics driver: a replaced texture is a likely cause.")
        elif mod.lower().startswith(GAME_EXE[:-4]):
            out.append("The crash was in the game itself: a replaced texture or the changed index may be the cause.")
        out.append("The textures used are marked Suspect. Use Split test to find which one.")
    elif o == "closed_early":
        out.append("The game closed after %s with no crash report." % _dur(d.get("game", {}).get("seconds")))
        out.append("It may have refused the changed index file. Start it once without mods: "
                   "if that works, the mod route itself is blocked.")
    if o in BAD:
        out.append("Before blaming the mods, check whether it also happens without them.")
    return out


def _dur(s):
    if s is None:
        return "?"
    s = int(s)
    return "%d s" % s if s < 120 else "%d min" % (s // 60)


# ------------------------------------------------------------------ suspects (stop the same crash happening twice)
def record_outcome(report):
    """Update the per-texture good/bad counts after a session."""
    o = report.get("outcome")
    if o not in BAD and o != "ok":
        return
    db = load_db()
    keys = [tex_key(t["target"], t["sha1"]) for t in report.get("textures", [])]
    for t, k in zip(report.get("textures", []), keys):
        r = db["textures"].setdefault(k, {"target": t["target"], "sha1": t["sha1"], "pack": t.get("pack"),
                                          "bad": 0, "good": 0, "last_bad": None, "last_good": None})
        if o == "ok":
            r["good"] += 1
            r["last_good"] = report["id"]
        else:
            r["bad"] += 1
            r["last_bad"] = report["id"]
    if o in BAD:
        db["bad_sets"].append({"id": report["id"], "outcome": o, "keys": sorted(keys)})
        db["bad_sets"] = db["bad_sets"][-30:]
    save_db(db)


def _is_suspect(r):
    return r["bad"] > 0 and (r["last_good"] is None or r["last_good"] < r["last_bad"])


def preflight(planned):
    """planned: list of {target, sha1, pack}. What the next Play modded should warn about."""
    db = load_db()
    keys = {tex_key(p["target"], p["sha1"]): p for p in planned}
    suspects = []
    for k, p in keys.items():
        r = db["textures"].get(k)
        if r and _is_suspect(r):
            suspects.append(dict(p, bad=r["bad"], last_bad=r["last_bad"]))
    suspects.sort(key=lambda x: x["target"])
    same = None
    for s in reversed(db["bad_sets"]):
        if set(s["keys"]) == set(keys):
            same = s
            break
    likely = [x for x in likely_causes(db) if x["key"] in keys]
    # textures already pinned down as the likely cause are left out of the split test
    pinned = {x["target"] for x in likely}
    rest = [s["target"] for s in suspects if s["target"] not in pinned]
    half = len(rest) // 2 or len(rest)
    return {
        "planned": len(keys),
        "suspects": suspects,
        "same_as_bad": same,
        "likely": likely,
        "split": {"a": rest[:half], "b": rest[half:]},
    }


def likely_causes(db=None):
    """A bad session whose textures were all cleared by later good sessions except one."""
    db = db or load_db()
    out = []
    for s in db["bad_sets"]:
        left = [k for k in s["keys"] if k in db["textures"] and _is_suspect(db["textures"][k])]
        if len(left) == 1 and left[0] not in [x["key"] for x in out]:
            r = db["textures"][left[0]]
            out.append({"key": left[0], "target": r["target"], "pack": r.get("pack"), "session": s["id"]})
    return out


def forget(target=None):
    db = load_db()
    if target:
        for k in list(db["textures"]):
            if db["textures"][k]["target"] == target:
                del db["textures"][k]
    else:
        db = {"textures": {}, "bad_sets": []}
    save_db(db)
    return {"ok": True}


# ------------------------------------------------------------------ text for a bug report
def _redact(text):
    home = os.path.expanduser("~")
    user = os.environ.get("USERNAME") or os.environ.get("USER") or ""
    if home and len(home) > 3:
        text = text.replace(home, "~").replace(home.replace("\\", "/"), "~")
    if user and len(user) > 2:
        text = re.sub(re.escape(user), "<user>", text, flags=re.I)
    return text


def report_text(d):
    L = ["## Division Toolkit session report", "",
         "- Toolkit: %s" % (d.get("toolkit") or "?"),
         "- System: %s" % d.get("system"),
         "- Session: %s to %s" % (d.get("started"), d.get("ended")),
         "- Outcome: **%s**" % OUTCOMES.get(d.get("outcome"), d.get("outcome")),
         "- Game ran: %s" % _dur((d.get("game") or {}).get("seconds")),
         "- Textures: %d in %d pack(s)%s" % (len(d.get("textures", [])), len(d.get("packs", [])),
                                             ", split test" if d.get("only") else ""),
         "- sdf.sdftoc (original): %s" % (d.get("toc_sha1") or "?"), ""]
    if d.get("hints"):
        L += ["### What happened", ""] + ["- " + h for h in d["hints"]] + [""]
    L += ["### Steps", "", "```"]
    for s in d.get("steps", []):
        L.append("%7.1fs  %s%s" % (s["t"], "" if s["ok"] else "FAILED ", s["step"]))
    L += ["```", ""]
    if d.get("evidence"):
        L += ["### Crash evidence", ""]
        for e in d["evidence"]:
            bits = [e["source"]] + ["%s: %s" % (k, e[k]) for k in ("event", "module", "code", "offset", "meaning", "path")
                                    if e.get(k)]
            L.append("- " + "; ".join(bits))
            for line in e.get("lines", [])[:12]:
                L.append("    > " + line)
        L.append("")
    if d.get("error") and d["error"].get("traceback"):
        L += ["### Toolkit error", "", "```", d["error"]["traceback"].strip(), "```", ""]
    if d.get("textures"):
        L += ["<details><summary>Textures</summary>", ""]
        L += ["- %s (%s)" % (t["target"], t["sha1"][:10]) for t in d["textures"][:200]]
        L += ["", "</details>"]
    return _redact("\n".join(L))
