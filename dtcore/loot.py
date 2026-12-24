"""
Loot Explorer: where the game's loot files say an item can come from. Read-only.

How the game picks loot (from rogue/game system data/):
  a source (enemy, mission reward, vendor, cache) points at a LootTable;
  a LootTable has groups, each with a drop chance, a quality chart and a LootItemList;
  a LootItemList has entries that pick items by tag (any include tag, no exclude tag), with a weight;
  an entry can also point at another LootTable.
So "where does X drop" = every list entry whose tags match X, then every table using that list, then
every source using that table (following reward groups and nested tables).

A small pool (an entry that matches few items) is a good place to farm one item; a big pool (every gun)
is shown too, but last. Quality charts say which rarities a group can roll; items that list their valid
rarities are only matched to groups that can roll one of them.

/api/loot/items              every item with a name: id, name, category, slot, tags shown, sources count
/api/loot/item?id=           one item: its sources, grouped
/api/loot/sources            every source with a name (missions, named enemies, vendors, caches, ...)
/api/loot/source?key=        what one source can drop
"""
import collections
import hashlib
import json
import os
import re
import threading

from . import settings
from .juice import parse_juice

GSD = "rogue/game system data/"
CACHE_VERSION = 4

QUALITY = collections.OrderedDict([
    ("Grey", "Worn"), ("Green", "Standard"), ("Blue", "Specialized"), ("Purple", "Superior"),
    ("Orange", "High-End"), ("GearSet", "Gear set"), ("Exotic", "Exotic"), ("Classified", "Classified"),
    ("Yellow", "Yellow"), ("Vanity", "Vanity"), ("Black", "Black"),
])
FACTION = {"Cleaner": "Cleaners", "Bratva": "Rikers", "SOG": "Rioters", "LastManBattalion": "Last Man Battalion",
           "Hunter": "Hunters", "Paladin": "Paladin", "Player": "Agents"}
DIFFICULTY = {"myReward": "", "myNormalReward": "Normal", "myHardReward": "Hard", "myChallengeReward": "Challenging",
              "myHeroicReward": "Heroic", "myLegendaryReward": "Legendary", "myNormalMaxLevelReward": "Normal, level 30",
              "myHardMaxLevelReward": "Hard, level 30", "myCriticalIntelMissionReward": "Critical intel"}
CATEGORY = [  # (category, test on (cls, tags))
    ("Weapons", lambda c, t: c == "WeaponItem"),
    ("Gear", lambda c, t: c in ("ArmorItem", "SurvivalItem") and bool(t & {"Gear", "Armor", "Armor_Set", "Armor_Exotic"})),
    ("Clothing", lambda c, t: c == "ArmorItem"),
    ("Weapon skins", lambda c, t: c == "WeaponSkinItem"),
    ("Backpack skins", lambda c, t: c == "BackpackSkinItem"),
    ("Arm patches", lambda c, t: c == "PatchSkinItem"),
    ("Mods", lambda c, t: c in ("WeaponModifierItem", "ModItem")),
    ("Blueprints", lambda c, t: c == "CraftingBlueprintItem"),
    ("Caches", lambda c, t: c in ("BundleItem", "MysteryBoxItem")),
    ("Consumables", lambda c, t: c in ("ConsumableItem", "ResourceItem", "Item")),
]
SLOTS = ["Chest", "Back", "Face", "Hands", "Knees", "Thighs", "Hat", "Mask", "Scarf", "Jacket", "Shirt", "Pants", "Shoes",
         "Assault_Rifle", "Sub_Machine_Gun", "Light_Machine_Gun", "Marksman_Rifle", "Shotgun", "Pistol"]
BAD_NAME = re.compile(r"NOT LOCALIZED|^\|?empty\|?$|^debug|^test\b|placeholder|^temp\b|^new item", re.I)
BAD_ID = re.compile(r"(^|_)(template|test|debug|placeholder|dummy)(_|$)|^npc_|_npc$|^soundtest", re.I)
SMALL_POOL = 12


