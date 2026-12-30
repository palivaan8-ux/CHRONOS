"""Time Capsule: seal local letters to your future self behind a time lock."""
from __future__ import annotations

import time
from datetime import datetime

from PySide6.QtCore import QDateTime, Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QAbstractSpinBox, QComboBox, QDateTimeEdit, QFrame, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit,
    QPushButton, QVBoxLayout, QWidget,
)

from services.capsule_service import ACCENTS, MAX_MESSAGE, format_countdown, format_unlock_date
from ..theme import display_font
from ..widgets import IconButton, PageScroll, card, divider, eyebrow, label, page_header, repolish

ACCENT_COLORS = {"Aurora": "#39E8FF", "Solar": "#FFC35C", "Rose": "#FF79B8", "Verdant": "#5CF2B5"}


class _CapsuleCard(QFrame):
    def __init__(self, page: "CapsulesPage", capsule, parent=None) -> None:
        super().__init__(parent)
        self.page = page
        self.capsule_id = capsule.id
        self.capsule = capsule
        self.state = page.controller.capsules.state(capsule)
        self.setProperty("role", "card")
        outer = QHBoxLayout(self)
        outer.setContentsMargins(16, 16, 18, 18)
        outer.setSpacing(14)
        bar = QFrame()
        bar.setFixedWidth(4)
        color = ACCENT_COLORS.get(capsule.accent, ACCENT_COLORS["Aurora"])
        bar.setStyleSheet(f"background-color: {color}; border: none; border-radius: 2px; min-width: 4px; max-width: 4px;")
        outer.addWidget(bar)

        content = QVBoxLayout()
        content.setSpacing(7)
        top = QHBoxLayout()
        top.setSpacing(8)
        icon_name = "unlock" if self.state in ("ready", "opened") else "lock"
        self.icon_label = QLabel()
        self.icon_label.setPixmap(self._pixmap(icon_name, color, 17))
        self.icon_label.setFixedSize(24, 24)
        top.addWidget(self.icon_label)
        self.state_pill = label("SEALED" if self.state == "sealed" else "READY TO OPEN" if self.state == "ready" else "OPENED", "pillAccent" if self.state == "ready" else "pill")
        top.addWidget(self.state_pill)
        top.addWidget(label(capsule.accent.upper(), "faint"))
        top.addStretch(1)
        self.delete_button = IconButton(page.theme, "trash", f"Delete capsule {capsule.title}", size=30, icon_size=14, color_key="muted", object_name=f"capsule_delete_{capsule.id}")
        self.delete_button.setAccessibleName(f"Delete capsule {capsule.title}")
        self.delete_button.clicked.connect(lambda: page.delete_capsule(capsule.id))
        top.addWidget(self.delete_button)
        content.addLayout(top)

        title = label(capsule.title, "h2")
        title.setFont(display_font(21, QFont.Weight.DemiBold))
        title.setWordWrap(True)
        content.addWidget(title)

        self.unlock_label = label(f"Sealed {format_unlock_date(capsule.created_at)}  ·  Unlocks {format_unlock_date(capsule.unlock_at)}", "caption", wrap=True)
        content.addWidget(self.unlock_label)

        self.countdown_label = label("", "accent")
        self.countdown_label.setFont(display_font(15, QFont.Weight.DemiBold, numeric=True))
        content.addWidget(self.countdown_label)
        self.open_button: QPushButton | None = None
        if self.state == "sealed":
            self.countdown_label.setText(f"Opens in {format_countdown(page.controller.capsules.remaining_seconds(capsule))}")
            content.addWidget(label("This letter is time-locked. Its words stay hidden until the countdown reaches zero.", "muted", wrap=True))
        elif self.state == "ready":
            self.countdown_label.setText("Ready to open — the moment has arrived.")
            content.addWidget(label("A message from your past self is waiting. Open it when you can give it your attention.", "muted", wrap=True))
            self.open_button = QPushButton("Unseal capsule")
            self.open_button.setProperty("role", "primary")
            self.open_button.setCursor(Qt.CursorShape.PointingHandCursor)
            self.open_button.setMinimumHeight(38)
            self.open_button.setAccessibleName(f"Open capsule {capsule.title}")
            self.open_button.setObjectName(f"capsule_open_{capsule.id}")
            self.open_button.clicked.connect(lambda: page.unseal(capsule.id))
            row = QHBoxLayout()
            row.addWidget(self.open_button)
            row.addStretch(1)
            content.addLayout(row)
        else:
            opened_ts = capsule.opened_at if capsule.opened_at is not None else capsule.unlock_at
            self.countdown_label.setText(f"Opened {format_unlock_date(opened_ts)}")
            opened_divider = divider()
            content.addWidget(opened_divider)
            message = page.controller.capsules.visible_message(capsule) or ""
            self.message_label = QLabel(message)
            self.message_label.setProperty("role", "capsuleMessage")
            self.message_label.setWordWrap(True)
            self.message_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.message_label.setObjectName(f"capsule_message_{capsule.id}")
            content.addWidget(self.message_label)
        outer.addLayout(content, 1)

    @staticmethod
    def _pixmap(icon_name: str, color: str, size: int):
        from ..icons import pixmap

        return pixmap(icon_name, color, size, 2.0)

    def refresh_countdown(self, now_ts: float) -> None:
        if self.state != "sealed":
            return
        remaining = max(0.0, self.capsule.unlock_at - now_ts)
        self.countdown_label.setText(f"Opens in {format_countdown(remaining)}")


