import io
import json
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import URLError

from app import create_app
from babybuddy import feeding_amount
from vantage import NoRedirects

PATH = "/api/babybuddy/status"
BASE = "https://baby-backend.example.com/buddy"
PUBLIC = "https://baby.example.com"
KEY = "fictional-token"
STAMP = "2026-01-01T08:00:00+00:00"


class BabyBuddyTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.app = create_app({
            "TESTING": True, "DATA_DIR": directory.name, "DEMO_MODE": True,
            "OWNER_PASSWORD": "", "GUEST_ACCESS_MODE": "", "GUEST_PASSCODE": "fictional-passcode",
            "CF_ACCESS_TEAM_DOMAIN": "", "CF_ACCESS_AUD": "", "CF_ACCESS_OWNER_EMAILS": "",
            "BABYBUDDY_URL": "", "BABYBUDDY_API_KEY": "", "BABYBUDDY_PUBLIC_URL": "",
        })
        self.client = self.app.test_client()
        patcher = patch("babybuddy.build_opener")
        self.opener = patcher.start()
        self.addCleanup(patcher.stop)
        self.upstream = self.opener.return_value.open

    def login(self):
        csrf = self.client.get("/api/session").json["csrf"]
        response = self.client.post("/api/login", json={"password": "welcome-home"}, headers={"X-CSRF-Token": csrf})
        self.assertEqual(response.status_code, 200)
        return response.json["csrf"]

    def configure(self):
        self.app.config.update(BABYBUDDY_URL=f"{BASE}/", BABYBUDDY_API_KEY=KEY, BABYBUDDY_PUBLIC_URL=PUBLIC)

    def test_owner_only_and_never_in_guide(self):
        self.configure()
        for method in ("GET", "HEAD", "OPTIONS"):
            self.assertEqual(self.client.open(PATH, method=method).status_code, 401)
        response = self.client.post("/api/guest/unlock", json={"passcode": "fictional-passcode"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get(PATH).status_code, 401)

        def assert_clean_guide():
            guide = self.client.get("/api/guide")
            self.assertEqual(guide.status_code, 200)
            for private in ("babybuddy", "feedings", "timers", BASE, PUBLIC, KEY):
                self.assertNotIn(private, guide.get_data(as_text=True))

        assert_clean_guide()
        csrf = self.login()
        self.assertEqual(self.client.options(PATH).status_code, 204)
        assert_clean_guide()
        self.assertEqual(self.client.post("/api/logout", json={}, headers={"X-CSRF-Token": csrf}).status_code, 200)
        self.assertEqual(self.client.get(PATH).status_code, 401)
        self.upstream.assert_not_called()

    def test_unconfigured_and_link_only_do_not_fetch(self):
        self.login()
        self.app.config.update(BABYBUDDY_API_KEY=KEY)
        self.assertEqual(self.client.get(PATH).json, {"status": "unconfigured"})
        for settings, link in (
            ({"BABYBUDDY_PUBLIC_URL": PUBLIC}, PUBLIC),
            ({"BABYBUDDY_URL": f"{BASE}/", "BABYBUDDY_API_KEY": "", "BABYBUDDY_PUBLIC_URL": ""}, BASE),
        ):
            self.app.config.update(settings)
            self.assertEqual(self.client.get(PATH).json, {"status": "link_only", "public_url": link})
        self.upstream.assert_not_called()

    def test_connected_normalized_bounded_summary_and_cache(self):
        self.login()
        self.configure()
        child = {"id": 1, "first_name": "Example", "last_name": "Not returned"}
        feeding = {"child": 1, "end": STAMP, "type": "Formula", "method": "Bottle", "amount": "120 mL",
                   "notes": "Not returned"}
        sleep = {"child": 1, "start": "2026-01-01T06:45:00Z", "end": STAMP, "nap": True}
        change = {"child": 1, "time": STAMP, "wet": True, "solid": False}
        timer = {"child": None, "start": STAMP, "name": " Example timer ", "user": 123}
        self.upstream.side_effect = [
            io.BytesIO(json.dumps({"results": rows, "next": "https://unused.example.com/"}).encode())
            for rows in ([child], [feeding, {**feeding, "amount": 120.0}, {**feeding, "amount": 90.5}, feeding],
                         [sleep], [change], [timer])
        ]
        with patch("monitoring.monotonic", return_value=100):
            response = self.client.get(PATH)
            self.assertEqual(self.client.get(PATH).json, response.json)

        entry = {"child": "Example", "time": STAMP}
        self.assertEqual(response.json, {"status": "connected", "public_url": PUBLIC, "summary": {
            "feedings": [{**entry, "type": "Formula", "method": "Bottle", "amount": amount}
                         for amount in ("120 mL", "120", "90.5")],
            "sleep": [{**entry, "nap": True, "minutes": 75}],
            "changes": [{**entry, "wet": True, "solid": False}],
            "timers": [{"child": "", "time": STAMP, "name": "Example timer"}],
        }})
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertEqual(self.upstream.call_count, 5)
        self.assertIsInstance(self.opener.call_args.args[0], NoRedirects)
        for call, path in zip(self.upstream.call_args_list, (
            "children/?limit=100", "feedings/?limit=3", "sleep/?limit=3", "changes/?limit=3", "timers/?limit=20",
        )):
            req = call.args[0]
            self.assertEqual((req.full_url, req.get_method(), req.get_header("Authorization")),
                             (f"{BASE}/api/{path}", "GET", f"Token {KEY}"))
        self.upstream.side_effect = URLError("upstream unavailable")
        with patch("monitoring.monotonic", return_value=130):
            self.assertEqual(self.client.get(PATH).json, {"status": "unreachable", "public_url": PUBLIC})
        self.assertEqual(self.upstream.call_count, 6)

    def test_feeding_amount_handles_integers_and_missing_values(self):
        for amount, expected in ((120, "120"), (None, ""), (True, "")):
            with self.subTest(amount=amount):
                self.assertEqual(feeding_amount(amount), expected)

    def test_bad_response_retains_link_and_is_cached(self):
        self.login()
        self.configure()
        self.upstream.return_value = io.BytesIO(b'{"detail":"fictional error"}')
        for _ in range(2):
            self.assertEqual(self.client.get(PATH).json, {"status": "unreachable", "public_url": PUBLIC})
        self.upstream.assert_called_once()