def _txt(v):
    m = re.search(r'text = (?:\\"(.*?)\\"(?=[,}"]|$)|\'(.*?)\')', v or "", re.S)
    if not m:
        return ""
    t = m.group(1) if m.group(1) is not None else m.group(2)
    t = re.sub(r"<[^>]+>", "", t).replace("\\n", " ").replace("\n", " ").replace('\\"', '"').replace("\\\\", "\\").replace('\\"', '"')
    return re.sub(r"\s+", " ", t).strip()


def _ref(v):
    """'< uid=... > = name' or '= name' -> name (lowercase)."""
    m = re.search(r"=\s*([\w.+-]+)\s*$", v or "")
    return m.group(1).lower() if m else ""


def _nice(s):
    s = re.sub(r"[_\-]+", " ", s).strip()
    return s[:1].upper() + s[1:]


def _tags(block):
    return [v.split()[-1] for k, v, _ in block.fields if k == "ItemTag" and v.split()] if block else []


def _head(text):
    m = re.search(r'^(\w+) ("[^"\n]*"|[\w.+-]+) < uid=\w+ >(?: : ([\w.+-]+))?', text, re.M)
    if not m:
        return None
    return m.group(1), m.group(2).strip('"').lower(), (m.group(3) or "").lower()


def _field_line(text, name):
    m = re.search(r"^\t%s (\"[^\n]*\"|'[^\n]*')\s*$" % re.escape(name), text, re.M)
    return _txt(m.group(1)) if m else ""


