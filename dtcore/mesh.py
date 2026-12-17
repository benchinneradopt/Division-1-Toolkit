"""
Snowdrop model files (.mmb, version 11) - meshes for the Model Viewer. Read-only.

Layout (all little-endian, byte-packed):
  "MMB" 0x0B, u32 (unknown), u32 bone count
  bones:  u16 name length, name, 16 f32 local matrix (row-major, parent-relative), i16 parent
  u32 part count
  parts:  u16 name length, name
          12 f32: bounding box min (3), max (3), radius, centre (3), 2 more
          u8, u8, u8 attribute count, u8, then 4 bytes per attribute:
              u8 format, u8 0, u8 usage, u8 stream (0x80 = second stream)
          bone table (the bones this part is skinned to; skipped)
          u8 LOD count, then 40 bytes per LOD, most detailed first:
              f32, u32 vertices, u32, u32 indices, u32, u32 stream-0 offset, u32 stream-1 offset,
              u32 index offset (these three relative to the part's data), u32 file offset, u32 byte size
          37+ bytes (two floats, a short list, flags, a further detail level that is not in the file)
  data:   per part, LODs from least to most detailed. Each LOD: stream 0 (vertices x stride0),
          stream 1 (vertices x stride1), then u16 triangle-list indices.

Vertex formats seen:  0x0b short4 position (int16 x w / 32768 m), 0x0f ubyte4 bone indices,
0x0e ubyte4 normalised (normal, tangent: (b - 127.5) / 127.5), 0x13 short2 UV (/ 32767),
0x06 float3 (cloth positions and normals), 0x05 float4, 0x08 float2 (a second UV set);
others are sized from FORMAT_SIZE and skipped.
"""
import re
import struct

from . import gearvis

FORMAT_SIZE = {0x01: 4, 0x02: 8, 0x03: 12, 0x04: 16, 0x05: 16, 0x06: 12, 0x07: 4, 0x08: 8, 0x09: 8, 0x0a: 8,
               0x0b: 8, 0x0c: 4, 0x0d: 4, 0x0e: 4, 0x0f: 4, 0x10: 4, 0x11: 8, 0x12: 8, 0x13: 4, 0x14: 4,
               0x15: 8, 0x16: 8}
USAGE = {0: "position", 1: "weights", 3: "bones", 4: "normal", 5: "tangent", 6: "color", 7: "uv", 8: "uv2"}


class MeshError(ValueError):
    pass


def _attrs(d, p):
    a, b, n = d[p], d[p + 1], d[p + 2]
    if n == 0 or n > 16:
        raise MeshError("unexpected vertex layout")
    out = []
    q = p + 4
    for i in range(n):
        fmt, zero, usage, stream = d[q], d[q + 1], d[q + 2], d[q + 3]
        if fmt not in FORMAT_SIZE:
            raise MeshError("unknown vertex format 0x%02x" % fmt)
        out.append({"fmt": fmt, "usage": usage, "stream": 1 if stream & 0x80 else 0})
        q += 4
    strides = [0, 0]
    for at in out:
        at["offset"] = strides[at["stream"]]
        strides[at["stream"]] += FORMAT_SIZE[at["fmt"]]
    return out, strides, q


def _lods(d, p, end, strides, data_start, size):
    """Find the LOD table after the bone table: validated by sizes and offsets."""
    per = strides[0] + strides[1]
    for q in range(p, min(end, p + 20000)):
        n = d[q]
        if not 1 <= n <= 8 or q + 1 + 40 * n > len(d):
            continue
        lods, ok = [], True
        for i in range(n):
            r = q + 1 + 40 * i
            nv, _, ni, _, e, f, g, fo, sz = struct.unpack_from("<9I", d, r + 4)
            need = nv * per + ni * 2          # streams are aligned, so a little padding is allowed
            if not (0 < nv < 2000000 and ni % 3 == 0 and need <= sz < need + 64
                    and e <= f <= g and f - e >= nv * strides[0] and g - f >= nv * strides[1]
                    and g - e + ni * 2 <= sz and data_start <= fo and fo + sz <= size):
                ok = False
                break
            lods.append({"vertices": nv, "indices": ni, "offset": fo, "size": sz,
                         "stream1": f - e, "index_offset": g - e})
        if ok:
            return lods, q + 1 + 40 * n
    raise MeshError("level-of-detail table not found")


