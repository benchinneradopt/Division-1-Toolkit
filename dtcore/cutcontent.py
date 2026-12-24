"""
E3 & Cut Content: leftovers in the game files (E3 builds, test and prototype files, cut features) and
outfit pieces with no way to get them, each with a verdict: can it go into the game under the
toolkit's rules (cosmetic character, gear and weapon textures, solo PvE), and if not, why not.

Read-only. A "yes" only means a texture swap is possible: the swap is made in the browser from the
player's own files, saved to a pack marked local (it never leaves this PC), and installed by Play
modded like any other texture.

/api/cut/list      groups with items and verdicts
"""
import collections
import re

from . import characters

YES, MAYBE, NO, LATER = "yes", "maybe", "no", "later"

REASONS = {
    "model": "A whole model. The toolkit only swaps textures: replacing a model could change collision and animation, which is more than cosmetic.",
    "world": "World, sky or lighting file. Those change what you see in fights, so they are off-limits.",
    "ui": "UI and HUD textures are excluded from mods.",
    "decal": "A decal placed in the world, not character gear.",
    "anim": "A facial animation (.fanim). Body animations (.anim) play in the Model Viewer since 1.5.0 and emote clips can be swapped there; face animations are not decoded yet.",
    "camera": "A cutscene camera. It needs the game's scripts to play, and changing scripts is gameplay logic.",
    "logic": "Feature or gameplay logic, not art. Restoring it would mean changing how the game works.",
    "rules": "Gameplay rules (numbers and behaviour). View only.",
    "test": "A test or placeholder asset the game never uses. View only.",
    "own_model": "Uses its own model, which no item you can get shares, so there is nothing to swap its look onto.",
    "store": "Sold for Premium Credits. Store items stay look-only, so the toolkit never undercuts paid items.",
}

# (group id, title, blurb, regex on the lowercased name, kind, verdict, reason key)
GROUPS = [
    ("e3_agents", "E3 2014 agents and enemies", "Character models in a folder called _e3_2014.",
     r"^rogue/baked/art/\[characters\]/_e3_2014/.+\.mmb$", "model", NO, "model"),
    ("e3_civilians", "E3 civilians", "Civilian models in an [e3] folder.",
     r"\[civilians\]/\[e3\]/.+\.mmb$", "model", NO, "model"),
    ("e3_patch", "E3 arm patches", "Character arm patch textures with e3 in the name.",
     r"^rogue/baked/art/\[characters\]/.+patch.*e3.*_d\.dds$", "texture", YES, ""),
    ("e3_world", "E3 skies, clouds, lighting and props", "World files with e3 in the name.",
     r"^rogue/baked/art/(\[assets\]|_test|\[cinematic\]).*(^|[/_\[])e3([_/.\]]|2014|2015).*\.(dds|mmb|rmd)$", "world", NO, "world"),
    ("e3_ui", "E3 interface leftovers", "Placeholder inventory icons and patches made for E3.",
     r"^rogue/baked/art/\[ui\]/.*e3.*\.dds$", "ui", NO, "ui"),
    ("e3_anim", "E3 animations", "Facial animations with e3 in the name.",
     r"^rogue/baked/art/\[animation\]/.*e3_.*\.fanim$", "anim", LATER, "anim"),
    ("e3_cam", "E3 2015 cutscene cameras", "Camera paths for an E3 2015 Dark Zone entry.",
     r"^rogue/baked/art/\[event_sequences\]/e3_.*\.seqcam$", "camera", NO, "camera"),
    ("companion", "Companion app (cut feature)", "Files for the tablet companion shown in early demos.",
     r"companionintelactivities|npc_companion", "logic", NO, "logic"),
    ("test_art", "Test and prototype art", "Models and textures in _test folders.",
     r"^rogue/baked/art/.*/_test/.+\.(mmb|dds)$|^rogue/baked/art/_test/.+\.(mmb|dds)$", "test", NO, "test"),
    ("test_rules", "Test and prototype game rules", "Game system files with test or proto in the name.",
     r"^rogue/game system data/.*(test|proto).*", "rules", NO, "rules"),
]
_RX = [(g, re.compile(g[3])) for g in GROUPS]
MAX_PER_GROUP = 400


