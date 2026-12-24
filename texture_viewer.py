"""
Division Texture Viewer - browse, preview and export the game's textures (.dds).

Separate app from the main toolkit (own window, port 8788). Shares the game folder
setting with the other apps and can send lists to them.

Run:  python texture_viewer.py      (or "Start Texture Viewer.bat")
"""
import os
import re
import struct
import threading

from dtcore import settings
from dtcore.archive import Archive, Skip, bad_name
from dtcore.server import App, Response
from dtcore import textures
from dtcore.categories import category, subgroup, LABELS, CATEGORIES

VERSION = "1.5.0"
APP = App("textures", VERSION, "textures.html")
APP.pages["/studio"] = "studio.html"
APP.pages["/gear"] = "gear.html"
APP.pages["/models"] = "models.html"
APP.pages["/anims"] = "models.html"       # the Animation Viewer: the same 3D view in animation mode
APP.pages["/wardrobe"] = "wardrobe.html"
APP.pages["/packs"] = "packs.html"
APP.pages["/tracker"] = "tracker.html"
APP.pages["/outfits"] = "outfits.html"
APP.pages["/cut"] = "cut.html"
APP.pages["/loot"] = "loot.html"
APP.pages["/codex"] = "codex.html"
from dtcore import mods, modelview, tracker, cutcontent, loot, codex, anim  # noqa: E402
APP.extra.append(mods.Handler(APP).handle)
APP.extra.append(tracker.Handler().handle)
APP.extra.append(modelview.Handler(lambda: index().a).handle)
APP.extra.append(cutcontent.Handler(lambda: index().a).handle)
APP.extra.append(loot.Handler(lambda: index().a).handle)
APP.extra.append(codex.Handler(lambda: index().a).handle)
APP.extra.append(anim.Handler(lambda: index().a).handle)

KINDS = [  # (id, label, regex on file name)
    ("d", "Diffuse / colour", r"(_d|_diffuse|_col|_albedo)(\d*|_\w{1,3})?\.dds$"),
    ("n", "Normal", r"_n(\d*)?\.dds$|_normal"),
    ("m", "Mask / material", r"_(m|mask|spec|s|r|rough|metal)(\d*)?\.dds$"),
    ("e", "Emissive", r"_(e|emissive|glow)(\d*)?\.dds$"),
    ("ao", "AO / height", r"_(ao|h|height|disp)(\d*)?\.dds$"),
    ("ui", "UI images", r"\[images\]|/ui/|/ui_|/icons?/"),
]


class Index:
    def __init__(self, game):
        self.game = game
        self.a = Archive.shared(game)
        self.names = [n for n in self.a.names if n.endswith(".dds")]
        self.meta = {}
        self.cat_counts = {}
        for n in self.names:
            e = self.a.entry(n)
            c = category(n)
            m = {"tag": e["tag"], "c": c, "s": subgroup(n, c)}
            self.cat_counts[c] = self.cat_counts.get(c, 0) + 1
            if e["tag"] == "C" and e["header"] is not None and e["header"] < len(self.a.dds_headers):
                h = self.a.dds_headers[e["header"]]
                if h:
                    i = textures.describe(h)
                    m.update(w=i["width"], h=i["height"], f=i["format"])
                if self.a.package_name(e["chunks"][0]["pkg"]) not in self.a.sizes:
                    m["low"] = True
            else:
                m["bytes"] = e["size"]
            self.meta[n] = m
        self.folders = sorted({n.rsplit("/", 1)[0] for n in self.names})
        self.b_formats = {}   # filled lazily for loose .dds files

    def subgroups(self, cat):
        c = {}
        for m in self.meta.values():
            if m["c"] == cat and m["s"]:
                c[m["s"]] = c.get(m["s"], 0) + 1
        return sorted(c.items(), key=lambda kv: -kv[1])[:60]

    def list(self, q="", kind="", fmt="", folder="", offset=0, limit=200, names=None, cat="", sub=""):
        src = names if names is not None else self.names
        rx = None
        if q:
            try:
                rx = re.compile(q, re.I)
            except re.error:
                rx = re.compile(re.escape(q), re.I)
        krx = re.compile(dict((k, r) for k, _, r in KINDS)[kind], re.I) if kind else None
        out = []
        total = 0
        for n in src:
            if folder and not n.startswith(folder):
                continue
            if rx and not rx.search(n):
                continue
            if krx and not krx.search(n):
                continue
            m = self.meta.get(n, {})
            if cat and m.get("c") != cat:
                continue
            if sub and m.get("s") != sub:
                continue
            if fmt and not (m.get("f") or "").startswith(fmt):
                continue
            total += 1
            if offset <= total - 1 < offset + limit:
                out.append(dict(m, name=n))
        return {"total": total, "items": out}


STATE = {"index": None, "error": None, "loading": False}
LOCK = threading.Lock()


