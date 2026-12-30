"""Advanced Alarm System: schedule, repeat patterns, snooze and a live next-up card."""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QTime, Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QTimeEdit, QVBoxLayout, QWidget,
)

from services.alarm_service import ALARM_SOUNDS, SNOOZE_OPTIONS
from ..theme import display_font
from ..widgets import IconButton, PageScroll, ToggleSwitch, card, divider, eyebrow, label, page_header, repolish

DAY_LABELS = ("Mo", "Tu", "We", "Th", "Fr", "Sa", "Su")


class _AlarmRow(QFrame):
    def __init__(self, page: "AlarmsPage", alarm, parent=None) -> None:
        super().__init__(parent)
        self.page = page
        self.alarm = alarm
        self.alarm_id = alarm.id
        self.setProperty("role", "inset")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(20, 13, 14, 13)
        layout.setSpacing(14)

        self.time_label = label(f"{alarm.display_time()} {alarm.period()}", "h2")
        self.time_label.setFont(display_font(27, QFont.Weight.DemiBold, numeric=True))
        self.time_label.setMinimumWidth(142)
        layout.addWidget(self.time_label)

        middle = QVBoxLayout()
        middle.setSpacing(2)
        self.title_label = label(alarm.label, "h3")
        middle.addWidget(self.title_label)
        self.repeat_label = label(f"{alarm.repeat_text()}  ·  {alarm.sound}  ·  Snooze {alarm.snooze_minutes} min", "muted")
        middle.addWidget(self.repeat_label)
        layout.addLayout(middle, 1)

        self.status_label = label("", "accent")
        layout.addWidget(self.status_label)

        self.enabled_switch = ToggleSwitch(page.theme, checked=alarm.enabled, accessible_name=f"Enable alarm {alarm.label}", object_name=f"alarm_toggle_{alarm.id}")
        self.enabled_switch.toggled.connect(lambda checked, aid=self.alarm_id: page.toggle_alarm(aid, checked))
        layout.addWidget(self.enabled_switch)

        self.edit_button = IconButton(page.theme, "pencil", f"Edit {alarm.label}", size=32, icon_size=15, object_name=f"alarm_edit_{alarm.id}")
        self.edit_button.setAccessibleName(f"Edit alarm {alarm.label}")
        self.edit_button.clicked.connect(lambda checked=False, aid=self.alarm_id: page.edit_alarm(aid))
        layout.addWidget(self.edit_button)
        self.delete_button = IconButton(page.theme, "trash", f"Delete {alarm.label}", size=32, icon_size=15, color_key="muted", object_name=f"alarm_delete_{alarm.id}")
        self.delete_button.setAccessibleName(f"Delete alarm {alarm.label}")
        self.delete_button.clicked.connect(lambda checked=False, aid=self.alarm_id: page.delete_alarm(aid))
        layout.addWidget(self.delete_button)
        self.refresh()

    def refresh(self) -> None:
        service = self.page.controller.alarms
        alarm = service.get(self.alarm_id) or self.alarm
        self.alarm = alarm
        self.enabled_switch.blockSignals(True)
        self.enabled_switch.setChecked(bool(alarm.enabled))
        self.enabled_switch.blockSignals(False)
        self.status_label.setText(service.time_until_text(alarm))
        role = "accent" if alarm.enabled else "muted"
        if self.status_label.property("role") != role:
            self.status_label.setProperty("role", role)
            repolish(self.status_label)
        self.repeat_label.setText(f"{alarm.repeat_text()}  ·  {alarm.sound}  ·  Snooze {alarm.snooze_minutes} min")
        self.time_label.setText(f"{alarm.display_time()} {alarm.period()}")


