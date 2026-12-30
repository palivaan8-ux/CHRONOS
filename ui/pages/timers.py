"""Multiple Timers: a calm deck of live countdowns with tactile dial progress."""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QConicalGradient, QFont, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSizePolicy, QSpinBox,
    QVBoxLayout, QWidget,
)

from services.timer_service import (
    FINISHED, IDLE, PAUSED, RUNNING, TimerItem, display_seconds, format_clock,
)
from ..theme import display_font
from ..widgets import IconButton, PageScroll, card, eyebrow, label, page_header, repolish


class TimerDial(QWidget):
    def __init__(self, theme, parent=None) -> None:
        super().__init__(parent)
        self.theme = theme
        self.progress = 0.0
        self.running = False
        self.finished = False
        self.setFixedSize(146, 146)
        self.time_label = QLabel("00:00:00", self)
        self.time_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.time_label.setFont(display_font(18, QFont.Weight.DemiBold, numeric=True))
        self.time_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.time_label.setGeometry(10, 10, 126, 126)
        theme.changed.connect(self.update)

    def set_values(self, text: str, progress: float, state: str) -> None:
        self.time_label.setText(text)
        self.progress = max(0.0, min(1.0, float(progress)))
        self.running = state == RUNNING
        self.finished = state == FINISHED
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = float(self.width())
        rect = QRectF(11, 11, w - 22, w - 22)
        t = self.theme.tokens
        accent = QColor(str(t["accent"]))
        accent2 = QColor(str(t["accent2"]))
        # inner well
        well = QRadialGradient(QPointF(w * 0.42, w * 0.36), w * 0.62)
        well.setColorAt(0.0, QColor(accent2 if self.finished else accent).lighter(120) if self.running else self.theme.color("surface_alt"))
        well.setColorAt(1.0, self.theme.color("input"))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(well)
        p.drawEllipse(rect.adjusted(4, 4, -4, -4))
        # track
        track = QColor(str(t["border"]))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(track, 7.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawEllipse(rect)
        # progress
        if self.progress > 0.001:
            grad = QConicalGradient(rect.center(), 90.0)
            if self.finished:
                grad.setColorAt(0.0, self.theme.color("success"))
                grad.setColorAt(1.0, self.theme.color("accent"))
            else:
                grad.setColorAt(0.0, accent)
                grad.setColorAt(0.5, accent2)
                grad.setColorAt(1.0, QColor(str(t["hot"])))
            pen = QPen(QBrush(grad), 7.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.drawArc(rect, 90 * 16, -int(round(360 * 16 * self.progress)))
        # tiny orbit dot at the arc head while running
        if self.running and self.progress > 0.001:
            import math

            angle = math.radians(90.0 - 360.0 * self.progress)
            radius = rect.width() / 2.0
            pos = QPointF(rect.center().x() + math.cos(angle) * radius, rect.center().y() - math.sin(angle) * radius)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(self.theme.color("text_strong"))
            p.drawEllipse(pos, 4.2, 4.2)


class _TimerCard(QFrame):
    def __init__(self, page: "TimersPage", timer_id: str, parent=None) -> None:
        super().__init__(parent)
        self.page = page
        self.timer_id = timer_id
        self.setProperty("role", "card")
        self.setMinimumHeight(178)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(18, 16, 16, 16)
        layout.setSpacing(14)
        self.dial = TimerDial(page.theme)
        layout.addWidget(self.dial, 0, Qt.AlignmentFlag.AlignVCenter)
        right = QVBoxLayout()
        right.setSpacing(4)
        top = QHBoxLayout()
        top.setSpacing(6)
        self.name_label = label("", "h3")
        top.addWidget(self.name_label, 1)
        self.state_label = label("", "pill")
        top.addWidget(self.state_label)
        right.addLayout(top)
        self.detail_label = label("", "muted", wrap=True)
        right.addWidget(self.detail_label)
        right.addStretch(1)
        buttons = QHBoxLayout()
        buttons.setSpacing(6)
        self.start_button = QPushButton("Start")
        self.start_button.setProperty("role", "primary")
        self.start_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.start_button.setObjectName(f"timer_start_{timer_id}")
        self.start_button.clicked.connect(lambda: page.toggle_timer(timer_id))
        buttons.addWidget(self.start_button)
        self.reset_button = QPushButton("Reset")
        self.reset_button.setProperty("role", "ghost")
        self.reset_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reset_button.setObjectName(f"timer_reset_{timer_id}")
        self.reset_button.clicked.connect(lambda: page.reset_timer(timer_id))
        buttons.addWidget(self.reset_button)
        self.edit_button = QPushButton("Edit")
        self.edit_button.setProperty("role", "ghost")
        self.edit_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.edit_button.setObjectName(f"timer_edit_{timer_id}")
        self.edit_button.clicked.connect(lambda: page.edit_timer(timer_id))
        buttons.addWidget(self.edit_button)
        buttons.addStretch(1)
        self.delete_button = IconButton(page.theme, "trash", "Delete timer", size=32, icon_size=15, color_key="muted", object_name=f"timer_delete_{timer_id}")
        self.delete_button.clicked.connect(lambda: page.delete_timer(timer_id))
        buttons.addWidget(self.delete_button)
        right.addLayout(buttons)
        layout.addLayout(right, 1)
        self._last_role = "pill"
        self.refresh()

    def refresh(self) -> None:
        item = self.page.controller.timers.get(self.timer_id)
        if item is None:
            return
        seconds = display_seconds(item.remaining_ms)
        text = format_clock(seconds)
        self.dial.set_values(text, item.progress(), item.state)
        self.name_label.setText(item.name)
        if item.state == RUNNING:
            self.state_label.setText("Running")
            self.detail_label.setText(f"{format_clock(int(round(item.total_seconds)))} countdown · in progress")
            self.start_button.setText("Pause")
            self.reset_button.setEnabled(True)
        elif item.state == PAUSED:
            self.state_label.setText("Paused")
            self.detail_label.setText(f"{format_clock(int(round(item.total_seconds)))} countdown · frozen, resume when ready")
            self.start_button.setText("Resume")
            self.reset_button.setEnabled(True)
        elif item.state == FINISHED:
            self.state_label.setText("Complete")
            self.detail_label.setText("The timer reached zero. Restart it or reset the dial.")
            self.start_button.setText("Restart")
            self.reset_button.setEnabled(True)
        else:
            self.state_label.setText("Ready")
            self.detail_label.setText(f"{format_clock(int(round(item.total_seconds)))} countdown · ready when you are")
            self.start_button.setText("Start")
            self.reset_button.setEnabled(False)
        role = "pillAccent" if item.state == RUNNING else "pill"
        if role != self._last_role:
            self._last_role = role
            self.state_label.setProperty("role", role)
            repolish(self.state_label)


class TimersPage(PageScroll):
    def __init__(self, controller, theme, parent=None) -> None:
        super().__init__(parent, margins=(30, 22, 30, 28), spacing=16)
        self.controller = controller
        self.theme = theme
        self._cards: dict[str, _TimerCard] = {}
        self._editing_id: str | None = None

        self.content.addWidget(page_header(
            "Timers",
            "Stack as many countdowns as you need. Each dial keeps its own pace, even in the background.",
            "MULTI-TIMER DECK",
        ))

        # -------------------------------------------------------------- composer
        self.composer, comp = card(margins=(22, 16, 22, 16), spacing=10)
        top = QHBoxLayout()
        top.addWidget(eyebrow("CRAFT A TIMER"))
        self.mode_pill = label("NEW", "pill")
        top.addWidget(self.mode_pill)
        top.addStretch(1)
        self.form_error = label("", "error")
        top.addWidget(self.form_error)
        comp.addLayout(top)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("Name it — Tea, Bake, Stretch… (optional)")
        self.name_edit.setMaxLength(60)
        self.name_edit.setAccessibleName("Timer name")
        self.name_edit.setObjectName("timerNameEdit")
        self.name_edit.returnPressed.connect(self._primary_clicked)
        row.addWidget(self.name_edit, 1)
        self.hours_spin = self._spin(0, 99, "h", 82, "Timer hours")
        self.minutes_spin = self._spin(0, 59, "m", 88, "Timer minutes")
        self.seconds_spin = self._spin(0, 59, "s", 82, "Timer seconds")
        for spin in (self.hours_spin, self.minutes_spin, self.seconds_spin):
            row.addWidget(spin)
            spin.valueChanged.connect(self._spin_edited)
        self.save_button = QPushButton("Add && start")
        self.save_button.setProperty("role", "primary")
        self.save_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_button.setMinimumHeight(40)
        self.save_button.setObjectName("timerSaveButton")
        self.save_button.clicked.connect(self._primary_clicked)
        row.addWidget(self.save_button)
        self.add_paused_button = QPushButton("Add paused")
        self.add_paused_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_paused_button.setMinimumHeight(40)
        self.add_paused_button.setObjectName("timerAddPausedButton")
        self.add_paused_button.clicked.connect(self._add_paused_clicked)
        row.addWidget(self.add_paused_button)
        comp.addLayout(row)

        presets = QHBoxLayout()
        presets.setSpacing(6)
        presets.addWidget(label("Quick set", "caption"))
        for text, (h, m, s) in (("1 min", (0, 1, 0)), ("3 min", (0, 3, 0)), ("5 min", (0, 5, 0)), ("10 min", (0, 10, 0)), ("25 min", (0, 25, 0)), ("1 hour", (1, 0, 0))):
            chip = QPushButton(text)
            chip.setProperty("role", "chip")
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.clicked.connect(lambda checked=False, h=h, m=m, s=s: self.set_duration(h, m, s))
            presets.addWidget(chip)
        presets.addStretch(1)
        self.cancel_edit_button = QPushButton("Cancel edit")
        self.cancel_edit_button.setProperty("role", "ghost")
        self.cancel_edit_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_edit_button.clicked.connect(self.reset_composer)
        self.cancel_edit_button.hide()
        presets.addWidget(self.cancel_edit_button)
        comp.addLayout(presets)
        self.content.addWidget(self.composer)

        deck_head = QHBoxLayout()
        deck_head.addWidget(eyebrow("LIVE DECK"))
        self.deck_count = label("0 timers", "pill")
        deck_head.addWidget(self.deck_count)
        deck_head.addStretch(1)
        deck_head.addWidget(label("Timers run while CHRONOS is open.", "caption"))
        self.content.addLayout(deck_head)

        self.grid_host = QWidget()
        self.grid_host.setObjectName("Transparent")
        self.grid = QGridLayout(self.grid_host)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(14)
        self.grid.setVerticalSpacing(14)
        self.grid.setColumnStretch(0, 1)
        self.grid.setColumnStretch(1, 1)
        self.content.addWidget(self.grid_host)
        self.content.addStretch(1)
        self.reset_composer()
        self.refresh_cards()

    def _spin(self, minimum: int, maximum: int, suffix: str, width: int, name: str) -> QSpinBox:
        spin = QSpinBox()
        spin.setRange(minimum, maximum)
        spin.setSuffix(f" {suffix}")
        spin.setFixedWidth(width)
        spin.setAccessibleName(name)
        return spin

    # ------------------------------------------------------------------ composer
    def set_duration(self, hours: int, minutes: int, seconds: int) -> None:
        self.hours_spin.setValue(int(hours))
        self.minutes_spin.setValue(int(minutes))
        self.seconds_spin.setValue(int(seconds))

    def _spin_edited(self) -> None:
        if self.form_error.text():
            self.form_error.setText("")

    def reset_composer(self, *args) -> None:
        self._editing_id = None
        self.name_edit.clear()
        self.set_duration(0, 5, 0)
        self.mode_pill.setText("NEW")
        self.save_button.setText("Add && start")
        self.add_paused_button.setEnabled(True)
        self.cancel_edit_button.hide()
        self.form_error.setText("")

    def _primary_clicked(self) -> None:
        if self._editing_id:
            self._save_edit()
        else:
            total = self.hours_spin.value() * 3600 + self.minutes_spin.value() * 60 + self.seconds_spin.value()
            self.add_timer(self.name_edit.text(), total, start=True)

    def _add_paused_clicked(self) -> None:
        total = self.hours_spin.value() * 3600 + self.minutes_spin.value() * 60 + self.seconds_spin.value()
        self.add_timer(self.name_edit.text(), total, start=False)

    def add_timer(self, name: str, total_seconds: int, *, start: bool = True) -> TimerItem | None:
        try:
            item = self.controller.timers.add_timer(name, int(total_seconds))
            if start:
                self.controller.timers.start(item.id)
            else:
                # "Add paused" creates a full-duration timer held in the paused state.
                self.controller.timers.start(item.id)
                self.controller.timers.pause(item.id)
        except (ValueError, KeyError) as exc:
            self.form_error.setText(str(exc))
            return None
        self.reset_composer()
        self.refresh_cards()
        self.controller.show_toast(f"“{item.name}” {'started' if start else 'added to the deck'}")
        self.controller.on_timers_changed()
        return item

    def edit_timer(self, timer_id: str) -> bool:
        item = self.controller.timers.get(timer_id)
        if item is None:
            return False
        self._editing_id = timer_id
        self.name_edit.setText(item.name)
        total = int(round(item.total_seconds))
        hours, rem = divmod(total, 3600)
        minutes, seconds = divmod(rem, 60)
        self.set_duration(hours, minutes, seconds)
        self.mode_pill.setText("EDITING")
        self.save_button.setText("Save changes")
        self.add_paused_button.setEnabled(False)
        self.cancel_edit_button.show()
        self.form_error.setText("")
        self.ensureWidgetVisible(self.composer)
        self.name_edit.setFocus(Qt.FocusReason.OtherFocusReason)
        return True

    def _save_edit(self) -> bool:
        if not self._editing_id:
            return False
        total = self.hours_spin.value() * 3600 + self.minutes_spin.value() * 60 + self.seconds_spin.value()
        try:
            item = self.controller.timers.update_timer(self._editing_id, self.name_edit.text(), total)
        except (ValueError, KeyError) as exc:
            self.form_error.setText(str(exc))
            return False
        self.reset_composer()
        self.refresh_cards()
        self.controller.show_toast(f"“{item.name}” updated")
        self.controller.on_timers_changed()
        return True

    # ----------------------------------------------------------------- operations
    def toggle_timer(self, timer_id: str) -> None:
        try:
            item = self.controller.timers.toggle(timer_id)
        except KeyError:
            return
        card = self._cards.get(timer_id)
        if card is not None:
            card.refresh()
        self.controller.show_toast(f"“{item.name}” {'running' if item.state == RUNNING else 'paused' if item.state == PAUSED else 'ready'}")
        self.controller.on_timers_changed()

    def reset_timer(self, timer_id: str) -> None:
        try:
            item = self.controller.timers.reset(timer_id)
        except KeyError:
            return
        card = self._cards.get(timer_id)
        if card is not None:
            card.refresh()
        self.controller.on_timers_changed()

    def delete_timer(self, timer_id: str) -> bool:
        item = self.controller.timers.get(timer_id)
        removed = self.controller.timers.delete_timer(timer_id)
        if not removed:
            return False
        if self._editing_id == timer_id:
            self.reset_composer()
        self.refresh_cards()
        self.controller.show_toast(f"“{item.name if item else 'Timer'}” removed")
        self.controller.on_timers_changed()
        return True

    def refresh_cards(self) -> None:
        while self.grid.count():
            item = self.grid.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._cards = {}
        timers = list(self.controller.timers.timers)
        running = sum(1 for t in timers if t.state == RUNNING)
        self.deck_count.setText(f"{len(timers)} timer{'s' if len(timers) != 1 else ''} · {running} running")
        if not timers:
            empty = QFrame()
            empty.setProperty("role", "inset")
            el = QVBoxLayout(empty)
            el.setContentsMargins(24, 26, 24, 26)
            el.addWidget(label("The deck is clear.", "h3"))
            el.addWidget(label("Craft a countdown above — or three. Each one gets its own dial.", "muted", wrap=True))
            self.grid.addWidget(empty, 0, 0, 1, 2)
            return
        for index, item in enumerate(timers):
            card = _TimerCard(self, item.id)
            self._cards[item.id] = card
            self.grid.addWidget(card, index // 2, index % 2)

    def on_show(self) -> None:
        self.refresh_cards()

    def on_tick(self, now: datetime, dt: float = 0.0) -> None:
        for card in list(self._cards.values()):
            item = self.controller.timers.get(card.timer_id)
            if item is not None:
                card.refresh()
