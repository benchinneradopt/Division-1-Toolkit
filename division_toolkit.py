"""
Division Toolkit - study and modding toolkit for Tom Clancy's The Division (2016, PC).

Run:   python division_toolkit.py            (opens the app in your browser)
       python division_toolkit.py --game "D:\\path\\to\\Tom Clancy's The Division"
       python division_toolkit.py --no-browser --port 8787

Companion apps (separate windows, same settings): texture_viewer.py, audio_browser.py,
map_reader.py. They can send file lists here with "Send to Toolkit".

Everything runs locally on 127.0.0.1. The game folder is only ever READ.
Outputs (extracted files, generated patch files, reports) go to the output folder
you choose, by default ./output next to this script.

Requires only Python 3.8+ (no extra packages). Windows and Linux.
License: MIT (see LICENSE).
"""
import bisect
import collections
import csv
import io
import json
import math
import os
import re
import struct
import sys
import threading
import time

from dtcore import settings
from dtcore.archive import Archive, Skip, WIN_BAD, PAGE
from dtcore.server import App

VERSION = "1.3.0"
HERE = settings.app_dir()
GUIDE_FILE = os.path.join(settings.resource_dir(), "GUIDE.md")
GSD = "rogue/game system data/"


# --------------------------------------------------------------------------------------
# "Juice" config parser (Snowdrop text data: .juice .rejuice .fruit .mweapon .mattrib .mdict ...)
# --------------------------------------------------------------------------------------
HEADER_RX = re.compile(r'^(\S+)(?:\s+("(?:[^"\\]|\\.)*"|[^\s<:]+))?(?:\s*<[^>]*>)?(?:\s*:\s*(\S+))?\s*$')


class Block:
    __slots__ = ("type", "name", "parent", "line", "fields", "children", "end")

    def __init__(self, type_, name, parent, line):
        self.type, self.name, self.parent, self.line = type_, name, parent, line
        self.fields = []      # (key, value, lineno)
        self.children = []
        self.end = None

    def get(self, key, default=None):
        for k, v, _ in self.fields:
            if k == key:
                return v
        return default

    def child(self, type_or_name):
        for c in self.children:
            if c.type == type_or_name or c.name == type_or_name:
                return c
        return None

    def walk(self):
        yield self
        for c in self.children:
            yield from c.walk()


def parse_juice(text):
    """Parse Snowdrop juice text into a root Block. Keeps line numbers for editing."""
    lines = text.splitlines()
    root = Block("root", None, None, -1)
    stack = [root]
    pending = None  # header line waiting for '{'
    for i, raw in enumerate(lines):
        s = raw.strip()
        if not s or s.startswith("//"):
            continue
        if s == "{":
            if pending is None:
                pending = (i, "")
            hi, htext = pending
            m = HEADER_RX.match(htext) if htext else None
            if m:
                name = m.group(2)
                if name and name.startswith('"'):
                    name = name[1:-1]
                b = Block(m.group(1), name, m.group(3), hi)
            else:
                b = Block(htext or "", None, None, hi)
            stack[-1].children.append(b)
            stack.append(b)
            pending = None
            continue
        if s == "}" or s == "};":
            if pending is not None:
                _add_field(stack[-1], pending[1], pending[0])
                pending = None
            if len(stack) > 1:
                stack[-1].end = i
                stack.pop()
            continue
        if pending is not None:
            _add_field(stack[-1], pending[1], pending[0])
            pending = None
        if s.startswith("include "):
            continue
        # A line is a header if the next meaningful line is '{'
        nxt = _next_meaningful(lines, i + 1)
        if nxt == "{":
            pending = (i, s)
        else:
            _add_field(stack[-1], s, i)
    return root


def _next_meaningful(lines, j):
    while j < len(lines):
        t = lines[j].strip()
        if t and not t.startswith("//"):
            return t
        j += 1
    return None


def _add_field(block, s, lineno):
    parts = s.split(None, 1)
    key = parts[0]
    val = parts[1] if len(parts) > 1 else ""
    if len(val) >= 2 and val[0] == '"' and val[-1] == '"':
        val = val[1:-1]
    block.fields.append((key, val, lineno))


