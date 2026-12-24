"""
Model Viewer: the catalog of weapon and wearable models, and their meshes for the 3D view.
Read-only - nothing here writes to the game folder.

/api/models/catalog          groups -> [{name, label, sub, gender}]
/api/models/mesh?name=&lod=  parts with base64 vertex data, bones/attach points, texture choices
/api/models/characters       agent heads/hair/accessories, NPCs by faction, player concepts, skeletons
/api/models/outfits          every clothing and gear item: in-game name, slot, models, colours, where to get it
/api/models/for_texture?name= models that use a texture (for the Texture Studio's live preview)
/api/models/wardrobe         GET / POST the outfit items the user ticked as owned (wardrobe.json in the settings folder)
/api/models/wardrobe_scan    POST {image}: item names read from one of your screenshots (wardscan.py), as suggestions
"""
import base64
import collections
import os
import re
import struct
import threading

from . import characters, gearvis, mesh

W = "rogue/baked/art/[weapons]/"
C = "rogue/baked/art/[characters]/[assets]/"

WEAPON_GROUPS = [
    ("pistol", "Pistols"),
    ("sub machine gun", "SMGs"),
    ("assault rifle", "Assault rifles"),
    ("light machine gun", "LMGs"),
    ("marksman rifle", "Marksman & sniper rifles"),
    ("shotgun", "Shotguns"),
    ("melee", "Melee"),
    ("grenades", "Grenades"),
    ("attachments", "Weapon attachments"),
    ("npc", "NPC weapons"),
]
WEAR_GROUPS = [
    ("vests", "Vests"), ("backpacks", "Backpacks"), ("gloves", "Gloves"), ("kneepads", "Kneepads"),
    ("thighs", "Holsters"), ("masks", "Masks"), ("hats", "Hats"), ("jackets", "Jackets"), ("shirt", "Shirts"),
    ("pants", "Pants"), ("shoes", "Boots & shoes"), ("scarves", "Scarves"),
]
SECTIONS = [("Weapons", [g for _, g in WEAPON_GROUPS]), ("Wearables", [g for _, g in WEAR_GROUPS])]

ATTACH_RX = re.compile(r"attach|weapon|holster|backpack|prop_|marker|muzzle|magazine|bolt|optic|sight|scope|rail|grip|"
                       r"bullet|ammo|shell|_jnt$", re.I)
NOISE_RX = re.compile(r"^_bone_|toworld|^marker$|cameramarker|ui_attach_hack|_endjoint$", re.I)
SKIP_RX = re.compile(r"/_test/|_rig\.mmb$|/workfiles/|_col\.mmb$", re.I)


def _nice(s):
    s = s.replace("_", " ").strip()
    return s[:1].upper() + s[1:]


def classify(name):
    """Model path -> (group label, sub label, display label, gender) or None if not shown."""
    if not name.endswith(".mmb") or SKIP_RX.search(name):
        return None
    if name.startswith(W):
        parts = name[len(W):].split("/")
        kind = parts[0]
        g = dict(WEAPON_GROUPS).get(kind)
        if not g:
            return None
        stem = parts[-1][:-4]
        if kind == "attachments":
            return g, _nice(parts[1]) if len(parts) > 2 else "", stem, ""
        model = parts[1] if len(parts) > 2 else stem
        variant = "/".join(parts[2:-1])
        label = model.upper() if len(model) <= 5 else _nice(model)
        extra = re.search(r"_(art|speedloader|stripperclip|magazine|fpp|low|high\w*)$", stem)
        variant = re.sub(r"^tier[ _]?", "tier ", variant)
        full = "%s%s%s" % (label, (" · " + variant) if variant else "", (" · " + extra.group(1)) if extra else "")
        return g, label, full, ""
    if name.startswith(C):
        rest = name[len(C):]
        m = re.match(r"\[(male|female)\]/\[(gear|vanity)\]/\[([^\]]+)\]/", rest)
        if m:
            g = dict(WEAR_GROUPS).get(m.group(3))
            if g:
                return g, m.group(1).title(), os.path.basename(name)[:-4], m.group(1)
        if rest.startswith("[shared]/[facemask]/"):
            return "Masks", "Shared", os.path.basename(name)[:-4], ""
        return None
    m = re.match(r"rogue/baked/art/\[characters\]/\[heads\]/\[player\]/\[(male|female)\]/\[masks\]/", name)
    if m:
        return "Masks", m.group(1).title(), os.path.basename(name)[:-4], m.group(1)
    return None


