"""
Error reports for the toolkit itself (not the game).

Any unhandled error in the toolkit - the main program, a background thread or a launcher
button - is written to <config>/crashes/<time>-<where>.txt with the full traceback, the
toolkit version and the system. Next time the launcher starts it tells you, so the same
problem can be reported and fixed instead of happening again silently.
"""
import glob
import os
import platform
import sys
import threading
import time
import traceback

from . import settings

KEEP = 30
_VERSION = "?"


def crash_dir():
    d = os.path.join(settings.config_dir(), "crashes")
    os.makedirs(d, exist_ok=True)
    return d


def write(where, exc_type, exc, tb, fatal=True):
    try:
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        name = "%s-%s.txt" % (time.strftime("%Y%m%d-%H%M%S"), "".join(c for c in where if c.isalnum() or c in "-_")[:30])
        path = os.path.join(crash_dir(), name)
        with open(path, "w", encoding="utf-8") as f:
            f.write("Division Toolkit %s - %s error in %s\n" % (_VERSION, "fatal" if fatal else "non-fatal", where))
            f.write("%s\n%s %s (%s), Python %s\n\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), platform.system(),
                                                     platform.release(), platform.machine(), platform.python_version()))
            f.write(text)
        files = sorted(glob.glob(os.path.join(crash_dir(), "*.txt")))
        for old in files[:-KEEP]:
            os.remove(old)
        return path
    except Exception:
        return None


def install(version, where="launcher"):
    """Catch unhandled errors in the main thread and in background threads."""
    global _VERSION
    _VERSION = version
    old = sys.excepthook

    def hook(t, e, tb):
        if not issubclass(t, KeyboardInterrupt):
            write(where, t, e, tb)
        old(t, e, tb)
    sys.excepthook = hook

    if hasattr(threading, "excepthook"):
        old_t = threading.excepthook

        def thook(args):
            if args.exc_type is not SystemExit:
                write("thread-%s" % (args.thread.name if args.thread else "?"), args.exc_type, args.exc_value,
                      args.exc_traceback, fatal=False)
            old_t(args)
        threading.excepthook = thook


def tk_hook(root, where="launcher-button"):
    """Errors in Tkinter button handlers (they don't reach sys.excepthook)."""
    old = root.report_callback_exception

    def hook(t, e, tb):
        write(where, t, e, tb, fatal=False)
        old(t, e, tb)
    root.report_callback_exception = hook


def unseen():
    """Reports written since the launcher last showed them."""
    seen_at = settings.load().get("crashes_seen", 0)
    out = []
    for p in sorted(glob.glob(os.path.join(crash_dir(), "*.txt"))):
        if os.path.getmtime(p) > seen_at:
            out.append(p)
    return out


def mark_seen():
    settings.update(crashes_seen=time.time())
