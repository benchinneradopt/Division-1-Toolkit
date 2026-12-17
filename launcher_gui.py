"""
Division Toolkit - launcher window.

A normal desktop window that runs all four tools (Toolkit, Texture Viewer, Audio Browser,
Map Reader) inside this one program and opens each in its own app window. Pick the game
folder here, see what is loaded, read the log. Closing this window stops everything.

Run from source:  pythonw launcher_gui.py   (or double-click "Division Toolkit.bat")
Built program:    Division Toolkit.exe      (see build_exes.bat)
"""
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
import webbrowser
from tkinter import filedialog, messagebox

from dtcore import reset
reset.run_pending()                     # a reset asked for in the app runs before anything opens its files

from dtcore import settings, server, appwindow, mods, crashlog

import division_toolkit
import texture_viewer
import audio_browser
import map_reader

VERSION = division_toolkit.VERSION
TOOLS = [
    ("toolkit", division_toolkit, "▣", "Toolkit",
     "Browse and extract all files, gameplay numbers, realism patch, damage calculator, guide"),
    ("textures", texture_viewer, "▧", "Texture Viewer",
     "Every texture by category: buildings, characters, weapons, vehicles, UI and more"),
    ("audio", audio_browser, "♪", "Audio Browser",
     "Sound effects, music, banks and voice lines in 9 languages; play and export"),
    ("maps", map_reader, "⌗", "Map Reader",
     "The game's own map; click an area to see that tile and everything in it"),
]
# rows on the launcher: (row id, server app id, page path, glyph, title, description)
ROWS = [
    ("toolkit", "toolkit", "", "▣", "Toolkit",
     "Browse and extract all files, gameplay numbers, realism patch, damage calculator, guide"),
    ("textures", "textures", "", "▧", "Texture Viewer",
     "Every texture by category: buildings, characters, weapons, vehicles, UI and more"),
    ("models", "textures", "models", "◆", "Model Viewer",
     "Weapons, wearables, agents and NPCs in 3D: skeletons, outfits, and where to get each outfit piece"),
    ("studio", "textures", "studio", "✎", "Texture Studio",
     "Make cosmetic texture packs for gear and weapons; Play modded; session reports"),
    ("workshop", "toolkit", "workshop", "⚒", "Mod Workshop",
     "Everything for modders in one place: plugins, recipes, formats, where-used, ideas"),
    ("audio", "audio", "", "♪", "Audio Browser",
     "Sound effects, music, banks and voice lines in 9 languages; play and export"),
    ("maps", "maps", "", "⌗", "Map Reader",
     "The game's own map; click an area to see that tile and everything in it"),
]
C = {"bg": "#121417", "panel": "#1a1d21", "line": "#2a2f35", "text": "#e6e8eb", "dim": "#9aa3ad",
     "accent": "#f28c28", "accent2": "#ffa64d", "good": "#4caf7d", "bad": "#e5534b", "warn": "#f2b46b",
     "field": "#0f1114", "btn": "#2a2f35", "btnh": "#353b42"}


# ---------------------------------------------------------------- log capture
class LogWriter:
    def __init__(self, q, original):
        self.q, self.original = q, original

    def write(self, s):
        if s:
            self.q.put(s)
            if self.original:
                try:
                    self.original.write(s)
                except Exception:
                    pass

    def flush(self):
        pass


class FlatButton(tk.Label):
    """A flat, coloured button that looks the same on Windows and Linux."""

    def __init__(self, master, text, command, primary=False, **kw):
        self.normal = C["accent"] if primary else C["btn"]
        self.hover = C["accent2"] if primary else C["btnh"]
        fg = "#111111" if primary else C["text"]
        super().__init__(master, text=text, bg=self.normal, fg=fg, padx=14, pady=6, cursor="hand2", **kw)
        self.command = command
        self.enabled = True
        self.bind("<Enter>", lambda e: self.enabled and self.config(bg=self.hover))
        self.bind("<Leave>", lambda e: self.config(bg=self.normal))
        self.bind("<Button-1>", lambda e: self.enabled and self.command())

    def set_enabled(self, on):
        self.enabled = on
        self.config(fg=(("#111111" if self.normal == C["accent"] else C["text"]) if on else "#6b737c"),
                    cursor="hand2" if on else "arrow")


