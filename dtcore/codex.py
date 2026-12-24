"""
Gear & Intel: gear sets with their bonuses, talents and perks, and the intel you collect (phone
recordings, ECHOs, agent files, crashed drones, survival guide, Underground logs), plus loading-screen
tips. Read-only, from rogue/game system data/.

Texts are the English ones written in the config files. A few collectibles only have placeholder text
there (the real text is in the game's language files, which the toolkit can't read yet): those are marked.

/api/codex/sets       gear sets: pieces, bonuses by piece count, talents
/api/codex/talents    talents and perks by group, with their numbers filled in where the files give them
/api/codex/intel      collectibles by type and episode, with transcripts
/api/codex/tips       loading-screen tips
"""
import collections
import re
import threading

GSD = "rogue/game system data/"
REQ = {"4F5DDEA254099FED00000C56A35BEC04": "Firearms", "4F5DDEA254099FED00000C578BE581FE": "Stamina",
       "4F5DDEA254099FED00000C58": "Electronics"}
REQ_WORD = {"Offensive": "Firearms", "Defensive": "Stamina", "Support": "Electronics", "Tech": "Electronics"}
PLACEHOLDER = re.compile(r"^(temp\b.*|test description.*|.*\b(short|long) description|crashed drone short description|"
                         r"handbook \d+|[\w]+_\w+( (name|short|long|description))?|ec_a\d+|description|crashed drone \d+)$", re.I)


