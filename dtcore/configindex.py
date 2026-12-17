"""
Index of every game config ("rogue/game system data/", ~14,000 text files).

Keeps the raw text of each file plus a light map of every block (type, name, parent,
file, line range, path inside the file). Single files are re-parsed on demand, so the
index stays small. Built once per game folder (about 10-20 seconds), then cached on
disk in the settings folder.
"""
import bisect
import collections
import hashlib
import os
import pickle
import re
import threading
import time

from . import settings
from .archive import Skip
from .juice import parse_juice

GSD = "rogue/game system data/"
TEXT_EXT = re.compile(r"\.(juice|rejuice|fruit|m[a-z]+|xml|txt|csv|json|lua|ini|cfg)$", re.I)
CACHE_VERSION = 2


class ConfigIndex:
    def __init__(self, archive, game):
        self.a = archive
        self.game = game
        self.ready = False
        self.building = False
        self.progress = ""
        self.error = None
        self.lock = threading.Lock()
        self._parsed = collections.OrderedDict()

    # ---- build ------------------------------------------------------------------
    def _cache_path(self):
        toc = os.path.join(self.a.data_dir, "sdf.sdftoc")
        st = os.stat(toc)
        key = hashlib.sha1(("%s|%d|%d|%d" % (toc, st.st_size, int(st.st_mtime), CACHE_VERSION)).encode()).hexdigest()[:16]
        d = os.path.join(settings.config_dir(), "cache")
        os.makedirs(d, exist_ok=True)
        return os.path.join(d, "configs-%s.pickle" % key)

    def ensure(self, progress=None):
        """Build (or load from cache). Safe to call from several threads."""
        with self.lock:
            if self.ready:
                return self
            self.building = True
            try:
                self._build(progress)
                self.ready = True
            except Exception as ex:
                self.error = str(ex)
                raise
            finally:
                self.building = False
        return self

    def _build(self, progress):
        say = progress or (lambda m: None)
        cache = self._cache_path()
        if os.path.exists(cache):
            say("loading cached config index")
            try:
                with open(cache, "rb") as f:
                    d = pickle.load(f)
                if d.get("v") == CACHE_VERSION:
                    self.__dict__.update({k: d[k] for k in ("files", "texts", "blocks", "file_blocks")})
                    self._derive()
                    return
            except Exception:
                pass
        names = [n for n in self.a.under(GSD) if TEXT_EXT.search(n)]
        self.files, self.texts, self.blocks, self.file_blocks = [], [], [], []
        t0 = time.time()
        for i, n in enumerate(names):
            if i % 250 == 0:
                self.progress = "reading configs %d / %d" % (i, len(names))
                say(self.progress)
            try:
                text = self.a.read_text(n)
            except (Skip, ValueError, OSError):
                continue
            fi = len(self.files)
            self.files.append(n)
            self.texts.append(text)
            ids = []
            if n.endswith((".xml", ".txt", ".csv", ".json", ".lua", ".ini", ".cfg")):
                self.file_blocks.append(ids)
                continue
            try:
                root = parse_juice(text)
            except Exception:
                self.file_blocks.append(ids)
                continue
            stack = [(root, "")]
            while stack:
                b, path = stack.pop()
                for c in b.children:
                    label = c.name or c.type
                    p = (path + "/" + label) if path else label
                    bid = len(self.blocks)
                    # (file index, start line, end line, type, name, parent, path, depth)
                    self.blocks.append((fi, c.line, c.end if c.end is not None else c.line, c.type, c.name, c.parent, p, p.count("/")))
                    ids.append(bid)
                    stack.append((c, p))
            self.file_blocks.append(sorted(ids, key=lambda b: self.blocks[b][1]))
        say("indexed %d files, %d blocks in %.0f s" % (len(self.files), len(self.blocks), time.time() - t0))
        try:
            with open(cache + ".tmp", "wb") as f:
                pickle.dump({"v": CACHE_VERSION, "files": self.files, "texts": self.texts, "blocks": self.blocks,
                             "file_blocks": self.file_blocks}, f, protocol=pickle.HIGHEST_PROTOCOL)
            os.replace(cache + ".tmp", cache)
        except OSError:
            pass
        self._derive()

    def _derive(self):
        self.file_index = {n: i for i, n in enumerate(self.files)}
        self.by_name = collections.defaultdict(list)
        self.by_type = collections.defaultdict(list)
        self.children = collections.defaultdict(list)
        for bid, (fi, ln, end, typ, name, parent, path, depth) in enumerate(self.blocks):
            if name:
                self.by_name[name.lower()].append(bid)
            if depth == 0:
                self.by_type[typ].append(bid)
                if parent:
                    self.children[parent.lower()].append(bid)

    # ---- queries ----------------------------------------------------------------
    def describe(self, bid):
        fi, ln, end, typ, name, parent, path, depth = self.blocks[bid]
        return {"id": bid, "file": self.files[fi][len(GSD):], "line": ln + 1, "type": typ, "name": name,
                "parent": parent, "path": path}

    def types(self):
        return sorted(((t, len(v)) for t, v in self.by_type.items()), key=lambda kv: -kv[1])

    def find(self, query, typ=None, limit=300):
        try:
            rx = re.compile(query, re.I) if query else None
        except re.error:
            rx = re.compile(re.escape(query), re.I)
        ids = self.by_type.get(typ, []) if typ else (b for b in range(len(self.blocks)) if self.blocks[b][7] == 0)
        out, total = [], 0
        for b in ids:
            fi, ln, end, t, name, parent, path, depth = self.blocks[b]
            if rx and not (rx.search(name or "") or rx.search(t)):
                continue
            total += 1
            if len(out) < limit:
                out.append(self.describe(b))
        return {"total": total, "items": out}

    def parsed(self, fi):
        if fi in self._parsed:
            self._parsed.move_to_end(fi)
            return self._parsed[fi]
        root = parse_juice(self.texts[fi])
        self._parsed[fi] = root
        while len(self._parsed) > 64:
            self._parsed.popitem(last=False)
        return root

    def block_obj(self, bid):
        fi, ln = self.blocks[bid][0], self.blocks[bid][1]
        for b in self.parsed(fi).walk():
            if b.line == ln and b.type != "root":
                return b
        raise KeyError("block not found")

    def lookup(self, name, typ=None):
        cands = self.by_name.get((name or "").lower(), [])
        top = [b for b in cands if self.blocks[b][7] == 0]
        cands = top or cands
        if typ:
            same = [b for b in cands if self.blocks[b][3] == typ]
            cands = same or cands
        return cands[0] if cands else None

    def resolved(self, bid, max_depth=20):
        """Fields of a block with everything it inherits through ': Parent'."""
        chain, seen = [], set()
        cur = bid
        while cur is not None and cur not in seen and len(chain) < max_depth:
            seen.add(cur)
            chain.append(cur)
            parent = self.blocks[cur][5]
            cur = self.lookup(parent, self.blocks[cur][3]) if parent else None
        merged, order = {}, []
        for b in reversed(chain):
            obj = self.block_obj(b)
            for k, v, ln in obj.fields:
                if k not in merged:
                    order.append(k)
                merged[k] = (v, self.blocks[b][4] or self.blocks[b][3], self.files[self.blocks[b][0]][len(GSD):], ln + 1)
        return {"chain": [self.describe(b) for b in chain],
                "fields": [{"field": k, "value": merged[k][0], "from": merged[k][1], "file": merged[k][2], "line": merged[k][3]}
                           for k in order]}

    def subblocks(self, bid):
        obj = self.block_obj(bid)
        out = []
        for c in obj.children:
            out.append({"type": c.type, "name": c.name, "fields": [[k, v] for k, v, _ in c.fields][:200],
                        "children": len(c.children)})
        return out

    def inheritors(self, name, limit=500):
        return [self.describe(b) for b in self.children.get((name or "").lower(), [])[:limit]]

    def block_at(self, fi, line):
        ids = self.file_blocks[fi]
        best = None
        for b in ids:
            s, e = self.blocks[b][1], self.blocks[b][2]
            if s <= line <= e and (best is None or self.blocks[b][7] > self.blocks[best][7]):
                best = b
        return best

    def field_search(self, field, value=None, limit=500):
        """Where is a field set? field and value are regexes (value optional)."""
        frx = re.compile(r"^\s*(%s)\s+(.*?)\s*$" % field, re.I)
        vrx = re.compile(value, re.I) if value else None
        out, total, values = [], 0, collections.Counter()
        for fi, text in enumerate(self.texts):
            if not self.file_blocks[fi]:
                continue
            for ln, line in enumerate(text.splitlines()):
                m = frx.match(line)
                if not m:
                    continue
                v = m.group(2).strip('"')
                if vrx and not vrx.search(v):
                    continue
                total += 1
                values[v] += 1
                if len(out) < limit:
                    b = self.block_at(fi, ln)
                    out.append({"file": self.files[fi][len(GSD):], "line": ln + 1, "field": m.group(1), "value": v,
                                "block": self.blocks[b][6] if b is not None else "", "block_id": b})
        return {"total": total, "items": out, "values": values.most_common(30)}

    def text_search(self, query, limit=300):
        rx = re.compile(query, re.I)
        out, total = [], 0
        for fi, text in enumerate(self.texts):
            for ln, line in enumerate(text.splitlines()):
                if rx.search(line):
                    total += 1
                    if len(out) < limit:
                        out.append({"file": self.files[fi][len(GSD):], "line": ln + 1, "text": line.strip()[:200]})
        return {"total": total, "items": out}
