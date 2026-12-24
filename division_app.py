"""
Division Toolkit - the desktop app.

One standalone window (Qt) with an animated background, its own title bar and a sidebar.
Every tool opens inside this window: no browser, no tabs, no address bar. The tools run
inside this program on 127.0.0.1 as before; their pages are shown by the app's built-in
page engine, which keeps every tool and plugin working.

Run from source:  pythonw division_app.py      (needs: pip install PySide6)
Built program:    Division Toolkit.exe          (see "Build exe.bat")
The older launcher (launcher_gui.py, Tkinter + app windows) is still there as a fallback.
"""
import os
import queue
import re
import subprocess
import sys
import threading
import time
import webbrowser

from PySide6.QtCore import QObject, QPoint, QRect, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QFontDatabase, QIcon, QPainter, QPen, QCursor
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy,
                               QStackedWidget, QVBoxLayout, QWidget)

try:
    from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineSettings
    from PySide6.QtWebEngineWidgets import QWebEngineView
    HAVE_WEB = True
except Exception:          # the page engine is a separate package; fall back to app windows
    HAVE_WEB = False

from dtcore import reset
from dtcore.i18n import T, LANGS, lang
RESET_RESULT = reset.run_pending()      # a reset asked for last time runs first, before anything opens its files

from dtcore import settings, server, appwindow, mods, crashlog
from dtcore.theme import Background

import division_toolkit
import texture_viewer
import audio_browser
import map_reader
import setup_guide

VERSION = division_toolkit.VERSION
TOOLS = [("toolkit", division_toolkit), ("textures", texture_viewer), ("audio", audio_browser), ("maps", map_reader)]
SERVERS = dict(TOOLS)
# sidebar / home tiles: (id, server, page, glyph, title, description)
SECTIONS = [  # (id, sidebar title, line on Home)
    ("play", T("PLAY WITH MODS"), T("For players: install mods, dress your agent, look up loot and lore.")),
    ("make", T("MAKE MODS"), T("For modders: build texture packs, dig through the files, read crash reports.")),
]
ROWS = [  # (id, server, page, glyph, title, description, section)
    ("packs", "textures", "packs", "☰", T("Pack Manager"), T("Install mods from Nexus, turn them on, set the order, play modded"), "play"),
    ("outfits", "textures", "outfits", "✦", T("Outfit Studio"), T("Recolor zones and camo patterns on outfits, gear and weapons, saved as looks"), "play"),
    ("gear", "textures", "gear", "◇", T("Gear Visibility"), T("Hide backpack parts and the stowed weapon"), "play"),
    ("wardrobe", "textures", "wardrobe", "▤", T("Wardrobe"), T("Tick the outfit pieces you own, see where to get the rest"), "play"),
    ("loot", "textures", "loot", "◈", T("Loot Explorer"), T("Where every item drops: missions, named enemies, vendors, caches"), "play"),
    ("codex", "textures", "codex", "▥", T("Gear & Intel"), T("Gear sets, talents, phone recordings, ECHOs and loading tips"), "play"),
    ("models", "textures", "models", "◆", T("Model Viewer"), T("Weapons, wearables, agents and NPCs in 3D, export .glb for Blender"), "play"),
    ("anims", "textures", "anims", "↻", T("Animation Viewer"), T("Every move on your agent: walk, run, aim, shoot, reload, cover, vault, doors, pick-ups, emotes"), "play"),
    ("cut", "textures", "cut", "✂", T("E3 & Cut Content"), T("E3 leftovers, cut features and pieces you can't get, with what can go in the game"), "play"),
    ("studio", "textures", "studio", "✎", T("Texture Studio"), T("Make cosmetic texture packs, Play modded, session reports"), "make"),
    ("textures", "textures", "", "▧", T("Texture Viewer"), T("Every texture by category, full resolution, export .dds or .png"), "make"),
    ("toolkit", "toolkit", "", "▣", T("Toolkit"), T("Browse and extract files, gameplay numbers, realism patch, damage calculator"), "make"),
    ("workshop", "toolkit", "workshop", "⚒", T("Mod Workshop"), T("Plugins, recipes, formats, where-used, ideas for modders"), "make"),
    ("tracker", "textures", "tracker", "◉", T("Debug Tracker"), T("Live feed with plain-English notes, crash history, bug reports"), "make"),
    ("audio", "audio", "", "♪", T("Audio Browser"), T("Sound effects, music and voice lines in 9 languages"), "make"),
    ("maps", "maps", "", "⌗", T("Map Reader"), T("The game's own map, tiles and what is in them"), "make"),
]
ROW = {r[0]: r for r in ROWS}
ACCENT = "#F28C28"

QSS = """
* { font-family: "%(font)s"; color: #e6e8eb; }
QWidget#root { background: transparent; }
QLabel#brand1 { font: 700 15px "%(head)s"; letter-spacing: 2px; color: #e6e8eb; }
QLabel#brand2 { font: 700 15px "%(head)s"; letter-spacing: 2px; color: %(acc)s; }
QLabel#ver { color: #8b939c; font-size: 11px; }
QLabel#hud { color: rgba(242,140,40,0.75); font: 11px "%(mono)s"; letter-spacing: 1px; }
QPushButton#tb { background: transparent; border: 0; color: #aab2bb; font-size: 14px; min-width: 44px; min-height: 34px; }
QPushButton#tb:hover { background: rgba(255,255,255,0.08); color: white; }
QPushButton#tbClose:hover { background: #c4372f; color: white; }
QPushButton#tbClose { background: transparent; border: 0; color: #aab2bb; font-size: 14px; min-width: 44px; min-height: 34px; }
QFrame#side { background: rgba(10,12,15,0.78); border-right: 1px solid rgba(242,140,40,0.22); }
QPushButton#nav { text-align: left; padding: 9px 14px 9px 16px; border: 0; border-left: 3px solid transparent;
                  background: transparent; font-size: 13px; color: #c3cad2; }
QPushButton#nav:hover { background: rgba(242,140,40,0.08); color: white; }
QPushButton#nav[on="true"] { border-left: 3px solid %(acc)s; background: rgba(242,140,40,0.14); color: white; }
QPushButton#play { text-align: left; padding: 9px 14px 9px 16px; margin: 6px 14px 2px; border: 1px solid %(acc)s;
                   border-radius: 3px; background: rgba(242,140,40,0.16); color: white; font: 700 13px "%(head)s"; letter-spacing: 2px; }
QPushButton#play:hover { background: %(acc)s; color: #111; }
QPushButton#play:disabled { border-color: rgba(255,255,255,0.15); background: rgba(255,255,255,0.04); color: #8b939c; }
QPushButton#playv { text-align: left; padding: 5px 14px 5px 16px; margin: 0 14px 6px; border: 1px solid rgba(255,255,255,0.16);
                    border-radius: 3px; background: transparent; color: #c3cad2; font: 600 11px "%(head)s"; letter-spacing: 1.5px; }
QPushButton#playv:hover { border-color: %(acc)s; color: white; background: rgba(242,140,40,0.08); }
QPushButton#playv:disabled { border-color: rgba(255,255,255,0.08); color: #5d646c; }
QComboBox { background: rgba(255,255,255,0.06); border: 1px solid rgba(255,255,255,0.18); border-radius: 3px;
            padding: 5px 10px; color: #e6e8eb; min-width: 170px; }
QComboBox:hover { border-color: %(acc)s; }
QComboBox QAbstractItemView { background: #15181c; color: #e6e8eb; selection-background-color: %(acc)s; selection-color: #111; }
QLabel#navhead { color: #6f7883; font-size: 10px; letter-spacing: 1.5px; padding: 12px 18px 4px; }
QPushButton#navsec { text-align: left; color: #8b939c; font-size: 10px; letter-spacing: 1.5px; padding: 12px 18px 4px; border: 0;
                     background: transparent; }
QPushButton#navsec:hover { color: white; }
QLabel#secHead { color: %(acc)s; font: 600 12px "%(head)s"; letter-spacing: 2px; padding-top: 6px; }
QFrame#glass { background: rgba(14,17,21,0.62); border: 1px solid rgba(242,140,40,0.20); border-radius: 4px; }
QFrame#tile { background: rgba(14,17,21,0.58); border: 1px solid rgba(255,255,255,0.08); border-radius: 4px; }
QFrame#tile:hover { border: 1px solid rgba(242,140,40,0.75); background: rgba(30,24,16,0.80); }
QLabel#tileTitle { font: 600 15px "%(head)s"; }
QLabel#tileDesc { color: #9aa3ad; font-size: 12px; }
QLabel#h1 { font: 700 34px "%(head)s"; letter-spacing: 3px; }
QLabel#h1b { font: 700 34px "%(head)s"; letter-spacing: 3px; color: %(acc)s; }
QLabel#sub { color: #aeb6bf; font-size: 13px; }
QLabel#cardHead { color: %(acc)s; font: 600 11px "%(head)s"; letter-spacing: 2px; }
QLabel#dim { color: #8b939c; font-size: 12px; }
QPushButton#btn { background: rgba(255,255,255,0.06); border: 1px solid rgba(255,255,255,0.12); padding: 6px 14px; border-radius: 3px; }
QPushButton#btn:hover { border-color: %(acc)s; }
QPushButton#primary { background: %(acc)s; color: #111; border: 0; padding: 7px 16px; border-radius: 3px; font-weight: 700; }
QPushButton#primary:hover { background: #ffa64d; }
QLineEdit { background: rgba(0,0,0,0.45); border: 1px solid rgba(255,255,255,0.14); padding: 6px 8px; border-radius: 3px; }
QLineEdit:focus { border-color: %(acc)s; }
QFrame#pagebar { background: rgba(10,12,15,0.92); border-bottom: 1px solid rgba(242,140,40,0.22); }
QLabel#pageTitle { font: 600 14px "%(head)s"; letter-spacing: 1px; }
QFrame#status { background: rgba(8,9,11,0.88); border-top: 1px solid rgba(255,255,255,0.06); }
QLabel#statusText { color: #8b939c; font-size: 11px; }
QPlainTextEdit { background: rgba(0,0,0,0.55); border: 1px solid rgba(255,255,255,0.1); font: 12px "%(mono)s"; color: #c9d1d9; }
QScrollArea { background: transparent; border: 0; }
QScrollBar:vertical { background: transparent; width: 9px; }
QScrollBar::handle:vertical { background: rgba(255,255,255,0.18); border-radius: 4px; min-height: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
QCheckBox { spacing: 8px; }
QCheckBox::indicator { width: 13px; height: 13px; border: 1px solid rgba(255,255,255,0.35); background: rgba(0,0,0,0.4); border-radius: 2px; }
QCheckBox::indicator:checked { background: qradialgradient(cx:0.5, cy:0.5, radius:0.5, fx:0.5, fy:0.5, stop:0 %(acc)s, stop:0.55 %(acc)s, stop:0.62 rgba(0,0,0,0.4)); border-color: %(acc)s; }
QToolTip { background: #1a1d21; color: #e6e8eb; border: 1px solid %(acc)s; }
"""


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


