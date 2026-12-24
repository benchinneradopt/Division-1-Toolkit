"""
Snowdrop animations (.anim, version 13) for the Model Viewer. Read-only.

Layout (little-endian), found for 1.5.0:
  "ANIM", u32 version (5 to 13 share this layout), f32 frames per second, f32 length in seconds, u32 frame count,
  u32 size, then 11 u32: (1, 2, 1, bone count, root count, animated rotations, ?,
  constant translations, constant rotations, ?, name bytes)
  TYPE  u8 per bone
  PRNT  i16 parent per bone (-1 for roots; the first is "Marker", the root-motion bone)
  DTRA  constant translations: 8 bytes each, 3 x i16 / 32768 metres + 2 bytes
  DROT  constant rotations: 6 bytes each (packed quaternion, below); before version 13, 8 bytes:
        x, y, z, w as i16 / 16384
  DSCA  (empty so far)
  TRAI  u16 per bone: 0x8000 + index into DTRA, or index of an animated translation track
  TRAD  animated translations, frame after frame, 8 bytes per track
  ROTI  u16 per bone: 0x8000 + index into DROT, or index of an animated rotation track
  ROTD  animated rotations, frame after frame, 6 (or 8) bytes per track
  BSCA / SCAI, SCAD  scale (not used here)
  NAME  bone names, zero-terminated; then PART, IKEF, IKEA (IK data, not used here)

Packed quaternion ("smallest three"): three u16 a, b, c. The largest component's index is
(b >> 15) * 2 + (a >> 15); the other three are ((v & 0x7fff) / 32767 * 2 - 1) / sqrt(2) in x, y, z, w
order with the largest left out; the largest is sqrt(1 - the others squared). Rotations are
parent-relative, as in the model files, and bones are matched to a model's skeleton by name.

/api/anim/list           every animation with a group, a label and its rig (player male/female, NPC)
/api/anim/get?name=      one animation: fps, frames, bone names and parents, rotations and translations
"""
import base64
import collections
import math
import re
import struct
import threading

ROOT = "rogue/baked/snowdrop/animation/"
S2 = 1 / math.sqrt(2)


class AnimError(ValueError):
    pass


