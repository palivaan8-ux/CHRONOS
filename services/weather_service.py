"""Weather Clock data: a manual atmosphere studio plus opt-in live readings.

The app never contacts the network on its own. ``sync_live`` is called only
when the user presses the live-weather button and uses Open-Meteo's public,
key-free API. If the request fails, the previous weather state is untouched.
"""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from typing import Any, Callable

from .storage import Storage

CONDITIONS: dict[str, dict[str, str]] = {
    "clear": {"label": "Clear skies", "summary": "Open sky, unlimited visibility", "advice": "A bright interval — a good moment to step outside."},
    "partly-cloudy": {"label": "Partly cloudy", "summary": "Sunlight wandering through clouds", "advice": "Soft light and a gentle breeze. A balanced day."},
    "cloudy": {"label": "Overcast", "summary": "A silver ceiling over the city", "advice": "Low glare makes this a calm window for deep work."},
    "rain": {"label": "Rain", "summary": "Rain lines tracing the glass", "advice": "Let the rain set the pace. Pair it with the Rain Room ambient scene."},
    "thunder": {"label": "Thunderstorm", "summary": "Electric air and rolling skies", "advice": "Stay indoors and give yourself a quieter, slower interval."},
    "snow": {"label": "Snow", "summary": "A hush of slow white flakes", "advice": "Bundle up and allow extra time for the first frosty steps."},
    "fog": {"label": "Fog", "summary": "The horizon folded into mist", "advice": "Visibility is low. Move carefully and keep lights soft and warm."},
    "wind": {"label": "Windy", "summary": "Fast air moving through the streets", "advice": "Hold onto your focus — and your hat."},
}

CONDITION_KEYS = tuple(CONDITIONS)

DEFAULTS: dict[str, Any] = {
    "city": "Redmond",
    "region": "Washington",
    "country": "USA",
    "condition": "clear",
    "temperature": 22.0,
    "apparent": 22.0,
    "high": 26.0,
    "low": 15.0,
    "humidity": 48,
    "wind_kph": 9.0,
    "unit": "C",
    "source": "Manual atmosphere",
    "updated_at": 0.0,
}

INPUT_LIMITS = {"city": 64, "region": 64, "country": 64}


class WeatherError(RuntimeError):
    """A live weather request failed; the stored state was not modified."""


def condition_from_wmo(code: int) -> str:
    """Map a WMO weather interpretation code to a CHRONOS condition key."""
    try:
        code = int(code)
    except (TypeError, ValueError):
        return "partly-cloudy"
    if code == 0:
        return "clear"
    if code in (1, 2):
        return "partly-cloudy"
    if code == 3:
        return "cloudy"
    if code in (45, 48):
        return "fog"
    if code in (51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82):
        return "rain"
    if code in (71, 73, 75, 77, 85, 86):
        return "snow"
    if code in (95, 96, 99):
        return "thunder"
    return "wind"


