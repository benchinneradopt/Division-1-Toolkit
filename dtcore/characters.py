"""
Characters for the Model Viewer: agent (player) parts, NPCs, early player concepts, skeletons,
and the outfit index (every clothing and gear item with its in-game name, model, colours and
where it comes from). Read-only - nothing here writes to the game folder.

What the game files hold (found in 1.4.0):
  - Skeletons: [characters]/[generic]/skeleton_male_player.mmb and skeleton_female_player.mmb,
    95 bones in an A-pose plus a base body mesh. NPCs carry their own 77-95 bone skeletons.
  - Agent heads: [heads]/[player]/[male|female]/ch_pm_01..08 / ch_pf_01..08, each with five
    hairstyles (hh_01..05, plus a "_hat" cut for under a hat) and, for men, beards (hb_01..04).
    Glasses, earrings and piercings are in [accessories_shared]. Everything shares one body space,
    so a head, hair, shirt, jacket and boots line up without moving anything.
  - Items: rogue/game system data/juice/item/*.mitem. Each wearable is an ArmorItem (or
    SurvivalItem) with its English name (myUIName), a male and a female graph object
    (rogue/graph objects/gear/*.mgraphobject, which names the .mmb and its textures), tags,
    and sometimes a colour palette (myGearColorOverride -> rejuice/gearcolorpalettes_vanity).
  - Colours: vanity textures are neutral grey; the "3 colour overlay" shader tints them with the
    palette, using the red, green and blue channels of the item's _c.dds as masks.
  - Where an item comes from: the files that name it - outfit sets (juice/vanity), store bundles
    and the Premium Credits stock (juice/vendors/hardcurrency), outfit cache collections
    (juice/mysterybox), reward groups (juice/rewards) and what grants them (collectibles,
    ISAC assignments, Last Stand levels, ...), Survival crafting blueprints, and loot tables that
    pick items by tag.
"""
import collections
import hashlib
import json
import os
import re
import threading

from . import settings

CH = "rogue/baked/art/[characters]/"
GSD = "rogue/game system data/"
CACHE_VERSION = 13

NPC_FACTIONS = [
    ("lmb", "Last Man Battalion"), ("cleaners", "Cleaners"), ("rikers", "Rikers"), ("thugs", "Rioters"),
    ("hunters", "Hunters"), ("jtf", "JTF"), ("raven_squad", "Raven squad"), ("bratva", "Bratva"),
    ("sog", "SOG"), ("maincharacters", "Main characters"), ("vendor", "Vendors"), ("police_academy", "Police academy"),
    ("generic", "Generic NPCs"), ("ug_agents", "Underground agents"), ("ug_homeless", "Underground homeless"),
    ("drones", "Drones"), ("civilians", "Civilians"),
]
ROLES = {
    "rfl": "rifleman", "shg": "shotgunner", "snp": "sniper", "heg": "heavy", "eng": "engineer", "gre": "grenadier",
    "mdc": "medic", "ldr": "leader", "int": "intel", "chg": "charger", "enfo": "enforcer", "hef": "heavy (flamer)",
    "fla": "flamer", "lmg": "machine gunner", "smg": "SMG", "spo": "spotter", "tank": "tank", "thr": "thrower",
    "wlk": "walker", "ast": "assault", "sup": "support", "bru": "brute", "pst": "pistol", "ctl": "controller",
    "gren": "grenadier", "gun": "gunner", "lead": "leader", "hevy": "heavy", "heavy": "heavy", "medic": "medic",
    "sniper": "sniper",
}
SKIP = re.compile(r"/workfiles/|/_test|corpse|_rig\.mmb$|_col\.mmb$|/processed/", re.I)
HAIR_RX = re.compile(r"/ch_p([mf])_(\d+)/hair/ch_p[mf]_\d+_(h[hb])_(\d+)(_hat)?/[^/]+\.mmb$")
SLOT_NAMES = collections.OrderedDict([
    ("Hat", "Hat"), ("Mask", "Mask"), ("Scarf", "Scarf"), ("Jacket", "Jacket"), ("Shirt", "Shirt"),
    ("Hands", "Gloves"), ("Pants", "Pants"), ("Shoes", "Shoes"), ("Chest", "Vest"), ("Back", "Backpack"),
    ("Knees", "Kneepads"), ("Thighs", "Holster"), ("Face", "Mask"), ("BalaclavaMask", "Mask"),
])


