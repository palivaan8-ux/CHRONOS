"""Custom Clock Studio: design tokens for the analog clock atelier."""
from __future__ import annotations

from typing import Any

from .storage import Storage

FACES = ("Orbital", "Aurum", "Celestial", "Minimal", "Roman")

PALETTES: dict[str, dict[str, str]] = {
    "Aurora": {"accent": "#39E8FF", "accent2": "#8B7CFF", "hot": "#FF7AD9", "base": "#071224", "deep": "#0D1B3A", "ink": "#F4F8FF"},
    "Solar": {"accent": "#FFC35C", "accent2": "#FF7A45", "hot": "#FFE7A8", "base": "#1B1022", "deep": "#35201C", "ink": "#FFF8EC"},
    "Rose": {"accent": "#FF79B8", "accent2": "#FFB86C", "hot": "#C9A7FF", "base": "#190D26", "deep": "#33163E", "ink": "#FFF3FA"},
    "Verdant": {"accent": "#5CF2B5", "accent2": "#39D5FF", "hot": "#D7FF7A", "base": "#061B1D", "deep": "#0D3234", "ink": "#EFFFF7"},
    "Mono": {"accent": "#F2F6FF", "accent2": "#9FB3D9", "hot": "#DCE6FF", "base": "#0C1018", "deep": "#1B2231", "ink": "#FFFFFF"},
}

DEFAULT_SETTINGS: dict[str, Any] = {
    "face": "Orbital",
    "palette": "Aurora",
    "show_seconds": True,
    "show_date": True,
    "show_numerals": True,
    "glow": 78,
}

_BOOL_KEYS = ("show_seconds", "show_date", "show_numerals")
MAX_PRESETS = 12
MAX_PRESET_NAME = 32


class StudioService:
    """Persisted clock-design settings plus named user presets."""

    def __init__(self, storage: Storage | None = None) -> None:
        self.storage = storage
        self.settings: dict[str, Any] = dict(DEFAULT_SETTINGS)
        self.presets: dict[str, dict[str, Any]] = {}
        self._load()

    def _load(self) -> None:
        raw = self.storage.get("studio_settings") if self.storage else None
        if isinstance(raw, dict):
            for key in DEFAULT_SETTINGS:
                if key in raw:
                    try:
                        self._assign(self.settings, key, raw[key])
                    except ValueError:
                        continue
        raw_presets = self.storage.get("studio_presets") if self.storage else None
        if isinstance(raw_presets, dict):
            for name, values in raw_presets.items():
                if not isinstance(name, str) or not isinstance(values, dict):
                    continue
                clean_name = " ".join(name.split())[:MAX_PRESET_NAME]
                if not clean_name or len(self.presets) >= MAX_PRESETS:
                    continue
                candidate = dict(DEFAULT_SETTINGS)
                try:
                    for key in DEFAULT_SETTINGS:
                        if key in values:
                            self._assign(candidate, key, values[key])
                except ValueError:
                    continue
                self.presets[clean_name] = candidate

    @staticmethod
    def _assign(target: dict[str, Any], key: str, value: Any) -> None:
        if key == "face":
            text = str(value).strip().title()
            if text not in FACES:
                raise ValueError(f"Unknown clock face: {value}")
            target[key] = text
        elif key == "palette":
            text = str(value).strip().title()
            if text not in PALETTES:
                raise ValueError(f"Unknown palette: {value}")
            target[key] = text
        elif key in _BOOL_KEYS:
            if not isinstance(value, bool):
                raise ValueError(f"{key} must be true or false")
            target[key] = value
        elif key == "glow":
            try:
                number = int(value)
            except (TypeError, ValueError) as exc:
                raise ValueError("Glow must be a whole number") from exc
            if not 0 <= number <= 100:
                raise ValueError("Glow must be between 0 and 100")
            target[key] = number
        else:
            raise ValueError(f"Unknown studio setting: {key}")

    def _save(self) -> None:
        if not self.storage:
            return
        self.storage.set("studio_settings", dict(self.settings))
        self.storage.set("studio_presets", {k: dict(v) for k, v in self.presets.items()})

    # ------------------------------------------------------------------ current
    def update_settings(self, **changes: Any) -> dict[str, Any]:
        staged = dict(self.settings)
        for key, value in changes.items():
            if key not in DEFAULT_SETTINGS:
                raise ValueError(f"Unknown studio setting: {key}")
            self._assign(staged, key, value)
        self.settings = staged
        self._save()
        return dict(self.settings)

    def reset(self) -> dict[str, Any]:
        self.settings = dict(DEFAULT_SETTINGS)
        self._save()
        return dict(self.settings)

    def palette(self) -> dict[str, str]:
        return dict(PALETTES[self.settings["palette"]])

    # ------------------------------------------------------------------ presets
    def list_presets(self) -> list[str]:
        return list(self.presets)

    def save_preset(self, name: str) -> str:
        clean = " ".join(str(name).split())[:MAX_PRESET_NAME]
        if not clean:
            raise ValueError("Name the preset before saving")
        # Overwriting an existing preset is allowed; a new one needs a slot.
        if clean not in self.presets and len(self.presets) >= MAX_PRESETS:
            raise ValueError(f"The studio holds at most {MAX_PRESETS} presets")
        self.presets[clean] = dict(self.settings)
        self._save()
        return clean

    def apply_preset(self, name: str) -> dict[str, Any]:
        if name not in self.presets:
            raise KeyError(f"Preset not found: {name}")
        self.settings = dict(self.presets[name])
        self._save()
        return dict(self.settings)

    def delete_preset(self, name: str) -> bool:
        if name not in self.presets:
            return False
        del self.presets[name]
        self._save()
        return True
