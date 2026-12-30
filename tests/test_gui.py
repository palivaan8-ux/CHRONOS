"""End-to-end GUI regression tests for CHRONOS.

Every test builds the real native PySide6 window against a throw-away profile
under the system temp directory. Time is controlled through injected fake
clocks, audio uses the deterministic dummy backend, and live weather uses a
gated in-process fetcher so no test touches the network or the real
%LOCALAPPDATA%\\CHRONOS profile.
"""
from __future__ import annotations

import atexit
import copy
import gc
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Configure the process before Qt or services are imported.
_BOOT_TMP = tempfile.mkdtemp(prefix="chronos-gui-boot-")
os.environ["CHRONOS_DATA_DIR"] = _BOOT_TMP
os.environ["CHRONOS_SOUND_BACKEND"] = "dummy"
os.environ["CHRONOS_REDUCED_MOTION"] = "1"
atexit.register(shutil.rmtree, _BOOT_TMP, True)

from PySide6.QtCore import QCoreApplication, QDateTime, QEvent, QPoint, Qt, QUrl  # noqa: E402
from PySide6.QtGui import QGuiApplication, QPalette  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QPushButton  # noqa: E402

from services import time_service as ts  # noqa: E402
from services.alarm_service import ALARM_SOUNDS, AlarmService  # noqa: E402
from services.ambient_service import (  # noqa: E402
    DEFAULT_SETTINGS as AMBIENT_DEFAULTS,
    SCENES as AMBIENT_SCENES,
    SOUNDS as AMBIENT_SOUNDS,
    TIMER_CHOICES as AMBIENT_TIMER_CHOICES,
    AmbientService,
)
from services.assistant_service import SUGGESTIONS, AssistantService  # noqa: E402
from services.capsule_service import (  # noqa: E402
    ACCENTS,
    MAX_MESSAGE,
    CapsuleService,
    format_countdown,
    format_unlock_date,
)
from services.focus_service import (  # noqa: E402
    PHASE_FOCUS,
    PHASE_LONG_BREAK,
    PHASE_SHORT_BREAK,
    FocusService,
)
from services.sound_service import AMBIENT_FILES, SoundService  # noqa: E402
from services.stopwatch_service import StopwatchService, format_elapsed  # noqa: E402
from services.storage import Storage  # noqa: E402
from services.studio_service import (  # noqa: E402
    DEFAULT_SETTINGS as STUDIO_DEFAULTS,
    FACES,
    MAX_PRESET_NAME,
    MAX_PRESETS,
    PALETTES,
    StudioService,
)
from services.timer_service import (  # noqa: E402
    FINISHED,
    IDLE,
    PAUSED,
    RUNNING,
    TimerService,
    format_clock,
)
from services.weather_service import (  # noqa: E402
    CONDITIONS as WEATHER_CONDITIONS,
    DEFAULTS as WEATHER_DEFAULTS,
    WeatherError,
    WeatherService,
)
from ui.chrome import NAV_ITEMS, PAGE_TITLES, TITLE_HEIGHT  # noqa: E402
from ui.main_window import (  # noqa: E402
    HT_BOTTOM,
    HT_BOTTOMLEFT,
    HT_BOTTOMRIGHT,
    HT_CAPTION,
    HT_LEFT,
    HT_RIGHT,
    HT_TOP,
    HT_TOPLEFT,
    HT_TOPRIGHT,
    MainWindow,
)
from ui.pages.assistant import (  # noqa: E402
    CAPABILITIES,
    MAX_HISTORY,
    WELCOME_TEXT,
    _Bubble,
)
from ui.theme import (  # noqa: E402
    MODE_LABELS,
    MODE_ORDER,
    TOKENS,
    ThemeManager,
    app_font,
    motion_enabled,
)

APP = QApplication.instance() or QApplication([])
APP.setStyle("Fusion")
APP.setFont(app_font())
APP.setApplicationName("CHRONOS")
APP.setApplicationVersion("1.0.0")


def _live_payload(**overrides):
    payload = {
        "city": "Kyoto",
        "region": "Kyoto",
        "country": "Japan",
        "condition": "rain",
        "temperature": 16.0,
        "apparent": 15.0,
        "high": 19.0,
        "low": 12.0,
        "humidity": 81,
        "wind_kph": 14.0,
        "unit": "C",
        "source": "Open-Meteo \u00b7 live",
    }
    payload.update(overrides)
    return payload


