"""CHRONOS Fluent design system: Midnight and Porcelain themes.

Qt Style Sheets describe only native Qt widgets. All signature visuals
(Time Portal, Holo clock, maps, weather, ambient scenes, studio faces) are
painted with QPainter in Python - there is no web UI anywhere.
"""
from __future__ import annotations

import os
from string import Template

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase, QGuiApplication

from services.paths import ICONS_DIR as ASSETS_ICONS
from services.storage import Storage

DARK: dict[str, object] = {
    "mode": "dark",
    "bg": "#050812",
    "bg2": "#081226",
    "surface": "#0D172B",
    "surface_alt": "#12203B",
    "surface_hover": "#182946",
    "elevated": "#15233F",
    "sidebar": "#070D1B",
    "titlebar": "#070D1B",
    "border": "#223657",
    "border_soft": "#172944",
    "text": "#F2F7FF",
    "text_strong": "#FFFFFF",
    "text_soft": "#C6D3EE",
    "muted": "#8C9EC1",
    "faint": "#5C7095",
    "accent": "#3DE5FF",
    "accent_hover": "#75EEFF",
    "accent_pressed": "#1CC5E3",
    "accent2": "#8C7BFF",
    "hot": "#FF7AD9",
    "success": "#5EF2B8",
    "warning": "#FFD166",
    "danger": "#FF6F91",
    "on_accent": "#03141D",
    "input": "#091326",
    "selection": "#214E78",
    "scroll": "#243A5F",
    "scroll_hover": "#365684",
    "chip": "#13223C",
    "chip_text": "#DCE9FF",
    "shadow": "#02040A",
    "good_bg": "#0C2B2A",
    "danger_bg": "#321526",
    "glass": "#101D36",
}

LIGHT: dict[str, object] = {
    "mode": "light",
    "bg": "#EFF4FB",
    "bg2": "#E7EFFA",
    "surface": "#FFFFFF",
    "surface_alt": "#F2F7FE",
    "surface_hover": "#E8F1FD",
    "elevated": "#FFFFFF",
    "sidebar": "#EAF2FC",
    "titlebar": "#EAF2FC",
    "border": "#CEDFF2",
    "border_soft": "#DFEAF7",
    "text": "#0D1E38",
    "text_strong": "#06142A",
    "text_soft": "#2D4262",
    "muted": "#5E7495",
    "faint": "#8094B0",
    "accent": "#0089D6",
    "accent_hover": "#0EA5EF",
    "accent_pressed": "#006FAF",
    "accent2": "#6151E8",
    "hot": "#D53F9A",
    "success": "#0B9C72",
    "warning": "#B7770A",
    "danger": "#D63362",
    "on_accent": "#FFFFFF",
    "input": "#F6FAFF",
    "selection": "#C4E5FA",
    "scroll": "#B7CBE4",
    "scroll_hover": "#8EAAD0",
    "chip": "#E5F0FC",
    "chip_text": "#1C3658",
    "shadow": "#B7C8DD",
    "good_bg": "#DDF7EF",
    "danger_bg": "#FCE3EC",
    "glass": "#FFFFFF",
}

TOKENS = {"dark": DARK, "light": LIGHT}
MODE_ORDER = ("dark", "light", "system")
MODE_LABELS = {"dark": "Midnight", "light": "Porcelain", "system": "Follow Windows"}


def _families() -> set[str]:
    try:
        return set(QFontDatabase.families())
    except Exception:
        return set()


def display_font(pixel_size: int, weight: QFont.Weight = QFont.Weight.DemiBold, *, numeric: bool = False) -> QFont:
    families = _families()
    choices = ["Bahnschrift", "Segoe UI Variable Display", "Segoe UI"] if numeric else ["Segoe UI Variable Display", "Segoe UI", "Bahnschrift"]
    family = next((f for f in choices if f in families), "Segoe UI")
    font = QFont(family)
    font.setPixelSize(int(pixel_size))
    font.setWeight(weight)
    if numeric:
        try:
            font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
        except Exception:
            pass
    return font


