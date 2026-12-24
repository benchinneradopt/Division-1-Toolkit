"""Config Explorer: browse the game's config blocks (rogue/game system data) with inheritance resolved."""
import collections
import os
import re
import time
import urllib.parse

GSD = "rogue/game system data/"


def register(api):
    def idx():
        i = api.configs()
        if not i.ready:
            raise RuntimeError("The config index isn't built yet - open Config Explorer and let it build first.")
        return i

    def status(q):
        i = api.configs()
        return {"ready": i.ready, "building": i.building, "progress": i.progress, "error": i.error,
                "files": len(i.files) if i.ready else 0, "blocks": len(i.blocks) if i.ready else 0}

    def build(b):
        def job(progress):
            i = api.configs().ensure(progress)
            return {"files": len(i.files), "blocks": len(i.blocks)}
        return api.job(job)

    def types(q):
        return idx().types()

    def find(q):
        return idx().find(q.get("q", ""), q.get("type") or None, int(q.get("limit", 300)))

    def in_file(q):
        i = idx()
        fi = i.file_index.get(GSD + q["file"]) if not q["file"].startswith(GSD) else i.file_index.get(q["file"])
        if fi is None:
            raise KeyError("not a config file: %s" % q["file"])
        return {"items": [i.describe(b) for b in i.file_blocks[fi] if i.blocks[b][7] == 0]}

    def block(q):
        i = idx()
        bid = int(q["id"]) if q.get("id") else i.lookup(q.get("name"), q.get("type"))
        if bid is None:
            raise KeyError("no block named %s" % q.get("name"))
        d = i.describe(bid)
        fi, ln, end = i.blocks[bid][0], i.blocks[bid][1], i.blocks[bid][2]
        lines = i.texts[fi].splitlines()
        return {"block": d, "resolved": i.resolved(bid), "sub": i.subblocks(bid),
                "inheritors": i.inheritors(d["name"]) if d["name"] else [],
                "text": "\n".join(lines[ln:min(end + 1, ln + 400)]), "schema": schema_of(d["type"])}

    def fields(q):
        return idx().field_search(q.get("field") or "x^", q.get("value") or None, int(q.get("limit", 500)))

    def text(q):
        return idx().text_search(q.get("q") or "x^", int(q.get("limit", 300)))

    # ---- schema (.fruit) -----------------------------------------------------
    SCHEMA = {}

    def schema():
        i = idx()
        if SCHEMA.get("_n") == len(i.files):
            return SCHEMA
        SCHEMA.clear()
        for fi, name in enumerate(i.files):
            if not name.endswith(".fruit"):
                continue
            try:
                root = i.parsed(fi)
            except Exception:
                continue
            for b in root.children:
                if b.type not in ("class", "enum", "list") or not b.name:
                    continue
                if b.type == "class":
                    fl = []
                    for k, v, _ in b.fields:
                        parts = v.split(None, 1)
                        fl.append({"type": k, "name": parts[0] if parts else "", "default": parts[1].split("//")[0].strip() if len(parts) > 1 else ""})
                else:
                    fl = [{"type": "", "name": k + ((" " + v) if v else ""), "default": ""} for k, v, _ in b.fields]
                SCHEMA[b.name] = {"kind": b.type, "parent": b.parent, "fields": fl, "file": name[len(GSD):] if name.startswith(GSD) else name}
        SCHEMA["_n"] = len(i.files)
        return SCHEMA

    def schema_of(typ):
        s = schema().get(typ)
        if not s:
            return None
        chain, cur, seen = [], typ, set()
        while cur and cur in schema() and cur not in seen:
            seen.add(cur)
            chain.append(cur)
            cur = schema()[cur].get("parent")
        return dict(s, chain=chain, used_by=len(idx().by_type.get(typ, [])))

    def schema_route(q):
        s = schema_of(q["name"])
        if not s:
            raise KeyError("no schema for %s" % q["name"])
        return s

    def wiki(b):
        def job(progress):
            i = idx()
            sc = {k: v for k, v in schema().items() if not k.startswith("_")}
            base = api.out_dir("wiki")
            os.makedirs(os.path.join(base, "classes"), exist_ok=True)
            safe = lambda n: re.sub(r"[^\w\-]", "_", n)
            idx_lines = ["# Division config wiki", "", "Generated %s by the Division Toolkit Config Explorer from the game's schema (.fruit) files." % time.strftime("%Y-%m-%d"), "",
                         "| Class | Parent | Fields | Config blocks using it |", "| --- | --- | --- | --- |"]
            classes = sorted(k for k, v in sc.items() if v["kind"] == "class")
            for n, name in enumerate(classes):
                if n % 100 == 0:
                    progress("writing class %d / %d" % (n, len(classes)))
                s = sc[name]
                used = len(i.by_type.get(name, []))
                idx_lines.append("| [%s](classes/%s.md) | %s | %d | %d |" % (name, safe(name), s["parent"] or "", len(s["fields"]), used))
                page = ["# %s" % name, "", "Defined in `%s`." % s["file"], ""]
                if s["parent"]:
                    page += ["Inherits from [%s](%s.md)." % (s["parent"], safe(s["parent"])), ""]
                page += ["| Type | Field | Default |", "| --- | --- | --- |"]
                page += ["| %s | %s | %s |" % (f["type"], f["name"], f["default"].replace("|", "\\|")) for f in s["fields"]]
                ex = [i.describe(b) for b in i.by_type.get(name, [])[:15]]
                if ex:
                    page += ["", "## Used by (%d config blocks, first 15)" % used, ""] + ["- `%s` in `%s`" % (e["name"], e["file"]) for e in ex]
                kids = sorted(k for k, v in sc.items() if v.get("parent") == name)
                if kids:
                    page += ["", "## Classes that extend it", ""] + ["- [%s](%s.md)" % (k, safe(k)) for k in kids]
                with open(os.path.join(base, "classes", safe(name) + ".md"), "w", encoding="utf-8") as f:
                    f.write("\n".join(page) + "\n")
            enums = sorted(k for k, v in sc.items() if v["kind"] == "enum")
            idx_lines += ["", "## Enums", ""] + ["- **%s**: %s" % (e, ", ".join(f["name"] for f in sc[e]["fields"][:40])) for e in enums]
            with open(os.path.join(base, "README.md"), "w", encoding="utf-8") as f:
                f.write("\n".join(idx_lines) + "\n")
            return {"out": base, "classes": len(classes), "enums": len(enums)}
        return api.job(job)

    api.route("GET", "status", status)
    api.route("POST", "build", build)
    api.route("GET", "types", types)
    api.route("GET", "find", find)
    api.route("GET", "file", in_file)
    api.route("GET", "block", block)
    api.route("GET", "fields", fields)
    api.route("GET", "text", text)
    api.route("GET", "schema", schema_route)
    api.route("POST", "wiki", wiki)
    api.action("Open in Config Explorer", lambda names, archive: {
        "open_url": "/plugins/config-explorer/?file=" + urllib.parse.quote(names[0][len(GSD):] if names[0].startswith(GSD) else names[0])},
        exts=[".juice", ".rejuice", ".fruit", ".mweapon", ".mattrib", ".mdict", ".mitem", ".mnpc", ".mmission", ".mreward",
              ".mloottable", ".mtalent", ".mstatuseffect", ".mbehavior", ".mcollectable"])
