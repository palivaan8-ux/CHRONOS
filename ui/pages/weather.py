"""Weather Clock: painted living skies, a manual atmosphere studio and opt-in live sync."""
from __future__ import annotations

import math
import threading
from datetime import datetime

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import (
    QDoubleSpinBox, QFrame, QGridLayout, QHBoxLayout, QLineEdit, QPushButton, QSizePolicy, QSpinBox,
    QVBoxLayout, QWidget,
)

from services.weather_service import CONDITION_KEYS, CONDITIONS, WeatherError
from ..theme import display_font
from ..widgets import PageScroll, Segmented, card, divider, eyebrow, label, page_header, repolish

CONDITION_CHOICES = (
    ("clear", "Clear"), ("partly-cloudy", "Partly cloudy"), ("cloudy", "Overcast"), ("rain", "Rain"),
    ("thunder", "Thunder"), ("snow", "Snow"), ("fog", "Fog"), ("wind", "Windy"),
)


class _SyncBridge(QObject):
    succeeded = Signal(object)
    failed = Signal(str)


class WeatherScene(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.condition = "clear"
        self.phase = 0.0
        self.daytime = True
        self.setMinimumHeight(330)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setAccessibleName("Animated weather scene")
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, False)

    def set_state(self, condition: str, daytime: bool = True, phase: float | None = None) -> None:
        changed = condition != self.condition or daytime != self.daytime
        self.condition = condition if condition in CONDITIONS else "clear"
        self.daytime = bool(daytime)
        if phase is not None:
            self.phase = float(phase)
        if changed or phase is not None:
            self.update()

    def set_phase(self, phase: float) -> None:
        self.phase = float(phase)
        self.update()

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _stars(p: QPainter, w: float, h: float, count: int = 70) -> None:
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(count):
            x = (i * 137.51 + 19.0) % w
            y = (i * 83.73 + 11.0) % (h * 0.7)
            alpha = 70 + (i * 29) % 170
            p.setBrush(QColor(220, 238, 255, alpha))
            r = 0.55 + (i % 5) * 0.28
            p.drawEllipse(QPointF(x, y), r, r)

    @staticmethod
    def _sun(p: QPainter, cx: float, cy: float, radius: float, inner: str = "#FFF4C8", outer: str = "#FFB648") -> None:
        glow = QRadialGradient(QPointF(cx, cy), radius * 4.3)
        glow.setColorAt(0.0, QColor(255, 229, 158, 210))
        glow.setColorAt(0.28, QColor(255, 196, 99, 100))
        glow.setColorAt(0.62, QColor(255, 170, 80, 28))
        glow.setColorAt(1.0, QColor(255, 160, 60, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(glow)
        p.drawEllipse(QPointF(cx, cy), radius * 4.4, radius * 4.4)
        disc = QRadialGradient(QPointF(cx - radius * 0.25, cy - radius * 0.3), radius * 1.6)
        disc.setColorAt(0.0, QColor("#FFFDF0"))
        disc.setColorAt(0.55, QColor(inner))
        disc.setColorAt(1.0, QColor(outer))
        p.setBrush(disc)
        p.drawEllipse(QPointF(cx, cy), radius, radius)

    @staticmethod
    def _moon(p: QPainter, cx: float, cy: float, radius: float) -> None:
        glow = QRadialGradient(QPointF(cx, cy), radius * 4.0)
        glow.setColorAt(0.0, QColor(190, 220, 255, 110))
        glow.setColorAt(0.45, QColor(130, 175, 255, 34))
        glow.setColorAt(1.0, QColor(100, 150, 255, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(glow)
        p.drawEllipse(QPointF(cx, cy), radius * 4.1, radius * 4.1)
        p.setBrush(QColor("#EAF2FF"))
        p.drawEllipse(QPointF(cx, cy), radius, radius)
        p.setBrush(QColor("#C6D8F7"))
        for dx, dy, r in ((-0.28, -0.22, 0.2), (0.26, 0.12, 0.15), (-0.1, 0.36, 0.11)):
            p.drawEllipse(QPointF(cx + dx * radius, cy + dy * radius), r * radius, r * radius)

    @staticmethod
    def _cloud(p: QPainter, cx: float, cy: float, scale: float, color: QColor) -> None:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        shapes = (
            (-72, 8, 66, 27), (-28, -9, 48, 37), (22, -23, 56, 44), (70, -4, 50, 32), (30, 15, 94, 27), (-30, 16, 70, 25),
        )
        for dx, dy, rx, ry in shapes:
            p.drawEllipse(QPointF(cx + dx * scale, cy + dy * scale), rx * scale, ry * scale)

    @staticmethod
    def _hills(p: QPainter, w: float, h: float, color: QColor, lift: float = 0.0) -> None:
        path = QPainterPath()
        path.moveTo(0, h)
        path.lineTo(0, h * (0.78 - lift))
        path.cubicTo(w * 0.17, h * (0.68 - lift), w * 0.28, h * (0.82 - lift), w * 0.48, h * (0.77 - lift))
        path.cubicTo(w * 0.68, h * (0.72 - lift), w * 0.80, h * (0.84 - lift), w, h * (0.74 - lift))
        path.lineTo(w, h)
        path.closeSubpath()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawPath(path)

    # -------------------------------------------------------------------- paint
    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        if w < 10 or h < 10:
            return
        rect = QRectF(0, 0, w, h)
        clip = QPainterPath()
        clip.addRoundedRect(rect, 20, 20)
        p.setClipPath(clip)
        day = self.daytime
        phase = self.phase
        cond = self.condition

        if cond == "clear":
            stops = ((0.0, "#082E73"), (0.5, "#2C85D8"), (1.0, "#B2E1FA")) if day else ((0.0, "#020617"), (0.55, "#0B1B42"), (1.0, "#253A78"))
        elif cond == "partly-cloudy":
            stops = ((0.0, "#184580"), (0.55, "#5598CE"), (1.0, "#CFE5F5")) if day else ((0.0, "#071025"), (0.55, "#132950"), (1.0, "#2D4776"))
        elif cond == "cloudy":
            stops = ((0.0, "#24364D"), (0.55, "#4B647D"), (1.0, "#92A7B9")) if day else ((0.0, "#0B1322"), (0.55, "#1A2A41"), (1.0, "#364B61"))
        elif cond == "rain":
            stops = ((0.0, "#112338"), (0.55, "#29475E"), (1.0, "#53748A")) if day else ((0.0, "#050D19"), (0.55, "#112238"), (1.0, "#243B50"))
        elif cond == "thunder":
            stops = ((0.0, "#120B28"), (0.55, "#2A1C49"), (1.0, "#443563"))
        elif cond == "snow":
            stops = ((0.0, "#496B9C"), (0.55, "#89A9CF"), (1.0, "#D5E5F4")) if day else ((0.0, "#09152D"), (0.55, "#1A3155"), (1.0, "#3B5B82"))
        elif cond == "fog":
            stops = ((0.0, "#5E7284"), (0.55, "#98A8B4"), (1.0, "#D2DBE1")) if day else ((0.0, "#12202B"), (0.55, "#263844"), (1.0, "#4B5E69"))
        else:  # wind
            stops = ((0.0, "#12557D"), (0.55, "#4DA7C8"), (1.0, "#C6E8E6")) if day else ((0.0, "#061725"), (0.55, "#10363F"), (1.0, "#285860"))
        grad = QLinearGradient(0, 0, 0, h)
        for pos, color in stops:
            grad.setColorAt(pos, QColor(color))
        p.fillRect(rect, grad)

        # ------------------------------------------------------------ clear
        if cond == "clear":
            if day:
                self._sun(p, w * 0.77, h * 0.25, 39)
                # warm horizon haze
                haze = QRadialGradient(QPointF(w * 0.78, h * 0.3), w * 0.48)
                haze.setColorAt(0.0, QColor(255, 229, 155, 70))
                haze.setColorAt(1.0, QColor(255, 229, 155, 0))
                p.fillRect(rect, haze)
                self._hills(p, w, h, QColor(16, 83, 123, 205), 0.0)
                self._hills(p, w, h, QColor(7, 45, 82, 235), -0.07)
            else:
                self._stars(p, w, h, 86)
                self._moon(p, w * 0.77, h * 0.25, 32)
                self._hills(p, w, h, QColor(12, 28, 68, 230), 0.0)
                self._hills(p, w, h, QColor(3, 11, 32), -0.07)
            # drifting thin cirrus
            for i, (yy, sc) in enumerate(((0.42, 0.42), (0.58, 0.32))):
                x = ((phase * (5 + i * 2) + i * 260) % (w + 260)) - 130
                self._cloud(p, x, h * yy, sc, QColor(255, 255, 255, 30 if not day else 46))

        # ---------------------------------------------------- partly cloudy
        elif cond == "partly-cloudy":
            if day:
                self._sun(p, w * 0.73, h * 0.24, 36)
            else:
                self._stars(p, w, h, 68)
                self._moon(p, w * 0.73, h * 0.24, 29)
            for i, (yy, sc, speed, alpha) in enumerate(((0.28, 0.55, 3.0, 100), (0.55, 0.9, 7.0, 248), (0.72, 0.65, 4.0, 155))):
                span = w + 360 * sc
                x = ((phase * speed + i * 330) % span) - 180 * sc
                col = QColor(238, 245, 255, alpha) if day else QColor(140, 165, 205, min(alpha, 190))
                self._cloud(p, x, h * yy, sc, col)
            self._hills(p, w, h, QColor(22, 77, 118, 170) if day else QColor(4, 13, 34, 230), -0.03)
            self._hills(p, w, h, QColor(8, 42, 74, 230) if day else QColor(2, 8, 24), -0.1)

        # --------------------------------------------------------- overcast
        elif cond == "cloudy":
            layers = ((0.26, 0.75, 4.0, 110), (0.45, 1.08, 7.0, 178), (0.65, 0.92, 5.0, 225), (0.84, 0.75, 3.0, 160))
            for i, (yy, sc, speed, alpha) in enumerate(layers):
                span = w + 380 * sc
                x = ((phase * speed + i * 271) % span) - 190 * sc
                col = QColor(225, 235, 245, alpha) if day else QColor(135, 155, 185, min(alpha, 170))
                self._cloud(p, x, h * yy, sc, col)
                x2 = ((phase * speed * 0.6 + i * 411 + 320) % span) - 190 * sc
                self._cloud(p, x2, h * (yy - 0.08), sc * 0.7, col)
            self._hills(p, w, h, QColor(24, 47, 68, 230) if day else QColor(5, 11, 22, 245), -0.06)

        # -------------------------------------------------------------- rain
        elif cond == "rain":
            for i, (yy, sc, speed, alpha) in enumerate(((0.16, 0.85, 3.0, 135), (0.34, 1.12, 5.0, 215), (0.29, 0.85, 7.0, 205), (0.48, 0.68, 4.0, 150))):
                span = w + 380 * sc
                x = ((phase * speed + i * 309) % span) - 180 * sc
                col = QColor(100, 126, 158, min(alpha, 210)) if i == 0 else QColor(64, 88, 116, min(alpha, 225))
                self._cloud(p, x, h * yy, sc, col)
            rain_speed = 430.0
            p.setPen(Qt.PenStyle.NoPen)
            for i in range(95):
                x = (i * 71.37 + (i % 7) * 13.0) % (w + 40) - 20
                base = (i * 97.13) % (h + 30)
                y = (base + phase * rain_speed * (0.72 + (i % 5) * 0.08)) % (h + 30) - 15
                length = 9.0 + (i % 5) * 3.2
                alpha = 50 + (i % 4) * 22
                p.setPen(QPen(QColor(185, 220, 250, alpha), 1.15))
                p.drawLine(QPointF(x, y), QPointF(x - 3.6, y + length))
            # wet ground shimmer
            ground = QLinearGradient(0, h * 0.84, 0, h)
            ground.setColorAt(0.0, QColor(6, 16, 30, 0))
            ground.setColorAt(1.0, QColor(5, 14, 28, 190))
            p.fillRect(QRectF(0, h * 0.84, w, h * 0.16), ground)
            p.setPen(QPen(QColor(160, 210, 240, 44), 1.2))
            for i in range(12):
                y = h * (0.89 + (i % 4) * 0.026)
                x = (i * 113.0 + 35) % w
                p.drawLine(QPointF(x, y), QPointF(x + 24 + (i % 3) * 10, y))

        # ----------------------------------------------------------- thunder
        elif cond == "thunder":
            for i, (yy, sc, speed, alpha) in enumerate(((0.14, 0.9, 2.0, 130), (0.3, 1.16, 4.0, 225), (0.4, 0.8, 6.0, 210))):
                span = w + 380 * sc
                x = ((phase * speed + i * 317) % span) - 180 * sc
                self._cloud(p, x, h * yy, sc, QColor(30, 23, 55, alpha))
            flash = max(0.0, math.sin(phase * 1.3)) ** 10
            if flash > 0.04:
                p.fillRect(rect, QColor(215, 225, 255, int(86 * flash)))
                bolt = QPainterPath()
                bx, by = w * 0.58, h * 0.16
                pts = ((0, 0), (-34, 88), (-4, 84), (-48, 188), (-10, 162), (-52, 268), (16, 138), (-24, 140), (26, 72), (4, 76))
                bolt.moveTo(bx, by)
                for dx, dy in pts[1:]:
                    bolt.lineTo(bx + dx, by + dy)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(QColor(190, 170, 255, int(120 * flash)), 9.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
                p.drawPath(bolt)
                p.setPen(QPen(QColor(255, 248, 205, int(255 * flash)), 3.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
                p.drawPath(bolt)
            for i in range(80):
                x = (i * 79.7 + (i % 9) * 11) % (w + 40) - 20
                y = ((i * 101.3) + phase * 470.0 * (0.75 + (i % 4) * 0.08)) % (h + 30) - 15
                p.setPen(QPen(QColor(180, 205, 245, 55 + (i % 4) * 22), 1.2))
                p.drawLine(QPointF(x, y), QPointF(x - 5, y + 17))
            self._hills(p, w, h, QColor(12, 9, 28, 235), -0.03)

        # -------------------------------------------------------------- snow
        elif cond == "snow":
            self._hills(p, w, h, QColor(200, 224, 246, 150) if day else QColor(70, 102, 148, 150), 0.0)
            self._hills(p, w, h, QColor(241, 248, 255, 230) if day else QColor(155, 187, 224, 195), -0.09)
            for i, (yy, sc, speed, alpha) in enumerate(((0.17, 0.78, 2.0, 130), (0.3, 1.0, 4.0, 185))):
                span = w + 360 * sc
                x = ((phase * speed + i * 311) % span) - 180 * sc
                self._cloud(p, x, h * yy, sc, QColor(214, 229, 246, alpha))
            p.setPen(Qt.PenStyle.NoPen)
            for i in range(105):
                speed = 28.0 + (i % 6) * 10.0
                x = (i * 67.3 + math.sin(phase * (0.6 + (i % 4) * 0.1) + i) * 22.0 + phase * 8.0 * (i % 3)) % w
                y = ((i * 93.1) + phase * speed) % (h + 12) - 6
                r = 1.1 + (i % 5) * 0.55
                p.setBrush(QColor(255, 255, 255, 125 + (i % 5) * 22))
                p.drawEllipse(QPointF(x, y), r, r)

        # --------------------------------------------------------------- fog
        elif cond == "fog":
            light = QRadialGradient(QPointF(w * 0.3, h * 0.25), w * 0.4)
            light.setColorAt(0.0, QColor(255, 244, 214, 100 if day else 55))
            light.setColorAt(1.0, QColor(255, 244, 214, 0))
            p.fillRect(rect, light)
            self._hills(p, w, h, QColor(40, 66, 82, 80) if day else QColor(9, 21, 30, 160), 0.03)
            self._hills(p, w, h, QColor(31, 53, 69, 120) if day else QColor(5, 13, 22, 200), -0.1)
            fog_col = QColor(235, 242, 247) if day else QColor(156, 180, 192)
            for i in range(7):
                y = h * (0.16 + i * 0.125)
                a = 28 + (i % 3) * 16
                shift = math.sin(phase * (0.22 + i * 0.035) + i * 1.3) * w * 0.06 + phase * (4.0 + (i % 3) * 2.5)
                x = ((i * 191.0 + shift) % (w + 360)) - 240
                bw = w * (0.58 + (i % 4) * 0.12)
                col = QColor(fog_col)
                col.setAlpha(a)
                p.setBrush(col)
                p.setPen(Qt.PenStyle.NoPen)
                p.drawRoundedRect(QRectF(x, y, bw, h * (0.065 + (i % 3) * 0.018)), h * 0.04, h * 0.04)
                p.drawRoundedRect(QRectF(x + bw * 0.5, y - 6, bw * 0.55, h * 0.05), h * 0.03, h * 0.03)

        # -------------------------------------------------------------- wind
        else:
            if day:
                self._sun(p, w * 0.2, h * 0.23, 30, "#FFFBE0", "#FFD47D")
            else:
                self._stars(p, w, h, 54)
                self._moon(p, w * 0.2, h * 0.23, 25)
            self._hills(p, w, h, QColor(22, 99, 112, 160) if day else QColor(4, 23, 30, 220), 0.01)
            self._hills(p, w, h, QColor(10, 65, 82, 230) if day else QColor(2, 14, 21), -0.12)
            for i in range(8):
                yy = h * (0.22 + i * 0.085)
                length = w * (0.26 + (i % 3) * 0.11)
                start = ((phase * (85.0 + (i % 4) * 35.0) + i * 131.0) % (w + length + 120)) - length - 30
                path = QPainterPath()
                path.moveTo(start, yy)
                path.cubicTo(start + length * 0.34, yy - 14, start + length * 0.42, yy + 18, start + length * 0.68, yy - 2)
                path.cubicTo(start + length * 0.9, yy - 18, start + length * 0.96, yy - 26, start + length * 1.05, yy - 20)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(QColor(235, 250, 255, 56 + (i % 3) * 38), 1.6 + (i % 3) * 0.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawPath(path)
            for i in range(9):
                # drifting leaves
                x = ((i * 173.0 + phase * (120 + i * 9)) % (w + 60)) - 30
                y = h * (0.38 + (i % 5) * 0.1) + math.sin(phase * 1.4 + i) * 24
                col = QColor(255, 190, 86, 220) if i % 2 == 0 else QColor(124, 230, 188, 220)
                p.save()
                p.translate(x, y)
                p.rotate(math.sin(phase * 2.0 + i) * 50 + (i * 33) % 180)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(col)
                p.drawEllipse(QPointF(0, 0), 7.0 + i % 3, 3.2)
                p.restore()

        # subtle vignette for text legibility at the bottom
        vignette = QLinearGradient(0, h * 0.68, 0, h)
        vignette.setColorAt(0.0, QColor(4, 8, 18, 0))
        vignette.setColorAt(1.0, QColor(4, 8, 18, 96))
        p.fillRect(QRectF(0, h * 0.68, w, h * 0.32), vignette)


class WeatherPage(PageScroll):
    def __init__(self, controller, theme, parent=None) -> None:
        super().__init__(parent, margins=(30, 22, 30, 28), spacing=16)
        self.controller = controller
        self.theme = theme
        self.weather = controller.weather
        self._condition_key = "clear"
        self._phase = 0.0
        self._daytime = True
        self._sync_pending = False
        self._sync_thread: threading.Thread | None = None
        # True once the user types their own lookup. Until then the live city
        # field follows the applied atmosphere so a manual Reykjavik is not
        # silently synced as the old default city.
        self._live_city_edited = False
        self._bridge = _SyncBridge(self)
        self._bridge.succeeded.connect(self._on_live_success)
        self._bridge.failed.connect(self._on_live_failure)

        self.content.addWidget(page_header(
            "Weather Clock",
            "A living sky that follows your day. Compose an atmosphere by hand, or opt in to a real forecast when you choose.",
            "ATMOSPHERE OBSERVATORY",
        ))

        # ------------------------------------------------------------ hero scene
        hero = QFrame()
        hero.setProperty("role", "hero")
        hbox = QHBoxLayout(hero)
        hbox.setContentsMargins(14, 14, 24, 14)
        hbox.setSpacing(22)
        self.scene = WeatherScene()
        self.scene.setMinimumWidth(420)
        hbox.addWidget(self.scene, 6)

        info = QVBoxLayout()
        info.setContentsMargins(0, 10, 0, 8)
        info.setSpacing(2)
        top = QHBoxLayout()
        self.location_label = label("", "eyebrow")
        top.addWidget(self.location_label, 1)
        self.source_pill = label("Manual atmosphere", "pill")
        top.addWidget(self.source_pill)
        info.addLayout(top)
        self.city_name = label("Redmond", "h2")
        self.city_name.setFont(display_font(30, QFont.Weight.Bold))
        info.addWidget(self.city_name)
        self.condition_label = label("Clear skies", "accent")
        self.condition_label.setFont(display_font(16, QFont.Weight.DemiBold))
        info.addWidget(self.condition_label)
        self.temp_label = label("22°C", "h1")
        self.temp_label.setFont(display_font(76, QFont.Weight.Bold, numeric=True))
        info.addWidget(self.temp_label)
        self.summary_label = label("", "muted", wrap=True)
        info.addWidget(self.summary_label)
        info.addSpacing(6)
        info.addWidget(divider())
        info.addSpacing(4)
        metrics = QHBoxLayout()
        metrics.setSpacing(14)
        self.high_low_label = self._metric(metrics, "HIGH / LOW", "—")
        self.humidity_label = self._metric(metrics, "HUMIDITY", "—")
        self.wind_label = self._metric(metrics, "WIND", "—")
        info.addLayout(metrics)
        info.addSpacing(4)
        self.advice_label = label("", "body", wrap=True)
        info.addWidget(self.advice_label)
        info.addStretch(1)
        self.updated_label = label("", "caption", wrap=True)
        info.addWidget(self.updated_label)
        hbox.addLayout(info, 5)
        self.content.addWidget(hero)

        # ---------------------------------------------------------- below cards
        row = QHBoxLayout()
        row.setSpacing(16)

        manual, ml = card(margins=(22, 18, 22, 18), spacing=8)
        mh = QHBoxLayout()
        mh.addWidget(eyebrow("ATMOSPHERE STUDIO · MANUAL"))
        mh.addStretch(1)
        ml.addLayout(mh)
        mh2 = QHBoxLayout()
        mh2.addWidget(label("Direct the sky", "h3"))
        mh2.addStretch(1)
        self.unit_seg = Segmented(["°C", "°F"], current="°C")
        self.unit_seg.changed.connect(self.change_unit)
        mh2.addWidget(self.unit_seg)
        ml.addLayout(mh2)
        ml.addWidget(label("Design any sky you like. Manual mode never contacts the network.", "caption", wrap=True))
        form = QGridLayout()
        form.setHorizontalSpacing(8)
        form.setVerticalSpacing(6)
        self.city_edit = self._line_edit("City", "weatherCityEdit")
        self.region_edit = self._line_edit("Region / state", "weatherRegionEdit")
        self.country_edit = self._line_edit("Country", "weatherCountryEdit")
        for col, (title, field) in enumerate((("CITY", self.city_edit), ("REGION", self.region_edit), ("COUNTRY", self.country_edit))):
            form.addWidget(label(title, "faint"), 0, col)
            form.addWidget(field, 1, col)
        form.addWidget(label("CONDITION", "faint"), 2, 0, 1, 3)
        chips = QWidget()
        chips.setObjectName("Transparent")
        chip_layout = QGridLayout(chips)
        chip_layout.setContentsMargins(0, 0, 0, 2)
        chip_layout.setHorizontalSpacing(6)
        chip_layout.setVerticalSpacing(5)
        button_group = []
        self.condition_buttons: dict[str, QPushButton] = {}
        for index, (key, text) in enumerate(CONDITION_CHOICES):
            button = QPushButton(text)
            button.setProperty("role", "chip")
            button.setCheckable(True)
            button.setFixedHeight(29)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setAccessibleName(f"Manual condition {text}")
            button.clicked.connect(lambda checked=False, k=key: self._select_condition(k))
            self.condition_buttons[key] = button
            chip_layout.addWidget(button, index // 4, index % 4)
            button_group.append(button)
        self._condition_buttons_list = button_group
        form.addWidget(chips, 3, 0, 1, 3)

        self.temp_spin = QDoubleSpinBox()
        self.temp_spin.setDecimals(1)
        self.temp_spin.setRange(-90, 60)
        self.temp_spin.setSingleStep(1.0)
        self.temp_spin.setSuffix(" °C")
        self.temp_spin.setAccessibleName("Manual temperature")
        self.humidity_spin = QSpinBox()
        self.humidity_spin.setRange(0, 100)
        self.humidity_spin.setSuffix(" %")
        self.humidity_spin.setAccessibleName("Manual humidity")
        self.wind_spin = QDoubleSpinBox()
        self.wind_spin.setDecimals(1)
        self.wind_spin.setRange(0, 500)
        self.wind_spin.setSingleStep(1.0)
        self.wind_spin.setSuffix(" km/h")
        self.wind_spin.setAccessibleName("Manual wind in km per hour")
        for col, (title, field) in enumerate((("TEMPERATURE", self.temp_spin), ("HUMIDITY", self.humidity_spin), ("WIND", self.wind_spin))):
            form.addWidget(label(title, "faint"), 4, col)
            form.addWidget(field, 5, col)
        form.setColumnStretch(0, 1)
        form.setColumnStretch(1, 1)
        form.setColumnStretch(2, 1)
        ml.addLayout(form)
        action_row = QHBoxLayout()
        self.manual_error = label("", "error", wrap=True)
        action_row.addWidget(self.manual_error, 1)
        self.apply_button = QPushButton("Apply manual atmosphere")
        self.apply_button.setProperty("role", "primary")
        self.apply_button.setMinimumHeight(38)
        self.apply_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.apply_button.setObjectName("weatherApplyManualButton")
        self.apply_button.clicked.connect(self.apply_manual)
        action_row.addWidget(self.apply_button)
        ml.addLayout(action_row)
        row.addWidget(manual, 3)

        live, ll = card(margins=(22, 18, 22, 18), spacing=9)
        ll.addWidget(eyebrow("LIVE SKY · OPT-IN"))
        ll.addWidget(label("Pull a real forecast", "h3"))
        ll.addWidget(label("Optional and user-triggered. Pressing sync sends the city name to Open-Meteo's geocoding and forecast services. Nothing is sent until you press the button, and a failed request keeps your current atmosphere.", "caption", wrap=True))
        self.live_city = QLineEdit()
        self.live_city.setPlaceholderText("City to look up, e.g. Tokyo")
        self.live_city.setAccessibleName("Live weather city")
        self.live_city.setObjectName("weatherLiveCityEdit")
        self.live_city.textEdited.connect(self._on_live_city_edited)
        ll.addWidget(self.live_city)
        self.sync_button = QPushButton("Sync live weather")
        self.sync_button.setProperty("role", "accent2")
        self.sync_button.setMinimumHeight(40)
        self.sync_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.sync_button.setObjectName("weatherSyncLiveButton")
        self.sync_button.clicked.connect(self.sync_live)
        ll.addWidget(self.sync_button)
        self.sync_status = label("", "caption", wrap=True)
        self.sync_status.setObjectName("weatherSyncStatus")
        ll.addWidget(self.sync_status)
        ll.addStretch(1)
        row.addWidget(live, 2)
        self.content.addLayout(row)
        self.content.addStretch(1)

        now = datetime.now().astimezone()
        self._daytime = 7 <= now.hour < 19
        self._phase = 0.0
        self.refresh_ui(sync_controls=True)
        self.scene.set_state(self.weather.weather["condition"], self._daytime, 0.0)
        if self.weather.weather["source"].startswith("Open-Meteo"):
            self.sync_status.setText("Currently showing live Open-Meteo data. Sync again whenever you want a fresh reading.")
        else:
            self.sync_status.setText("Manual atmosphere active. Live sync is off until you ask for it.")

    def _metric(self, layout: QHBoxLayout, heading: str, value: str) -> QLabel:
        box = QVBoxLayout()
        box.setSpacing(2)
        box.addWidget(label(heading, "faint"))
        value_label = label(value, "h3")
        value_label.setFont(display_font(17, QFont.Weight.DemiBold, numeric=True))
        box.addWidget(value_label)
        layout.addLayout(box, 1)
        return value_label

    def _line_edit(self, placeholder: str, object_name: str) -> QLineEdit:
        edit = QLineEdit()
        edit.setPlaceholderText(placeholder)
        edit.setMaxLength(64)
        edit.setAccessibleName(placeholder)
        edit.setObjectName(object_name)
        return edit

    # ------------------------------------------------------------------- view
    def _update_condition_buttons(self) -> None:
        for key, button in self.condition_buttons.items():
            button.setChecked(key == self._condition_key)

    def _select_condition(self, key: str) -> None:
        if key in self.condition_buttons:
            self._condition_key = key
            self._update_condition_buttons()
            self.manual_error.setText("")

    def _sync_manual_controls(self) -> None:
        w = dict(self.weather.weather)
        unit = w["unit"]
        self.city_edit.setText(w["city"])
        self.region_edit.setText(w["region"])
        self.country_edit.setText(w["country"])
        self._condition_key = w["condition"]
        self._update_condition_buttons()
        self._set_temp_range(unit)
        self.temp_spin.setValue(float(w["temperature"]))
        self.humidity_spin.setValue(int(w["humidity"]))
        self.wind_spin.setValue(float(w["wind_kph"]))
        self.unit_seg.set_value("°C" if unit == "C" else "°F")
        if not self._live_city_edited or not self.live_city.text().strip():
            self.live_city.setText(w["city"])

    def _on_live_city_edited(self, _text: str) -> None:
        # textEdited is emitted only for user keystrokes, never for setText().
        self._live_city_edited = True

    def _set_temp_range(self, unit: str) -> None:
        if unit == "F":
            self.temp_spin.setRange(-130, 140)
            self.temp_spin.setSuffix(" °F")
        else:
            self.temp_spin.setRange(-90, 60)
            self.temp_spin.setSuffix(" °C")

    def refresh_ui(self, *, sync_controls: bool = True) -> None:
        w = dict(self.weather.weather)
        info = CONDITIONS[w["condition"]]
        location = " · ".join(p.upper() for p in (w["region"], w["country"]) if p)
        self.location_label.setText(location or "YOUR ATMOSPHERE")
        self.city_name.setText(w["city"])
        self.condition_label.setText(info["label"])
        self.temp_label.setText(f"{w['temperature']:.0f}°{w['unit']}")
        self.summary_label.setText(info["summary"])
        self.high_low_label.setText(f"{w['high']:.0f}° / {w['low']:.0f}°")
        self.humidity_label.setText(f"{w['humidity']}%")
        self.wind_label.setText(self.weather.display_wind())
        self.advice_label.setText(info["advice"])
        self.source_pill.setText(w["source"])
        updated = datetime.fromtimestamp(w["updated_at"]).astimezone().strftime("%H:%M") if w.get("updated_at") else "—"
        self.updated_label.setText(f"Updated {updated} · {w['source']}")
        if sync_controls:
            self._sync_manual_controls()
        self.scene.set_state(w["condition"], self._daytime)

    # ----------------------------------------------------------------- actions
    def _select_condition_click(self, key: str) -> None:
        self._select_condition(key)

    def apply_manual(self) -> bool:
        self.manual_error.setText("")
        try:
            self.weather.update_manual(
                city=self.city_edit.text(), region=self.region_edit.text(), country=self.country_edit.text(),
                condition=self._condition_key, temperature=self.temp_spin.value(),
                humidity=self.humidity_spin.value(), wind_kph=self.wind_spin.value(),
            )
        except ValueError as exc:
            self.manual_error.setText(str(exc))
            return False
        self.refresh_ui(sync_controls=True)
        self.sync_status.setText("Manual atmosphere active. Live sync is off until you ask for it.")
        self.controller.show_toast(f"Atmosphere updated — {self.weather.condition_label}, {self.weather.weather['temperature']:.0f}{self.weather.degree()}")
        self.controller.on_weather_changed()
        return True

    def change_unit(self, choice: str) -> bool:
        unit = "F" if choice in ("°F", "F") else "C"
        try:
            self.weather.set_unit(unit)
        except ValueError as exc:
            self.manual_error.setText(str(exc))
            return False
        self._set_temp_range(unit)
        self.refresh_ui(sync_controls=True)
        self.sync_status.setText("Unit changed — every temperature was converted. Live sync stays off until you ask.")
        self.controller.on_weather_changed()
        return True

    def sync_live(self) -> None:
        if self._sync_pending:
            return
        query = self.live_city.text().strip() or str(self.weather.weather["city"])
        unit = str(self.weather.weather["unit"])
        self._sync_pending = True
        self.sync_button.setEnabled(False)
        self.sync_button.setText("Contacting Open-Meteo…")
        self.sync_status.setProperty("role", "caption")
        self.sync_status.setText(f"Requesting live conditions for {query}…")
        repolish(self.sync_status)
        self.controller.show_toast("Contacting Open-Meteo for live weather…")

        def work() -> None:
            try:
                data = self.weather.fetch_current(query, unit)
            except Exception as exc:  # noqa: BLE001 - reported to the UI, state stays untouched
                try:
                    self._bridge.failed.emit(str(exc))
                except RuntimeError:
                    pass
                return
            try:
                self._bridge.succeeded.emit(data)
            except RuntimeError:
                pass

        self._sync_thread = threading.Thread(target=work, name="chronos-weather-sync", daemon=True)
        self._sync_thread.start()

    def _finish_sync(self) -> None:
        self._sync_pending = False
        self.sync_button.setEnabled(True)
        self.sync_button.setText("Sync live weather")

    def _on_live_success(self, data: object) -> None:
        self._finish_sync()
        try:
            applied = self.weather.apply_live(dict(data))  # type: ignore[arg-type]
        except (WeatherError, TypeError, ValueError) as exc:
            self._on_live_failure(str(exc))
            return
        self.refresh_ui(sync_controls=True)
        if applied.get("city"):
            self.live_city.setText(str(applied["city"]))
            # The lookup now matches the applied reading; follow future manual cities again.
            self._live_city_edited = False
        self.sync_status.setText(f"Live now: {applied['city']}, {applied.get('region') or applied.get('country') or ''} · {self.weather.condition_label} · Open-Meteo.")
        self.controller.show_toast(f"Live weather received for {applied['city']}")
        self.controller.on_weather_changed()

    def _on_live_failure(self, message: str) -> None:
        self._finish_sync()
        self.sync_status.setText(f"Live sync unavailable: {message}. Your previous atmosphere was kept untouched.")
        self.controller.show_toast("Live sync failed — manual atmosphere kept.")

    def on_show(self) -> None:
        self.refresh_ui(sync_controls=not self._sync_pending)

    def on_tick(self, now: datetime, dt: float = 0.0) -> None:
        self._phase += dt
        daytime = 7 <= now.hour < 19
        self._daytime = daytime
        self.scene.set_state(self.weather.weather["condition"], daytime, self._phase)
