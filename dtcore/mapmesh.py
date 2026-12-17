"""
The game's own map geometry (what the in-game map and minimap draw).

Each world has rogue/maps/<map id>/settings/<id>/mergedmesh.mmb in the main archive:
  "MMB" 0x0B, u32 file size, u32 0, u32 1, u16 name length, "MergedMesh",
  6 floats bounding box (min xyz, max xyz) at 0x1C, ...
  u32 vertex count at 0x9C, u32 index count at 0xA0, data from 0xA8:
    positions  nv * 4 x int16  (x, y, z, w): world = value * w / 32768  (metres; y is height)
    second     nv * 8 bytes    (normal / colour, not needed for the map)
    indices    ni * u16 (nv <= 65535) or u32, triangle list
The map id for a world is the folder name under rogue/baked_maps/ in its global tile.

World positions of objects come from the 3x4 transforms in the map data
(three 0x07-tagged float4 rows, translation in the 4th column).
"""
import math
import re
import struct

TILE = 600.0
POS_RX = re.compile(rb"\x07(.{16})\x07(.{16})\x07(.{16})", re.S)


def parse(d):
    if d[:4] != b"MMB\x0b" or len(d) < 0xA8:
        raise ValueError("not a map mesh")
    nl = struct.unpack_from("<H", d, 16)[0]
    if d[18:18 + nl] != b"MergedMesh":
        raise ValueError("not a merged map mesh")
    bbox = struct.unpack_from("<6f", d, 0x1C)
    nv, ni = struct.unpack_from("<II", d, 0x9C)
    isz = 2 if nv <= 0xFFFF else 4
    pos_end = 0xA8 + nv * 8
    idx_start = 0xA8 + nv * 16
    if idx_start + ni * isz != len(d) or ni % 3:
        raise ValueError("map mesh layout not recognised")
    return {"bbox": bbox, "nv": nv, "ni": ni, "isz": isz,
            "positions": d[0xA8:pos_end], "indices": d[idx_start:]}


def pack(m):
    """Compact form for the browser: 'DTM1', nv, ni, isz, bbox, positions, indices."""
    head = b"DTM1" + struct.pack("<III6f", m["nv"], m["ni"], m["isz"], *m["bbox"])
    pad = b"\0" * ((-len(head)) % 4)
    return head + pad + m["positions"] + m["indices"]


def map_id_of_world(global_archive):
    counts = {}
    for n in global_archive.names:
        if n.startswith("rogue/baked_maps/"):
            k = n.split("/")[2]
            counts[k] = counts.get(k, 0) + 1
    return max(counts, key=counts.get) if counts else None


def mesh_name(main_archive, map_id):
    pre = "rogue/maps/%s/" % map_id
    for n in main_archive.under(pre):
        if n.endswith("/mergedmesh.mmb"):
            return n
    return None


def positions(data, limit=20000):
    """World positions (x, y, z) of placed objects found in a map data file."""
    out = []
    for m in POS_RX.finditer(data):
        try:
            rows = [struct.unpack("<4f", m.group(i)) for i in (1, 2, 3)]
        except struct.error:
            continue
        if not all(math.isfinite(x) for r in rows for x in r):
            continue
        rs = [abs(r[j]) for r in rows for j in range(3)]
        if max(rs) > 1000 or max(rs) < 1e-3:
            continue
        t = (rows[0][3], rows[1][3], rows[2][3])
        if max(abs(x) for x in t) > 20000:
            continue
        out.append(t)
        if len(out) >= limit:
            break
    return out


def world_filter(points, tile_xz=None, margin=60.0):
    """Drop local (parent-relative) transforms: they sit near 0,0. Points inside the
    tile's own square are always kept, so tiles at the origin keep theirs."""
    out = []
    for p in points:
        x, z = p[0], p[-1]
        if tile_xz is not None:
            x0, z0 = tile_xz[0] * TILE, tile_xz[1] * TILE
            if x0 - margin <= x <= x0 + TILE + margin and z0 - margin <= z <= z0 + TILE + margin:
                out.append(p)
                continue
        if abs(x) < margin and abs(z) < margin:
            continue
        out.append(p)
    return out
