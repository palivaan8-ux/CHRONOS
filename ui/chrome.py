"""CHRONOS custom frameless chrome: observatory title bar and sidebar navigation."""
from __future__ import annotations

from PySide6.QtCore import QPoint, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from services.paths import APP_NAME, TAGLINE
from .icons import draw_icon, make_icon
from .theme import MODE_LABELS, display_font, text_font
from .widgets import eyebrow, label

TITLE_HEIGHT = 36
SIDEBAR_WIDTH = 244
THEME_BUTTON_WIDTH = 108

# The navigation follows the twelve modules from the observatory outward to rhythm and memory.
NAV_GROUPS: tuple[tuple[str, tuple[tuple[str, str, str, str], ...]], ...] = (
    (
        "OBSERVATORY",
        (
            ("portal", "portal", "Time Portal", "Ctrl+1"),
            ("world", "world", "World Clock", "Ctrl+2"),
        ),
    ),
    (
        "RHYTHM",
        (
            ("alarms", "alarm", "Alarms", "Ctrl+3"),
            ("timers", "timer", "Timers", "Ctrl+4"),
            ("stopwatch", "stopwatch", "Stopwatch", "Ctrl+5"),
            ("focus", "focus", "Smart Focus", "Ctrl+6"),
        ),
    ),
    (
        "ATMOSPHERE",
        (
            ("weather", "weather", "Weather Clock", "Ctrl+7"),
            ("ambient", "ambient", "Ambient Clock", "Ctrl+8"),
        ),
    ),
    (
        "PERSONAL",
        (
            ("capsules", "capsule", "Time Capsule", "Ctrl+9"),
            ("studio", "studio", "Clock Studio", "Ctrl+Shift+S"),
            ("assistant", "assistant", "Intelligence", "Ctrl+Shift+I"),
        ),
    ),
    (
        "SYSTEM",
        (
            ("settings", "settings", "Settings", "Ctrl+,"),
        ),
    ),
)

NAV_ITEMS: list[tuple[str, str, str, str]] = [item for _group, items in NAV_GROUPS for item in items]
PAGE_TITLES: dict[str, str] = {key: title for key, _icon, title, _shortcut in NAV_ITEMS}


class CaptionButton(QAbstractButton):
    """Painted Windows caption button (minimise / maximise / restore / close)."""

    def __init__(self, kind: str, theme, parent=None) -> None:
        super().__init__(parent)
        self.kind = kind
        self.theme = theme
        self._hovered = False
        self._down = False
        self.setFixedSize(46, TITLE_HEIGHT)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self._refresh_names()

    def _refresh_names(self) -> None:
        names = {"min": "Minimize", "max": "Maximize", "restore": "Restore", "close": "Close"}
        self.setAccessibleName(names.get(self.kind, self.kind))
        self.setObjectName(
            {"min": "caption-min", "max": "caption-max", "restore": "caption-max", "close": "caption-close"}.get(
                self.kind, "caption-button"
            )
        )

    def set_kind(self, kind: str) -> None:
        if kind != self.kind:
            self.kind = kind
            self._refresh_names()
            self.update()

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self._down = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._down = True
            self.update()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._down = False
        super().mouseReleaseEvent(event)
        self.update()

    def paintEvent(self, event) -> None:
        t = self.theme.tokens
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        if self._hovered or self._down:
            if self.kind == "close":
                bg = QColor("#b3261b" if self._down else "#c42b1c")
                fg = QColor("#ffffff")
            else:
                bg = QColor(str(t["surface_hover"] if self._down else t["surface_alt"]))
                fg = QColor(str(t["text_strong"]))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(bg)
            p.drawRoundedRect(QRectF(4, 5, w - 8, h - 10), 6, 6)
        else:
            fg = QColor(str(t["text_soft"]))
        cx, cy = w / 2.0, h / 2.0
        pen = QPen(fg, 1.15)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        if self.kind == "min":
            p.drawLine(QPoint(int(cx - 5), int(cy)), QPoint(int(cx + 5), int(cy)))
        elif self.kind == "max":
            p.drawRoundedRect(QRectF(cx - 4.5, cy - 4.5, 9.0, 9.0), 1.2, 1.2)
        elif self.kind == "restore":
            # Two overlapping panes: front pane plus the visible top/left edges behind it.
            p.drawRoundedRect(QRectF(cx - 4.0, cy - 5.0, 8.4, 8.4), 1.2, 1.2)
            p.drawLine(QPointF(cx - 5.6, cy - 2.6), QPointF(cx - 5.6, cy + 4.4))
            p.drawLine(QPointF(cx - 5.6, cy + 4.4), QPointF(cx + 1.2, cy + 4.4))
            p.drawLine(QPointF(cx - 2.0, cy - 5.0), QPointF(cx + 2.0, cy - 5.0))
        else:  # close
            p.drawLine(QPointF(cx - 4.6, cy - 4.6), QPointF(cx + 4.6, cy + 4.6))
            p.drawLine(QPointF(cx + 4.6, cy - 4.6), QPointF(cx - 4.6, cy + 4.6))
        p.end()


