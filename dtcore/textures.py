"""
Textures: the DDS header table at the end of sdf.sdftoc, rebuilding .dds files from
'C' entries, and slicing a .dds down to small mips for fast previews.

Layout found in Division 1 (TOC v22):
  * After the zlib-compressed tree, sdf.sdftoc holds a list of 48-byte package records
    (each starting with "massive\\0"), followed by 152-byte slots. Each slot is
    u32 length (128, or 148 with a DX10 extension) + a normal DDS header ("DDS " + 124 bytes).
  * A 'C' entry stores the slot index (1 byte with flag 1, or u16 with flag 2) and two
    chunks: chunk 1 = the large mips, chunk 2 = the small-mip tail.
  * Square textures split on a mip boundary, so chunk1 + chunk2 is the whole chain.
    For non-square textures chunk 2 is a fixed-size packed tail, so only the mips that
    sit whole at the start of chunk 1 are written out (still a valid .dds).
"""
import struct

DXGI = {  # dxgi format: (name, block compressed?, bytes per block or per pixel)
    2: ("R32G32B32A32_FLOAT", False, 16), 10: ("R16G16B16A16_FLOAT", False, 8), 11: ("R16G16B16A16_UNORM", False, 8),
    16: ("R32G32_FLOAT", False, 8), 24: ("R10G10B10A2_UNORM", False, 4), 26: ("R11G11B10_FLOAT", False, 4),
    28: ("R8G8B8A8_UNORM", False, 4), 29: ("R8G8B8A8_UNORM_SRGB", False, 4), 34: ("R16G16_FLOAT", False, 4),
    35: ("R16G16_UNORM", False, 4), 41: ("R32_FLOAT", False, 4), 49: ("R8G8_UNORM", False, 2),
    54: ("R16_FLOAT", False, 2), 56: ("R16_UNORM", False, 2), 61: ("R8_UNORM", False, 1), 65: ("A8_UNORM", False, 1),
    71: ("BC1_UNORM", True, 8), 72: ("BC1_UNORM_SRGB", True, 8), 74: ("BC2_UNORM", True, 16),
    75: ("BC2_UNORM_SRGB", True, 16), 77: ("BC3_UNORM", True, 16), 78: ("BC3_UNORM_SRGB", True, 16),
    80: ("BC4_UNORM", True, 8), 81: ("BC4_SNORM", True, 8), 83: ("BC5_UNORM", True, 16), 84: ("BC5_SNORM", True, 16),
    87: ("B8G8R8A8_UNORM", False, 4), 88: ("B8G8R8X8_UNORM", False, 4), 91: ("B8G8R8A8_UNORM_SRGB", False, 4),
    95: ("BC6H_UF16", True, 16), 96: ("BC6H_SF16", True, 16), 98: ("BC7_UNORM", True, 16), 99: ("BC7_UNORM_SRGB", True, 16),
}
FOURCC = {b"DXT1": ("BC1", True, 8), b"DXT2": ("BC2", True, 16), b"DXT3": ("BC2", True, 16),
          b"DXT4": ("BC3", True, 16), b"DXT5": ("BC3", True, 16), b"ATI1": ("BC4", True, 8), b"BC4U": ("BC4", True, 8),
          b"BC4S": ("BC4_SNORM", True, 8), b"ATI2": ("BC5", True, 16), b"BC5U": ("BC5", True, 16),
          b"BC5S": ("BC5_SNORM", True, 16)}


def header_table(toc, tree_start):
    """List of DDS headers (bytes, or None for an empty slot) from the end of sdf.sdftoc."""
    j = toc.rfind(b"massive\0", 0, tree_start)
    if j < 0:
        return []
    tail = toc[j + 48:tree_start]
    out = []
    for p in range(0, len(tail) - 151, 152):
        n = struct.unpack_from("<I", tail, p)[0]
        h = tail[p + 4:p + 4 + n]
        out.append(h if n in (128, 148) and h[:4] == b"DDS " else None)
    return out


def describe(h):
    if len(h) < 128 or h[:4] != b"DDS ":
        raise ValueError("not a DDS header")
    _, _, _, hh, ww, _, depth, mips = struct.unpack_from("<4s7I", h, 0)
    pff = struct.unpack_from("<I", h, 80)[0]
    fourcc = h[84:88]
    bits = struct.unpack_from("<I", h, 88)[0]
    masks = struct.unpack_from("<4I", h, 92)
    caps2 = struct.unpack_from("<I", h, 112)[0]
    dx = struct.unpack_from("<5I", h, 128) if fourcc == b"DX10" and len(h) >= 148 else None
    if dx:
        name, blk, bpb = DXGI.get(dx[0], ("DXGI_%d" % dx[0], None, None))
    elif pff & 4 and fourcc in FOURCC:
        name, blk, bpb = FOURCC[fourcc]
    elif pff & 4:
        name, blk, bpb = "FOURCC_" + fourcc.decode("latin-1"), None, None
    elif bits:
        kind = "RGBA" if pff & 0x40 and pff & 1 else "RGB" if pff & 0x40 else "L" if pff & 0x20000 else "A" if pff & 2 else "?"
        name, blk, bpb = "%s%d" % (kind, bits), False, bits // 8
    else:
        name, blk, bpb = "unknown", None, None
    cube = bool(caps2 & 0x200)
    vol = bool(caps2 & 0x200000)
    layers = (6 if cube else 1) * (max(1, dx[3]) if dx else 1)
    return {"width": ww, "height": hh, "depth": max(1, depth) if vol else 1, "mips": max(1, mips),
            "format": name, "block": blk, "bpb": bpb, "layers": layers, "cube": cube, "volume": vol,
            "dxgi": dx[0] if dx else None, "fourcc": fourcc.decode("latin-1") if pff & 4 else None,
            "masks": list(masks), "bits": bits, "pf_flags": pff, "header_size": 148 if dx else 128}


