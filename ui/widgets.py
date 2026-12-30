"""Reusable CHRONOS controls: cards, switches, segmented pills and alerts."""
from __future__ import annotations

from typing import Callable, Iterable

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import (
    QAbstractButton,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .icons import make_icon


# --------------------------------------------------------------------- labels
def label(text: str = "", role: str | None = None, *, wrap: bool = False, align: Qt.AlignmentFlag | None = None, object_name: str | None = None) -> QLabel:
    widget = QLabel(text)
    if role:
        widget.setProperty("role", role)
    widget.setWordWrap(wrap)
    if align is not None:
        widget.setAlignment(align)
    if object_name:
        widget.setObjectName(object_name)
    widget.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
    return widget


def card(*, role: str = "card", margins: tuple[int, int, int, int] = (22, 20, 22, 20), spacing: int = 12) -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setProperty("role", role)
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(*margins)
    layout.setSpacing(spacing)
    return frame, layout


def divider() -> QFrame:
    line = QFrame()
    line.setFrameShape(QFrame.Shape.NoFrame)
    line.setProperty("role", "divider")
    line.setFixedHeight(1)
    return line


def eyebrow(text: str) -> QLabel:
    return label("  ".join(str(text).upper()), "eyebrow")


def page_header(title: str, subtitle: str, kicker: str = "CHRONOS") -> QWidget:
    wrap = QWidget()
    wrap.setObjectName("Transparent")
    layout = QVBoxLayout(wrap)
    layout.setContentsMargins(2, 0, 2, 0)
    layout.setSpacing(5)
    layout.addWidget(eyebrow(kicker))
    heading = label(title, "h1")
    heading.setFont(_font_for_heading())
    layout.addWidget(heading)
    sub = label(subtitle, "muted", wrap=True)
    layout.addWidget(sub)
    return wrap


def _font_for_heading() -> QFont:
    from .theme import display_font

    return display_font(34, QFont.Weight.Bold)


# -------------------------------------------------------------------- buttons
class IconButton(QPushButton):
    """Round-ish ghost button with a theme-aware vector icon."""

    def __init__(self, theme, icon_name: str, tooltip: str = "", *, size: int = 34, icon_size: int = 17, color_key: str = "text_soft", role: str = "ghost", parent=None, object_name: str | None = None) -> None:
        super().__init__(parent)
        self.theme = theme
        self.icon_name = icon_name
        self.icon_size_px = icon_size
        self.color_key = color_key
        self.setProperty("role", role)
        self.setFixedSize(size, size)
        self.setIconSize(QSize(icon_size, icon_size))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(tooltip)
        self.setAccessibleName(tooltip or icon_name)
        if object_name:
            self.setObjectName(object_name)
        self.setStyleSheet("padding: 0px;")
        self._refresh()
        theme.changed.connect(self._refresh)

    def _refresh(self, *_args) -> None:
        self.setIcon(make_icon(self.icon_name, self.theme.color(self.color_key).name(), self.icon_size_px, 2.0))

    def set_icon_name(self, name: str, color_key: str | None = None) -> None:
        self.icon_name = name
        if color_key:
            self.color_key = color_key
        self._refresh()


class Segmented(QWidget):
    changed = Signal(str)

    def __init__(self, options: Iterable[str], *, current: str | None = None, parent=None, object_name: str | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Transparent")
        self._buttons: dict[str, QPushButton] = {}
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        for option in options:
            button = QPushButton(str(option))
            button.setProperty("role", "seg")
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setAccessibleName(str(option))
            button.clicked.connect(lambda checked=False, o=str(option): self._selected(o))
            self._group.addButton(button)
            self._buttons[str(option)] = button
            layout.addWidget(button)
        if options:
            options_list = list(options)
            self.set_value(current if current in self._buttons else str(options_list[0]))
        if object_name:
            self.setObjectName(object_name)

    def _selected(self, value: str) -> None:
        self.changed.emit(value)

    def value(self) -> str:
        for text, button in self._buttons.items():
            if button.isChecked():
                return text
        return ""

    def set_value(self, value: str) -> None:
        if value in self._buttons:
            self._buttons[value].setChecked(True)

    def button(self, text: str) -> QPushButton:
        return self._buttons[text]


class ToggleSwitch(QAbstractButton):
    """Compact Fluent toggle; checkable and keyboard accessible."""

    def __init__(self, theme, *, checked: bool = False, accessible_name: str = "", parent=None, object_name: str | None = None) -> None:
        super().__init__(parent)
        self.theme = theme
        self.setCheckable(True)
        self.setChecked(checked)
        self.setFixedSize(44, 26)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        if accessible_name:
            self.setAccessibleName(accessible_name)
        if object_name:
            self.setObjectName(object_name)
        theme.changed.connect(self.update)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(1, 2, self.width() - 2, self.height() - 4)
        on = self.isChecked()
        accent = self.theme.color("accent")
        track = accent if on else self.theme.color("surface_hover")
        p.setPen(QPen(accent if on else self.theme.color("border"), 1.3))
        p.setBrush(track)
        p.drawRoundedRect(rect, rect.height() / 2, rect.height() / 2)
        knob_r = rect.height() / 2 - 3.0
        cx = rect.right() - knob_r - 3.0 if on else rect.left() + knob_r + 3.0
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.theme.color("on_accent") if on else self.theme.color("muted"))
        p.drawEllipse(QPointF(cx, rect.center().y()), knob_r, knob_r)
        if self.hasFocus():
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(accent, 1.2, Qt.PenStyle.DotLine))
            p.drawRoundedRect(rect.adjusted(-1, -1, 1, 1), rect.height() / 2, rect.height() / 2)


