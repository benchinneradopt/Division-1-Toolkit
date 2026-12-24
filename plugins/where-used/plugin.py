"""
Where Used: a reference index of the game files.

Scans files that point to other files (configs, graph objects, materials, layers, decals,
buildings, compound nodes, sequences...) for embedded paths like 'rogue/baked/art/....dds'
and records source -> target. Optionally also scans every map tile. Built once (a few
minutes), cached in the settings folder.
"""
import collections
import hashlib
import os
import pickle
import re
import threading
import time
import urllib.parse

from dtcore import settings, streaming
from dtcore.archive import Skip

REF_RX = re.compile(rb"(?:rogue|modules)/[A-Za-z0-9_\-/\[\]\(\)\. &+,']{2,200}?\.(?:dds|mmb|mmaterial|mphys|mgraphobject|mbuilding|"
                    rb"mshader|mshadergraph|fanim|anim|mcompoundnode|mpropdecal|wem|bnk|juice|rejuice|mlayer|png|mscript|msequence|"
                    rb"mvar|mcache|ssb|mweapon|mitem|mnpc)(?![A-Za-z0-9])", re.I)
SRC_EXT = (".mgraphobject", ".mmaterial", ".mlayer", ".mpropdecal", ".mbuilding", ".mcompoundnode", ".mshadergraph",
           ".msequence", ".mleveltemplate", ".mscript", ".juice", ".rejuice", ".mvar", ".mnpc", ".mitem", ".mweapon",
           ".mskillscriptgraph", ".mshader")
WORLD_EXT = (".mlayer", ".mpropdecal", ".mbuilding")   # ~4 GB on a full install: only with "world files"
TILE_EXT = (".mbucket", ".mbuilding", ".mgraphobject", ".mcompoundnode", ".mpropdecal", ".mlayer")
MAX_FILE = 16 * 1024 * 1024
VERSION = 2