def mip_sizes(info):
    w, h, d = info["width"], info["height"], info["depth"]
    out = []
    for _ in range(info["mips"]):
        if info["block"]:
            s = max(1, (w + 3) // 4) * max(1, (h + 3) // 4) * info["bpb"] * d
        else:
            s = w * h * info["bpb"] * d
        out.append((w, h, s))
        w, h, d = max(1, w // 2), max(1, h // 2), max(1, d // 2)
    return out


def _set_mips(h, n):
    hdr = bytearray(h)
    struct.pack_into("<I", hdr, 28, n)
    flags = struct.unpack_from("<I", hdr, 8)[0]
    flags = (flags | 0x20000) if n > 1 else (flags & ~0x20000)
    struct.pack_into("<I", hdr, 8, flags)
    return hdr


def build_dds(h, c1, c2):
    """Rebuild a .dds from the header-table entry and the two decoded chunks.
    Chunk 2 is the last part of the normal mip chain (87 blocks for 2D textures), so
    header + chunk1 + chunk2 is the complete file. Returns (dds_bytes, mips_written)."""
    info = describe(h)
    if not info["bpb"]:
        raise ValueError("texture format %s not supported" % info["format"])
    ms = mip_sizes(info)
    chain = sum(s for _, _, s in ms) * info["layers"]
    if len(c1) + len(c2) != chain:
        raise ValueError("texture data (%d bytes) does not match its header (%d)" % (len(c1) + len(c2), chain))
    return bytes(h) + bytes(c1) + bytes(c2), info["mips"]


def slice_dds(dds, max_dim):
    """Return a smaller .dds holding only the mips whose larger side <= max_dim (at least the
    smallest one available). Cubemaps, arrays and volumes are returned as the first face/layer."""
    if dds[:4] != b"DDS ":
        raise ValueError("not a DDS file")
    info = describe(dds[:148])
    if not info["bpb"]:
        return dds, info
    hs = info["header_size"]
    ms = mip_sizes(info)
    avail = len(dds) - hs
    # mips actually present for layer 0
    start = acc = 0
    have = []
    for w, h, s in ms:
        if acc + s > avail:
            break
        have.append((w, h, s, acc))
        acc += s
    if not have:
        raise ValueError("DDS has no complete mip level")
    pick = [m for m in have if max(m[0], m[1]) <= max_dim] or [have[-1]]
    w0, h0, _, start = pick[0]
    end = pick[-1][3] + pick[-1][2]
    hdr = _set_mips(dds[:hs], len(pick))
    struct.pack_into("<II", hdr, 12, h0, w0)
    caps2 = struct.unpack_from("<I", hdr, 112)[0] & ~0xFE00
    struct.pack_into("<I", hdr, 112, caps2)
    if hs == 148:
        struct.pack_into("<I", hdr, 140, 1)          # array size 1
        misc = struct.unpack_from("<I", hdr, 136)[0] & ~0x4
        struct.pack_into("<I", hdr, 136, misc)
    out = bytes(hdr) + dds[hs + start:hs + end]
    info2 = dict(info, width=w0, height=h0, mips=len(pick), layers=1, cube=False)
    return out, info2


def build_tail_only(h, c1_size, c2):
    """Low-res .dds from chunk 2 alone (used when chunk 1, the large mips, is not shipped):
    the whole mip levels that fall inside chunk 2. Returns (dds_bytes, info)."""
    info = describe(h)
    if not info["bpb"] or info["layers"] != 1:
        raise ValueError("no low-res fallback for this texture")
    ms = mip_sizes(info)
    if c1_size + len(c2) != sum(s for _, _, s in ms):
        raise ValueError("no low-res fallback for this texture")
    acc = 0
    for k, (w, hh, s) in enumerate(ms):
        if acc >= c1_size:
            hdr = _set_mips(h, len(ms) - k)
            struct.pack_into("<II", hdr, 12, hh, w)
            return bytes(hdr) + bytes(c2[acc - c1_size:]), dict(info, width=w, height=hh, mips=len(ms) - k)
        acc += s
    raise ValueError("no low-res fallback for this texture")