def _txt(field_value):
    """The English text inside a localised field: text = \\"...\\" or text = '...'."""
    m = re.search(r'text = (?:\\"(.*?)\\"(?=[,}"]|$)|\'(.*?)\')', field_value, re.S)
    if not m:
        return ""
    t = m.group(1) if m.group(1) is not None else m.group(2)
    t = re.sub(r"<[^>]+>", "", t).replace("\\n", " ").replace("\n", " ").replace('\\"', '"').replace("\\\\", "\\")
    return re.sub(r"\s+", " ", t).strip()


def _field(s, name):
    m = re.search(r"^\s*%s (\"[^\n]*\"|'[^\n]*')\s*$" % re.escape(name), s, re.M)
    return _txt(m.group(1)) if m else ""


def _nice(s):
    s = re.sub(r"_+", " ", s).strip()
    return s[:1].upper() + s[1:]


# ---------------------------------------------------------------- character models
def character_lists(names):
    """Agent parts, NPCs, concepts and skeletons from the archive's file names."""
    heads = {"male": collections.OrderedDict(), "female": collections.OrderedDict()}
    hair = {"male": collections.defaultdict(list), "female": collections.defaultdict(list)}
    accessories, masks = [], {"male": [], "female": []}
    npcs = collections.OrderedDict((k, []) for k, _ in NPC_FACTIONS)
    concepts, skeletons = [], []
    for n in names:
        if not n.startswith(CH) or not n.endswith(".mmb") or SKIP.search(n):
            continue
        rest = n[len(CH):]
        stem = os.path.basename(n)[:-4]
        m = re.match(r"\[heads\]/\[player\]/\[(male|female)\]/(ch_p[mf]_(\d+))/\2\.mmb$", rest)
        if m:
            heads[m.group(1)][m.group(2)] = {"name": n, "label": "Face %d" % int(m.group(3))}
            continue
        m = HAIR_RX.search(n)
        if m:
            sex = "male" if m.group(1) == "m" else "female"
            kind = "beard" if m.group(3) == "hb" else "hair"
            label = "%s %d%s" % ("Beard" if kind == "beard" else "Hair", int(m.group(4)), " (under a hat)" if m.group(5) else "")
            hair[sex]["ch_p%s_%s" % (m.group(1), m.group(2))].append({"name": n, "label": label, "kind": kind,
                                                                    "hat": bool(m.group(5)), "part": stem})
            continue
        if rest.startswith("[heads]/[player]/[accessories_shared]/"):
            kind = {"gg": "Glasses", "er": "Earrings", "nr": "Nose ring", "br": "Brow piercing", "lr": "Lip piercing"}.get(
                stem.split("_")[2] if stem.count("_") >= 3 else "", "Accessory")
            accessories.append({"name": n, "label": "%s %s" % (kind, stem.split("_")[-1]), "kind": kind})
            continue
        m = re.match(r"\[heads\]/\[player\]/\[(male|female)\]/\[masks\]/", rest)
        if m:
            masks[m.group(1)].append({"name": n, "label": _nice(stem.replace("ch_pm_", "").replace("ch_pf_", ""))})
            continue
        if rest.startswith("[player]/") and stem.endswith("_head"):
            continue                  # the early TGF head uses an older layout the viewer can't read
        if rest.startswith("[player]/"):
            concepts.append({"name": n, "label": {"cp_asm01": "Assault agent concept 1", "cp_asm02_new": "Assault agent concept 2",
                                                 "cp_shm01": "Shade-tech hacker concept", "cp_tgf_assault": "Early assault agent",
                                                 "cp_tgf_assault_head": "Early assault agent (head)"}.get(stem, _nice(stem))})
            continue
        if "skeleton" in stem and (rest.startswith("[generic]/") or "[skeleton]" in rest):
            skeletons.append({"name": n, "label": _nice(stem.replace("skeleton_", "").replace("genericskeleton_", "generic ")) + " skeleton"})
            continue
        m = re.match(r"\[npc\]/\[?([a-z_]+)\]?/", rest)
        if m and m.group(1) in npcs:
            fac = m.group(1)
            code = re.match(r"cn_[a-z]+_(?:t(\d)_)?([a-z]+)", stem)
            if code:
                role = ROLES.get(code.group(2)) or code.group(2).upper()
                label = "%s%s" % (role[:1].upper() + role[1:], (" · tier %s" % code.group(1)) if code.group(1) else "")
                extra = stem[code.end():].strip("_")
                if extra:
                    label += " · " + extra.replace("_", " ")
            else:
                label = _nice(stem)
            npcs[fac].append({"name": n, "label": label, "sub": os.path.basename(os.path.dirname(n))})
    for k in npcs:
        npcs[k].sort(key=lambda x: x["label"].lower())
    out_heads = {}
    for sex in ("male", "female"):
        out_heads[sex] = []
        for code, h in sorted(heads[sex].items()):
            hs = sorted(hair[sex].get(code, []), key=lambda x: (x["kind"], x["label"]))
            out_heads[sex].append(dict(h, code=code, hair=[x for x in hs if x["kind"] == "hair"], beards=[x for x in hs if x["kind"] == "beard"]))
    sk = {s["name"].split("/")[-1][:-4]: s for s in skeletons}
    body = {"male": (sk.get("skeleton_male_player") or {}).get("name"), "female": (sk.get("skeleton_female_player") or {}).get("name")}
    return {
        "body": body,
        "heads": out_heads,
        "accessories": sorted(accessories, key=lambda x: x["label"]),
        "masks": masks,
        "npcs": [{"id": k, "title": t, "items": npcs[k]} for k, t in NPC_FACTIONS if npcs[k]],
        "concepts": sorted(concepts, key=lambda x: x["label"]),
        "skeletons": sorted(skeletons, key=lambda x: x["label"]),
    }


