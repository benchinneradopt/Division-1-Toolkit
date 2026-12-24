"""
First-run setup guide for the Division Toolkit app: three steps in the app's own window.

  1. Tools      what the toolkit needs, what is already there, and an Install button (with a
                question first) for anything optional that is missing. Nothing downloads by itself.
  2. Folders    the game folder (found automatically when possible, checked) and the output folder.
  3. All set    a short summary; Next opens the tools.

It shows the first time the app opens, after a Reset, and from Settings > Run setup again.
"""
import os
import sys
import threading

from PySide6.QtCore import Qt, Signal, QObject
from PySide6.QtWidgets import (QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
                               QPushButton, QStackedWidget, QVBoxLayout, QWidget)

from dtcore import settings, reset
from dtcore.i18n import T, LANGS, lang
from dtcore.audio import VGM_PAGE, VGM_ASSET

SETUP_VERSION = 1
OK, WARN, BAD, DIM = "#4caf7d", "#f2b46b", "#e5534b", "#8b939c"


def needed():
    return settings.load().get("setup_done") != SETUP_VERSION


def steam_path():
    """Steam's folder, if Steam is installed (only used to say whether the Play button can start the game)."""
    if os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
                p = winreg.QueryValueEx(k, "SteamPath")[0]
                return p if os.path.isdir(p) else None
        except OSError:
            return None
    for p in ("~/.steam/steam", "~/.local/share/Steam", "~/.var/app/com.valvesoftware.Steam/.local/share/Steam"):
        p = os.path.expanduser(p)
        if os.path.isdir(p):
            return p
    return None


class _Signals(QObject):
    progress = Signal(str)
    done = Signal(str, str)        # exe path, error