class Bridge(QObject):
    """Server threads ask for pages; the UI thread opens them."""
    open = Signal(str, str)


# ---------------------------------------------------------------- in-app pages
if HAVE_WEB:
    class Page(QWebEnginePage):
        def __init__(self, profile, app, parent=None):
            super().__init__(profile, parent)
            self.app = app

        def acceptNavigationRequest(self, url, nav_type, is_main):
            if url.host() in ("127.0.0.1", "localhost") or url.scheme() in ("data", "blob", "about"):
                return True
            QDesktopServices.openUrl(url)          # GitHub, Nexus, docs: the normal browser
            return False

        def createWindow(self, wtype):
            # window.open / target=_blank: catch the URL, then open it as a page in the app
            tmp = QWebEnginePage(self.profile(), self)
            tmp.urlChanged.connect(lambda u, t=tmp: (self.app.route_url(u.toString()), t.deleteLater()))
            return tmp

        def javaScriptConsoleMessage(self, level, msg, line, src):
            if level == QWebEnginePage.JavaScriptConsoleMessageLevel.ErrorMessageLevel:
                print("page: %s (%s:%s)" % (msg, src.rsplit("/", 1)[-1], line))


def see_through(sa):
    """A scroll area over the animated background. Qt marks a scroll area's page as filling its own background,
    so the app stopped repainting what lies behind it and see-through tiles smeared into copies when it scrolled.
    Here the page and the viewport are see-through for real, and a scroll repaints the strip from the background up."""
    w = sa.widget()
    for x in (sa, sa.viewport(), w):
        if x is None:
            continue
        x.setAttribute(Qt.WA_TranslucentBackground, False)
        x.setAttribute(Qt.WA_NoSystemBackground, False)
        x.setAttribute(Qt.WA_OpaquePaintEvent, False)
        x.setAutoFillBackground(False)
    sa.setStyleSheet(sa.styleSheet() + " QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
    win = lambda: sa.window()
    sa.verticalScrollBar().valueChanged.connect(lambda _v: win().update(QRect(sa.viewport().mapTo(win(), QPoint(0, 0)), sa.viewport().size())))


class ToolPage(QWidget):
    """A tool shown inside the app: a thin bar (title, back, reload, open in browser) and the page."""

    def __init__(self, app, key, title, url):
        super().__init__()
        self.app, self.key, self.url = app, key, url
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        bar = QFrame(objectName="pagebar")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(14, 4, 10, 4)
        self.title = QLabel(title.upper(), objectName="pageTitle")
        bl.addWidget(self.title)
        bl.addStretch(1)
        for text, tip, fn in (("◀", "Back", self.back), ("⟳", "Reload", self.reload),
                              ("↗", T("Open in your browser"), lambda: QDesktopServices.openUrl(QUrl(self.view.url() if self.view else self.url)))):
            b = QPushButton(text, objectName="tb")
            b.setToolTip(tip)
            b.clicked.connect(fn)
            bl.addWidget(b)
        lay.addWidget(bar)
        self.lay = lay
        # the web view (a browser engine) is made only once you stay on the page for a moment, so clicking
        # quickly through the sidebar never starts a dozen pages loading at once
        self.view = None
        self.hold = QLabel(T("Opening…"), objectName="dim", alignment=Qt.AlignCenter)
        self.hold.setStyleSheet("background:#121417;")
        lay.addWidget(self.hold, 1)
        self.hidden_at = 0.0
        self.frozen = False

    def ensure(self):
        if self.view is not None:
            return
        self.view = QWebEngineView()
        self.view.setPage(Page(self.app.profile, self.app, self.view))
        self.view.page().setBackgroundColor(QColor(18, 20, 23))
        self.view.loadFinished.connect(self._loaded)
        self.view.setUrl(QUrl(self.url))
        self.lay.replaceWidget(self.hold, self.view)
        self.hold.deleteLater()
        self.hold = None

    def navigate(self, url):
        self.url = url
        if self.view is not None:
            self.view.setUrl(QUrl(url))

    def set_frozen(self, on):
        """A page left in the background stops its timers and drawing; it wakes up as it was."""
        if self.view is None or on == self.frozen or not hasattr(QWebEnginePage, "LifecycleState"):
            return
        try:
            st = QWebEnginePage.LifecycleState
            self.view.page().setLifecycleState(st.Frozen if on else st.Active)
            self.frozen = on
        except Exception:
            pass

    def _loaded(self, ok):
        if not ok:
            print("page did not load: %s" % self.view.url().toString())
        elif os.environ.get("DT_DEBUG"):
            self.view.page().runJavaScript("document.title + ' | ' + document.body.innerText.length",
                                           0, lambda r: print("page loaded: %s" % r))

    def back(self):
        if self.view:
            self.view.back()

    def reload(self):
        if self.view:
            self.view.reload()


class Tile(QFrame):
    def __init__(self, glyph, title, desc, fn):
        super().__init__(objectName="tile")
        self.fn = fn
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(98)
        g = QGridLayout(self)
        g.setContentsMargins(14, 12, 14, 12)
        ic = QLabel(glyph)
        ic.setStyleSheet("color:%s;font-size:26px;" % ACCENT)
        ic.setFixedWidth(38)
        g.addWidget(ic, 0, 0, 2, 1, Qt.AlignTop)
        t = QLabel(title, objectName="tileTitle")
        g.addWidget(t, 0, 1)
        self.state = QLabel("", objectName="dim")
        g.addWidget(self.state, 0, 2, Qt.AlignRight)
        d = QLabel(desc, objectName="tileDesc")
        d.setWordWrap(True)
        g.addWidget(d, 1, 1, 1, 2)
        g.setColumnStretch(1, 1)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.fn()


class TitleBar(QFrame):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.setFixedHeight(38)
        self.setStyleSheet("background: rgba(6,7,9,0.88); border-bottom: 1px solid rgba(242,140,40,0.35);")
        l = QHBoxLayout(self)
        l.setContentsMargins(14, 0, 0, 0)
        l.setSpacing(0)
        mark = Emblem(18)
        l.addWidget(mark)
        l.addSpacing(10)
        l.addWidget(QLabel("DIVISION", objectName="brand1"))
        l.addSpacing(6)
        l.addWidget(QLabel("TOOLKIT", objectName="brand2"))
        l.addSpacing(12)
        l.addWidget(QLabel("v%s" % VERSION, objectName="ver"))
        l.addStretch(1)
        self.info = QLabel("", objectName="hud")
        l.addWidget(self.info)
        l.addSpacing(10)
        for text, name, fn in (("—", "tb", win.showMinimized), ("▢", "tb", win.toggle_max), ("✕", "tbClose", win.close)):
            b = QPushButton(text, objectName=name)
            b.clicked.connect(fn)
            b.setFocusPolicy(Qt.NoFocus)
            l.addWidget(b)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self.win.windowHandle():
            self.win.windowHandle().startSystemMove()

    def mouseDoubleClickEvent(self, e):
        self.win.toggle_max()


class Emblem(QWidget):
    """A small original mark: a ring with an orange arc and a hexagon (not a game logo)."""

    def __init__(self, size):
        super().__init__()
        self.setFixedSize(size, size)

    def paintEvent(self, e):
        import math
        from PySide6.QtCore import QPointF, QRectF
        from PySide6.QtGui import QPolygonF
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        s = self.width()
        p.setPen(QPen(QColor(ACCENT), 2))
        p.drawArc(QRectF(1, 1, s - 2, s - 2), 30 * 16, 300 * 16)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(ACCENT))
        r = s * 0.22
        c = s / 2
        p.drawPolygon(QPolygonF([QPointF(c + r * math.cos(math.radians(60 * i + 30)), c + r * math.sin(math.radians(60 * i + 30))) for i in range(6)]))


