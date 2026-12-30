"""Ambient Clock: scene settings and a sleep-timer state machine."""
from __future__ import annotations

import time
from typing import Any, Callable

from .storage import Storage

SCENES: dict[str, dict[str, str]] = {
    "Aurora Veil": {"tagline": "Polar light over a silent ridge", "mood": "Wonder"},
    "Rain Room": {"tagline": "Soft streaks on a midnight window", "mood": "Calm"},
    "Ocean Drift": {"tagline": "Moonlit swell breathing at the shore", "mood": "Flow"},
    "Ember Dusk": {"tagline": "Warm light dissolving into violet", "mood": "Unwind"},
    "Forest Mist": {"tagline": "Pines and fireflies in blue fog", "mood": "Grounded"},
    "Deep Space": {"tagline": "A slow orbit through the nebula", "mood": "Perspective"},
}
SOUNDS = ("None", "Soft rain", "Brown noise")
TIMER_CHOICES = (0, 5, 15, 30, 60)

DEFAULT_SETTINGS: dict[str, Any] = {
    "scene": "Aurora Veil",
    "sound": "None",
    "breathe": False,
    "timer_minutes": 0,
}


class AmbientService:
    """Persisted ambience preferences plus an in-memory sleep timer."""

    def __init__(
        self,
        storage: Storage | None = None,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.storage = storage
        self._clock = clock
        self.settings: dict[str, Any] = dict(DEFAULT_SETTINGS)
        self._timer_end: float | None = None
        self.expired: bool = False
        self._load()

    def _load(self) -> None:
        raw = self.storage.get("ambient_settings") if self.storage else None
        if isinstance(raw, dict):
            for key in DEFAULT_SETTINGS:
                if key in raw:
                    try:
                        self._assign(self.settings, key, raw[key])
                    except ValueError:
                        continue

    @staticmethod
    def _assign(target: dict[str, Any], key: str, value: Any) -> None:
        if key == "scene":
            if value not in SCENES:
                raise ValueError(f"Unknown ambient scene: {value}")
            target[key] = value
        elif key == "sound":
            if value not in SOUNDS:
                raise ValueError(f"Unknown ambient sound: {value}")
            target[key] = value
        elif key == "breathe":
            if not isinstance(value, bool):
                raise ValueError("breathe must be true or false")
            target[key] = value
        elif key == "timer_minutes":
            try:
                minutes = int(value)
            except (TypeError, ValueError) as exc:
                raise ValueError("timer_minutes must be a whole number") from exc
            if minutes not in TIMER_CHOICES:
                raise ValueError(f"Timer must be one of {TIMER_CHOICES}")
            target[key] = minutes
        else:
            raise ValueError(f"Unknown ambient setting: {key}")

    def _save(self) -> None:
        if self.storage:
            self.storage.set("ambient_settings", dict(self.settings))

    def update_settings(self, **changes: Any) -> dict[str, Any]:
        staged = dict(self.settings)
        for key, value in changes.items():
            if key not in DEFAULT_SETTINGS:
                raise ValueError(f"Unknown ambient setting: {key}")
            self._assign(staged, key, value)
        self.settings = staged
        self._save()
        return dict(self.settings)

    # -------------------------------------------------------------- sleep timer
    def start_timer(self) -> None:
        minutes = int(self.settings["timer_minutes"])
        if minutes <= 0:
            self.stop_timer()
            return
        self._timer_end = self._clock() + minutes * 60.0
        self.expired = False

    def stop_timer(self) -> None:
        self._timer_end = None
        self.expired = False

    @property
    def timer_active(self) -> bool:
        return self._timer_end is not None

    def remaining_seconds(self) -> float:
        if self._timer_end is None:
            return 0.0
        return max(0.0, self._timer_end - self._clock())

    def tick(self) -> bool:
        """Return True exactly once when a running sleep timer reaches zero."""
        if self._timer_end is None:
            return False
        if self._clock() >= self._timer_end:
            self._timer_end = None
            self.expired = True
            return True
        return False