def pretty_attr(n):
    n = re.sub(r"(ModBonus|Bonus|Mod)$", "", n)
    n = re.sub(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", n).replace("DMG", "Damage").replace("DZ", "Dark Zone ")
    return re.sub(r"\s+", " ", n).strip()


def txt(v, keep_lines=False):
    m = re.search(r'text = (?:\\"(.*?)\\"(?=[,}"]|$)|\'(.*?)\')', v or "", re.S)
    if not m:
        return ""
    t = m.group(1) if m.group(1) is not None else m.group(2)
    t = re.sub(r"<[^>]+>", "", t).replace('\\"', '"').replace("\\\\", "\\").replace('\\"', '"')
    if keep_lines:
        t = t.replace("\\n", "\n")
        return "\n".join(re.sub(r"[ \t]+", " ", l).strip() for l in t.split("\n")).strip()
    t = t.replace("\\n", " ").replace("\n", " ")
    return re.sub(r"\s+", " ", t).strip()


def field(s, name, keep_lines=False):
    m = re.search(r"^\t%s (\"[^\n]*\"|'[^\n]*')\s*$" % re.escape(name), s, re.M)
    return txt(m.group(1), keep_lines) if m else ""


def _head(s):
    m = re.search(r'^(?!include\b)(\w+) ("[^"\n]*"|[\w.+-]+)(?: < uid=\w+ >)?(?: : ([\w.+-]+))?[ \t\r]*$', s, re.M)
    return (m.group(1), m.group(2).strip('"'), (m.group(3) or "")) if m else None


def _nice(s):
    s = re.sub(r"[_\-]+", " ", s).strip()
    return s[:1].upper() + s[1:]


def pct(v):
    """Bonus values as the files write them: under 1 is a share (0.3 = +30 %), else a count."""
    try:
        x = float(v)
    except ValueError:
        return v
    if abs(x) < 1 and x != 0:
        return "%+g%%" % round(x * 100, 2)
    return "%+g" % x


def fill(tip, values):
    """{0} {1} ... in a tooltip -> the numbers from the talent file, in order."""
    def one(m):
        i = int(m.group(1))
        if i >= len(values):
            return "X"
        v = values[i]
        try:
            x = float(v)
        except ValueError:
            return str(v)
        after = tip[m.end():m.end() + 1]
        if after == "%" and abs(x) <= 1 and x != 0:
            x *= 100
        return "%g" % round(x, 2)
    return re.sub(r"\{(\d+)\}", one, tip)


class Codex:
    def __init__(self, names, read_text):
        self.names = names
        self.read_text = read_text
        self.lock = threading.RLock()
        self.cache = {}

    def _read(self, n):
        try:
            return self.read_text(n)
        except Exception:
            return ""

    def _files(self, rx):
        r = re.compile(rx, re.I)
        return [n for n in self.names if n.startswith(GSD) and r.search(n[len(GSD):])]

    def _once(self, key, fn):
        with self.lock:
            if key not in self.cache:
                self.cache[key] = fn()
            return self.cache[key]

    # ------------------------------------------------------------------ talents
    def _talents(self):
        out = {}
        for n in self._files(r"^juice/talent/.+\.mtalent$"):
            s = self._read(n)
            h = _head(s)
            if not h:
                continue
            tid = h[1].lower()
            name, tip = field(s, "myUIName"), field(s, "myToolTipText")
            vals = re.findall(r"^\t\tstring %?\w+ ([-\d.]+)\s*$", s, re.M)
            vals += re.findall(r"myFormula ([-\d.]+)", s)
            vals += re.findall(r"^\t\t\tmyValue ([-\d.]+)", s, re.M)
            req = []
            for blk in re.finditer(r"AttributeRequirement (\"[^\"]*\"|\w+)\s*\{\s*myAttributeUID (\w+)\s*myRequirementLevel (\w+)", s):
                nm = blk.group(1).strip('"')
                req.append("%s %s" % (REQ_WORD.get(nm) or REQ.get(blk.group(2)) or next((v for k, v in REQ.items() if blk.group(2).startswith(k)), "stat"), blk.group(3).lower()))
            base = n.rsplit("/", 1)[-1].lower()
            arch = re.search(r"myArchetype (\w+)", s)
            if base.startswith("boo_"):
                grp = "Perks"
            elif base.startswith("gear_set_talent"):
                grp = "Gear set talents"
            elif base.startswith("talent_exotic"):
                grp = "Exotic weapon talents"
            elif base.startswith("unlock_"):
                grp = "Weapon talents"
            elif base.startswith("signature"):
                grp = "Signature skills"
            elif base.startswith(("gear_talent", "gear_")):
                grp = "Gear talents"
            elif base.startswith("seasons"):
                grp = "Season talents"
            elif arch and arch.group(1) in ("Offensive", "Defensive", "Support", "Tactics"):
                grp = "Character talents"
            else:
                grp = "Other talents"
            out[tid] = {"id": h[1], "name": name, "tip": fill(tip, vals) if tip else "", "raw": tip, "values": vals,
                        "group": grp, "needs": req, "arch": arch.group(1) if arch and arch.group(1) != "None" else "",
                        "file": n[len(GSD):], "test": bool(re.search(r"(^|_)(test|debug|template)(_|\.|$)", base)) or not name}
        return out

    def talents(self):
        t = self._once("talents", self._talents)
        groups = collections.OrderedDict((g, []) for g in ("Character talents", "Weapon talents", "Exotic weapon talents",
                                                             "Gear set talents", "Gear talents", "Perks", "Signature skills",
                                                             "Season talents", "Other talents"))
        seen = set()
        for v in sorted(t.values(), key=lambda v: v["name"].lower()):
            if v["test"] or (v["name"], v["tip"]) in seen:
                continue
            seen.add((v["name"], v["tip"]))
            groups.setdefault(v["group"], []).append({k: v[k] for k in ("id", "name", "tip", "needs", "arch", "file")})
        return {"groups": [{"title": g, "items": it} for g, it in groups.items() if it]}

    # ------------------------------------------------------------------ gear sets
    def _item_names(self):
        names, parent = {}, {}
        for n in self._files(r"^juice/item/.+\.mitem$"):
            s = self._read(n)
            h = _head(s)
            if h:
                k = h[1].lower()
                names[k] = field(s, "myUIName")
                parent[k] = h[2].lower()
        out = {}
        for k in names:
            p, seen = k, set()
            while p in names and p not in seen and not names[p]:
                seen.add(p)
                p = parent.get(p, "")
            out[k] = names.get(p, "") or _nice(k)
        return out

    def sets(self):
        def build():
            tal = self._once("talents", self._talents)
            items = self._once("items", self._item_names)
            out = []
            for n in self._files(r"^juice/item/.+\.mgearset$"):
                s = self._read(n)
                m = re.search(r"^GearSet (\w+)", s, re.M)
                if not m:
                    continue
                name = field(s, "myUIName") or _nice(m.group(1))
                pieces = []
                for p in re.finditer(r"GearSetItemPair (\w+)\s*\{\s*myItem[^\n]*=\s*([\w.+-]+)\s*(?:myClassifiedItem[^\n]*=\s*([\w.+-]+))?", s):
                    pieces.append({"slot": {"Back": "Backpack", "Chest": "Vest", "Face": "Mask", "Hands": "Gloves", "Knees": "Kneepads",
                                            "Thighs": "Holster"}.get(p.group(1), p.group(1)),
                                   "item": items.get(p.group(2).lower(), p.group(2)), "id": p.group(2).lower(),
                                   "classified": items.get((p.group(3) or "").lower(), "") if p.group(3) else "",
                                   "classified_id": (p.group(3) or "").lower()})
                alts = [{"item": items.get(a.lower(), a), "id": a.lower()} for a in re.findall(r"^\t\t\w+Item[^\n]*=\s*([\w.+-]+)\s*$", s[s.find("myAlternativeItems"):s.find("myUnlocks")] if "myAlternativeItems" in s else "", re.M)]
                bonuses = []
                body = s[s.find("myUnlocks"):] if "myUnlocks" in s else ""
                for u in re.finditer(r"GearSetUnlock (\"[^\"]*\"|\w+)\s*\{(.*?)\n\t\t\}", body, re.S):
                    b = u.group(2)
                    cnt = re.search(r"myRequiredNumberOfItems (\d+)", b)
                    eff = [{"name": pretty_attr(e.group(1).strip('"')), "value": pct(e.group(2))}
                           for e in re.finditer(r"BonusAttributeRef (\"[^\"]*\"|\w+)\s*\{\s*myAttributeUID \w+\s*myValue ([-\d.]+)", b)]
                    tl = []
                    for t in re.findall(r"Talent [^\n]*=\s*([\w.+-]+)", b):
                        tv = tal.get(t.lower())
                        if tv:
                            tl.append({"name": tv["name"], "tip": tv["tip"]})
                    bonuses.append({"pieces": int(cnt.group(1)) if cnt else 0, "label": u.group(1).strip('"'), "effects": eff,
                                    "talents": tl, "classified": "myClassifiedOnly TRUE" in b})
                tier = re.search(r"t(?:ier)?_?(\d)", m.group(1).lower())
                out.append({"id": m.group(1), "name": name, "tier": int(tier.group(1)) if tier else 0, "pieces": pieces,
                            "alternatives": alts, "bonuses": sorted(bonuses, key=lambda b: b["pieces"]), "file": n[len(GSD):]})
            out.sort(key=lambda x: (x["name"].lower(), x["tier"]))
            return {"sets": out}
        return self._once("sets", build)

    # ------------------------------------------------------------------ intel
    def intel(self):
        def build():
            lower = {}      # collectible pictures are UI images without a .dds header: not shown yet
            types, eps = {}, {}
            t = self._read(GSD + "juice/collectables/collectabletypes.juice")
            for m in re.finditer(r"^CollectableTypeInfo (\w+)\s*\{(.*?)^\}", t, re.M | re.S):
                b = m.group(2)
                ct = re.search(r"myCollectableType (\w+)", b)
                types[ct.group(1) if ct else m.group(1)] = {"title": field(b, "mySingularTitle") or _nice(m.group(1)),
                                                             "plural": re.sub(r"\s+", " ", field(b, "myTitle")).title() or _nice(m.group(1)),
                                                             "about": field(b, "myLockedText")}
            e = self._read(GSD + "juice/collectables/collectableepisodes.juice")
            for m in re.finditer(r"^CollectableEpisodeInfo (\w+)\s*\{(.*?)^\}", e, re.M | re.S):
                if not m.group(1).lower().startswith("phonediary"):
                    continue
                ep = re.search(r"myCollectableEpisode (\w+)", m.group(2))
                eps.setdefault(ep.group(1) if ep else "Episode1", field(m.group(2), "myEpisodeTitle"))
            raw = {}
            for n in self._files(r"^juice/collectables/.+\.mcollectable$"):
                s = self._read(n)
                h = _head(s)
                if not h:
                    continue
                ct = re.search(r"myCollectableType (\w+)", s)
                img = re.search(r"myCollectableImage (\S+)", s)
                ep = re.search(r"myCollectableEpisode (\w+)", s)
                order = re.search(r"myOrderInEpisode (\d+)", s)
                raw[h[1].lower()] = {"id": h[1], "parent": h[2].lower(), "type": ct.group(1) if ct else "",
                                     "title": field(s, "myTitle"), "short": field(s, "myShortDescription"),
                                     "long": field(s, "myLongDescription", True), "audio": "myCollectableAudio" in s,
                                     "img": img.group(1) if img else "", "ep": ep.group(1) if ep else "",
                                     "order": int(order.group(1)) if order else 0, "file": n[len(GSD):]}

            def get(k, f):
                seen = set()
                while k in raw and k not in seen:
                    seen.add(k)
                    if raw[k][f]:
                        return raw[k][f]
                    k = raw[k]["parent"]
                return ""
            groups = collections.OrderedDict()
            for k, v in raw.items():
                if re.search(r"(_template|_test|^test|debug)", k) or k.endswith("template"):
                    continue
                typ = get(k, "type") or "Other"
                title, short, long_ = v["title"], v["short"], v["long"]
                ph = [x for x in (title, short, long_) if x and PLACEHOLDER.match(x.strip())]
                img = (get(k, "img") or "").lower()
                img = lower.get(img, "") if img and "collectible_" not in img.rsplit("/", 1)[-1] else ""
                ttl = title if title and not PLACEHOLDER.match(title) else ""
                if not ttl:
                    num = re.search(r"(\d+)$", v["id"])
                    ttl = "%s %s" % (types.get(typ, {}).get("title") or _nice(typ), int(num.group(1)) if num else "")
                rec = {"id": v["id"], "title": ttl.strip(), "code": v["id"],
                       "short": "" if short and PLACEHOLDER.match(short) else short,
                       "long": "" if long_ and PLACEHOLDER.match(long_) else long_, "audio": v["audio"] or bool(get(k, "audio")),
                       "image": img, "episode": eps.get(v["ep"], "") if typ == "PhoneDiary" else "", "ep": v["ep"],
                       "order": v["order"], "placeholder": False,
                       "file": v["file"]}
                if rec["short"] == rec["long"]:
                    rec["short"] = ""
                rec["placeholder"] = not rec["short"] and not rec["long"]
                groups.setdefault(typ, []).append(rec)
            out = []
            order = ["PhoneDiary", "Echo", "MissingAgent", "IncidentReport", "CrashedDrone", "Handbook", "UndergroundAudioLog", "UndergroundLore"]
            for typ in sorted(groups, key=lambda t: (order.index(t) if t in order else 99, t)):
                items = sorted(groups[typ], key=lambda r: (int(re.sub(r"\D", "", r["ep"]) or 0), r["order"], r["id"].lower()))
                ti = types.get(typ, {})
                out.append({"type": typ, "title": ti.get("plural") or _nice(typ), "about": ti.get("about", ""), "items": items,
                            "readable": sum(1 for i in items if not i["placeholder"])})
            return {"groups": out}
        return self._once("intel", build)

    def tips(self):
        def build():
            out = []
            for n in self._files(r"^juice/ui/loadingtips/.+\.mloadingtip$"):
                s = self._read(n)
                head, desc = field(s, "myHintHeader"), field(s, "myHintDescription")
                if not desc or re.search(r"(^|_)(test|debug|template)(_|$)", n.rsplit("/", 1)[-1], re.I):
                    continue
                lv = re.search(r"myLowerBound (\d+)\s*myUpperBound (\d+)", s)
                base = n.rsplit("/", 1)[-1].split("_")[0].lower()
                out.append({"title": head, "text": desc, "group": {"boo": "Base of Operations", "narrative": "Story",
                                                                    "dz": "Dark Zone", "combat": "Combat"}.get(base, _nice(base)),
                            "levels": "%s-%s" % lv.groups() if lv else ""})
            out.sort(key=lambda x: (x["group"], x["title"].lower()))
            return {"tips": out}
        return self._once("tips", build)


class Handler:
    def __init__(self, get_archive):
        self.get_archive = get_archive
        self.cx = None
        self.arch = None

    def handle(self, method, path, arg):
        if not path.startswith("/api/codex/") or method != "GET":
            return None
        a = self.get_archive()
        if self.cx is None or self.arch is not a:
            self.cx = Codex(a.names, lambda n: a.read(n).decode("utf-8", "replace"))
            self.arch = a
        op = path[len("/api/codex/"):]
        fn = {"sets": self.cx.sets, "talents": self.cx.talents, "intel": self.cx.intel, "tips": self.cx.tips}.get(op)
        return fn() if fn else None