def _part_at(d, q):
    """Does a part record start at q? Returns (name, end of name) or None."""
    if q + 2 > len(d):
        return None
    n = struct.unpack_from("<H", d, q)[0]
    if not 0 < n < 300 or q + 2 + n + 56 > len(d):
        return None
    name = d[q + 2:q + 2 + n]
    if not re.match(rb"^[\x21-\x7e][\x20-\x7e]*$", name):
        return None
    a = q + 2 + n + 48
    if d[a] != 0 or not 0 < d[a + 2] <= 16 or d[a + 3] != 0 or d[a + 4] not in FORMAT_SIZE:
        return None
    return name.decode("ascii"), q + 2 + n


def parse(d):
    """Model file -> {bones, parts:[{name, bbox, attrs, strides, lods}]} (no vertex data yet)."""
    if d[:4] != b"MMB\x0b":
        raise MeshError("not a model file (.mmb version 11)")
    bones = gearvis.parse(d)
    p = bones[-1]["offset"] + 66 if bones else 12
    nparts = struct.unpack_from("<I", d, p)[0]
    if not 0 < nparts < 2000:
        raise MeshError("unexpected part count")
    p += 4
    heads = []
    for i in range(nparts):
        hit = _part_at(d, p)
        if not hit:
            raise MeshError("unexpected part record %d" % i)
        name, p = hit
        box = struct.unpack_from("<12f", d, p)
        p += 48
        attrs, strides, p = _attrs(d, p)
        lods, p = _lods(d, p, len(d), strides, 0, len(d))
        heads.append({"name": name, "bbox": [list(box[0:3]), list(box[3:6])], "attrs": attrs,
                      "strides": strides, "lods": lods})
        if i + 1 < nparts:
            # after the LOD table come a few fields of varying length (37 bytes or more); find the next part
            for q in range(p + 30, p + 600):
                if _part_at(d, q):
                    p = q
                    break
            else:
                raise MeshError("next part not found after part %d" % i)
    data_start = min(l["offset"] for h in heads for l in h["lods"])
    if data_start < p:
        raise MeshError("part data overlaps the headers")
    return {"bones": bones, "parts": heads, "data_start": data_start}


def _unorm8(b):
    return (b - 127.5) / 127.5


def decode(d, part, lod=0):
    """Vertex positions, normals, UVs and indices of one part at one level of detail (0 = most detailed)."""
    l = part["lods"][min(lod, len(part["lods"]) - 1)]
    nv, ni, base = l["vertices"], l["indices"], l["offset"]
    s0, s1 = part["strides"]
    pos, nrm, uv, bone = [], [], [], []
    a = {}
    for at in part["attrs"]:
        a.setdefault(at["usage"], at)          # the first UV set when there are two
    st = [base, base + l["stream1"]]
    for i in range(nv):
        for usage, at in a.items():
            o = st[at["stream"]] + i * part["strides"][at["stream"]] + at["offset"]
            f = at["fmt"]
            if usage == 0:
                if f == 0x0b:
                    x, y, z, w = struct.unpack_from("<4h", d, o)
                    k = (w or 1) / 32768.0          # w = scale (1 for pistols, 2 for rifles, ...)
                    pos += [x * k, y * k, z * k]
                elif f in (0x03, 0x06):
                    pos += list(struct.unpack_from("<3f", d, o))
                elif f == 0x16:
                    pos += [float(v) for v in struct.unpack_from("<3e", d, o)]
                else:
                    raise MeshError("unknown position format 0x%02x" % f)
            elif usage == 4 and f == 0x0e:
                nrm += [_unorm8(d[o]), _unorm8(d[o + 1]), _unorm8(d[o + 2])]
            elif usage == 4 and f in (0x03, 0x06):
                nrm += list(struct.unpack_from("<3f", d, o))
            elif usage == 7:
                if f == 0x13:
                    u, v = struct.unpack_from("<2h", d, o)       # signed, 32767 = 1.0
                    uv += [u / 32767.0, v / 32767.0]
                elif f == 0x14:
                    u, v = struct.unpack_from("<2e", d, o)
                    uv += [float(u), float(v)]
                elif f == 0x08:
                    uv += list(struct.unpack_from("<2f", d, o))
            elif usage == 3 and f == 0x0f:
                bone.append(d[o])
    io = base + l["index_offset"]
    idx = list(struct.unpack_from("<%dH" % ni, d, io))
    if idx and max(idx) >= nv:
        raise MeshError("index out of range in part %s" % part["name"])
    return {"positions": pos, "normals": nrm, "uvs": uv, "indices": idx, "bones": bone,
            "vertices": nv, "triangles": ni // 3}