def is_character_model(name):
    return name.startswith(CH) and name.endswith(".mmb") and not SKIP.search(name)


# ---------------------------------------------------------------- graph objects
def graph_files(archive, go):
    """Graph object -> (model, colour texture, colour mask). Paths in the file use mixed case."""
    go = go.lower()
    try:
        d = archive.read(go)
    except (KeyError, OSError):
        return None
    model, ds, cs = None, [], []
    for m in re.findall(rb"rogue/baked/art/[\x20-\x7e]+?\.(?:mmb|dds)", d):
        n = m.decode("ascii", "replace").lower()
        if n.endswith(".mmb") and model is None:
            model = n
        elif n.endswith("_d.dds"):
            ds.append(n)
        elif n.endswith("_c.dds"):
            cs.append(n)
    if model is None:
        return None
    # A graph object can name several materials (a backpack names its antenna's too): the piece's own
    # texture is the one named after the model, not simply the first one listed.
    stem = model[:-4]

    def pick(lst, suffix):
        own = [t for t in lst if t == stem + suffix]
        near = [t for t in lst if t.startswith(stem)]
        same = [t for t in lst if t.rsplit("/", 1)[0] == stem.rsplit("/", 1)[0]]
        return (own or near or same or lst or [None])[0]
    return {"model": model, "tex": pick(ds, "_d.dds"), "mask": pick(cs, "_c.dds")}


