"""
Division Map Reader - browse the streamed map tiles (rogue/sdf_streaming).

Separate app (own window, port 8790). Shows each world's tile grid, what every tile
contains, decodes the field names and file references inside the map data (BVM files),
and can send texture lists to the Texture Viewer or file lists to the main toolkit.

Run:  python map_reader.py      (or "Start Map Reader.bat")
"""
import collections
import hashlib
import json
import os
import re
import threading
import time

from dtcore import settings, streaming, bvm, mapmesh
from dtcore.archive import Archive, Skip, bad_name
from dtcore.server import App, Response

VERSION = "1.4.0"
APP = App("maps", VERSION, "maps.html")
LOCK = threading.Lock()
CACHE = collections.OrderedDict()   # (game, world, tile) -> Archive
REFS = {}                           # (game, world, tile) -> grouped references
MAIN = {"game": None, "archive": None, "unshipped": None}
MESH = {}                           # (game, world) -> (packed bytes, note, map id)
POINTS = {}                         # (game, world, tile) -> sampled object positions
REFJOBS = {}                        # (game, world, tile) -> linked-files scan state
WORLDS = {"game": None, "time": 0, "list": None}
CACHE_TAG = "maps-2"


def _disk_cache(kind, a, world, tile):
    """A file in the settings folder for results that are slow to work out (dots, linked files).
    Keyed by the tile's own index, so a game update makes a fresh one."""
    toc = os.path.join(a.data_dir, "sdf.sdftoc")
    try:
        st = os.stat(toc)
        k = "%s|%d|%d" % (toc, st.st_size, int(st.st_mtime))
    except OSError:
        k = a.data_dir
    key = hashlib.sha1(("%s|%s|%s|%s|%s" % (CACHE_TAG, kind, world, tile, k)).encode()).hexdigest()[:20]
    d = os.path.join(settings.config_dir(), "cache", "maps")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "%s-%s.json" % (kind, key))


def _load_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _save_json(path, data):
    try:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp, path)
    except OSError:
        pass


def game():
    g = APP.refresh_settings().get("game")
    if not g:
        raise RuntimeError("Choose the game folder first.")
    return g


def tile_archive(world, tile):
    g = game()
    key = (g, world, tile)
    with LOCK:
        if key in CACHE:
            CACHE.move_to_end(key)
            return CACHE[key]
    a = streaming.open_tile(g, world, tile)
    with LOCK:
        CACHE[key] = a
        while len(CACHE) > 12:
            CACHE.popitem(last=False)
    return a


def main_archive():
    g = game()
    with LOCK:
        if MAIN["game"] == g:
            return MAIN["archive"]
    a = Archive.shared(g)            # loading the index takes a few seconds: don't hold the lock meanwhile
    with LOCK:
        if MAIN["game"] != g:
            MAIN.update(game=g, archive=a, unshipped=None)
        return MAIN["archive"]


def out_dir():
    return APP.settings.get("out") or os.path.join(settings.app_dir(), "output")


def ext_of(n):
    b = n.rsplit("/", 1)[-1]
    return b.rsplit(".", 1)[-1].lower() if "." in b else "(none)"


@APP.get("/api/status")
def status(q):
    try:
        g = game()
        if WORLDS["game"] != g or WORLDS["list"] is None or time.time() - WORLDS["time"] > 120:
            WORLDS.update(game=g, list=streaming.worlds(g), time=time.time())
        ws = WORLDS["list"]
    except Exception as ex:
        return {"version": VERSION, "loaded": False, "error": str(ex)}
    if not ws:
        return {"version": VERSION, "loaded": False, "error": "No rogue/sdf_streaming/pc folder in the game folder."}
    return {"version": VERSION, "loaded": True, "game": g, "out": out_dir(), "worlds": ws}


@APP.get("/api/map/tile")
def tile_info(q):
    a = tile_archive(q["world"], q["tile"])
    by = collections.defaultdict(lambda: [0, 0])
    for n in a.names:
        e = a.entry(n)
        by[ext_of(n)][0] += 1
        by[ext_of(n)][1] += e["size"]
    tops = collections.Counter("/".join(n.split("/")[:2]) for n in a.names)
    return {"world": q["world"], "tile": q["tile"], "files": len(a.names),
            "by_ext": sorted([{"ext": k, "count": v[0], "bytes": v[1]} for k, v in by.items()], key=lambda r: -r["count"]),
            "folders": tops.most_common(12), "history": streaming.sdfver(os.path.join(a.data_dir, "sdf.sdfver")),
            "packages": a.sizes}