class TitleBar(QWidget):
    minimize_clicked = Signal()
    maximize_clicked = Signal()
    close_clicked = Signal()

    def __init__(self, theme, parent=None) -> None:
        super().__init__(parent)
        self.theme = theme
        self.is_maximized = False
        self._drag_offset: QPoint | None = None
        self._page_title = "Time Portal"
        self.setFixedHeight(TITLE_HEIGHT)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)

        self.btn_min = CaptionButton("min", theme, self)
        self.btn_max = CaptionButton("max", theme, self)
        self.btn_close = CaptionButton("close", theme, self)
        self.btn_min.clicked.connect(self.minimize_clicked.emit)
        self.btn_max.clicked.connect(self.maximize_clicked.emit)
        self.btn_close.clicked.connect(self.close_clicked.emit)

        self.theme_button = QPushButton(self)
        self.theme_button.setObjectName("themeToggle")
        self.theme_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.theme_button.setFixedSize(THEME_BUTTON_WIDTH, 26)
        self.theme_button.setIconSize(QSize(14, 14))
        self.theme_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.theme_button.setAccessibleName("Switch appearance")
        self.theme_button.setToolTip("Switch between Midnight and Porcelain")
        self.theme_button.clicked.connect(self._toggle_theme)
        self._refresh_theme_button()
        self._position_buttons()
        self.theme.changed.connect(self._on_theme_changed)

    def _toggle_theme(self) -> None:
        self.theme.toggle()

    def _on_theme_changed(self, *_args) -> None:
        self._refresh_theme_button()
        self.update()

    def _refresh_theme_button(self) -> None:
        resolved = self.theme.resolved
        label_text = MODE_LABELS[resolved]
        self.theme_button.setText(label_text)
        icon_name = "moon" if resolved == "dark" else "sun"
        self.theme_button.setIcon(make_icon(icon_name, self.theme.color("accent").name(), 14, 2.0))
        self.theme_button.setToolTip(f"{label_text} theme · click to switch to {'Porcelain' if resolved == 'dark' else 'Midnight'}")

    def set_page_title(self, title: str) -> None:
        if title != self._page_title:
            self._page_title = title
            self.update()

    def set_maximized(self, maximized: bool) -> None:
        self.is_maximized = bool(maximized)
        self.btn_max.set_kind("restore" if maximized else "max")

    def _position_buttons(self) -> None:
        w = self.width()
        self.btn_close.move(w - 46, 0)
        self.btn_max.move(w - 92, 0)
        self.btn_min.move(w - 138, 0)
        self.theme_button.move(w - 138 - 10 - self.theme_button.width(), (TITLE_HEIGHT - self.theme_button.height()) // 2)
        for button in (self.theme_button, self.btn_min, self.btn_max, self.btn_close):
            button.raise_()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._position_buttons()

    def caption_contains(self, global_pos: QPoint) -> bool:
        for widget in (self.btn_min, self.btn_max, self.btn_close, self.theme_button):
            if widget.isVisible() and widget.rect().contains(widget.mapFromGlobal(global_pos)):
                return True
        return False

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and not self.caption_contains(event.globalPosition().toPoint()):
            window = self.window()
            if window is not None and not window.isMaximized():
                self._drag_offset = event.globalPosition().toPoint() - window.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            window = self.window()
            if window is not None and not window.isMaximized():
                window.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_offset = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        self._drag_offset = None
        if event.button() == Qt.MouseButton.LeftButton and not self.caption_contains(event.globalPosition().toPoint()):
            self.maximize_clicked.emit()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def paintEvent(self, event) -> None:
        t = self.theme.tokens
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        p.fillRect(self.rect(), QColor(str(t["titlebar"])))
        p.fillRect(QRectF(0, 0, min(float(SIDEBAR_WIDTH), w), h), QColor(str(t["sidebar"])))
        p.setPen(QPen(QColor(str(t["border_soft"])), 1.0))
        p.drawLine(int(SIDEBAR_WIDTH) - 1, 7, int(SIDEBAR_WIDTH) - 1, int(h) - 8)
        p.drawLine(0, int(h) - 1, int(w), int(h) - 1)

        # Brand lockup (left sidebar column).
        accent = self.theme.color("accent")
        draw_icon(p, "app_chronos", QRectF(17, (h - 19) / 2.0, 19, 19), accent)
        brand_font = display_font(13, QFont.Weight.Bold)
        brand_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.8)
        p.setFont(brand_font)
        p.setPen(QColor(str(t["text_strong"])))
        p.drawText(QRectF(44, 0, 170, h), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), APP_NAME)
        tag_font = text_font(10, QFont.Weight.Medium)
        tag_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.8)
        p.setFont(tag_font)
        p.setPen(QColor(str(t["faint"])))
        p.drawText(QRectF(130, 0, SIDEBAR_WIDTH - 138, h), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), "v1.0")

        # Current module, right of the sidebar column.
        page_font = text_font(12, QFont.Weight.DemiBold)
        p.setFont(page_font)
        p.setPen(QColor(str(t["text_soft"])))
        p.drawText(QRectF(SIDEBAR_WIDTH + 18, 0, 260, h), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), self._page_title)
        tagline_font = text_font(11)
        p.setFont(tagline_font)
        p.setPen(QColor(str(t["faint"])))
        p.drawText(QRectF(SIDEBAR_WIDTH + 18, 0, max(0.0, w - 534.0), h), int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter), TAGLINE.upper())
        p.end()


