"""Main CHRONOS window: frameless chrome, twelve pages, global ticker and alert coordination."""
from __future__ import annotations

import sys
import time
import traceback
from datetime import datetime

from PySide6.QtCore import QEasingCurve, QEvent, QPoint, QPropertyAnimation, QRect, Qt, QTimer
from PySide6.QtGui import QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from services import time_service as ts
from services.alarm_service import ALARM_SOUNDS, AlarmService
from services.ambient_service import AmbientService
from services.assistant_service import AssistantService
from services.capsule_service import CapsuleService
from services.focus_service import (
    PHASE_FOCUS,
    PHASE_LONG_BREAK,
    FocusService,
)
from services.paths import APP_NAME, APP_VERSION, TAGLINE
from services.sound_service import SoundService
from services.stopwatch_service import StopwatchService
from services.storage import Storage
from services.studio_service import StudioService
from services.timer_service import FINISHED, TimerService, format_clock
from services.weather_service import WeatherService

from .chrome import NAV_GROUPS, NAV_ITEMS, PAGE_TITLES, SIDEBAR_WIDTH, TITLE_HEIGHT, Sidebar, TitleBar
from .icons import app_icon
from .pages.alarms import AlarmsPage
from .pages.ambient import AmbientPage
from .pages.assistant import AssistantPage
from .pages.capsules import CapsulesPage
from .pages.focus import FocusPage
from .pages.portal import PortalPage
from .pages.settings import SettingsPage
from .pages.stopwatch import StopwatchPage
from .pages.studio import StudioPage
from .pages.timers import TimersPage
from .pages.weather import WeatherPage
from .pages.world import WorldPage
from .theme import ThemeManager, motion_enabled
from .widgets import AlertOverlay, BackdropWidget

__all__ = ["MainWindow", "NAV_GROUPS", "NAV_ITEMS"]

# Windows WM_NCHITTEST result codes.
HT_CLIENT = 1
HT_CAPTION = 2
HT_LEFT = 10
HT_RIGHT = 11
HT_TOP = 12
HT_TOPLEFT = 13
HT_TOPRIGHT = 14
HT_BOTTOM = 15
HT_BOTTOMLEFT = 16
HT_BOTTOMRIGHT = 17


def _safe_call(fn, *args, label: str | None = None):
    """Run a UI hook without letting one page error take down navigation or the ticker."""
    try:
        return fn(*args)
    except Exception:  # noqa: BLE001 - defensive boundary around pluggable page hooks
        name = label or getattr(fn, "__name__", "hook")
        print(f"[CHRONOS] {name} failed:", file=sys.stderr)
        traceback.print_exc()
        return None


