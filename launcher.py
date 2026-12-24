"""
Division Toolkit - all-in-one launcher.

Starts the main toolkit, Texture Viewer, Audio Browser and Map Reader in one process
(one console window, one shared copy of the archive index) and opens the launcher page.

Run:  python launcher.py        (or double-click "Division Toolkit.bat" / "Division Toolkit.exe")
      python launcher.py --game "D:\\path\\to\\Tom Clancy's The Division"
"""
import argparse
import sys
import threading
import time
import webbrowser

from dtcore import settings, server, crashlog

import division_toolkit
import texture_viewer
import audio_browser
import map_reader

VERSION = division_toolkit.VERSION
MODULES = {"toolkit": division_toolkit, "textures": texture_viewer, "audio": audio_browser, "maps": map_reader}


def main():
    ap = argparse.ArgumentParser(description="Division Toolkit launcher")
    ap.add_argument("--game", help="path to the Division install folder (saved for all tools)")
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    crashlog.install(VERSION, "launcher-console")

    for app_id, mod in MODULES.items():
        server.IN_PROCESS[app_id] = mod.APP.start
    division_toolkit.share_plugins(texture_viewer.APP, audio_browser.APP, map_reader.APP)
    main_app = division_toolkit.APP
    main_app.pages["/launcher"] = "launcher.html"
    if a.game:
        main_app.save_settings(game=a.game)

    print("Division Toolkit %s - all tools in one window" % VERSION)
    print("The game folder is only read (Texture Studio's Play modded is the one exception).\n")
    for app_id, mod in MODULES.items():
        if settings.running_port(app_id):
            print("  %-17s already running in another window" % mod.APP.info["title"])
            continue
        try:
            mod.APP.start()
        except Exception as ex:
            print("  %-17s could not start: %s" % (mod.APP.info["title"], ex))
    if not main_app.port:
        sys.exit("The main toolkit could not start (is another copy already running?).")
    try:
        from dtcore import mods
        if mods.startup_check():
            print("WARNING: cosmetic texture mods from an earlier session are still installed.")
            print("         Open the Texture Studio (Texture Viewer > /studio) and press Restore original files.\n")
    except Exception as ex:
        print("mods: %s" % ex)
    new = crashlog.unseen()
    if new:
        print("NOTE: the toolkit hit %d error(s) since you last looked. Reports: %s\n" % (len(new), crashlog.crash_dir()))
        crashlog.mark_seen()
    url = "http://127.0.0.1:%d/launcher" % main_app.port
    print("\nLauncher: %s" % url)
    print("Close this window (or press Ctrl+C) to stop all tools.\n")
    if not a.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        print("Stopping...")
    finally:
        for mod in MODULES.values():
            mod.APP.stop()


if __name__ == "__main__":
    main()
