"""
Small local web server shared by the four apps.

Security: binds to 127.0.0.1 only, refuses any Host other than 127.0.0.1/localhost,
refuses cross-origin POSTs, and /api/peer (messages between apps) needs the shared token.
"""
import argparse
import json
import mimetypes
import os
import re
import subprocess
import sys
import threading
import traceback
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import settings
from . import project

ALLOWED_MESSAGE_KINDS = {"files", "search", "open", "note"}

# Filled by the launchers: app id -> function that starts that app inside this process.
IN_PROCESS = {}
# Set by the window launcher: function(app_id, url) that opens a tool in its own window.
OPENER = None



def log_error(app, ex):
    """Expected problems get one line in the console; real bugs get the full traceback."""
    if isinstance(ex, (ValueError, KeyError, RuntimeError, OSError)) or type(ex).__name__ == "Skip":
        print("  [%s] %s" % (app.info["title"], ex))
    else:
        traceback.print_exc()


RAW_POSTS = ("/api/upload", "/api/models/save_glb", "/api/audio/replace", "/api/anim/import_edit")


class Response:
    def __init__(self, body, ctype="application/json", code=200, headers=None):
        self.body, self.ctype, self.code, self.headers = body, ctype, code, headers or {}


class FileResponse:
    def __init__(self, path, ctype, download_name=None):
        self.path, self.ctype, self.download_name = path, ctype, download_name