def index():
    game = APP.refresh_settings().get("game")
    if not game:
        raise RuntimeError("Choose the game folder first.")
    with LOCK:
        ix = STATE["index"]
        if ix is None or ix.game != game:
            STATE["loading"] = True
            try:
                STATE["index"] = ix = Index(game)
                STATE["error"] = None
            except Exception as ex:
                STATE["error"] = str(ex)
                raise
            finally:
                STATE["loading"] = False
        return ix


def out_dir():
    return APP.settings.get("out") or os.path.join(settings.app_dir(), "output")


@APP.get("/api/status")
def status(q):
    try:
        ix = index()
    except Exception as ex:
        return {"version": VERSION, "loaded": False, "error": str(ex), "game": APP.settings.get("game")}
    c = sum(1 for m in ix.meta.values() if m["tag"] == "C")
    return {"version": VERSION, "loaded": True, "game": ix.game, "out": out_dir(), "total": len(ix.names),
            "packed": c, "loose": len(ix.names) - c, "low": sum(1 for m in ix.meta.values() if m.get("low")),
            "kinds": [[k, l] for k, l, _ in KINDS],
            "categories": [[c, LABELS[c], ix.cat_counts.get(c, 0)] for c in [x[0] for x in CATEGORIES] + ["other"] if ix.cat_counts.get(c)]}


@APP.get("/api/tex/list")
def tex_list(q):
    return index().list(q.get("q", ""), q.get("kind", ""), q.get("fmt", ""), q.get("folder", ""),
                        int(q.get("offset", 0)), min(1000, int(q.get("limit", 200))), None,
                        q.get("cat", ""), q.get("sub", ""))


@APP.get("/api/tex/subgroups")
def tex_subgroups(q):
    return index().subgroups(q.get("cat", ""))


@APP.post("/api/tex/list")
def tex_list_names(b):
    """Same as GET, limited to a given list of names (a list received from another app)."""
    ix = index()
    names = [n for n in (b.get("names") or []) if n in ix.meta]
    r = ix.list(b.get("q", ""), b.get("kind", ""), b.get("fmt", ""), "", int(b.get("offset", 0)),
                min(1000, int(b.get("limit", 200))), names, b.get("cat", ""), b.get("sub", ""))
    r["missing"] = len(b.get("names") or []) - len(names)
    return r


def resolve(name):
    ix = index()
    if name in ix.meta:
        return name
    low = name.lower().replace("\\", "/")
    if low in ix.meta:
        return low
    raise KeyError("texture not found: %s" % name)


@APP.get("/api/tex/data")
def tex_data(q):
    """The .dds bytes (sliced to small mips when max is given) for the browser to decode."""
    ix = index()
    name = resolve(q["name"])
    dds, note = ix.a.read_texture(name)
    full = textures.describe(dds[:148])
    mx = int(q.get("max", 0))
    if mx:
        dds, info = textures.slice_dds(dds, mx)
    hdr = {"X-Tex-Width": str(full["width"]), "X-Tex-Height": str(full["height"]), "X-Tex-Mips": str(full["mips"]),
           "X-Tex-Format": full["format"]}
    if note:
        hdr["X-Tex-Note"] = note
    return Response(dds, "application/octet-stream", headers=hdr)


@APP.get("/api/tex/info")
def tex_info(q):
    ix = index()
    name = resolve(q["name"])
    e = ix.a.entry(name)
    r = {"name": name, "category": LABELS[category(name)], "group": subgroup(name, category(name)), "stored": "packed texture (header table + 2 chunks)" if e["tag"] == "C" else "loose .dds file"}
    if e["tag"] == "C":
        r["chunks"] = [{"bytes": c["size"], "compressed": c["csize"], "package": c["pkg"],
                        "shipped": ix.a.package_name(c["pkg"]) in ix.a.sizes} for c in e["chunks"]]
        r["header_slot"] = e["header"]
    else:
        r["bytes"] = e["size"]
        r["package"] = e["pkg"]
    try:
        dds, note = ix.a.read_texture(name)
        i = textures.describe(dds[:148])
        r.update({"format": i["format"], "width": i["width"], "height": i["height"], "mips": i["mips"],
                  "cube": i["cube"], "dds_bytes": len(dds)})
        if e["tag"] == "C":
            full = textures.describe(ix.a.dds_headers[e["header"]])
            r["full_size"] = [full["width"], full["height"], full["mips"]]
        if note:
            r["note"] = note
    except Skip as s:
        r["note"] = str(s)
    except Exception as ex:
        r["error"] = str(ex)
    folder = name.rsplit("/", 1)[0] + "/"
    stem = re.sub(r"_[a-z]{1,8}\d*\.dds$", "", name.rsplit("/", 1)[1])
    r["siblings"] = [n for n in ix.a.under(folder) if n.endswith(".dds") and "/" not in n[len(folder):]
                     and n != name and n.rsplit("/", 1)[1].startswith(stem)][:40]
    return r