@APP.get("/api/map/files")
def tile_files(q):
    a = tile_archive(q["world"], q["tile"])
    qq, ext = q.get("q", ""), q.get("ext", "")
    try:
        rx = re.compile(qq, re.I) if qq else None
    except re.error:
        rx = re.compile(re.escape(qq), re.I)
    items = [n for n in a.names if (not ext or ext_of(n) == ext) and (not rx or rx.search(n))]
    off, lim = int(q.get("offset", 0)), min(2000, int(q.get("limit", 500)))
    return {"total": len(items), "items": [{"name": n, "size": a.entry(n)["size"]} for n in items[off:off + lim]]}


def classify(refs):
    main = None
    try:
        main = main_archive()
    except Exception:
        pass
    out = []
    for r in refs:
        low = r.lower().replace("\\", "/")
        out.append({"path": r, "ext": ext_of(low), "in_main": bool(main and low in main.entries), "key": low})
    return out


@APP.get("/api/map/file")
def tile_file(q):
    a = tile_archive(q["world"], q["tile"])
    name = q["name"]
    e = a.entry(name)
    data = a.read(name)
    info = bvm.describe(data)
    info.update({"name": name, "size": e["size"], "compressed": e["csize"]})
    info["references"] = classify(info["references"])
    m = streaming.TILE_RX.match(q["tile"])
    txz = (int(m.group(1)), int(m.group(2))) if m and abs(int(m.group(1))) < 1000 else None
    info["positions"] = mapmesh.world_filter([(round(x, 1), round(z, 1)) for x, _, z in mapmesh.positions(data, 300)], txz)
    return info


def _scan_refs(key, world, tile):
    """Read every file in a tile and collect the paths it names. Runs in its own thread; the
    global tile has about 52,600 files, so this can take a couple of minutes the first time."""
    st = REFJOBS[key]
    try:
        a = tile_archive(world, tile)
        seen = collections.Counter()
        st["total"] = len(a.names)
        for i, n in enumerate(a.names):
            if st.get("cancel"):
                st.update(running=False, error="Stopped.")
                return
            st["read"] = i + 1
            if i % 40 == 0:
                time.sleep(0.002)          # let the rest of the app (map, file lists) answer meanwhile
            try:
                d = a.read(n)
                strings = None
                if d[:4] == b"\xffBVM":
                    try:
                        strings = bvm.parse(d)["strings"]
                    except Exception:
                        strings = None
                for r in bvm.references(d, strings):
                    seen[r.lower().replace("\\", "/")] += 1
            except Exception:
                continue
        main = None
        try:
            main = main_archive()
        except Exception:
            pass
        groups = collections.defaultdict(list)
        for r, c in seen.most_common():
            groups[ext_of(r)].append({"path": r, "uses": c, "in_main": bool(main and r in main.entries)})
        result = {"total": len(seen), "groups": dict(groups)}
        REFS[key] = result
        _save_json(_disk_cache("refs", a, world, tile), result)
        st.update(running=False, done=True)
    except Exception as ex:
        st.update(running=False, error="%s: %s" % (type(ex).__name__, ex))


@APP.post("/api/map/tile_refs")
def tile_refs(b):
    """Every file path referenced by any file in the tile, grouped by type. Answers at once with the
    result if it is known (memory or the disk cache); otherwise starts a background scan and answers
    with its progress. Call again to follow it."""
    world, tile = b["world"], b["tile"]
    key = (game(), world, tile)
    if key in REFS:
        return dict(REFS[key], done=True)
    a = tile_archive(world, tile)
    cached = _load_json(_disk_cache("refs", a, world, tile))
    if cached is not None:
        REFS[key] = cached
        return dict(cached, done=True)
    st = REFJOBS.get(key)
    if b.get("cancel") and st:
        st["cancel"] = True
        return {"done": False, "running": False, "stopped": True}
    if st is None or (not st.get("running") and (st.get("error") or b.get("restart"))):
        st = REFJOBS[key] = {"running": True, "read": 0, "total": len(a.names), "error": None, "started": time.time()}
        threading.Thread(target=_scan_refs, args=(key, world, tile), daemon=True).start()
    if st.get("error"):
        return {"done": False, "running": False, "error": st["error"]}
    el = time.time() - st["started"]
    left = (st["total"] - st["read"]) * el / st["read"] if st["read"] > 50 else None
    return {"done": False, "running": True, "read": st["read"], "files": st["total"], "seconds_left": left}


@APP.post("/api/map/search")
def world_search(b):
    world, qq = b["world"], b.get("q", "")
    if not qq:
        raise ValueError("type something to search for")
    try:
        rx = re.compile(qq, re.I)
    except re.error:
        rx = re.compile(re.escape(qq), re.I)
    g = game()
    tiles = streaming.tiles_of(g, streaming.safe_part(world))

    def job(progress):
        res = {}
        for i, t in enumerate(tiles):
            progress("searching %s (%d / %d)" % (t["id"], i + 1, len(tiles)))
            try:
                a = streaming.open_tile(g, world, t["id"])
                hits = [n for n in a.names if rx.search(n)]
                res[t["id"]] = {"count": len(hits), "examples": hits[:8]}
            except Exception as ex:
                res[t["id"]] = {"count": 0, "error": str(ex)}
        return {"world": world, "query": qq, "tiles": res, "total": sum(r["count"] for r in res.values())}
    return APP.run_job(job)


