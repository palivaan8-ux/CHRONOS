"""Custom Clock Studio: a native-painted analog atelier with faces, palettes and presets."""
from __future__ import annotations

import math
from datetime import datetime

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import (
    QAbstractButton, QComboBox, QFrame, QHBoxLayout, QLineEdit, QPushButton, QSizePolicy, QSlider, QVBoxLayout, QWidget,
)

from services.studio_service import FACES, MAX_PRESET_NAME, MAX_PRESETS, PALETTES, StudioService
from ..theme import display_font
from ..widgets import PageScroll, ToggleSwitch, card, divider, eyebrow, label, page_header, repolish

ROMAN = ("XII", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI")


class PaletteChip(QAbstractButton):
    """A tactile palette swatch button used in the Atelier."""

    def __init__(self, name: str, colors: dict[str, str], parent=None) -> None:
        super().__init__(parent)
        self.name = name
        self.colors = colors
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(72, 66)
        self.setAccessibleName(f"Palette {name}")
        self.setToolTip(f"{name} palette")
        self.setObjectName(f"studioPalette{name}")

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        rect = QRectF(1, 1, w - 2, h - 2)
        c = self.colors
        checked = self.isChecked()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(c["base"]))
        p.drawRoundedRect(rect, 14, 14)
        # two-tone swatch disc
        cx, cy, r = w / 2, 25.0, 15.0
        grad = QLinearGradient(cx - r, cy - r, cx + r, cy + r)
        grad.setColorAt(0.0, QColor(c["accent"]))
        grad.setColorAt(0.58, QColor(c["accent2"]))
        grad.setColorAt(1.0, QColor(c["hot"]))
        p.setBrush(grad)
        p.drawEllipse(QPointF(cx, cy), r, r)
        p.setBrush(QColor(c["base"]))
        p.drawEllipse(QPointF(cx, cy), r * 0.52, r * 0.52)
        p.setBrush(QColor(c["accent"]))
        p.drawEllipse(QPointF(cx, cy), r * 0.2, r * 0.2)
        p.setPen(QColor(c["ink"]))
        f = display_font(11, QFont.Weight.DemiBold)
        p.setFont(f)
        p.drawText(QRectF(0, 43, w, 18), Qt.AlignmentFlag.AlignCenter, self.name)
        p.setBrush(Qt.BrushStyle.NoBrush)
        if checked:
            p.setPen(QPen(QColor(c["accent"]), 2.2))
            p.drawRoundedRect(rect.adjusted(0.6, 0.6, -0.6, -0.6), 14, 14)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(c["ink"]))
            p.drawEllipse(QPointF(w - 11, 11), 4.2, 4.2)
        elif self.hasFocus():
            p.setPen(QPen(QColor(c["ink"]), 1.2, Qt.PenStyle.DotLine))
            p.drawRoundedRect(rect, 14, 14)