@APP.post("/api/tex/export")
def tex_export(b):
    ix = index()
    names = [resolve(n) for n in (b.get("names") or [])]
    if not names:
        raise ValueError("nothing selected")
    dest = os.path.join(out_dir(), "textures")

    def job(progress):
        done, skipped, failed = 0, [], []
        for i, n in enumerate(names):
            if i % 20 == 0:
                progress("exporting %d / %d" % (i, len(names)))
            try:
                if bad_name(n):
                    raise ValueError("name not allowed on Windows")
                data = ix.a.read(n)
                p = os.path.join(dest, *n.split("/"))
                os.makedirs(os.path.dirname(p), exist_ok=True)
                with open(p, "wb") as f:
                    f.write(data)
                done += 1
            except Skip as s:
                skipped.append("%s (%s)" % (n, s))
            except Exception as ex:
                failed.append("%s (%s)" % (n, ex))
        return {"exported": done, "skipped": skipped[:50], "skipped_count": len(skipped),
                "failed": failed[:50], "failed_count": len(failed), "out": dest}
    return APP.run_job(job)


@APP.post("/api/upload")
def upload_png(b):
    """PNG made by the browser from the decoded texture -> output/textures_png/<path>.png"""
    name = resolve(b["query"].get("name", ""))
    data = b["data"]
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    if bad_name(name):
        raise ValueError("name not allowed on Windows")
    p = os.path.join(out_dir(), "textures_png", *name.split("/"))[:-4] + ".png"
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(data)
    return {"saved": p}


@APP.post("/api/models/save_glb")
def save_glb(b):
    """A .glb the Model Viewer built from what it shows -> output/models_gltf/<name>.glb (for your own use)."""
    data = b["data"]
    if data[:4] != b"glTF" or len(data) > 512 << 20:
        raise ValueError("not a .glb file")
    name = re.sub(r"[^\w.-]+", "_", b["query"].get("name", "model"))[:80].strip("._") or "model"
    d = os.path.join(out_dir(), "models_gltf")
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, name + ".glb")
    k = 2
    while os.path.exists(p):
        p = os.path.join(d, "%s_%d.glb" % (name, k))
        k += 1
    with open(p, "wb") as f:
        f.write(data)
    return {"saved": p, "folder": d}


@APP.get("/api/blender")
def blender_status(q):
    from dtcore import blender
    return {"blender": blender.find(APP.settings.get("blender")), "page": blender.PAGE}


@APP.post("/api/blender/set")
def blender_set(b):
    """Save where Blender is (the program or its folder). Empty: look again in the usual places."""
    from dtcore import blender
    p = (b.get("path") or "").strip().strip('"')
    if p:
        APP.save_settings(blender=blender.check(p))
    return {"blender": blender.find(APP.settings.get("blender"))}


@APP.post("/api/blender/open_page")
def blender_page(b):
    """Open blender.org's download page in the web browser (fixed address)."""
    import webbrowser
    from dtcore import blender
    webbrowser.open(blender.PAGE)
    return {"opened": blender.PAGE}


@APP.post("/api/anim/import_edit")
def anim_import_edit(b):
    """Edited emote: your .glb (raw body) on the emote in ?target=. Returns the new clip to preview, the report and a
    token for Add to pack. Nothing is saved yet."""
    from dtcore import animedit, mods
    from dtcore.server import Response
    target = b["query"].get("target", "")
    a = index().a
    if not target.endswith(".anim") or target not in a.entries:
        return Response({"error": "no such animation"}, code=404)
    try:
        T = anim.parse(a.read(target))
        bones, info = animedit.motion_from_glb(b["data"], T, animedit.skeleton_rest(a, target))
        changed = animedit.changed_bones(T, bones, dev=info.pop("dev"))
        if not changed:
            return Response({"error": "No bone in the .glb turns differently from this emote, so there is nothing to "
                             "import. Edit the pose keys in Blender, then export again."}, code=422)
        motion = animedit.recipe(T, bones, changed)
    except (animedit.EditError, anim.AnimError, ValueError, KeyError, IndexError, struct.error) as ex:
        return Response({"error": str(ex)}, code=422)
    new, rep = mods.build_anim_edit(a, target, motion)
    rep["info"] = info
    rep["changed"] = changed
    rep["unused"] = sorted(n for n in changed if n in set(rep.get("bones_kept", [])) | set(rep.get("bones_still", [])))
    if new is None:
        return Response(dict(rep, error=" ".join(rep["problems"]) or "could not build the edit"), code=422)
    out = anim.Handler.to_json(anim.parse(new), target)
    out["report"] = rep
    out["token"] = animedit.remember(motion)
    out["label"] = "%s, edited" % anim.describe(target)["label"]
    return out


def preload():
    try:
        if APP.settings.get("game"):
            print("Indexing textures ...")
            ix = index()
            print("%d textures found." % len(ix.names))
    except Exception as ex:
        print("Could not load game folder: %s" % ex)


APP.on_ready = preload


def main():
    APP.serve()


if __name__ == "__main__":
    main()