def parse(d):
    if d[:4] != b"ANIM":
        raise AnimError("not an animation file")
    ver, fps, dur, nf = struct.unpack_from("<IffI", d, 4)
    if not 5 <= ver <= 13:
        raise AnimError("animation version %d is not supported yet" % ver)
    tp = d.find(b"TYPE", 0x20, 0x60)
    if tp > 0 and d.find(b"TRFO", tp, tp + 4096) > 0:
        return _parse_old(d, ver, fps, dur, nf, tp)
    h = struct.unpack_from("<11I", d, 0x18)
    nb, nrot, nctra, ncrot = h[3], h[5], h[7], h[8]
    if not 0 < nb < 1024 or not 0 < nf < 100000:
        raise AnimError("unexpected header")
    p = 0x44

    def tag(t):
        nonlocal p
        if d[p:p + 4] != t:
            raise AnimError("expected %s at %d" % (t.decode(), p))
        p += 4

    tag(b"TYPE"); types = d[p:p + nb]; p += nb
    tag(b"PRNT"); parents = list(struct.unpack_from("<%dh" % nb, d, p)); p += 2 * nb

    def at(c, n, tags):
        return d[p + c * n:p + c * n + 4] in tags

    def width(n, choices, tags, what):
        """Entry size (bytes) of a section with n entries: the one after which the next tag starts."""
        if n == 0:
            return choices[0]
        for c in choices:
            if at(c, n, tags):
                return c
        raise AnimError("%s: no %s after %d entries" % (what, tags[0].decode(), n))

    def upto(*tags):
        found = [x for x in (d.find(t, p) for t in tags) if x >= 0]
        if not found:
            raise AnimError("expected %s after %d" % (tags[0].decode(), p))
        return min(found)
    # constant lists: the header's counts usually fit; some prop and story clips count differently
    tag(b"DTRA"); dtra = p
    cts = 8 if at(8, nctra, (b"DROT",)) else 12 if at(12, nctra, (b"DROT",)) else 0
    if cts:
        p += cts * nctra
    else:
        e = upto(b"DROT"); cts = 12 if (e - p) % 8 else 8; p = e
    tag(b"DROT"); drot = p
    cqs = 6 if at(6, ncrot, (b"DSCA",)) else 8 if at(8, ncrot, (b"DSCA",)) else 0
    if cqs:
        p += cqs * ncrot
    else:
        e = upto(b"DSCA"); cqs = 8 if (e - p) % 6 else 6; p = e
    tag(b"DSCA")
    if d[p:p + 4] != b"TRAI":
        p = upto(b"TRAI")
    tag(b"TRAI"); trai = struct.unpack_from("<%dH" % nb, d, p); p += 2 * nb
    ntra = sum(1 for t in trai if not t & 0x8000)
    tag(b"TRAD"); trad = p
    ts = width(nf * ntra, (8, 12), (b"ROTI",), "translations"); p += ts * nf * ntra
    tag(b"ROTI"); roti = struct.unpack_from("<%dH" % nb, d, p); p += 2 * nb
    nrot = sum(1 for r in roti if not r & 0x8000)
    tag(b"ROTD"); rotd = p
    qs = width(nf * nrot, (6, 8) if ver >= 13 else (8, 6), (b"BSCA", b"SCAI", b"NAME"), "rotations")
    p += qs * nf * nrot
    ni = d.find(b"NAME", p)
    pe = d.find(b"PART", ni) if ni >= 0 else -1
    if ni < 0:
        raise AnimError("no bone names")
    names = [x.decode("latin-1") for x in d[ni + 4:pe if pe > 0 else len(d)].split(b"\0")[:nb]]
    if len(names) != nb:
        raise AnimError("bone names missing")

    def q48(o, qs):
        if qs == 8:
            x, y, z, w = struct.unpack_from("<4h", d, o)
            n = math.sqrt(x * x + y * y + z * z + w * w) or 1.0
            return [x / n, y / n, z / n, w / n]
        a, b, c = struct.unpack_from("<3H", d, o)
        k = ((b >> 15) << 1) | (a >> 15)
        v = [((x & 0x7fff) / 32767.0 * 2 - 1) * S2 for x in (a, b, c)]
        v.insert(k, math.sqrt(max(0.0, 1 - v[0] * v[0] - v[1] * v[1] - v[2] * v[2])))
        return v

    def t3(o, ts):
        # 3 x i16 and a u16 whose low 4 bits are a power-of-two scale: values past 1 m are stored halved
        # (scale 1), past 2 m quartered (2) and so on. Root motion and the hips of long moves need it.
        # A few clips (props, vehicles) store 3 floats instead.
        if ts == 12:
            return list(struct.unpack_from("<3f", d, o))
        x, y, z, e = struct.unpack_from("<3hH", d, o)
        k = (1 << (e & 15)) / 32768.0
        return [x * k, y * k, z * k]

    rot = [0.0] * (nf * nb * 4)
    tra = [0.0] * (nf * nb * 3)
    for i in range(nb):
        r = roti[i]
        const = q48(drot + cqs * (r & 0x7fff), cqs) if r & 0x8000 else None
        t = trai[i]
        tconst = t3(dtra + cts * (t & 0x7fff), cts) if t & 0x8000 else None
        for f in range(nf):
            q = const or q48(rotd + qs * (f * nrot + r), qs)
            k = (f * nb + i) * 4
            rot[k:k + 4] = q
            v = tconst or t3(trad + ts * (f * ntra + t), ts)
            k = (f * nb + i) * 3
            tra[k:k + 3] = v
    return {"version": ver, "fps": fps, "duration": dur, "frames": nf, "names": names, "parents": parents,
            "types": list(types), "rot": rot, "tra": tra, "animated_rotations": nrot, "animated_translations": ntra}