def text_font(pixel_size: int = 14, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    families = _families()
    family = next((f for f in ("Segoe UI Variable Text", "Segoe UI", "Arial") if f in families), "Segoe UI")
    font = QFont(family)
    font.setPixelSize(int(pixel_size))
    font.setWeight(weight)
    return font


def app_font() -> QFont:
    return text_font(14)


def motion_enabled() -> bool:
    return os.environ.get("CHRONOS_REDUCED_MOTION", "").strip().lower() not in ("1", "true", "yes", "on")


_QSS = Template(
    """
* { font-family: "Segoe UI Variable Text", "Segoe UI", "Arial"; outline: none; }
QWidget { color: $text; font-size: 14px; }
QMainWindow, QWidget#ChronosRoot { background-color: $bg; }
QWidget#Transparent { background: transparent; }
QWidget#ChronosBody, QStackedWidget#PageStack { background: transparent; }
QWidget#PageBody { background: transparent; }
QLabel#ChronosToast {
    background-color: $elevated; color: $text_strong; border: 1px solid $border;
    border-radius: 17px; padding: 8px 18px; font-size: 13px; font-weight: 600;
}
QLabel { background: transparent; color: $text; font-size: 14px; }
QLabel[role="eyebrow"] { color: $accent_text; font-size: 11px; font-weight: 700; }
QLabel[role="h1"] { color: $text_strong; font-size: 34px; font-weight: 700; }
QLabel[role="h2"] { color: $text_strong; font-size: 22px; font-weight: 650; }
QLabel[role="h3"] { color: $text_strong; font-size: 16px; font-weight: 600; }
QLabel[role="body"] { color: $text; font-size: 14px; }
QLabel[role="muted"] { color: $muted; font-size: 13px; }
QLabel[role="caption"] { color: $muted; font-size: 12px; }
QLabel[role="footerTitle"] { color: $text_soft; font-size: 12px; font-weight: 600; }
QLabel[role="capsuleMessage"] { color: $text; font-size: 14px; }
QLabel#sidebarPrivacyDot { background-color: $success; border-radius: 3px; }
QLabel[role="faint"] { color: $faint; font-size: 11px; font-weight: 600; }
QLabel[role="metric"] { color: $text_strong; font-size: 30px; font-weight: 650; }
QLabel[role="big"] { color: $text_strong; font-size: 46px; font-weight: 650; }
QLabel[role="accent"] { color: $accent_text; font-size: 13px; font-weight: 600; }
QLabel[role="success"] { color: $success; font-size: 13px; font-weight: 600; }
QLabel[role="error"] { color: $danger; font-size: 13px; font-weight: 600; }
QLabel[role="warning"] { color: $warning; font-size: 13px; font-weight: 600; }
QLabel[role="pill"] { background-color: $chip; color: $chip_text; border: 1px solid $border_soft; border-radius: 11px; padding: 3px 10px; font-size: 11px; font-weight: 600; }
QLabel[role="pillAccent"] { background-color: $accent_soft; color: $accent_text; border: 1px solid $border; border-radius: 11px; padding: 3px 10px; font-size: 11px; font-weight: 700; }
QLabel[role="alertTime"] { color: $text_strong; font-size: 64px; font-weight: 700; }
QLabel[role="alertTitle"] { color: $text_strong; font-size: 26px; font-weight: 700; }
QFrame[role="card"] { background-color: $surface; border: 1px solid $border_soft; border-radius: 20px; }
QFrame[role="cardTight"] { background-color: $surface; border: 1px solid $border_soft; border-radius: 16px; }
QFrame[role="inset"] { background-color: $surface_alt; border: 1px solid $border_soft; border-radius: 14px; }
QFrame[role="hero"] { background-color: $surface; border: 1px solid $border; border-radius: 26px; }
QFrame[role="alertCard"] { background-color: $elevated; border: 1px solid $accent; border-radius: 26px; }
QFrame[role="sidebar"] { background-color: $sidebar; border-right: 1px solid $border_soft; }
QFrame[role="titlebar"] { background-color: $titlebar; border-bottom: 1px solid $border_soft; }
QFrame[role="divider"] { background-color: $border_soft; border: none; max-height: 1px; min-height: 1px; }
QFrame[role="chatUser"] { background-color: $accent; border: none; border-radius: 18px; }
QFrame[role="chatBot"] { background-color: $surface; border: 1px solid $border_soft; border-radius: 18px; }
QLabel[role="chatUserText"] { color: $on_accent; font-size: 14px; font-weight: 550; }
QLabel[role="chatBotText"] { color: $text; font-size: 14px; }
QPushButton {
    background-color: $surface_alt; color: $text; border: 1px solid $border;
    border-radius: 10px; padding: 8px 16px; font-size: 13px; font-weight: 600; min-height: 18px;
}
QPushButton:hover { background-color: $surface_hover; border-color: $faint; }
QPushButton:pressed { background-color: $chip; }
QPushButton:disabled { color: $faint; background-color: $surface_alt; border-color: $border_soft; }
QPushButton[role="primary"] { background-color: $accent; color: $on_accent; border: 1px solid $accent; font-weight: 700; }
QPushButton[role="primary"]:hover { background-color: $accent_hover; border-color: $accent_hover; }
QPushButton[role="primary"]:pressed { background-color: $accent_pressed; border-color: $accent_pressed; }
QPushButton[role="primary"]:disabled { background-color: $border; color: $muted; border-color: $border_soft; }
QPushButton[role="accent2"] { background-color: $accent2; color: #FFFFFF; border: 1px solid $accent2; font-weight: 700; }
QPushButton[role="accent2"]:hover { background-color: $accent2; border-color: $text_strong; }
QPushButton[role="ghost"] { background-color: transparent; border: 1px solid transparent; color: $text_soft; }
QPushButton[role="ghost"]:hover { background-color: $surface_hover; border-color: $border_soft; color: $text; }
QPushButton[role="ghost"][density="compact"] { padding: 2px 6px; font-size: 11px; font-weight: 600; color: $accent_text; }
QPushButton[role="ghost"][density="compact"]:hover { padding: 2px 6px; font-size: 11px; color: $accent_text; background-color: $surface_hover; border-color: $border_soft; }
QPushButton[role="danger"] { background-color: $danger_bg; color: $danger; border: 1px solid $danger; }
QPushButton[role="danger"]:hover { background-color: $danger; color: #FFFFFF; }
QPushButton[role="chip"] { background-color: $chip; color: $chip_text; border: 1px solid $border_soft; border-radius: 15px; padding: 6px 14px; font-size: 12px; font-weight: 600; min-height: 16px; }
QPushButton[role="chip"]:hover { background-color: $surface_hover; border-color: $accent; }
QPushButton[role="chip"]:checked { background-color: $accent; color: $on_accent; border-color: $accent; font-weight: 700; }
QPushButton[role="tile"] { background-color: $surface; color: $text; border: 1px solid $border_soft; border-radius: 18px; padding: 16px 18px; text-align: left; font-weight: 600; }
QPushButton[role="tile"]:hover { background-color: $surface_hover; border-color: $accent; }
QPushButton[role="quick"] { background-color: $accent; color: $on_accent; border: none; border-radius: 20px; padding: 10px 22px; font-size: 14px; font-weight: 700; }
QPushButton[role="quick"]:hover { background-color: $accent_hover; }
QPushButton[role="seg"] { background-color: transparent; color: $muted; border: 1px solid transparent; border-radius: 11px; padding: 7px 12px; font-size: 12px; font-weight: 600; min-height: 16px; }
QPushButton[role="seg"]:hover { color: $text; background-color: $surface_hover; }
QPushButton[role="seg"]:checked { background-color: $surface; color: $text_strong; border: 1px solid $border; }
QPushButton[role="nav"] { background-color: transparent; color: $muted; border: 1px solid transparent; border-radius: 11px; padding: 6px 10px; text-align: left; font-size: 13px; font-weight: 600; min-height: 18px; }
QPushButton[role="nav"]:hover { background-color: $surface_alt; color: $text; }
QPushButton[role="nav"]:checked { background-color: $chip; color: $text_strong; border: 1px solid $border; }
QPushButton[role="nav"]:focus { border: 1px solid $accent; }
QProgressBar { background-color: $border_soft; border: none; border-radius: 4px; max-height: 8px; min-height: 8px; text-align: center; }
QProgressBar::chunk { background-color: $accent; border-radius: 4px; }
QPushButton#windowButton { background: transparent; border: none; border-radius: 7px; padding: 0; color: $text_soft; font-size: 15px; min-height: 28px; }
QPushButton#windowButton:hover { background-color: $surface_hover; color: $text; }
QPushButton#windowClose { background: transparent; border: none; border-radius: 7px; padding: 0; color: $text_soft; font-size: 15px; min-height: 28px; }
QPushButton#windowClose:hover { background-color: #E5484D; color: #FFFFFF; }
QPushButton#themeToggle { background-color: $surface_alt; border: 1px solid $border; border-radius: 14px; padding: 4px 10px; color: $text_soft; font-size: 12px; font-weight: 600; min-height: 18px; }
QPushButton#themeToggle:hover { border-color: $accent; color: $text; }
QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QDateTimeEdit, QDateEdit, QComboBox {
    background-color: $input; color: $text; border: 1px solid $border; border-radius: 10px;
    padding: 8px 12px; font-size: 14px; selection-background-color: $accent; selection-color: $on_accent;
}
QLineEdit { min-height: 20px; }
QLineEdit:hover, QPlainTextEdit:hover, QSpinBox:hover, QDateTimeEdit:hover, QComboBox:hover { border-color: $faint; }
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QDateTimeEdit:focus, QDateEdit:focus, QComboBox:focus { border: 1px solid $accent; background-color: $input; }
QLineEdit:disabled, QSpinBox:disabled, QDateTimeEdit:disabled, QComboBox:disabled { color: $faint; background-color: $surface_alt; }
QLineEdit[echoMode="2"] { lineedit-password-character: 9679; }
QComboBox::drop-down { border: none; width: 24px; }
QDateTimeEdit::drop-down { subcontrol-origin: padding; subcontrol-position: center right; border: none; width: 28px; background: transparent; }
QDateTimeEdit::down-arrow { image: url("$chevron"); width: 14px; height: 14px; }
QComboBox QAbstractItemView { background-color: $elevated; color: $text; border: 1px solid $border; selection-background-color: $chip; selection-color: $text_strong; outline: none; padding: 4px; }
QSpinBox::up-button, QDoubleSpinBox::up-button, QDateTimeEdit::up-button, QDateEdit::up-button { width: 18px; background: transparent; border: none; }
QSpinBox::down-button, QDoubleSpinBox::down-button, QDateTimeEdit::down-button, QDateEdit::down-button { width: 18px; background: transparent; border: none; }
QCheckBox { spacing: 8px; color: $text; font-size: 13px; }
QCheckBox::indicator { width: 18px; height: 18px; border-radius: 6px; border: 1px solid $faint; background-color: $input; }
QCheckBox::indicator:hover { border-color: $accent; }
QCheckBox::indicator:checked { background-color: $accent; border-color: $accent; }
QSlider::groove:horizontal { height: 5px; background: $border; border-radius: 2px; }
QSlider::sub-page:horizontal { background: $accent; border-radius: 2px; }
QSlider::handle:horizontal { background: $text_strong; width: 16px; height: 16px; margin: -6px 0; border-radius: 8px; border: 2px solid $accent; }
QScrollArea { background: transparent; border: none; }
QScrollArea > QWidget > QWidget { background: transparent; }
QAbstractScrollArea { background: transparent; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: $scroll; min-height: 32px; border-radius: 4px; }
QScrollBar::handle:vertical:hover { background: $scroll_hover; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; background: none; border: none; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle:horizontal { background: $scroll; min-width: 32px; border-radius: 4px; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; background: none; border: none; }
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: transparent; }
QListWidget { background-color: $input; color: $text; border: 1px solid $border; border-radius: 12px; outline: none; padding: 4px; }
QListWidget::item { padding: 8px 10px; border-radius: 8px; color: $text; }
QListWidget::item:hover { background-color: $surface_hover; }
QListWidget::item:selected { background-color: $chip; color: $text_strong; }
QToolTip { background-color: $elevated; color: $text; border: 1px solid $border; padding: 5px 8px; }
QCalendarWidget QWidget { background-color: $elevated; color: $text; }
QCalendarWidget QAbstractItemView { background-color: $surface; color: $text; selection-background-color: $accent; selection-color: $on_accent; }
QMessageBox { background-color: $elevated; }
QMenu { background-color: $elevated; color: $text; border: 1px solid $border; padding: 6px; }
QMenu::item { padding: 7px 18px; border-radius: 6px; }
QMenu::item:selected { background-color: $chip; }
"""
)


def build_qss(tokens: dict[str, object]) -> str:
    data = {k: str(v) for k, v in tokens.items() if isinstance(v, (str, int, float))}
    # Aliases used by a couple of semantic selectors.
    # Small accent lettering uses a deeper blue on Porcelain so labels, links
    # and pills keep readable contrast on white and pale-blue surfaces.
    data["accent_text"] = data["accent"] if tokens.get("mode") == "dark" else data["accent_pressed"]
    data["accent_soft"] = str(tokens.get("chip", DARK["chip"]))
    # Static monochrome chevron used for the calendar dropdown on capsule dates.
    data["chevron"] = str(ASSETS_ICONS / "chevron_down_ui.svg").replace("\\", "/")
    return _QSS.substitute(data)


class ThemeManager(QObject):
    changed = Signal(str)

    def __init__(self, storage: Storage, app: QGuiApplication | None = None) -> None:
        super().__init__()
        self.storage = storage
        self.app = app if app is not None else QGuiApplication.instance()
        raw = storage.get("theme_mode", "dark")
        self._mode = raw if raw in MODE_ORDER else "dark"
        try:
            hints = QGuiApplication.styleHints()
            if hints is not None:
                hints.colorSchemeChanged.connect(self._on_system_scheme_changed)
        except Exception:
            pass

    @property
    def mode(self) -> str:
        return self._mode

    @property
    def resolved(self) -> str:
        if self._mode == "dark":
            return "dark"
        if self._mode == "light":
            return "light"
        try:
            scheme = QGuiApplication.styleHints().colorScheme()
            if scheme == Qt.ColorScheme.Dark:
                return "dark"
            if scheme == Qt.ColorScheme.Light:
                return "light"
        except Exception:
            pass
        return "dark"

    @property
    def tokens(self) -> dict[str, object]:
        return TOKENS[self.resolved]

    def color(self, key: str) -> QColor:
        return QColor(str(self.tokens.get(key, DARK.get(key, "#FFFFFF"))))

    def _on_system_scheme_changed(self, *_args) -> None:
        if self._mode == "system":
            self.apply_stylesheet()
            self.changed.emit(self.resolved)

    def set_mode(self, mode: str) -> None:
        if mode not in MODE_ORDER:
            raise ValueError(f"Unknown theme mode: {mode}")
        self._mode = mode
        self.storage.set("theme_mode", mode)
        self.apply_stylesheet()
        self.changed.emit(self.resolved)

    def toggle(self) -> str:
        target = "light" if self.resolved == "dark" else "dark"
        self.set_mode(target)
        return target

    def apply_stylesheet(self) -> None:
        if self.app is not None:
            self.app.setStyleSheet(build_qss(self.tokens))
