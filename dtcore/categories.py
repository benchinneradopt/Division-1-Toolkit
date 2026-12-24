"""Texture categories, worked out from the folder a texture lives in."""
import re

MAP_NAMES = {
    "10e279585118e646000001c4dcc53b5a": "Manhattan",
    "4afb45fa57025cb40001d4cd9dd8a33f": "Survival",
    "668aa1a3511a3230000001e20ed454f6": "Brooklyn",
}

# (id, label, list of regexes on the lower-case path). First match wins.
CATEGORIES = [
    ("ui", "UI, icons & images", [r"/\[ui\]/", r"^rogue/baked/art/ui/", r"^rogue/baked/\[images\]/", r"^rogue/ui/", r"/\[images\]/"]),
    ("characters", "Characters & gear", [r"/\[characters\]/", r"^rogue/baked/art/characters/", r"/\[heads\]/", r"/\[npc\]/"]),
    ("weapons", "Weapons", [r"/\[weapons\]/"]),
    ("vehicles", "Vehicles & drones", [r"/\[vehicles\]/", r"/\[drones\]/"]),
    ("buildings", "Buildings & interiors", [r"/\[buildings\]/", r"/\[interiors\]/", r"/\[kittexture\]/"]),
    ("dlc", "DLC areas (Underground, Survival, Last Stand)", [r"/\[underworld\]/", r"/\[survival\]/", r"/\[battlegrounds\]/", r"/\[darkwinter\]/"]),
    ("props", "Props", [r"/\[props\]/", r"/test_props/"]),
    ("effects", "Effects & decals", [r"^rogue/baked/art/effects?/", r"/effect_textures/", r"^rogue/baked/art/decals/", r"/decals?/", r"_decal"]),
    ("materials", "Materials, ground & generic", [r"/\[generictextures?\]/", r"/\[materialpresets\]/", r"/ground_textures/", r"/\[techtexture\]/", r"^rogue/baked/art/zones/", r"^rogue/baked/art/textures/", r"/\[splinetool\]/"]),
    ("sky", "Sky & lighting", [r"/\[skies\]/", r"/graphics/hdr/", r"cubemap", r"/modules/graphics/"]),
    ("cinematic", "Cinematics & sequences", [r"/\[cinematic\]/", r"/\[event_sequences\]/", r"/\[techdemo\]/", r"/leveltemplate/"]),
    ("maplod", "Map distance LODs", [r"^rogue/maps/[^/]+/entities/.*lastlod"]),
    ("worldmask", "Map world masks", [r"^rogue/maps/[^/]+/worldmasks/"]),
    ("test", "Test & dev", [r"/_test/", r"/\[techtest\]/", r"/_system/", r"/alexdata/", r"/_e3_", r"/_rnd/"]),
]
_RX = [(cid, label, [re.compile(r) for r in rxs]) for cid, label, rxs in CATEGORIES]
LABELS = dict((cid, label) for cid, label, _ in CATEGORIES)
LABELS["other"] = "Other"

SUB_RX = re.compile(r"^rogue/baked/art/(?:\[assets\]/)?\[[^\]]+\]/(\[?[^/\]]+\]?)/")


def category(name):
    n = name.lower()
    for cid, _, rxs in _RX:
        if any(r.search(n) for r in rxs):
            return cid
    return "other"


def subgroup(name, cat):
    """A finer label inside the category (character folder, map name, prop family...)."""
    n = name.lower()
    m = re.match(r"^rogue/maps/([0-9a-f]{32})/", n)
    if m:
        return MAP_NAMES.get(m.group(1), m.group(1)[:8])
    m = SUB_RX.match(n)
    if m:
        s = m.group(1).strip("[]")
        if cat == "props" or re.match(r"^(pr|bu|in|sv|uw)\d", s):
            return ""
        return s
    return ""