class CapsulesPage(PageScroll):
    def __init__(self, controller, theme, parent=None) -> None:
        super().__init__(parent, margins=(30, 22, 30, 28), spacing=16)
        self.controller = controller
        self.theme = theme
        self._cards: dict[str, _CapsuleCard] = {}
        self._last_second = -1

        self.content.addWidget(page_header(
            "Time Capsule",
            "Write a letter to a future version of yourself. Seal it now; the observatory keeps it until the chosen moment.",
            "LETTERS ACROSS TIME",
        ))

        columns = QHBoxLayout()
        columns.setSpacing(16)

        # --------------------------------------------------------------- composer
        self.composer, cl = card(margins=(22, 18, 22, 18), spacing=9)
        self.composer.setFixedWidth(392)
        cl.addWidget(eyebrow("SEAL A MOMENT"))
        head = label("Write to your future self", "h2")
        head.setFont(display_font(24, QFont.Weight.Bold))
        cl.addWidget(head)
        cl.addWidget(label("A hope, a prediction, a thank-you. It stays sealed until its unlock moment arrives.", "muted", wrap=True))

        cl.addWidget(label("TITLE", "faint"))
        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText("A title for this moment")
        self.title_edit.setMaxLength(80)
        self.title_edit.setAccessibleName("Capsule title")
        self.title_edit.setObjectName("capsuleTitleEdit")
        cl.addWidget(self.title_edit)

        message_head = QHBoxLayout()
        message_head.addWidget(label("LETTER", "faint"))
        message_head.addStretch(1)
        self.char_count = label(f"0 / {MAX_MESSAGE}", "caption")
        message_head.addWidget(self.char_count)
        cl.addLayout(message_head)
        self.message_edit = QPlainTextEdit()
        self.message_edit.setPlaceholderText("Dear future me…")
        self.message_edit.setMinimumHeight(150)
        self.message_edit.setMaximumHeight(230)
        self.message_edit.setTabChangesFocus(True)
        self.message_edit.setAccessibleName("Capsule message")
        self.message_edit.setObjectName("capsuleMessageEdit")
        self.message_edit.textChanged.connect(self._update_char_count)
        cl.addWidget(self.message_edit)

        cl.addWidget(label("UNLOCK ON", "faint"))
        self.date_edit = QDateTimeEdit(QDateTime.currentDateTime().addDays(7))
        self.date_edit.setCalendarPopup(True)
        # Keep the date field clean in both themes: clicking the field opens the calendar popup,
        # without the native pair of spin arrows that clashes with the Fluent input chrome.
        self.date_edit.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.date_edit.setDisplayFormat("dd MMM yyyy  ·  HH:mm")
        self.date_edit.setMinimumDateTime(QDateTime.currentDateTime().addSecs(60))
        self.date_edit.setAccessibleName("Capsule unlock date")
        self.date_edit.setObjectName("capsuleUnlockEdit")
        cl.addWidget(self.date_edit)
        quick_row = QHBoxLayout()
        quick_row.setSpacing(6)
        for text, days in (("+1 day", 1), ("+1 week", 7), ("+30 days", 30), ("+1 year", 365)):
            chip = QPushButton(text)
            chip.setProperty("role", "chip")
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.clicked.connect(lambda checked=False, d=days: self._quick_unlock(d))
            quick_row.addWidget(chip)
        quick_row.addStretch(1)
        cl.addLayout(quick_row)

        accent_row = QHBoxLayout()
        accent_row.setSpacing(8)
        accent_row.addWidget(label("Seal accent", "caption"))
        self.accent_combo = QComboBox()
        self.accent_combo.addItems(list(ACCENTS))
        self.accent_combo.setAccessibleName("Capsule accent")
        accent_row.addWidget(self.accent_combo, 1)
        cl.addLayout(accent_row)

        self.form_error = label("", "error", wrap=True)
        self.form_error.hide()
        cl.addWidget(self.form_error)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.seal_button = QPushButton("Seal capsule")
        self.seal_button.setProperty("role", "primary")
        self.seal_button.setMinimumHeight(42)
        self.seal_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.seal_button.setObjectName("capsuleSealButton")
        self.seal_button.clicked.connect(self.seal_capsule)
        buttons.addWidget(self.seal_button)
        self.clear_button = QPushButton("Clear")
        self.clear_button.setProperty("role", "ghost")
        self.clear_button.setMinimumHeight(42)
        self.clear_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_button.clicked.connect(self.clear_composer)
        buttons.addWidget(self.clear_button)
        buttons.addStretch(1)
        cl.addLayout(buttons)
        cl.addWidget(label("Time-lock, not encryption: letters are stored in plain text in your local CHRONOS profile.", "caption", wrap=True))
        columns.addWidget(self.composer, 0, Qt.AlignmentFlag.AlignTop)

        # ------------------------------------------------------------- collection
        right = QVBoxLayout()
        right.setSpacing(10)
        header = QHBoxLayout()
        header.addWidget(eyebrow("YOUR TIME CAPSULES"))
        header.addStretch(1)
        self.summary_pill = label("0 sealed", "pill")
        header.addWidget(self.summary_pill)
        right.addLayout(header)
        self.cards_host = QWidget()
        self.cards_host.setObjectName("Transparent")
        self.cards_layout = QVBoxLayout(self.cards_host)
        self.cards_layout.setContentsMargins(0, 0, 0, 0)
        self.cards_layout.setSpacing(12)
        right.addWidget(self.cards_host)
        right.addStretch(1)
        columns.addLayout(right, 1)
        self.content.addLayout(columns)
        self.content.addStretch(1)
        self.refresh_cards()

    # ------------------------------------------------------------------ composer
    def _update_char_count(self) -> None:
        self.char_count.setText(f"{len(self.message_edit.toPlainText())} / {MAX_MESSAGE}")

    def _quick_unlock(self, days: int) -> None:
        target = QDateTime.currentDateTime().addDays(days)
        minimum = QDateTime.currentDateTime().addSecs(60)
        self.date_edit.setMinimumDateTime(minimum)
        self.date_edit.setDateTime(max(target, minimum))

    def clear_composer(self, *args) -> None:
        self.title_edit.clear()
        self.message_edit.clear()
        self.date_edit.setMinimumDateTime(QDateTime.currentDateTime().addSecs(60))
        self.date_edit.setDateTime(QDateTime.currentDateTime().addDays(7))
        self.form_error.clear()
        self.form_error.hide()
        self._update_char_count()

    def _show_error(self, text: str) -> None:
        self.form_error.setText(text)
        self.form_error.show()

    def seal_capsule(self):
        self.form_error.hide()
        unlock_ts = self.date_edit.dateTime().toMSecsSinceEpoch() / 1000.0
        try:
            capsule = self.controller.capsules.create(
                self.title_edit.text(), self.message_edit.toPlainText(), unlock_ts,
                accent=self.accent_combo.currentText(),
            )
        except ValueError as exc:
            self._show_error(str(exc))
            return None
        self.clear_composer()
        self.refresh_cards()
        self.controller.show_toast(f"“{capsule.title}” sealed until {format_unlock_date(capsule.unlock_at)}")
        self.controller.on_capsules_changed()
        return capsule

    # ------------------------------------------------------------------ actions
    def unseal(self, capsule_id: str):
        try:
            capsule = self.controller.capsules.open(capsule_id)
        except PermissionError:
            self.controller.show_toast("This capsule is still sealed. Its unlock moment hasn't arrived.")
            return None
        except KeyError:
            return None
        self.refresh_cards()
        self.controller.show_toast("Capsule opened — a message from your past self.")
        self.controller.on_capsules_changed()
        return capsule

    def delete_capsule(self, capsule_id: str) -> bool:
        capsule = self.controller.capsules.get(capsule_id)
        removed = self.controller.capsules.delete(capsule_id)
        if removed:
            self.refresh_cards()
            self.controller.show_toast(f"Capsule “{capsule.title if capsule else ''}” deleted")
            self.controller.on_capsules_changed()
        return removed

    # ------------------------------------------------------------------ refresh
    def refresh_cards(self) -> None:
        while self.cards_layout.count():
            item = self.cards_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._cards = {}
        service = self.controller.capsules
        capsules = service.sorted_capsules()
        counts = service.summary()
        self.summary_pill.setText(f"{counts['sealed']} sealed · {counts['ready']} ready · {counts['opened']} opened")
        if not capsules:
            empty = QFrame()
            empty.setProperty("role", "inset")
            el = QVBoxLayout(empty)
            el.setContentsMargins(26, 30, 26, 30)
            el.setSpacing(6)
            el.addWidget(label("Nothing sealed yet.", "h2"))
            el.addWidget(label("Your first capsule could be a note of encouragement for next month, a snapshot of today's hopes, or a reminder of how far you've come.", "muted", wrap=True))
            el.addSpacing(4)
            el.addWidget(label("Write it on the left, choose a moment, and let time do the rest.", "accent", wrap=True))
            self.cards_layout.addWidget(empty)
            return
        for capsule in capsules:
            card_widget = _CapsuleCard(self, capsule)
            self._cards[capsule.id] = card_widget
            self.cards_layout.addWidget(card_widget)

    def on_show(self) -> None:
        self._last_second = -1
        self.refresh_cards()

    def on_tick(self, now: datetime, dt: float = 0.0) -> None:
        if now.second == self._last_second:
            return
        self._last_second = now.second
        now_ts = now.timestamp()
        service = self.controller.capsules
        for capsule in service.capsules:
            if capsule.opened:
                continue
            card = self._cards.get(capsule.id)
            if card is None:
                continue
            state = service.state(capsule, now_ts)
            if state != card.state:
                self.refresh_cards()
                return
            card.refresh_countdown(now_ts)
