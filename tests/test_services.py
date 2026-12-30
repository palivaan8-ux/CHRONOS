"""Service-level regression tests for CHRONOS (no Qt widgets required).

Every test runs against a throw-away profile directory. No test touches the
real %LOCALAPPDATA%\\CHRONOS profile or WindowsClock's data.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
import wave
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services import time_service as ts
from services.alarm_service import ALARM_SOUNDS, Alarm, AlarmService, snooze_text
from services.ambient_service import AmbientService, SCENES, SOUNDS, TIMER_CHOICES
from services.assistant_service import AssistantService, parse_duration_seconds
from services.capsule_service import (
    ACCENTS, CapsuleService, format_countdown, format_unlock_date, utc_iso,
)
from services.focus_service import (
    DEFAULT_SETTINGS as FOCUS_DEFAULTS, FocusService, MAX_FOCUS_MINUTES, MIN_FOCUS_MINUTES,
    PHASE_FOCUS, PHASE_LONG_BREAK, PHASE_SHORT_BREAK, format_remaining, goal_display,
)
from services.sound_service import (
    ALERT, AMBIENT, AMBIENT_FILES, CHIME, SoundService, sound_path,
)
from services.stopwatch_service import StopwatchService, format_elapsed
from services.storage import Storage, default_state_path
from services.studio_service import (
    DEFAULT_SETTINGS as STUDIO_DEFAULTS, FACES, MAX_PRESETS, MAX_PRESET_NAME, PALETTES, StudioService,
)
from services.timer_service import (
    FINISHED, IDLE, MAX_TIMER_SECONDS, PAUSED, RUNNING, TimerService, display_seconds, format_clock,
)
from services.weather_service import (
    WeatherError, WeatherService, condition_from_wmo, fetch_open_meteo,
)


class TempProfileCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="chronos-svc-")
        self.addCleanup(self._tmp.cleanup)
        self.profile = Path(self._tmp.name)

    def storage(self, name: str = "state.json") -> Storage:
        return Storage(self.profile / name)


# ============================================================================
class StorageTests(TempProfileCase):
    def test_roundtrip_deepcopy_and_delete(self) -> None:
        store = self.storage()
        self.assertFalse(store.path.exists())
        self.assertEqual(store.get("missing", 42), 42)
        self.assertTrue(store.set("theme_mode", "light"))
        self.assertTrue(store.path.exists())
        raw = json.loads(store.path.read_text(encoding="utf-8"))
        self.assertEqual(raw["version"], 1)
        self.assertEqual(raw["theme_mode"], "light")
        nested = {"a": [1, 2]}
        store.set("nested", nested)
        nested["a"].append(3)
        self.assertEqual(store.get("nested"), {"a": [1, 2]})
        fetched = store.get("nested")
        fetched["a"].append(9)
        self.assertEqual(store.get("nested"), {"a": [1, 2]})
        self.assertFalse((store.path.parent / "state.json.tmp").exists())
        fresh = self.storage()
        self.assertEqual(fresh.get("nested"), {"a": [1, 2]})
        self.assertTrue(fresh.delete("theme_mode"))
        self.assertIsNone(fresh.get("theme_mode"))
        self.assertIsNone(Storage(store.path).get("theme_mode"))

    def test_corruption_is_quarantined_and_recovery_is_reported(self) -> None:
        path = self.profile / "state.json"
        path.write_text("{not valid json at all", encoding="utf-8")
        store = Storage(path)
        self.assertTrue(store.recovered_from_corruption)
        self.assertTrue(store.last_error)
        self.assertEqual(store.as_dict(), {})
        backups = list(self.profile.glob("state.json.corrupt-*"))
        self.assertEqual(len(backups), 1)
        self.assertFalse(path.exists())
        self.assertTrue(store.set("theme_mode", "dark"))
        healthy = Storage(path)
        self.assertFalse(healthy.recovered_from_corruption)
        self.assertEqual(healthy.get("theme_mode"), "dark")

    def test_non_object_json_is_treated_as_corrupt(self) -> None:
        path = self.profile / "state.json"
        path.write_text("[1, 2, 3]", encoding="utf-8")
        store = Storage(path)
        self.assertTrue(store.recovered_from_corruption)
        self.assertEqual(store.as_dict(), {})

    def test_save_failure_is_reported_not_raised(self) -> None:
        store = self.storage()
        self.assertTrue(store.set("theme_mode", "dark"))
        # Simulate a disk-full / locked-file failure at the atomic rename step.
        with patch("services.storage.os.replace", side_effect=OSError("simulated disk full")):
            self.assertFalse(store.set("theme_mode", "light"))
        self.assertIn("simulated disk full", store.last_error)
        # The on-disk file is the last good version; the in-memory value was attempted.
        self.assertEqual(Storage(store.path).get("theme_mode"), "dark")
        self.assertEqual(store.get("theme_mode"), "light")
        self.assertTrue(store.set("theme_mode", "light"))
        self.assertIsNone(store.last_error)

    def test_default_path_honours_override_and_ignores_legacy_variable(self) -> None:
        env = {"CHRONOS_DATA_DIR": str(self.profile / "alt"), "LOCALAPPDATA": str(self.profile / "fake-local")}
        with patch.dict(os.environ, env, clear=False):
            self.assertEqual(default_state_path(), self.profile / "alt" / "state.json")
        env = {"CHRONOS_DATA_DIR": "", "WINDOWSCLOCK_DATA_DIR": str(self.profile / "legacy"), "LOCALAPPDATA": str(self.profile / "fake-local")}
        with patch.dict(os.environ, env, clear=False):
            self.assertEqual(default_state_path(), self.profile / "fake-local" / "CHRONOS" / "state.json")
            self.assertNotIn("WINDOWSCLOCK", str(default_state_path()))


class TimeServiceTests(unittest.TestCase):
    def test_atlas_is_complete_and_every_zone_resolves(self) -> None:
        self.assertEqual(len(ts.CITIES), 177)
        self.assertEqual(ts.validate_city_database(), [])
        self.assertEqual(len({c.id for c in ts.CITIES}), 177)
        self.assertIsNone(ts.get_zone("Not/A_Zone"))

    def test_search_is_accent_insensitive_and_ranked(self) -> None:
        self.assertEqual(ts.search_cities(""), [])
        self.assertEqual(ts.search_cities("   "), [])
        tokyo = ts.search_cities("tok", limit=3)
        self.assertTrue(tokyo)
        self.assertLessEqual(len(tokyo), 3)
        self.assertEqual(tokyo[0].name, "Tokyo")
        # Accented queries fold to the ASCII city index entry.
        sao = ts.search_cities("são paulo", limit=3)
        self.assertTrue(any(c.id == "sao_paulo" and c.name == "Sao Paulo" for c in sao))
        self.assertEqual(ts.search_cities("sao paulo", limit=3), sao)
        self.assertTrue(ts.search_cities("IST", limit=1))  # timezone alias search
        self.assertEqual(ts.search_cities("zzzznotaciy"), [])
        self.assertEqual(ts.find_city_by_exact_name("Tokyo").id, "tokyo")
        self.assertEqual(ts.find_city_by_exact_name("  tokyo ").id, "tokyo")
        self.assertEqual(ts.find_city_by_exact_name("sao paulo").id, "sao_paulo")
        self.assertIsNone(ts.find_city_by_exact_name(""))
        self.assertIsNone(ts.find_city_by_exact_name("zzzznotacity"))

    def test_zone_math_formatting_and_daylight(self) -> None:
        reference = datetime(2026, 1, 15, 0, 0, tzinfo=timezone.utc)
        tokyo = ts.get_city("tokyo")
        self.assertIsNotNone(tokyo)
        dt = ts.city_datetime(tokyo, reference)
        self.assertEqual((dt.hour, dt.minute), (9, 0))
        self.assertIsNotNone(ts.city_datetime(tokyo))
        self.assertEqual(ts.local_datetime(reference).tzinfo, datetime.now().astimezone().tzinfo)
        self.assertEqual(ts.format_time(datetime(2026, 1, 1, 0, 5)), "12:05 AM")
        self.assertEqual(ts.format_time(datetime(2026, 1, 1, 12, 30)), "12:30 PM")
        self.assertEqual(ts.format_time(datetime(2026, 1, 1, 23, 9)), "11:09 PM")
        self.assertEqual(ts.time_parts(datetime(2026, 1, 1, 0, 7)), ("12", "07", "AM"))
        self.assertEqual(ts.format_date(datetime(2026, 3, 4)), "3/4/2026")
        self.assertEqual(ts.narrow_difference(datetime.fromisoformat("2026-01-01T10:00:00+05:30"), datetime.fromisoformat("2026-01-01T10:00:00+00:00")), "+5 hours 30 minutes")
        self.assertEqual(ts.search_cities("new york", limit=1)[0].id, "new_york")
        self.assertFalse(ts.is_daytime(datetime(2026, 1, 1, 5, 59)))
        self.assertTrue(ts.is_daytime(datetime(2026, 1, 1, 6, 0)))
        self.assertTrue(ts.is_daytime(datetime(2026, 1, 1, 17, 59)))
        self.assertFalse(ts.is_daytime(datetime(2026, 1, 1, 18, 0)))
        self.assertEqual(ts.describe_difference(reference, reference), "same time")
        self.assertEqual(ts.narrow_difference(reference, reference), "same time")
        ahead = datetime(2026, 1, 1, 12, 0, tzinfo=timezone(timedelta(hours=9)))
        local = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
        self.assertEqual(ts.describe_difference(ahead, local), "9 hours ahead")
        self.assertEqual(ts.describe_difference(local, ahead), "9 hours behind")
        self.assertEqual(ts.narrow_difference(local, ahead), "-9 hours")
        self.assertEqual(ts.difference_minutes(ahead, local), 540)


# ============================================================================
class AlarmServiceTests(TempProfileCase):
    def setUp(self) -> None:
        super().setUp()
        # Monday 5 January 2026, 06:00 local (UTC+2).
        self.tz = timezone(timedelta(hours=2))
        self.now = datetime(2026, 1, 5, 6, 0, tzinfo=self.tz)
        self.svc = AlarmService(self.storage(), now_fn=lambda: self.now)

    def test_validation_and_defaults(self) -> None:
        with self.assertRaises(ValueError):
            self.svc.add_alarm(24, 0)
        with self.assertRaises(ValueError):
            self.svc.add_alarm(7, 60)
        with self.assertRaises(ValueError):
            self.svc.add_alarm(7, 0, sound="Siren")
        with self.assertRaises(ValueError):
            self.svc.add_alarm(7, 0, snooze_minutes=0)
        with self.assertRaises(ValueError):
            self.svc.add_alarm(7, 0, snooze_minutes=121)
        alarm = self.svc.add_alarm(7, 5, "  Morning   stretch  ", repeat_days=[6, 0, 2, 0, 9])
        self.assertEqual(alarm.label, "Morning stretch")
        self.assertFalse(alarm.repeat)
        self.assertEqual(alarm.repeat_days, [])
        self.assertEqual(alarm.display_time(), "7:05")
        self.assertEqual(alarm.period(), "AM")
        self.assertEqual(alarm.repeat_text(), "Once")
        fallback = self.svc.add_alarm(0, 0, "   ")
        self.assertEqual(fallback.label, "Alarm")
        self.assertEqual(fallback.display_time(), "12:00")
        self.assertEqual(fallback.period(), "AM")
        self.assertEqual(len(fallback.label), 5)

    def test_one_time_alarm_rings_once_then_disables(self) -> None:
        alarm = self.svc.add_alarm(7, 30, "Standup", sound="Classic", snooze_minutes=5)
        self.assertEqual(alarm.next_fire, datetime(2026, 1, 5, 7, 30, tzinfo=self.tz))
        self.assertEqual(self.svc.tick(datetime(2026, 1, 5, 7, 29, 59, tzinfo=self.tz)), [])
        due = self.svc.tick(datetime(2026, 1, 5, 7, 30, tzinfo=self.tz))
        self.assertEqual([a.id for a in due], [alarm.id])
        self.assertTrue(self.svc.is_ringing(alarm.id))
        self.assertFalse(alarm.enabled)
        self.assertIsNone(alarm.next_fire)
        self.assertEqual(self.svc.tick(datetime(2026, 1, 5, 7, 31, tzinfo=self.tz)), [])
        self.assertTrue(self.svc.dismiss(alarm.id))
        self.assertFalse(self.svc.is_ringing(alarm.id))
        self.assertFalse(self.svc.dismiss(alarm.id))
        # Persistence: disabled alarm survives a reload and stays silent.
        reloaded = AlarmService(self.storage(), now_fn=lambda: datetime(2026, 1, 6, 7, 30, tzinfo=self.tz))
        self.assertEqual(len(reloaded.alarms), 1)
        self.assertFalse(reloaded.alarms[0].enabled)
        self.assertEqual(reloaded.tick(datetime(2026, 1, 6, 7, 30, tzinfo=self.tz)), [])

    def test_repeating_alarm_weekdays_reschedules_immediately(self) -> None:
        alarm = self.svc.add_alarm(7, 0, "Weekday", repeat=True, repeat_days=[0, 1, 2, 3, 4])
        self.assertEqual(alarm.repeat_text(), "Weekdays")
        self.assertEqual(alarm.next_fire, datetime(2026, 1, 5, 7, 0, tzinfo=self.tz))
        due = self.svc.tick(datetime(2026, 1, 5, 7, 0, tzinfo=self.tz))
        self.assertEqual(len(due), 1)
        self.assertTrue(alarm.enabled)
        self.assertEqual(alarm.next_fire, datetime(2026, 1, 6, 7, 0, tzinfo=self.tz))
        self.assertTrue(self.svc.is_ringing(alarm.id))
        self.svc.dismiss(alarm.id)
        # Friday rings and rolls over the weekend to Monday.
        self.now = datetime(2026, 1, 9, 7, 0, tzinfo=self.tz)
        self.svc.tick(self.now)
        # The Friday occurrence was already scheduled; consume the pending week now.
        due_friday = self.svc.tick(datetime(2026, 1, 9, 7, 0, tzinfo=self.tz)) if self.svc.is_ringing(alarm.id) else []
        _ = due_friday
        while alarm.next_fire is not None and alarm.next_fire <= datetime(2026, 1, 9, 7, 0, tzinfo=self.tz):
            self.svc.dismiss(alarm.id)
            self.svc.tick(datetime(2026, 1, 9, 7, 0, tzinfo=self.tz))
        self.assertEqual(alarm.next_fire, datetime(2026, 1, 12, 7, 0, tzinfo=self.tz))
        # Saturday is not an active day.
        self.svc.dismiss(alarm.id)
        self.assertEqual(self.svc.tick(datetime(2026, 1, 10, 7, 0, tzinfo=self.tz)), [])

    def test_repeat_pattern_labels_and_every_day_default(self) -> None:
        every = self.svc.add_alarm(8, 0, "Daily", repeat=True)  # empty repeat_days = all seven
        self.assertEqual(every.active_days(), [0, 1, 2, 3, 4, 5, 6])
        self.assertEqual(every.repeat_text(), "Every day")
        weekend = self.svc.add_alarm(9, 0, "Weekend", repeat=True, repeat_days=[6, 5])
        self.assertEqual(weekend.repeat_text(), "Weekends")
        self.assertEqual(weekend.next_fire, datetime(2026, 1, 10, 9, 0, tzinfo=self.tz))
        custom = self.svc.add_alarm(10, 0, "MonWed", repeat=True, repeat_days=[2, 0, 2])
        self.assertEqual(custom.repeat_text(), "M, We")  # matches the compact day chips in the UI
        self.assertEqual(custom.repeat_days, [0, 2])
        rounded = datetime(2026, 1, 5, 6, 0, 59, tzinfo=self.tz)
        self.assertEqual(self.svc.next_trigger(every, rounded), datetime(2026, 1, 5, 8, 0, tzinfo=self.tz))
        every.enabled = False
        self.assertIsNone(self.svc.next_trigger(every, rounded))

    def test_snooze_one_time_and_repeat(self) -> None:
        alarm = self.svc.add_alarm(7, 30, "Snoozer", snooze_minutes=5)
        t0 = datetime(2026, 1, 5, 7, 30, tzinfo=self.tz)
        self.svc.tick(t0)
        self.svc.snooze(alarm.id, now=t0)
        self.assertTrue(alarm.enabled)
        self.assertTrue(self.svc.is_ringing(alarm.id) is False)
        self.assertEqual(alarm.next_fire, t0 + timedelta(minutes=5))
        self.assertIn("Snoozed", self.svc.time_until_text(alarm, t0 + timedelta(minutes=1)))
        self.assertEqual(self.svc.tick(t0 + timedelta(minutes=4)), [])
        due = self.svc.tick(t0 + timedelta(minutes=5))
        self.assertEqual([a.id for a in due], [alarm.id])
        self.assertFalse(alarm.enabled)
        self.assertIsNone(alarm.snooze_until)
        with self.assertRaises(ValueError):
            self.svc.snooze(alarm.id, minutes=0, now=t0)
        with self.assertRaises(ValueError):
            self.svc.snooze(alarm.id, minutes=121, now=t0)
        with self.assertRaises(KeyError):
            self.svc.snooze("missing", now=t0)
        # Snoozing a repeating alarm keeps its weekday schedule after the snooze rings.
        repeat = self.svc.add_alarm(8, 0, "Repeat snooze", repeat=True, repeat_days=[0], snooze_minutes=10)
        t1 = datetime(2026, 1, 5, 8, 0, tzinfo=self.tz)
        self.svc.tick(t1)
        self.svc.snooze(repeat.id, minutes=10, now=t1)
        self.assertEqual(repeat.next_fire, t1 + timedelta(minutes=10))
        self.svc.tick(t1 + timedelta(minutes=10))
        self.assertTrue(repeat.enabled)
        self.assertEqual(repeat.next_fire, datetime(2026, 1, 12, 8, 0, tzinfo=self.tz))

    def test_edit_toggle_delete_and_reload(self) -> None:
        alarm = self.svc.add_alarm(9, 0, "Tea")
        updated = self.svc.update_alarm(alarm.id, hour=10, minute=15, label=" Green tea ", repeat=True, repeat_days=[1, 3], sound="Classic", snooze_minutes=15)
        self.assertEqual((updated.hour, updated.minute, updated.label), (10, 15, "Green tea"))
        self.assertEqual(updated.repeat_days, [1, 3])
        self.assertEqual(updated.next_fire, datetime(2026, 1, 6, 10, 15, tzinfo=self.tz))
        with self.assertRaises(ValueError):
            self.svc.update_alarm(alarm.id, unknown=1)
        with self.assertRaises(ValueError):
            self.svc.update_alarm(alarm.id, hour=25)
        with self.assertRaises(KeyError):
            self.svc.update_alarm("missing", hour=1)
        self.assertEqual(alarm.sound, "Classic")
        disabled = self.svc.set_enabled(alarm.id, False)
        self.assertFalse(disabled.enabled)
        self.assertIsNone(disabled.next_fire)
        enabled = self.svc.set_enabled(alarm.id, True)
        self.assertTrue(enabled.enabled)
        self.assertIsNotNone(enabled.next_fire)
        with self.assertRaises(KeyError):
            self.svc.set_enabled("missing", True)
        stored = json.loads((self.profile / "state.json").read_text(encoding="utf-8"))["alarms"][0]
        self.assertEqual(stored["label"], "Green tea")
        self.assertTrue(self.svc.delete_alarm(alarm.id))
        self.assertFalse(self.svc.delete_alarm(alarm.id))
        self.assertEqual(self.svc.alarms, [])

    def test_snooze_persists_and_expired_snooze_recovers_schedule(self) -> None:
        alarm = self.svc.add_alarm(7, 30, "Wake")
        t0 = datetime(2026, 1, 5, 7, 30, tzinfo=self.tz)
        self.svc.tick(t0)
        self.svc.snooze(alarm.id, minutes=10, now=t0)
        reloaded = AlarmService(self.storage(), now_fn=lambda: t0 + timedelta(minutes=2))
        self.assertEqual(len(reloaded.alarms), 1)
        self.assertEqual(reloaded.alarms[0].next_fire, t0 + timedelta(minutes=10))
        # Simulate the snooze expiring while the app was closed: next launch falls back to schedule.
        late = AlarmService(self.storage(), now_fn=lambda: t0 + timedelta(hours=2))
        self.assertIsNone(late.alarms[0].snooze_until)
        self.assertEqual(late.alarms[0].next_fire, datetime(2026, 1, 6, 7, 30, tzinfo=self.tz))

    def test_malformed_entries_are_skipped_and_text_helpers(self) -> None:
        store = self.storage()
        store.set("alarms", [
            {"id": "bad", "hour": 30, "minute": 0},
            {"id": "ok", "hour": 6, "minute": 45, "label": " Run ", "repeat": True, "repeat_days": [0, 6]},
            "nonsense",
        ])
        svc = AlarmService(store, now_fn=lambda: self.now)
        self.assertEqual(len(svc.alarms), 1)
        self.assertEqual(svc.alarms[0].id, "ok")
        self.assertEqual(svc.alarms[0].next_fire, datetime(2026, 1, 5, 6, 45, tzinfo=self.tz))
        self.assertEqual(snooze_text(1), "1 minute")
        self.assertEqual(snooze_text(10), "10 minutes")
        self.assertEqual(Alarm(id="x", hour=13, minute=5).period(), "PM")
        fire_soon = svc.add_alarm(6, 50, "Soon")
        self.assertEqual(svc.time_until_text(fire_soon, datetime(2026, 1, 5, 6, 49, 45, tzinfo=self.tz)), "in less than a minute")
        self.assertIn("in 50 minutes", svc.time_until_text(fire_soon, self.now))
        later = svc.add_alarm(8, 0, "Later2")
        self.assertIn("in 2 hours", svc.time_until_text(later, self.now))
        # A Tuesday-only alarm seen on Monday 06:00 is exactly one day away.
        tomorrow = svc.add_alarm(6, 0, "Repeating", repeat=True, repeat_days=[1])
        self.assertEqual(svc.time_until_text(tomorrow, self.now), "in 1 day")
        self.assertIn("Edit alarm Soon, 6:50 AM, Once, in 50 minutes", svc.summary(fire_soon, self.now))
        off = svc.add_alarm(9, 0, "Off", enabled=False)
        self.assertEqual(svc.time_until_text(off), "Off")


# ============================================================================
class TimerServiceTests(TempProfileCase):
    def setUp(self) -> None:
        super().setUp()
        self.clock = [100.0]
        self.svc = TimerService(self.storage(), clock=lambda: self.clock[0])

    def test_first_launch_seeds_four_presets(self) -> None:
        self.assertEqual([t.name for t in self.svc.timers], ["1 min", "3 min", "5 min", "10 min"])
        self.assertTrue(all(t.state == IDLE for t in self.svc.timers))
        self.assertEqual(self.svc.next_default_name(), "Timer (1)")
        self.svc.add_timer("Timer (1)", 30)
        self.assertEqual(self.svc.next_default_name(), "Timer (2)")

    def test_add_validation_and_name_cleaning(self) -> None:
        with self.assertRaises(ValueError):
            self.svc.add_timer("x", 0)
        with self.assertRaises(ValueError):
            self.svc.add_timer("x", -4)
        with self.assertRaises(ValueError):
            self.svc.add_timer("x", MAX_TIMER_SECONDS + 1)
        item = self.svc.add_timer("  Long   name  ", 5)
        self.assertEqual(item.name, "Long name")
        self.assertEqual(item.total_ms, 5000)
        self.assertEqual(item.remaining_ms, 5000)
        unnamed = self.svc.add_timer("   ", 10)
        self.assertEqual(unnamed.name, "Timer (1)")
        self.assertEqual(len(self.svc.add_timer("a" * 90, 10).name), 60)

    def test_start_pause_resume_finish_restart_dismiss(self) -> None:
        timer = self.svc.add_timer("Tea", 10)
        self.assertEqual(timer.state, IDLE)
        self.svc.start(timer.id)
        self.assertEqual(timer.state, RUNNING)
        self.clock[0] += 3.2
        self.assertEqual(display_seconds(timer.remaining_ms), 10)  # remaining_ms only updates on refresh/tick
        snapshot = self.svc.snapshot(timer.id)
        self.assertEqual(snapshot[0], 7)
        self.assertEqual(snapshot[1], RUNNING)
        self.assertAlmostEqual(snapshot[2], 0.32)
        self.svc.pause(timer.id)
        self.assertEqual(timer.state, PAUSED)
        self.assertEqual(timer.remaining_ms, 6800)
        self.clock[0] += 50
        self.assertEqual(self.svc.tick(), [])
        self.assertEqual(timer.remaining_ms, 6800)
        self.svc.toggle(timer.id)  # resume
        self.assertEqual(timer.state, RUNNING)
        self.clock[0] += 6.8
        self.assertEqual([t.id for t in self.svc.tick()], [timer.id])
        self.assertEqual(timer.state, FINISHED)
        self.assertEqual(timer.remaining_ms, 0)
        self.assertEqual(timer.progress(), 1.0)
        self.assertEqual(self.svc.tick(), [])  # finished only reported once
        restarted = self.svc.restart(timer.id)
        self.assertIs(restarted, timer)
        self.assertEqual(timer.state, RUNNING)
        self.assertEqual(timer.remaining_ms, 10000)
        self.svc.reset(timer.id)
        self.assertEqual(timer.state, IDLE)
        self.assertEqual(timer.remaining_ms, 10000)
        # Run to completion and dismiss -> idle at full duration.
        self.svc.start(timer.id)
        self.clock[0] += 10
        self.svc.tick()
        self.assertEqual(timer.state, FINISHED)
        self.svc.dismiss(timer.id)
        self.assertEqual(timer.state, IDLE)
        self.assertEqual(timer.remaining_ms, 10000)
        # toggle from finished restarts from the full duration.
        self.svc.start(timer.id)
        self.clock[0] += 20
        self.svc.tick()
        self.assertEqual(timer.state, FINISHED)
        self.svc.toggle(timer.id)
        self.assertEqual(timer.state, RUNNING)
        self.assertEqual(timer.remaining_ms, 10000)

    def test_edit_delete_and_missing_ids(self) -> None:
        timer = self.svc.add_timer("Eggs", 180)
        self.svc.start(timer.id)
        self.clock[0] += 20
        updated = self.svc.update_timer(timer.id, " Soft eggs ", 240)
        self.assertEqual(updated.name, "Soft eggs")
        self.assertEqual(updated.total_ms, 240000)
        self.assertEqual(updated.remaining_ms, 240000)
        self.assertEqual(updated.state, IDLE)
        with self.assertRaises(ValueError):
            self.svc.update_timer(timer.id, "x", 0)
        with self.assertRaises(KeyError):
            self.svc.update_timer("missing", "x", 10)
        for method in (self.svc.start, self.svc.pause, self.svc.reset, self.svc.dismiss, self.svc.restart):
            with self.assertRaises(KeyError):
                method("missing")
        self.assertTrue(self.svc.delete_timer(timer.id))
        self.assertFalse(self.svc.delete_timer(timer.id))
        self.assertIsNone(self.svc.get(timer.id))
        with self.assertRaises(KeyError):
            self.svc.pause(timer.id)
        with self.assertRaises(KeyError):
            self.svc.toggle(timer.id)

    def test_persistence_restart_resets_to_idle_and_empty_list_stays_empty(self) -> None:
        self.svc.add_timer("Walk", 60)
        item = self.svc.timers[-1]
        self.svc.start(item.id)
        raw = json.loads((self.profile / "state.json").read_text(encoding="utf-8"))["timers"][-1]
        self.assertEqual(set(raw), {"id", "name", "total_ms"})
        reopened = TimerService(self.storage(), clock=lambda: self.clock[0])
        again = reopened.get(item.id)
        self.assertIsNotNone(again)
        self.assertEqual(again.state, IDLE)
        self.assertEqual(again.remaining_ms, 60000)
        for t in list(reopened.timers):
            reopened.delete_timer(t.id)
        empty = TimerService(self.storage(), clock=lambda: self.clock[0])
        self.assertEqual(empty.timers, [])  # an intentionally emptied deck is not reseeded
        # malformed entries are ignored
        store = self.storage("bad.json")
        store.set("timers", [{"id": "a"}, {"id": "b", "name": "Good", "total_ms": 1200}, "oops"])
        svc = TimerService(store, clock=lambda: self.clock[0])
        self.assertEqual([t.name for t in svc.timers], ["Good"])

    def test_clock_formatting_and_progress(self) -> None:
        self.assertEqual(format_clock(0), "00:00:00")
        self.assertEqual(format_clock(3661), "01:01:01")
        self.assertEqual(format_clock(MAX_TIMER_SECONDS), "99:59:59")
        self.assertEqual(format_clock(MAX_TIMER_SECONDS + 50), "99:59:59")
        self.assertEqual(format_clock(-20), "00:00:00")
        self.assertEqual(display_seconds(0), 0)
        self.assertEqual(display_seconds(1), 1)
        self.assertEqual(display_seconds(999), 1)
        self.assertEqual(display_seconds(1000), 1)
        self.assertEqual(display_seconds(1001), 2)
        timer = self.svc.add_timer("Half", 2)
        self.svc.start(timer.id)
        self.clock[0] += 1
        self.assertEqual(self.svc.refresh(timer.id).state, RUNNING)
        self.assertAlmostEqual(timer.progress(), 0.5)
        self.assertEqual(self.svc.snapshot(timer.id), (1, RUNNING, 0.5))


# ============================================================================
class StopwatchServiceTests(unittest.TestCase):
    def test_laps_ties_pause_and_reset(self) -> None:
        clock = [10.0]
        sw = StopwatchService(clock=lambda: clock[0])
        self.assertFalse(sw.running)
        self.assertEqual(sw.elapsed(), 0.0)
        self.assertIsNone(sw.lap())
        sw.start()
        sw.start()  # idempotent
        self.assertTrue(sw.running)
        clock[0] += 1.234
        lap1 = sw.lap()
        self.assertEqual((lap1.number, lap1.total), (1, 1.234))
        self.assertAlmostEqual(lap1.lap_time, 1.234)
        clock[0] += 0.932
        lap2 = sw.lap()
        self.assertEqual(lap2.number, 2)
        self.assertAlmostEqual(lap2.total, 2.166)
        self.assertAlmostEqual(lap2.lap_time, 0.932)
        self.assertEqual(sw.best_worst_numbers(), (2, 1))
        sw.stop()
        self.assertFalse(sw.running)
        frozen = sw.elapsed()
        clock[0] += 10
        self.assertAlmostEqual(sw.elapsed(), frozen)
        self.assertIsNone(sw.lap())  # no laps while paused
        self.assertTrue(sw.toggle())
        clock[0] += 1
        self.assertAlmostEqual(sw.elapsed(), frozen + 1)
        self.assertFalse(sw.toggle())
        self.assertEqual(len(sw.laps), 2)
        sw.reset()
        self.assertFalse(sw.running)
        self.assertEqual(sw.elapsed(), 0.0)
        self.assertEqual(sw.laps, [])
        self.assertEqual(sw.best_worst_numbers(), (None, None))

    def test_equal_laps_report_only_best_and_formatting_truncates(self) -> None:
        clock = [0.0]
        sw = StopwatchService(clock=lambda: clock[0])
        sw.start()
        for _ in range(2):
            clock[0] += 1.0
            sw.lap()
        self.assertEqual(sw.best_worst_numbers(), (1, None))
        self.assertEqual(format_elapsed(0), "00:00:00.00")
        self.assertEqual(format_elapsed(-3), "00:00:00.00")
        self.assertEqual(format_elapsed(1.239), "00:00:01.23")
        self.assertEqual(format_elapsed(3661.999), "01:01:01.99")


# ============================================================================
class FocusServiceTests(TempProfileCase):
    def setUp(self) -> None:
        super().setUp()
        self.t = [1000.0]
        self.day = [date(2026, 1, 5)]
        self.svc = FocusService(self.storage(), clock=lambda: self.t[0], today_fn=lambda: self.day[0])

    def advance(self, seconds: float) -> None:
        self.t[0] += seconds

    def test_defaults_and_validation_are_atomic(self) -> None:
        self.assertEqual(self.svc.settings["focus_minutes"], 30)
        self.assertEqual(self.svc.settings["focus_minutes"], MIN_FOCUS_MINUTES)
        self.assertFalse(self.svc.settings["skip_breaks"])
        self.assertEqual(MAX_FOCUS_MINUTES, 240)
        for bad in ({"focus_minutes": 29}, {"focus_minutes": 241}, {"short_break_minutes": 0}, {"short_break_minutes": 61},
                    {"long_break_minutes": 0}, {"long_break_minutes": 241}, {"periods_before_long_break": 1},
                    {"periods_before_long_break": 13}, {"daily_goal_minutes": 4}, {"daily_goal_minutes": 721},
                    {"ambient_sound": "Thunder"}, {"focus_minutes": "abc"}, {"nope": 1}):
            before = dict(self.svc.settings)
            with self.assertRaises(ValueError, msg=str(bad)):
                self.svc.update_settings(**bad)
            self.assertEqual(self.svc.settings, before)
        before = dict(self.svc.settings)
        with self.assertRaises(ValueError):
            self.svc.update_settings(short_break_minutes=30, long_break_minutes=10)
        self.assertEqual(self.svc.settings, before)
        changed = self.svc.update_settings(focus_minutes=45, short_break_minutes=5, long_break_minutes=20,
                                           periods_before_long_break=3, daily_goal_minutes=90, skip_breaks=True,
                                           end_of_session_sound=False, end_of_break_sound=False, ambient_sound="Soft rain")
        self.assertEqual(changed["focus_minutes"], 45)
        self.assertEqual(changed["skip_breaks"], True)
        self.assertEqual(changed["end_of_session_sound"], False)
        self.assertEqual(changed["ambient_sound"], "Soft rain")
        self.assertEqual(self.svc.update_settings(focus_minutes=240)["focus_minutes"], 240)
        self.assertEqual(self.svc.update_settings(focus_minutes=30)["focus_minutes"], 30)

    def test_focus_pause_resume_and_end(self) -> None:
        self.assertTrue(self.svc.start())
        self.assertFalse(self.svc.start())
        self.assertEqual(self.svc.phase, PHASE_FOCUS)
        self.assertEqual(self.svc.phase_label(), "Focusing")
        self.advance(60)
        self.assertEqual(self.svc.tick(), [])
        self.assertEqual(self.svc.today_minutes(), 1)
        self.assertAlmostEqual(self.svc.progress(), 60 / 1800)
        self.assertTrue(self.svc.pause())
        self.assertFalse(self.svc.pause())
        self.assertTrue(self.svc.paused)
        self.assertEqual(self.svc.phase_label(), "Paused")
        frozen = self.svc.remaining_seconds()
        self.advance(300)
        self.assertEqual(self.svc.tick(), [])
        self.assertEqual(self.svc.remaining_seconds(), frozen)
        self.assertEqual(self.svc.today_minutes(), 1)
        self.assertFalse(self.svc.toggle_pause())  # resumed
        self.assertFalse(self.svc.paused)
        self.advance(30)
        self.assertEqual(self.svc.tick(), [])
        self.assertEqual(self.svc.today_minutes(), 1)
        self.assertEqual(self.svc.seconds_for_day(), 90.0)
        summary = self.svc.end_session()
        self.assertEqual(summary, {"focus_completed": 0, "breaks_completed": 0})
        self.assertFalse(self.svc.active)
        self.assertEqual(self.svc.phase_label(), "Ready")
        self.assertFalse(self.svc.toggle_pause())
        self.assertEqual(self.svc.end_session(), {"focus_completed": 0, "breaks_completed": 0})

    def test_automatic_short_and_long_breaks_in_one_backlog(self) -> None:
        self.svc.update_settings(focus_minutes=30, short_break_minutes=5, long_break_minutes=15, periods_before_long_break=2)
        self.svc.start()
        self.advance(1800)
        first = self.svc.tick()
        self.assertEqual(len(first), 1)
        self.assertEqual(first[0]["type"], "focus_complete")
        self.assertEqual(first[0]["next"], PHASE_SHORT_BREAK)
        self.assertEqual(first[0]["break_minutes"], 5)
        self.assertEqual(self.svc.phase, PHASE_SHORT_BREAK)
        self.assertTrue(self.svc.in_break)
        self.assertAlmostEqual(self.svc.remaining_seconds(), 300.0)
        self.assertEqual(self.svc.tick(), [])
        # Backlog: finish short break + second focus + enter long break at once.
        self.advance(300 + 1800)
        events = self.svc.tick()
        self.assertEqual([e["type"] for e in events], ["break_complete", "focus_complete"])
        self.assertEqual(events[0]["kind"], PHASE_SHORT_BREAK)
        self.assertEqual(events[1]["next"], PHASE_LONG_BREAK)
        self.assertEqual(events[1]["break_minutes"], 15)
        self.assertEqual(self.svc.phase, PHASE_LONG_BREAK)
        self.assertAlmostEqual(self.svc.remaining_seconds(), 900.0)
        self.assertEqual(self.svc.today_minutes(), 60)
        # Complete long break -> next focus begins automatically.
        self.advance(900)
        events = self.svc.tick()
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["type"], "break_complete")
        self.assertEqual(events[0]["kind"], PHASE_LONG_BREAK)
        self.assertEqual(self.svc.phase, PHASE_FOCUS)
        self.assertAlmostEqual(self.svc.remaining_seconds(), 1800.0)
        summary = self.svc.end_session()
        self.assertEqual(summary["focus_completed"], 2)
        self.assertEqual(summary["breaks_completed"], 2)

    def test_skip_breaks_opt_out_rolls_into_next_focus(self) -> None:
        self.svc.update_settings(skip_breaks=True, focus_minutes=30)
        self.svc.start()
        self.advance(1800)
        events = self.svc.tick()
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["type"], "focus_complete")
        self.assertEqual(events[0]["next"], PHASE_FOCUS)
        self.assertTrue(events[0]["skipped_breaks"])
        self.assertEqual(self.svc.phase, PHASE_FOCUS)
        self.assertFalse(self.svc.in_break)
        self.assertAlmostEqual(self.svc.remaining_seconds(), 1800.0)
        self.assertEqual(self.svc.today_minutes(), 30)
        self.assertEqual(self.svc.session_focus_completed, 1)

    def test_skip_break_only_during_unpaused_break(self) -> None:
        self.assertFalse(self.svc.skip_break())
        self.svc.start()
        self.assertFalse(self.svc.skip_break())
        self.advance(1800)
        self.svc.tick()
        self.assertEqual(self.svc.phase, PHASE_SHORT_BREAK)
        self.svc.pause()
        self.assertFalse(self.svc.skip_break())
        self.svc.resume()
        self.assertTrue(self.svc.skip_break())
        self.assertEqual(self.svc.phase, PHASE_FOCUS)
        self.assertEqual(self.svc.session_breaks_completed, 1)
        self.assertFalse(self.svc.skip_break())

    def test_persist_settings_history_and_streak(self) -> None:
        # 40-minute focus, 5-minute short break, 60-minute daily goal.
        self.svc.update_settings(focus_minutes=40, daily_goal_minutes=60)
        self.svc.start()
        self.advance(2400)  # the full 40-minute focus period
        events = self.svc.tick()
        self.assertEqual([e["type"] for e in events], ["focus_complete"])
        self.assertEqual(self.svc.phase, PHASE_SHORT_BREAK)
        self.advance(300)
        events = self.svc.tick()  # break completes, next focus starts
        self.assertEqual([e["type"] for e in events], ["break_complete"])
        self.assertEqual(self.svc.phase, PHASE_FOCUS)
        self.advance(600)  # 10 minutes into second focus
        self.assertEqual(self.svc.tick(), [])
        # The 10 in-progress minutes of the second focus period are banked too.
        self.assertEqual(self.svc.today_minutes(), 50)
        self.svc.end_session()
        stored = json.loads((self.profile / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(stored["focus_settings"]["focus_minutes"], 40)
        self.assertAlmostEqual(stored["focus_history"]["2026-01-05"], 3000.0, places=2)
        reloaded = FocusService(self.storage(), clock=lambda: self.t[0], today_fn=lambda: self.day[0])
        self.assertEqual(reloaded.settings["focus_minutes"], 40)
        self.assertAlmostEqual(reloaded.seconds_for_day(), 3000.0, places=2)
        self.assertEqual(reloaded.today_minutes(), 50)
        self.assertEqual(reloaded.streak_days(), 1)
        self.assertAlmostEqual(reloaded.goal_progress(), 3000 / 3600)
        # Next day: yesterday's 50 minutes count toward the streak; today starts at zero.
        self.day[0] = date(2026, 1, 6)
        self.assertEqual(reloaded.today_minutes(), 0)
        self.assertEqual(reloaded.yesterday_minutes(), 50)
        self.assertEqual(reloaded.streak_days(), 1)
        self.assertTrue(reloaded.start())
        self.advance(60)
        self.assertEqual(reloaded.tick(), [])  # a fresh day's first minute is banked in-flight
        self.assertEqual(reloaded.today_minutes(), 1)
        self.assertEqual(reloaded.streak_days(), 2)
        again = FocusService(self.storage(), clock=lambda: self.t[0], today_fn=lambda: self.day[0])
        self.assertEqual(again.today_minutes(), 1)
        self.assertEqual(again.streak_days(), 2)
        reloaded.end_session()
        reloaded.clear_history()
        self.assertEqual(reloaded.history, {})
        self.assertEqual(reloaded.streak_days(), 0)
        self.assertEqual(FocusService(self.storage(), today_fn=lambda: self.day[0]).history, {})

    def test_legacy_under_thirty_minutes_falls_back_to_thirty(self) -> None:
        store = self.storage()
        store.set("focus_settings", {
            "focus_minutes": 10, "short_break_minutes": 0, "long_break_minutes": "bad",
            "skip_breaks": True, "ambient_sound": "Brown noise", "daily_goal_minutes": 75,
            "periods_before_long_break": 3, "end_of_session_sound": False,
        })
        svc = FocusService(store, clock=lambda: self.t[0], today_fn=lambda: self.day[0])
        self.assertEqual(svc.settings["focus_minutes"], 30)
        self.assertEqual(svc.settings["short_break_minutes"], 5)
        self.assertEqual(svc.settings["long_break_minutes"], 15)
        self.assertTrue(svc.settings["skip_breaks"])
        self.assertEqual(svc.settings["daily_goal_minutes"], 75)
        self.assertEqual(svc.settings["ambient_sound"], "Brown noise")
        self.assertFalse(svc.settings["end_of_session_sound"])
        # 25 is also below the supported floor.
        store2 = self.storage("legacy.json")
        store2.set("focus_settings", {"focus_minutes": 25, "skip_breaks": True})
        svc2 = FocusService(store2, clock=lambda: self.t[0], today_fn=lambda: self.day[0])
        self.assertEqual(svc2.settings["focus_minutes"], 30)
        self.assertTrue(svc2.start())
        self.assertAlmostEqual(svc2.remaining_seconds(), 1800.0)
        svc2.update_settings(focus_minutes=30)
        self.assertEqual(store2.get("focus_settings")["focus_minutes"], 30)

    def test_helpers(self) -> None:
        self.assertEqual(goal_display(60), ("1", "hour"))
        self.assertEqual(goal_display(120), ("2", "hours"))
        self.assertEqual(goal_display(30), ("30", "minutes"))
        self.assertEqual(format_remaining(0), "00:00")
        self.assertEqual(format_remaining(-5), "00:00")
        self.assertEqual(format_remaining(59), "00:59")
        self.assertEqual(format_remaining(3599), "59:59")
        self.assertEqual(format_remaining(3600), "1:00:00")
        self.assertEqual(format_remaining(3661.2), "1:01:02")
        self.assertEqual(format_remaining(240 * 60), "4:00:00")
        defaults = dict(FOCUS_DEFAULTS)
        self.assertEqual(defaults["focus_minutes"], 30)
        self.assertFalse(defaults["skip_breaks"])


# ============================================================================
class CapsuleServiceTests(TempProfileCase):
    def setUp(self) -> None:
        super().setUp()
        self.now = [1_700_000_000.0]
        self.svc = CapsuleService(self.storage(), clock=lambda: self.now[0])

    def test_create_validation_and_cleaning(self) -> None:
        future = self.now[0] + 3600
        for args in (("", "hello", future), ("   ", "hello", future), ("x" * 81, "hello", future),
                     ("Title", "", future), ("Title", "   ", future), ("Title", "x" * 5001, future)):
            with self.assertRaises(ValueError, msg=str(args)):
                self.svc.create(*args)
        with self.assertRaises(ValueError):
            self.svc.create("Title", "hello", self.now[0])
        with self.assertRaises(ValueError):
            self.svc.create("Title", "hello", self.now[0] - 5)
        with self.assertRaises(ValueError):
            self.svc.create("Title", "hello", future, accent="Neon")
        with self.assertRaises(ValueError):
            self.svc.create("Title", "hello", "tomorrow")
        c = self.svc.create("  A   letter  ", "  Dear future me,\nhello. \n", future, accent="Rose")
        self.assertEqual(c.title, "A letter")
        self.assertEqual(c.message, "Dear future me,\nhello.")
        self.assertEqual(c.accent, "Rose")
        self.assertFalse(c.opened)

    def test_time_lock_plaintext_and_open_flow(self) -> None:
        unlock = self.now[0] + 3600
        c = self.svc.create("Hope", "Remember this day.", unlock, accent="Solar")
        self.assertEqual(self.svc.state(c), "sealed")
        self.assertEqual(self.svc.remaining_seconds(c), 3600)
        self.assertEqual(self.svc.state_label(c), "Opens in 1h 00m")
        self.assertIsNone(self.svc.visible_message(c))
        self.assertIsNone(self.svc.visible_message(c, self.now[0] + 7200))  # still sealed until opened
        self.assertEqual(self.svc.due_ids(), [])
        with self.assertRaises(PermissionError):
            self.svc.open(c.id)
        self.now[0] += 3599
        self.assertFalse(self.svc.is_ready(c))
        self.now[0] += 1
        self.assertTrue(self.svc.is_ready(c))
        self.assertEqual(self.svc.state(c), "ready")
        self.assertEqual(self.svc.state_label(c), "Ready to open")
        self.assertEqual(self.svc.due_ids(), [c.id])
        self.assertEqual(self.svc.summary(), {"sealed": 0, "ready": 1, "opened": 0})
        # At rest the letter is plain text in local storage - time-lock, not encryption.
        raw = (self.profile / "state.json").read_text(encoding="utf-8")
        self.assertIn("Remember this day.", raw)
        self.assertEqual(json.loads(raw)["time_capsules"][0]["message"], "Remember this day.")
        opened = self.svc.open(c.id)
        self.assertTrue(opened.opened)
        self.assertEqual(opened.opened_at, self.now[0])
        self.assertEqual(self.svc.state(c), "opened")
        self.assertEqual(self.svc.state_label(c), "Opened")
        self.assertEqual(self.svc.visible_message(c), "Remember this day.")
        self.assertEqual(self.svc.due_ids(), [])
        self.assertEqual(self.svc.summary(), {"sealed": 0, "ready": 0, "opened": 1})
        stamp = opened.opened_at
        self.now[0] += 50
        self.assertIs(self.svc.open(c.id), c)
        self.assertEqual(c.opened_at, stamp)  # idempotent
        with self.assertRaises(KeyError):
            self.svc.open("missing")

    def test_sort_delete_persistence_and_corrupt_entries(self) -> None:
        now = self.now[0]
        late = self.svc.create("Late", "m", now + 5000)
        early = self.svc.create("Early", "m", now + 1000)
        tie = self.svc.create("Alpha", "m", now + 1000)
        opened = self.svc.create("Opened", "m", now + 500)
        self.now[0] = now + 600
        self.svc.open(opened.id)
        self.assertEqual([c.id for c in self.svc.sorted_capsules()], [tie.id, early.id, late.id, opened.id])
        reopened = CapsuleService(self.storage(), clock=lambda: self.now[0])
        self.assertEqual(len(reopened.capsules), 4)
        by_id = {c.id: c for c in reopened.capsules}
        self.assertTrue(by_id[opened.id].opened)
        self.assertEqual(by_id[opened.id].message, "m")
        self.assertEqual(by_id[late.id].accent, "Aurora")
        self.assertTrue(self.svc.delete(late.id))
        self.assertFalse(self.svc.delete(late.id))
        self.assertIsNone(self.svc.get(late.id))
        store = self.storage("bad.json")
        store.set("time_capsules", [
            {"id": "bad", "title": "", "message": "m", "created_at": 1, "unlock_at": 2},
            {"id": "past", "title": "t", "message": "m", "created_at": 2, "unlock_at": 1},
            "junk",
        ])
        self.assertEqual(CapsuleService(store).capsules, [])

    def test_format_helpers(self) -> None:
        self.assertEqual(format_countdown(-5), "0m 00s")
        self.assertEqual(format_countdown(65), "1m 05s")
        self.assertEqual(format_countdown(3661), "1h 01m")
        self.assertEqual(format_countdown(90061), "1d 01h")
        self.assertRegex(format_unlock_date(1_700_000_000), r"^\d{2} [A-Z][a-z]{2} \d{4} · \d{2}:\d{2}$")
        self.assertEqual(utc_iso(0), "1970-01-01T00:00:00+00:00")
        for accent in ACCENTS:
            self.assertTrue(accent)


# ============================================================================
class WeatherServiceTests(TempProfileCase):
    def setUp(self) -> None:
        super().setUp()
        self.clock = [1000.0]
        self.calls: list[tuple[str, str]] = []
        self.reply: dict = {
            "city": "Paris", "region": "Île-de-France", "country": "France", "condition": "rain",
            "temperature": 12.5, "apparent": 11.0, "high": 15.0, "low": 8.0,
            "humidity": 80, "wind_kph": 14.0, "unit": "C", "source": "Open-Meteo · live",
        }
        self.raised_error: Exception | None = None

        def fetcher(city: str, unit: str) -> dict:
            self.calls.append((city, unit))
            if self.raised_error is not None:
                raise self.raised_error
            return dict(self.reply, unit=unit)

        self.svc = WeatherService(self.storage(), clock=lambda: self.clock[0], fetcher=fetcher)

    def test_defaults_manual_update_and_validation(self) -> None:
        self.assertEqual(self.calls, [])
        self.assertEqual(self.svc.weather["city"], "Redmond")
        self.assertEqual(self.svc.weather["unit"], "C")
        self.assertEqual(self.svc.weather["source"], "Manual atmosphere")
        self.assertEqual(self.svc.weather["updated_at"], 1000.0)
        updated = self.svc.update_manual(city="  Kyōto  ", region="Kyoto", country="Japan", condition="snow",
                                         temperature=2.0, humidity=70, wind_kph=12.34)
        self.assertEqual(updated["city"], "Kyōto")
        self.assertEqual(updated["condition"], "snow")
        self.assertEqual(updated["temperature"], 2.0)
        self.assertEqual(updated["apparent"], 2.0)
        self.assertEqual(updated["high"], 5.0)
        self.assertEqual(updated["low"], -1.0)
        self.assertEqual(updated["humidity"], 70)
        self.assertEqual(updated["wind_kph"], 12.3)
        self.assertEqual(updated["source"], "Manual atmosphere")
        self.assertEqual(self.calls, [])  # manual mode never touches the network
        self.assertIn("Snow", self.svc.condition_label)
        self.assertEqual(self.svc.degree(), "°C")
        self.assertEqual(self.svc.display_wind(), "12 km/h")
        self.assertEqual(
            self.svc.describe(),
            "2°C and snow in Kyōto, Kyoto, Japan. High 5°C, low -1°C; humidity 70%, wind 12 km/h.",
        )
        before = dict(self.svc.weather)
        for kwargs in ({"city": "   "}, {"condition": "meteor"}, {"humidity": 101}, {"humidity": -1},
                       {"humidity": "abc"}, {"wind_kph": -1}, {"wind_kph": 501}, {"temperature": 61},
                       {"unit": "K"}):
            with self.assertRaises(ValueError, msg=str(kwargs)):
                self.svc.update_manual(**kwargs)
            self.assertEqual(self.svc.weather, before, msg=str(kwargs))
        text = self.svc.update_manual(city="A" * 200)
        self.assertEqual(len(text["city"]), 64)
        self.assertEqual(text["source"], "Manual atmosphere")
        # Envelope clamps at the unit extremes instead of failing validation.
        hot = self.svc.update_manual(temperature=60.0)
        self.assertEqual((hot["temperature"], hot["high"], hot["low"]), (60.0, 60.0, 57.0))
        cold = self.svc.update_manual(temperature=-90.0)
        self.assertEqual((cold["temperature"], cold["high"], cold["low"]), (-90.0, -87.0, -90.0))

    def test_unit_conversion_and_manual_override(self) -> None:
        self.svc.update_manual(temperature=22.0, humidity=48, wind_kph=10.0)
        self.clock[0] = 1100.0
        f = self.svc.set_unit("F")
        self.assertEqual(f["unit"], "F")
        # 22/25/19 °C converted exactly: 71.6/77.0/66.2 °F.
        self.assertAlmostEqual(f["temperature"], 71.6, places=1)
        self.assertAlmostEqual(f["high"], 77.0, places=1)
        self.assertAlmostEqual(f["low"], 66.2, places=1)
        self.assertEqual(self.svc.degree(), "°F")
        self.assertTrue(self.svc.display_wind().endswith("mph"))
        self.assertEqual(self.svc.display_wind(), "6 mph")
        self.assertEqual(f["updated_at"], 1100.0)
        with self.assertRaises(ValueError):
            self.svc.update_manual(temperature=141.0)
        with self.assertRaises(ValueError):
            self.svc.update_manual(temperature=-131.0)
        replaced = self.svc.update_manual(temperature=50.0)
        self.assertEqual(replaced["temperature"], 50.0)
        self.assertEqual(replaced["apparent"], 50.0)
        self.assertEqual(replaced["high"], 53.0)
        self.assertEqual(replaced["low"], 47.0)
        c = self.svc.set_unit("c")
        self.assertEqual(c["unit"], "C")
        self.assertAlmostEqual(c["temperature"], 10.0, places=1)
        self.assertAlmostEqual(c["high"], 11.7, places=1)
        self.assertAlmostEqual(c["low"], 8.3, places=1)
        self.assertEqual(self.svc.convert_temperature(0, "F"), 32.0)
        self.assertEqual(self.svc.convert_temperature(100, "C"), 100.0)

    def test_sync_live_success_failure_and_persistence(self) -> None:
        applied = self.svc.sync_live("  Paris  ", "C")
        self.assertEqual(self.calls, [("Paris", "C")])
        self.assertEqual(applied["city"], "Paris")
        self.assertEqual(applied["source"], "Open-Meteo · live")
        self.assertIn("Rain", self.svc.condition_label)
        self.assertEqual(self.svc.last_error, "")
        self.assertEqual(self.svc.weather["updated_at"], 1000.0)
        self.clock[0] = 2000.0
        self.reply["unit"] = "C"
        self.raised_error = TimeoutError("offline")
        preserved = dict(self.svc.weather)
        with self.assertRaises(WeatherError):
            self.svc.sync_live("Paris", "C")
        self.assertEqual(self.svc.weather, preserved)
        self.assertTrue(self.svc.last_error)
        # The page calls fetch_current (worker) then apply_live (main thread).
        self.raised_error = None
        fetched = self.svc.fetch_current("Paris", "C")
        self.assertEqual(fetched["unit"], "C")
        self.raised_error = None
        self.clock[0] = 3000.0
        live = self.svc.apply_live(fetched)
        self.assertEqual(live["updated_at"], 3000.0)
        # A live payload is never completed with invented values: every
        # required field must be present and valid, atomically.
        persisted_live = self.storage().get("weather_settings")
        preserved = dict(self.svc.weather)
        for missing in WeatherService.LIVE_REQUIRED_FIELDS:
            partial = dict(fetched)
            partial.pop(missing)
            with self.subTest(missing=missing):
                with self.assertRaises(WeatherError) as ctx:
                    self.svc.apply_live(partial)
                self.assertEqual(str(ctx.exception), "Weather service returned incomplete data")
                self.assertEqual(self.svc.weather, preserved)
                self.assertEqual(self.storage().get("weather_settings"), persisted_live)
        with self.assertRaises(WeatherError) as ctx:
            self.svc.apply_live({"unit": "C", "temperature": "not a number"})
        self.assertEqual(str(ctx.exception), "Weather service returned incomplete data")
        self.assertEqual(self.svc.weather, preserved)
        self.assertEqual(self.storage().get("weather_settings"), persisted_live)
        self.assertEqual(self.svc.weather["city"], "Paris")
        reopened = WeatherService(self.storage(), clock=lambda: self.clock[0])
        self.assertEqual(reopened.weather["city"], "Paris")
        self.assertEqual(reopened.weather["source"], "Open-Meteo · live")
        self.assertEqual(reopened.weather["temperature"], 12.5)

    def test_fetch_current_wraps_unknown_errors(self) -> None:
        self.raised_error = RuntimeError("boom")
        with self.assertRaises(WeatherError) as ctx:
            self.svc.fetch_current("Paris", "C")
        self.assertIn("RuntimeError", str(ctx.exception))
        with self.assertRaises(ValueError):
            self.svc.sync_live("Paris", "K")

    def test_open_meteo_adapter_maps_geocoding_and_forecast(self) -> None:
        geo = {"results": [{"name": "Paris", "latitude": 48.85, "longitude": 2.35, "country": "France", "admin1": "Île-de-France"}]}
        forecast = {
            "current": {"temperature_2m": 12.3, "relative_humidity_2m": 78, "apparent_temperature": 11.1,
                        "weather_code": 61, "wind_speed_10m": 13.4},
            "daily": {"temperature_2m_max": [15.2], "temperature_2m_min": [7.8]},
        }
        with patch("services.weather_service._get_json", side_effect=[geo, forecast]) as get_json:
            data = fetch_open_meteo("Paris", "F")
        self.assertEqual(get_json.call_count, 2)
        first_url, first_params = get_json.call_args_list[0].args
        self.assertIn("geocoding-api.open-meteo.com", first_url)
        self.assertEqual(first_params["name"], "Paris")
        second_url, second_params = get_json.call_args_list[1].args
        self.assertIn("api.open-meteo.com", second_url)
        self.assertEqual(second_params["temperature_unit"], "fahrenheit")
        self.assertEqual(data["city"], "Paris")
        self.assertEqual(data["temperature"], 12.3)
        self.assertEqual(data["condition"], "rain")
        self.assertEqual(data["humidity"], 78)
        self.assertEqual(data["high"], 15.2)
        self.assertEqual(data["low"], 7.8)
        self.assertEqual(data["source"], "Open-Meteo · live")
        self.assertEqual(data["unit"], "F")
        with patch("services.weather_service._get_json", return_value={"results": []}) as get_json:
            with self.assertRaises(WeatherError) as ctx:
                fetch_open_meteo("Atlantis", "C")
            self.assertIn("Atlantis", str(ctx.exception))
            get_json.assert_called_once()
        with patch("services.weather_service._get_json", side_effect=OSError("down")):
            with self.assertRaises(WeatherError) as ctx:
                fetch_open_meteo("Paris", "C")
            self.assertIn("OSError", str(ctx.exception))
        with patch("services.weather_service._get_json") as get_json:
            with self.assertRaises(WeatherError):
                fetch_open_meteo("   ", "C")
            get_json.assert_not_called()
        with patch("services.weather_service._get_json", side_effect=[geo, {"current": {}, "daily": {}}]):
            with self.assertRaises(WeatherError) as ctx:
                fetch_open_meteo("Paris", "C")
            self.assertIn("incomplete", str(ctx.exception))

    def test_wmo_condition_mapping(self) -> None:
        cases = {0: "clear", 1: "partly-cloudy", 2: "partly-cloudy", 3: "cloudy", 45: "fog", 48: "fog",
                 51: "rain", 61: "rain", 65: "rain", 71: "snow", 75: "snow", 95: "thunder", 96: "thunder", 99: "thunder"}
        for code, expected in cases.items():
            self.assertEqual(condition_from_wmo(code), expected, msg=str(code))
        self.assertEqual(condition_from_wmo("not-a-code"), "partly-cloudy")
        self.assertEqual(condition_from_wmo(1234), "wind")

    def test_corrupt_saved_weather_falls_back_to_defaults(self) -> None:
        store = self.storage("bad.json")
        store.set("weather_settings", {"unit": "Z", "temperature": 1000})
        svc = WeatherService(store)
        self.assertEqual(svc.weather["city"], "Redmond")
        self.assertEqual(svc.weather["unit"], "C")


# ============================================================================
class StudioServiceTests(TempProfileCase):
    def test_defaults_and_validation(self) -> None:
        svc = StudioService(self.storage())
        self.assertEqual(svc.settings, STUDIO_DEFAULTS)
        self.assertEqual(svc.list_presets(), [])
        self.assertEqual(svc.palette(), PALETTES["Aurora"])
        for face in FACES:
            self.assertEqual(svc.update_settings(face=face.lower())["face"], face)
        for palette in PALETTES:
            self.assertEqual(svc.update_settings(palette=palette.lower())["palette"], palette)
        updated = svc.update_settings(show_seconds=False, show_date=False, show_numerals=False, glow=0)
        self.assertEqual((updated["show_seconds"], updated["show_date"], updated["show_numerals"], updated["glow"]), (False, False, False, 0))
        self.assertEqual(svc.update_settings(glow=100)["glow"], 100)
        before = dict(svc.settings)
        for bad in ({"face": "Digital"}, {"palette": "Neon"}, {"show_date": 1}, {"glow": -1}, {"glow": 101}, {"glow": "abc"}, {"nope": True}):
            with self.assertRaises(ValueError, msg=str(bad)):
                svc.update_settings(**bad)
            self.assertEqual(svc.settings, before)
        with self.assertRaises(ValueError):
            svc.update_settings(face="Aurum", glow=500)
        self.assertEqual(svc.settings, before)

    def test_presets_lifecycle_limits_and_persistence(self) -> None:
        svc = StudioService(self.storage())
        with self.assertRaises(ValueError):
            svc.save_preset("   ")
        svc.update_settings(face="Aurum", palette="Solar", glow=42, show_date=False)
        name = svc.save_preset("  Midnight   glass  ")
        self.assertEqual(name, "Midnight glass")
        svc.reset()
        self.assertEqual(svc.settings, STUDIO_DEFAULTS)
        self.assertEqual(svc.list_presets(), ["Midnight glass"])  # reset keeps saved looks
        svc.apply_preset(name)
        self.assertEqual(svc.settings["face"], "Aurum")
        self.assertEqual(svc.settings["palette"], "Solar")
        self.assertEqual(svc.settings["glow"], 42)
        self.assertFalse(svc.settings["show_date"])
        with self.assertRaises(KeyError):
            svc.apply_preset("missing")
        long_name = svc.save_preset("N" * 80)
        self.assertEqual(len(long_name), MAX_PRESET_NAME)
        self.assertEqual(len(long_name), 32)
        # Existing preset can be overwritten even at capacity.
        while len(svc.presets) < MAX_PRESETS:
            svc.save_preset(f"Look {len(svc.presets)}")
        self.assertEqual(len(svc.list_presets()), MAX_PRESETS)
        with self.assertRaises(ValueError):
            svc.save_preset("One too many")
        svc.update_settings(glow=5)
        svc.save_preset("Look 2")  # overwriting an existing preset works even at capacity
        self.assertEqual(svc.presets["Look 2"]["glow"], 5)
        self.assertTrue(svc.delete_preset("Look 2"))
        self.assertFalse(svc.delete_preset("Look 2"))
        reopened = StudioService(self.storage())
        self.assertEqual(len(reopened.presets), MAX_PRESETS - 1)
        self.assertEqual(reopened.settings["glow"], 5)
        self.assertIn("Midnight glass", reopened.list_presets())

    def test_corrupt_presets_are_skipped(self) -> None:
        store = self.storage()
        store.set("studio_settings", {"face": "Bogus", "palette": "Solar", "glow": 101})
        store.set("studio_presets", {"Good": {"face": "Roman", "palette": "Rose", "glow": 30}, "Bad": {"face": "Bogus"}, "junk": 5})
        svc = StudioService(store)
        self.assertEqual(svc.settings["face"], "Orbital")
        self.assertEqual(svc.settings["palette"], "Solar")
        self.assertEqual(svc.settings["glow"], 78)
        self.assertEqual(svc.list_presets(), ["Good"])
        self.assertEqual(svc.presets["Good"]["face"], "Roman")
        self.assertEqual(svc.presets["Good"]["glow"], 30)


# ============================================================================
class AmbientServiceTests(TempProfileCase):
    def test_settings_validation_and_persistence(self) -> None:
        clock = [50.0]
        svc = AmbientService(self.storage(), clock=lambda: clock[0])
        self.assertEqual(svc.settings["scene"], "Aurora Veil")
        self.assertEqual(svc.settings["sound"], "None")
        self.assertFalse(svc.settings["timer_minutes"])
        for scene in SCENES:
            self.assertEqual(svc.update_settings(scene=scene)["scene"], scene)
        for sound in SOUNDS:
            self.assertEqual(svc.update_settings(sound=sound)["sound"], sound)
        svc.update_settings(breathe=True, timer_minutes=15)
        before = dict(svc.settings)
        for bad in ({"scene": "Void"}, {"sound": "Thunder"}, {"breathe": 1}, {"timer_minutes": 10}, {"timer_minutes": "x"}, {"unknown": 1}):
            with self.assertRaises(ValueError, msg=str(bad)):
                svc.update_settings(**bad)
            self.assertEqual(svc.settings, before)
        reopened = AmbientService(self.storage(), clock=lambda: clock[0])
        self.assertEqual(reopened.settings, svc.settings)
        store = self.storage("bad.json")
        store.set("ambient_settings", {"scene": "Bad", "sound": "Soft rain", "breathe": "yes", "timer_minutes": 30})
        loaded = AmbientService(store)
        self.assertEqual(loaded.settings["scene"], "Aurora Veil")
        self.assertEqual(loaded.settings["sound"], "Soft rain")
        self.assertFalse(loaded.settings["breathe"])
        self.assertEqual(loaded.settings["timer_minutes"], 30)

    def test_sleep_timer_state_machine(self) -> None:
        clock = [50.0]
        svc = AmbientService(self.storage(), clock=lambda: clock[0])
        self.assertFalse(svc.timer_active)
        self.assertFalse(svc.tick())
        svc.start_timer()  # timer_minutes = 0 -> no timer
        self.assertFalse(svc.timer_active)
        self.assertEqual(svc.settings["timer_minutes"], 0)
        svc.update_settings(timer_minutes=5)
        svc.start_timer()
        self.assertTrue(svc.timer_active)
        self.assertAlmostEqual(svc.remaining_seconds(), 300.0)
        clock[0] += 299
        self.assertFalse(svc.tick())
        self.assertTrue(svc.timer_active)
        clock[0] += 1.01
        self.assertTrue(svc.tick())
        self.assertFalse(svc.timer_active)
        self.assertTrue(svc.expired)
        self.assertEqual(svc.remaining_seconds(), 0.0)
        self.assertFalse(svc.tick())  # reported once
        # Starting a new timer clears the expired marker; stopping also clears it.
        svc.start_timer()
        self.assertFalse(svc.expired)
        self.assertTrue(svc.timer_active)
        svc.stop_timer()
        self.assertFalse(svc.timer_active)
        self.assertFalse(svc.expired)
        svc.start_timer()
        svc.stop_timer()
        self.assertFalse(svc.timer_active)
        self.assertEqual(svc.remaining_seconds(), 0.0)
        for minutes in TIMER_CHOICES:
            svc.update_settings(timer_minutes=minutes)
        # Sleep timer itself is intentionally in-memory only.
        reopened = AmbientService(self.storage(), clock=lambda: clock[0])
        self.assertFalse(reopened.timer_active)
        self.assertFalse(reopened.expired)


# ============================================================================
class SoundServiceTests(TempProfileCase):
    def test_all_bundled_sounds_exist_and_are_valid_wav(self) -> None:
        expected = {"alarm_chimes.wav", "alarm_classic.wav", "alarm_sunrise.wav", "break_chime.wav",
                    "focus_chime.wav", "timer_bell.wav"} | set(AMBIENT_FILES.values())
        self.assertEqual(len(expected), 8)
        self.assertEqual(set(ALARM_SOUNDS.values()), {"alarm_chimes.wav", "alarm_classic.wav", "alarm_sunrise.wav"})
        for name in expected:
            path = sound_path(name)
            self.assertTrue(path.exists(), name)
            with wave.open(str(path), "rb") as wav:
                self.assertGreater(wav.getnframes(), 0, name)
                self.assertIn(wav.getnchannels(), (1, 2))
        self.assertEqual(sound_path("alarm_chimes").name, "alarm_chimes.wav")
        self.assertEqual(sound_path(str(self.profile / "abs.wav")), self.profile / "abs.wav")

    def test_dummy_channels_and_history(self) -> None:
        sound = SoundService("dummy")
        self.assertEqual(sound.backend_name, "dummy")
        self.assertIsNone(sound.current_alert)
        sound.play_alert("alarm_chimes.wav", loop=True)
        self.assertEqual(sound.current_alert, "alarm_chimes.wav")
        self.assertTrue(sound.alert_loop)
        self.assertEqual(sound.channel_state(ALERT), "playing")
        self.assertEqual(sound.alert_history, [("alarm_chimes.wav", True)])
        sound.stop_alert()
        self.assertIsNone(sound.current_alert)
        self.assertFalse(sound.alert_loop)
        self.assertEqual(sound.channel_state(ALERT), "stopped")
        sound.play_chime("focus_chime.wav")
        sound.play_chime("break_chime.wav")
        self.assertEqual(sound.chime_history, ["focus_chime.wav", "break_chime.wav"])
        self.assertEqual(sound.channel_state(CHIME), "playing")
        sound.set_ambient("ambient_soft_rain.wav")
        sound.set_ambient("ambient_soft_rain.wav")  # same loop is not restarted / re-logged
        self.assertEqual(sound.ambient_history, ["ambient_soft_rain.wav"])
        self.assertEqual(sound.current_ambient, "ambient_soft_rain.wav")
        self.assertEqual(sound.channel_state(AMBIENT), "playing")
        sound.set_ambient(None)
        self.assertIsNone(sound.current_ambient)
        self.assertEqual(sound.channel_state(AMBIENT), "stopped")
        self.assertEqual(sound.ambient_history, ["ambient_soft_rain.wav", None])
        sound.play_alert("timer_bell.wav", loop=True)
        sound.play_chime("focus_chime.wav")
        sound.set_ambient("ambient_brown.wav")
        status = sound.debug_status()
        self.assertEqual(status["backend"], "dummy")
        self.assertEqual(status[ALERT], "playing")
        sound.stop_all()
        self.assertIsNone(sound.current_alert)
        self.assertIsNone(sound.current_ambient)
        for channel in (ALERT, CHIME, AMBIENT):
            self.assertEqual(sound.channel_state(channel), "stopped")


# ============================================================================
class AssistantServiceTests(TempProfileCase):
    def setUp(self) -> None:
        super().setUp()
        self.now = datetime(2026, 1, 5, 9, 0, tzinfo=timezone(timedelta(hours=2)))
        self.clock = [100.0]
        self.store = self.storage()
        self.alarms = AlarmService(self.store, now_fn=lambda: self.now)
        self.timers = TimerService(self.store, clock=lambda: self.clock[0])
        self.focus = FocusService(self.store, clock=lambda: self.clock[0], today_fn=lambda: self.now.date())
        self.weather = WeatherService(self.store, clock=lambda: self.clock[0])
        self.ai = AssistantService(self.alarms, self.timers, self.focus, self.weather, now_fn=lambda: self.now)

    def test_conversation_basics(self) -> None:
        empty = self.ai.handle("   ")
        self.assertFalse(empty.ok)
        self.assertEqual(empty.intent, "empty")
        hello = self.ai.handle("Hello there")
        self.assertTrue(hello.ok)
        self.assertEqual(hello.intent, "greeting")
        self.assertIn("local" if "local" in hello.text else "on this device", hello.text)
        thanks = self.ai.handle("Thanks!")
        self.assertEqual(thanks.intent, "thanks")
        help_reply = self.ai.handle("What can you do?")
        self.assertEqual(help_reply.intent, "help")
        self.assertIn("Set an alarm", help_reply.text)
        self.assertIn("Nothing you type leaves this PC", help_reply.text)
        unknown = self.ai.handle("Make me a sandwich")
        self.assertFalse(unknown.ok)
        self.assertEqual(unknown.intent, "unknown")
        self.assertTrue(unknown.suggestions)
        self.assertTrue(empty.suggestions)

    def test_time_intents(self) -> None:
        local = self.ai.handle("What time is it?")
        self.assertTrue(local.ok)
        self.assertEqual(local.intent, "local_time")
        self.assertIn("09:00", local.text)
        self.assertIn("Monday", local.text)
        tokyo = self.ai.handle("What time is in Tokyo?")
        self.assertTrue(tokyo.ok)
        self.assertEqual(tokyo.intent, "world_time")
        self.assertIn("In Tokyo", tokyo.text)
        self.assertIn("16:00", tokyo.text)  # UTC+9 vs UTC+2
        self.assertEqual(tokyo.action["city_id"], "tokyo")
        self.assertTrue(any(s.startswith("Add Tokyo") for s in tokyo.suggestions))
        unknown = self.ai.handle("What time is in Atlantis?")
        self.assertFalse(unknown.ok)
        self.assertEqual(unknown.intent, "world_time")
        self.assertIn("atlantis", unknown.text.lower())
        self.assertIn("offline city index", unknown.text)

    def test_alarm_intents(self) -> None:
        reply = self.ai.handle("Set an alarm for 7:30 am called Standup")
        self.assertTrue(reply.ok)
        self.assertEqual(reply.intent, "alarm_create")
        self.assertEqual(reply.action["type"], "alarm_created")
        alarm = self.alarms.get(reply.action["id"])
        self.assertEqual((alarm.hour, alarm.minute, alarm.label, alarm.repeat), (7, 30, "Standup", False))
        self.assertIn("Standup", reply.text)
        self.assertIn("once", reply.text)
        reply = self.ai.handle("Wake me up at 6:45 pm every weekday")
        alarm = self.alarms.get(reply.action["id"])
        self.assertEqual((alarm.hour, alarm.minute), (18, 45))
        self.assertTrue(alarm.repeat)
        self.assertEqual(alarm.repeat_days, [0, 1, 2, 3, 4])
        self.assertIn("Weekdays", reply.text)
        reply = self.ai.handle("Set an alarm for 19:45 every day")
        alarm = self.alarms.get(reply.action["id"])
        self.assertEqual((alarm.hour, alarm.minute, alarm.repeat), (19, 45, True))
        self.assertEqual(alarm.repeat_text(), "Every day")
        reply = self.ai.handle("Set an alarm for 8:00 pm every weekend called Drinks")
        alarm = self.alarms.get(reply.action["id"])
        self.assertEqual((alarm.hour, alarm.minute, alarm.label, alarm.repeat_text()), (20, 0, "Drinks", "Weekends"))
        reply = self.ai.handle("Set an alarm for 6:15 am on Monday and Wednesday")
        alarm = self.alarms.get(reply.action["id"])
        self.assertEqual((alarm.hour, alarm.minute, alarm.repeat, alarm.repeat_days), (6, 15, True, [0, 2]))
        reply = self.ai.handle("Set an alarm in 10 minutes called Tea")
        self.assertTrue(reply.ok)
        alarm = self.alarms.get(reply.action["id"])
        self.assertEqual((alarm.hour, alarm.minute, alarm.label, alarm.repeat), (9, 10, "Tea", False))
        self.assertIn("10 minutes from now", reply.text)
        # 12 am / 12 pm boundaries
        r12am = self.ai.handle("Set an alarm for 12:00 am")
        self.assertEqual(self.alarms.get(r12am.action["id"]).hour, 0)
        r12pm = self.ai.handle("Set an alarm for 12:30 pm")
        self.assertEqual(self.alarms.get(r12pm.action["id"]).hour, 12)
        count = len(self.alarms.alarms)
        bad = self.ai.handle("Set an alarm for 25:00")
        self.assertFalse(bad.ok)
        self.assertEqual(bad.intent, "alarm_create")
        self.assertEqual(len(self.alarms.alarms), count)
        too_far = self.ai.handle("Set an alarm in 30 hours")
        self.assertFalse(too_far.ok)
        self.assertIn("24 hours", too_far.text)
        help_needed = self.ai.handle("An alarm please")
        self.assertFalse(help_needed.ok)
        self.assertEqual(help_needed.intent, "alarm_help")
        self.assertEqual(len(self.alarms.alarms), count)
        self.assertNotIn("alarm", self.ai.handle("Make me a sandwich").intent)

    def test_timer_intents(self) -> None:
        reply = self.ai.handle("Start a 20 minute timer called Tea")
        self.assertTrue(reply.ok)
        self.assertEqual(reply.intent, "timer_create")
        self.assertEqual(reply.action["type"], "timer_started")
        item = self.timers.get(reply.action["id"])
        self.assertEqual((item.name, item.total_ms, item.state), ("Tea", 1200000, RUNNING))
        self.assertIn("20 minutes", reply.text)
        reply = self.ai.handle("Set a timer for 1 hour 30 minutes")
        item = self.timers.get(reply.action["id"])
        self.assertEqual((item.name, item.total_ms, item.state), ("Timer", 5400000, RUNNING))
        reply = self.ai.handle("Start a 45 second timer")
        self.assertEqual(self.timers.get(reply.action["id"]).total_ms, 45000)
        bad = self.ai.handle("Start a timer")
        self.assertFalse(bad.ok)
        self.assertEqual(bad.intent, "timer_create")
        long = self.ai.handle("Start a 500 hour timer")
        self.assertFalse(long.ok)
        self.assertIn("99:59:59", long.text)
        self.assertIsNone(parse_duration_seconds("no duration here"))
        self.assertEqual(parse_duration_seconds("2 hours 15 minutes 5 seconds"), 8105)
        self.assertEqual(parse_duration_seconds("1.5h"), 5400)

    def test_focus_intents_and_limits(self) -> None:
        started = self.ai.handle("Start a 45 minute focus session")
        self.assertTrue(started.ok)
        self.assertEqual(started.intent, "focus_start")
        self.assertEqual(started.action, {"type": "focus_started", "minutes": 45})
        self.assertTrue(self.focus.active)
        self.assertEqual(self.focus.settings["focus_minutes"], 45)
        again = self.ai.handle("Start a 45 minute focus session")
        self.assertFalse(again.ok)
        self.assertEqual(again.intent, "focus_start")
        pause = self.ai.handle("Pause focus")
        self.assertTrue(pause.ok)
        self.assertTrue(self.focus.paused)
        self.assertEqual(pause.action["type"], "focus_paused")
        self.assertFalse(self.ai.handle("Pause focus").ok)
        resume = self.ai.handle("Resume focus")
        self.assertTrue(resume.ok)
        self.assertFalse(self.focus.paused)
        self.assertEqual(resume.action["type"], "focus_resumed")
        self.assertFalse(self.ai.handle("Resume focus").ok)
        self.assertFalse(self.ai.handle("Skip break").ok)
        # Complete the period -> short break; "skip break" now starts the next focus period.
        self.clock[0] += 45 * 60
        self.focus.tick()
        self.assertTrue(self.focus.in_break)
        skipped = self.ai.handle("Skip break")
        self.assertTrue(skipped.ok)
        self.assertEqual(skipped.intent, "focus_skip_break")
        self.assertEqual(self.focus.phase, PHASE_FOCUS)
        ended = self.ai.handle("End focus")
        self.assertTrue(ended.ok)
        self.assertEqual(ended.action["type"], "focus_ended")
        self.assertFalse(self.focus.active)
        self.assertFalse(self.ai.handle("End focus").ok)
        stats = self.ai.handle("Focus stats")
        self.assertTrue(stats.ok)
        self.assertEqual(stats.intent, "focus_stats")
        self.assertIn("45 focus minutes", stats.text)
        self.assertFalse(self.ai.handle("Focus").ok)  # focus_help
        # Minimum clamp: 10 minutes becomes 30 with a clear note.
        low = self.ai.handle("Start a 10 minute focus session")
        self.assertTrue(low.ok)
        self.assertEqual(self.focus.settings["focus_minutes"], 30)
        self.assertIn("30-minute minimum", low.text)
        self.ai.handle("End focus")
        high = self.ai.handle("Start a 300 minute focus session")
        self.assertEqual(self.focus.settings["focus_minutes"], 240)
        self.assertIn("top out at 240 minutes", high.text)
        self.ai.handle("End focus")
        setting = self.ai.handle("Set focus to 50 minutes")
        self.assertTrue(setting.ok)
        self.assertEqual(setting.intent, "focus_setting")
        self.assertEqual(setting.action["type"], "focus_settings_changed")
        self.assertEqual(self.focus.settings["focus_minutes"], 50)
        self.assertFalse(self.focus.active)
        default = self.ai.handle("Start focus")
        self.assertTrue(default.ok)
        self.assertEqual(self.focus.settings["focus_minutes"], 50)

    def test_weather_and_world_add_intents(self) -> None:
        self.weather.update_manual(city="Reykjavik", region="Capital", country="Iceland", condition="fog", temperature=3.0)
        weather = self.ai.handle("What's the weather?")
        self.assertTrue(weather.ok)
        self.assertEqual(weather.intent, "weather")
        self.assertIn("Reykjavik", weather.text)
        self.assertIn("Manual atmosphere", weather.text)
        self.assertIn("3°C and fog in Reykjavik", weather.text)
        added = self.ai.handle("Add Tokyo to World Clock")
        self.assertTrue(added.ok)
        self.assertEqual(added.intent, "world_add")
        self.assertEqual(added.action, {"type": "world_add", "city_id": "tokyo"})
        self.assertTrue(any("What time is in Tokyo" in s for s in added.suggestions))
        self.assertIn("Tokyo", added.text)
        missing = self.ai.handle("Add Atlantis to World Clock")
        self.assertFalse(missing.ok)
        self.assertEqual(missing.intent, "world_add")
        self.assertIsNone(missing.action)
        # 'what time' + 'timer' stays in the timer intent.
        timer = self.ai.handle("Start a 5 minute timer")
        self.assertEqual(timer.intent, "timer_create")

    def test_service_error_is_returned_as_failed_reply(self) -> None:
        with patch.object(self.alarms, "add_alarm", side_effect=ValueError("bad time")):
            reply = self.ai.handle("Set an alarm for 7:30 am")
        self.assertFalse(reply.ok)
        self.assertEqual(reply.intent, "error")
        self.assertIn("bad time", reply.text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
