"""Settings: appearance, focus defaults, storage and honest privacy disclosures."""
from __future__ import annotations

import os
import platform
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFont, QGuiApplication, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient, QRadialGradient
from PySide6.QtWidgets import QAbstractButton, QGridLayout, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QSpinBox, QVBoxLayout, QWidget

from services.focus_service import DEFAULT_SETTINGS, MAX_FOCUS_MINUTES, MIN_FOCUS_MINUTES
from services.paths import APP_NAME, APP_VERSION, ASSETS_DIR, TAGLINE
from ..theme import DARK, LIGHT, MODE_LABELS, MODE_ORDER, display_font, text_font
from ..widgets import PageScroll, ToggleSwitch, card, divider, eyebrow, label, page_header, repolish

try:
    import PySide6
    _PYSIDE_VERSION = PySide6.__version__
except Exception:  # pragma: no cover - version display only
    _PYSIDE_VERSION = "6.x"


class ThemeOptionCard(QAbstractButton):
    """Painted theme picker card with a miniature observatory preview."""

    CAPTIONS = {
        "dark": "Deep-space midnight",
        "light": "Bright porcelain daylight",
        "system": "Mirrors your Windows theme",
    }

    def __init__(self, theme, mode: str, parent=None) -> None:
        super().__init__(parent)
        self.theme = theme
        self.mode = mode
        self.title = MODE_LABELS[mode]
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(116)
        self.setMinimumWidth(132)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAccessibleName(f"Theme: {self.title} \u2014 {self.CAPTIONS[mode]}")
        self.setObjectName(f"settingsTheme{self.title.replace(' ', '')}")
        self.setToolTip(f"Use the {self.title} appearance")
        theme.changed.connect(self._theme_changed)

    def _theme_changed(self, *_args) -> None:
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        w, h = float(self.width()), float(self.height())
        t = self.theme.tokens
        accent = QColor(str(t["accent"]))
        checked = self.isChecked()
        outer = QRectF(1.5, 1.5, w - 3.0, h - 3.0)
        p.setPen(QPen(accent if checked else QColor(str(t["border"])), 2.2 if checked else 1.0))
        p.setBrush(QColor(str(t["surface_alt"])))
        p.drawRoundedRect(outer, 16, 16)

        prev = QRectF(11.0, 11.0, w - 22.0, 56.0)
        clip = QPainterPath()
        clip.addRoundedRect(prev, 10, 10)
        p.save()
        p.setClipPath(clip)
        if self.mode == "dark":
            self._preview(p, prev, DARK)
        elif self.mode == "light":
            self._preview(p, prev, LIGHT)
        else:
            split = prev.center().x()
            p.save()
            p.setClipRect(QRectF(prev.left(), prev.top(), split - prev.left(), prev.height()))
            self._preview(p, prev, DARK)
            p.restore()
            p.save()
            p.setClipRect(QRectF(split, prev.top(), prev.right() - split, prev.height()))
            self._preview(p, prev, LIGHT)
            p.restore()
            p.setPen(QPen(QColor(255, 255, 255, 72), 1.0))
            p.drawLine(QPointF(split, prev.top()), QPointF(split, prev.bottom()))
        p.restore()
        p.setPen(QPen(QColor(255, 255, 255, 36) if self.mode != "light" else QColor(20, 50, 85, 30), 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(prev, 10, 10)

        if checked:
            cx, cy = prev.right() - 15.0, prev.top() + 15.0
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(accent)
            p.drawEllipse(QPointF(cx, cy), 9.0, 9.0)
            p.setPen(QPen(QColor(str(t["on_accent"])), 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.drawLine(QPointF(cx - 4.0, cy + 0.2), QPointF(cx - 1.0, cy + 3.2))
            p.drawLine(QPointF(cx - 1.0, cy + 3.2), QPointF(cx + 4.2, cy - 2.6))

        p.setPen(QColor(str(t["text_strong"])))
        p.setFont(display_font(14, QFont.Weight.DemiBold))
        p.drawText(QRectF(12, 72, w - 24, 20), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), self.title)
        p.setPen(QColor(str(t["muted"])))
        p.setFont(text_font(11))
        p.drawText(QRectF(12, 92, w - 24, 17), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), self.CAPTIONS[self.mode])

        if self.hasFocus():
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(accent, 1.2, Qt.PenStyle.DotLine))
            p.drawRoundedRect(outer.adjusted(-0.5, -0.5, 0.5, 0.5), 16.5, 16.5)

    @staticmethod
    def _preview(p: QPainter, bounds: QRectF, tk: dict) -> None:
        bg = QColor(str(tk["bg"]))
        p.fillRect(bounds, bg)
        # Soft atmospheric glow, echoing the main observatory backdrop.
        glow = QRadialGradient(QPointF(bounds.left() + bounds.width() * 0.70, bounds.top() + bounds.height() * 0.12), bounds.width() * 0.52)
        accent = QColor(str(tk["accent"]))
        glow.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), 116))
        accent2 = QColor(str(tk["accent2"]))
        glow.setColorAt(0.55, QColor(accent2.red(), accent2.green(), accent2.blue(), 42))
        glow.setColorAt(1.0, QColor(accent2.red(), accent2.green(), accent2.blue(), 0))
        p.fillRect(bounds, glow)
        # Tiny sidebar + surface cards.
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(str(tk["sidebar"])))
        p.drawRect(QRectF(bounds.left(), bounds.top(), bounds.width() * 0.24, bounds.height()))
        p.setBrush(QColor(str(tk["surface"])))
        card_rect = QRectF(bounds.left() + bounds.width() * 0.31, bounds.top() + 12, bounds.width() * 0.36, bounds.height() - 24)
        p.drawRoundedRect(card_rect, 6, 6)
        p.setBrush(QColor(str(tk["border"])))
        p.drawRoundedRect(QRectF(card_rect.left() + 7, card_rect.top() + 8, card_rect.width() * 0.55, 3), 1.5, 1.5)
        p.setBrush(QColor(str(tk["accent2"])))
        p.drawEllipse(QPointF(card_rect.right() - 15, card_rect.center().y() + 4), 7, 7)
        # Holo ring in the preview sky.
        ring_cx = bounds.left() + bounds.width() * 0.83
        ring_cy = bounds.center().y()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), 215), 2.0))
        p.drawEllipse(QPointF(ring_cx, ring_cy), 13.0, 13.0)
        p.setPen(QPen(QColor(accent2.red(), accent2.green(), accent2.blue(), 175), 1.2))
        p.drawEllipse(QPointF(ring_cx, ring_cy), 17.5, 6.5)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(str(tk["text_strong"])))
        p.drawEllipse(QPointF(ring_cx, ring_cy), 2.2, 2.2)
        # Sidebar indicators.
        for i in range(4):
            p.setBrush(QColor(str(tk["accent"])) if i == 0 else QColor(str(tk["border"])))
            p.drawRoundedRect(QRectF(bounds.left() + 9, bounds.top() + 12 + i * 9, 10 if i == 0 else 7, 2.6), 1.3, 1.3)