# --------------------------------------------------------------------- scroll
class PageScroll(QScrollArea):
    """Transparent vertical page with a padded content layout."""

    def __init__(self, parent=None, *, margins: tuple[int, int, int, int] = (30, 22, 30, 28), spacing: int = 18) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setObjectName("PageScroll")
        self.viewport().setAutoFillBackground(False)
        self.viewport().setObjectName("Transparent")
        self.body = QWidget()
        self.body.setObjectName("PageBody")
        self.content = QVBoxLayout(self.body)
        self.content.setContentsMargins(*margins)
        self.content.setSpacing(spacing)
        self.setWidget(self.body)

    def on_show(self) -> None:  # pages may override
        pass

    def on_hide(self) -> None:
        pass

    def on_theme_changed(self) -> None:
        self.body.update()


# ------------------------------------------------------------------- backdrop
class BackdropWidget(QWidget):
    """Root canvas with deep-space aurora glows behind the Fluent surfaces."""

    def __init__(self, theme, parent=None) -> None:
        super().__init__(parent)
        self.theme = theme
        self.setObjectName("ChronosRoot")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        theme.changed.connect(self.update)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        base = self.theme.color("bg")
        p.fillRect(self.rect(), base)
        dark = self.theme.resolved == "dark"
        for cx, cy, radius, key, alpha in (
            (w * 0.78, h * 0.02, max(w, h) * 0.55, "accent", 30 if dark else 24),
            (w * 0.38, h * 0.92, max(w, h) * 0.48, "accent2", 30 if dark else 18),
            (w * 0.98, h * 0.72, max(w, h) * 0.32, "hot", 13 if dark else 8),
        ):
            grad = QRadialGradient(QPointF(cx, cy), radius)
            color = self.theme.color(key)
            color.setAlpha(alpha)
            grad.setColorAt(0.0, color)
            color2 = QColor(color)
            color2.setAlpha(0)
            grad.setColorAt(1.0, color2)
            p.fillRect(QRectF(0, 0, w, h), grad)
        if dark:
            # A whisper of star-dust gives the glass depth without noise.
            p.setPen(Qt.PenStyle.NoPen)
            for i in range(42):
                x = (i * 197.3 + 31.0) % max(1.0, w)
                y = (i * 113.7 + 59.0) % max(1.0, h)
                alpha = 22 + (i * 17) % 46
                col = QColor(185, 220, 255, alpha)
                p.setBrush(col)
                r = 0.6 + (i % 3) * 0.32
                p.drawEllipse(QPointF(x, y), r, r)