class NavButton(QAbstractButton):
    """Custom-drawn sidebar destination with icon, focus ring and active accent rail."""

    def __init__(self, key: str, icon_name: str, text: str, shortcut: str, theme, parent=None) -> None:
        super().__init__(parent)
        self.key = key
        self.icon_name = icon_name
        self.shortcut_text = shortcut
        self.theme = theme
        self.active = False
        self._hovered = False
        self._down = False
        self.setText(text)
        self.setFixedHeight(35)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setAccessibleName(f"{text} ({shortcut})" if shortcut else text)
        self.setToolTip(f"{text}  ·  {shortcut}" if shortcut else text)
        self.setObjectName(f"nav-{key}")

    def set_active(self, active: bool) -> None:
        if active != self.active:
            self.active = active
            self.update()

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self._down = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._down = True
            self.update()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._down = False
        super().mouseReleaseEvent(event)
        self.update()

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
            event.accept()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event) -> None:
        t = self.theme.tokens
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        w, h = float(self.width()), float(self.height())
        rect = QRectF(1.0, 1.0, w - 2.0, h - 2.0)
        if self.active or self._hovered or self._down:
            if self.active:
                bg = QColor(str(t["chip"]))
                border = QColor(str(t["border"]))
            elif self._down:
                bg = QColor(str(t["surface_hover"]))
                border = QColor(str(t["border_soft"]))
            else:
                bg = QColor(str(t["surface_alt"]))
                border = QColor(str(t["border_soft"]))
            p.setPen(QPen(border, 1.0))
            p.setBrush(bg)
            p.drawRoundedRect(rect, 10, 10)
        if self.active:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(self.theme.color("accent"))
            p.drawRoundedRect(QRectF(4.0, (h - 17.0) / 2.0, 3.0, 17.0), 1.5, 1.5)
        icon_color = self.theme.color("accent") if self.active else self.theme.color("text_soft" if self._hovered else "muted")
        draw_icon(p, self.icon_name, QRectF(19, (h - 18.0) / 2.0, 18, 18), icon_color)
        font = text_font(13, QFont.Weight.DemiBold if self.active else QFont.Weight.Medium if self._hovered else QFont.Weight.Normal)
        p.setFont(font)
        p.setPen(QColor(str(t["text_strong"] if self.active else t["text"] if self._hovered else t["text_soft"])))
        p.drawText(QRectF(46, 0, w - 52, h), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), self.text())
        if self.hasFocus():
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(self.theme.color("accent"), 1.2, Qt.PenStyle.SolidLine))
            p.drawRoundedRect(rect.adjusted(0.6, 0.6, -0.6, -0.6), 10, 10)
        p.end()


