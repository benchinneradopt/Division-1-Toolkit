"""Format Lab: serves raw bytes of any game file to the hex viewer page, plus template files."""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
MAX = 8 * 1024 * 1024


def register(api):
    from dtcore.server import Response

    def raw(q):
        data = api.read(q["name"], q.get("archive") or "main")
        size = len(data)
        data = data[:min(MAX, int(q.get("max") or MAX))]
        return Response(data, "application/octet-stream", headers={"X-File-Size": str(size)})

    def templates(q):
        out = {}
        for fn in sorted(os.listdir(os.path.join(HERE, "templates"))):
            if fn.endswith(".json"):
                with open(os.path.join(HERE, "templates", fn), encoding="utf-8") as f:
                    d = json.load(f)
                out[d.get("name", fn[:-5])] = d
        return out

    def search(q):
        res, total = api.archive().search(q.get("q") or ".", 300)
        return {"results": res, "total": total}

    api.route("GET", "raw", raw)
    api.route("GET", "templates", templates)
    api.route("GET", "search", search)
    api.action("Open in Format Lab", lambda names, archive: {
        "open_url": "/plugins/format-lab/?name=%s&archive=%s" % (__import__("urllib.parse").parse.quote(names[0]), archive)})