# ---------------------------------------------------------------- main window
class ResetDialog(QDialog):
    """Reset: what goes, what stays, then a final yes."""

    def __init__(self, win):
        super().__init__(win)
        self.setWindowTitle(T("Reset the toolkit"))
        self.setMinimumWidth(560)
        self.setStyleSheet("QDialog { background: #121519; border: 1px solid rgba(242,140,40,0.5); }")
        l = QVBoxLayout(self)
        l.setContentsMargins(22, 18, 22, 18)
        l.setSpacing(10)
        t = QLabel(T("Reset the toolkit").upper(), objectName="cardHead")
        l.addWidget(t)
        intro = QLabel(T("Removes everything the toolkit saved on this computer: settings, caches, page data, downloaded "
                       "tools and reports. Then the app restarts and the setup guide runs again. "
                       "<b>The game's own files are never touched.</b>"), objectName="sub")
        intro.setWordWrap(True)
        l.addWidget(intro)
        self.cb = {}
        for key, text, on in (("output", T("Exported and extracted files in the output folder (copies of game files)"), True),
                              ("projects", T("My projects, saved looks and wardrobe checklist"), False),
                              ("packs", T("My texture packs"), False),
                              ("plugins", T("Plugins I added and my Workshop drafts"), False)):
            c = QCheckBox(text)
            c.setChecked(on)
            c.toggled.connect(self.refresh)
            l.addWidget(c)
            self.cb[key] = c
        self.info = QLabel("")
        self.info.setTextFormat(Qt.RichText)
        self.info.setWordWrap(True)
        self.info.setObjectName("dim")
        l.addWidget(self.info)
        row = QHBoxLayout()
        row.addStretch(1)
        b = QPushButton(T("Cancel"), objectName="btn")
        b.clicked.connect(self.reject)
        row.addWidget(b)
        self.go = QPushButton(T("Reset and restart"), objectName="primary")
        self.go.clicked.connect(self.confirm)
        row.addWidget(self.go)
        l.addLayout(row)
        self.refresh()

    def opts(self):
        return {k: c.isChecked() for k, c in self.cb.items()}

    def refresh(self):
        p = reset.plan(self.opts())
        if p["blocked"]:
            self.info.setText("<span style='color:#e5534b'>%s</span>" % T(p["blocked"]))
            self.go.setEnabled(False)
            return
        mb = p["bytes"] / 1048576.0
        txt = T("<b>Removed:</b> %d item(s), %.1f MB") % (len(p["items"]), mb)
        if p["kept"]:
            txt += T("<br><b>Kept:</b> ") + ", ".join(T(k) for k in p["kept"])
        self.info.setText(txt)
        self.go.setEnabled(True)

    def confirm(self):
        if QMessageBox.question(self, T("Reset the toolkit?"), T("This can't be undone. The app restarts right away.\n\n"
                                "Reset now?")) == QMessageBox.Yes:
            self.accept()


