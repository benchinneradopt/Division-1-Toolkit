"""
Recipes: shareable balance rules applied to copies of the game's configs.

A recipe is JSON:
{
  "name": "...", "description": "...", "author": "...",
  "rules": [
    {"files": "<regex on the path under rogue/game system data/>",        (required)
     "block": "<regex on the block path, e.g. 'm4_base' or 'bra_gunner/myAttributes/Health'>",  (optional)
     "type":  "<regex on the block type, e.g. 'Weapon'>",                  (optional)
     "field": "<field name or regex, e.g. 'myDamageMin|myDamageMax'>",     (required)
     "op": "set" | "mul" | "add" | "min" | "max",                          (set = replace the value)
     "value": 3,
     "why": "shown in the report"}
  ]
}
Rules run in order; several recipes can be stacked. Only edited COPIES are written, to
<output>/plugins/recipes/<recipe>/files/... - the game folder is never touched.
"""
import csv
import json
import os
import re
import time

from dtcore.juice import fmt_num

GSD = "rogue/game system data/"
OPS = ("set", "mul", "add", "min", "max")
HERE = os.path.dirname(os.path.abspath(__file__))


def validate(recipe):
    if not isinstance(recipe, dict) or not isinstance(recipe.get("rules"), list) or not recipe["rules"]:
        raise ValueError("a recipe needs a list of rules")
    for i, r in enumerate(recipe["rules"], 1):
        for k in ("files", "field", "op"):
            if not r.get(k):
                raise ValueError("rule %d: '%s' is missing" % (i, k))
        if r["op"] not in OPS:
            raise ValueError("rule %d: op must be one of %s" % (i, ", ".join(OPS)))
        if "value" not in r:
            raise ValueError("rule %d: 'value' is missing" % i)
        if r["op"] != "set" and not isinstance(r["value"], (int, float)):
            raise ValueError("rule %d: '%s' needs a number" % (i, r["op"]))
        for k in ("files", "block", "type", "field"):
            if r.get(k):
                try:
                    re.compile(r[k])
                except re.error as ex:
                    raise ValueError("rule %d: bad %s pattern (%s)" % (i, k, ex))