class MainWindow(QMainWindow):
    def __init__(
        self,
        storage: Storage | None = None,
        sound: SoundService | None = None,
        theme: ThemeManager | None = None,
        start_page: str | None = None,
        *,
        service_overrides: dict[str, object] | None = None,
    ) -> None:
        super().__init__()
        overrides = dict(service_overrides or {})

        # ---------------------------------------------------------- services
        self.storage = storage if storage is not None else Storage()
        self.sound = sound if sound is not None else SoundService()
        self.alarms = overrides.get("alarms", AlarmService(self.storage))  # type: ignore[assignment]
        self.timers = overrides.get("timers", TimerService(self.storage))  # type: ignore[assignment]
        self.stopwatch = overrides.get("stopwatch", StopwatchService())  # type: ignore[assignment]
        self.focus = overrides.get("focus", FocusService(self.storage))  # type: ignore[assignment]
        self.weather = overrides.get("weather", WeatherService(self.storage))  # type: ignore[assignment]
        self.capsules = overrides.get("capsules", CapsuleService(self.storage))  # type: ignore[assignment]
        self.studio = overrides.get("studio", StudioService(self.storage))  # type: ignore[assignment]
        self.ambient = overrides.get("ambient", AmbientService(self.storage))  # type: ignore[assignment]
        self.assistant = overrides.get(
            "assistant",
            AssistantService(self.alarms, self.timers, self.focus, self.weather),
        )  # type: ignore[assignment]
        self.time_service = ts

        app = QGuiApplication.instance()
        self.theme = theme if theme is not None else ThemeManager(self.storage, app)
        self.theme.apply_stylesheet()

        # ------------------------------------------------------------ window
        self.setWindowTitle(f"{APP_NAME} — {TAGLINE}")
        self.setWindowIcon(app_icon())
        self.setWindowFlags(
            Qt.WindowType.Window
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowSystemMenuHint
            | Qt.WindowType.WindowMinMaxButtonsHint
        )
        self.setMinimumSize(1120, 700)
        self.setMouseTracking(True)
        self._dwm_applied = False

        self.pages: dict[str, QWidget] = {}
        self.current_page_key: str | None = None
        self._pending_alarms: list[str] = []
        self._pending_timers: list[str] = []
        self._handled_finished_timers: set[str] = set()
        self._current_alert: tuple[str, str] | None = None
        self._tick_count = 0
        self._last_tick_monotonic = time.monotonic()
        self._page_anim: QPropertyAnimation | None = None
        self._page_effect_page: QWidget | None = None

        # ------------------------------------------------------------- chrome
        self.backdrop = BackdropWidget(self.theme, self)
        self.backdrop.setObjectName("ChronosRoot")
        self.setCentralWidget(self.backdrop)
        root_layout = QVBoxLayout(self.backdrop)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)
        self.titlebar = TitleBar(self.theme, self.backdrop)
        root_layout.addWidget(self.titlebar)
        self.body = QWidget(self.backdrop)
        self.body.setObjectName("ChronosBody")
        root_layout.addWidget(self.body, 1)
        body_layout = QHBoxLayout(self.body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(0)
        self.sidebar = Sidebar(self.theme, self.body)
        body_layout.addWidget(self.sidebar)
        self.stack = QStackedWidget(self.body)
        self.stack.setObjectName("PageStack")
        self.stack.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        body_layout.addWidget(self.stack, 1)

        # ------------------------------------------------------------- pages
        self.portal_page = PortalPage(self, self.theme)
        self.world_page = WorldPage(self, self.theme)
        self.alarms_page = AlarmsPage(self, self.theme)
        self.timers_page = TimersPage(self, self.theme)
        self.stopwatch_page = StopwatchPage(self, self.theme)
        self.focus_page = FocusPage(self, self.theme)
        self.capsules_page = CapsulesPage(self, self.theme)
        self.weather_page = WeatherPage(self, self.theme)
        self.ambient_page = AmbientPage(self, self.theme)
        self.studio_page = StudioPage(self, self.theme)
        self.assistant_page = AssistantPage(self, self.theme)
        self.settings_page = SettingsPage(self, self.theme)
        self.pages = {
            "portal": self.portal_page,
            "world": self.world_page,
            "alarms": self.alarms_page,
            "timers": self.timers_page,
            "stopwatch": self.stopwatch_page,
            "focus": self.focus_page,
            "capsules": self.capsules_page,
            "weather": self.weather_page,
            "ambient": self.ambient_page,
            "studio": self.studio_page,
            "assistant": self.assistant_page,
            "settings": self.settings_page,
        }
        for key, _icon, _title, _shortcut in NAV_ITEMS:
            self.stack.addWidget(self.pages[key])

        # ---------------------------------------------------- overlay + toast
        self.overlay = AlertOverlay(self.theme, self.body)
        self.overlay.setGeometry(self.body.rect())
        self.overlay.hide()
        self.toast = QLabel(self.backdrop)
        self.toast.setObjectName("ChronosToast")
        self.toast.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.toast.setTextFormat(Qt.TextFormat.PlainText)
        self.toast.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.toast.setAccessibleName("Notification")
        self.toast.hide()
        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.timeout.connect(self.toast.hide)
        self._toast_timer.setInterval(2800)

        # ------------------------------------------------------------ signals
        self.sidebar.navigate.connect(self.set_page)
        self.titlebar.minimize_clicked.connect(self.showMinimized)
        self.titlebar.maximize_clicked.connect(self.toggle_maximize)
        self.titlebar.close_clicked.connect(self.close)
        self.theme.changed.connect(self._on_theme_changed)

        # -------------------------------------------------- size and position
        screen = QGuiApplication.primaryScreen()
        avail = screen.availableGeometry() if screen is not None else QRect(0, 0, 1480, 940)
        w = min(1480, max(1120, avail.width() - 60))
        h = min(940, max(700, avail.height() - 100))
        self.resize(w, h)
        self.move(
            avail.x() + max(0, (avail.width() - w) // 2),
            avail.y() + max(0, (avail.height() - h) // 2),
        )

        # ------------------------------------------------------- initial page
        saved = self.storage.get("last_page")
        if start_page in self.pages:
            initial = start_page
        elif saved in self.pages:
            initial = str(saved)
        else:
            initial = "portal"
        self.set_page(initial, persist=start_page is None, animate=False)

        # ---------------------------------------------------------- shortcuts
        self._setup_shortcuts()

        # ------------------------------------------------------------- ticker
        self._last_tick_monotonic = time.monotonic()
        self._ticker = QTimer(self)
        self._ticker.setTimerType(Qt.TimerType.PreciseTimer)
        self._ticker.setInterval(50)
        self._ticker.timeout.connect(self._main_tick)
        self._ticker.start()

    # ================================================================== pages
    def set_page(self, key: str, *, persist: bool = True, animate: bool = True) -> bool:
        if key not in self.pages:
            return False
        if key == self.current_page_key:
            return True
        previous = self.current_page_key
        if previous is not None:
            _safe_call(self.pages[previous].on_hide, label=f"{previous}.on_hide")
        self.current_page_key = key
        page = self.pages[key]
        self.stack.setCurrentWidget(page)
        self.sidebar.set_active(key)
        self.titlebar.set_page_title(PAGE_TITLES.get(key, key))
        self.stack.setFocus(Qt.FocusReason.OtherFocusReason)
        _safe_call(page.on_show, label=f"{key}.on_show")
        if persist:
            self.storage.set("last_page", key)
        if animate and motion_enabled():
            self._start_page_fade(page)
        return True

    def _clear_page_effect(self) -> None:
        if self._page_anim is not None:
            self._page_anim.stop()
            self._page_anim = None
        if self._page_effect_page is not None:
            try:
                self._page_effect_page.setGraphicsEffect(None)
            except RuntimeError:
                pass
            self._page_effect_page = None
        for page in self.pages.values():
            try:
                if page.graphicsEffect() is not None:
                    page.setGraphicsEffect(None)
            except RuntimeError:
                pass

    def _start_page_fade(self, page: QWidget) -> None:
        self._clear_page_effect()
        effect = QGraphicsOpacityEffect(page)
        effect.setOpacity(0.0)
        page.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"opacity", self)
        anim.setDuration(170)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.finished.connect(lambda p=page: self._finish_page_fade(p))
        self._page_anim = anim
        self._page_effect_page = page
        anim.start()

    def _finish_page_fade(self, page: QWidget) -> None:
        if self._page_effect_page is page:
            try:
                page.setGraphicsEffect(None)
            except RuntimeError:
                pass
            self._page_effect_page = None
            self._page_anim = None

    # ============================================================ controller hooks
    def _invalidate_portal(self) -> None:
        try:
            self.portal_page._last_stat_second = -1
        except Exception:
            pass

    def show_toast(self, message: str, duration_ms: int | None = None) -> None:
        text = str(message or "").strip()
        if not text:
            return
        self.toast.setText(text)
        self.toast.adjustSize()
        self._position_toast()
        self.toast.show()
        self.toast.raise_()
        self._toast_timer.start(int(duration_ms) if duration_ms else 2800)

    def _position_toast(self) -> None:
        width = max(0, self.backdrop.width())
        x = max(14, (width - self.toast.width()) // 2)
        self.toast.move(x, TITLE_HEIGHT + 16)

    def world_city_ids(self) -> list[str]:
        page = self.pages.get("world") if hasattr(self, "pages") else None
        if page is None:
            return []
        return list(page.city_ids())

    def add_world_city(self, city_id: str) -> tuple[bool, str]:
        city = ts.get_city(str(city_id))
        if city is None:
            return False, "That city is not in the offline atlas."
        ok, message = self.world_page.add_city(city)
        if ok:
            self._invalidate_portal()
        return ok, message

    def on_alarms_changed(self) -> None:
        if hasattr(self, "alarms_page"):
            _safe_call(self.alarms_page.refresh_view, label="alarms.refresh_view")
        self._invalidate_portal()

    def on_timers_changed(self) -> None:
        if hasattr(self, "timers_page"):
            _safe_call(self.timers_page.refresh_cards, label="timers.refresh_cards")
        self._invalidate_portal()

    def on_capsules_changed(self) -> None:
        if hasattr(self, "capsules_page"):
            _safe_call(self.capsules_page.refresh_cards, label="capsules.refresh_cards")
        self._invalidate_portal()

    def on_weather_changed(self) -> None:
        self._invalidate_portal()

    def on_focus_changed(self) -> None:
        if hasattr(self, "focus_page"):
            _safe_call(self.focus_page.refresh_from_settings, label="focus.refresh_from_settings")
            _safe_call(self.focus_page.refresh_all, label="focus.refresh_all")
        if hasattr(self, "settings_page"):
            _safe_call(self.settings_page.refresh_focus_state, label="settings.refresh_focus_state")
        self._invalidate_portal()

    # ================================================================ ticker
    def _main_tick(self, now: datetime | None = None) -> None:
        self._tick_count += 1
        current = time.monotonic()
        dt = max(0.0, min(0.25, current - self._last_tick_monotonic))
        self._last_tick_monotonic = current
        if now is None:
            now = datetime.now().astimezone()

        # Timers
        finished = self.timers.tick()
        for item in finished:
            if item.id not in self._handled_finished_timers:
                self._handled_finished_timers.add(item.id)
                if item.id not in self._pending_timers:
                    self._pending_timers.append(item.id)

        # Alarms
        due = self.alarms.tick()
        for alarm in due:
            current_id = self._current_alert[1] if self._current_alert and self._current_alert[0] == "alarm" else None
            if alarm.id not in self._pending_alarms and alarm.id != current_id:
                self._pending_alarms.append(alarm.id)

        # Focus: automatic breaks / next periods, opt-out via Skip breaks, local chimes.
        events = self.focus.tick()
        if events:
            self._handle_focus_events(events)

        # Ambient sleep timer runs globally, even when the Ambient page is hidden.
        if self.ambient.tick():
            self._handle_ambient_expiry()

        page = self.pages.get(self.current_page_key or "")
        tick_hook = getattr(page, "on_tick", None) if page is not None else None
        if tick_hook is not None:
            _safe_call(tick_hook, now, dt, label=f"{self.current_page_key}.on_tick")

        self._pump_alerts()

    def _handle_focus_events(self, events: list[dict]) -> None:
        for event in events:
            kind = event.get("type")
            if kind == "focus_complete":
                if bool(self.focus.settings.get("end_of_session_sound", True)):
                    self.sound.play_chime("focus_chime.wav")
                if event.get("next") == PHASE_FOCUS:
                    self.show_toast("Focus period complete — the next focus period begins now. Breaks are skipped.")
                else:
                    minutes = int(event.get("break_minutes", 0))
                    kind_name = "long" if event.get("next") == PHASE_LONG_BREAK else "short"
                    self.show_toast(f"Focus period complete — {minutes}-minute {kind_name} break started automatically.")
            elif kind == "break_complete":
                if bool(self.focus.settings.get("end_of_break_sound", True)):
                    self.sound.play_chime("break_chime.wav")
                self.show_toast("Break complete — your next focus period begins now.")
        self.on_focus_changed()

    def _handle_ambient_expiry(self) -> None:
        # Stop playback only. The chosen scene and sound preference stay saved for the next session.
        self.sound.stop_ambient()
        if hasattr(self, "ambient_page"):
            _safe_call(self.ambient_page._refresh_timer_ui, label="ambient.refresh_timer")
        self.show_toast("Sleep timer ended — ambient sound stopped. Your scene remains in view.")

    # ================================================================= alerts
    def _restore_for_alert(self) -> None:
        if self.isMinimized():
            self.showNormal()
        if not self.isVisible():
            self.show()
        self.raise_()
        self.activateWindow()

    def _cleanup_handled_timers(self) -> None:
        current_timer = self._current_alert[1] if self._current_alert and self._current_alert[0] == "timer" else None
        for timer_id in list(self._handled_finished_timers):
            if timer_id in self._pending_timers or timer_id == current_timer:
                continue
            item = self.timers.get(timer_id)
            if item is None or item.state != FINISHED:
                self._handled_finished_timers.discard(timer_id)

    def _pump_alerts(self) -> None:
        if self._current_alert is not None:
            return
        self._cleanup_handled_timers()
        while self._pending_alarms:
            alarm_id = self._pending_alarms.pop(0)
            alarm = self.alarms.get(alarm_id)
            if alarm is not None and self.alarms.is_ringing(alarm_id):
                self._show_alarm_alert(alarm)
                return
        while self._pending_timers:
            timer_id = self._pending_timers.pop(0)
            timer = self.timers.get(timer_id)
            if timer is not None and timer.state == FINISHED:
                self._show_timer_alert(timer)
                return

    def _show_alarm_alert(self, alarm) -> None:
        self._current_alert = ("alarm", alarm.id)
        self.overlay.show_alarm(alarm, self._alert_alarm_snooze, self._alert_alarm_dismiss)
        self.overlay.setGeometry(self.body.rect())
        if self.toast.isVisible():
            self.toast.raise_()
        self._restore_for_alert()
        self.sound.play_alert(ALARM_SOUNDS.get(alarm.sound, "alarm_chimes.wav"), loop=True)

    def _alert_alarm_snooze(self, alarm) -> None:
        self.sound.stop_alert()
        try:
            self.alarms.snooze(alarm.id)
        except (KeyError, ValueError):
            pass
        self.on_alarms_changed()
        self._finish_alert()

    def _alert_alarm_dismiss(self, alarm) -> None:
        self.sound.stop_alert()
        self.alarms.dismiss(alarm.id)
        self.on_alarms_changed()
        self._finish_alert()

    def _show_timer_alert(self, timer) -> None:
        self._current_alert = ("timer", timer.id)
        self.overlay.show_timer(
            timer,
            self._alert_timer_restart,
            self._alert_timer_dismiss,
            remaining_label=format_clock(0) if timer.total_seconds >= 3600 else "00:00",
        )
        self.overlay.setGeometry(self.body.rect())
        if self.toast.isVisible():
            self.toast.raise_()
        self._restore_for_alert()
        self.sound.play_alert("timer_bell.wav", loop=True)

    def _alert_timer_restart(self, timer) -> None:
        self.sound.stop_alert()
        try:
            self.timers.restart(timer.id)
        except KeyError:
            pass
        self._handled_finished_timers.discard(timer.id)
        self.on_timers_changed()
        self._finish_alert()

    def _alert_timer_dismiss(self, timer) -> None:
        self.sound.stop_alert()
        try:
            self.timers.dismiss(timer.id)
        except KeyError:
            pass
        self._handled_finished_timers.discard(timer.id)
        self.on_timers_changed()
        self._finish_alert()

    def _finish_alert(self) -> None:
        self.sound.stop_alert()
        self.overlay.close_overlay()
        self._current_alert = None
        if hasattr(self, "alarms_page"):
            _safe_call(self.alarms_page.refresh_time, label="alarms.refresh_time")
        if hasattr(self, "timers_page"):
            _safe_call(self.timers_page.refresh_cards, label="timers.refresh_cards")
        self._invalidate_portal()
        self._pump_alerts()

    # =============================================================== shortcuts
    def _setup_shortcuts(self) -> None:
        self._shortcuts: list[QShortcut] = []
        for key, _icon, _title, shortcut_text in NAV_ITEMS:
            if not shortcut_text:
                continue
            shortcut = QShortcut(QKeySequence(shortcut_text), self)
            shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
            shortcut.activated.connect(lambda k=key: self.set_page(k))
            self._shortcuts.append(shortcut)
        self._next_shortcut = QShortcut(QKeySequence("Ctrl+Tab"), self)
        self._next_shortcut.activated.connect(lambda: self._cycle_page(1))
        self._prev_shortcut = QShortcut(QKeySequence("Ctrl+Shift+Tab"), self)
        self._prev_shortcut.activated.connect(lambda: self._cycle_page(-1))
        self._fullscreen_shortcut = QShortcut(QKeySequence("F11"), self)
        self._fullscreen_shortcut.activated.connect(self.toggle_fullscreen)

    def _cycle_page(self, step: int) -> None:
        keys = [key for key, _icon, _title, _shortcut in NAV_ITEMS]
        if not keys:
            return
        index = keys.index(self.current_page_key) if self.current_page_key in keys else 0
        self.set_page(keys[(index + step) % len(keys)])

    def toggle_fullscreen(self) -> None:
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    # ================================================================ theming
    def _on_theme_changed(self, _resolved: str = "") -> None:
        self.titlebar.update()
        self.sidebar.update()
        self.overlay.update()
        self.toast.update()
        for key, page in self.pages.items():
            _safe_call(page.on_theme_changed, label=f"{key}.on_theme_changed")
            page.update()
        if hasattr(self, "body"):
            self.body.update()
        self.backdrop.update()

    # ================================================================== window
    def toggle_maximize(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange:
            self.titlebar.set_maximized(self.isMaximized())
            if hasattr(self, "overlay"):
                self.overlay.setGeometry(self.body.rect())
            if hasattr(self, "toast") and self.toast.isVisible():
                self._position_toast()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if hasattr(self, "overlay"):
            self.overlay.setGeometry(self.body.rect())
        if hasattr(self, "toast") and self.toast.isVisible():
            self._position_toast()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if hasattr(self, "overlay") and not self.overlay.isVisible():
            self.stack.setFocus(Qt.FocusReason.OtherFocusReason)
        if not self._dwm_applied:
            self._dwm_applied = True
            QTimer.singleShot(0, self._apply_window_preferences)

    def _apply_window_preferences(self) -> None:
        if sys.platform != "win32":
            return
        try:
            import ctypes

            hwnd = int(self.winId())
            preference = ctypes.c_int(2)  # DWMWCP_ROUND
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(preference), ctypes.sizeof(preference))
        except Exception:
            pass

    def closeEvent(self, event) -> None:
        try:
            if hasattr(self, "_ticker"):
                self._ticker.stop()
            if hasattr(self, "_toast_timer"):
                self._toast_timer.stop()
            if hasattr(self, "overlay"):
                self.overlay.close_overlay()
            self.sound.stop_all()
        finally:
            super().closeEvent(event)

    # ---------------------------------------------------------- native hit test
    def _hit_test(self, local_pos: QPoint) -> int | None:
        w, h = self.width(), self.height()
        if not self.isMaximized() and not self.isFullScreen():
            border = 6
            x, y = local_pos.x(), local_pos.y()
            left, right = x < border, x >= w - border
            top, bottom = y < border, y >= h - border
            if top and left:
                return HT_TOPLEFT
            if top and right:
                return HT_TOPRIGHT
            if bottom and left:
                return HT_BOTTOMLEFT
            if bottom and right:
                return HT_BOTTOMRIGHT
            if left:
                return HT_LEFT
            if right:
                return HT_RIGHT
            if top:
                return HT_TOP
            if bottom:
                return HT_BOTTOM
        if local_pos.y() < TITLE_HEIGHT:
            global_pos = self.mapToGlobal(local_pos)
            if not self.titlebar.caption_contains(global_pos):
                return HT_CAPTION
        return None

    def nativeEvent(self, eventType, message):
        if sys.platform == "win32":
            try:
                if eventType in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
                    import ctypes
                    import ctypes.wintypes

                    msg = ctypes.wintypes.MSG.from_address(int(message))
                    if msg.message == 0x0084:  # WM_NCHITTEST
                        x = ctypes.c_short(msg.lParam & 0xFFFF).value
                        y = ctypes.c_short((msg.lParam >> 16) & 0xFFFF).value
                        global_pos = QPoint(int(x), int(y))
                        result = self._hit_test(self.mapFromGlobal(global_pos))
                        if result is not None:
                            return True, result
            except Exception:
                pass
        return super().nativeEvent(eventType, message)