class MainWindow(QWidget):
    EDGE = 6

    def __init__(self):
        super().__init__()
        self.q = queue.Queue()
        sys.stdout = LogWriter(self.q, sys.__stdout__)
        sys.stderr = LogWriter(self.q, sys.__stderr__)
        self.setWindowTitle("Division Toolkit")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Window)
        self.setMinimumSize(1100, 660)
        self.resize(1280, 720)
        self.setMouseTracking(True)
        icon = os.path.join(settings.resource_dir(), "ui", "icon.png")
        if os.path.exists(icon):
            self.setWindowIcon(QIcon(icon))
        self.bridge = Bridge()
        self.bridge.open.connect(self.open_url)
        self.pages = {}            # key -> ToolPage
        self.nav = {}              # key -> nav button
        self.extra_nav = {}
        self.current = "home"
        self.setup_page = None
        self.game_up = False
        self.play_asked = 0
        self.profile = None
        if HAVE_WEB:
            path = os.path.join(settings.config_dir(), "appdata")
            self.profile = QWebEngineProfile("DivisionToolkit", self)
            self.profile.setPersistentStoragePath(path)
            self.profile.setCachePath(os.path.join(path, "cache"))
            self.profile.setHttpUserAgent(self.profile.httpUserAgent() + " DivisionToolkitApp/" + VERSION)
            self.profile.downloadRequested.connect(self.download)
            s = self.profile.settings()
            for attr in ("WebGLEnabled", "Accelerated2dCanvasEnabled", "JavascriptCanAccessClipboard", "LocalStorageEnabled"):
                if hasattr(QWebEngineSettings.WebAttribute, attr):
                    s.setAttribute(getattr(QWebEngineSettings.WebAttribute, attr), True)
        self.build()
        QTimer.singleShot(50, self.start_servers)
        threading.Thread(target=self.watch_game, daemon=True).start()
        self.tick_timer = QTimer(self)
        self.tick_timer.timeout.connect(self.tick)
        self.tick_timer.start(1000)
        self.log_timer = QTimer(self)
        self.log_timer.timeout.connect(self.drain_log)
        self.log_timer.start(250)

    # ------------------------------------------------------------ layout
    def build(self):
        self.bg = Background(self)
        self.bg.set_enabled(settings.load().get("theme_animation", True))
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.titlebar = TitleBar(self)
        root.addWidget(self.titlebar)
        body = QHBoxLayout()
        body.setSpacing(0)
        root.addLayout(body, 1)

        # sidebar
        side = QFrame(objectName="side")
        side.setFixedWidth(232)
        sl0 = QVBoxLayout(side)
        sl0.setContentsMargins(0, 10, 0, 10)
        sl0.setSpacing(1)
        navw = QWidget()
        navw.setAttribute(Qt.WA_TranslucentBackground)
        sl = QVBoxLayout(navw)               # the tool list scrolls when it is taller than the window
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(1)
        sc = QScrollArea()
        sc.setWidget(navw)
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        see_through(sc)
        sl0.addWidget(sc, 1)
        self.side = side
        self.add_nav(sl, "home", T("⌂   Home"))
        self.play_btn = QPushButton(T("▶   PLAY"), objectName="play")
        self.play_btn.setCursor(Qt.PointingHandCursor)
        self.play_btn.setToolTip(T("Start The Division through Steam"))
        self.play_btn.clicked.connect(self.play_game)
        sl.addWidget(self.play_btn)
        self.vanilla_btn = QPushButton(T("▷   PLAY VANILLA"), objectName="playv")
        self.vanilla_btn.setCursor(Qt.PointingHandCursor)
        self.vanilla_btn.setToolTip(T("Start the game with the original files only. Your mods stay installed in the "
                                      "toolkit and keep their on/off choices for next time."))
        self.vanilla_btn.clicked.connect(self.play_vanilla)
        sl.addWidget(self.vanilla_btn)
        collapsed = set(settings.load().get("nav_collapsed") or [])
        self.sec_boxes = {}
        for sec, stitle, _ in SECTIONS:
            hb = QPushButton("", objectName="navsec")
            hb.setCursor(Qt.PointingHandCursor)
            sl.addWidget(hb)
            box = QWidget()
            bl = QVBoxLayout(box)
            bl.setContentsMargins(0, 0, 0, 0)
            bl.setSpacing(1)
            for rid, _, _, glyph, title, _, rsec in ROWS:
                if rsec == sec:
                    self.add_nav(bl, rid, "%s   %s" % (glyph, title))
            sl.addWidget(box)
            self.sec_boxes[sec] = (hb, box, stitle)
            hb.clicked.connect(lambda _=False, k=sec: self.toggle_section(k))
            self.show_section(sec, sec not in collapsed)
        hb = QPushButton("", objectName="navsec")
        hb.setCursor(Qt.PointingHandCursor)
        sl.addWidget(hb)
        box = QWidget()
        self.addon_nav = QVBoxLayout(box)
        self.addon_nav.setContentsMargins(0, 0, 0, 0)
        self.addon_nav.setSpacing(1)
        sl.addWidget(box)
        self.sec_boxes["addons"] = (hb, box, T("ADD-ONS"))
        hb.clicked.connect(lambda _=False: self.toggle_section("addons"))
        self.show_section("addons", "addons" not in collapsed)
        hb.hide()
        self.extra_head = QLabel(T("OPEN PAGES"), objectName="navhead")
        self.extra_head.hide()
        sl.addWidget(self.extra_head)
        self.extra_box = QVBoxLayout()
        self.extra_box.setSpacing(1)
        sl.addLayout(self.extra_box)
        sl.addStretch(1)
        sl0.addWidget(QLabel(T("APP"), objectName="navhead"))
        self.add_nav(sl0, "settings", T("⚙   Settings"))
        self.add_nav(sl0, "log", T("≡   Log"))
        self.mods_label = QLabel("", objectName="dim")
        self.mods_label.setWordWrap(True)
        self.mods_label.setContentsMargins(18, 8, 12, 0)
        sl0.addWidget(self.mods_label)
        body.addWidget(side)

        self.stack = QStackedWidget()
        body.addWidget(self.stack, 1)
        self.home = self.build_home()
        self.settings_page = self.build_settings()
        self.log_page = self.build_log()
        for w in (self.home, self.settings_page, self.log_page):
            self.stack.addWidget(w)

        # status bar
        st = QFrame(objectName="status")
        stl = QHBoxLayout(st)
        stl.setContentsMargins(14, 4, 14, 4)
        self.status = QLabel(T("Starting…"), objectName="statusText")
        stl.addWidget(self.status, 1)
        self.status_right = QLabel(T("Runs on this computer only (127.0.0.1)"), objectName="statusText")
        stl.addWidget(self.status_right)
        root.addWidget(st)
        self.show_page("home")
        if setup_guide.needed():
            self.show_setup()

    def show_section(self, sec, on):
        hb, box, title = self.sec_boxes[sec]
        box.setVisible(on)
        hb.setText(("▾  " if on else "▸  ") + title)

    def toggle_section(self, sec):
        on = not self.sec_boxes[sec][1].isVisible()
        self.show_section(sec, on)
        c = set(settings.load().get("nav_collapsed") or [])
        (c.discard if on else c.add)(sec)
        settings.update(nav_collapsed=sorted(c))

    def add_nav(self, layout, key, text):
        b = QPushButton(text.replace("&", "&&"), objectName="nav")
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(lambda: self.goto(key))
        layout.addWidget(b)
        self.nav[key] = b
        return b

    def glass(self, title=None):
        f = QFrame(objectName="glass")
        l = QVBoxLayout(f)
        l.setContentsMargins(16, 14, 16, 14)
        l.setSpacing(8)
        if title:
            l.addWidget(QLabel(title.upper(), objectName="cardHead"))
        return f, l

    def build_home(self):
        page = QWidget()
        page.setAttribute(Qt.WA_TranslucentBackground)
        outer = QHBoxLayout(page)
        outer.setContentsMargins(34, 26, 28, 20)
        outer.setSpacing(22)
        leftw = QWidget()
        leftw.setAttribute(Qt.WA_TranslucentBackground)
        left = QVBoxLayout(leftw)            # the tiles scroll when there are more than fit
        left.setContentsMargins(0, 0, 8, 0)
        left.setSpacing(14)
        lsc = QScrollArea()
        lsc.setWidget(leftw)
        lsc.setWidgetResizable(True)
        lsc.setFrameShape(QFrame.NoFrame)
        lsc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        see_through(lsc)
        outer.addWidget(lsc, 7)
        hero = QHBoxLayout()
        hero.setSpacing(12)
        hero.addWidget(QLabel("DIVISION", objectName="h1"))
        hero.addWidget(QLabel("TOOLKIT", objectName="h1b"))
        hero.addStretch(1)
        left.addLayout(hero)
        left.addWidget(QLabel(T("Study, mod and explore The Division's files. Read-only, except cosmetic texture packs "
                              "during Play modded."), objectName="sub"))
        left.addSpacing(6)
        self.tiles = {}
        for sec, stitle, sdesc in SECTIONS:
            hl = QHBoxLayout()
            hl.addWidget(QLabel(stitle, objectName="secHead"))
            d = QLabel(sdesc, objectName="dim")
            hl.addWidget(d, 1)
            left.addLayout(hl)
            grid = QGridLayout()
            grid.setSpacing(10)
            rows = [r for r in ROWS if r[6] == sec]
            for i, (rid, _, _, glyph, title, desc, _) in enumerate(rows):
                t = Tile(glyph, title, desc, lambda r=rid: self.goto(r))
                grid.addWidget(t, i // 2, i % 2)
                self.tiles[rid] = t
            for c in range(2):
                grid.setColumnStretch(c, 1)
            left.addLayout(grid)
            left.addSpacing(4)
        hl = QHBoxLayout()
        self.addon_head = QLabel(T("ADD-ONS"), objectName="secHead")
        hl.addWidget(self.addon_head)
        self.addon_desc = QLabel(T("Tools from the plugins you switched on."), objectName="dim")
        hl.addWidget(self.addon_desc, 1)
        left.addLayout(hl)
        self.addon_grid = QGridLayout()
        self.addon_grid.setSpacing(10)
        for c in range(2):
            self.addon_grid.setColumnStretch(c, 1)
        left.addLayout(self.addon_grid)
        self.addon_head.hide()
        self.addon_desc.hide()
        left.addStretch(1)

        rightw = QWidget()
        right = QVBoxLayout(rightw)            # the right column scrolls too, so a short window never crushes its cards
        right.setContentsMargins(0, 0, 8, 0)
        right.setSpacing(14)
        rsc = QScrollArea()
        rsc.setWidget(rightw)
        rsc.setWidgetResizable(True)
        rsc.setFrameShape(QFrame.NoFrame)
        rsc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        see_through(rsc)
        outer.addWidget(rsc, 4)
        right.addSpacing(64)
        g, gl = self.glass(T("Game"))
        self.game_label = QLabel("", objectName="dim")
        self.game_label.setWordWrap(True)
        gl.addWidget(self.game_label)
        self.game_state = QLabel("")
        self.game_state.setWordWrap(True)
        gl.addWidget(self.game_state)
        row = QHBoxLayout()
        b = QPushButton(T("▶  Play"), objectName="primary")
        b.clicked.connect(self.play_game)
        row.addWidget(b)
        self.play_home = b
        b = QPushButton(T("Change folder…"), objectName="btn")
        b.clicked.connect(self.pick_game)
        row.addWidget(b)
        row.addStretch(1)
        gl.addLayout(row)
        right.addWidget(g)
        m, ml = self.glass(T("Cosmetic mods · experimental"))
        self.mods_home = QLabel("", objectName="dim")
        self.mods_home.setWordWrap(True)
        ml.addWidget(self.mods_home)
        row = QHBoxLayout()
        b = QPushButton(T("Pack Manager"), objectName="primary")
        b.clicked.connect(lambda: self.goto("packs"))
        row.addWidget(b)
        b = QPushButton(T("Texture Studio"), objectName="btn")
        b.clicked.connect(lambda: self.goto("studio"))
        row.addWidget(b)
        row.addStretch(1)
        ml.addLayout(row)
        right.addWidget(m)
        p, pl = self.glass(T("Plugins"))
        self.plug_box = QVBoxLayout()
        self.plug_box.setSpacing(4)
        pl.addLayout(self.plug_box)
        row = QHBoxLayout()
        b = QPushButton(T("Manage…"), objectName="btn")
        b.clicked.connect(lambda: self.open_url("guide", self.url_for("toolkit", "#plugins"), "Plugins"))
        row.addWidget(b)
        b = QPushButton(T("Plugins folder"), objectName="btn")
        b.clicked.connect(lambda: self.reveal(os.path.join(settings.config_dir(), "plugins")))
        row.addWidget(b)
        row.addStretch(1)
        pl.addLayout(row)
        note = QLabel(T("Plugins you add start switched off. Only switch on plugins you trust."), objectName="dim")
        note.setWordWrap(True)
        pl.addWidget(note)
        right.addWidget(p)
        right.addStretch(1)
        self.plug_sig = None
        return page

    def build_settings(self):
        page = QWidget()
        page.setAttribute(Qt.WA_TranslucentBackground)
        l = QVBoxLayout(page)
        l.setContentsMargins(34, 26, 34, 20)
        l.setSpacing(14)
        t = QLabel(T("SETTINGS"), objectName="h1")
        t.setStyleSheet("font-size:26px;")
        l.addWidget(t)
        f, fl = self.glass(T("Folders"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        self.game_edit = QLineEdit()
        self.out_edit = QLineEdit()
        for r, (lab, edit, pick, setter) in enumerate(((T("Game"), self.game_edit, self.pick_game, self.set_game),
                                                        (T("Output"), self.out_edit, self.pick_out, self.set_out))):
            grid.addWidget(QLabel(lab), r, 0)
            grid.addWidget(edit, r, 1)
            edit.returnPressed.connect(lambda e=edit, s=setter: s(e.text()))
            b = QPushButton(T("Browse…"), objectName="btn")
            b.clicked.connect(pick)
            grid.addWidget(b, r, 2)
        ob = QPushButton(T("Open output folder"), objectName="btn")
        ob.clicked.connect(lambda: self.reveal(self.out_edit.text().strip() or division_toolkit.APP.settings.get("out") or ""))
        grid.addWidget(ob, 1, 3)
        grid.setColumnStretch(1, 1)
        fl.addLayout(grid)
        fl.addWidget(QLabel(T("Exports from every tool go to the output folder."), objectName="dim"))
        l.addWidget(f)
        a, al = self.glass(T("Look"))
        self.anim_cb = QCheckBox(T("Animated background (snow, city, holographic rings)"))
        self.anim_cb.setChecked(settings.load().get("theme_animation", True))
        self.anim_cb.toggled.connect(self.set_anim)
        al.addWidget(self.anim_cb)
        self.lite_cb = QCheckBox(T("Lighter animation (15 frames per second, for older PCs and laptops)"))
        self.lite_cb.setChecked(settings.load().get("theme_lite", False))
        self.lite_cb.toggled.connect(self.set_lite)
        al.addWidget(self.lite_cb)
        l.addWidget(a)
        w, wl = self.glass(T("Pages"))
        msg = (T("Tools open inside this window.") if HAVE_WEB else
               T("The page engine (PySide6 WebEngine) is not installed, so tools open in their own app windows instead."))
        wl.addWidget(QLabel(msg, objectName="dim"))
        b = QPushButton(T("Clear the app's page data (cookies, storage, cache)"), objectName="btn")
        b.clicked.connect(self.clear_web)
        b.setEnabled(HAVE_WEB)
        row = QHBoxLayout()
        row.addWidget(b)
        row.addStretch(1)
        wl.addLayout(row)
        l.addWidget(w)
        lg, lgl = self.glass(T("Language"))
        row = QHBoxLayout()
        self.lang_box = QComboBox()
        for code, name in LANGS:
            self.lang_box.addItem(name, code)
        self.lang_box.setCurrentIndex([c for c, _ in LANGS].index(lang()))
        self.lang_box.currentIndexChanged.connect(lambda i: self.set_lang(self.lang_box.itemData(i)))
        row.addWidget(self.lang_box)
        row.addStretch(1)
        lgl.addLayout(row)
        lgl.addWidget(QLabel(T("The app restarts to switch language. Tool pages are translated too; a few longer notes stay in English."), objectName="dim"))
        l.addWidget(lg)
        r, rl = self.glass(T("Setup and reset"))
        rl.addWidget(QLabel(T("Run the first-launch guide again, or wipe everything the toolkit saved on this computer and "
                            "start fresh. The game's own files are never touched."), objectName="dim"))
        row = QHBoxLayout()
        b = QPushButton(T("Run setup again"), objectName="btn")
        b.clicked.connect(self.show_setup)
        row.addWidget(b)
        b = QPushButton(T("Reset the toolkit…"), objectName="btn")
        b.clicked.connect(self.ask_reset)
        row.addWidget(b)
        row.addStretch(1)
        rl.addLayout(row)
        l.addWidget(r)
        l.addStretch(1)
        scroll = QScrollArea()                 # Settings is taller than a 720p window: let it scroll
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setAttribute(Qt.WA_TranslucentBackground)
        scroll.viewport().setAutoFillBackground(False)
        scroll.setWidget(page)
        see_through(scroll)
        return scroll

    # ------------------------------------------------------------ setup guide, reset, play
    def show_setup(self):
        if self.setup_page is None:
            self.setup_page = setup_guide.SetupGuide(self, HAVE_WEB)
            self.setup_page.finished.connect(self.end_setup)
            self.stack.addWidget(self.setup_page)
        else:
            self.setup_page.go(0)
        self.side.hide()
        self.current = "setup"
        self.stack.setCurrentWidget(self.setup_page)
        self.bg.set_covered(None)
        self.update_fps()

    def end_setup(self):
        self.side.show()
        self.stack.removeWidget(self.setup_page)
        self.setup_page.deleteLater()
        self.setup_page = None
        print("Setup finished.")
        self.tick()
        self.show_page("home")

    def set_lang(self, code):
        if not code or code == lang():
            return
        settings.update(lang=code)
        print("Language: %s, restarting" % code)
        self.restart()

    def ask_reset(self):
        d = ResetDialog(self)
        if d.exec() != ResetDialog.Accepted:
            return
        try:
            plan = reset.schedule(d.opts())
        except Exception as ex:
            QMessageBox.warning(self, T("Reset the toolkit"), T(str(ex)))
            return
        print("Reset asked: %d item(s), restarting" % len(plan["items"]))
        self.restart()

    def restart(self):
        for _, mod in TOOLS:
            try:
                mod.APP.stop()
            except Exception:
                pass
        if getattr(sys, "frozen", False):
            args = [sys.executable]
        else:
            args = [sys.executable, os.path.abspath(sys.argv[0])]
        kw = {"cwd": settings.app_dir(), "close_fds": True}
        if os.name == "nt":
            kw["creationflags"] = 0x00000008 | 0x00000200      # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        else:
            kw["start_new_session"] = True
        subprocess.Popen(args, **kw)
        os._exit(0)

    def mods_on(self):
        """How many mod packs are switched on (what PLAY would use)."""
        try:
            return len(settings.load().get("mod_packs_enabled") or [])
        except Exception:
            return 0

    def play_game(self):
        """PLAY: with the switched-on mods (Play modded and its checklist), or plain when none are on."""
        if self.mods_on() and not self.game_up and mods.SESSION["phase"] not in mods.ACTIVE \
                and (settings.load().get("game") or ""):   # Texture Studio handles leftovers (Restore first)
            r = ROW["studio"]
            self.open_url("studio", self.url_for(r[1], "studio?play=1&t=%d" % int(time.time())), r[4])
            self.status.setText(T("Play modded: tick the checklist to start the game with your mods."))
            return
        self.play_vanilla()

    def play_vanilla(self):
        """PLAY VANILLA: the game's original files only. Mods stay in the toolkit, still switched on for next time."""
        game = settings.load().get("game") or ""
        if not game:
            QMessageBox.information(self, "Play", T("Pick your Division folder first (Home or Settings)."))
            return
        if mods.SESSION["phase"] in mods.ACTIVE:
            QMessageBox.information(self, "Play", T("A modded session is running. It started the game already; the "
                                    "original files go back when the game closes."))
            return
        if self.game_up:
            self.status.setText(T("The Division is already running."))
            return
        if mods.load_state().get("installed"):
            if QMessageBox.question(self, T("Cosmetic mods are still installed"),
                                    T("Texture mods from an earlier session are still installed, so the game would start "
                                    "with them.\n\nPut the original files back first, then start the game?")) != QMessageBox.Yes:
                return
            try:
                mods.restore()
                print("Play: original files restored first")
            except Exception as ex:
                QMessageBox.critical(self, T("Could not restore"), T("%s\n\nSteam's 'Verify integrity of game files' also "
                                     "restores the original files.") % ex)
                return
        low = game.replace("\\", "/").lower()
        if "ubisoft game launcher" in low and "steamapps" not in low:
            QMessageBox.information(self, "Play", T("This copy of the game belongs to Ubisoft Connect. Start it from "
                                    "Ubisoft Connect; the toolkit keeps running alongside it."))
            return
        try:
            mods.launch_steam()
        except Exception as ex:
            QMessageBox.warning(self, "Play", T("Steam could not be asked to start the game:\n%s\n\nStart it from "
                                "Steam instead.") % ex)
            return
        print("Play: asked Steam to start The Division (original files)")
        self.play_asked = time.time()
        self.status.setText(T("Asked Steam to start The Division…"))
        self.tick()

    def watch_game(self):
        """Background: is the game running? (tasklist takes a moment, so not on the window's thread.)"""
        while True:
            try:
                self.game_up = mods.game_running()
            except Exception:
                self.game_up = False
            time.sleep(3)

    def update_play(self):
        busy = mods.SESSION["phase"] in mods.ACTIVE
        if self.game_up:
            text, tip, on = T("●   IN GAME"), T("The Division is running"), False
        elif busy:
            text, tip, on = T("●   MODDED"), T("A modded session is running (Texture Studio)"), False
        elif time.time() - self.play_asked < 120:
            text, tip, on = T("…   STARTING"), T("Waiting for Steam to start the game"), False
        else:
            n = self.mods_on()
            tip = (T("Start The Division with your %d mod(s) on (Play modded)") % n) if n else T("Start The Division through Steam")
            text, on = T("▶   PLAY"), True
        if self.play_btn.toolTip() != tip:
            self.play_btn.setToolTip(tip)
        if self.play_btn.text() != text:
            self.play_btn.setText(text)
            self.play_btn.setEnabled(on)
            self.vanilla_btn.setEnabled(on)
            self.play_home.setEnabled(on)
            if self.game_up and self.play_asked:
                self.status.setText(T("The Division is running. Have fun out there, agent."))
                self.play_asked = 0

    def build_log(self):
        page = QWidget()
        l = QVBoxLayout(page)
        l.setContentsMargins(20, 16, 20, 16)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(3000)
        l.addWidget(self.log)
        return page

    # ------------------------------------------------------------ navigation
    def show_page(self, key):
        prev, self.current = self.current, key
        for k, b in list(self.nav.items()) + list(self.extra_nav.items()):
            want = "true" if k == key else "false"
            if b.property("on") != want:             # restyle only the buttons that change
                b.setProperty("on", want)
                b.style().unpolish(b)
                b.style().polish(b)
        if self.setup_page is not None and self.stack.currentWidget() is self.setup_page:
            return
        w = {"home": self.home, "settings": self.settings_page, "log": self.log_page}.get(key) or self.pages.get(key)
        old = self.pages.get(prev)
        if old is not None and prev != key:
            old.hidden_at = time.time()
        if key in self.pages:
            page = self.pages[key]
            page.hidden_at = 0.0
            page.set_frozen(False)
            if page.view is None:
                QTimer.singleShot(160, lambda: self.current == key and key in self.pages and self.pages[key].ensure())
        if w is not None:
            self.stack.setCurrentWidget(w)
        # a tool page covers the background: it holds still so the UI thread stays free
        covered = key in self.pages or key == "log"
        self.bg.set_covered(QRect(self.side.mapTo(self, QPoint(0, 0)), self.side.size()) if covered else None)
        if not covered:
            self.tick()                              # Home and Settings show fresh states right away
        self.update_fps()

    def goto(self, key):
        if key in ("home", "settings", "log"):
            return self.show_page(key)
        if key in self.pages:
            return self.show_page(key)
        r = ROW.get(key)
        if r:
            self.open_url(key, self.url_for(r[1], r[2]), r[4])

    def url_for(self, app_id, page=""):
        mod = SERVERS[app_id]
        port = mod.APP.port or mod.APP.start()
        return "http://127.0.0.1:%d/%s" % (port, page)

    def route_url(self, url):
        """A link or window.open from inside a page: open the matching tool or page in the app."""
        m = re.match(r"https?://127\.0\.0\.1:(\d+)/([^?#]*)", url)
        if not m:
            if url and not url.startswith("about:"):
                QDesktopServices.openUrl(QUrl(url))
            return
        port, path = int(m.group(1)), m.group(2)
        app_id = next((a for a, mod in TOOLS if mod.APP.port == port), None)
        key = None
        for rid, srv, pg, *_ in ROWS:
            if srv == app_id and pg and path.startswith(pg):
                key = rid
        if key is None and path.startswith("plugins/"):
            key = "plugin-" + path.split("/")[1]
        if key is None:
            key = app_id or "page"
        if key in self.pages:
            self.pages[key].navigate(url)
            return self.show_page(key)
        self.open_url(key, url)

    def open_url(self, key, url, title=None):
        """Open (or bring forward) a page in the app. Also the server's OPENER (via the bridge)."""
        if not HAVE_WEB:
            return appwindow.open_window(key, url)
        if key == "guide":
            key = "toolkit"
        if key in self.pages:
            page = self.pages[key]
            if url and url != page.url:
                page.navigate(url)
            return self.show_page(key)
        if not title:
            if key.startswith("plugin-"):
                info = division_toolkit.PLUGINS.plugins.get(key[7:]) or {}
                title = info.get("name") or key[7:]
            else:
                title = ROW[key][4] if key in ROW else appwindow.TITLES.get(key, key)
        page = ToolPage(self, key, title, url)
        self.pages[key] = page
        self.stack.addWidget(page)
        if key not in self.nav:
            b = QPushButton("◇   " + title.replace("&", "&&"), objectName="nav")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda: self.show_page(key))
            b.setContextMenuPolicy(Qt.CustomContextMenu)
            b.customContextMenuRequested.connect(lambda _p: self.close_page(key))
            b.setToolTip(T("Right-click to close"))
            self.extra_box.addWidget(b)
            self.extra_nav[key] = b
            self.extra_head.show()
        self.show_page(key)

    def close_page(self, key):
        page = self.pages.pop(key, None)
        if page:
            self.stack.removeWidget(page)
            page.deleteLater()
        b = self.extra_nav.pop(key, None)
        if b:
            b.deleteLater()
        self.extra_head.setVisible(bool(self.extra_nav))
        if self.current == key:
            self.show_page("home")

    def download(self, item):
        out = division_toolkit.APP.settings.get("out") or os.path.join(settings.app_dir(), "output")
        os.makedirs(out, exist_ok=True)
        name = item.downloadFileName() or "download"
        path, _ = QFileDialog.getSaveFileName(self, "Save", os.path.join(out, name))
        if not path:
            item.cancel()
            return
        item.setDownloadDirectory(os.path.dirname(path))
        item.setDownloadFileName(os.path.basename(path))
        item.accept()
        item.isFinishedChanged.connect(lambda: self.status.setText(T("Saved %s") % path))

    # ------------------------------------------------------------ window frame
    def toggle_max(self):
        self.showNormal() if self.isMaximized() else self.showMaximized()

    def resizeEvent(self, e):
        self.bg.setGeometry(self.rect())
        self.bg.lower()
        if self.bg.only_rect is not None:
            self.bg.set_covered(QRect(self.side.mapTo(self, QPoint(0, 0)), self.side.size()))
        super().resizeEvent(e)

    def _edges(self, pos):
        r, m = self.rect(), self.EDGE
        e = Qt.Edge(0)
        if pos.x() <= m:
            e |= Qt.LeftEdge
        if pos.x() >= r.width() - m:
            e |= Qt.RightEdge
        if pos.y() <= m:
            e |= Qt.TopEdge
        if pos.y() >= r.height() - m:
            e |= Qt.BottomEdge
        return e

    def mouseMoveEvent(self, e):
        ed = self._edges(e.position().toPoint())
        cur = {Qt.LeftEdge: Qt.SizeHorCursor, Qt.RightEdge: Qt.SizeHorCursor, Qt.TopEdge: Qt.SizeVerCursor,
               Qt.BottomEdge: Qt.SizeVerCursor}
        if ed in (Qt.LeftEdge | Qt.TopEdge, Qt.RightEdge | Qt.BottomEdge):
            self.setCursor(Qt.SizeFDiagCursor)
        elif ed in (Qt.RightEdge | Qt.TopEdge, Qt.LeftEdge | Qt.BottomEdge):
            self.setCursor(Qt.SizeBDiagCursor)
        elif ed in cur:
            self.setCursor(cur[ed])
        else:
            self.unsetCursor()

    def mousePressEvent(self, e):
        ed = self._edges(e.position().toPoint())
        if e.button() == Qt.LeftButton and ed and not self.isMaximized() and self.windowHandle():
            self.windowHandle().startSystemResize(ed)

    def paintEvent(self, e):
        # a thin orange frame around the window
        super().paintEvent(e)

    # ------------------------------------------------------------ settings actions
    def set_anim(self, on):
        settings.update(theme_animation=bool(on))
        self.bg.set_enabled(bool(on))
        self.update_fps()

    def set_lite(self, on):
        settings.update(theme_lite=bool(on))
        self.update_fps()

    def update_fps(self):
        lite = settings.load().get("theme_lite", False)
        covered = self.bg.only_rect is not None
        self.bg.set_fps(10 if covered else (15 if lite else 24))

    def clear_web(self):
        if self.profile and QMessageBox.question(self, T("Clear page data"), T("Clear the stored page data of the tools "
                                                 "(saved filters and drafts in the pages)?")) == QMessageBox.Yes:
            self.profile.clearHttpCache()
            self.profile.clearAllVisitedLinks()
            self.status.setText(T("Page cache cleared. Restart the app to clear stored page data completely."))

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
        d = QFileDialog.getExistingDirectory(self, T("Pick the Tom Clancy's The Division folder"),
                                             self.game_edit.text() or os.path.expanduser("~"))
        if d:
            self.set_game(d)

    def set_game(self, path):
        root = self.find_root(path) if path else None
        if not root:
            QMessageBox.warning(self, T("Division Toolkit"), T("That folder doesn't look like The Division.\n\nPick the folder "
                                "that contains the 'rogue' folder, for example:\n...\\steamapps\\common\\Tom Clancy's The Division"))
            return
        division_toolkit.APP.save_settings(game=root)
        print("Game folder set: %s" % root)
        self.preload_all()
        self.tick()

    def pick_out(self):
        d = QFileDialog.getExistingDirectory(self, T("Pick the output folder"), self.out_edit.text() or "")
        if d:
            self.set_out(d)

    def set_out(self, path):
        path = path.strip().strip('"')
        if not path:
            return
        try:
            reset.mark_output(path)
            os.makedirs(path, exist_ok=True)
        except OSError as ex:
            QMessageBox.warning(self, T("Division Toolkit"), T("Can't use that folder:\n%s") % ex)
            return
        division_toolkit.APP.save_settings(out=path)
        print("Output folder set: %s" % path)

    def reveal(self, path):
        if not path:
            return
        os.makedirs(path, exist_ok=True) if not os.path.splitext(path)[1] else None
        if os.name == "nt":
            os.startfile(path)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    # ------------------------------------------------------------ servers
    def start_servers(self):
        if settings.running_port("toolkit"):
            QMessageBox.information(self, T("Division Toolkit"), T("Division Toolkit is already running.\n\n"
                                    "Use the window that is already open, or close it first."))
            os._exit(0)
        server.OPENER = lambda key, url: (self.bridge.open.emit(key, url), "opened")[1]
        division_toolkit.share_plugins(texture_viewer.APP, audio_browser.APP, map_reader.APP)
        for app_id, mod in TOOLS:
            server.IN_PROCESS[app_id] = mod.APP.start
        print("Division Toolkit %s" % VERSION)
        for app_id, mod in TOOLS:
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
        self.tick()
        self.status.setText(T("Ready. Closing this window stops all tools."))
        if "--open" in sys.argv:
            k = sys.argv[sys.argv.index("--open") + 1] if sys.argv.index("--open") + 1 < len(sys.argv) else ""
            QTimer.singleShot(300, lambda: self.goto(k))
        QTimer.singleShot(600, self.check_mods_at_start)
        if RESET_RESULT:
            QTimer.singleShot(400, self.show_reset_result)
        QTimer.singleShot(1200, self.check_crashes_at_start)

    def show_reset_result(self):
        r = RESET_RESULT
        reset.take_result()
        msg = T("Removed %d item(s), %.1f MB.") % (len(r["removed"]), r["bytes"] / 1048576.0)
        if r["failed"]:
            msg += T("\n\nCould not remove:\n") + "\n".join(r["failed"][:8])
        print("Reset: " + msg.replace("\n", " "))
        QMessageBox.information(self, T("The toolkit was reset"), msg + T("\n\nThe setup guide will walk you through the start again."))

    def preload_all(self):
        for _, mod in TOOLS:
            fn = getattr(mod, "preload", None)
            if fn:
                threading.Thread(target=fn, daemon=True).start()

    def check_mods_at_start(self):
        try:
            left = mods.startup_check()
        except Exception as ex:
            print("mods: %s" % ex)
            return
        if not left:
            return
        if left["game_running"]:
            QMessageBox.warning(self, T("Cosmetic mods are installed"), T("Texture mods from an earlier session are still "
                                "installed and the game is running.\n\nClose the game, then press Restore original "
                                "files in the Texture Studio."))
            return
        if QMessageBox.question(self, T("Cosmetic mods are still installed"),
                                T("Texture mods from an earlier session (%s) are still installed, so starting the game "
                                "normally would load them.\n\nRestore the original files now?") % left["installed"]["time"]) \
                == QMessageBox.Yes:
            try:
                r = mods.restore()
                QMessageBox.information(self, "Restored", T("Original files restored.\n\n") + "\n".join(r.get("notes", [])[:6]))
            except Exception as ex:
                QMessageBox.critical(self, T("Could not restore"), T("%s\n\nSteam's 'Verify integrity of game files' also "
                                     "restores the original files.") % ex)

    def check_crashes_at_start(self):
        try:
            new = crashlog.unseen()
        except Exception:
            return
        if not new:
            return
        crashlog.mark_seen()
        if QMessageBox.question(self, T("The toolkit hit an error"),
                                T("The toolkit ran into %d error(s) since you last opened it. A report was saved for each "
                                "one (no game files, no personal data apart from folder names).\n\nOpen the reports "
                                "folder? Posting the newest one on GitHub helps get it fixed.") % len(new)) == QMessageBox.Yes:
            self.reveal(os.path.dirname(new[-1]))

    # ------------------------------------------------------------ status
    def tool_state(self, app_id, mod, game):
        if not mod.APP.port:
            return T("● stopped"), "#e5534b"
        if not game:
            return T("● needs game"), "#f2b46b"
        loaded = {"toolkit": lambda: division_toolkit.STATE.archive is not None,
                  "textures": lambda: texture_viewer.STATE.get("index") is not None,
                  "audio": lambda: audio_browser.STATE.get("index") is not None}.get(app_id)
        if loaded and not loaded():
            return T("● loading…"), "#f2b46b"
        return T("● ready"), "#4caf7d"

    def tick(self):
        self.ticks = getattr(self, "ticks", 0) + 1
        # pages left in the background for 20 s are frozen (no timers, no drawing) until you go back
        now = time.time()
        for k, pg in self.pages.items():
            if k != self.current and pg.hidden_at and now - pg.hidden_at > 20:
                pg.set_frozen(True)
        if self.current not in ("home", "settings", "setup") and self.ticks % 5:
            # a tool page is on top: Home's tiles and lists are hidden, refresh them only every 5 s
            try:
                self.mods_status()
                self.update_play()
            except Exception as ex:
                print("status: %s" % ex)
            return
        try:
            s = settings.load()
            game = s.get("game") or ""
            if not self.game_edit.hasFocus():
                self.game_edit.setText(game)
            if not self.out_edit.hasFocus():
                self.out_edit.setText(s.get("out") or "")
            a = division_toolkit.STATE.archive
            self.game_label.setText(game or T("No game folder yet"))
            if not game:
                self.game_state.setText(T("<span style='color:#f2b46b'>Pick your Division install folder to start.</span>"))
            elif a is not None and division_toolkit.STATE.game == game:
                self.game_state.setText(T("<span style='color:#4caf7d'>✓ Loaded: %s files in %d packages</span>")
                                        % (format(len(a.names), ","), len(a.sizes)))
            else:
                self.game_state.setText(T("<span style='color:#aeb6bf'>Loading the archive index… (about 10 seconds)</span>"))
            for rid, app_id, *_ in ROWS:
                text, color = self.tool_state(app_id, SERVERS[app_id], game)
                if rid in self.pages:
                    text, color = T("● open"), ACCENT
                self.tiles[rid].state.setText("<span style='color:%s'>%s</span>" % (color, text))
            self.mods_status()
            self.update_play()
            if self.ticks % 5 == 1 or self.plug_sig is None:
                self.refresh_plugins()              # scans the plugin folders: every 5 s is plenty
            t = time.time()
            self.titlebar.info.setText("NETWORK ONLINE   ·   40.7128 N  74.0060 W   ·   -12 °C SNOW   ·   SIGNAL %d%%   ·   GAME FILES %s" % (
                86 + int(6 * __import__("math").sin(t / 3)), "MODDED" if mods.load_state().get("installed") else "ORIGINAL"))
        except Exception as ex:
            print("status: %s" % ex)

    def mods_status(self):
        st = mods.load_state()
        phase = mods.SESSION["phase"]
        if phase in mods.ACTIVE:
            txt, col = {"installing": T("Installing mods…"), "waiting": T("Waiting for the game…"),
                        "running": T("Game running with mods"), "checking": T("Checking for crashes…"),
                        "restoring": T("Restoring…")}[phase], "#f2b46b"
        elif st.get("installed"):
            txt, col = T("⚠ Mods installed - restore in Texture Studio"), "#f2b46b"
        elif mods.SESSION.get("outcome") and mods.SESSION["outcome"] != "ok":
            txt, col = T("Last session: %s") % mods.diagnose.OUTCOMES.get(mods.SESSION["outcome"], mods.SESSION["outcome"]), "#f2b46b"
        else:
            txt, col = T("Game files: original"), "#8b939c"
        self.mods_label.setText("<span style='color:%s'>%s</span>" % (col, txt))
        self.mods_home.setText(T("<span style='color:%s'>%s</span><br>Character, gear and weapon textures only, solo PvE. "
                               "The original files are put back when the game closes.") % (col, txt))

    def refresh_plugins(self):
        pm = division_toolkit.PLUGINS
        try:
            pm.discover()
            items = pm.listing()
        except Exception as ex:
            print("plugins: %s" % ex)
            return
        sig = tuple((x["id"], x["enabled"], x["status"]) for x in items)
        if sig == self.plug_sig:
            return
        self.plug_sig = sig
        while self.plug_box.count():
            w = self.plug_box.takeAt(0).widget()
            if w:
                w.deleteLater()
        self.refresh_addons(items)
        for x in items[:8]:
            row = QWidget()
            row.setMinimumHeight(30)
            rl = QHBoxLayout(row)
            rl.setContentsMargins(0, 0, 0, 0)
            cb = QCheckBox(x["name"] + ("" if x["builtin"] else "  (added)"))
            cb.setChecked(bool(x["enabled"]))
            if x["status"] == "error":
                cb.setStyleSheet("color:#e5534b;")
            cb.toggled.connect(lambda on, p=x, c=cb: self.toggle_plugin(p, on, c))
            rl.addWidget(cb)
            rl.addStretch(1)
            if x["page"]:
                b = QPushButton(T("Open"), objectName="btn")
                b.setStyleSheet("padding:2px 10px;")
                b.clicked.connect(lambda _=False, p=x: self.open_url("plugin-" + p["id"], self.url_for("toolkit", "plugins/%s/" % p["id"]), p["name"]))
                rl.addWidget(b)
            self.plug_box.addWidget(row)
        if len(items) > 8:
            self.plug_box.addWidget(QLabel(T("+ %d more in Manage…") % (len(items) - 8), objectName="dim"))

    def refresh_addons(self, items):
        """Switched-on plugins with a page and a "tool" card get a sidebar row and a Home tile."""
        tools = [x for x in items if x.get("enabled") and x.get("page") and x.get("tool")]
        for lay in (self.addon_nav, self.addon_grid):
            while lay.count():
                w = lay.takeAt(0).widget()
                if w:
                    w.deleteLater()
        for k in [k for k in self.nav if k.startswith("plugin-")]:
            if k not in self.extra_nav:
                del self.nav[k]
        for i, x in enumerate(tools):
            key, t = "plugin-" + x["id"], x["tool"]
            url = self.url_for("toolkit", "plugins/%s/" % x["id"])
            go = (lambda _=False, k=key, u=url, n=t["title"]: self.open_url(k, u, n))
            b = QPushButton(("%s   %s" % (t["glyph"], t["title"])).replace("&", "&&"), objectName="nav")
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip(t["description"])
            b.clicked.connect(go)
            self.addon_nav.addWidget(b)
            if key in self.extra_nav:            # was opened before as a loose page: now it has a home here
                self.extra_nav.pop(key).deleteLater()
            self.nav[key] = b
            tile = Tile(t["glyph"], t["title"], t["description"] + ("" if x.get("builtin") else T("  (added)")), go)
            self.addon_grid.addWidget(tile, i // 2, i % 2)
        on = bool(tools)
        self.sec_boxes["addons"][0].setVisible(on)
        self.addon_head.setVisible(on)
        self.addon_desc.setVisible(on)

    def toggle_plugin(self, p, on, cb):
        if on and (p.get("warning") or not p["builtin"]):
            msg = p.get("warning") or (T("This plugin was added by you or downloaded. It runs with the same rights as the "
                                       "toolkit, so only switch it on if you trust where it came from."))
            if QMessageBox.question(self, T("Switch on %s?") % p["name"], msg + "\n\nSwitch it on?") != QMessageBox.Yes:
                cb.blockSignals(True)
                cb.setChecked(False)
                cb.blockSignals(False)
                return
        try:
            info = division_toolkit.PLUGINS.set_enabled(p["id"], on)
            if info.get("status") == "error":
                print("Plugin %s failed to load:\n%s" % (p["name"], info.get("error")))
                self.show_page("log")
            else:
                print("Plugin %s %s" % (p["name"], "on" if on else "off"))
        except Exception as ex:
            print("Plugin %s: %s" % (p["name"], ex))
        self.plug_sig = None

    def drain_log(self):
        chunks = []
        try:
            while True:
                chunks.append(self.q.get_nowait())
        except queue.Empty:
            pass
        if chunks:
            self.log.moveCursor(self.log.textCursor().MoveOperation.End)
            self.log.insertPlainText("".join(chunks))
            self.log.ensureCursorVisible()

    # ------------------------------------------------------------ closing
    def closeEvent(self, e):
        if mods.SESSION["phase"] in mods.ACTIVE:
            if QMessageBox.question(self, T("Modded session running"),
                                    T("A modded session is running. If you close the toolkit now, the original files are "
                                    "not put back when the game closes; you'll be asked to restore them next time you "
                                    "open the toolkit.\n\nClose anyway?")) != QMessageBox.Yes:
                e.ignore()
                return
        try:
            for _, mod in TOOLS:
                mod.APP.stop()
        finally:
            e.accept()
            os._exit(0)


def pick_fonts(app):
    fams = set(QFontDatabase.families())
    body = next((f for f in ("Segoe UI", "Inter", "Noto Sans", "DejaVu Sans") if f in fams), app.font().family())
    head = next((f for f in ("Bahnschrift SemiBold", "Bahnschrift", "Barlow Semi Condensed", "Roboto Condensed",
                             "DejaVu Sans Condensed", "Noto Sans") if f in fams), body)
    mono = next((f for f in ("Consolas", "Cascadia Mono", "DejaVu Sans Mono", "Noto Sans Mono") if f in fams), "monospace")
    return body, head, mono


def main():
    crashlog.install(VERSION, "app")
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("DivisionToolkit.App")
        except Exception:
            pass
    os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--ignore-gpu-blocklist")
    sys.setswitchinterval(0.002)      # the tools' servers share this process: hand the UI thread its turn sooner
    app = QApplication(sys.argv)
    app.setApplicationName("Division Toolkit")
    body, head, mono = pick_fonts(app)
    app.setStyleSheet(QSS % {"font": body, "head": head, "mono": mono, "acc": ACCENT})
    w = MainWindow()
    w.show()
    shot = os.environ.get("DT_SCREENSHOT")          # testing: save a picture of the window, then quit
    if shot:
        QTimer.singleShot(int(os.environ.get("DT_SCREENSHOT_DELAY", "15000")), lambda: (w.grab().save(shot), os._exit(0)))
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
