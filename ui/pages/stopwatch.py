"""Professional Stopwatch: centisecond precision, stats and a lap ledger."""
from __future__ import annotations

import math
from datetime import datetime

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QConicalGradient, QFont, QKeySequence, QPainter, QPen, QRadialGradient, QShortcut
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from services.stopwatch_service import format_elapsed
from ..theme import display_font
from ..widgets import IconButton, PageScroll, card, divider, eyebrow, label, page_header, repolish


class StopwatchDial(QWidget):
    def __init__(self, theme, parent=None) -> None:
        super().__init__(parent)
        self.theme = theme
        self._elapsed = 0.0
        self._running = False
        self.setMinimumSize(360, 360)
        self.setMaximumSize(460, 460)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setAccessibleName("Stopwatch dial")
        self.time_label = QLabel(format_elapsed(0), self)
        self.time_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.time_label.setFont(display_font(48, QFont.Weight.Bold, numeric=True))
        self.time_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        theme.changed.connect(self.update)

    def set_values(self, elapsed: float, running: bool) -> None:
        self._elapsed = max(0.0, float(elapsed))
        self._running = bool(running)
        self.time_label.setText(format_elapsed(self._elapsed))
        self.update()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        margin = 42
        self.time_label.setGeometry(margin, margin, self.width() - 2 * margin, self.height() - 2 * margin)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        cx, cy = w / 2.0, h / 2.0
        R = min(w, h) * 0.455
        t = self.theme.tokens
        accent = self.theme.color("accent")
        accent2 = self.theme.color("accent2")
        hot = self.theme.color("hot")
        dark = self.theme.resolved == "dark"

        halo_radius = max(10.0, min(w, h) * 0.5)
        halo = QRadialGradient(QPointF(cx, cy), halo_radius)
        halo.setColorAt(0.0, QColor(accent2.red(), accent2.green(), accent2.blue(), 80 if dark else 45))
        halo.setColorAt(0.58, QColor(accent.red(), accent.green(), accent.blue(), 32 if dark else 16))
        halo.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(halo)
        p.drawEllipse(QPointF(cx, cy), halo_radius - 0.5, halo_radius - 0.5)

        face = QRadialGradient(QPointF(cx - R * 0.25, cy - R * 0.3), R * 1.4)
        face.setColorAt(0.0, self.theme.color("surface_hover"))
        face.setColorAt(1.0, self.theme.color("input"))
        p.setBrush(face)
        p.drawEllipse(QPointF(cx, cy), R * 0.94, R * 0.94)

        # 100 fine ticks (centisecond-inspired), every 5th stronger.
        for i in range(100):
            a = math.radians(i * 3.6 - 90)
            major = i % 5 == 0
            medium = i % 25 == 0
            r0 = R * (0.80 if medium else 0.835 if major else 0.86)
            r1 = R * 0.905
            col = QColor(str(t["muted"] if major else t["faint"]))
            col.setAlpha(205 if medium else 150 if major else 80)
            p.setPen(QPen(col, 2.0 if medium else 1.3 if major else 0.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(cx + math.cos(a) * r0, cy + math.sin(a) * r0), QPointF(cx + math.cos(a) * r1, cy + math.sin(a) * r1))

        # track
        arc_rect = QRectF(cx - R, cy - R, 2 * R, 2 * R)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(self.theme.color("border"), 4.0))
        p.drawEllipse(arc_rect)
        progress = (self._elapsed % 60.0) / 60.0
        if progress > 0.0005:
            grad = QConicalGradient(QPointF(cx, cy), 90.0)
            grad.setColorAt(0.0, accent)
            grad.setColorAt(0.5, accent2)
            grad.setColorAt(1.0, hot)
            pen = QPen(QBrush(grad), 4.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.drawArc(arc_rect, 90 * 16, -int(round(progress * 360 * 16)))
            angle = math.radians(90.0 - progress * 360.0)
            pos = QPointF(cx + math.cos(angle) * R, cy - math.sin(angle) * R)
            glow = QRadialGradient(pos, 16)
            glow.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), 220 if self._running else 100))
            glow.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(glow)
            p.drawEllipse(pos, 16, 16)
            p.setBrush(self.theme.color("text_strong"))
            p.drawEllipse(pos, 3.2, 3.2)

        # inner hairline and top crown accent
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(str(t["border_soft"])), 1.0))
        p.drawEllipse(QPointF(cx, cy), R * 0.70, R * 0.70)
        p.setPen(QPen(accent if self._running else self.theme.color("muted"), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(cx - 14, cy - R * 0.91), QPointF(cx + 14, cy - R * 0.91))


class StopwatchPage(PageScroll):
    def __init__(self, controller, theme, parent=None) -> None:
        super().__init__(parent, margins=(30, 22, 30, 28), spacing=16)
        self.controller = controller
        self.theme = theme
        self.stopwatch = controller.stopwatch
        self._lap_rows: list[QWidget] = []

        self.content.addWidget(page_header(
            "Stopwatch",
            "Centisecond precision in an instrument you'll want to watch. Record laps and see where your pace lives.",
            "PROFESSIONAL CHRONOMETER",
        ))
        columns = QHBoxLayout()
        columns.setSpacing(16)

        # ------------------------------------------------------------- dial card
        dial_card, dl = card(margins=(24, 20, 24, 20), spacing=10)
        dl.addWidget(eyebrow("ELAPSED TIME"))
        self.dial = StopwatchDial(theme)
        dl.addWidget(self.dial, 1, Qt.AlignmentFlag.AlignHCenter)
        self.status_label = label("Ready when you are.", "muted", align=Qt.AlignmentFlag.AlignCenter)
        dl.addWidget(self.status_label)
        controls = QHBoxLayout()
        controls.setSpacing(10)
        controls.addStretch(1)
        self.start_button = QPushButton("Start")
        self.start_button.setProperty("role", "primary")
        self.start_button.setMinimumSize(126, 48)
        self.start_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.start_button.setAccessibleName("Start or pause stopwatch")
        self.start_button.setObjectName("stopwatchStart")
        self.start_button.clicked.connect(self.toggle)
        controls.addWidget(self.start_button)
        self.lap_button = QPushButton("Lap")
        self.lap_button.setMinimumSize(110, 48)
        self.lap_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.lap_button.setAccessibleName("Record lap")
        self.lap_button.setObjectName("stopwatchLap")
        self.lap_button.clicked.connect(self.record_lap)
        controls.addWidget(self.lap_button)
        self.reset_button = QPushButton("Reset")
        self.reset_button.setProperty("role", "ghost")
        self.reset_button.setMinimumSize(100, 48)
        self.reset_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reset_button.setAccessibleName("Reset stopwatch")
        self.reset_button.setObjectName("stopwatchReset")
        self.reset_button.clicked.connect(self.reset)
        controls.addWidget(self.reset_button)
        controls.addStretch(1)
        dl.addLayout(controls)
        self.keys_hint = label("Space  start / pause     ·     L  lap     ·     R  reset", "caption", align=Qt.AlignmentFlag.AlignCenter)
        dl.addWidget(self.keys_hint)
        columns.addWidget(dial_card, 3)

        # ------------------------------------------------------------ lap ledger
        ledger_card, ll = card(margins=(22, 20, 22, 18), spacing=10)
        ledger_card.setMinimumWidth(365)
        top = QHBoxLayout()
        top.addWidget(eyebrow("LAP LEDGER"))
        top.addStretch(1)
        self.lap_count_pill = label("0 laps", "pill")
        top.addWidget(self.lap_count_pill)
        ll.addLayout(top)
        self.lap_title = label("Every split tells a story.", "h3")
        ll.addWidget(self.lap_title)
        stats = QHBoxLayout()
        stats.setSpacing(8)
        self.best_value = self._stat(stats, "BEST LAP")
        self.avg_value = self._stat(stats, "AVERAGE")
        self.worst_value = self._stat(stats, "SLOWEST")
        ll.addLayout(stats)
        ll.addWidget(divider())
        header = QHBoxLayout()
        header.setSpacing(8)
        header.addWidget(label("LAP", "faint"), 0)
        header.addWidget(label("SPLIT", "faint"), 1)
        header.addWidget(label("TOTAL", "faint"), 1)
        ll.addLayout(header)
        self.ledger_scroll = QScrollArea()
        self.ledger_scroll.setWidgetResizable(True)
        self.ledger_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.ledger_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.ledger_scroll.setMinimumHeight(290)
        self.ledger_scroll.setStyleSheet("QScrollArea { background: transparent; border: none; } QScrollArea > QWidget > QWidget { background: transparent; }")
        self.ledger_scroll.viewport().setStyleSheet("background: transparent;")
        self.ledger_body = QWidget()
        self.ledger_body.setObjectName("Transparent")
        self.laps_layout = QVBoxLayout(self.ledger_body)
        self.laps_layout.setContentsMargins(0, 2, 4, 2)
        self.laps_layout.setSpacing(5)
        self.ledger_scroll.setWidget(self.ledger_body)
        ll.addWidget(self.ledger_scroll, 1)
        columns.addWidget(ledger_card, 2)
        self.content.addLayout(columns, 1)
        self.content.addStretch(1)

        for key, method in (("Space", self.toggle), ("L", self.record_lap), ("R", self.reset)):
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(method)
            setattr(self, "_shortcut_" + key.lower(), shortcut)
        self.refresh_ui()
        self._rebuild_laps()

    def _stat(self, layout: QHBoxLayout, heading: str) -> QLabel:
        frame = QFrame()
        frame.setProperty("role", "inset")
        box = QVBoxLayout(frame)
        box.setContentsMargins(10, 9, 10, 9)
        box.setSpacing(3)
        box.addWidget(label(heading, "faint"))
        value = label("—", "accent")
        value.setFont(display_font(15, QFont.Weight.DemiBold, numeric=True))
        box.addWidget(value)
        layout.addWidget(frame, 1)
        return value

    # ------------------------------------------------------------------ controls
    def toggle(self) -> None:
        running = self.stopwatch.toggle()
        self.refresh_ui()
        self.controller.show_toast("Stopwatch running" if running else "Stopwatch paused")

    def record_lap(self) -> None:
        lap = self.stopwatch.lap()
        if lap is None:
            self.controller.show_toast("Start the stopwatch before recording a lap.")
            return
        self._rebuild_laps()
        self.refresh_ui()

    def reset(self) -> None:
        self.stopwatch.reset()
        self._rebuild_laps()
        self.refresh_ui()

    # -------------------------------------------------------------------- view
    def refresh_live(self) -> None:
        elapsed = self.stopwatch.elapsed()
        self.dial.set_values(elapsed, self.stopwatch.running)

    def refresh_ui(self) -> None:
        running = self.stopwatch.running
        elapsed = self.stopwatch.elapsed()
        self.dial.set_values(elapsed, running)
        if running:
            self.start_button.setText("Pause")
            self.lap_button.setEnabled(True)
            self.status_label.setText("Chronometer running — capture a lap whenever you're ready.")
        else:
            self.start_button.setText("Resume" if elapsed > 0.000001 else "Start")
            self.lap_button.setEnabled(False)
            self.status_label.setText("Paused — resume when you're ready." if elapsed > 0.000001 else "Ready when you are.")
        self.reset_button.setEnabled(elapsed > 0.000001 or bool(self.stopwatch.laps) or running)

    def _rebuild_laps(self) -> None:
        while self.laps_layout.count():
            item = self.laps_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._lap_rows = []
        laps = self.stopwatch.laps
        best, worst = self.stopwatch.best_worst_numbers()
        self.lap_count_pill.setText(f"{len(laps)} lap{'s' if len(laps) != 1 else ''}")
        if len(laps) >= 2:
            fastest = min(laps, key=lambda l: l.lap_time)
            slowest = max(laps, key=lambda l: l.lap_time)
            self.best_value.setText(format_elapsed(fastest.lap_time))
            self.avg_value.setText(format_elapsed(sum(l.lap_time for l in laps) / len(laps)))
            self.worst_value.setText(format_elapsed(slowest.lap_time))
        else:
            self.best_value.setText("—")
            self.avg_value.setText("—")
            self.worst_value.setText("—")
        if not laps:
            self.lap_title.setText("Every split tells a story.")
            hint = label("Press Lap while the stopwatch runs. Your splits, totals and pace will gather here.", "muted", wrap=True)
            hint.setContentsMargins(0, 14, 0, 0)
            self.laps_layout.addWidget(hint)
            self.laps_layout.addStretch(1)
            return
        self.lap_title.setText(f"{len(laps)} split{'s' if len(laps) != 1 else ''} recorded. Best pace highlighted.")
        for lap in reversed(laps):
            row = QFrame()
            row.setProperty("role", "inset")
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(12, 8, 12, 8)
            row_layout.setSpacing(6)
            num_label = label(f"#{lap.number:02d}", "muted")
            num_label.setFixedWidth(36)
            row_layout.addWidget(num_label)
            is_best = best == lap.number and best is not None
            is_worst = worst == lap.number and worst is not None
            split_label = label(format_elapsed(lap.lap_time), "success" if is_best else "warning" if is_worst else "body")
            split_label.setFont(display_font(14, QFont.Weight.DemiBold, numeric=True))
            row_layout.addWidget(split_label, 1)
            if is_best:
                row_layout.addWidget(label("BEST", "pillAccent"))
            elif is_worst:
                row_layout.addWidget(label("SLOW", "pill"))
            total_label = label(format_elapsed(lap.total), "muted")
            total_label.setFont(display_font(13, QFont.Weight.Normal, numeric=True))
            row_layout.addWidget(total_label, 0, Qt.AlignmentFlag.AlignRight)
            self.laps_layout.addWidget(row)
            self._lap_rows.append(row)
        self.laps_layout.addStretch(1)

    def on_show(self) -> None:
        self.refresh_ui()
        self._rebuild_laps()

    def on_tick(self, now: datetime, dt: float = 0.0) -> None:
        if self.stopwatch.running:
            self.refresh_live()