class App:
    def __init__(self, app_id, version, ui_file):
        self.id = app_id
        self.info = settings.APPS[app_id]
        self.version = version
        self.ui_file = ui_file
        self.get_routes = {}
        self.post_routes = {}
        self.inbox = []
        self.inbox_lock = threading.Lock()
        self.job = {"running": False, "message": "", "result": None, "error": None}
        self.job_lock = threading.Lock()
        self.settings = settings.load()
        self._settings_mtime = settings.mtime()
        self.on_settings = []        # callbacks(old, new) when the shared settings change
        self.on_message = None       # optional callback(message) -> None
        self.port = None
        self.pages = {}              # extra HTML pages: url path -> file in ui/
        self.extra = []              # extra handlers: fn(method, path, query_or_body) -> response or None
        self.on_ready = None

    # -- routing ---------------------------------------------------------------------
    def get(self, path):
        def deco(fn):
            self.get_routes[path] = fn
            return fn
        return deco

    def post(self, path):
        def deco(fn):
            self.post_routes[path] = fn
            return fn
        return deco

    # -- settings --------------------------------------------------------------------
    def refresh_settings(self):
        m = settings.mtime()
        if m != self._settings_mtime:
            old = self.settings
            self.settings = settings.load()
            self._settings_mtime = m
            for cb in self.on_settings:
                try:
                    cb(old, self.settings)
                except Exception:
                    traceback.print_exc()
        return self.settings

    def save_settings(self, **kv):
        old = self.settings
        self.settings = settings.update(**kv)
        self._settings_mtime = settings.mtime()
        for cb in self.on_settings:
            cb(old, self.settings)
        return self.settings

    # -- jobs ------------------------------------------------------------------------
    def run_job(self, fn):
        with self.job_lock:
            if self.job["running"]:
                raise RuntimeError("Another task is still running")
            self.job = {"running": True, "message": "starting", "result": None, "error": None}

        def progress(msg):
            self.job["message"] = msg

        def target():
            try:
                self.job["result"] = fn(progress)
            except Exception as ex:
                self.job["error"] = "%s: %s" % (type(ex).__name__, ex)
                traceback.print_exc()
            finally:
                self.job["running"] = False
                self.job["message"] = "done"

        threading.Thread(target=target, daemon=True).start()
        return {"started": True}

    # -- messages --------------------------------------------------------------------
    def add_message(self, m):
        if m.get("kind") not in ALLOWED_MESSAGE_KINDS:
            raise ValueError("unknown message kind")
        m = {k: m.get(k) for k in ("id", "time", "kind", "from", "archive", "names", "query", "name", "note")}
        if m["names"] is not None:
            if not isinstance(m["names"], list) or not all(isinstance(n, str) for n in m["names"]):
                raise ValueError("names must be a list of strings")
            m["names"] = m["names"][:200000]
        with self.inbox_lock:
            if not any(x["id"] == m["id"] for x in self.inbox):
                self.inbox.append(m)
        if self.on_message:
            self.on_message(m)

    def pull_mailbox(self):
        for m in settings.take_mailbox(self.id):
            try:
                self.add_message(m)
            except ValueError:
                pass

    def apps_status(self):
        out = []
        for k, v in settings.APPS.items():
            port = self.port if k == self.id else settings.running_port(k)
            out.append({"id": k, "title": v["title"], "running": bool(port), "gui": OPENER is not None,
                        "url": "http://127.0.0.1:%d/" % port if port else None, "self": k == self.id})
        return out

    def launch(self, app):
        if app not in settings.APPS or (app == self.id and not OPENER):
            raise ValueError("unknown app")
        port = settings.running_port(app)
        if not port and app in IN_PROCESS:
            port = IN_PROCESS[app]()
        if port:
            url = "http://127.0.0.1:%d/" % port
            if OPENER:
                OPENER(app, url)
                return {"running": True, "url": url, "opened": True}
            return {"running": True, "url": url}
        info = settings.APPS[app]
        here = settings.app_dir()
        if getattr(sys, "frozen", False):
            exe = os.path.join(here, info["exe"] + (".exe" if os.name == "nt" else ""))
            if not os.path.exists(exe):
                raise FileNotFoundError("%s not found next to this app" % os.path.basename(exe))
            cmd = [exe]
        else:
            cmd = [sys.executable, os.path.join(here, info["script"])]
        flags = 0x00000010 if os.name == "nt" else 0  # CREATE_NEW_CONSOLE: its own window
        subprocess.Popen(cmd, cwd=here, creationflags=flags, close_fds=True)
        return {"launched": True}

    # -- built-in routes ---------------------------------------------------------------
    def builtin_get(self, path, q):
        if path == "/api/hello":
            return {"app": self.id, "title": self.info["title"], "version": self.version}
        if path == "/api/settings":
            s = self.refresh_settings()
            return {"game": s.get("game"), "out": s.get("out"), "vgmstream": s.get("vgmstream"),
                    "suggested": settings.find_game(), "config_dir": settings.config_dir()}
        if path == "/api/i18n":
            from . import i18n, i18n_pages
            code = i18n.lang()
            return {"lang": code, "strings": i18n_pages.strings(code)}
        if path == "/api/apps":
            return self.apps_status()
        if path == "/api/inbox":
            self.pull_mailbox()
            with self.inbox_lock:
                return list(self.inbox)
        if path == "/api/job":
            return self.job
        if path == "/api/project":
            return project.load()
        if path == "/api/project/list":
            return project.listing()
        if path == "/api/project/export":
            d = project.load()
            return FileResponse(d["_path"], "application/json", download_name=project.safe_filename(d["name"]) + ".dtproject")
        return None

    def builtin_post(self, path, b):
        if path == "/api/settings":
            game = (b.get("game") or "").strip().strip('"') or None
            if game and not os.path.isfile(os.path.join(game, "rogue", "sdf", "pc", "data", "sdf.sdftoc")):
                raise ValueError("No rogue\\sdf\\pc\\data\\sdf.sdftoc in that folder - pick the Division install folder.")
            vgm = b.get("vgmstream")
            if vgm is not None:
                vgm = vgm.strip().strip('"')
                if vgm and not os.path.isfile(vgm):
                    raise ValueError("vgmstream-cli not found at that path")
            out = (b.get("out") or "").strip().strip('"') or None
            self.save_settings(game=game, out=out, vgmstream=vgm)
            return {"ok": True}
        if path == "/api/send":
            to = b.get("to")
            msg = dict(b.get("message") or {}, **{"from": self.id})
            if msg.get("kind") not in ALLOWED_MESSAGE_KINDS:
                raise ValueError("unknown message kind")
            how = settings.deliver(to, msg)
            return {"delivered": how, "to": settings.APPS[to]["title"]}
        if path == "/api/launch":
            return self.launch(b.get("app"))
        if path == "/api/inbox/clear":
            with self.inbox_lock:
                ids = b.get("ids")
                self.inbox = [m for m in self.inbox if ids is not None and m["id"] not in ids]
            return {"ok": True}
        if path.startswith("/api/project/"):
            op = path[len("/api/project/"):]
            if op == "add":
                return project.add(b.get("kind"), b.get("item") or {})
            if op == "remove":
                return project.remove(b.get("kind"), int(b.get("index", -1)))
            if op == "note":
                return project.set_note(b.get("key"), b.get("text") or "")
            if op == "named":
                return project.set_named(b.get("section"), b.get("name"), b.get("value"))
            if op == "meta":
                def fn(d):
                    if b.get("name"):
                        d["name"] = str(b["name"])[:80]
                    if b.get("description") is not None:
                        d["description"] = str(b["description"])[:4000]
                return project.update(fn)
            if op == "new":
                return project.new(b.get("name"))
            if op == "open":
                p = os.path.abspath(b.get("path") or "")
                if os.path.dirname(p) != os.path.abspath(project.projects_dir()):
                    raise ValueError("pick a project from the list")
                return project.open_path(p)
            if op == "import":
                return project.import_data(b.get("data"))
            return None
        if path == "/api/openwindow":
            app = b.get("app") or "toolkit"
            allowed = {"toolkit": ("/plugins/", "/workshop"), "textures": ("/models", "/studio", "/gear")}
            if app not in allowed:
                raise ValueError("bad page")
            port = self.port if self.id == app else settings.running_port(app)
            rel = b.get("path") or ""
            key = re.sub(r"[^\w\-]", "", b.get("key") or "page")[:60] or "page"
            if not rel.startswith(allowed[app]) or ".." in rel or not port:
                raise ValueError("bad page")
            url = "http://127.0.0.1:%d%s" % (port, rel)
            if OPENER:
                OPENER(key, url)
                return {"opened": True, "url": url}
            return {"opened": False, "url": url}
        if path == "/api/import":
            data = b.get("list") or {}
            if data.get("format") != "dtlist":
                raise ValueError("not a Division Toolkit list file")
            m = dict(data.get("message") or {})
            m.setdefault("id", os.urandom(6).hex())
            m.setdefault("time", 0)
            m["from"] = "file"
            self.add_message(m)
            return {"ok": True}
        return None

    # -- serving ---------------------------------------------------------------------
    def make_handler(self):
        app = self
        ui_dir = os.path.join(settings.resource_dir(), "ui")

        class Handler(BaseHTTPRequestHandler):
            server_version = "DivisionToolkit/" + app.version

            def log_message(self, fmt, *args):
                pass

            def send_body(self, code, body, ctype="application/json", headers=None):
                if isinstance(body, (dict, list)):
                    body = json.dumps(body).encode()
                elif isinstance(body, str):
                    body = body.encode()
                self.send_response(code)
                if ctype.startswith("text") or ctype.endswith("json") or ctype.endswith("javascript"):
                    ctype += "; charset=utf-8"
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)

            def send_file(self, r):
                size = os.path.getsize(r.path)
                self.send_response(200)
                self.send_header("Content-Type", r.ctype)
                self.send_header("Content-Length", str(size))
                self.send_header("Cache-Control", "no-store")
                if r.download_name:
                    self.send_header("Content-Disposition", 'attachment; filename="%s"' % r.download_name.replace('"', ""))
                self.end_headers()
                with open(r.path, "rb") as f:
                    while True:
                        chunk = f.read(1 << 20)
                        if not chunk:
                            break
                        self.wfile.write(chunk)

            def reply(self, r):
                if r is None:
                    return self.send_body(404, {"error": "not found"})
                if isinstance(r, FileResponse):
                    return self.send_file(r)
                if isinstance(r, Response):
                    return self.send_body(r.code, r.body, r.ctype, r.headers)
                self.send_body(200, r)

            def host_ok(self):
                host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
                if host not in ("127.0.0.1", "localhost"):
                    self.send_body(403, {"error": "only local access is allowed"})
                    return False
                return True

            def do_GET(self):
                if not self.host_ok():
                    return
                try:
                    u = urllib.parse.urlparse(self.path)
                    q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
                    path = u.path
                    if path in ("/", "/index.html") or path in app.pages:
                        page = app.pages.get(path, app.ui_file)
                        with open(os.path.join(ui_dir, page), "rb") as f:
                            return self.send_body(200, f.read(), "text/html")
                    if path == "/favicon.ico":
                        return self.send_body(204, b"", "image/x-icon")
                    if path.startswith("/static/"):
                        name = path[len("/static/"):]
                        if "/" in name or "\\" in name or name.startswith("."):
                            return self.send_body(404, {"error": "not found"})
                        p = os.path.join(ui_dir, name)
                        if not os.path.isfile(p):
                            return self.send_body(404, {"error": "not found"})
                        with open(p, "rb") as f:
                            ctype = mimetypes.guess_type(p)[0] or "application/octet-stream"
                            if p.endswith(".js"):
                                ctype = "text/javascript"
                            return self.send_body(200, f.read(), ctype)
                    r = app.builtin_get(path, q)
                    if r is None and path in app.get_routes:
                        r = app.get_routes[path](q)
                    if r is None:
                        for h in app.extra:
                            r = h("GET", path, q)
                            if r is not None:
                                break
                    self.reply(r)
                except (BrokenPipeError, ConnectionResetError):
                    pass
                except Exception as ex:
                    log_error(app, ex)
                    try:
                        self.send_body(400, {"error": str(ex)})
                    except Exception:
                        pass

            def do_POST(self):
                if not self.host_ok():
                    return
                origin = self.headers.get("Origin")
                if origin not in (None, "http://%s" % self.headers.get("Host")):
                    return self.send_body(403, {"error": "cross-origin request refused"})
                try:
                    path = urllib.parse.urlparse(self.path).path
                    n = int(self.headers.get("Content-Length") or 0)
                    if n > (256 if path in RAW_POSTS[1:] else 64) * 1024 * 1024:
                        raise ValueError("request too large")
                    raw = self.rfile.read(n) if n else b""
                    if path == "/api/peer":
                        if origin is not None or self.headers.get("X-DT-Token") != app.refresh_settings()["token"]:
                            return self.send_body(403, {"error": "not allowed"})
                        app.add_message(json.loads(raw or b"{}"))
                        return self.send_body(200, {"ok": True})
                    if path in RAW_POSTS:   # raw bytes, e.g. a PNG or .glb made in the browser
                        fn = app.post_routes.get(path)
                        if not fn:
                            return self.send_body(404, {"error": "not found"})
                        q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).items()}
                        return self.reply(fn({"query": q, "data": raw}))
                    b = json.loads(raw or b"{}")
                    r = app.builtin_post(path, b)
                    if r is None and path in app.post_routes:
                        r = app.post_routes[path](b)
                    if r is None:
                        for h in app.extra:
                            r = h("POST", path, b)
                            if r is not None:
                                break
                    self.reply(r)
                except (BrokenPipeError, ConnectionResetError):
                    pass
                except Exception as ex:
                    log_error(app, ex)
                    try:
                        self.send_body(400, {"error": str(ex)})
                    except Exception:
                        pass

        return Handler

    def start(self, port=None, on_ready=None):
        """Start serving in a background thread (used by the all-in-one launcher). Returns the port."""
        if self.port:
            return self.port
        if not self.settings.get("game"):
            g = settings.find_game()
            if g:
                self.save_settings(game=g)
        port = port or self.info["port"]
        for _ in range(20):
            try:
                srv = ThreadingHTTPServer(("127.0.0.1", port), self.make_handler())
                break
            except OSError:
                port += 1
        else:
            raise RuntimeError("No free port found for %s" % self.info["title"])
        srv.daemon_threads = True
        self.port = port
        self.server = srv
        settings.mark_running(self.id, port)
        self.pull_mailbox()
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        print("  %-17s http://127.0.0.1:%d/" % (self.info["title"], port))
        ready = on_ready or self.on_ready
        if ready:
            threading.Thread(target=ready, daemon=True).start()
        return port

    def stop(self):
        if self.port:
            settings.mark_stopped(self.id, self.port)
            try:
                self.server.shutdown()
            except Exception:
                pass

    def serve(self, argv=None, on_ready=None):
        ap = argparse.ArgumentParser(description=self.info["title"])
        ap.add_argument("--port", type=int, default=self.info["port"])
        ap.add_argument("--no-browser", action="store_true")
        ap.add_argument("--game", help="path to the Division install folder (saved for all apps)")
        a = ap.parse_args(argv)
        if a.game:
            self.save_settings(game=a.game)
        elif not self.settings.get("game"):
            g = settings.find_game()
            if g:
                self.save_settings(game=g)
        port = a.port
        for _ in range(20):
            try:
                srv = ThreadingHTTPServer(("127.0.0.1", port), self.make_handler())
                break
            except OSError:
                port += 1
        else:
            sys.exit("No free port found")
        srv.daemon_threads = True
        self.port = port
        settings.mark_running(self.id, port)
        self.pull_mailbox()
        url = "http://127.0.0.1:%d/" % port
        print("%s %s running at %s" % (self.info["title"], self.version, url))
        print("Close this window (or press Ctrl+C) to stop it.")
        ready = on_ready or self.on_ready
        if ready:
            threading.Thread(target=ready, daemon=True).start()
        if not a.no_browser:
            threading.Timer(0.8, lambda: webbrowser.open(url)).start()
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            print("Stopped.")
        finally:
            settings.mark_stopped(self.id, port)
