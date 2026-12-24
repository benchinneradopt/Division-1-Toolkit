"""
Edited emotes: an emote clip you changed in Blender (or any tool that saves glTF .glb), brought back into the game.

  Animation Viewer -> Export .glb  ->  edit the pose keys in Blender  ->  File > Export > glTF (.glb)
  -> Animation Viewer -> Import edited .glb on the emote it should replace

What is used: the rotation of each bone, frame by frame, mapped by bone name and resampled to the emote's own
frames. The rest of the clip is kept exactly: its length, frame count, bones, translations (root motion, body
height), events, and every bone you didn't change. Bones that don't move in the original emote, and camera, aim,
weapon, prop and IK bones, can't change (the file's layout and size stay the same, see anim.swap_motion).

Blender may give bones different axes when it imports a .glb. The rest pose in your file is compared with the
game skeleton's rest pose, and every rotation is turned back into the game's bone axes, so this doesn't matter.

Packs keep the edit as a motion recipe: only the bones you changed, as rotations per frame. The rest is rebuilt
from the player's own game files, the same way emote swaps are. Store (Premium Credits) emotes can't be edited,
and a motion that matches a store emote is refused.
"""
import json
import math
import re
import struct

from . import anim

FORMAT = "dt-motion"
CHANGED_DEG = 0.75           # a bone counts as changed when it turns more than this on some frame
STORE_MATCH_DEG = 7.0        # mean difference below which a motion is the same as a store emote's


class EditError(ValueError):
    pass


PENDING = {}                 # token -> motion recipe of an imported .glb, until it is added to a pack (newest few)


def remember(motion):
    import hashlib
    tok = hashlib.sha1(json.dumps(motion, sort_keys=True).encode()).hexdigest()[:16]
    PENDING[tok] = motion
    while len(PENDING) > 6:
        PENDING.pop(next(iter(PENDING)))
    return tok


# ---------------------------------------------------------------- quaternions (x, y, z, w)
def qmul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw,
            aw * bw - ax * bx - ay * by - az * bz)


def qinv(q):
    return (-q[0], -q[1], -q[2], q[3])


def qnorm(q):
    n = math.sqrt(sum(v * v for v in q)) or 1.0
    return tuple(v / n for v in q)


def qangle(a, b):
    """Angle in degrees between two rotations."""
    d = abs(sum(x * y for x, y in zip(a, b)))
    return math.degrees(2 * math.acos(min(1.0, d)))


def nlerp(a, b, t):
    if sum(x * y for x, y in zip(a, b)) < 0:
        b = tuple(-v for v in b)
    return qnorm(tuple(x * (1 - t) + y * t for x, y in zip(a, b)))


def mat_quat(m):
    """A bone's rest matrix (row form, as model files store it) -> rotation, like the viewer's export (trs)."""
    c = lambda r, k: m[k * 4 + r]
    sc = [math.sqrt(c(0, k) ** 2 + c(1, k) ** 2 + c(2, k) ** 2) or 1.0 for k in range(3)]
    R = [[c(r, k) / sc[k] for k in range(3)] for r in range(3)]
    t = R[0][0] + R[1][1] + R[2][2]
    if t > 0:
        s = math.sqrt(t + 1) * 2
        q = ((R[2][1] - R[1][2]) / s, (R[0][2] - R[2][0]) / s, (R[1][0] - R[0][1]) / s, s / 4)
    elif R[0][0] > R[1][1] and R[0][0] > R[2][2]:
        s = math.sqrt(1 + R[0][0] - R[1][1] - R[2][2]) * 2
        q = (s / 4, (R[0][1] + R[1][0]) / s, (R[0][2] + R[2][0]) / s, (R[2][1] - R[1][2]) / s)
    elif R[1][1] > R[2][2]:
        s = math.sqrt(1 + R[1][1] - R[0][0] - R[2][2]) * 2
        q = ((R[0][1] + R[1][0]) / s, s / 4, (R[1][2] + R[2][1]) / s, (R[0][2] - R[2][0]) / s)
    else:
        s = math.sqrt(1 + R[2][2] - R[0][0] - R[1][1]) * 2
        q = ((R[0][2] + R[2][0]) / s, (R[1][2] + R[2][1]) / s, s / 4, (R[1][0] - R[0][1]) / s)
    return qnorm(q)