class Loot:
    def __init__(self, names, read_text, cache_key=None):
        self.names = names
        self.read_text = read_text
        self.cache_key = cache_key
        self.data = None
        self.lock = threading.Lock()
        self.progress = ""

    # ------------------------------------------------------------------ build
    def _cache_path(self):
        if not self.cache_key:
            return None
        key = hashlib.sha1(("%s|%d" % (self.cache_key, CACHE_VERSION)).encode()).hexdigest()[:16]
        d = os.path.join(settings.config_dir(), "cache")
        os.makedirs(d, exist_ok=True)
        return os.path.join(d, "loot-%s.json" % key)

    def ensure(self):
        with self.lock:
            if self.data is not None:
                return self.data
            p = self._cache_path()
            if p and os.path.exists(p):
                try:
                    with open(p, encoding="utf-8") as f:
                        d = json.load(f)
                    if d.get("v") == CACHE_VERSION:
                        self.data = d
                        self._derive()
                        return d
                except (OSError, ValueError):
                    pass
            self.data = self._build()
            if p:
                try:
                    with open(p + ".tmp", "w", encoding="utf-8") as f:
                        json.dump(self.data, f)
                    os.replace(p + ".tmp", p)
                except OSError:
                    pass
            self._derive()
            return self.data

    def _read(self, n):
        try:
            return self.read_text(n)
        except Exception:
            return ""

    def _build(self):
        want = re.compile(r"^juice/(item/.+\.mitem|loot/.+\.(mloottable|mlootqualitychart)|ai/npc/.+\.mnpc|rewards/.+\.mreward|"
                          r"mission/.+\.mmission|assignment/.+\.massignment|vendors/.+\.mvendorconfig|"
                          r"base of operation/.+\.mbooupgrade|collectables/collectabletypes\.juice|cutscene/.+\.mcutscene|"
                          r"seasons/.+\.juice|achievement/.+\.juice|hordemode/.+\.juice|gamemodes/.+\.juice)$|"
                          r"^rejuice/(.*lootitemlist.*|pvpdata|survivalscoresettings)\.rejuice$", re.I)
        files = [n for n in self.names if n.startswith(GSD) and want.search(n[len(GSD):])]
        texts = {}
        for i, n in enumerate(files):
            if i % 400 == 0:
                self.progress = "reading loot files %d / %d" % (i, len(files))
            texts[n] = self._read(n)
        self.progress = "matching loot"

        # ---- items ----
        raw = {}
        for n, s in texts.items():
            if not n.endswith(".mitem"):
                continue
            h = _head(s)
            if not h:
                continue
            cls, iid, parent = h
            name = _field_line(s, "myUIName")
            tags = re.findall(r"ItemTag (?:\"[^\"\n]*\"|\S+) (\w+)", s[s.find("myTags"):] if "myTags" in s else "")
            vq = re.search(r"myValidQualities\s*\{([^}]*)\}", s)
            q = re.search(r"^\tmyQuality (\w+)", s, re.M)
            lt = sorted(set(x.lower() for x in re.findall(r"myLootTable[^\n]*=\s*([\w.+-]+)", s)))
            raw[iid] = {"cls": cls, "parent": parent, "name": name, "tags": tags,
                        "vq": re.findall(r"ItemQuality (?:\"[^\"]*\"|\S+) (\w+)", vq.group(1)) if vq else None,
                        "q": q.group(1) if q else None, "exotic": "myIsExotic TRUE" in s,
                        "lt": lt, "file": n[len(GSD):]}

        def chain(iid):
            out, seen = [], set()
            while iid in raw and iid not in seen:
                seen.add(iid)
                out.append(raw[iid])
                iid = raw[iid]["parent"]
            return out

        items = {}
        for iid, it in raw.items():
            ch = chain(iid)
            name = next((c["name"] for c in ch if c["name"]), "")
            tags = set()
            for c in ch:
                tags.update(c["tags"])
            vq = next((c["vq"] for c in ch if c["vq"]), None)
            q = next((c["q"] for c in ch if c["q"]), None)
            exotic = any(c["exotic"] for c in ch)
            qual = set(vq or ([q] if q else []))
            if exotic:
                qual.add("Exotic")
            cat = "Emotes" if "emote" in iid else next((c for c, f in CATEGORY if f(it["cls"], tags)), "Other")
            items[iid] = {"id": iid, "name": name, "cls": it["cls"], "tags": sorted(tags), "qual": sorted(qual),
                          "cat": cat, "exotic": exotic, "store": "Vanity_Premium" in tags,
                          "slot": next((s.replace("_", " ") for s in SLOTS if s in tags), ""),
                          "lt": it["lt"], "file": it["file"], "show": bool(name) and not BAD_NAME.search(name) and not BAD_ID.search(iid)}
        by_tag = collections.defaultdict(set)
        for iid, it in items.items():
            for t in it["tags"]:
                by_tag[t.lower()].add(iid)

        # ---- quality charts ----
        charts = {}
        for n, s in texts.items():
            if n.endswith(".mlootqualitychart"):
                for m in re.finditer(r"^LootQualityChart ([\w.+-]+)", s, re.M):
                    body = s[m.end():]
                    nxt = re.search(r"^LootQualityChart ", body, re.M)
                    body = body[:nxt.start()] if nxt else body
                    qs = [q for q, c in re.findall(r"myQuality (\w+)\s+myDropChance ([\d.]+)", body) if float(c) > 0]
                    qs += re.findall(r"myQuality (\w+)\s+myDropWeights", body)
                    charts[m.group(1).lower()] = sorted(set(qs))
        for q in QUALITY:        # tables also point straight at "black", "orange", ...
            charts.setdefault(q.lower(), [q])

        # ---- lists, tables ----
        entries = []         # {label, w, inc, exc, table, items}
        lists = {}           # list name -> [entry ids]

        def read_entries(block):
            ids = []
            for c in block.children:
                if c.type == "LootItem":
                    inc = [t for t in _tags(c.child("myIncludeTags"))]
                    exc = [t for t in _tags(c.child("myExcludeTags"))]
                    got = set()
                    for t in inc:
                        got |= by_tag.get(t.lower(), set())
                    for t in exc:
                        got -= by_tag.get(t.lower(), set())
                    w = float(c.get("myDropWeight", "100") or 100)
                    qc = _ref(c.get("myQualityChart", ""))
                    entries.append({"label": c.name or "", "w": w, "inc": inc, "exc": exc, "qc": qc,
                                    "items": sorted(got), "table": ""})
                    ids.append(len(entries) - 1)
                elif c.type == "LootTableItem":
                    entries.append({"label": c.name or "", "w": float(c.get("myDropWeight", "100") or 100), "inc": [], "exc": [],
                                    "qc": "", "items": [], "table": _ref(c.get("myTable", ""))})
                    ids.append(len(entries) - 1)
            return ids

        tables = {}
        for n, s in texts.items():
            if not (n.endswith(".rejuice") or n.endswith(".mloottable")) or ("LootItemList" not in s and "LootTable" not in s):
                continue
            try:
                root = parse_juice(s)
            except Exception:
                continue
            for b in root.children:
                if b.type == "LootItemList" and b.name:
                    lists[b.name.lower()] = read_entries(b)
                elif b.type == "LootTable" and b.name:
                    groups = []
                    gl = b.child("myLootGroups")
                    for g in (gl.children if gl else []):
                        if g.type != "LootGroup":
                            continue
                        grp = {"label": g.name or "", "chance": float(g.get("myDropChancePercentage", "100") or 100),
                               "qc": _ref(g.get("myQualityChart", "")),
                               "event": any("BonusRewardEvent" in (c.type or "") for c in (g.child("myConditions") or g).walk()) if g.child("myConditions") else False,
                               "list": "", "entries": [], "backup": "", "bentries": []}
                        li = g.child("myLootItemList")
                        if li is not None:
                            grp["entries"] = read_entries(li)
                        else:
                            grp["list"] = _ref(g.get("myLootItemList", ""))
                        bi = g.child("myBackupItemList")
                        if bi is not None:
                            grp["bentries"] = read_entries(bi)
                        else:
                            grp["backup"] = _ref(g.get("myBackupItemList", ""))
                        groups.append(grp)
                    tables[b.name.lower()] = {"file": n[len(GSD):], "groups": groups}

        # ---- who uses each table ----
        users = collections.defaultdict(list)       # table -> [source key]
        sources = {}                                # key -> {kind, label, sub, file}

        def add_source(key, kind, label, sub, table, file):
            if key not in sources:
                sources[key] = {"key": key, "kind": kind, "label": label, "sub": sub, "file": file, "tables": []}
            if table and table not in sources[key]["tables"]:
                sources[key]["tables"].append(table)
                users[table].append(key)

        # enemies (with inheritance for name, table, faction)
        npcs = {}
        for n, s in texts.items():
            if n.endswith(".mnpc"):
                h = _head(s)
                if not h:
                    continue
                lt = re.search(r"^\tmyLootTable[^\n]*=\s*([\w.+-]+)", s, re.M)
                fa = re.search(r"^\tmyDefaultFaction[^\n]*=\s*(\w+)", s, re.M)
                ro = re.search(r"^\tmyMinRole (\w+)", s, re.M)
                npcs[h[1]] = {"parent": h[2], "name": _field_line(s, "myUIName"), "lt": lt.group(1).lower() if lt else "",
                              "fa": fa.group(1) if fa else "", "role": ro.group(1) if ro else "", "file": n[len(GSD):]}

        def npc_get(k, f):
            seen = set()
            while k in npcs and k not in seen:
                seen.add(k)
                if npcs[k][f]:
                    return npcs[k][f]
                k = npcs[k]["parent"]
            return ""

        for k, v in npcs.items():
            lt = npc_get(k, "lt")
            if not lt or re.search(r"^(test|soundtest|npctesting|debug|philipdunstan|pierre|damienbagnoud)", k):
                continue
            name, role, fa = npc_get(k, "name"), npc_get(k, "role"), FACTION.get(npc_get(k, "fa"), "")
            if not name or BAD_NAME.search(name):
                continue
            kind = "boss" if role == "Named" else "enemy"
            add_source("npc:" + k, kind, name, " · ".join(x for x in (fa, {"Named": "named", "Elite": "elite", "Veteran": "veteran"}.get(role, "")) if x), lt, v["file"])

        # rewards: reward -> tables (through nested rewards)
        rw_tables, rw_kids = {}, {}
        rw_ids = set()
        for n, s in texts.items():
            if n.endswith(".mreward"):
                h = _head(s)
                if h:
                    rw_ids.add(h[1])
                    rw_tables[h[1]] = sorted(set(x.lower() for x in re.findall(r"myLootTable[^\n]*=\s*([\w.+-]+)", s)))
                    rw_kids[h[1]] = re.findall(r"=\s*([\w.+-]+)\s*$", s, re.M)
        for k in rw_kids:
            rw_kids[k] = [x.lower() for x in rw_kids[k] if x.lower() in rw_ids and x.lower() != k]

        def reward_tables(k, seen=None):
            seen = seen if seen is not None else set()
            if k in seen:
                return set()
            seen.add(k)
            out = set(rw_tables.get(k, []))
            for c in rw_kids.get(k, []):
                out |= reward_tables(c, seen)
            return out

        ref_rx = re.compile(r"^\s*(\w+)\s*(?:\"[^\"]*\"\s*)?(?:<[^>\n]*>\s*)?=\s*([\w.+-]+)\s*$", re.M)
        for n, s in texts.items():
            ext = n.rsplit(".", 1)[-1]
            if ext in ("mreward", "mitem", "mnpc", "mloottable", "mlootqualitychart") or "lootitemlist" in n:
                continue
            base = n.rsplit("/", 1)[-1].rsplit(".", 1)[0]
            if re.search(r"(^|_)(test|debug|template)(_|$)", base, re.I):
                continue
            for m in ref_rx.finditer(s):
                field, target = m.group(1), m.group(2).lower()
                tbls = reward_tables(target) if target in rw_ids else ({target} if field == "myLootTable" else set())
                if not tbls:
                    continue
                if ext == "mmission":
                    title = _field_line(s, "myHeadingText")
                    if not title or (" " not in title and "_" in title):
                        title = _nice(re.sub(r"^(de|mm|sm|me|pe|enc|ann-p|wsp)_", "", (title or base).lower()))
                        title = " ".join(w.capitalize() for w in title.split())
                    diff = DIFFICULTY.get(field, _nice(field.replace("my", "", 1).replace("Reward", "")))
                    key, kind, label, sub = "mission:" + base, "mission", title, ""
                    for t in tbls:
                        add_source(key + "|" + field, kind, label, diff, t, n[len(GSD):])
                    continue
                if ext == "massignment":
                    key, kind, label, sub = "assignment:" + base, "assignment", _field_line(s, "myTitle") or _nice(base), "assignment"
                elif ext == "mvendorconfig":
                    vname = _field_line(s, "myUIName") or "Vendor"
                    where = " ".join({"boo": "Base of Operations", "dz": "Dark Zone", "uw": "Underground"}.get(w, w.capitalize())
                                     for w in re.sub(r"^vendor_config_?", "", base).split("_") if w)
                    key, kind, label, sub = "vendor:" + base, "vendor", vname, where
                elif ext == "mbooupgrade":
                    key, kind, label, sub = "boo:" + base, "other", _nice(re.sub(r"^baseofoperations_", "", base)), "Base of Operations upgrade"
                elif base == "collectabletypes":
                    key, kind, label, sub = "collect:" + target, "other", _nice(target.replace("reward_group_", "")), "collectibles"
                elif base == "pvpdata":
                    key, kind, label, sub = "dz:" + field, "darkzone", _nice(re.sub(r"^my|Reward$", "", field)), "Dark Zone"
                elif ext == "mcutscene":
                    key, kind, label, sub = "cut:" + base, "other", _nice(base.replace("cutscene_", "")), "cutscene"
                else:
                    key, kind, label, sub = "misc:" + base + ":" + field, "other", _nice(base), _nice(field.replace("my", "", 1))
                for t in tbls:
                    add_source(key, kind, label, sub, t, n[len(GSD):])

        for iid, it in items.items():          # caches and boxes you open
            if it["lt"] and it["show"]:
                for t in it["lt"]:
                    add_source("open:" + iid, "cache", it["name"], "opening it", t, it["file"])

        # nested tables: a table used inside another table inherits that table's sources
        parents = collections.defaultdict(set)
        for tn, t in tables.items():
            for g in t["groups"]:
                for e in g["entries"] + lists.get(g["list"], []):
                    if entries[e]["table"]:
                        parents[entries[e]["table"]].add(tn)
        for ln, ids in lists.items():
            for e in ids:
                if entries[e]["table"]:
                    for tn, t in tables.items():
                        if any(g["list"] == ln for g in t["groups"]):
                            parents[entries[e]["table"]].add(tn)
        return {"v": CACHE_VERSION, "items": items, "charts": charts, "entries": entries, "lists": lists,
                "tables": tables, "sources": sources, "users": dict(users), "parents": {k: sorted(v) for k, v in parents.items()}}

    def _derive(self):
        d = self.data
        # entry -> [(table, group index, backup?)]
        self.entry_groups = collections.defaultdict(list)
        for tn, t in d["tables"].items():
            for gi, g in enumerate(t["groups"]):
                for e in g["entries"] + d["lists"].get(g["list"], []):
                    self.entry_groups[e].append((tn, gi, False))
                for e in g["bentries"] + d["lists"].get(g["backup"], []):
                    self.entry_groups[e].append((tn, gi, True))
        self.item_entries = collections.defaultdict(list)
        for ei, e in enumerate(d["entries"]):
            aimed = any("exotic" in t.lower() for t in e["inc"]) or len(e["items"]) <= SMALL_POOL
            for iid in e["items"]:
                # exotics only come from rolls aimed at exotics (or at that item), not from "any gun" pools
                if d["items"][iid]["exotic"] and not aimed:
                    continue
                self.item_entries[iid].append(ei)
        self._src_cache = {}
        self._ts = {}
        self.extra = {}          # item id -> sources found another way (the Wardrobe's list for clothing)

    def table_sources(self, tn, depth=0, seen=None):
        """Every source key that can roll table tn (directly or through tables that contain it)."""
        if depth == 0:
            if tn not in self._ts:
                self._ts[tn] = sorted(set(self._table_sources(tn, 0, set())))
            return self._ts[tn]
        return self._table_sources(tn, depth, seen)

    def _table_sources(self, tn, depth, seen):
        if tn in seen or depth > 6:
            return []
        seen.add(tn)
        out = list(self.data["users"].get(tn, []))
        for p in self.data["parents"].get(tn, []):
            out += self._table_sources(p, depth + 1, seen)
        return out

    def _can_roll(self, item, qc):
        q = set(item["qual"])
        cq = set(self.data["charts"].get(qc, []))
        if not q or not cq:
            return True
        if "Exotic" in q:
            q.add("Orange")
        return bool(q & cq)

    # ------------------------------------------------------------------ queries
    def item_list(self):
        d = self.ensure()
        if getattr(self, "_list_for", None) is d:
            return self._list
        out = []
        for k, (iid, it) in enumerate(d["items"].items()):
            if k % 300 == 0:
                self.progress = "finding drop places %d / %d" % (k, len(d["items"]))
            if not it["show"]:
                continue
            n = len(self.item_sources(iid, brief=True)) + len(self.extra.get(iid, []))
            out.append({"id": iid, "name": it["name"], "cat": it["cat"], "slot": it["slot"], "exotic": it["exotic"],
                        "store": it["store"], "sources": n, "classified": any("Classified" in t for t in it["tags"]),
                        "set": next((t for t in it["tags"] if re.match(r"Armor_Set_(Classified_)?[A-Z][a-z]+(_T\d)?$", t)), "")})
        out.sort(key=lambda x: (x["cat"], x["name"].lower()))
        self.progress = "ready"
        self._list, self._list_for = out, d
        return out

    def item_sources(self, iid, brief=False):
        d = self.ensure()
        key = (iid, brief)
        if key in self._src_cache:
            return self._src_cache[key]
        it = d["items"].get(iid)
        if not it:
            raise KeyError(iid)
        best = {}
        for ei in self.item_entries.get(iid, []):
            e = d["entries"][ei]
            pool = len(e["items"])
            for tn, gi, backup in self.entry_groups.get(ei, []):
                g = d["tables"][tn]["groups"][gi]
                qc = e["qc"] or g["qc"]
                if not self._can_roll(it, qc):
                    continue
                for sk in self.table_sources(tn):
                    s = d["sources"][sk]
                    rec = {"source": sk, "kind": s["kind"], "label": s["label"], "sub": s["sub"], "table": tn,
                           "group": g["label"], "chance": g["chance"], "pool": pool, "backup": backup, "event": g["event"],
                           "qualities": [QUALITY.get(q, q) for q in d["charts"].get(qc, [])], "entry": e["label"],
                           "tags": e["inc"][:6]}
                    old = best.get(sk)
                    rank = (backup, g["event"], pool, -g["chance"])
                    if old is None or rank < old[0]:
                        best[sk] = (rank, rec)
        recs = sorted((v[1] for v in best.values()), key=lambda r: (r["backup"], r["event"], r["pool"], -r["chance"], r["label"]))
        self._src_cache[key] = recs
        return recs

    def item(self, iid):
        d = self.ensure()
        it = d["items"].get(iid)
        if not it:
            raise KeyError(iid)
        recs = self.item_sources(iid)
        kinds = collections.OrderedDict((k, []) for k in ("mission", "boss", "vendor", "cache", "darkzone", "assignment", "enemy", "other"))
        for r in recs:
            kinds.setdefault(r["kind"], []).append(r)
        # enemies sharing one table are shown as one row with a count
        grouped = collections.OrderedDict()
        for k, rs in kinds.items():
            if not rs:
                continue
            if k in ("enemy", "boss"):
                by = collections.OrderedDict()
                for r in rs:
                    by.setdefault((r["table"], r["group"]), []).append(r)
                rows = []
                for (tn, gname), rr in by.items():
                    if len(rr) == 1:
                        rows.append(rr[0])
                    else:
                        r0 = dict(rr[0])
                        names = sorted(set(x["label"] for x in rr))
                        r0["label"] = "%d %s" % (len(rr), "named enemies" if k == "boss" else "enemy types")
                        r0["sub"] = ", ".join(names[:8]) + (" …" if len(names) > 8 else "")
                        r0["count"] = len(rr)
                        rows.append(r0)
                grouped[k] = rows
            else:
                grouped[k] = rs
        return {"id": iid, "name": it["name"], "cat": it["cat"], "slot": it["slot"], "tags": it["tags"],
                "qualities": [QUALITY.get(q, q) for q in it["qual"]], "exotic": it["exotic"], "store": it["store"],
                "file": it["file"], "groups": grouped, "total": len(recs), "extra": self.extra.get(iid, []),
                "specific": sum(1 for r in recs if r["pool"] <= SMALL_POOL and not r["backup"])}

    def source_list(self):
        d = self.ensure()
        out = []
        seen = set()
        for k, s in d["sources"].items():
            base = k.split("|")[0]
            if base in seen and s["kind"] == "mission":
                continue
            seen.add(base)
            out.append({"key": base if s["kind"] == "mission" else k, "kind": s["kind"], "label": s["label"],
                        "sub": "" if s["kind"] == "mission" else s["sub"]})
        out.sort(key=lambda x: (x["kind"], x["label"].lower()))
        return out

    def source(self, key):
        d = self.ensure()
        keys = [k for k in d["sources"] if k == key or k.startswith(key + "|")]
        if not keys:
            raise KeyError(key)
        s0 = d["sources"][keys[0]]
        parts = []
        for k in keys:
            s = d["sources"][k]
            for tn in s["tables"]:
                parts.append({"difficulty": s["sub"] if s["kind"] == "mission" else "", "table": tn,
                              "groups": self._table_view(tn)})
        return {"key": key, "kind": s0["kind"], "label": s0["label"], "sub": "" if s0["kind"] == "mission" else s0["sub"],
                "file": s0["file"], "parts": parts}

    def _table_view(self, tn, depth=0):
        d = self.data
        t = d["tables"].get(tn)
        if not t or depth > 3:
            return []
        out = []
        for g in t["groups"]:
            ents = []
            for ei in g["entries"] + d["lists"].get(g["list"], []):
                e = d["entries"][ei]
                if e["table"]:
                    ents.append({"label": e["label"], "table": e["table"], "groups": self._table_view(e["table"], depth + 1)})
                    continue
                shown = [d["items"][i] for i in e["items"] if d["items"][i]["show"]]
                qc = e["qc"] or g["qc"]
                shown = [i for i in shown if self._can_roll(i, qc)]
                if not (any("exotic" in t.lower() for t in e["inc"]) or len(e["items"]) <= SMALL_POOL):
                    shown = [i for i in shown if not i["exotic"]]
                ents.append({"label": e["label"], "tags": e["inc"][:8], "count": len(shown), "weight": e["w"],
                             "sample": [{"id": i["id"], "name": i["name"]} for i in sorted(shown, key=lambda i: i["name"])[:40]]})
            out.append({"label": g["label"], "chance": g["chance"], "event": g["event"],
                        "qualities": [QUALITY.get(q, q) for q in d["charts"].get(g["qc"], [])], "entries": ents,
                        "list": g["list"]})
        return out


