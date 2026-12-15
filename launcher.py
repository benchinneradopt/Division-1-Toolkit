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

from dtcore import settings, server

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

    for app_id, mod in MODULES.items():
        server.IN_PROCESS[app_id] = mod.APP.start
    main_app = division_toolkit.APP
    main_app.pages["/launcher"] = "launcher.html"
    if a.game:
        main_app.save_settings(game=a.game)

    print("Division Toolkit %s - all tools in one window" % VERSION)
    print("Read-only: the game folder is never changed.\n")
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
