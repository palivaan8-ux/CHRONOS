"""CHRONOS Intelligence: a private, local, rule-based clock assistant.

No model weights, API keys, telemetry or network requests are involved. The
assistant recognises a focused set of natural-language time intents and
performs real actions through CHRONOS services (alarms, timers, focus, ...).
It is deliberately described in the UI as an on-device intent engine.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from . import time_service as ts
from .alarm_service import AlarmService
from .focus_service import (
    MAX_FOCUS_MINUTES,
    MIN_FOCUS_MINUTES,
    PHASE_FOCUS,
    FocusService,
)
from .timer_service import MAX_TIMER_SECONDS, TimerService
from .weather_service import WeatherService

SUGGESTIONS = (
    "Set an alarm for 7:30 am",
    "Start a 20 minute timer",
    "Start a 45 minute focus session",
    "What time is in Tokyo?",
    "What's the weather?",
)

_WEEKDAYS = {
    "monday": 0, "mon": 0, "tuesday": 1, "tues": 1, "tue": 1, "wednesday": 2, "wed": 2,
    "thursday": 3, "thurs": 3, "thur": 3, "thu": 3, "friday": 4, "fri": 4,
    "saturday": 5, "sat": 5, "sunday": 6, "sun": 6,
}
# Full names come before abbreviations so "tuesday" isn't cut short to "tues"/"tue".
_WEEKDAY_RE = re.compile(
    r"\b(monday|tuesday|wednesday|thursday|friday|saturday|sunday"
    r"|mon|tues|tue|wed|thurs|thur|thu|fri|sat|sun)s?\b"
)


@dataclass
class AssistantReply:
    intent: str
    text: str
    suggestions: list[str] = field(default_factory=list)
    action: dict[str, Any] | None = None
    ok: bool = True


def _normalise(text: str) -> str:
    text = str(text).replace("’", "'").replace("‘", "'").strip().lower()
    return " ".join(text.split())


def _format_hm(total_seconds: float) -> str:
    total = max(0, int(round(total_seconds)))
    hours, rem = divmod(total, 3600)
    minutes, seconds = divmod(rem, 60)
    parts = []
    if hours:
        parts.append(f"{hours} hour" + ("" if hours == 1 else "s"))
    if minutes:
        parts.append(f"{minutes} minute" + ("" if minutes == 1 else "s"))
    if seconds or not parts:
        parts.append(f"{seconds} second" + ("" if seconds == 1 else "s"))
    return " ".join(parts)


def parse_duration_seconds(text: str) -> int | None:
    """Extract an ``N unit`` duration from free text, or None."""
    total = 0.0
    found = False
    for match in re.finditer(r"(\d+(?:\.\d+)?)\s*(hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)\b", text.lower()):
        value = float(match.group(1))
        unit = match.group(2)
        found = True
        if unit.startswith(("h",)):
            total += value * 3600
        elif unit.startswith("m"):
            total += value * 60
        else:
            total += value
    if not found or total <= 0:
        return None
    return int(round(total))


def _parse_time_expression(text: str) -> tuple[int, int] | None:
    """Parse a clock time such as ``7:30 pm`` or ``19:45`` from the text."""
    # Strip durations so "alarm in 10 minutes" is not read as 10 o'clock.
    if re.search(r"\bin\s+\d+\s*(?:hour|hr|minute|min|second|sec)", text):
        return None
    match = re.search(r"(?<![\d:])(\d{1,2})(?::(\d{1,2}))?\s*(a\.?m\.?|p\.?m\.?)?", text)
    if not match:
        return None
    hour = int(match.group(1))
    minute = int(match.group(2) or 0)
    marker = (match.group(3) or "").replace(".", "")
    if minute > 59:
        return None
    if marker:
        if not 1 <= hour <= 12:
            return None
        if marker == "am":
            hour = 0 if hour == 12 else hour
        else:
            hour = 12 if hour == 12 else hour + 12
    elif not 0 <= hour <= 23:
        return None
    return hour, minute


def _extract_label(text: str, default: str) -> str:
    match = re.search(r"\b(?:called|labell?ed|named)\s+(.+)$", text)
    if not match:
        return default
    label = match.group(1).strip(" .!?\"'")
    label = re.split(r",?\s+\b(?:at|for|in)\s+\d", label)[0].strip(" .!?\"'")
    return label[:60].title() if label else default


class AssistantService:
    def __init__(
        self,
        alarm_service: AlarmService,
        timer_service: TimerService,
        focus_service: FocusService,
        weather_service: WeatherService,
        *,
        now_fn: Callable[[], datetime] | None = None,
    ) -> None:
        self.alarms = alarm_service
        self.timers = timer_service
        self.focus = focus_service
        self.weather = weather_service
        self._now_fn = now_fn or (lambda: datetime.now().astimezone())

    # ------------------------------------------------------------------ helpers
    def _now(self) -> datetime:
        now = self._now_fn()
        if now.tzinfo is None:
            now = now.astimezone()
        return now

    def _reply(self, intent: str, text: str, *, action: dict[str, Any] | None = None, ok: bool = True, suggestions: list[str] | None = None) -> AssistantReply:
        return AssistantReply(intent=intent, text=text, action=action, ok=ok, suggestions=list(suggestions if suggestions is not None else SUGGESTIONS))

    # ------------------------------------------------------------------ handler
    def handle(self, text: str) -> AssistantReply:
        phrase = _normalise(text)
        if not phrase:
            return self._reply("empty", "Ask me to set an alarm, start a timer or focus session, or look up a world clock.", ok=False)
        try:
            if re.match(r"^(hi|hello|hey|good morning|good afternoon|good evening)\b", phrase):
                now = self._now()
                part = "morning" if now.hour < 12 else ("afternoon" if now.hour < 18 else "evening")
                return self._reply("greeting", f"Good {part}. I'm CHRONOS Intelligence, running entirely on this device. I can set alarms and timers, begin focus sessions, and tell you the time around the world. What would you like to do?")
            if re.match(r"^(thanks|thank you|cheers)\b", phrase):
                return self._reply("thanks", "You're welcome. I'm here whenever you need to bend time a little.")
            if re.search(r"\b(help|what can you do|commands|how do i use you)\b", phrase):
                return self._reply("help", "I understand a focused set of time commands, locally:\n• “Set an alarm for 7:30 am called Standup”\n• “Start a 20 minute timer called Tea”\n• “Start a 45 minute focus session”, “Pause focus”, “Skip break”, “Focus stats”\n• “What time is in Tokyo?” or “What time is it?”\n• “What's the weather?”\nNothing you type leaves this PC.")
            if re.search(r"\b(weather|forecast|how hot|how cold|temperature outside)\b", phrase):
                return self._reply("weather", f"{self.weather.describe()} Source: {self.weather.weather['source']}. Open Weather Clock for the atmosphere deck.", suggestions=["What time is it?", "Start a 45 minute focus session", "What's the weather?"])
            if re.search(r"\b(time|hour)\b", phrase) and "timer" not in phrase and "focus" not in phrase:
                return self._handle_time(phrase)
            world_add = re.match(r"^(?:add|put)\s+(.+?)\s+(?:to|on)\s+(?:my\s+)?world\s*clock$", phrase)
            if world_add:
                place = world_add.group(1).strip()
                city = ts.find_city_by_exact_name(place)
                if city is None:
                    found = ts.search_cities(place, limit=1)
                    city = found[0] if found else None
                if city is None:
                    return self._reply("world_add", f"I couldn't find \u201c{place}\u201d in the offline city index. Try a nearby major city.", ok=False)
                return self._reply(
                    "world_add",
                    f"Sent {city.name} to your World Clock watchlist.",
                    action={"type": "world_add", "city_id": city.id},
                    suggestions=[f"What time is in {city.name}?", "What time is it?", "Set an alarm for 7:30 am"],
                )
            if re.search(r"\balarm\b|\bwake me\b", phrase):
                return self._handle_alarm(phrase)
            if re.search(r"\btimer\b", phrase):
                return self._handle_timer(phrase)
            if "focus" in phrase or "deep work" in phrase:
                return self._handle_focus(phrase)
            if re.search(r"\bskip\b.*\bbreak\b", phrase):
                if self.focus.skip_break():
                    return self._reply("focus_skip_break", "Break skipped. Your next focus period has begun.", action={"type": "focus_skipped_break"})
                return self._reply("focus_skip_break", "There's no paused or active break to skip right now.", ok=False)
            return self._reply("unknown", "I didn't catch a time command in that. Try “Set an alarm for 7:30 am”, “Start a 20 minute timer”, “Start a 45 minute focus session”, “What time is in Tokyo?” or “What's the weather?”.", ok=False)
        except (ValueError, KeyError) as exc:
            return self._reply("error", f"I couldn't complete that: {exc}", ok=False)

    # -------------------------------------------------------------------- time
    def _handle_time(self, phrase: str) -> AssistantReply:
        now = self._now()
        local_text = now.strftime("%H:%M")
        match = re.search(r"\b(?:in|at)\s+([a-z][a-z .'\-]+?)\s*[?!.]*$", phrase)
        if match:
            place = match.group(1).strip()
            city = ts.find_city_by_exact_name(place)
            if city is None:
                found = ts.search_cities(place, limit=1)
                city = found[0] if found else None
            if city is None:
                return self._reply("world_time", f"I couldn't find “{place}” in the offline city index of {len(ts.CITIES)} places. Try a nearby major city.", ok=False)
            now_utc = now.astimezone(timezone.utc)
            city_dt = ts.city_datetime(city, now_utc)
            local_dt = now
            if city_dt is None:
                return self._reply("world_time", f"I don't have time-zone data for {city.name}.", ok=False)
            diff = ts.describe_difference(city_dt, local_dt)
            return self._reply("world_time", f"In {city.name}, it's {city_dt.strftime('%H:%M')} on {city_dt.strftime('%A')}. {diff[0].upper() + diff[1:]} compared with your local time. ({city.display_name})", action={"type": "world_time", "city_id": city.id}, suggestions=[f"Add {city.name} to World Clock", "What time is it?", "Start a 45 minute focus session"])
        return self._reply("local_time", f"Your local time is {local_text} on {now.strftime('%A, %d %B %Y')}.", suggestions=["What time is in Tokyo?", "Start a 45 minute focus session", "What's the weather?"])

    # ------------------------------------------------------------------- alarm
    def _handle_alarm(self, phrase: str) -> AssistantReply:
        now = self._now()
        label_default = "Wake up" if "wake me" in phrase else "Assistant alarm"
        # Relative alarms: "set an alarm in 10 minutes".
        rel = re.search(r"\bin\s+(\d+(?:\.\d+)?)\s*(hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)\b", phrase)
        if rel and re.search(r"\balarm\b|\bwake me\b", phrase):
            seconds = parse_duration_seconds(rel.group(0))
            if not seconds or seconds > 24 * 3600:
                return self._reply("alarm_create", "I can set a relative alarm up to 24 hours from now.", ok=False)
            target = now + timedelta(seconds=seconds)
            label = _extract_label(phrase, label_default)
            alarm = self.alarms.add_alarm(target.hour, target.minute, label, repeat=False, sound="Chimes", snooze_minutes=10)
            return self._reply("alarm_create", f"Alarm “{alarm.label}” set for {alarm.display_time()} ({target.strftime('%H:%M')}), {_format_hm(seconds)} from now.", action={"type": "alarm_created", "id": alarm.id})
        if not re.search(r"\b(set|create|add|make|wake|schedule|ring)\b", phrase):
            return self._reply("alarm_help", "To create an alarm, try “Set an alarm for 7:30 am called Standup” or “Wake me up at 6:45”.", ok=False)
        parsed = _parse_time_expression(phrase)
        if parsed is None:
            return self._reply("alarm_create", "I need a time like 7:30 am or 19:45 to set that alarm.", ok=False)
        hour, minute = parsed
        days: list[int] = []
        repeat_words = False
        if re.search(r"\bevery\s+(?:weekday|week day|mon(?:day)?\s*(?:to|through|-)\s*fri(?:day)?)\b", phrase) or "on weekdays" in phrase:
            days = [0, 1, 2, 3, 4]
            repeat_words = True
        elif "every day" in phrase or "everyday" in phrase:
            days = [0, 1, 2, 3, 4, 5, 6]
            repeat_words = True
        elif "every weekend" in phrase:
            days = [5, 6]
            repeat_words = True
        else:
            # Collect every weekday mentioned, so lists such as
            # "on Monday and Wednesday" or "every Mon, Wed and Fri" all register.
            for match in _WEEKDAY_RE.finditer(phrase):
                days.append(_WEEKDAYS[match.group(1)])
                repeat_words = True
        days = sorted(set(days))
        label = _extract_label(phrase, label_default)
        alarm = self.alarms.add_alarm(hour, minute, label, repeat=bool(repeat_words and days), repeat_days=days, sound="Chimes", snooze_minutes=10)
        when = alarm.display_time()
        repeat_text = f", repeating {alarm.repeat_text()}" if alarm.repeat else ", once"
        return self._reply("alarm_create", f"Alarm “{alarm.label}” set for {when}{repeat_text}. I'll ring in {alarm.next_fire.strftime('%H:%M') if alarm.next_fire else '—'} local time.", action={"type": "alarm_created", "id": alarm.id}, suggestions=["What time is it?", "Start a 45 minute focus session", "Start a 20 minute timer"],)

    # ------------------------------------------------------------------- timer
    def _handle_timer(self, phrase: str) -> AssistantReply:
        seconds = parse_duration_seconds(phrase)
        if seconds is None:
            return self._reply("timer_create", "Tell me how long the timer should run — for example “Start a 20 minute timer” or “Set a timer for 1 hour 30 minutes”.", ok=False)
        if seconds > MAX_TIMER_SECONDS:
            return self._reply("timer_create", "That timer is longer than the 99:59:59 limit.", ok=False)
        label = _extract_label(phrase, "Timer")
        try:
            item = self.timers.add_timer(label, seconds)
            self.timers.start(item.id)
        except ValueError as exc:
            return self._reply("timer_create", f"I couldn't start that timer: {exc}", ok=False)
        return self._reply("timer_create", f"Timer “{item.name}” started for {_format_hm(seconds)}. It will alert you when it reaches zero.", action={"type": "timer_started", "id": item.id})

    # ------------------------------------------------------------------- focus
    def _handle_focus(self, phrase: str) -> AssistantReply:
        fs = self.focus
        if re.search(r"\b(pause|hold)\b.*\bfocus\b|\bpause\b.*\bsession\b", phrase):
            if fs.pause():
                return self._reply("focus_pause", "Focus session paused. Your countdown is frozen until you resume.", action={"type": "focus_paused"})
            return self._reply("focus_pause", "There's no running focus session to pause.", ok=False)
        if re.search(r"\bresume\b|\bunpause\b|\bcontinue\b", phrase):
            if fs.resume():
                return self._reply("focus_resume", "Welcome back. Your focus session is running again.", action={"type": "focus_resumed"})
            return self._reply("focus_resume", "There's no paused focus session to resume.", ok=False)
        if re.search(r"\b(end|stop|cancel|finish|quit)\b.*\b(focus|session)\b|\bend focus\b|\bstop focus\b", phrase):
            if not fs.active:
                return self._reply("focus_end", "There's no active focus session.", ok=False)
            summary = fs.end_session()
            return self._reply("focus_end", f"Focus session ended. You completed {summary['focus_completed']} focus period(s) and {fs.today_minutes()} focus minutes are banked today.", action={"type": "focus_ended"})
        if re.search(r"\b(skip)\b.*\bbreak\b", phrase):
            if fs.skip_break():
                return self._reply("focus_skip_break", "Break skipped. Your next focus period has begun.", action={"type": "focus_skipped_break"})
            return self._reply("focus_skip_break", "There's no active break to skip right now.", ok=False)
        if re.search(r"\b(stats?|statistics|progress|how (much|long).*focus|streak)\b", phrase):
            return self._reply("focus_stats", f"You've banked {fs.today_minutes()} focus minutes today across {fs.seconds_for_day() / 3600:.1f} hours, with a {fs.streak_days()}-day streak. Daily goal progress is {round(fs.goal_progress() * 100)}%.")
        wants_start = bool(re.search(r"\b(start|begin|launch|enter|do|open)\b", phrase)) or "focus session" in phrase or re.search(r"\bfocus for\b", phrase)
        minutes_match = re.search(r"(\d{1,3})\s*(?:-|\s)?\s*(?:minute|min)", phrase)
        if not wants_start and minutes_match is None:
            return self._reply("focus_help", "Try “Start a 45 minute focus session”, “Start focus”, “Pause focus”, “Skip break”, “End focus” or “Focus stats”.", ok=False)
        adjusted_note = ""
        if minutes_match:
            requested = int(minutes_match.group(1))
            if requested < MIN_FOCUS_MINUTES:
                minutes = MIN_FOCUS_MINUTES
                adjusted_note = f" Focus periods have a {MIN_FOCUS_MINUTES}-minute minimum, so I set it to {minutes} minutes."
            elif requested > MAX_FOCUS_MINUTES:
                minutes = MAX_FOCUS_MINUTES
                adjusted_note = f" Focus periods top out at {MAX_FOCUS_MINUTES} minutes, so I set it to {minutes} minutes."
            else:
                minutes = requested
            fs.update_settings(focus_minutes=minutes)
        else:
            minutes = int(fs.settings["focus_minutes"])
        if not wants_start and minutes_match is not None and not re.search(r"\b(start|begin|focus for|session)\b", phrase):
            return self._reply("focus_setting", f"Focus period set to {minutes} minutes.{adjusted_note}", action={"type": "focus_settings_changed"})
        if fs.active:
            return self._reply("focus_start", f"A focus session is already active ({fs.phase_label().lower()}, {int(fs.remaining_seconds() // 60)} minutes remaining). You can pause or end it, or ask for Focus stats.", ok=False)
        fs.start()
        if fs.settings["skip_breaks"]:
            break_note = " Breaks are currently set to skip between focus periods."
        else:
            break_note = f" When the {minutes}-minute period completes, a {fs.settings['short_break_minutes']}-minute short break starts automatically."
        return self._reply("focus_start", f"Your {minutes}-minute focus session has begun.{adjusted_note}{break_note} You've got this.", action={"type": "focus_started", "minutes": minutes})