class Handler:
    def __init__(self, get_archive):
        self.get_archive = get_archive
        self.loot = None
        self.arch = None
        self.building = False

    def get(self):
        a = self.get_archive()
        if self.loot is None or self.arch is not a:
            try:
                st = os.stat(os.path.join(a.data_dir, "sdf.sdftoc"))
                key = "%s|%d|%d" % (a.data_dir, st.st_size, int(st.st_mtime))
            except (OSError, AttributeError):
                key = None
            self.loot = Loot(a.names, lambda n: a.read(n).decode("utf-8", "replace"), key)
            self.arch = a
            self.loot.ensure()
            try:
                from . import characters
                for o in characters.Outfits(a).ensure().get("items", []):
                    if o.get("sources"):
                        self.loot.extra[o["id"].lower()] = o["sources"]
            except Exception:
                pass
        return self.loot

    def handle(self, method, path, arg):
        if not path.startswith("/api/loot/") or method != "GET":
            return None
        from .server import Response
        op = path[len("/api/loot/"):]
        if op == "status":
            lt = self.loot
            return {"ready": bool(lt and lt.data), "progress": lt.progress if lt else "starting"}
        lt = self.get()
        try:
            if op == "items":
                return {"items": lt.item_list()}
            if op == "item":
                return lt.item(arg.get("id", "").lower())
            if op == "sources":
                return {"sources": lt.source_list()}
            if op == "source":
                return lt.source(arg.get("key", ""))
        except KeyError:
            return Response({"error": "not found"}, code=404)
        return None
