"""
Gear Visibility (research): hide parts of your character's gear, such as the backpack or the
weapon stowed on it, by shrinking bones in the gear model (.mmb).

What we know about character gear models (all 1,217 player gear and vanity models parse):
  "MMB" 0x0B, u32 (unknown), u32 bone count, then per bone:
  u16 name length, name, 16 floats (4x4 local matrix, row-major, translation in 12..14, relative
  to the parent), i16 parent index (-1 = root). Mesh parts follow (not decoded yet).
  Backpack models carry their own attach points: Backpack, Backpack_Weapon_Attach (the stowed
  weapon), Backpack_Pouch, _Knife, _Bottle, _Gasmask_Attach, _SkillItem1/2_Attach, ...

The edit: scale the rotation part of the chosen bones' matrices to 0.001, keeping the position.
Anything attached to such a bone is drawn at 1/1000 of its size. The file keeps its size and only
those floats change.

LOCKED: building and checking edited copies works, but this version can't install them into the
game. Gear edits are only player backpack models, and only backpack bones and attach points.
"""
import math
import os
import re
import struct

LOCKED = True
LOCK_REASON = ("Research only in this version. Edited models can be built and checked, but not installed into "
               "the game. This unlocks once cosmetic texture packs are confirmed to work in game.")
SCALE = 0.001
GEAR_RX = re.compile(r"^rogue/baked/art/\[characters\]/\[assets\]/\[(male|female)\]/\[(gear|vanity)\]/.+\.mmb$")
BACKPACK_RX = re.compile(r"^rogue/baked/art/\[characters\]/\[assets\]/\[(male|female)\]/\[gear\]/\[backpacks\]/.+\.mmb$")
CORE = re.compile(r"^(Hips|Spine\d*|Neck\d*|Head|(Left|Right)(Shoulder|Arm|ForeArm|Hand|UpLeg|Leg|Foot|ToeBase).*)$")
LABELS = {
    "Backpack": "Backpack bone: everything attached to it, possibly the bag itself",
    "Backpack_Weapon_Attach": "Stowed weapon",
    "Backpack_Pouch": "Pouch", "Backpack_Knife": "Knife", "Backpack_Bottle": "Bottle",
    "Backpack_Gasmask_Attach": "Gas mask", "Backpack_HazmatBag_Attach": "Hazmat bag",
    "Backpack_SkillItem1_Attach": "Skill item 1", "Backpack_SkillItem2_Attach": "Skill item 2",
    "Backpack_GrapplingHook_Attach": "Grappling hook",
}


def parse(d):
    """Bones of a character gear model: list of dicts (name, parent, matrix, offset of the matrix)."""
    if d[:4] != b"MMB\x0b":
        raise ValueError("not a character model (.mmb v11)")
    _, count = struct.unpack_from("<II", d, 4)
    if count > 512:
        raise ValueError("too many bones")
    p, bones = 12, []
    for i in range(count):
        n = struct.unpack_from("<H", d, p)[0]
        name = d[p + 2:p + 2 + n]
        if not 0 < n < 200 or not re.match(rb"^[\x20-\x7e]+$", name):
            raise ValueError("unexpected bone record")
        off = p + 2 + n
        m = list(struct.unpack_from("<16f", d, off))
        parent = struct.unpack_from("<h", d, off + 64)[0]
        if not -1 <= parent < i or abs(m[15] - 1) > 1e-3 or any(abs(m[k]) > 1e-3 for k in (3, 7, 11)):
            raise ValueError("unexpected bone matrix")
        bones.append({"index": i, "name": name.decode("ascii"), "parent": parent, "matrix": m, "offset": off})
        p = off + 66
    return bones


def _mul(a, b):
    """Row-vector convention: world = local * parent_world."""
    return [sum(a[r * 4 + k] * b[k * 4 + c] for k in range(4)) for r in range(4) for c in range(4)]