@APP.get("/api/map/unshipped")
def unshipped(q):
    """Main-index entries stored in packages 3000+ (the sdf-d files: baked maps, cutscenes, big texture mips)."""
    a = main_archive()
    if MAIN["unshipped"] is None:
        c = collections.Counter()
        total = 0
        for n in a.names:
            e = a.entry(n)
            pkg = e["chunks"][0]["pkg"] if e["tag"] == "C" else e["pkg"]
            if pkg >= 3000:
                total += 1
                c["/".join(n.split("/")[:3])] += 1
        MAIN["unshipped"] = {"total": total, "folders": c.most_common(40)}
    return MAIN["unshipped"]


def world_mesh(world):
    g = game()
    key = (g, world)
    if key in MESH:
        return MESH[key]
    main = main_archive()
    note = None
    map_id = mapmesh.map_id_of_world(tile_archive(world, "global"))
    tries = [(world, map_id)]
    if world.startswith("sv_") and world[3:] != world:
        try:
            tries.append((world[3:], mapmesh.map_id_of_world(tile_archive(world[3:], "global"))))
        except Exception:
            pass
    last = "no map mesh found for this world"
    for i, (w, mid) in enumerate(tries):
        name = mid and mapmesh.mesh_name(main, mid)
        if not name:
            continue
        try:
            m = mapmesh.parse(main.read(name))
        except Skip:
            last = "the map mesh for %s could not be read" % w
            continue
        except Exception as ex:
            last = str(ex)
            continue
        if i:
            note = "This world's own map could not be read, so this shows the %s map (same city)." % streaming.WORLD_NAMES.get(w, w).split(" (")[0]
        MESH[key] = (mapmesh.pack(m), note, mid)
        return MESH[key]
    raise RuntimeError(last)


@APP.get("/api/map/mesh")
def map_mesh(q):
    data, note, mid = world_mesh(q["world"])
    h = {"X-Map-Id": mid or ""}
    if note:
        h["X-Map-Note"] = note
    return Response(data, "application/octet-stream", headers=h)


@APP.get("/api/map/tile_points")
def tile_points(q):
    world, tile = q["world"], q["tile"]
    key = (game(), world, tile)
    if key not in POINTS:
        a = tile_archive(world, tile)
        path = _disk_cache("points", a, world, tile)
        cached = _load_json(path)
        if cached is not None:
            POINTS[key] = [tuple(p) for p in cached]
            return {"points": POINTS[key], "count": len(POINTS[key])}
        pts = []
        files = [n for n in a.names if n.endswith((".mbuilding", ".mbucket", ".mgraphobject"))]
        step = max(1, len(files) // 1500)          # a sample is plenty for the dots (at most 8,000 are shown)
        for n in files[::step]:
            try:
                pts += [(round(x, 1), round(z, 1)) for x, _, z in mapmesh.positions(a.read(n), 200)]
            except Exception:
                continue
            if len(pts) > 60000:
                break
        m = streaming.TILE_RX.match(tile)
        txz = (int(m.group(1)), int(m.group(2))) if m and abs(int(m.group(1))) < 1000 else None
        pts = mapmesh.world_filter(pts, txz)
        if len(pts) > 8000:
            pts = pts[::len(pts) // 8000 + 1]
        POINTS[key] = pts
        _save_json(path, pts)
    pts = POINTS[key]
    return {"points": pts, "count": len(pts)}


@APP.post("/api/map/extract")
def extract(b):
    world, tile = b["world"], b["tile"]
    a = tile_archive(world, tile)
    names = [n for n in (b.get("names") or []) if n in a.entries] if b.get("names") is not None else list(a.names)
    dest = os.path.join(out_dir(), "extracted_maps", streaming.safe_part(world), streaming.safe_part(tile))
    return APP.run_job(lambda p: a.extract(names, dest, p))


def preload():
    """At start-up (in the background): list the worlds and prepare the Manhattan map, so the Map
    Reader opens at once. The game index is shared with the other tools, so it is only loaded once."""
    try:
        if not APP.settings.get("game"):
            return
        status({})
        ws = [w["id"] for w in WORLDS["list"] or []]
        if ws:
            world_mesh("nyc_manhattan" if "nyc_manhattan" in ws else ws[0])
    except Exception as ex:
        print("Map Reader: could not prepare the map: %s" % ex)


APP.on_ready = preload


def main():
    APP.serve()


if __name__ == "__main__":
    main()
