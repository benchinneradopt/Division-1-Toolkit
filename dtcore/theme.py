"""
Animated background for the Division Toolkit app (Qt).

Layers, back to front: night sky gradient, three parallax city skylines with lit windows,
drifting fog, falling snow (three depths), a faint hexagon grid with cells that light up,
holographic rings with readouts, a slow scan line and fine scan lines, a vignette.
Everything is drawn procedurally - no images, logos or fonts from the game.
"""
import math
import random

from PySide6.QtCore import QLineF, QPointF, QRectF, Qt, QTimer, QElapsedTimer
from PySide6.QtGui import (QColor, QConicalGradient, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QPolygonF,
                           QRadialGradient, QFont)
from PySide6.QtWidgets import QWidget

ORANGE = QColor(242, 140, 40)


def _skyline(w, h, seed, base, color, window_rate, lit):
    """One city layer: buildings with antennas, water towers and lit windows."""
    rnd = random.Random(seed)
    pm = QPixmap(w, h)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, False)
    x = 0
    while x < w:
        bw = rnd.randint(28, 90)
        bh = int(h * rnd.uniform(base * 0.45, base))
        top = h - bh
        p.fillRect(x, top, bw, bh, color)
        r = rnd.random()
        if r < 0.18:      # stepped top
            p.fillRect(x + bw // 4, top - bh // 10, bw // 2, bh // 10 + 1, color)
        elif r < 0.30:    # antenna
            p.fillRect(x + bw // 2, top - rnd.randint(12, 40), 2, 40, color)
        elif r < 0.38:    # water tower
            tx = x + rnd.randint(4, max(5, bw - 18))
            p.fillRect(tx, top - 14, 14, 10, color)
            p.fillRect(tx + 2, top - 4, 2, 4, color)
            p.fillRect(tx + 10, top - 4, 2, 4, color)
        # windows
        for wy in range(top + 6, h - 4, 7):
            for wx in range(x + 4, x + bw - 4, 6):
                if rnd.random() < window_rate:
                    c = QColor(lit) if rnd.random() < 0.8 else QColor(200, 210, 225, lit.alpha())
                    c.setAlpha(int(lit.alpha() * rnd.uniform(0.35, 1.0)))
                    p.fillRect(wx, wy, 2, 3, c)
        x += bw + rnd.randint(0, 6)
    p.end()
    return pm


def _hexgrid(w, h, size):
    pm = QPixmap(w, h)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    pen = QPen(QColor(242, 140, 40, 22))
    pen.setWidthF(1.0)
    p.setPen(pen)
    dx, dy = size * math.sqrt(3), size * 1.5
    row = 0
    y = 0.0
    while y < h + size:
        x = (dx / 2 if row % 2 else 0)
        while x < w + dx:
            p.drawPolygon(_hex(x, y, size))
            x += dx
        y += dy
        row += 1
    p.end()
    return pm


def _hex(cx, cy, s):
    return QPolygonF([QPointF(cx + s * math.cos(math.radians(60 * i + 30)), cy + s * math.sin(math.radians(60 * i + 30)))
                      for i in range(6)])


class Background(QWidget):
    """Paints the animated theme. Children are drawn on top of it."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_OpaquePaintEvent, True)
        self.t = QElapsedTimer()
        self.t.start()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.fps = 24
        self.enabled = True
        self.only_rect = None          # when a tool page covers the content, only repaint this rect
        self.still = None              # last full frame: shown (not animated) while a tool page covers the content
        self.rings_center = (0.80, 0.46)
        self.cache_size = None
        self.snow = []
        self.lit = []
        self.timer.start(int(1000 / self.fps))

    # ------------------------------------------------------------ control
    def set_enabled(self, on):
        self.enabled = on
        if on:
            self.timer.start(int(1000 / self.fps))
        else:
            self.timer.stop()
        self.update()

    def set_fps(self, fps):
        self.fps = fps
        if self.enabled:
            self.timer.start(int(1000 / fps))

    def _tick(self):
        if not self.isVisible() or self.window().isMinimized():
            return
        if self.only_rect is not None:
            return                     # covered by a tool page: hold still, keep the UI thread free
        self.update()

    def set_covered(self, rect):
        """rect: the part still visible (the sidebar) while a tool page is shown, or None."""
        if rect is not None and self.only_rect is None:
            self.still = None          # take a fresh still on the next paint
        self.only_rect = rect
        self.update()

    # ------------------------------------------------------------ caches
    def _build(self, w, h):
        self.cache_size = (w, h)
        W = w * 2
        self.layers = [
            (_skyline(W, int(h * 0.55), 11, 0.95, QColor(16, 20, 27), 0.05, QColor(255, 170, 90, 60)), 4.0, 0.62),
            (_skyline(W, int(h * 0.45), 23, 0.9, QColor(12, 15, 20), 0.07, QColor(255, 160, 70, 90)), 9.0, 0.70),
            (_skyline(W, int(h * 0.32), 37, 0.85, QColor(8, 10, 13), 0.09, QColor(255, 150, 60, 120)), 16.0, 0.80),
        ]
        self.hexes = _hexgrid(w + 80, h + 80, 26)
        over = QPixmap(w, h)               # scan lines + vignette in one layer
        over.fill(Qt.transparent)
        p = QPainter(over)
        for y in range(0, h, 3):
            p.fillRect(0, y, w, 1, QColor(0, 0, 0, 38))
        g = QRadialGradient(w * 0.5, h * 0.45, max(w, h) * 0.75)
        g.setColorAt(0.55, QColor(0, 0, 0, 0))
        g.setColorAt(1.0, QColor(0, 0, 0, 170))
        p.fillRect(0, 0, w, h, g)
        p.end()
        self.overlay = over
        sky = QPixmap(w, h)                # night sky + orange city glow
        p = QPainter(sky)
        g = QLinearGradient(0, 0, 0, h)
        g.setColorAt(0, QColor(9, 11, 15))
        g.setColorAt(0.55, QColor(15, 19, 25))
        g.setColorAt(1, QColor(22, 18, 15))
        p.fillRect(0, 0, w, h, g)
        glow = QRadialGradient(w * 0.62, h * 0.95, w * 0.6)
        glow.setColorAt(0, QColor(242, 140, 40, 46))
        glow.setColorAt(1, QColor(242, 140, 40, 0))
        p.fillRect(0, 0, w, h, glow)
        p.drawPixmap(-40, -40, self.hexes)        # the grid is still; lit cells animate on top
        p.end()
        self.sky = sky
        fog = QPixmap(800, 600)            # one fog bank, drawn three times
        fog.fill(Qt.transparent)
        p = QPainter(fog)
        fg = QRadialGradient(400, 300, 380)
        fg.setColorAt(0, QColor(150, 160, 170, 16))
        fg.setColorAt(1, QColor(150, 160, 170, 0))
        p.fillRect(0, 0, 800, 600, fg)
        p.end()
        self.fogbank = fog
        self.layer_fog = []
        for i, (pm, speed, top) in enumerate(self.layers):
            y = int(h - pm.height())
            f = QPixmap(w, h - y)
            f.fill(Qt.transparent)
            p = QPainter(f)
            gr = QLinearGradient(0, 0, 0, h - y)
            fa = 70 - i * 18
            gr.setColorAt(0, QColor(20, 24, 30, 0))
            gr.setColorAt(0.55, QColor(24, 28, 34, fa))
            gr.setColorAt(1, QColor(30, 32, 36, fa + 20))
            p.fillRect(0, 0, w, h - y, gr)
            p.end()
            self.layer_fog.append(f)
        rnd = random.Random(5)
        # snow: three depths, each drawn with a single call (round points of one size and alpha)
        self.snow = []
        for depth, n, size, speed, alpha in ((0, 140, 1.2, 18, 90), (1, 70, 2.0, 34, 150), (2, 24, 3.2, 60, 200)):
            pen = QPen(QColor(235, 240, 248, alpha), size * 2)
            pen.setCapStyle(Qt.RoundCap)
            flakes = [(rnd.uniform(0, w), rnd.uniform(0, h), speed * rnd.uniform(0.7, 1.3), rnd.uniform(0, 6.28), rnd.uniform(0.3, 1.0))
                      for _ in range(n)]
            self.snow.append((pen, flakes))
        cols, rows = int((w + 80) / (26 * math.sqrt(3))) + 1, int((h + 80) / 39) + 1
        self.lit = [(rnd.randrange(cols), rnd.randrange(rows), rnd.uniform(0, 8), rnd.uniform(3, 7)) for _ in range(26)]

    # ------------------------------------------------------------ paint
    def paintEvent(self, ev):
        w, h = self.width(), self.height()
        if w < 10 or h < 10:
            return
        if self.cache_size != (w, h):
            self._build(w, h)
        if self.only_rect is not None and self.still is not None and self.still.size() == self.size():
            p = QPainter(self)          # covered by a tool page: repaint the sidebar from the held frame
            p.drawPixmap(ev.rect(), self.still, ev.rect())
            p.end()
            return
        t = self.t.elapsed() / 1000.0 if self.enabled else 0.0
        if self.only_rect is not None:      # first paint while covered (or after a resize): hold this frame
            self.still = QPixmap(self.size())
            p = QPainter(self.still)
            self._frame(p, t, w, h)
            p.end()
            p = QPainter(self)
            p.drawPixmap(ev.rect(), self.still, ev.rect())
            p.end()
            return
        p = QPainter(self)
        self._frame(p, t, w, h)
        p.end()

    def _frame(self, p, t, w, h):
        p.drawPixmap(0, 0, self.sky)
        # lit hex cells
        ox, oy = 0, 0
        p.setRenderHint(QPainter.Antialiasing, True)
        dx, dy = 26 * math.sqrt(3), 39
        for c, r, ph, per in self.lit:
            a = max(0.0, math.sin((t + ph) / per * math.pi * 2))
            if a <= 0.02:
                continue
            cx = c * dx + (dx / 2 if r % 2 else 0) - 40 - ox
            cy = r * dy - 40 - oy
            p.setPen(QPen(QColor(242, 140, 40, int(90 * a)), 1.2))
            p.setBrush(QColor(242, 140, 40, int(18 * a)))
            p.drawPolygon(_hex(cx, cy, 26))
        p.setBrush(Qt.NoBrush)
        # city layers with fog between them
        p.setRenderHint(QPainter.Antialiasing, False)
        for i, (pm, speed, top) in enumerate(self.layers):
            x = -((t * speed) % (pm.width() / 2))
            y = int(h - pm.height())
            p.drawPixmap(int(x), y, pm)
            if x + pm.width() < w:
                p.drawPixmap(int(x + pm.width()), y, pm)
            p.drawPixmap(0, y, self.layer_fog[i])
        # drifting fog banks
        for k in range(3):
            fx = ((t * (6 + k * 3) + k * 400) % (w + 800)) - 400
            p.drawPixmap(int(fx - 400), int(h * (0.72 + 0.06 * k) - 300), self.fogbank)
        # holographic rings
        self._rings(p, t, w, h)
        # snow
        p.setRenderHint(QPainter.Antialiasing, True)
        sin, W, H = math.sin, w + 10, h + 10
        for pen, flakes in self.snow:
            p.setPen(pen)
            p.drawPoints(QPolygonF([QPointF((x0 + sin(t * 0.6 * sw + ph) * 14 * sw + t * 6 * sw) % W - 5, (y0 + t * sp) % H - 5)
                                    for x0, y0, sp, ph, sw in flakes]))
        p.setPen(Qt.NoPen)
        # scan lines and sweep
        sy = (t * 60) % (h + 200) - 100
        sweep = QLinearGradient(0, sy - 60, 0, sy + 4)
        sweep.setColorAt(0, QColor(242, 140, 40, 0))
        sweep.setColorAt(1, QColor(242, 140, 40, 22))
        p.fillRect(QRectF(0, sy - 60, w, 64), sweep)
        p.drawPixmap(0, 0, self.overlay)

    def _rings(self, p, t, w, h):
        cx, cy = w * self.rings_center[0], h * self.rings_center[1]
        R = min(w, h) * 0.30
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setBrush(Qt.NoBrush)

        def arcs(radius, width, alpha, segs, speed, gap):
            pen = QPen(QColor(242, 140, 40, alpha), width)
            pen.setCapStyle(Qt.FlatCap)
            p.setPen(pen)
            rect = QRectF(cx - radius, cy - radius, radius * 2, radius * 2)
            span = 360.0 / segs
            for i in range(segs):
                start = (t * speed + i * span) % 360
                p.drawArc(rect, int(start * 16), int((span - gap) * 16))

        arcs(R, 2.0, 70, 3, 9, 40)
        arcs(R * 0.86, 1.0, 50, 12, -14, 8)
        arcs(R * 0.74, 5.0, 38, 4, 22, 55)
        arcs(R * 1.12, 1.0, 34, 1, 0, 0)
        # tick marks
        p.setPen(QPen(QColor(242, 140, 40, 60), 1))
        r1, cos, sin, rad = R * 1.12, math.cos, math.sin, math.radians
        lines = []
        for i in range(72):                 # one call for all 72 tick marks
            a = rad(i * 5 - t * 4)
            r2 = r1 + (10 if i % 6 == 0 else 4)
            lines.append(QLineF(cx + r1 * cos(a), cy + r1 * sin(a), cx + r2 * cos(a), cy + r2 * sin(a)))
        p.drawLines(lines)
        # radar sweep: a soft wedge fading behind the leading edge
        a0 = (t * 40) % 360
        cg = QConicalGradient(cx, cy, -a0)
        cg.setColorAt(0.0, QColor(242, 140, 40, 70))
        cg.setColorAt(0.09, QColor(242, 140, 40, 0))
        cg.setColorAt(1.0, QColor(242, 140, 40, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(cg)
        p.drawEllipse(QPointF(cx, cy), R * 0.7, R * 0.7)
        p.setBrush(Qt.NoBrush)
        # blips
        for i in range(5):
            ang = math.radians(i * 71 + 13)
            rr = R * (0.25 + 0.09 * i)
            age = ((a0 - (i * 71 + 13)) % 360) / 360.0
            alpha = int(200 * max(0.0, 1 - age * 3))
            if alpha > 4:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(255, 180, 100, alpha))
                p.drawEllipse(QPointF(cx + rr * math.cos(ang), cy - rr * math.sin(ang)), 3, 3)
        p.setBrush(Qt.NoBrush)
        # centre
        p.setPen(QPen(QColor(242, 140, 40, 120), 1.5))
        p.drawEllipse(QPointF(cx, cy), 5, 5)
