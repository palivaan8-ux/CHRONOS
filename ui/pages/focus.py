"""Smart Focus: 30–240 minute deep-work chamber with automatic breaks and local insight."""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QConicalGradient, QFont, QLinearGradient, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import (
    QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QProgressBar, QPushButton, QSizePolicy, QSpinBox,
    QVBoxLayout, QWidget,
)

from services.focus_service import (
    AMBIENT_OPTIONS, MAX_FOCUS_MINUTES, MIN_FOCUS_MINUTES, PHASE_FOCUS, PHASE_SHORT_BREAK,
    PHASE_LONG_BREAK, format_remaining,
)
from ..theme import display_font
from ..widgets import PageScroll, ToggleSwitch, card, eyebrow, label, page_header, repolish

AMBIENT_FILES = {"Soft rain": "ambient_soft_rain.wav", "Brown noise": "ambient_brown.wav"}


class FocusDial(QWidget):
    def __init__(self, theme, parent=None) -> None:
        super().__init__(parent)
        self.theme = theme
        self.progress = 0.0
        self.phase: str | None = None
        self.paused = False
        self.setFixedSize(356, 356)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(52, 52, 52, 52)
        layout.addStretch(1)
        self.phase_label = label("READY", "eyebrow", align=Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.phase_label)
        self.time_label = label("30:00", "h1", align=Qt.AlignmentFlag.AlignCenter)
        self.time_label.setFont(display_font(47, QFont.Weight.Bold, numeric=True))
        layout.addWidget(self.time_label)
        self.sub_label = label("minutes, yours", "muted", align=Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.sub_label)
        layout.addStretch(1)
        theme.changed.connect(self.update)

    def set_values(self, progress: float, phase: str | None, paused: bool) -> None:
        self.progress = max(0.0, min(1.0, float(progress)))
        self.phase = phase
        self.paused = paused
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = float(self.width())
        cx = cy = w / 2.0
        R = w * 0.43
        t = self.theme.tokens
        dark = self.theme.resolved == "dark"
        accent = self.theme.color("accent")
        accent2 = self.theme.color("accent2")
        hot = self.theme.color("hot")
        if self.phase == PHASE_SHORT_BREAK:
            accent, accent2 = self.theme.color("success"), self.theme.color("accent")
        elif self.phase == PHASE_LONG_BREAK:
            accent, accent2 = self.theme.color("accent2"), self.theme.color("hot")

        halo = QRadialGradient(QPointF(cx, cy), R * 1.62)
        halo.setColorAt(0.0, QColor(accent2.red(), accent2.green(), accent2.blue(), 80 if dark else 40))
        halo.setColorAt(0.55, QColor(accent.red(), accent.green(), accent.blue(), 34 if dark else 16))
        halo.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(halo)
        p.drawEllipse(QPointF(cx, cy), R * 1.66, R * 1.66)

        # chamber glass
        rect = QRectF(cx - R, cy - R, 2 * R, 2 * R)
        body = QRadialGradient(QPointF(cx - R * 0.3, cy - R * 0.35), R * 1.7)
        body.setColorAt(0.0, self.theme.color("surface_hover"))
        body.setColorAt(0.62, self.theme.color("surface_alt"))
        body.setColorAt(1.0, self.theme.color("input"))
        p.setBrush(body)
        p.drawEllipse(rect.adjusted(12, 12, -12, -12))

        # orbit ticks
        for i in range(48):
            a = math.radians(i * 7.5 - 90)
            major = i % 4 == 0
            r0 = R * (1.015 if major else 1.04)
            r1 = R * 1.095
            p.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), 165 if major else 58), 1.8 if major else 1.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(cx + math.cos(a) * r0, cy + math.sin(a) * r0), QPointF(cx + math.cos(a) * r1, cy + math.sin(a) * r1))

        # base track
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(self.theme.color("border_soft"), 10.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawEllipse(rect)
        # subtle outer hairline
        p.setPen(QPen(self.theme.color("border"), 1.0))
        p.drawEllipse(QPointF(cx, cy), R * 0.78, R * 0.78)

        if self.phase is not None:
            value = max(0.035, self.progress) if self.progress > 0 else 0.015
            grad = QConicalGradient(QPointF(cx, cy), 90.0)
            grad.setColorAt(0.0, accent)
            grad.setColorAt(0.45, accent2)
            grad.setColorAt(0.85, hot)
            grad.setColorAt(1.0, accent)
            alpha = 255 if not self.paused else 130
            p.setBrush(Qt.BrushStyle.NoBrush)
            color = QColor(accent)
            color.setAlpha(alpha)
            pen = QPen(QBrush(grad), 11.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            if self.paused:
                # muted static ring while frozen
                p.setPen(QPen(color if dark else self.theme.color("faint"), 11.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            else:
                p.setPen(pen)
            span = -int(round(360 * 16 * value))
            p.drawArc(rect, 90 * 16, span)
            if not self.paused:
                angle = math.radians(90.0 - 360.0 * value)
                pos = QPointF(cx + math.cos(angle) * R, cy - math.sin(angle) * R)
                glow = QRadialGradient(pos, 24)
                glow.setColorAt(0.0, QColor(255, 255, 255, 215 if dark else 180))
                glow.setColorAt(0.35, QColor(accent.red(), accent.green(), accent.blue(), 120))
                glow.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(glow)
                p.drawEllipse(pos, 22, 22)
                p.setBrush(QColor("#FFFFFF"))
                p.drawEllipse(pos, 4.2, 4.2)

        # centre haze during an active period
        if self.phase is not None and not self.paused:
            pulse = 0.5 + 0.5 * math.sin(self.progress * math.pi * 2.0)
            core = QRadialGradient(QPointF(cx, cy), R * 0.78)
            core.setColorAt(0.0, QColor(accent2.red(), accent2.green(), accent2.blue(), int(20 + pulse * 20)))
            core.setColorAt(1.0, QColor(accent2.red(), accent2.green(), accent2.blue(), 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(core)
            p.drawEllipse(QPointF(cx, cy), R * 0.75, R * 0.75)


class WeekChart(QWidget):
    def __init__(self, theme, parent=None) -> None:
        super().__init__(parent)
        self.theme = theme
        self.days: list[tuple[date, int]] = []
        self.goal_minutes = 60
        self.setMinimumHeight(150)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setAccessibleName("Focus minutes over the last seven days")
        theme.changed.connect(self.update)

    def set_data(self, days: list[tuple[date, int]], goal_minutes: int) -> None:
        self.days = list(days)
        self.goal_minutes = int(goal_minutes)
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        if not self.days or w < 40 or h < 40:
            return
        left, right, top, bottom = 6.0, 6.0, 20.0, 24.0
        chart_h = h - top - bottom
        chart_w = w - left - right
        t = self.theme.tokens
        dark = self.theme.resolved == "dark"
        max_val = max(self.goal_minutes * 1.18, max(m for _, m in self.days) * 1.12, 45.0)
        base_y = top + chart_h

        # goal line
        goal_y = base_y - chart_h * (self.goal_minutes / max_val)
        p.setPen(QPen(self.theme.color("accent"), 1.0, Qt.PenStyle.DashLine))
        p.drawLine(QPointF(left, goal_y), QPointF(w - right, goal_y))
        p.setFont(display_font(10, QFont.Weight.DemiBold))
        p.setPen(self.theme.color("accent"))
        p.drawText(QPointF(left, max(11.0, goal_y - 5)), f"Daily goal · {self.goal_minutes} min")

        slot = chart_w / len(self.days)
        bar_w = min(28.0, slot * 0.46)
        accent = self.theme.color("accent")
        accent2 = self.theme.color("accent2")
        for index, (day, minutes) in enumerate(self.days):
            cx = left + slot * (index + 0.5)
            ratio = max(0.0, min(1.0, minutes / max_val))
            bar_h = max(3.0 if minutes == 0 else 6.0, chart_h * ratio)
            x = cx - bar_w / 2
            y = base_y - bar_h
            is_today = index == len(self.days) - 1
            bar_rect = QRectF(x, y, bar_w, bar_h)
            if is_today:
                grad = QLinearGradient(0, y, 0, base_y)
                grad.setColorAt(0.0, accent)
                grad.setColorAt(1.0, accent2)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(grad)
            elif minutes > 0:
                p.setPen(Qt.PenStyle.NoPen)
                col = QColor(accent if dark else QColor("#0089D6"))
                col.setAlpha(125 if dark else 105)
                p.setBrush(col)
            else:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(self.theme.color("border"))
            p.drawRoundedRect(bar_rect, min(6.0, bar_w / 2), min(6.0, bar_w / 2))
            # minute value
            p.setFont(display_font(11, QFont.Weight.DemiBold))
            p.setPen(self.theme.color("text_strong" if is_today else "muted"))
            value_text = str(minutes) if minutes else "–"
            vw = p.fontMetrics().horizontalAdvance(value_text)
            p.drawText(QPointF(cx - vw / 2, y - 6), value_text)
            # day label
            p.setFont(display_font(11, QFont.Weight.DemiBold if is_today else QFont.Weight.Normal))
            p.setPen(self.theme.color("text_strong" if is_today else "muted"))
            day_text = "Today" if is_today else day.strftime("%a")
            dw = p.fontMetrics().horizontalAdvance(day_text)
            p.drawText(QPointF(cx - dw / 2, h - 6), day_text)


class FocusPage(PageScroll):
    def __init__(self, controller, theme, parent=None) -> None:
        super().__init__(parent, margins=(30, 22, 30, 28), spacing=16)
        self.controller = controller
        self.theme = theme
        self.focus = controller.focus
        self._loading = False
        self._last_stats_second = -1
        self._last_ui_key = None

        self.content.addWidget(page_header(
            "Smart Focus",
            "A protected interval for the work that matters. 30 to 240 minutes, with automatic recovery breaks.",
            "FOCUS CHAMBER",
        ))

        # ---------------------------------------------------------- focus hero
        hero = QFrame()
        hero.setProperty("role", "hero")
        row = QHBoxLayout(hero)
        row.setContentsMargins(24, 18, 28, 18)
        row.setSpacing(24)
        dial_col = QVBoxLayout()
        dial_col.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.dial = FocusDial(theme)
        dial_col.addWidget(self.dial)
        row.addLayout(dial_col, 0)

        right = QVBoxLayout()
        right.setSpacing(9)
        right.addWidget(eyebrow("YOUR FOCUS CHAMBER"))
        self.headline = label("Protect your attention.", "h2")
        self.headline.setFont(display_font(25, QFont.Weight.Bold))
        right.addWidget(self.headline)
        self.subline = label("Name one intention. CHRONOS handles the rhythm, the breaks and the quiet countdown.", "muted", wrap=True)
        right.addWidget(self.subline)

        intention_frame = QFrame()
        intention_frame.setProperty("role", "inset")
        intent_layout = QVBoxLayout(intention_frame)
        intent_layout.setContentsMargins(14, 10, 14, 12)
        intent_layout.setSpacing(5)
        intent_layout.addWidget(eyebrow("INTENTION · WHAT DESERVES YOUR ATTENTION?"))
        self.intention_edit = QLineEdit()
        self.intention_edit.setPlaceholderText("e.g. Finish the observatory proposal")
        self.intention_edit.setMaxLength(120)
        self.intention_edit.setAccessibleName("Focus intention")
        self.intention_edit.setObjectName("focusIntentionEdit")
        saved_intention = self.controller.storage.get("focus_intention", "")
        if isinstance(saved_intention, str):
            self.intention_edit.setText(saved_intention)
        self.intention_edit.editingFinished.connect(self._save_intention)
        intent_layout.addWidget(self.intention_edit)
        right.addWidget(intention_frame)

        duration_row = QHBoxLayout()
        duration_row.setSpacing(6)
        duration_row.addWidget(label("Period", "caption"))
        self._duration_buttons: dict[int, QPushButton] = {}
        for minutes in (30, 45, 60, 90):
            button = QPushButton(str(minutes))
            button.setProperty("role", "chip")
            button.setCheckable(True)
            button.setFixedHeight(30)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setAccessibleName(f"{minutes} minute focus period")
            button.clicked.connect(lambda checked=False, m=minutes: self._chip_clicked(m))
            self._duration_buttons[minutes] = button
            duration_row.addWidget(button)
        self.focus_minutes_spin = QSpinBox()
        self.focus_minutes_spin.setRange(MIN_FOCUS_MINUTES, MAX_FOCUS_MINUTES)
        self.focus_minutes_spin.setSingleStep(5)
        self.focus_minutes_spin.setSuffix(" min")
        self.focus_minutes_spin.setFixedWidth(104)
        self.focus_minutes_spin.setAccessibleName("Custom focus period in minutes")
        self.focus_minutes_spin.setObjectName("focusMinutesSpin")
        self.focus_minutes_spin.setToolTip(f"{MIN_FOCUS_MINUTES}–{MAX_FOCUS_MINUTES} minutes")
        self.focus_minutes_spin.valueChanged.connect(self._duration_changed)
        duration_row.addWidget(self.focus_minutes_spin)
        duration_row.addStretch(1)
        right.addLayout(duration_row)

        options_row = QHBoxLayout()
        options_row.setSpacing(8)
        options_row.addWidget(label("Ambience", "caption"))
        self.ambient_combo = QComboBox()
        self.ambient_combo.addItems(AMBIENT_OPTIONS)
        self.ambient_combo.setFixedWidth(132)
        self.ambient_combo.setAccessibleName("Focus ambience")
        self.ambient_combo.currentTextChanged.connect(self._ambient_changed)
        options_row.addWidget(self.ambient_combo)
        options_row.addSpacing(10)
        self.skip_switch = ToggleSwitch(theme, accessible_name="Skip breaks", object_name="focusSkipSwitch")
        self.skip_switch.toggled.connect(self._skip_changed)
        options_row.addWidget(self.skip_switch)
        options_row.addWidget(label("Skip breaks", "body"))
        options_row.addStretch(1)
        right.addLayout(options_row)
        self.rule_note = label("", "caption", wrap=True)
        right.addWidget(self.rule_note)

        controls = QHBoxLayout()
        controls.setSpacing(8)
        self.start_button = QPushButton("Start focus")
        self.start_button.setProperty("role", "primary")
        self.start_button.setMinimumHeight(42)
        self.start_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.start_button.setObjectName("focusStartButton")
        self.start_button.clicked.connect(self.start_session)
        controls.addWidget(self.start_button)
        self.pause_button = QPushButton("Pause")
        self.pause_button.setMinimumHeight(42)
        self.pause_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.pause_button.setObjectName("focusPauseButton")
        self.pause_button.clicked.connect(self.toggle_pause)
        controls.addWidget(self.pause_button)
        self.skip_button = QPushButton("Skip break")
        self.skip_button.setProperty("role", "ghost")
        self.skip_button.setMinimumHeight(42)
        self.skip_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.skip_button.setObjectName("focusSkipButton")
        self.skip_button.clicked.connect(self.skip_break)
        controls.addWidget(self.skip_button)
        controls.addStretch(1)
        self.end_button = QPushButton("End session")
        self.end_button.setProperty("role", "danger")
        self.end_button.setMinimumHeight(42)
        self.end_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.end_button.setObjectName("focusEndButton")
        self.end_button.clicked.connect(self.end_session)
        controls.addWidget(self.end_button)
        right.addLayout(controls)
        right.addWidget(label("Leaving this page is safe — your session and ambience keep running.", "caption"))
        right.addStretch(1)
        row.addLayout(right, 1)
        self.content.addWidget(hero)

        # ----------------------------------------------------------- momentum
        momentum, ml = card(margins=(22, 16, 22, 14), spacing=10)
        ml.addWidget(label("MOMENTUM", "eyebrow"))
        mrow = QHBoxLayout()
        mrow.setSpacing(20)
        self._momentum_wrap = QWidget()
        self._momentum_wrap.setObjectName("Transparent")
        mrow_host = QHBoxLayout(self._momentum_wrap)
        mrow_host.setContentsMargins(0, 0, 0, 0)
        mrow_host.setSpacing(22)

        left = QVBoxLayout()
        left.setSpacing(4)
        self.today_pill = label("TODAY", "pill")
        left.addWidget(self.today_pill, 0, Qt.AlignmentFlag.AlignLeft)
        today_row = QHBoxLayout()
        today_row.setSpacing(6)
        self.today_value = label("0", "h1")
        self.today_value.setFont(display_font(50, QFont.Weight.Bold, numeric=True))
        self.today_value.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
        self.today_value.setMinimumWidth(46)
        today_row.addWidget(self.today_value)
        unit = label("minutes", "muted")
        unit.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        today_row.addWidget(unit, 0, Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignLeft)
        today_row.addStretch(1)
        left.addLayout(today_row)
        self.yesterday_label = label("", "muted", wrap=True)
        left.addWidget(self.yesterday_label)
        left.addSpacing(4)
        self.goal_bar = QProgressBar()
        self.goal_bar.setRange(0, 100)
        self.goal_bar.setTextVisible(False)
        self.goal_bar.setFixedHeight(8)
        left.addWidget(self.goal_bar)
        self.goal_caption = label("", "caption", wrap=True)
        left.addWidget(self.goal_caption)
        left.addStretch(1)
        left_wrap = QWidget()
        left_wrap.setObjectName("Transparent")
        left_wrap.setLayout(left)
        left_wrap.setFixedWidth(218)
        mrow_host.addWidget(left_wrap)

        middle = QVBoxLayout()
        middle.setSpacing(4)
        middle.addWidget(eyebrow("LAST 7 DAYS · FOCUS MINUTES"))
        self.chart = WeekChart(theme)
        middle.addWidget(self.chart, 1)
        mrow_host.addLayout(middle, 1)

        nudge, nl = card(role="inset", margins=(16, 14, 16, 14), spacing=5)
        nudge.setFixedWidth(270)
        nl.addWidget(eyebrow("ON-DEVICE NUDGE"))
        self.nudge_title = label("", "h3")
        nl.addWidget(self.nudge_title)
        self.nudge_body = label("", "muted", wrap=True)
        nl.addWidget(self.nudge_body)
        nl.addStretch(1)
        mrow_host.addWidget(nudge)
        ml.addWidget(self._momentum_wrap)
        self.content.addWidget(momentum)
        self.content.addStretch(1)

        self.refresh_from_settings()
        self.refresh_stats()

    # ----------------------------------------------------------------- settings
    def refresh_from_settings(self) -> None:
        self._loading = True
        fs = self.focus
        self.focus_minutes_spin.blockSignals(True)
        self.focus_minutes_spin.setValue(int(fs.settings["focus_minutes"]))
        self.focus_minutes_spin.blockSignals(False)
        index = self.ambient_combo.findText(fs.settings.get("ambient_sound", "None"))
        self.ambient_combo.blockSignals(True)
        self.ambient_combo.setCurrentIndex(index if index >= 0 else 0)
        self.ambient_combo.blockSignals(False)
        self.skip_switch.blockSignals(True)
        self.skip_switch.setChecked(bool(fs.settings["skip_breaks"]))
        self.skip_switch.blockSignals(False)
        self._loading = False
        self._sync_chips()
        self.refresh_ui()

    def _sync_chips(self) -> None:
        minutes = int(self.focus.settings["focus_minutes"])
        for value, button in self._duration_buttons.items():
            button.setChecked(value == minutes)

    def _duration_changed(self, value: int) -> None:
        if self._loading:
            return
        if self.focus.active:
            self._loading = True
            self.focus_minutes_spin.setValue(int(self.focus.settings["focus_minutes"]))
            self._loading = False
            self.controller.show_toast("End the current session to change its length.")
            return
        try:
            self.focus.update_settings(focus_minutes=int(value))
        except ValueError:
            return
        self._sync_chips()
        self.refresh_ui()
        self.refresh_stats()

    def _chip_clicked(self, minutes: int) -> None:
        if self.focus.active:
            self._sync_chips()
            self.controller.show_toast("End the current session to change its length.")
            return
        if self.focus_minutes_spin.value() == minutes:
            self._sync_chips()
            self._duration_changed(minutes)
        else:
            self.focus_minutes_spin.setValue(minutes)

    def _ambient_changed(self, name: str) -> None:
        if self._loading:
            return
        try:
            self.focus.update_settings(ambient_sound=name)
        except ValueError:
            return
        if self.focus.active:
            self.controller.sound.set_ambient(AMBIENT_FILES.get(name))
        self.refresh_ui()

    def _skip_changed(self, checked: bool) -> None:
        if self._loading:
            return
        try:
            self.focus.update_settings(skip_breaks=bool(checked))
        except ValueError:
            self.skip_switch.setChecked(not bool(checked))
            return
        self.refresh_ui()
        self.refresh_stats()
        self.controller.show_toast("Breaks will be skipped between periods." if checked else "Automatic recovery breaks are back on.")

    def _save_intention(self) -> None:
        self.controller.storage.set("focus_intention", self.intention_edit.text().strip()[:120])

    # ------------------------------------------------------------------ actions
    def start_session(self) -> bool:
        if self.focus.active:
            return False
        self._save_intention()
        if self.focus_minutes_spin.value() != int(self.focus.settings["focus_minutes"]):
            self.focus.update_settings(focus_minutes=self.focus_minutes_spin.value())
        started = self.focus.start()
        if started:
            self.controller.sound.set_ambient(AMBIENT_FILES.get(self.focus.settings.get("ambient_sound", "None")))
            minutes = int(self.focus.settings["focus_minutes"])
            self.controller.show_toast(f"Focus period started — {minutes} minutes of quiet momentum.")
            self.refresh_all()
            self.controller.on_focus_changed()
        return started

    def toggle_pause(self) -> bool:
        if not self.focus.active:
            return False
        paused = self.focus.toggle_pause()
        self.controller.show_toast("Focus session paused." if paused else "Focus session resumed.")
        self.refresh_all()
        return paused

    def skip_break(self) -> bool:
        skipped = self.focus.skip_break()
        if skipped:
            self.controller.show_toast("Break skipped. Your next focus period has begun.")
            self.refresh_all()
        return skipped

    def end_session(self) -> dict[str, int] | None:
        if not self.focus.active:
            return None
        self._save_intention()
        summary = self.focus.end_session()
        self.controller.sound.stop_ambient()
        self.controller.show_toast(f"Session complete — {self.focus.today_minutes()} focus minutes banked today.")
        self.refresh_all()
        self.controller.on_focus_changed()
        return summary

    # -------------------------------------------------------------------- view
    def refresh_ui(self) -> None:
        fs = self.focus
        active = fs.active
        paused = fs.paused
        phase = fs.phase
        settings = fs.settings
        if not active:
            minutes = int(settings["focus_minutes"])
            self.dial.phase_label.setText("READY")
            self.dial.time_label.setText(format_remaining(minutes * 60))
            self.dial.sub_label.setText("minutes, yours")
            self.dial.set_values(0.0, None, False)
            self.start_button.setEnabled(True)
            self.start_button.setText("Start focus")
            self.pause_button.setEnabled(False)
            self.pause_button.setText("Pause")
            self.skip_button.setEnabled(False)
            self.end_button.setEnabled(False)
            self.focus_minutes_spin.setEnabled(True)
        else:
            self.dial.phase_label.setText(fs.phase_label().upper())
            self.dial.time_label.setText(format_remaining(fs.remaining_seconds()))
            if phase == PHASE_FOCUS:
                sub = "Uninterrupted focus" if not paused else "Frozen — resume soon"
            elif phase == PHASE_SHORT_BREAK:
                sub = "Short recovery break" if not paused else "Break paused"
            else:
                sub = "Long recovery break" if not paused else "Break paused"
            self.dial.sub_label.setText(sub)
            self.dial.set_values(fs.progress(), phase, paused)
            self.start_button.setEnabled(False)
            self.start_button.setText("Session active")
            self.pause_button.setEnabled(True)
            self.pause_button.setText("Resume" if paused else "Pause")
            self.skip_button.setEnabled(fs.in_break and not paused)
            self.end_button.setEnabled(True)
            self.focus_minutes_spin.setEnabled(False)
        for button in self._duration_buttons.values():
            button.setEnabled(not active)
        if settings["skip_breaks"]:
            note = "Skip breaks is on: each focus period rolls straight into the next, with no recovery break."
        else:
            note = (f"When {settings['focus_minutes']} minutes finish, a {settings['short_break_minutes']}-minute short break "
                    f"begins automatically. After {settings['periods_before_long_break']} focus periods, a "
                    f"{settings['long_break_minutes']}-minute long break follows.")
            if active:
                note += " Changes to period length apply to your next session."
        self.rule_note.setText(note)

    def refresh_stats(self) -> None:
        fs = self.focus
        today = fs.today_minutes()
        yesterday = fs.yesterday_minutes()
        streak = fs.streak_days()
        goal = int(fs.settings["daily_goal_minutes"])
        progress = fs.goal_progress()
        self.today_value.setText(str(today))
        self.today_pill.setText("TODAY · IN SESSION" if fs.active else "TODAY")
        self.yesterday_label.setText(f"Yesterday {yesterday} min  ·  {streak}-day streak")
        self.goal_bar.setValue(int(round(progress * 100)))
        self.goal_caption.setText(f"{int(round(progress * 100))}% of your {goal}-minute daily goal")
        days = []
        for offset in range(6, -1, -1):
            day = date.today() - timedelta(days=offset) if not hasattr(fs, "_today_fn") else fs._today_fn() - timedelta(days=offset)
            days.append((day, fs.minutes_for_day(day)))
        self.chart.set_data(days, goal)
        self._update_nudge(today, streak, goal, yesterday)

    def _update_nudge(self, today: int, streak: int, goal: int, yesterday: int) -> None:
        fs = self.focus
        if fs.active:
            if fs.in_break and not fs.paused:
                title = "Recovery is productive."
                body = "Look away from the screen and let your eyes reach the horizon. The next focus period begins on its own."
            elif fs.paused:
                title = "Your chamber is frozen."
                body = "Nothing is lost. Take the breath you need, then resume when the room around you settles."
            else:
                title = "You're in the chamber."
                body = "Stay with one thing. If a distraction arrives, write it down and return — CHRONOS keeps the time."
                if fs.settings["skip_breaks"]:
                    body += " Breaks are skipped for this session."
        elif today == 0 and datetime.now().hour < 12:
            title = "Start before the noise."
            body = "One 30-minute period before the day fills up is the cleanest vote for the day you intended."
        elif today == 0:
            title = "One small beginning."
            body = "Thirty minutes is enough to make a dent. Name one intention and start the dial."
        elif today >= goal:
            title = "Goal met. Surplus mode."
            body = "You've already crossed today's goal. Everything after this is margin, not obligation."
        elif streak >= 3:
            title = "Rhythm in motion."
            body = f"{streak} days of showing up speak louder than one perfect day. One more period keeps the chain alive."
        elif yesterday > today:
            title = "Close the gap gently."
            body = f"Yesterday held {yesterday} minutes; today holds {today}. One 30-minute block narrows it without pressure."
        else:
            title = "Finish with one clear block."
            body = f"You need {max(0, goal - today)} minutes to reach today's goal. Choose the smallest period that feels honest."
        self.nudge_title.setText(title)
        self.nudge_body.setText(body)

    def refresh_all(self) -> None:
        self.refresh_ui()
        self.refresh_stats()
        self._last_stats_second = datetime.now().second

    def on_show(self) -> None:
        self.refresh_from_settings()
        self.refresh_stats()
        self._last_stats_second = -1

    def on_tick(self, now: datetime, dt: float = 0.0) -> None:
        key = (self.focus.phase, self.focus.paused)
        if self.focus.active:
            self.refresh_ui()
        elif key != self._last_ui_key:
            self.refresh_ui()
        self._last_ui_key = key
        if now.second != self._last_stats_second:
            self._last_stats_second = now.second
            self.refresh_stats()
