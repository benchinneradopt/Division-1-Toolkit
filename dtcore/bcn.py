"""
Block decoders (BC1-BC5, BC7) and simple pixel formats, in pure Python.

Used to check replacement textures (transparency, brightness) on a sample of blocks, so
it only needs to be correct, not fast. decode_block(fmt, data, offset) -> 16 RGBA tuples.
"""
import struct

BLOCK_BYTES = {"BC1": 8, "BC2": 16, "BC3": 16, "BC4": 8, "BC4S": 8, "BC5": 16, "BC5S": 16, "BC7": 16}
PIXEL_BYTES = {"RGBA8": 4, "BGRA8": 4, "BGRX8": 4, "R8": 1, "RG8": 2, "A8": 1}

DXGI_FMT = {71: "BC1", 72: "BC1", 74: "BC2", 75: "BC2", 77: "BC3", 78: "BC3", 80: "BC4", 81: "BC4S", 83: "BC5", 84: "BC5S",
            98: "BC7", 99: "BC7", 28: "RGBA8", 29: "RGBA8", 87: "BGRA8", 88: "BGRX8", 91: "BGRA8", 61: "R8", 65: "A8", 49: "RG8"}
FOURCC_FMT = {b"DXT1": "BC1", b"DXT2": "BC2", b"DXT3": "BC2", b"DXT4": "BC3", b"DXT5": "BC3", b"ATI1": "BC4",
              b"BC4U": "BC4", b"BC4S": "BC4S", b"ATI2": "BC5", b"BC5U": "BC5", b"BC5S": "BC5S"}


def fmt_of(info):
    """Short format name from textures.describe() output, or None if not checkable."""
    if info.get("dxgi") is not None:
        return DXGI_FMT.get(info["dxgi"])
    if info.get("fourcc"):
        return FOURCC_FMT.get(info["fourcc"].encode("latin-1"))
    bits, m = info.get("bits"), info.get("masks") or [0, 0, 0, 0]
    if bits == 32 and m[:3] == [0xFF, 0xFF00, 0xFF0000]:
        return "RGBA8"
    if bits == 32 and m[:3] == [0xFF0000, 0xFF00, 0xFF]:
        return "BGRA8" if m[3] else "BGRX8"
    if bits == 8 and m[0] == 0xFF:
        return "R8"
    return None


def _565(c):
    r, g, b = (c >> 11) & 31, (c >> 5) & 63, c & 31
    return ((r << 3) | (r >> 2), (g << 2) | (g >> 4), (b << 3) | (b >> 2))


