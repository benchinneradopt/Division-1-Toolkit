"""
Snowdrop archive reader (sdf.sdftoc + sdf-*.sdfdata), The Division 1, TOC version 22.

Read-only. Works for the main archive (rogue/sdf/pc/data) and for every map tile
archive under rogue/sdf_streaming/pc/<world>/<tile>/data.

Entry kinds in the TOC tree:
  'B'  normal file: one chunk (size, optional compressed size, offset, package)
  'C'  texture: an index into the DDS header table stored at the end of sdf.sdftoc,
       then two chunks (top mips, small-mip tail). read() rebuilds a normal .dds file.
"""
import bisect
import collections
import math
import os
import re
import struct
import threading
import zlib

from . import textures

PAGE = 0x10000
WIN_BAD = re.compile(r'[<>:"\\|?*\x00-\x1f]')


class Skip(Exception):
    """An entry this toolkit deliberately does not read."""


def _num(buf, p, n):
    return int.from_bytes(buf[p:p + n], "little"), p + n


_SHARED = {}
_SHARED_LOCK = threading.Lock()


class Archive:
    """Read-only access to one Snowdrop archive folder (the folder holding sdf.sdftoc)."""

    @classmethod
    def shared(cls, game):
        """One main-archive index per game folder, shared by every app in this process."""
        key = os.path.normcase(os.path.abspath(game))
        with _SHARED_LOCK:
            a = _SHARED.get(key)
            if a is None:
                a = _SHARED[key] = cls.for_game(game)
            return a

    def __init__(self, data_dir, label="main", toc_bytes=None, overrides=None):
        """toc_bytes: parse this TOC instead of data_dir/sdf.sdftoc (used to check a TOC before it is
        written). overrides: {package file name: path} for packages that live somewhere else."""
        self.data_dir = data_dir
        self.label = label
        self.overrides = dict(overrides or {})
        if toc_bytes is None:
            toc = os.path.join(data_dir, "sdf.sdftoc")
            if not os.path.exists(toc):
                raise FileNotFoundError("No sdf.sdftoc in %s" % data_dir)
            with open(toc, "rb") as f:
                d = f.read()
        else:
            d = bytes(toc_bytes)
        magic, ver, size, zsize = struct.unpack_from("<4sIII", d, 0)
        if magic != b"WEST":
            raise ValueError("Not a Snowdrop TOC (magic %r)" % magic)
        self.version = ver
        start = len(d) - 0x30 - zsize
        self.tree = zlib.decompress(d[start:start + zsize])
        if len(self.tree) != size:
            raise ValueError("TOC tree is %d bytes, header says %d" % (len(self.tree), size))
        self.dds_headers = textures.header_table(d, start)
        self.entries = dict(self._walk())
        self.names = sorted(self.entries)
        self.sizes = {}
        for fn in os.listdir(data_dir):
            if fn.endswith(".sdfdata"):
                self.sizes[fn] = os.path.getsize(os.path.join(data_dir, fn))
        for fn, path in self.overrides.items():
            self.sizes[fn] = os.path.getsize(path)

    @classmethod
    def for_game(cls, game):
        d = os.path.join(game, "rogue", "sdf", "pc", "data")
        if not os.path.exists(os.path.join(d, "sdf.sdftoc")):
            raise FileNotFoundError("No sdf.sdftoc in %s - is this the Division install folder?" % d)
        return cls(d, "main")

    # -- tree ------------------------------------------------------------------------
    def _walk(self):
        tree = self.tree
        stack = [(0, b"")]
        while stack:
            pos, name = stack.pop()
            while True:
                b = tree[pos]
                if b == 0:
                    raise ValueError("bad TOC: zero tag at %d" % pos)
                if b < 0x20:
                    name += tree[pos + 1:pos + 1 + b]
                    pos += 1 + b
                elif 0x41 <= b <= 0x5A:
                    yield name.decode("latin-1"), pos
                    break
                else:
                    other = struct.unpack_from("<I", tree, pos + 1)[0]
                    stack.append((other, name))
                    pos += 5

    def _chunk(self, p, with_pages):
        tree = self.tree
        c = tree[p]
        p += 1
        sw, ow, comp = (c & 3) + 1, (c >> 2) & 7, bool(c & 0x20)
        size, p = _num(tree, p, sw)
        csize = None
        if comp:
            csize, p = _num(tree, p, sw)
        off, p = _num(tree, p, ow)
        pkg, p = _num(tree, p, 2)
        pages = None
        if with_pages and comp and size > PAGE:
            n = math.ceil(size / PAGE)
            pages = [tree[p + 2 * i] | tree[p + 2 * i + 1] << 8 for i in range(n)]
            p += 2 * n
        return {"size": size, "csize": csize, "off": off, "pkg": pkg, "pages": pages}, p

    def entry(self, name):
        tree, pos = self.tree, self.entries[name]
        tag = chr(tree[pos])
        flags = tree[pos + 5]
        p = pos + 6
        idx = None
        if flags & 1:
            idx = tree[p]
            p += 1
        if flags & 2:
            idx = tree[p] | tree[p + 1] << 8
            p += 2
        if tag == "C":
            c1, p = self._chunk(p, True)
            p += 4
            c2, p = self._chunk(p, True)
            size = c1["size"] + c2["size"]
            return {"tag": "C", "flags": flags, "header": idx if flags & 3 else None,
                    "size": size, "csize": None, "off": c1["off"], "pkg": c1["pkg"], "chunks": [c1, c2]}
        c, p = self._chunk(p, False)
        c.update({"tag": tag, "flags": flags})
        return c

    @staticmethod
    def package_name(pkg):
        """Package number -> file: 0-999 sdf-a, 1000-1999 sdf-b, 2000-2999 sdf-c, 3000-3999 sdf-d, ..."""
        if pkg >= 26000:
            raise ValueError("package number %d out of range" % pkg)
        return "sdf-%s-%04d.sdfdata" % (chr(ord("a") + pkg // 1000), pkg)

    def _check_chunk(self, ch):
        fn = self.package_name(ch["pkg"])
        have = self.sizes.get(fn)
        if have is None:
            raise ValueError("package missing: %s (try Steam 'Verify integrity')" % fn)
        if ch["off"] + (ch["csize"] or ch["size"]) > have:
            raise ValueError("data runs past end of %s" % fn)
        if ch["csize"] is not None and ch["csize"] > ch["size"]:
            raise ValueError("compressed size larger than file size")
        if ch.get("pages") and sum(v or PAGE for v in ch["pages"]) != ch["csize"]:
            raise ValueError("texture page table does not add up")
        return self.overrides.get(fn) or os.path.join(self.data_dir, fn)

    def check(self, e):
        if e["tag"] == "C":
            if e["header"] is None:
                raise Skip("point-cloud data (format not decoded yet)")
            h = self.dds_headers[e["header"]] if e["header"] < len(self.dds_headers) else None
            if h is None:
                raise ValueError("texture header %d missing from the TOC" % e["header"])
            for ch in e["chunks"]:
                self._check_chunk(ch)
            return None
        if e["tag"] != "B":
            raise Skip("unknown entry type %s" % e["tag"])
        return self._check_chunk(e)

    # -- reading ---------------------------------------------------------------------
    def _raw(self, ch):
        path = self._check_chunk(ch)
        with open(path, "rb") as f:
            f.seek(ch["off"])
            return f.read(ch["csize"] or ch["size"])

    def _inflate(self, raw, size, csize, pages=None):
        if not csize:
            return raw
        out = bytearray()
        pos = 0
        if pages:
            for i, ps in enumerate(pages):
                ps = ps or PAGE
                want = min(PAGE, size - len(out))
                blob = raw[pos:pos + ps]
                pos += ps
                page = _try_zlib(blob, want)
                if page is None:
                    if ps != want:
                        raise ValueError("texture page %d did not decode" % i)
                    page = blob
                out += page
        else:
            while len(out) < size:
                want = min(PAGE, size - len(out))
                chunk = raw[pos:]
                page, used = None, 0
                if len(chunk) >= 2 and chunk[0] & 0x0F == 8 and (chunk[0] << 8 | chunk[1]) % 31 == 0:
                    try:
                        d = zlib.decompressobj()
                        p = d.decompress(chunk, want + 1)
                        if d.eof and len(p) == want:
                            page, used = p, len(chunk) - len(d.unused_data)
                    except zlib.error:
                        page = None
                if page is None:  # page stored raw
                    page = chunk[:want]
                    if len(page) != want:
                        raise ValueError("data ends early (page %d)" % (len(out) // PAGE))
                    used = want
                pos += used
                out += page
        if pos != len(raw):
            raise ValueError("%d unused bytes after last page" % (len(raw) - pos))
        if len(out) != size:
            raise ValueError("decoded %d bytes, expected %d" % (len(out), size))
        return bytes(out)

    def read(self, name):
        e = self.entry(name)
        self.check(e)
        if e["tag"] == "C":
            c1, c2 = e["chunks"]
            d1 = self._inflate(self._raw(c1), c1["size"], c1["csize"], c1["pages"])
            d2 = self._inflate(self._raw(c2), c2["size"], c2["csize"], c2["pages"])
            dds, _ = textures.build_dds(self.dds_headers[e["header"]], d1, d2)
            return dds
        return self._inflate(self._raw(e), e["size"], e["csize"])

    def read_texture(self, name, allow_low_res=True):
        """Like read(), for previews: when a texture's full-size mips are not shipped,
        fall back to its small-mip tail. Returns (dds_bytes, note or None)."""
        e = self.entry(name)
        if e["tag"] == "C" and e["header"] is not None and allow_low_res \
                and self.package_name(e["chunks"][0]["pkg"]) not in self.sizes:
            c2 = e["chunks"][1]
            d2 = self._inflate(self._raw(c2), c2["size"], c2["csize"], c2["pages"])
            dds, info = textures.build_tail_only(self.dds_headers[e["header"]], e["chunks"][0]["size"], d2)
            return dds, "Low-res only: the package with the full-size mips (%s) is missing - try Steam's Verify integrity." % \
                self.package_name(e["chunks"][0]["pkg"])
        return self.read(name), None

    def read_text(self, name):
        return self.read(name).decode("utf-8", errors="replace")

    # -- browsing --------------------------------------------------------------------
    def children(self, prefix):
        """Immediate children of a folder prefix ('' or 'a/b/'). Returns (dirs, files)."""
        names = self.names
        i = bisect.bisect_left(names, prefix)
        dirs, files = [], []
        while i < len(names) and names[i].startswith(prefix):
            rest = names[i][len(prefix):]
            cut = rest.find("/")
            if cut < 0:
                files.append(rest)
                i += 1
            else:
                seg = rest[:cut]
                sub = prefix + seg + "/"
                j = bisect.bisect_left(names, sub + "\uffff")
                dirs.append({"name": seg, "count": j - bisect.bisect_left(names, sub)})
                i = j
        return dirs, files

    def under(self, prefix):
        i = bisect.bisect_left(self.names, prefix)
        out = []
        while i < len(self.names) and self.names[i].startswith(prefix):
            out.append(self.names[i])
            i += 1
        return out

    def search(self, pattern, limit=500, names=None):
        rx = re.compile(pattern, re.IGNORECASE)
        out, total = [], 0
        for n in (self.names if names is None else names):
            if rx.search(n):
                total += 1
                if len(out) < limit:
                    out.append(n)
        return out, total

    def verify(self, decode_pattern=None, progress=None):
        counts = collections.Counter()
        problems = collections.defaultdict(list)
        lower = set()
        todo = []
        for i, n in enumerate(self.names):
            if progress and i % 50000 == 0:
                progress("checking entries %d / %d" % (i, len(self.names)))
            counts["entries"] += 1
            k = n.lower()
            if k in lower:
                problems["two names differ only by upper/lowercase"].append(n)
            lower.add(k)
            if bad_name(n):
                problems["name not allowed on Windows"].append(n)
            try:
                e = self.entry(n)
                self.check(e)
                counts["readable"] += 1
                if e["tag"] == "C":
                    counts["readable textures (rebuilt .dds)"] += 1
                if decode_pattern and re.search(decode_pattern, n, re.IGNORECASE):
                    todo.append(n)
            except Skip as s:
                counts["skipped: " + str(s)] += 1
            except ValueError as ex:
                problems[str(ex).split(":")[0]].append(n)
        decoded = failed = 0
        for i, n in enumerate(todo):
            if progress and i % 1000 == 0:
                progress("decoding %d / %d" % (i, len(todo)))
            try:
                e = self.entry(n)
                data = self.read(n)
                if e["tag"] == "B" and len(data) != e["size"]:
                    raise ValueError("wrong size")
                decoded += 1
            except Exception as ex:
                failed += 1
                problems["decode failed"].append("%s (%s)" % (n, ex))
        return {"counts": dict(counts), "decoded": decoded, "decode_failed": failed,
                "problems": {k: {"count": len(v), "examples": v[:5]} for k, v in problems.items()},
                "toc_version": self.version}

    def extract(self, names, out, progress=None):
        done, skipped, failed = 0, collections.Counter(), []
        for i, n in enumerate(names):
            if progress and i % 200 == 0:
                progress("extracting %d / %d" % (i, len(names)))
            try:
                if bad_name(n):
                    raise ValueError("name not allowed on Windows")
                data = self.read(n)
                dest = os.path.join(out, *n.split("/"))
            except Skip as s:
                skipped[str(s)] += 1
                continue
            except Exception as ex:
                failed.append("%s (%s)" % (n, ex))
                continue
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with open(dest, "wb") as f:
                f.write(data)
            done += 1
        return {"extracted": done, "skipped": dict(skipped), "failed": failed[:50],
                "failed_count": len(failed), "out": out}


def bad_name(n):
    return any(WIN_BAD.search(p) or p != p.rstrip(" .") or p in ("", ".", "..") for p in n.split("/"))


def _try_zlib(blob, want):
    if len(blob) < 2 or blob[0] & 0x0F != 8 or (blob[0] << 8 | blob[1]) % 31:
        return None
    try:
        d = zlib.decompressobj()
        p = d.decompress(blob, want + 1)
        return p if d.eof and len(p) == want else None
    except zlib.error:
        return None