# ---------------------------------------------------------------- glTF binary
COMP = {5126: ("f", 4, None), 5122: ("h", 2, 32767.0), 5123: ("H", 2, 65535.0), 5120: ("b", 1, 127.0), 5121: ("B", 1, 255.0)}
NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def read_glb(blob):
    if len(blob) < 20 or blob[:4] != b"glTF":
        raise EditError("Not a .glb file. In Blender use File > Export > glTF 2.0 with Format: glTF Binary (.glb).")
    ver, total = struct.unpack_from("<II", blob, 4)
    if ver != 2:
        raise EditError("glTF version %d isn't supported (2 is)." % ver)
    p, js, bin_ = 12, None, b""
    while p + 8 <= min(total, len(blob)):
        n, kind = struct.unpack_from("<II", blob, p)
        chunk = blob[p + 8:p + 8 + n]
        if kind == 0x4E4F534A:
            js = json.loads(chunk.decode("utf-8"))
        elif kind == 0x004E4942:
            bin_ = chunk
        p += 8 + n
    if js is None:
        raise EditError("The .glb has no glTF data.")
    return js, bin_


def accessor(js, bin_, i):
    a = js["accessors"][i]
    if "bufferView" not in a:
        return [[0.0] * NCOMP[a["type"]]] * a["count"]
    v = js["bufferViews"][a["bufferView"]]
    if v.get("buffer", 0) != 0:
        raise EditError("The .glb points to an outside buffer. Export as glTF Binary (.glb).")
    fmt, size, norm = COMP[a["componentType"]]
    nc = NCOMP[a["type"]]
    stride = v.get("byteStride") or size * nc
    base = v.get("byteOffset", 0) + a.get("byteOffset", 0)
    out = []
    for k in range(a["count"]):
        vals = struct.unpack_from("<%d%s" % (nc, fmt), bin_, base + k * stride)
        if norm and a.get("normalized", fmt != "f"):
            vals = tuple(max(-1.0, x / norm) for x in vals)
        out.append(list(vals))
    return out


def _clean(name):
    """Names as Blender may write them back: 'Spine.001' and 'Armature|Spine' style suffixes and prefixes."""
    name = re.sub(r"\.\d{3}$", "", name)
    return name.split("|")[-1].split(":")[-1] if name not in ("Base:Root",) else name


# ---------------------------------------------------------------- skeleton rest pose
def skeleton_rest(arch, target):
    """Game rest rotations {bone: (parent bone or None, local rotation)} of the agent skeleton the clip is for."""
    from . import gearvis
    female = "_f_" in target.rsplit("/", 1)[-1]
    want = "skeleton_female_player.mmb" if female else "skeleton_male_player.mmb"
    path = next((n for n in arch.names if n.endswith("/" + want)), None)
    if not path:
        raise EditError("The game's agent skeleton (%s) wasn't found." % want)
    bones = gearvis.parse(arch.read(path))
    return {b["name"]: (bones[b["parent"]]["name"] if b["parent"] >= 0 else None, mat_quat(b["matrix"])) for b in bones}


def _world(name, parent_of, local, cache):
    """World rotation of a bone from local rotations and parents (both dicts by name)."""
    if name in cache:
        return cache[name]
    p = parent_of.get(name)
    q = local[name] if p is None else qmul(_world(p, parent_of, local, cache), local[name])
    cache[name] = q
    return q