def _color(d, s, four):
    c0, c1 = struct.unpack_from("<HH", d, s)
    p0, p1 = _565(c0), _565(c1)
    if c0 > c1 or four:
        p2 = tuple((2 * a + b + 1) // 3 for a, b in zip(p0, p1)) + (255,)
        p3 = tuple((a + 2 * b + 1) // 3 for a, b in zip(p0, p1)) + (255,)
    else:
        p2 = tuple((a + b) >> 1 for a, b in zip(p0, p1)) + (255,)
        p3 = (0, 0, 0, 0)
    pal = (p0 + (255,), p1 + (255,), p2, p3)
    idx = struct.unpack_from("<I", d, s + 4)[0]
    return [pal[(idx >> (2 * i)) & 3] for i in range(16)]


def _alpha(d, s, signed=False):
    a0, a1 = d[s], d[s + 1]
    if signed:
        a0 = (a0 - 256 if a0 > 127 else a0) + 128
        a1 = (a1 - 256 if a1 > 127 else a1) + 128
    pal = [a0, a1]
    if a0 > a1:
        pal += [((7 - i) * a0 + i * a1 + 3) // 7 for i in range(1, 7)]
    else:
        pal += [((5 - i) * a0 + i * a1 + 2) // 5 for i in range(1, 5)] + [0, 255]
    bits = int.from_bytes(d[s + 2:s + 8], "little")
    return [pal[(bits >> (3 * i)) & 7] for i in range(16)]


# ---- BC7 ----
P2 = "0011001100110011000100010001000101110111011101110001001100110111000000010001001100110111011111110001001101111111000000010011011100000000000100110011011111111111000000010111111100000000000101110001011111111111000000001111111100001111111111110000000000001111000010001110111101110001000000000000000010001110011100110001000000110001000000000000100011001110000000001000110001110011001100010011000100010000000010001000110001100110011001100011011001101100000101111110100000001111111100000111000110001110001110011001110001010101010101010000111100001111010110100101101000110011110011000011110000111100010101011010101001101001011010010101101010100101011100111100111000010011110010000011001001001100001110111101110001101001100101100011110011000011011001101001100100000110011000000100111001000000001001110010000000000010011100100000010011100100011011001001001100110110110010010110001110011100001110011100011001101100110010010110001100111001011111101000000100011000111001110000111100110011001100111111000000100010111011100100010001110111"
P3 = "0011001102212222000100112211222100002001221122110222002200110111000000001122112200110011002200220022002211111111001100112211221100000000111122220000111111112222000011112222222200120012001200120112011201120112012201220122012200110112112212220011200122002220000100110112112201110011200122000000112211221122002200220022111101110111022202220001000122212221000000110122012200001100221022100122012200110000001200121122222201101221122101100000011012211221002211021102002201100110200222220011012201220011000020002211222100000002112212220222002200120011001100120022022201200120012001200000111122220000012012012012012001202012120101200011220011220011001111222200001101010101222222220000000021212121002211220022112200220011002200110220122102201221010122222222010100002121212121210101010101012222022201110222011100021112000211120000211221122112022201110111022200021112111200020110011001102222000000002112211201100110222222220022001100110022002211221122002200000000000021120002000100020001022212220222122201012222222222220111201122012220"
A2 = [15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 2, 8, 2, 2, 8, 8, 15, 2, 8, 2, 2, 8, 8, 2, 2,
      15, 15, 6, 8, 2, 8, 15, 15, 2, 8, 2, 2, 2, 15, 15, 6, 6, 2, 6, 8, 15, 15, 2, 2, 15, 15, 15, 15, 15, 2, 2, 15]
A3A = [3, 3, 15, 15, 8, 3, 15, 15, 8, 8, 6, 6, 6, 5, 3, 3, 3, 3, 8, 15, 3, 3, 6, 10, 5, 8, 8, 6, 8, 5, 15, 15,
       8, 15, 3, 5, 6, 10, 8, 15, 15, 3, 15, 5, 15, 15, 15, 15, 3, 15, 5, 5, 5, 8, 5, 10, 5, 10, 8, 13, 15, 12, 3, 3]
A3B = [15, 8, 8, 3, 15, 15, 3, 8, 15, 15, 15, 15, 15, 15, 15, 8, 15, 8, 15, 3, 15, 8, 15, 8, 3, 15, 6, 10, 15, 15, 10, 8,
       15, 3, 15, 10, 10, 8, 9, 10, 6, 15, 8, 15, 3, 6, 6, 8, 15, 3, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 3, 15, 15, 8]
WEIGHTS = {2: [0, 21, 43, 64], 3: [0, 9, 18, 27, 37, 46, 55, 64], 4: [0, 4, 9, 13, 17, 21, 26, 30, 34, 38, 43, 47, 51, 55, 60, 64]}
# NS, PB, RB, ISB, CB, AB, EPB, SPB, IB, IB2
MODES = [(3, 4, 0, 0, 4, 0, 1, 0, 3, 0), (2, 6, 0, 0, 6, 0, 0, 1, 3, 0), (3, 6, 0, 0, 5, 0, 0, 0, 2, 0),
         (2, 6, 0, 0, 7, 0, 1, 0, 2, 0), (1, 0, 2, 1, 5, 6, 0, 0, 2, 3), (1, 0, 2, 0, 7, 8, 0, 0, 2, 2),
         (1, 0, 0, 0, 7, 7, 1, 0, 4, 0), (2, 6, 0, 0, 5, 5, 1, 0, 2, 0)]


def _bc7(d, s):
    v = int.from_bytes(d[s:s + 16], "little")
    pos = [0]

    def bit(n):
        r = (v >> pos[0]) & ((1 << n) - 1)
        pos[0] += n
        return r
    mode = 0
    while mode < 8 and not bit(1):
        mode += 1
    if mode >= 8:
        return [(0, 0, 0, 0)] * 16
    NS, PB, RB, ISB, CB, AB, EPB, SPB, IB, IB2 = MODES[mode]
    part, rot, isb = bit(PB), bit(RB), bit(ISB)
    ep = [[0, 0, 0, 255] for _ in range(NS * 2)]
    for c in range(3):
        for i in range(NS * 2):
            ep[i][c] = bit(CB)
    if AB:
        for i in range(NS * 2):
            ep[i][3] = bit(AB)
    cb, ab = CB, AB
    if EPB:
        for i in range(NS * 2):
            p = bit(1)
            for c in range(4):
                ep[i][c] = (ep[i][c] << 1) | p
        cb += 1
        ab += 1 if ab else 0
    if SPB:
        for j in range(NS):
            p = bit(1)
            for i in (2 * j, 2 * j + 1):
                for c in range(4):
                    ep[i][c] = (ep[i][c] << 1) | p
        cb += 1
        ab += 1 if ab else 0

    def expand(x, b):
        x <<= 8 - b
        return x | (x >> b)
    for e in ep:
        for c in range(3):
            e[c] = expand(e[c], cb)
        e[3] = expand(e[3], ab) if ab else 255

    def subset(i):
        return 0 if NS == 1 else int(P2[part * 16 + i]) if NS == 2 else int(P3[part * 16 + i])

    def anchor(i):
        return i == 0 or (NS == 2 and i == A2[part]) or (NS == 3 and i in (A3A[part], A3B[part]))
    idx1 = [bit(IB - 1 if anchor(i) else IB) for i in range(16)]
    idx2 = [bit(IB2 - 1 if i == 0 else IB2) for i in range(16)] if IB2 else None
    out = []
    for i in range(16):
        sub = subset(i)
        e0, e1 = ep[sub * 2], ep[sub * 2 + 1]
        ci, cbits, ai, abits = idx1[i], IB, idx1[i], IB
        if IB2:
            if isb:
                ci, cbits = idx2[i], IB2
            else:
                ai, abits = idx2[i], IB2
        wc, wa = WEIGHTS[cbits][ci], WEIGHTS[abits][ai]
        px = [((64 - wc) * e0[c] + wc * e1[c] + 32) >> 6 for c in range(3)]
        px.append(((64 - wa) * e0[3] + wa * e1[3] + 32) >> 6)
        if rot:
            k = rot - 1
            px[3], px[k] = px[k], px[3]
        out.append(tuple(px))
    return out


def decode_block(fmt, d, s):
    """16 RGBA pixels (row by row) of one 4x4 block."""
    if fmt == "BC1":
        return _color(d, s, False)
    if fmt == "BC2":
        col = _color(d, s + 8, True)
        a = [((d[s + (i >> 1)] >> ((i & 1) * 4)) & 15) * 17 for i in range(16)]
        return [c[:3] + (a[i],) for i, c in enumerate(col)]
    if fmt == "BC3":
        col = _color(d, s + 8, True)
        a = _alpha(d, s)
        return [c[:3] + (a[i],) for i, c in enumerate(col)]
    if fmt in ("BC4", "BC4S"):
        r = _alpha(d, s, fmt == "BC4S")
        return [(x, x, x, 255) for x in r]
    if fmt in ("BC5", "BC5S"):
        r, g = _alpha(d, s, fmt == "BC5S"), _alpha(d, s + 8, fmt == "BC5S")
        return [(r[i], g[i], 255, 255) for i in range(16)]
    if fmt == "BC7":
        return _bc7(d, s)
    raise ValueError("no decoder for " + fmt)


def decode_pixel(fmt, d, o):
    if fmt == "RGBA8":
        return tuple(d[o:o + 4])
    if fmt == "BGRA8":
        return (d[o + 2], d[o + 1], d[o], d[o + 3])
    if fmt == "BGRX8":
        return (d[o + 2], d[o + 1], d[o], 255)
    if fmt == "R8":
        return (d[o], d[o], d[o], 255)
    if fmt == "A8":
        return (255, 255, 255, d[o])
    if fmt == "RG8":
        return (d[o], d[o + 1], 0, 255)
    raise ValueError("no decoder for " + fmt)
