"""
Open a tool in its own app window: a browser window with no tabs or address bar
(Edge, Chrome, Brave or Chromium started with --app). Every Windows 10/11 PC has Edge.
Each tool gets its own small browser profile in the settings folder, so these windows
are separate from your normal browser (no extensions, history or logins shared).
Falls back to a normal browser tab when no such browser is found.
"""
import os
import shutil
import subprocess
import sys
import webbrowser

from . import settings

_PROCS = {}
TITLES = {"workshop": "Mod Workshop", "studio": "Texture Studio", "models": "Model Viewer", "anims": "Animation Viewer", "guide": "Division Toolkit", "toolkit": "Division Toolkit", "textures": "Texture Viewer", "audio": "Audio Browser", "maps": "Map Reader"}


def focus(app_id):
    """Bring an open tool window to the front (Windows only). Returns True if found."""
    if os.name != "nt":
        return False
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        want = TITLES.get(app_id, "")
        found = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def cb(hwnd, _):
            n = user32.GetWindowTextLengthW(hwnd)
            if n and user32.IsWindowVisible(hwnd):
                buf = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, buf, n + 1)
                t = buf.value
                if (t == want) if app_id in ("toolkit", "guide") else t.startswith(want + " - Division Toolkit"):
                    found.append(hwnd)
                    return False
            return True
        user32.EnumWindows(cb, 0)
        if not found:
            return False
        user32.ShowWindow(found[0], 9)          # SW_RESTORE
        user32.SetForegroundWindow(found[0])
        return True
    except Exception:
        return False


def find_browser():
    cands = []
    if os.name == "nt":
        roots = [os.environ.get(k) for k in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
        rel = [r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe",
               r"BraveSoftware\Brave-Browser\Application\brave.exe", r"Chromium\Application\chrome.exe"]
        for r in rel:
            for root in roots:
                if root:
                    cands.append(os.path.join(root, r))
    else:
        for name in ("microsoft-edge", "microsoft-edge-stable", "google-chrome", "google-chrome-stable",
                     "chromium", "chromium-browser", "brave-browser", "brave"):
            w = shutil.which(name)
            if w:
                cands.append(w)
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return None


def is_open(app_id):
    p = _PROCS.get(app_id)
    return p is not None and p.poll() is None


def open_window(app_id, url, size=(1500, 950)):
    """Returns 'window', 'already-open' or 'browser'."""
    if is_open(app_id):
        return "focused" if focus(app_id) else "already-open"
    exe = find_browser()
    if not exe:
        webbrowser.open(url)
        return "browser"
    prof = os.path.join(settings.config_dir(), "appwindows", app_id)
    os.makedirs(prof, exist_ok=True)
    args = [exe, "--app=" + url, "--user-data-dir=" + prof, "--no-first-run", "--no-default-browser-check",
            "--disable-features=Translate,msEdgeSidebarV2,msHubApps", "--window-size=%d,%d" % size]
    flags = 0x08000000 if os.name == "nt" else 0   # no console window
    try:
        _PROCS[app_id] = subprocess.Popen(args, creationflags=flags, stdout=subprocess.DEVNULL,
                                          stderr=subprocess.DEVNULL, close_fds=True)
        return "window"
    except OSError:
        webbrowser.open(url)
        return "browser"


def close_all():
    for p in _PROCS.values():
        if p.poll() is None:
            try:
                p.terminate()
            except OSError:
                pass
    _PROCS.clear()