def num(v, default=None):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def fmt_num(x):
    if float(x).is_integer() and abs(x) >= 1000:
        return "%d.0" % x
    s = ("%.6f" % x).rstrip("0")
    return s + "0" if s.endswith(".") else s


# --------------------------------------------------------------------------------------
# Gameplay data readers
# --------------------------------------------------------------------------------------
WEAPON_FIELDS = ["myDamageMin", "myDamageMax", "myRPM", "myClipSize", "myReloadTimeMS",
                 "myRangeOptimal", "myRangeMax", "myDamageMultiplierHead", "myDamageMultiplierBody",
                 "myDamageMultiplierArms", "myDamageMultiplierLegs", "myCriticalHitDamageModifier",
                 "myRecoilBase", "myRecoilIncreasePerBullet", "myRecoilMax"]


class Gameplay:
    def __init__(self, archive):
        self.a = archive
        self._cache = {}

    def files(self, sub, ext=None):
        pre = GSD + sub
        i = bisect.bisect_left(self.a.names, pre)
        out = []
        while i < len(self.a.names) and self.a.names[i].startswith(pre):
            n = self.a.names[i]
            if ext is None or n.endswith(ext):
                out.append(n)
            i += 1
        return out

    def parsed(self, name):
        if name not in self._cache:
            self._cache[name] = parse_juice(self.a.read_text(name))
        return self._cache[name]

    def try_parsed(self, name):
        try:
            return self.parsed(name)
        except (KeyError, Skip, ValueError, OSError):
            return None

    # weapons -----------------------------------------------------------------------
    def weapon_blocks(self):
        if "_weapons" in self._cache:
            return self._cache["_weapons"]
        blocks, missing = {}, []
        for n in self.files("juice/weapon/", ".mweapon"):
            root = self.try_parsed(n)
            if root is None:
                missing.append(n)
                continue
            for b in root.children:
                if b.type == "Weapon" and b.name:
                    blocks[b.name.lower()] = (b, n)
        self._cache["_weapons"] = (blocks, missing)
        return blocks, missing

    def resolve_weapon(self, key, blocks, depth=0):
        b, _ = blocks[key]
        vals = {}
        if b.parent and b.parent.lower() in blocks and depth < 20:
            vals.update(self.resolve_weapon(b.parent.lower(), blocks, depth + 1))
        for k, v, _ in b.fields:
            vals[k] = v
        return vals

    def weapons(self):
        blocks, missing = self.weapon_blocks()
        rows = []
        for key, (b, fname) in sorted(blocks.items()):
            if not (key.startswith("player_weapon_") or key.startswith("npc_weapon_")):
                continue
            vals = self.resolve_weapon(key, blocks)
            parent_known = (not b.parent) or (b.parent.lower() in blocks)
            row = {"id": b.name, "file": fname, "side": "player" if key.startswith("player_") else "npc",
                   "parent": b.parent, "complete": parent_known}
            for f in WEAPON_FIELDS:
                row[f] = num(vals.get(f))
            rows.append(row)
        return {"weapons": rows, "missing_files": missing}

    # enemies -----------------------------------------------------------------------
    def enemies(self):
        rows, missing = [], []
        for n in self.files("juice/attribute/progression/"):
            root = self.try_parsed(n)
            if root is None:
                missing.append(n)
                continue
            for b in root.children:
                if b.type != "AttributeProgression":
                    continue
                attrs = b.child("myAttributes")
                vals = {}
                if attrs:
                    for c in attrs.children:
                        if c.type == "AttributeProgressionData":
                            vals[c.name] = (num(c.get("myBaseValue")), num(c.get("myGainPerLevel")))
                if "Health" not in vals:
                    continue
                rows.append({"id": b.name, "file": n, "health": vals["Health"][0],
                             "health_gain": vals["Health"][1],
                             "armor": vals.get("Armor", (None, None))[0],
                             "special_armor": vals.get("Armor Special Role", (None, None))[0],
                             "damage": vals.get("Damage", (None, None))[0],
                             "tags": sorted(k[6:] for k, v in vals.items() if k.startswith("NPC_Is") and v[0] == 1.0),
                             "category": enemy_category(b.name, vals)})
        return {"enemies": rows, "missing_files": missing}

    # scaling / survival / balancing -------------------------------------------------------
    def brackets(self):
        root = self.try_parsed(GSD + "rejuice/difficultybracketscaling.rejuice")
        rows = []
        if root:
            for b in root.walk():
                if b.type == "BracketSetting":
                    rows.append({"name": b.name, "min": num(b.get("myMinLevel"), 0), "max": num(b.get("myMaxLevel")),
                                 "npc_level": num(b.get("myNPCLevel")),
                                 "health_scaling": num(b.get("myBracketHealthBaseScaling")),
                                 "armor_divisor": num(b.get("myBracketArmorDivisor")),
                                 "gear_score": b.get("myIsGearScoreBracket") == "TRUE"})
        return rows

    def level_balancing(self):
        root = self.try_parsed(GSD + "juice/combat/levelbalancing.juice")
        rows = []
        if root:
            for b in root.walk():
                if b.type == "LevelBalancing":
                    rows.append({"name": b.name, "level_dif": num(b.get("myLevelDif"), 0),
                                 "pve": num(b.get("myDamageModPvE"), 1.0), "evp": num(b.get("myDamageModEvP"), 1.0),
                                 "pvp": num(b.get("myDamageModPvP"))})
        return rows

    def survival(self):
        root = self.try_parsed(GSD + "rejuice/survivalmechanicssettings.rejuice")
        out = {}
        if root:
            for b in root.walk():
                for k, v, _ in b.fields:
                    if k.endswith("Rate"):
                        out[k[2:]] = num(v)
        return out

    def formulas(self):
        """Key attribute formulas, read straight from the attribute dictionaries."""
        want = {"HealthFinal": "attribute_dictionary", "ArmorMitigationPercentageCalc": "attribute_dictionary",
                "PhysicalDamageMitigationPercentageFinal": "attribute_dictionary",
                "HealthSegmentsFinal": "attribute_dictionary", "HealthRegenDelayFinal": "attribute_dictionary",
                "PrimaryOffensiveCalc": "attribute_dictionary", "PrimaryDefensiveCalc": "attribute_dictionary",
                "PhysicalDamageMaxFinal": "weapon_dictionary", "PhysicalDamageMinFinal": "weapon_dictionary",
                "DamageMultiplierHeadFinal": "weapon_dictionary", "ScalingDifficultyHealthMod": "mp_scaling_dictionary",
                "DownedHealthFinal": "attribute_dictionary", "BleedingOutHealthFinal": "attribute_dictionary"}
        out = []
        for attr, dic in want.items():
            root = self.try_parsed(GSD + "juice/attribute/dictionary/%s.mdict" % dic)
            if root is None:
                out.append({"attribute": attr, "file": dic, "formula": None, "specializations": []})
                continue
            found = None
            for b in root.walk():
                if b.type == "AttributeDefinition" and b.name == attr:
                    found = b
                    break
            specs = []
            if found:
                sp = found.child("mySpecializations")
                if sp:
                    for s in sp.children:
                        specs.append({"name": s.name, "condition": s.get("myCondition"), "formula": s.get("myFormula")})
            out.append({"attribute": attr, "file": dic, "formula": found.get("myOriginalFormula") if found else None,
                        "specializations": specs})
        return out