class SettingsPage(PageScroll):
    def __init__(self, controller, theme, parent=None) -> None:
        super().__init__(parent, margins=(30, 22, 30, 28), spacing=16)
        self.controller = controller
        self.theme = theme
        self._loading = False

        self.content.addWidget(page_header(
            "Settings",
            "Make CHRONOS feel like your observatory. Tune its appearance and focus defaults, and see exactly where your data lives.",
            "OBSERVATORY PREFERENCES",
        ))

        columns = QHBoxLayout()
        columns.setSpacing(16)
        left = QVBoxLayout()
        left.setSpacing(16)

        # ----------------------------------------------------------- appearance
        appearance, al = card(margins=(22, 18, 22, 20), spacing=10)
        al.addWidget(eyebrow("APPEARANCE"))
        arow = QHBoxLayout()
        arow.addWidget(label("Choose your atmosphere", "h3"))
        arow.addStretch(1)
        self.theme_pill = label("", "pill")
        self.theme_pill.setObjectName("settingsThemeActivePill")
        arow.addWidget(self.theme_pill)
        al.addLayout(arow)
        al.addWidget(label(
            "Midnight is a deep-space glass observatory; Porcelain is a bright daylight studio. Follow Windows tracks your system light or dark preference automatically.",
            "muted",
            wrap=True,
        ))
        self.theme_cards: dict[str, ThemeOptionCard] = {}
        theme_row = QHBoxLayout()
        theme_row.setSpacing(10)
        for mode in MODE_ORDER:
            option = ThemeOptionCard(theme, mode)
            option.clicked.connect(lambda checked=False, m=mode: self.set_theme(m))
            theme_row.addWidget(option, 1)
            self.theme_cards[mode] = option
        al.addLayout(theme_row)
        self.theme_status = label("", "caption", wrap=True)
        self.theme_status.setMinimumHeight(16)
        self.theme_status.setObjectName("settingsThemeStatus")
        al.addWidget(self.theme_status)
        left.addWidget(appearance)

        # -------------------------------------------------------- focus defaults
        focus_card, fl = card(margins=(22, 18, 22, 20), spacing=11)
        fl.addWidget(eyebrow("FOCUS DEFAULTS"))
        fhead = QHBoxLayout()
        fhead.addWidget(label("Shape your deep-work rhythm", "h3"))
        fhead.addStretch(1)
        self.focus_active_pill = label("30\u2013240 MIN", "pillAccent")
        fhead.addWidget(self.focus_active_pill)
        fl.addLayout(fhead)
        fl.addWidget(label(
            "Focus periods run from 30 to 240 minutes. These defaults shape new periods and the breaks that follow; an active countdown keeps its remaining time.",
            "muted",
            wrap=True,
        ))

        grid = QGridLayout()
        grid.setContentsMargins(0, 2, 0, 2)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(5)
        self.focus_minutes_spin = self._spin(MIN_FOCUS_MINUTES, MAX_FOCUS_MINUTES, 5, " min", "Focus period length", "settingsFocusMinutesSpin")
        self.short_break_spin = self._spin(1, 60, 1, " min", "Short break length", "settingsShortBreakSpin")
        self.long_break_spin = self._spin(1, 240, 5, " min", "Long break length", "settingsLongBreakSpin")
        self.periods_spin = self._spin(2, 12, 1, " periods", "Focus periods before a long break", "settingsPeriodsSpin")
        self.goal_spin = self._spin(5, 720, 5, " min", "Daily focus goal", "settingsGoalSpin")
        for col, (title, field) in enumerate((
            ("FOCUS PERIOD", self.focus_minutes_spin),
            ("SHORT BREAK", self.short_break_spin),
            ("LONG BREAK", self.long_break_spin),
        )):
            grid.addWidget(label(title, "faint"), 0, col)
            grid.addWidget(field, 1, col)
        for col, (title, field) in enumerate((
            ("LONG BREAK AFTER", self.periods_spin),
            ("DAILY GOAL", self.goal_spin),
        )):
            grid.addWidget(label(title, "faint"), 2, col)
            grid.addWidget(field, 3, col)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(2, 1)
        fl.addLayout(grid)
        fl.addWidget(divider())

        # Switch: explicit skip-breaks opt-out
        sw_row = QHBoxLayout()
        sw_row.setSpacing(10)
        self.skip_switch = ToggleSwitch(theme, accessible_name="Skip breaks", object_name="settingsSkipBreaksSwitch")
        sw_row.addWidget(self.skip_switch, 0, Qt.AlignmentFlag.AlignTop)
        sk_text = QVBoxLayout()
        sk_text.setSpacing(1)
        sk_text.addWidget(label("Skip breaks", "body"))
        self.skip_caption = label(
            "Explicit opt-out, off by default. Leave this off and every completed focus period flows into an automatic recovery break.",
            "caption",
            wrap=True,
        )
        sk_text.addWidget(self.skip_caption)
        sw_row.addLayout(sk_text, 1)
        fl.addLayout(sw_row)

        self.session_sound_switch = ToggleSwitch(theme, accessible_name="Focus completion sound", object_name="settingsSessionSoundSwitch")
        fl.addLayout(self._switch_row(self.session_sound_switch, "Chime when focus completes", "A gentle local sound marks the end of a focus period."))
        self.break_sound_switch = ToggleSwitch(theme, accessible_name="Break completion sound", object_name="settingsBreakSoundSwitch")
        fl.addLayout(self._switch_row(self.break_sound_switch, "Chime when a break ends", "A gentle local sound invites you back for the next focus period."))

        f_actions = QHBoxLayout()
        f_actions.setSpacing(8)
        self.focus_status = label("", "caption", wrap=True)
        self.focus_status.setObjectName("settingsFocusStatus")
        self.focus_status.setMinimumHeight(18)
        f_actions.addWidget(self.focus_status, 1)
        self.reset_focus_button = QPushButton("Restore defaults")
        self.reset_focus_button.setProperty("role", "ghost")
        self.reset_focus_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reset_focus_button.setObjectName("settingsResetFocusButton")
        self.reset_focus_button.clicked.connect(self.restore_focus_defaults)
        f_actions.addWidget(self.reset_focus_button)
        self.save_focus_button = QPushButton("Save focus defaults")
        self.save_focus_button.setProperty("role", "primary")
        self.save_focus_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_focus_button.setObjectName("settingsSaveFocusButton")
        self.save_focus_button.clicked.connect(self.save_focus_defaults)
        f_actions.addWidget(self.save_focus_button)
        fl.addLayout(f_actions)
        left.addWidget(focus_card)
        left.addStretch(1)
        columns.addLayout(left, 1)

        # -------------------------------------------------------------- right rail
        rail = QWidget()
        rail.setObjectName("Transparent")
        rail.setFixedWidth(348)
        rl = QVBoxLayout(rail)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(14)

        # ------------------------------------------------------------- privacy
        privacy, pl = card(margins=(22, 18, 22, 18), spacing=8)
        pl.addWidget(eyebrow("TRANSPARENCY & LIMITS"))
        ptitle = label("Quiet software, plainly explained", "h3")
        ptitle.setWordWrap(True)
        pl.addWidget(ptitle)
        pl.addWidget(self._policy(
            "Assistant",
            "A deterministic, private on-device intent engine \u2014 not a cloud LLM. It recognises a fixed set of time commands locally; no model, account, API key or telemetry is involved.",
        ))
        pl.addWidget(self._policy(
            "Network",
            "Manual weather is an atmosphere studio and never goes online. Optional Open-Meteo sync runs only when you press the button, sending the city name you enter.",
        ))
        pl.addWidget(self._policy(
            "Ringing",
            "Alarms, timers and focus chimes ring only while CHRONOS is open. Closing the app stops playback; there is no background service or system notification daemon.",
        ))
        pl.addWidget(self._policy(
            "Time Capsules",
            "Capsules are local, time-locked plaintext \u2014 not encrypted. The unlock time is a UI gate; anyone with access to your Windows profile or the state file can read the text.",
        ))
        rl.addWidget(privacy)

        # ------------------------------------------------------------- storage
        storage_card, scl = card(margins=(22, 18, 22, 18), spacing=8)
        top = QHBoxLayout()
        top.addWidget(eyebrow("LOCAL PROFILE"))
        top.addStretch(1)
        self.profile_pill = label("", "pill")
        top.addWidget(self.profile_pill)
        scl.addLayout(top)
        scl.addWidget(label("Your data, in one place", "h3"))
        scl.addWidget(label(
            "Alarms, timers, focus history, cities, weather, capsules, studio presets, ambience and preferences live in one local JSON file.",
            "caption",
            wrap=True,
        ))
        path_frame = QWidget()
        path_frame.setObjectName("Transparent")
        path_frame.setStyleSheet("background-color: transparent;")
        pfl = QVBoxLayout(path_frame)
        pfl.setContentsMargins(0, 0, 0, 0)
        pfl.setSpacing(2)
        pfl.addWidget(label("STATE FILE", "faint"))
        self.storage_path_label = QLabel(str(Path(self.controller.storage.path)))
        self.storage_path_label.setObjectName("settingsStoragePath")
        self.storage_path_label.setWordWrap(True)
        self.storage_path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.storage_path_label.setStyleSheet("font-family: Consolas, 'Cascadia Mono', monospace; font-size: 12px;")
        pfl.addWidget(self.storage_path_label)
        self.storage_meta = label("", "caption")
        pfl.addWidget(self.storage_meta)
        scl.addWidget(path_frame)
        btns = QHBoxLayout()
        btns.setSpacing(8)
        self.open_folder_button = QPushButton("Open profile folder")
        self.open_folder_button.setProperty("role", "primary")
        self.open_folder_button.setMinimumHeight(36)
        self.open_folder_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_folder_button.setObjectName("settingsOpenFolderButton")
        self.open_folder_button.clicked.connect(self.open_profile_folder)
        btns.addWidget(self.open_folder_button, 1)
        self.copy_path_button = QPushButton("Copy path")
        self.copy_path_button.setProperty("role", "ghost")
        self.copy_path_button.setMinimumHeight(36)
        self.copy_path_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_path_button.setObjectName("settingsCopyPathButton")
        self.copy_path_button.clicked.connect(self.copy_profile_path)
        btns.addWidget(self.copy_path_button)
        scl.addLayout(btns)
        rl.addWidget(storage_card)

        # --------------------------------------------------------------- about
        about, abl = card(margins=(22, 18, 22, 18), spacing=8)
        brand = QHBoxLayout()
        brand.setSpacing(12)
        self.logo_label = QLabel()
        self.logo_label.setObjectName("settingsLogo")
        self.logo_label.setFixedSize(62, 62)
        self.logo_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pix = QPixmap(str(ASSETS_DIR / "icons" / "chronos_logo.png"))
        if not pix.isNull():
            self.logo_label.setPixmap(pix.scaled(58, 58, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        brand.addWidget(self.logo_label)
        bt = QVBoxLayout()
        bt.setSpacing(1)
        name_row = QHBoxLayout()
        name_row.setSpacing(7)
        name_row.addWidget(label(APP_NAME, "h2"))
        name_row.addWidget(label(f"v{APP_VERSION}", "pill"), 0, Qt.AlignmentFlag.AlignVCenter)
        name_row.addStretch(1)
        bt.addLayout(name_row)
        bt.addWidget(label(TAGLINE, "accent"))
        bt.addWidget(label(f"Native Qt \u00b7 Python {platform.python_version()} \u00b7 PySide6 {_PYSIDE_VERSION}", "caption", wrap=True))
        brand.addLayout(bt, 1)
        abl.addLayout(brand)
        abl.addWidget(divider())
        urow = QHBoxLayout()
        urow.addWidget(label("UNSIGNED BUILD", "pill"))
        urow.addWidget(label("Not code-signed \u2014 SmartScreen may warn", "caption", wrap=True), 1)
        abl.addLayout(urow)
        abl.addWidget(label(
            "This community build is unsigned. It has no accounts, ads, telemetry, fabricated ratings or engagement prompts. Built as a separate application; it does not modify or depend on another clock app.",
            "caption",
            wrap=True,
        ))
        rl.addWidget(about)
        rl.addStretch(1)
        columns.addWidget(rail, 0, Qt.AlignmentFlag.AlignTop)
        self.content.addLayout(columns, 1)
        self.content.addStretch(0)

        self._load_theme_controls()
        self._load_focus_controls()
        self._refresh_storage_info()
        self.theme.changed.connect(self._on_theme_changed)

    # ----------------------------------------------------------------- builders
    def _spin(self, minimum: int, maximum: int, step: int, suffix: str, accessible: str, object_name: str) -> QSpinBox:
        spin = QSpinBox()
        spin.setRange(minimum, maximum)
        spin.setSingleStep(step)
        spin.setSuffix(suffix)
        spin.setAccessibleName(accessible)
        spin.setObjectName(object_name)
        spin.setMinimumHeight(36)
        spin.setButtonSymbols(QSpinBox.ButtonSymbols.UpDownArrows)
        return spin

    @staticmethod
    def _switch_row(switch: ToggleSwitch, title: str, caption: str) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(switch, 0, Qt.AlignmentFlag.AlignTop)
        text = QVBoxLayout()
        text.setSpacing(1)
        text.addWidget(label(title, "body"))
        text.addWidget(label(caption, "caption", wrap=True))
        row.addLayout(text, 1)
        return row

    @staticmethod
    def _policy(title: str, body: str) -> QWidget:
        wrap = QWidget()
        wrap.setObjectName("Transparent")
        layout = QVBoxLayout(wrap)
        layout.setContentsMargins(0, 3, 0, 3)
        layout.setSpacing(1)
        layout.addWidget(label(title, "accent"))
        layout.addWidget(label(body, "caption", wrap=True))
        return wrap

    # ------------------------------------------------------------------ helpers
    def _set_status(self, target: QLabel, text: str, *, kind: str = "caption") -> None:
        target.setText(text)
        if target.property("role") != kind:
            target.setProperty("role", kind)
            repolish(target)

    def _refresh_storage_info(self) -> None:
        path = Path(self.controller.storage.path)
        isolated = bool(os.environ.get("CHRONOS_DATA_DIR", "").strip())
        self.profile_pill.setText("ISOLATED PROFILE" if isolated else "LOCAL PROFILE")
        if path.exists():
            try:
                size = path.stat().st_size
                detail = f"{size / 1024:.1f} KB on disk" if size >= 1024 else f"{size} bytes on disk"
                self.storage_meta.setText(f"Present \u00b7 {detail} \u00b7 plain UTF-8 JSON")
            except OSError:
                self.storage_meta.setText("Present \u00b7 plain UTF-8 JSON")
        else:
            self.storage_meta.setText("Not written yet \u2014 created by your first change")

    # ------------------------------------------------------------------- theme
    def _load_theme_controls(self) -> None:
        mode = self.theme.mode
        for name, option in self.theme_cards.items():
            option.setChecked(name == mode)
        resolved = self.theme.resolved
        target = MODE_LABELS.get(mode, mode)
        if mode == "system":
            self.theme_pill.setText(f"FOLLOW WINDOWS \u00b7 {resolved.upper()}")
        else:
            self.theme_pill.setText(f"{target.upper()} \u00b7 ACTIVE")

    def _on_theme_changed(self, *_args) -> None:
        self._load_theme_controls()
        for option in self.theme_cards.values():
            option.update()
        self.logo_label.update()

    def set_theme(self, mode: str) -> bool:
        if mode not in MODE_ORDER:
            self._set_status(self.theme_status, f"Unknown appearance: {mode}", kind="error")
            return False
        try:
            self.theme.set_mode(mode)
        except ValueError as exc:
            self._set_status(self.theme_status, str(exc), kind="error")
            return False
        self._load_theme_controls()
        resolved = "Midnight" if self.theme.resolved == "dark" else "Porcelain"
        text = f"{MODE_LABELS[mode]} selected \u2014 showing {resolved}."
        self._set_status(self.theme_status, text, kind="caption")
        self.controller.show_toast(f"Appearance set to {MODE_LABELS[mode]}")
        return True

    # ------------------------------------------------------------------- focus
    def _load_focus_controls(self) -> None:
        self._loading = True
        settings = self.controller.focus.settings
        try:
            self.focus_minutes_spin.setValue(int(settings["focus_minutes"]))
            self.short_break_spin.setValue(int(settings["short_break_minutes"]))
            self.long_break_spin.setValue(int(settings["long_break_minutes"]))
            self.periods_spin.setValue(int(settings["periods_before_long_break"]))
            self.goal_spin.setValue(int(settings["daily_goal_minutes"]))
            for switch, key in (
                (self.skip_switch, "skip_breaks"),
                (self.session_sound_switch, "end_of_session_sound"),
                (self.break_sound_switch, "end_of_break_sound"),
            ):
                switch.blockSignals(True)
                switch.setChecked(bool(settings[key]))
                switch.blockSignals(False)
            active = self.controller.focus.active
            self.focus_active_pill.setText("SESSION ACTIVE" if active else "30\u2013240 MIN")
        finally:
            self._loading = False

    def refresh_focus_state(self) -> None:
        """Update live session indicators without discarding unsaved form edits."""
        active = self.controller.focus.active
        self.focus_active_pill.setText("SESSION ACTIVE" if active else "30\u2013240 MIN")

    def save_focus_defaults(self) -> bool:
        if self._loading:
            return False
        values = {
            "focus_minutes": self.focus_minutes_spin.value(),
            "short_break_minutes": self.short_break_spin.value(),
            "long_break_minutes": self.long_break_spin.value(),
            "periods_before_long_break": self.periods_spin.value(),
            "daily_goal_minutes": self.goal_spin.value(),
            "skip_breaks": self.skip_switch.isChecked(),
            "end_of_session_sound": self.session_sound_switch.isChecked(),
            "end_of_break_sound": self.break_sound_switch.isChecked(),
        }
        try:
            self.controller.focus.update_settings(**values)
        except ValueError as exc:
            self._set_status(self.focus_status, str(exc), kind="error")
            return False
        self._load_focus_controls()
        note = "Saved. Skip breaks is on \u2014 focus periods will roll straight into the next one." if values["skip_breaks"] else "Saved. Automatic recovery breaks are on."
        self._set_status(self.focus_status, note, kind="success")
        self.controller.on_focus_changed()
        self.controller.show_toast("Focus defaults saved")
        return True

    def restore_focus_defaults(self) -> bool:
        if self._loading:
            return False
        defaults = {k: v for k, v in DEFAULT_SETTINGS.items() if k != "ambient_sound"}
        try:
            self.controller.focus.update_settings(**defaults)
        except ValueError as exc:
            self._set_status(self.focus_status, str(exc), kind="error")
            return False
        self._load_focus_controls()
        self._set_status(self.focus_status, "Defaults restored: 30-minute focus, automatic breaks, 60-minute daily goal.", kind="success")
        self.controller.on_focus_changed()
        self.controller.show_toast("Focus defaults restored")
        return True

    # ----------------------------------------------------------------- storage
    def open_profile_folder(self) -> bool:
        path = Path(self.controller.storage.path)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            self.controller.show_toast(f"Could not open profile folder: {exc}")
            return False
        opened = QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))
        if not opened:
            self.controller.show_toast(f"Profile folder: {path.parent}")
        return bool(opened)

    def copy_profile_path(self) -> bool:
        text = str(Path(self.controller.storage.path))
        clipboard = QGuiApplication.clipboard()
        if clipboard is None:
            self.controller.show_toast("Clipboard is unavailable")
            return False
        clipboard.setText(text)
        self.controller.show_toast("Profile path copied to clipboard")
        return True

    # ------------------------------------------------------------------ hooks
    def on_show(self) -> None:
        self._load_theme_controls()
        self._load_focus_controls()
        self._refresh_storage_info()
        self._set_status(self.theme_status, "")
        self._set_status(self.focus_status, "")
