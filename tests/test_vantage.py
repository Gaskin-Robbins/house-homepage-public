import io
import json
import os
import tempfile
import unittest
from urllib.error import HTTPError
from unittest.mock import patch

from app import create_app


PATH = "/api/vantage/summary"
BASE = "http://vantage-backend.example.com:8095"
PUBLIC = "https://vantage.example.com"


def body(data):
    return io.BytesIO(json.dumps(data).encode())


class VantageTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        with patch.dict(os.environ, {"VANTAGE_URL": BASE, "VANTAGE_PUBLIC_URL": ""}):
            self.app = create_app({"TESTING": True, "DATA_DIR": directory.name,
                                   "DEMO_MODE": True, "OWNER_PASSWORD": ""})
        self.client = self.app.test_client()

    def login(self):
        csrf = self.client.get("/api/session").json["csrf"]
        response = self.client.post("/api/login", json={"password": "welcome-home"},
                                    headers={"X-CSRF-Token": csrf})
        self.assertEqual(response.status_code, 200)
        return response.json["csrf"]

    @patch("vantage.build_opener")
    def test_guest_cannot_read_or_probe_summary(self, opener):
        for method in ("GET", "HEAD", "OPTIONS"):
            with self.subTest(method=method):
                self.assertEqual(self.client.open(PATH, method=method).status_code, 401)
        csrf = self.login()
        self.assertEqual(self.client.options(PATH).status_code, 204)
        self.assertEqual(self.client.post(PATH, json={}, headers={"X-CSRF-Token": csrf}).status_code, 405)
        self.client.post("/api/logout", json={}, headers={"X-CSRF-Token": csrf})
        self.assertEqual(self.client.get(PATH).status_code, 401)
        opener.assert_not_called()

    @patch("vantage.build_opener")
    def test_unconfigured(self, opener):
        self.login()
        self.app.config.update(VANTAGE_URL=" ", VANTAGE_PUBLIC_URL=PUBLIC)
        response = self.client.get(PATH)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json, {"configured": False, "status": "unconfigured", "public_url": "",
                                         "summary": None})
        opener.assert_not_called()

    @patch("vantage.build_opener")
    def test_connected_to_summary_and_alerts_without_token(self, opener):
        self.login()
        self.app.config.update(VANTAGE_URL=f"{BASE}/", VANTAGE_PUBLIC_URL=PUBLIC)
        service = {"name": "Example service", "status": "up", "http_status": 200, "latency_ms": 4}
        container = {"name": "Example container", "state": "running", "cpu_percent": 0}
        peer = {"name": "Example peer", "ips": [], "status": "up"}
        serve = {"endpoint": PUBLIC, "paths": ["/"], "funnel": False}
        rule = {"name": "Sample rule", "state": "firing", "enabled": True}
        summary = {"sampled_at": 1735689600, "system": {"cpu_percent": 0, "throttle_active": False},
                   "services": [service], "containers": {"status": "up", "items": [container]},
                   "tailscale": {"status": "up", "backend": "Running", "peers": [peer], "serve": [serve]},
                   "backups": {"status": "ok", "completed_at": 1735689600},
                   "router": {"status": "up", "latency_ms": 2}}
        alerts = {"metrics": {"temperature_c": "°C"}, "rules": [rule]}
        open_url = opener.return_value.open
        open_url.side_effect = [body(summary), body(alerts)]
        response = self.client.get(PATH, headers={"Authorization": "Bearer inbound-only"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertEqual(response.json, {"configured": True, "status": "connected", "public_url": PUBLIC,
                                         "summary": dict(summary, alerts=alerts)})
        self.assertEqual([args for args, _ in open_url.call_args_list],
                         [(f"{BASE}/api/summary",), (f"{BASE}/api/alerts",)])
        for _, kwargs in open_url.call_args_list:
            self.assertEqual(kwargs, {"timeout": 3})

    @patch("vantage.build_opener")
    def test_missing_and_null_fields_keep_empty_collections_and_unknown_status(self, opener):
        self.login()
        open_url = opener.return_value.open
        open_url.side_effect = [
            body({"sampled_at": None, "system": None, "containers": {"items": None},
                  "tailscale": {"peers": [None, {"name": "Example peer", "ips": None}], "serve": None},
                  "backups": None, "router": None}),
            HTTPError(f"{BASE}/api/alerts", 404, "Not found", {}, None),
        ]
        response = self.client.get(PATH).json
        self.assertEqual(response["status"], "connected")
        self.assertEqual(response["public_url"], BASE)
        self.assertEqual(response["summary"], {
            "sampled_at": None, "system": {}, "services": [], "containers": {"status": "no_data", "items": []},
            "tailscale": {"status": "no_data", "backend": None,
                          "peers": [{"name": "Example peer", "ips": []}], "serve": None},
            "backups": {"status": "no_data"}, "router": {"status": "no_data"}, "alerts": None,
        })

    @patch("vantage.build_opener")
    def test_embedded_alerts_and_empty_serve_are_not_missing(self, opener):
        self.login()
        open_url = opener.return_value.open
        open_url.return_value = body({"alerts": {"rules": [], "metrics": None}, "tailscale": {"serve": []}})
        summary = self.client.get(PATH).json["summary"]
        self.assertEqual(summary["alerts"], {"metrics": {}, "rules": []})
        self.assertEqual(summary["tailscale"]["serve"], [])
        open_url.assert_called_once()

    @patch("vantage.build_opener")
    def test_summary_failures_return_a_safe_status(self, opener):
        self.login()
        open_url = opener.return_value.open
        for failure in (TimeoutError(BASE), ConnectionRefusedError(BASE),
                        HTTPError(BASE, 503, "Unavailable", {}, None),
                        io.BytesIO(b"not JSON"), io.BytesIO(b'{"sampled_at": NaN}'), body([])):
            with self.subTest(failure=failure):
                open_url.side_effect = [failure]
                response = self.client.get(PATH)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json["status"], "unreachable")
                self.assertTrue(response.json["configured"])
                self.assertEqual(response.json["public_url"], BASE)
                self.assertNotIn(BASE, response.json["error"])
                self.assertIsNone(response.json["summary"])
        self.assertEqual(open_url.call_count, 6)

    @patch("vantage.build_opener")
    def test_invalid_urls_are_not_used(self, opener):
        self.login()
        self.app.config.update(VANTAGE_URL="file:///api/summary", VANTAGE_PUBLIC_URL="javascript:alert(1)")
        response = self.client.get(PATH).json
        self.assertEqual(response["status"], "unreachable")
        self.assertEqual(response["public_url"], "")
        opener.assert_not_called()
