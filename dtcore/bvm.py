"""
BVM: Snowdrop's binary value files used by most map data (.mbucket, .mbuilding,
.mgraphobject, .mcompoundnode ...). Layout: 0xFF 'BVM', a string table, then a binary
value tree. The string table (field names and string values) is decoded here; the value
tree is shown as hex until it is understood.

String table: count, then (length, bytes) per string. Numbers use 6 bits in the first
byte with 0x40 = "more bytes follow"; further bytes carry 7 bits with 0x80 = "more".
"""
import re

PATH_RX = re.compile(rb"rogue/[A-Za-z0-9_\-\[\]\(\),+& ./]{3,200}?\.[A-Za-z0-9]{2,16}(?![A-Za-z0-9])")


def _varint(d, p):
    b = d[p]
    p += 1
    v = b & 0x3F
    if not b & 0x40:
        return v, p
    shift = 6
    while True:
        b = d[p]
        p += 1
        v |= (b & 0x7F) << shift
        shift += 7
        if not b & 0x80:
            return v, p


def parse(data, max_strings=5000):
    if data[:4] != b"\xffBVM":
        raise ValueError("not a BVM file")
    n, p = _varint(data, 4)
    if n > max_strings:
        raise ValueError("string table too large")
    strings = []
    for _ in range(n):
        ln, p = _varint(data, p)
        s = data[p:p + ln]
        if len(s) != ln:
            raise ValueError("string table runs past the end")
        strings.append(s.decode("utf-8", errors="replace"))
        p += ln
    return {"strings": strings, "values_offset": p, "values_bytes": len(data) - p}


def references(data, strings=None):
    """File paths mentioned in the data (from the BVM string table when there is one)."""
    seen = []
    found = [s for s in strings if s.lower().startswith("rogue/") and "." in s] if strings else \
        [m.group(0).decode("latin-1") for m in PATH_RX.finditer(data)]
    for s in found:
        s = s.strip()
        if s not in seen:
            seen.append(s)
    return seen[:500]


def describe(data):
    info = {"kind": "binary", "magic": data[:4].hex()}
    if data[:4] == b"\xffBVM":
        info["kind"] = "BVM"
        try:
            t = parse(data)
            strings = t["strings"]
            info["keys"] = [s for s in strings if re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", s)]
            info["strings"] = strings[:400]
            info["values_bytes"] = t["values_bytes"]
            info["values_hex"] = data[t["values_offset"]:t["values_offset"] + 512].hex(" ")
        except Exception as ex:
            info["error"] = str(ex)
    elif data[:4].isalpha():
        info["magic"] = data[:4].decode("latin-1")
    info["references"] = references(data, info.get("strings"))
    info["hex"] = data[:512].hex(" ")
    info["bytes"] = len(data)
    return info