class StudioClock(QWidget):
    """The live preview timepiece. Every face is drawn directly with QPainter."""

    def __init__(self, settings: dict | None = None, palette: dict | None = None, parent=None) -> None:
        super().__init__(parent)
        self.now = datetime.now().astimezone()
        self.settings = dict(settings or {"face": "Orbital", "palette": "Aurora", "show_seconds": True, "show_date": True, "show_numerals": True, "glow": 78})
        self.palette = dict(palette or PALETTES[self.settings.get("palette", "Aurora")])
        self.setMinimumSize(450, 540)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setAccessibleName("Custom clock studio live preview")
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, False)

    def set_time(self, now: datetime) -> None:
        self.now = now
        self.update()

    def set_design(self, settings: dict, palette: dict) -> None:
        self.settings = dict(settings)
        self.palette = dict(palette)
        self.update()

    # ------------------------------------------------------------------ helpers
    def _cip(self, p: QPainter, cx: float, cy: float, R: float, tick_color: QColor, fine: int = 60, major: int = 12) -> None:
        p.setBrush(Qt.BrushStyle.NoBrush)
        for i in range(fine):
            a = math.radians(i * 360.0 / fine)
            is_hour = i % (fine // major) == 0 if fine % major == 0 else i % 5 == 0
            r0 = R * (0.90 if is_hour else 0.94)
            r1 = R * 0.99
            c = QColor(tick_color)
            c.setAlpha(190 if is_hour else 78)
            p.setPen(QPen(c, 2.0 if is_hour else 1.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(cx + math.sin(a) * r0, cy - math.cos(a) * r0), QPointF(cx + math.sin(a) * r1, cy - math.cos(a) * r1))

    def _numerals(self, p: QPainter, cx: float, cy: float, R: float, radius_f: float, color: QColor, font_size: int, *, roman: bool = False, weight: QFont.Weight = QFont.Weight.DemiBold, only_quarters: bool = False) -> None:
        p.setPen(color)
        f = display_font(font_size, weight)
        p.setFont(f)
        fm = p.fontMetrics()
        box = R * 0.34
        for idx in range(12):
            if only_quarters and idx % 3 != 0:
                continue
            text = ROMAN[idx] if roman else str(12 if idx == 0 else idx)
            a = math.radians(idx * 30.0)
            x = cx + math.sin(a) * R * radius_f
            y = cy - math.cos(a) * R * radius_f
            p.drawText(QRectF(x - box / 2, y - box / 2, box, box), Qt.AlignmentFlag.AlignCenter, text)

    def _tapered_hand(self, p: QPainter, cx: float, cy: float, angle: float, length: float, tail: float, half_width: float, color: QColor, *, edge: QColor | None = None) -> None:
        """Hand pointing at 12 before rotation, then rotated clockwise by angle (degrees)."""
        p.save()
        p.translate(cx, cy)
        p.rotate(angle)
        path = QPainterPath()
        path.moveTo(0, tail)
        path.lineTo(half_width, 0)
        path.lineTo(half_width * 0.42, -length * 0.86)
        path.lineTo(0, -length)
        path.lineTo(-half_width * 0.42, -length * 0.86)
        path.lineTo(-half_width, 0)
        path.closeSubpath()
        p.setPen(QPen(edge, 1.0) if edge is not None else Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawPath(path)
        p.restore()

    def _needle(self, p: QPainter, cx: float, cy: float, angle: float, length: float, tail: float, width: float, color: QColor, *, dot: bool = False, dot_color: QColor | None = None, dot_radius: float = 0.0) -> None:
        p.save()
        p.translate(cx, cy)
        p.rotate(angle)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(0, tail), QPointF(0, -length))
        if dot:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(dot_color or color)
            p.drawEllipse(QPointF(0, -length), dot_radius, dot_radius)
        p.restore()

    def _hand_chunk(self, p: QPainter, cx: float, cy: float, angle: float, inner: float, outer: float, width: float, color: QColor, radius: float = 0.0) -> None:
        p.save()
        p.translate(cx, cy)
        p.rotate(angle)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawRoundedRect(QRectF(-width / 2, -outer, width, outer - inner), radius or width / 2, radius or width / 2)
        p.restore()

    def _stars(self, p: QPainter, w: float, h: float, count: int, alpha: int = 100) -> None:
        for i in range(count):
            x = (i * 167.7 + 23) % w
            y = (i * 91.3 + 31) % h
            tw = 0.55 + 0.45 * math.sin(i * 1.9)
            col = QColor(self.palette["ink"])
            col.setAlpha(int(alpha * tw * (0.4 + (i % 5) * 0.15)))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            r = 0.55 + (i % 4) * 0.3
            p.drawEllipse(QPointF(x, y), r, r)

    # -------------------------------------------------------------------- paint
    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        w, h = float(self.width()), float(self.height())
        if w < 80 or h < 80:
            return
        pal = self.palette
        accent, accent2, hot = QColor(pal["accent"]), QColor(pal["accent2"]), QColor(pal["hot"])
        base, deep, ink = QColor(pal["base"]), QColor(pal["deep"]), QColor(pal["ink"])
        face = self.settings.get("face", "Orbital")
        glow = max(0, min(100, int(self.settings.get("glow", 78)))) / 100.0
        show_seconds = bool(self.settings.get("show_seconds", True))
        show_date = bool(self.settings.get("show_date", True))
        show_numerals = bool(self.settings.get("show_numerals", True))

        rect = QRectF(0, 0, w, h)
        clip = QPainterPath()
        clip.addRoundedRect(rect, 24, 24)
        p.setClipPath(clip)

        # layered cosmos backdrop
        bg = QLinearGradient(0, 0, w, h)
        bg.setColorAt(0.0, deep.lighter(112))
        bg.setColorAt(0.42, base)
        bg.setColorAt(1.0, base.darker(130))
        p.fillRect(rect, bg)
        haze = QRadialGradient(QPointF(w * 0.34, h * 0.28), max(w, h) * 0.74)
        haze.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), int(56 * (0.35 + glow * 0.65))))
        haze.setColorAt(0.40, QColor(accent2.red(), accent2.green(), accent2.blue(), int(40 * (0.25 + glow * 0.75))))
        haze.setColorAt(1.0, QColor(accent2.red(), accent2.green(), accent2.blue(), 0))
        p.fillRect(rect, haze)
        lower = QRadialGradient(QPointF(w * 0.78, h * 0.92), max(w, h) * 0.6)
        lower.setColorAt(0.0, QColor(hot.red(), hot.green(), hot.blue(), int(38 * (0.2 + glow * 0.8))))
        lower.setColorAt(1.0, QColor(hot.red(), hot.green(), hot.blue(), 0))
        p.fillRect(rect, lower)
        self._stars(p, w, h, 90, 150 if face in ("Celestial", "Orbital", "Roman") else 70)
        # fine vignette
        edge = QRadialGradient(QPointF(w / 2, h * 0.47), max(w, h) * 0.72)
        edge.setColorAt(0.6, QColor(0, 0, 0, 0))
        edge.setColorAt(1.0, QColor(0, 0, 0, 108))
        p.fillRect(rect, edge)

        cx, cy = w / 2.0, h * 0.455
        R = min(w * 0.345, h * 0.365, 204.0)
        if R < 60:
            return

        # outer atelier legend
        p.setFont(display_font(10, QFont.Weight.Bold))
        cap = f"C H R O N O S   A T E L I E R   ·   {face.upper()}   ·   {self.settings.get('palette', '').upper()}"
        p.setPen(QColor(ink.red(), ink.green(), ink.blue(), 138))
        fm = p.fontMetrics()
        p.drawText(QPointF(w / 2 - fm.horizontalAdvance(cap) / 2, 36), cap)

        # ------------------------------------------------------------ ambient halo
        if glow > 0.01:
            halo = QRadialGradient(QPointF(cx, cy), R * (1.48 + glow * 0.22))
            halo.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), int(88 * glow)))
            halo.setColorAt(0.52, QColor(accent2.red(), accent2.green(), accent2.blue(), int(58 * glow)))
            halo.setColorAt(0.82, QColor(hot.red(), hot.green(), hot.blue(), int(26 * glow)))
            halo.setColorAt(1.0, QColor(accent2.red(), accent2.green(), accent2.blue(), 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(halo)
            p.drawEllipse(QPointF(cx, cy), R * (1.52 + glow * 0.25), R * (1.52 + glow * 0.25))

        now = self.now
        seconds = now.second + now.microsecond / 1_000_000.0
        minutes = now.minute + seconds / 60.0
        hours = (now.hour % 12) + minutes / 60.0
        sec_angle = seconds * 6.0
        min_angle = minutes * 6.0
        hour_angle = hours * 30.0

        # ================================================================== faces
        if face == "Orbital":
            self._face_orbital(p, cx, cy, R, accent, accent2, hot, ink, base, deep, glow, show_numerals, hour_angle, min_angle, sec_angle, show_seconds)
        elif face == "Aurum":
            self._face_aurum(p, cx, cy, R, accent, accent2, hot, ink, base, deep, glow, show_numerals, hour_angle, min_angle, sec_angle, show_seconds)
        elif face == "Celestial":
            self._face_celestial(p, cx, cy, R, accent, accent2, hot, ink, base, deep, glow, show_numerals, hour_angle, min_angle, sec_angle, show_seconds)
        elif face == "Minimal":
            self._face_minimal(p, cx, cy, R, accent, accent2, hot, ink, base, deep, glow, show_numerals, hour_angle, min_angle, sec_angle, show_seconds)
        else:
            self._face_roman(p, cx, cy, R, accent, accent2, hot, ink, base, deep, glow, show_numerals, hour_angle, min_angle, sec_angle, show_seconds)

        # ================================================================== date
        if show_date:
            date_text = now.strftime("%A  ·  %d %B %Y")
            p.setFont(display_font(13, QFont.Weight.DemiBold))
            fm = p.fontMetrics()
            tw = fm.horizontalAdvance(date_text)
            chip_w = tw + 44
            chip = QRectF(w / 2 - chip_w / 2, h - 70, chip_w, 34)
            p.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), 95), 1.0))
            p.setBrush(QColor(base.red(), base.green(), base.blue(), 160))
            p.drawRoundedRect(chip, 17, 17)
            p.setPen(QColor(ink.red(), ink.green(), ink.blue(), 232))
            p.drawText(chip, Qt.AlignmentFlag.AlignCenter, date_text)
        # subtle footer rule
        p.setPen(QPen(QColor(ink.red(), ink.green(), ink.blue(), 26), 1.0))
        p.drawLine(QPointF(w * 0.1, h - 16), QPointF(w * 0.9, h - 16))

    # ---------------------------------------------------------------- orbital
    def _face_orbital(self, p, cx, cy, R, accent, accent2, hot, ink, base, deep, glow, show_numerals, hour_angle, min_angle, sec_angle, show_seconds) -> None:
        # orbit system
        p.setBrush(Qt.BrushStyle.NoBrush)
        for rf, rot, col, alpha, dash in ((1.34, 0.0, accent2, 88, False), (1.46, 0.0, accent, 62, True)):
            p.save()
            p.translate(cx, cy)
            p.rotate(rot)
            pen = QPen(QColor(col.red(), col.green(), col.blue(), alpha), 1.2, Qt.PenStyle.DashLine if dash else Qt.PenStyle.SolidLine)
            pen.setDashPattern([2.0, 5.0]) if dash else None
            p.setPen(pen)
            p.drawEllipse(QPointF(0, 0), R * rf, R * rf * 0.42)
            p.restore()
        for angle, rf, col, r in ((-35, 1.34, accent, 4.0), (140, 1.46, hot, 3.0), (35, 1.2, accent2, 2.6)):
            a = math.radians(angle + self.now.second * 0.2)
            x = cx + math.sin(a) * R * rf
            y = cy + math.cos(a) * R * 0.42 * (rf / 1.34)
            g = QRadialGradient(QPointF(x, y), r * 5)
            g.setColorAt(0.0, QColor(col.red(), col.green(), col.blue(), 235))
            g.setColorAt(0.35, QColor(col.red(), col.green(), col.blue(), 90))
            g.setColorAt(1.0, QColor(col.red(), col.green(), col.blue(), 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(g)
            p.drawEllipse(QPointF(x, y), r * 5, r * 5)
            p.setBrush(QColor(255, 255, 255, 240))
            p.drawEllipse(QPointF(x, y), r, r)

        # outer segmented arcs
        p.setBrush(Qt.BrushStyle.NoBrush)
        for start, span, col, width in ((32, 66, accent, 3.2), (148, 46, accent2, 2.6), (238, 72, hot, 2.0)):
            pen = QPen(col, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.drawArc(QRectF(cx - R * 1.095, cy - R * 1.095, R * 2.19, R * 2.19), start * 16, span * 16)

        # face body glass
        body = QRadialGradient(QPointF(cx - R * 0.3, cy - R * 0.4), R * 1.8)
        body.setColorAt(0.0, deep.lighter(150))
        body.setColorAt(0.34, deep.lighter(108))
        body.setColorAt(0.8, base.darker(108))
        body.setColorAt(1.0, base.darker(145))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(body)
        p.drawEllipse(QPointF(cx, cy), R, R)
        p.setBrush(Qt.BrushStyle.NoBrush)
        rim = QLinearGradient(cx - R, cy - R, cx + R, cy + R)
        rim.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), 236))
        rim.setColorAt(0.5, QColor(ink.red(), ink.green(), ink.blue(), 150))
        rim.setColorAt(1.0, QColor(accent2.red(), accent2.green(), accent2.blue(), 230))
        p.setPen(QPen(rim, 2.3))
        p.drawEllipse(QPointF(cx, cy), R, R)
        p.setPen(QPen(QColor(ink.red(), ink.green(), ink.blue(), 52), 1.0))
        p.drawEllipse(QPointF(cx, cy), R * 0.84, R * 0.84)
        self._cip(p, cx, cy, R, ink, 60, 12)
        if show_numerals:
            self._numerals(p, cx, cy, R, 0.70, QColor(ink.red(), ink.green(), ink.blue(), 226), max(15, int(R * 0.115)), weight=QFont.Weight.DemiBold)

        # fine inner ring
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), 86), 1.2))
        p.drawEllipse(QPointF(cx, cy), R * 0.54, R * 0.54)

        # hands
        if glow > 0.02:
            p.save()
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(accent2.red(), accent2.green(), accent2.blue(), int(55 * glow)))
            self._tapered_hand(p, cx, cy, hour_angle, R * 0.54, R * 0.10, R * 0.048, QColor(accent2.red(), accent2.green(), accent2.blue(), int(55 * glow)))
            self._tapered_hand(p, cx, cy, min_angle, R * 0.77, R * 0.12, R * 0.034, QColor(accent.red(), accent.green(), accent.blue(), int(50 * glow)))
            p.restore()
        self._tapered_hand(p, cx, cy, hour_angle, R * 0.52, R * 0.09, R * 0.05, QColor(ink.red(), ink.green(), ink.blue(), 242), edge=QColor(base.red(), base.green(), base.blue(), 120))
        self._tapered_hand(p, cx, cy, min_angle, R * 0.75, R * 0.11, R * 0.034, accent)
        if show_seconds:
            self._needle(p, cx, cy, sec_angle, R * 0.86, R * 0.2, max(1.5, R * 0.012), hot, dot=True, dot_radius=R * 0.045, dot_color=QColor(hot))
        # hub
        p.setPen(QPen(QColor(ink.red(), ink.green(), ink.blue(), 120), 1.2))
        p.setBrush(base.darker(140))
        p.drawEllipse(QPointF(cx, cy), R * 0.078, R * 0.078)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(accent)
        p.drawEllipse(QPointF(cx, cy), R * 0.039, R * 0.039)
        p.setBrush(ink)
        p.drawEllipse(QPointF(cx, cy), R * 0.016, R * 0.016)

    # ------------------------------------------------------------------ aurum
    def _face_aurum(self, p, cx, cy, R, accent, accent2, hot, ink, base, deep, glow, show_numerals, hour_angle, min_angle, sec_angle, show_seconds) -> None:
        # outer halo ring
        halo = QRadialGradient(QPointF(cx, cy), R * 1.35)
        halo.setColorAt(0.70, QColor(accent.red(), accent.green(), accent.blue(), 0))
        halo.setColorAt(0.88, QColor(accent.red(), accent.green(), accent.blue(), int(70 * (0.3 + glow * 0.7))))
        halo.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(halo)
        p.drawEllipse(QPointF(cx, cy), R * 1.35, R * 1.35)
        # layered bezel
        for rf, col, width in ((1.085, accent, 5.0), (1.035, QColor(accent.red(), accent.green(), accent.blue(), 180), 1.6), (0.996, QColor(accent.red(), accent.green(), accent.blue(), 85), 1.0)):
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(col, width))
            p.drawEllipse(QPointF(cx, cy), R * rf, R * rf)
        # dial
        face = QRadialGradient(QPointF(cx - R * 0.25, cy - R * 0.35), R * 1.65)
        face.setColorAt(0.0, deep.lighter(156))
        face.setColorAt(0.4, deep.lighter(110))
        face.setColorAt(0.8, base.darker(112))
        face.setColorAt(1.0, base.darker(155))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(face)
        p.drawEllipse(QPointF(cx, cy), R * 0.985, R * 0.985)
        # guilloché sunburst
        p.save()
        p.translate(cx, cy)
        for i in range(120):
            a = math.radians(i * 3.0)
            alpha = 24 if i % 2 == 0 else 11
            p.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), alpha), 1.0))
            p.drawLine(QPointF(math.sin(a) * R * 0.2, -math.cos(a) * R * 0.2), QPointF(math.sin(a) * R * 0.97, -math.cos(a) * R * 0.97))
        p.restore()
        inner_vignette = QRadialGradient(QPointF(cx - R * 0.28, cy - R * 0.3), R * 1.1)
        inner_vignette.setColorAt(0.0, QColor(255, 255, 255, 16))
        inner_vignette.setColorAt(0.6, QColor(0, 0, 0, 0))
        inner_vignette.setColorAt(1.0, QColor(8, 4, 16, 140))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(inner_vignette)
        p.drawEllipse(QPointF(cx, cy), R * 0.975, R * 0.975)
        # minute track dots
        for i in range(60):
            a = math.radians(i * 6)
            major = i % 5 == 0
            rr = R * (0.90 if major else 0.935)
            col = QColor(accent.red(), accent.green(), accent.blue(), 225 if major else 100)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            size = R * (0.017 if major else 0.007)
            p.drawEllipse(QPointF(cx + math.sin(a) * rr, cy - math.cos(a) * rr), size, size)
        # elongated hour batons
        for i in range(12):
            self._hand_chunk(p, cx, cy, i * 30.0, R * 0.82, R * 0.89, R * 0.025, QColor(ink.red(), ink.green(), ink.blue(), 225))
        if show_numerals:
            self._numerals(p, cx, cy, R, 0.665, QColor(ink.red(), ink.green(), ink.blue(), 234), max(14, int(R * 0.118)), weight=QFont.Weight.DemiBold)
        # inner decorative bezel ring
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), 90), 1.1))
        p.drawEllipse(QPointF(cx, cy), R * 0.48, R * 0.48)
        # subdial at 6 o'clock for seconds
        sx, sy, sr = cx, cy + R * 0.34, R * 0.165
        p.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), 115), 1.1))
        p.setBrush(QColor(base.red(), base.green(), base.blue(), 120))
        p.drawEllipse(QPointF(sx, sy), sr, sr)
        for i in range(12):
            a = math.radians(i * 30)
            r0 = sr * (0.74 if i % 3 == 0 else 0.83)
            p.setPen(QPen(QColor(ink.red(), ink.green(), ink.blue(), 160 if i % 3 == 0 else 95), 1.0))
            p.drawLine(QPointF(sx + math.sin(a) * r0, sy - math.cos(a) * r0), QPointF(sx + math.sin(a) * sr * 0.94, sy - math.cos(a) * sr * 0.94))
        if show_seconds:
            self._needle(p, sx, sy, sec_angle, sr * 0.82, sr * 0.25, max(1.0, R * 0.008), hot if glow > 0.05 else accent)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(accent)
            p.drawEllipse(QPointF(sx, sy), R * 0.02, R * 0.02)
        # hands: dauphine style
        for angle, length, tail, half, col in ((hour_angle, R * 0.50, R * 0.12, R * 0.06, ink), (min_angle, R * 0.73, R * 0.15, R * 0.042, ink)):
            if glow > 0.02:
                self._tapered_hand(p, cx, cy, angle, length, tail, half, QColor(accent.red(), accent.green(), accent.blue(), int(60 * glow)))
            self._tapered_hand(p, cx, cy, angle, length, tail, half, col)
            self._tapered_hand(p, cx, cy, angle, length * 0.96, tail * 0.7, half * 0.24, accent)
        p.setPen(QPen(accent, 1.5))
        p.setBrush(base.darker(140))
        p.drawEllipse(QPointF(cx, cy), R * 0.068, R * 0.068)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(accent)
        p.drawEllipse(QPointF(cx, cy), R * 0.032, R * 0.032)

    # -------------------------------------------------------------- celestial
    def _face_celestial(self, p, cx, cy, R, accent, accent2, hot, ink, base, deep, glow, show_numerals, hour_angle, min_angle, sec_angle, show_seconds) -> None:
        # orbit rings outside
        p.setBrush(Qt.BrushStyle.NoBrush)
        for rf, col, alpha, dashed in ((1.2, accent, 110, False), (1.38, accent2, 68, True), (1.54, hot, 38, False)):
            p.save()
            p.translate(cx, cy)
            p.rotate(-17)
            pen = QPen(QColor(col.red(), col.green(), col.blue(), alpha), 1.2)
            if dashed:
                pen.setStyle(Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.drawEllipse(QPointF(0, 0), R * rf, R * rf * 0.52)
            p.restore()
        # moon phase markers around the dial
        for i in range(8):
            a = math.radians(i * 45.0 - 90.0)
            mx, my = cx + math.cos(a) * R * 1.16, cy + math.sin(a) * R * 1.16 * 0.99
            phase = i % 8
            col = QColor(accent if i in (0, 4) else ink)
            col.setAlpha(205 if i in (0, 4) else 130)
            p.setPen(QPen(col, 1.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(mx, my), R * 0.036, R * 0.036)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            if phase == 0:
                p.drawEllipse(QPointF(mx, my), R * 0.036, R * 0.036)
            elif phase == 4:
                pass
            else:
                # a small lit slice suggesting the lunation
                p.save()
                clip = QPainterPath()
                clip.addEllipse(QPointF(mx, my), R * 0.036, R * 0.036)
                p.setClipPath(clip)
                shift = R * 0.036 * (2.0 * phase / 8.0)
                p.drawEllipse(QPointF(mx - shift if phase < 4 else mx + shift, my), R * 0.036, R * 0.036)
                p.restore()
        # star chart dial
        face = QRadialGradient(QPointF(cx - R * 0.3, cy - R * 0.35), R * 1.7)
        face.setColorAt(0.0, deep.lighter(165))
        face.setColorAt(0.35, deep.lighter(118))
        face.setColorAt(0.72, base)
        face.setColorAt(1.0, base.darker(155))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(face)
        p.drawEllipse(QPointF(cx, cy), R, R)
        # star field confined to dial
        p.save()
        clip = QPainterPath()
        clip.addEllipse(QPointF(cx, cy), R * 0.975, R * 0.975)
        p.setClipPath(clip)
        self._stars(p, cx * 2, cy * 2, 105, 185)
        # a faint milky veil
        veil = QRadialGradient(QPointF(cx + R * 0.25, cy - R * 0.05), R * 0.95)
        veil.setColorAt(0.0, QColor(accent2.red(), accent2.green(), accent2.blue(), 48))
        veil.setColorAt(0.5, QColor(accent.red(), accent.green(), accent.blue(), 16))
        veil.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
        p.fillRect(QRectF(cx - R, cy - R, 2 * R, 2 * R), veil)
        p.restore()
        # constellation lines between selected stars
        pts = [(cx - R * 0.42, cy - R * 0.16), (cx - R * 0.22, cy - R * 0.36), (cx - R * 0.04, cy - R * 0.22), (cx + R * 0.14, cy - R * 0.38), (cx + R * 0.34, cy - R * 0.23)]
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), 85), 1.0))
        for i in range(len(pts) - 1):
            p.drawLine(QPointF(*pts[i]), QPointF(*pts[i + 1]))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#FFFFFF"))
        for x, y in pts:
            p.drawEllipse(QPointF(x, y), 2.2, 2.2)
        # bezel
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(accent2.red(), accent2.green(), accent2.blue(), 215), 2.0))
        p.drawEllipse(QPointF(cx, cy), R, R)
        p.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), 92), 1.0))
        p.drawEllipse(QPointF(cx, cy), R * 0.86, R * 0.86)
        for i in range(60):
            a = math.radians(i * 6)
            major = i % 5 == 0
            r0 = R * (0.90 if major else 0.935)
            p.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), 190 if major else 80), 1.8 if major else 0.9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(cx + math.sin(a) * r0, cy - math.cos(a) * r0), QPointF(cx + math.sin(a) * R * 0.975, cy - math.cos(a) * R * 0.975))
        if show_numerals:
            self._numerals(p, cx, cy, R, 0.69, QColor(ink.red(), ink.green(), ink.blue(), 235), max(14, int(R * 0.118)), weight=QFont.Weight.Medium)
        # crescent emblem near 6 (subtle)
        p.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), 110), 1.1))
        p.setBrush(QColor(base.red(), base.green(), base.blue(), 80))
        p.drawEllipse(QPointF(cx, cy + R * 0.335), R * 0.105, R * 0.105)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(accent.red(), accent.green(), accent.blue(), 150))
        p.drawEllipse(QPointF(cx, cy + R * 0.34), R * 0.06, R * 0.06)
        p.setBrush(face)
        p.drawEllipse(QPointF(cx + R * 0.03, cy + R * 0.32), R * 0.052, R * 0.052)
        # hands
        if glow > 0.02:
            self._tapered_hand(p, cx, cy, hour_angle, R * 0.52, R * 0.09, R * 0.048, QColor(accent.red(), accent.green(), accent.blue(), int(56 * glow)))
            self._tapered_hand(p, cx, cy, min_angle, R * 0.76, R * 0.11, R * 0.032, QColor(accent2.red(), accent2.green(), accent2.blue(), int(54 * glow)))
        self._tapered_hand(p, cx, cy, hour_angle, R * 0.50, R * 0.09, R * 0.047, QColor(ink.red(), ink.green(), ink.blue(), 242), edge=QColor(base.red(), base.green(), base.blue(), 140))
        self._tapered_hand(p, cx, cy, min_angle, R * 0.74, R * 0.11, R * 0.031, QColor(accent.red(), accent.green(), accent.blue(), 248))
        if show_seconds:
            self._needle(p, cx, cy, sec_angle, R * 0.86, R * 0.2, max(1.3, R * 0.009), QColor(hot.red(), hot.green(), hot.blue(), 235), dot=True, dot_radius=R * 0.029, dot_color=QColor("#FFFFFF"))
        # hub
        p.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), 220), 1.3))
        p.setBrush(base.darker(140))
        p.drawEllipse(QPointF(cx, cy), R * 0.074, R * 0.074)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(accent)
        p.drawEllipse(QPointF(cx, cy), R * 0.035, R * 0.035)
        p.setBrush(QColor("#FFFFFF"))
        p.drawEllipse(QPointF(cx, cy), R * 0.014, R * 0.014)

    # ---------------------------------------------------------------- minimal
    def _face_minimal(self, p, cx, cy, R, accent, accent2, hot, ink, base, deep, glow, show_numerals, hour_angle, min_angle, sec_angle, show_seconds) -> None:
        # offset architectural ring
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), 160), 2.0))
        p.drawEllipse(QPointF(cx + R * 0.04, cy - R * 0.035), R * 1.055, R * 1.055)
        face = QRadialGradient(QPointF(cx - R * 0.3, cy - R * 0.4), R * 1.75)
        face.setColorAt(0.0, deep.lighter(146))
        face.setColorAt(0.4, deep.lighter(104))
        face.setColorAt(1.0, base.darker(135))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(face)
        p.drawEllipse(QPointF(cx, cy), R * 0.98, R * 0.98)
        # minimal outer ring
        p.setPen(QPen(QColor(ink.red(), ink.green(), ink.blue(), 34), 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QPointF(cx, cy), R * 0.985, R * 0.985)
        # sparse dots + subtle ticks
        for i in range(60):
            a = math.radians(i * 6)
            if i % 5 == 0:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(accent.red(), accent.green(), accent.blue(), 155 if i % 15 else 235))
                rr = R * (0.87 if i % 15 else 0.86)
                size = R * (0.012 if i % 15 else 0.02)
                p.drawEllipse(QPointF(cx + math.sin(a) * rr, cy - math.cos(a) * rr), size, size)
            elif i % 1 == 0:
                p.setPen(QPen(QColor(ink.red(), ink.green(), ink.blue(), 42), 0.9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawLine(QPointF(cx + math.sin(a) * R * 0.935, cy - math.cos(a) * R * 0.935), QPointF(cx + math.sin(a) * R * 0.955, cy - math.cos(a) * R * 0.955))
        if show_numerals:
            self._numerals(p, cx, cy, R, 0.69, QColor(ink.red(), ink.green(), ink.blue(), 210), max(16, int(R * 0.14)), weight=QFont.Weight.Light, only_quarters=True)
        # accent index arc at the current hour
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), 225), 3.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        start = int((90.0 - hour_angle) * 16)
        p.drawArc(QRectF(cx - R * 0.985, cy - R * 0.985, R * 1.97, R * 1.97), start, int(28 * 16))
        if glow > 0.02:
            p.setBrush(QColor(accent.red(), accent.green(), accent.blue(), int(26 * glow)))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(cx, cy), R * 0.5, R * 0.5)
        # hands: clean rectangular bars
        self._hand_chunk(p, cx, cy, hour_angle, -R * 0.09, R * 0.53, R * 0.085, QColor(ink.red(), ink.green(), ink.blue(), 244), radius=R * 0.025)
        self._hand_chunk(p, cx, cy, hour_angle + 180, -R * 0.02, R * 0.09, R * 0.085, QColor(accent.red(), accent.green(), accent.blue(), 244), radius=R * 0.025)
        self._hand_chunk(p, cx, cy, min_angle, -R * 0.10, R * 0.76, R * 0.056, QColor(ink.red(), ink.green(), ink.blue(), 232), radius=R * 0.022)
        if show_seconds:
            self._needle(p, cx, cy, sec_angle, R * 0.84, R * 0.18, max(1.25, R * 0.011), QColor(accent.red(), accent.green(), accent.blue(), 245))
        # offset hub dot
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(base.darker(150))
        p.drawEllipse(QPointF(cx, cy), R * 0.085, R * 0.085)
        p.setBrush(accent)
        p.drawEllipse(QPointF(cx, cy), R * 0.038, R * 0.038)
        # date window? keep minimal: small marker at 3 o'clock
        p.setPen(QPen(QColor(hot.red(), hot.green(), hot.blue(), 180), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(cx + R * 0.61, cy), QPointF(cx + R * 0.69, cy))

    # ------------------------------------------------------------------ roman
    def _face_roman(self, p, cx, cy, R, accent, accent2, hot, ink, base, deep, glow, show_numerals, hour_angle, min_angle, sec_angle, show_seconds) -> None:
        # ornate triple bezel
        for rf, col, width in ((1.1, accent, 2.6), (1.045, QColor(accent.red(), accent.green(), accent.blue(), 135), 1.2), (0.99, QColor(accent.red(), accent.green(), accent.blue(), 220), 2.0)):
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(col, width))
            p.drawEllipse(QPointF(cx, cy), R * rf, R * rf)
        face = QRadialGradient(QPointF(cx - R * 0.3, cy - R * 0.38), R * 1.7)
        face.setColorAt(0.0, deep.lighter(154))
        face.setColorAt(0.36, deep.lighter(109))
        face.setColorAt(0.82, base.darker(110))
        face.setColorAt(1.0, base.darker(152))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(face)
        p.drawEllipse(QPointF(cx, cy), R * 0.982, R * 0.982)
        # brushed texture
        for i in range(72):
            a = math.radians(i * 5.0)
            p.setPen(QPen(QColor(ink.red(), ink.green(), ink.blue(), 8 + (i % 3) * 4), 1.0))
            p.drawLine(QPointF(cx + math.sin(a) * R * 0.52, cy - math.cos(a) * R * 0.52), QPointF(cx + math.sin(a) * R * 0.93, cy - math.cos(a) * R * 0.93))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), 118), 1.0))
        p.drawEllipse(QPointF(cx, cy), R * 0.9, R * 0.9)
        p.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), 60), 1.0))
        p.drawEllipse(QPointF(cx, cy), R * 0.51, R * 0.51)
        # railway minute track
        for i in range(60):
            a = math.radians(i * 6)
            major = i % 5 == 0
            p.setPen(QPen(QColor(ink.red(), ink.green(), ink.blue(), 185 if major else 88), 1.7 if major else 0.9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(cx + math.sin(a) * R * 0.94, cy - math.cos(a) * R * 0.94), QPointF(cx + math.sin(a) * R * (1.0 if major else 0.972), cy - math.cos(a) * R * (1.0 if major else 0.972)))
        if show_numerals:
            self._numerals(p, cx, cy, R, 0.715, QColor(ink.red(), ink.green(), ink.blue(), 238), max(14, int(R * 0.124)), roman=True, weight=QFont.Weight.DemiBold)
        else:
            for i in range(12):
                self._hand_chunk(p, cx, cy, i * 30.0, R * 0.84, R * 0.885, R * 0.03, QColor(ink.red(), ink.green(), ink.blue(), 210))
        # half-hour tiny diamonds
        for i in range(12):
            a = math.radians(i * 30 + 15)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(accent.red(), accent.green(), accent.blue(), 150))
            p.drawEllipse(QPointF(cx + math.sin(a) * R * 0.865, cy - math.cos(a) * R * 0.865), R * 0.009, R * 0.009)
        # breguet-style hands with open moon tips (painted as ring cut-outs over base)
        for angle, length, tail, half, col in ((hour_angle, R * 0.5, R * 0.1, R * 0.045, accent), (min_angle, R * 0.74, R * 0.11, R * 0.03, accent)):
            if glow > 0.02:
                self._tapered_hand(p, cx, cy, angle, length, tail, half, QColor(col.red(), col.green(), col.blue(), int(72 * glow)))
            self._tapered_hand(p, cx, cy, angle, length, tail, half, col, edge=QColor(ink.red(), ink.green(), ink.blue(), 90))
            # Breguet moon cut-out near tip
            p.save()
            p.translate(cx, cy)
            p.rotate(angle)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(face)
            p.drawEllipse(QPointF(0, -length * 0.74), half * 0.8, half * 0.8)
            p.restore()
        if show_seconds:
            self._needle(p, cx, cy, sec_angle, R * 0.85, R * 0.18, max(1.2, R * 0.01), QColor(hot.red(), hot.green(), hot.blue(), 236))
            # counterweight ring
            p.save()
            p.translate(cx, cy)
            p.rotate(sec_angle)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(hot.red(), hot.green(), hot.blue(), 220), max(1.2, R * 0.011)))
            p.drawEllipse(QPointF(0, R * 0.125), R * 0.03, R * 0.03)
            p.restore()
        # hub
        p.setPen(QPen(accent, 1.3))
        p.setBrush(base.darker(140))
        p.drawEllipse(QPointF(cx, cy), R * 0.07, R * 0.07)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(accent)
        p.drawEllipse(QPointF(cx, cy), R * 0.034, R * 0.034)
        p.setBrush(ink)
        p.drawEllipse(QPointF(cx, cy), R * 0.013, R * 0.013)