class Catalog:
    def __init__(self, archive):
        self.a = archive
        groups = collections.OrderedDict((g, []) for _, gs in SECTIONS for g in gs)
        for n in archive.names:
            c = classify(n)
            if c:
                g, sub, label, gender = c
                groups[g].append({"name": n, "label": label, "sub": sub, "gender": gender})
        for g in groups.values():
            g.sort(key=lambda x: (x["sub"].lower(), x["label"].lower()))
        self.groups = groups
        self.cache = collections.OrderedDict()
        self.lock = threading.Lock()

    def payload(self):
        return {"sections": [{"title": t, "groups": [{"title": g, "count": len(self.groups[g]), "items": self.groups[g]}
                                                     for g in gs]} for t, gs in SECTIONS],
                "total": sum(len(v) for v in self.groups.values())}

    def textures(self, name):
        """Colour textures that may belong to a model: same name first, then the folder, then sibling folders
        (other tiers and skins), then the parent folder."""
        folder = os.path.dirname(name)
        parent = os.path.dirname(folder)
        stem = os.path.basename(name)[:-4]
        own, near, far = [], [], []
        for n in self._d_under(parent):
            if os.path.dirname(n) == folder:
                (own if os.path.basename(n).startswith(stem) else near).append(n)
            else:
                far.append(n)
        own.sort(key=lambda n: (n != name[:-4] + "_d.dds", n))
        out = own + sorted(near) + sorted(far)[:40]
        if not own and "[female]" in name:
            # female gear often uses the male version's texture
            male = name.replace("[female]", "[male]").replace("_cf_", "_cm_")
            mf = os.path.dirname(male)
            mt = [n for n in self._d_under(os.path.dirname(mf)) if os.path.dirname(n) == mf]
            mt.sort(key=lambda n: (n != male[:-4] + "_d.dds", n))
            out = mt + out
        return out

    def models_for_texture(self, tex):
        """Models a texture probably belongs to: same folder first, then the folder above (tiers and skins)."""
        folder = os.path.dirname(tex)
        stem = os.path.basename(tex).lower()
        stem = re.sub(r"_(d|n|s|c|m|mask|e|a)\.dds$", "", stem)
        near, far = [], []
        for up in (folder, os.path.dirname(folder)):
            p = up + "/"
            for n in self.a.names:
                if n.startswith(p) and n.endswith(".mmb") and n.count("/") - p.count("/") <= 1 \
                        and not SKIP_RX.search(n) and (classify(n) is not None or characters.is_character_model(n)):
                    (near if os.path.dirname(n) == folder else far).append(n)
            if near:
                break
        def score(n):
            b = os.path.basename(n)[:-4].lower()
            common = len(os.path.commonprefix([b, stem]))
            return (-common, len(b), n)
        return sorted(set(near), key=score) + sorted(set(far), key=score)[:10]

    def _d_under(self, prefix):
        key = "d:" + prefix
        if key not in self.cache:
            p = prefix + "/"
            self.cache[key] = [n for n in self.a.names if n.startswith(p) and n.endswith("_d.dds")
                               and n.count("/") - p.count("/") <= 1]
        return self.cache[key]

    def mesh(self, name, lod=0):
        key = (name, lod)
        with self.lock:
            if key in self.cache:
                self.cache.move_to_end(key)
                return self.cache[key]
        d = self.a.read(name)
        m = mesh.parse(d)
        parts = []
        for p in m["parts"]:
            g = mesh.decode(d, p, lod)
            parts.append({
                "name": p["name"], "bbox": p["bbox"],
                "lods": [{"vertices": l["vertices"], "triangles": l["indices"] // 3} for l in p["lods"]],
                "lod": min(lod, len(p["lods"]) - 1), "vertices": g["vertices"], "triangles": g["triangles"],
                "pos": _b64f(g["positions"]), "nrm": _b64f(g["normals"]) if g["normals"] else None,
                "uv": _b64f(g["uvs"]) if g["uvs"] else None, "idx": _b64i(g["indices"]),
                "hidden": bool(re.search(r"partially_visible|_lod\d|_col$|shadow", p["name"], re.I)),
            })
            if p.get("skin") and g.get("bi") is not None and max(g["bi"] or [0]) < len(p["skin"]):
                parts[-1]["skin"] = {"bones": [b for b, _ in p["skin"]], "inv": _b64f([v for _, m in p["skin"] for v in m]),
                                     "bi": base64.b64encode(bytes(g["bi"])).decode("ascii"),
                                     "bw": base64.b64encode(bytes(g["bw"])).decode("ascii")}
        texs = self.textures(name)
        own = [t for t in texs if os.path.dirname(t) == os.path.dirname(name)]
        for p in parts:
            p["tex"] = _part_texture(p["name"], own)
        bones = []
        try:
            wp = gearvis.world_positions(m["bones"])
        except Exception:
            wp = [None] * len(m["bones"])
        for b, w in zip(m["bones"], wp):
            bones.append({"name": b["name"], "parent": b["parent"], "pos": w, "m": b["matrix"],
                          "attach": bool(ATTACH_RX.search(b["name"])) and not NOISE_RX.search(b["name"]),
                          "skel": not NOISE_RX.search(b["name"]) and not SKEL_NOISE.search(b["name"])})
        out = {"name": name, "label": (classify(name) or ("", "", os.path.basename(name)[:-4], ""))[2],
               "parts": parts, "bones": bones, "textures": texs,
               "lod_count": max(len(p["lods"]) for p in m["parts"]), "bytes": len(d)}
        with self.lock:
            self.cache[key] = out
            while len(self.cache) > 24:
                self.cache.popitem(last=False)
        return out


SKEL_NOISE = re.compile(r"toworld|^marker$|cameramarker|ui_attach_hack|_phys$|^prop_|_endjoint$", re.I)


def _part_texture(part, textures):
    """NPCs and concept models use one colour texture per part (chest, legs, head...): match by name."""
    if len(textures) < 2:
        return None
    words = [w for w in re.split(r"[_\W]+", part.lower()) if w and w not in ("geo", "cn", "cp", "mesh") and len(w) > 2]
    best, score = None, 0
    for t in textures:
        b = os.path.basename(t).lower()[:-6]
        sc = sum(len(w) for w in words if re.search(r"(^|_)%s(_|\d|$)" % re.escape(w), b))
        if sc > score:
            best, score = t, sc
    if best is None and re.search(r"face|eye|teeth|mouth|tongue|brow|lash", part, re.I):
        best = next((t for t in textures if re.search(r"(^|_)head_d\.dds$", os.path.basename(t).lower())), None)
    return best


def _wardrobe_path():
    from . import settings
    return os.path.join(settings.config_dir(), "wardrobe.json")


def wardrobe(body=None):
    """The outfit items ticked as owned. body: {"owned": [ids]} to save."""
    import json
    p = _wardrobe_path()
    if body is not None:
        owned = sorted({str(x).lower() for x in body.get("owned", []) if x})[:5000]
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"owned": owned}, f, indent=0)
        os.replace(tmp, p)
        return {"owned": owned}
    try:
        with open(p, encoding="utf-8") as f:
            return {"owned": json.load(f).get("owned", [])}
    except (OSError, ValueError):
        return {"owned": []}