def world_positions(bones):
    world = []
    for b in bones:
        w = b["matrix"] if b["parent"] < 0 else _mul(b["matrix"], world[b["parent"]])
        world.append(w)
    return [[w[12], w[13], w[14]] for w in world]


def hideable(name, bones):
    """Indices of bones that may be hidden: backpack bones and attach points of backpack models."""
    if not BACKPACK_RX.match(name):
        return set()
    out = set()
    under = set()
    for b in bones:
        if b["name"] == "Backpack" or (b["parent"] in under):
            under.add(b["index"])
    for b in bones:
        nm = b["name"]
        if CORE.match(nm):
            continue
        if b["index"] in under or nm.startswith("Backpack") or nm.endswith("_Attach"):
            out.add(b["index"])
    return out


def describe(name, d):
    bones = parse(d)
    pos = world_positions(bones)
    ok = hideable(name, bones)
    return {"name": name, "player_gear": bool(GEAR_RX.match(name)), "backpack": bool(BACKPACK_RX.match(name)),
            "bones": [{"index": b["index"], "name": b["name"], "parent": b["parent"], "pos": [round(v, 4) for v in pos[b["index"]]],
                       "hideable": b["index"] in ok, "label": LABELS.get(b["name"], "")} for b in bones],
            "locked": LOCKED, "lock_reason": LOCK_REASON}


def edit(name, d, hide):
    """Edited copy with the chosen bones shrunk. Returns (bytes, report)."""
    if not GEAR_RX.match(name):
        raise ValueError("Only player gear models can be edited.")
    bones = parse(d)
    ok = hideable(name, bones)
    by_name = {b["name"]: b for b in bones}
    chosen = []
    for h in hide:
        b = by_name.get(h)
        if not b:
            raise ValueError("no bone %s in this model" % h)
        if b["index"] not in ok:
            raise ValueError("%s can't be hidden (only backpack bones and attach points)" % h)
        chosen.append(b)
    if not chosen:
        raise ValueError("Pick at least one part to hide.")
    out = bytearray(d)
    changed = []
    for b in chosen:
        m = list(b["matrix"])
        for k in (0, 1, 2, 4, 5, 6, 8, 9, 10):
            m[k] *= SCALE
        struct.pack_into("<16f", out, b["offset"], *m)
        changed.append({"bone": b["name"], "offset": b["offset"], "bytes": 64})
    new = bytes(out)
    report = verify(name, d, new, [b["name"] for b in chosen])
    report["changed"] = changed
    return new, report


def verify(name, orig, new, hidden):
    """Check an edited model: same size, parses, and only the chosen bones' rotation/scale floats changed."""
    problems = []
    if len(orig) != len(new):
        problems.append("size changed")
    try:
        nb = parse(new)
        ob = parse(orig)
    except ValueError as ex:
        return {"ok": False, "problems": ["edited model does not parse: %s" % ex]}
    allowed = set()
    for b in ob:
        if b["name"] in hidden:
            for k in (0, 1, 2, 4, 5, 6, 8, 9, 10):
                allowed.update(range(b["offset"] + 4 * k, b["offset"] + 4 * k + 4))
    diff = [i for i in range(min(len(orig), len(new))) if orig[i] != new[i]] if len(orig) == len(new) else []
    stray = [i for i in diff if i not in allowed]
    if stray:
        problems.append("%d bytes changed outside the chosen bones" % len(stray))
    for o, n in zip(ob, nb):
        if o["name"] in hidden:
            if abs(n["matrix"][12] - o["matrix"][12]) > 1e-6 or abs(n["matrix"][13] - o["matrix"][13]) > 1e-6:
                problems.append("%s moved" % o["name"])
            sc = math.sqrt(sum(v * v for v in n["matrix"][0:3]))
            if sc > 0.01:
                problems.append("%s not shrunk" % o["name"])
    return {"ok": not problems, "problems": problems, "bytes_changed": len(diff), "size": len(new), "hidden": hidden}