class Launcher:
    def __init__(self):
        self.q = queue.Queue()
        sys.stdout = LogWriter(self.q, sys.__stdout__)
        sys.stderr = LogWriter(self.q, sys.__stderr__)
        self.root = tk.Tk()
        crashlog.tk_hook(self.root)
        self.root.title("Division Toolkit")
        self.root.configure(bg=C["bg"])
        self.root.geometry("1280x720")
        self.root.minsize(1100, 660)
        self.set_icon()
        fams = set(tkfont.families(self.root))
        base = "Segoe UI" if "Segoe UI" in fams else ("DejaVu Sans" if "DejaVu Sans" in fams else "TkDefaultFont")
        mono = "Consolas" if "Consolas" in fams else ("DejaVu Sans Mono" if "DejaVu Sans Mono" in fams else "TkFixedFont")
        self.f = {"base": (base, 10), "bold": (base, 10, "bold"), "small": (base, 9), "h1": (base, 17, "bold"),
                  "h2": (base, 9, "bold"), "tool": (base, 12, "bold"), "glyph": (base, 18), "mono": (mono, 9)}
        self.rows = {}
        self.settings_mtime = 0
        self.build()
        self.root.protocol("WM_DELETE_WINDOW", self.quit)
        self.root.after(100, self.start_servers)
        self.root.after(200, self.drain_log)
        self.root.after(1000, self.tick)

    # ------------------------------------------------------------ layout
    def set_icon(self):
        try:
            png = os.path.join(settings.resource_dir(), "ui", "icon.png")
            if os.path.exists(png):
                self.icon = tk.PhotoImage(file=png)
                self.root.iconphoto(True, self.icon)
            ico = os.path.join(settings.resource_dir(), "ui", "icon.ico")
            if os.name == "nt" and os.path.exists(ico):
                self.root.iconbitmap(default=ico)
        except Exception:
            pass

    def card(self, parent, title, expand=False):
        outer = tk.Frame(parent, bg=C["panel"], highlightbackground=C["line"], highlightthickness=1)
        outer.pack(fill="both" if expand else "x", expand=expand, pady=(0, 12))
        tk.Label(outer, text=title.upper(), bg=C["panel"], fg=C["dim"], font=self.f["h2"]).pack(anchor="w", padx=14, pady=(10, 4))
        inner = tk.Frame(outer, bg=C["panel"])
        inner.pack(fill="x", padx=14, pady=(0, 12))
        return outer, inner

    def entry(self, parent, var):
        e = tk.Entry(parent, textvariable=var, bg=C["field"], fg=C["text"], insertbackground=C["text"],
                     relief="flat", font=self.f["base"], highlightthickness=1, highlightbackground=C["line"],
                     highlightcolor=C["accent"])
        return e

    def build(self):
        top = tk.Frame(self.root, bg="#0e1013")
        top.pack(fill="x")
        t = tk.Frame(top, bg="#0e1013")
        t.pack(side="left", padx=18, pady=12)
        tk.Label(t, text="DIVISION", bg="#0e1013", fg=C["text"], font=self.f["h1"]).pack(side="left")
        tk.Label(t, text=" TOOLKIT", bg="#0e1013", fg=C["accent"], font=self.f["h1"]).pack(side="left")
        tk.Label(top, text="v%s · game files are only changed during Play modded" % VERSION, bg="#0e1013",
                 fg=C["dim"], font=self.f["small"]).pack(side="right", padx=18)
        tk.Frame(self.root, bg=C["line"], height=1).pack(fill="x")
        bar = tk.Frame(self.root, bg="#0e1013")
        bar.pack(fill="x", side="bottom")
        self.log_btn = FlatButton(bar, "Log", self.show_log, font=self.f["small"])
        self.log_btn.pack(side="right", padx=10, pady=4)
        self.mods_label = tk.Label(bar, text="", bg="#0e1013", fg=C["dim"], font=self.f["small"])
        self.mods_label.pack(side="right", padx=10)
        self.status = tk.Label(bar, text="Starting…", bg="#0e1013", fg=C["dim"], font=self.f["small"], anchor="w", padx=16, pady=6)
        self.status.pack(fill="x", side="left", expand=True)
        body = tk.Frame(self.root, bg=C["bg"])
        body.pack(fill="both", expand=True, padx=16, pady=(12, 0))
        body.columnconfigure(0, weight=11, uniform="c")
        body.columnconfigure(1, weight=9, uniform="c")
        body.rowconfigure(0, weight=1)
        left = tk.Frame(body, bg=C["bg"])
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        right = tk.Frame(body, bg=C["bg"])
        right.grid(row=0, column=1, sticky="nsew", padx=(8, 0))

        # folders
        _, f = self.card(right, "Folders")
        f.columnconfigure(1, weight=1)
        self.game_var = tk.StringVar()
        self.out_var = tk.StringVar()
        tk.Label(f, text="Game", bg=C["panel"], fg=C["text"], font=self.f["bold"], width=7, anchor="w").grid(row=0, column=0, sticky="w")
        self.game_entry = self.entry(f, self.game_var)
        self.game_entry.grid(row=0, column=1, sticky="ew", ipady=4, padx=(0, 8))
        self.game_entry.bind("<Return>", lambda e: self.set_game(self.game_var.get()))
        FlatButton(f, "Browse…", self.pick_game, font=self.f["base"]).grid(row=0, column=2, sticky="w")
        self.game_status = tk.Label(f, text="", bg=C["panel"], fg=C["dim"], font=self.f["small"], anchor="w")
        self.game_status.grid(row=1, column=1, columnspan=2, sticky="w", pady=(3, 8))
        tk.Label(f, text="Output", bg=C["panel"], fg=C["text"], font=self.f["bold"], width=7, anchor="w").grid(row=2, column=0, sticky="w")
        self.out_entry = self.entry(f, self.out_var)
        self.out_entry.grid(row=2, column=1, sticky="ew", ipady=4, padx=(0, 8))
        self.out_entry.bind("<Return>", lambda e: self.set_out(self.out_var.get()))
        ob = tk.Frame(f, bg=C["panel"])
        ob.grid(row=2, column=2, sticky="w")
        FlatButton(ob, "Browse…", self.pick_out, font=self.f["base"]).pack(side="left")
        FlatButton(ob, "Open", self.open_out, font=self.f["base"]).pack(side="left", padx=(6, 0))
        tk.Label(f, text="Exports from every tool go to the output folder.", bg=C["panel"], fg=C["dim"],
                 font=self.f["small"]).grid(row=3, column=1, columnspan=2, sticky="w", pady=(3, 0))

        # tools
        _, tl = self.card(left, "Tools", expand=True)
        tl.columnconfigure(1, weight=1)
        self.descs = []
        for i, (rid, app_id, page, glyph, title, desc) in enumerate(ROWS):
            row = tk.Frame(tl, bg=C["panel"])
            row.grid(row=i, column=0, columnspan=3, sticky="ew", pady=3)
            row.columnconfigure(1, weight=1)
            tk.Label(row, text=glyph, bg=C["panel"], fg=C["accent"], font=self.f["glyph"], width=2).grid(row=0, column=0, rowspan=2, padx=(0, 10))
            tk.Label(row, text=title, bg=C["panel"], fg=C["text"], font=self.f["tool"], anchor="w").grid(row=0, column=1, sticky="w")
            d = tk.Label(row, text=desc, bg=C["panel"], fg=C["dim"], font=self.f["small"], anchor="w", justify="left",
                         wraplength=420)
            d.grid(row=1, column=1, sticky="w")
            self.descs.append(d)
            st = tk.Label(row, text="● starting", bg=C["panel"], fg=C["dim"], font=self.f["small"], width=12, anchor="e")
            st.grid(row=0, column=2, rowspan=2, padx=10)
            b = FlatButton(row, "Open", lambda r=rid: self.open_row(r), primary=True, font=self.f["bold"])
            b.grid(row=0, column=3, rowspan=2)
            self.rows[rid] = (st, b)
        tl.bind("<Configure>", lambda e: [d.config(wraplength=max(260, e.width - 250)) for d in self.descs])
        opts = tk.Frame(tl, bg=C["panel"])
        opts.grid(row=len(ROWS), column=0, columnspan=3, sticky="ew", pady=(10, 0))
        self.win_var = tk.BooleanVar(value=settings.load().get("app_windows", True))
        cb = tk.Checkbutton(opts, text="Open tools in their own windows (no browser tabs)", variable=self.win_var,
                            command=self.save_window_pref, bg=C["panel"], fg=C["text"], selectcolor=C["field"],
                            activebackground=C["panel"], activeforeground=C["text"], font=self.f["base"],
                            highlightthickness=0, bd=0)
        cb.pack(side="left")
        FlatButton(opts, "Guide", lambda: self.open_tool("toolkit", "#guide"), font=self.f["base"]).pack(side="right")
        FlatButton(opts, "Open all", self.open_all, font=self.f["base"]).pack(side="right", padx=6)
        self.browser_note = tk.Label(tl, text="", bg=C["panel"], fg=C["warn"], font=self.f["small"], anchor="w")
        self.browser_note.grid(row=len(ROWS) + 1, column=0, columnspan=3, sticky="w")

        # project & plugins
        _, pp = self.card(right, "Project & plugins", expand=True)
        pr = tk.Frame(pp, bg=C["panel"])
        pr.pack(fill="x")
        tk.Label(pr, text="Project", bg=C["panel"], fg=C["text"], font=self.f["bold"], width=7, anchor="w").pack(side="left")
        self.project_label = tk.Label(pr, text="", bg=C["panel"], fg=C["dim"], font=self.f["base"], anchor="w")
        self.project_label.pack(side="left", fill="x", expand=True)
        FlatButton(pr, "Open project", lambda: self.open_tool("toolkit", "#project"), font=self.f["base"]).pack(side="right")
        self.plug_frame = tk.Frame(pp, bg=C["panel"])
        self.plug_frame.pack(fill="x", pady=(8, 0))
        pb = tk.Frame(pp, bg=C["panel"])
        pb.pack(fill="x", pady=(6, 0))
        FlatButton(pb, "Plugins folder", self.open_plugins_folder, font=self.f["base"]).pack(side="right")
        FlatButton(pb, "Manage…", lambda: self.open_tool("toolkit", "#plugins"), font=self.f["base"]).pack(side="right", padx=6)
        tk.Label(pp, text="Plugins you add start switched off. Only switch on plugins whose source you trust.",
                 bg=C["panel"], fg=C["dim"], font=self.f["small"], anchor="w", justify="left", wraplength=440).pack(fill="x", pady=(8, 0))
        self.plug_sig = None

        # log (its own window, opened from the status bar)
        self.log_win = tk.Toplevel(self.root, bg=C["bg"])
        self.log_win.title("Log - Division Toolkit")
        self.log_win.geometry("820x420")
        self.log_win.withdraw()
        self.log_win.protocol("WM_DELETE_WINDOW", self.log_win.withdraw)
        lg = tk.Frame(self.log_win, bg=C["bg"])
        lg.pack(fill="both", expand=True, padx=8, pady=8)
        self.log = tk.Text(lg, bg=C["field"], fg="#c9d1d9", insertbackground=C["text"], relief="flat",
                           font=self.f["mono"], wrap="word", highlightthickness=0, state="disabled")
        sb = tk.Scrollbar(lg, command=self.log.yview, bg=C["panel"], troughcolor=C["field"], relief="flat")
        self.log.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.log.pack(side="left", fill="both", expand=True)

    # ------------------------------------------------------------ servers
    def start_servers(self):
        if settings.running_port("toolkit"):
            messagebox.showinfo("Division Toolkit", "Division Toolkit is already running.\n\nUse the window that is already open, "
                                "or close it first.")
            self.quit()
            return
        server.OPENER = self.opener
        division_toolkit.share_plugins(texture_viewer.APP, audio_browser.APP, map_reader.APP)
        for app_id, mod, *_ in TOOLS:
            server.IN_PROCESS[app_id] = mod.APP.start
        print("Division Toolkit %s" % VERSION)
        for app_id, mod, *_ in TOOLS:
            try:
                mod.APP.start()
            except Exception as ex:
                print("  %s could not start: %s" % (mod.APP.info["title"], ex))
        s = settings.load()
        if not s.get("game"):
            g = settings.find_game()
            if g:
                division_toolkit.APP.save_settings(game=g)
                self.preload_all()
        self.settings_mtime = 0
        self.tick(reschedule=False)
        if not appwindow.find_browser():
            self.browser_note.config(text="No Edge, Chrome or Brave found: tools will open as normal browser tabs.")
        self.status.config(text="Running on this computer only (127.0.0.1). Closing this window stops all tools.")
        self.root.after(600, self.check_mods_at_start)
        self.root.after(1200, self.check_crashes_at_start)

    def preload_all(self):
        for _, mod, *_ in TOOLS:
            fn = getattr(mod, "preload", None)
            if fn:
                threading.Thread(target=fn, daemon=True).start()

    def opener(self, app_id, url):
        """Called by the tools (switch buttons) and by the Open buttons."""
        if app_id.startswith("plugin-"):
            info = division_toolkit.PLUGINS.plugins.get(app_id[7:])
            if info:
                appwindow.TITLES[app_id] = info["name"]
        if settings.load().get("app_windows", True):
            how = appwindow.open_window(app_id, url)
        else:
            webbrowser.open(url)
            how = "browser"
        return how

    def open_tool(self, app_id, suffix=""):
        mod = dict((a, m) for a, m, *_ in TOOLS)[app_id]
        port = mod.APP.port or mod.APP.start()
        url = "http://127.0.0.1:%d/%s" % (port, suffix)
        how = self.opener(app_id if not suffix else "guide", url)
        if how == "already-open":
            self.status.config(text="%s is already open - look for it on the taskbar." % mod.APP.info["title"])

    def open_row(self, rid):
        row = next(r for r in ROWS if r[0] == rid)
        _, app_id, page = row[:3]
        if not page:
            return self.open_tool(app_id)
        mod = dict((a, m) for a, m, *_ in TOOLS)[app_id]
        port = mod.APP.port or mod.APP.start()
        how = self.opener(rid, "http://127.0.0.1:%d/%s" % (port, page))
        if how == "already-open":
            self.status.config(text="%s is already open - look for it on the taskbar." % row[4])

    def open_all(self):
        for i, (app_id, *_) in enumerate(TOOLS):
            self.root.after(i * 400, lambda a=app_id: self.open_tool(a))

    def save_window_pref(self):
        settings.update(app_windows=bool(self.win_var.get()))

    # ------------------------------------------------------------ plugins & project
    def refresh_plugins(self):
        pm = division_toolkit.PLUGINS
        try:
            pm.discover()
            items = pm.listing()
        except Exception as ex:
            items = []
            print("plugins: %s" % ex)
        sig = tuple((x["id"], x["enabled"], x["status"]) for x in items)
        if sig == self.plug_sig:
            return
        self.plug_sig = sig
        for w in self.plug_frame.winfo_children():
            w.destroy()
        for c in range(2):
            self.plug_frame.columnconfigure(c, weight=1, uniform="p")
        shown = items[:6]
        if len(items) > 6:
            more = tk.Label(self.plug_frame, text="+ %d more: open the Mod Workshop or Manage…" % (len(items) - 6),
                            bg=C["panel"], fg=C["dim"], font=self.f["small"], anchor="w")
            more.grid(row=3, column=0, columnspan=2, sticky="w", pady=(2, 0))
        for i, x in enumerate(shown):
            cell = tk.Frame(self.plug_frame, bg=C["panel"])
            cell.grid(row=i // 2, column=i % 2, sticky="ew", pady=2, padx=(0, 12))
            var = tk.BooleanVar(value=bool(x["enabled"]))
            color = C["bad"] if x["status"] == "error" else C["text"]
            tag = "" if x["builtin"] else "  (added)"
            cb = tk.Checkbutton(cell, text=x["name"] + tag, variable=var, command=lambda p=x, v=var: self.toggle_plugin(p, v),
                                bg=C["panel"], fg=color, selectcolor=C["field"], activebackground=C["panel"],
                                activeforeground=C["text"], font=self.f["base"], highlightthickness=0, bd=0, anchor="w")
            cb.pack(side="left")
            if x["page"]:
                FlatButton(cell, "Open", lambda p=x: self.open_plugin(p), font=self.f["small"]).pack(side="right")
            if x["status"] == "error":
                tk.Label(cell, text="error (see log)", bg=C["panel"], fg=C["bad"], font=self.f["small"]).pack(side="right", padx=4)

    def toggle_plugin(self, p, var):
        on = bool(var.get())
        if on and (p.get("warning") or not p["builtin"]):
            msg = p.get("warning") or ("This plugin was added by you or downloaded. It runs with the same rights as the "
                                       "toolkit, so only switch it on if you trust where it came from.")
            if not messagebox.askyesno("Switch on %s?" % p["name"], msg + "\n\nSwitch it on?", icon="warning"):
                var.set(False)
                return
        try:
            info = division_toolkit.PLUGINS.set_enabled(p["id"], on)
            if info.get("status") == "error":
                print("Plugin %s failed to load:\n%s" % (p["name"], info.get("error")))
                self.show_log()
            else:
                print("Plugin %s %s" % (p["name"], "on" if on else "off"))
        except Exception as ex:
            print("Plugin %s: %s" % (p["name"], ex))
        self.plug_sig = None
        self.refresh_plugins()

    def open_plugin(self, p):
        port = division_toolkit.APP.port or division_toolkit.APP.start()
        key = "plugin-" + p["id"]
        appwindow.TITLES[key] = p["name"]
        self.opener(key, "http://127.0.0.1:%d/plugins/%s/" % (port, p["id"]))

    def open_workshop(self):
        port = division_toolkit.APP.port or division_toolkit.APP.start()
        self.opener("workshop", "http://127.0.0.1:%d/workshop" % port)

    def open_studio(self):
        port = texture_viewer.APP.port or texture_viewer.APP.start()
        self.opener("studio", "http://127.0.0.1:%d/studio" % port)

    def check_mods_at_start(self):
        """Mods left installed (crash, power cut, toolkit closed while playing)? Offer to restore."""
        try:
            left = mods.startup_check()
        except Exception as ex:
            print("mods: %s" % ex)
            return
        if not left:
            return
        if left["game_running"]:
            messagebox.showwarning("Cosmetic mods are installed",
                                   "Texture mods from an earlier session are still installed and the game is running.\n\n"
                                   "Close the game, then press Restore original files in the Texture Studio.")
            return
        if messagebox.askyesno("Cosmetic mods are still installed",
                               "Texture mods from an earlier session (%s) are still installed, so starting the game "
                               "normally would load them.\n\nRestore the original files now?" % left["installed"]["time"],
                               icon="warning"):
            try:
                r = mods.restore()
                messagebox.showinfo("Restored", "Original files restored.\n\n" + "\n".join(r.get("notes", [])[:6]))
            except Exception as ex:
                messagebox.showerror("Could not restore", "%s\n\nSteam's 'Verify integrity of game files' also restores "
                                     "the original files." % ex)

    def check_crashes_at_start(self):
        """Tell the user about toolkit errors since last time (reports in <config>/crashes)."""
        try:
            new = crashlog.unseen()
        except Exception:
            return
        if not new:
            return
        crashlog.mark_seen()
        if messagebox.askyesno("The toolkit hit an error",
                               "The toolkit ran into %d error(s) since you last opened it. A report was saved for each "
                               "one (no game files, no personal data apart from folder names).\n\n"
                               "Open the reports folder? Posting the newest one on GitHub helps get it fixed."
                               % len(new)):
            self.reveal(new[-1])

    def mods_status(self):
        try:
            st = mods.load_state()
            phase = mods.SESSION["phase"]
            if phase in mods.ACTIVE:
                txt, col = "Mods: %s" % {"installing": "installing", "waiting": "waiting for the game",
                                         "running": "game running with mods", "checking": "checking for crashes",
                                         "restoring": "restoring"}[phase], C["warn"]
            elif st.get("installed"):
                txt, col = "⚠ Mods installed - restore in Texture Studio", C["warn"]
            elif mods.SESSION.get("outcome") and mods.SESSION["outcome"] != "ok":
                txt, col = "Game files: original · last session: %s (see Texture Studio)" % \
                    mods.diagnose.OUTCOMES.get(mods.SESSION["outcome"], mods.SESSION["outcome"]), C["warn"]
            else:
                txt, col = "Game files: original", C["dim"]
            self.mods_label.config(text=txt, fg=col)
        except Exception:
            pass

    def show_log(self):
        self.log_win.deiconify()
        self.log_win.lift()

    def open_plugins_folder(self):
        path = os.path.join(settings.config_dir(), "plugins")
        os.makedirs(path, exist_ok=True)
        self.reveal(path)

    def reveal(self, path):
        if os.name == "nt":
            os.startfile(path)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])

    def refresh_project(self):
        try:
            from dtcore import project
            d = project.load()
            self.project_label.config(text="%s  ·  %d pinned, %d tiles, %d notes" % (d["name"], len(d["pins"]), len(d["tiles"]), len(d["notes"])))
        except Exception as ex:
            self.project_label.config(text="(could not read project: %s)" % ex)

    # ------------------------------------------------------------ folders
    @staticmethod
    def find_root(path):
        p = os.path.abspath(path.strip().strip('"'))
        for _ in range(6):
            if os.path.isfile(os.path.join(p, "rogue", "sdf", "pc", "data", "sdf.sdftoc")):
                return p
            parent = os.path.dirname(p)
            if parent == p:
                break
            p = parent
        return None

    def pick_game(self):
        start = self.game_var.get() or os.path.expanduser("~")
        d = filedialog.askdirectory(parent=self.root, title="Pick the Tom Clancy's The Division folder", initialdir=start)
        if d:
            self.set_game(d)

    def set_game(self, path):
        root = self.find_root(path) if path else None
        if not root:
            messagebox.showerror("Division Toolkit", "That folder doesn't look like The Division.\n\n"
                                 "Pick the folder that contains the 'rogue' folder, for example:\n"
                                 "...\\steamapps\\common\\Tom Clancy's The Division")
            return
        division_toolkit.APP.save_settings(game=root)
        print("Game folder set: %s" % root)
        self.preload_all()
        self.tick(reschedule=False)

    def pick_out(self):
        d = filedialog.askdirectory(parent=self.root, title="Pick the output folder", initialdir=self.out_var.get() or None)
        if d:
            self.set_out(d)

    def set_out(self, path):
        path = path.strip().strip('"')
        if not path:
            return
        try:
            os.makedirs(path, exist_ok=True)
        except OSError as ex:
            messagebox.showerror("Division Toolkit", "Can't use that folder:\n%s" % ex)
            return
        division_toolkit.APP.save_settings(out=path)
        print("Output folder set: %s" % path)

    def open_out(self):
        p = self.out_var.get().strip()
        if not p:
            return
        os.makedirs(p, exist_ok=True)
        if os.name == "nt":
            os.startfile(p)
        else:
            import subprocess
            try:
                subprocess.Popen(["xdg-open", p], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError:
                webbrowser.open("file://" + p)

    # ------------------------------------------------------------ status
    def tool_state(self, app_id, mod, game, rid=None):
        if not mod.APP.port:
            return "● stopped", C["bad"]
        if not game:
            return "● needs game", C["warn"]
        loaded = {"toolkit": lambda: division_toolkit.STATE.archive is not None,
                  "textures": lambda: texture_viewer.STATE.get("index") is not None,
                  "audio": lambda: audio_browser.STATE.get("index") is not None}.get(app_id)
        if loaded and not loaded():
            return "● loading…", C["warn"]
        if appwindow.is_open(rid or app_id):
            return "● open", C["good"]
        return "● ready", C["good"]

    def tick(self, reschedule=True):
        try:
            m = settings.mtime()
            if m != self.settings_mtime:
                self.settings_mtime = m
                s = settings.load()
                if self.root.focus_get() is not self.game_entry:
                    self.game_var.set(s.get("game") or "")
                if self.root.focus_get() is not self.out_entry:
                    self.out_var.set(s.get("out") or "")
            game = self.game_var.get().strip()
            a = division_toolkit.STATE.archive
            if not game:
                self.game_status.config(text="Pick your Division install folder to start.", fg=C["warn"])
            elif a is not None and division_toolkit.STATE.game == game:
                self.game_status.config(text="✓ Loaded: %s files in %d packages" % (format(len(a.names), ","), len(a.sizes)), fg=C["good"])
            else:
                self.game_status.config(text="Loading the archive index… (about 10 seconds)", fg=C["dim"])
            self.refresh_plugins()
            self.refresh_project()
            self.mods_status()
            mods_by_id = dict((a, m) for a, m, *_ in TOOLS)
            for rid, app_id, *_ in ROWS:
                st, b = self.rows[rid]
                mod = mods_by_id[app_id]
                text, color = self.tool_state(app_id, mod, game, rid)
                st.config(text=text, fg=color)
                b.set_enabled(bool(mod.APP.port))
        except Exception as ex:
            print("status: %s" % ex)
        if reschedule:
            self.root.after(1000, self.tick)

    def drain_log(self):
        chunks = []
        try:
            while True:
                chunks.append(self.q.get_nowait())
        except queue.Empty:
            pass
        if chunks:
            self.log.config(state="normal")
            self.log.insert("end", "".join(chunks))
            lines = int(self.log.index("end-1c").split(".")[0])
            if lines > 1500:
                self.log.delete("1.0", "%d.0" % (lines - 1200))
            self.log.see("end")
            self.log.config(state="disabled")
        self.root.after(250, self.drain_log)

    def quit(self):
        if mods.SESSION["phase"] in mods.ACTIVE:
            if not messagebox.askyesno("Modded session running",
                                       "A modded session is running. If you close the toolkit now, the original files are "
                                       "not put back when the game closes; you'll be asked to restore them next time "
                                       "you open the toolkit.\n\nClose anyway?", icon="warning"):
                return
        try:
            appwindow.close_all()
            for _, mod, *_ in TOOLS:
                mod.APP.stop()
        finally:
            self.root.destroy()
            os._exit(0)

    def run(self):
        self.root.mainloop()


def main():
    crashlog.install(VERSION, "launcher")
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("DivisionToolkit.Launcher")
        except Exception:
            pass
    Launcher().run()


if __name__ == "__main__":
    main()