class Sidebar(QWidget):
    navigate = Signal(str)

    def __init__(self, theme, parent=None) -> None:
        super().__init__(parent)
        self.theme = theme
        self.setFixedWidth(SIDEBAR_WIDTH)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self.setAccessibleName("Primary navigation")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(11, 8, 11, 9)
        layout.setSpacing(0)

        header = QWidget(self)
        header.setObjectName("Transparent")
        header.setFixedHeight(35)
        hl = QVBoxLayout(header)
        hl.setContentsMargins(9, 1, 4, 2)
        hl.setSpacing(1)
        hl.addWidget(eyebrow("LOCAL OBSERVATORY"))
        hl.addWidget(label("Private by design · on this PC", "caption"))
        layout.addWidget(header)

        self.buttons: dict[str, NavButton] = {}
        for group_index, (group_title, items) in enumerate(NAV_GROUPS):
            if group_index:
                layout.addSpacing(4)
            heading = label(group_title, "faint")
            heading.setContentsMargins(10, 0, 0, 0)
            heading.setFixedHeight(20)
            layout.addWidget(heading)
            for key, icon_name, text, shortcut in items:
                button = NavButton(key, icon_name, text, shortcut, theme, self)
                button.clicked.connect(lambda checked=False, k=key: self.navigate.emit(k))
                layout.addWidget(button)
                self.buttons[key] = button
            layout.addSpacing(1)
        layout.addStretch(1)

        footer = QFrame(self)
        footer.setProperty("role", "inset")
        footer.setFixedHeight(42)
        footer.setToolTip("Everything stays on this PC. Alarms and timers ring while CHRONOS is open.")
        footer.setAccessibleName("Local-first and private. No telemetry.")
        fl = QHBoxLayout(footer)
        fl.setContentsMargins(11, 6, 9, 6)
        fl.setSpacing(8)
        dot = QLabel(footer)
        dot.setObjectName("sidebarPrivacyDot")
        dot.setFixedSize(7, 7)
        fl.addWidget(dot, 0, Qt.AlignmentFlag.AlignTop)
        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(0)
        local = label("Local-first · no telemetry", "footerTitle")
        self.privacy_label = local
        text_col.addWidget(local)
        self.privacy_detail = label("Rings while the app is open", "caption")
        text_col.addWidget(self.privacy_detail)
        fl.addLayout(text_col, 1)
        layout.addWidget(footer)
        self._active = "portal"

    def set_active(self, key: str) -> None:
        self._active = key
        for name, button in self.buttons.items():
            button.set_active(name == key)

    def paintEvent(self, event) -> None:
        t = self.theme.tokens
        p = QPainter(self)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), QColor(str(t["sidebar"])))
        # A breath of accent light near the top ties the navigation to the observatory backdrop.
        from PySide6.QtGui import QLinearGradient

        grad = QLinearGradient(0, 0, 0, 190)
        accent = self.theme.color("accent")
        accent.setAlpha(18 if self.theme.resolved == "dark" else 10)
        grad.setColorAt(0.0, accent)
        accent2 = QColor(accent)
        accent2.setAlpha(0)
        grad.setColorAt(1.0, accent2)
        p.fillRect(0, 0, w, 190, grad)
        p.setPen(QPen(QColor(str(t["border_soft"])), 1.0))
        p.drawLine(w - 1, 0, w - 1, h)
        p.end()