# ---------------------------------------------------------------- outfit index
class Outfits:
    """Every wearable item: name, slot, models, colours, and where it comes from."""

    def __init__(self, archive):
        self.a = archive
        self.ready = False
        self.error = None
        self.progress = ""
        self.data = None
        self.lock = threading.Lock()

    def _cache_path(self):
        toc = os.path.join(self.a.data_dir, "sdf.sdftoc")
        try:
            st = os.stat(toc)
            key = "%s|%d|%d" % (toc, st.st_size, int(st.st_mtime))
        except OSError:
            key = self.a.data_dir
        key = hashlib.sha1(("%s|%d" % (key, CACHE_VERSION)).encode()).hexdigest()[:16]
        d = os.path.join(settings.config_dir(), "cache")
        os.makedirs(d, exist_ok=True)
        return os.path.join(d, "outfits-%s.json" % key)

    def ensure(self):
        with self.lock:
            if self.ready:
                return self.data
            p = self._cache_path()
            try:
                with open(p, encoding="utf-8") as f:
                    self.data = json.load(f)
            except (OSError, ValueError):
                self.data = self._build()
                try:
                    tmp = p + ".tmp"
                    with open(tmp, "w", encoding="utf-8") as f:
                        json.dump(self.data, f)
                    os.replace(tmp, p)
                except OSError:
                    pass
            self.ready = True
            return self.data

    def _read(self, n):
        try:
            return self.a.read(n).decode("utf-8", "replace")
        except Exception:
            return ""

    def _build(self):
        names = [n for n in self.a.names if n.startswith(GSD + "juice/")]
        texts = {}
        want = re.compile(r"juice/(item|vanity|mysterybox|rewards|vendors|assignment|collectables|achievement|loot/loottables|class/global_char|"
                          r"commendations?|progression|seasonpass|lastst\w*|events?|gamemodes)/", re.I)
        for i, n in enumerate(names):
            if want.search(n):
                texts[n] = self._read(n)
            if i % 500 == 0:
                self.progress = "reading item files %d / %d" % (i, len(names))
        palettes = {}
        for n in self.a.names:
            if n.startswith(GSD + "rejuice/") and "colorpalette" in n:
                for m in re.finditer(r"GearColorPalette (\w+)[^{]*\{([^}]*)\}", self._read(n)):
                    cols = re.findall(r"myColor\d (?:0x)?([0-9a-fA-F]{6,8})", m.group(2))
                    palettes[m.group(1).lower()] = ["#" + c[-6:] for c in cols]
        # templates: slot names come from the template an item inherits from
        slot_of = {}
        items = {}
        for n, s in texts.items():
            if not n.endswith(".mitem"):
                continue
            head = re.search(r"^(\w+) (\w+) < uid=\w+ >(?: : (\w+))?", s, re.M)
            if not head:
                continue
            iid = head.group(2)
            sm = re.search(r"^\s*myEquipmentSlot (\w+)", s, re.M)
            if sm:
                slot_of[iid.lower()] = sm.group(1)
            if "VisualGearName" not in s:
                continue
            male = re.search(r'myMaleVisualGearName "([^"]+)"', s)
            female = re.search(r'myFemaleVisualGearName "([^"]+)"', s)
            col = re.search(r"myGearColorOverride(?: <[^>]*>)? = (\w+)", s)
            q = re.search(r"^\s*myQuality (\w+)", s, re.M)
            items[iid.lower()] = {
                "id": iid, "name": _field(s, "myUIName") or _nice(iid.replace("player_", "")),
                "desc": _field(s, "myDescription"), "cls": head.group(1), "parent": (head.group(3) or "").lower(),
                "tags": re.findall(r"ItemTag (?:\"[^\"]*\"|\w+) (\w+)", s),
                "male_go": male.group(1) if male else None, "female_go": female.group(1) if female else None,
                "palette": palettes.get(col.group(1).lower()) if col else None, "palette_name": col.group(1) if col else None,
                "quality": q.group(1) if q else None, "file": n,
            }
        for it in items.values():
            slot, p, seen = slot_of.get(it["id"].lower()), it["parent"], 0
            while not slot and p and seen < 6:
                slot = slot_of.get(p)
                p = items.get(p, {}).get("parent") or self._template_parent(texts, p)
                seen += 1
            if not slot:
                for t in it["tags"]:
                    if t in SLOT_NAMES:
                        slot = t
                        break
            it["slot"] = slot or "Other"
        self.progress = "finding where items come from"
        sources = self._sources(texts, items)
        out_items = []
        go_cache = {}
        for key, it in sorted(items.items(), key=lambda kv: kv[1]["name"].lower()):
            if it["id"].endswith("_template") or "premade_template" in key:
                continue
            models = {}
            for sex in ("male", "female"):
                go = it[sex + "_go"]
                if go:
                    if go not in go_cache:
                        go_cache[go] = graph_files(self.a, go)
                    if go_cache[go]:
                        models[sex] = go_cache[go]
            if not models:
                continue
            out_items.append({
                "id": it["id"], "name": it["name"], "desc": it["desc"], "slot": it["slot"],
                "slot_label": SLOT_NAMES.get(it["slot"], it["slot"]), "models": models, "palette": it["palette"],
                "palette_name": it["palette_name"], "quality": it["quality"], "tags": it["tags"],
                "survival": it["cls"] == "SurvivalItem", "sources": sources.get(key, []),
            })
        by_slot = collections.OrderedDict()
        for it in out_items:
            by_slot.setdefault(it["slot_label"], []).append(it["id"])
        return {"items": out_items, "slots": by_slot, "palettes": len(palettes), "defaults": self._defaults(items, out_items)}

    def _defaults(self, items, out_items):
        """The look the game shows on the character screen: myFEDefault...GraphObject in global_character_settings."""
        s = self._read(GSD + "juice/class/global_character_settings.juice")
        shown = {it["id"].lower() for it in out_items}
        by_go = collections.defaultdict(list)
        for k, it in items.items():
            for sex in ("male", "female"):
                if it[sex + "_go"] and k in shown:
                    by_go[it[sex + "_go"].lower()].append(it["id"])
        slot = {"Chest": "Vest", "Shirt": "Shirt", "Pants": "Pants", "Shoes": "Shoes", "Hands": "Gloves"}
        out = {"male": {}, "female": {}}
        for m in re.finditer(r'myFEDefault(\w+?)GraphObject "([^"]+)"', s):
            go = m.group(2).lower()
            sex = "female" if "/ca_cf_" in go else "male"
            ids = sorted(by_go.get(go, []), key=lambda i: (bool(re.search(r"_\d+$", i)) and not i.endswith("_1"), len(i), i))
            if m.group(1) in slot and ids:
                out[sex].setdefault(slot[m.group(1)], ids[0])
        return out

    def _template_parent(self, texts, tid):
        n = GSD + "juice/item/%s.mitem" % tid
        s = texts.get(n) or ""
        m = re.search(r"^\w+ \w+ < uid=\w+ > : (\w+)", s, re.M)
        return m.group(1).lower() if m else None

    # ---- sources -------------------------------------------------------------
    def _sources(self, texts, items):
        ids = set(items)
        word = re.compile(r"\b[A-Za-z_][\w]*\b")
        refs = collections.defaultdict(set)      # item id -> files naming it
        file_words = {}
        body_of = {}
        for n, s in texts.items():
            # "include" lines only load other files; what a file grants is named in its body
            body = re.sub(r"^include [^\n]*\n", "", s, flags=re.M)
            body_of[n] = body
            ws = set(w.lower() for w in word.findall(body))
            file_words[n] = ws
            for w in ws & ids:
                if n != items[w]["file"]:
                    refs[w].add(n)
        stem = lambda n: os.path.basename(n).rsplit(".", 1)[0].lower()
        by_stem = collections.defaultdict(set)   # name of a file (e.g. a reward group) -> files naming it
        for n, ws in file_words.items():
            for w in ws:
                if w.startswith(("reward_group_", "collection_", "loot_table_", "premium_bundle_", "vanityset_", "mysterybox")):
                    by_stem[w].add(n)
        label_cache = {}
        # commendations ("feats" in the files) name their reward group in quotes: myReward = "Feat Reward - X".
        # A tiered one puts the reward on a tier block and its title on a parent that lists the tiers.
        commend = collections.defaultdict(list)
        parent_of = {}
        blocks_by_name = {}
        for n, s in texts.items():
            if "/achievement/" not in n:
                continue
            for blk in re.finditer(r"^\w[^\n]*\r?\n\{.*?^\}", body_of[n], re.M | re.S):
                b = blk.group(0)
                hm = re.match(r'\w+ "([^"]+)"', b)
                if hm:
                    blocks_by_name[hm.group(1)] = b
                for tier in re.findall(r'AchievementTier "[^"]*"(?: <[^>]*>)? = "([^"]+)"', b):
                    parent_of[tier] = b
                m = re.search(r'myReward(?: <[^>]*>)? = "?([^"\r\n]+?)"?\s*$', b, re.M)
                if m:
                    commend[m.group(1).strip().lower()].append((hm.group(1) if hm else "", b))

        def commendation(name, blk):
            title = _field(blk, "myTitle")
            parent = parent_of.get(name)
            if not title and parent:
                title = _field(parent, "myTitle")
            if not title:
                return None
            det = _field(blk, "myDescription")
            rule = re.search(r'myUIName ("[^\n]*")', blk)
            if not det and rule:
                det = _txt(rule.group(1))
            if not det and parent:
                det = _field(parent, "myDescription")
                tg = re.search(r"myTarget (\d+)", blk)
                det = det.replace("{0}", tg.group(1) if tg else "the set number of")
            conds = [_txt(c) for c in re.findall(r'varmap "Condition[^"]*" ("[^\n]*")', blk)]
            if conds:
                det = (det + " " if det else "") + "Conditions: " + ", ".join(c for c in conds if c) + "."
            return {"kind": "commendation", "text": 'Commendation: "%s"' % title.strip(), "detail": det}

        def reward_label(rg, depth=0):
            """Plain words for a reward group: who grants it."""
            if (rg, depth) in label_cache:
                return label_cache[(rg, depth)]
            out = []
            for name, blk in commend.get(rg, ()):
                c = commendation(name, blk)
                if c:
                    out.append(c)
            for n in sorted(by_stem.get(rg, ())):
                if stem(n) == rg:
                    continue
                s = texts[n]
                if "/collectables/" in n:
                    blk = _block_with(body_of[n], "= " + rg)
                    title = _field(blk, "mySingularTitle") or _field(blk, "myTitle")
                    how = _field(blk, "myLockedText")
                    out.append({"kind": "collectible", "text": "Collect every %s" % (title or "collectible of this type"), "detail": how})
                elif "/assignment/" in n:
                    d = _field(s, "myDescription") or _nice(stem(n))
                    cat = re.search(r"^\s*myCategory (\w+)", s, re.M)
                    out.append({"kind": "assignment", "text": "ISAC assignment%s" % (" (%s)" % _nice(cat.group(1)) if cat else ""), "detail": d})
                elif "/rewards/" in n and depth < 2:
                    out.extend(reward_label(stem(n), depth + 1))
                elif "/item/" in n:
                    nm = _field(s, "myUIName")
                    if nm:
                        out.append({"kind": "item", "text": "Inside %s" % nm, "detail": ""})
                else:
                    out.append({"kind": "other", "text": _nice(stem(n)), "detail": n.split("/juice/")[-1]})
            if not out:
                out = [{"kind": "reward", "text": _reward_words(rg), "detail": ""}]
            label_cache[(rg, depth)] = out
            return out

        # loot tables that pick items by tag, and who hands those tables out. A tag list means "any of
        # these"; an exclude list in the same loot item rules items out.
        tag_tables = []
        tagrx = re.compile(r"ItemTag (?:\"[^\"]*\"|\w+) (\w+)")
        for n, s in texts.items():
            if "/loot/loottables/" in n and "myIncludeTags" in s:
                for chunk in re.split(r"\bLootItem\b", body_of[n])[1:]:
                    inc = re.search(r"myIncludeTags\s*\{([^}]*)\}", chunk)
                    if not inc:
                        continue
                    exc = re.search(r"myExcludeTags\s*\{([^}]*)\}", chunk)
                    tags = set(tagrx.findall(inc.group(1)))
                    if tags:
                        tag_tables.append((stem(n), tags, set(tagrx.findall(exc.group(1))) if exc else set()))
        grant_cache = {}

        def grants_of(t, depth=0):
            """Who hands out a loot table: rewards, vendors, or other tables that do."""
            if t in grant_cache:
                return grant_cache[t]
            grant_cache[t] = []
            g = []
            for n in sorted(by_stem.get(t, ())):
                st = stem(n)
                if st == t:
                    continue
                if "/loot/" in n and depth < 4:
                    g.extend(grants_of(st, depth + 1))
                elif "/rewards/" in n:
                    g.extend(r["text"] for r in reward_label(st))
                elif "/vendors/" in n:
                    g.append("Vendor: " + (_field(texts[n], "myUIName") or _nice(st.replace("vendor_config_", "").replace("config_vendor_", ""))))
                elif "/item/" in n:
                    nm = _field(texts[n], "myUIName")
                    if nm:
                        g.append("Inside " + nm)
            grant_cache[t] = sorted(set(g))
            return grant_cache[t]
        table_grants = {t[0]: grants_of(t[0]) for t in tag_tables}

        out = {}
        for key, it in items.items():
            src, seen = [], set()

            def add(kind, text, detail=""):
                k = (kind, text)
                if k not in seen:
                    seen.add(k)
                    src.append({"kind": kind, "text": text, "detail": detail})
            if "Starting_Gear" in it["tags"]:
                add("start", "Starting outfit", "Your agent has this when the game starts.")
            elif re.search(r"_start(_\d+)?$", it["id"], re.I) and "survival" not in it["id"].lower():
                add("start", "Starting clothes (probably)", "Its ID ends in _start and no reward, store or loot table names it, so it is most likely part of a starting outfit.")
            for n in sorted(refs.get(key, ())):
                s, st = texts[n], stem(n)
                if "/vanity/" in n:
                    add("set", "Part of the %s" % (_field(s, "myUIName") or _nice(st)))
                elif "/item/" in n and st.startswith("premium_bundle_"):
                    sold = any("hardcurrency" in x for x in by_stem.get(st, ()))
                    add("store", "%s bundle%s" % (_field(s, "myUIName") or _nice(st[15:]), " (Premium Credits store)" if sold else ""),
                        "Bought with Premium Credits, Ubisoft's paid in-game currency." if sold else "")
                elif "/item/" in n and st.startswith("crafting_"):
                    made = re.search(r"myCraftedItem(?: <[^>]*>)? = (\w+)", s)
                    if not made or made.group(1).lower() != key:
                        continue
                    add("craft", "Crafting: %s" % (_field(s, "myUIName") or _nice(st)),
                        "Survival mode blueprint, crafted from cloth found in Survival." if "survival" in st else "")
                elif "/vendors/hardcurrency/" in n:
                    add("store", "Premium Credits store", "Bought with Premium Credits, Ubisoft's paid in-game currency.")
                elif "/vendors/" in n:
                    add("vendor", "Vendor: %s" % (_field(s, "myUIName") or _nice(st)))
                elif "/mysterybox/" in n:
                    nm = _field(s, "myUIName")
                    add("cache", "Outfit cache%s" % (": " + nm.rstrip("}") if nm else ""),
                        "A random item from an outfit cache. Duplicates give key fragments.")
                elif "/rewards/" in n:
                    for r in reward_label(st):
                        add(r["kind"], r["text"], r["detail"])
                elif "/item/" in n:
                    nm = _field(s, "myUIName")
                    body = body_of[n]
                    if nm and "VisualGearName" not in s and re.search(r"myPredeterminedItems|myItemTypeFile|myContent", body):
                        add("item", "Inside %s" % nm)
                elif "/loot/" in n:
                    # named directly in a loot table: say who hands that table out
                    for g in grants_of(st)[:8]:
                        add("loot", g, "This item is listed by name in that loot.")
                else:
                    add("other", _nice(st), n.split("/juice/")[-1])
            tags = set(it["tags"])
            grants = set()
            for t, inc, exc in tag_tables:
                hit = inc & tags
                if not hit or exc & tags or not table_grants.get(t):
                    continue
                if hit <= GENERIC_TAGS and "Loot" not in tags:
                    continue          # a box of "any hat" only holds hats that are loot
                grants.update(table_grants[t])
            if grants:
                g = sorted(grants)
                add("loot", "Random drop", "Picked at random by type from: " + "; ".join(g[:14]) + ("; and %d more." % (len(g) - 14) if len(g) > 14 else "."))
            elif "Loot" in tags and "Vanity" in tags:
                add("loot", "Random clothing loot", "Tagged as loot, so it can come from clothing drops and containers that pick clothing at random by type.")
            out[key] = src
        return out