def _parse_old(d, ver, fps, dur, nf, p):
    """Versions 5-8: each bone's rest transform in TRFO (translation, rotation, scale as 4 floats each, stored w z y x),
    animated translations as 3 floats, animated rotations as 4 x i16 / 16384. 0xffff in TRAI/ROTI: the bone keeps TRFO."""
    pr = d.find(b"PRNT", p)
    nb = pr - p - 4
    if not 0 < nb < 1024 or not 0 < nf < 100000:
        raise AnimError("unexpected header")
    types = d[p + 4:pr]
    parents = list(struct.unpack_from("<%dh" % nb, d, pr + 4))
    p = pr + 4 + 2 * nb

    def tag(t):
        nonlocal p
        if d[p:p + 4] != t:
            raise AnimError("expected %s at %d" % (t.decode(), p))
        p += 4
    tag(b"TRFO"); trfo = p; p += 48 * nb
    tag(b"TRAI"); trai = struct.unpack_from("<%dH" % nb, d, p); p += 2 * nb
    ntra = sum(1 for t in trai if t != 0xffff)
    tag(b"TRAD"); trad = p; p += 12 * nf * ntra
    tag(b"ROTI"); roti = struct.unpack_from("<%dH" % nb, d, p); p += 2 * nb
    nrot = sum(1 for r in roti if r != 0xffff)
    tag(b"ROTD"); rotd = p; p += 8 * nf * nrot
    if p > len(d):
        raise AnimError("file is shorter than its tracks")
    ni = d.find(b"NAME", p)
    if ni < 0:
        raise AnimError("no bone names")
    end = min([x for x in (d.find(b"PART", ni), d.find(b"IKEF", ni)) if x > 0] or [len(d)])
    names = [x.decode("latin-1") for x in d[ni + 4:end].split(b"\0")[:nb]]
    if len(names) != nb:
        raise AnimError("bone names missing")

    def unit(v):
        n = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / n for x in v]
    rot = [0.0] * (nf * nb * 4)
    tra = [0.0] * (nf * nb * 3)
    for i in range(nb):
        f12 = struct.unpack_from("<12f", d, trfo + 48 * i)
        rest_t = [f12[3], f12[2], f12[1]]
        rest_q = unit([f12[7], f12[6], f12[5], f12[4]])
        r, t = roti[i], trai[i]
        for f in range(nf):
            k = (f * nb + i) * 4
            rot[k:k + 4] = rest_q if r == 0xffff else unit([x / 16384.0 for x in struct.unpack_from("<4h", d, rotd + 8 * (f * nrot + r))])
            k = (f * nb + i) * 3
            tra[k:k + 3] = rest_t if t == 0xffff else list(struct.unpack_from("<3f", d, trad + 12 * (f * ntra + t)))
    return {"version": ver, "fps": fps, "duration": dur, "frames": nf, "names": names, "parents": parents,
            "types": list(types), "rot": rot, "tra": tra, "animated_rotations": nrot, "animated_translations": ntra}


GROUPS = [  # (group, test on the file name); the first match wins, so "reload in cover" is a reload
    ("Emotes", r"emote"),
    ("Menus, gear checks and survival", r"menu|inspect|eat_|drink|heatsource|survival|extraction"),
    ("Reloads", r"reload|_rld"),
    ("Aim and shoot", r"aim|fire|shoot|singleshot|burst|kickback|recoil|blindfire|_bf_|_ads_|scope"),
    ("Draw, holster and switch weapons", r"equip|holster|stowaway|stow_|_draw|weaponswap|swap_|handpose|grip|unholster|weapon|_wpn"),
    ("Grenades and skills", r"skill|grenade|_grn|throw|medkit|heal|deploy|turret|pulse|seeker|shield|flare|armadillo|mine|sticky|support"),
    ("Pick up, loot and interact", r"interact|loot|pickup|pick_up|opendoor|door|lockpick|generator|hatch|button|terminal|carry|_use|use_|collect|search|rope"),
    ("Melee and takedowns", r"melee|bash|takedown|execution|punch|kick_|_bat_|_axe"),
    ("Hits, downed and deaths", r"hit|death|_die|dying|downed|revive|stagger|knock|reaction|_reac|burning|blastwave|disorient|cough|flinch|stun|fatality|_sfx_|shock|bleed|blind"),
    ("Cover", r"cover|_(hcr|hcl|lcr|lcl|hccr|hccl|lccr|lccl)_|switch_(high|low)"),
    ("Rolls and dodges", r"roll|dodge|evade"),
    ("Vault, climb and ladders", r"vault|_vlt|climb|_ldr_|ladder|jump|mantle|rappel|_rpl|zipline|_zip_|leapover|ascend|descend|decent|fall"),
    ("Walk, run and turn", r"walk|run|sprint|jog|strafe|trot|locomotion|_start|_stop|turn|step|crouch|move"),
    ("Idles and poses", r"idle|fidget|relax|stand|sit|lie_|_lie|sweep|pose|lean|look"),
    ("Story scenes and NPC life", r"cutscene|_cs_|cine|vhq|intro|outro|^boo_|mission|beat\d|talk|hostage|refugee|recruit|vendor|panic|scared|cower"),
    ("Faces", r"blink|face|lip|_eye"),
    ("Animals, drones and vehicles", r"dog|bird|pigeon|raven|seagull|drone|vehicle|^ann_|rat_|car_"),
]
RIG = [("Agent (female)", r"^p_[a-z]+_f_"), ("Agent (male)", r"^p_[a-z]+_m_"), ("Agent", r"^p_"),
       ("NPC", r"^(n|npc|ai|cn|ene|en)_"), ("Civilian", r"^(c|civ)_")]


