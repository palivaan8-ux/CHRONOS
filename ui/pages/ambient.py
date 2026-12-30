"""Ambient Clock: six painted worlds, a breathing pacer and a sleep timer."""
from __future__ import annotations

import math
from datetime import datetime

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QFrame, QHBoxLayout, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from services.ambient_service import SCENES, SOUNDS, TIMER_CHOICES
from services.focus_service import format_remaining
from services.sound_service import AMBIENT_FILES
from ..theme import display_font, motion_enabled
from ..widgets import PageScroll, ToggleSwitch, card, divider, eyebrow, label, page_header, repolish


def _a(color: QColor | str, alpha: int) -> QColor:
    c = QColor(color)
    c.setAlpha(max(0, min(255, int(alpha))))
    return c


class AmbientScene(QWidget):
    """A self-contained generative landscape painted with QPainter."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.scene = "Aurora Veil"
        self.breathe = False
        self.now = datetime.now().astimezone()
        self.phase = 0.0
        self._height_hint = 500
        self.setMinimumHeight(430)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setAccessibleName("Ambient clock scene with live time")
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, False)
        self.setToolTip("Ambient clock")

    def set_state(self, scene: str, breathe: bool) -> None:
        if scene in SCENES:
            self.scene = scene
        self.breathe = bool(breathe)
        self.update()

    def advance(self, dt: float, now: datetime) -> None:
        self.phase = (self.phase + max(0.0, min(float(dt), 0.25))) % 3600.0
        self.now = now
        self.update()

    # ------------------------------------------------------------------ helpers
    def _stars(self, p: QPainter, w: float, h: float, count: int, seed: int = 0) -> None:
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(count):
            x = (i * 197.3 + seed * 53.1) % w
            y = (i * 83.7 + seed * 17.9 + (i * i) % 47) % (h * 0.72)
            twinkle = 0.55 + 0.45 * math.sin(self.phase * (0.4 + (i % 5) * 0.11) + i * 1.7)
            p.setBrush(QColor(222, 236, 255, int((60 + (i % 6) * 24) * twinkle)))
            r = 0.6 + (i % 4) * 0.36
            p.drawEllipse(QPointF(x, y), r, r)
            if i % 23 == 0:
                p.setPen(QPen(QColor(210, 230, 255, 90), 0.8))
                p.drawLine(QPointF(x - 3.5, y), QPointF(x + 3.5, y))
                p.drawLine(QPointF(x, y - 3.5), QPointF(x, y + 3.5))
                p.setPen(Qt.PenStyle.NoPen)

    @staticmethod
    def _pine(p: QPainter, x: float, base: float, height: float, color: QColor, width: float) -> None:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        for tier in range(4):
            t = tier / 4.0
            ty = base - height * (0.18 + t * 0.85)
            half = width * (0.24 + t * 0.42)
            tip_y = ty - height * 0.34
            path = QPainterPath()
            path.moveTo(x, tip_y)
            path.lineTo(x + half, ty + height * 0.07)
            path.lineTo(x - half, ty + height * 0.07)
            path.closeSubpath()
            p.drawPath(path)
        p.setPen(QPen(color, max(2.0, width * 0.07), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(x, base - height * 0.18), QPointF(x, base))

    @staticmethod
    def _glow_dot(p: QPainter, x: float, y: float, radius: float, color: QColor, alpha: int = 230) -> None:
        glow = QRadialGradient(QPointF(x, y), radius * 4.2)
        glow.setColorAt(0.0, _a(color, alpha))
        glow.setColorAt(0.25, _a(color, int(alpha * 0.55)))
        glow.setColorAt(1.0, _a(color, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(glow)
        p.drawEllipse(QPointF(x, y), radius * 4.2, radius * 4.2)
        p.setBrush(QColor(255, 255, 245, min(255, alpha + 20)))
        p.drawEllipse(QPointF(x, y), radius, radius)

    # -------------------------------------------------------------------- paint
    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        w, h = float(self.width()), float(self.height())
        if w < 30 or h < 30:
            return
        rect = QRectF(0, 0, w, h)
        clip = QPainterPath()
        clip.addRoundedRect(rect, 24, 24)
        p.setClipPath(clip)

        scene = self.scene
        if scene == "Aurora Veil":
            self._paint_aurora(p, w, h)
        elif scene == "Rain Room":
            self._paint_rain(p, w, h)
        elif scene == "Ocean Drift":
            self._paint_ocean(p, w, h)
        elif scene == "Ember Dusk":
            self._paint_ember(p, w, h)
        elif scene == "Forest Mist":
            self._paint_forest(p, w, h)
        else:
            self._paint_space(p, w, h)

        # readability scrims
        top = QLinearGradient(0, 0, 0, h * 0.28)
        top.setColorAt(0.0, QColor(3, 7, 18, 128))
        top.setColorAt(1.0, QColor(3, 7, 18, 0))
        p.fillRect(QRectF(0, 0, w, h * 0.28), top)
        bottom = QLinearGradient(0, h * 0.55, 0, h)
        bottom.setColorAt(0.0, QColor(3, 7, 18, 0))
        bottom.setColorAt(1.0, QColor(3, 7, 18, 195))
        p.fillRect(QRectF(0, h * 0.55, w, h * 0.45), bottom)

        self._paint_overlay(p, w, h)
        if self.breathe:
            self._paint_breathe(p, w, h)

    # ------------------------------------------------------------- aurora veil
    def _paint_aurora(self, p: QPainter, w: float, h: float) -> None:
        sky = QLinearGradient(0, 0, 0, h)
        sky.setColorAt(0.0, QColor("#030818"))
        sky.setColorAt(0.45, QColor("#071B38"))
        sky.setColorAt(0.75, QColor("#0C3B4C"))
        sky.setColorAt(1.0, QColor("#061521"))
        p.fillRect(QRectF(0, 0, w, h), sky)
        self._stars(p, w, h, 120, 2)
        # vertical light pillars / aurora curtains
        colours = ((61, 255, 190), (57, 232, 255), (139, 124, 255), (100, 255, 170))
        for band in range(5):
            path = QPainterPath()
            pulse = math.sin(self.phase * 0.23 + band * 1.7) * h * 0.045
            base_y = h * (0.22 + band * 0.05)
            amp = h * (0.075 + band * 0.012)
            x0 = w * (-0.05 + band * 0.05)
            path.moveTo(x0, base_y + h * 0.25)
            steps = 16
            for i in range(steps + 1):
                t = i / steps
                x = x0 + w * 1.15 * t
                y = base_y + math.sin(t * 5.2 + self.phase * 0.33 + band * 1.4) * amp + math.sin(t * 11 + band) * amp * 0.28 + pulse
                path.lineTo(x, y)
            for i in range(steps, -1, -1):
                t = i / steps
                x = x0 + w * 1.15 * t
                y = base_y + math.sin(t * 5.2 + self.phase * 0.33 + band * 1.4) * amp + math.sin(t * 11 + band) * amp * 0.28 + pulse
                path.lineTo(x, y + h * (0.2 + band * 0.022) + math.sin(t * 7 + band + self.phase * 0.2) * 22)
            path.closeSubpath()
            grad = QLinearGradient(0, base_y - amp, 0, base_y + h * 0.5)
            r, g, b = colours[band % len(colours)]
            grad.setColorAt(0.0, QColor(r, g, b, 0))
            grad.setColorAt(0.22, QColor(r, g, b, 82 - band * 8))
            grad.setColorAt(0.58, QColor(r, g, b, 36 - band * 3))
            grad.setColorAt(1.0, QColor(r, g, b, 0))
            p.fillPath(path, grad)
            # bright lower fringe
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(r, g, b, 110 - band * 12), 2.0))
            p.drawPath(path)
        # horizon glow
        hz = QRadialGradient(QPointF(w * 0.55, h * 0.68), w * 0.6)
        hz.setColorAt(0.0, QColor(48, 232, 196, 90))
        hz.setColorAt(1.0, QColor(48, 232, 196, 0))
        p.fillRect(QRectF(0, h * 0.38, w, h * 0.62), hz)
        # mountain ridges
        for layer, (rise, color, snow) in enumerate(((0.68, "#0A2337", "#8FD8E8"), (0.76, "#071928", "#5AB8D0"), (0.87, "#030D18", None))):
            path = QPainterPath()
            path.moveTo(0, h)
            path.lineTo(0, h * rise)
            pts = ((0.09, -0.08), (0.18, -0.135), (0.27, -0.055), (0.37, -0.12), (0.47, -0.025), (0.59, -0.15), (0.70, -0.07), (0.82, -0.13), (0.93, -0.04), (1.0, -0.085))
            for i, (fx, fy) in enumerate(pts):
                prev = pts[i - 1] if i else (0.0, 0.0)
                ctrl1 = ((prev[0] + (fx - prev[0]) * 0.45), h * (rise + prev[1] + (fy - prev[1]) * 0.1))
                ctrl2 = ((prev[0] + (fx - prev[0]) * 0.6), h * (rise + fy))
                path.quadTo(w * ctrl1[0], ctrl1[1], w * fx, h * (rise + fy))
            path.lineTo(w, h)
            path.closeSubpath()
            grad = QLinearGradient(0, h * (rise - 0.15), 0, h)
            grad.setColorAt(0.0, QColor(color).lighter(130))
            grad.setColorAt(1.0, QColor(color).darker(130))
            p.fillPath(path, grad)
            if snow:
                for fx, fy in ((0.18, -0.135), (0.37, -0.12), (0.59, -0.15), (0.82, -0.13)):
                    sx, sy = w * fx, h * (rise + fy)
                    tri = QPainterPath()
                    tri.moveTo(sx, sy)
                    tri.lineTo(sx + w * 0.035, sy + h * 0.047)
                    tri.lineTo(sx + w * 0.008, sy + h * 0.036)
                    tri.lineTo(sx - w * 0.008, sy + h * 0.055)
                    tri.lineTo(sx - w * 0.04, sy + h * 0.048)
                    tri.closeSubpath()
                    p.fillPath(tri, QColor(snow))
            # ridge rim light
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(115, 235, 225, 34 + layer * 10), 1.1))
            p.drawPath(path)

    # --------------------------------------------------------------- rain room
    def _paint_rain(self, p: QPainter, w: float, h: float) -> None:
        sky = QLinearGradient(0, 0, 0, h)
        sky.setColorAt(0.0, QColor("#060B1B"))
        sky.setColorAt(0.55, QColor("#10213A"))
        sky.setColorAt(1.0, QColor("#08111F"))
        p.fillRect(QRectF(0, 0, w, h), sky)
        # blurred city bokeh seen through wet glass
        bokeh = ((0.14, 0.52, 44, "#FFB65E"), (0.28, 0.6, 34, "#3FE0E8"), (0.4, 0.47, 26, "#FF7AA8"), (0.56, 0.62, 48, "#FFD27A"), (0.7, 0.5, 30, "#6F8CFF"), (0.82, 0.6, 38, "#3CE1C3"), (0.92, 0.46, 24, "#FF8F5A"), (0.2, 0.7, 28, "#7E94FF"), (0.64, 0.72, 24, "#FFC15E"))
        for fx, fy, r, col in bokeh:
            glow = QRadialGradient(QPointF(w * fx, h * fy), r * 2.8)
            c = QColor(col)
            glow.setColorAt(0.0, QColor(c.red(), c.green(), c.blue(), 150))
            glow.setColorAt(0.45, QColor(c.red(), c.green(), c.blue(), 56))
            glow.setColorAt(1.0, QColor(c.red(), c.green(), c.blue(), 0))
            p.fillRect(rect_f(0, 0, w, h), glow)
        # distant skyline
        path = QPainterPath()
        path.moveTo(0, h * 0.76)
        x = 0.0
        i = 0
        while x < w:
            bw = 34 + (i * 17) % 46
            bh = 58 + (i * 37) % 130
            path.lineTo(x, h * 0.76 - bh)
            path.lineTo(x + bw, h * 0.76 - bh)
            x += bw
            i += 1
        path.lineTo(w, h)
        path.lineTo(0, h)
        path.closeSubpath()
        p.fillPath(path, QColor(5, 10, 22, 224))
        # window glow reflection + tiny windows
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(42):
            wx = (i * 89.3 + 33) % (w - 20) + 10
            wy = h * (0.55 + ((i * 31) % 16) * 0.012)
            p.setBrush(QColor(255, 205, 128, 70 + (i % 4) * 35))
            p.drawRoundedRect(QRectF(wx, wy, 4.2, 5.5), 1, 1)
        # glass shimmer / condensation
        cond = QLinearGradient(0, 0, w, h)
        cond.setColorAt(0.0, QColor(100, 170, 230, 22))
        cond.setColorAt(0.5, QColor(100, 170, 230, 0))
        cond.setColorAt(1.0, QColor(120, 190, 255, 24))
        p.fillRect(QRectF(0, 0, w, h), cond)
        # rain streaks outside
        for i in range(95):
            sx = (i * 83.17 + (i % 5) * 17) % (w + 60) - 30
            speed = 300.0 + (i % 7) * 38.0
            y = ((i * 71.3) + self.phase * speed) % (h + 80) - 40
            length = 14.0 + (i % 5) * 6.0
            p.setPen(QPen(QColor(170, 216, 255, 22 + (i % 4) * 15), 1.05))
            p.drawLine(QPointF(sx, y), QPointF(sx - length * 0.2, y + length))
        # droplets crawling down the glass pane
        for i in range(34):
            dx = (i * 131.7 + 27) % w
            speed = 14.0 + (i % 6) * 7.0
            dy = ((i * 97.3) + self.phase * speed * 1.6) % (h + 30) - 20
            r = 2.2 + (i % 4) * 1.15
            # small trail
            trail = QLinearGradient(dx, dy - 40, dx, dy)
            trail.setColorAt(0.0, QColor(190, 225, 255, 0))
            trail.setColorAt(1.0, QColor(190, 225, 255, 55))
            p.setPen(QPen(trail, r * 0.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(dx, dy - 38), QPointF(dx, dy))
            p.setPen(QPen(QColor(215, 238, 255, 130), 0.9))
            p.setBrush(QColor(175, 216, 250, 50))
            p.drawEllipse(QPointF(dx, dy), r, r * 1.3)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 190))
            p.drawEllipse(QPointF(dx - r * 0.3, dy - r * 0.4), r * 0.3, r * 0.36)
        # window frame / mullions
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(4, 8, 16, 228))
        p.drawRect(QRectF(0, 0, w * 0.032, h))
        p.drawRect(QRectF(w * 0.968, 0, w * 0.032, h))
        p.drawRect(QRectF(w * 0.5 - w * 0.012, 0, w * 0.024, h))
        p.drawRect(QRectF(0, h * 0.765, w, h * 0.235))
        # sill reflection
        sill = QLinearGradient(0, h * 0.765, 0, h)
        sill.setColorAt(0.0, QColor(40, 70, 105, 150))
        sill.setColorAt(0.08, QColor(12, 23, 42, 240))
        sill.setColorAt(1.0, QColor(4, 9, 18, 255))
        p.fillRect(QRectF(0, h * 0.765, w, h * 0.235), sill)
        p.setPen(QPen(QColor(125, 180, 235, 55), 1.0))
        p.drawLine(QPointF(0, h * 0.77), QPointF(w, h * 0.77))
        # reflection pool on sill
        for fx, col in ((0.28, "#3FE0E8"), (0.56, "#FFD27A"), (0.82, "#3CE1C3")):
            pool = QRadialGradient(QPointF(w * fx, h * 0.86), w * 0.12)
            c = QColor(col)
            pool.setColorAt(0.0, QColor(c.red(), c.green(), c.blue(), 46))
            pool.setColorAt(1.0, QColor(c.red(), c.green(), c.blue(), 0))
            p.fillRect(QRectF(w * (fx - 0.2), h * 0.77, w * 0.4, h * 0.23), pool)

    # -------------------------------------------------------------- ocean drift
    def _paint_ocean(self, p: QPainter, w: float, h: float) -> None:
        horizon = h * 0.47
        sky = QLinearGradient(0, 0, 0, horizon)
        sky.setColorAt(0.0, QColor("#03091C"))
        sky.setColorAt(0.5, QColor("#10265A"))
        sky.setColorAt(1.0, QColor("#4665A0"))
        p.fillRect(QRectF(0, 0, w, horizon), sky)
        self._stars(p, w, h, 95, 5)
        mx, my, mr = w * 0.73, h * 0.23, min(w, h) * 0.082
        glow = QRadialGradient(QPointF(mx, my), mr * 5.2)
        glow.setColorAt(0.0, QColor(200, 224, 255, 135))
        glow.setColorAt(0.35, QColor(130, 178, 255, 50))
        glow.setColorAt(1.0, QColor(90, 140, 255, 0))
        p.fillRect(QRectF(0, 0, w, horizon), glow)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#F1F6FF"))
        p.drawEllipse(QPointF(mx, my), mr, mr)
        p.setBrush(QColor(197, 215, 242, 165))
        for dx, dy, r in ((-0.28, -0.18, 0.2), (0.24, 0.1, 0.16), (-0.08, 0.36, 0.12), (0.33, -0.34, 0.08), (-0.45, 0.17, 0.07)):
            p.drawEllipse(QPointF(mx + dx * mr, my + dy * mr), r * mr, r * mr)
        # soft cloud streaks
        for i in range(4):
            cy = h * (0.16 + i * 0.065)
            x = ((self.phase * (3.0 + i) + i * 271) % (w + 300)) - 150
            p.setBrush(QColor(200, 220, 255, 16 + i * 4))
            p.drawRoundedRect(QRectF(x, cy, w * (0.26 + i * 0.07), h * (0.018 + i * 0.004)), 20, 20)
        # sea
        sea = QLinearGradient(0, horizon, 0, h)
        sea.setColorAt(0.0, QColor("#1A4274"))
        sea.setColorAt(0.35, QColor("#0C2A50"))
        sea.setColorAt(1.0, QColor("#041226"))
        p.fillRect(QRectF(0, horizon, w, h - horizon), sea)
        # horizon glow line
        hg = QLinearGradient(w * 0.4, 0, w, 0)
        hg.setColorAt(0.0, QColor(200, 226, 255, 0))
        hg.setColorAt(0.7, QColor(200, 226, 255, 100))
        hg.setColorAt(1.0, QColor(200, 226, 255, 0))
        p.fillRect(QRectF(w * 0.4, horizon - 1, w * 0.6, 2), hg)
        # moon path on water
        for row in range(34):
            t = row / 34.0
            y = horizon + 4 + t * (h - horizon) * 0.86
            band = (1.0 - t) * w * 0.11 + 8
            shimmer = math.sin(self.phase * 1.6 + row * 1.27) * band * 0.36
            length = band * (0.65 + 0.35 * math.sin(row * 2.3 + self.phase * 0.9))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(201, 226, 255, int((105 - row * 2.1) * (0.75 + 0.25 * math.sin(row * 1.9 + self.phase * 1.3)))))
            p.drawRoundedRect(QRectF(mx - length * 0.5 + shimmer, y, length, 1.6 + t * 2.2), 3, 3)
        # layered rolling waves
        for layer in range(7):
            base_y = horizon + (layer + 1) * (h - horizon) * 0.118
            amp = (3.0 + layer * 2.1)
            path = QPainterPath()
            path.moveTo(0, h)
            path.lineTo(0, base_y)
            for i in range(61):
                t = i / 60.0
                x = w * t
                y = base_y + math.sin(t * (10 - layer * 0.6) + self.phase * (0.9 + layer * 0.12) + layer * 1.7) * amp + math.sin(t * 23 + layer * 3.1 + self.phase * 0.5) * amp * 0.32
                path.lineTo(x, y)
            path.lineTo(w, h)
            path.closeSubpath()
            col = QColor(10 + layer * 2, 37 + layer * 3, 73 + layer * 4, 218)
            grad = QLinearGradient(0, base_y - amp, 0, base_y + 70)
            grad.setColorAt(0.0, col.lighter(132 - layer * 6))
            grad.setColorAt(1.0, col.darker(145))
            p.fillPath(path, grad)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(165, 211, 255, 55 + layer * 5), 1.15))
            p.drawPath(path)
            # foam crest highlights
            for i in range(3):
                fx = ((self.phase * (14 + i * 4) + i * 0.31 + layer * 0.17) % 1.0) * w
                fy = base_y + math.sin(fx / w * (10 - layer * 0.6) + self.phase * (0.9 + layer * 0.12) + layer * 1.7) * amp
                p.setPen(QPen(QColor(220, 240, 255, 46 + layer * 8), 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawLine(QPointF(fx, fy), QPointF(fx + 24 + layer * 5, fy - 1))

    # -------------------------------------------------------------- ember dusk
    def _paint_ember(self, p: QPainter, w: float, h: float) -> None:
        sky = QLinearGradient(0, 0, 0, h)
        sky.setColorAt(0.0, QColor("#15113B"))
        sky.setColorAt(0.3, QColor("#4D1F58"))
        sky.setColorAt(0.52, QColor("#B03E4E"))
        sky.setColorAt(0.69, QColor("#F27A45"))
        sky.setColorAt(0.78, QColor("#FFC16B"))
        sky.setColorAt(1.0, QColor("#281229"))
        p.fillRect(QRectF(0, 0, w, h), sky)
        # sun sinking behind ridge
        sx, sy = w * 0.62, h * 0.63
        halo = QRadialGradient(QPointF(sx, sy), w * 0.45)
        halo.setColorAt(0.0, QColor(255, 231, 163, 230))
        halo.setColorAt(0.18, QColor(255, 176, 94, 150))
        halo.setColorAt(0.48, QColor(255, 108, 80, 58))
        halo.setColorAt(1.0, QColor(255, 100, 90, 0))
        p.fillRect(QRectF(0, h * 0.2, w, h * 0.8), halo)
        sun = QRadialGradient(QPointF(sx, sy - 14), 120)
        sun.setColorAt(0.0, QColor("#FFFCE0"))
        sun.setColorAt(0.55, QColor("#FFD780"))
        sun.setColorAt(1.0, QColor("#FF8A47"))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(sun)
        p.drawEllipse(QPointF(sx, sy), 66, 66)
        # layered sunset clouds
        for i in range(9):
            cy = h * (0.18 + i * 0.048)
            cx = ((self.phase * (2.0 + (i % 3)) + i * 179.0) % (w + 360)) - 180
            cw = w * (0.24 + (i % 4) * 0.08)
            col = QColor(255, 170, 125, 20 + (i % 3) * 12) if i > 3 else QColor(58, 32, 82, 100)
            p.setBrush(col)
            p.drawRoundedRect(QRectF(cx, cy, cw, 7 + (i % 3) * 4), 10, 10)
            p.setBrush(col.lighter(112))
            p.drawRoundedRect(QRectF(cx + cw * 0.2, cy - 5, cw * 0.54, 7 + (i % 2) * 3), 8, 8)
        # birds
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(35, 15, 42, 200), 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        drift = (self.phase * 9.0) % (w * 0.2)
        for i, (bx, by, size) in enumerate(((0.24, 0.25, 7), (0.29, 0.22, 5), (0.34, 0.27, 6), (0.42, 0.19, 4), (0.18, 0.3, 5))):
            x = w * bx + drift
            y = h * by + math.sin(self.phase * 1.2 + i) * 3.5
            wing = math.sin(self.phase * 2.0 + i) * 2.2
            path = QPainterPath()
            path.moveTo(x - size, y - wing)
            path.quadTo(x - size * 0.4, y - size * 0.55, x, y)
            path.quadTo(x + size * 0.4, y - size * 0.55, x + size, y - wing)
            p.drawPath(path)
        # ridgelines
        for layer, (rise, top_col, bot_col) in enumerate(((0.73, "#542244", "#31132F"), (0.8, "#341331", "#1C0B24"), (0.9, "#16091C", "#09040F"))):
            path = QPainterPath()
            path.moveTo(0, h)
            path.lineTo(0, h * rise)
            pts = ((0.08, -0.055), (0.19, -0.095), (0.28, -0.03), (0.41, -0.075), (0.55, -0.025), (0.67, -0.06), (0.79, -0.035), (0.9, -0.07), (1.0, -0.02))
            for i, (fx, fy) in enumerate(pts):
                prev = pts[i - 1] if i else (0.0, 0.0)
                c1x = w * (prev[0] + (fx - prev[0]) * 0.45)
                c1y = h * (rise + prev[1] + (fy - prev[1]) * 0.15)
                c2x = w * (prev[0] + (fx - prev[0]) * 0.62)
                c2y = h * (rise + fy)
                path.quadTo(c1x, c1y, c2x if False else w * fx, h * (rise + fy))
            path.lineTo(w, h)
            path.closeSubpath()
            grad = QLinearGradient(0, h * (rise - 0.1), 0, h)
            grad.setColorAt(0.0, QColor(top_col))
            grad.setColorAt(1.0, QColor(bot_col))
            p.fillPath(path, grad)
        # glowing mist in valley
        valley = QRadialGradient(QPointF(w * 0.55, h * 0.83), w * 0.42)
        valley.setColorAt(0.0, QColor(255, 150, 98, 48))
        valley.setColorAt(1.0, QColor(255, 150, 98, 0))
        p.fillRect(QRectF(0, h * 0.68, w, h * 0.32), valley)
        # drifting embers
        for i in range(34):
            speed = 11.0 + (i % 7) * 5.0
            ex = (i * 97.17 + math.sin(self.phase * 0.5 + i) * 34.0) % w
            ey = h * 0.93 - ((i * 53.7 + self.phase * speed) % (h * 0.7))
            twinkle = 0.5 + 0.5 * math.sin(self.phase * (1.3 + (i % 3) * 0.4) + i * 2.1)
            self._glow_dot(p, ex, ey, 1.2 + (i % 3) * 0.55, QColor(255, 174, 91), int(70 + 140 * twinkle))

    # ------------------------------------------------------------- forest mist
    def _paint_forest(self, p: QPainter, w: float, h: float) -> None:
        bg = QLinearGradient(0, 0, 0, h)
        bg.setColorAt(0.0, QColor("#041820"))
        bg.setColorAt(0.35, QColor("#0B343C"))
        bg.setColorAt(0.68, QColor("#14515B"))
        bg.setColorAt(1.0, QColor("#04171C"))
        p.fillRect(QRectF(0, 0, w, h), bg)
        self._stars(p, w, h, 38, 8)
        # moon glow through mist
        mx, my = w * 0.7, h * 0.21
        glow = QRadialGradient(QPointF(mx, my), w * 0.28)
        glow.setColorAt(0.0, QColor(194, 238, 236, 146))
        glow.setColorAt(0.25, QColor(125, 206, 206, 50))
        glow.setColorAt(1.0, QColor(80, 180, 180, 0))
        p.fillRect(QRectF(0, 0, w, h * 0.6), glow)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(205, 240, 236, 170))
        p.drawEllipse(QPointF(mx, my), 30, 30)
        # far ridges / hills
        for layer, (rise, col) in enumerate(((0.66, "#0F4148"), (0.73, "#0B333A"))):
            path = QPainterPath()
            path.moveTo(0, h)
            path.lineTo(0, h * rise)
            path.cubicTo(w * 0.2, h * (rise - 0.09), w * 0.36, h * (rise + 0.03), w * 0.54, h * (rise - 0.055))
            path.cubicTo(w * 0.72, h * (rise - 0.13), w * 0.86, h * (rise + 0.025), w, h * (rise - 0.04))
            path.lineTo(w, h)
            path.closeSubpath()
            p.fillPath(path, QColor(col))
        # distant tree lines
        for layer in range(3):
            base = h * (0.62 + layer * 0.105)
            count = 18 + layer * 5
            for i in range(count):
                x = (i + 0.3) * w / count + ((i * 37 + layer * 13) % 22) - 11
                height = h * (0.17 + layer * 0.06) * (0.65 + ((i * 17 + layer * 5) % 9) / 13.0)
                width = height * 0.36
                col = QColor(8 + layer * 3, 42 + layer * 8, 48 + layer * 8, 175 + layer * 25)
                self._pine(p, x, base, height, col, width)
        # drifting fog bands
        for i in range(8):
            y = h * (0.42 + i * 0.056)
            bx = ((self.phase * (5.0 + (i % 4) * 2.0) + i * 243.0) % (w + 480)) - 380
            bw = w * (0.5 + (i % 3) * 0.17)
            bh = h * (0.052 + (i % 3) * 0.018)
            col = QColor(194, 234, 230, 20 + (i % 3) * 10)
            fog = QRadialGradient(QPointF(bx + bw / 2, y + bh / 2), bw * 0.62)
            fog.setColorAt(0.0, col)
            fog.setColorAt(0.55, QColor(160, 216, 214, 15 + (i % 3) * 7))
            fog.setColorAt(1.0, QColor(130, 200, 200, 0))
            p.save()
            p.translate(bx + bw / 2, y + bh / 2)
            p.scale(1.0, bh / bw * 1.25)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(fog)
            p.drawEllipse(QPointF(0, 0), bw * 0.66, bw * 0.66)
            p.restore()
        # foreground pines framing the sides
        for xf, base, height, width in ((0.05, 1.02, 0.86, 0.22), (0.14, 1.04, 0.63, 0.17), (0.89, 1.03, 0.92, 0.23), (0.97, 1.05, 0.7, 0.2), (0.79, 1.02, 0.52, 0.14)):
            self._pine(p, w * xf, h * base, h * height, QColor("#03151A"), w * width)
            # moon-kissed rim on left edges
            p.setPen(QPen(QColor(125, 210, 205, 30), 1.1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            self._pine(p, w * xf - 1.3, h * base, h * height, QColor(0, 0, 0, 0), w * width)
        # fireflies
        for i in range(22):
            fx = (i * 137.73 + math.sin(self.phase * 0.35 + i * 1.3) * 46.0) % w
            fy = h * (0.55 + ((i * 29) % 33) / 100.0) + math.cos(self.phase * 0.42 + i * 0.8) * 20.0
            pulse = max(0.0, math.sin(self.phase * (1.1 + (i % 4) * 0.2) + i * 2.3))
            alpha = int(50 + 190 * pulse)
            self._glow_dot(p, fx, fy, 1.35 + (i % 3) * 0.45, QColor(221, 255, 122), alpha)

    # -------------------------------------------------------------- deep space
    def _paint_space(self, p: QPainter, w: float, h: float) -> None:
        base = QLinearGradient(0, 0, w, h)
        base.setColorAt(0.0, QColor("#02030B"))
        base.setColorAt(0.5, QColor("#08061A"))
        base.setColorAt(1.0, QColor("#04091A"))
        p.fillRect(QRectF(0, 0, w, h), base)
        # nebula clouds
        for fx, fy, rx, col, alpha in ((0.28, 0.38, 0.42, "#6C42FF", 80), (0.7, 0.54, 0.44, "#FF3F9A", 52), (0.56, 0.28, 0.3, "#2DD9FF", 56), (0.12, 0.72, 0.3, "#2F67FF", 42)):
            cx, cy, rad = w * fx + math.sin(self.phase * 0.08 + fx * 9) * 14, h * fy + math.cos(self.phase * 0.06 + fy * 7) * 10, max(w, h) * rx
            grad = QRadialGradient(QPointF(cx, cy), rad)
            c = QColor(col)
            grad.setColorAt(0.0, QColor(c.red(), c.green(), c.blue(), alpha))
            grad.setColorAt(0.42, QColor(c.red(), c.green(), c.blue(), int(alpha * 0.38)))
            grad.setColorAt(1.0, QColor(c.red(), c.green(), c.blue(), 0))
            p.fillRect(QRectF(0, 0, w, h), grad)
        # dust lane
        lane = QPainterPath()
        lane.moveTo(0, h * 0.68)
        lane.cubicTo(w * 0.25, h * 0.48, w * 0.55, h * 0.64, w, h * 0.3)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(0, 0, 8, 120), 34, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawPath(lane)
        self._stars(p, w, h, 240, 11)
        # shooting star occasionally
        cycle = (self.phase % 23.0)
        if cycle < 1.35:
            t = cycle / 1.35
            sx0, sy0 = w * 0.16, h * 0.13
            dist = w * 0.22 * t
            p.setPen(QPen(QColor(220, 240, 255, int(220 * (1.0 - t))), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(sx0 + dist, sy0 + dist * 0.36), QPointF(sx0 + dist - 54, sy0 + dist * 0.36 - 19))
        # ringed planet
        px, py, pr = w * 0.66, h * 0.43, min(w, h) * 0.175
        halo = QRadialGradient(QPointF(px - pr * 0.35, py - pr * 0.38), pr * 2.2)
        halo.setColorAt(0.0, QColor(150, 208, 255, 120))
        halo.setColorAt(0.5, QColor(88, 104, 255, 40))
        halo.setColorAt(1.0, QColor(80, 90, 255, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(halo)
        p.drawEllipse(QPointF(px, py), pr * 2.2, pr * 2.2)
        # back ring
        p.save()
        p.translate(px, py)
        p.rotate(-20)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for scale, width_, alpha in ((1, 1.0, 150), (0.9, 5.0, 72), (0.81, 2.4, 150), (0.7, 1.8, 85)):
            p.setPen(QPen(QColor(171, 207, 255, alpha), width_ * pr * 0.13))
            p.drawEllipse(QPointF(0, 0), pr * (1.76 + scale * 0.17), pr * (0.42 + scale * 0.025))
        p.restore()
        # planet sphere
        body = QRadialGradient(QPointF(px - pr * 0.38, py - pr * 0.42), pr * 1.7)
        body.setColorAt(0.0, QColor("#B5E1FF"))
        body.setColorAt(0.25, QColor("#5B86E8"))
        body.setColorAt(0.58, QColor("#33349C"))
        body.setColorAt(0.86, QColor("#151344"))
        body.setColorAt(1.0, QColor("#070824"))
        p.setBrush(body)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(px, py), pr, pr)
        p.save()
        sphere = QPainterPath()
        sphere.addEllipse(QPointF(px, py), pr, pr)
        p.setClipPath(sphere)
        # atmospheric bands clipped to sphere
        p.save()
        p.translate(px, py)
        p.rotate(-20)
        for k, yy in enumerate((-0.45, -0.15, 0.2, 0.5)):
            p.setBrush(QColor(220, 238, 255, 22 + k * 5))
            p.drawEllipse(QRectF(-pr * 1.1, pr * yy - pr * 0.11, pr * 2.2, pr * 0.22))
        p.restore()
        # illumination highlight / shadow
        shade = QLinearGradient(px - pr, py - pr, px + pr, py + pr)
        shade.setColorAt(0.0, QColor(255, 255, 255, 30))
        shade.setColorAt(0.5, QColor(0, 0, 12, 0))
        shade.setColorAt(1.0, QColor(0, 0, 16, 172))
        p.fillRect(QRectF(px - pr, py - pr, pr * 2, pr * 2), shade)
        p.restore()
        # front ring arc (over planet)
        p.save()
        p.translate(px, py)
        p.rotate(-20)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for yy_scale, width_, alpha in ((1, 1.0, 178), (0.81, 2.4, 170)):
            p.setPen(QPen(QColor(188, 220, 255, alpha), width_ * pr * 0.115, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawArc(QRectF(-pr * (1.93 + yy_scale * 0.17), -pr * (0.59 + yy_scale * 0.025), pr * 2 * (1.93 + yy_scale * 0.17), pr * 2 * (0.42 + yy_scale * 0.025)), 180 * 16, 180 * 16)
        p.restore()
        # small moon on a slow tilted orbit
        ang = self.phase * 0.19 + 0.7
        for ring_alpha, radius_f, tilt in ((44, 1.86, -16.0),):
            p.save()
            p.translate(px, py)
            p.rotate(tilt)
            p.setPen(QPen(QColor(160, 195, 255, ring_alpha), 1.0, Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(0, 0), pr * radius_f, pr * 0.56)
            # tiny satellite
            sat_x, sat_y = pr * radius_f * 0.82 * math.cos(ang) - pr * 0.15, pr * 0.56 * math.sin(ang) * 0.82 + pr * 0.29
            p.restore()
            # found by rotating coordinates manually (same order as painter)
            ca, sa = math.cos(math.radians(tilt)), math.sin(math.radians(tilt))
            mx = px + sat_x * ca - sat_y * sa
            my = py + sat_x * sa + sat_y * ca
            mg = QRadialGradient(QPointF(mx, my), 11)
            mg.setColorAt(0.0, QColor(240, 226, 255, 240))
            mg.setColorAt(0.32, QColor(167, 140, 255, 100))
            mg.setColorAt(1.0, QColor(120, 100, 255, 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(mg)
            p.drawEllipse(QPointF(mx, my), 11, 11)
            p.setBrush(QColor("#EFE7FF"))
            p.drawEllipse(QPointF(mx, my), 2.6, 2.6)
        # foreground starfield pulse
        for i in range(26):
            x = (i * 149.3 + 23) % w
            y = (i * 71.9 + 29) % (h * 0.86)
            fl = 0.3 + 0.7 * max(0.0, math.sin(self.phase * 0.9 + i * 1.9))
            self._glow_dot(p, x, y, 0.7 + (i % 3) * 0.25, QColor(190, 226, 255), int(170 * fl))

    # ---------------------------------------------------------------- overlays
    def _paint_overlay(self, p: QPainter, w: float, h: float) -> None:
        info = SCENES.get(self.scene, SCENES["Aurora Veil"])
        pad = 30.0
        # top caption
        p.setPen(QColor(255, 255, 255, 205))
        p.setFont(display_font(11, QFont.Weight.Bold))
        cap_font = p.font()
        try:
            cap_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.6)
        except Exception:
            pass
        p.setFont(cap_font)
        p.drawText(QPointF(pad, 35), "A M B I E N T   C L O C K   /   " + self.scene.upper())
        p.setFont(display_font(14, QFont.Weight.DemiBold))
        p.setPen(QColor(255, 255, 255, 232))
        p.drawText(QPointF(pad, 59), info["tagline"])
        # mood chip top right
        mood = info["mood"].upper()
        p.setFont(display_font(10, QFont.Weight.Bold))
        fm = p.fontMetrics()
        mw = fm.horizontalAdvance(mood) + 28
        pill = QRectF(w - pad - mw, 21, mw, 24)
        p.setPen(QPen(QColor(255, 255, 255, 70), 1.0))
        p.setBrush(QColor(6, 12, 26, 120))
        p.drawRoundedRect(pill, 12, 12)
        p.setPen(QColor(255, 255, 255, 230))
        p.drawText(pill, Qt.AlignmentFlag.AlignCenter, mood)

        # live clock bottom-left
        time_text = self.now.strftime("%H:%M")
        clock_font = display_font(82, QFont.Weight.Bold, numeric=True)
        p.setFont(clock_font)
        fm = QFontMetricsF(clock_font)
        seconds = self.now.strftime("%S")
        sec_font = display_font(24, QFont.Weight.DemiBold, numeric=True)
        p.setFont(sec_font)
        sec_w = QFontMetricsF(sec_font).horizontalAdvance(seconds)
        base_y = h - 54.0
        # soft shadow
        p.setFont(clock_font)
        p.setPen(QColor(0, 0, 0, 110))
        p.drawText(QPointF(pad + 2, base_y + 3), time_text)
        p.setPen(QColor(255, 255, 255, 246))
        p.drawText(QPointF(pad, base_y), time_text)
        p.setFont(sec_font)
        p.setPen(QColor(255, 255, 255, 190))
        p.drawText(QPointF(pad + fm.horizontalAdvance(time_text) + 10, base_y), seconds)
        p.setPen(QColor(255, 255, 255, 218))
        p.setFont(display_font(14, QFont.Weight.DemiBold))
        p.drawText(QPointF(pad + 3, base_y - 92), self.now.strftime("%A, %d %B %Y").upper())
        # a fine luminous rule above date
        p.setPen(QPen(QColor(255, 255, 255, 95), 1.0))
        p.drawLine(QPointF(pad + 3, base_y - 110), QPointF(pad + 67, base_y - 110))

    def _paint_breathe(self, p: QPainter, w: float, h: float) -> None:
        cycle = self.phase % 12.0
        if cycle < 4.0:
            t = cycle / 4.0
            radius = 27 + 31 * (0.5 - 0.5 * math.cos(math.pi * t))
            text = "BREATHE IN"
            col = QColor(61, 232, 255)
        elif cycle < 6.0:
            radius = 58.0
            text = "HOLD"
            col = QColor(160, 144, 255)
        else:
            t = (cycle - 6.0) / 6.0
            radius = 58 - 31 * (0.5 - 0.5 * math.cos(math.pi * t))
            text = "BREATHE OUT"
            col = QColor(110, 246, 200)
        cx, cy = w - 110.0, h - 122.0
        # glass disc
        p.setPen(QPen(QColor(255, 255, 255, 42), 1.0))
        p.setBrush(QColor(4, 12, 25, 96))
        p.drawEllipse(QPointF(cx, cy), 82, 82)
        # outer guide ring
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 44), 1.0))
        p.drawEllipse(QPointF(cx, cy), 60, 60)
        # glow fill
        grad = QRadialGradient(QPointF(cx, cy), radius * 2.2)
        grad.setColorAt(0.0, _a(col, 175))
        grad.setColorAt(0.45, _a(col, 80))
        grad.setColorAt(1.0, _a(col, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(grad)
        p.drawEllipse(QPointF(cx, cy), radius * 2.2, radius * 2.2)
        p.setBrush(_a(col, 92))
        p.setPen(QPen(_a(col.lighter(135), 235), 2.0))
        p.drawEllipse(QPointF(cx, cy), radius, radius)
        p.setPen(QColor(255, 255, 255, 235))
        f = display_font(10, QFont.Weight.Bold)
        try:
            f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.2)
        except Exception:
            pass
        p.setFont(f)
        fm = p.fontMetrics()
        p.drawText(QPointF(cx - fm.horizontalAdvance(text) / 2, cy + 4), text)
        p.setPen(QColor(255, 255, 255, 150))
        p.setFont(display_font(10, QFont.Weight.DemiBold))
        cap = "4 in  ·  2 hold  ·  6 out"
        fm = p.fontMetrics()
        p.drawText(QPointF(cx - fm.horizontalAdvance(cap) / 2, cy + 99), cap)


def rect_f(x: float, y: float, w: float, h: float) -> QRectF:
    return QRectF(x, y, w, h)


class AmbientPage(PageScroll):
    def __init__(self, controller, theme, parent=None) -> None:
        super().__init__(parent, margins=(30, 22, 30, 28), spacing=16)
        self.controller = controller
        self.theme = theme
        self.service = controller.ambient
        self._loading = False
        self._animate = motion_enabled()
        self._last_timer_text = ""
        self._last_second = -1

        self.content.addWidget(page_header(
            "Ambient Clock",
            "A quiet room for your mind. Choose a painted world, add soft sound and breathe with the rhythm of your evening.",
            "AMBIENT OBSERVATORY",
        ))

        columns = QHBoxLayout()
        columns.setSpacing(16)
        # ------------------------------------------------------------- live stage
        stage_card, sl = card(margins=(12, 12, 12, 12), spacing=0)
        self.scene = AmbientScene()
        sl.addWidget(self.scene)
        columns.addWidget(stage_card, 1)

        # ---------------------------------------------------------- control panel
        panel, pl = card(margins=(22, 18, 22, 18), spacing=10)
        panel.setFixedWidth(344)
        top = QHBoxLayout()
        top.addWidget(eyebrow("SCENE DIRECTOR"))
        top.addStretch(1)
        self.live_pill = label("LIVE", "pillAccent")
        top.addWidget(self.live_pill)
        pl.addLayout(top)
        self.scene_title = label("Aurora Veil", "h2")
        self.scene_title.setFont(display_font(25, QFont.Weight.Bold))
        pl.addWidget(self.scene_title)
        self.scene_tagline = label("", "muted", wrap=True)
        pl.addWidget(self.scene_tagline)

        pl.addSpacing(2)
        pl.addWidget(label("CHOOSE A WORLD", "faint"))
        self.scene_buttons: dict[str, QPushButton] = {}
        from PySide6.QtWidgets import QGridLayout

        scene_grid = QGridLayout()
        scene_grid.setContentsMargins(0, 0, 0, 0)
        scene_grid.setHorizontalSpacing(6)
        scene_grid.setVerticalSpacing(6)
        for index, name in enumerate(SCENES):
            button = QPushButton(name)
            button.setProperty("role", "chip")
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFixedHeight(32)
            button.setStyleSheet("padding: 5px 8px; font-size: 12px;")
            button.setAccessibleName(f"Ambient scene {name}")
            button.setObjectName("ambientScene" + name.replace(" ", ""))
            button.clicked.connect(lambda checked=False, n=name: self.select_scene(n))
            scene_grid.addWidget(button, index // 2, index % 2)
            self.scene_buttons[name] = button
        pl.addLayout(scene_grid)
        pl.addWidget(divider())

        pl.addWidget(label("SOUND LAYER", "faint"))
        self.sound_row = QHBoxLayout()
        self.sound_row.setSpacing(6)
        self.sound_buttons: dict[str, QPushButton] = {}
        for name in SOUNDS:
            button = QPushButton("None" if name == "None" else name)
            button.setProperty("role", "chip")
            button.setCheckable(True)
            button.setFixedHeight(30)
            button.setStyleSheet("padding: 4px 10px; font-size: 12px;")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setAccessibleName(f"Ambient sound {name}")
            button.setObjectName("ambientSound" + name.replace(" ", ""))
            button.clicked.connect(lambda checked=False, n=name: self.set_sound(n))
            self.sound_buttons[name] = button
            self.sound_row.addWidget(button)
        pl.addLayout(self.sound_row)

        breathe_row = QHBoxLayout()
        breathe_row.setSpacing(10)
        self.breathe_switch = ToggleSwitch(theme, accessible_name="Breathe pacer", object_name="ambientBreatheSwitch")
        self.breathe_switch.toggled.connect(self.set_breathe)
        breathe_row.addWidget(self.breathe_switch)
        btext = QVBoxLayout()
        btext.setSpacing(0)
        btext.addWidget(label("Breathing pacer", "body"))
        btext.addWidget(label("4 in · 2 hold · 6 out, drawn over the scene", "caption"))
        breathe_row.addLayout(btext, 1)
        pl.addLayout(breathe_row)
        pl.addWidget(divider())

        timer_head = QHBoxLayout()
        timer_head.addWidget(label("SLEEP TIMER", "faint"))
        timer_head.addStretch(1)
        self.timer_readout = label("Off", "accent")
        self.timer_readout.setObjectName("ambientTimerReadout")
        timer_head.addWidget(self.timer_readout)
        pl.addLayout(timer_head)
        self.timer_buttons: dict[int, QPushButton] = {}
        timer_row = QHBoxLayout()
        timer_row.setSpacing(5)
        for minutes in TIMER_CHOICES:
            button = QPushButton("Off" if minutes == 0 else f"{minutes}m")
            button.setProperty("role", "chip")
            button.setCheckable(True)
            button.setFixedHeight(30)
            button.setStyleSheet("padding: 4px 9px; font-size: 12px;")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setAccessibleName("No sleep timer" if minutes == 0 else f"{minutes} minute sleep timer")
            button.setObjectName(f"ambientTimer{minutes}")
            button.clicked.connect(lambda checked=False, m=minutes: self.select_timer(m))
            self.timer_buttons[minutes] = button
            timer_row.addWidget(button)
        pl.addLayout(timer_row)
        sleep_actions = QHBoxLayout()
        sleep_actions.setSpacing(8)
        self.timer_button = QPushButton("Start sleep timer")
        self.timer_button.setProperty("role", "primary")
        self.timer_button.setMinimumHeight(38)
        self.timer_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.timer_button.setObjectName("ambientTimerStart")
        self.timer_button.clicked.connect(self.toggle_sleep_timer)
        sleep_actions.addWidget(self.timer_button, 1)
        self.stop_timer_button = QPushButton("Cancel")
        self.stop_timer_button.setProperty("role", "ghost")
        self.stop_timer_button.setMinimumHeight(38)
        self.stop_timer_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.stop_timer_button.setObjectName("ambientTimerCancel")
        self.stop_timer_button.clicked.connect(self.stop_sleep_timer)
        sleep_actions.addWidget(self.stop_timer_button)
        pl.addLayout(sleep_actions)
        pl.addStretch(1)
        self.hint_label = label("The scene runs while CHRONOS is open. When the sleep timer ends, the sound layer fades and stops.", "caption", wrap=True)
        pl.addWidget(self.hint_label)
        columns.addWidget(panel, 0, Qt.AlignmentFlag.AlignTop)
        self.content.addLayout(columns, 1)
        self.content.addStretch(0)
        self._load_controls()

    # ------------------------------------------------------------------ state
    def _set_checked(self, buttons: dict, key) -> None:
        for name, button in buttons.items():
            button.setChecked(name == key)

    def _load_controls(self) -> None:
        self._loading = True
        try:
            settings = self.service.settings
            scene = settings["scene"]
            self.scene_title.setText(scene)
            self.scene_tagline.setText(SCENES[scene]["tagline"])
            self.scene.set_state(scene, bool(settings["breathe"]))
            self._set_checked(self.scene_buttons, scene)
            self._set_checked(self.sound_buttons, settings["sound"])
            self._set_checked(self.timer_buttons, settings["timer_minutes"])
            self.breathe_switch.blockSignals(True)
            self.breathe_switch.setChecked(bool(settings["breathe"]))
            self.breathe_switch.blockSignals(False)
        finally:
            self._loading = False
        self._refresh_timer_ui()

    def _apply_sound(self) -> None:
        name = self.service.settings.get("sound", "None")
        filename = AMBIENT_FILES.get(name)
        if filename:
            self.controller.sound.set_ambient(filename)
        else:
            self.controller.sound.stop_ambient()

    def select_scene(self, name: str) -> bool:
        if name not in SCENES:
            return False
        try:
            self.service.update_settings(scene=name)
        except ValueError:
            return False
        self.scene_title.setText(name)
        self.scene_tagline.setText(SCENES[name]["tagline"])
        self.scene.set_state(name, bool(self.service.settings["breathe"]))
        self._set_checked(self.scene_buttons, name)
        self.controller.show_toast(f"Ambient scene — {name}")
        return True

    def set_sound(self, name: str) -> bool:
        if name not in SOUNDS:
            return False
        try:
            self.service.update_settings(sound=name)
        except ValueError:
            return False
        self._set_checked(self.sound_buttons, name)
        # Choosing a sound is an explicit new listening session: resume even after a sleep-timer expiry.
        self.service.expired = False
        self._apply_sound()
        self.controller.show_toast("Ambient sound off" if name == "None" else f"Ambient sound — {name}")
        return True

    def set_breathe(self, enabled: bool) -> bool:
        try:
            self.service.update_settings(breathe=bool(enabled))
        except ValueError:
            return False
        self.breathe_switch.blockSignals(True)
        self.breathe_switch.setChecked(bool(enabled))
        self.breathe_switch.blockSignals(False)
        self.scene.set_state(self.service.settings["scene"], bool(enabled))
        if enabled:
            self.scene.phase = 0.0
        return True

    def select_timer(self, minutes: int) -> bool:
        if int(minutes) not in TIMER_CHOICES:
            return False
        minutes = int(minutes)
        was_active = self.service.timer_active
        try:
            self.service.update_settings(timer_minutes=minutes)
        except ValueError:
            return False
        self._set_checked(self.timer_buttons, minutes)
        if was_active:
            self.service.stop_timer()
            self.controller.show_toast("Sleep timer cancelled — choose Start to begin a new countdown.")
        elif minutes == 0:
            self.service.stop_timer()
        self._refresh_timer_ui()
        return True

    def toggle_sleep_timer(self) -> None:
        minutes = int(self.service.settings["timer_minutes"])
        if self.service.timer_active:
            # The primary button reads "Restart timer" while a countdown is live: start the full
            # duration again instead of cancelling (Cancel / the timer chips are explicit stops).
            if minutes <= 0:
                self.stop_sleep_timer()
                return
            self.service.start_timer()
            self.controller.show_toast(f"Sleep timer restarted for {minutes} minutes.")
            self._refresh_timer_ui()
            return
        if minutes <= 0:
            self.controller.show_toast("Choose 5, 15, 30 or 60 minutes for the sleep timer first.")
            return
        self.service.start_timer()
        # A fresh countdown restores the saved sound unless a focus session currently owns the ambient channel.
        if not self.controller.focus.active:
            self._apply_sound()
        self.controller.show_toast(f"Sleep timer set for {minutes} minutes. The sound layer will stop when it ends.")
        self._refresh_timer_ui()

    def stop_sleep_timer(self) -> None:
        if not self.service.timer_active:
            self._refresh_timer_ui()
            return
        self.service.stop_timer()
        self.controller.show_toast("Sleep timer cancelled.")
        self._refresh_timer_ui()

    def _refresh_timer_ui(self) -> None:
        active = self.service.timer_active
        minutes = int(self.service.settings["timer_minutes"])
        self._set_checked(self.timer_buttons, minutes)
        if active:
            remaining = self.service.remaining_seconds()
            total_seconds = max(0, int(math.ceil(remaining)))
            h, rem = divmod(total_seconds, 3600)
            m, s = divmod(rem, 60)
            text = f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"
            self.timer_readout.setText(f"Fading in {text}")
            self.timer_button.setText("Restart timer")
            self.stop_timer_button.setEnabled(True)
            self.live_pill.setText("FADING")
        else:
            self.timer_readout.setText("Off" if minutes == 0 else f"{minutes} min chosen")
            self.timer_button.setText("Start sleep timer")
            self.timer_button.setEnabled(minutes > 0)
            self.stop_timer_button.setEnabled(False)
            self.live_pill.setText("LIVE")

    # ----------------------------------------------------------------- hooks
    def on_show(self) -> None:
        self._load_controls()
        # After a sleep-timer expiry, keep the scene visible but leave the sound layer
        # stopped until the listener explicitly chooses a sound or starts a new timer.
        if not self.controller.focus.active and not self.service.expired:
            self._apply_sound()
        self._last_second = -1
        self.scene.now = datetime.now().astimezone()
        self.scene.update()

    def on_hide(self) -> None:
        pass

    def on_tick(self, now: datetime, dt: float = 0.0) -> None:
        if self._animate:
            self.scene.advance(dt, now)
        elif now.second != self._last_second:
            self.scene.advance(0.0, now)
        if now.second != self._last_second:
            self._last_second = now.second
            if self.service.timer_active:
                self._refresh_timer_ui()
        # Expiry is owned by the controller so the countdown also runs while this page is hidden.
        # State changes caused by buttons or expiry refresh explicitly; no 50 ms UI churn here.