class RefIndex:
    def __init__(self):
        self.ready = False
        self.lock = threading.Lock()
        self.meta = {}

    def load(self, path):
        with open(path, "rb") as f:
            d = pickle.load(f)
        if d.get("v") != VERSION:
            return False
        self.sources, self.targets, self.uses, self.meta = d["sources"], d["targets"], d["uses"], d["meta"]
        self._derive()
        return True

    def _derive(self):
        self.tid = {t: i for i, t in enumerate(self.targets)}
        self.used_by = collections.defaultdict(list)
        for s, ts in self.uses.items():
            for t in ts:
                self.used_by[t].append(s)
        self.src_id = {}
        for i, (arch, name) in enumerate(self.sources):
            self.src_id.setdefault(name, []).append(i)
        self.ready = True

    def build(self, archive, game, tiles, progress, cache, world=False):
        self.sources, self.targets, self.uses = [], [], {}
        tid = {}

        def add(arch, name, data):
            found = set()
            for m in REF_RX.finditer(data):
                t = m.group(0).decode("latin-1").lower().replace("\\", "/")
                if t != name:
                    found.add(t)
            if not found:
                return
            sid = len(self.sources)
            self.sources.append((arch, name))
            ids = []
            for t in found:
                i = tid.get(t)
                if i is None:
                    i = tid[t] = len(self.targets)
                    self.targets.append(t)
                ids.append(i)
            self.uses[sid] = ids

        names = [n for n in archive.names if n.endswith(SRC_EXT) and (world or not n.endswith(WORLD_EXT))]
        t0 = time.time()
        for k, n in enumerate(names):
            if k % 500 == 0:
                el = time.time() - t0
                eta = " - about %d min left" % max(1, round(el / k * (len(names) - k) / 60)) if k > 2000 else ""
                progress("scanning game files %d / %d (%d%%)%s" % (k, len(names), 100 * k // max(1, len(names)), eta))
            try:
                e = archive.entry(n)
                if e["size"] > MAX_FILE:
                    continue
                add("main", n, archive.read(n))
            except (Skip, ValueError, OSError, KeyError):
                continue
        if tiles:
            for w in streaming.worlds(game):
                for t in w["tiles"]:
                    progress("scanning map tiles: %s/%s" % (w["id"], t["id"]))
                    try:
                        ta = streaming.open_tile(game, w["id"], t["id"])
                    except Exception:
                        continue
                    label = "streaming:%s/%s" % (w["id"], t["id"])
                    for n in ta.names:
                        if n.endswith(TILE_EXT):
                            try:
                                add(label, n, ta.read(n))
                            except (Skip, ValueError, OSError):
                                continue
        self.meta = {"built": time.strftime("%Y-%m-%d %H:%M"), "seconds": round(time.time() - t0), "tiles": bool(tiles), "world": bool(world),
                     "sources": len(self.sources), "targets": len(self.targets),
                     "links": sum(len(v) for v in self.uses.values())}
        with open(cache + ".tmp", "wb") as f:
            pickle.dump({"v": VERSION, "sources": self.sources, "targets": self.targets, "uses": self.uses, "meta": self.meta},
                        f, protocol=pickle.HIGHEST_PROTOCOL)
        os.replace(cache + ".tmp", cache)
        self._derive()


def register(api):
    IDX = {"key": None, "index": RefIndex()}

    def cache_path():
        a = api.archive()
        toc = os.path.join(a.data_dir, "sdf.sdftoc")
        st = os.stat(toc)
        key = hashlib.sha1(("%s|%d|%d" % (toc, st.st_size, int(st.st_mtime))).encode()).hexdigest()[:16]
        d = os.path.join(settings.config_dir(), "cache")
        os.makedirs(d, exist_ok=True)
        return os.path.join(d, "refs-%s.pickle" % key)

    def index():
        p = cache_path()
        if IDX["key"] != p:
            IDX["key"], IDX["index"] = p, RefIndex()
            if os.path.exists(p):
                try:
                    IDX["index"].load(p)
                except Exception:
                    pass
        return IDX["index"]

    def status(q):
        i = index()
        return {"ready": i.ready, "meta": i.meta}

    def build(b):
        tiles, world = bool(b.get("tiles")), bool(b.get("world")) or bool(b.get("tiles"))

        def job(progress):
            i = RefIndex()
            i.build(api.archive(), api.game(), tiles, progress, cache_path(), world)
            IDX["index"] = i
            return i.meta
        return api.job(job)

    def describe(i, sid):
        arch, name = i.sources[sid]
        return {"archive": arch, "name": name}

    def query(q):
        i = index()
        if not i.ready:
            raise RuntimeError("Build the index first.")
        path = (q.get("path") or "").lower().strip()
        out = {"path": path, "used_by": [], "uses": []}
        t = i.tid.get(path)
        if t is not None:
            srcs = i.used_by.get(t, [])
            out["used_by_total"] = len(srcs)
            out["used_by"] = [describe(i, s) for s in srcs[:2000]]
        main = api.archive()
        for sid in i.src_id.get(path, [])[:1]:
            out["uses"] = [{"name": i.targets[x], "exists": i.targets[x] in main.entries} for x in sorted(i.uses[sid], key=lambda x: i.targets[x])]
        return out

    def search(q):
        i = index()
        if not i.ready:
            raise RuntimeError("Build the index first.")
        try:
            rx = re.compile(q.get("q") or "x^", re.I)
        except re.error:
            rx = re.compile(re.escape(q.get("q")), re.I)
        hits = []
        for t, name in enumerate(i.targets):
            if rx.search(name):
                hits.append({"name": name, "used_by": len(i.used_by.get(t, []))})
                if len(hits) >= 400:
                    break
        return {"items": sorted(hits, key=lambda h: -h["used_by"])}

    api.route("GET", "status", status)
    api.route("POST", "build", build)
    api.route("GET", "query", query)
    api.route("GET", "search", search)
    api.action("Where is this used?", lambda names, archive: {"open_url": "/plugins/where-used/?path=" + urllib.parse.quote(names[0])})
