import io
import json
import os
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from urllib.error import HTTPError

from app import create_app
from hortusfox import MAX_RESPONSE_BYTES, TIMEOUT
from vantage import NoRedirects

PATH = "/api/hortusfox/status"
BASE = "https://plants-backend.example.com"
PUBLIC = "https://plants.example.com"
KEY = "fictional plant key +"


def response(data):
    return io.BytesIO(json.dumps(data).encode())


class HortusFoxTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.config = {
            "TESTING": True, "DATA_DIR": directory.name, "DEMO_MODE": True,
            "OWNER_PASSWORD": "", "GUEST_ACCESS_MODE": "", "GUEST_PASSCODE": "",
            "CF_ACCESS_TEAM_DOMAIN": "", "CF_ACCESS_AUD": "", "CF_ACCESS_OWNER_EMAILS": "",
            "HORTUSFOX_URL": "", "HORTUSFOX_PUBLIC_URL": "", "HORTUSFOX_API_KEY": "",
            "HORTUSFOX_GUEST_ENABLED": False,
        }
        self.app = create_app(self.config)
        self.guest = self.app.test_client()
        self.owner = self.app.test_client()
        csrf = self.owner.get("/api/session").json["csrf"]
        login = self.owner.post("/api/login", json={"password": "welcome-home"}, headers={"X-CSRF-Token": csrf})
        self.assertEqual(login.status_code, 200)
        self.csrf = {"X-CSRF-Token": login.json["csrf"]}
        patcher = patch("hortusfox.build_opener")
        self.opener = patcher.start()
        self.addCleanup(patcher.stop)
        self.open_url = self.opener.return_value.open

    def test_unconfigured_and_no_new_guest_route(self):
        self.app.config["HORTUSFOX_GUEST_ENABLED"] = True
        status = self.owner.get(PATH)
        self.assertEqual(status.json, {
            "configured": False, "api_configured": False, "guest_enabled": True,
            "status": "unconfigured", "public_url": "", "summary": None, "tasks": [],
        })
        self.assertEqual(status.headers["Cache-Control"], "no-store")
        for method in ("GET", "HEAD", "OPTIONS"):
            self.assertEqual(self.guest.open(PATH, method=method).status_code, 401)
        self.assertEqual(self.owner.options(PATH).headers["Allow"], "GET, HEAD, OPTIONS")
        self.assertEqual(self.owner.post(PATH, json={}, headers=self.csrf).status_code, 405)
        self.assertNotIn("plants", self.guest.get("/api/guide").json)
        self.open_url.assert_not_called()

    def test_link_only_with_base_or_public_url(self):
        self.app.config.update(HORTUSFOX_URL=f"{BASE}/", HORTUSFOX_GUEST_ENABLED=True)
        self.assertEqual(self.owner.get(PATH).json["public_url"], BASE)
        self.assertEqual(self.guest.get("/api/guide").json["plants"], {
            "status": "link_only", "public_url": "", "summary": None, "tasks": [],
        })
        self.app.config.update(HORTUSFOX_URL="", HORTUSFOX_PUBLIC_URL=PUBLIC)
        self.assertEqual(self.owner.get(PATH).json["status"], "link_only")
        self.assertEqual(self.guest.get("/api/guide").json["plants"]["public_url"], PUBLIC)
        self.open_url.assert_not_called()

    def test_connected_guest_projection_and_shared_cache(self):
        self.app.config.update(HORTUSFOX_URL=f"{BASE}/garden/", HORTUSFOX_API_KEY=KEY,
                               HORTUSFOX_PUBLIC_URL=PUBLIC, HORTUSFOX_GUEST_ENABLED=True)
        self.open_url.return_value = response({"code": 200, "data": [
            {"id": 1, "title": "Water the pothos", "description": "Wait until the soil is dry.",
             "done": "0", "due_date": "2026-06-21 00:00:00", "backend": BASE, "token": KEY},
            {"id": 2, "title": "Check the fern", "description": f"{BASE}/garden/ — {KEY}", "due_date": "not a date"},
            {"title": "Done already", "done": 1},
            {"title": KEY},
            {"title": f"{BASE}/garden/"},
            None,
        ]})
        expected = {
            "status": "connected", "public_url": PUBLIC, "summary": {"listed_tasks": 2},
            "tasks": [
                {"title": "Water the pothos", "description": "Wait until the soil is dry.", "due_date": "2026-06-21"},
                {"title": "Check the fern", "description": "", "due_date": None},
            ],
        }
        guide = self.guest.get("/api/guide")
        self.assertEqual(guide.json["plants"], expected)
        for private in (BASE, KEY.strip(), "api_configured", "guest_enabled"):
            self.assertNotIn(private, guide.get_data(as_text=True))
        self.assertEqual(self.owner.get(PATH).json, {
            **expected, "configured": True, "api_configured": True, "guest_enabled": True,
        })
        self.assertEqual(self.open_url.call_count, 1)
        url, = self.open_url.call_args.args
        self.assertEqual(url.split("?")[0], f"{BASE}/garden/api/tasks/fetch")
        self.assertEqual(parse_qs(urlsplit(url).query), {"token": [KEY.strip()], "limit": ["10"]})
        self.assertEqual(self.open_url.call_args.kwargs, {"timeout": TIMEOUT})
        self.assertIsInstance(self.opener.call_args.args[0], NoRedirects)

    def test_guest_opt_in_environment(self):
        config = {k: v for k, v in self.config.items() if not k.startswith("HORTUSFOX_")}
        for value, enabled in (("", False), ("false", False), ("yes", False), (" TRUE ", True)):
            env = {"HORTUSFOX_URL": BASE, "HORTUSFOX_PUBLIC_URL": PUBLIC, "HORTUSFOX_API_KEY": ""}
            if value:
                env["HORTUSFOX_GUEST_ENABLED"] = value
            with self.subTest(value=value), patch.dict(os.environ, clear=True, **env):
                guide = create_app(config).test_client().get("/api/guide").json
                self.assertEqual("plants" in guide, enabled)
        self.open_url.assert_not_called()

    def test_guest_gate_applies_before_fetching_tasks(self):
        app = create_app({**self.config, "GUEST_PASSCODE": "fictional-guest-passcode",
                          "HORTUSFOX_URL": BASE, "HORTUSFOX_API_KEY": KEY, "HORTUSFOX_GUEST_ENABLED": True})
        guest = app.test_client()
        self.assertEqual(guest.get("/api/guide").status_code, 401)
        self.open_url.assert_not_called()
        guest.post("/api/guest/unlock", json={"passcode": "fictional-guest-passcode"})
        self.open_url.return_value = response({"code": 200, "data": []})
        self.assertEqual(guest.get("/api/guide").json["plants"]["status"], "connected")
        self.assertEqual(guest.get(PATH).status_code, 401)

    def test_successful_empty_list_is_not_an_outage(self):
        self.app.config.update(HORTUSFOX_URL=BASE, HORTUSFOX_API_KEY=KEY)
        self.open_url.return_value = response({"code": 200, "data": None})
        status = self.owner.get(PATH).json
        self.assertEqual(status["status"], "connected")
        self.assertEqual(status["summary"], {"listed_tasks": 0})
        self.assertEqual(status["tasks"], [])
        self.assertNotIn("plants", self.guest.get("/api/guide").json)

    def test_upstream_failures_keep_public_link_without_leaking_details(self):
        self.app.config.update(HORTUSFOX_URL=BASE, HORTUSFOX_PUBLIC_URL=PUBLIC, HORTUSFOX_GUEST_ENABLED=True)
        for index, result in enumerate((
            TimeoutError(),
            HTTPError(BASE, 302, "Found", {}, None),
            response({"code": 403, "invalid_token": KEY}),
            response({"code": 200, "data": {"tasks": []}}),
            io.BytesIO(b"not JSON"),
            io.BytesIO(b" " * (MAX_RESPONSE_BYTES + 1)),
        )):
            with self.subTest(case=index):
                self.app.config["HORTUSFOX_API_KEY"] = f"{KEY}{index}"
                self.open_url.side_effect = [result]
                status = self.owner.get(PATH).json
                self.assertEqual(status["status"], "unreachable")
                self.assertEqual(status["public_url"], PUBLIC)
                self.assertIsNone(status["summary"])
                self.assertEqual(status["tasks"], [])
                guest = self.guest.get("/api/guide")
                self.assertEqual(guest.json["plants"]["status"], "unreachable")
                self.assertEqual(guest.json["plants"]["public_url"], PUBLIC)
                self.assertNotIn(BASE, guest.get_data(as_text=True))
                self.assertNotIn(KEY, guest.get_data(as_text=True))

    def test_invalid_base_is_not_contacted(self):
        self.app.config.update(HORTUSFOX_URL=f"{BASE}?unexpected=1", HORTUSFOX_API_KEY=KEY, HORTUSFOX_PUBLIC_URL=PUBLIC)
        status = self.owner.get(PATH).json
        self.assertEqual(status["status"], "unreachable")
        self.assertEqual(status["public_url"], PUBLIC)
        self.open_url.assert_not_called()