# --------------------------------------------------------------------- alerts
class AlertOverlay(QWidget):
    """Full-body ringing/complete card. It cannot be dismissed by clicking away."""

    def __init__(self, theme, parent=None) -> None:
        super().__init__(parent)
        self.theme = theme
        self.setObjectName("AlertOverlay")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.mode: str | None = None
        self._on_primary: Callable | None = None
        self._on_secondary: Callable | None = None
        outer = QVBoxLayout(self)
        outer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        outer.setContentsMargins(30, 30, 30, 30)
        self.card = QFrame()
        self.card.setProperty("role", "alertCard")
        self.card.setFixedWidth(560)
        inner = QVBoxLayout(self.card)
        inner.setContentsMargins(36, 30, 36, 30)
        inner.setSpacing(10)
        self.kicker = eyebrow("ALARM · RINGING")
        self.title = label("Morning alarm", "alertTitle", wrap=True, align=Qt.AlignmentFlag.AlignCenter)
        self.time_label = label("07:30", "alertTime", align=Qt.AlignmentFlag.AlignCenter)
        from .theme import display_font

        self.time_label.setFont(display_font(66, QFont.Weight.Bold, numeric=True))
        self.detail = label("", "muted", wrap=True, align=Qt.AlignmentFlag.AlignCenter)
        self.primary = QPushButton("Snooze 10 minutes")
        self.primary.setProperty("role", "primary")
        self.secondary = QPushButton("Dismiss")
        self.secondary.setProperty("role", "ghost")
        for btn in (self.primary, self.secondary):
            btn.setMinimumHeight(44)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.primary.clicked.connect(self._primary_clicked)
        self.secondary.clicked.connect(self._secondary_clicked)
        inner.addWidget(self.kicker, 0, Qt.AlignmentFlag.AlignHCenter)
        inner.addWidget(self.title)
        inner.addWidget(self.time_label)
        inner.addWidget(self.detail)
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addStretch(1)
        row.addWidget(self.primary)
        row.addWidget(self.secondary)
        row.addStretch(1)
        inner.addSpacing(8)
        inner.addLayout(row)
        outer.addWidget(self.card)
        self.hide()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(3, 7, 18, 216))
        # soft ring behind the card
        grad = QRadialGradient(QPointF(self.width() / 2, self.height() / 2), max(200.0, self.width() * 0.36))
        col = self.theme.color("accent")
        col.setAlpha(54)
        grad.setColorAt(0.0, col)
        grad.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.fillRect(self.rect(), grad)

    def show_alarm(self, alarm, on_snooze: Callable, on_dismiss: Callable) -> None:
        self.mode = "alarm"
        self.kicker.setText("A L A R M   ·   R I N G I N G")
        self.title.setText(alarm.label)
        self.time_label.setText(alarm.display_time())
        nxt = alarm.repeat_text() if alarm.repeat else "One-time alarm"
        self.detail.setText(f"{alarm.sound} · {nxt}")
        self.primary.setText(f"Snooze {alarm.snooze_minutes} min")
        self.primary.setProperty("role", "primary")
        self.primary.style().unpolish(self.primary)
        self.primary.style().polish(self.primary)
        self.secondary.setText("Dismiss alarm")
        self._on_primary = lambda: on_snooze(alarm)
        self._on_secondary = lambda: on_dismiss(alarm)
        self.show()
        self.raise_()
        self.primary.setFocus(Qt.FocusReason.OtherFocusReason)

    def show_timer(self, timer, on_restart: Callable, on_dismiss: Callable, remaining_label: str = "00:00") -> None:
        self.mode = "timer"
        self.kicker.setText("T I M E R   ·   C O M P L E T E")
        self.title.setText(timer.name)
        self.time_label.setText(remaining_label)
        self.detail.setText("Your timer has finished. Start it again or dismiss this alert.")
        self.primary.setText("Restart timer")
        self.primary.setProperty("role", "primary")
        self.primary.style().unpolish(self.primary)
        self.primary.style().polish(self.primary)
        self.secondary.setText("Dismiss timer")
        self._on_primary = lambda: on_restart(timer)
        self._on_secondary = lambda: on_dismiss(timer)
        self.show()
        self.raise_()
        self.primary.setFocus(Qt.FocusReason.OtherFocusReason)

    def _primary_clicked(self) -> None:
        if self._on_primary is not None:
            self._on_primary()

    def _secondary_clicked(self) -> None:
        if self._on_secondary is not None:
            self._on_secondary()

    def close_overlay(self) -> None:
        self.hide()
        self.mode = None
        self._on_primary = None
        self._on_secondary = None


def repolish(widget: QWidget) -> None:
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()