class StudioPage(PageScroll):
    def __init__(self, controller, theme, parent=None) -> None:
        super().__init__(parent, margins=(30, 22, 30, 28), spacing=16)
        self.controller = controller
        self.theme = theme
        self.service: StudioService = controller.studio
        self._loading = False
        self._status = ""

        self.content.addWidget(page_header(
            "Clock Studio",
            "Sculpt a timepiece that is unmistakably yours. Five hand-painted faces, five palettes, living seconds and a glow all your own.",
            "ATELIER OF TIME",
        ))

        columns = QHBoxLayout()
        columns.setSpacing(16)
        # --------------------------------------------------------------- preview
        preview_card, pcl = card(margins=(12, 12, 12, 12), spacing=0)
        preview_card.setProperty("role", "hero")
        self.preview = StudioClock(self.service.settings, self.service.palette())
        pcl.addWidget(self.preview)
        columns.addWidget(preview_card, 1)

        # -------------------------------------------------------------- controls
        panel, pl = card(margins=(22, 18, 22, 18), spacing=9)
        panel.setFixedWidth(406)
        head = QHBoxLayout()
        head.addWidget(eyebrow("ATELIER CONTROLS"))
        head.addStretch(1)
        self.live_pill = label("LIVE PREVIEW", "pillAccent")
        head.addWidget(self.live_pill)
        pl.addLayout(head)
        title = label("Sculpt your timepiece", "h2")
        title.setFont(display_font(24, QFont.Weight.Bold))
        pl.addWidget(title)
        pl.addWidget(label("Every choice applies instantly to the living clock and is saved on this PC.", "caption", wrap=True))

        pl.addWidget(label("CLOCK FACE", "faint"))
        face_row = QHBoxLayout()
        face_row.setSpacing(5)
        self.face_buttons: dict[str, QPushButton] = {}
        for name in FACES:
            button = QPushButton(name)
            button.setProperty("role", "chip")
            button.setCheckable(True)
            button.setFixedHeight(31)
            button.setStyleSheet("padding: 5px 9px; font-size: 12px;")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setAccessibleName(f"Clock face {name}")
            button.setObjectName(f"studioFace{name}")
            button.clicked.connect(lambda checked=False, n=name: self.set_face(n))
            face_row.addWidget(button)
            self.face_buttons[name] = button
        pl.addLayout(face_row)

        pal_head = QHBoxLayout()
        pal_head.addWidget(label("PALETTE", "faint"))
        pal_head.addStretch(1)
        self.palette_caption = label("Aurora", "caption")
        pal_head.addWidget(self.palette_caption)
        pl.addLayout(pal_head)
        pal_row = QHBoxLayout()
        pal_row.setSpacing(7)
        self.palette_buttons: dict[str, PaletteChip] = {}
        for name, colors in PALETTES.items():
            chip = PaletteChip(name, colors)
            chip.clicked.connect(lambda checked=False, n=name: self.set_palette(n))
            pal_row.addWidget(chip)
            self.palette_buttons[name] = chip
        pal_row.addStretch(1)
        pl.addLayout(pal_row)

        toggles = QHBoxLayout()
        toggles.setSpacing(10)
        self.toggle_switches: dict[str, ToggleSwitch] = {}
        for key, text in (("show_seconds", "Seconds"), ("show_date", "Date"), ("show_numerals", "Numerals")):
            col = QHBoxLayout()
            col.setSpacing(6)
            switch = ToggleSwitch(theme, accessible_name=text, object_name=f"studio{key}")
            switch.toggled.connect(lambda checked, k=key: self.set_option(k, checked))
            lbl = label(text, "body")
            lbl.setMinimumHeight(28)
            lbl.setAlignment(Qt.AlignmentFlag.AlignVCenter)
            col.addWidget(switch)
            col.addWidget(lbl)
            self.toggle_switches[key] = switch
            toggles.addLayout(col)
        toggles.addStretch(1)
        pl.addLayout(toggles)

        glow_row = QHBoxLayout()
        glow_row.setSpacing(10)
        glow_row.addWidget(label("Glow", "caption"))
        self.glow_slider = QSlider(Qt.Orientation.Horizontal)
        self.glow_slider.setRange(0, 100)
        self.glow_slider.setValue(int(self.service.settings["glow"]))
        self.glow_slider.setAccessibleName("Clock glow strength")
        self.glow_slider.setObjectName("studioGlowSlider")
        self.glow_slider.valueChanged.connect(self.set_glow)
        glow_row.addWidget(self.glow_slider, 1)
        self.glow_value = label("78%", "accent")
        self.glow_value.setFixedWidth(38)
        self.glow_value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        glow_row.addWidget(self.glow_value)
        pl.addLayout(glow_row)
        pl.addWidget(divider())

        presets_head = QHBoxLayout()
        presets_head.addWidget(label("SAVED PRESETS", "faint"))
        presets_head.addStretch(1)
        self.preset_count = label("0 / 12", "caption")
        presets_head.addWidget(self.preset_count)
        pl.addLayout(presets_head)
        preset_row = QHBoxLayout()
        preset_row.setSpacing(6)
        self.preset_combo = QComboBox()
        self.preset_combo.setAccessibleName("Saved studio presets")
        self.preset_combo.setObjectName("studioPresetCombo")
        self.preset_combo.setMinimumWidth(150)
        preset_row.addWidget(self.preset_combo, 1)
        self.apply_preset_button = QPushButton("Apply")
        self.apply_preset_button.setProperty("role", "primary")
        self.apply_preset_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.apply_preset_button.clicked.connect(self.apply_selected_preset)
        preset_row.addWidget(self.apply_preset_button)
        self.delete_preset_button = QPushButton("Delete")
        self.delete_preset_button.setProperty("role", "ghost")
        self.delete_preset_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.delete_preset_button.clicked.connect(self.delete_selected_preset)
        preset_row.addWidget(self.delete_preset_button)
        pl.addLayout(preset_row)
        save_row = QHBoxLayout()
        save_row.setSpacing(6)
        self.preset_name_edit = QLineEdit()
        self.preset_name_edit.setPlaceholderText("Name this look — Midnight glass, Golden hour…")
        self.preset_name_edit.setMaxLength(MAX_PRESET_NAME)
        self.preset_name_edit.setAccessibleName("New preset name")
        self.preset_name_edit.setObjectName("studioPresetNameEdit")
        self.preset_name_edit.returnPressed.connect(self.save_preset)
        save_row.addWidget(self.preset_name_edit, 1)
        self.save_preset_button = QPushButton("Save preset")
        self.save_preset_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_preset_button.setObjectName("studioSavePresetButton")
        self.save_preset_button.clicked.connect(self.save_preset)
        save_row.addWidget(self.save_preset_button)
        pl.addLayout(save_row)
        self.status_label = label("", "caption", wrap=True)
        self.status_label.setMinimumHeight(18)
        self.status_label.setObjectName("studioStatusLabel")
        pl.addWidget(self.status_label)
        footer = QHBoxLayout()
        self.reset_button = QPushButton("Reset to defaults")
        self.reset_button.setProperty("role", "ghost")
        self.reset_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reset_button.setObjectName("studioResetButton")
        self.reset_button.clicked.connect(self.reset_design)
        footer.addWidget(self.reset_button)
        footer.addStretch(1)
        footer.addWidget(label("Stored locally", "faint"))
        pl.addLayout(footer)
        columns.addWidget(panel, 0, Qt.AlignmentFlag.AlignTop)
        self.content.addLayout(columns, 1)
        self.content.addStretch(0)
        self._load_controls()

    # ------------------------------------------------------------------ sync
    def _load_controls(self) -> None:
        self._loading = True
        settings = self.service.settings
        palette = self.service.palette()
        try:
            for name, button in self.face_buttons.items():
                button.setChecked(name == settings["face"])
            for name, chip in self.palette_buttons.items():
                chip.setChecked(name == settings["palette"])
            self.palette_caption.setText(f"{settings['palette']} · selected")
            for key, switch in self.toggle_switches.items():
                switch.blockSignals(True)
                switch.setChecked(bool(settings[key]))
                switch.blockSignals(False)
            self.glow_slider.blockSignals(True)
            self.glow_slider.setValue(int(settings["glow"]))
            self.glow_slider.blockSignals(False)
            self.glow_value.setText(f"{int(settings['glow'])}%")
            self.preview.set_design(settings, palette)
            self._refresh_presets(select=None)
        finally:
            self._loading = False

    def _refresh_presets(self, select: str | None = None) -> None:
        names = self.service.list_presets()
        self.preset_combo.blockSignals(True)
        self.preset_combo.clear()
        for name in names:
            self.preset_combo.addItem(name)
        # Repopulating with signals blocked leaves Qt's current index at -1,
        # so choose explicitly: the requested preset, else the first saved one.
        if select and select in names:
            self.preset_combo.setCurrentText(select)
        elif names:
            self.preset_combo.setCurrentIndex(0)
        self.preset_combo.blockSignals(False)
        self.preset_count.setText(f"{len(names)} / {MAX_PRESETS}")
        has = bool(names)
        self.preset_combo.setEnabled(has)
        self.apply_preset_button.setEnabled(has)
        self.delete_preset_button.setEnabled(has)
        if not has:
            self.preset_combo.setPlaceholderText("No presets saved yet")

    def _set_status(self, text: str, *, error: bool = False) -> None:
        self._status = text
        self.status_label.setText(text)
        role = "error" if error else "caption"
        if self.status_label.property("role") != role:
            self.status_label.setProperty("role", role)
            repolish(self.status_label)

    # --------------------------------------------------------------- actions
    def set_face(self, name: str) -> bool:
        if self._loading:
            return False
        try:
            self.service.update_settings(face=name)
        except ValueError as exc:
            self._set_status(str(exc), error=True)
            return False
        self._load_controls()
        self._set_status(f"{name} face applied.")
        return True

    def set_palette(self, name: str) -> bool:
        if self._loading:
            return False
        try:
            self.service.update_settings(palette=name)
        except ValueError as exc:
            self._set_status(str(exc), error=True)
            return False
        self._load_controls()
        self._set_status(f"{name} palette applied.")
        return True

    def set_option(self, key: str, checked: bool) -> bool:
        if self._loading:
            return False
        if key not in ("show_seconds", "show_date", "show_numerals"):
            return False
        try:
            self.service.update_settings(**{key: bool(checked)})
        except ValueError as exc:
            self._set_status(str(exc), error=True)
            self._load_controls()
            return False
        self.preview.set_design(self.service.settings, self.service.palette())
        self._set_status("Design updated.")
        return True

    def set_glow(self, value: int) -> None:
        if self._loading:
            return
        value = max(0, min(100, int(value)))
        try:
            self.service.update_settings(glow=value)
        except ValueError as exc:
            self._set_status(str(exc), error=True)
            return
        self.glow_value.setText(f"{value}%")
        self.preview.set_design(self.service.settings, self.service.palette())

    def reset_design(self) -> None:
        if self._loading:
            return
        self.service.reset()
        self._load_controls()
        self._set_status("Design reset to Orbital · Aurora.")
        self.controller.show_toast("Clock design reset to its original look")

    def save_preset(self) -> str | None:
        name = self.preset_name_edit.text().strip()
        try:
            saved = self.service.save_preset(name)
        except ValueError as exc:
            self._set_status(str(exc), error=True)
            return None
        self.preset_name_edit.clear()
        self._load_controls()
        self._refresh_presets(select=saved)
        self._set_status(f"Saved “{saved}”.")
        self.controller.show_toast(f"Studio preset “{saved}” saved")
        return saved

    def apply_selected_preset(self) -> bool:
        name = self.preset_combo.currentText()
        if not name:
            self._set_status("No preset selected.", error=True)
            return False
        try:
            self.service.apply_preset(name)
        except KeyError as exc:
            self._set_status(str(exc).strip("'\""), error=True)
            return False
        self._load_controls()
        self._refresh_presets(select=name)
        self._set_status(f"Applied “{name}”.")
        self.controller.show_toast(f"“{name}” applied to your clock")
        return True

    def delete_selected_preset(self) -> bool:
        name = self.preset_combo.currentText()
        if not name or not self.service.delete_preset(name):
            self._set_status("No preset selected to delete.", error=True)
            return False
        self._load_controls()
        self._set_status(f"Deleted “{name}”.")
        return True

    # ------------------------------------------------------------------ hooks
    def on_show(self) -> None:
        self._load_controls()
        self.preview.set_time(datetime.now().astimezone())

    def on_tick(self, now: datetime, dt: float = 0.0) -> None:
        self.preview.set_time(now)
