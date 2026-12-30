"""Capture retained CHRONOS screenshots from the real native Qt window.

Every screenshot is an opaque ``QWidget.grab()`` of the full MainWindow rendered
by the native Windows Qt platform plugin. The run uses a throw-away
CHRONOS_DATA_DIR, the dummy audio backend and reduced motion; the real
%LOCALAPPDATA%\\CHRONOS profile is never opened. Representative local data is
staged (alarms, running timers/stopwatch/focus, weather studio, capsules,
ambient scene, clock design and a short assistant conversation) so each module
can be reviewed in a realistic state in both Midnight and Porcelain.

Usage:
    python scripts/capture_screenshots.py [--out docs/screenshots]
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
import tempfile
import time
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Isolate the run before importing any service or Qt module.
CAPTURE_ROOT = Path(tempfile.mkdtemp(prefix="chronos-capture-"))
PROFILE = CAPTURE_ROOT / "profile"
PROFILE.mkdir(parents=True, exist_ok=True)
os.environ["CHRONOS_DATA_DIR"] = str(PROFILE)
os.environ["CHRONOS_SOUND_BACKEND"] = "dummy"
os.environ["CHRONOS_REDUCED_MOTION"] = "1"
if sys.platform == "win32":
    os.environ["QT_QPA_PLATFORM"] = "windows"

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtWidgets import QApplication, QScrollArea  # noqa: E402

from services.alarm_service import AlarmService  # noqa: E402
from services.ambient_service import AmbientService  # noqa: E402
from services.assistant_service import AssistantService  # noqa: E402
from services.capsule_service import CapsuleService  # noqa: E402
from services.focus_service import FocusService  # noqa: E402
from services.sound_service import SoundService  # noqa: E402
from services.stopwatch_service import StopwatchService  # noqa: E402
from services.storage import Storage  # noqa: E402
from services.studio_service import StudioService  # noqa: E402
from services.timer_service import TimerService  # noqa: E402
from services.weather_service import WeatherService  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402
from ui.theme import app_font  # noqa: E402

PAGES: tuple[tuple[str, str], ...] = (
    ("portal", "01_time_portal"),
    ("world", "02_world_clock"),
    ("alarms", "03_alarm_system"),
    ("timers", "04_timers"),
    ("stopwatch", "05_stopwatch"),
    ("focus", "06_focus_sessions"),
    ("capsules", "07_time_capsule"),
    ("weather", "08_weather_clock"),
    ("ambient", "09_ambient_clock"),
    ("studio", "10_clock_studio"),
    ("assistant", "11_intelligence"),
    ("settings", "12_settings"),
)


class StagedState:
    """Isolated services + fake clocks with visually representative local data."""

    def __init__(self, store: Storage, real_now: datetime) -> None:
        self.store = store
        self.sound = SoundService("dummy")
        real_epoch = real_now.timestamp()
        self.real_clock = [real_epoch]
        self.timer_clock = [1000.0]
        self.watch_clock = [2000.0]
        self.focus_clock = [3000.0]
        self.ambient_clock = [4000.0]
        self.today = date.today()

        # ---------------------------------------------------------- world list
        store.set("world_cities", ["redmond", "new_york", "london", "tokyo", "paris", "singapore"])

        # --------------------------------------------------------------- alarms
        alarms = AlarmService(store)
        self.alarms = alarms

        def slot(minutes: int) -> tuple[int, int]:
            target = (real_now + timedelta(minutes=minutes)).replace(second=0, microsecond=0)
            return target.hour, target.minute

        h, m = slot(25)
        alarms.add_alarm(h, m, "Sunrise stretch", repeat=True, repeat_days=[0, 1, 2, 3, 4, 5, 6],
                         sound="Sunrise", snooze_minutes=10)
        h, m = slot(95)
        alarms.add_alarm(h, m, "Stand-up & breathe", sound="Chimes", snooze_minutes=5)
        h, m = slot(190)
        alarms.add_alarm(h, m, "Hydration pause", enabled=False, sound="Chimes", snooze_minutes=10)
        h, m = slot(330)
        alarms.add_alarm(h, m, "Wind down", repeat=True, repeat_days=[5, 6],
                         sound="Classic", snooze_minutes=15)

        # --------------------------------------------------------------- timers
        timers = TimerService(store, clock=lambda: self.timer_clock[0])
        self.timers = timers
        by_seconds = {round(item.total_ms / 1000): item for item in timers.timers}
        for seconds, name in (
            (60, "Espresso shot"),
            (180, "Tea steep"),
            (300, "Pour-over coffee"),
            (600, "Deep stretch"),
        ):
            timers.update_timer(by_seconds[seconds].id, name, seconds)
        timers.add_timer("Warm bread", 15 * 60)
        timers.add_timer("Inbox sprint", 25 * 60)
        coffee = by_seconds[300].id
        tea = by_seconds[180].id
        stretch = by_seconds[600].id
        self.timer_clock[0] = 1000.0
        for timer_id in (coffee, tea, stretch):
            timers.start(timer_id)
        self.timer_clock[0] = 1040.0
        timers.tick()
        timers.pause(stretch)
        self.timer_clock[0] = 1076.0
        timers.tick()

        # ------------------------------------------------------------- stopwatch
        watch = StopwatchService(clock=lambda: self.watch_clock[0])
        self.stopwatch = watch
        self.watch_clock[0] = 2000.0
        watch.start()
        for seconds in (74.20, 68.42, 83.10, 72.80):
            self.watch_clock[0] += seconds
            watch.lap()
        self.watch_clock[0] += 43.86  # total 05:42.38, still running, four laps

        # ----------------------------------------------------------------- focus
        focus = FocusService(store, clock=lambda: self.focus_clock[0], today_fn=lambda: self.today)
        self.focus = focus
        for days_ago, minutes in ((6, 50), (5, 72), (4, 80), (3, 45), (2, 75), (1, 58)):
            focus.history[(self.today - timedelta(days=days_ago)).isoformat()] = minutes * 60.0
        focus.update_settings(focus_minutes=45, daily_goal_minutes=90, ambient_sound="Soft rain")
        store.set("focus_intention", "Design the winter reading room")
        self.focus_clock[0] = 3000.0
        focus.start()
        self.focus_clock[0] += 740.0  # 12m 20s elapsed -> 32:40 remaining
        focus.tick()

        # --------------------------------------------------------------- ambient
        ambient = AmbientService(store, clock=lambda: self.ambient_clock[0])
        self.ambient = ambient
        ambient.update_settings(scene="Aurora Veil", sound="Soft rain", breathe=True, timer_minutes=30)
        self.ambient_clock[0] = 4000.0
        ambient.start_timer()
        self.ambient_clock[0] += 600.0  # 20:00 remaining on the sleep timer

        # --------------------------------------------------------------- weather
        weather = WeatherService(store, clock=lambda: self.real_clock[0])
        self.weather = weather
        weather.update_manual(
            city="Kyoto", region="Kyoto", country="Japan", condition="rain",
            temperature=16.0, humidity=78, wind_kph=12.0,
        )

        # -------------------------------------------------------------- capsules
        capsules = CapsuleService(store, clock=lambda: self.real_clock[0])
        self.capsules = capsules
        self.real_clock[0] = real_epoch - 45 * 86400
        opened = capsules.create(
            "Before the first frost",
            "You kept going even when the plan changed. Remember how impossible this week felt a month ago - "
            "and how quietly you carried it. Rest tonight, then begin again.",
            real_epoch - 4 * 86400, accent="Rose",
        )
        self.real_clock[0] = real_epoch - 2 * 86400
        capsules.create(
            "Open when the work ships",
            "You shipped it. Not perfectly, not without fear, but you finished. Close the laptop, take the long walk, "
            "and let this one be enough for today.",
            real_epoch - 45 * 60, accent="Solar",
        )
        self.real_clock[0] = real_epoch - 3600
        capsules.create(
            "Letter to next season",
            "By the time you read this, the mornings should be longer and the desk by the window will finally have light. "
            "Did you keep the Sunday walks? Did you make room for the quieter ambition? Whatever changed, I hope you "
            "still notice the sky.",
            real_epoch + 9 * 86400 + 4 * 3600, accent="Verdant",
        )
        self.real_clock[0] = real_epoch
        capsules.open(opened.id, real_epoch - 3 * 86400)

        # ---------------------------------------------------------------- studio
        studio = StudioService(store)
        self.studio = studio
        studio.update_settings(face="Aurum", palette="Solar", glow=68, show_seconds=True, show_date=True, show_numerals=True)
        studio.save_preset("Golden hour")
        studio.update_settings(face="Celestial", palette="Aurora", glow=86)
        studio.save_preset("Midnight orbit")
        studio.update_settings(face="Minimal", palette="Mono", glow=38, show_date=False)
        studio.save_preset("Paper & ink")
        studio.apply_preset("Golden hour")

        # ------------------------------------------------ assistant conversation
        assistant = AssistantService(alarms, timers, focus, weather, now_fn=lambda: real_now)
        self.assistant = assistant
        history: list[dict[str, str]] = []
        for prompt in ("What time is in Tokyo?", "What's the weather?"):
            reply = assistant.handle(prompt)
            history.append({"role": "user", "text": prompt})
            history.append({"role": "bot", "text": reply.text})
        store.set("assistant_history", history)

    def overrides(self) -> dict[str, object]:
        return {
            "alarms": self.alarms,
            "timers": self.timers,
            "stopwatch": self.stopwatch,
            "focus": self.focus,
            "ambient": self.ambient,
            "weather": self.weather,
            "capsules": self.capsules,
            "studio": self.studio,
            "assistant": self.assistant,
        }


def _drain(app: QApplication, rounds: int = 5, delay: float = 0.025) -> None:
    for _ in range(rounds):
        app.processEvents()
        time.sleep(delay)
    app.processEvents()


def capture(out_dir: Path, width: int, height: int) -> list[Path]:
    if sys.platform == "win32":
        os.environ["QT_QPA_PLATFORM"] = "windows"
    app = QApplication.instance() or QApplication([])
    if app.platformName() != "windows":
        raise RuntimeError(f"These retained captures require the native windows Qt platform, got {app.platformName()!r}")
    app.setStyle("Fusion")
    app.setFont(app_font())
    app.setApplicationName("CHRONOS")
    app.setApplicationVersion("1.0.0")

    store = Storage(PROFILE / "state.json")
    real_now = datetime.now().astimezone().replace(microsecond=0)
    stage = StagedState(store, real_now)
    win = MainWindow(storage=store, sound=stage.sound, start_page="portal", service_overrides=stage.overrides())
    win._ticker.stop()
    win.resize(width, height)
    win.show()
    _drain(app, 8)

    saved: list[Path] = []
    try:
        for mode in ("dark", "light"):
            if mode == "light":
                win.theme.set_mode("light")
                _drain(app, 4)
            target = out_dir / mode
            target.mkdir(parents=True, exist_ok=True)
            for key, stem in PAGES:
                win.set_page(key, persist=False, animate=False)
                win.toast.hide()
                page = win.pages[key]
                if isinstance(page, QScrollArea):
                    page.verticalScrollBar().setValue(0)
                _drain(app, 3)
                # One deterministic controller tick renders the current page
                # against real wall time without advancing fake service clocks.
                win._main_tick(now=datetime.now().astimezone())
                win.toast.hide()
                if key == "assistant":
                    page._scroll_to_bottom()
                if isinstance(page, QScrollArea):
                    page.verticalScrollBar().setValue(0) if key != "assistant" else None
                _drain(app, 4, 0.03)
                pixmap = win.grab()
                if pixmap.isNull():
                    raise RuntimeError(f"Empty grab for {mode}/{key}")
                image = pixmap.toImage()
                if (image.width(), image.height()) != (width, height):
                    # Qt can return device-pixel grabs under fractional scaling;
                    # retain the real opaque grab at its native pixel size.
                    print(f"note: {mode}/{key} grabbed at {image.width()}x{image.height()}")
                if image.pixelColor(0, 0).alpha() != 255 or image.pixelColor(width - 1, height - 1).alpha() != 255:
                    raise RuntimeError(f"Non-opaque grab for {mode}/{key}")
                path = target / f"{stem}.png"
                if not pixmap.save(str(path), "PNG"):
                    raise RuntimeError(f"Could not save {path}")
                saved.append(path)
                print(f"captured {mode}/{path.name} {image.width()}x{image.height()} {path.stat().st_size} bytes", flush=True)
    finally:
        win._ticker.stop()
        win.hide()
        win.close()
        _drain(app, 2, 0.01)
    return saved


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "docs" / "screenshots")
    parser.add_argument("--width", type=int, default=1440)
    parser.add_argument("--height", type=int, default=900)
    args = parser.parse_args(argv)
    out_dir = args.out.resolve()
    try:
        saved = capture(out_dir, args.width, args.height)
    finally:
        # At this point the window is closed and Qt has released its files.
        shutil.rmtree(CAPTURE_ROOT, ignore_errors=True)
    print(f"Saved {len(saved)} native screenshots to {out_dir}")
    return 0 if len(saved) == len(PAGES) * 2 else 1


if __name__ == "__main__":
    raise SystemExit(main())
