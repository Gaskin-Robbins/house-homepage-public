"""Optional, server-side Open-Meteo forecasts."""
import json
import math
import os
import threading
import time
from dataclasses import dataclass
from datetime import date, datetime
from http.client import HTTPException
from urllib.parse import urlencode
from urllib.request import urlopen
from zoneinfo import ZoneInfo


FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
CACHE_TTL = 15 * 60
RETRY_DELAY = 60
TIMEOUT = 2
CURRENT = ("temperature_2m", "apparent_temperature", "weather_code", "wind_speed_10m", "relative_humidity_2m")
DAILY = ("temperature_2m_max", "temperature_2m_min", "precipitation_probability_max", "weather_code")
CONDITIONS = {
    0: ("Clear", "sun"), 1: ("Mostly clear", "sun"), 2: ("Partly cloudy", "partly-cloudy"),
    3: ("Overcast", "cloud"), 45: ("Fog", "fog"), 48: ("Freezing fog", "fog"),
    51: ("Light drizzle", "rain"), 53: ("Drizzle", "rain"), 55: ("Heavy drizzle", "rain"),
    56: ("Light freezing drizzle", "rain"), 57: ("Freezing drizzle", "rain"),
    61: ("Light rain", "rain"), 63: ("Rain", "rain"), 65: ("Heavy rain", "rain"),
    66: ("Light freezing rain", "rain"), 67: ("Freezing rain", "rain"),
    71: ("Light snow", "snow"), 73: ("Snow", "snow"), 75: ("Heavy snow", "snow"),
    77: ("Snow grains", "snow"), 80: ("Light rain showers", "rain"),
    81: ("Rain showers", "rain"), 82: ("Heavy rain showers", "rain"),
    85: ("Snow showers", "snow"), 86: ("Heavy snow showers", "snow"),
    95: ("Thunderstorms", "storm"), 96: ("Thunderstorms with hail", "storm"),
    99: ("Thunderstorms with heavy hail", "storm"),
}


def condition(code):
    label, icon = CONDITIONS.get(code, ("Unknown conditions", "cloud"))
    return dict(code=code, label=label, icon=icon)


def coordinate(value, limit):
    return type(value) in (int, float) and -limit <= value <= limit


def validate_config(weather):
    for field, limit in (("latitude", 90), ("longitude", 180)):
        value = weather.get(field)
        if value is not None and not coordinate(value, limit):
            raise ValueError(f"weather.{field} must be null or a number between {-limit} and {limit}.")
    if weather.get("units", "fahrenheit") not in ("fahrenheit", "celsius"):
        raise ValueError("weather.units must be fahrenheit or celsius.")
    if not isinstance(weather.get("location_name", ""), str):
        raise ValueError("weather.location_name must be text.")


@dataclass(frozen=True)
class Settings:
    latitude: float
    longitude: float
    timezone: str
    location_name: str
    units: str

    @classmethod
    def from_guide(cls, weather, timezone):
        values = dict(weather)
        for field in ("latitude", "longitude", "location_name", "units"):
            override = os.environ.get(f"WEATHER_{field.upper()}", "").strip()
            if override:
                values[field] = float(override) if field in ("latitude", "longitude") else override
        validate_config(values)
        latitude, longitude = values.get("latitude"), values.get("longitude")
        if latitude is None or longitude is None:
            return None
        return cls(latitude, longitude, timezone, values.get("location_name", "").strip(),
                   values.get("units", "fahrenheit"))


def number(value, *, optional=False):
    if value is None and optional:
        return None
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("Invalid forecast reading")
    return value


def fetch_forecast(settings):
    imperial = settings.units == "fahrenheit"
    params = urlencode({
        "latitude": settings.latitude, "longitude": settings.longitude, "timezone": settings.timezone,
        "temperature_unit": settings.units, "wind_speed_unit": "mph" if imperial else "kmh",
        "current": ",".join(CURRENT), "daily": ",".join(DAILY), "forecast_days": 4,
    })
    with urlopen(f"{FORECAST_URL}?{params}", timeout=TIMEOUT) as response:
        data = json.load(response)
    current, daily = data["current"], data["daily"]
    forecast = [
        dict(date=date.fromisoformat(day).isoformat(), high=number(daily[DAILY[0]][i]),
             low=number(daily[DAILY[1]][i]), precipitation=number(daily[DAILY[2]][i], optional=True),
             condition=condition(number(daily[DAILY[3]][i], optional=True)))
        for i, day in enumerate(daily["time"][:4])
    ]
    if len(forecast) != 4:
        raise ValueError("Incomplete forecast")
    return dict(
        location_name=settings.location_name, units=settings.units, wind_unit="mph" if imperial else "km/h",
        current=dict(temperature=number(current[CURRENT[0]]), feels_like=number(current[CURRENT[1]], optional=True),
                     condition=condition(number(current[CURRENT[2]], optional=True)),
                     wind_speed=number(current[CURRENT[3]], optional=True),
                     humidity=number(current[CURRENT[4]], optional=True)),
        today=forecast[0], forecast=forecast[1:],
    )


@dataclass
class CacheEntry:
    settings: Settings
    data: dict | None = None
    fresh_until: float = 0
    retry_at: float = 0
    pending: threading.Event | None = None
    requested_date: str | None = None


class WeatherCache:
    def __init__(self):
        self._entry = None
        self._lock = threading.Lock()

    def get(self, weather, timezone, *, wait=False):
        try:
            settings = Settings.from_guide(weather, timezone)
        except ValueError:
            return {"status": "unavailable"}
        with self._lock:
            if settings is None:
                self._entry = None
                return {"status": "unconfigured"}
            if self._entry is None or self._entry.settings != settings:
                self._entry = CacheEntry(settings)
            entry = self._entry
            now = time.monotonic()
            zone = ZoneInfo(settings.timezone)
            today = datetime.now(zone).date().isoformat()
            past_forecast = entry.data is not None and entry.data["today"]["date"] < today
            needs_refresh = now >= entry.fresh_until or (past_forecast and entry.requested_date != today)
            if needs_refresh and now >= entry.retry_at and entry.pending is None:
                entry.requested_date = today
                entry.pending = threading.Event()
                threading.Thread(target=self._refresh, args=(entry,), daemon=True).start()
            pending = entry.pending
            if not wait or pending is None or entry.data is not None:
                return self._present(entry, today)
        pending.wait(TIMEOUT)
        with self._lock:
            return self._present(entry, datetime.now(zone).date().isoformat())

    @staticmethod
    def _present(entry, today):
        if entry.data is not None:
            if entry.data["today"]["date"] < today:
                forecast = entry.data["forecast"]
                return dict(entry.data, status="stale",
                            today=next((day for day in forecast if day["date"] == today), None),
                            forecast=[day for day in forecast if day["date"] > today])
            return dict(entry.data, status="ready" if time.monotonic() < entry.fresh_until else "stale")
        return {"status": "loading" if entry.pending else "unavailable"}

    def _refresh(self, entry):
        try:
            data = fetch_forecast(entry.settings)
        except (OSError, HTTPException, ValueError, TypeError, KeyError, IndexError, OverflowError, RecursionError):
            data = None
        with self._lock:
            now = time.monotonic()
            if data is None:
                entry.retry_at = now + RETRY_DELAY
            else:
                entry.data = data
                entry.fresh_until = now + CACHE_TTL
            entry.pending.set()
            entry.pending = None
