"""
Map tiles: rogue/sdf_streaming/pc/<world>/{global, tileXXXXxZZZZxYYYY}/data

Every tile folder is its own small Snowdrop archive (same TOC format as the main one,
one package sdf-a-0000.sdfdata). tileconfig.txt lists the tiles as "x y z"; folder names
are tile{x:04d}x{z:04d}x{y:04d} with negatives written like -001. tileSize is in metres.
"""
import os
import re

from .archive import Archive

TILE_RX = re.compile(r"^tile(-?\d+)x(-?\d+)x(-?\d+)$")
WORLD_NAMES = {
    "nyc_manhattan": "Manhattan (main map)",
    "sv_nyc_manhattan": "Manhattan - Survival DLC",
    "nyc_brooklyn": "Brooklyn (prologue)",
}


def root(game):
    return os.path.join(game, "rogue", "sdf_streaming", "pc")


def worlds(game):
    r = root(game)
    if not os.path.isdir(r):
        return []
    out = []
    for w in sorted(os.listdir(r)):
        p = os.path.join(r, w)
        if os.path.isdir(p):
            cfg = read_tileconfig(os.path.join(p, "tileconfig.txt"))
            tiles = tiles_of(game, w)
            out.append({"id": w, "title": WORLD_NAMES.get(w, w), "tile_size": cfg.get("tileSize"),
                        "has_global": cfg.get("hasGlobal"), "tiles": tiles})
    return out


def read_tileconfig(path):
    cfg = {}
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            t = f.read()
    except OSError:
        return cfg
    m = re.search(r"tileSize\s*=\s*(\d+)", t)
    if m:
        cfg["tileSize"] = int(m.group(1))
    m = re.search(r"hasGlobal\s*=\s*(\w+)", t)
    if m:
        cfg["hasGlobal"] = m.group(1) == "true"
    cfg["listed"] = [tuple(int(v) for v in l.strip().rstrip(",").split()) for l in t.splitlines()
                     if re.match(r"^\s*-?\d+\s+-?\d+\s+-?\d+\s*,?\s*$", l)]
    return cfg


def tiles_of(game, world):
    wdir = os.path.join(root(game), world)
    out = []
    for name in sorted(os.listdir(wdir)):
        d = os.path.join(wdir, name, "data")
        if not os.path.isfile(os.path.join(d, "sdf.sdftoc")):
            continue
        m = TILE_RX.match(name)
        size = sum(os.path.getsize(os.path.join(d, f)) for f in os.listdir(d) if f.endswith(".sdfdata"))
        t = {"id": name, "bytes": size}
        if m:
            x, z, y = (int(v) for v in m.groups())
            t.update({"x": x, "z": z, "y": y, "special": abs(x) > 1000 or abs(z) > 1000})
        else:
            t["special"] = True
        out.append(t)
    return out


def safe_part(s):
    if not s or s in (".", "..") or not re.match(r"^[\w.\-]+$", s):
        raise ValueError("bad world or tile name")
    return s


def open_tile(game, world, tile):
    d = os.path.join(root(game), safe_part(world), safe_part(tile), "data")
    return Archive(d, "%s/%s" % (world, tile))


def sdfver(path):
    """Patch history lines: 'n: files bytes hash hash hash'."""
    out = []
    try:
        with open(path, encoding="latin-1") as f:
            for line in f:
                m = re.match(r"^(\d+):\s+(\d+)\s+(\d+)", line)
                if m:
                    out.append({"patch": int(m.group(1)), "files": int(m.group(2)), "bytes": int(m.group(3))})
    except OSError:
        pass
    return out