def new_value(op, cur, value):
    if op == "set":
        return fmt_num(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else str(value)
    try:
        x = float(cur)
    except ValueError:
        return None
    y = {"mul": x * value, "add": x + value, "min": min(x, value), "max": max(x, value)}[op]
    if re.fullmatch(r"-?\d+", cur.strip()) and float(y).is_integer():
        return str(int(y))
    return fmt_num(round(y, 6))


def run(api, recipes, progress=None):
    idx = api.configs().ensure(progress)
    lines, changes, counts, notes = {}, [], [], []
    current = {}
    for recipe in recipes:
        validate(recipe)
        for ri, r in enumerate(recipe["rules"]):
            frx, brx = re.compile(r["files"], re.I), re.compile(r["block"], re.I) if r.get("block") else None
            trx = re.compile(r["type"], re.I) if r.get("type") else None
            krx = re.compile(r"(?:%s)" % r["field"])
            n = 0
            for fi, name in enumerate(idx.files):
                rel = name[len(GSD):]
                if not frx.search(rel) or not idx.file_blocks[fi] and not name.endswith((".juice", ".rejuice")):
                    continue
                try:
                    root = idx.parsed(fi)
                except Exception:
                    continue
                stack = [(root, "")]
                while stack:
                    b, path = stack.pop()
                    if (brx is None or brx.search(path)) and (trx is None or (b.type != "root" and trx.fullmatch(b.type))) \
                            and not (brx is not None and b.type == "root"):
                        for k, v, ln in b.fields:
                            if not krx.fullmatch(k):
                                continue
                            ls = lines.setdefault(fi, idx.texts[fi].splitlines(keepends=True))
                            old_line = ls[ln]
                            cur = current.get((fi, ln), v)
                            nv = new_value(r["op"], cur, r["value"])
                            if nv is None:
                                notes.append("%s line %d: %s is not a number (%s), skipped" % (rel, ln + 1, k, cur[:40]))
                                continue
                            quoted = '"' in old_line.split(k, 1)[1] if k in old_line else False
                            indent = old_line[:len(old_line) - len(old_line.lstrip())]
                            eol = "\r\n" if old_line.endswith("\r\n") else ("\n" if old_line.endswith("\n") else "")
                            new_line = "%s%s %s%s" % (indent, k, ('"%s"' % nv) if quoted else nv, eol)
                            if new_line != old_line:
                                ls[ln] = new_line
                                current[(fi, ln)] = nv
                                changes.append({"file": rel, "line": ln + 1, "block": path, "field": k, "before": cur,
                                                "after": nv, "why": r.get("why") or "%s: rule %d" % (recipe.get("name", "recipe"), ri + 1)})
                                n += 1
                    for c in b.children:
                        stack.append((c, (path + "/" if path else "") + (c.name or c.type)))
            counts.append({"recipe": recipe.get("name", "recipe"), "rule": ri + 1, "why": r.get("why", ""), "changes": n})
            if n == 0:
                notes.append("%s, rule %d (%s) matched nothing." % (recipe.get("name", "recipe"), ri + 1, r.get("why") or r["field"]))
    return idx, lines, changes, counts, notes


def write(api, idx, lines, changes, counts, notes, recipes):
    slug = re.sub(r"[^\w\-]+", "-", "+".join(r.get("name", "recipe") for r in recipes)).strip("-").lower()[:80] or "recipe"
    base = api.out_dir(slug)
    for fi, ls in lines.items():
        if not any(c["file"] == idx.files[fi][len(GSD):] for c in changes):
            continue
        dest = os.path.join(base, "files", *idx.files[fi].split("/"))
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "w", encoding="utf-8", newline="") as f:
            f.write("".join(ls))
    with open(os.path.join(base, "changes.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["file", "line", "block", "field", "before", "after", "why"])
        w.writeheader()
        w.writerows(changes)
    with open(os.path.join(base, "recipes.json"), "w", encoding="utf-8") as f:
        json.dump(recipes, f, indent=1)
    rep = ["# Recipe report", "", "Generated %s." % time.strftime("%Y-%m-%d %H:%M"), "",
           "These are edited COPIES of the game's configs. Nothing in the game folder was changed.",
           "Do not load them into the game while it is connected to Ubisoft's servers.", "", "## Recipes", ""]
    for r in recipes:
        rep += ["- **%s** - %s" % (r.get("name", "recipe"), r.get("description", ""))]
    rep += ["", "## Rules", ""] + ["- %s rule %d (%s): %d changes" % (c["recipe"], c["rule"], c["why"], c["changes"]) for c in counts]
    rep += ["", "## Notes", ""] + ["- " + n for n in notes[:200]] + [""]
    with open(os.path.join(base, "REPORT.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(rep))
    return base


def register(api):
    def examples(q):
        out = {}
        for fn in sorted(os.listdir(os.path.join(HERE, "examples"))):
            if fn.endswith(".json"):
                with open(os.path.join(HERE, "examples", fn), encoding="utf-8") as f:
                    d = json.load(f)
                out[d.get("name", fn[:-5])] = d
        return out

    def parse_body(b):
        recipes = b.get("recipes")
        if not isinstance(recipes, list) or not recipes:
            raise ValueError("pick at least one recipe")
        for r in recipes:
            validate(r)
        return recipes

    def preview(b):
        recipes = parse_body(b)

        def job(progress):
            idx, lines, changes, counts, notes = run(api, recipes, progress)
            return {"total": len(changes), "files": len({c["file"] for c in changes}), "changes": changes[:600],
                    "counts": counts, "notes": notes[:100], "mode": "preview"}
        return api.job(job)

    def generate(b):
        recipes = parse_body(b)

        def job(progress):
            idx, lines, changes, counts, notes = run(api, recipes, progress)
            progress("writing files")
            base = write(api, idx, lines, changes, counts, notes, recipes)
            return {"total": len(changes), "files": len({c["file"] for c in changes}), "out": base, "counts": counts,
                    "notes": notes[:100], "mode": "generate"}
        return api.job(job)

    def check(b):
        validate(b.get("recipe"))
        return {"ok": True}

    api.route("GET", "examples", examples)
    api.route("POST", "preview", preview)
    api.route("POST", "generate", generate)
    api.route("POST", "check", check)