WEAPON = {"pi": "pistol", "ar": "rifle", "u": "unarmed", "sg": "shotgun", "stg": "shotgun", "smg": "SMG", "lmg": "LMG",
          "mr": "marksman rifle", "grn": "grenade"}
POSE = {"st": "", "hcr": "high cover, right", "hcl": "high cover, left", "lcr": "low cover, right", "lcl": "low cover, left",
        "hccr": "high cover corner, right", "hccl": "high cover corner, left", "lccr": "low cover corner, right",
        "lccl": "low cover corner, left", "ldr": "ladder", "vlt": "vault", "zip": "zipline", "rpl": "rappel"}


def describe(name):
    base = name.rsplit("/", 1)[-1][:-5].lower()
    g = next((g for g, rx in GROUPS if re.search(rx, base)), "Other")
    rig = next((r for r, rx in RIG if re.search(rx, base)), "Other rigs")
    label = re.sub(r"^(p|n|npc|c|civ)_(dflt_|dlft_)?([mf]_)?", "", base)
    words, weapon, pose, mood, var = [], "", "", "", ""
    for w in label.split("_"):
        if w in ("emote", ""):
            continue
        if w in ("o", "ooc", "i", "ic"):           # out of combat / in combat
            mood = mood or ("relaxed" if w.startswith("o") else "combat")
            continue
        if re.match(r"^v\d+$", w):
            var = var or ("#%d" % int(w[1:]) if int(w[1:]) > 1 else "")
            continue
        if w in POSE:
            pose = pose or POSE[w]
        elif w in WEAPON:
            weapon = weapon or WEAPON[w]
        else:
            words.append(w)
    label = (" ".join(words).strip().capitalize() or base) + (" " + var if var else "")
    extra = [x for x in (weapon, pose, mood) if x]
    if extra:
        label += " · " + ", ".join(extra)
    return {"name": name, "group": g, "rig": rig, "label": label, "weapon": weapon, "pose": pose}


_RULES = {}


def emote_rules(arch):
    """Emote clip -> the emote item it belongs to and whether that item is a Premium Credits store item.
    Clips no item points to are marked as cut."""
    key = id(arch)
    if key in _RULES:
        return _RULES[key]
    GSD = "rogue/game system data/juice/item/"
    raw = {}
    for n in arch.names:
        if n.startswith(GSD) and n.endswith(".mitem") and ("emote" in n or "template" in n):
            s = arch.read(n).decode("utf-8", "replace")
            m = re.search(r"^(?!include\b)\w+ ([\w.+-]+) < uid=\w+ >(?: : ([\w.+-]+))?", s, re.M)
            if not m:
                continue
            nm = re.search(r'myUIName "[^\n]*?text = \\"(.*?)\\"', s)
            raw[m.group(1).lower()] = {"parent": (m.group(2) or "").lower(), "premium": "Vanity_Premium" in s,
                                       "name": nm.group(1) if nm else ""}

    def prem(k, seen=()):
        it = raw.get(k)
        return bool(it) and k not in seen and (it["premium"] or prem(it["parent"], seen + (k,)))
    items = {k[len("player_emote_"):]: k for k in raw if k.startswith("player_emote_") and "template" not in k}
    out = {}
    for n in arch.names:
        if not n.endswith(".anim") or "_emote_" not in n.lower():
            continue
        key = n.lower().rsplit("_emote_", 1)[1][:-5].replace("_", "")
        word = max((w for w in items if w.replace("_", "") in key), key=len, default=None)
        if word:
            k = items[word]
            out[n] = {"item": k, "item_name": raw[k]["name"] or _nice_word(word), "premium": prem(k), "cut": False}
        else:       # no item names this clip: it may be a store emote under another name, so it is never a source
            out[n] = {"item": "", "item_name": "", "premium": None, "cut": True}
    _RULES[key] = out
    return out