def _b64f(vals):
    return base64.b64encode(struct.pack("<%df" % len(vals), *vals)).decode("ascii")


def _b64i(vals):
    return base64.b64encode(struct.pack("<%dI" % len(vals), *vals)).decode("ascii")


class Handler:
    """Plugs into the Texture Viewer app (it already has the archive open)."""

    def __init__(self, get_archive):
        self.get_archive = get_archive
        self.cat = None
        self.outfits = None
        self.chars = None

    def catalog(self):
        a = self.get_archive()
        if self.cat is None or self.cat.a is not a:
            self.cat = Catalog(a)
        return self.cat

    def handle(self, method, path, arg):
        if not path.startswith("/api/models/"):
            return None
        op = path[len("/api/models/"):]
        from .server import Response
        if op == "wardrobe":
            return wardrobe(arg if method == "POST" else None)
        if op in ("wardrobe_scan", "wardrobe_scan_engine"):
            from . import wardscan
            if op == "wardrobe_scan_engine":
                return {"engine": wardscan.engine(), "help": wardscan.NO_ENGINE}
            if method != "POST":
                return None
            a = self.get_archive()
            if self.outfits is None or self.outfits.a is not a:
                self.outfits = characters.Outfits(a)
            try:
                return wardscan.scan(arg.get("image", ""), self.outfits.ensure()["items"])
            except wardscan.ScanError as e:
                return Response({"error": str(e)}, code=422)
        if method != "GET":
            return None
        try:
            if op == "for_texture":
                name = arg.get("name", "")
                return {"texture": name, "models": self.catalog().models_for_texture(name)}
            if op == "catalog":
                return self.catalog().payload()
            if op == "characters":
                a = self.get_archive()
                if self.chars is None or self.chars[0] is not a:
                    self.chars = (a, characters.character_lists(a.names))
                return self.chars[1]
            if op == "outfits":
                a = self.get_archive()
                if self.outfits is None or self.outfits.a is not a:
                    self.outfits = characters.Outfits(a)
                return self.outfits.ensure()
            if op == "mesh":
                name = arg.get("name", "")
                if classify(name) is None and not characters.is_character_model(name):
                    return Response({"error": "not a weapon, wearable or character model"}, code=400)
                return self.catalog().mesh(name, max(0, min(7, int(arg.get("lod", 0)))))
        except mesh.MeshError as ex:
            return Response({"error": "This model uses a layout the viewer can't read yet: %s" % ex}, code=422)
        except KeyError:
            return Response({"error": "model not found"}, code=404)
        return None