class AlarmsPage(PageScroll):
    def __init__(self, controller, theme, parent=None) -> None:
        super().__init__(parent, margins=(30, 22, 30, 28), spacing=16)
        self.controller = controller
        self.theme = theme
        self._editing_id: str | None = None
        self._rows: dict[str, _AlarmRow] = {}
        self._last_tick_second = -1

        self.content.addWidget(page_header(
            "Alarms",
            "Wake with intention. Compose repeating rhythms, preview sounds and snooze on your terms.",
            "ADVANCED ALARM SYSTEM",
        ))

        # ----------------------------------------------------------- next-up hero
        hero = QFrame()
        hero.setProperty("role", "hero")
        hero_layout = QHBoxLayout(hero)
        hero_layout.setContentsMargins(26, 18, 22, 18)
        hero_layout.setSpacing(18)
        left = QVBoxLayout()
        left.setSpacing(2)
        left.addWidget(eyebrow("NEXT UP"))
        self.next_time = label("—", "h2")
        self.next_time.setFont(display_font(36, QFont.Weight.DemiBold, numeric=True))
        left.addWidget(self.next_time)
        right = QVBoxLayout()
        right.setSpacing(3)
        right.addStretch(1)
        self.next_title = label("No alarm scheduled", "h3")
        right.addWidget(self.next_title)
        self.next_detail = label("Set your first alarm below and CHRONOS will keep watch.", "muted", wrap=True)
        right.addWidget(self.next_detail)
        right.addStretch(1)
        hero_layout.addLayout(left, 0)
        line = QFrame()
        line.setFixedWidth(1)
        line.setProperty("role", "divider")
        hero_layout.addWidget(line)
        hero_layout.addLayout(right, 1)
        self.new_button = QPushButton("+  New alarm")
        self.new_button.setProperty("role", "primary")
        self.new_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.new_button.setMinimumHeight(40)
        self.new_button.clicked.connect(self.focus_composer)
        hero_layout.addWidget(self.new_button)
        self.content.addWidget(hero)

        # -------------------------------------------------------------- composer
        self.composer, comp = card(margins=(22, 18, 22, 16), spacing=10)
        comp_top = QHBoxLayout()
        comp_top.addWidget(eyebrow("ALARM COMPOSER"))
        comp_top.addSpacing(8)
        self.mode_pill = label("NEW", "pill")
        comp_top.addWidget(self.mode_pill)
        comp_top.addStretch(1)
        self.preview_button = QPushButton("♪  Preview sound")
        self.preview_button.setProperty("role", "ghost")
        self.preview_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.preview_button.clicked.connect(self.preview_sound)
        comp_top.addWidget(self.preview_button)
        comp.addLayout(comp_top)

        fields = QHBoxLayout()
        fields.setSpacing(10)
        self.time_edit = QTimeEdit(QTime(7, 30))
        self.time_edit.setDisplayFormat("hh:mm AP")
        self.time_edit.setFixedWidth(128)
        self.time_edit.setAccessibleName("Alarm time")
        self.time_edit.setObjectName("alarmTimeEdit")
        self.time_edit.setStyleSheet("font-size: 20px; font-weight: 650; padding: 7px 10px;")
        fields.addWidget(self.time_edit)
        self.label_edit = QLineEdit()
        self.label_edit.setPlaceholderText("Label — Wake up, Standup, Tea…")
        self.label_edit.setMaxLength(60)
        self.label_edit.setAccessibleName("Alarm label")
        self.label_edit.setObjectName("alarmLabelEdit")
        fields.addWidget(self.label_edit, 1)
        self.sound_combo = QComboBox()
        self.sound_combo.addItems(list(ALARM_SOUNDS.keys()))
        self.sound_combo.setAccessibleName("Alarm sound")
        self.sound_combo.setFixedWidth(118)
        fields.addWidget(self.sound_combo)
        self.snooze_combo = QComboBox()
        for minutes in SNOOZE_OPTIONS:
            self.snooze_combo.addItem(f"{minutes} min", minutes)
        self.snooze_combo.setCurrentIndex(1)
        self.snooze_combo.setAccessibleName("Snooze duration")
        self.snooze_combo.setFixedWidth(100)
        fields.addWidget(self.snooze_combo)
        self.save_button = QPushButton("Set alarm")
        self.save_button.setProperty("role", "primary")
        self.save_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_button.setMinimumHeight(40)
        self.save_button.clicked.connect(self.save_alarm)
        fields.addWidget(self.save_button)
        self.cancel_button = QPushButton("Clear")
        self.cancel_button.setProperty("role", "ghost")
        self.cancel_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_button.clicked.connect(self.reset_composer)
        fields.addWidget(self.cancel_button)
        comp.addLayout(fields)

        repeat_row = QHBoxLayout()
        repeat_row.setSpacing(7)
        self.repeat_switch = ToggleSwitch(theme, accessible_name="Repeat alarm", object_name="alarmRepeatSwitch")
        self.repeat_switch.toggled.connect(self._repeat_toggled)
        repeat_row.addWidget(self.repeat_switch)
        repeat_row.addWidget(label("Repeat", "body"))
        repeat_row.addSpacing(6)
        self.day_buttons: dict[int, QPushButton] = {}
        for weekday, text in enumerate(DAY_LABELS):
            button = QPushButton(text)
            button.setProperty("role", "chip")
            button.setCheckable(True)
            button.setFixedSize(44, 30)
            button.setStyleSheet("padding: 0px; font-size: 11px;")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setAccessibleName("Repeat on " + ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")[weekday])
            button.setObjectName(f"alarmDay{weekday}")
            button.setEnabled(False)
            button.clicked.connect(lambda checked=False, b=button: self._ensure_repeat_on())
            self.day_buttons[weekday] = button
            repeat_row.addWidget(button)
        repeat_row.addSpacing(8)
        for text, days in (("Weekdays", [0, 1, 2, 3, 4]), ("Weekends", [5, 6]), ("Every day", [0, 1, 2, 3, 4, 5, 6])):
            quick = QPushButton(text)
            quick.setProperty("role", "ghost")
            quick.setCursor(Qt.CursorShape.PointingHandCursor)
            quick.setStyleSheet("padding: 4px 9px; font-size: 11px;")
            quick.clicked.connect(lambda checked=False, d=days: self.set_repeat(True, d))
            quick.setEnabled(False)
            setattr(self, "_quick_" + text.split()[0].lower(), quick)
            repeat_row.addWidget(quick)
        repeat_row.addStretch(1)
        self.form_error = label("", "error", wrap=True)
        self.form_error.hide()
        repeat_row.addWidget(self.form_error)
        comp.addLayout(repeat_row)
        self.content.addWidget(self.composer)

        # ----------------------------------------------------------------- list
        list_head = QHBoxLayout()
        list_head.addWidget(eyebrow("YOUR ALARMS"))
        self.count_pill = label("0 scheduled", "pill")
        list_head.addWidget(self.count_pill)
        list_head.addStretch(1)
        list_head.addWidget(label("Alarms ring while CHRONOS is open and awake.", "caption"))
        self.content.addLayout(list_head)
        self._list_wrap = QWidget()
        self._list_wrap.setObjectName("Transparent")
        self._list_layout = QVBoxLayout(self._list_wrap)
        self._list_layout.setContentsMargins(0, 0, 0, 0)
        self._list_layout.setSpacing(10)
        self.content.addWidget(self._list_wrap)
        self.content.addStretch(1)
        self.reset_composer(announce=False)
        self.refresh_view()

    # ----------------------------------------------------------------- controls
    def focus_composer(self) -> None:
        self.time_edit.setFocus(Qt.FocusReason.OtherFocusReason)
        self.ensureWidgetVisible(self.composer)

    def _repeat_toggled(self, checked: bool) -> None:
        for button in self.day_buttons.values():
            button.setEnabled(checked)
        for name in ("_quick_weekdays", "_quick_weekends", "_quick_every"):
            getattr(self, name).setEnabled(checked)
        if checked and not any(button.isChecked() for button in self.day_buttons.values()):
            for wd in range(5):
                self.day_buttons[wd].setChecked(True)

    def _ensure_repeat_on(self) -> None:
        if not self.repeat_switch.isChecked():
            self.repeat_switch.setChecked(True)

    def set_repeat(self, enabled: bool, days: list[int] | None = None) -> None:
        if enabled and not self.repeat_switch.isChecked():
            self.repeat_switch.setChecked(True)
        elif not enabled and self.repeat_switch.isChecked():
            self.repeat_switch.setChecked(False)
        for wd, button in self.day_buttons.items():
            button.setChecked(bool(enabled and days is not None and wd in days))

    def selected_days(self) -> list[int]:
        return sorted(wd for wd, button in self.day_buttons.items() if button.isChecked())

    def _show_error(self, text: str) -> None:
        self.form_error.setText(text)
        self.form_error.show()

    def _clear_error(self) -> None:
        self.form_error.setText("")
        self.form_error.hide()

    def reset_composer(self, *args, announce: bool = True) -> None:
        self._editing_id = None
        self.time_edit.setTime(QTime(7, 30))
        self.label_edit.clear()
        self.sound_combo.setCurrentIndex(0)
        self.snooze_combo.setCurrentIndex(1)
        self.repeat_switch.setChecked(False)
        for button in self.day_buttons.values():
            button.setChecked(False)
            button.setEnabled(False)
        for name in ("_quick_weekdays", "_quick_weekends", "_quick_every"):
            getattr(self, name).setEnabled(False)
        self.mode_pill.setText("NEW")
        self.save_button.setText("Set alarm")
        self.cancel_button.setText("Clear")
        self._clear_error()
        _ = announce

    def preview_sound(self) -> None:
        sound = self.sound_combo.currentText()
        filename = ALARM_SOUNDS.get(sound)
        if filename:
            self.controller.sound.play_chime(filename)
            self.controller.show_toast(f"Previewing {sound}")

    def edit_alarm(self, alarm_id: str) -> bool:
        alarm = self.controller.alarms.get(alarm_id)
        if alarm is None:
            return False
        self._editing_id = alarm.id
        self.time_edit.setTime(QTime(alarm.hour, alarm.minute))
        self.label_edit.setText(alarm.label)
        index = self.sound_combo.findText(alarm.sound)
        self.sound_combo.setCurrentIndex(index if index >= 0 else 0)
        snooze_index = self.snooze_combo.findData(alarm.snooze_minutes)
        if snooze_index < 0:
            self.snooze_combo.addItem(f"{alarm.snooze_minutes} min", alarm.snooze_minutes)
            snooze_index = self.snooze_combo.count() - 1
        self.snooze_combo.setCurrentIndex(snooze_index)
        self.repeat_switch.setChecked(False)
        self.set_repeat(alarm.repeat, list(alarm.repeat_days) if alarm.repeat_days else list(range(7)))
        self.mode_pill.setText("EDITING")
        self.save_button.setText("Save changes")
        self.cancel_button.setText("Cancel edit")
        self._clear_error()
        self.focus_composer()
        return True

    def save_alarm(self) -> bool:
        self._clear_error()
        t = self.time_edit.time()
        label_text = self.label_edit.text().strip() or "Alarm"
        repeat = self.repeat_switch.isChecked()
        days = self.selected_days() if repeat else []
        if repeat and not days:
            self._show_error("Pick at least one day, or switch Repeat off.")
            return False
        sound = self.sound_combo.currentText() or "Chimes"
        snooze = int(self.snooze_combo.currentData() or 10)
        try:
            if self._editing_id:
                alarm = self.controller.alarms.update_alarm(
                    self._editing_id, hour=t.hour(), minute=t.minute(), label=label_text,
                    repeat=repeat, repeat_days=days, sound=sound, snooze_minutes=snooze,
                )
                message = f"Alarm “{alarm.label}” updated"
            else:
                alarm = self.controller.alarms.add_alarm(
                    t.hour(), t.minute(), label_text, repeat=repeat, repeat_days=days,
                    sound=sound, snooze_minutes=snooze,
                )
                message = f"Alarm set for {alarm.display_time()} {alarm.period()}"
        except (ValueError, KeyError) as exc:
            self._show_error(str(exc))
            return False
        self.reset_composer()
        self.refresh_view()
        self.controller.show_toast(message)
        self.controller.on_alarms_changed()
        return True

    def toggle_alarm(self, alarm_id: str, enabled: bool) -> bool:
        try:
            alarm = self.controller.alarms.set_enabled(alarm_id, enabled)
        except KeyError:
            return False
        self.refresh_view()
        self.controller.show_toast(f"“{alarm.label}” turned {'on' if alarm.enabled else 'off'}")
        self.controller.on_alarms_changed()
        return True

    def delete_alarm(self, alarm_id: str) -> bool:
        alarm = self.controller.alarms.get(alarm_id)
        removed = self.controller.alarms.delete_alarm(alarm_id)
        if removed:
            if self._editing_id == alarm_id:
                self.reset_composer()
            self.refresh_view()
            self.controller.show_toast(f"Alarm “{alarm.label if alarm else ''}” deleted")
            self.controller.on_alarms_changed()
        return removed

    # ------------------------------------------------------------------ refresh
    def refresh_view(self) -> None:
        while self._list_layout.count():
            item = self._list_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._rows = {}
        alarms = self.controller.alarms.alarms
        if not alarms:
            empty = QFrame()
            empty.setProperty("role", "inset")
            empty_layout = QVBoxLayout(empty)
            empty_layout.setContentsMargins(24, 24, 24, 24)
            empty_layout.setSpacing(4)
            empty_layout.addWidget(label("The morning is yours.", "h3"))
            empty_layout.addWidget(label("No alarms yet. Compose one above — repeat it on the days that matter.", "muted", wrap=True))
            self._list_layout.addWidget(empty)
        for alarm in alarms:
            row = _AlarmRow(self, alarm)
            self._rows[alarm.id] = row
            self._list_layout.addWidget(row)
        enabled_count = sum(1 for a in alarms if a.enabled)
        self.count_pill.setText(f"{len(alarms)} alarm{'s' if len(alarms) != 1 else ''} · {enabled_count} on")
        self._refresh_next()

    def _refresh_next(self) -> None:
        service = self.controller.alarms
        enabled = [a for a in service.alarms if a.enabled and a.next_fire is not None]
        if not enabled:
            self.next_time.setText("—")
            self.next_title.setText("No alarm scheduled")
            self.next_detail.setText("Set your first alarm below and CHRONOS will keep watch.")
            return
        alarm = min(enabled, key=lambda a: a.next_fire)
        self.next_time.setText(f"{alarm.display_time()} {alarm.period()}")
        self.next_title.setText(alarm.label)
        repeat = alarm.repeat_text()
        self.next_detail.setText(f"{repeat} · {alarm.sound} · {service.time_until_text(alarm)} · Snooze {alarm.snooze_minutes} min")

    def refresh_time(self) -> None:
        self._refresh_next()
        for row in self._rows.values():
            row.refresh()

    def on_show(self) -> None:
        self._last_tick_second = -1
        self.refresh_view()

    def on_tick(self, now: datetime, dt: float = 0.0) -> None:
        if now.second == self._last_tick_second:
            return
        self._last_tick_second = now.second
        self.refresh_time()
