"""
Shared settings and app-to-app messaging for the Division Toolkit apps.

Settings live in one file all apps read:
    Windows: %APPDATA%\\DivisionToolkit\\settings.json
    Linux:   ~/.config/DivisionToolkit/settings.json
so the game folder only has to be chosen once.

How the apps talk to each other ("Send to ..."):
  1. Live: each running app writes running/<app>.json with its port. The sender's server
     POSTs the message to http://127.0.0.1:<port>/api/peer with a shared random token
     (X-DT-Token) that only these apps know, so web pages cannot inject messages.
  2. Mailbox: if the target app is closed, the message is saved as a .json file in
     mailbox/<app>/ and picked up the next time that app starts.
  3. Files: any list can also be exported as a .dtlist.json file and imported by hand.
"""
import json
import os
import secrets
import sys
import threading
import time
import urllib.request

APPS = {
    "toolkit": {"title": "Division Toolkit", "port": 8787, "script": "division_toolkit.py", "exe": "Division Toolkit"},
    "textures": {"title": "Texture Viewer", "port": 8788, "script": "texture_viewer.py", "exe": "Division Texture Viewer"},
    "audio": {"title": "Audio Browser", "port": 8789, "script": "audio_browser.py", "exe": "Division Audio Browser"},
    "maps": {"title": "Map Reader", "port": 8790, "script": "map_reader.py", "exe": "Division Map Reader"},
}

DEFAULT_GAME_PATHS = [
    r"C:\Program Files (x86)\Steam\steamapps\common\Tom Clancy's The Division",
    r"D:\Games\SteamLibrary\steamapps\common\Tom Clancy's The Division",
    r"D:\SteamLibrary\steamapps\common\Tom Clancy's The Division",
    r"E:\SteamLibrary\steamapps\common\Tom Clancy's The Division",
    r"C:\Program Files (x86)\Ubisoft\Ubisoft Game Launcher\games\Tom Clancy's The Division",
    os.path.expanduser("~/.steam/steam/steamapps/common/Tom Clancy's The Division"),
    os.path.expanduser("~/.local/share/Steam/steamapps/common/Tom Clancy's The Division"),
    os.path.expanduser("~/.var/app/com.valvesoftware.Steam/.local/share/Steam/steamapps/common/Tom Clancy's The Division"),
]

_lock = threading.Lock()


def app_dir():
    """Folder holding the scripts or the .exe files."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def resource_dir():
    """Folder holding ui/ and GUIDE.md (inside the bundle when built as .exe)."""
    return getattr(sys, "_MEIPASS", app_dir())


def output_dir():
    """The output folder chosen in the launcher (default: output next to the toolkit)."""
    return load().get("out") or os.path.join(app_dir(), "output")


_CFG = {}


def config_dir():
    base_env = (os.environ.get("APPDATA"), os.environ.get("XDG_CONFIG_HOME"))
    d = _CFG.get(base_env)
    if d and os.path.isdir(d):
        return d
    d = _config_dir()
    _CFG[base_env] = d
    return d


def _config_dir():
    if os.name == "nt":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    d = os.path.join(base, "DivisionToolkit")
    os.makedirs(d, exist_ok=True)
    return d


def _path():
    return os.path.join(config_dir(), "settings.json")


_CACHE = {"key": None, "text": None}


def load():
    """The settings as a fresh dict. The file is only read again when it changed (size or time)."""
    with _lock:
        path = _path()
        try:
            st = os.stat(path)
            key = (path, st.st_mtime_ns, st.st_size)
        except OSError:
            key = None
        if key is not None and key == _CACHE["key"]:
            return json.loads(_CACHE["text"])
        try:
            with open(path, encoding="utf-8") as f:
                text = f.read()
            s = json.loads(text)
            if key is not None and s.get("token") and s.get("out"):
                _CACHE["key"], _CACHE["text"] = key, text
        except (OSError, ValueError):
            s = {}
        changed = False
        if not s.get("token"):
            s["token"] = secrets.token_hex(16)
            changed = True
        if not s.get("out"):
            s["out"] = os.path.join(app_dir(), "output")
            changed = True
        if changed:
            _write(s)
        return s


def _write(s):
    _CACHE["key"] = None
    tmp = _path() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(s, f, indent=2)
    os.replace(tmp, _path())


def update(**kv):
    s = load()
    with _lock:
        s.update({k: v for k, v in kv.items() if v is not None})
        _write(s)
    return s


def mtime():
    try:
        return os.path.getmtime(_path())
    except OSError:
        return 0


def find_game():
    for p in DEFAULT_GAME_PATHS:
        if os.path.exists(os.path.join(p, "rogue", "sdf", "pc", "data", "sdf.sdftoc")):
            return p
    return None


# -- running apps -------------------------------------------------------------------
def _running_file(app):
    d = os.path.join(config_dir(), "running")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, app + ".json")


def mark_running(app, port):
    with open(_running_file(app), "w", encoding="utf-8") as f:
        json.dump({"port": port, "pid": os.getpid(), "started": time.time()}, f)


def mark_stopped(app, port):
    try:
        with open(_running_file(app), encoding="utf-8") as f:
            if json.load(f).get("port") != port:
                return
        os.remove(_running_file(app))
    except (OSError, ValueError):
        pass


def running_port(app):
    """Port of a running app, or None. Confirms the app really answers."""
    try:
        with open(_running_file(app), encoding="utf-8") as f:
            port = int(json.load(f)["port"])
    except (OSError, ValueError, KeyError):
        return None
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d/api/hello" % port, timeout=0.6) as r:
            if json.loads(r.read()).get("app") == app:
                return port
    except Exception:
        pass
    return None


# -- messages -----------------------------------------------------------------------
def deliver(to, message):
    """Send a message to another app. Returns 'live' or 'mailbox'."""
    if to not in APPS:
        raise ValueError("unknown app %r" % to)
    message = dict(message, id=secrets.token_hex(6), time=time.time())
    port = running_port(to)
    if port:
        req = urllib.request.Request("http://127.0.0.1:%d/api/peer" % port, data=json.dumps(message).encode(),
                                     headers={"Content-Type": "application/json", "X-DT-Token": load()["token"]})
        try:
            with urllib.request.urlopen(req, timeout=3) as r:
                r.read()
            return "live"
        except Exception:
            pass
    d = os.path.join(config_dir(), "mailbox", to)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "%d-%s.json" % (time.time() * 1000, message["id"])), "w", encoding="utf-8") as f:
        json.dump(message, f)
    return "mailbox"


def take_mailbox(app):
    d = os.path.join(config_dir(), "mailbox", app)
    out = []
    if not os.path.isdir(d):
        return out
    for fn in sorted(os.listdir(d)):
        p = os.path.join(d, fn)
        try:
            with open(p, encoding="utf-8") as f:
                out.append(json.load(f))
            os.remove(p)
        except (OSError, ValueError):
            pass
    return out
