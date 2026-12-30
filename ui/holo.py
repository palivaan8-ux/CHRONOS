"""Time Portal's holographic 3D-inspired clock, painted with QPainter only."""
from __future__ import annotations

import math
from datetime import datetime

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QConicalGradient,
    QFont,
    QFontMetricsF,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import QSizePolicy, QWidget

from .theme import display_font, text_font


def _alpha(color: QColor, value: int) -> QColor:
    c = QColor(color)
    c.setAlpha(max(0, min(255, value)))
    return c


class HoloClock(QWidget):
    """An animated gyroscopic orb with projected digits and orbiting light."""

    def __init__(self, theme, parent=None) -> None:
        super().__init__(parent)
        self.theme = theme
        self._now = datetime.now().astimezone()
        self._phase = 0.0
        self._timezone_label = "LOCAL TIME"
        self.setMinimumSize(360, 340)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setAccessibleName("Holographic Time Portal clock")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        theme.changed.connect(self.update)

    def sizeHint(self) -> QSize:
        return QSize(560, 430)

    # ------------------------------------------------------------------ updates
    def set_time(self, now: datetime) -> None:
        self._now = now
        self.update()

    def set_phase(self, phase: float) -> None:
        self._phase = float(phase)
        self.update()

    def set_timezone_label(self, text: str) -> None:
        self._timezone_label = str(text).upper()
        self.update()

    # -------------------------------------------------------------------- paint
    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        w, h = float(self.width()), float(self.height())
        if w < 10 or h < 10:
            return
        cx, cy = w * 0.5, h * 0.46
        R = min(w * 0.345, h * 0.385, 178.0)
        if R < 30:
            return
        t = self.theme.tokens
        dark = self.theme.resolved == "dark"
        cyan = QColor(str(t["accent"]))
        violet = QColor(str(t["accent2"]))
        hot = QColor(str(t["hot"]))
        ink = QColor(str(t["text_strong"]))
        phase = self._phase

        # ---------------------------------------------------- ambient halo
        halo = QRadialGradient(QPointF(cx, cy), R * 2.05)
        halo.setColorAt(0.0, _alpha(violet if dark else QColor("#5B8CFF"), 112 if dark else 54))
        halo.setColorAt(0.38, _alpha(cyan, 54 if dark else 26))
        halo.setColorAt(0.72, _alpha(QColor("#254CFF"), 20 if dark else 8))
        halo.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(halo)
        p.drawEllipse(QPointF(cx, cy), R * 2.08, R * 2.08)

        # ---------------------------------------------------- orbital rings (back)
        rings = (
            (1.46, 0.38, -24.0, cyan, 1.7, 155, 0.31, 0.0),
            (1.30, 0.46, 52.0, violet, 2.0, 170, -0.22, 2.1),
            (1.15, 0.27, -64.0, hot, 1.45, 140, 0.42, 4.2),
            (1.52, 0.56, 20.0, cyan, 0.9, 66, -0.16, 5.3),
        )
        for rx_s, ry_s, rot, col, width, alpha, speed, offset in rings:
            self._ring(p, cx, cy, R * rx_s, R * ry_s, rot, col, width, alpha)
            theta = phase * speed + offset
            sat = self._orbit_point(cx, cy, R * rx_s, R * ry_s, rot, theta)
            glow = QRadialGradient(sat, 17.0)
            glow.setColorAt(0.0, _alpha(col, 240))
            glow.setColorAt(0.32, _alpha(col, 120))
            glow.setColorAt(1.0, _alpha(col, 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(glow)
            p.drawEllipse(sat, 17.0, 17.0)
            p.setBrush(_alpha(ink, 235))
            p.drawEllipse(sat, 2.4, 2.4)

        # ---------------------------------------------------- outer dial ticks
        tick_color = _alpha(cyan if dark else QColor("#006FAF"), 135 if dark else 140)
        for i in range(60):
            angle = math.radians(i * 6.0 - 90.0)
            major = i % 5 == 0
            r0 = R * (1.61 if major else 1.635)
            r1 = R * (1.70 if major else 1.668)
            p.setPen(QPen(_alpha(tick_color, 210 if major else 85), 1.8 if major else 0.9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(cx + math.cos(angle) * r0, cy + math.sin(angle) * r0), QPointF(cx + math.cos(angle) * r1, cy + math.sin(angle) * r1))
        p.setPen(QPen(_alpha(cyan, 42), 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QPointF(cx, cy), R * 1.76, R * 1.76)

        # ---------------------------------------------------- holographic sphere
        sphere = QPainterPath()
        sphere.addEllipse(QPointF(cx, cy), R, R)
        p.save()
        p.setClipPath(sphere)
        body = QRadialGradient(QPointF(cx - R * 0.32, cy - R * 0.38), R * 1.48)
        if dark:
            body.setColorAt(0.0, QColor(103, 205, 255, 120))
            body.setColorAt(0.28, QColor(57, 100, 232, 108))
            body.setColorAt(0.58, QColor(35, 30, 106, 194))
            body.setColorAt(0.88, QColor(9, 13, 38, 234))
            body.setColorAt(1.0, QColor(4, 9, 25, 248))
        else:
            body.setColorAt(0.0, QColor(255, 255, 255, 235))
            body.setColorAt(0.30, QColor(173, 228, 255, 190))
            body.setColorAt(0.60, QColor(113, 151, 244, 150))
            body.setColorAt(0.90, QColor(42, 77, 166, 160))
            body.setColorAt(1.0, QColor(20, 43, 108, 186))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(body)
        p.drawEllipse(QPointF(cx, cy), R, R)

        # Holographic latitude / longitude wireframe clipped to sphere.
        grid_pen = QPen(_alpha(ink if not dark else QColor("#B8ECFF"), 42 if dark else 52), 1.0)
        p.setPen(grid_pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for lat_deg in (-60, -30, 0, 30, 60):
            lat = math.radians(lat_deg)
            rx = R * math.cos(lat)
            ry = max(2.0, R * 0.19 * (1.0 - abs(math.sin(lat)) * 0.22))
            y_lat = cy - R * math.sin(lat) * 0.93
            p.drawEllipse(QPointF(cx, y_lat), rx, ry)
        for lon_deg in range(0, 180, 30):
            lon = math.radians(lon_deg + (phase * 4.0) % 360.0)
            rx = abs(R * math.cos(lon))
            p.setPen(QPen(_alpha(ink if not dark else QColor("#B8ECFF"), 34 if dark else 40), 1.0))
            p.drawEllipse(QPointF(cx, cy), max(1.0, rx), R)
        # Scanline sweep, like a slowly turning hologram projector.
        sweep_y = cy - R + (phase * 26.0) % (2 * R)
        scan = QLinearGradient(0, sweep_y - 20, 0, sweep_y + 20)
        scan.setColorAt(0.0, _alpha(cyan, 0))
        scan.setColorAt(0.55, _alpha(cyan, 44 if dark else 26))
        scan.setColorAt(1.0, _alpha(cyan, 0))
        p.fillRect(QRectF(cx - R, sweep_y - 20, 2 * R, 40), scan)

        # Glass reflection near the top-left.
        reflection = QRadialGradient(QPointF(cx - R * 0.35, cy - R * 0.47), R * 0.55)
        reflection.setColorAt(0.0, QColor(255, 255, 255, 112 if dark else 168))
        reflection.setColorAt(0.55, QColor(255, 255, 255, 24 if dark else 54))
        reflection.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.setBrush(reflection)
        p.drawEllipse(QPointF(cx - R * 0.1, cy - R * 0.1), R * 1.15, R * 1.1)
        p.restore()

        # Sphere rim
        rim = QLinearGradient(cx - R, cy - R, cx + R, cy + R)
        rim.setColorAt(0.0, _alpha(cyan, 235))
        rim.setColorAt(0.45, _alpha(QColor("#D6FAFF") if dark else QColor("#FFFFFF"), 220))
        rim.setColorAt(1.0, _alpha(hot if dark else violet, 215))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QBrush(rim), 2.2))
        p.drawEllipse(QPointF(cx, cy), R, R)

        # Front arcs give the rings real depth over the sphere.
        self._front_arc(p, cx, cy, R * 1.46, R * 0.38, -24.0, 18, 162, _alpha(cyan, 236), 2.2)
        self._front_arc(p, cx, cy, R * 1.30, R * 0.46, 52.0, 200, 342, _alpha(violet if dark else QColor("#6C57E8"), 238), 2.4)
        self._front_arc(p, cx, cy, R * 1.15, R * 0.27, -64.0, 8, 116, _alpha(hot if dark else QColor("#D53F9A"), 224), 1.6)

        # Orbital glints
        for i, (rx_s, ry_s, rot, col, speed, offset) in enumerate(((1.70, 0.28, 35.0, cyan, 0.12, 1.0), (1.34, 0.72, -18.0, violet, -0.08, 3.5))):
            pos = self._orbit_point(cx, cy, R * rx_s, R * ry_s, rot, phase * speed + offset)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_alpha(col, 120 if dark else 75))
            p.drawEllipse(pos, R * 0.027, R * 0.027)

        # ---------------------------------------------------- projected time
        local = self._now
        time_text = local.strftime("%H:%M")
        center_y = cy - R * 0.015
        font = display_font(max(28, int(R * 0.445)), QFont.Weight.Bold, numeric=True)
        path = QPainterPath()
        path.addText(0, 0, font, time_text)
        bounds = path.boundingRect()
        path.translate(cx - bounds.center().x(), center_y - bounds.center().y())
        # soft projected glow on dark / cool porcelain rim on light
        p.setPen(Qt.PenStyle.NoPen)
        if dark:
            p.setBrush(_alpha(cyan, 76))
            p.drawPath(path.translated(0, 1.5))
        else:
            p.setBrush(QColor(255, 255, 255, 175))
            p.drawPath(path.translated(0, 2.2))
        fill = QLinearGradient(cx - R * 0.6, cy - R * 0.35, cx + R * 0.6, cy + R * 0.35)
        if dark:
            fill.setColorAt(0.0, QColor("#FFFFFF"))
            fill.setColorAt(0.50, QColor("#C5F8FF"))
            fill.setColorAt(1.0, QColor("#B8B3FF"))
        else:
            fill.setColorAt(0.0, QColor("#061A38"))
            fill.setColorAt(0.50, QColor("#0A3F78"))
            fill.setColorAt(1.0, QColor("#3439A8"))
        p.setBrush(fill)
        p.drawPath(path)

        # seconds and meridiem / timezone caption above
        sec_font = display_font(max(15, int(R * 0.145)), QFont.Weight.DemiBold, numeric=True)
        sec_text = local.strftime("%S")
        fm = QFontMetricsF(sec_font)
        sec_w = fm.horizontalAdvance(sec_text)
        sec_y = cy + R * 0.48
        p.setFont(sec_font)
        p.setPen(_alpha(cyan if dark else QColor("#074C9E"), 240 if dark else 235))
        p.drawText(QPointF(cx - sec_w / 2, sec_y), sec_text)
        p.setFont(text_font(max(9, int(R * 0.068)), QFont.Weight.DemiBold))
        p.setPen(_alpha(ink, 130 if dark else 170))
        cap = f"{self._timezone_label}   ·   {local.strftime('%p')}"
        cap_w = QFontMetricsF(p.font()).horizontalAdvance(cap)
        p.drawText(QPointF(cx - cap_w / 2, cy - R * 0.59), cap)
        # small orbital stylised glyph between caption and digits
        p.setPen(QPen(_alpha(cyan, 140), 1.2))
        p.setBrush(_alpha(cyan, 34))
        p.drawEllipse(QPointF(cx, cy - R * 0.40), R * 0.035, R * 0.035)
        p.setPen(Qt.PenStyle.NoPen)

        # Particles on the back orbits.
        for i in range(14):
            a = i * 2.399 + phase * (0.025 + (i % 5) * 0.007)
            radius = R * (1.13 + (i % 7) * 0.087)
            px = cx + math.cos(a) * radius
            py = cy + math.sin(a) * radius * 0.59
            if (px - w / 2) ** 2 + (py - h / 2) ** 2 > (min(w, h) * 0.49) ** 2:
                continue
            twinkle = 0.45 + 0.55 * math.sin(phase * 1.1 + i) ** 2 if dark else 0.45
            p.setBrush(_alpha(ink if dark else cyan, int((45 + (i % 4) * 24) * twinkle)))
            p.drawEllipse(QPointF(px, py), 1.0 + (i % 3) * 0.45, 1.0 + (i % 3) * 0.45)

    # ------------------------------------------------------------------ helpers
    def _ring(self, p: QPainter, cx: float, cy: float, rx: float, ry: float, rot: float, color: QColor, width: float, alpha: int) -> None:
        p.save()
        p.translate(cx, cy)
        p.rotate(rot)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(_alpha(color, alpha), width))
        p.drawEllipse(QPointF(0, 0), rx, ry)
        p.restore()

    def _front_arc(self, p: QPainter, cx: float, cy: float, rx: float, ry: float, rot: float, start: float, end: float, color: QColor, width: float) -> None:
        p.save()
        p.translate(cx, cy)
        p.rotate(rot)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(QRectF(-rx, -ry, rx * 2, ry * 2), int(start * 16), int((end - start) * 16))
        p.restore()

    @staticmethod
    def _orbit_point(cx: float, cy: float, rx: float, ry: float, rot: float, theta: float) -> QPointF:
        x = rx * math.cos(theta)
        y = ry * math.sin(theta)
        r = math.radians(rot)
        return QPointF(cx + x * math.cos(r) - y * math.sin(r), cy + x * math.sin(r) + y * math.cos(r))