GENERIC_TAGS = {"Hat", "Jacket", "Pants", "Scarf", "Shirt", "Shoes", "Vanity", "Gear", "Armor", "Loot", "Back", "Chest",
                "Face", "Hands", "Knees", "Thighs", "Mask"}


def _block_with(s, word):
    """The top-level block (header line to its closing brace) that contains word."""
    for m in re.finditer(r"^\w[^\n]*\r?\n\{.*?^\}", s, re.M | re.S):
        if word in m.group(0):
            return m.group(0)
    return ""


def _reward_words(rg):
    s = rg.replace("reward_group_", "")
    known = [
        (r"^last_stand_level_up_vanity_(\d+)", lambda m: "Last Stand level-up reward (%d)" % int(m.group(1))),
        (r"^isac_assignment_e(\d+)", lambda m: "ISAC weekly assignment"),
        (r"^port_authority", lambda m: "Port Authority mission reward"),
        (r"^crashed_drone", lambda m: "All Crashed Drones collected"),
        (r"^incident_reports", lambda m: "All Incident Reports collected"),
        (r"^phone_diaries", lambda m: "All Phone Recordings collected"),
        (r"^missing_agent", lambda m: "All Missing Agents found"),
        (r"^missing_echo", lambda m: "All missing ECHOes found"),
        (r"^survival_handbook", lambda m: "All Survival Handbook pages"),
        (r"^dz_laststand_(winners|losers)", lambda m: "Last Stand match (%s)" % ("win" if m.group(1) == "winners" else "loss")),
        (r"^(?:reward_)?last_?stand_match_win", lambda m: "Last Stand match win"),
        (r"^(?:reward_)?last_?stand_tier_(\d)", lambda m: "Last Stand tier %s" % m.group(1)),
        (r"^(?:reward_)?resistance_milestone_(\w+)", lambda m: "Resistance milestone (%s)" % m.group(1).replace("_", " ")),
        (r"^macys(\w*)", lambda m: "Macy's / Lexington Event Center%s" % ((" (" + m.group(1).strip("_").replace("_", " ") + ")") if m.group(1) else "")),
        (r"^park_avenue", lambda m: "Park Avenue reward"),
        (r"^bg_(\w+)", lambda m: _nice(m.group(1)) + " reward"),
        (r"^(?:uw_rank_reward|rank_reward_uw)", lambda m: "Underground rank reward"),
        (r"^feat reward - (?:mask - )?(.+)$", lambda m: "Commendation reward (%s)" % m.group(1)),
    ]
    for rx, f in known:
        m = re.match(rx, s)
        if m:
            return f(m)
    return _nice(s) + " reward"
