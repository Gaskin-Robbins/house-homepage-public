import io
import json
import os
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock
from urllib.error import URLError
from urllib.parse import parse_qs, urlsplit

from app import ROOT, create_app
from weather import CACHE_TTL, RETRY_DELAY, TIMEOUT, Settings, WeatherCache, condition, fetch_forecast


COORDINATES = {"latitude": 0, "longitude": 0, "location_name": "Sample Town"}
UPSTREAM = {
    "latitude": 0, "longitude": 0,
    "current": {"temperature_2m": 72.5, "apparent_temperature": 74, "weather_code": 2,
                "wind_speed_10m": 9, "relative_humidity_2m": 61},
    "daily": {"time": ["2030-01-01", "2030-01-02", "2030-01-03", "2030-01-04"],
              "temperature_2m_max": [76, 75, 71, 64], "temperature_2m_min": [61, 59, 54, 51],
              "precipitation_probability_max": [5, 0, 85, None], "weather_code": [2, 0, 63, 95]},
}


def upstream_response(*args, **kwargs):
    return io.StringIO(json.dumps(UPSTREAM))


class WeatherTests(unittest.TestCase):
    def setUp(self):
        environment = {key: value for key, value in os.environ.items() if not key.startswith("WEATHER_")}
        self.enter_patch(mock.patch.dict(os.environ, environment, clear=True))

    def enter_patch(self, patch):
        self.addCleanup(patch.stop)
        return patch.start()

    def test_forecast_parses_current_today_and_three_day_outlook(self):
        with mock.patch("weather.urlopen", side_effect=upstream_response) as call:
            settings = Settings.from_guide(COORDINATES, "America/Los_Angeles")
            result = fetch_forecast(settings)
        url = urlsplit(call.call_args.args[0])
        self.assertEqual((url.scheme, url.netloc, url.path), ("https", "api.open-meteo.com", "/v1/forecast"))
        params = parse_qs(url.query)
        self.assertEqual(params["latitude"], ["0"])
        self.assertEqual(params["longitude"], ["0"])
        self.assertEqual(params["timezone"], ["America/Los_Angeles"])
        self.assertEqual(params["temperature_unit"], ["fahrenheit"])
        self.assertEqual(params["wind_speed_unit"], ["mph"])
        self.assertEqual(params["forecast_days"], ["4"])
        self.assertEqual(call.call_args.kwargs, {"timeout": TIMEOUT})
        self.assertEqual(result["location_name"], "Sample Town")
        self.assertEqual(result["current"], dict(temperature=72.5, feels_like=74, wind_speed=9,
                                                  humidity=61, condition=condition(2)))
        self.assertEqual(result["today"], dict(date="2030-01-01", high=76, low=61, precipitation=5,
                                                condition=condition(2)))
        self.assertEqual([day["condition"]["label"] for day in result["forecast"]],
                         ["Clear", "Rain", "Thunderstorms"])
        self.assertEqual([day["precipitation"] for day in result["forecast"]], [0, 85, None])
        self.assertNotIn("latitude", result)
        self.assertNotIn("longitude", result)

    def test_conditions_and_unknown_codes(self):
        for code, icon, label in ((2, "partly-cloudy", "Partly cloudy"), (48, "fog", "Freezing fog"),
                                  (86, "snow", "Heavy snow showers"), (99, "storm", "Thunderstorms with heavy hail"),
                                  (100, "cloud", "Unknown conditions"), (None, "cloud", "Unknown conditions")):
            with self.subTest(code=code):
                self.assertEqual(condition(code), dict(code=code, icon=icon, label=label))

    def test_environment_overrides_units_coordinates_and_location(self):
        with mock.patch.dict(os.environ, WEATHER_LATITUDE="1", WEATHER_LONGITUDE="2",
                             WEATHER_LOCATION_NAME="Example Town", WEATHER_UNITS="celsius"):
            settings = Settings.from_guide(COORDINATES, "UTC")
        with mock.patch("weather.urlopen", side_effect=upstream_response) as call:
            result = fetch_forecast(settings)
        params = parse_qs(urlsplit(call.call_args.args[0]).query)
        self.assertEqual([params[key][0] for key in ("latitude", "longitude", "temperature_unit", "wind_speed_unit")],
                         ["1.0", "2.0", "celsius", "kmh"])
        self.assertEqual((result["units"], result["wind_unit"], result["location_name"]),
                         ("celsius", "km/h", "Example Town"))

    def test_cache_ttl_failure_backoff_stale_and_location_changes(self):
        cache = WeatherCache()
        with mock.patch("weather.time") as clock, mock.patch("weather.urlopen", side_effect=upstream_response) as call:
            clock.monotonic.return_value = 1
            self.assertEqual(cache.get(COORDINATES, "UTC", wait=True)["status"], "ready")
            clock.monotonic.return_value += CACHE_TTL - 1
            self.assertEqual(cache.get(COORDINATES, "UTC", wait=True)["status"], "ready")
            self.assertEqual(call.call_count, 1)
            call.side_effect = URLError("upstream unavailable")
            clock.monotonic.return_value += 1
            self.assertEqual(cache.get(COORDINATES, "UTC", wait=True)["current"]["temperature"], 72.5)
            pending = cache._entry.pending
            if pending:
                pending.wait(TIMEOUT)
            self.assertEqual(cache.get(COORDINATES, "UTC", wait=True)["status"], "stale")
            self.assertEqual(call.call_count, 2)
            clock.monotonic.return_value += RETRY_DELAY
            call.side_effect = upstream_response
            self.assertEqual(cache.get(COORDINATES, "UTC")["status"], "stale")
            pending = cache._entry.pending
            if pending:
                pending.wait(TIMEOUT)
            self.assertEqual(cache.get(COORDINATES, "UTC")["status"], "ready")
            self.assertEqual(call.call_count, 3)
            call.side_effect = TimeoutError
            self.assertEqual(cache.get({**COORDINATES, "longitude": 1}, "UTC", wait=True), {"status": "unavailable"})
            self.assertEqual(call.call_count, 4)

    def test_malformed_forecast_is_unavailable(self):
        with mock.patch("weather.urlopen", return_value=io.StringIO('{"current": {}, "daily": {}}')):
            result = WeatherCache().get(COORDINATES, "UTC", wait=True)
        self.assertEqual(result, {"status": "unavailable"})

    def test_local_midnight_refreshes_even_within_ttl_and_trims_stale_days(self):
        cache = WeatherCache()
        zone = "America/Los_Angeles"
        with (mock.patch("weather.time") as clock, mock.patch("weather.datetime") as calendar,
              mock.patch("weather.urlopen", side_effect=upstream_response) as call):
            now = datetime(2030, 1, 2, 7, 59, tzinfo=timezone.utc)
            calendar.now.side_effect = lambda tz: now.astimezone(tz)
            clock.monotonic.return_value = 1
            before = cache.get(COORDINATES, zone, wait=True)
            self.assertEqual((before["status"], before["today"]["date"]), ("ready", "2030-01-01"))

            now = now.replace(hour=8, minute=1)
            clock.monotonic.return_value += 120
            call.side_effect = TimeoutError
            after = cache.get(COORDINATES, zone)
            self.assertEqual((after["status"], after["today"]["date"]), ("stale", "2030-01-02"))
            self.assertEqual(after["today"]["high"], 75)
            self.assertEqual([day["date"] for day in after["forecast"]], ["2030-01-03", "2030-01-04"])
            pending = cache._entry.pending
            if pending:
                pending.wait(TIMEOUT)
            self.assertEqual(cache.get(COORDINATES, zone), after)
            self.assertEqual(call.call_count, 2)

            now = now.replace(day=5)
            expired = cache.get(COORDINATES, zone)
            self.assertEqual((expired["status"], expired["today"], expired["forecast"]), ("stale", None, []))

    def test_unconfigured_does_not_request_weather(self):
        app = self.make_app(weather={"latitude": None, "longitude": 0})
        with mock.patch("weather.urlopen") as call:
            client = app.test_client()
            self.assertEqual(client.get("/api/weather").json, {"status": "unconfigured"})
            self.assertNotIn("weather", client.get("/api/guide").json)
            call.assert_not_called()

    def test_guide_does_not_wait_for_upstream_and_shares_cache_with_api(self):
        app = self.make_app()
        started = threading.Event()
        release = threading.Event()

        def delayed_response(*args, **kwargs):
            started.set()
            release.wait(5)
            return upstream_response()

        with mock.patch("weather.urlopen", side_effect=delayed_response) as call, ThreadPoolExecutor() as requests:
            client = app.test_client()
            pending = requests.submit(client.get, "/api/guide")
            try:
                self.assertTrue(started.wait(TIMEOUT))
                self.assertEqual(pending.result(timeout=1).json["weather"], {"status": "loading"})
                self.assertEqual(client.get("/api/guide").json["weather"], {"status": "loading"})
            finally:
                release.set()
            ready = client.get("/api/weather").json
            self.assertEqual(ready["status"], "ready")
            self.assertEqual(client.get("/api/guide").json["weather"], ready)
            self.assertNotIn("latitude", ready)
            self.assertNotIn("longitude", ready)
            call.assert_called_once()

    def test_guest_passcode_and_invite_gate_both_weather_routes(self):
        paths = ("/api/weather", "/api/guide")
        for mode in ("passcode", "invite"):
            with self.subTest(mode=mode), mock.patch("weather.urlopen", side_effect=upstream_response) as call:
                app = self.make_app(GUEST_ACCESS_MODE="invite" if mode == "invite" else "",
                                    GUEST_PASSCODE="fictional-passcode" if mode == "passcode" else "")
                guest, owner = app.test_client(), app.test_client()
                for path in paths:
                    locked = guest.get(path)
                    self.assertEqual(locked.status_code, 401)
                    self.assertEqual(locked.json["code"], "guest_passcode_required")
                call.assert_not_called()
                csrf = owner.get("/api/session").json["csrf"]
                login = owner.post("/api/login", json={"password": "welcome-home"}, headers={"X-CSRF-Token": csrf})
                self.assertEqual(login.status_code, 200)
                headers = {"X-CSRF-Token": login.json["csrf"]}
                for path in paths:
                    self.assertEqual(owner.get(path).status_code, 200)
                if mode == "invite":
                    invite = owner.post("/api/guest/invites", json={"label": "Sample visit"}, headers=headers)
                    self.assertEqual(invite.status_code, 201)
                    unlock = {"code": invite.json["code"]}
                else:
                    unlock = {"passcode": "fictional-passcode"}
                self.assertEqual(guest.post("/api/guest/unlock", json=unlock).status_code, 200)
                for path in paths:
                    self.assertEqual(guest.get(path).status_code, 200)
                if mode == "invite":
                    revoked = owner.post(f"/api/guest/invites/{invite.json['id']}/revoke", headers=headers)
                    self.assertEqual(revoked.status_code, 200)
                else:
                    self.assertEqual(guest.post("/api/guest/lock", json={}).status_code, 200)
                for path in paths:
                    self.assertEqual(guest.get(path).status_code, 401)

    def make_app(self, weather=COORDINATES, **config):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        guide = json.loads((ROOT / "config" / "house.example.json").read_text())
        guide["weather"] = weather
        path = Path(directory.name) / "house.json"
        path.write_text(json.dumps(guide), encoding="utf-8")
        return create_app(dict(TESTING=True, DATA_DIR=directory.name, HOUSE_CONFIG=path,
                               DEMO_MODE=True, OWNER_PASSWORD="", GUEST_ACCESS_MODE="", GUEST_PASSCODE="",
                               CF_ACCESS_TEAM_DOMAIN="", CF_ACCESS_AUD="", CF_ACCESS_OWNER_EMAILS="",
                               SESSION_COOKIE_SECURE=False) | config)