class GuiTestCase(unittest.TestCase):
    """One isolated profile, one real window and deterministic fake clocks."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="case-", dir=_BOOT_TMP, ignore_cleanup_errors=True)
        self.addCleanup(self._drop_tmp, self._tmp)
        self.addCleanup(self._restore_env, os.environ.get("CHRONOS_DATA_DIR"))
        self.profile = Path(self._tmp.name) / "profile"
        self.profile.mkdir(parents=True, exist_ok=True)
        os.environ["CHRONOS_DATA_DIR"] = str(self.profile)
        self.windows: list[MainWindow] = []
        self.store_path = self.profile / "state.json"

        self.base = datetime.now().astimezone().replace(microsecond=0)
        self.real_clock = [self.base.timestamp()]
        self.clock = [1000.0]
        self.alarm_now = [self.base]
        self.today = [self.base.date()]

        self.fetch_started = threading.Event()
        self.fetch_gate = threading.Event()
        self.fetch_calls: list[tuple[str, str]] = []
        self.fetch_error: Exception | None = None
        self.fetch_payload = _live_payload()
        self.sound = SoundService("dummy")

        self.store = Storage(self.store_path)
        self.win = self._build_window()
        self.addCleanup(self._close_windows)

    # ------------------------------------------------------------- lifecycle
    @staticmethod
    def _drop_tmp(tmp: tempfile.TemporaryDirectory) -> None:
        tmp.cleanup()

    @staticmethod
    def _restore_env(previous: str | None) -> None:
        if previous is None:
            os.environ.pop("CHRONOS_DATA_DIR", None)
        else:
            os.environ["CHRONOS_DATA_DIR"] = previous

    def _fake_fetch(self, city: str, unit: str):
        self.fetch_calls.append((city, unit))
        self.fetch_started.set()
        if not self.fetch_gate.wait(5.0):
            raise WeatherError("Fake fetch was never released")
        if self.fetch_error is not None:
            raise self.fetch_error
        return copy.deepcopy(self.fetch_payload)

    def _services(self, store: Storage) -> dict[str, object]:
        return {
            "alarms": AlarmService(store, now_fn=lambda: self.alarm_now[0]),
            "timers": TimerService(store, clock=lambda: self.clock[0]),
            "stopwatch": StopwatchService(clock=lambda: self.clock[0]),
            "focus": FocusService(
                store,
                clock=lambda: self.clock[0],
                today_fn=lambda: self.today[0],
            ),
            "ambient": AmbientService(store, clock=lambda: self.clock[0]),
            "weather": WeatherService(
                store,
                clock=lambda: self.real_clock[0],
                fetcher=self._fake_fetch,
            ),
            "capsules": CapsuleService(store, clock=lambda: self.real_clock[0]),
            "studio": StudioService(store),
        }

    def _build_window(self, start_page: str | None = "portal") -> MainWindow:
        self.store = Storage(self.store_path)
        win = MainWindow(
            storage=self.store,
            sound=self.sound,
            start_page=start_page,
            service_overrides=self._services(self.store),
        )
        win._ticker.stop()
        win.resize(1280, 820)
        win.show()
        self._pump()
        self.windows.append(win)
        self.win = win
        return win

    def _close_windows(self) -> None:
        for win in list(self.windows):
            try:
                win._ticker.stop()
            except Exception:
                pass
            page = getattr(win, "weather_page", None)
            thread = getattr(page, "_sync_thread", None) if page is not None else None
            if thread is not None and thread.is_alive():
                self.fetch_gate.set()
                thread.join(timeout=5.0)
            try:
                win.hide()
                win.close()
                win.deleteLater()
            except RuntimeError:
                pass
        self.windows.clear()
        self.win = None
        # processEvents() alone postpones DeferredDelete; flush it explicitly so
        # closed top-level windows and their painters do not pile up across tests.
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self._pump()
        gc.collect()

    def _reload(self, start_page: str | None = "portal") -> MainWindow:
        self._close_windows()
        self._pump()
        return self._build_window(start_page)

    # ----------------------------------------------------------------- clock
    def _advance(self, seconds: float) -> None:
        self.clock[0] += seconds
        self.real_clock[0] += seconds
        self.alarm_now[0] = self.alarm_now[0] + timedelta(seconds=seconds)
        self.today[0] = self.alarm_now[0].date()

    def _tick(self) -> None:
        self.win._main_tick(now=self.alarm_now[0])
        self._pump()

    def _wait_for_fetch_start(self, timeout: float = 3.0) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            APP.processEvents()
            if self.fetch_started.wait(0.01):
                return True
            time.sleep(0.005)
        return self.fetch_started.is_set()

    def _finish_live_sync(self) -> None:
        page = self.win.weather_page
        self.fetch_gate.set()
        thread = page._sync_thread
        if thread is not None:
            thread.join(timeout=5.0)
            self.assertFalse(thread.is_alive(), "weather worker did not exit")
        self.assertTrue(
            self._pump(lambda: not page._sync_pending, timeout=3.0),
            "queued weather result was never delivered",
        )

    @staticmethod
    def _pump(condition=None, timeout: float = 2.0) -> bool:
        if condition is None:
            APP.processEvents()
            return True
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            APP.processEvents()
            if condition():
                return True
            time.sleep(0.005)
        APP.processEvents()
        return bool(condition())


# ============================================================================
# Shell, chrome and cross-cutting behaviour
# ============================================================================
class ShellTests(GuiTestCase):
    def test_all_twelve_pages_construct_and_navigate(self) -> None:
        win = self.win
        expected = [
            "portal", "world", "alarms", "timers", "stopwatch", "focus",
            "weather", "ambient", "capsules", "studio", "assistant", "settings",
        ]
        self.assertEqual([key for key, *_ in NAV_ITEMS], expected)
        self.assertEqual(set(win.pages), set(expected))
        self.assertEqual(list(win.sidebar.buttons), expected)
        self.assertEqual(win.current_page_key, "portal")
        self.assertEqual(win.stack.count(), 12)
        self.assertEqual([win.stack.widget(i) for i in range(12)], [win.pages[k] for k in expected])

        # Constructor's explicit start page is deliberately not persisted.
        self.assertIsNone(win.storage.get("last_page"))
        for key in expected[1:] + ["portal"]:
            self.assertTrue(win.set_page(key, animate=False))
            self._pump()
            self.assertEqual(win.current_page_key, key)
            self.assertIs(win.stack.currentWidget(), win.pages[key])
            self.assertEqual(win.sidebar._active, key)
            self.assertEqual(win.titlebar._page_title, PAGE_TITLES[key])
            self.assertEqual(win.storage.get("last_page"), key)

        self.assertFalse(win.set_page("does-not-exist"))
        self.assertEqual(win.current_page_key, "portal")
        # Re-selecting the current page is a no-op that keeps the same page.
        self.assertTrue(win.set_page("portal"))
        self.assertIs(win.stack.currentWidget(), win.pages["portal"])

    def test_sidebar_shortcuts_cycle_and_restore_last_page(self) -> None:
        win = self.win
        win.sidebar.buttons["weather"].click()
        self._pump()
        self.assertEqual(win.current_page_key, "weather")

        self.assertEqual(len(win._shortcuts), 12)
        keys = ["Ctrl+1", "Ctrl+2", "Ctrl+3", "Ctrl+4", "Ctrl+5", "Ctrl+6",
                "Ctrl+7", "Ctrl+8", "Ctrl+9", "Ctrl+Shift+S", "Ctrl+Shift+I", "Ctrl+,"]
        self.assertEqual([s.key().toString() for s in win._shortcuts], keys)
        win._shortcuts[9].activated.emit()  # Clock Studio
        self._pump()
        self.assertEqual(win.current_page_key, "studio")
        win._shortcuts[11].activated.emit()  # Settings
        self.assertEqual(win.current_page_key, "settings")

        win._next_shortcut.activated.emit()  # wraps to Time Portal
        self.assertEqual(win.current_page_key, "portal")
        win._prev_shortcut.activated.emit()  # wraps back to Settings
        self.assertEqual(win.current_page_key, "settings")
        win._shortcuts[4].activated.emit()  # Stopwatch
        self.assertEqual(win.current_page_key, "stopwatch")
        self.assertEqual(win.storage.get("last_page"), "stopwatch")

        self.assertEqual(win._fullscreen_shortcut.key().toString(), "F11")
        self.assertEqual(motion_enabled(), False)
        # A fresh process restoring from disk reopens the last used page.
        restored = self._reload(start_page=None)
        self.assertEqual(restored.current_page_key, "stopwatch")
        # An explicit start page overrides the saved preference without erasing it.
        explicit = self._reload(start_page="alarms")
        self.assertEqual(explicit.current_page_key, "alarms")
        self.assertEqual(explicit.storage.get("last_page"), "stopwatch")

    def test_theme_toggle_three_modes_and_invalid_mode(self) -> None:
        win = self.win
        self.assertEqual(win.theme.mode, "dark")
        self.assertEqual(win.theme.resolved, "dark")
        self.assertEqual(win.theme.tokens, TOKENS["dark"])
        self.assertEqual(win.titlebar.theme_button.text(), "Midnight")

        win.titlebar.theme_button.click()
        self._pump()
        self.assertEqual((win.theme.mode, win.theme.resolved), ("light", "light"))
        self.assertEqual(win.theme.tokens, TOKENS["light"])
        self.assertEqual(win.titlebar.theme_button.text(), "Porcelain")
        self.assertEqual(win.storage.get("theme_mode"), "light")

        win.titlebar.theme_button.click()
        self._pump()
        self.assertEqual((win.theme.mode, win.theme.resolved), ("dark", "dark"))
        self.assertEqual(win.titlebar.theme_button.text(), "Midnight")
        self.assertEqual(win.storage.get("theme_mode"), "dark")

        self.assertEqual(MODE_ORDER, ("dark", "light", "system"))
        self.assertEqual(MODE_LABELS, {"dark": "Midnight", "light": "Porcelain", "system": "Follow Windows"})
        win.theme.set_mode("system")
        self._pump()
        self.assertEqual(win.theme.mode, "system")
        self.assertIn(win.theme.resolved, ("dark", "light"))
        self.assertIn(win.titlebar.theme_button.text(), ("Midnight", "Porcelain"))
        self.assertEqual(win.storage.get("theme_mode"), "system")

        before = win.theme.mode
        with self.assertRaises(ValueError):
            win.theme.set_mode("midnight-neon")
        self.assertEqual(win.theme.mode, before)

        standalone = ThemeManager(Storage(self.profile / "theme-only.json"), APP)
        self.assertEqual(standalone.mode, "dark")
        self.assertEqual(standalone.toggle(), "light")
        self.assertEqual(standalone.toggle(), "dark")

    def test_native_hit_test_and_maximize_button_state(self) -> None:
        win = self.win
        self._pump()
        w, h = win.width(), win.height()
        self.assertGreaterEqual(w, 1120)
        self.assertGreaterEqual(h, 700)
        expected = {
            QPoint(2, 2): HT_TOPLEFT,
            QPoint(w - 3, 2): HT_TOPRIGHT,
            QPoint(2, h - 3): HT_BOTTOMLEFT,
            QPoint(w - 3, h - 3): HT_BOTTOMRIGHT,
            QPoint(2, h // 2): HT_LEFT,
            QPoint(w - 3, h // 2): HT_RIGHT,
            QPoint(w // 2, 2): HT_TOP,
            QPoint(w // 2, h - 3): HT_BOTTOM,
        }
        for point, code in expected.items():
            with self.subTest(point=point):
                self.assertEqual(win._hit_test(point), code)
        # Anywhere in the title bar outside caption controls acts as a drag caption.
        caption_point = QPoint(w // 2, TITLE_HEIGHT // 2)
        self.assertEqual(win._hit_test(caption_point), HT_CAPTION)

        with patch.object(win, "isMaximized", return_value=True), patch.object(win, "isFullScreen", return_value=False):
            self.assertIsNone(win._hit_test(QPoint(2, h // 2)))
            self.assertIsNone(win._hit_test(QPoint(w // 2, h - 3)))
            self.assertEqual(win._hit_test(QPoint(2, 2)), HT_CAPTION)
            self.assertEqual(win._hit_test(QPoint(w // 2, TITLE_HEIGHT // 2)), HT_CAPTION)

        win.titlebar.set_maximized(True)
        self.assertEqual(win.titlebar.btn_max.kind, "restore")
        self.assertEqual(win.titlebar.btn_max.accessibleName(), "Restore")
        win.titlebar.set_maximized(False)
        self.assertEqual(win.titlebar.btn_max.kind, "max")
        self.assertEqual(win.titlebar.btn_max.accessibleName(), "Maximize")

    def test_toast_position_trimming_blank_and_timeout(self) -> None:
        win = self.win
        self._pump()
        win.show_toast("  First note  ")
        self._pump()
        self.assertEqual(win.toast.text(), "First note")
        self.assertTrue(win.toast.isVisible())
        self.assertTrue(win._toast_timer.isActive())
        self.assertEqual(win._toast_timer.interval(), 2800)
        self.assertEqual(win.toast.y(), TITLE_HEIGHT + 16)
        expected_x = max(14, (win.backdrop.width() - win.toast.width()) // 2)
        self.assertEqual(win.toast.x(), expected_x)

        win.show_toast("   ")
        self.assertEqual(win.toast.text(), "First note")
        win.show_toast("Longer second note", duration_ms=123)
        self.assertEqual(win.toast.text(), "Longer second note")
        self.assertEqual(win._toast_timer.interval(), 123)
        win._toast_timer.timeout.emit()
        self._pump()
        self.assertFalse(win.toast.isVisible())

    def test_shell_sidebar_footer_discloses_local_ringing_policy(self) -> None:
        win = self.win
        labels = [w.text() for w in win.sidebar.findChildren(__import__("PySide6.QtWidgets", fromlist=["QLabel"]).QLabel)]
        self.assertTrue(any("no telemetry" in t for t in labels))
        self.assertTrue(any("Rings while the app is open" in t for t in labels))
        self.assertTrue(any("Private by design" in t for t in labels))

    def test_theme_switches_recolor_links_footer_and_capsule_text(self) -> None:
        win = self.win
        self._pump()
        portal = win.portal_page
        buttons = {b.text(): b for b in portal.findChildren(QPushButton)}
        link = buttons["Alarms  \u2192"]
        self.assertEqual(link.property("role"), "ghost")
        self.assertEqual(link.property("density"), "compact")
        self.assertEqual(link.styleSheet(), "")
        self.assertEqual(win.sidebar.privacy_label.property("role"), "footerTitle")
        self.assertEqual(win.sidebar.privacy_label.styleSheet(), "")
        dot = win.sidebar.findChild(QLabel, "sidebarPrivacyDot")
        self.assertIsNotNone(dot)
        self.assertEqual(dot.styleSheet(), "")

        now_ts = self.real_clock[0]
        capsule = win.capsules.create("Theme proof", "Plaintext that follows Porcelain and Midnight.", now_ts + 1)
        self._advance(2)
        win.capsules.open(capsule.id)
        win.set_page("capsules", animate=False)
        self._pump()
        message = win.capsules_page._cards[capsule.id].message_label
        self.assertEqual(message.property("role"), "capsuleMessage")
        self.assertEqual(message.styleSheet(), "")

        def color(widget) -> str:
            return widget.palette().color(QPalette.ColorRole.WindowText).name()

        # Before the screenshot fix these three surfaces kept their construction-
        # time inline color: near-invisible cyan links and footer text on white,
        # and white capsule prose if the theme changed while the page stayed open.
        self.assertEqual(color(link), str(TOKENS["dark"]["accent"]).lower())
        self.assertEqual(color(win.sidebar.privacy_label), str(TOKENS["dark"]["text_soft"]).lower())
        self.assertEqual(color(win.sidebar.privacy_detail), str(TOKENS["dark"]["muted"]).lower())
        self.assertEqual(color(message), str(TOKENS["dark"]["text"]).lower())

        win.theme.set_mode("light")
        self._pump()
        self.assertEqual(color(link), str(TOKENS["light"]["accent_pressed"]).lower())
        self.assertEqual(color(win.sidebar.privacy_label), str(TOKENS["light"]["text_soft"]).lower())
        self.assertEqual(color(win.sidebar.privacy_detail), str(TOKENS["light"]["muted"]).lower())
        self.assertEqual(color(message), str(TOKENS["light"]["text"]).lower())

        win.theme.set_mode("dark")
        self._pump()
        self.assertEqual(color(link), str(TOKENS["dark"]["accent"]).lower())
        self.assertEqual(color(message), str(TOKENS["dark"]["text"]).lower())


# ============================================================================
# 01 - Time Portal
# ============================================================================
class PortalTests(GuiTestCase):
    def test_greeting_periods_date_and_timezone_text(self) -> None:
        page = self.win.portal_page
        tz = timezone(timedelta(hours=5, minutes=30))
        cases = [
            (4, 59, "Deep night."),
            (5, 0, "Good morning."),
            (11, 59, "Good morning."),
            (12, 0, "Good afternoon."),
            (17, 59, "Good afternoon."),
            (18, 0, "Good evening."),
            (23, 59, "Good evening."),
        ]
        for hour, minute, expected in cases:
            with self.subTest(hour=hour, minute=minute):
                page._update_greeting(datetime(2026, 1, 15, hour, minute, tzinfo=tz))
                self.assertEqual(page.greeting.text(), expected)
                self.assertEqual(page.date_label.text(), "Thursday, 15 January 2026")
                self.assertEqual(page.zone_label.text(), "UTC+05:30  \u00b7  UTC+05:30  \u00b7  Live portal")
                self.assertEqual(page._greeting_hour, hour)

    def test_portal_tick_caches_greeting_and_stats_by_second(self) -> None:
        page = self.win.portal_page
        now = datetime(2026, 6, 1, 10, 15, 30, tzinfo=timezone.utc)
        page._update_greeting(now)
        page._update_stats(now)
        self.assertEqual(page._last_stat_second, 30)
        self.assertEqual(page._greeting_hour, 10)

        page.greeting.setText("sentinel-greeting")
        page.stat_values["alarm"].setText("sentinel-stat")
        # Same hour and same second: neither block is recomputed.
        page.on_tick(now.replace(second=30))
        self.assertEqual(page.greeting.text(), "sentinel-greeting")
        self.assertEqual(page.stat_values["alarm"].text(), "sentinel-stat")
        # A new second refreshes stats only; the greeting remains untouched.
        page.on_tick(now.replace(second=31))
        self.assertEqual(page.greeting.text(), "sentinel-greeting")
        self.assertEqual(page.stat_values["alarm"].text(), "No alarms")
        self.assertEqual(page._last_stat_second, 31)
        # A new hour refreshes the greeting too.
        page.on_tick(now.replace(hour=11, second=32))
        self.assertEqual(page.greeting.text(), "Good morning.")
        self.assertEqual(page._greeting_hour, 11)

    def test_portal_default_stats_and_shortcut_summaries(self) -> None:
        win = self.win
        page = win.portal_page
        now = self.alarm_now[0]
        page._update_stats(now)
        self.assertEqual(page.stat_values["alarm"].text(), "No alarms")
        self.assertEqual(page.stat_details["alarm"].text(), "A quiet morning. Schedule one when you're ready.")
        self.assertEqual(page.stat_values["timers"].text(), "All quiet")
        self.assertEqual(page.stat_details["timers"].text(), "4 timers ready when you are.")
        self.assertEqual(page.stat_values["focus"].text(), "0 min")
        self.assertEqual(page.stat_details["focus"].text(), "of a 60-minute goal \u00b7 0-day streak")
        self.assertEqual(page.stat_values["weather"].text(), "22\u00b0C")
        self.assertEqual(page.stat_details["weather"].text(), "Clear skies \u00b7 Redmond \u00b7 Manual atmosphere")
        self.assertEqual(page.shortcut_values["world"].text(), "4 cities on watch")
        self.assertIn("Redmond:", page.shortcut_details["world"].text())
        self.assertEqual(page.shortcut_values["capsules"].text(), "0 sealed \u00b7 0 ready")
        self.assertEqual(page.shortcut_details["capsules"].text(), "0 opened. Letters that wait for the right moment.")
        self.assertEqual(page.shortcut_values["studio"].text(), "Orbital \u00b7 Aurora")

        # A live domain change reaches portal stats on the very next tick, even
        # at a second already rendered earlier.
        self.assertEqual(win.set_page("portal", animate=False), True)
        page._last_stat_second = now.second
        win.alarms.add_alarm(7, 30, "Stand-up")
        win.on_alarms_changed()
        self._tick()
        self.assertEqual(page.stat_values["alarm"].text(), "7:30 AM")
        self.assertIn("Stand-up", page.stat_details["alarm"].text())

    def test_portal_dispatch_priority_and_cross_feature_stats(self) -> None:
        win = self.win
        page = win.portal_page
        base = self.alarm_now[0]
        # Time-of-day dispatch at each boundary.
        for hour, phrase in [(4, "world is hushed"), (10, "clear horizon"), (15, "full brightness"), (20, "observatory lights")]:
            page._update_stats(base.replace(hour=hour, minute=5))
            self.assertIn(phrase, page.insight.text())

        # Alarm.
        alarm = win.alarms.add_alarm(8, 15, "Stand-up", sound="Sunrise", snooze_minutes=15)
        win.on_alarms_changed()
        page._update_stats(base.replace(hour=7, minute=0, second=0))
        self.assertEqual(page.stat_values["alarm"].text(), "8:15 AM")
        self.assertIn("Stand-up", page.stat_details["alarm"].text())

        # Running timer overrides the dispatch and reports the nearest timer.
        first = next(t for t in win.timers.timers if t.name == "5 min")
        short = win.timers.add_timer("Tea", 125)
        win.timers.start(first.id)
        win.timers.start(short.id)
        self._advance(5)
        self._tick()
        self.assertEqual(page.stat_values["timers"].text(), "2 running")
        self.assertIn("Next: Tea in 02:00", page.stat_details["timers"].text())
        self.assertIn("Your Tea timer is counting down", page.insight.text())
        self.assertIn("portal is keeping watch", page.insight.text())

        # Focus minutes appear in portal.
        win.focus.update_settings(focus_minutes=30, daily_goal_minutes=90)
        win.focus.start()
        self._advance(125)
        self._tick()
        win.focus.end_session()
        win.on_focus_changed()
        self._tick()
        self.assertEqual(page.stat_values["focus"].text(), "2 min")
        self.assertEqual(page.stat_details["focus"].text(), "of a 90-minute goal \u00b7 1-day streak")

        # Weather change updates the weather card.
        win.weather.update_manual(city="Reykjavik", region="", country="Iceland", condition="snow", temperature=-3, wind_kph=18)
        win.on_weather_changed()
        self._tick()
        self.assertEqual(page.stat_values["weather"].text(), "-3\u00b0C")
        self.assertIn("Snow \u00b7 Reykjavik", page.stat_details["weather"].text())

        # Ready capsule overrides dispatch when no timer is running.
        now_ts = self.real_clock[0]
        capsule = win.capsules.create("For tomorrow", "Remember this quiet morning.", now_ts + 60)
        win.on_capsules_changed()
        self.assertEqual(page.shortcut_values["capsules"].text(), "0 sealed \u00b7 0 ready")
        # 171 more seconds unlocks the capsule (in 60) and also lets the
        # original 5-minute timer finish (130 seconds have already elapsed).
        self._advance(171)
        self._tick()
        self.assertEqual(page.stat_values["timers"].text(), "All quiet")
        self.assertEqual(page.shortcut_values["capsules"].text(), "0 sealed \u00b7 1 ready")
        self.assertIn("1 time capsule is ready to open", page.insight.text())
        win.capsules.open(capsule.id)
        win.on_capsules_changed()
        self._tick()
        self.assertEqual(page.shortcut_values["capsules"].text(), "0 sealed \u00b7 0 ready")
        self.assertIn("1 opened.", page.shortcut_details["capsules"].text())

    def test_portal_buttons_and_ghost_links_navigate(self) -> None:
        win = self.win
        self.assertEqual(win.current_page_key, "portal")
        win.portal_page.focus_button.click()
        self.assertEqual(win.current_page_key, "focus")
        win.portal_page.capsule_button.click()
        self.assertEqual(win.current_page_key, "capsules")
        win.set_page("portal", animate=False)
        labels = {
            "Alarms  \u2192": "alarms",
            "Timers  \u2192": "timers",
            "Focus  \u2192": "focus",
            "Weather  \u2192": "weather",
            "Open World Clock  \u2192": "world",
            "Open Time Capsule  \u2192": "capsules",
            "Open Studio  \u2192": "studio",
        }
        buttons = {b.text(): b for b in win.portal_page.findChildren(QPushButton)}
        for text, destination in labels.items():
            with self.subTest(text=text):
                self.assertIn(text, buttons)
                buttons[text].click()
                self.assertEqual(win.current_page_key, destination)
                win.set_page("portal", animate=False)


# ============================================================================
# 02 - Advanced World Clock
# ============================================================================
class WorldTests(GuiTestCase):
    def test_watchlist_cards_map_and_offline_search(self) -> None:
        win = self.win
        page = win.world_page
        win.set_page("world", animate=False)
        self._pump()
        self.assertEqual(page.city_ids(), ["redmond", "new_york", "london", "tokyo"])
        self.assertEqual(len(page._cards), 4)
        self.assertEqual([c.city.id for c in page._cards], page.city_ids())
        self.assertIsNone(page._local_card.city)
        self.assertEqual(page._local_card.name_label.text(), "Local time")
        self.assertEqual(page.count_label.text(), "4 / 12 cities \u00b7 + local")
        self.assertEqual([pin[2] for pin in page.map._pins], ["Redmond", "New York", "London", "Tokyo"])
        self.assertEqual(win.storage.get("world_cities"), page.city_ids())

        # Empty search hint, live match list, no-match hint, and clear.
        self.assertEqual(page.search_hint.text(), "Type to explore the atlas.")
        page.search_input.setText("osaka")
        self._pump()
        self.assertEqual(page.results.count(), 1)
        self.assertEqual(page.results.item(0).text(), "Osaka \u00b7 Japan   (Asia/Tokyo)")
        self.assertEqual(page.results.currentRow(), 0)
        self.assertEqual(page.search_hint.text(), "1 match. Double-click or press Add.")
        page.search_input.setText("new")
        self._pump()
        self.assertGreaterEqual(page.results.count(), 1)
        n = page.results.count()
        self.assertEqual(page.search_hint.text(), f"{n} matches. Double-click or press Add.")
        page.search_input.setText("zzzznowhere")
        self._pump()
        self.assertEqual(page.results.count(), 0)
        self.assertEqual(page.search_hint.text(), "No city matches \u201czzzznowhere\u201d. Try a nearby major city.")
        page.search_input.clear()
        self._pump()
        self.assertEqual(page.search_hint.text(), "Type to explore the atlas.")

    def test_add_remove_duplicate_capacity_and_persistence(self) -> None:
        win = self.win
        page = win.world_page
        win.set_page("world", animate=False)
        self._pump()
        # Empty selection cannot be added.
        self.assertFalse(page.add_selected())
        self.assertEqual(page.search_hint.text(), "Choose a city from the results first.")

        page.search_input.setText("paris")
        self._pump()
        page.add_selected()
        self.assertEqual(page.city_ids()[-1], "paris")
        self.assertEqual(len(page._cards), 5)
        self.assertEqual(page.search_hint.text(), "Paris added to your observatory.")
        self.assertEqual(win.toast.text(), "Paris added to World Clock")
        self.assertEqual(win.storage.get("world_cities")[-1], "paris")
        self.assertIn("Paris", [pin[2] for pin in page.map._pins])

        # Duplicate is rejected with guidance, no new card and no extra toast.
        win.toast.setText("unchanged")
        self.assertFalse(page.add_selected())
        self.assertEqual(page.search_hint.text(), "Paris is already on your watchlist.")
        self.assertEqual(win.toast.text(), "unchanged")
        self.assertEqual(page.city_ids().count("paris"), 1)

        # Removing through the card's remove button updates data, map and toast.
        card = next(c for c in page._cards if c.city.id == "paris")
        card.remove_button.click()
        self._pump()
        self.assertNotIn("paris", page.city_ids())
        self.assertEqual(len(page._cards), 4)
        self.assertEqual(win.toast.text(), "Paris removed from World Clock")
        self.assertFalse(page.remove_city("paris"))

        # Fill the remaining eight slots to the twelve-city cap.
        existing = set(page.city_ids())
        added = 0
        for city in ts.CITIES:
            if len(page.city_ids()) >= 12:
                break
            if city.id in existing:
                continue
            ok, msg = win.add_world_city(city.id)
            self.assertTrue(ok, msg)
            added += 1
        self.assertEqual(added, 8)
        self.assertEqual(len(page.city_ids()), 12)
        self.assertEqual(len(page._cards), 12)
        self.assertEqual(page.count_label.text(), "12 / 12 cities \u00b7 + local")
        extra = next(c for c in ts.CITIES if c.id not in page.city_ids())
        ok, message = win.add_world_city(extra.id)
        self.assertFalse(ok)
        self.assertEqual(message, "World Clock holds up to 12 cities. Remove one to make room.")
        self.assertEqual(len(page.city_ids()), 12)
        # An unknown atlas id is rejected by the controller.
        self.assertEqual(win.add_world_city("atlantis"), (False, "That city is not in the offline atlas."))

        # The watchlist survives a fresh window on the same isolated profile.
        saved = page.city_ids()
        self.assertEqual(win.set_page("world", animate=False), True)
        self._pump()
        restored = self._reload(start_page=None)
        self.assertEqual(restored.current_page_key, "world")
        self.assertEqual(restored.world_page.city_ids(), saved)
        self.assertEqual(len(restored.world_page._cards), 12)

    def test_time_lens_and_live_daylight_preview(self) -> None:
        win = self.win
        page = win.world_page
        win.set_page("world", animate=False)
        self.assertFalse(page.live_button.isEnabled())
        self.assertEqual(page.lens_value.text(), "Now")
        self.assertEqual(page.lens_badge.text(), "LIVE")

        page.lens_slider.setValue(90)
        self._pump()
        self.assertEqual(page.lens_slider.value(), 90)
        self.assertEqual(page.lens_value.text(), "+1h 30m")
        self.assertEqual(page.lens_badge.text(), "PREVIEW +1H 30M")
        self.assertTrue(page.live_button.isEnabled())
        when = datetime(2026, 1, 15, 12, 0, tzinfo=timezone.utc)
        page._last_second = -1
        page.on_tick(when, 0.0)
        london = next(c for c in page._cards if c.city.id == "london")
        tokyo = next(c for c in page._cards if c.city.id == "tokyo")
        self.assertEqual(london.time_label.text(), "13:30")
        self.assertEqual(tokyo.time_label.text(), "22:30")

        page.lens_slider.setValue(-90)
        self._pump()
        self.assertEqual(page.lens_value.text(), "\u22121h 30m")
        self.assertEqual(page.lens_badge.text(), "PREVIEW \u22121H 30M")
        page._last_second = -1
        page.on_tick(when, 0.0)
        self.assertEqual(next(c for c in page._cards if c.city.id == "london").time_label.text(), "10:30")
        self.assertEqual(next(c for c in page._cards if c.city.id == "tokyo").time_label.text(), "19:30")

        page.live_button.click()
        self._pump()
        self.assertEqual(page.lens_slider.value(), 0)
        self.assertEqual(page.lens_value.text(), "Now")
        self.assertEqual(page.lens_badge.text(), "LIVE")
        self.assertFalse(page.live_button.isEnabled())
        self.assertEqual(page._lens_minutes, 0)

    def test_world_add_and_remove_refresh_portal_at_same_second(self) -> None:
        win = self.win
        portal = win.portal_page
        win.set_page("portal", animate=False)
        self._tick()
        self.assertEqual(portal.shortcut_values["world"].text(), "4 cities on watch")
        rendered_second = portal._last_stat_second
        ok, _ = win.add_world_city("paris")
        self.assertTrue(ok)
        self._tick()
        self.assertEqual(self.alarm_now[0].second, rendered_second)
        self.assertEqual(portal.shortcut_values["world"].text(), "5 cities on watch")
        self.assertTrue(win.world_page.remove_city("redmond"))
        self._tick()
        self.assertEqual(portal.shortcut_values["world"].text(), "4 cities on watch")
        self.assertTrue(portal.shortcut_details["world"].text().startswith("New York:"))
        # Removing directly through the page must invalidate the portal as well.
        self.assertTrue(win.world_page.remove_city("new_york"))
        self._tick()
        self.assertEqual(portal.shortcut_values["world"].text(), "3 cities on watch")
        self.assertTrue(portal.shortcut_details["world"].text().startswith("London:"))

    def test_map_label_layout_avoids_collisions_for_dense_watchlists(self) -> None:
        win = self.win
        # Six cities around Europe plus two around Japan make both clusters
        # tighter than the static labels that used to overprint each other.
        for city_id in ("paris", "berlin", "madrid", "rome", "amsterdam", "brussels", "seoul", "osaka"):
            ok, message = win.add_world_city(city_id)
            self.assertTrue(ok, message)
        self.assertEqual(len(win.world_page.city_ids()), 12)
        win.set_page("world", animate=False)
        self._pump()
        world_map = win.world_page.map
        w, h = float(world_map.width()), float(world_map.height())
        self.assertGreater(w, 500.0)
        rects = world_map._label_rects(w, h)
        self.assertEqual(len(rects), 12)
        for city_name, rect in zip([pin[2] for pin in world_map._pins], rects):
            self.assertGreaterEqual(rect.left(), 6.0, city_name)
            self.assertLessEqual(rect.right(), w - 6.0, city_name)
            self.assertGreaterEqual(rect.top(), 4.0, city_name)
            self.assertLessEqual(rect.bottom(), h - 4.0, city_name)
        for i, first in enumerate(rects):
            for j in range(i):
                hit = first.adjusted(-4.0, -3.0, 4.0, 3.0).intersected(rects[j])
                self.assertTrue(
                    hit.isEmpty(),
                    msg=f"{world_map._pins[i][2]} overlaps {world_map._pins[j][2]} by {hit.width():.1f}x{hit.height():.1f}",
                )
        # The painted map consumes the same non-overlapping layout at this size.
        world_map.grab()
        self.assertEqual(len(world_map._label_rects(w, h)), 12)


# ============================================================================
# 03 - Advanced Alarm System
# ============================================================================
class AlarmTests(GuiTestCase):
    def test_composer_repeat_modes_validation_preview_and_save(self) -> None:
        win = self.win
        page = win.alarms_page
        win.set_page("alarms", animate=False)
        self._pump()
        self.assertEqual(page.next_time.text(), "\u2014")
        self.assertEqual(page.next_title.text(), "No alarm scheduled")
        self.assertEqual(page.next_detail.text(), "Set your first alarm below and CHRONOS will keep watch.")
        self.assertEqual(page.count_pill.text(), "0 alarms \u00b7 0 on")
        self.assertEqual(page.time_edit.time(), __import__("PySide6.QtCore", fromlist=["QTime"]).QTime(7, 30))
        self.assertEqual(page.label_edit.text(), "")
        self.assertEqual(page.sound_combo.currentText(), "Chimes")
        self.assertEqual(page.snooze_combo.currentData(), 10)
        self.assertFalse(page.repeat_switch.isChecked())
        self.assertEqual(page.selected_days(), [])
        self.assertFalse(page.day_buttons[0].isEnabled())
        self.assertFalse(page._quick_weekdays.isEnabled())
        self.assertEqual((page.mode_pill.text(), page.save_button.text(), page.cancel_button.text()), ("NEW", "Set alarm", "Clear"))
        self.assertFalse(page.form_error.isVisible())

        # Turning Repeat on starts with Mon-Fri; quick presets retarget cleanly.
        page.repeat_switch.click()
        self._pump()
        self.assertEqual(page.selected_days(), [0, 1, 2, 3, 4])
        self.assertTrue(page.day_buttons[6].isEnabled())
        self.assertTrue(page._quick_weekends.isEnabled())
        page._quick_weekends.click()
        self.assertEqual(page.selected_days(), [5, 6])
        page._quick_weekdays.click()
        self.assertEqual(page.selected_days(), [0, 1, 2, 3, 4])
        page._quick_every.click()
        self.assertEqual(page.selected_days(), [0, 1, 2, 3, 4, 5, 6])
        for button in page.day_buttons.values():
            button.click()
        self.assertEqual(page.selected_days(), [])
        self.assertFalse(page.save_alarm())
        self.assertTrue(page.form_error.isVisible())
        self.assertEqual(page.form_error.text(), "Pick at least one day, or switch Repeat off.")
        self.assertEqual(win.alarms.alarms, [])

        # Sound preview plays the mapped asset immediately.
        page.sound_combo.setCurrentText("Sunrise")
        page.preview_button.click()
        self.assertEqual(win.sound.chime_history[-1], "alarm_sunrise.wav")
        self.assertEqual(win.toast.text(), "Previewing Sunrise")

        # A valid repeating weekend alarm saves, resets the composer and updates the row.
        from PySide6.QtCore import QTime
        page.time_edit.setTime(QTime(6, 45))
        page.label_edit.setText("Sunrise run")
        page.snooze_combo.setCurrentIndex(page.snooze_combo.findData(15))
        page._quick_weekends.click()
        self.assertTrue(page.save_alarm())
        self._pump()
        self.assertEqual(len(win.alarms.alarms), 1)
        alarm = win.alarms.alarms[0]
        self.assertEqual((alarm.hour, alarm.minute, alarm.label), (6, 45, "Sunrise run"))
        self.assertEqual((alarm.sound, alarm.snooze_minutes), ("Sunrise", 15))
        self.assertTrue(alarm.repeat)
        self.assertEqual(alarm.repeat_days, [5, 6])
        self.assertEqual(alarm.repeat_text(), "Weekends")
        self.assertEqual(win.toast.text(), "Alarm set for 6:45 AM")
        self.assertEqual(page.mode_pill.text(), "NEW")
        self.assertEqual(page.time_edit.time(), QTime(7, 30))
        self.assertEqual(page.label_edit.text(), "")
        self.assertEqual(page.sound_combo.currentText(), "Chimes")
        self.assertEqual(page.snooze_combo.currentData(), 10)
        self.assertFalse(page.repeat_switch.isChecked())
        self.assertEqual(page.selected_days(), [])
        self.assertFalse(page.form_error.isVisible())
        self.assertEqual(page.count_pill.text(), "1 alarm \u00b7 1 on")
        self.assertEqual(page.next_time.text(), "6:45 AM")
        self.assertEqual(page.next_title.text(), "Sunrise run")
        self.assertIn("Weekends \u00b7 Sunrise \u00b7", page.next_detail.text())
        self.assertIn("Snooze 15 min", page.next_detail.text())
        self.assertIn(alarm.id, page._rows)
        row = page._rows[alarm.id]
        self.assertEqual(row.time_label.text(), "6:45 AM")
        self.assertEqual(row.title_label.text(), "Sunrise run")
        self.assertIn("Weekends", row.repeat_label.text())
        self.assertEqual(row.status_label.text(), win.alarms.time_until_text(alarm))

    def test_edit_toggle_missing_snooze_delete_and_portal(self) -> None:
        win = self.win
        page = win.alarms_page
        alarm = win.alarms.add_alarm(7, 30, "Morning", sound="Chimes", snooze_minutes=10)
        win.on_alarms_changed()
        win.set_page("alarms", animate=False)
        self._pump()
        self.assertEqual(page.count_pill.text(), "1 alarm \u00b7 1 on")
        self.assertEqual(page.next_time.text(), "7:30 AM")
        self.assertEqual(page.next_title.text(), "Morning")
        self.assertIn("Once \u00b7 Chimes \u00b7", page.next_detail.text())
        self.assertIn("Snooze 10 min", page.next_detail.text())

        row = page._rows[alarm.id]
        row.edit_button.click()
        self._pump()
        self.assertEqual(page.mode_pill.text(), "EDITING")
        self.assertEqual(page.save_button.text(), "Save changes")
        self.assertEqual(page.cancel_button.text(), "Cancel edit")
        from PySide6.QtCore import QTime
        self.assertEqual(page.time_edit.time(), QTime(7, 30))
        self.assertEqual(page.label_edit.text(), "Morning")
        self.assertEqual(page.sound_combo.currentText(), "Chimes")
        self.assertEqual(page.snooze_combo.currentData(), 10)

        page.time_edit.setTime(QTime(8, 5))
        page.label_edit.setText("Morning revised")
        page.sound_combo.setCurrentText("Classic")
        page.snooze_combo.setCurrentIndex(page.snooze_combo.findData(20))
        page.save_button.click()
        self._pump()
        self.assertEqual(win.toast.text(), "Alarm \u201cMorning revised\u201d updated")
        updated = win.alarms.get(alarm.id)
        self.assertEqual((updated.hour, updated.minute, updated.label, updated.sound, updated.snooze_minutes), (8, 5, "Morning revised", "Classic", 20))
        self.assertEqual(page.mode_pill.text(), "NEW")
        self.assertEqual(page.save_button.text(), "Set alarm")
        self.assertEqual(page.next_time.text(), "8:05 AM")
        self.assertEqual(page.next_title.text(), "Morning revised")

        # Toggle off through the row switch: no next alarm, portal updates.
        row = page._rows[alarm.id]
        row.enabled_switch.click()
        self._pump()
        self.assertFalse(win.alarms.get(alarm.id).enabled)
        self.assertEqual(win.toast.text(), "\u201cMorning revised\u201d turned off")
        self.assertEqual(page.count_pill.text(), "1 alarm \u00b7 0 on")
        self.assertEqual(page.next_time.text(), "\u2014")
        self.assertEqual(page.next_title.text(), "No alarm scheduled")
        page._rows[alarm.id].enabled_switch.click()
        self._pump()
        self.assertTrue(win.alarms.get(alarm.id).enabled)
        self.assertEqual(page.count_pill.text(), "1 alarm \u00b7 1 on")

        # Editing surfaces a custom snooze choice absent from the standard combo.
        win.alarms.update_alarm(alarm.id, snooze_minutes=17)
        win.on_alarms_changed()
        self.assertEqual(page.snooze_combo.findData(17), -1)
        self.assertTrue(page.edit_alarm(alarm.id))
        self.assertGreaterEqual(page.snooze_combo.findData(17), 0)
        self.assertEqual(page.snooze_combo.currentData(), 17)
        page.cancel_button.click()
        self._pump()
        self.assertEqual(page.mode_pill.text(), "NEW")
        self.assertEqual(page.snooze_combo.currentData(), 10)

        # Delete row removes it from service, page and portal-facing summary.
        page._rows[alarm.id].delete_button.click()
        self._pump()
        self.assertIsNone(win.alarms.get(alarm.id))
        self.assertEqual(win.toast.text(), "Alarm \u201cMorning revised\u201d deleted")
        self.assertEqual(page.count_pill.text(), "0 alarms \u00b7 0 on")
        self.assertEqual(page.next_time.text(), "\u2014")
        self.assertNotIn(alarm.id, page._rows)
        self.assertFalse(page.delete_alarm(alarm.id))

    def test_alarm_rings_snoozes_and_dismisses_while_open(self) -> None:
        tz = self.base.tzinfo
        self.alarm_now[0] = datetime(2026, 1, 15, 7, 29, 50, tzinfo=tz)
        self.today[0] = self.alarm_now[0].date()
        win = self.win
        alarm = win.alarms.add_alarm(7, 30, "Wake up", sound="Sunrise", snooze_minutes=5)
        win.on_alarms_changed()
        win.set_page("alarms", animate=False)
        self._pump()
        self.assertEqual(win._current_alert, None)
        self.assertFalse(win.overlay.isVisible())

        self._advance(5)
        self._tick()
        self.assertIsNone(win._current_alert)  # 07:29:55 - still five seconds early
        self._advance(5)
        self._tick()
        self.assertEqual(win._current_alert, ("alarm", alarm.id))
        self.assertTrue(win.overlay.isVisible())
        self.assertEqual(win.overlay.mode, "alarm")
        self.assertEqual(win.overlay.title.text(), "Wake up")
        self.assertEqual(win.overlay.time_label.text(), "7:30")
        self.assertEqual(win.overlay.kicker.text(), "A L A R M   \u00b7   R I N G I N G")
        self.assertEqual(win.overlay.detail.text(), "Sunrise \u00b7 One-time alarm")
        self.assertEqual(win.overlay.primary.text(), "Snooze 5 min")
        self.assertEqual(win.overlay.secondary.text(), "Dismiss alarm")
        self.assertEqual(win.sound.current_alert, "alarm_sunrise.wav")
        self.assertTrue(win.sound.alert_loop)
        self.assertIn(("alarm_sunrise.wav", True), win.sound.alert_history)
        # Tick again while ringing: the same alarm is not queued twice.
        self._tick()
        self.assertEqual(win._pending_alarms, [])

        # Snooze stops the sound and schedules a fresh five-minute countdown.
        win.overlay.primary.click()
        self._pump()
        self.assertIsNone(win._current_alert)
        self.assertFalse(win.overlay.isVisible())
        self.assertIsNone(win.sound.current_alert)
        self.assertEqual(win.sound.alert_loop, False)
        not_ringing = win.alarms.get(alarm.id)
        self.assertTrue(not_ringing.enabled)
        self.assertIsNotNone(not_ringing.snooze_until)
        self.assertEqual(not_ringing.next_fire, self.alarm_now[0] + timedelta(minutes=5))

        self._advance(299)
        self._tick()
        self.assertIsNone(win._current_alert)
        self._advance(1)
        self._tick()
        self.assertEqual(win._current_alert, ("alarm", alarm.id))
        self.assertTrue(win.overlay.isVisible())
        self.assertEqual(len(win.sound.alert_history), 2)

        # Dismissing silences and acknowledges the alarm.
        win.overlay.secondary.click()
        self._pump()
        self.assertIsNone(win._current_alert)
        self.assertFalse(win.overlay.isVisible())
        self.assertIsNone(win.sound.current_alert)
        self.assertNotIn(alarm.id, win.alarms.ringing)
        self.assertFalse(win.alarms.get(alarm.id).enabled)
        self._advance(600)
        self._tick()
        self.assertIsNone(win._current_alert)


# ============================================================================
# 04 - Multiple Timers
# ============================================================================
class TimerTests(GuiTestCase):
    def _open(self):
        page = self.win.timers_page
        self.win.set_page("timers", animate=False)
        self._pump()
        return page

    def test_deck_composer_add_pause_resume_edit_delete_and_reload(self) -> None:
        win = self.win
        page = self._open()
        self.assertEqual(len(win.timers.timers), 4)
        self.assertEqual([t.name for t in win.timers.timers], ["1 min", "3 min", "5 min", "10 min"])
        self.assertEqual(page.deck_count.text(), "4 timers \u00b7 0 running")
        self.assertEqual(set(page._cards), {t.id for t in win.timers.timers})
        self.assertEqual((page.name_edit.text(), page.hours_spin.value(), page.minutes_spin.value(), page.seconds_spin.value()), ("", 0, 5, 0))
        self.assertEqual(page.save_button.text(), "Add && start")
        self.assertEqual(page.mode_pill.text(), "NEW")
        self.assertFalse(page.cancel_edit_button.isVisible())

        # Zero-length timer is refused with an inline message and no new card.
        page.set_duration(0, 0, 0)
        page.name_edit.setText("Zero")
        page.save_button.click()
        self._pump()
        self.assertEqual(page.form_error.text(), "A timer must be at least 1 second long")
        self.assertEqual(len(win.timers.timers), 4)
        self.assertEqual(len(page._cards), 4)

        # Add paused.
        page.name_edit.setText("Tea")
        page.set_duration(0, 2, 30)
        page.add_paused_button.click()
        self._pump()
        tea = next(t for t in win.timers.timers if t.name == "Tea")
        self.assertEqual((tea.state, tea.total_seconds, tea.remaining_ms), (PAUSED, 150, 150000))
        self.assertEqual(win.toast.text(), "\u201cTea\u201d added to the deck")
        self.assertEqual(page.deck_count.text(), "5 timers \u00b7 0 running")
        self.assertEqual((page.name_edit.text(), page.hours_spin.value(), page.minutes_spin.value(), page.seconds_spin.value()), ("", 0, 5, 0))
        self.assertEqual(page.form_error.text(), "")
        self.assertIn(tea.id, page._cards)
        self.assertEqual(page._cards[tea.id].state_label.text(), "Paused")

        # Add & start.
        page.name_edit.setText("Bake")
        page.set_duration(0, 15, 0)
        page.save_button.click()
        self._pump()
        bake = next(t for t in win.timers.timers if t.name == "Bake")
        self.assertEqual(bake.state, RUNNING)
        self.assertEqual(win.toast.text(), "\u201cBake\u201d started")
        self.assertEqual(page.deck_count.text(), "6 timers \u00b7 1 running")
        card = page._cards[bake.id]
        self.assertEqual(card.dial.time_label.text(), "00:15:00")
        self.assertEqual(card.state_label.text(), "Running")
        self.assertEqual(card.start_button.text(), "Pause")
        self.assertTrue(card.reset_button.isEnabled())
        self.assertEqual(card.detail_label.text(), "00:15:00 countdown \u00b7 in progress")

        # Pause, wait, resume, and observe the dial tick in the background.
        card.start_button.click()
        self._pump()
        self.assertEqual(bake.state, PAUSED)
        self.assertEqual(win.toast.text(), "\u201cBake\u201d paused")
        card = page._cards[bake.id]
        self.assertEqual(card.start_button.text(), "Resume")
        self.assertEqual(card.state_label.text(), "Paused")
        self.assertEqual(card.detail_label.text(), "00:15:00 countdown \u00b7 frozen, resume when ready")
        self._advance(30)
        self._tick()
        self.assertEqual(bake.remaining_ms, 900000)
        card.start_button.click()
        self._pump()
        self.assertEqual(bake.state, RUNNING)
        self.assertEqual(win.toast.text(), "\u201cBake\u201d running")
        self._advance(3)
        self._tick()
        self.assertEqual(bake.remaining_ms, 897000)
        card = page._cards[bake.id]
        self.assertEqual(card.dial.time_label.text(), "00:14:57")
        self.assertEqual(page.deck_count.text(), "6 timers \u00b7 1 running")

        # Reset returns to full duration and idle.
        card.reset_button.click()
        self._pump()
        self.assertEqual((bake.state, bake.remaining_ms), (IDLE, 900000))
        card = page._cards[bake.id]
        self.assertEqual(card.start_button.text(), "Start")
        self.assertFalse(card.reset_button.isEnabled())
        self.assertEqual(card.state_label.text(), "Ready")
        self.assertIn("ready when you are", card.detail_label.text())

        # Edit loads the timer into the composer; zero duration stays in edit mode.
        card.edit_button.click()
        self._pump()
        self.assertEqual(page.mode_pill.text(), "EDITING")
        self.assertEqual(page.save_button.text(), "Save changes")
        self.assertFalse(page.add_paused_button.isEnabled())
        self.assertTrue(page.cancel_edit_button.isVisible())
        self.assertEqual((page.name_edit.text(), page.hours_spin.value(), page.minutes_spin.value(), page.seconds_spin.value()), ("Bake", 0, 15, 0))
        page.set_duration(0, 0, 0)
        page.save_button.click()
        self._pump()
        self.assertEqual(page.form_error.text(), "A timer must be at least 1 second long")
        self.assertEqual(page.mode_pill.text(), "EDITING")
        self.assertEqual((bake.name, bake.total_seconds), ("Bake", 900))
        page.cancel_edit_button.click()
        self._pump()
        self.assertEqual(page.mode_pill.text(), "NEW")
        self.assertEqual(page.save_button.text(), "Add && start")
        self.assertFalse(page.cancel_edit_button.isVisible())

        # Valid edit saves and updates the card.
        page._cards[bake.id].edit_button.click()
        self._pump()
        page.name_edit.setText("Bake v2")
        page.set_duration(1, 2, 3)
        page.save_button.click()
        self._pump()
        self.assertEqual((bake.name, bake.total_seconds, bake.state), ("Bake v2", 3723, IDLE))
        self.assertEqual(win.toast.text(), "\u201cBake v2\u201d updated")
        self.assertEqual(page.mode_pill.text(), "NEW")
        self.assertNotIn(bake.id, {k for k, c in page._cards.items() if c.name_label.text() == "Bake"})
        self.assertEqual(page._cards[bake.id].name_label.text(), "Bake v2")
        self.assertEqual(page._cards[bake.id].dial.time_label.text(), "01:02:03")

        # Persistence: running timers come back idle with their id, name and full duration.
        win.timers.start(tea.id)
        self._tick()
        count_before = len(win.timers.timers)
        self.assertEqual(win.set_page("timers", animate=False), True)
        restored = self._reload(start_page=None)
        self.assertEqual(restored.current_page_key, "timers")
        self.assertEqual(len(restored.timers.timers), count_before)
        restored_tea = restored.timers.get(tea.id)
        restored_bake = restored.timers.get(bake.id)
        self.assertEqual((restored_tea.name, restored_tea.state, restored_tea.total_seconds), ("Tea", IDLE, 150))
        self.assertEqual((restored_bake.name, restored_bake.state, restored_bake.total_seconds), ("Bake v2", IDLE, 3723))
        self.assertIn(tea.id, restored.timers_page._cards)
        self.assertEqual(restored.timers_page.deck_count.text(), "6 timers \u00b7 0 running")

        # Delete removes the card and announces it.
        card = restored.timers_page._cards[bake.id]
        card.delete_button.click()
        self._pump()
        self.assertIsNone(restored.timers.get(bake.id))
        self.assertEqual(restored.toast.text(), "\u201cBake v2\u201d removed")
        self.assertNotIn(bake.id, restored.timers_page._cards)
        self.assertEqual(restored.timers_page.deck_count.text(), "5 timers \u00b7 0 running")
        self.assertFalse(restored.timers_page.delete_timer(bake.id))

    def test_finished_timer_alerts_restart_dismiss_and_queue(self) -> None:
        win = self.win
        page = self._open()
        short = win.timers.add_timer("Short", 30)
        win.timers.start(short.id)
        page.on_show()
        self._tick()
        self.assertIsNone(win._current_alert)
        self._advance(30)
        self._tick()

        self.assertEqual(short.state, FINISHED)
        self.assertEqual(win._current_alert, ("timer", short.id))
        self.assertTrue(win.overlay.isVisible())
        self.assertEqual(win.overlay.mode, "timer")
        self.assertEqual(win.overlay.title.text(), "Short")
        self.assertEqual(win.overlay.time_label.text(), "00:00")
        self.assertEqual(win.overlay.kicker.text(), "T I M E R   \u00b7   C O M P L E T E")
        self.assertEqual(win.overlay.detail.text(), "Your timer has finished. Start it again or dismiss this alert.")
        self.assertEqual(win.overlay.primary.text(), "Restart timer")
        self.assertEqual(win.overlay.secondary.text(), "Dismiss timer")
        self.assertEqual(win.sound.current_alert, "timer_bell.wav")
        self.assertTrue(win.sound.alert_loop)
        card = page._cards[short.id]
        self.assertEqual(card.state_label.text(), "Complete")
        self.assertEqual(card.start_button.text(), "Restart")
        self.assertEqual(card.detail_label.text(), "The timer reached zero. Restart it or reset the dial.")

        # Restart resets to full duration, runs again and silences the alert.
        win.overlay.primary.click()
        self._pump()
        self.assertIsNone(win._current_alert)
        self.assertFalse(win.overlay.isVisible())
        self.assertIsNone(win.sound.current_alert)
        self.assertEqual((short.state, short.remaining_ms), (RUNNING, 30000))
        self.assertEqual(page._cards[short.id].state_label.text(), "Running")
        self._tick()
        self.assertIsNone(win._current_alert)

        # Let it finish again and dismiss this time: returns idle, does not re-alert.
        self._advance(30)
        self._tick()
        self.assertEqual(win._current_alert, ("timer", short.id))
        win.overlay.secondary.click()
        self._pump()
        self.assertIsNone(win._current_alert)
        self.assertFalse(win.overlay.isVisible())
        self.assertEqual((short.state, short.remaining_ms), (IDLE, 30000))
        self.assertEqual(page._cards[short.id].start_button.text(), "Start")
        self._tick()
        self.assertIsNone(win._current_alert)
        self.assertNotIn(short.id, win._handled_finished_timers)

        # Queued completions: finishing two timers in one tick surfaces both,
        # the second only after the first has been handled. An hour-plus timer
        # shows HH:MM:SS on the alert.
        first = win.timers.add_timer("Alpha", 10)
        second = win.timers.add_timer("Long", 3600)
        win.timers.start(first.id)
        win.timers.start(second.id)
        page.refresh_cards()
        self._advance(3600)
        self._tick()
        self.assertEqual(win._current_alert, ("timer", first.id))
        self.assertEqual(win.overlay.time_label.text(), "00:00")
        self.assertEqual(set(win._pending_timers), {second.id})
        win.overlay.secondary.click()
        self._pump()
        self.assertEqual(win._current_alert, ("timer", second.id))
        self.assertTrue(win.overlay.isVisible())
        self.assertEqual(win.overlay.title.text(), "Long")
        self.assertEqual(win.overlay.time_label.text(), "00:00:00")
        self.assertEqual(win._pending_timers, [])
        win.overlay.secondary.click()
        self._pump()
        self.assertIsNone(win._current_alert)
        self.assertFalse(win.overlay.isVisible())
        self.assertEqual((first.state, second.state), (IDLE, IDLE))
        self._tick()
        self.assertIsNone(win._current_alert)


# ============================================================================
# 05 - Professional Stopwatch
# ============================================================================
class StopwatchTests(GuiTestCase):
    def _labels(self, widget):
        from PySide6.QtWidgets import QLabel
        return [lab.text() for lab in widget.findChildren(QLabel)]

    def test_start_laps_stats_pause_reset_and_shortcuts(self) -> None:
        win = self.win
        page = win.stopwatch_page
        win.set_page("stopwatch", animate=False)
        self._pump()
        self.assertEqual(page.dial.time_label.text(), "00:00:00.00")
        self.assertEqual(page.status_label.text(), "Ready when you are.")
        self.assertEqual((page.start_button.text(), page.lap_button.isEnabled(), page.reset_button.isEnabled()), ("Start", False, False))
        self.assertEqual((page.best_value.text(), page.avg_value.text(), page.worst_value.text()), ("\u2014", "\u2014", "\u2014"))
        self.assertEqual(page.lap_count_pill.text(), "0 laps")
        self.assertEqual(page.lap_title.text(), "Every split tells a story.")
        self.assertEqual(page._shortcut_space.key().toString(), "Space")
        self.assertEqual(page._shortcut_l.key().toString(), "L")
        self.assertEqual(page._shortcut_r.key().toString(), "R")

        # L before start is harmless and explains what to do.
        page._shortcut_l.activated.emit()
        self._pump()
        self.assertEqual(win.toast.text(), "Start the stopwatch before recording a lap.")
        self.assertEqual(win.stopwatch.laps, [])

        # Start via Space shortcut.
        page._shortcut_space.activated.emit()
        self._pump()
        self.assertTrue(win.stopwatch.running)
        self.assertEqual(win.toast.text(), "Stopwatch running")
        self.assertEqual(page.start_button.text(), "Pause")
        self.assertTrue(page.lap_button.isEnabled())
        self.assertTrue(page.reset_button.isEnabled())
        self.assertEqual(page.status_label.text(), "Chronometer running \u2014 capture a lap whenever you're ready.")

        # Dial ticks from the injected clock.
        self._advance(2.5)
        self._tick()
        self.assertAlmostEqual(win.stopwatch.elapsed(), 2.5, places=6)
        self.assertEqual(page.dial.time_label.text(), "00:00:02.50")
        self.assertTrue(page.dial._running)
        page.lap_button.click()
        self._pump()
        self.assertEqual(page.lap_count_pill.text(), "1 lap")
        self.assertEqual(page.best_value.text(), "\u2014")
        self.assertEqual(page.avg_value.text(), "\u2014")
        self.assertEqual(page.worst_value.text(), "\u2014")
        self.assertEqual(page.lap_title.text(), "1 split recorded. Best pace highlighted.")
        self.assertEqual(len(page._lap_rows), 1)
        self.assertEqual(self._labels(page._lap_rows[0]), ["#01", "00:00:02.50", "00:00:02.50"])

        # Second lap -> fastest/slowest/average become meaningful.
        self._advance(1.25)
        self._tick()
        page.lap_button.click()
        self._pump()
        self.assertEqual(page.lap_count_pill.text(), "2 laps")
        self.assertEqual(page.best_value.text(), "00:00:01.25")
        self.assertEqual(page.avg_value.text(), "00:00:01.87")
        self.assertEqual(page.worst_value.text(), "00:00:02.50")
        self.assertEqual(page.lap_title.text(), "2 splits recorded. Best pace highlighted.")
        newest, oldest = page._lap_rows
        self.assertEqual(self._labels(newest), ["#02", "00:00:01.25", "BEST", "00:00:03.75"])
        self.assertEqual(self._labels(oldest), ["#01", "00:00:02.50", "SLOW", "00:00:02.50"])

        # Third lap (0.25 s) becomes the new best; average is 4/3 seconds.
        self._advance(0.25)
        self._tick()
        page._shortcut_l.activated.emit()
        self._pump()
        self.assertEqual(page.lap_count_pill.text(), "3 laps")
        self.assertEqual(page.best_value.text(), format_elapsed(0.25))
        self.assertEqual(page.avg_value.text(), format_elapsed(4.0 / 3.0))
        self.assertEqual(page.worst_value.text(), format_elapsed(2.5))
        self.assertEqual(page.lap_title.text(), "3 splits recorded. Best pace highlighted.")
        self.assertEqual(self._labels(page._lap_rows[0]), ["#03", "00:00:00.25", "BEST", "00:00:04.00"])
        self.assertNotIn("SLOW", self._labels(page._lap_rows[0]))
        self.assertEqual(len(page._lap_rows), 3)

        # Pause freezes elapsed time and disables lap.
        page.start_button.click()
        self._pump()
        self.assertFalse(win.stopwatch.running)
        self.assertEqual(win.toast.text(), "Stopwatch paused")
        self.assertEqual(page.start_button.text(), "Resume")
        self.assertFalse(page.lap_button.isEnabled())
        self.assertTrue(page.reset_button.isEnabled())
        self.assertEqual(page.status_label.text(), "Paused \u2014 resume when you're ready.")
        frozen = win.stopwatch.elapsed()
        self._advance(10)
        self._tick()
        self.assertAlmostEqual(win.stopwatch.elapsed(), frozen, places=6)
        self.assertFalse(page.dial._running)

        # Resume via Space, then reset via R shortcut.
        page._shortcut_space.activated.emit()
        self._pump()
        self.assertTrue(win.stopwatch.running)
        self.assertEqual(win.toast.text(), "Stopwatch running")
        self.assertEqual(page.start_button.text(), "Pause")
        page._shortcut_r.activated.emit()
        self._pump()
        self.assertFalse(win.stopwatch.running)
        self.assertEqual(win.stopwatch.laps, [])
        self.assertAlmostEqual(win.stopwatch.elapsed(), 0.0, places=6)
        self.assertEqual(page.dial.time_label.text(), "00:00:00.00")
        self.assertEqual(page.status_label.text(), "Ready when you are.")
        self.assertEqual((page.start_button.text(), page.lap_button.isEnabled(), page.reset_button.isEnabled()), ("Start", False, False))
        self.assertEqual((page.best_value.text(), page.avg_value.text(), page.worst_value.text()), ("\u2014", "\u2014", "\u2014"))
        self.assertEqual(page.lap_count_pill.text(), "0 laps")
        self.assertEqual(page.lap_title.text(), "Every split tells a story.")
        self.assertEqual(page._lap_rows, [])
        self.assertAlmostEqual(page.dial._elapsed, 0.0, places=6)
        self.assertFalse(page.dial._running)


# ============================================================================
# 06 - Smart Focus Sessions
# ============================================================================
class FocusTests(GuiTestCase):
    def setUp(self) -> None:
        super().setUp()
        # Keep the fake calendar day stable even when a scenario advances the
        # session clock by several hours near midnight.
        self.focus_day = self.today[0]

    def _advance(self, seconds: float) -> None:
        super()._advance(seconds)
        self.today[0] = self.focus_day

    def _open(self):
        win = self.win
        page = win.focus_page
        win.set_page("focus", animate=False)
        self._pump()
        return win, page

    def test_defaults_duration_controls_intention_ambient_and_reload(self) -> None:
        win, page = self._open()
        fs = win.focus
        self.assertEqual(fs.settings["focus_minutes"], 30)
        self.assertEqual(fs.settings["short_break_minutes"], 5)
        self.assertEqual(fs.settings["long_break_minutes"], 15)
        self.assertEqual(fs.settings["periods_before_long_break"], 4)
        self.assertEqual(fs.settings["daily_goal_minutes"], 60)
        self.assertFalse(fs.settings["skip_breaks"])
        self.assertEqual(fs.settings["ambient_sound"], "None")

        # Duration control: 30-240 in five-minute steps with quick chips.
        self.assertEqual((page.focus_minutes_spin.minimum(), page.focus_minutes_spin.maximum()), (30, 240))
        self.assertEqual(page.focus_minutes_spin.singleStep(), 5)
        self.assertEqual(page.focus_minutes_spin.suffix(), " min")
        self.assertEqual(page.focus_minutes_spin.value(), 30)
        self.assertEqual(list(page._duration_buttons), [30, 45, 60, 90])
        self.assertEqual([m for m, b in page._duration_buttons.items() if b.isChecked()], [30])
        self.assertEqual(page.ambient_combo.currentText(), "None")
        self.assertEqual([page.ambient_combo.itemText(i) for i in range(page.ambient_combo.count())],
                         ["None", "Soft rain", "Brown noise"])
        self.assertFalse(page.skip_switch.isChecked())

        # Ready dial and the default rule disclosure.
        self.assertEqual((page.dial.phase_label.text(), page.dial.time_label.text(), page.dial.sub_label.text()),
                         ("READY", "30:00", "minutes, yours"))
        self.assertEqual((page.dial.progress, page.dial.phase, page.dial.paused), (0.0, None, False))
        self.assertEqual(
            page.rule_note.text(),
            "When 30 minutes finish, a 5-minute short break begins automatically. "
            "After 4 focus periods, a 15-minute long break follows.",
        )
        self.assertTrue(page.start_button.isEnabled())
        self.assertEqual(page.start_button.text(), "Start focus")
        self.assertFalse(page.pause_button.isEnabled())
        self.assertEqual(page.pause_button.text(), "Pause")
        self.assertFalse(page.skip_button.isEnabled())
        self.assertFalse(page.end_button.isEnabled())
        self.assertEqual((page.today_value.text(), page.today_pill.text()), ("0", "TODAY"))
        self.assertEqual(page.yesterday_label.text(), "Yesterday 0 min  \u00b7  0-day streak")
        self.assertEqual(page.goal_caption.text(), "0% of your 60-minute daily goal")
        self.assertEqual(page.goal_bar.value(), 0)
        if datetime.now().hour < 12:
            self.assertEqual(page.nudge_title.text(), "Start before the noise.")
        else:
            self.assertEqual(page.nudge_title.text(), "One small beginning.")

        # Quick chip 45 updates setting, dial and checked state.
        page._duration_buttons[45].click()
        self._pump()
        self.assertEqual(fs.settings["focus_minutes"], 45)
        self.assertEqual(page.focus_minutes_spin.value(), 45)
        self.assertEqual(page.dial.time_label.text(), "45:00")
        self.assertEqual([m for m, b in page._duration_buttons.items() if b.isChecked()], [45])
        self.assertEqual(page.rule_note.text(),
                         "When 45 minutes finish, a 5-minute short break begins automatically. "
                         "After 4 focus periods, a 15-minute long break follows.")
        self.assertEqual(win.storage.get("focus_settings")["focus_minutes"], 45)

        # Custom value via the spin box; values below 30 are clamped to 30.
        page.focus_minutes_spin.setValue(35)
        self._pump()
        self.assertEqual(fs.settings["focus_minutes"], 35)
        self.assertEqual(page.dial.time_label.text(), "35:00")
        self.assertEqual([m for m, b in page._duration_buttons.items() if b.isChecked()], [])
        self.assertIn("When 35 minutes finish", page.rule_note.text())
        page.focus_minutes_spin.setValue(10)
        self._pump()
        self.assertEqual(page.focus_minutes_spin.value(), 30)
        self.assertEqual(fs.settings["focus_minutes"], 30)
        self.assertEqual([m for m, b in page._duration_buttons.items() if b.isChecked()], [30])
        page.focus_minutes_spin.setValue(999)
        self._pump()
        self.assertEqual(page.focus_minutes_spin.value(), 240)
        self.assertEqual(fs.settings["focus_minutes"], 240)
        self.assertEqual(page.dial.time_label.text(), "4:00:00")

        # Back to the 60-minute chip, then save a persisted intention.
        page._duration_buttons[60].click()
        self._pump()
        self.assertEqual((fs.settings["focus_minutes"], page.dial.time_label.text()), (60, "1:00:00"))
        page.intention_edit.setText("Finish the observatory proposal")
        page.intention_edit.editingFinished.emit()
        self.assertEqual(win.storage.get("focus_intention"), "Finish the observatory proposal")

        # Ambient choice persists and does not start playing before a session.
        page.ambient_combo.setCurrentText("Soft rain")
        self._pump()
        self.assertEqual(fs.settings["ambient_sound"], "Soft rain")
        self.assertEqual(win.storage.get("focus_settings")["ambient_sound"], "Soft rain")
        self.assertIsNone(win.sound.current_ambient)
        self.assertEqual(win.sound.ambient_history, [])

        # Opting out of breaks is explicit and announced.
        page.skip_switch.click()
        self._pump()
        self.assertTrue(fs.settings["skip_breaks"])
        self.assertEqual(win.toast.text(), "Breaks will be skipped between periods.")
        self.assertEqual(
            page.rule_note.text(),
            "Skip breaks is on: each focus period rolls straight into the next, with no recovery break.",
        )
        page.skip_switch.click()
        self._pump()
        self.assertFalse(fs.settings["skip_breaks"])
        self.assertEqual(win.toast.text(), "Automatic recovery breaks are back on.")
        self.assertTrue(page.rule_note.text().startswith("When 60 minutes finish, a 5-minute short break"))

        # Everything survives a fresh window on the same isolated profile.
        self.assertEqual(win.set_page("focus", animate=False), True)
        restored = self._reload(start_page=None)
        self.assertEqual(restored.current_page_key, "focus")
        rp = restored.focus_page
        self.assertEqual(restored.focus.settings["focus_minutes"], 60)
        self.assertEqual(restored.focus.settings["ambient_sound"], "Soft rain")
        self.assertFalse(restored.focus.settings["skip_breaks"])
        self.assertEqual(rp.focus_minutes_spin.value(), 60)
        self.assertEqual(rp.dial.time_label.text(), "1:00:00")
        self.assertEqual(rp.ambient_combo.currentText(), "Soft rain")
        self.assertEqual(rp.intention_edit.text(), "Finish the observatory proposal")
        self.assertEqual([m for m, b in rp._duration_buttons.items() if b.isChecked()], [60])
        self.assertFalse(rp.skip_switch.isChecked())
        self.assertIsNone(restored.sound.current_ambient)

    def test_start_pause_resume_break_chime_skip_and_end_banking(self) -> None:
        win, page = self._open()
        fs = win.focus
        # Choose ambience before starting: it applies when the session begins.
        page.intention_edit.setText("Write the first draft")
        page.ambient_combo.setCurrentText("Soft rain")
        self._pump()
        self.assertIsNone(win.sound.current_ambient)

        page.start_button.click()
        self._pump()
        self.assertTrue(fs.active)
        self.assertEqual((fs.phase, fs.paused), (PHASE_FOCUS, False))
        self.assertAlmostEqual(fs.remaining_seconds(), 1800.0, places=6)
        self.assertEqual(win.toast.text(), "Focus period started \u2014 30 minutes of quiet momentum.")
        self.assertEqual(win.storage.get("focus_intention"), "Write the first draft")
        self.assertEqual(win.sound.current_ambient, "ambient_soft_rain.wav")
        self.assertEqual(win.sound.ambient_history, ["ambient_soft_rain.wav"])
        self.assertEqual(page.dial.phase_label.text(), "FOCUSING")
        self.assertEqual(page.dial.time_label.text(), "30:00")
        self.assertEqual(page.dial.sub_label.text(), "Uninterrupted focus")
        self.assertEqual((page.dial.phase, page.dial.paused), (PHASE_FOCUS, False))
        self.assertEqual(page.today_pill.text(), "TODAY \u00b7 IN SESSION")
        self.assertEqual(page.nudge_title.text(), "You're in the chamber.")
        self.assertEqual(
            page.rule_note.text(),
            "When 30 minutes finish, a 5-minute short break begins automatically. "
            "After 4 focus periods, a 15-minute long break follows. "
            "Changes to period length apply to your next session.",
        )
        self.assertFalse(page.start_button.isEnabled())
        self.assertEqual(page.start_button.text(), "Session active")
        self.assertTrue(page.pause_button.isEnabled())
        self.assertEqual(page.pause_button.text(), "Pause")
        self.assertFalse(page.skip_button.isEnabled())
        self.assertTrue(page.end_button.isEnabled())
        self.assertFalse(page.focus_minutes_spin.isEnabled())
        for button in page._duration_buttons.values():
            self.assertFalse(button.isEnabled())

        # Period length is locked while a session runs; trying explains why.
        page.focus_minutes_spin.setValue(60)
        self._pump()
        self.assertEqual(page.focus_minutes_spin.value(), 30)
        self.assertEqual(fs.settings["focus_minutes"], 30)
        self.assertEqual(win.toast.text(), "End the current session to change its length.")
        page._chip_clicked(45)
        self._pump()
        self.assertEqual(page.focus_minutes_spin.value(), 30)
        self.assertEqual(fs.settings["focus_minutes"], 30)
        self.assertEqual([m for m, b in page._duration_buttons.items() if b.isChecked()], [30])
        self.assertEqual(win.toast.text(), "End the current session to change its length.")

        # Five seconds of live ticking, and switching ambience mid-session applies live.
        self._advance(5)
        self._tick()
        self.assertEqual(page.dial.time_label.text(), "29:55")
        self.assertAlmostEqual(fs.remaining_seconds(), 1795.0, places=6)
        self.assertAlmostEqual(page.dial.progress, 5 / 1800, places=6)
        page.ambient_combo.setCurrentText("Brown noise")
        self._pump()
        self.assertEqual(fs.settings["ambient_sound"], "Brown noise")
        self.assertEqual(win.sound.current_ambient, "ambient_brown.wav")
        self.assertEqual(win.sound.ambient_history[-1], "ambient_brown.wav")
        self.assertEqual(page.dial.time_label.text(), "29:55")

        # Pause freezes countdown, dial, nudge and skip-break control.
        page.pause_button.click()
        self._pump()
        self.assertTrue(fs.paused)
        self.assertEqual(win.toast.text(), "Focus session paused.")
        self.assertEqual(page.dial.phase_label.text(), "PAUSED")
        self.assertEqual(page.dial.time_label.text(), "29:55")
        self.assertEqual(page.dial.sub_label.text(), "Frozen \u2014 resume soon")
        self.assertTrue(page.dial.paused)
        self.assertEqual(page.pause_button.text(), "Resume")
        self.assertFalse(page.skip_button.isEnabled())
        self.assertTrue(page.end_button.isEnabled())
        self.assertEqual(page.nudge_title.text(), "Your chamber is frozen.")
        self.assertEqual(win.sound.current_ambient, "ambient_brown.wav")
        self._advance(120)
        self._tick()
        self.assertAlmostEqual(fs.remaining_seconds(), 1795.0, places=6)
        self.assertEqual(page.dial.time_label.text(), "29:55")
        self.assertEqual(win.toast.text(), "Focus session paused.")
        self.assertFalse(page.skip_break())

        # Resume picks up exactly where the pause began.
        page.pause_button.click()
        self._pump()
        self.assertFalse(fs.paused)
        self.assertEqual(win.toast.text(), "Focus session resumed.")
        self.assertEqual(page.dial.phase_label.text(), "FOCUSING")
        self.assertEqual(page.pause_button.text(), "Pause")
        self.assertEqual(page.nudge_title.text(), "You're in the chamber.")
        self._advance(1795)
        self._tick()
        self.assertEqual(fs.phase, PHASE_SHORT_BREAK)
        self.assertFalse(fs.paused)
        self.assertEqual(fs.session_focus_completed, 1)
        self.assertEqual(fs.session_breaks_completed, 0)
        self.assertAlmostEqual(fs.remaining_seconds(), 300.0, places=6)
        self.assertEqual(win.sound.chime_history, ["focus_chime.wav"])
        self.assertEqual(win.toast.text(), "Focus period complete \u2014 5-minute short break started automatically.")
        self.assertEqual(page.dial.phase_label.text(), "SHORT BREAK")
        self.assertEqual(page.dial.time_label.text(), "05:00")
        self.assertEqual(page.dial.sub_label.text(), "Short recovery break")
        self.assertEqual((page.dial.phase, page.dial.paused), (PHASE_SHORT_BREAK, False))
        self.assertTrue(page.skip_button.isEnabled())
        self.assertTrue(page.pause_button.isEnabled())
        self.assertEqual(page.today_value.text(), "30")
        self.assertEqual(page.today_pill.text(), "TODAY \u00b7 IN SESSION")
        self.assertEqual(page.nudge_title.text(), "Recovery is productive.")
        self.assertIn("The next focus period begins on its own.", page.nudge_body.text())
        self.assertEqual(win.sound.current_ambient, "ambient_brown.wav")
        self.assertEqual(fs.today_minutes(), 30)

        # Pausing during a break disables skipping until resumed.
        page.pause_button.click()
        self._pump()
        self.assertTrue(fs.paused)
        self.assertFalse(page.skip_button.isEnabled())
        self.assertEqual(page.dial.sub_label.text(), "Break paused")
        self.assertFalse(page.skip_break())
        self.assertEqual(page.today_pill.text(), "TODAY \u00b7 IN SESSION")
        page.pause_button.click()
        self._pump()
        self.assertFalse(fs.paused)
        self.assertTrue(page.skip_button.isEnabled())

        # Skip the break explicitly: the next focus period starts immediately.
        page.skip_button.click()
        self._pump()
        self.assertEqual(fs.phase, PHASE_FOCUS)
        self.assertEqual(fs.session_breaks_completed, 1)
        self.assertFalse(fs.paused)
        self.assertAlmostEqual(fs.remaining_seconds(), 1800.0, places=6)
        self.assertEqual(win.toast.text(), "Break skipped. Your next focus period has begun.")
        self.assertEqual(page.dial.phase_label.text(), "FOCUSING")
        self.assertEqual(page.dial.time_label.text(), "30:00")
        self.assertFalse(page.skip_button.isEnabled())
        self.assertEqual(page.nudge_title.text(), "You're in the chamber.")

        # Bank 125 more seconds, then end early: completed focus time is kept.
        self._advance(125)
        self._tick()
        self.assertEqual(page.dial.time_label.text(), "27:55")
        self.assertEqual(fs.today_minutes(), 32)
        page.end_button.click()
        self._pump()
        self.assertFalse(fs.active)
        self.assertEqual(win.toast.text(), "Session complete \u2014 32 focus minutes banked today.")
        self.assertIsNone(win.sound.current_ambient)
        self.assertIsNone(win.sound.ambient_history[-1])
        self.assertEqual(len(win.sound.chime_history), 1)  # only the focus chime
        self.assertEqual(page.dial.phase_label.text(), "READY")
        self.assertEqual(page.dial.time_label.text(), "30:00")
        self.assertEqual(page.dial.sub_label.text(), "minutes, yours")
        self.assertTrue(page.start_button.isEnabled())
        self.assertEqual(page.start_button.text(), "Start focus")
        self.assertFalse(page.pause_button.isEnabled())
        self.assertTrue(page.focus_minutes_spin.isEnabled())
        self.assertFalse(page.skip_button.isEnabled())
        self.assertFalse(page.end_button.isEnabled())
        self.assertEqual(page.today_value.text(), "32")
        self.assertEqual(page.today_pill.text(), "TODAY")
        self.assertEqual(page.yesterday_label.text(), "Yesterday 0 min  \u00b7  1-day streak")
        self.assertEqual(page.goal_bar.value(), 53)
        self.assertEqual(page.goal_caption.text(), "53% of your 60-minute daily goal")
        self.assertEqual(page.nudge_title.text(), "Finish with one clear block.")
        self.assertIn("You need 28 minutes to reach today's goal.", page.nudge_body.text())
        self.assertEqual(page.rule_note.text(),
                         "When 30 minutes finish, a 5-minute short break begins automatically. "
                         "After 4 focus periods, a 15-minute long break follows.")
        self.assertEqual(win.storage.get("focus_history"), {self.focus_day.isoformat(): 1925.0})

        # The portal picks up the banked minutes on its next tick.
        win.set_page("portal", animate=False)
        self._tick()
        self.assertEqual(win.portal_page.stat_values["focus"].text(), "32 min")
        self.assertEqual(win.portal_page.stat_details["focus"].text(), "of a 60-minute goal \u00b7 1-day streak")

        # Ending or pausing without an active session is a harmless no-op.
        self.assertIsNone(page.end_session())
        self.assertFalse(page.toggle_pause())

    def test_skip_breaks_opt_out_rolls_directly_into_next_focus(self) -> None:
        win, page = self._open()
        fs = win.focus
        page.skip_switch.click()
        self._pump()
        self.assertTrue(fs.settings["skip_breaks"])
        self.assertEqual(win.toast.text(), "Breaks will be skipped between periods.")
        self.assertEqual(
            page.rule_note.text(),
            "Skip breaks is on: each focus period rolls straight into the next, with no recovery break.",
        )
        page.start_button.click()
        self._pump()
        self.assertTrue(fs.active)
        self.assertEqual(win.toast.text(), "Focus period started \u2014 30 minutes of quiet momentum.")
        self.assertEqual(page.nudge_title.text(), "You're in the chamber.")
        self.assertIn("Breaks are skipped for this session.", page.nudge_body.text())
        self.assertFalse(page.skip_button.isEnabled())
        self.assertEqual(
            page.rule_note.text(),
            "Skip breaks is on: each focus period rolls straight into the next, with no recovery break.",
        )

        # First focus boundary: no break begins; the next focus starts at once.
        self._advance(1800)
        self._tick()
        self.assertEqual((fs.phase, fs.paused), (PHASE_FOCUS, False))
        self.assertEqual(fs.session_focus_completed, 1)
        self.assertEqual(fs.session_breaks_completed, 0)
        self.assertAlmostEqual(fs.remaining_seconds(), 1800.0, places=6)
        self.assertEqual(win.sound.chime_history, ["focus_chime.wav"])
        self.assertEqual(win.toast.text(), "Focus period complete \u2014 the next focus period begins now. Breaks are skipped.")
        self.assertEqual(page.dial.phase_label.text(), "FOCUSING")
        self.assertEqual(page.dial.time_label.text(), "30:00")
        self.assertFalse(page.skip_button.isEnabled())
        self.assertEqual(page.today_value.text(), "30")
        self.assertNotIn(PHASE_SHORT_BREAK, (fs.phase,))
        self.assertEqual(fs.in_break, False)
        self.assertFalse(page.skip_break())  # nothing to skip while focusing
        self.assertEqual(win.toast.text(), "Focus period complete \u2014 the next focus period begins now. Breaks are skipped.")

        # Second boundary does the same; still zero breaks.
        self._advance(1800)
        self._tick()
        self.assertEqual(fs.phase, PHASE_FOCUS)
        self.assertEqual(fs.session_focus_completed, 2)
        self.assertEqual(fs.session_breaks_completed, 0)
        self.assertEqual(win.sound.chime_history, ["focus_chime.wav", "focus_chime.wav"])
        self.assertEqual(page.today_value.text(), "60")
        self.assertEqual(page.today_pill.text(), "TODAY \u00b7 IN SESSION")
        self.assertEqual(page.goal_bar.value(), 100)
        self.assertEqual(page.nudge_title.text(), "You're in the chamber.")  # active overrides goal-met nudge

        # Leaving the chamber stops ambience and keeps both completed periods.
        page.end_button.click()
        self._pump()
        self.assertFalse(fs.active)
        self.assertEqual(win.toast.text(), "Session complete \u2014 60 focus minutes banked today.")
        self.assertEqual(fs.session_breaks_completed, 0)
        self.assertEqual(fs.today_minutes(), 60)
        self.assertEqual(page.goal_bar.value(), 100)
        self.assertEqual(page.goal_caption.text(), "100% of your 60-minute daily goal")
        self.assertEqual(page.nudge_title.text(), "Goal met. Surplus mode.")
        self.assertEqual(
            page.rule_note.text(),
            "Skip breaks is on: each focus period rolls straight into the next, with no recovery break.",
        )

        # Turning the opt-out off restores automatic recovery breaks.
        page.skip_switch.click()
        self._pump()
        self.assertFalse(fs.settings["skip_breaks"])
        self.assertEqual(win.toast.text(), "Automatic recovery breaks are back on.")
        self.assertTrue(page.rule_note.text().startswith("When 30 minutes finish, a 5-minute short break"))

    def test_long_break_follows_fourth_focus_and_chime_opt_out(self) -> None:
        win, page = self._open()
        fs = win.focus
        # Silence chimes, then refresh through the controller like Settings does.
        fs.update_settings(end_of_session_sound=False, end_of_break_sound=False)
        win.on_focus_changed()
        self._pump()
        page = win.focus_page
        page.start_button.click()
        self._pump()
        self.assertTrue(fs.active)
        self.assertEqual(page.rule_note.text(),
                         "When 30 minutes finish, a 5-minute short break begins automatically. "
                         "After 4 focus periods, a 15-minute long break follows. "
                         "Changes to period length apply to your next session.")

        for period in range(1, 4):
            with self.subTest(period=period):
                self._advance(1800)
                self._tick()
                self.assertEqual(fs.phase, PHASE_SHORT_BREAK)
                self.assertEqual(fs.session_focus_completed, period)
                self.assertEqual(win.toast.text(), "Focus period complete \u2014 5-minute short break started automatically.")
                self.assertEqual(page.dial.phase_label.text(), "SHORT BREAK")
                self.assertEqual(page.dial.time_label.text(), "05:00")
                self.assertEqual(page.dial.sub_label.text(), "Short recovery break")
                self.assertTrue(page.skip_button.isEnabled())
                self.assertEqual(page.nudge_title.text(), "Recovery is productive.")
                self._advance(300)
                self._tick()
                self.assertEqual(fs.phase, PHASE_FOCUS)
                self.assertEqual(fs.session_breaks_completed, period)
                self.assertFalse(fs.paused)
                self.assertEqual(win.toast.text(), "Break complete \u2014 your next focus period begins now.")
                self.assertEqual(page.dial.phase_label.text(), "FOCUSING")
                self.assertEqual(page.dial.time_label.text(), "30:00")
                self.assertEqual(page.dial.sub_label.text(), "Uninterrupted focus")
                self.assertFalse(page.skip_button.isEnabled())
                self.assertEqual(win.sound.chime_history, [])
        self.assertEqual(fs.today_minutes(), 90)

        # Fourth focus completes -> 15-minute long break automatically.
        self._advance(1800)
        self._tick()
        self.assertEqual(fs.phase, PHASE_LONG_BREAK)
        self.assertEqual(fs.session_focus_completed, 4)
        self.assertEqual(fs.session_breaks_completed, 3)
        self.assertEqual(fs.periods_since_long_break, 0)
        self.assertAlmostEqual(fs.remaining_seconds(), 900.0, places=6)
        self.assertEqual(win.toast.text(), "Focus period complete \u2014 15-minute long break started automatically.")
        self.assertEqual(page.dial.phase_label.text(), "LONG BREAK")
        self.assertEqual(page.dial.time_label.text(), "15:00")
        self.assertEqual(page.dial.sub_label.text(), "Long recovery break")
        self.assertTrue(page.skip_button.isEnabled())
        self.assertEqual(page.today_value.text(), "120")
        self.assertEqual(win.sound.chime_history, [])

        # Let the long break finish; it returns to a full focus period.
        self._advance(900)
        self._tick()
        self.assertEqual(fs.phase, PHASE_FOCUS)
        self.assertEqual(fs.session_breaks_completed, 4)
        self.assertAlmostEqual(fs.remaining_seconds(), 1800.0, places=6)
        self.assertEqual(win.toast.text(), "Break complete \u2014 your next focus period begins now.")
        self.assertEqual(page.dial.phase_label.text(), "FOCUSING")
        self.assertEqual(page.dial.time_label.text(), "30:00")
        self.assertEqual(win.sound.chime_history, [])
        self.assertEqual(fs.today_minutes(), 120)

        # End with no additional time elapsed -> exactly 120 minutes banked.
        page.end_button.click()
        self._pump()
        self.assertFalse(fs.active)
        self.assertEqual(win.toast.text(), "Session complete \u2014 120 focus minutes banked today.")
        self.assertEqual(page.today_value.text(), "120")
        self.assertEqual(page.goal_bar.value(), 100)
        self.assertEqual(page.yesterday_label.text(), "Yesterday 0 min  \u00b7  1-day streak")
        self.assertEqual(page.nudge_title.text(), "Goal met. Surplus mode.")
        self.assertEqual(win.sound.chime_history, [])
        # No optional sound was played during the whole run; no ambient was requested.
        self.assertEqual(win.sound.ambient_history, [])
        self.assertEqual(win.storage.get("focus_settings")["end_of_session_sound"], False)
        self.assertEqual(win.storage.get("focus_settings")["end_of_break_sound"], False)


# ============================================================================
# 07 - Time Capsule
# ============================================================================
class CapsulesTests(GuiTestCase):
    def _open(self):
        win = self.win
        page = win.capsules_page
        win.set_page("capsules", animate=False)
        self._pump()
        return win, page

    @staticmethod
    def _qdatetime(ts: float) -> QDateTime:
        return QDateTime.fromSecsSinceEpoch(int(ts))

    def test_composer_validation_clear_quick_dates_and_plaintext_seal(self) -> None:
        win, page = self._open()
        self.assertEqual(page.summary_pill.text(), "0 sealed \u00b7 0 ready \u00b7 0 opened")
        self.assertEqual(page._cards, {})
        self.assertEqual((page.title_edit.text(), page.message_edit.toPlainText()), ("", ""))
        self.assertEqual(page.char_count.text(), f"0 / {MAX_MESSAGE}")
        self.assertEqual([page.accent_combo.itemText(i) for i in range(page.accent_combo.count())], list(ACCENTS))
        self.assertEqual(page.accent_combo.currentText(), "Aurora")
        self.assertEqual(page.date_edit.displayFormat(), "dd MMM yyyy  \u00b7  HH:mm")
        self.assertEqual(page.seal_button.text(), "Seal capsule")
        self.assertEqual(page.clear_button.text(), "Clear")
        self.assertFalse(page.form_error.isVisible())

        # Empty title -> inline validation, nothing sealed.
        page.seal_button.click()
        self._pump()
        self.assertTrue(page.form_error.isVisible())
        self.assertEqual(page.form_error.text(), "Give your capsule a title")
        self.assertEqual(win.capsules.capsules, [])
        self.assertEqual(page.summary_pill.text(), "0 sealed \u00b7 0 ready \u00b7 0 opened")

        # Title but blank letter -> next validation message.
        page.title_edit.setText("  A note to December  ")
        page.message_edit.setPlainText("   \n  ")
        self._pump()
        self.assertEqual(page.char_count.text(), f"{len('   \n  ')} / {MAX_MESSAGE}")
        page.seal_capsule()
        self._pump()
        self.assertTrue(page.form_error.isVisible())
        self.assertEqual(page.form_error.text(), "Write a message for your future self")
        self.assertEqual(win.capsules.capsules, [])

        # Valid text with a past unlock time is refused by the service.
        page.message_edit.setPlainText("Dear future me,\nKeep going.")
        self._pump()
        self.assertEqual(page.char_count.text(), f"{len('Dear future me,\nKeep going.')} / {MAX_MESSAGE}")
        page.date_edit.setMinimumDateTime(self._qdatetime(0))
        page.date_edit.setDateTime(self._qdatetime(self.real_clock[0] - 10))
        page.seal_capsule()
        self._pump()
        self.assertTrue(page.form_error.isVisible())
        self.assertEqual(page.form_error.text(), "Unlock time must be in the future")
        self.assertEqual(win.capsules.capsules, [])

        # Quick date chips set future targets; +30 days is the representative case.
        buttons = {b.text(): b for b in page.composer.findChildren(QPushButton)}
        for label in ("+1 day", "+1 week", "+30 days", "+1 year"):
            self.assertIn(label, buttons)
        before = QDateTime.currentDateTime()
        buttons["+30 days"].click()
        self._pump()
        chosen = page.date_edit.dateTime().toSecsSinceEpoch()
        self.assertLessEqual(abs(chosen - before.addDays(30).toSecsSinceEpoch()), 5)
        self.assertGreater(page.date_edit.minimumDateTime().toSecsSinceEpoch(), before.toSecsSinceEpoch() + 50)

        # Clear resets title, letter, date, counter and error, but keeps the accent choice.
        page.accent_combo.setCurrentText("Rose")
        page.clear_button.click()
        self._pump()
        self.assertEqual((page.title_edit.text(), page.message_edit.toPlainText()), ("", ""))
        self.assertEqual(page.char_count.text(), f"0 / {MAX_MESSAGE}")
        self.assertFalse(page.form_error.isVisible())
        self.assertEqual(page.form_error.text(), "")
        self.assertEqual(page.accent_combo.currentText(), "Rose")
        expected_default = QDateTime.currentDateTime().addDays(7).toSecsSinceEpoch()
        self.assertLessEqual(abs(page.date_edit.dateTime().toSecsSinceEpoch() - expected_default), 5)

        # Fill and seal a real capsule.
        page.title_edit.setText("  A note to December  ")
        letter = "Dear future me,\nKeep going.\nThe quiet mornings counted."
        page.message_edit.setPlainText(letter)
        self._pump()
        self.assertEqual(page.char_count.text(), f"{len(letter)} / {MAX_MESSAGE}")
        page.accent_combo.setCurrentText("Solar")
        unlock_ts = self.real_clock[0] + 3600
        page.date_edit.setDateTime(self._qdatetime(unlock_ts))
        page.seal_button.click()
        self._pump()
        self.assertEqual(len(win.capsules.capsules), 1)
        capsule = win.capsules.capsules[0]
        self.assertEqual(capsule.title, "A note to December")
        self.assertEqual(capsule.message, letter)
        self.assertEqual(capsule.accent, "Solar")
        self.assertEqual(capsule.unlock_at, float(unlock_ts))
        self.assertEqual(capsule.created_at, self.real_clock[0])
        self.assertFalse(capsule.opened)
        self.assertIsNone(capsule.opened_at)
        self.assertTrue(page.form_error.isHidden())
        self.assertEqual(win.toast.text(), f"\u201cA note to December\u201d sealed until {format_unlock_date(capsule.unlock_at)}")
        # Composer cleared; accent is retained for the next letter.
        self.assertEqual((page.title_edit.text(), page.message_edit.toPlainText()), ("", ""))
        self.assertEqual(page.char_count.text(), f"0 / {MAX_MESSAGE}")
        self.assertEqual(page.accent_combo.currentText(), "Solar")
        self.assertEqual(page.summary_pill.text(), "1 sealed \u00b7 0 ready \u00b7 0 opened")
        self.assertEqual(list(page._cards), [capsule.id])
        card = page._cards[capsule.id]
        self.assertEqual((card.state, card.state_pill.text()), ("sealed", "SEALED"))
        self.assertEqual(card.countdown_label.text(), "Opens in 1h 00m")
        self.assertIsNone(card.open_button)
        self.assertFalse(hasattr(card, "message_label"))
        # The sealed letter is not present in any widget on the card.
        from PySide6.QtWidgets import QLabel
        self.assertFalse(any("Keep going" in lab.text() for lab in card.findChildren(QLabel)))
        self.assertEqual(capsule.message, letter)  # service still returns it for UI gating tests

        # On-disk state is local plaintext JSON, explicitly time-locked, not encrypted.
        raw = json.loads(self.store_path.read_text(encoding="utf-8"))
        self.assertEqual(len(raw["time_capsules"]), 1)
        stored = raw["time_capsules"][0]
        self.assertEqual(stored["id"], capsule.id)
        self.assertEqual(stored["title"], "A note to December")
        self.assertEqual(stored["message"], letter)
        self.assertEqual(stored["accent"], "Solar")
        self.assertFalse(stored["opened"])
        self.assertIsNone(stored["opened_at"])
        self.assertIn("Keep going.", self.store_path.read_text(encoding="utf-8"))

        # Portal summary is invalidated immediately; visible numbers refresh on its next tick.
        win.set_page("portal", animate=False)
        self._tick()
        self.assertEqual(win.portal_page.shortcut_values["capsules"].text(), "1 sealed \u00b7 0 ready")
        self.assertEqual(win.portal_page.shortcut_details["capsules"].text(),
                         "0 opened. Letters that wait for the right moment.")

    def test_sealed_to_ready_countdown_second_cache_unseal_ordering_and_plaintext(self) -> None:
        win, page = self._open()
        now = self.real_clock[0]
        a = win.capsules.create("Later letter", "A quiet promise for later.", now + 7200, accent="Rose")
        b = win.capsules.create("First light", "A letter that must wait.", now + 3600, accent="Aurora")
        c = win.capsules.create("Ready soon", "Dear future me,\nYou made it through.", now + 10, accent="Verdant")
        page.on_show()
        self._pump()
        self.assertEqual(list(page._cards), [c.id, b.id, a.id])  # earliest unlock first
        self.assertEqual(page.summary_pill.text(), "3 sealed \u00b7 0 ready \u00b7 0 opened")
        for capsule, remaining in ((c, 10), (b, 3600), (a, 7200)):
            card = page._cards[capsule.id]
            self.assertEqual(card.state, "sealed")
            self.assertEqual(card.state_pill.text(), "SEALED")
            self.assertEqual(card.countdown_label.text(), f"Opens in {format_countdown(remaining)}")
            self.assertIsNone(card.open_button)
            self.assertFalse(hasattr(card, "message_label"))
        self.assertEqual(page._cards[c.id].countdown_label.text(), "Opens in 0m 10s")
        self.assertEqual(page._cards[b.id].countdown_label.text(), "Opens in 1h 00m")
        self.assertEqual(page._cards[a.id].countdown_label.text(), "Opens in 2h 00m")

        # Same-second ticks are skipped before recomputing any countdown.
        self._tick()
        self.assertEqual(page._last_second, self.alarm_now[0].second)
        sentinel_card = page._cards[c.id]
        sentinel_card.countdown_label.setText("sentinel")
        page.on_tick(self.alarm_now[0], 0.0)
        self.assertEqual(sentinel_card.countdown_label.text(), "sentinel")
        self.assertEqual(win.capsules.state(c), "sealed")
        sentinel_card.countdown_label.setText(f"Opens in {format_countdown(10)}")
        self._tick()  # still the same second
        self.assertEqual(sentinel_card.countdown_label.text(), "Opens in 0m 10s")

        # Unsealing before the unlock moment is refused with guidance.
        self.assertIsNone(page.unseal(a.id))
        self.assertEqual(win.toast.text(), "This capsule is still sealed. Its unlock moment hasn't arrived.")
        self.assertFalse(win.capsules.get(a.id).opened)
        self.assertEqual(page._cards[a.id].state, "sealed")

        # Ten seconds later c is ready; the next different-second tick rebuilds cards.
        self._advance(10)
        self._tick()
        self.assertEqual(page.summary_pill.text(), "2 sealed \u00b7 1 ready \u00b7 0 opened")
        self.assertEqual(list(page._cards), [c.id, b.id, a.id])
        ready = page._cards[c.id]
        self.assertEqual(ready.state, "ready")
        self.assertEqual(ready.state_pill.text(), "READY TO OPEN")
        self.assertEqual(ready.countdown_label.text(), "Ready to open \u2014 the moment has arrived.")
        self.assertIsNotNone(ready.open_button)
        self.assertEqual(ready.open_button.text(), "Unseal capsule")
        self.assertFalse(hasattr(ready, "message_label"))
        from PySide6.QtWidgets import QLabel
        self.assertFalse(any("You made it through" in lab.text() for lab in ready.findChildren(QLabel)))
        # Sealed cards refresh their countdown against the new moment.
        self.assertEqual(page._cards[b.id].state, "sealed")
        self.assertEqual(page._cards[b.id].countdown_label.text(), f"Opens in {format_countdown(3590)}")
        self.assertEqual(page._cards[a.id].countdown_label.text(), f"Opens in {format_countdown(7190)}")

        # The ready card's own button unseals the letter and reveals plaintext.
        opened_at = self.real_clock[0]
        ready.open_button.click()
        self._pump()
        self.assertTrue(c.opened)
        self.assertEqual(c.opened_at, opened_at)
        self.assertEqual(win.toast.text(), "Capsule opened \u2014 a message from your past self.")
        self.assertEqual(page.summary_pill.text(), "2 sealed \u00b7 0 ready \u00b7 1 opened")
        # Opened capsules sort last; the two sealed capsules stay earliest-first.
        self.assertEqual(list(page._cards), [b.id, a.id, c.id])
        opened_card = page._cards[c.id]
        self.assertEqual(opened_card.state, "opened")
        self.assertEqual(opened_card.state_pill.text(), "OPENED")
        self.assertEqual(opened_card.countdown_label.text(), f"Opened {format_unlock_date(opened_at)}")
        self.assertTrue(hasattr(opened_card, "message_label"))
        self.assertEqual(opened_card.message_label.text(), "Dear future me,\nYou made it through.")
        self.assertIsNone(opened_card.open_button)
        self.assertFalse(any("A letter that must wait" in lab.text() for lab in page._cards[b.id].findChildren(QLabel)))

        # Portal reflects two still sealed and one opened.
        win.set_page("portal", animate=False)
        self._tick()
        self.assertEqual(win.portal_page.shortcut_values["capsules"].text(), "2 sealed \u00b7 0 ready")
        self.assertEqual(win.portal_page.shortcut_details["capsules"].text(),
                         "1 opened. Letters that wait for the right moment.")

        # Reload restores cards, states, countdowns and the one revealed letter.
        win.set_page("capsules", animate=False)
        restored = self._reload(start_page=None)
        self.assertEqual(restored.current_page_key, "capsules")
        rp = restored.capsules_page
        self.assertEqual(rp.summary_pill.text(), "2 sealed \u00b7 0 ready \u00b7 1 opened")
        self.assertEqual(list(rp._cards), [b.id, a.id, c.id])
        self.assertEqual(rp._cards[b.id].state, "sealed")
        self.assertEqual(rp._cards[a.id].state, "sealed")
        self.assertEqual(rp._cards[c.id].state, "opened")
        self.assertEqual(rp._cards[c.id].message_label.text(), "Dear future me,\nYou made it through.")
        self.assertFalse(hasattr(rp._cards[b.id], "message_label"))
        self.assertEqual(rp._cards[b.id].countdown_label.text(), f"Opens in {format_countdown(3590)}")

        # The profile stores both revealed and still-sealed letters as plain JSON text.
        raw = json.loads(restored.storage.path.read_text(encoding="utf-8"))
        stored = {item["id"]: item for item in raw["time_capsules"]}
        self.assertEqual(set(stored), {a.id, b.id, c.id})
        self.assertEqual(stored[b.id]["message"], "A letter that must wait.")
        self.assertFalse(stored[b.id]["opened"])
        self.assertEqual(stored[c.id]["message"], "Dear future me,\nYou made it through.")
        self.assertTrue(stored[c.id]["opened"])
        self.assertEqual(stored[c.id]["opened_at"], opened_at)
        self.assertIn("A letter that must wait.", restored.storage.path.read_text(encoding="utf-8"))

        # Delete a sealed capsule from its card.
        rp._cards[b.id].delete_button.click()
        self._pump()
        self.assertIsNone(restored.capsules.get(b.id))
        self.assertEqual(restored.toast.text(), "Capsule \u201cFirst light\u201d deleted")
        self.assertEqual(rp.summary_pill.text(), "1 sealed \u00b7 0 ready \u00b7 1 opened")
        self.assertEqual(list(rp._cards), [a.id, c.id])
        raw = json.loads(restored.storage.path.read_text(encoding="utf-8"))
        self.assertEqual({item["id"] for item in raw["time_capsules"]}, {a.id, c.id})

        # Delete the opened capsule too; its message disappears from disk.
        rp._cards[c.id].delete_button.click()
        self._pump()
        self.assertIsNone(restored.capsules.get(c.id))
        self.assertEqual(restored.toast.text(), "Capsule \u201cReady soon\u201d deleted")
        self.assertEqual(rp.summary_pill.text(), "1 sealed \u00b7 0 ready \u00b7 0 opened")
        self.assertNotIn("You made it through", restored.storage.path.read_text(encoding="utf-8"))

        # Delete the final sealed capsule -> empty collection and empty stored list.
        rp._cards[a.id].delete_button.click()
        self._pump()
        self.assertEqual(restored.toast.text(), "Capsule \u201cLater letter\u201d deleted")
        self.assertEqual(rp._cards, {})
        self.assertEqual(rp.summary_pill.text(), "0 sealed \u00b7 0 ready \u00b7 0 opened")
        self.assertEqual(restored.capsules.capsules, [])
        raw = json.loads(restored.storage.path.read_text(encoding="utf-8"))
        self.assertEqual(raw["time_capsules"], [])
        self.assertNotIn("A quiet promise for later", restored.storage.path.read_text(encoding="utf-8"))
        self.assertFalse(rp.delete_capsule(a.id))

        # The portal returns to a quiet capsule summary.
        restored.set_page("portal", animate=False)
        self._tick()
        self.assertEqual(restored.portal_page.shortcut_values["capsules"].text(), "0 sealed \u00b7 0 ready")
        self.assertEqual(restored.portal_page.shortcut_details["capsules"].text(),
                         "0 opened. Letters that wait for the right moment.")


# ============================================================================
# 08 - Weather Clock
# ============================================================================
class WeatherTests(GuiTestCase):
    @staticmethod
    def _updated_text(ts: float, source: str) -> str:
        stamp = datetime.fromtimestamp(ts).astimezone().strftime("%H:%M")
        return f"Updated {stamp} \u00b7 {source}"

    def _open(self):
        win = self.win
        page = win.weather_page
        win.set_page("weather", animate=False)
        self._pump()
        return win, page

    def _fill_reykjavik(self, page) -> None:
        page.city_edit.setText("Reykjavik")
        page.region_edit.setText("")
        page.country_edit.setText("Iceland")
        page.condition_buttons["rain"].click()
        page.temp_spin.setValue(18.0)
        page.humidity_spin.setValue(74)
        page.wind_spin.setValue(13.0)
        self._pump()

    def _begin_sync(self, page) -> None:
        page.sync_button.click()
        self._pump()
        self.assertTrue(page._sync_pending, "clicking sync did not enter the pending state")
        self.assertTrue(self._wait_for_fetch_start(), "weather worker never reached the fetcher")

    def test_manual_studio_staging_apply_validation_and_persistence(self) -> None:
        win, page = self._open()
        w = win.weather
        self.assertIs(page.weather, w)
        # Opening the page must never phone home.
        self.assertEqual(self.fetch_calls, [])
        self.assertFalse(self.fetch_started.is_set())
        self.assertFalse(page._sync_pending)
        self.assertIsNone(page._sync_thread)

        # Shipped defaults are a designed manual atmosphere, not fake live data.
        expected = dict(WEATHER_DEFAULTS)
        expected["updated_at"] = float(self.real_clock[0])
        self.assertEqual(w.weather, expected)
        self.assertEqual(w.last_error, "")
        self.assertEqual(page.location_label.text(), "WASHINGTON \u00b7 USA")
        self.assertEqual(page.city_name.text(), "Redmond")
        self.assertEqual(page.condition_label.text(), "Clear skies")
        self.assertEqual(page.temp_label.text(), "22\u00b0C")
        self.assertEqual(page.summary_label.text(), "Open sky, unlimited visibility")
        self.assertEqual((page.high_low_label.text(), page.humidity_label.text(), page.wind_label.text()),
                         ("26\u00b0 / 15\u00b0", "48%", "9 km/h"))
        self.assertEqual(page.advice_label.text(), "A bright interval \u2014 a good moment to step outside.")
        self.assertEqual(page.source_pill.text(), "Manual atmosphere")
        self.assertEqual(page.updated_label.text(), self._updated_text(self.real_clock[0], "Manual atmosphere"))
        self.assertEqual(page.scene.condition, "clear")
        self.assertEqual(page.sync_button.text(), "Sync live weather")
        self.assertTrue(page.sync_button.isEnabled())
        self.assertEqual(page.sync_status.text(), "Manual atmosphere active. Live sync is off until you ask for it.")
        self.assertEqual(page.live_city.placeholderText(), "City to look up, e.g. Tokyo")

        # The manual form exposes every condition and starts in sync with state.
        self.assertEqual(
            [(key, button.text()) for key, button in page.condition_buttons.items()],
            [("clear", "Clear"), ("partly-cloudy", "Partly cloudy"), ("cloudy", "Overcast"), ("rain", "Rain"),
             ("thunder", "Thunder"), ("snow", "Snow"), ("fog", "Fog"), ("wind", "Windy")],
        )
        checked = [key for key, button in page.condition_buttons.items() if button.isChecked()]
        self.assertEqual(checked, ["clear"])
        self.assertEqual((page.city_edit.text(), page.region_edit.text(), page.country_edit.text()),
                         ("Redmond", "Washington", "USA"))
        self.assertEqual((page.temp_spin.decimals(), page.temp_spin.minimum(), page.temp_spin.maximum(),
                          page.temp_spin.suffix(), page.temp_spin.value()), (1, -90.0, 60.0, " \u00b0C", 22.0))
        self.assertEqual((page.humidity_spin.minimum(), page.humidity_spin.maximum(), page.humidity_spin.suffix(),
                          page.humidity_spin.value()), (0, 100, " %", 48))
        self.assertEqual((page.wind_spin.decimals(), page.wind_spin.minimum(), page.wind_spin.maximum(),
                          page.wind_spin.suffix(), page.wind_spin.value()), (1, 0.0, 500.0, " km/h", 9.0))
        self.assertEqual(page.unit_seg.value(), "\u00b0C")
        self.assertEqual(page.live_city.text(), "Redmond")

        # A condition chip only stages the manual choice until Apply.
        page.condition_buttons["snow"].click()
        self._pump()
        self.assertEqual(page._condition_key, "snow")
        self.assertEqual([key for key, button in page.condition_buttons.items() if button.isChecked()], ["snow"])
        self.assertEqual(w.weather, expected)
        self.assertEqual((page.city_name.text(), page.condition_label.text(), page.temp_label.text()),
                         ("Redmond", "Clear skies", "22\u00b0C"))
        self.assertEqual(page.scene.condition, "clear")
        self.assertEqual(win.toast.text(), "")
        page.condition_buttons["rain"].click()
        self._pump()
        self.assertEqual(page._condition_key, "rain")
        self.assertEqual([key for key, button in page.condition_buttons.items() if button.isChecked()], ["rain"])
        self.assertEqual(w.weather, expected)

        # Apply the manually composed atmosphere.
        self._fill_reykjavik(page)
        page.apply_button.click()
        self._pump()
        applied = dict(w.weather)
        self.assertEqual(applied, {
            "city": "Reykjavik", "region": "", "country": "Iceland", "condition": "rain",
            "temperature": 18.0, "apparent": 18.0, "high": 21.0, "low": 15.0,
            "humidity": 74, "wind_kph": 13.0, "unit": "C", "source": "Manual atmosphere",
            "updated_at": float(self.real_clock[0]),
        })
        self.assertEqual(applied, win.storage.get("weather_settings"))
        self.assertEqual(w.last_error, "")
        self.assertEqual((page.location_label.text(), page.city_name.text()), ("ICELAND", "Reykjavik"))
        self.assertEqual(page.condition_label.text(), "Rain")
        self.assertEqual(page.temp_label.text(), "18\u00b0C")
        self.assertEqual(page.high_low_label.text(), "21\u00b0 / 15\u00b0")
        self.assertEqual((page.humidity_label.text(), page.wind_label.text()), ("74%", "13 km/h"))
        self.assertEqual(page.summary_label.text(), "Rain lines tracing the glass")
        self.assertEqual(page.advice_label.text(), "Let the rain set the pace. Pair it with the Rain Room ambient scene.")
        self.assertEqual(page.source_pill.text(), "Manual atmosphere")
        self.assertEqual(page.updated_label.text(), self._updated_text(self.real_clock[0], "Manual atmosphere"))
        self.assertEqual(page.scene.condition, "rain")
        self.assertEqual(win.toast.text(), "Atmosphere updated \u2014 Rain, 18\u00b0C")
        self.assertEqual(page.sync_status.text(), "Manual atmosphere active. Live sync is off until you ask for it.")
        self.assertEqual(page.manual_error.text(), "")
        self.assertEqual(self.fetch_calls, [])
        # The live lookup follows the applied city unless the user typed their own query.
        self.assertEqual(page.live_city.text(), "Reykjavik")
        self.assertEqual(page._condition_key, "rain")
        self.assertEqual((page.city_edit.text(), page.region_edit.text(), page.country_edit.text()),
                         ("Reykjavik", "", "Iceland"))
        self.assertEqual((page.temp_spin.value(), page.humidity_spin.value(), page.wind_spin.value()),
                         (18.0, 74, 13.0))

        # Invalid manual input is refused inline and changes nothing.
        page.city_edit.setText("   ")
        page.condition_buttons["snow"].click()
        page.apply_button.click()
        self._pump()
        self.assertEqual(page.manual_error.text(), "City cannot be empty")
        self.assertEqual(w.weather, applied)
        self.assertEqual(win.toast.text(), "Atmosphere updated \u2014 Rain, 18\u00b0C")
        self.assertEqual(page.sync_status.text(), "Manual atmosphere active. Live sync is off until you ask for it.")
        self.assertEqual((page.city_name.text(), page.condition_label.text(), page.temp_label.text()),
                         ("Reykjavik", "Rain", "18\u00b0C"))
        # Touching a chip clears the stale error; the rejected snow choice was never stored.
        page.condition_buttons["cloudy"].click()
        self._pump()
        self.assertEqual(page.manual_error.text(), "")
        self.assertEqual(w.weather, applied)

        # On-disk weather state is ordinary readable JSON.
        raw_text = self.store_path.read_text(encoding="utf-8")
        raw = json.loads(raw_text)
        self.assertEqual(raw["weather_settings"], applied)
        self.assertIn("Reykjavik", raw_text)
        self.assertEqual(raw["weather_settings"]["source"], "Manual atmosphere")

        # Portal weather stat updates on its next tick.
        win.set_page("portal", animate=False)
        self._tick()
        self.assertEqual(win.portal_page.stat_values["weather"].text(), "18\u00b0C")
        self.assertEqual(win.portal_page.stat_details["weather"].text(), "Rain \u00b7 Reykjavik \u00b7 Manual atmosphere")

        # A fresh window restores the composed atmosphere without fetching.
        self.assertTrue(win.set_page("weather", animate=False))
        restored = self._reload(start_page=None)
        self.assertEqual(restored.current_page_key, "weather")
        rw = restored.weather
        rp = restored.weather_page
        self.assertEqual(rw.weather, applied)
        self.assertEqual(self.fetch_calls, [])
        self.assertEqual((rp.location_label.text(), rp.city_name.text(), rp.condition_label.text()),
                         ("ICELAND", "Reykjavik", "Rain"))
        self.assertEqual(rp.temp_label.text(), "18\u00b0C")
        self.assertEqual(rp.high_low_label.text(), "21\u00b0 / 15\u00b0")
        self.assertEqual((rp.humidity_label.text(), rp.wind_label.text()), ("74%", "13 km/h"))
        self.assertEqual(rp.source_pill.text(), "Manual atmosphere")
        self.assertEqual(rp.updated_label.text(), self._updated_text(applied["updated_at"], "Manual atmosphere"))
        self.assertEqual(rp.scene.condition, "rain")
        self.assertEqual(rp.city_edit.text(), "Reykjavik")
        self.assertEqual(rp.region_edit.text(), "")
        self.assertEqual(rp.country_edit.text(), "Iceland")
        self.assertEqual([key for key, button in rp.condition_buttons.items() if button.isChecked()], ["rain"])
        self.assertEqual((rp.temp_spin.value(), rp.humidity_spin.value(), rp.wind_spin.value()),
                         (18.0, 74, 13.0))
        self.assertEqual(rp.live_city.text(), "Reykjavik")
        self.assertEqual(rp.sync_status.text(), "Manual atmosphere active. Live sync is off until you ask for it.")
        self.assertFalse(rp._sync_pending)
        # A lookup the user typed themselves is preserved across later manual applies.
        rp.live_city.setText("Paris")
        rp.live_city.textEdited.emit("Paris")
        rp.city_edit.setText("Vik")
        rp.apply_button.click()
        self._pump()
        self.assertEqual(rw.weather["city"], "Vik")
        self.assertEqual(rp.city_name.text(), "Vik")
        self.assertEqual(rp.live_city.text(), "Paris")

    def test_unit_switch_converts_every_reading_and_persists(self) -> None:
        win, page = self._open()
        w = win.weather
        self._fill_reykjavik(page)
        page.apply_button.click()
        self._pump()
        toast_before = win.toast.text()
        self.assertEqual(toast_before, "Atmosphere updated \u2014 Rain, 18\u00b0C")

        # Celsius -> Fahrenheit converts all four temperatures and the wind display.
        self._advance(15)
        stamp = self.real_clock[0]
        page.unit_seg.button("\u00b0F").click()
        self._pump()
        after_f = dict(w.weather)
        self.assertEqual(after_f["unit"], "F")
        self.assertEqual((after_f["condition"], after_f["city"], after_f["source"]),
                         ("rain", "Reykjavik", "Manual atmosphere"))
        for key, value in (("temperature", 64.4), ("apparent", 64.4), ("high", 69.8), ("low", 59.0)):
            self.assertEqual(after_f[key], value, msg=key)
        self.assertEqual(after_f["updated_at"], float(stamp))
        self.assertAlmostEqual(after_f["wind_kph"], 13.0, places=1)  # stored canonically in km/h
        self.assertEqual(after_f["humidity"], 74)
        self.assertEqual(win.storage.get("weather_settings"), after_f)

        self.assertEqual(page.temp_label.text(), "64\u00b0F")
        self.assertEqual(page.high_low_label.text(), "70\u00b0 / 59\u00b0")
        self.assertEqual(page.wind_label.text(), "8 mph")
        self.assertEqual(page.condition_label.text(), "Rain")
        self.assertEqual(page.source_pill.text(), "Manual atmosphere")
        self.assertEqual(page.updated_label.text(), self._updated_text(stamp, "Manual atmosphere"))
        self.assertEqual(page.sync_status.text(),
                         "Unit changed \u2014 every temperature was converted. Live sync stays off until you ask.")
        # A unit change is silent: it reuses the previous toast instead of firing a new one.
        self.assertEqual(win.toast.text(), toast_before)
        # Controls re-sync to Fahrenheit with the wider scale and new suffix.
        self.assertEqual(page.unit_seg.value(), "\u00b0F")
        self.assertEqual((page.temp_spin.minimum(), page.temp_spin.maximum()), (-130.0, 140.0))
        self.assertEqual(page.temp_spin.suffix(), " \u00b0F")
        self.assertAlmostEqual(page.temp_spin.value(), 64.4, places=1)
        self.assertEqual(page.humidity_spin.value(), 74)
        self.assertEqual(page.wind_spin.suffix(), " km/h")
        self.assertAlmostEqual(page.wind_spin.value(), 13.0, places=1)
        self.assertEqual(page.scene.condition, "rain")
        self.assertEqual(self.fetch_calls, [])
        # Portal cache was invalidated and shows the converted reading.
        self.assertEqual(win.portal_page._last_stat_second, -1)
        win.set_page("portal", animate=False)
        self._tick()
        self.assertEqual(win.portal_page.stat_values["weather"].text(), "64\u00b0F")
        self.assertEqual(win.portal_page.stat_details["weather"].text(), "Rain \u00b7 Reykjavik \u00b7 Manual atmosphere")
        self.assertTrue(win.set_page("weather", animate=False))

        # Fahrenheit survives a restart, including its range, suffix and segmented control.
        restored = self._reload(start_page=None)
        rp = restored.weather_page
        rw = restored.weather
        self.assertEqual(restored.current_page_key, "weather")
        self.assertEqual(rw.weather, after_f)
        self.assertEqual(rp.temp_label.text(), "64\u00b0F")
        self.assertEqual(rp.high_low_label.text(), "70\u00b0 / 59\u00b0")
        self.assertEqual(rp.wind_label.text(), "8 mph")
        self.assertEqual(rp.unit_seg.value(), "\u00b0F")
        self.assertEqual((rp.temp_spin.minimum(), rp.temp_spin.maximum(), rp.temp_spin.suffix()),
                         (-130.0, 140.0, " \u00b0F"))
        self.assertAlmostEqual(rp.temp_spin.value(), 64.4, places=1)
        self.assertEqual(rp.sync_status.text(), "Manual atmosphere active. Live sync is off until you ask for it.")

        # Fahrenheit -> Celsius restores every original value, without a toast.
        toast_before = restored.toast.text()
        self._advance(20)
        back_stamp = self.real_clock[0]
        rp.unit_seg.button("\u00b0C").click()
        self._pump()
        back = dict(rw.weather)
        self.assertEqual(back["unit"], "C")
        self.assertEqual(back["updated_at"], float(back_stamp))
        for key, value in (("temperature", 18.0), ("apparent", 18.0), ("high", 21.0), ("low", 15.0)):
            self.assertAlmostEqual(back[key], value, places=1, msg=key)
        self.assertEqual(back["temperature"], 18.0)
        self.assertEqual(back["high"], 21.0)
        self.assertEqual(back["low"], 15.0)
        self.assertEqual((rp.temp_label.text(), rp.high_low_label.text(), rp.wind_label.text()),
                         ("18\u00b0C", "21\u00b0 / 15\u00b0", "13 km/h"))
        self.assertEqual(rp.unit_seg.value(), "\u00b0C")
        self.assertEqual((rp.temp_spin.minimum(), rp.temp_spin.maximum(), rp.temp_spin.suffix()),
                         (-90.0, 60.0, " \u00b0C"))
        self.assertAlmostEqual(rp.temp_spin.value(), 18.0, places=1)
        self.assertEqual(rp.sync_status.text(),
                         "Unit changed \u2014 every temperature was converted. Live sync stays off until you ask.")
        self.assertEqual(restored.toast.text(), toast_before)
        self.assertEqual(restored.storage.get("weather_settings"), back)
        self.assertEqual(self.fetch_calls, [])

    def test_live_sync_success_is_explicit_gated_and_persisted(self) -> None:
        win, page = self._open()
        w = win.weather
        self.assertEqual(self.fetch_calls, [])
        self.assertFalse(self.fetch_started.is_set())
        self.assertFalse(page._sync_pending)
        self.assertTrue(page.sync_button.isEnabled())
        self.assertEqual(page.sync_button.text(), "Sync live weather")

        # Explicit click starts exactly one gated background fetch.
        page.live_city.setText("  Kyoto  ")
        page.sync_button.click()
        self._pump()
        self.assertTrue(page._sync_pending)
        self.assertFalse(page.sync_button.isEnabled())
        self.assertEqual(page.sync_button.text(), "Contacting Open-Meteo\u2026")
        self.assertEqual(page.sync_status.text(), "Requesting live conditions for Kyoto\u2026")
        self.assertEqual(win.toast.text(), "Contacting Open-Meteo for live weather\u2026")
        self.assertTrue(self._wait_for_fetch_start(), "weather worker never reached the fetcher")
        self.assertEqual(self.fetch_calls, [("Kyoto", "C")])
        self.assertEqual(page._sync_thread.name, "chronos-weather-sync")
        self.assertTrue(page._sync_thread.is_alive())
        # In flight: the previous atmosphere is still what the page shows.
        self.assertEqual((w.weather["city"], w.weather["source"], page.temp_label.text()),
                         ("Redmond", "Manual atmosphere", "22\u00b0C"))
        self.assertEqual(win.storage.get("weather_settings"), None)
        # Repeated requests while pending are ignored rather than queued.
        page.sync_live()
        page.sync_button.click()  # disabled button: no clicked signal
        self._pump()
        self.assertEqual(self.fetch_calls, [("Kyoto", "C")])
        self.assertEqual(page.sync_button.text(), "Contacting Open-Meteo\u2026")
        self.assertEqual(page.sync_status.text(), "Requesting live conditions for Kyoto\u2026")
        self.assertEqual(win.toast.text(), "Contacting Open-Meteo for live weather\u2026")
        self.assertFalse(page.sync_button.isEnabled())

        # Release the worker; the queued result is applied on the main thread.
        self._finish_live_sync()
        expected = _live_payload()
        expected["updated_at"] = float(self.real_clock[0])
        self.assertEqual(w.weather, expected)
        self.assertEqual(w.last_error, "")
        self.assertFalse(page._sync_pending)
        self.assertTrue(page.sync_button.isEnabled())
        self.assertEqual(page.sync_button.text(), "Sync live weather")
        self.assertEqual(page.live_city.text(), "Kyoto")
        self.assertEqual((page.location_label.text(), page.city_name.text()), ("KYOTO \u00b7 JAPAN", "Kyoto"))
        self.assertEqual((page.condition_label.text(), page.temp_label.text()), ("Rain", "16\u00b0C"))
        self.assertEqual((page.high_low_label.text(), page.humidity_label.text(), page.wind_label.text()),
                         ("19\u00b0 / 12\u00b0", "81%", "14 km/h"))
        self.assertEqual(page.summary_label.text(), "Rain lines tracing the glass")
        self.assertEqual(page.advice_label.text(), "Let the rain set the pace. Pair it with the Rain Room ambient scene.")
        self.assertEqual(page.source_pill.text(), "Open-Meteo \u00b7 live")
        self.assertEqual(page.updated_label.text(), self._updated_text(expected["updated_at"], "Open-Meteo \u00b7 live"))
        self.assertEqual(page.sync_status.text(), "Live now: Kyoto, Kyoto \u00b7 Rain \u00b7 Open-Meteo.")
        self.assertEqual(win.toast.text(), "Live weather received for Kyoto")
        self.assertEqual(page.scene.condition, "rain")
        self.assertEqual(page.manual_error.text(), "")
        # Manual controls now mirror the live reading.
        self.assertEqual((page.city_edit.text(), page.region_edit.text(), page.country_edit.text()),
                         ("Kyoto", "Kyoto", "Japan"))
        self.assertEqual([key for key, button in page.condition_buttons.items() if button.isChecked()], ["rain"])
        self.assertEqual((page.temp_spin.value(), page.humidity_spin.value(), page.wind_spin.value()),
                         (16.0, 81, 14.0))
        self.assertEqual(page.unit_seg.value(), "\u00b0C")
        raw = json.loads(self.store_path.read_text(encoding="utf-8"))
        self.assertEqual(raw["weather_settings"], expected)
        self.assertEqual(self.fetch_calls, [("Kyoto", "C")])

        # Portal weather stat shows the live reading after invalidation.
        win.set_page("portal", animate=False)
        self._tick()
        self.assertEqual(win.portal_page.stat_values["weather"].text(), "16\u00b0C")
        self.assertEqual(win.portal_page.stat_details["weather"].text(),
                         "Rain \u00b7 Kyoto \u00b7 Open-Meteo \u00b7 live")

        # A fresh window restores the live snapshot but does not sync on its own.
        self.assertTrue(win.set_page("weather", animate=False))
        self._pump()
        self.assertEqual(self.fetch_calls, [("Kyoto", "C")])
        restored = self._reload(start_page=None)
        self.assertEqual(restored.current_page_key, "weather")
        rw = restored.weather
        rp = restored.weather_page
        self.assertEqual(rw.weather, expected)
        self.assertEqual(self.fetch_calls, [("Kyoto", "C")])
        self.assertIsNone(rp._sync_thread)
        self.assertFalse(rp._sync_pending)
        self.assertEqual(rp.sync_status.text(),
                         "Currently showing live Open-Meteo data. Sync again whenever you want a fresh reading.")
        self.assertTrue(rp.sync_button.isEnabled())
        self.assertEqual(rp.sync_button.text(), "Sync live weather")
        self.assertEqual((rp.location_label.text(), rp.city_name.text()), ("KYOTO \u00b7 JAPAN", "Kyoto"))
        self.assertEqual((rp.temp_label.text(), rp.high_low_label.text(), rp.humidity_label.text(), rp.wind_label.text()),
                         ("16\u00b0C", "19\u00b0 / 12\u00b0", "81%", "14 km/h"))
        self.assertEqual(rp.source_pill.text(), "Open-Meteo \u00b7 live")
        self.assertEqual(rp.updated_label.text(), self._updated_text(expected["updated_at"], "Open-Meteo \u00b7 live"))
        self.assertEqual(rp.live_city.text(), "Kyoto")
        self.assertEqual((rp.city_edit.text(), rp.region_edit.text(), rp.country_edit.text()),
                         ("Kyoto", "Kyoto", "Japan"))
        self.assertEqual(rp.scene.condition, "rain")
        # And the restored window's portal still reports the stored live reading.
        restored.set_page("portal", animate=False)
        self._tick()
        self.assertEqual(restored.portal_page.stat_values["weather"].text(), "16\u00b0C")
        self.assertEqual(restored.portal_page.stat_details["weather"].text(),
                         "Rain \u00b7 Kyoto \u00b7 Open-Meteo \u00b7 live")

    def test_failed_and_malformed_live_syncs_keep_previous_atmosphere(self) -> None:
        win, page = self._open()
        self._fill_reykjavik(page)
        page.apply_button.click()
        self._pump()
        w = win.weather
        self.assertEqual(w.weather["city"], "Reykjavik")
        self.assertEqual(w.weather["source"], "Manual atmosphere")
        # The convenience lookup follows the applied manual city.
        self.assertEqual(page.live_city.text(), "Reykjavik")
        previous = dict(w.weather)
        previous_raw = self.store_path.read_text(encoding="utf-8")
        updated_before = page.updated_label.text()
        self._advance(30)

        # 1. Transport/service failure reported by the background fetcher.
        self.fetch_started.clear()
        self.fetch_gate.clear()
        self.fetch_calls.clear()
        self.fetch_error = WeatherError("Live weather is unavailable right now (TimeoutError)")
        page.live_city.setText("Osaka")
        self._begin_sync(page)
        self.assertEqual(self.fetch_calls, [("Osaka", "C")])
        self.assertEqual((page.sync_button.text(), page._sync_pending), ("Contacting Open-Meteo\u2026", True))
        self._finish_live_sync()
        message = "Live weather is unavailable right now (TimeoutError)"
        self.assertEqual(page.sync_status.text(),
                         f"Live sync unavailable: {message}. Your previous atmosphere was kept untouched.")
        self.assertEqual(win.toast.text(), "Live sync failed \u2014 manual atmosphere kept.")
        self.assertFalse(page._sync_pending)
        self.assertTrue(page.sync_button.isEnabled())
        self.assertEqual(page.sync_button.text(), "Sync live weather")
        self.assertEqual(w.weather, previous)
        self.assertEqual(self.store_path.read_text(encoding="utf-8"), previous_raw)
        self.assertEqual((page.city_name.text(), page.condition_label.text(), page.temp_label.text()),
                         ("Reykjavik", "Rain", "18\u00b0C"))
        self.assertEqual((page.location_label.text(), page.source_pill.text()),
                         ("ICELAND", "Manual atmosphere"))
        self.assertEqual((page.high_low_label.text(), page.humidity_label.text(), page.wind_label.text()),
                         ("21\u00b0 / 15\u00b0", "74%", "13 km/h"))
        self.assertEqual(page.updated_label.text(), updated_before)
        self.assertEqual(page.scene.condition, "rain")
        # The attempted lookup stays visible for correction/retry; manual controls are untouched.
        self.assertEqual(page.live_city.text(), "Osaka")
        self.assertEqual((page.city_edit.text(), page.temp_spin.value(), page.condition_buttons["rain"].isChecked()),
                         ("Reykjavik", 18.0, True))

        # 2. A "successful" transport carrying partial or invalid data is rejected as incomplete.
        malformed = (
            ("partial payload", {"city": "Broken"}),
            ("wrong value type", _live_payload(temperature="not-a-number")),
            ("out of range wind", _live_payload(wind_kph=900.0)),
            ("unknown condition", _live_payload(condition="meteor-shower")),
        )
        for label, payload in malformed:
            with self.subTest(case=label):
                self.fetch_started.clear()
                self.fetch_gate.clear()
                self.fetch_calls.clear()
                self.fetch_error = None
                self.fetch_payload = payload
                self._begin_sync(page)
                self.assertEqual(self.fetch_calls, [("Osaka", "C")])
                self._finish_live_sync()
                self.assertEqual(
                    page.sync_status.text(),
                    "Live sync unavailable: Weather service returned incomplete data. Your previous atmosphere was kept untouched.",
                )
                self.assertEqual(win.toast.text(), "Live sync failed \u2014 manual atmosphere kept.")
                self.assertFalse(page._sync_pending)
                self.assertTrue(page.sync_button.isEnabled())
                self.assertEqual(page.sync_button.text(), "Sync live weather")
                self.assertEqual(w.weather, previous)
                self.assertEqual(w.last_error, "Weather service returned incomplete data")
                self.assertEqual(self.store_path.read_text(encoding="utf-8"), previous_raw)
                self.assertEqual((page.location_label.text(), page.city_name.text(), page.condition_label.text(),
                                  page.temp_label.text(), page.source_pill.text()),
                                 ("ICELAND", "Reykjavik", "Rain", "18\u00b0C", "Manual atmosphere"))
                self.assertEqual((page.high_low_label.text(), page.humidity_label.text(), page.wind_label.text()),
                                 ("21\u00b0 / 15\u00b0", "74%", "13 km/h"))
                self.assertEqual(page.updated_label.text(), updated_before)
                self.assertEqual(page.scene.condition, "rain")
                self.assertEqual(page.live_city.text(), "Osaka")

        # 3. Recovery: a later, complete response is applied normally.
        self.fetch_started.clear()
        self.fetch_gate.clear()
        self.fetch_calls.clear()
        self.fetch_error = None
        self.fetch_payload = _live_payload(city="Osaka", region="Osaka", country="Japan")
        self._begin_sync(page)
        self.assertEqual(self.fetch_calls, [("Osaka", "C")])
        self._finish_live_sync()
        self.assertEqual(page.sync_status.text(), "Live now: Osaka, Osaka \u00b7 Rain \u00b7 Open-Meteo.")
        self.assertEqual(win.toast.text(), "Live weather received for Osaka")
        self.assertEqual(w.last_error, "")
        self.assertEqual((w.weather["city"], w.weather["region"], w.weather["country"], w.weather["source"]),
                         ("Osaka", "Osaka", "Japan", "Open-Meteo \u00b7 live"))
        self.assertEqual(w.weather["updated_at"], float(self.real_clock[0]))
        self.assertGreater(w.weather["updated_at"], previous["updated_at"])
        self.assertEqual((page.location_label.text(), page.city_name.text(), page.temp_label.text()),
                         ("OSAKA \u00b7 JAPAN", "Osaka", "16\u00b0C"))
        self.assertEqual(page.live_city.text(), "Osaka")
        self.assertEqual((page.city_edit.text(), page.temp_spin.value()), ("Osaka", 16.0))
        self.assertEqual(self.fetch_calls, [("Osaka", "C")])


# ============================================================================
# 09 - Ambient Clock
# ============================================================================
class AmbientTests(GuiTestCase):
    def _open(self):
        win = self.win
        page = win.ambient_page
        win.set_page("ambient", animate=False)
        self._pump()
        return win, page

    @staticmethod
    def _checked(buttons: dict) -> list:
        return [key for key, button in buttons.items() if button.isChecked()]

    def test_defaults_scenes_sounds_breathe_and_persistence(self) -> None:
        win, page = self._open()
        svc = win.ambient
        self.assertIs(page.service, svc)
        # Reduced motion is enabled for the test process; motion is opt-in through the environment only.
        self.assertFalse(page._animate)
        self.assertEqual(win.sound.backend_name, "dummy")
        self.assertEqual(svc.settings, dict(AMBIENT_DEFAULTS))
        self.assertEqual(svc.settings, {"scene": "Aurora Veil", "sound": "None", "breathe": False, "timer_minutes": 0})
        self.assertFalse(svc.timer_active)
        self.assertFalse(svc.expired)
        self.assertEqual(svc.remaining_seconds(), 0.0)
        self.assertIsNone(win.sound.current_ambient)
        self.assertEqual(win.sound.ambient_history, [])

        # The stage, scene chips, sound chips and timer chips all mirror defaults.
        self.assertEqual(page.scene.scene, "Aurora Veil")
        self.assertFalse(page.scene.breathe)
        self.assertEqual((page.scene_title.text(), page.scene_tagline.text()),
                         ("Aurora Veil", "Polar light over a silent ridge"))
        self.assertEqual(list(AMBIENT_SCENES), ["Aurora Veil", "Rain Room", "Ocean Drift", "Ember Dusk", "Forest Mist", "Deep Space"])
        self.assertEqual(list(page.scene_buttons), list(AMBIENT_SCENES))
        self.assertEqual([b.text() for b in page.scene_buttons.values()], list(AMBIENT_SCENES))
        self.assertEqual(self._checked(page.scene_buttons), ["Aurora Veil"])
        self.assertEqual(list(page.sound_buttons), ["None", "Soft rain", "Brown noise"])
        self.assertEqual([b.text() for b in page.sound_buttons.values()], ["None", "Soft rain", "Brown noise"])
        self.assertEqual(self._checked(page.sound_buttons), ["None"])
        self.assertEqual(list(page.timer_buttons), [0, 5, 15, 30, 60])
        self.assertEqual([b.text() for b in page.timer_buttons.values()], ["Off", "5m", "15m", "30m", "60m"])
        self.assertEqual(self._checked(page.timer_buttons), [0])
        self.assertFalse(page.breathe_switch.isChecked())
        self.assertEqual(page.timer_readout.text(), "Off")
        self.assertEqual(page.timer_button.text(), "Start sleep timer")
        self.assertFalse(page.timer_button.isEnabled())
        self.assertEqual(page.stop_timer_button.text(), "Cancel")
        self.assertFalse(page.stop_timer_button.isEnabled())
        self.assertEqual(page.live_pill.text(), "LIVE")
        self.assertEqual(
            page.hint_label.text(),
            "The scene runs while CHRONOS is open. When the sleep timer ends, the sound layer fades and stops.",
        )

        # Scenes persist and announce; sound, breathe and timer state stay untouched.
        page.scene_buttons["Rain Room"].click()
        self._pump()
        self.assertEqual(svc.settings["scene"], "Rain Room")
        self.assertEqual((page.scene_title.text(), page.scene_tagline.text()),
                         ("Rain Room", "Soft streaks on a midnight window"))
        self.assertEqual((page.scene.scene, page.scene.breathe), ("Rain Room", False))
        self.assertEqual(self._checked(page.scene_buttons), ["Rain Room"])
        self.assertEqual(win.toast.text(), "Ambient scene \u2014 Rain Room")
        self.assertEqual(win.storage.get("ambient_settings")["scene"], "Rain Room")
        self.assertIsNone(win.sound.current_ambient)
        self.assertEqual(win.sound.ambient_history, [])
        self.assertFalse(page.select_scene("Nebula Lounge"))
        self.assertEqual(svc.settings["scene"], "Rain Room")
        self.assertEqual(win.toast.text(), "Ambient scene \u2014 Rain Room")
        self.assertEqual(page.scene_title.text(), "Rain Room")

        # Sound chips drive the real (dummy) ambient channel and map to bundled WAV names.
        self.assertEqual(AMBIENT_FILES, {"Soft rain": "ambient_soft_rain.wav", "Brown noise": "ambient_brown.wav"})
        page.sound_buttons["Soft rain"].click()
        self._pump()
        self.assertEqual(svc.settings["sound"], "Soft rain")
        self.assertEqual(self._checked(page.sound_buttons), ["Soft rain"])
        self.assertEqual(win.sound.current_ambient, "ambient_soft_rain.wav")
        self.assertEqual(win.sound.ambient_history, ["ambient_soft_rain.wav"])
        self.assertEqual(win.toast.text(), "Ambient sound \u2014 Soft rain")
        self.assertEqual(win.storage.get("ambient_settings")["sound"], "Soft rain")
        page.sound_buttons["Brown noise"].click()
        self._pump()
        self.assertEqual(svc.settings["sound"], "Brown noise")
        self.assertEqual(self._checked(page.sound_buttons), ["Brown noise"])
        self.assertEqual(win.sound.current_ambient, "ambient_brown.wav")
        self.assertEqual(win.sound.ambient_history, ["ambient_soft_rain.wav", "ambient_brown.wav"])
        self.assertEqual(win.toast.text(), "Ambient sound \u2014 Brown noise")
        page.sound_buttons["None"].click()
        self._pump()
        self.assertEqual(svc.settings["sound"], "None")
        self.assertEqual(self._checked(page.sound_buttons), ["None"])
        self.assertIsNone(win.sound.current_ambient)
        self.assertEqual(win.sound.ambient_history, ["ambient_soft_rain.wav", "ambient_brown.wav", None])
        self.assertEqual(win.toast.text(), "Ambient sound off")
        self.assertFalse(page.set_sound("Thunder"))
        self.assertEqual(svc.settings["sound"], "None")
        self.assertEqual(win.toast.text(), "Ambient sound off")
        # Selecting the same sound again is an explicit action and reports it.
        page.sound_buttons["Soft rain"].click()
        self._pump()
        self.assertEqual(win.sound.current_ambient, "ambient_soft_rain.wav")
        self.assertEqual(win.sound.ambient_history, ["ambient_soft_rain.wav", "ambient_brown.wav", None, "ambient_soft_rain.wav"])
        self.assertEqual(win.toast.text(), "Ambient sound \u2014 Soft rain")

        # Breathe toggles persist silently; enabling restarts the pacer phase, disabling leaves it alone.
        self.assertEqual(win.toast.text(), "Ambient sound \u2014 Soft rain")
        page.scene.phase = 12.5
        page.breathe_switch.click()
        self._pump()
        self.assertTrue(svc.settings["breathe"])
        self.assertTrue(page.breathe_switch.isChecked())
        self.assertTrue(page.scene.breathe)
        self.assertEqual(page.scene.phase, 0.0)
        self.assertTrue(win.storage.get("ambient_settings")["breathe"])
        self.assertEqual(win.toast.text(), "Ambient sound \u2014 Soft rain")  # no toast
        self.assertEqual(win.sound.current_ambient, "ambient_soft_rain.wav")
        page.scene.phase = 7.25
        page.breathe_switch.click()
        self._pump()
        self.assertFalse(svc.settings["breathe"])
        self.assertFalse(page.breathe_switch.isChecked())
        self.assertFalse(page.scene.breathe)
        self.assertEqual(page.scene.phase, 7.25)
        self.assertFalse(win.storage.get("ambient_settings")["breathe"])
        self.assertEqual(win.toast.text(), "Ambient sound \u2014 Soft rain")
        # Enabling again resets to zero, then selecting another scene keeps the breathing state.
        page.scene.phase = 3.0
        page.breathe_switch.click()
        self._pump()
        self.assertTrue(svc.settings["breathe"])
        self.assertEqual(page.scene.phase, 0.0)
        page.scene_buttons["Ocean Drift"].click()
        self._pump()
        self.assertEqual(svc.settings["scene"], "Ocean Drift")
        self.assertEqual((page.scene.scene, page.scene.breathe), ("Ocean Drift", True))
        self.assertTrue(page.breathe_switch.isChecked())
        self.assertEqual(win.toast.text(), "Ambient scene \u2014 Ocean Drift")
        self.assertEqual(win.sound.current_ambient, "ambient_soft_rain.wav")  # scene choice leaves sound alone
        self.assertEqual(win.sound.ambient_history, ["ambient_soft_rain.wav", "ambient_brown.wav", None, "ambient_soft_rain.wav"])

        # Picking a timer length while idle only stages it: no countdown starts until Start is pressed.
        page.timer_buttons[15].click()
        self._pump()
        self.assertEqual(svc.settings["timer_minutes"], 15)
        self.assertEqual(self._checked(page.timer_buttons), [15])
        self.assertFalse(svc.timer_active)
        self.assertEqual(svc.remaining_seconds(), 0.0)
        self.assertEqual(page.timer_readout.text(), "15 min chosen")
        self.assertTrue(page.timer_button.isEnabled())
        self.assertEqual(page.timer_button.text(), "Start sleep timer")
        self.assertFalse(page.stop_timer_button.isEnabled())
        self.assertEqual(page.live_pill.text(), "LIVE")
        self.assertEqual(win.toast.text(), "Ambient scene \u2014 Ocean Drift")  # still no new toast
        self.assertFalse(page.select_timer(7))
        self.assertEqual(svc.settings["timer_minutes"], 15)
        self.assertEqual(win.storage.get("ambient_settings"), {"scene": "Ocean Drift", "sound": "Soft rain", "breathe": True, "timer_minutes": 15})
        expected_json = {"scene": "Ocean Drift", "sound": "Soft rain", "breathe": True, "timer_minutes": 15}
        self.assertEqual(json.loads(self.store_path.read_text(encoding="utf-8"))["ambient_settings"], expected_json)

        # A fresh window restores preferences and applies the saved sound when shown. Timers are runtime-only.
        restored = self._reload(start_page=None)
        self.assertEqual(restored.current_page_key, "ambient")
        rs = restored.ambient
        rp = restored.ambient_page
        self.assertEqual(rs.settings, expected_json)
        self.assertFalse(rs.timer_active)
        self.assertFalse(rs.expired)
        self.assertEqual(restored.sound.current_ambient, "ambient_soft_rain.wav")
        self.assertEqual((rp.scene_title.text(), rp.scene_tagline.text()), ("Ocean Drift", "Moonlit swell breathing at the shore"))
        self.assertEqual((rp.scene.scene, rp.scene.breathe), ("Ocean Drift", True))
        self.assertEqual(self._checked(rp.scene_buttons), ["Ocean Drift"])
        self.assertEqual(self._checked(rp.sound_buttons), ["Soft rain"])
        self.assertTrue(rp.breathe_switch.isChecked())
        self.assertEqual(self._checked(rp.timer_buttons), [15])
        self.assertEqual(rp.timer_readout.text(), "15 min chosen")
        self.assertTrue(rp.timer_button.isEnabled())
        self.assertEqual(rp.timer_button.text(), "Start sleep timer")
        self.assertFalse(rp.stop_timer_button.isEnabled())
        self.assertEqual(rp.live_pill.text(), "LIVE")

    def test_timer_lifecycle_restart_cancel_and_global_expiry(self) -> None:
        win, page = self._open()
        svc = win.ambient
        sound = win.sound

        # No length chosen: disabled button and a guarding direct call.
        self.assertFalse(page.timer_button.isEnabled())
        page.toggle_sleep_timer()
        self._pump()
        self.assertEqual(win.toast.text(), "Choose 5, 15, 30 or 60 minutes for the sleep timer first.")
        self.assertFalse(svc.timer_active)
        self.assertEqual(page.timer_readout.text(), "Off")
        self.assertEqual(page.live_pill.text(), "LIVE")
        self.assertIsNone(sound.current_ambient)

        # Start some ambience, then stage five minutes.
        page.sound_buttons["Soft rain"].click()
        self._pump()
        self.assertEqual((win.toast.text(), sound.current_ambient), ("Ambient sound \u2014 Soft rain", "ambient_soft_rain.wav"))
        page.timer_buttons[5].click()
        self._pump()
        self.assertEqual(svc.settings["timer_minutes"], 5)
        self.assertFalse(svc.timer_active)
        self.assertEqual(page.timer_readout.text(), "5 min chosen")
        self.assertTrue(page.timer_button.isEnabled())
        self.assertEqual(page.timer_button.text(), "Start sleep timer")
        self.assertEqual(page.live_pill.text(), "LIVE")
        self.assertEqual(win.toast.text(), "Ambient sound \u2014 Soft rain")

        # Start: full 5:00 countdown, FADING pill, restart action and Cancel enabled; sound stays as chosen.
        page.timer_button.click()
        self._pump()
        self.assertTrue(svc.timer_active)
        self.assertFalse(svc.expired)
        self.assertEqual(svc.remaining_seconds(), 300.0)
        self.assertEqual(page.timer_readout.text(), "Fading in 05:00")
        self.assertEqual(page.timer_button.text(), "Restart timer")
        self.assertTrue(page.timer_button.isEnabled())
        self.assertTrue(page.stop_timer_button.isEnabled())
        self.assertEqual(page.live_pill.text(), "FADING")
        self.assertEqual(win.toast.text(), "Sleep timer set for 5 minutes. The sound layer will stop when it ends.")
        self.assertEqual(sound.current_ambient, "ambient_soft_rain.wav")
        self.assertEqual(sound.ambient_history, ["ambient_soft_rain.wav"])
        self.assertEqual(win.storage.get("ambient_settings")["timer_minutes"], 5)

        # Tick one second: readout refreshes on a changed second and the ambient scene advances.
        phase_before = page.scene.phase
        self._advance(1)
        self._tick()
        self.assertEqual(page.timer_readout.text(), "Fading in 04:59")
        self.assertEqual(page._last_second, self.alarm_now[0].second)
        self.assertEqual(page.scene.now, self.alarm_now[0])
        self.assertEqual(page.scene.phase, phase_before)  # reduced motion: no phase advance
        self.assertEqual(svc.remaining_seconds(), 299.0)
        self.assertEqual(win.toast.text(), "Sleep timer set for 5 minutes. The sound layer will stop when it ends.")
        # Same-second ticks do no readout work.
        page.timer_readout.setText("sentinel")
        self._tick()
        self.assertEqual(page.timer_readout.text(), "sentinel")
        self._advance(59)
        self._tick()
        self.assertEqual(page.timer_readout.text(), "Fading in 04:00")
        self.assertEqual(svc.remaining_seconds(), 240.0)
        self.assertFalse(svc.expired)
        self.assertEqual(sound.current_ambient, "ambient_soft_rain.wav")

        # Restart while active resets to the full duration instead of cancelling.
        page.timer_button.click()
        self._pump()
        self.assertTrue(svc.timer_active)
        self.assertEqual(svc.remaining_seconds(), 300.0)
        self.assertEqual(page.timer_readout.text(), "Fading in 05:00")
        self.assertEqual(win.toast.text(), "Sleep timer restarted for 5 minutes.")
        self.assertEqual(page.timer_button.text(), "Restart timer")
        self.assertEqual(page.live_pill.text(), "FADING")
        self.assertEqual(sound.current_ambient, "ambient_soft_rain.wav")
        self.assertEqual(sound.ambient_history, ["ambient_soft_rain.wav"])

        # Choosing another length while running cancels the countdown but never stops the sound.
        page.timer_buttons[15].click()
        self._pump()
        self.assertEqual(svc.settings["timer_minutes"], 15)
        self.assertFalse(svc.timer_active)
        self.assertFalse(svc.expired)
        self.assertEqual(svc.remaining_seconds(), 0.0)
        self.assertEqual(self._checked(page.timer_buttons), [15])
        self.assertEqual(page.timer_readout.text(), "15 min chosen")
        self.assertEqual(page.timer_button.text(), "Start sleep timer")
        self.assertTrue(page.timer_button.isEnabled())
        self.assertFalse(page.stop_timer_button.isEnabled())
        self.assertEqual(page.live_pill.text(), "LIVE")
        self.assertEqual(win.toast.text(), "Sleep timer cancelled \u2014 choose Start to begin a new countdown.")
        self.assertEqual(sound.current_ambient, "ambient_soft_rain.wav")
        self.assertEqual(sound.ambient_history, ["ambient_soft_rain.wav"])

        # Start the 15 minute timer, then Cancel: sound continues; cancelling again is a quiet no-op.
        page.timer_button.click()
        self._pump()
        self.assertTrue(svc.timer_active)
        self.assertEqual(svc.remaining_seconds(), 900.0)
        self.assertEqual(page.timer_readout.text(), "Fading in 15:00")
        self.assertEqual(win.toast.text(), "Sleep timer set for 15 minutes. The sound layer will stop when it ends.")
        page.stop_timer_button.click()
        self._pump()
        self.assertFalse(svc.timer_active)
        self.assertFalse(svc.expired)
        self.assertEqual(page.timer_readout.text(), "15 min chosen")
        self.assertEqual(page.timer_button.text(), "Start sleep timer")
        self.assertTrue(page.timer_button.isEnabled())
        self.assertFalse(page.stop_timer_button.isEnabled())
        self.assertEqual(page.live_pill.text(), "LIVE")
        self.assertEqual(win.toast.text(), "Sleep timer cancelled.")
        self.assertEqual(sound.current_ambient, "ambient_soft_rain.wav")
        self.assertEqual(sound.ambient_history, ["ambient_soft_rain.wav"])
        page.stop_timer_button.click()  # disabled: nothing happens
        page.stop_sleep_timer()  # direct call while inactive: still a quiet refresh
        self._pump()
        self.assertEqual(win.toast.text(), "Sleep timer cancelled.")
        self.assertEqual(sound.current_ambient, "ambient_soft_rain.wav")

        # Starting again counts down; the Off chip cancels a running timer and keeps sound playing.
        page.timer_button.click()
        self._pump()
        self.assertTrue(svc.timer_active)
        self.assertEqual(page.timer_readout.text(), "Fading in 15:00")
        self._advance(10)
        self._tick()
        self.assertEqual(page.timer_readout.text(), "Fading in 14:50")
        page.timer_buttons[0].click()
        self._pump()
        self.assertEqual(svc.settings["timer_minutes"], 0)
        self.assertFalse(svc.timer_active)
        self.assertEqual(page.timer_readout.text(), "Off")
        self.assertEqual(page.live_pill.text(), "LIVE")
        self.assertFalse(page.timer_button.isEnabled())
        self.assertFalse(page.stop_timer_button.isEnabled())
        self.assertEqual(win.toast.text(), "Sleep timer cancelled \u2014 choose Start to begin a new countdown.")
        self.assertEqual(sound.current_ambient, "ambient_soft_rain.wav")
        self.assertEqual(sound.ambient_history, ["ambient_soft_rain.wav"])

        # Five minute timer, then leave Ambient: the timer is global and expires while on Time Portal.
        page.timer_buttons[5].click()
        page.timer_button.click()
        self._pump()
        self.assertTrue(svc.timer_active)
        self.assertEqual(win.toast.text(), "Sleep timer set for 5 minutes. The sound layer will stop when it ends.")
        self.assertTrue(win.set_page("portal", animate=False))
        self._advance(299)
        self._tick()
        self.assertTrue(svc.timer_active)
        self.assertFalse(svc.expired)
        self.assertEqual(svc.remaining_seconds(), 1.0)
        self.assertEqual(sound.current_ambient, "ambient_soft_rain.wav")
        self.assertEqual(win.toast.text(), "Sleep timer set for 5 minutes. The sound layer will stop when it ends.")
        self._advance(1)
        self._tick()
        self.assertFalse(svc.timer_active)
        self.assertTrue(svc.expired)
        self.assertEqual(svc.remaining_seconds(), 0.0)
        self.assertIsNone(sound.current_ambient)
        self.assertEqual(sound.ambient_history, ["ambient_soft_rain.wav", None])
        self.assertEqual(page.timer_readout.text(), "5 min chosen")
        self.assertEqual(page.timer_button.text(), "Start sleep timer")
        self.assertTrue(page.timer_button.isEnabled())
        self.assertFalse(page.stop_timer_button.isEnabled())
        self.assertEqual(page.live_pill.text(), "LIVE")
        self.assertEqual(win.toast.text(), "Sleep timer ended \u2014 ambient sound stopped. Your scene remains in view.")
        self.assertEqual(page.scene.scene, "Aurora Veil")  # the scene itself remains selected and visible
        self.assertEqual(win.storage.get("ambient_settings")["sound"], "Soft rain")  # preference retained
        # Expiry fires exactly once.
        self._tick()
        self.assertEqual(sound.ambient_history, ["ambient_soft_rain.wav", None])
        self.assertTrue(svc.expired)
        self.assertEqual(win.toast.text(), "Sleep timer ended \u2014 ambient sound stopped. Your scene remains in view.")

        # Reopening Ambient after expiry must not auto-resume the saved sound.
        self.assertTrue(win.set_page("ambient", animate=False))
        self._pump()
        self.assertTrue(svc.expired)
        self.assertIsNone(sound.current_ambient)
        self.assertEqual(sound.ambient_history, ["ambient_soft_rain.wav", None])
        self.assertEqual(self._checked(page.sound_buttons), ["Soft rain"])  # saved preference still shown
        self.assertEqual(page.timer_readout.text(), "5 min chosen")
        self.assertEqual(win.toast.text(), "Sleep timer ended \u2014 ambient sound stopped. Your scene remains in view.")
        self._advance(10)
        self._tick()
        self.assertIsNone(sound.current_ambient)
        self.assertEqual(sound.ambient_history, ["ambient_soft_rain.wav", None])

        # Starting a new timer is an explicit listening choice: the saved sound resumes with it.
        page.timer_button.click()
        self._pump()
        self.assertTrue(svc.timer_active)
        self.assertFalse(svc.expired)
        self.assertEqual(svc.remaining_seconds(), 300.0)
        self.assertEqual(page.timer_readout.text(), "Fading in 05:00")
        self.assertEqual(win.toast.text(), "Sleep timer set for 5 minutes. The sound layer will stop when it ends.")
        self.assertEqual(sound.current_ambient, "ambient_soft_rain.wav")
        self.assertEqual(sound.ambient_history, ["ambient_soft_rain.wav", None, "ambient_soft_rain.wav"])
        # Cancelling that timer leaves the resumed ambience playing.
        page.stop_timer_button.click()
        self._pump()
        self.assertFalse(svc.timer_active)
        self.assertEqual(win.toast.text(), "Sleep timer cancelled.")
        self.assertEqual(sound.current_ambient, "ambient_soft_rain.wav")
        self.assertEqual(sound.ambient_history[:3], ["ambient_soft_rain.wav", None, "ambient_soft_rain.wav"])

        # A second expiry stops it again; this time an explicit new sound selection resumes playback.
        page.timer_button.click()
        self._pump()
        self.assertEqual(sound.ambient_history, ["ambient_soft_rain.wav", None, "ambient_soft_rain.wav"])
        self._advance(300)
        self._tick()
        self.assertTrue(svc.expired)
        self.assertIsNone(sound.current_ambient)
        self.assertEqual(sound.ambient_history, ["ambient_soft_rain.wav", None, "ambient_soft_rain.wav", None])
        self.assertEqual(win.toast.text(), "Sleep timer ended \u2014 ambient sound stopped. Your scene remains in view.")
        # Hidden-then-shown round trip still refuses to auto-resume.
        self.assertTrue(win.set_page("portal", animate=False))
        self.assertTrue(win.set_page("ambient", animate=False))
        self._pump()
        self.assertIsNone(sound.current_ambient)
        self.assertEqual(sound.ambient_history, ["ambient_soft_rain.wav", None, "ambient_soft_rain.wav", None])
        # Explicitly choosing a sound clears the expiry flag and starts the new layer.
        page.sound_buttons["Brown noise"].click()
        self._pump()
        self.assertFalse(svc.expired)
        self.assertEqual(svc.settings["sound"], "Brown noise")
        self.assertEqual(self._checked(page.sound_buttons), ["Brown noise"])
        self.assertEqual(sound.current_ambient, "ambient_brown.wav")
        self.assertEqual(win.toast.text(), "Ambient sound \u2014 Brown noise")
        self.assertEqual(sound.ambient_history, ["ambient_soft_rain.wav", None, "ambient_soft_rain.wav", None, "ambient_brown.wav"])
        self.assertFalse(svc.timer_active)
        self.assertEqual(page.timer_readout.text(), "5 min chosen")

    def test_sleep_timer_never_overwrites_focus_ambience_and_resumes_after(self) -> None:
        win, page = self._open()
        focus_svc = win.focus
        focus_page = win.focus_page
        ambient = win.ambient
        sound = win.sound

        # Ambient preference: Soft rain.
        page.sound_buttons["Soft rain"].click()
        self._pump()
        self.assertEqual(sound.current_ambient, "ambient_soft_rain.wav")
        self.assertEqual(sound.ambient_history, ["ambient_soft_rain.wav"])
        self.assertEqual(ambient.settings["sound"], "Soft rain")

        # Focus configured with a different ambience owns the audio channel once started.
        focus_svc.update_settings(ambient_sound="Brown noise")
        win.on_focus_changed()
        self._pump()
        self.assertEqual(focus_svc.settings["ambient_sound"], "Brown noise")
        self.assertEqual(win.ambient.settings["sound"], "Soft rain")
        self.assertEqual(win.sound.current_ambient, "ambient_soft_rain.wav")
        focus_page.start_button.click()
        self._pump()
        self.assertTrue(focus_svc.active)
        self.assertEqual(focus_svc.phase, PHASE_FOCUS)
        self.assertAlmostEqual(focus_svc.remaining_seconds(), 1800.0, places=6)
        self.assertEqual(win.toast.text(), "Focus period started \u2014 30 minutes of quiet momentum.")
        self.assertEqual(sound.current_ambient, "ambient_brown.wav")
        self.assertEqual(sound.ambient_history, ["ambient_soft_rain.wav", "ambient_brown.wav"])

        # Visiting Ambient while Focus is active must not apply the saved Soft rain over Focus's Brown noise.
        self.assertTrue(win.set_page("portal", animate=False))
        self.assertTrue(win.set_page("ambient", animate=False))
        self._pump()
        self.assertEqual(sound.current_ambient, "ambient_brown.wav")
        self.assertEqual(sound.ambient_history, ["ambient_soft_rain.wav", "ambient_brown.wav"])
        self.assertEqual(self._checked(page.sound_buttons), ["Soft rain"])
        self.assertEqual(page.scene.scene, "Aurora Veil")
        self.assertFalse(ambient.timer_active)

        # Staging and starting a sleep timer during Focus also leaves Focus's ambience alone.
        page.timer_buttons[5].click()
        self._pump()
        self.assertEqual(ambient.settings["timer_minutes"], 5)
        self.assertEqual(page.timer_readout.text(), "5 min chosen")
        self.assertEqual(win.toast.text(), "Focus period started \u2014 30 minutes of quiet momentum.")
        page.timer_button.click()
        self._pump()
        self.assertTrue(ambient.timer_active)
        self.assertEqual(ambient.remaining_seconds(), 300.0)
        self.assertEqual(page.timer_readout.text(), "Fading in 05:00")
        self.assertEqual(page.live_pill.text(), "FADING")
        self.assertEqual(win.toast.text(), "Sleep timer set for 5 minutes. The sound layer will stop when it ends.")
        self.assertEqual(sound.current_ambient, "ambient_brown.wav")  # not overwritten by Soft rain
        self.assertEqual(sound.ambient_history, ["ambient_soft_rain.wav", "ambient_brown.wav"])
        self.assertTrue(focus_svc.active)
        self.assertEqual(win.ambient.settings["sound"], "Soft rain")

        # Re-showing Ambient mid-countdown keeps both the timer and Focus's audio channel.
        self.assertTrue(win.set_page("portal", animate=False))
        self.assertTrue(win.set_page("ambient", animate=False))
        self._pump()
        self.assertTrue(ambient.timer_active)
        self.assertEqual(page.timer_readout.text(), "Fading in 05:00")
        self.assertEqual(sound.current_ambient, "ambient_brown.wav")
        self._advance(60)
        self._tick()
        self.assertEqual(page.timer_readout.text(), "Fading in 04:00")
        self.assertTrue(focus_svc.active)
        self.assertAlmostEqual(focus_svc.remaining_seconds(), 1740.0, places=6)
        self.assertEqual(sound.current_ambient, "ambient_brown.wav")
        self.assertEqual(win.sound.backend_name, "dummy")

        # Cancelling the sleep timer does not disturb the Focus ambience either.
        page.stop_timer_button.click()
        self._pump()
        self.assertFalse(ambient.timer_active)
        self.assertEqual(page.timer_readout.text(), "5 min chosen")
        self.assertEqual(win.toast.text(), "Sleep timer cancelled.")
        self.assertEqual(sound.current_ambient, "ambient_brown.wav")
        self.assertEqual(sound.ambient_history, ["ambient_soft_rain.wav", "ambient_brown.wav"])
        self.assertTrue(focus_svc.active)

        # Ending Focus releases the channel and stops its ambience.
        focus_page.end_button.click()
        self._pump()
        self.assertFalse(focus_svc.active)
        self.assertIsNone(sound.current_ambient)
        self.assertEqual(sound.ambient_history, ["ambient_soft_rain.wav", "ambient_brown.wav", None])
        self.assertTrue(win.toast.text().startswith("Session complete \u2014 "))
        self.assertFalse(ambient.expired)

        # With Focus no longer owning the channel, starting a timer now applies Ambient's own saved sound.
        page.timer_button.click()
        self._pump()
        self.assertTrue(ambient.timer_active)
        self.assertFalse(ambient.expired)
        self.assertEqual(ambient.remaining_seconds(), 300.0)
        self.assertEqual(page.timer_readout.text(), "Fading in 05:00")
        self.assertEqual(page.live_pill.text(), "FADING")
        self.assertEqual(win.toast.text(), "Sleep timer set for 5 minutes. The sound layer will stop when it ends.")
        self.assertEqual(sound.current_ambient, "ambient_soft_rain.wav")
        self.assertEqual(sound.ambient_history, ["ambient_soft_rain.wav", "ambient_brown.wav", None, "ambient_soft_rain.wav"])


# ============================================================================
# 10 - Custom Clock Studio
# ============================================================================
class StudioTests(GuiTestCase):
    def _open(self):
        win = self.win
        page = win.studio_page
        win.set_page("studio", animate=False)
        self._pump()
        return win, page

    @staticmethod
    def _checked(buttons: dict) -> list:
        return [key for key, button in buttons.items() if button.isChecked()]

    def test_defaults_faces_palettes_options_glow_and_persistence(self) -> None:
        win, page = self._open()
        svc = win.studio
        self.assertIs(page.service, svc)
        self.assertEqual(svc.settings, dict(STUDIO_DEFAULTS))
        self.assertEqual(svc.settings, {"face": "Orbital", "palette": "Aurora", "show_seconds": True, "show_date": True,
                                        "show_numerals": True, "glow": 78})
        self.assertEqual(svc.presets, {})
        self.assertEqual(svc.list_presets(), [])
        self.assertEqual(FACES, ("Orbital", "Aurum", "Celestial", "Minimal", "Roman"))
        self.assertEqual(list(PALETTES), ["Aurora", "Solar", "Rose", "Verdant", "Mono"])

        # Controls mirror the shipped Orbital / Aurora design.
        self.assertEqual(list(page.face_buttons), list(FACES))
        self.assertEqual([b.text() for b in page.face_buttons.values()], list(FACES))
        self.assertEqual(self._checked(page.face_buttons), ["Orbital"])
        self.assertEqual(list(page.palette_buttons), list(PALETTES))
        for name, chip in page.palette_buttons.items():
            self.assertEqual(chip.name, name)
            self.assertEqual(chip.colors, PALETTES[name])
            self.assertTrue(chip.isCheckable())
        self.assertEqual(self._checked(page.palette_buttons), ["Aurora"])
        self.assertEqual(page.palette_caption.text(), "Aurora \u00b7 selected")
        self.assertEqual(list(page.toggle_switches), ["show_seconds", "show_date", "show_numerals"])
        self.assertTrue(all(switch.isChecked() for switch in page.toggle_switches.values()))
        self.assertEqual([switch.accessibleName() for switch in page.toggle_switches.values()],
                         ["Seconds", "Date", "Numerals"])
        self.assertEqual((page.glow_slider.minimum(), page.glow_slider.maximum(), page.glow_slider.value()),
                         (0, 100, 78))
        self.assertEqual(page.glow_value.text(), "78%")
        self.assertEqual(page.preset_count.text(), "0 / 12")
        self.assertEqual(page.preset_combo.count(), 0)
        self.assertFalse(page.preset_combo.isEnabled())
        self.assertEqual(page.preset_combo.placeholderText(), "No presets saved yet")
        self.assertFalse(page.apply_preset_button.isEnabled())
        self.assertFalse(page.delete_preset_button.isEnabled())
        self.assertEqual(page.preset_name_edit.maxLength(), MAX_PRESET_NAME)
        self.assertEqual(page.preset_name_edit.maxLength(), 32)
        self.assertEqual(page.preset_name_edit.placeholderText(), "Name this look \u2014 Midnight glass, Golden hour\u2026")
        self.assertEqual((page.status_label.text(), page._status), ("", ""))
        self.assertEqual(page.preview.settings, svc.settings)
        self.assertEqual(page.preview.palette, PALETTES["Aurora"])
        self.assertIsNot(page.preview.settings, svc.settings)  # preview holds its own snapshot
        toast_before = win.toast.text()

        # Face chip: applies immediately to preview, selection, state and storage.
        page.face_buttons["Aurum"].click()
        self._pump()
        self.assertEqual(svc.settings["face"], "Aurum")
        self.assertEqual(page.preview.settings["face"], "Aurum")
        self.assertEqual(page.preview.palette, PALETTES["Aurora"])
        self.assertEqual(self._checked(page.face_buttons), ["Aurum"])
        self.assertEqual(page.status_label.text(), "Aurum face applied.")
        self.assertEqual(page.status_label.property("role"), "caption")
        self.assertEqual(page._status, "Aurum face applied.")
        self.assertEqual(win.toast.text(), toast_before)
        self.assertEqual(win.storage.get("studio_settings")["face"], "Aurum")
        self.assertEqual(svc.settings["palette"], "Aurora")

        # Invalid face is rejected without changing design or preview.
        self.assertFalse(page.set_face("Sundial"))
        self.assertEqual(page.status_label.text(), "Unknown clock face: Sundial")
        self.assertEqual(page.status_label.property("role"), "error")
        self.assertEqual(svc.settings["face"], "Aurum")
        self.assertEqual(page.preview.settings["face"], "Aurum")
        self.assertEqual(self._checked(page.face_buttons), ["Aurum"])

        # Palette chip updates preview, caption, selection and state.
        page.palette_buttons["Solar"].click()
        self._pump()
        self.assertEqual(svc.settings["palette"], "Solar")
        self.assertEqual(page.preview.palette, PALETTES["Solar"])
        self.assertEqual(page.preview.settings["palette"], "Solar")
        self.assertEqual(self._checked(page.palette_buttons), ["Solar"])
        self.assertEqual(page.palette_caption.text(), "Solar \u00b7 selected")
        self.assertEqual(page.status_label.text(), "Solar palette applied.")
        self.assertEqual(page.status_label.property("role"), "caption")
        self.assertEqual(svc.settings["face"], "Aurum")
        self.assertEqual(win.toast.text(), toast_before)
        self.assertEqual(win.storage.get("studio_settings")["palette"], "Solar")
        self.assertFalse(page.set_palette("Neon"))
        self.assertEqual(page.status_label.text(), "Unknown palette: Neon")
        self.assertEqual(page.status_label.property("role"), "error")
        self.assertEqual(svc.settings["palette"], "Solar")
        self.assertEqual(page.preview.palette, PALETTES["Solar"])
        self.assertEqual(self._checked(page.palette_buttons), ["Solar"])

        # Option switches apply instantly and report "Design updated."
        page.toggle_switches["show_seconds"].click()
        self._pump()
        self.assertFalse(svc.settings["show_seconds"])
        self.assertFalse(page.toggle_switches["show_seconds"].isChecked())
        self.assertFalse(page.preview.settings["show_seconds"])
        self.assertTrue(page.preview.settings["show_date"])
        self.assertEqual(page.status_label.text(), "Design updated.")
        self.assertEqual(page.status_label.property("role"), "caption")
        page.toggle_switches["show_date"].click()
        self._pump()
        self.assertFalse(svc.settings["show_date"])
        self.assertFalse(page.preview.settings["show_date"])
        page.toggle_switches["show_date"].click()
        self._pump()
        self.assertTrue(svc.settings["show_date"])
        self.assertTrue(page.preview.settings["show_date"])
        page.toggle_switches["show_numerals"].click()
        self._pump()
        self.assertFalse(svc.settings["show_numerals"])
        self.assertFalse(page.preview.settings["show_numerals"])
        self.assertTrue(page.toggle_switches["show_date"].isChecked())
        self.assertEqual(svc.settings["show_seconds"], False)
        self.assertEqual(win.toast.text(), toast_before)
        self.assertFalse(page.set_option("show_dust", True))
        self.assertEqual(svc.settings["show_numerals"], False)
        self.assertNotIn("show_dust", svc.settings)
        self.assertEqual(page.status_label.text(), "Design updated.")

        # Glow slider is live and its readout follows the value; it does not clobber the status.
        page.glow_slider.setValue(0)
        self._pump()
        self.assertEqual(svc.settings["glow"], 0)
        self.assertEqual(page.glow_value.text(), "0%")
        self.assertEqual(page.preview.settings["glow"], 0)
        self.assertEqual(page.status_label.text(), "Design updated.")
        page.glow_slider.setValue(64)
        self._pump()
        self.assertEqual(svc.settings["glow"], 64)
        self.assertEqual(page.glow_value.text(), "64%")
        self.assertEqual(page.preview.settings["glow"], 64)
        self.assertEqual(page.status_label.text(), "Design updated.")
        self.assertEqual(win.toast.text(), toast_before)

        expected = {"face": "Aurum", "palette": "Solar", "show_seconds": False, "show_date": True,
                    "show_numerals": False, "glow": 64}
        self.assertEqual(svc.settings, expected)
        self.assertEqual(win.storage.get("studio_settings"), expected)
        self.assertEqual(win.storage.get("studio_presets"), {})
        raw = json.loads(self.store_path.read_text(encoding="utf-8"))
        self.assertEqual(raw["studio_settings"], expected)
        self.assertEqual(raw["studio_presets"], {})

        # Every design choice and the palette itself survive a fresh window.
        restored = self._reload(start_page=None)
        self.assertEqual(restored.current_page_key, "studio")
        rs = restored.studio
        rp = restored.studio_page
        self.assertEqual(rs.settings, expected)
        self.assertEqual(rs.presets, {})
        self.assertEqual(self._checked(rp.face_buttons), ["Aurum"])
        self.assertEqual(self._checked(rp.palette_buttons), ["Solar"])
        self.assertEqual(rp.palette_caption.text(), "Solar \u00b7 selected")
        self.assertFalse(rp.toggle_switches["show_seconds"].isChecked())
        self.assertTrue(rp.toggle_switches["show_date"].isChecked())
        self.assertFalse(rp.toggle_switches["show_numerals"].isChecked())
        self.assertEqual((rp.glow_slider.value(), rp.glow_value.text()), (64, "64%"))
        self.assertEqual(rp.preview.settings, expected)
        self.assertEqual(rp.preview.palette, PALETTES["Solar"])
        self.assertEqual(rp.status_label.text(), "")
        self.assertEqual(rp.preset_count.text(), "0 / 12")
        self.assertFalse(rp.apply_preset_button.isEnabled())

    def test_presets_save_validation_capacity_apply_overwrite_reload_and_delete(self) -> None:
        win, page = self._open()
        svc = win.studio
        initial_toast = win.toast.text()

        # Empty library: applying/deleting are refused, buttons are disabled, and nothing is stored.
        self.assertFalse(page.apply_selected_preset())
        self.assertEqual(page.status_label.text(), "No preset selected.")
        self.assertEqual(page.status_label.property("role"), "error")
        self.assertFalse(page.delete_selected_preset())
        self.assertEqual(page.status_label.text(), "No preset selected to delete.")
        self.assertEqual(page.status_label.property("role"), "error")
        self.assertEqual(svc.presets, {})

        # Blank name is rejected inline; the typed text is left for correction and no preset is saved.
        page.preset_name_edit.setText("   ")
        page.save_preset_button.click()
        self._pump()
        self.assertEqual(page.status_label.text(), "Name the preset before saving")
        self.assertEqual(page.status_label.property("role"), "error")
        self.assertEqual(page.preset_name_edit.text(), "   ")
        self.assertEqual(svc.presets, {})
        self.assertEqual(win.toast.text(), initial_toast)
        self.assertEqual(page.preset_count.text(), "0 / 12")

        # Design A: Celestial face, Rose palette, seconds/date hidden, glow 35.
        page.face_buttons["Celestial"].click()
        page.palette_buttons["Rose"].click()
        page.toggle_switches["show_seconds"].click()
        page.toggle_switches["show_date"].click()
        page.glow_slider.setValue(35)
        self._pump()
        design_a = {"face": "Celestial", "palette": "Rose", "show_seconds": False, "show_date": False,
                    "show_numerals": True, "glow": 35}
        self.assertEqual(svc.settings, design_a)
        self.assertEqual(page.preview.settings, design_a)
        self.assertEqual(page.preview.palette, PALETTES["Rose"])

        # Saving collapses surrounding/repeated whitespace, clears the input and selects the saved preset.
        page.preset_name_edit.setText("  Midnight   Orchid  ")
        page.save_preset_button.click()
        self._pump()
        self.assertEqual(page.status_label.text(), "Saved \u201cMidnight Orchid\u201d.")
        self.assertEqual(page.status_label.property("role"), "caption")
        self.assertEqual(win.toast.text(), "Studio preset \u201cMidnight Orchid\u201d saved")
        self.assertEqual(page.preset_name_edit.text(), "")
        self.assertEqual(page.preset_count.text(), "1 / 12")
        self.assertEqual(page.preset_combo.count(), 1)
        self.assertEqual(page.preset_combo.currentText(), "Midnight Orchid")
        self.assertTrue(page.preset_combo.isEnabled())
        self.assertTrue(page.apply_preset_button.isEnabled())
        self.assertTrue(page.delete_preset_button.isEnabled())
        self.assertEqual(svc.presets, {"Midnight Orchid": design_a})
        self.assertEqual(svc.settings, design_a)
        self.assertEqual(page.preset_combo.currentText(), svc.list_presets()[0])
        self.assertEqual(win.storage.get("studio_presets"), {"Midnight Orchid": design_a})

        # A very long name is clipped to the 32-character limit.
        long_raw = "L" * 40
        long_name = "L" * 32
        page.preset_name_edit.setText(long_raw)
        self.assertEqual(page.preset_name_edit.text(), long_name)
        page.save_preset_button.click()
        self._pump()
        self.assertEqual(page.status_label.text(), f"Saved \u201c{long_name}\u201d.")
        self.assertEqual(svc.list_presets(), ["Midnight Orchid", long_name])
        self.assertEqual(page.preset_count.text(), "2 / 12")
        self.assertEqual(page.preset_combo.currentText(), long_name)
        self.assertEqual(win.toast.text(), f"Studio preset \u201c{long_name}\u201d saved")

        # Deleting the selected preset removes only that preset; the design stays and no toast fires.
        toast_before = win.toast.text()
        page.delete_preset_button.click()
        self._pump()
        self.assertEqual(page.status_label.text(), f"Deleted \u201c{long_name}\u201d.")
        self.assertEqual(page.status_label.property("role"), "caption")
        self.assertEqual(win.toast.text(), toast_before)
        self.assertEqual(svc.list_presets(), ["Midnight Orchid"])
        self.assertEqual(page.preset_count.text(), "1 / 12")
        self.assertEqual(page.preset_combo.count(), 1)
        self.assertEqual(page.preset_combo.currentText(), "Midnight Orchid")
        self.assertEqual(svc.settings, design_a)

        # Design B is different on every kind of control.
        page.face_buttons["Roman"].click()
        page.palette_buttons["Verdant"].click()
        page.toggle_switches["show_seconds"].click()
        page.toggle_switches["show_date"].click()
        page.toggle_switches["show_numerals"].click()
        page.glow_slider.setValue(90)
        self._pump()
        design_b = {"face": "Roman", "palette": "Verdant", "show_seconds": True, "show_date": True,
                    "show_numerals": False, "glow": 90}
        self.assertEqual(svc.settings, design_b)
        self.assertEqual(page.preview.settings, design_b)
        self.assertEqual(page.preview.palette, PALETTES["Verdant"])

        # Applying the saved preset snapshots back design A across service, preview and controls.
        page.preset_combo.setCurrentText("Midnight Orchid")
        page.apply_preset_button.click()
        self._pump()
        self.assertEqual(page.status_label.text(), "Applied \u201cMidnight Orchid\u201d.")
        self.assertEqual(page.status_label.property("role"), "caption")
        self.assertEqual(win.toast.text(), "\u201cMidnight Orchid\u201d applied to your clock")
        self.assertEqual(svc.settings, design_a)
        self.assertEqual(page.preview.settings, design_a)
        self.assertEqual(page.preview.palette, PALETTES["Rose"])
        self.assertEqual(self._checked(page.face_buttons), ["Celestial"])
        self.assertEqual(self._checked(page.palette_buttons), ["Rose"])
        self.assertEqual(page.palette_caption.text(), "Rose \u00b7 selected")
        self.assertFalse(page.toggle_switches["show_seconds"].isChecked())
        self.assertFalse(page.toggle_switches["show_date"].isChecked())
        self.assertTrue(page.toggle_switches["show_numerals"].isChecked())
        self.assertEqual((page.glow_slider.value(), page.glow_value.text()), (35, "35%"))
        self.assertEqual(page.preset_count.text(), "1 / 12")

        # Fill all twelve slots through the save button.
        for index in range(2, MAX_PRESETS + 1):
            page.preset_name_edit.setText(f"Look {index:02d}")
            page.save_preset_button.click()
            self._pump()
            self.assertEqual(page.preset_count.text(), f"{index} / 12")
            self.assertEqual(page.preset_combo.currentText(), f"Look {index:02d}")
            self.assertEqual(svc.presets[f"Look {index:02d}"], design_a)
        self.assertEqual(page.preset_count.text(), "12 / 12")
        self.assertEqual(page.preset_combo.count(), MAX_PRESETS)
        self.assertEqual(svc.list_presets(), ["Midnight Orchid"] + [f"Look {i:02d}" for i in range(2, 13)])
        self.assertEqual(page.status_label.text(), "Saved \u201cLook 12\u201d.")
        self.assertEqual(win.toast.text(), "Studio preset \u201cLook 12\u201d saved")
        self.assertEqual(len(json.loads(self.store_path.read_text(encoding="utf-8"))["studio_presets"]), 12)

        # A new thirteenth name is refused with guidance; the library and input are intact.
        page.preset_name_edit.setText("One too many")
        page.save_preset_button.click()
        self._pump()
        self.assertEqual(page.status_label.text(), "The studio holds at most 12 presets")
        self.assertEqual(page.status_label.property("role"), "error")
        self.assertEqual(win.toast.text(), "Studio preset \u201cLook 12\u201d saved")
        self.assertEqual(page.preset_name_edit.text(), "One too many")
        self.assertEqual(page.preset_count.text(), "12 / 12")
        self.assertEqual(len(svc.presets), 12)
        self.assertNotIn("One too many", svc.presets)
        self.assertEqual(svc.settings, design_a)

        # Overwriting an existing name is allowed even at capacity and stores the current design.
        page.face_buttons["Roman"].click()
        page.palette_buttons["Verdant"].click()
        page.toggle_switches["show_seconds"].click()
        page.toggle_switches["show_date"].click()
        page.toggle_switches["show_numerals"].click()
        page.glow_slider.setValue(90)
        self._pump()
        self.assertEqual(svc.settings, design_b)
        page.preset_name_edit.setText("Look 02")
        page.save_preset_button.click()
        self._pump()
        self.assertEqual(page.status_label.text(), "Saved \u201cLook 02\u201d.")
        self.assertEqual(page.status_label.property("role"), "caption")
        self.assertEqual(win.toast.text(), "Studio preset \u201cLook 02\u201d saved")
        self.assertEqual(page.preset_count.text(), "12 / 12")
        self.assertEqual(svc.list_presets(), ["Midnight Orchid"] + [f"Look {i:02d}" for i in range(2, 13)])
        self.assertEqual(svc.presets["Look 02"], design_b)
        self.assertEqual(svc.presets["Midnight Orchid"], design_a)
        self.assertEqual(svc.presets["Look 12"], design_a)
        self.assertEqual(page.preset_combo.currentText(), "Look 02")
        self.assertEqual(page.preset_name_edit.text(), "")
        self.assertEqual(page.preview.settings, design_b)

        # Restart: both the live design (B) and all twelve presets survive.
        restored = self._reload(start_page=None)
        self.assertEqual(restored.current_page_key, "studio")
        rs = restored.studio
        rp = restored.studio_page
        expected_presets = {"Midnight Orchid": design_a, "Look 02": design_b}
        expected_presets.update({f"Look {i:02d}": design_a for i in range(3, 13)})
        self.assertEqual(rs.settings, design_b)
        self.assertEqual(rs.presets, expected_presets)
        self.assertEqual((rp.glow_slider.value(), rp.glow_value.text(), rp.preview.settings), (90, "90%", design_b))
        self.assertEqual(self._checked(rp.face_buttons), ["Roman"])
        self.assertEqual(self._checked(rp.palette_buttons), ["Verdant"])
        self.assertEqual(rp.palette_caption.text(), "Verdant \u00b7 selected")
        self.assertEqual(rp.toggle_switches["show_numerals"].isChecked(), False)
        self.assertEqual(rp.preset_count.text(), "12 / 12")
        self.assertEqual(rp.preset_combo.count(), 12)
        self.assertTrue(rp.preset_combo.isEnabled())
        self.assertEqual(rp.status_label.text(), "")

        # The restored preset with the overwritten design applies correctly.
        rp.preset_combo.setCurrentText("Look 02")
        rp.apply_preset_button.click()
        self._pump()
        self.assertEqual(rs.settings, design_b)
        self.assertEqual(rp.status_label.text(), "Applied \u201cLook 02\u201d.")
        self.assertEqual(restored.toast.text(), "\u201cLook 02\u201d applied to your clock")
        self.assertEqual(rp.preset_count.text(), "12 / 12")

        # Delete all presets through the UI; each delete is silent and the library empties cleanly.
        restored_toast = restored.toast.text()
        deleted = []
        while rp.preset_combo.count():
            current = rp.preset_combo.currentText()
            deleted.append(current)
            rp.delete_preset_button.click()
            self._pump()
            self.assertEqual(rp.status_label.text(), f"Deleted \u201c{current}\u201d.")
            self.assertEqual(rp.status_label.property("role"), "caption")
            self.assertEqual(restored.toast.text(), restored_toast)
        self.assertEqual(deleted, ["Look 02", "Midnight Orchid"] + [f"Look {i:02d}" for i in range(3, 13)])
        self.assertEqual(rs.presets, {})
        self.assertEqual(rs.settings, design_b)  # deleting presets never alters the current design
        self.assertEqual(rp.preset_count.text(), "0 / 12")
        self.assertEqual(rp.preset_combo.count(), 0)
        self.assertFalse(rp.preset_combo.isEnabled())
        self.assertEqual(rp.preset_combo.placeholderText(), "No presets saved yet")
        self.assertFalse(rp.apply_preset_button.isEnabled())
        self.assertFalse(rp.delete_preset_button.isEnabled())
        self.assertEqual(restored.toast.text(), restored_toast)
        raw = json.loads(restored.storage.path.read_text(encoding="utf-8"))
        self.assertEqual(raw["studio_presets"], {})
        self.assertEqual(raw["studio_settings"], design_b)
        self.assertFalse(rp.apply_selected_preset())
        self.assertEqual(rp.status_label.text(), "No preset selected.")
        self.assertEqual(rp.status_label.property("role"), "error")
        self.assertFalse(rp.delete_selected_preset())
        self.assertEqual(rp.status_label.text(), "No preset selected to delete.")
        self.assertEqual(rp.status_label.property("role"), "error")
        self.assertEqual(restored.toast.text(), restored_toast)

    def test_reset_restores_defaults_but_keeps_saved_presets(self) -> None:
        win, page = self._open()
        svc = win.studio

        # Spartan design and a preset capturing it.
        page.face_buttons["Minimal"].click()
        page.palette_buttons["Mono"].click()
        page.toggle_switches["show_seconds"].click()
        page.toggle_switches["show_date"].click()
        page.toggle_switches["show_numerals"].click()
        page.glow_slider.setValue(0)
        self._pump()
        spartan = {"face": "Minimal", "palette": "Mono", "show_seconds": False, "show_date": False,
                   "show_numerals": False, "glow": 0}
        self.assertEqual(svc.settings, spartan)
        page.preset_name_edit.setText("Spartan")
        page.save_preset_button.click()
        self._pump()
        self.assertEqual(svc.presets, {"Spartan": spartan})
        self.assertEqual(win.toast.text(), "Studio preset \u201cSpartan\u201d saved")

        # Move to a brighter, different design.
        page.face_buttons["Aurum"].click()
        page.palette_buttons["Solar"].click()
        page.toggle_switches["show_seconds"].click()
        page.toggle_switches["show_date"].click()
        page.glow_slider.setValue(55)
        self._pump()
        away = {"face": "Aurum", "palette": "Solar", "show_seconds": True, "show_date": True,
                "show_numerals": False, "glow": 55}
        self.assertEqual(svc.settings, away)

        # Reset: design returns to defaults, saved presets are not destroyed, and the reset is announced.
        page.reset_button.click()
        self._pump()
        self.assertEqual(svc.settings, dict(STUDIO_DEFAULTS))
        self.assertEqual(svc.presets, {"Spartan": spartan})
        self.assertEqual(page.status_label.text(), "Design reset to Orbital \u00b7 Aurora.")
        self.assertEqual(page.status_label.property("role"), "caption")
        self.assertEqual(win.toast.text(), "Clock design reset to its original look")
        self.assertEqual(self._checked(page.face_buttons), ["Orbital"])
        self.assertEqual(self._checked(page.palette_buttons), ["Aurora"])
        self.assertEqual(page.palette_caption.text(), "Aurora \u00b7 selected")
        self.assertTrue(all(switch.isChecked() for switch in page.toggle_switches.values()))
        self.assertEqual((page.glow_slider.value(), page.glow_value.text()), (78, "78%"))
        self.assertEqual(page.preview.settings, STUDIO_DEFAULTS)
        self.assertEqual(page.preview.palette, PALETTES["Aurora"])
        self.assertEqual(page.preset_count.text(), "1 / 12")
        self.assertEqual(page.preset_combo.currentText(), "Spartan")
        self.assertTrue(page.apply_preset_button.isEnabled())
        self.assertTrue(page.delete_preset_button.isEnabled())
        self.assertEqual(win.storage.get("studio_settings"), STUDIO_DEFAULTS)
        self.assertEqual(win.storage.get("studio_presets"), {"Spartan": spartan})

        # The surviving preset can still be applied, restoring every Spartan choice.
        page.apply_preset_button.click()
        self._pump()
        self.assertEqual(svc.settings, spartan)
        self.assertEqual(page.preview.settings, spartan)
        self.assertEqual(page.preview.palette, PALETTES["Mono"])
        self.assertEqual(self._checked(page.face_buttons), ["Minimal"])
        self.assertEqual(self._checked(page.palette_buttons), ["Mono"])
        self.assertFalse(any(switch.isChecked() for switch in page.toggle_switches.values()))
        self.assertEqual((page.glow_slider.value(), page.glow_value.text()), (0, "0%"))
        self.assertEqual(page.status_label.text(), "Applied \u201cSpartan\u201d.")
        self.assertEqual(win.toast.text(), "\u201cSpartan\u201d applied to your clock")
        self.assertEqual(svc.presets, {"Spartan": spartan})

        # The reset + surviving preset also survive a restart.
        restored = self._reload(start_page=None)
        self.assertEqual(restored.current_page_key, "studio")
        self.assertEqual(restored.studio.settings, spartan)
        self.assertEqual(restored.studio.presets, {"Spartan": spartan})
        self.assertEqual(restored.studio_page.preset_count.text(), "1 / 12")
        self.assertEqual(restored.studio_page.preview.settings, spartan)


# ============================================================================
# 11 - CHRONOS Intelligence (local deterministic assistant)
# ============================================================================
class AssistantTests(GuiTestCase):
    def _open(self):
        win = self.win
        page = win.assistant_page
        # The engine's clock follows the same injected clock as the alarm service.
        win.assistant._now_fn = lambda: self.alarm_now[0]
        win.set_page("assistant", animate=False)
        self._pump()
        return win, page

    def _send(self, page, text: str):
        page.input.setText(text)
        self.assertTrue(page.send_button.isEnabled(), f"Send stayed disabled for {text!r}")
        page.send_button.click()
        self._pump()
        return page._last_reply

    @staticmethod
    def _bubbles(page) -> list[_Bubble]:
        result = []
        for index in range(page.log_layout.count()):
            widget = page.log_layout.itemAt(index).widget()
            if isinstance(widget, _Bubble):
                result.append(widget)
        return result

    def test_honest_welcome_suggestions_plain_text_clear_and_persistence(self) -> None:
        win, page = self._open()
        self.assertIs(page.service, win.assistant)
        self.assertEqual(page._history, [])
        self.assertIsNone(page._last_reply)
        self.assertEqual(page._suggestions, list(SUGGESTIONS))
        self.assertEqual(MAX_HISTORY, 60)

        # The UI is explicit about what this is: a private, local, rule-based
        # intent engine with no model, account, key, telemetry or network call.
        expected_note = (
            "Deterministic, private, on-device intent engine \u2014 not a cloud LLM. "
            "No model, account, API key or network request is involved."
        )
        self.assertEqual(page.engine_note.text(), expected_note)
        self.assertEqual(page.engine_note.objectName(), "assistantDisclosure")
        self.assertEqual(page.local_pill.text(), "PRIVATE  \u00b7  OFFLINE")
        self.assertIn("not a cloud LLM", WELCOME_TEXT)
        self.assertTrue(WELCOME_TEXT.startswith("Welcome to CHRONOS Intelligence."))
        self.assertEqual(WELCOME_TEXT.count("cloud LLM"), 1)
        labels = [label_widget.text() for label_widget in page.findChildren(QLabel)]
        for honest_label in (
            expected_note,
            "PRIVATE BY DESIGN",
            "Yours alone. Always local.",
            "No account",
            "No API key",
            "No telemetry",
            "Anything outside this focused command set gets an honest \u201cI didn\u2019t catch a time command\u201d reply \u2014 never a fabricated answer.",
        ):
            self.assertIn(honest_label, labels)
        # The header eyebrow is letter-spaced for display; the disclosure itself is plain text.
        self.assertTrue(any("".join(text.split()) == "ON-DEVICEINTENTENGINE" for text in labels))
        for phrase in (
            "CHRONOS Intelligence is a deterministic, private on-device intent engine.",
            "It matches words against a fixed set of time commands using local rules \u2014 it is not a cloud LLM and does not contact any AI provider.",
            "Messages stay in this local conversation log on this PC. Use Clear conversation to erase it from your CHRONOS profile.",
        ):
            self.assertTrue(any(phrase in text for text in labels), phrase)
        for name, example in CAPABILITIES:
            self.assertIn(name, labels)
            self.assertIn(example, labels)
        self.assertEqual(len(CAPABILITIES), 5)

        # Composer and empty-log affordances before any message.
        self.assertEqual(page.input.maxLength(), 300)
        self.assertEqual(page.input.placeholderText(), "Ask CHRONOS to set an alarm, start a timer\u2026")
        self.assertEqual(page.input.accessibleName(), "Message to CHRONOS Intelligence")
        self.assertEqual(page.log_scroll.accessibleName(), "Assistant conversation history")
        self.assertFalse(page.send_button.isEnabled())
        self.assertEqual(page.clear_button.text(), "Clear conversation")
        self.assertEqual(page.prompt_hint.text(), "Click to send")
        self.assertEqual(page.status_label.text(), "")
        self.assertEqual(win.toast.text(), "")
        initial = self._bubbles(page)
        self.assertEqual([(b.role, b.text_label.text()) for b in initial], [("bot", WELCOME_TEXT)])
        self.assertEqual(initial[0].bubble.property("role"), "chatBot")
        self.assertEqual(initial[0].text_label.property("role"), "chatBotText")
        self.assertEqual(initial[0].text_label.textFormat(), Qt.TextFormat.PlainText)
        self.assertIn("CHRONOS  \u00b7  ON-DEVICE INTENT ENGINE", [w.text() for w in initial[0].findChildren(QLabel)])
        self.assertIsNone(win.storage.get("assistant_history"))

        # Five one-click prompts, two per row with the last row left-aligned.
        self.assertEqual(len(SUGGESTIONS), 5)
        self.assertEqual([b.text() for b in page._suggestion_buttons], list(SUGGESTIONS))
        self.assertEqual([b.accessibleName() for b in page._suggestion_buttons],
                         [f"Suggested command: {prompt}" for prompt in SUGGESTIONS])
        self.assertEqual([b.toolTip() for b in page._suggestion_buttons], ["Send this command"] * 5)
        self.assertEqual([b.objectName() for b in page._suggestion_buttons],
                         [f"assistantSuggestion_{i}" for i in range(5)])
        self.assertEqual(page.suggestions_layout.count(), 3)
        self.assertEqual(page.suggestions_layout.itemAt(2).layout().count(), 2)

        # Composer button follows non-blank text.
        page.input.setText("   ")
        self.assertFalse(page.send_button.isEnabled())
        page.input.setText("Hello there")
        self.assertTrue(page.send_button.isEnabled())
        page.input.clear()
        self.assertFalse(page.send_button.isEnabled())

        # Clearing an empty conversation explains why and changes nothing.
        self.assertFalse(page.clear_history())
        self.assertEqual(page.status_label.text(), "The conversation is already empty.")
        self.assertEqual(page.status_label.property("role"), "caption")
        self.assertEqual(win.toast.text(), "")
        self.assertIsNone(win.storage.get("assistant_history"))

        # Send a greeting through the real Send button.
        reply = self._send(page, "  Hello there  ")
        self.assertIsNotNone(reply)
        self.assertTrue(reply.ok)
        self.assertEqual(reply.intent, "greeting")
        self.assertIsNone(reply.action)
        part = "morning" if self.alarm_now[0].hour < 12 else ("afternoon" if self.alarm_now[0].hour < 18 else "evening")
        self.assertEqual(
            reply.text,
            f"Good {part}. I'm CHRONOS Intelligence, running entirely on this device. I can set alarms and timers, "
            "begin focus sessions, and tell you the time around the world. What would you like to do?",
        )
        self.assertIs(page._last_reply, reply)
        self.assertEqual(page.input.text(), "")
        self.assertFalse(page.send_button.isEnabled())
        self.assertEqual(reply.suggestions, list(SUGGESTIONS))
        self.assertEqual(page.status_label.text(), "Handled on this PC \u00b7 no network request")
        self.assertEqual(page.status_label.property("role"), "caption")
        self.assertEqual(win.toast.text(), "")  # a local reply needs no toast
        self.assertEqual(page._history, [{"role": "user", "text": "Hello there"}, {"role": "bot", "text": reply.text}])
        self.assertEqual(win.storage.get("assistant_history"), page._history)
        bubbles = self._bubbles(page)
        self.assertEqual([(b.role, b.text_label.text()) for b in bubbles],
                         [("bot", WELCOME_TEXT), ("user", "Hello there"), ("bot", reply.text)])
        self.assertEqual(bubbles[1].bubble.property("role"), "chatUser")
        self.assertEqual(bubbles[1].text_label.property("role"), "chatUserText")
        self.assertEqual(len(bubbles[1].findChildren(QLabel)), 1)
        for bubble in bubbles:
            self.assertEqual(bubble.text_label.textFormat(), Qt.TextFormat.PlainText)
        self.assertIn("CHRONOS  \u00b7  ON-DEVICE INTENT ENGINE", [w.text() for w in bubbles[2].findChildren(QLabel)])
        raw = json.loads(self.store_path.read_text(encoding="utf-8"))
        self.assertEqual(raw["assistant_history"], page._history)

        # Type a world-time question and press Enter: the reply replaces the
        # suggestion chips with contextual follow-ups.
        page.input.setText("  What time is in Tokyo?  ")
        page.input.returnPressed.emit()
        self._pump()
        tokyo = page._last_reply
        self.assertTrue(tokyo.ok)
        self.assertEqual(tokyo.intent, "world_time")
        self.assertEqual(tokyo.action, {"type": "world_time", "city_id": "tokyo"})
        self.assertIn("In Tokyo, it's ", tokyo.text)
        self.assertIn("compared with your local time.", tokyo.text)
        self.assertIn("(Tokyo, Japan)", tokyo.text)
        self.assertEqual(tokyo.suggestions, ["Add Tokyo to World Clock", "What time is it?", "Start a 45 minute focus session"])
        self.assertEqual(page._suggestions, tokyo.suggestions)
        self.assertEqual([b.text() for b in page._suggestion_buttons], tokyo.suggestions)
        self.assertEqual(page.suggestions_layout.count(), 2)
        self.assertEqual(page.input.text(), "")
        self.assertEqual(page.status_label.text(), "Handled on this PC \u00b7 no network request")
        self.assertEqual(page._history[-2:], [{"role": "user", "text": "What time is in Tokyo?"}, {"role": "bot", "text": tokyo.text}])
        bubbles = self._bubbles(page)
        self.assertEqual([b.role for b in bubbles], ["bot", "user", "bot", "user", "bot"])
        self.assertEqual(bubbles[-2].text_label.text(), "What time is in Tokyo?")
        self.assertEqual(bubbles[-1].text_label.text(), tokyo.text)
        self.assertEqual(win.toast.text(), "")

        # Clicking a suggestion sends it through the same engine and performs
        # the real action. Tokyo is already on the watchlist, so the world page
        # reports the duplicate honestly.
        self.assertEqual(win.world_page.city_ids(), ["redmond", "new_york", "london", "tokyo"])
        page._suggestion_buttons[0].click()
        self._pump()
        add_tokyo = page._last_reply
        self.assertTrue(add_tokyo.ok)
        self.assertEqual(add_tokyo.intent, "world_add")
        self.assertEqual(add_tokyo.action, {"type": "world_add", "city_id": "tokyo"})
        self.assertEqual(add_tokyo.text, "Sent Tokyo to your World Clock watchlist.")
        self.assertEqual(add_tokyo.suggestions, ["What time is in Tokyo?", "What time is it?", "Set an alarm for 7:30 am"])
        self.assertEqual([b.text() for b in page._suggestion_buttons], add_tokyo.suggestions)
        self.assertEqual(win.world_page.city_ids(), ["redmond", "new_york", "london", "tokyo"])
        self.assertEqual(win.toast.text(), "Tokyo is already on your watchlist.")
        self.assertEqual(page.status_label.text(), "Handled on this PC \u00b7 no network request")
        self.assertEqual(page.input.text(), "")
        self.assertEqual(len(page._history), 6)
        self.assertEqual(win.storage.get("assistant_history"), page._history)

        # A new city is added to the actual World Clock and its storage.
        paris = self._send(page, "Add Paris to World Clock")
        self.assertTrue(paris.ok)
        self.assertEqual(paris.intent, "world_add")
        self.assertEqual(paris.action, {"type": "world_add", "city_id": "paris"})
        self.assertEqual(paris.text, "Sent Paris to your World Clock watchlist.")
        self.assertEqual(paris.suggestions, ["What time is in Paris?", "What time is it?", "Set an alarm for 7:30 am"])
        self.assertEqual(win.world_page.city_ids(), ["redmond", "new_york", "london", "tokyo", "paris"])
        self.assertEqual(win.world_page.count_label.text(), "5 / 12 cities \u00b7 + local")
        self.assertEqual(len(win.world_page._cards), 5)
        self.assertIn("Paris", [pin[2] for pin in win.world_page.map._pins])
        self.assertEqual(win.toast.text(), "Paris added to your observatory.")
        self.assertEqual(win.storage.get("world_cities"), ["redmond", "new_york", "london", "tokyo", "paris"])
        self.assertEqual(win.portal_page._last_stat_second, -1)
        self.assertEqual([b.text() for b in page._suggestion_buttons], paris.suggestions)

        # Unknown input is honest, never rich text, and never pretends to work.
        markup = "<b>Hello</b> & <i>goodbye</i>"
        unknown = self._send(page, markup)
        self.assertFalse(unknown.ok)
        self.assertEqual(unknown.intent, "unknown")
        self.assertIsNone(unknown.action)
        self.assertEqual(
            unknown.text,
            "I didn't catch a time command in that. Try \u201cSet an alarm for 7:30 am\u201d, \u201cStart a 20 minute timer\u201d, "
            "\u201cStart a 45 minute focus session\u201d, \u201cWhat time is in Tokyo?\u201d or \u201cWhat's the weather?\u201d.",
        )
        self.assertEqual(page._last_reply, unknown)
        self.assertEqual(page.status_label.text(), "Not completed \u00b7 try one of the suggested commands")
        self.assertEqual(page.status_label.property("role"), "error")
        self.assertEqual(win.toast.text(), "Paris added to your observatory.")  # unchanged by a failed chat turn
        self.assertEqual(page._history[-2:], [{"role": "user", "text": markup}, {"role": "bot", "text": unknown.text}])
        bubbles = self._bubbles(page)
        self.assertEqual(len(bubbles), 11)
        self.assertEqual((bubbles[-2].role, bubbles[-2].text_label.text()), ("user", markup))
        self.assertEqual((bubbles[-1].role, bubbles[-1].text_label.text()), ("bot", unknown.text))
        for bubble in bubbles[-2:]:
            self.assertEqual(bubble.text_label.textFormat(), Qt.TextFormat.PlainText)  # tags stay literal
        self.assertEqual(win.storage.get("assistant_history"), page._history)
        raw = json.loads(self.store_path.read_text(encoding="utf-8"))
        self.assertEqual(raw["assistant_history"][-2], {"role": "user", "text": markup})

        # Typing clears a failure status; sending blank input raises it again.
        page.input.setText("x")
        self._pump()
        self.assertEqual(page.status_label.text(), "")
        self.assertEqual(page.status_label.property("role"), "caption")
        self.assertTrue(page.send_button.isEnabled())
        page.input.clear()
        self.assertFalse(page.send_button.isEnabled())
        self.assertEqual(page.status_label.text(), "")
        history_before_blank = copy.deepcopy(page._history)
        self.assertIsNone(page.send("   "))
        self.assertEqual(page.status_label.text(), "Type a time command first \u2014 or pick one of the suggestions above.")
        self.assertEqual(page.status_label.property("role"), "error")
        self.assertFalse(page.send_button.isEnabled())
        self.assertEqual(page._history, history_before_blank)
        self.assertEqual(win.world_page.city_ids()[-1], "paris")
        self.assertEqual(win.storage.get("assistant_history"), history_before_blank)

        # Clear conversation wipes the local log and resets suggestions.
        self.assertEqual(len(page._history), 10)
        page.clear_button.click()
        self._pump()
        self.assertEqual(page._history, [])
        self.assertIsNone(page._last_reply)
        self.assertEqual(page._suggestions, list(SUGGESTIONS))
        self.assertEqual([b.text() for b in page._suggestion_buttons], list(SUGGESTIONS))
        self.assertEqual([(b.role, b.text_label.text()) for b in self._bubbles(page)], [("bot", WELCOME_TEXT)])
        self.assertEqual(page.status_label.text(), "Conversation cleared from this local profile.")
        self.assertEqual(page.status_label.property("role"), "caption")
        self.assertEqual(win.toast.text(), "Assistant conversation cleared")
        self.assertEqual(win.storage.get("assistant_history"), [])
        self.assertEqual(json.loads(self.store_path.read_text(encoding="utf-8"))["assistant_history"], [])
        self.assertEqual(win.world_page.city_ids()[-1], "paris")  # only the conversation is cleared
        # Clearing again keeps the profile and the previous toast.
        page.clear_button.click()
        self._pump()
        self.assertEqual(page.status_label.text(), "The conversation is already empty.")
        self.assertEqual(win.toast.text(), "Assistant conversation cleared")
        self.assertEqual(page._history, [])
        self.assertEqual(len(self._bubbles(page)), 1)

        # A new message persists; the welcome bubble itself is never stored.
        local_now = self.alarm_now[0]
        local = self._send(page, "What time is it?")
        self.assertTrue(local.ok)
        self.assertEqual(local.intent, "local_time")
        self.assertEqual(local.text, f"Your local time is {local_now.strftime('%H:%M')} on {local_now.strftime('%A, %d %B %Y')}.")
        self.assertEqual(local.suggestions, ["What time is in Tokyo?", "Start a 45 minute focus session", "What's the weather?"])
        saved_history = copy.deepcopy(page._history)
        self.assertEqual(saved_history, [{"role": "user", "text": "What time is it?"}, {"role": "bot", "text": local.text}])
        self.assertEqual(win.storage.get("assistant_history"), saved_history)
        self.assertNotIn(WELCOME_TEXT, json.dumps(saved_history, ensure_ascii=False))

        restored = self._reload(start_page=None)
        self.assertEqual(restored.current_page_key, "assistant")
        rp = restored.assistant_page
        self.assertEqual(rp._history, saved_history)
        self.assertIsNone(rp._last_reply)
        self.assertEqual(rp._suggestions, list(SUGGESTIONS))  # contextual prompts are not persisted
        self.assertEqual([b.text() for b in rp._suggestion_buttons], list(SUGGESTIONS))
        self.assertEqual([(b.role, b.text_label.text()) for b in self._bubbles(rp)],
                         [("bot", WELCOME_TEXT), ("user", "What time is it?"), ("bot", local.text)])
        self.assertEqual((rp.status_label.text(), rp.input.text()), ("", ""))
        self.assertFalse(rp.send_button.isEnabled())
        self.assertEqual(restored.storage.get("assistant_history"), saved_history)

        # Loading keeps only the newest 60 valid entries, so the log stays bounded.
        many = [{"role": "user" if i % 2 == 0 else "bot", "text": f"Message {i}"} for i in range(MAX_HISTORY + 8)]
        restored.storage.set("assistant_history", many)
        capped = self._reload(start_page=None)
        self.assertEqual(capped.assistant_page._history, many[-MAX_HISTORY:])
        self.assertEqual(len(self._bubbles(capped.assistant_page)), MAX_HISTORY + 1)

    def test_alarm_and_timer_commands_drive_services_pages_and_storage(self) -> None:
        win = self.win
        # Tick the portal first so invalidation by assistant actions is observable.
        self._tick()
        self.assertEqual(win.portal_page._last_stat_second, self.alarm_now[0].second)
        self.assertEqual(win.sound.backend_name, "dummy")
        self.fetch_started.clear()
        win.assistant._now_fn = lambda: self.alarm_now[0]
        win.set_page("assistant", animate=False)
        self._pump()
        page = win.assistant_page
        self.assertEqual(win.toast.text(), "")
        self.assertEqual(list(win.alarms.alarms), [])

        # Alarm via natural language becomes a real, enabled one-time alarm.
        alarm_reply = self._send(page, "Set an alarm for 7:30 am called Standup")
        self.assertTrue(alarm_reply.ok)
        self.assertEqual(alarm_reply.intent, "alarm_create")
        self.assertEqual(alarm_reply.action["type"], "alarm_created")
        self.assertEqual(len(win.alarms.alarms), 1)
        alarm = win.alarms.get(alarm_reply.action["id"])
        self.assertEqual((alarm.hour, alarm.minute, alarm.label, alarm.enabled), (7, 30, "Standup", True))
        self.assertFalse(alarm.repeat)
        self.assertEqual(alarm.repeat_days, [])
        self.assertEqual((alarm.sound, alarm.snooze_minutes), ("Chimes", 10))
        self.assertIsNotNone(alarm.next_fire)
        self.assertGreater(alarm.next_fire, self.alarm_now[0])
        self.assertEqual(
            alarm_reply.text,
            f"Alarm \u201cStandup\u201d set for 7:30, once. I'll ring in {alarm.next_fire.strftime('%H:%M')} local time.",
        )
        self.assertEqual(alarm_reply.action, {"type": "alarm_created", "id": alarm.id})
        self.assertEqual(alarm_reply.suggestions, ["What time is it?", "Start a 45 minute focus session", "Start a 20 minute timer"])
        self.assertEqual([b.text() for b in page._suggestion_buttons], alarm_reply.suggestions)
        self.assertEqual(page.status_label.text(), "Handled on this PC \u00b7 no network request")
        self.assertEqual(win.toast.text(), "")  # the action is reported in the chat and on the Alarms page
        # The hidden Alarms page was refreshed by the controller hook.
        alarms_page = win.alarms_page
        self.assertEqual(alarms_page.count_pill.text(), "1 alarm \u00b7 1 on")
        self.assertEqual(alarms_page.next_title.text(), "Standup")
        self.assertEqual(alarms_page.next_time.text(), "7:30 AM")
        self.assertIn(alarm.id, alarms_page._rows)
        self.assertEqual(alarms_page._rows[alarm.id].title_label.text(), "Standup")
        self.assertEqual(win.portal_page._last_stat_second, -1)
        raw = json.loads(self.store_path.read_text(encoding="utf-8"))
        self.assertEqual([(a["hour"], a["minute"], a["label"], a["repeat"]) for a in raw["alarms"]], [(7, 30, "Standup", False)])
        self.assertEqual(self.fetch_started.is_set(), False)

        # Repeating alarm: weekday set, default wake-up label, updated page counts.
        weekday_reply = self._send(page, "Wake me up at 6:45 pm every weekday")
        self.assertTrue(weekday_reply.ok)
        self.assertEqual(weekday_reply.intent, "alarm_create")
        weekday_alarm = win.alarms.get(weekday_reply.action["id"])
        self.assertEqual((weekday_alarm.hour, weekday_alarm.minute, weekday_alarm.label), (18, 45, "Wake up"))
        self.assertTrue(weekday_alarm.repeat)
        self.assertEqual(weekday_alarm.repeat_days, [0, 1, 2, 3, 4])
        self.assertEqual(weekday_alarm.repeat_text(), "Weekdays")
        self.assertEqual(
            weekday_reply.text,
            f"Alarm \u201cWake up\u201d set for 6:45, repeating Weekdays. I'll ring in {weekday_alarm.next_fire.strftime('%H:%M')} local time.",
        )
        self.assertEqual(len(win.alarms.alarms), 2)
        self.assertEqual(alarms_page.count_pill.text(), "2 alarms \u00b7 2 on")
        self.assertIn(weekday_alarm.id, alarms_page._rows)
        self.assertEqual(page.status_label.property("role"), "caption")

        # Invalid alarm inputs fail honestly, create nothing and mark the status as error.
        for phrase, expected_text, expected_intent in (
            ("Set an alarm for 25:00", "I need a time like 7:30 am or 19:45 to set that alarm.", "alarm_create"),
            (
                "An alarm please",
                "To create an alarm, try \u201cSet an alarm for 7:30 am called Standup\u201d or \u201cWake me up at 6:45\u201d.",
                "alarm_help",
            ),
        ):
            with self.subTest(phrase=phrase):
                failed = self._send(page, phrase)
                self.assertFalse(failed.ok)
                self.assertEqual(failed.intent, expected_intent)
                self.assertEqual(failed.text, expected_text)
                self.assertIsNone(failed.action)
                self.assertEqual(page.status_label.text(), "Not completed \u00b7 try one of the suggested commands")
                self.assertEqual(page.status_label.property("role"), "error")
                self.assertEqual(len(win.alarms.alarms), 2)
                self.assertEqual(len(alarms_page._rows), 2)

        # Create real running timers from the chat. The portal is hidden, so its
        # cache stays invalidated until it is shown and ticked again.
        self.assertEqual(win.portal_page._last_stat_second, -1)
        initial_timer_ids = [t.id for t in win.timers.timers]
        self.assertEqual([t.name for t in win.timers.timers], ["1 min", "3 min", "5 min", "10 min"])
        tea_reply = self._send(page, "Start a 20 minute timer called Tea")
        self.assertTrue(tea_reply.ok)
        self.assertEqual(tea_reply.intent, "timer_create")
        self.assertEqual(tea_reply.action["type"], "timer_started")
        self.assertEqual(tea_reply.text, "Timer \u201cTea\u201d started for 20 minutes. It will alert you when it reaches zero.")
        self.assertEqual(tea_reply.suggestions, list(SUGGESTIONS))
        tea = win.timers.get(tea_reply.action["id"])
        self.assertEqual((tea.name, tea.total_ms, tea.remaining_ms, tea.state), ("Tea", 1200000, 1200000, RUNNING))
        self.assertEqual(tea.end_monotonic, self.clock[0] + 1200.0)
        self.assertEqual(len(win.timers.timers), 5)
        self.assertEqual([t.id for t in win.timers.timers[:4]], initial_timer_ids)
        # Status recovered after the earlier failures; the hidden Timers deck was refreshed.
        self.assertEqual(page.status_label.text(), "Handled on this PC \u00b7 no network request")
        self.assertEqual(page.status_label.property("role"), "caption")
        timers_page = win.timers_page
        self.assertEqual(timers_page.deck_count.text(), "5 timers \u00b7 1 running")
        self.assertIn(tea.id, timers_page._cards)
        self.assertEqual(timers_page._cards[tea.id].state_label.text(), "Running")
        self.assertEqual(timers_page._cards[tea.id].start_button.text(), "Pause")
        self.assertEqual(win.toast.text(), "")
        self.assertEqual(win.portal_page._last_stat_second, -1)
        raw = json.loads(self.store_path.read_text(encoding="utf-8"))
        self.assertEqual((raw["timers"][-1]["name"], raw["timers"][-1]["total_ms"]), ("Tea", 1200000))
        self.assertIsNone(raw["timers"][0].get("state"))  # only definitions persist; runtime state is in memory
        self.assertEqual(self.fetch_started.is_set(), False)

        # Durations are summed from mixed units into one running countdown.
        long_reply = self._send(page, "Set a timer for 1 hour 30 minutes")
        self.assertTrue(long_reply.ok)
        self.assertEqual(long_reply.intent, "timer_create")
        self.assertEqual(long_reply.text, "Timer \u201cTimer\u201d started for 1 hour 30 minutes. It will alert you when it reaches zero.")
        long_timer = win.timers.get(long_reply.action["id"])
        self.assertEqual((long_timer.name, long_timer.total_ms, long_timer.state), ("Timer", 5400000, RUNNING))
        self.assertEqual(len(win.timers.timers), 6)
        self.assertEqual(timers_page.deck_count.text(), "6 timers \u00b7 2 running")
        self.assertIn(long_timer.id, timers_page._cards)
        self.assertEqual(timers_page._cards[long_timer.id].dial.time_label.text(), "01:30:00")

        # Missing or excessive durations do not create or start anything.
        for phrase, expected_text in (
            (
                "Start a timer",
                "Tell me how long the timer should run \u2014 for example \u201cStart a 20 minute timer\u201d or \u201cSet a timer for 1 hour 30 minutes\u201d.",
            ),
            ("Start a 500 hour timer", "That timer is longer than the 99:59:59 limit."),
        ):
            with self.subTest(phrase=phrase):
                failed = self._send(page, phrase)
                self.assertFalse(failed.ok)
                self.assertEqual(failed.intent, "timer_create")
                self.assertEqual(failed.text, expected_text)
                self.assertIsNone(failed.action)
                self.assertEqual(page.status_label.text(), "Not completed \u00b7 try one of the suggested commands")
                self.assertEqual(page.status_label.property("role"), "error")
                self.assertEqual(len(win.timers.timers), 6)
                self.assertEqual(len(timers_page._cards), 6)
                self.assertEqual(timers_page.deck_count.text(), "6 timers \u00b7 2 running")

        # The timers actually tick down; the remaining presets stay idle.
        self._advance(60)
        self._tick()
        self.assertEqual(tea.state, RUNNING)
        self.assertEqual(tea.remaining_ms, 1140000)
        self.assertEqual(long_timer.remaining_ms, 5340000)
        self.assertEqual(win.timers.timers[0].state, IDLE)
        self.assertEqual(timers_page.deck_count.text(), "6 timers \u00b7 2 running")
        # Still on the assistant page: the portal stays invalidated until revisited.
        self.assertEqual(win.current_page_key, "assistant")
        self.assertEqual(win.portal_page._last_stat_second, -1)
        self.assertEqual(self.fetch_started.is_set(), False)

        # Conversation and domain state both survive a fresh window.
        saved_history = copy.deepcopy(page._history)
        self.assertGreaterEqual(len(saved_history), 16)
        self.assertEqual([entry["role"] for entry in saved_history[-2:]], ["user", "bot"])
        restored = self._reload(start_page=None)
        self.assertEqual(restored.current_page_key, "assistant")
        self.assertEqual(restored.assistant_page._history, saved_history)
        self.assertEqual(len(restored.alarms.alarms), 2)
        self.assertEqual([a.label for a in restored.alarms.alarms], ["Standup", "Wake up"])
        self.assertEqual([t.name for t in restored.timers.timers], ["1 min", "3 min", "5 min", "10 min", "Tea", "Timer"])
        self.assertEqual(restored.timers_page.deck_count.text(), "6 timers \u00b7 0 running")  # running state is runtime-only
        self.assertEqual(self.fetch_started.is_set(), False)

    def test_focus_commands_control_real_sessions_breaks_banking_and_ambience(self) -> None:
        win, page = self._open()
        fs = win.focus
        focus_page = win.focus_page
        sound = win.sound
        ambient_page = win.ambient_page

        # Start with an explicit Ambient Clock sound, then configure Focus to
        # own the channel with a different sound.
        ambient_page.sound_buttons["Soft rain"].click()
        self._pump()
        self.assertEqual(win.ambient.settings["sound"], "Soft rain")
        self.assertEqual(sound.current_ambient, "ambient_soft_rain.wav")
        self.assertEqual(win.toast.text(), "Ambient sound \u2014 Soft rain")
        focus_page.ambient_combo.setCurrentText("Brown noise")
        self._pump()
        self.assertEqual(fs.settings["ambient_sound"], "Brown noise")
        self.assertEqual(sound.current_ambient, "ambient_soft_rain.wav")  # not started just by choosing it
        self.assertEqual(fs.today_minutes(), 0)
        self.assertEqual(sound.ambient_history, ["ambient_soft_rain.wav"])

        # "Start a 45 minute focus session" starts the real chamber with Brown noise.
        started = self._send(page, "Start a 45 minute focus session")
        self.assertTrue(started.ok)
        self.assertEqual(started.intent, "focus_start")
        self.assertEqual(started.action, {"type": "focus_started", "minutes": 45})
        self.assertEqual(
            started.text,
            "Your 45-minute focus session has begun. When the 45-minute period completes, a 5-minute short break starts "
            "automatically. You've got this.",
        )
        self.assertTrue(fs.active)
        self.assertEqual((fs.phase, fs.paused), (PHASE_FOCUS, False))
        self.assertEqual(fs.settings["focus_minutes"], 45)
        self.assertAlmostEqual(fs.remaining_seconds(), 2700.0, places=6)
        self.assertEqual(sound.current_ambient, "ambient_brown.wav")
        self.assertEqual(sound.ambient_history, ["ambient_soft_rain.wav", "ambient_brown.wav"])
        self.assertEqual((focus_page.dial.phase_label.text(), focus_page.dial.time_label.text()), ("FOCUSING", "45:00"))
        self.assertEqual((focus_page.dial.phase, focus_page.dial.paused), (PHASE_FOCUS, False))
        self.assertFalse(focus_page.start_button.isEnabled())
        self.assertEqual(focus_page.start_button.text(), "Session active")
        self.assertTrue(focus_page.pause_button.isEnabled())
        self.assertTrue(focus_page.end_button.isEnabled())
        self.assertEqual(win.toast.text(), "Ambient sound \u2014 Soft rain")  # chat success does not overwrite the toast
        self.assertEqual(page.status_label.text(), "Handled on this PC \u00b7 no network request")
        self.assertEqual(win.portal_page._last_stat_second, -1)
        self.assertEqual(win.storage.get("focus_settings")["focus_minutes"], 45)
        self.assertEqual(win.storage.get("focus_settings")["ambient_sound"], "Brown noise")
        self.assertEqual(self.fetch_started.is_set(), False)

        # Starting again while active is refused honestly and touches nothing.
        again = self._send(page, "Start a 45 minute focus session")
        self.assertFalse(again.ok)
        self.assertEqual(again.intent, "focus_start")
        self.assertIsNone(again.action)
        self.assertEqual(
            again.text,
            "A focus session is already active (focusing, 45 minutes remaining). You can pause or end it, or ask for Focus stats.",
        )
        self.assertEqual(page.status_label.property("role"), "error")
        self.assertEqual(fs.settings["focus_minutes"], 45)
        self.assertTrue(fs.active)
        self.assertEqual(len(sound.ambient_history), 2)

        # Five seconds pass and accrue toward the session; the sound layer stays put.
        self._advance(5)
        self._tick()
        self.assertAlmostEqual(fs.remaining_seconds(), 2695.0, places=6)
        self.assertEqual(sound.current_ambient, "ambient_brown.wav")
        self.assertEqual(fs.today_minutes(), 0)  # five seconds rounds down to whole minutes

        # Pause freezes the countdown in place and refreshes the dial via the controller.
        paused = self._send(page, "Pause focus")
        self.assertTrue(paused.ok)
        self.assertEqual(paused.intent, "focus_pause")
        self.assertEqual(paused.action, {"type": "focus_paused"})
        self.assertEqual(paused.text, "Focus session paused. Your countdown is frozen until you resume.")
        self.assertTrue(fs.paused)
        self.assertEqual(fs.phase, PHASE_FOCUS)
        self.assertAlmostEqual(fs.remaining_seconds(), 2695.0, places=6)
        self.assertEqual((focus_page.dial.phase_label.text(), focus_page.dial.time_label.text()), ("PAUSED", "44:55"))
        self.assertTrue(focus_page.dial.paused)
        self.assertEqual(focus_page.pause_button.text(), "Resume")
        self.assertEqual(focus_page.nudge_title.text(), "Your chamber is frozen.")
        self.assertEqual(sound.current_ambient, "ambient_brown.wav")
        self.assertEqual(page.status_label.text(), "Handled on this PC \u00b7 no network request")
        self.assertEqual(page.status_label.property("role"), "caption")
        self.assertEqual(win.toast.text(), "Ambient sound \u2014 Soft rain")
        self._advance(120)
        self._tick()
        self.assertAlmostEqual(fs.remaining_seconds(), 2695.0, places=6)  # time really is frozen
        self.assertEqual(sound.ambient_history, ["ambient_soft_rain.wav", "ambient_brown.wav"])

        # Pausing again fails; resuming continues from the frozen remainder.
        failed_pause = self._send(page, "Pause focus")
        self.assertFalse(failed_pause.ok)
        self.assertEqual(failed_pause.intent, "focus_pause")
        self.assertEqual(failed_pause.text, "There's no running focus session to pause.")
        self.assertEqual(page.status_label.property("role"), "error")
        resumed = self._send(page, "Resume focus")
        self.assertTrue(resumed.ok)
        self.assertEqual(resumed.intent, "focus_resume")
        self.assertEqual(resumed.action, {"type": "focus_resumed"})
        self.assertEqual(resumed.text, "Welcome back. Your focus session is running again.")
        self.assertFalse(fs.paused)
        self.assertAlmostEqual(fs.remaining_seconds(), 2695.0, places=6)
        self.assertEqual((focus_page.dial.phase_label.text(), focus_page.dial.paused), ("FOCUSING", False))
        self.assertEqual(focus_page.dial.time_label.text(), "44:55")
        self.assertEqual(focus_page.pause_button.text(), "Pause")
        self.assertEqual(sound.current_ambient, "ambient_brown.wav")
        self.assertEqual(page.status_label.text(), "Handled on this PC \u00b7 no network request")
        self.assertEqual(page.status_label.property("role"), "caption")
        self.assertEqual(win.toast.text(), "Ambient sound \u2014 Soft rain")
        failed_resume = self._send(page, "Resume focus")
        self.assertFalse(failed_resume.ok)
        self.assertEqual(failed_resume.intent, "focus_resume")
        self.assertEqual(failed_resume.text, "There's no paused focus session to resume.")
        self.assertEqual(page.status_label.property("role"), "error")

        # Focus stats are computed from the real banked ledger.
        stats = self._send(page, "Focus stats")
        self.assertTrue(stats.ok)
        self.assertEqual(stats.intent, "focus_stats")
        self.assertIsNone(stats.action)
        self.assertEqual(
            stats.text,
            "You've banked 0 focus minutes today across 0.0 hours, with a 0-day streak. Daily goal progress is 0%.",
        )
        self.assertEqual(fs.seconds_for_day(), 5.0)
        self.assertEqual(page.status_label.property("role"), "caption")

        # Complete the remaining 44:55: an automatic 5-minute break follows.
        self._advance(2695)
        self._tick()
        self.assertEqual((fs.phase, fs.paused), (PHASE_SHORT_BREAK, False))
        self.assertTrue(fs.active and fs.in_break)
        self.assertEqual(fs.session_focus_completed, 1)
        self.assertEqual(fs.session_breaks_completed, 0)
        self.assertAlmostEqual(fs.remaining_seconds(), 300.0, places=6)
        self.assertEqual(fs.today_minutes(), 45)
        self.assertEqual(sound.chime_history, ["focus_chime.wav"])
        self.assertEqual(win.toast.text(), "Focus period complete \u2014 5-minute short break started automatically.")
        self.assertEqual((focus_page.dial.phase_label.text(), focus_page.dial.time_label.text()), ("SHORT BREAK", "05:00"))
        self.assertEqual(focus_page.dial.sub_label.text(), "Short recovery break")
        self.assertTrue(focus_page.skip_button.isEnabled())
        self.assertEqual(focus_page.today_value.text(), "45")
        self.assertEqual(sound.current_ambient, "ambient_brown.wav")  # ambience continues during recovery

        # "Skip break" really ends the break and begins the next focus period.
        skipped = self._send(page, "Skip break")
        self.assertTrue(skipped.ok)
        self.assertEqual(skipped.intent, "focus_skip_break")
        self.assertEqual(skipped.action, {"type": "focus_skipped_break"})
        self.assertEqual(skipped.text, "Break skipped. Your next focus period has begun.")
        self.assertEqual((fs.phase, fs.paused), (PHASE_FOCUS, False))
        self.assertEqual((fs.session_focus_completed, fs.session_breaks_completed), (1, 1))
        self.assertAlmostEqual(fs.remaining_seconds(), 2700.0, places=6)
        self.assertEqual((focus_page.dial.phase_label.text(), focus_page.dial.time_label.text()), ("FOCUSING", "45:00"))
        self.assertFalse(focus_page.skip_button.isEnabled())
        self.assertEqual(win.toast.text(), "Focus period complete \u2014 5-minute short break started automatically.")
        self.assertEqual(sound.current_ambient, "ambient_brown.wav")
        self.assertEqual(sound.ambient_history, ["ambient_soft_rain.wav", "ambient_brown.wav"])
        # With no break running, skipping is refused and nothing changes.
        no_break = self._send(page, "Skip break")
        self.assertFalse(no_break.ok)
        self.assertEqual(no_break.intent, "focus_skip_break")
        self.assertEqual(no_break.text, "There's no paused or active break to skip right now.")
        self.assertEqual(page.status_label.property("role"), "error")
        self.assertEqual((fs.phase, fs.session_breaks_completed), (PHASE_FOCUS, 1))
        self.assertAlmostEqual(fs.remaining_seconds(), 2700.0, places=6)

        # Bank 125 seconds of the next period, then ask for stats and end it.
        self._advance(125)
        self._tick()
        self.assertEqual(fs.today_minutes(), 47)
        self.assertAlmostEqual(fs.seconds_for_day(), 2825.0, places=6)
        stats = self._send(page, "Focus stats")
        self.assertTrue(stats.ok)
        self.assertEqual(stats.intent, "focus_stats")
        self.assertEqual(
            stats.text,
            "You've banked 47 focus minutes today across 0.8 hours, with a 1-day streak. Daily goal progress is 78%.",
        )
        ended = self._send(page, "End focus")
        self.assertTrue(ended.ok)
        self.assertEqual(ended.intent, "focus_end")
        self.assertEqual(ended.action, {"type": "focus_ended"})
        self.assertEqual(
            ended.text,
            "Focus session ended. You completed 1 focus period(s) and 47 focus minutes are banked today.",
        )
        self.assertFalse(fs.active)
        self.assertIsNone(fs.phase)
        self.assertEqual(fs.today_minutes(), 47)
        self.assertIsNone(sound.current_ambient)
        self.assertEqual(sound.ambient_history, ["ambient_soft_rain.wav", "ambient_brown.wav", None])
        self.assertEqual((focus_page.dial.phase_label.text(), focus_page.dial.time_label.text()), ("READY", "45:00"))
        self.assertEqual((focus_page.dial.sub_label.text(), focus_page.today_value.text(), focus_page.today_pill.text()),
                         ("minutes, yours", "47", "TODAY"))
        self.assertTrue(focus_page.start_button.isEnabled())
        self.assertEqual(focus_page.start_button.text(), "Start focus")
        self.assertFalse(focus_page.pause_button.isEnabled())
        self.assertFalse(focus_page.end_button.isEnabled())
        self.assertEqual(focus_page.focus_minutes_spin.value(), 45)
        self.assertEqual(win.toast.text(), "Focus period complete \u2014 5-minute short break started automatically.")
        self.assertEqual(page.status_label.text(), "Handled on this PC \u00b7 no network request")
        self.assertEqual(page.status_label.property("role"), "caption")
        self.assertEqual(win.storage.get("focus_history"), {self.today[0].isoformat(): 2825.0})
        self.assertEqual(win.portal_page._last_stat_second, -1)
        # The ambient preference belongs to Ambient Clock and was not overwritten.
        self.assertEqual(win.ambient.settings["sound"], "Soft rain")
        self.assertEqual(win.ambient.settings["scene"], "Aurora Veil")
        # A second end is a harmless, honest failure.
        nothing_to_end = self._send(page, "End focus")
        self.assertFalse(nothing_to_end.ok)
        self.assertEqual(nothing_to_end.text, "There's no active focus session.")
        self.assertEqual(page.status_label.property("role"), "error")
        self.assertEqual(fs.today_minutes(), 47)

        # Assistant enforces the 30-minute minimum with a clear explanation.
        clamped = self._send(page, "Start a 10 minute focus session")
        self.assertTrue(clamped.ok)
        self.assertEqual(clamped.intent, "focus_start")
        self.assertEqual(clamped.action, {"type": "focus_started", "minutes": 30})
        self.assertEqual(
            clamped.text,
            "Your 30-minute focus session has begun. Focus periods have a 30-minute minimum, so I set it to 30 minutes. "
            "When the 30-minute period completes, a 5-minute short break starts automatically. You've got this.",
        )
        self.assertEqual(fs.settings["focus_minutes"], 30)
        self.assertTrue(fs.active)
        self.assertEqual((fs.phase, fs.paused), (PHASE_FOCUS, False))
        self.assertAlmostEqual(fs.remaining_seconds(), 1800.0, places=6)
        self.assertEqual(sound.current_ambient, "ambient_brown.wav")
        self.assertEqual(sound.ambient_history, ["ambient_soft_rain.wav", "ambient_brown.wav", None, "ambient_brown.wav"])
        self.assertEqual((focus_page.dial.phase_label.text(), focus_page.dial.time_label.text()), ("FOCUSING", "30:00"))
        self.assertEqual(focus_page.today_value.text(), "47")  # no extra time banked yet
        ended_again = self._send(page, "End focus")
        self.assertTrue(ended_again.ok)
        self.assertFalse(fs.active)
        self.assertEqual(fs.today_minutes(), 47)
        self.assertIsNone(sound.current_ambient)
        self.assertEqual(sound.ambient_history, ["ambient_soft_rain.wav", "ambient_brown.wav", None, "ambient_brown.wav", None])

        # Focus configured with no ambience still takes ownership of the audio
        # channel: starting it via chat stops an Ambient Clock sound, exactly
        # like pressing Start focus on the Focus page.
        focus_page.ambient_combo.setCurrentText("None")
        self._pump()
        self.assertEqual(fs.settings["ambient_sound"], "None")
        self.assertIsNone(sound.current_ambient)
        ambient_page.sound_buttons["Soft rain"].click()
        self._pump()
        self.assertEqual(sound.current_ambient, "ambient_soft_rain.wav")
        self.assertEqual(win.toast.text(), "Ambient sound \u2014 Soft rain")
        before_none = list(sound.ambient_history)
        self.assertEqual(before_none, ["ambient_soft_rain.wav", "ambient_brown.wav", None, "ambient_brown.wav", None, "ambient_soft_rain.wav"])
        quiet = self._send(page, "Start focus")
        self.assertTrue(quiet.ok)
        self.assertEqual(quiet.intent, "focus_start")
        self.assertEqual(quiet.action, {"type": "focus_started", "minutes": 30})
        self.assertEqual(
            quiet.text,
            "Your 30-minute focus session has begun. When the 30-minute period completes, a 5-minute short break starts automatically. You've got this.",
        )
        self.assertTrue(fs.active)
        self.assertIsNone(sound.current_ambient)
        self.assertEqual(sound.ambient_history, before_none + [None])
        self.assertEqual((focus_page.dial.phase_label.text(), focus_page.dial.time_label.text()), ("FOCUSING", "30:00"))
        self.assertEqual(win.toast.text(), "Ambient sound \u2014 Soft rain")
        self.assertEqual(win.ambient.settings["sound"], "Soft rain")  # preference remains for a later Ambient session
        final_end = self._send(page, "End focus")
        self.assertTrue(final_end.ok)
        self.assertFalse(fs.active)
        self.assertIsNone(sound.current_ambient)
        self.assertEqual(sound.ambient_history, before_none + [None])  # already silent: no duplicate history entry
        self.assertEqual(fs.today_minutes(), 47)
        self.assertEqual(self.fetch_started.is_set(), False)


# ============================================================================
# Settings: appearance, focus defaults, storage and honest limitations
# ============================================================================
class SettingsTests(GuiTestCase):
    def test_appearance_cards_apply_theme_sync_and_validate_unknown_modes(self) -> None:
        win = self._reload(start_page="settings")
        page = win.settings_page
        self.assertEqual(set(page.theme_cards), set(MODE_ORDER))
        expected_cards = {
            "dark": ("Midnight", "Deep-space midnight"),
            "light": ("Porcelain", "Bright porcelain daylight"),
            "system": ("Follow Windows", "Mirrors your Windows theme"),
        }
        for mode, (title, caption) in expected_cards.items():
            card = page.theme_cards[mode]
            self.assertEqual(card.mode, mode)
            self.assertEqual(card.title, title)
            self.assertEqual(card.accessibleName(), f"Theme: {title} \u2014 {caption}")
            self.assertEqual(card.objectName(), f"settingsTheme{title.replace(' ', '')}")
            self.assertEqual(card.toolTip(), f"Use the {title} appearance")
            self.assertEqual(card.height(), 116)
            self.assertGreaterEqual(card.minimumWidth(), 132)
            self.assertTrue(card.isCheckable())

        self.assertEqual((win.theme.mode, win.theme.resolved), ("dark", "dark"))
        self.assertTrue(page.theme_cards["dark"].isChecked())
        self.assertFalse(page.theme_cards["light"].isChecked())
        self.assertFalse(page.theme_cards["system"].isChecked())
        self.assertEqual(page.theme_pill.text(), "MIDNIGHT \u00b7 ACTIVE")
        self.assertEqual(page.theme_status.text(), "")
        self.assertEqual(page.theme_status.property("role"), "caption")
        self.assertEqual(win.titlebar.theme_button.text(), "Midnight")

        # A real card click persists the preference and repaints every surface.
        page.theme_cards["light"].click()
        self._pump()
        self.assertEqual((win.theme.mode, win.theme.resolved), ("light", "light"))
        self.assertEqual(win.theme.tokens, TOKENS["light"])
        self.assertEqual(win.storage.get("theme_mode"), "light")
        self.assertEqual(win.titlebar.theme_button.text(), "Porcelain")
        self.assertEqual(page.theme_pill.text(), "PORCELAIN \u00b7 ACTIVE")
        self.assertEqual(page.theme_status.text(), "Porcelain selected \u2014 showing Porcelain.")
        self.assertEqual(page.theme_status.property("role"), "caption")
        self.assertEqual(win.toast.text(), "Appearance set to Porcelain")
        self.assertEqual(
            [mode for mode in MODE_ORDER if page.theme_cards[mode].isChecked()],
            ["light"],
        )

        page.theme_cards["dark"].click()
        self._pump()
        self.assertEqual((win.theme.mode, win.theme.resolved), ("dark", "dark"))
        self.assertEqual(win.theme.tokens, TOKENS["dark"])
        self.assertEqual(win.storage.get("theme_mode"), "dark")
        self.assertEqual(win.titlebar.theme_button.text(), "Midnight")
        self.assertEqual(page.theme_pill.text(), "MIDNIGHT \u00b7 ACTIVE")
        self.assertEqual(page.theme_status.text(), "Midnight selected \u2014 showing Midnight.")
        self.assertEqual(win.toast.text(), "Appearance set to Midnight")
        self.assertEqual(
            [mode for mode in MODE_ORDER if page.theme_cards[mode].isChecked()],
            ["dark"],
        )

        # The title-bar control changes the same ThemeManager; the visible
        # Settings cards and active pill must follow it without a revisit.
        win.titlebar.theme_button.click()
        self._pump()
        self.assertEqual((win.theme.mode, win.theme.resolved), ("light", "light"))
        self.assertTrue(page.theme_cards["light"].isChecked())
        self.assertFalse(page.theme_cards["dark"].isChecked())
        self.assertEqual(page.theme_pill.text(), "PORCELAIN \u00b7 ACTIVE")

        # Follow Windows uses the OS-resolved appearance while keeping the
        # explicit "system" preference both in storage and on the cards.
        page.theme_cards["system"].click()
        self._pump()
        resolved = win.theme.resolved
        self.assertIn(resolved, ("dark", "light"))
        resolved_title = "Midnight" if resolved == "dark" else "Porcelain"
        self.assertEqual(win.theme.mode, "system")
        self.assertEqual(win.theme.tokens, TOKENS[resolved])
        self.assertEqual(win.storage.get("theme_mode"), "system")
        self.assertEqual(win.titlebar.theme_button.text(), resolved_title)
        self.assertEqual(page.theme_pill.text(), f"FOLLOW WINDOWS \u00b7 {resolved.upper()}")
        self.assertEqual(
            page.theme_status.text(),
            f"Follow Windows selected \u2014 showing {resolved_title}.",
        )
        self.assertEqual(page.theme_status.property("role"), "caption")
        self.assertEqual(win.toast.text(), "Appearance set to Follow Windows")
        self.assertTrue(page.theme_cards["system"].isChecked())
        self.assertFalse(page.theme_cards["dark"].isChecked())
        self.assertFalse(page.theme_cards["light"].isChecked())

        before_mode = win.theme.mode
        before_storage = win.storage.get("theme_mode")
        self.assertFalse(page.set_theme("midnight-neon"))
        self.assertEqual(page.theme_status.text(), "Unknown appearance: midnight-neon")
        self.assertEqual(page.theme_status.property("role"), "error")
        self.assertEqual(win.theme.mode, before_mode)
        self.assertEqual(win.storage.get("theme_mode"), before_storage)
        self.assertEqual(
            [mode for mode in MODE_ORDER if page.theme_cards[mode].isChecked()],
            ["system"],
        )

        # A ThemeManager failure is reported in-place and does not claim success.
        win.show_toast("Sentinel")
        with patch.object(win.theme, "set_mode", side_effect=ValueError("Theme engine refused")) as set_mode:
            self.assertFalse(page.set_theme("dark"))
            set_mode.assert_called_once_with("dark")
        self.assertEqual(page.theme_status.text(), "Theme engine refused")
        self.assertEqual(page.theme_status.property("role"), "error")
        self.assertEqual(win.theme.mode, before_mode)
        self.assertEqual(win.toast.text(), "Sentinel")

        page.on_show()
        self.assertEqual(page.theme_status.text(), "")
        self.assertEqual(page.theme_status.property("role"), "caption")
        self.assertTrue(page.theme_cards["system"].isChecked())
        self.assertEqual(page.theme_pill.text(), f"FOLLOW WINDOWS \u00b7 {resolved.upper()}")

    def test_focus_defaults_save_validation_restore_persistence_and_status_refresh(self) -> None:
        win = self._reload(start_page="portal")
        self._tick()
        self._advance(1)
        self._tick()
        self.assertEqual(win.portal_page._last_stat_second, self.alarm_now[0].second)
        self.assertTrue(win.set_page("settings", animate=False))
        self._pump()
        page = win.settings_page
        fs = win.focus
        fp = win.focus_page

        self.assertFalse(page._loading)
        self.assertEqual(page.focus_active_pill.text(), "30\u2013240 MIN")
        expected_fields = {
            "focus_minutes_spin": (" min", 240, 30, 5, "Focus period length", "settingsFocusMinutesSpin"),
            "short_break_spin": (" min", 60, 1, 1, "Short break length", "settingsShortBreakSpin"),
            "long_break_spin": (" min", 240, 1, 5, "Long break length", "settingsLongBreakSpin"),
            "periods_spin": (" periods", 12, 2, 1, "Focus periods before a long break", "settingsPeriodsSpin"),
            "goal_spin": (" min", 720, 5, 5, "Daily focus goal", "settingsGoalSpin"),
        }
        for attr, (suffix, maximum, _lo, step, accessible, object_name) in expected_fields.items():
            spin = getattr(page, attr)
            self.assertEqual(spin.maximum(), maximum, attr)
            self.assertEqual(spin.suffix(), suffix, attr)
            self.assertEqual(spin.singleStep(), step, attr)
            self.assertEqual(spin.accessibleName(), accessible, attr)
            self.assertEqual(spin.objectName(), object_name, attr)
            self.assertEqual(spin.minimumHeight(), 36, attr)
            self.assertGreaterEqual(spin.sizeHint().height(), 36, attr)
        self.assertEqual(page.focus_minutes_spin.minimum(), 30)
        self.assertEqual(page.short_break_spin.minimum(), 1)
        self.assertEqual(page.long_break_spin.minimum(), 1)
        self.assertEqual(page.periods_spin.minimum(), 2)
        self.assertEqual(page.goal_spin.minimum(), 5)
        self.assertEqual(page.focus_minutes_spin.value(), 30)
        self.assertEqual(page.short_break_spin.value(), 5)
        self.assertEqual(page.long_break_spin.value(), 15)
        self.assertEqual(page.periods_spin.value(), 4)
        self.assertEqual(page.goal_spin.value(), 60)
        self.assertFalse(page.skip_switch.isChecked())
        self.assertTrue(page.session_sound_switch.isChecked())
        self.assertTrue(page.break_sound_switch.isChecked())
        self.assertEqual(page.session_sound_switch.accessibleName(), "Focus completion sound")
        self.assertEqual(page.break_sound_switch.accessibleName(), "Break completion sound")
        self.assertEqual(page.save_focus_button.text(), "Save focus defaults")
        self.assertEqual(page.save_focus_button.property("role"), "primary")
        self.assertEqual(page.reset_focus_button.text(), "Restore defaults")
        self.assertEqual(page.reset_focus_button.property("role"), "ghost")
        self.assertFalse(page.theme_status.text())

        defaults = {
            "focus_minutes": 30,
            "short_break_minutes": 5,
            "long_break_minutes": 15,
            "periods_before_long_break": 4,
            "daily_goal_minutes": 60,
            "skip_breaks": False,
            "end_of_session_sound": True,
            "end_of_break_sound": True,
            "ambient_sound": "None",
        }
        self.assertEqual(dict(fs.settings), defaults)
        self.assertIsNone(win.storage.get("focus_settings"))

        # Editing the form is deliberately not autosaved.
        page.focus_minutes_spin.setValue(75)
        page.short_break_spin.setValue(7)
        page.long_break_spin.setValue(20)
        page.periods_spin.setValue(3)
        page.goal_spin.setValue(90)
        page.skip_switch.click()
        page.session_sound_switch.click()
        page.break_sound_switch.click()
        self._pump()
        self.assertTrue(page.skip_switch.isChecked())
        self.assertFalse(page.session_sound_switch.isChecked())
        self.assertFalse(page.break_sound_switch.isChecked())
        self.assertEqual(dict(fs.settings), defaults)
        self.assertIsNone(win.storage.get("focus_settings"))
        self.assertEqual((fp.dial.phase_label.text(), fp.dial.time_label.text()), ("READY", "30:00"))
        self.assertEqual(fp.focus_minutes_spin.value(), 30)
        self.assertFalse(fp.skip_switch.isChecked())
        self.assertEqual(page.focus_status.text(), "")
        self.assertEqual(win.portal_page._last_stat_second, self.alarm_now[0].second)

        # Saving applies every staged value to the service, page and JSON store.
        page.save_focus_button.click()
        self._pump()
        first_saved = {
            "focus_minutes": 75,
            "short_break_minutes": 7,
            "long_break_minutes": 20,
            "periods_before_long_break": 3,
            "daily_goal_minutes": 90,
            "skip_breaks": True,
            "end_of_session_sound": False,
            "end_of_break_sound": False,
            "ambient_sound": "None",
        }
        self.assertEqual(dict(fs.settings), first_saved)
        self.assertEqual(win.storage.get("focus_settings"), first_saved)
        self.assertEqual(page.focus_status.text(), "Saved. Skip breaks is on \u2014 focus periods will roll straight into the next one.")
        self.assertEqual(page.focus_status.property("role"), "success")
        self.assertEqual(win.toast.text(), "Focus defaults saved")
        self.assertEqual(fp.focus_minutes_spin.value(), 75)
        self.assertTrue(fp.skip_switch.isChecked())
        self.assertEqual((fp.dial.phase_label.text(), fp.dial.time_label.text()), ("READY", "1:15:00"))
        self.assertEqual(fp.rule_note.text(), "Skip breaks is on: each focus period rolls straight into the next, with no recovery break.")
        self.assertEqual(win.portal_page._last_stat_second, -1)

        # A later tick or focus refresh must not overwrite unsaved Settings edits.
        page.goal_spin.setValue(120)
        self._advance(1)
        self._tick()
        win.on_focus_changed()
        self.assertEqual(page.goal_spin.value(), 120)
        self.assertEqual(fs.settings["daily_goal_minutes"], 90)
        self.assertEqual(win.portal_page._last_stat_second, -1)

        # Invalid combination: nothing is partially applied and no hook fires.
        before = dict(fs.settings)
        stored_before = win.storage.get("focus_settings")
        win.show_toast("Sentinel")
        page.short_break_spin.setValue(30)
        page.long_break_spin.setValue(25)
        with patch.object(win, "on_focus_changed", wraps=win.on_focus_changed) as hook:
            self.assertFalse(page.save_focus_defaults())
            hook.assert_not_called()
        self.assertEqual(page.focus_status.text(), "The long break cannot be shorter than the short break")
        self.assertEqual(page.focus_status.property("role"), "error")
        self.assertEqual(dict(fs.settings), before)
        self.assertEqual(win.storage.get("focus_settings"), stored_before)
        self.assertEqual(win.toast.text(), "Sentinel")
        self.assertEqual(win.portal_page._last_stat_second, -1)
        self.assertEqual((page.focus_minutes_spin.value(), page.goal_spin.value()), (75, 120))

        # Correcting the long break saves the whole form, including the
        # previously unsaved daily goal, with automatic breaks enabled.
        page.long_break_spin.setValue(40)
        page.skip_switch.click()
        with patch.object(win, "on_focus_changed", wraps=win.on_focus_changed) as hook:
            self.assertTrue(page.save_focus_defaults())
            hook.assert_called_once_with()
        auto_saved = {
            "focus_minutes": 75,
            "short_break_minutes": 30,
            "long_break_minutes": 40,
            "periods_before_long_break": 3,
            "daily_goal_minutes": 120,
            "skip_breaks": False,
            "end_of_session_sound": False,
            "end_of_break_sound": False,
            "ambient_sound": "None",
        }
        self.assertEqual(dict(fs.settings), auto_saved)
        self.assertEqual(win.storage.get("focus_settings"), auto_saved)
        self.assertEqual(page.focus_status.text(), "Saved. Automatic recovery breaks are on.")
        self.assertEqual(page.focus_status.property("role"), "success")
        self.assertEqual(win.toast.text(), "Focus defaults saved")
        self.assertFalse(fp.skip_switch.isChecked())
        self.assertEqual(
            fp.rule_note.text(),
            "When 75 minutes finish, a 30-minute short break begins automatically. After 3 focus periods, a 40-minute long break follows.",
        )
        self.assertEqual(fp.dial.time_label.text(), "1:15:00")
        self.assertEqual(fp.goal_caption.text(), "0% of your 120-minute daily goal")
        self.assertEqual(win.portal_page._last_stat_second, -1)

        # Persistence: a fresh process repopulates controls from the file, and
        # entering the page clears stale statuses without losing saved values.
        win = self._reload(start_page="settings")
        page = win.settings_page
        fs = win.focus
        fp = win.focus_page
        self.assertEqual(dict(fs.settings), auto_saved)
        self.assertEqual(win.storage.get("focus_settings"), auto_saved)
        self.assertEqual(
            [page.focus_minutes_spin.value(), page.short_break_spin.value(), page.long_break_spin.value(),
             page.periods_spin.value(), page.goal_spin.value()],
            [75, 30, 40, 3, 120],
        )
        self.assertFalse(page.skip_switch.isChecked())
        self.assertFalse(page.session_sound_switch.isChecked())
        self.assertFalse(page.break_sound_switch.isChecked())
        self.assertEqual(page.focus_active_pill.text(), "30\u2013240 MIN")
        self.assertEqual(page.focus_status.text(), "")
        self.assertEqual(page.theme_status.text(), "")
        self.assertEqual(fp.focus_minutes_spin.value(), 75)
        self.assertEqual((fp.dial.phase_label.text(), fp.dial.time_label.text()), ("READY", "1:15:00"))
        self.assertEqual(fp.goal_caption.text(), "0% of your 120-minute daily goal")

        # Restore defaults resets the rhythm, keeps the user's Focus ambience,
        # refreshes Focus/Portal and never touches the appearance preference.
        win.theme.set_mode("light")
        fs.update_settings(ambient_sound="Brown noise")
        stored_with_ambient = dict(fs.settings)
        self.assertEqual(stored_with_ambient["ambient_sound"], "Brown noise")
        # Render the hidden Portal cache first, so restore's invalidation is observable.
        self._advance(1)
        self.assertTrue(win.set_page("portal", animate=False))
        self._tick()
        self.assertEqual(win.portal_page._last_stat_second, self.alarm_now[0].second)
        self.assertTrue(win.set_page("settings", animate=False))
        self._pump()
        page.focus_minutes_spin.setValue(85)
        page.skip_switch.click()
        page.goal_spin.setValue(180)
        with patch.object(win, "on_focus_changed", wraps=win.on_focus_changed) as hook:
            self.assertTrue(page.restore_focus_defaults())
            hook.assert_called_once_with()
        restored = dict(defaults)
        restored["ambient_sound"] = "Brown noise"
        self.assertEqual(dict(fs.settings), restored)
        self.assertEqual(win.storage.get("focus_settings"), restored)
        self.assertEqual(page.focus_status.text(), "Defaults restored: 30-minute focus, automatic breaks, 60-minute daily goal.")
        self.assertEqual(page.focus_status.property("role"), "success")
        self.assertEqual(win.toast.text(), "Focus defaults restored")
        self.assertEqual(
            [page.focus_minutes_spin.value(), page.short_break_spin.value(), page.long_break_spin.value(),
             page.periods_spin.value(), page.goal_spin.value()],
            [30, 5, 15, 4, 60],
        )
        self.assertFalse(page.skip_switch.isChecked())
        self.assertTrue(page.session_sound_switch.isChecked())
        self.assertTrue(page.break_sound_switch.isChecked())
        self.assertEqual(fp.ambient_combo.currentText(), "Brown noise")
        self.assertEqual(fp.focus_minutes_spin.value(), 30)
        self.assertFalse(fp.skip_switch.isChecked())
        self.assertEqual((fp.dial.phase_label.text(), fp.dial.time_label.text()), ("READY", "30:00"))
        self.assertEqual(
            fp.rule_note.text(),
            "When 30 minutes finish, a 5-minute short break begins automatically. After 4 focus periods, a 15-minute long break follows.",
        )
        self.assertEqual(fp.goal_caption.text(), "0% of your 60-minute daily goal")
        self.assertEqual(win.theme.mode, "light")
        self.assertEqual(win.portal_page._last_stat_second, -1)

        # Leaving and revisiting reloads saved settings and clears transient UI.
        page.focus_minutes_spin.setValue(95)
        page.goal_spin.setValue(200)
        page.focus_status.setText("stale focus")
        page.theme_status.setText("stale theme")
        self.assertTrue(win.set_page("portal", animate=False))
        self._pump()
        self.assertTrue(win.set_page("settings", animate=False))
        self._pump()
        self.assertEqual(page.focus_minutes_spin.value(), 30)
        self.assertEqual(page.short_break_spin.value(), 5)
        self.assertEqual(page.goal_spin.value(), 60)
        self.assertFalse(page.skip_switch.isChecked())
        self.assertEqual(fp.focus_minutes_spin.value(), 30)
        self.assertEqual(dict(fs.settings), restored)
        self.assertEqual(page.focus_status.text(), "")
        self.assertEqual(page.theme_status.text(), "")
        self.assertEqual(page.focus_status.property("role"), "caption")
        self.assertEqual(page.theme_status.property("role"), "caption")
        self.assertEqual(page.profile_pill.text(), "ISOLATED PROFILE")
        self.assertEqual(page.storage_meta.text().split(" \u00b7 ")[0], "Present")
        self.assertTrue(page.storage_meta.text().endswith("plain UTF-8 JSON"))

    def test_active_session_keeps_countdown_while_saved_defaults_shape_future_breaks(self) -> None:
        win = self._reload(start_page="focus")
        fs = win.focus
        fp = win.focus_page
        page = win.settings_page
        fp.start_button.click()
        self._pump()
        self.assertTrue(fs.active)
        self.assertEqual((fs.phase, fs.phase_total_seconds(), fs.remaining_seconds()), (PHASE_FOCUS, 1800.0, 1800.0))
        self.assertEqual((fp.dial.phase_label.text(), fp.dial.time_label.text()), ("FOCUSING", "30:00"))
        self.assertEqual(page.focus_active_pill.text(), "SESSION ACTIVE")

        self._advance(120)
        self._tick()
        self.assertEqual((fp.dial.phase_label.text(), fp.dial.time_label.text()), ("FOCUSING", "28:00"))
        self.assertEqual(win.portal_page._last_stat_second, -1)
        self.assertTrue(win.set_page("settings", animate=False))
        self._pump()
        self.assertEqual(page.focus_active_pill.text(), "SESSION ACTIVE")

        # New defaults: 45-minute focus, 7-minute short break, 20-minute long
        # break after 2 periods, 90-minute daily goal. The active 30-minute
        # countdown must not jump back to 45:00 or lose its timeline.
        page.focus_minutes_spin.setValue(45)
        page.short_break_spin.setValue(7)
        page.long_break_spin.setValue(20)
        page.periods_spin.setValue(2)
        page.goal_spin.setValue(90)
        page.save_focus_button.click()
        self._pump()
        self.assertTrue(fs.active)
        self.assertEqual(fs.phase, PHASE_FOCUS)
        self.assertEqual(fs.phase_total_seconds(), 1800.0)
        self.assertEqual(fs.remaining_seconds(), 1680.0)
        self.assertEqual((fp.dial.phase_label.text(), fp.dial.time_label.text()), ("FOCUSING", "28:00"))
        self.assertEqual(fp.focus_minutes_spin.value(), 45)
        self.assertTrue(fp.focus_minutes_spin.isEnabled() is False)
        self.assertEqual(page.focus_active_pill.text(), "SESSION ACTIVE")
        self.assertEqual(page.focus_status.text(), "Saved. Automatic recovery breaks are on.")
        self.assertEqual(page.focus_status.property("role"), "success")
        self.assertEqual(win.toast.text(), "Focus defaults saved")
        self.assertEqual(
            fp.rule_note.text(),
            "When 45 minutes finish, a 7-minute short break begins automatically. After 2 focus periods, a 20-minute long break follows. "
            "Changes to period length apply to your next session.",
        )
        self.assertEqual(
            {k: fs.settings[k] for k in ("focus_minutes", "short_break_minutes", "long_break_minutes", "periods_before_long_break", "daily_goal_minutes")},
            {"focus_minutes": 45, "short_break_minutes": 7, "long_break_minutes": 20, "periods_before_long_break": 2, "daily_goal_minutes": 90},
        )

        # An unsaved edit on the now-visible Settings page survives focus
        # ticks and event-driven refreshes until the user saves or leaves.
        page.goal_spin.setValue(120)
        self._advance(1)
        self._tick()
        self.assertEqual(page.goal_spin.value(), 120)
        self.assertEqual(fs.settings["daily_goal_minutes"], 90)

        # Finish the original 30-minute period: the new 7-minute short break
        # applies immediately to the automatic break.
        self._advance(1679)
        self._tick()
        self.assertEqual(fs.phase, PHASE_SHORT_BREAK)
        self.assertEqual(fs.phase_total_seconds(), 420.0)
        self.assertEqual(fs.remaining_seconds(), 420.0)
        self.assertEqual((fp.dial.phase_label.text(), fp.dial.time_label.text()), ("SHORT BREAK", "07:00"))
        self.assertEqual(win.toast.text(), "Focus period complete \u2014 7-minute short break started automatically.")
        self.assertEqual(win.sound.chime_history, ["focus_chime.wav"])
        self.assertEqual(page.focus_active_pill.text(), "SESSION ACTIVE")
        self.assertEqual(page.goal_spin.value(), 120)  # still unsaved
        self.assertEqual(win.portal_page._last_stat_second, -1)

        # After that break, the next focus period uses the new 45-minute default.
        self._advance(420)
        self._tick()
        self.assertEqual(fs.phase, PHASE_FOCUS)
        self.assertEqual(fs.phase_total_seconds(), 2700.0)
        self.assertEqual(fs.remaining_seconds(), 2700.0)
        self.assertEqual((fp.dial.phase_label.text(), fp.dial.time_label.text()), ("FOCUSING", "45:00"))
        self.assertEqual(win.toast.text(), "Break complete \u2014 your next focus period begins now.")
        self.assertEqual(win.sound.chime_history, ["focus_chime.wav", "break_chime.wav"])
        self.assertEqual(page.goal_spin.value(), 120)

        # Two completed focus periods now trigger the newly configured
        # 20-minute long break.
        self._advance(2700)
        self._tick()
        self.assertEqual(fs.phase, PHASE_LONG_BREAK)
        self.assertEqual(fs.phase_total_seconds(), 1200.0)
        self.assertEqual(fs.remaining_seconds(), 1200.0)
        self.assertEqual(fs.periods_since_long_break, 0)
        self.assertEqual((fp.dial.phase_label.text(), fp.dial.time_label.text()), ("LONG BREAK", "20:00"))
        self.assertEqual(win.toast.text(), "Focus period complete \u2014 20-minute long break started automatically.")
        self.assertEqual(win.sound.chime_history, ["focus_chime.wav", "break_chime.wav", "focus_chime.wav"])
        self.assertEqual(page.goal_spin.value(), 120)

        # Explicit opt-out saved during the long break leaves that break
        # intact; after it finishes, later completed focus periods roll
        # straight into the next focus period instead of taking breaks.
        page.goal_spin.setValue(90)
        page.skip_switch.click()
        self.assertTrue(page.save_focus_defaults())
        self.assertEqual(page.focus_status.text(), "Saved. Skip breaks is on \u2014 focus periods will roll straight into the next one.")
        self.assertEqual(win.toast.text(), "Focus defaults saved")
        self.assertTrue(fs.settings["skip_breaks"])
        self.assertEqual(win.storage.get("focus_settings")["skip_breaks"], True)
        self.assertEqual((fs.phase, fs.phase_total_seconds(), fs.remaining_seconds()), (PHASE_LONG_BREAK, 1200.0, 1200.0))
        self.assertEqual((fp.dial.phase_label.text(), fp.dial.time_label.text()), ("LONG BREAK", "20:00"))
        self.assertEqual(fp.rule_note.text(), "Skip breaks is on: each focus period rolls straight into the next, with no recovery break.")

        self._advance(1200)
        self._tick()
        self.assertEqual(fs.phase, PHASE_FOCUS)
        self.assertEqual((fs.phase_total_seconds(), fs.remaining_seconds()), (2700.0, 2700.0))
        self.assertEqual(win.toast.text(), "Break complete \u2014 your next focus period begins now.")
        self.assertEqual(win.sound.chime_history, ["focus_chime.wav", "break_chime.wav", "focus_chime.wav", "break_chime.wav"])

        self._advance(2700)
        self._tick()
        self.assertEqual(fs.phase, PHASE_FOCUS)  # immediately rolls into the next focus
        self.assertFalse(fs.paused)
        self.assertEqual((fs.phase_total_seconds(), fs.remaining_seconds()), (2700.0, 2700.0))
        self.assertEqual((fp.dial.phase_label.text(), fp.dial.time_label.text()), ("FOCUSING", "45:00"))
        self.assertEqual(win.toast.text(), "Focus period complete \u2014 the next focus period begins now. Breaks are skipped.")
        self.assertEqual(win.sound.chime_history, ["focus_chime.wav", "break_chime.wav", "focus_chime.wav", "break_chime.wav", "focus_chime.wav"])
        self.assertEqual(page.focus_active_pill.text(), "SESSION ACTIVE")
        self.assertEqual(page.focus_status.text(), "Saved. Skip breaks is on \u2014 focus periods will roll straight into the next one.")
        self.assertEqual(win.storage.get("focus_settings")["skip_breaks"], True)
        self.assertEqual(win.storage.get("focus_settings")["daily_goal_minutes"], 90)

        # Ending the session leaves saved defaults untouched.
        fp.end_button.click()
        self._pump()
        self.assertFalse(fs.active)
        self.assertEqual(page.focus_active_pill.text(), "30\u2013240 MIN")
        self.assertIsNone(win.sound.current_ambient)
        self.assertTrue(fs.settings["skip_breaks"])
        self.assertEqual(fp.start_button.isEnabled(), True)

    def test_transparency_about_storage_path_and_profile_actions(self) -> None:
        win = self._reload(start_page="settings")
        page = win.settings_page
        # First launch seeds timers and starter cities, so a real profile is
        # already on disk before Settings is opened.
        self.assertTrue(self.store_path.exists())
        self.assertEqual(page.profile_pill.text(), "ISOLATED PROFILE")
        self.assertEqual(page.storage_path_label.text(), str(Path(self.store_path)))
        self.assertEqual(page.storage_path_label.objectName(), "settingsStoragePath")
        self.assertTrue(page.storage_meta.text().startswith("Present \u00b7 "))
        self.assertTrue(page.storage_meta.text().endswith(" \u00b7 plain UTF-8 JSON"))
        self.assertTrue(page.storage_path_label.textInteractionFlags() & Qt.TextInteractionFlag.TextSelectableByMouse)

        # Storage size descriptions and profile classification.
        self.store_path.unlink()
        page._refresh_storage_info()
        self.assertEqual(page.storage_meta.text(), "Not written yet \u2014 created by your first change")
        self.store_path.write_bytes(b"x" * 12)
        page._refresh_storage_info()
        self.assertEqual(page.storage_meta.text(), "Present \u00b7 12 bytes on disk \u00b7 plain UTF-8 JSON")
        self.store_path.write_bytes(b"x" * 2048)
        page._refresh_storage_info()
        self.assertEqual(page.storage_meta.text(), "Present \u00b7 2.0 KB on disk \u00b7 plain UTF-8 JSON")
        with patch.dict(os.environ, {"CHRONOS_DATA_DIR": "   "}, clear=False):
            page._refresh_storage_info()
            self.assertEqual(page.profile_pill.text(), "LOCAL PROFILE")
        page._refresh_storage_info()
        self.assertEqual(page.profile_pill.text(), "ISOLATED PROFILE")
        with patch("ui.pages.settings.Path.exists", return_value=True), \
             patch("ui.pages.settings.Path.stat", side_effect=OSError("denied")):
            page._refresh_storage_info()
        self.assertEqual(page.storage_meta.text(), "Present \u00b7 plain UTF-8 JSON")
        self.store_path.unlink()
        page._refresh_storage_info()
        self.assertEqual(page.storage_meta.text(), "Not written yet \u2014 created by your first change")

        # Honest product disclosures and About card.
        texts = [label.text() for label in page.findChildren(QLabel)]
        for expected in (
            "Assistant",
            "A deterministic, private on-device intent engine \u2014 not a cloud LLM. It recognises a fixed set of time commands locally; no model, account, API key or telemetry is involved.",
            "Network",
            "Manual weather is an atmosphere studio and never goes online. Optional Open-Meteo sync runs only when you press the button, sending the city name you enter.",
            "Ringing",
            "Alarms, timers and focus chimes ring only while CHRONOS is open. Closing the app stops playback; there is no background service or system notification daemon.",
            "Time Capsules",
            "Capsules are local, time-locked plaintext \u2014 not encrypted. The unlock time is a UI gate; anyone with access to your Windows profile or the state file can read the text.",
            "Quiet software, plainly explained",
            "Your data, in one place",
            "Alarms, timers, focus history, cities, weather, capsules, studio presets, ambience and preferences live in one local JSON file.",
            "STATE FILE",
            "CHRONOS",
            "v1.0.0",
            "Temporal Observatory",
            "UNSIGNED BUILD",
            "Not code-signed \u2014 SmartScreen may warn",
            "This community build is unsigned. It has no accounts, ads, telemetry, fabricated ratings or engagement prompts. Built as a separate application; it does not modify or depend on another clock app.",
        ):
            self.assertIn(expected, texts)
        self.assertTrue(any(t.startswith("Native Qt \u00b7 Python ") and " \u00b7 PySide6 " in t for t in texts))
        logo = page.findChild(QLabel, "settingsLogo")
        self.assertIsNotNone(logo)
        self.assertEqual((logo.width(), logo.height()), (62, 62))
        self.assertFalse(logo.pixmap().isNull())

        # Copy path uses the real clipboard API abstraction and reports both
        # the success and unavailable paths honestly.
        class FakeClipboard:
            def __init__(self) -> None:
                self.value = None

            def setText(self, text: str) -> None:
                self.value = text

        clipboard = FakeClipboard()
        win.show_toast("Sentinel")
        with patch("ui.pages.settings.QGuiApplication.clipboard", return_value=clipboard):
            page.copy_path_button.click()
        self.assertEqual(clipboard.value, str(Path(self.store_path)))
        self.assertEqual(win.toast.text(), "Profile path copied to clipboard")
        clipboard.value = None
        with patch("ui.pages.settings.QGuiApplication.clipboard", return_value=clipboard):
            self.assertTrue(page.copy_profile_path())
        self.assertEqual(clipboard.value, str(Path(self.store_path)))
        with patch("ui.pages.settings.QGuiApplication.clipboard", return_value=None):
            win.show_toast("Sentinel")
            self.assertFalse(page.copy_profile_path())
        self.assertEqual(win.toast.text(), "Clipboard is unavailable")

        # Opening the containing folder is delegated to the desktop service;
        # tests stub it so no Explorer window is ever spawned.
        expected_parent = str(Path(self.store_path).parent)
        win.show_toast("Sentinel")
        with patch("ui.pages.settings.QDesktopServices.openUrl", return_value=True) as open_url:
            page.open_folder_button.click()
            self.assertEqual(open_url.call_count, 1)
            url = open_url.call_args.args[0]
            self.assertTrue(url.isLocalFile())
            self.assertEqual(Path(url.toLocalFile()), Path(expected_parent))
            self.assertEqual(win.toast.text(), "Sentinel")
            open_url.reset_mock()
            self.assertTrue(page.open_profile_folder())
            open_url.assert_called_once()
            url = open_url.call_args.args[0]
            self.assertEqual(Path(url.toLocalFile()), Path(expected_parent))
        with patch("ui.pages.settings.QDesktopServices.openUrl", return_value=False) as open_url:
            win.show_toast("Sentinel")
            self.assertFalse(page.open_profile_folder())
            open_url.assert_called_once()
        self.assertEqual(win.toast.text(), f"Profile folder: {expected_parent}")
        with patch("ui.pages.settings.Path.mkdir", side_effect=PermissionError("denied")) as mkdir, \
             patch("ui.pages.settings.QDesktopServices.openUrl", return_value=True) as open_url:
            self.assertFalse(page.open_profile_folder())
            mkdir.assert_called_once()
            open_url.assert_not_called()
        self.assertEqual(win.toast.text(), "Could not open profile folder: denied")
