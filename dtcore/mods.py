"""
Cosmetic texture mods for The Division (2016): texture packs, checks, install and restore.

What it does
  * A texture pack (.dtpack) holds replacement .dds files for character, gear and weapon
    textures. Nothing else can be replaced: no world, foliage, effects, lighting, UI or HUD.
  * Every replacement is checked: same format, size and mip count as the original, no new
    transparency, not much brighter, no glow/emissive textures. A replacement that fails is
    left out.
  * Mods are only installed for a session started with "Play modded": the toolkit installs
    the packs, starts the game, and puts the original files back when the game closes. If
    that is interrupted (crash, power cut), the toolkit offers to restore on its next start.

How it changes the game folder (rogue/sdf/pc/data)
  * The game's own packages are never changed.
  * New data goes into unused package slots (the 5-byte "dummy" files the game ships, or a
    missing slot), written with the same 56-byte BERG header the game's packages use.
  * sdf.sdftoc is backed up (with its SHA-1), then the index entries of the replaced
    textures are pointed at the new data. Restore copies the backup back and puts the
    "dummy" files back exactly as they were.

What it does not do
  * It does not touch the game's executable, its memory, the anti-cheat or any online check,
    and it never tries to get around one. If the game refuses modified files, that is the end
    of it: restore and play without mods.
"""
import base64
import collections
import datetime
import hashlib
import io
import json
import math
import os
import random
import re
import shutil
import struct
import subprocess
import sys
import threading
import time
import traceback
import zipfile
import zlib

from . import settings, textures, bcn, diagnose
from .archive import Archive, PAGE
from .categories import category

STEAM_APP_ID = 365590
GAME_EXE = "thedivision.exe"
DUMMY = b"dummy"
AGREEMENT_VERSION = 1
AGREEMENT = ("I will only use cosmetic mods for my own view of the game. I will not use this tool to cheat, "
             "to gain an advantage over other players, or to spoil the game for anyone else. I understand that "
             "Ubisoft's rules for The Division do not allow modding and that my account could be banned, "
             "and I use this at my own risk.")
CHECKLIST = [
    ("solo", "I will play solo PvE only."),
    ("nodz", "I will stay out of the Dark Zone, Underground and Survival PvP."),
    ("nogroup", "I will not join groups or matchmaking while mods are on."),
]

ALLOWED = {"characters": "Characters & gear", "weapons": "Weapons"}
BLOCKED_RX = re.compile(r"(_e|_em|_ems|_emissive|_glow|_illum|_lum)\.dds$|emissive|glow|/_test/|_test_|lastlod", re.I)
CHECKABLE = {"BC1", "BC2", "BC3", "BC4", "BC7", "RGBA8", "BGRA8", "BGRX8", "R8"}

MAX_NEW_TRANSPARENT = 0.02    # share of pixels that may become see-through (alpha < 50%)
MAX_LUMA_UP = 0.25            # mean brightness may rise by at most this much (0..1)
MAX_BRIGHT_UP = 0.25          # share of very bright pixels (>= 85%) may rise by at most this much
BRIGHT = 0.85
MAX_PACKAGES = 200
MAX_PACKAGE_BYTES = 1 << 30


class ModError(Exception):
    pass


RELAUNCH_GRACE = 90     # seconds to wait for the game to come back after its process ends (Steam -> Ubisoft Connect)
PREVIEW = {}            # texture name -> (version, dds bytes): the Studio's current version, for the Model Viewer
_PREVIEW_LOCK = threading.Lock()


# ------------------------------------------------------------------ folders and state
def mods_dir(*sub):
    d = os.path.join(settings.config_dir(), "mods", *sub)
    os.makedirs(d, exist_ok=True)
    return d


def state_path():
    return os.path.join(mods_dir(), "state.json")


_STATE_LOCK = threading.RLock()


def load_state():
    p = state_path()
    if os.path.exists(p):
        try:
            with open(p, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"vanilla": None, "installed": None, "history": []}


def save_state(st):
    p = state_path()
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(st, f, indent=1)
    os.replace(p + ".tmp", p)


LOG = collections.deque(maxlen=400)


def log(msg):
    line = "%s  %s" % (time.strftime("%H:%M:%S"), msg)
    LOG.append(line)
    print("Mods: " + msg)
    try:
        with open(os.path.join(mods_dir(), "mods.log"), "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d ") + line + "\n")
    except OSError:
        pass


def sha1_file(path):
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def data_dir(game=None):
    game = game or settings.load().get("game")
    if not game:
        raise ModError("Choose the game folder first.")
    d = os.path.join(game, "rogue", "sdf", "pc", "data")
    if not os.path.isfile(os.path.join(d, "sdf.sdftoc")):
        raise ModError("No sdf.sdftoc in %s" % d)
    return d


# ------------------------------------------------------------------ game process
def game_running():
    """True if The Division is running on this computer (Windows, or Linux with Proton)."""
    try:
        if os.name == "nt":
            flags = 0x08000000  # CREATE_NO_WINDOW
            out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq %s" % GAME_EXE, "/NH", "/FO", "CSV"],
                                 capture_output=True, text=True, timeout=10, creationflags=flags).stdout
            return GAME_EXE in out.lower()
        exe = GAME_EXE.encode()
        for pid in os.listdir("/proc"):
            if not pid.isdigit():
                continue
            try:
                with open("/proc/%s/cmdline" % pid, "rb") as f:
                    argv0 = f.read().split(b"\0")[0].replace(b"\\", b"/").lower()
            except OSError:
                continue
            if argv0 == exe or argv0.endswith(b"/" + exe):
                return True
    except Exception:
        return False
    return False