def _swap_targets(arch, name):
    """Player textures in the same folder that an E3 patch could replace (other arm patches)."""
    folder = name.rsplit("/", 1)[0] + "/"
    out = []
    for n in arch.names:
        if n.startswith(folder) and n != name and n.endswith("_d.dds") and "/" not in n[len(folder):]:
            out.append(n)
    return sorted(out)[:60]


def scan(arch, outfits=None):
    groups = collections.OrderedDict((g[0], {"id": g[0], "title": g[1], "blurb": g[2], "items": [], "total": 0}) for g in GROUPS)
    taken = set()
    for n in arch.names:
        low = n.lower()
        for g, rx in _RX:
            if rx.search(low):
                if n in taken:
                    break
                taken.add(n)
                gr = groups[g[0]]
                gr["total"] += 1
                if len(gr["items"]) < MAX_PER_GROUP:
                    it = {"name": n, "kind": g[4], "verdict": g[5], "reason": REASONS.get(g[6], "")}
                    if g[0] == "e3_patch":
                        it["targets"] = _swap_targets(arch, n)
                        it["reason"] = ("A character texture: it can replace one of your arm patches in a pack. "
                                        "The swap stays on your PC, and only you see it, in solo PvE.")
                    gr["items"].append(it)
                break
    out = [g for g in groups.values() if g["total"]]
    if outfits:
        out.insert(0, unobtainable(outfits))
    return {"groups": out}


def unobtainable(outfits):
    """Outfit pieces in the files that the game data gives no way to get."""
    items = outfits.get("items", [])
    by_model = collections.defaultdict(list)
    for it in items:
        for sex, m in (it.get("models") or {}).items():
            if m and m.get("model"):
                by_model[(sex, m["model"])].append(it)
    rows = []
    for it in items:
        if it.get("sources"):
            continue
        sexes = [s for s, m in (it.get("models") or {}).items() if m and m.get("model")]
        onto, seen = [], set()
        for sex in sexes:
            m = it["models"][sex]
            for o in by_model[(sex, m["model"])]:
                if o is it or not o.get("sources") or o["id"] in seen:
                    continue
                om = (o.get("models") or {}).get(sex) or {}
                if not om.get("tex") or not m.get("tex") or om["tex"] == m["tex"]:
                    continue
                seen.add(o["id"])
                onto.append({"id": o["id"], "name": o["name"], "sex": sex, "target": om["tex"], "source": m["tex"],
                             "store": any(s.get("kind") == "store" for s in o.get("sources", []))})
        if any(s.get("kind") == "store" for s in it.get("sources", [])):
            v, why = NO, REASONS["store"]
        elif onto:
            v = YES
            why = ("Shares its model with %s. Its pattern can go onto that piece in a pack (colours still come from the "
                   "piece you wear). The swap stays on your PC." % ", ".join(sorted({o["name"] for o in onto})[:3]))
        else:
            v, why = NO, REASONS["own_model"]
        tex = []
        for sex in sexes:
            m = it["models"][sex]
            tex += [t for t in (m.get("tex"), m.get("mask")) if t and t not in tex]
        rows.append({"name": it["name"], "id": it["id"], "slot": it.get("slot_label"), "kind": "item", "verdict": v,
                     "reason": why, "onto": onto[:8], "sexes": sexes, "textures": tex,
                     "standIn": any((it["models"][x] or {}).get("mask") for x in sexes) and not it.get("palette")})
    rows.sort(key=lambda r: (r["verdict"] != YES, r["slot"] or "", r["name"]))
    return {"id": "unobtainable", "title": "Outfit pieces you can't get", "blurb": "In the game files, but the game data gives no way to get them (likely event rewards handed out by Ubisoft's servers).",
            "items": rows, "total": len(rows)}


class Handler:
    def __init__(self, get_archive):
        self.get_archive = get_archive
        self.cache = None

    def handle(self, method, path, arg):
        if path != "/api/cut/list":
            return None
        a = self.get_archive()
        if self.cache is None or self.cache[0] is not a:
            try:
                o = characters.Outfits(a)
                outfits = o.ensure()
            except Exception:
                outfits = None
            self.cache = (a, scan(a, outfits))
        return self.cache[1]