def _nice_word(w):
    return w.replace("_", " ").capitalize()


class Handler:
    def __init__(self, get_archive):
        self.get_archive = get_archive
        self.lock = threading.Lock()
        self.cache = collections.OrderedDict()
        self.listing = None
        self.arch = None

    def handle(self, method, path, arg):
        if not path.startswith("/api/anim/"):
            return None
        if method == "POST" and path == "/api/anim/swap":
            return self.preview_swap(arg)
        if method != "GET":
            return None
        from .server import Response
        a = self.get_archive()
        if self.arch is not a:
            self.arch, self.listing = a, None
            self.cache.clear()
        op = path[len("/api/anim/"):]
        if op == "rules":
            return {"rules": emote_rules(a)}
        if op == "list":
            if self.listing is None:
                self.listing = [describe(n) for n in a.names if n.endswith(".anim")]
                self.listing.sort(key=lambda x: (x["group"] == "Other", x["group"], x["label"]))
            return {"anims": self.listing}
        if op == "get":
            name = arg.get("name", "")
            if not name.endswith(".anim") or name not in a.entries:
                return Response({"error": "no such animation"}, code=404)
            with self.lock:
                if name in self.cache:
                    self.cache.move_to_end(name)
                    return self.cache[name]
            try:
                an = parse(a.read(name))
            except (AnimError, struct.error) as e:
                return Response({"error": "can't read this animation: %s" % e}, code=422)
            out = self.to_json(an, name)
            with self.lock:
                self.cache[name] = out
                while len(self.cache) > 12:
                    self.cache.popitem(last=False)
            return out
        return None

    @staticmethod
    def to_json(an, name):
        out = {k: v for k, v in an.items() if k not in ("rot", "tra")}
        out["rot"] = base64.b64encode(struct.pack("<%df" % len(an["rot"]), *an["rot"])).decode("ascii")
        out["tra"] = base64.b64encode(struct.pack("<%df" % len(an["tra"]), *an["tra"])).decode("ascii")
        out.update(describe(name))
        return out

    def preview_swap(self, b):
        """Build the swap without saving it: the report and the new clip to play in the viewer."""
        from . import mods
        from .server import Response
        a = self.get_archive()
        new, rep = mods.build_anim(a, b.get("target", ""), b.get("source", ""))
        if new is None:
            return Response(dict(rep, error=" ".join(rep["problems"]) or "could not build the swap"), code=422)
        out = self.to_json(parse(new), b["target"])
        out["report"] = rep
        out["label"] = "%s, moving like %s" % (describe(b["target"])["label"], describe(b["source"])["label"])
        return out


# ---------------------------------------------------------------- writing (cosmetic swaps)
def q48_encode(q):
    """Quaternion -> the 6 packed bytes (inverse of the reader)."""
    k = max(range(4), key=lambda i: abs(q[i]))
    if q[k] < 0:
        q = [-v for v in q]
    rest = [q[i] for i in range(4) if i != k]
    a, b, c = [max(0, min(32767, int(round((v / S2 + 1) / 2 * 32767)))) for v in rest]
    a |= (k & 1) << 15
    b |= (k >> 1) << 15
    return struct.pack("<3H", a, b, c)


def roundtrip_ok(d):
    """Re-encode every stored rotation of a version 13 file and compare with the original bytes."""
    an = parse(d)
    if an["version"] != 13:
        return None
    p = d.index(b"DROT") + 4
    h = struct.unpack_from("<11I", d, 0x18)
    raw = d[p:p + 6 * h[8]]
    q = d.index(b"ROTD", p) + 4
    raw += d[q:q + 6 * an["frames"] * h[5]]
    for o in range(0, len(raw), 6):
        a, b, c = struct.unpack_from("<3H", raw, o)
        k = ((b >> 15) << 1) | (a >> 15)
        v = [((x & 0x7fff) / 32767.0 * 2 - 1) * S2 for x in (a, b, c)]
        v.insert(k, math.sqrt(max(0.0, 1 - sum(x * x for x in v))))
        if q48_encode(v) != raw[o:o + 6]:
            return False
    return True