# Non-enemies and special cases the realism patch leaves alone.
ENEMY_SKIP = re.compile(r"drone|turret|target|dummy|test|vhq|raven|fortification|vehicle|helicopter|1hp|"
                        r"dlc01_tank|minitank|hostage|civ|dog|\brat|pigeon|support_?station|claymore|seekermine|"
                        r"skill|jammer|explosion|companion|player_|e3_backstage|gotocover|jtf|cpt_", re.I)
# Known enemy factions (Rioters, Cleaners, Rikers, LMB, First Wave/Hunters, Underground, survival DZ) and the
# generic enemy templates. Anything not recognised is left alone rather than guessed.
ENEMY_PREFIX = re.compile(r"^(gen|cle|bra|lmb2?|sog|hun|uw_hun|pal|svdz)_|^default_named|^prototype_bs|"
                          r"^(grunt|elite|heavy|medic|rusher|riot_?shield|smoker|subordinate|grenadier|advanced_ai)", re.I)


def enemy_category(name, vals):
    n = name.lower()
    if ENEMY_SKIP.search(n):
        return "skip"
    faction = any(k.startswith("NPC_IsFaction") and v[0] == 1.0 for k, v in vals.items())
    if not (faction or ENEMY_PREFIX.search(n)):
        return "skip"
    if re.search(r"boss|named|svdz_", n):
        return "named"
    if vals.get("NPC_IsArchetypeTank", (0,))[0] == 1.0 or re.search(r"tank|heavy|elite|juggernaut|gunner", n):
        return "heavy"
    return "regular"