class SetupGuide(QWidget):
    finished = Signal()

    def __init__(self, win, have_web):
        super().__init__()
        self.win = win
        self.have_web = have_web
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.sig = _Signals()
        self.sig.progress.connect(lambda m: self.vgm_state.setText("<span style='color:%s'>%s</span>" % (WARN, m)))
        self.sig.done.connect(self._vgm_done)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(60, 34, 60, 26)
        outer.setSpacing(16)
        head = QHBoxLayout()
        head.setSpacing(12)
        head.addWidget(QLabel(T("WELCOME TO"), objectName="h1"))
        head.addWidget(QLabel("DIVISION TOOLKIT", objectName="h1b"))
        head.addStretch(1)
        head.addWidget(QLabel(T("Language"), objectName="dim"))
        self.lang_box = QComboBox()
        for code, name in LANGS:
            self.lang_box.addItem(name, code)
        self.lang_box.setCurrentIndex([c for c, _ in LANGS].index(lang()))
        self.lang_box.currentIndexChanged.connect(lambda i: self.win.set_lang(self.lang_box.itemData(i)))
        head.addWidget(self.lang_box)
        outer.addLayout(head)
        self.steps = QLabel("")
        self.steps.setTextFormat(Qt.RichText)
        outer.addWidget(self.steps)
        self.pages = QStackedWidget()
        self.pages.addWidget(self._tools_page())
        self.pages.addWidget(self._folders_page())
        self.pages.addWidget(self._done_page())
        outer.addWidget(self.pages, 1)
        nav = QHBoxLayout()
        self.back = QPushButton(T("Back"), objectName="btn")
        self.back.clicked.connect(lambda: self.go(self.pages.currentIndex() - 1))
        nav.addWidget(self.back)
        nav.addStretch(1)
        self.msg = QLabel("", objectName="dim")
        nav.addWidget(self.msg)
        self.next = QPushButton(T("Next"), objectName="primary")
        self.next.setMinimumWidth(130)
        self.next.clicked.connect(self._next)
        nav.addWidget(self.next)
        outer.addLayout(nav)
        self.go(0)

    # ------------------------------------------------------------------ helpers
    def card(self, title, text=None):
        f = QFrame(objectName="glass")
        l = QVBoxLayout(f)
        l.setContentsMargins(20, 16, 20, 16)
        l.setSpacing(10)
        l.addWidget(QLabel(title.upper(), objectName="cardHead"))
        if text:
            t = QLabel(text, objectName="sub")
            t.setWordWrap(True)
            l.addWidget(t)
        return f, l

    def go(self, i):
        i = max(0, min(2, i))
        self.pages.setCurrentIndex(i)
        names = [T("1  TOOLS"), T("2  FOLDERS"), T("3  ALL SET")]
        self.steps.setText("&nbsp;&nbsp;&nbsp;—&nbsp;&nbsp;&nbsp;".join(
            "<span style='color:%s;font-weight:%s;letter-spacing:2px'>%s</span>"
            % ("#F28C28" if k == i else ("#e6e8eb" if k < i else DIM), 700 if k == i else 400, n)
            for k, n in enumerate(names)))
        self.back.setVisible(i > 0)
        self.next.setText(T("Next") if i < 2 else T("Start using the toolkit"))
        self.msg.setText("")
        if i == 0:
            self.refresh_tools()
        elif i == 1:
            self.refresh_folders()
        else:
            self.fill_summary()

    def _next(self):
        i = self.pages.currentIndex()
        if i == 1 and not self.game_ok:
            if QMessageBox.question(self, T("No game folder yet"), T("The toolkit can't read anything until it knows where "
                                    "The Division is installed.\n\nGo on without it? You can set it later in Settings.")) \
                    != QMessageBox.Yes:
                return
        if i < 2:
            self.go(i + 1)
            return
        settings.update(setup_done=SETUP_VERSION)
        self.finished.emit()

    # ------------------------------------------------------------------ step 1: tools
    def _tools_page(self):
        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(0, 0, 0, 0)
        l.setSpacing(14)
        f, fl = self.card(T("What the toolkit needs"), T("Everything is checked on this computer. Nothing is downloaded "
                          "unless you press Install and say yes."))
        g = QGridLayout()
        g.setHorizontalSpacing(18)
        g.setVerticalSpacing(12)
        g.setColumnStretch(1, 1)
        self.tool_rows = {}
        rows = [("python", "Python", T("Runs the toolkit.")),
                ("web", T("Page engine"), T("Shows every tool inside this window.")),
                ("vgm", T("vgmstream (optional)"), T("Plays sounds and saves them as .wav in the Audio Browser. "
                                                "Free, from its official GitHub release.")),
                ("wwise", T("Wwise (optional)"), T("Needed only for Replace audio: turns your own sound files into the "
                                                   "game's audio format. Free from Audiokinetic (free account).")),
                ("blender", T("Blender (optional)"), T("Needed only to edit emotes: you change the poses in Blender, the "
                                                       "toolkit brings them back. Free and open source (blender.org or Steam).")),
                ("steam", "Steam", T("Lets the Play button start the game."))]
        for r, (key, name, desc) in enumerate(rows):
            n = QLabel(name)
            n.setStyleSheet("font-weight:600;")
            g.addWidget(n, r, 0, Qt.AlignTop)
            d = QLabel(desc, objectName="dim")
            d.setWordWrap(True)
            g.addWidget(d, r, 1, Qt.AlignTop)
            s = QLabel("")
            s.setTextFormat(Qt.RichText)
            g.addWidget(s, r, 2, Qt.AlignTop)
            self.tool_rows[key] = s
        self.vgm_state = self.tool_rows["vgm"]
        self.vgm_btn = QPushButton(T("Install…"), objectName="btn")
        self.vgm_btn.clicked.connect(self.install_vgm)
        g.addWidget(self.vgm_btn, 2, 3, Qt.AlignTop)
        wb = QHBoxLayout()
        wb.setSpacing(6)
        self.ww_btn = QPushButton(T("Install…"), objectName="btn")
        self.ww_btn.clicked.connect(self.install_wwise)
        self.ww_find = QPushButton(T("Locate…"), objectName="btn")
        self.ww_find.clicked.connect(self.locate_wwise)
        wb.addWidget(self.ww_btn)
        wb.addWidget(self.ww_find)
        g.addLayout(wb, 3, 3, Qt.AlignTop)
        bb = QHBoxLayout()
        bb.setSpacing(6)
        self.bl_btn = QPushButton(T("Install…"), objectName="btn")
        self.bl_btn.clicked.connect(self.install_blender)
        self.bl_find = QPushButton(T("Locate…"), objectName="btn")
        self.bl_find.clicked.connect(self.locate_blender)
        bb.addWidget(self.bl_btn)
        bb.addWidget(self.bl_find)
        g.addLayout(bb, 4, 3, Qt.AlignTop)
        fl.addLayout(g)
        l.addWidget(f)
        l.addStretch(1)
        return w

    def vgm(self):
        import audio_browser
        return audio_browser.vgm()

    def refresh_tools(self):
        R = self.tool_rows
        if getattr(sys, "frozen", False):
            R["python"].setText(T("<span style='color:%s'>✓ built into the program</span>") % OK)
        else:
            v = sys.version_info
            ok = v >= (3, 10)
            R["python"].setText(T("<span style='color:%s'>%s Python %d.%d.%d</span>") % (OK if ok else WARN, "✓" if ok else "⚠",
                                v.major, v.minor, v.micro) + ("" if ok else T("<br><span style='color:%s'>3.10 or newer "
                                                                  "recommended</span>") % DIM))
        R["web"].setText(T("<span style='color:%s'>✓ ready</span>") % OK if self.have_web else
                         T("<span style='color:%s'>⚠ missing: tools open in their own windows</span>") % WARN)
        exe = self.vgm()
        if exe:
            R["vgm"].setText(T("<span style='color:%s'>✓ installed</span>") % OK)
            self.vgm_btn.hide()
        else:
            R["vgm"].setText(T("<span style='color:%s'>not installed</span>") % DIM)
            self.vgm_btn.show()
        ww = self.wwise()
        R["wwise"].setText(T("<span style='color:%s'>✓ installed</span>") % OK if ww else
                           T("<span style='color:%s'>not installed</span>") % DIM)
        self.ww_btn.setVisible(not ww)
        self.ww_find.setVisible(not ww)
        bl = self.blender()
        R["blender"].setText(T("<span style='color:%s'>✓ installed</span>") % OK if bl else
                             T("<span style='color:%s'>not installed</span>") % DIM)
        self.bl_btn.setVisible(not bl)
        self.bl_find.setVisible(not bl)
        game = settings.load().get("game") or settings.find_game() or ""
        sp = steam_path()
        if sp or "steamapps" in game.lower():
            R["steam"].setText(T("<span style='color:%s'>✓ found</span>") % OK)
        elif "ubisoft" in game.lower():
            R["steam"].setText(T("<span style='color:%s'>Ubisoft Connect copy: start the game there</span>") % DIM)
        else:
            R["steam"].setText(T("<span style='color:%s'>not found</span>") % DIM)

    def install_vgm(self):
        import audio_browser
        dest = audio_browser.tools_dir()
        if QMessageBox.question(self, T("Install vgmstream?"),
                                T("Download vgmstream (%s, about 10 MB) from its official GitHub release:\n%s\n\n"
                                "It is unpacked into:\n%s\n\nInstall it now?") % (VGM_ASSET, VGM_PAGE, dest)) != QMessageBox.Yes:
            return
        self.vgm_btn.setEnabled(False)

        def work():
            from dtcore.audio import download_vgmstream
            try:
                exe = download_vgmstream(dest, self.sig.progress.emit)
                self.sig.done.emit(exe, "")
            except Exception as ex:
                self.sig.done.emit("", str(ex))
        threading.Thread(target=work, daemon=True).start()

    def wwise(self):
        from dtcore import wwise
        return wwise.find_wwise(settings.load().get("wwise"))

    def install_wwise(self):
        from dtcore import wwise
        if QMessageBox.question(self, T("Install Wwise?"),
                                T("Replace audio needs Wwise, Audiokinetic's free audio tool: it is the only program that "
                                  "can make the game's sound format.\n\nAudiokinetic hands it out through their launcher "
                                  "with a free account, so the toolkit can't download it for you. Open their download "
                                  "page now?\n%s\n\nIn the launcher, install any recent Wwise version with the Authoring "
                                  "tools for Windows. The toolkit finds it on its own afterwards.") % wwise.WWISE_PAGE) != QMessageBox.Yes:
            return
        import webbrowser
        webbrowser.open(wwise.WWISE_PAGE)
        self.tool_rows["wwise"].setText(T("<span style='color:%s'>download page opened: install it, then come back "
                                          "(this updates on its own)</span>") % DIM)
        self._ww_wait = 0
        self._ww_poll()

    def _ww_poll(self):
        from PySide6.QtCore import QTimer
        if self.wwise():
            self.refresh_tools()
            return
        self._ww_wait += 1
        if self._ww_wait < 360:            # look again every 5 s for half an hour
            QTimer.singleShot(5000, self._ww_poll)

    def locate_wwise(self):
        from dtcore import wwise
        start = os.environ.get("ProgramFiles(x86)") or os.environ.get("ProgramFiles") or ""
        p, _ = QFileDialog.getOpenFileName(self, T("Pick WwiseConsole.exe"), start, "WwiseConsole (WwiseConsole*);;*")
        if not p:
            return
        try:
            exe = wwise.check_console(p)
        except Exception as ex:
            QMessageBox.warning(self, T("Not WwiseConsole"), str(ex))
            return
        settings.update(wwise=exe)
        self.refresh_tools()

    def blender(self):
        from dtcore import blender
        return blender.find(settings.load().get("blender"))

    def install_blender(self):
        from dtcore import blender
        if QMessageBox.question(self, T("Install Blender?"),
                                T("Editing emotes needs Blender: the toolkit doesn't edit animations itself. You change the "
                                  "poses in Blender, then the toolkit checks your edit and brings it into the game.\n\n"
                                  "Blender is free and open source. Install it yourself from blender.org (or Steam); the "
                                  "toolkit doesn't download it. Open the download page now?\n%s\n\nThe toolkit finds "
                                  "Blender on its own once it is installed.") % blender.PAGE) != QMessageBox.Yes:
            return
        import webbrowser
        webbrowser.open(blender.PAGE)
        self.tool_rows["blender"].setText(T("<span style='color:%s'>download page opened: install it, then come back "
                                            "(this updates on its own)</span>") % DIM)
        self._bl_wait = 0
        self._bl_poll()

    def _bl_poll(self):
        from PySide6.QtCore import QTimer
        if self.blender():
            self.refresh_tools()
            return
        self._bl_wait += 1
        if self._bl_wait < 360:
            QTimer.singleShot(5000, self._bl_poll)

    def locate_blender(self):
        from dtcore import blender
        start = os.environ.get("ProgramFiles") or ""
        p, _ = QFileDialog.getOpenFileName(self, T("Pick blender.exe"), start, "Blender (blender*);;*")
        if not p:
            return
        try:
            exe = blender.check(p)
        except Exception as ex:
            QMessageBox.warning(self, T("Not Blender"), str(ex))
            return
        settings.update(blender=exe)
        self.refresh_tools()

    def _vgm_done(self, exe, err):
        self.vgm_btn.setEnabled(True)
        if err:
            self.vgm_state.setText(T("<span style='color:%s'>✗ %s</span>") % (BAD, err))
            return
        import audio_browser
        audio_browser.APP.save_settings(vgmstream=exe)
        print("vgmstream installed: %s" % exe)
        self.refresh_tools()

    # ------------------------------------------------------------------ step 2: folders
    def _folders_page(self):
        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(0, 0, 0, 0)
        l.setSpacing(14)
        f, fl = self.card(T("Your game"), T("The folder Tom Clancy's The Division is installed in (the one with the "
                          "'rogue' folder). The toolkit only reads it."))
        row = QHBoxLayout()
        self.game_edit = QLineEdit()
        self.game_edit.editingFinished.connect(lambda: self.check_game(self.game_edit.text()))
        row.addWidget(self.game_edit, 1)
        b = QPushButton(T("Browse…"), objectName="btn")
        b.clicked.connect(self.browse_game)
        row.addWidget(b)
        fl.addLayout(row)
        self.game_note = QLabel("")
        self.game_note.setTextFormat(Qt.RichText)
        fl.addWidget(self.game_note)
        l.addWidget(f)
        f, fl = self.card(T("Output folder"), T("Where exports from every tool go: extracted files, textures, sounds, "
                          "screenshots. A new, empty folder is best: Reset can then clear it for you."))
        row = QHBoxLayout()
        self.out_edit = QLineEdit()
        row.addWidget(self.out_edit, 1)
        b = QPushButton(T("Browse…"), objectName="btn")
        b.clicked.connect(self.browse_out)
        row.addWidget(b)
        fl.addLayout(row)
        l.addWidget(f)
        l.addStretch(1)
        self.game_ok = False
        return w

    def refresh_folders(self):
        s = settings.load()
        game = s.get("game") or ""
        auto = False
        if not game:
            game = settings.find_game() or ""
            auto = bool(game)
        self.game_edit.setText(game)
        self.out_edit.setText(s.get("out") or os.path.join(settings.app_dir(), "output"))
        self.check_game(game, auto)

    def check_game(self, path, auto=False):
        root = self.win.find_root(path) if path.strip() else None
        self.game_ok = bool(root)
        if root:
            if root != path:
                self.game_edit.setText(root)
            self.game_note.setText(T("<span style='color:%s'>✓ %s</span>") % (OK, T("Found it automatically.") if auto
                                                                           else T("This is The Division.")))
        elif path.strip():
            self.game_note.setText(T("<span style='color:%s'>✗ That folder doesn't look like The Division. Pick the "
                                   "folder that contains 'rogue'.</span>") % BAD)
        else:
            self.game_note.setText(T("<span style='color:%s'>Not found automatically. Press Browse and pick it, for "
                                   "example ...\\steamapps\\common\\Tom Clancy's The Division</span>") % WARN)

    def browse_game(self):
        d = QFileDialog.getExistingDirectory(self, T("Pick the Tom Clancy's The Division folder"),
                                             self.game_edit.text() or os.path.expanduser("~"))
        if d:
            self.game_edit.setText(d)
            self.check_game(d)

    def browse_out(self):
        d = QFileDialog.getExistingDirectory(self, T("Pick the output folder"), self.out_edit.text() or "")
        if d:
            self.out_edit.setText(d)

    def save_folders(self):
        out = self.out_edit.text().strip().strip('"')
        if out:
            reset.mark_output(out)
            self.win.set_out(out)
        if self.game_ok:
            g = self.game_edit.text().strip()
            if g != (settings.load().get("game") or ""):
                self.win.set_game(g)

    # ------------------------------------------------------------------ step 3: all set
    def _done_page(self):
        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(0, 0, 0, 0)
        l.setSpacing(14)
        f, fl = self.card(T("All set"))
        self.summary = QLabel("")
        self.summary.setTextFormat(Qt.RichText)
        self.summary.setWordWrap(True)
        fl.addWidget(self.summary)
        l.addWidget(f)
        f, fl = self.card(T("Good to know"))
        for t in (T("Everything is read-only: the toolkit looks at the game's files and never changes them."),
                  T("The one exception is Play modded in the Texture Studio (experimental): cosmetic texture packs for "
                  "solo PvE, with the original files put back when the game closes."),
                  T("Press Play in the sidebar to start the game through Steam."),
                  T("Run this guide again, or reset the toolkit, from Settings.")):
            q = QLabel("■  " + t, objectName="sub")
            q.setWordWrap(True)
            fl.addWidget(q)
        l.addWidget(f)
        l.addStretch(1)
        return w

    def fill_summary(self):
        self.save_folders()
        s = settings.load()
        game, out = s.get("game"), s.get("out")
        lines = [("✓", OK, T("Game: ") + game) if game else ("⚠", WARN, T("Game: not set yet (Settings)")),
                 ("✓", OK, T("Output: ") + (out or "")),
                 ("✓", OK, T("Audio playback: vgmstream installed")) if self.vgm() else
                 ("–", DIM, T("Audio playback: skipped (install it later from the Audio Browser)")),
                 ("✓", OK, T("Replace audio: Wwise installed")) if self.wwise() else
                 ("–", DIM, T("Replace audio: skipped (Wwise is optional; the Audio Browser asks for it when you need it)")),
                 ("✓", OK, T("Edit emotes: Blender installed")) if self.blender() else
                 ("–", DIM, T("Edit emotes: skipped (Blender is optional; the Animation Viewer asks for it when you need it)"))]
        self.summary.setText("<br>".join("<span style='color:%s'>%s</span>&nbsp;&nbsp;%s" % (c, m, t.replace("&", "&amp;"))
                                         for m, c, t in lines))