def _get_json(url: str, params: dict[str, Any], timeout: float = 8.0) -> dict[str, Any]:
    query = urllib.parse.urlencode(params)
    request = urllib.request.Request(
        f"{url}?{query}",
        headers={"User-Agent": "CHRONOS/1.0 (local desktop clock; optional Open-Meteo sync)"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - fixed https endpoint
        payload = response.read(512 * 1024)
    data = json.loads(payload.decode("utf-8"))
    if not isinstance(data, dict):
        raise WeatherError("Weather service returned an unexpected response")
    return data


def fetch_open_meteo(city: str, unit: str = "C") -> dict[str, Any]:
    """Fetch current weather from Open-Meteo. Only called on explicit sync."""
    query = " ".join(str(city).split())[:64]
    if not query:
        raise WeatherError("Type a city to sync live weather")
    try:
        geo = _get_json(
            "https://geocoding-api.open-meteo.com/v1/search",
            {"name": query, "count": 1, "language": "en", "format": "json"},
        )
        results = geo.get("results") or []
        if not results:
            raise WeatherError(f"No city named “{query}” was found")
        place = results[0]
        latitude, longitude = float(place["latitude"]), float(place["longitude"])
        forecast = _get_json(
            "https://api.open-meteo.com/v1/forecast",
            {
                "latitude": f"{latitude:.4f}",
                "longitude": f"{longitude:.4f}",
                "current": "temperature_2m,relative_humidity_2m,apparent_temperature,weather_code,wind_speed_10m",
                "daily": "temperature_2m_max,temperature_2m_min",
                "timezone": "auto",
                "forecast_days": 1,
                "temperature_unit": "fahrenheit" if unit == "F" else "celsius",
                "wind_speed_unit": "kmh",
            },
        )
    except WeatherError:
        raise
    except Exception as exc:  # network, HTTP, JSON, missing fields
        raise WeatherError(f"Live weather is unavailable right now ({type(exc).__name__})") from exc
    current = forecast.get("current") or {}
    daily = forecast.get("daily") or {}
    try:
        high_list = daily.get("temperature_2m_max") or []
        low_list = daily.get("temperature_2m_min") or []
        return {
            "city": str(place.get("name") or query),
            "region": str(place.get("admin1") or ""),
            "country": str(place.get("country") or ""),
            "condition": condition_from_wmo(current["weather_code"]),
            "temperature": float(current["temperature_2m"]),
            "apparent": float(current.get("apparent_temperature", current["temperature_2m"])),
            "high": float(high_list[0]) if high_list else float(current["temperature_2m"]),
            "low": float(low_list[0]) if low_list else float(current["temperature_2m"]),
            "humidity": int(round(float(current.get("relative_humidity_2m", 0)))),
            "wind_kph": float(current.get("wind_speed_10m", 0.0)),
            "unit": unit,
            "source": "Open-Meteo · live",
        }
    except (KeyError, TypeError, ValueError, IndexError) as exc:
        raise WeatherError("Weather service returned incomplete data") from exc


class WeatherService:
    """Persistent weather display state for the Weather Clock page."""

    def __init__(
        self,
        storage: Storage | None = None,
        *,
        clock: Callable[[], float] = time.time,
        fetcher: Callable[[str, str], dict[str, Any]] | None = None,
    ) -> None:
        self.storage = storage
        self._clock = clock
        self._fetcher = fetcher
        self.weather: dict[str, Any] = dict(DEFAULTS)
        self.weather["updated_at"] = float(clock())
        self.last_error: str = ""
        self._load()

    def _load(self) -> None:
        raw = self.storage.get("weather_settings") if self.storage else None
        if not isinstance(raw, dict):
            return
        try:
            cleaned = self._validate_state(raw)
        except (ValueError, TypeError):
            return
        self.weather = cleaned

    def _save(self) -> None:
        if self.storage:
            self.storage.set("weather_settings", dict(self.weather))

    @staticmethod
    def _temp_limits(unit: str) -> tuple[float, float]:
        return (-90.0, 60.0) if unit == "C" else (-130.0, 140.0)

    @classmethod
    def _validate_state(cls, raw: dict[str, Any]) -> dict[str, Any]:
        state = dict(DEFAULTS)
        unit = str(raw.get("unit", "C")).upper()
        if unit not in ("C", "F"):
            raise ValueError("Unit must be C or F")
        state["unit"] = unit
        lo, hi = cls._temp_limits(unit)
        for key in ("temperature", "apparent", "high", "low"):
            value = float(raw.get(key, DEFAULTS[key]))
            if not lo <= value <= hi:
                raise ValueError(f"{key} is out of range")
            state[key] = round(value, 1)
        condition = str(raw.get("condition", "clear"))
        if condition not in CONDITIONS:
            raise ValueError("Unknown weather condition")
        state["condition"] = condition
        for key, limit in INPUT_LIMITS.items():
            value = " ".join(str(raw.get(key, DEFAULTS[key])).split())[:limit]
            if key == "city" and not value:
                raise ValueError("City cannot be empty")
            state[key] = value
        state["humidity"] = max(0, min(100, int(raw.get("humidity", 48))))
        wind = float(raw.get("wind_kph", 9.0))
        if not 0.0 <= wind <= 500.0:
            raise ValueError("Wind speed is out of range")
        state["wind_kph"] = round(wind, 1)
        state["source"] = str(raw.get("source", "Manual atmosphere"))[:64]
        state["updated_at"] = float(raw.get("updated_at", 0.0))
        return state

    # ------------------------------------------------------------------ manual
    def update_manual(
        self,
        *,
        city: str | None = None,
        region: str | None = None,
        country: str | None = None,
        condition: str | None = None,
        temperature: float | None = None,
        unit: str | None = None,
        humidity: int | None = None,
        wind_kph: float | None = None,
    ) -> dict[str, Any]:
        """Adjust the atmosphere manually. Invalid input raises ValueError."""
        state = dict(self.weather)
        old_unit = state["unit"]
        new_unit = str(unit if unit is not None else old_unit).upper()
        if new_unit not in ("C", "F"):
            raise ValueError("Unit must be C or F")
        unit_changed = new_unit != old_unit
        if unit_changed:
            # Convert existing readings whenever the unit changes. If a fresh
            # temperature is supplied too, it replaces these values below.
            if new_unit == "F":
                for key in ("temperature", "apparent", "high", "low"):
                    state[key] = state[key] * 9 / 5 + 32
            else:
                for key in ("temperature", "apparent", "high", "low"):
                    state[key] = (state[key] - 32) * 5 / 9
        state["unit"] = new_unit
        if condition is not None:
            if condition not in CONDITIONS:
                raise ValueError(f"Unknown weather condition: {condition}")
            state["condition"] = condition
        for key, value in (("city", city), ("region", region), ("country", country)):
            if value is not None:
                clean = " ".join(str(value).split())[: INPUT_LIMITS[key]]
                if key == "city" and not clean:
                    raise ValueError("City cannot be empty")
                state[key] = clean
        if humidity is not None:
            try:
                hum = int(humidity)
            except (TypeError, ValueError) as exc:
                raise ValueError("Humidity must be a whole number") from exc
            if not 0 <= hum <= 100:
                raise ValueError("Humidity must be between 0 and 100%")
            state["humidity"] = hum
        if wind_kph is not None:
            wind = float(wind_kph)
            if not 0.0 <= wind <= 500.0:
                raise ValueError("Wind must be between 0 and 500 km/h")
            state["wind_kph"] = round(wind, 1)
        if temperature is not None:
            lo, hi = self._temp_limits(new_unit)
            temp = float(temperature)
            if not lo <= temp <= hi:
                raise ValueError("Temperature is outside the supported range")
            temp = round(temp, 1)
            state["temperature"] = temp
            state["apparent"] = temp
            # A freshly chosen manual temperature defines its own daily envelope;
            # clamp to the unit's limits so extremes (60 °C / 140 °F) stay valid.
            state["high"] = round(min(hi, temp + 3.0), 1)
            state["low"] = round(max(lo, temp - 3.0), 1)
        state["source"] = "Manual atmosphere"
        state["updated_at"] = float(self._clock())
        self.weather = self._validate_state(state)
        self.last_error = ""
        self._save()
        return dict(self.weather)

    def set_unit(self, unit: str) -> dict[str, Any]:
        return self.update_manual(unit=unit)

    # -------------------------------------------------------------------- live
    def fetch_current(self, city: str, unit: str) -> dict[str, Any]:
        """Perform only the network request (safe to run on a worker thread)."""
        fetcher = self._fetcher or fetch_open_meteo
        try:
            data = fetcher(city, unit)
            return dict(data)
        except WeatherError:
            raise
        except Exception as exc:
            raise WeatherError(f"Live weather is unavailable right now ({type(exc).__name__})") from exc

    # A live reading must carry every measured field itself. Unlike a saved
    # profile (which may be upgraded with defaults on load), a partial API
    # response must never be completed with invented weather values.
    LIVE_REQUIRED_FIELDS = (
        "city", "condition", "temperature", "apparent", "high", "low",
        "humidity", "wind_kph", "unit", "source",
    )

    def apply_live(self, data: dict[str, Any]) -> dict[str, Any]:
        """Validate and persist an already-fetched live reading (main thread).

        Raises WeatherError and leaves the previous atmosphere untouched when
        the payload is missing required fields or carries invalid values.
        """
        try:
            if not isinstance(data, dict):
                raise TypeError("Live weather payload must be a mapping")
            missing = [key for key in self.LIVE_REQUIRED_FIELDS if key not in data]
            if missing:
                raise ValueError("Missing live fields: " + ", ".join(missing))
            candidate = {key: data[key] for key in self.LIVE_REQUIRED_FIELDS}
            # Region and country are informational and may legitimately be
            # absent for a place Open-Meteo cannot place in an admin area.
            candidate["region"] = data.get("region") or ""
            candidate["country"] = data.get("country") or ""
            candidate["updated_at"] = float(self._clock())
            cleaned = self._validate_state(candidate)
        except (TypeError, ValueError) as exc:
            self.last_error = "Weather service returned incomplete data"
            raise WeatherError(self.last_error) from exc
        self.weather = cleaned
        self.last_error = ""
        self._save()
        return dict(self.weather)

    def sync_live(self, city: str | None = None, unit: str | None = None) -> dict[str, Any]:
        """Request a live reading. Nothing is saved if the request fails."""
        query = " ".join(str(city if city is not None else self.weather["city"]).split())
        use_unit = str(unit if unit is not None else self.weather["unit"]).upper()
        if use_unit not in ("C", "F"):
            raise ValueError("Unit must be C or F")
        try:
            data = self.fetch_current(query, use_unit)
        except WeatherError as exc:
            self.last_error = str(exc)
            raise
        return self.apply_live(data)

    # ------------------------------------------------------------------ display
    @property
    def condition_label(self) -> str:
        return CONDITIONS[self.weather["condition"]]["label"]

    def convert_temperature(self, celsius: float, unit: str) -> float:
        return celsius * 9 / 5 + 32 if unit == "F" else celsius

    def display_wind(self) -> str:
        if self.weather["unit"] == "F":
            return f"{self.weather['wind_kph'] * 0.621371:.0f} mph"
        return f"{self.weather['wind_kph']:.0f} km/h"

    def degree(self) -> str:
        return f"°{self.weather['unit']}"

    def describe(self) -> str:
        w = self.weather
        place = ", ".join(p for p in (w["city"], w["region"], w["country"]) if p)
        deg = self.degree()
        return (
            f"{w['temperature']:.0f}{deg} and {self.condition_label.lower()} in {place}. "
            f"High {w['high']:.0f}{deg}, low {w['low']:.0f}{deg}; humidity {w['humidity']}%, wind {self.display_wind()}."
        )
