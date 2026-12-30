"""Time Capsule: local messages locked until a chosen moment in the future.

Everything stays on this PC in the CHRONOS profile. Capsules are sealed with
an unlock timestamp; the message text is never handed to the UI while a
capsule is still locked.
"""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable

from .storage import Storage

MAX_TITLE = 80
MAX_MESSAGE = 5000
ACCENTS = ("Aurora", "Solar", "Rose", "Verdant")


@dataclass
class Capsule:
    id: str
    title: str
    message: str
    created_at: float
    unlock_at: float
    accent: str = "Aurora"
    opened: bool = False
    opened_at: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "message": self.message,
            "created_at": self.created_at,
            "unlock_at": self.unlock_at,
            "accent": self.accent,
            "opened": self.opened,
            "opened_at": self.opened_at,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Capsule":
        if not isinstance(raw, dict):
            raise ValueError("capsule is not an object")
        cid = str(raw["id"])
        title = str(raw["title"])
        message = str(raw["message"])
        created = float(raw["created_at"])
        unlock = float(raw["unlock_at"])
        accent = str(raw.get("accent", "Aurora"))
        if accent not in ACCENTS:
            accent = "Aurora"
        opened_at = raw.get("opened_at")
        return cls(
            id=cid,
            title=title,
            message=message,
            created_at=created,
            unlock_at=unlock,
            accent=accent,
            opened=bool(raw.get("opened", False)),
            opened_at=float(opened_at) if opened_at is not None else None,
        )


def format_countdown(seconds: float) -> str:
    """Human friendly countdown such as ``2d 04h`` or ``14m 09s``."""
    total = max(0, int(seconds))
    days, rem = divmod(total, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, secs = divmod(rem, 60)
    if days:
        return f"{days}d {hours:02d}h"
    if hours:
        return f"{hours}h {minutes:02d}m"
    return f"{minutes}m {secs:02d}s"


class CapsuleService:
    """Create, inspect and open time-locked letters to your future self."""

    def __init__(self, storage: Storage | None = None, clock: Callable[[], float] = time.time) -> None:
        self.storage = storage
        self._clock = clock
        self.capsules: list[Capsule] = []
        self._load()

    def _load(self) -> None:
        raw = self.storage.get("time_capsules") if self.storage else None
        loaded: list[Capsule] = []
        if isinstance(raw, list):
            for item in raw:
                try:
                    capsule = Capsule.from_dict(item)
                except (KeyError, TypeError, ValueError):
                    continue
                if capsule.title and capsule.message and capsule.unlock_at > capsule.created_at:
                    loaded.append(capsule)
        self.capsules = loaded

    def _save(self) -> None:
        if self.storage:
            self.storage.set("time_capsules", [c.to_dict() for c in self.capsules])

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _clean_title(title: str) -> str:
        clean = " ".join(str(title).split())
        if not clean:
            raise ValueError("Give your capsule a title")
        if len(clean) > MAX_TITLE:
            raise ValueError(f"Title can be at most {MAX_TITLE} characters")
        return clean

    @staticmethod
    def _clean_message(message: str) -> str:
        text = str(message).strip()
        if not text:
            raise ValueError("Write a message for your future self")
        if len(text) > MAX_MESSAGE:
            raise ValueError(f"Message can be at most {MAX_MESSAGE} characters")
        return text

    @staticmethod
    def _timestamp(value: datetime | float | int) -> float:
        if isinstance(value, datetime):
            if value.tzinfo is None:
                value = value.astimezone()
            return float(value.timestamp())
        try:
            return float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError("Unlock time must be a date or timestamp") from exc

    # -------------------------------------------------------------------- CRUD
    def create(
        self,
        title: str,
        message: str,
        unlock_at: datetime | float | int,
        *,
        accent: str = "Aurora",
    ) -> Capsule:
        clean_title = self._clean_title(title)
        clean_message = self._clean_message(message)
        if accent not in ACCENTS:
            raise ValueError(f"Unknown capsule accent: {accent}")
        now = float(self._clock())
        unlock = self._timestamp(unlock_at)
        if unlock <= now:
            raise ValueError("Unlock time must be in the future")
        capsule = Capsule(
            id=uuid.uuid4().hex[:12],
            title=clean_title,
            message=clean_message,
            created_at=now,
            unlock_at=unlock,
            accent=accent,
        )
        self.capsules.append(capsule)
        self._save()
        return capsule

    def get(self, capsule_id: str) -> Capsule | None:
        return next((c for c in self.capsules if c.id == capsule_id), None)

    def delete(self, capsule_id: str) -> bool:
        capsule = self.get(capsule_id)
        if capsule is None:
            return False
        self.capsules.remove(capsule)
        self._save()
        return True

    # ------------------------------------------------------------------- state
    def remaining_seconds(self, capsule: Capsule, now: float | None = None) -> float:
        current = float(self._clock()) if now is None else float(now)
        return max(0.0, capsule.unlock_at - current)

    def is_ready(self, capsule: Capsule, now: float | None = None) -> bool:
        return not capsule.opened and self.remaining_seconds(capsule, now) <= 0

    def state(self, capsule: Capsule, now: float | None = None) -> str:
        if capsule.opened:
            return "opened"
        return "ready" if self.remaining_seconds(capsule, now) <= 0 else "sealed"

    def state_label(self, capsule: Capsule, now: float | None = None) -> str:
        state = self.state(capsule, now)
        if state == "opened":
            return "Opened"
        if state == "ready":
            return "Ready to open"
        return f"Opens in {format_countdown(self.remaining_seconds(capsule, now))}"

    def due_ids(self, now: float | None = None) -> list[str]:
        return [c.id for c in self.capsules if self.is_ready(c, now)]

    def open(self, capsule_id: str, now: float | None = None) -> Capsule:
        """Unseal a due capsule. Raises before its unlock moment."""
        capsule = self.get(capsule_id)
        if capsule is None:
            raise KeyError(f"Capsule not found: {capsule_id}")
        current = float(self._clock()) if now is None else float(now)
        if capsule.opened:
            return capsule
        if current < capsule.unlock_at:
            raise PermissionError("This capsule is still sealed")
        capsule.opened = True
        capsule.opened_at = current
        self._save()
        return capsule

    # ------------------------------------------------------------------ views
    def visible_message(self, capsule: Capsule, now: float | None = None) -> str | None:
        """Return the letter only after the capsule has been opened."""
        if not capsule.opened:
            return None
        return capsule.message

    def sorted_capsules(self) -> list[Capsule]:
        return sorted(self.capsules, key=lambda c: (c.opened, c.unlock_at, c.title.casefold()))

    def summary(self, now: float | None = None) -> dict[str, int]:
        counts = {"sealed": 0, "ready": 0, "opened": 0}
        for capsule in self.capsules:
            counts[self.state(capsule, now)] += 1
        return counts


def format_unlock_date(timestamp: float, tz=None) -> str:
    dt = datetime.fromtimestamp(timestamp, tz=tz).astimezone()
    return dt.strftime("%d %b %Y · %H:%M")


def utc_iso(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp, tz=timezone.utc).isoformat(timespec="seconds")