# ---------------------------------------------------------------- import
def motion_from_glb(blob, T, rest):
    """Your .glb -> rotations per bone on the clip's own frames, in the game's bone axes.
    T: the parsed target clip; rest: skeleton_rest(). Returns (bones {name: [q per frame]}, info)."""
    js, bin_ = read_glb(blob)
    anims = js.get("animations") or []
    if not anims:
        raise EditError("The .glb has no animation. In Blender, export with Animation turned on (and the armature "
                        "selected).")
    nodes = js.get("nodes") or []
    names = [_clean(n.get("name", "")) for n in nodes]
    clip_bones = set(T["names"])

    # pick the animation that moves the most of the clip's bones
    def score(a):
        return len({names[c["target"]["node"]] for c in a.get("channels", []) if c["target"].get("path") == "rotation"
                    and "node" in c["target"]} & clip_bones)
    A = max(anims, key=score)
    if score(A) == 0:
        raise EditError("None of the animated bones in the .glb have the emote's bone names. Keep the bone names "
                        "from the exported file (Spine, LeftArm and so on).")

    parent = {}
    for i, n in enumerate(nodes):
        for c in n.get("children", []):
            parent[c] = i

    def rest_rot(i):
        n = nodes[i]
        if "matrix" in n:
            m = n["matrix"]
            return mat_quat(m)
        return qnorm(tuple(n.get("rotation", (0, 0, 0, 1))))

    # glb rest world rotation of every node (non-bone parents such as the armature included)
    rw = {}

    def rest_world(i):
        if i not in rw:
            rw[i] = rest_rot(i) if i not in parent else qmul(rest_world(parent[i]), rest_rot(i))
        return rw[i]

    # channels: node -> (times, rotations, interpolation)
    ch = {}
    tmax = 0.0
    for c in A.get("channels", []):
        tg = c.get("target", {})
        if tg.get("path") != "rotation" or "node" not in tg:
            continue
        smp = A["samplers"][c["sampler"]]
        times = [x[0] for x in accessor(js, bin_, smp["input"])]
        vals = accessor(js, bin_, smp["output"])
        mode = smp.get("interpolation", "LINEAR")
        if mode == "CUBICSPLINE":
            vals = vals[1::3]
        if not times or len(vals) < len(times):
            continue
        ch[tg["node"]] = (times, [qnorm(v) for v in vals[:len(times)]], mode)
        tmax = max(tmax, times[-1])
    nf, fps = T["frames"], T["fps"] or 30.0
    clip_len = (nf - 1) / fps if nf > 1 else 0.0
    stretch = (clip_len / tmax) if tmax > 0 and clip_len > 0 and abs(tmax - clip_len) > max(0.02 * clip_len, 1.5 / fps) else 1.0

    def sample(i, t):
        if i not in ch:
            return rest_rot(i)
        times, vals, mode = ch[i]
        if t <= times[0]:
            return vals[0]
        if t >= times[-1]:
            return vals[-1]
        lo, hi = 0, len(times) - 1
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if times[mid] <= t:
                lo = mid
            else:
                hi = mid
        if mode == "STEP":
            return vals[lo]
        span = times[hi] - times[lo]
        return nlerp(vals[lo], vals[hi], (t - times[lo]) / span if span > 0 else 0.0)

    # game side: rest world rotations, and the bone frame change C = Wr_game^-1 * Wr_glb for each bone in both
    gparent = {k: v[0] for k, v in rest.items()}
    glocal = {k: v[1] for k, v in rest.items()}
    gw = {}
    node_of = {}
    for i, n in enumerate(names):
        if n in clip_bones and n not in node_of:
            node_of[n] = i
    C = {}
    for name, i in node_of.items():
        if name in glocal:
            C[name] = qmul(qinv(_world(name, gparent, glocal, gw)), rest_world(i))
    axis_fix = sum(1 for q in C.values() if qangle(q, (0, 0, 0, 1)) > 1.0)

    cnames = T["names"]
    cparent = {n: (cnames[p] if p >= 0 else None) for n, p in zip(cnames, T["parents"])}
    cidx = {n: i for i, n in enumerate(cnames)}
    nb = len(cnames)
    used = [n for n in node_of if n in C]

    def clip_q(n, x):
        """The clip's own local rotation at (fractional) frame x."""
        j = cidx[n]
        f0 = max(0, min(int(x), nf - 1)); f1 = min(f0 + 1, nf - 1)
        qa = tuple(T["rot"][(f0 * nb + j) * 4:(f0 * nb + j) * 4 + 4])
        qb = tuple(T["rot"][(f1 * nb + j) * 4:(f1 * nb + j) * 4 + 4])
        return nlerp(qa, qb, x - f0) if f1 != f0 else qa

    def locals_at(t):
        """Game-axis local rotations of the .glb's bones at .glb time t."""
        x = t * stretch * fps
        ww, gwf = {}, {}

        def node_world(i):
            if i not in ww:
                lq = sample(i, t)
                ww[i] = lq if i not in parent else qmul(node_world(parent[i]), lq)
            return ww[i]

        def game_world(n):
            # from the .glb where the bone is there (undoing the axis change), else the clip's own pose
            if n not in gwf:
                if n in C:
                    gwf[n] = qmul(node_world(node_of[n]), qinv(C[n]))
                else:
                    p = cparent.get(n)
                    lq = clip_q(n, x)
                    gwf[n] = lq if p is None else qmul(game_world(p), lq)
            return gwf[n]
        res = {}
        for n in used:
            p = cparent.get(n)
            w = game_world(n)
            res[n] = qnorm(w if p is None else qmul(qinv(game_world(p)), w))
        return res

    out = {n: [] for n in used}
    for f in range(nf):
        L = locals_at((f / fps) / stretch)
        for n in used:
            out[n].append(L[n])
    # how far each bone is from the clip at the .glb's own keys: between keys a different frame rate blurs the
    # motion a little, so a bone counts as edited only where its keys differ
    keys = sorted({t for c in ch.values() for t in c[0]})
    if len(keys) > 2400:
        keys = keys[::len(keys) // 2400 + 1]
    dev = {n: 0.0 for n in used}
    for t in keys or [0.0]:
        L = locals_at(t)
        x = min(t * stretch * fps, nf - 1)
        for n in used:
            dev[n] = max(dev[n], qangle(L[n], clip_q(n, x)))
    info = {"animation": A.get("name", ""), "glb_seconds": round(tmax, 3), "clip_seconds": round(clip_len, 3),
            "stretch": round(stretch, 4), "bones_in_file": len(out), "axis_fixed": axis_fix,
            "missing": sorted(n for n in node_of if n not in C), "keys": len(keys)}
    info["dev"] = {n: round(v, 2) for n, v in dev.items()}
    return out, info


def changed_bones(T, bones, eps=CHANGED_DEG, dev=None):
    """The bones whose rotation differs from the clip's own by more than eps degrees on some frame (with dev from
    motion_from_glb: at some key of the .glb)."""
    if dev is not None:
        return {n: round(v, 1) for n, v in dev.items() if v > eps and n in bones}
    nb, nf = len(T["names"]), T["frames"]
    idx = {n: i for i, n in enumerate(T["names"])}
    out = {}
    for n, qs in bones.items():
        i = idx[n]
        worst = max(qangle(qs[f], T["rot"][(f * nb + i) * 4:(f * nb + i) * 4 + 4]) for f in range(nf))
        if worst > eps:
            out[n] = round(worst, 1)
    return out


def recipe(T, bones, changed):
    """The motion recipe kept in packs: only the changed bones, rounded (the build always uses the rounded values)."""
    return {"format": FORMAT, "frames": T["frames"],
            "bones": {n: [round(v, 6) for q in bones[n] for v in q] for n in sorted(changed)}}


def build(target_bytes, motion):
    """Target clip + motion recipe -> new clip bytes and report (anim.swap_motion does the writing and checks)."""
    T = anim.parse(target_bytes)
    if not isinstance(motion, dict) or motion.get("format") != FORMAT:
        raise EditError("not a motion recipe")
    if motion.get("frames") != T["frames"]:
        raise EditError("The motion has %s frames; this emote has %d." % (motion.get("frames"), T["frames"]))
    nb, nf = len(T["names"]), T["frames"]
    idx = {n: i for i, n in enumerate(T["names"])}
    rot = list(T["rot"])
    for n, flat in (motion.get("bones") or {}).items():
        if n not in idx or len(flat) != nf * 4:
            raise EditError("The motion doesn't fit this emote (bone %s)." % n)
        i = idx[n]
        for f in range(nf):
            rot[(f * nb + i) * 4:(f * nb + i) * 4 + 4] = flat[f * 4:f * 4 + 4]
    S = {"names": T["names"], "frames": nf, "duration": T["duration"], "rot": rot}
    new, rep = anim.swap_motion(target_bytes, S, only=set(motion.get("bones") or {}))
    rep["bones_edited"] = sorted(set(motion.get("bones") or {}) - set(rep.get("bones_kept", [])) - set(rep.get("bones_still", [])))
    return new, rep


def store_match(arch, new_bytes, rules, skip=()):
    """The store emote a motion is (almost) the same as, or None. Compares every animated rotation over time."""
    N = anim.parse(new_bytes)
    nn, nfn = len(N["names"]), N["frames"]
    nidx = {n: i for i, n in enumerate(N["names"])}
    best = None
    for clip, r in rules.items():
        if not r.get("premium") or clip in skip or clip not in arch.entries:
            continue
        try:
            P = anim.parse(arch.read(clip))
        except (anim.AnimError, struct.error, ValueError, OSError):
            continue
        pn, pf = len(P["names"]), P["frames"]
        common = [(nidx[n], j) for j, n in enumerate(P["names"]) if n in nidx and not anim.PROTECT.search(n)]
        if not common or pf < 2:
            continue
        tot, cnt = 0.0, 0
        for k in range(12):
            fa = round(k * (nfn - 1) / 11)
            fb = round(k * (pf - 1) / 11)
            for i, j in common:
                tot += qangle(N["rot"][(fa * nn + i) * 4:(fa * nn + i) * 4 + 4], P["rot"][(fb * pn + j) * 4:(fb * pn + j) * 4 + 4])
                cnt += 1
        mean = tot / cnt
        if mean < STORE_MATCH_DEG and (best is None or mean < best[1]):
            best = (clip, mean, r.get("item_name") or r.get("item"))
    return best
