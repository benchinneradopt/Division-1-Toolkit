"""
Snowdrop model files (.mmb, version 11) - meshes for the Model Viewer. Read-only, except hide_parts
(Part Editor: whole parts of player clothing and gear hidden by collapsing their triangles).

Layout (all little-endian, byte-packed):
  "MMB" 0x0B, u32 (unknown), u32 bone count
  bones:  u16 name length, name, 16 f32 local matrix (row-major, parent-relative), i16 parent
  u32 part count
  parts:  u16 name length, name
          12 f32: bounding box min (3), max (3), radius, centre (3), 2 more
          u8, u8, u8 attribute count, u8, then 4 bytes per attribute:
              u8 format, u8 0, u8 usage, u8 stream (0x80 = second stream)
          skin table: u16 count, then per entry 16 f32 inverse bind matrix (row-major, translation in
              the last row) and u16 skeleton bone index; vertex bone indices point into this table
          u8 LOD count, then 40 bytes per LOD, most detailed first:
              f32, u32 vertices, u32, u32 indices, u32, u32 stream-0 offset, u32 stream-1 offset,
              u32 index offset (these three relative to the part's data), u32 file offset, u32 byte size
          37+ bytes (two floats, a short list, flags, a further detail level that is not in the file)
  data:   per part, LODs from least to most detailed. Each LOD: stream 0 (vertices x stride0),
          stream 1 (vertices x stride1), then u16 triangle-list indices.

Vertex formats seen:  0x0b short4 position (int16 x w / 32768 m), 0x0f ubyte4 bone indices,
0x0e ubyte4 normalised (normal, tangent: (b - 127.5) / 127.5; usage 2 = 4 skin weights / 255), 0x13 short2 UV (/ 32767),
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


def _skin(d, p, nbones):
    """The part's skin table, or None when it doesn't look like one."""
    if p + 2 > len(d):
        return None
    n = struct.unpack_from("<H", d, p)[0]
    if not 0 < n <= 512 or p + 2 + 66 * n > len(d):
        return None
    out = []
    for k in range(n):
        o = p + 2 + 66 * k
        m = struct.unpack_from("<16f", d, o)
        bi = struct.unpack_from("<H", d, o + 64)[0]
        if bi >= nbones or abs(m[15] - 1.0) > 1e-3 or any(v != v or abs(v) > 1e4 for v in m):
            return None
        out.append((bi, list(m)))
    return out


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
        skin = _skin(d, p, len(bones))
        lods, p = _lods(d, p, len(d), strides, 0, len(d))
        heads.append({"name": name, "bbox": [list(box[0:3]), list(box[3:6])], "attrs": attrs,
                      "strides": strides, "lods": lods, "skin": skin})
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
    pos, nrm, uv, bone, bi, bw = [], [], [], [], bytearray(), bytearray()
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
                bi += d[o:o + 4]
            elif usage == 2 and f == 0x0e:
                bw += d[o:o + 4]
    io = base + l["index_offset"]
    idx = list(struct.unpack_from("<%dH" % ni, d, io))
    if idx and max(idx) >= nv:
        raise MeshError("index out of range in part %s" % part["name"])
    if len(bi) == 4 * nv and not bw:
        bw = bytearray(b"\xff\0\0\0") * nv          # one bone per vertex, no weights stored
    if len(bi) != 4 * nv or len(bw) != 4 * nv:
        bi, bw = None, None
    return {"positions": pos, "normals": nrm, "uvs": uv, "indices": idx, "bones": bone, "bi": bi, "bw": bw,
            "vertices": nv, "triangles": ni // 3}


def hide_parts(d, names):
    """Edited copy with the named parts hidden: every index of every level of detail of those parts is set to 0, so
    each triangle collapses to a point and nothing is drawn. Vertices, bones, skin and size stay as they are.
    Returns (bytes, [(offset, length)] changed)."""
    m = parse(d)
    by = {p["name"]: p for p in m["parts"]}
    out, spans = bytearray(d), []
    for n in names:
        if n not in by:
            raise MeshError("no part %s in this model" % n)
        for l in by[n]["lods"]:
            o, k = l["offset"] + l["index_offset"], l["indices"] * 2
            out[o:o + k] = bytes(k)
            spans.append((o, k))
    return bytes(out), spans


def verify_hidden(orig, new, names):
    """Same size, still parses, the named parts draw nothing, and no byte changed outside their index lists."""
    problems = []
    if len(orig) != len(new):
        return {"ok": False, "problems": ["size changed"]}
    try:
        mo, mn = parse(orig), parse(new)
    except MeshError as ex:
        return {"ok": False, "problems": ["edited model does not parse: %s" % ex]}
    allowed = []
    for po, pn in zip(mo["parts"], mn["parts"]):
        if po["name"] in names:
            for l in po["lods"]:
                o, k = l["offset"] + l["index_offset"], l["indices"] * 2
                allowed.append((o, o + k))
                if any(new[o:o + k]):
                    problems.append("%s still has triangles" % po["name"])
    stray = 0
    for i in range(len(orig)):
        if orig[i] != new[i] and not any(a <= i < b for a, b in allowed):
            stray += 1
    if stray:
        problems.append("%d bytes changed outside the hidden parts" % stray)
    return {"ok": not problems, "problems": problems, "hidden_parts": sorted(names)}


# ---------------------------------------------------------------- pieces (Part Editor: finer than parts)
# A piece is a connected chunk of one part (a pouch, a strap, a plate): triangles that share vertices, with vertices
# at the same spot welded together (UV seams split them in the file). Every level of detail has its own vertices, so a
# piece can be moved or hidden only when each level has a chunk in the same place and of about the same size;
# otherwise it can still be coloured (a texture edit).
MAX_MOVE = 0.20          # metres per axis: pouches and plates shift on the gear, they don't fly off


def _chunks(dec):
    pos, idx = dec["positions"], dec["indices"]
    nv = len(pos) // 3
    parent = list(range(nv))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra
    weld = {}
    for v in range(nv):
        k = (round(pos[3 * v] * 2000), round(pos[3 * v + 1] * 2000), round(pos[3 * v + 2] * 2000))   # 0.5 mm
        if k in weld:
            union(weld[k], v)
        else:
            weld[k] = v
    for t in range(0, len(idx) - 2, 3):
        union(idx[t], idx[t + 1])
        union(idx[t], idx[t + 2])
    groups = {}
    for t in range(0, len(idx) - 2, 3):
        r = find(idx[t])
        g = groups.get(r)
        if g is None:
            g = groups[r] = {"first": t // 3, "tris": [], "verts": set()}
        g["tris"].append(t // 3)
        g["verts"].update(idx[t:t + 3])
    out = []
    for g in groups.values():
        vs = sorted(g["verts"])
        lo = [min(pos[3 * v + k] for v in vs) for k in range(3)]
        hi = [max(pos[3 * v + k] for v in vs) for k in range(3)]
        g.update(verts=vs, lo=lo, hi=hi, c=[(lo[k] + hi[k]) / 2 for k in range(3)], size=max(hi[k] - lo[k] for k in range(3)))
        out.append(g)
    out.sort(key=lambda g: g["first"])
    return out


def _match(g, cands):
    """The chunk of another level of detail that is the same piece: same place, about the same size, and clearly
    the nearest (a lower level that merged the pouch into the vest has none)."""
    best, d1, d2 = None, 1e9, 1e9
    for h in cands:
        d = max(abs(g["c"][k] - h["c"][k]) for k in range(3))
        if d < d1:
            best, d1, d2 = h, d, d1
        elif d < d2:
            d2 = d
    if best is None:
        return None
    tol = 0.01 + 0.15 * g["size"]
    if d1 > tol or not (0.6 * g["size"] - 0.005 <= best["size"] <= 1.6 * g["size"] + 0.005) or d2 < d1 + 0.5 * tol:
        return None
    return best


def _occupied(g, dec, pad=0.003):
    """Does this level of detail have any geometry where the piece is? (Merged into a bigger chunk: yes.
    Left out at this distance: no, and then there is nothing there to move or hide.)"""
    pos, lo, hi = dec["positions"], [v - pad for v in g["lo"]], [v + pad for v in g["hi"]]
    for i in range(0, len(pos), 3):
        if lo[0] <= pos[i] <= hi[0] and lo[1] <= pos[i + 1] <= hi[1] and lo[2] <= pos[i + 2] <= hi[2]:
            return True
    return False


def _levels_of(d, part):
    decs = [decode(d, part, k) for k in range(len(part["lods"]))]
    return decs, [_chunks(x) for x in decs]


def _follow(g0, decs, levels):
    """The piece in every level: a chunk, or None where that level leaves it out. Raises if a level merged it."""
    out = [g0]
    for k in range(1, len(levels)):
        h = _match(g0, levels[k])
        if h is None and _occupied(g0, decs[k]):
            raise MeshError("this piece can't be moved or hidden: a simpler distance version of the model joins it to other parts")
        out.append(h)
    return out


def _twin(part_name, parts):
    """Vests and shirts come as two versions of one piece (Fully_Visible, and Partially_Visible for under a jacket)."""
    for a, b in (("Fully_Visible", "Partially_Visible"), ("Partially_Visible", "Fully_Visible")):
        if a.lower() in part_name.lower():
            want = re.sub(a, b, part_name, flags=re.I)
            return next((p for p in parts if p["name"].lower() == want.lower()), None)
    return None


def pieces(d, part_name, top=80):
    """Pieces of one part, biggest first: [{id, tris, size, centre, editable, why}]. id = the piece's first triangle
    in the most detailed level (stable for the same game file)."""
    m = parse(d)
    part = next((p for p in m["parts"] if p["name"] == part_name), None)
    if part is None:
        raise MeshError("no part %s in this model" % part_name)
    decs, levels = _levels_of(d, part)
    out = []
    for g in levels[0]:
        why = ""
        try:
            _follow(g, decs, levels)
        except MeshError:
            why = "a simpler distance version of the model joins it to other parts"
        out.append({"id": g["first"], "tris": len(g["tris"]), "size": round(g["size"], 4), "centre": [round(v, 4) for v in g["c"]],
                    "editable": not why, "why": why})
    out.sort(key=lambda x: -x["tris"])
    return {"part": part_name, "count": len(out), "pieces": out[:top], "lods": len(levels)}


def _pos_attr(part):
    for at in part["attrs"]:
        if at["usage"] == 0:
            return at
    raise MeshError("part has no positions")


def edit_pieces(d, edits):
    """edits: [{part, id, hide, move:[dx, dy, dz] metres}]. Each piece is found in every level of detail; moving
    shifts its vertices there, hiding collapses its triangles there. Returns (bytes, [(offset, length)] changed)."""
    m = parse(d)
    by = {p["name"]: p for p in m["parts"]}
    out, spans = bytearray(d), []
    for e in edits:
        part = by.get(e.get("part"))
        if part is None:
            raise MeshError("no part %s in this model" % e.get("part"))
        mv = [float(v) for v in (e.get("move") or [0, 0, 0])][:3]
        if len(mv) != 3 or any(v != v or abs(v) > MAX_MOVE + 1e-9 for v in mv):
            raise MeshError("a piece can move at most %d cm on each axis" % round(MAX_MOVE * 100))
        hide = bool(e.get("hide"))
        if not hide and not any(mv):
            continue
        decs, levels = _levels_of(d, part)
        g0 = next((g for g in levels[0] if g["first"] == int(e.get("id", -1))), None)
        if g0 is None:
            raise MeshError("no such piece in %s" % part["name"])
        jobs = [(part, _follow(g0, decs, levels))]
        twin = _twin(part["name"], m["parts"])
        if twin is not None:                 # the same pouch in the other version of the vest, when it has one
            tdecs, tlev = _levels_of(d, twin)
            t0 = _match(g0, tlev[0])
            if t0 is not None:
                try:
                    jobs.append((twin, _follow(t0, tdecs, tlev)))
                except MeshError:
                    pass
        for prt, chain in jobs:
            at = _pos_attr(prt)
            for l, g in zip(prt["lods"], chain):
                if g is None:
                    continue
                if hide:
                    io = l["offset"] + l["index_offset"]
                    for t in g["tris"]:
                        out[io + 6 * t:io + 6 * t + 6] = bytes(6)
                        spans.append((io + 6 * t, 6))
                if any(mv):
                    base = l["offset"] + (l["stream1"] if at["stream"] else 0)
                    stride = prt["strides"][at["stream"]]
                    for v in g["verts"]:
                        o = base + v * stride + at["offset"]
                        f = at["fmt"]
                        if f == 0x0b:
                            x, y, z, w = struct.unpack_from("<4h", out, o)
                            sc = (w or 1) / 32768.0
                            nx, ny, nz = (round((c * sc + dv) / sc) for c, dv in zip((x, y, z), mv))
                            if max(abs(nx), abs(ny), abs(nz)) > 32767:
                                raise MeshError("moved too far for this model's number format")
                            struct.pack_into("<4h", out, o, nx, ny, nz, w)
                            spans.append((o, 6))
                        elif f in (0x03, 0x06):
                            x, y, z = struct.unpack_from("<3f", out, o)
                            struct.pack_into("<3f", out, o, x + mv[0], y + mv[1], z + mv[2])
                            spans.append((o, 12))
                        else:
                            raise MeshError("this model's vertex format can't be moved")
    return bytes(out), spans


def verify_spans(orig, new, spans):
    """Same size, still parses, and no byte changed outside the given spans."""
    if len(orig) != len(new):
        return {"ok": False, "problems": ["size changed"]}
    try:
        parse(new)
    except MeshError as ex:
        return {"ok": False, "problems": ["edited model does not parse: %s" % ex]}
    ok = bytearray(len(orig))
    for o, k in spans:
        ok[o:o + k] = b"\1" * k
    stray = sum(1 for i in range(len(orig)) if orig[i] != new[i] and not ok[i])
    return {"ok": not stray, "problems": ["%d bytes changed outside the edited pieces" % stray] if stray else []}