PROTECT = re.compile(r"^marker$|camera|cam_|aim|weapon|prop|_ik|ik_|hik", re.I)


def _layout(d):
    """Offsets of the track sections of a version 13 file (the reader's walk, kept)."""
    h = list(struct.unpack_from("<11I", d, 0x18))
    nb, nf = h[3], struct.unpack_from("<I", d, 0x10)[0]
    p = 0x44 + 4 + nb + 4 + 2 * nb
    o = {"dtra": p}
    p += 4 + 8 * h[7]
    o["drot"] = p
    p += 4 + 6 * h[8]
    o["dsca"] = p
    p += 4
    o["trai"] = p
    trai = struct.unpack_from("<%dH" % nb, d, p + 4)
    ntra = sum(1 for t in trai if not t & 0x8000)
    p += 4 + 2 * nb
    o["trad"] = p
    p += 4 + 8 * nf * ntra
    o["roti"] = p
    roti = struct.unpack_from("<%dH" % nb, d, p + 4)
    p += 4 + 2 * nb
    o["rotd"] = p
    p += 4 + 6 * nf * h[5]
    o["tail"] = p
    return h, nb, nf, roti, o


def swap(target, source):
    """A new version of the target clip that moves like the source clip. Only the target's animated rotation
    data changes: its length, frame count, bones, translations (root motion, body position), constant
    bones and everything after the tracks (names, IK, events) are kept, and the file keeps its exact size.
    Rotations come from the source, stretched to the target's length. Camera, aim, weapon, prop and IK
    bones keep the target's tracks. Returns (bytes, report)."""
    return swap_motion(target, parse(source))


def swap_motion(target, S, only=None):
    """The writer behind swap(): S is a parsed clip, or any dict with names, frames, duration and rot (x y z w per
    frame and bone, like parse()). only: names of the bones to take from S (None: every bone S has)."""
    T = parse(target)
    if T["version"] != 13:
        raise AnimError("only version 13 clips can be rebuilt")
    h, nb, nf, roti, o = _layout(target)
    snb, snf = len(S["names"]), S["frames"]
    sidx = {n: i for i, n in enumerate(S["names"])}
    out = bytearray(target)
    base = o["rotd"] + 4
    used, kept, still = 0, [], []
    for i, name in enumerate(T["names"]):
        r = roti[i]
        if r & 0x8000:
            still.append(name)           # constant in this clip: stays as it is (the file's layout can't change)
            continue
        if PROTECT.search(name) or name not in sidx or (only is not None and name not in only):
            kept.append(name)
            continue
        used += 1
        j = sidx[name]
        for f in range(nf):
            x = f * (snf - 1) / max(1, nf - 1)
            a, t = int(x), x - int(x)
            b = min(a + 1, snf - 1)
            qa = S["rot"][(a * snb + j) * 4:(a * snb + j) * 4 + 4]
            qb = S["rot"][(b * snb + j) * 4:(b * snb + j) * 4 + 4]
            sg = -1 if sum(p * q for p, q in zip(qa, qb)) < 0 else 1
            q = [p * (1 - t) + sg * q * t for p, q in zip(qa, qb)]
            n = math.sqrt(sum(v * v for v in q)) or 1.0
            k = base + 6 * (f * h[5] + r)
            out[k:k + 6] = q48_encode([v / n for v in q])
    out = bytes(out)
    N = parse(out)
    problems = []
    if len(out) != len(target) or out[:base] != target[:base] or out[o["tail"]:] != target[o["tail"]:]:
        problems.append("something outside the rotation tracks changed")
    if N["frames"] != nf or N["names"] != T["names"] or N["parents"] != T["parents"] or N["tra"] != T["tra"]:
        problems.append("length, bones or translations changed")
    for i, name in enumerate(T["names"]):
        if name in kept or name in still:
            if N["rot"][i * 4::nb * 4][:nf] != T["rot"][i * 4::nb * 4][:nf]:
                problems.append("kept bone %s changed" % name)
                break
    rep = {"ok": not problems, "problems": problems, "frames": nf, "duration": T["duration"],
           "source_duration": S["duration"], "stretch": T["duration"] / S["duration"] if S.get("duration") else 1,
           "bones_from_source": used, "bones_kept": kept, "bones_still": still, "size": len(out)}
    return (out if not problems else None), rep