def launch_steam():
    url = "steam://rungameid/%d" % STEAM_APP_ID
    if os.name == "nt":
        os.startfile(url)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", url])
    else:
        subprocess.Popen(["xdg-open", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# ------------------------------------------------------------------ TOC writing
class TocFile:
    """sdf.sdftoc split into its parts, with the index tree decompressed so entries can be edited.

    Layout (TOC v22): header (WEST, version, tree size, packed size, 0, package count, slot count),
    the TOC's own 48-byte record, a block of bytes we leave alone, the package size table
    (u32 per package), one 48-byte record per package, the DDS header slots (152 bytes each),
    the zlib-packed tree, and a 48-byte trailer."""

    def __init__(self, data):
        self.data = bytes(data)
        magic, self.version, size, zsize, self.zero, self.npk, self.nslots = struct.unpack_from("<4sIIIIII", data, 0)
        if magic != b"WEST":
            raise ModError("not a Snowdrop TOC")
        self.start = len(data) - 0x30 - zsize
        self.rec_off = self.start - 152 * self.nslots - 48 * self.npk
        self.size_off = self.rec_off - 4 * self.npk
        if self.size_off < 28 or data[self.rec_off:self.rec_off + 8] != b"massive\0" \
                or data[self.start - 152 * self.nslots - 48:self.start - 152 * self.nslots - 40] != b"massive\0":
            raise ModError("unexpected TOC layout - this game version is not supported for mods")
        self.head = bytearray(data[:self.start])
        self.trailer = data[-0x30:]
        self.tree = bytearray(zlib.decompress(data[self.start:self.start + zsize]))
        if len(self.tree) != size:
            raise ModError("TOC tree size does not match its header")

    def pkg_size(self, i):
        return struct.unpack_from("<I", self.head, self.size_off + 4 * i)[0]

    def set_pkg_size(self, i, n):
        if n >= 1 << 32:
            raise ModError("package too large")
        struct.pack_into("<I", self.head, self.size_off + 4 * i, n)

    def record(self, i):
        o = self.rec_off + 48 * i
        return bytes(self.head[o:o + 48])

    def build(self):
        z = zlib.compress(bytes(self.tree), 9)
        head = bytearray(self.head)
        struct.pack_into("<I", head, 12, len(z))
        return bytes(head) + z + self.trailer


def chunk_fields(tree, p, with_pages):
    """Where each field of one chunk record sits in the tree (mirrors Archive._chunk)."""
    c = tree[p]
    sw, ow, comp = (c & 3) + 1, (c >> 2) & 7, bool(c & 0x20)
    f = {"pos": p, "sw": sw, "ow": ow, "comp": comp}
    q = p + 1
    f["size_pos"] = q
    f["size"] = int.from_bytes(tree[q:q + sw], "little")
    q += sw
    if comp:
        f["csize_pos"] = q
        q += sw
    f["off_pos"] = q
    q += ow
    f["pkg_pos"] = q
    q += 2
    f["npages"] = math.ceil(f["size"] / PAGE) if (with_pages and comp and f["size"] > PAGE) else 0
    f["pages_pos"] = q
    q += 2 * f["npages"]
    f["end"] = q
    return f


def entry_chunks(arch, name):
    """Chunk field positions for a texture entry: ('C', [c1, c2]) or ('B', [c])."""
    tree, pos = arch.tree, arch.entries[name]
    tag = chr(tree[pos])
    flags = tree[pos + 5]
    p = pos + 6
    if flags & 1:
        p += 1
    if flags & 2:
        p += 2
    if tag == "C":
        c1 = chunk_fields(tree, p, True)
        c2 = chunk_fields(tree, c1["end"] + 4, True)
        return tag, [c1, c2]
    if tag == "B":
        return tag, [chunk_fields(tree, p, False)]
    raise ModError("unsupported entry type %s" % tag)


def pack_data(data, f):
    """Store data the way this chunk record expects. Returns (blob, csize or None, pages or None)."""
    if len(data) != f["size"]:
        raise ModError("data size does not match the original")
    if not f["comp"]:
        return data, None, None
    if f["npages"]:
        blobs, pages = [], []
        for i in range(f["npages"]):
            page = data[i * PAGE:(i + 1) * PAGE]
            z = zlib.compress(page, 9)
            if len(z) < len(page):
                blobs.append(z)
                pages.append(len(z))
            else:                       # stored raw, like the game does
                blobs.append(page)
                pages.append(len(page) if len(page) < PAGE else 0)
        blob = b"".join(blobs)
        return blob, len(blob), pages
    blob = b"".join(zlib.compress(data[i:i + PAGE], 9) for i in range(0, len(data), PAGE))
    if len(blob) >= 256 ** f["sw"]:
        raise ModError("compressed data does not fit the index entry")
    return blob, len(blob), None


def write_fields(tree, f, csize, off, pkg, pages):
    if f["comp"]:
        if csize >= 256 ** f["sw"]:
            raise ModError("compressed size does not fit")
        tree[f["csize_pos"]:f["csize_pos"] + f["sw"]] = csize.to_bytes(f["sw"], "little")
    if off >= 256 ** f["ow"]:
        raise ModError("offset does not fit")
    tree[f["off_pos"]:f["off_pos"] + f["ow"]] = off.to_bytes(f["ow"], "little")
    tree[f["pkg_pos"]:f["pkg_pos"] + 2] = pkg.to_bytes(2, "little")
    if f["npages"]:
        for i, v in enumerate(pages):
            tree[f["pages_pos"] + 2 * i:f["pages_pos"] + 2 * i + 2] = v.to_bytes(2, "little")


# ------------------------------------------------------------------ rules and checks
def texture_header(arch, name):
    """(dds header bytes, chain size) of a texture entry in the main archive."""
    e = arch.entry(name)
    if e["tag"] == "C":
        if e["header"] is None or e["header"] >= len(arch.dds_headers) or not arch.dds_headers[e["header"]]:
            raise ModError("this texture has no DDS header")
        h = arch.dds_headers[e["header"]]
    else:
        h = arch.read(name)[:148]
    info = textures.describe(h)
    return bytes(h[:info["header_size"]]), info


def eligibility(arch, name):
    """Can this texture be replaced? Returns dict(ok, reason, ...)."""
    r = {"name": name, "ok": False}
    if name not in arch.entries:
        r["reason"] = "No such file in the game."
        return r
    if not name.lower().endswith(".dds"):
        r["reason"] = "Only textures (.dds) can be replaced."
        return r
    cat = category(name)
    r["category"] = cat
    if cat not in ALLOWED:
        r["reason"] = "Only character, gear and weapon textures can be replaced (no world, effects, lighting, vehicles or UI)."
        return r
    if BLOCKED_RX.search(name):
        r["reason"] = "Glow, emissive and test textures can't be replaced."
        return r
    try:
        tag, chunks = entry_chunks(arch, name)
        h, info = texture_header(arch, name)
        e = arch.entry(name)
        arch.check(e)
    except Exception as ex:
        r["reason"] = "Can't be replaced: %s" % ex
        return r
    fmt = bcn.fmt_of(info)
    r.update(format=fmt or info["format"], width=info["width"], height=info["height"], mips=info["mips"],
             role="normal" if re.search(r"_n\.dds$", name, re.I) else "color", header=base64.b64encode(h).decode())
    if fmt not in CHECKABLE:
        r["reason"] = "Format %s isn't supported for replacement yet." % (fmt or info["format"])
        return r
    if info["layers"] != 1 or info["depth"] != 1:
        r["reason"] = "Cubemaps, arrays and volume textures can't be replaced."
        return r
    chain = sum(s for _, _, s in textures.mip_sizes(info))
    if tag == "C" and chunks[0]["size"] + chunks[1]["size"] != chain:
        r["reason"] = "This texture's data layout isn't supported for replacement."
        return r
    if tag == "B" and chunks[0]["size"] != len(h) + chain:
        r["reason"] = "This texture's data layout isn't supported for replacement."
        return r
    if any(c["ow"] == 0 for c in chunks):
        r["reason"] = "This texture's index entry can't point at new data."
        return r
    r["ok"] = True
    r["reason"] = ""
    return r


def _levels(info, fmt):
    w, h = info["width"], info["height"]
    off = 0
    for k in range(info["mips"]):
        if fmt in bcn.BLOCK_BYTES:
            bw, bh = max(1, (w + 3) // 4), max(1, (h + 3) // 4)
            size = bw * bh * bcn.BLOCK_BYTES[fmt]
        else:
            bw, bh = max(1, (w + 3) // 4), max(1, (h + 3) // 4)
            size = w * h * bcn.PIXEL_BYTES[fmt]
        yield k, w, h, bw, bh, off, size
        off += size
        w, h = max(1, w // 2), max(1, h // 2)


def _sample_pixels(fmt, data, lvl, blocks):
    k, w, h, bw, bh, off, size = lvl
    out = []
    for b in blocks:
        bx, by = b % bw, b // bw
        if fmt in bcn.BLOCK_BYTES:
            px = bcn.decode_block(fmt, data, off + b * bcn.BLOCK_BYTES[fmt])
            for i, p in enumerate(px):
                if bx * 4 + (i & 3) < w and by * 4 + (i >> 2) < h:
                    out.append(p)
        else:
            pb = bcn.PIXEL_BYTES[fmt]
            for i in range(16):
                x, y = bx * 4 + (i & 3), by * 4 + (i >> 2)
                if x < w and y < h:
                    out.append(bcn.decode_pixel(fmt, data, off + (y * w + x) * pb))
    return out


def _stats(px, alpha):
    n = len(px) or 1
    lum = [(0.2126 * p[0] + 0.7152 * p[1] + 0.0722 * p[2]) / 255 for p in px]
    return {"transparent": (sum(1 for p in px if p[3] < 128) / n) if alpha else 0.0,
            "luma": sum(lum) / n, "bright": sum(1 for v in lum if v >= BRIGHT) / n}


def check_replacement(arch, name, dds):
    """Check a replacement .dds against the original. Returns a report dict with ok and problems."""
    el = eligibility(arch, name)
    rep = {"target": name, "ok": False, "problems": [], "notes": [], "levels": []}
    if not el["ok"]:
        rep["problems"].append(el["reason"])
        return rep
    h, info = texture_header(arch, name)
    if dds[:4] != b"DDS ":
        rep["problems"].append("Not a .dds file.")
        return rep
    try:
        ninfo = textures.describe(dds[:148])
    except Exception as ex:
        rep["problems"].append("Can't read the .dds header: %s" % ex)
        return rep
    fmt = bcn.fmt_of(info)
    nfmt = bcn.fmt_of(ninfo)
    if (ninfo["width"], ninfo["height"]) != (info["width"], info["height"]):
        rep["problems"].append("Size is %dx%d, the game's texture is %dx%d." % (ninfo["width"], ninfo["height"], info["width"], info["height"]))
    if nfmt != fmt:
        rep["problems"].append("Format is %s, the game's texture is %s." % (nfmt or ninfo["format"], fmt))
    if ninfo["mips"] != info["mips"]:
        rep["problems"].append("%d mip levels, the game's texture has %d." % (ninfo["mips"], info["mips"]))
    if ninfo["layers"] != 1:
        rep["problems"].append("Cubemaps and arrays can't be used.")
    chain = sum(s for _, _, s in textures.mip_sizes(info))
    hs = ninfo["header_size"]
    if len(dds) - hs < chain:
        rep["problems"].append("The file is cut short (%d bytes of texture data, %d needed)." % (len(dds) - hs, chain))
    if rep["problems"]:
        return rep
    new = dds[hs:hs + chain]
    orig = arch.read(name)
    orig = orig[len(h):len(h) + chain]
    if new == orig:
        rep["problems"].append("This is the game's own texture, unchanged.")
        return rep
    alpha = fmt in ("BC1", "BC2", "BC3", "BC7", "RGBA8", "BGRA8") and el["role"] != "normal"
    rng = random.SystemRandom()
    for lvl in _levels(info, fmt):
        k, w, hh, bw, bh, off, size = lvl
        nb = bw * bh
        want = 512 if k < 3 else 128
        blocks = list(range(nb)) if nb <= want else rng.sample(range(nb), want)
        so, sn = _stats(_sample_pixels(fmt, orig, lvl, blocks), alpha), _stats(_sample_pixels(fmt, new, lvl, blocks), alpha)
        rep["levels"].append({"mip": k, "size": "%dx%d" % (w, hh), "orig": so, "new": sn})
        where = "mip %d (%dx%d)" % (k, w, hh)
        if alpha and sn["transparent"] - so["transparent"] > MAX_NEW_TRANSPARENT:
            rep["problems"].append("Makes parts see-through (%s: %.0f%% of pixels, was %.0f%%)." % (where, 100 * sn["transparent"], 100 * so["transparent"]))
        if el["role"] != "normal":
            if sn["luma"] - so["luma"] > MAX_LUMA_UP:
                rep["problems"].append("Much brighter than the original (%s: brightness %.0f%%, was %.0f%%)." % (where, 100 * sn["luma"], 100 * so["luma"]))
            if sn["bright"] - so["bright"] > MAX_BRIGHT_UP:
                rep["problems"].append("Too many very bright pixels (%s: %.0f%%, was %.0f%%)." % (where, 100 * sn["bright"], 100 * so["bright"]))
        if rep["problems"]:
            break
    if el["role"] == "normal":
        rep["notes"].append("Normal map: brightness and transparency are not checked.")
    rep["ok"] = not rep["problems"]
    return rep


# ------------------------------------------------------------------ texture packs
ID_RX = re.compile(r"^[a-z0-9][a-z0-9_\-]{1,60}$")


def packs_dir():
    return mods_dir("packs")


def slug(text):
    s = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")[:50]
    return s if len(s) >= 2 else "texture-pack"


def _pack_folder(pid):
    if not ID_RX.match(pid or ""):
        raise ModError("bad pack id")
    p = os.path.join(packs_dir(), pid)
    if not os.path.isdir(p):
        raise ModError("no pack %s" % pid)
    return p


def load_pack(pid):
    with open(os.path.join(_pack_folder(pid), "manifest.json"), encoding="utf-8") as f:
        return json.load(f)


def _save_manifest(pid, m):
    p = os.path.join(_pack_folder(pid), "manifest.json")
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(m, f, indent=1)
    os.replace(p + ".tmp", p)


def list_packs():
    out = []
    enabled = settings.load().get("mod_packs_enabled", [])
    for pid in sorted(os.listdir(packs_dir())):
        try:
            m = load_pack(pid)
        except Exception:
            continue
        out.append({"id": pid, "name": m.get("name", pid), "author": m.get("author", ""), "description": m.get("description", ""),
                    "textures": m.get("textures", []), "enabled": pid in enabled, "order": enabled.index(pid) if pid in enabled else None})
    return out


def new_pack(name, author="", description=""):
    pid = slug(name)
    base, n = pid, 2
    while os.path.exists(os.path.join(packs_dir(), pid)):
        pid = "%s-%d" % (base, n)
        n += 1
    os.makedirs(os.path.join(packs_dir(), pid, "textures"))
    m = {"format": "dtpack", "version": 1, "id": pid, "name": (name or "Texture pack")[:80], "author": (author or "")[:80],
         "description": (description or "")[:2000], "created": time.strftime("%Y-%m-%d %H:%M"), "textures": []}
    with open(os.path.join(packs_dir(), pid, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(m, f, indent=1)
    return pid


def update_pack_meta(pid, **kv):
    m = load_pack(pid)
    for k in ("name", "author", "description"):
        if k in kv and kv[k] is not None:
            m[k] = str(kv[k])[:2000 if k == "description" else 80]
    _save_manifest(pid, m)
    return m


def add_texture(arch, pid, target, dds, note=""):
    rep = check_replacement(arch, target, dds)
    if not rep["ok"]:
        return rep
    folder = _pack_folder(pid)
    sha = hashlib.sha1(dds).hexdigest()
    rel = "textures/%s.dds" % sha[:16]
    with open(os.path.join(folder, *rel.split("/")), "wb") as f:
        f.write(dds)
    m = load_pack(pid)
    m["textures"] = [t for t in m["textures"] if t["target"] != target]
    m["textures"].append({"target": target, "file": rel, "sha1": sha, "note": note[:500], "added": time.strftime("%Y-%m-%d %H:%M")})
    _save_manifest(pid, m)
    rep["saved"] = rel
    return rep


def remove_texture(pid, target):
    m = load_pack(pid)
    m["textures"] = [t for t in m["textures"] if t["target"] != target]
    _save_manifest(pid, m)
    return m


def pack_file(pid, target):
    m = load_pack(pid)
    for t in m["textures"]:
        if t["target"] == target:
            p = os.path.join(_pack_folder(pid), *t["file"].split("/"))
            with open(p, "rb") as f:
                return f.read()
    raise ModError("not in this pack")


def delete_pack(pid):
    src = _pack_folder(pid)
    dst = os.path.join(mods_dir("trash"), "%s-%s" % (pid, time.strftime("%Y%m%d-%H%M%S")))
    shutil.move(src, dst)
    set_enabled([p for p in settings.load().get("mod_packs_enabled", []) if p != pid])
    return dst


def export_pack(pid):
    m = load_pack(pid)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(m, indent=1))
        for t in m["textures"]:
            z.write(os.path.join(_pack_folder(pid), *t["file"].split("/")), t["file"])
        z.writestr("README.txt", "Division Toolkit texture pack: %s\n\nOpen it in the Division Toolkit's Texture Studio "
                   "(Import pack). Cosmetic only: character, gear and weapon textures.\n" % m.get("name", pid))
    return "%s.dtpack" % pid, buf.getvalue()


def import_pack(arch, blob):
    """Install a .dtpack. Every texture is checked again; ones that fail are left out."""
    if len(blob) > 1 << 30:
        raise ModError("pack larger than 1 GB")
    z = zipfile.ZipFile(io.BytesIO(blob))
    m = json.loads(z.read("manifest.json").decode("utf-8"))
    if m.get("format") != "dtpack":
        raise ModError("not a Division Toolkit texture pack")
    pid = new_pack(m.get("name") or "Imported pack", m.get("author", ""), m.get("description", ""))
    report = []
    for t in m.get("textures", [])[:5000]:
        rel = str(t.get("file", ""))
        if not re.match(r"^textures/[0-9a-f]{8,40}\.dds$", rel):
            report.append({"target": t.get("target"), "ok": False, "problems": ["bad file name in pack"]})
            continue
        try:
            dds = z.read(rel)
        except KeyError:
            report.append({"target": t.get("target"), "ok": False, "problems": ["file missing from pack"]})
            continue
        r = add_texture(arch, pid, str(t.get("target", "")), dds, str(t.get("note", "")))
        report.append({k: r[k] for k in ("target", "ok", "problems")})
    return {"id": pid, "report": report, "added": sum(1 for r in report if r["ok"]), "rejected": sum(1 for r in report if not r["ok"])}


def set_enabled(ids):
    ok = [p for p in ids if ID_RX.match(p or "") and os.path.isdir(os.path.join(packs_dir(), p))]
    settings.update(mod_packs_enabled=ok)
    return ok


# ------------------------------------------------------------------ vanilla archive
_VANILLA = {"key": None, "arch": None}
_VLOCK = threading.Lock()


def vanilla_archive(game=None):
    """The game's original index (from the backup while mods are installed)."""
    d = data_dir(game)
    st = load_state()
    with _VLOCK:
        if st.get("installed") and st.get("vanilla") and os.path.exists(st["vanilla"]["backup"]):
            key = ("backup", st["vanilla"]["sha1"])
            if _VANILLA["key"] != key:
                with open(st["vanilla"]["backup"], "rb") as f:
                    _VANILLA.update(key=key, arch=Archive(d, toc_bytes=f.read()))
            return _VANILLA["arch"]
        toc = os.path.join(d, "sdf.sdftoc")
        key = ("live", d, os.path.getsize(toc), os.path.getmtime(toc))
        if _VANILLA["key"] != key:
            _VANILLA.update(key=key, arch=Archive(d))
        return _VANILLA["arch"]


# ------------------------------------------------------------------ install and restore
def _free_slots(toc, d, need):
    """Unused package numbers: size 0 in the TOC and on disk the game's own 'dummy' placeholder
    (preferred) or no file at all."""
    dummy, absent = [], []
    for i in range(min(toc.npk, 3000) - 1, -1, -1):
        if toc.pkg_size(i) != 0:
            continue
        fn = Archive.package_name(i)
        p = os.path.join(d, fn)
        if os.path.exists(p):
            if os.path.getsize(p) != len(DUMMY):
                continue
            with open(p, "rb") as f:
                if f.read() != DUMMY:
                    continue
            dummy.append((i, fn, "dummy"))
        else:
            absent.append((i, fn, "absent"))
        if len(dummy) >= need:
            break
    return (dummy + absent)[:need]


def collect(arch, pack_ids, progress=None, only=None):
    """Check every texture of the enabled packs. Later packs win. Returns (items, report).
    only: a set of targets (Split test) - every other texture is skipped."""
    chosen, report = {}, []
    for pid in pack_ids:
        try:
            m = load_pack(pid)
        except Exception as ex:
            report.append({"pack": pid, "target": None, "ok": False, "problems": [str(ex)]})
            continue
        for t in m.get("textures", []):
            if only is not None and t.get("target") not in only:
                continue
            try:
                with open(os.path.join(_pack_folder(pid), *t["file"].split("/")), "rb") as f:
                    dds = f.read()
                if progress:
                    progress("checking %s" % t["target"].rsplit("/", 1)[-1])
                r = check_replacement(arch, t["target"], dds)
            except Exception as ex:
                r = {"target": t.get("target"), "ok": False, "problems": [str(ex)]}
                dds = None
            r = {"pack": pid, "target": r["target"], "ok": r["ok"], "problems": r["problems"]}
            report.append(r)
            if r["ok"]:
                if t["target"] in chosen:
                    r["notes"] = ["replaces the same texture from pack %s" % chosen[t["target"]][0]]
                chosen[t["target"]] = (pid, dds)
    return [(target, pid, dds) for target, (pid, dds) in chosen.items()], report


def planned_textures(pack_ids, only=None):
    """What the enabled packs would install (later packs win), without running the checks:
    [{target, sha1, pack}]. Used to warn about textures that crashed the game before."""
    chosen = {}
    for pid in pack_ids:
        try:
            m = load_pack(pid)
        except Exception:
            continue
        for t in m.get("textures", []):
            if only is not None and t.get("target") not in only:
                continue
            try:
                chosen[t["target"]] = {"target": t["target"], "pack": pid,
                                       "sha1": sha1_file(os.path.join(_pack_folder(pid), *t["file"].split("/")))}
            except Exception:
                continue
    return [chosen[k] for k in sorted(chosen)]


def install(pack_ids, progress=None, game=None, force=False, only=None):
    """Install the enabled texture packs into the game folder. Returns a summary."""
    progress = progress or (lambda m: None)
    d = data_dir(game)
    with _STATE_LOCK:
        st = load_state()
        if st.get("installed"):
            raise ModError("Mods are already installed. Restore the original files first.")
        if not force and game_running():
            raise ModError("The game is running. Close it first.")
        toc_path = os.path.join(d, "sdf.sdftoc")
        progress("backing up sdf.sdftoc")
        with open(toc_path, "rb") as f:
            toc_bytes = f.read()
        sha = hashlib.sha1(toc_bytes).hexdigest()
        if not st.get("vanilla") or st["vanilla"]["sha1"] != sha or not os.path.exists(st["vanilla"]["backup"]):
            backup = os.path.join(mods_dir("backup"), "sdf.sdftoc-%s" % sha[:16])
            shutil.copy2(toc_path, backup)
            if sha1_file(backup) != sha:
                raise ModError("The backup of sdf.sdftoc could not be verified.")
            st["vanilla"] = {"sha1": sha, "size": len(toc_bytes), "mtime": os.path.getmtime(toc_path),
                             "backup": backup, "data_dir": d, "time": time.strftime("%Y-%m-%d %H:%M")}
            save_state(st)
            log("backed up sdf.sdftoc (%s)" % sha[:12])
        progress("reading the game's index")
        toc = TocFile(toc_bytes)
        arch = vanilla_archive(game)
        if bytes(arch.tree) != bytes(toc.tree):
            arch = Archive(d, toc_bytes=toc_bytes)
        items, report = collect(arch, pack_ids, progress, only=only)
        if not items:
            raise ModError("Nothing to install: no texture passed the checks." if report else "No texture packs are switched on.")

        # lay out the new data
        progress("packing %d textures" % len(items))
        jobs = []      # (fields, blob, csize, pages)
        expect = {}
        for target, pid, dds in items:
            h, info = texture_header(arch, target)
            ninfo = textures.describe(dds[:148])
            chain = sum(s for _, _, s in textures.mip_sizes(info))
            new = dds[ninfo["header_size"]:ninfo["header_size"] + chain]
            tag, chunks = entry_chunks(arch, target)
            if tag == "C":
                parts = [new[:chunks[0]["size"]], new[chunks[0]["size"]:]]
                expect[target] = h + new
            else:
                parts = [h + new]
                expect[target] = h + new
            for f, part in zip(chunks, parts):
                blob, csize, pages = pack_data(part, f)
                jobs.append((f, blob, csize, pages))
        jobs.sort(key=lambda j: (j[0]["ow"], len(j[1])))
        hdr_len = 56
        pkgs = []      # dicts: slot, fn, was, parts, length
        slots = _free_slots(toc, d, MAX_PACKAGES)
        placed = []
        for f, blob, csize, pages in jobs:
            limit = 256 ** f["ow"]
            target_pkg = None
            for p in pkgs:
                if p["length"] < limit and p["length"] + len(blob) <= MAX_PACKAGE_BYTES:
                    target_pkg = p
                    break
            if target_pkg is None:
                if len(pkgs) >= len(slots):
                    raise ModError("Not enough free package slots for this many textures.")
                i, fn, was = slots[len(pkgs)]
                target_pkg = {"slot": i, "file": fn, "was": was, "parts": [], "length": hdr_len}
                pkgs.append(target_pkg)
                if hdr_len >= limit:
                    raise ModError("A texture's index entry can't point at new data.")
            placed.append((f, target_pkg["slot"], target_pkg["length"], csize, pages))
            target_pkg["parts"].append(blob)
            target_pkg["length"] += len(blob)

        # write the packages (nothing points at them until the TOC is replaced)
        written = []
        try:
            for p in pkgs:
                progress("writing %s" % p["file"])
                data = b"BERG" + struct.pack("<I", toc.version) + toc.record(p["slot"]) + b"".join(p["parts"])
                path = os.path.join(d, p["file"])
                if p["was"] == "dummy":
                    with open(path, "rb") as f:
                        if f.read() != DUMMY:
                            raise ModError("%s changed while installing" % p["file"])
                elif os.path.exists(path):
                    raise ModError("%s appeared while installing" % p["file"])
                with open(path + ".dtmod-tmp", "wb") as f:
                    f.write(data)
                os.replace(path + ".dtmod-tmp", path)
                written.append({"file": p["file"], "slot": p["slot"], "was": p["was"], "size": len(data),
                                "sha1": hashlib.sha1(data).hexdigest()})
                toc.set_pkg_size(p["slot"], len(data))
            progress("pointing the index at the new data")
            for f, slot, off, csize, pages in placed:
                write_fields(toc.tree, f, csize, off, slot, pages)
            new_toc = toc.build()

            # check the new index before using it
            progress("checking the new index")
            check = Archive(d, toc_bytes=new_toc)
            if check.names != arch.names:
                raise ModError("check failed: the file list changed")
            for target in expect:
                if check.read(target) != expect[target]:
                    raise ModError("check failed: %s does not read back correctly" % target)
            rng = random.Random(len(new_toc))
            for n in rng.sample(arch.names, min(3000, len(arch.names))):
                if n not in expect and check.entry(n) != arch.entry(n):
                    raise ModError("check failed: %s changed" % n)
            del check

            progress("writing sdf.sdftoc")
            with open(toc_path + ".dtmod-tmp", "wb") as f:
                f.write(new_toc)
            os.replace(toc_path + ".dtmod-tmp", toc_path)
        except Exception:
            for w in written:
                _put_back(d, w)
            raise
        st["installed"] = {"toc_sha1": hashlib.sha1(new_toc).hexdigest(), "packages": written,
                           "textures": sorted(expect), "packs": list(pack_ids), "time": time.strftime("%Y-%m-%d %H:%M:%S")}
        save_state(st)
        log("installed %d textures from %d pack(s) into %d new package(s)" % (len(expect), len(pack_ids), len(written)))
        used = [{"target": t, "pack": pid, "sha1": hashlib.sha1(dds).hexdigest()} for t, pid, dds in items]
        return {"textures": len(expect), "packages": [w["file"] for w in written], "report": report,
                "used": sorted(used, key=lambda x: x["target"]), "toc_sha1": sha}


def dry_run(items, game=None):
    """Research check for non-texture files (gear models): build the index the installer would write,
    with the new data in a temporary package outside the game folder, and read everything back.
    Nothing in the game folder is written."""
    d = data_dir(game)
    with open(os.path.join(d, "sdf.sdftoc"), "rb") as f:
        toc_bytes = f.read()
    toc = TocFile(toc_bytes)
    arch = vanilla_archive(game)
    if bytes(arch.tree) != bytes(toc.tree):
        arch = Archive(d, toc_bytes=toc_bytes)
    slots = _free_slots(toc, d, 1)
    if not slots:
        raise ModError("no free package slot")
    slot, fn, was = slots[0]
    parts, length, placed = [], 56, []
    for target, new in items:
        tag, chunks = entry_chunks(arch, target)
        if tag != "B":
            raise ModError("%s is not a plain file entry" % target)
        f = chunks[0]
        blob, csize, pages = pack_data(new, f)
        if length >= 256 ** f["ow"]:
            raise ModError("offset does not fit for %s" % target)
        placed.append((f, length, csize, pages))
        parts.append(blob)
        length += len(blob)
    tmp_dir = mods_dir("dryrun")
    tmp = os.path.join(tmp_dir, fn)
    data = b"BERG" + struct.pack("<I", toc.version) + toc.record(slot) + b"".join(parts)
    try:
        with open(tmp, "wb") as fh:
            fh.write(data)
        toc.set_pkg_size(slot, len(data))
        for f, off, csize, pages in placed:
            write_fields(toc.tree, f, csize, off, slot, pages)
        new_toc = toc.build()
        check = Archive(d, toc_bytes=new_toc, overrides={fn: tmp})
        result = {"ok": True, "package": fn, "package_bytes": len(data), "slot_was": was, "files": []}
        if check.names != arch.names:
            raise ModError("the file list changed")
        for target, new in items:
            back = check.read(target)
            result["files"].append({"name": target, "reads_back": back == new, "bytes": len(new)})
            if back != new:
                result["ok"] = False
        rng = random.Random(7)
        others = [n for n in rng.sample(arch.names, 2000) if n not in dict(items)]
        same = sum(1 for n in others if check.entry(n) == arch.entry(n))
        result.update(others_checked=len(others), others_unchanged=same, toc_bytes=len(new_toc),
                      tree_bytes_changed=sum(1 for x, y in zip(toc.tree, arch.tree) if x != y))
        result["ok"] = result["ok"] and same == len(others)
        del check
        return result
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def _put_back(d, w):
    path = os.path.join(d, w["file"])
    try:
        if os.path.exists(path):
            if os.path.getsize(path) == w["size"] and sha1_file(path) == w["sha1"]:
                if w["was"] == "dummy":
                    with open(path + ".dtmod-tmp", "wb") as f:
                        f.write(DUMMY)
                    os.replace(path + ".dtmod-tmp", path)
                else:
                    os.remove(path)
                return "restored"
            return "changed by something else - left alone"
        if w["was"] == "dummy":
            with open(path, "wb") as f:
                f.write(DUMMY)
        return "restored"
    except OSError as ex:
        return "could not restore: %s" % ex


def restore(game=None, force=False):
    """Put the original files back. Safe to call any time."""
    d = data_dir(game)
    with _STATE_LOCK:
        st = load_state()
        inst = st.get("installed")
        if not inst:
            return {"restored": False, "message": "Nothing to restore: the game files are original."}
        if not force and game_running():
            raise ModError("The game is running. Close it first.")
        toc_path = os.path.join(d, "sdf.sdftoc")
        cur = sha1_file(toc_path)
        van = st["vanilla"]
        notes = []
        if cur == inst["toc_sha1"]:
            if not os.path.exists(van["backup"]) or sha1_file(van["backup"]) != van["sha1"]:
                raise ModError("The backup of sdf.sdftoc is missing or damaged. Use Steam's 'Verify integrity of game files' to repair the game.")
            shutil.copyfile(van["backup"], toc_path + ".dtmod-tmp")
            os.replace(toc_path + ".dtmod-tmp", toc_path)
            try:
                os.utime(toc_path, (van["mtime"], van["mtime"]))
            except OSError:
                pass
            if sha1_file(toc_path) != van["sha1"]:
                raise ModError("sdf.sdftoc did not restore correctly. Use Steam's 'Verify integrity of game files'.")
            notes.append("sdf.sdftoc restored")
        elif cur == van["sha1"]:
            notes.append("sdf.sdftoc was already original")
        else:
            notes.append("sdf.sdftoc was changed by a game update, so it was left alone")
        for w in inst["packages"]:
            notes.append("%s: %s" % (w["file"], _put_back(d, w)))
        st["history"] = (st.get("history") or [])[-20:] + [{"installed": inst["time"], "restored": time.strftime("%Y-%m-%d %H:%M:%S"),
                                                            "textures": len(inst["textures"])}]
        st["installed"] = None
        save_state(st)
        log("restored original files (" + "; ".join(notes[:3]) + ")")
        return {"restored": True, "notes": notes}


def status(check_process=True):
    st = load_state()
    inst = st.get("installed")
    s = settings.load()
    out = {"installed": bool(inst), "installed_info": inst, "vanilla": st.get("vanilla"),
           "agreement": (s.get("mods_agreement") or {}).get("version") == AGREEMENT_VERSION,
           "agreement_text": AGREEMENT, "checklist": [{"id": k, "text": t} for k, t in CHECKLIST],
           "enabled": s.get("mod_packs_enabled", []), "session": dict(SESSION, log=list(SESSION["log"])[-60:]),
           "rules": {"categories": list(ALLOWED.values()), "max_new_transparent": MAX_NEW_TRANSPARENT,
                     "max_luma_up": MAX_LUMA_UP, "max_bright_up": MAX_BRIGHT_UP}}
    if check_process:
        out["game_running"] = game_running()
    return out


def accept_agreement():
    settings.update(mods_agreement={"version": AGREEMENT_VERSION, "time": time.strftime("%Y-%m-%d %H:%M")})


# ------------------------------------------------------------------ modded play session
SESSION = {"phase": "idle", "message": "", "log": collections.deque(maxlen=200), "started": None,
           "report": None}
_SESSION_LOCK = threading.Lock()
ACTIVE = ("installing", "waiting", "running", "checking", "restoring")


def _slog(msg):
    SESSION["log"].append("%s  %s" % (time.strftime("%H:%M:%S"), msg))
    SESSION["message"] = msg
    log(msg)


def preflight(only=None):
    """What Play modded will use, and which of those textures were in a session that went wrong."""
    packs = settings.load().get("mod_packs_enabled", [])
    return dict(diagnose.preflight(planned_textures(packs, only)), packs=packs)


def play(checklist, how="steam", wait_start=300, only=None, allow_suspects=False):
    """Install the enabled packs, start the game, restore when it closes. Runs in a background thread.
    only: targets to use (Split test). allow_suspects: use textures that crashed the game before."""
    s = settings.load()
    if (s.get("mods_agreement") or {}).get("version") != AGREEMENT_VERSION:
        raise ModError("Accept the agreement first.")
    missing = [t for k, t in CHECKLIST if not (checklist or {}).get(k)]
    if missing:
        raise ModError("Tick every item of the checklist first.")
    packs = s.get("mod_packs_enabled", [])
    if not packs:
        raise ModError("Switch on at least one texture pack.")
    only = set(only) if only else None
    pf = preflight(only)
    if not pf["planned"]:
        raise ModError("The switched-on packs have no textures%s." % (" for this split test" if only else ""))
    if not allow_suspects:
        if pf["same_as_bad"]:
            raise ModError("This exact set of textures went wrong last time (%s, %s). Use Split test, "
                           "change the textures, or choose Play anyway."
                           % (diagnose.OUTCOMES[pf["same_as_bad"]["outcome"]], pf["same_as_bad"]["id"]))
        if pf["suspects"] and not only:      # a split test exists to try suspect textures
            raise ModError("%d texture(s) were in a session that crashed or closed early. Use Split test, "
                           "switch them off, or choose Play anyway." % len(pf["suspects"]))
    with _SESSION_LOCK:
        if SESSION["phase"] in ACTIVE:
            raise ModError("A modded session is already running.")
        if game_running():
            raise ModError("The game is already running. Close it, then press Play modded again.")
        SESSION.update(phase="installing", started=time.strftime("%H:%M:%S"), report=None, outcome=None)
        SESSION["log"].clear()
    rep = diagnose.Report(packs, how, only)
    SESSION["report"] = rep.id
    threading.Thread(target=_session, args=(packs, how, wait_start, only, rep), daemon=True).start()
    return {"started": True, "report": rep.id}


def _session(packs, how, wait_start, only=None, rep=None):
    rep = rep or diagnose.Report(packs, how, only)
    installed = False
    game = settings.load().get("game")
    g = rep.data["game"]

    def progress(m):
        SESSION.update(message=m)
        if not m.startswith("checking "):      # one line per texture is too much for the report
            rep.step(m)

    try:
        _slog("installing %d pack(s)%s" % (len(packs), " - split test, %d texture(s)" % len(only) if only else ""))
        rep.step("install started")
        r = install(packs, progress=progress, only=only)
        installed = True
        rep.data.update(textures=r["used"], packages=r["packages"], toc_sha1=r["toc_sha1"],
                        left_out=[x for x in r["report"] if not x["ok"]])
        bad = [x for x in r["report"] if not x["ok"]]
        _slog("installed %d textures%s" % (r["textures"], " (%d left out by the checks)" % len(bad) if bad else ""))
        rep.step("installed and verified: %d textures in %s" % (r["textures"], ", ".join(r["packages"])))
        if how == "steam":
            _slog("starting the game through Steam")
            launch_steam()
            rep.step("asked Steam to start the game")
        else:
            _slog("start the game now (Steam or Ubisoft Connect)")
            rep.step("waiting for the player to start the game")
        SESSION["phase"] = "waiting"
        t0 = time.time()
        while not game_running():
            if time.time() - t0 > wait_start:
                _slog("the game did not start within %d minutes" % (wait_start // 60))
                rep.step("game not seen within %d s" % wait_start, ok=False)
                break
            time.sleep(2)
        else:
            SESSION["phase"] = "running"
            g.update(started=time.strftime("%Y-%m-%d %H:%M:%S"), t_start=time.time())
            rep.step("game running")
            _slog("game running with mods - they are removed when you close the game")
            restarts = 0
            while True:
                while game_running():
                    time.sleep(3)
                last_seen = time.time()
                # Started through Steam, the first game process hands over to Ubisoft Connect and the game
                # starts again a few seconds later: wait before treating it as closed.
                _slog("game process ended - waiting up to %d s in case it starts again (Ubisoft Connect)" % RELAUNCH_GRACE)
                SESSION["phase"] = "waiting"
                t1 = time.time()
                while time.time() - t1 < RELAUNCH_GRACE and not game_running():
                    time.sleep(2)
                if not game_running() or restarts >= 5:
                    break
                restarts += 1
                SESSION["phase"] = "running"
                rep.step("game started again (%d)" % restarts)
                _slog("game started again - still running with mods")
            g.update(ended=time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(last_seen)),
                     seconds=round(last_seen - g["t_start"]), restarts=restarts)
            rep.step("game closed after %d s" % g["seconds"])
            _slog("game closed")
    except Exception as ex:
        tb = None
        if not isinstance(ex, ModError):
            tb = traceback.format_exc()
            traceback.print_exc()
        rep.fail(ex, tb)
        _slog("stopped: %s" % ex)
    finally:
        if installed:
            SESSION["phase"] = "restoring"
            rep.data["restore"] = {"ok": False}
            for attempt in range(20):
                try:
                    restore()
                    rep.data["restore"] = {"ok": True}
                    rep.step("original files restored")
                    _slog("original files restored")
                    break
                except ModError as ex:
                    if "running" in str(ex):
                        time.sleep(3)
                        continue
                    rep.data["restore"] = {"ok": False, "error": str(ex)}
                    rep.step("restore failed: %s" % ex, ok=False)
                    _slog("restore failed: %s" % ex)
                    break
                except Exception as ex:
                    rep.data["restore"] = {"ok": False, "error": str(ex)}
                    rep.step("restore failed: %s" % ex, ok=False)
                    _slog("restore failed: %s - files are restored next time the toolkit starts" % ex)
                    break
        try:
            if g.get("t_start"):
                SESSION["phase"] = "checking"
                _slog("looking for crash reports")
                rep.data["evidence"] = diagnose.collect_evidence(g["t_start"], time.time(), game)
                rep.step("crash check: %d item(s) found" % len(rep.data["evidence"]))
            d = rep.finish(diagnose.classify(rep.data))
            SESSION["outcome"] = d["outcome"]
            diagnose.record_outcome(d)
            _slog("session result: %s" % diagnose.OUTCOMES.get(d["outcome"], d["outcome"]))
            for h in d["hints"]:
                _slog(h)
        except Exception as ex:
            traceback.print_exc()
            _slog("could not finish the session report: %s" % ex)
            rep.finish("toolkit_error")
        SESSION["phase"] = "done" if installed else "idle"


def startup_check():
    """For the launcher: mods left installed after a crash or a closed toolkit?"""
    try:
        diagnose.mark_interrupted()
    except Exception:
        pass
    st = load_state()
    if not st.get("installed"):
        return None
    return {"installed": st["installed"], "game_running": game_running()}


# ------------------------------------------------------------------ HTTP (Texture Viewer app)
class Handler:
    def __init__(self, app):
        self.app = app

    def arch(self):
        return vanilla_archive()

    def handle(self, method, path, arg):
        if not path.startswith("/api/mods/"):
            return None
        op = path[len("/api/mods/"):].replace("/", "_")
        fn = getattr(self, ("get_" if method == "GET" else "post_") + op, None)
        if not fn:
            return None
        try:
            return fn(arg)
        except ModError as ex:
            from .server import Response
            return Response({"error": str(ex)}, code=400)

    # GET
    def get_status(self, q):
        return status()

    def get_eligible(self, q):
        r = eligibility(self.arch(), q["name"])
        return r

    def get_targets(self, q):
        a = self.arch()
        rx = re.compile(re.escape(q.get("q", "")), re.I) if q.get("q") else None
        out, total = [], 0
        for n in a.names:
            if not n.endswith(".dds") or (rx and not rx.search(n)):
                continue
            c = category(n)
            if c not in ALLOWED or BLOCKED_RX.search(n):
                continue
            total += 1
            if len(out) < int(q.get("limit", 300)):
                out.append(n)
        return {"items": out, "total": total}

    def get_packs(self, q):
        return list_packs()

    def get_original(self, q):
        from .server import Response
        return Response(self.arch().read(q["name"]), "application/octet-stream")

    def get_packfile(self, q):
        from .server import Response
        return Response(pack_file(q["id"], q["target"]), "application/octet-stream")

    def get_export(self, q):
        from .server import Response
        name, data = export_pack(q["id"])
        return Response(data, "application/zip", headers={"Content-Disposition": 'attachment; filename="%s"' % name})

    def get_log(self, q):
        return list(LOG)

    # ---- Gear Visibility (research, locked) ----
    def get_gear_models(self, q):
        from . import gearvis
        a = self.arch()
        rx = re.compile(re.escape(q.get("q", "")), re.I) if q.get("q") else None
        only_bp = q.get("all") != "1"
        out = []
        for n in a.names:
            if (gearvis.BACKPACK_RX.match(n) if only_bp else gearvis.GEAR_RX.match(n)) and (not rx or rx.search(n)):
                out.append(n)
        return {"items": out[:500], "total": len(out), "locked": gearvis.LOCKED, "lock_reason": gearvis.LOCK_REASON}

    def get_gear_bones(self, q):
        from . import gearvis
        return gearvis.describe(q["name"], self.arch().read(q["name"]))

    def post_gear_build(self, b):
        from . import gearvis
        a = self.arch()
        name = b["name"]
        orig = a.read(name)
        new, rep = gearvis.edit(name, orig, b.get("hide") or [])
        out = os.path.join(settings.output_dir(), "gear-research", os.path.splitext(os.path.basename(name))[0])
        os.makedirs(out, exist_ok=True)
        tag = "-".join(sorted(h.replace("Backpack_", "").replace("_Attach", "") for h in rep["hidden"]))[:80]
        path = os.path.join(out, "%s.hidden-%s.mmb" % (os.path.splitext(os.path.basename(name))[0], tag))
        with open(path, "wb") as f:
            f.write(new)
        rep["dry_run"] = dry_run([(name, new)]) if b.get("dry_run", True) else None
        rep["file"] = path
        rep["note"] = "Edited copy saved for study. Installing it into the game is locked in this version."
        with open(path + ".report.json", "w", encoding="utf-8") as f:
            json.dump(rep, f, indent=1)
        return rep

    def post_gear_install(self, b):
        from . import gearvis
        raise ModError(gearvis.LOCK_REASON)

    # POST
    def post_check(self, b):
        return check_replacement(self.arch(), b["target"], base64.b64decode(b["dds"]))

    def post_add(self, b):
        return add_texture(self.arch(), b["id"], b["target"], base64.b64decode(b["dds"]), b.get("note", ""))

    def post_remove(self, b):
        return remove_texture(b["id"], b["target"])

    def post_new(self, b):
        return {"id": new_pack(b.get("name") or "Texture pack", b.get("author", ""), b.get("description", ""))}

    def post_meta(self, b):
        return update_pack_meta(b["id"], name=b.get("name"), author=b.get("author"), description=b.get("description"))

    def post_delete(self, b):
        return {"moved_to": delete_pack(b["id"])}

    def post_import(self, b):
        return import_pack(self.arch(), base64.b64decode(b["data"]))

    def post_enable(self, b):
        return {"enabled": set_enabled(b.get("ids") or [])}

    def post_agree(self, b):
        if not b.get("accept"):
            raise ModError("The agreement was not accepted.")
        accept_agreement()
        return {"ok": True}

    def post_play(self, b):
        return play(b.get("checklist") or {}, b.get("how", "steam"), only=b.get("only") or None,
                    allow_suspects=bool(b.get("allow_suspects")))

    # ---- session reports and crash checks ----
    def get_preflight(self, q):
        return preflight()

    def get_sessions(self, q):
        return {"items": diagnose.list_reports(), "likely": diagnose.likely_causes()}

    def get_session(self, q):
        d = diagnose.load_report(q["id"])
        d["label"] = diagnose.OUTCOMES.get(d["outcome"], d["outcome"])
        return d

    def get_report(self, q):
        from .server import Response
        return Response(diagnose.report_text(diagnose.load_report(q["id"])).encode("utf-8"), "text/plain; charset=utf-8")

    def post_forget(self, b):
        return diagnose.forget(b.get("target"))

    # ---- live preview on the 3D model (kept in memory only, never written anywhere) ----
    def post_preview(self, b):
        data = base64.b64decode(b["dds"])
        if len(data) > 96 * 1024 * 1024:
            raise ModError("texture too large to preview")
        with _PREVIEW_LOCK:
            ver = max([v for v, _ in PREVIEW.values()] + [0]) + 1
            PREVIEW[b["target"]] = (ver, data)
            while len(PREVIEW) > 6:
                PREVIEW.pop(min(PREVIEW, key=lambda k: PREVIEW[k][0]))
        return {"ver": ver}

    def get_preview(self, q):
        from .server import Response
        got = PREVIEW.get(q.get("target", ""))
        if not got:
            return Response({"error": "no preview for this texture"}, code=404)
        return Response(got[1], "application/octet-stream", headers={"Cache-Control": "no-store"})

    def get_preview_ver(self, q):
        return {"ver": PREVIEW.get(q.get("target", ""), (0, b""))[0]}

    def post_restore(self, b):
        if SESSION["phase"] in ACTIVE:
            raise ModError("A modded session is running: close the game and the files are restored automatically.")
        return restore()