# --------------------------------------------------------------------------------------
# Realism patch generator
# --------------------------------------------------------------------------------------
REALISM_DEFAULTS = {
    "bracket_health_scaling": 1.0,
    "armor_divisor": 8200,
    "level_gap_damage": 1.0,
    "coop_health_scaling": 1.0,
    "flat_weapon_damage": True,
    "player_health": 300,
    "enemy_health_regular": 300,
    "enemy_health_heavy": 450,
    "enemy_health_named": 600,
    "enemy_armor": 0,
    "armor_cap": 0.35,
    "headshot_multiplier": 6.0,
    "npc_damage_multiplier": 1.25,
    "health_segments": 1,
    "cover_regen": 0,
}


class Patcher:
    def __init__(self, gameplay, values):
        self.g = gameplay
        self.v = dict(REALISM_DEFAULTS)
        self.v.update({k: values[k] for k in values if k in REALISM_DEFAULTS})
        self.files = {}      # name -> list of lines
        self.changes = []    # (file, line, old, new, why)
        self.notes = []

    def lines(self, name):
        if name not in self.files:
            self.files[name] = self.g.a.read_text(name).splitlines(keepends=True)
        return self.files[name]

    def set_line(self, name, lineno, key, newval, why, quote=False):
        ls = self.lines(name)
        old = ls[lineno]
        indent = old[:len(old) - len(old.lstrip())]
        eol = "\r\n" if old.endswith("\r\n") else "\n"
        val = '"%s"' % newval if quote else newval
        new = "%s%s %s%s" % (indent, key, val, eol)
        if new != old:
            ls[lineno] = new
            self.changes.append((name, lineno + 1, old.strip(), new.strip(), why))

    def safe(self, label, fn):
        try:
            fn()
        except (KeyError, Skip, ValueError, OSError) as ex:
            self.notes.append("%s: skipped (%s)" % (label, ex))

    def run(self):
        v = self.v
        self.safe("1-2 bracket scaling", self.p_brackets)
        self.safe("3 level gap", self.p_level_gap)
        self.safe("4 co-op scaling", self.p_coop)
        if v["flat_weapon_damage"]:
            self.safe("5 flat weapon damage", self.p_flat_damage)
        self.safe("6/8/11 player health, armor cap, regen", self.p_attributes)
        self.safe("7 enemy health", self.p_enemies)
        self.safe("9-10 weapons", self.p_weapons)
        self.notes.append("12 survival needs: the rates already exist in "
                          "rejuice/survivalmechanicssettings.rejuice, but how the game switches them on outside "
                          "Survival mode is not mapped yet. Not changed.")
        return self

    def p_brackets(self):
        name = GSD + "rejuice/difficultybracketscaling.rejuice"
        root = self.g.parsed(name)
        for b in root.walk():
            for k, val, ln in b.fields:
                if k == "myBracketHealthBaseScaling":
                    self.set_line(name, ln, k, fmt_num(self.v["bracket_health_scaling"]), "1 gear-score health multiplier")
                if k == "myBracketArmorDivisor":
                    self.set_line(name, ln, k, str(int(self.v["armor_divisor"])), "2 armor divisor")

    def p_level_gap(self):
        name = GSD + "juice/combat/levelbalancing.juice"
        root = self.g.parsed(name)
        for b in root.walk():
            for k, val, ln in b.fields:
                if k == "myDamageModEvP":
                    self.set_line(name, ln, k, fmt_num(self.v["level_gap_damage"]), "3 level-gap damage")

    def _attr_def(self, name, attr):
        root = self.g.parsed(name)
        for b in root.walk():
            if b.type == "AttributeDefinition" and b.name == attr:
                return b
        raise KeyError("%s not found in %s" % (attr, name.split("/")[-1]))

    def p_coop(self):
        name = GSD + "juice/attribute/dictionary/mp_scaling_dictionary.mdict"
        b = self._attr_def(name, "ScalingDifficultyHealthMod")
        for s in b.walk():
            for k, val, ln in s.fields:
                if k in ("myFormula", "myOriginalFormula") and num(val) is not None:
                    self.set_line(name, ln, k, fmt_num(self.v["coop_health_scaling"]), "4 co-op health scaling")

    def p_flat_damage(self):
        name = GSD + "juice/attribute/dictionary/weapon_dictionary.mdict"
        for attr, field in (("PhysicalDamageMaxFinal", "PhysicalDamageMax"), ("PhysicalDamageMinFinal", "PhysicalDamageMin"),
                            ("NormalizedPhysicalDamageMaxFinal", "PhysicalDamageMax"),
                            ("NormalizedPhysicalDamageMinFinal", "PhysicalDamageMin")):
            try:
                b = self._attr_def(name, attr)
            except KeyError as ex:
                self.notes.append("5: %s" % ex)
                continue
            for s in b.walk():
                for k, val, ln in s.fields:
                    if k in ("myOriginalFormula", "myFormula"):
                        self.set_line(name, ln, k, "TestDamageScaling * Weapon.%s" % field,
                                      "5 gun damage = listed base damage", quote=True)

    def p_attributes(self):
        name = GSD + "juice/attribute/dictionary/attribute_dictionary.mdict"
        v = self.v
        hb = self._attr_def(name, "HealthFinal")
        for k, val, ln in hb.fields:
            if k == "myOriginalFormula":
                self.set_line(name, ln, k, fmt_num(v["player_health"]), "6 player health", quote=True)
        sp = hb.child("mySpecializations")
        if sp:
            for s in sp.children:
                if s.name == "Normalized":
                    for k, val, ln in s.fields:
                        if k == "myFormula":
                            self.set_line(name, ln, k, fmt_num(v["player_health"]), "6 player health (normalized)", quote=True)
        for attr in ("ArmorMitigationPercentageCalc", "PhysicalDamageMitigationPercentageFinal"):
            b = self._attr_def(name, attr)
            for s in b.walk():
                for k, val, ln in s.fields:
                    if k in ("myOriginalFormula", "myFormula") and re.match(r"(?i)\s*min\(\s*0\.\d+", val):
                        new = re.sub(r"(?i)^(\s*min\(\s*)0\.\d+", lambda m: m.group(1) + fmt_num(v["armor_cap"]), val)
                        self.set_line(name, ln, k, new, "8 armor cap", quote=True)
        b = self._attr_def(name, "HealthSegmentsFinal")
        for k, val, ln in b.fields:
            if k == "myOriginalFormula":
                self.set_line(name, ln, k, "%d" % int(v["health_segments"]), "11 health segments", quote=True)
        b = self._attr_def(name, "HealthRegenRateInCoverCalc")
        for s in b.walk():
            for k, val, ln in s.fields:
                if k in ("myOriginalFormula", "myFormula"):
                    self.set_line(name, ln, k, fmt_num(v["cover_regen"]), "11 health regen in cover", quote=num(val) is None)

    def p_enemies(self):
        v = self.v
        target = {"regular": v["enemy_health_regular"], "heavy": v["enemy_health_heavy"], "named": v["enemy_health_named"]}
        skipped = 0
        for n in self.g.files("juice/attribute/progression/"):
            root = self.g.try_parsed(n)
            if root is None:
                continue
            for b in root.children:
                if b.type != "AttributeProgression":
                    continue
                attrs = b.child("myAttributes")
                if not attrs:
                    continue
                vals = {c.name: (num(c.get("myBaseValue")), None) for c in attrs.children}
                cat = enemy_category(b.name, vals)
                if cat == "skip" or "Health" not in vals:
                    skipped += 1
                    continue
                for c in attrs.children:
                    if c.type != "AttributeProgressionData":
                        continue
                    for k, val, ln in c.fields:
                        if c.name == "Health" and k == "myBaseValue":
                            self.set_line(n, ln, k, fmt_num(target[cat]), "7 enemy health (%s)" % cat)
                        if c.name == "Health" and k == "myGainPerLevel":
                            self.set_line(n, ln, k, "0.0", "7 no health gain per level")
                        if c.name in ("Armor", "Armor Special Role") and k == "myBaseValue":
                            self.set_line(n, ln, k, fmt_num(v["enemy_armor"]), "8 enemy armor")
        self.notes.append("7: left %d progressions unchanged: drones, turrets, vehicles, test dummies, civilians, "
                          "animals, allies, and anything not recognised as an enemy faction." % skipped)

    def p_weapons(self):
        v = self.v
        blocks, _ = self.g.weapon_blocks()
        for key, (b, fname) in blocks.items():
            npc = key.startswith("npc_")
            for k, val, ln in b.fields:
                if not npc and k == "myDamageMultiplierHead":
                    self.set_line(fname, ln, k, fmt_num(v["headshot_multiplier"]), "9 headshot multiplier")
                if npc and k in ("myDamageMin", "myDamageMax") and num(val) is not None:
                    self.set_line(fname, ln, k, fmt_num(round(num(val) * v["npc_damage_multiplier"], 2)), "10 NPC gun damage")

    def write(self, out):
        base = os.path.join(out, "realism_patch")
        files_dir = os.path.join(base, "files")
        changed = sorted({c[0] for c in self.changes})
        for name in changed:
            dest = os.path.join(files_dir, *name.split("/"))
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with open(dest, "w", encoding="utf-8", newline="") as f:
                f.write("".join(self.files[name]))
        with open(os.path.join(base, "changes.csv"), "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["file", "line", "before", "after", "change"])
            w.writerows(self.changes)
        by = collections.Counter(c[4].split(" (")[0] for c in self.changes)
        rep = ["# Realism patch report", "", "Generated %s by Division Toolkit %s." % (time.strftime("%Y-%m-%d %H:%M"), VERSION), "",
               "These are edited COPIES of the game's files. Nothing in the game folder was changed.",
               "Do not load them into the game while it is connected to Ubisoft's servers.", "",
               "## Settings", ""] + ["- %s: %s" % (k, self.v[k]) for k in REALISM_DEFAULTS] + [
               "", "## Changes (%d lines in %d files)" % (len(self.changes), len(changed)), ""] + [
               "- %s: %d lines" % (k, n) for k, n in sorted(by.items())] + ["", "## Notes", ""] + [
               "- " + n for n in self.notes]
        with open(os.path.join(base, "REPORT.md"), "w", encoding="utf-8") as f:
            f.write("\n".join(rep) + "\n")
        return {"out": base, "files": len(changed), "lines": len(self.changes), "by_change": dict(by), "notes": self.notes}


# --------------------------------------------------------------------------------------
# Web app
# --------------------------------------------------------------------------------------
APP = App("toolkit", VERSION, "index.html")
APP.pages["/launcher"] = "launcher.html"


class State:
    def __init__(self):
        self.game = None
        self.archive = None
        self.gameplay = None
        self.lock = threading.Lock()

    def ensure(self):
        """(Re)load the archive when the shared game folder setting changes."""
        game = APP.refresh_settings().get("game")
        with self.lock:
            if game and game != self.game:
                a = Archive.shared(game)
                self.game, self.archive, self.gameplay = game, a, Gameplay(a)
            elif not game:
                self.game = self.archive = self.gameplay = None
        return self.archive

    @property
    def out(self):
        return APP.settings.get("out") or os.path.join(HERE, "output")


STATE = State()


def need_archive():
    a = STATE.ensure()
    if a is None:
        raise RuntimeError("Choose the game folder on the Setup tab first.")
    return a


def open_archive(label):
    """'main' or 'streaming:<world>/<tile>' (lists sent by the Map Reader)."""
    if not label or label == "main":
        return need_archive()
    if label.startswith("streaming:"):
        from dtcore import streaming
        world, tile = label[len("streaming:"):].split("/", 1)
        need_archive()
        return streaming.open_tile(STATE.game, world, tile)
    raise ValueError("unknown archive %r" % label)


@APP.get("/api/status")
def api_status(q):
    try:
        a = STATE.ensure()
        err = None
    except Exception as ex:
        a, err = None, str(ex)
    return {"version": VERSION, "game": STATE.game or APP.settings.get("game"), "out": STATE.out,
            "suggested": settings.find_game(), "loaded": a is not None, "error": err,
            "files": len(a.names) if a else 0, "packages": len(a.sizes) if a else 0,
            "toc_version": a.version if a else None}


@APP.get("/api/guide")
def api_guide(q):
    from dtcore.server import Response
    with open(GUIDE_FILE, encoding="utf-8") as f:
        return Response(f.read(), "text/markdown")


@APP.get("/api/tree")
def api_tree(q):
    dirs, files = need_archive().children(q.get("prefix", ""))
    return {"dirs": dirs, "files": files[:2000], "more_files": max(0, len(files) - 2000)}


@APP.get("/api/search")
def api_search(q):
    res, total = need_archive().search(q.get("q", "."), int(q.get("limit", 500)))
    return {"results": res, "total": total}


@APP.get("/api/file")
def api_file(q):
    a = need_archive()
    name = q["path"]
    e = a.entry(name)
    info = {"path": name, "size": e["size"], "compressed": e["csize"], "package": e["pkg"]}
    if e["tag"] == "C":
        info["note"] = "Texture - open it in the Texture Viewer to see it, or extract it as a .dds."
        info["texture"] = True
        return info
    try:
        data = a.read(name)
    except Skip as s:
        info["note"] = str(s)
        return info
    head = data[:200000]
    text = head.decode("utf-8", errors="replace")
    printable = sum(ch.isprintable() or ch in "\r\n\t" for ch in text[:4000]) / max(1, len(text[:4000]))
    if printable > 0.95:
        info["text"] = text
        info["truncated"] = len(data) > len(head)
    else:
        info["hex"] = " ".join("%02x" % b for b in data[:512])
    info["texture"] = name.endswith(".dds")
    return info


@APP.get("/api/gameplay")
def api_gameplay(q):
    need_archive()
    g = STATE.gameplay
    return {"brackets": g.brackets(), "level_balancing": g.level_balancing(), "survival": g.survival(),
            "formulas": g.formulas(), **g.weapons(), **g.enemies()}


@APP.get("/api/realism/defaults")
def api_defaults(q):
    return REALISM_DEFAULTS


@APP.post("/api/game")
def api_game(b):
    game = b.get("path", "").strip().strip('"')
    Archive.shared(game)  # raises a clear error if wrong
    APP.save_settings(game=game, out=(b.get("out") or "").strip() or None)
    a = STATE.ensure()
    return {"ok": True, "files": len(a.names)}


@APP.post("/api/out")
def api_out(b):
    APP.save_settings(out=b["path"].strip().strip('"'))
    return {"ok": True}


@APP.post("/api/verify")
def api_verify(b):
    a = need_archive()
    pat = b.get("decode") or None
    return APP.run_job(lambda p: a.verify(pat, p))


@APP.post("/api/extract")
def api_extract(b):
    a = open_archive(b.get("archive"))
    if b.get("paths") is not None:
        names = [n for n in b["paths"] if n in a.entries]
        for pre in [n for n in b["paths"] if n.endswith("/")]:
            names += a.under(pre)
    else:
        rx = re.compile(b.get("pattern", "game system data"), re.IGNORECASE)
        names = [n for n in a.names if rx.search(n)]
    if b.get("archive", "main") in ("main", None, ""):
        out = os.path.join(STATE.out, "extracted")
    else:
        out = os.path.join(STATE.out, "extracted_maps", *b["archive"][len("streaming:"):].split("/"))
    names = sorted(set(names))
    APP.run_job(lambda p: a.extract(names, out, p))
    return {"started": True, "files": len(names)}


@APP.post("/api/realism/generate")
def api_generate(b):
    g = Gameplay(need_archive())
    values = b.get("values", {})
    out = STATE.out
    return APP.run_job(lambda p: (p("building patch"), Patcher(g, values).run().write(out))[1])


def preload():
    try:
        if APP.settings.get("game"):
            print("Loading archive index ...")
            STATE.ensure()
            print("Loaded %d files." % len(STATE.archive.names))
    except Exception as ex:
        print("Could not load game folder: %s" % ex)


APP.on_ready = preload


def main():
    APP.serve()


if __name__ == "__main__":
    main()
