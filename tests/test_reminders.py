import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier
from unittest.mock import patch
from urllib.error import URLError

from app import create_app
from vantage import TIMEOUT, NoRedirects


MAINTENANCE = "/api/maintenance"
REMINDERS = f"{MAINTENANCE}/reminders"
NTFY = "https://notify-backend.example.com"
TOPIC = "example-reminders"


class ReminderTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.config = {
            "TESTING": True, "DATA_DIR": directory.name, "DEMO_MODE": True, "OWNER_PASSWORD": "",
            "GUEST_ACCESS_MODE": "", "GUEST_PASSCODE": "", "CF_ACCESS_TEAM_DOMAIN": "",
            "CF_ACCESS_AUD": "", "CF_ACCESS_OWNER_EMAILS": "",
            "NTFY_URL": f"{NTFY}/", "NTFY_TOPIC": "example-monitoring", "NTFY_REMINDERS_TOPIC": TOPIC,
            "NTFY_TOKEN": "", "NTFY_PUBLIC_URL": "", "NTFY_REMINDERS_ENABLED": "true",
            "NTFY_REMINDERS_INTERVAL_MINUTES": "60",
        }
        self.app = create_app(self.config)
        self.client = self.app.test_client()
        self.headers = self.login(self.client)
        self.opener = self.start_patch("reminders.build_opener")
        self.open_url = self.opener.return_value.open
        self.response = self.open_url.return_value.__enter__.return_value
        self.response.status = 200
        self.now = datetime(2031, 7, 18, 12, tzinfo=timezone.utc)
        self.clock = self.start_patch("app.datetime", wraps=datetime)
        self.clock.now.side_effect = lambda zone: self.now.astimezone(zone)

    def start_patch(self, name, **kwargs):
        patcher = patch(name, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def login(self, client):
        csrf = client.get("/api/session").json["csrf"]
        result = client.post("/api/login", json={"password": "welcome-home"}, headers={"X-CSRF-Token": csrf})
        self.assertEqual(result.status_code, 200)
        return {"X-CSRF-Token": result.json["csrf"]}

    def add_task(self, title, **fields):
        response = self.client.post(MAINTENANCE, json={"title": title, **fields}, headers=self.headers)
        self.assertEqual(response.status_code, 201, response.json)
        return response.json["id"]

    def status(self):
        response = self.client.get(f"{REMINDERS}/status")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        return response.json

    def post(self, endpoint):
        return self.client.post(f"{REMINDERS}/{endpoint}", json={}, headers=self.headers)

    def test_status_settings_and_empty_check(self):
        self.app.config.update(NTFY_PUBLIC_URL="https://notify.example.com", NTFY_TOKEN="fictional-publish-token")
        self.assertEqual(self.status(), {
            "configured": True, "enabled": True, "topic": TOPIC, "public_url": "https://notify.example.com",
            "interval_minutes": 60, "due_count": 0, "pending_count": 0, "last_checked": None,
            "last_sent": None, "last_error": None,
        })
        self.app.config.update(NTFY_REMINDERS_TOPIC=" ", NTFY_PUBLIC_URL="")
        self.assertEqual(self.status()["topic"], "example-monitoring")
        self.assertEqual(self.status()["public_url"], NTFY)
        response = self.post("check")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json, {"ok": True, "checked": 0, "sent": 0, "failed": 0})
        self.assertIsNotNone(self.status()["last_checked"])
        for value, expected in (("1", 5), ("1600", 1440), ("bad", 60)):
            self.app.config["NTFY_REMINDERS_INTERVAL_MINUTES"] = value
            self.assertEqual(self.status()["interval_minutes"], expected)
        self.open_url.assert_not_called()

    def test_unconfigured_and_invalid_destinations(self):
        for url, topic, fallback in (("", TOPIC, ""), (NTFY, "", ""),
                                     (NTFY, "bad/topic", "fallback"), (NTFY, "x" * 65, ""),
                                     (f"{NTFY}?x=1", TOPIC, "")):
            with self.subTest(url=url, topic=topic, fallback=fallback):
                self.app.config.update(NTFY_URL=url, NTFY_REMINDERS_TOPIC=topic, NTFY_TOPIC=fallback)
                self.assertFalse(self.status()["configured"])
                for endpoint in ("test", "check"):
                    self.assertEqual(self.post(endpoint).status_code, 400)
        self.open_url.assert_not_called()

    def test_due_and_overdue_messages_only_for_open_dated_tasks(self):
        self.app.config["NTFY_TOKEN"] = "fictional-publish-token"
        self.add_task("Check HVAC filter", due_date="2031-07-17")
        self.add_task("Replace water filter", due_date="2031-07-18", detail="Use the café sink filter")
        self.add_task("Replace later", due_date="2031-07-19")
        self.add_task("Done", due_date="2031-07-18", done=True)
        self.add_task("Unscheduled")
        self.assertEqual(self.status()["due_count"], 2)
        self.assertEqual(self.status()["pending_count"], 2)
        result = self.post("check")
        self.assertEqual(result.json, {"ok": True, "checked": 2, "sent": 2, "failed": 0})
        calls = self.open_url.call_args_list
        for call, priority, tags, title, body in zip(calls, ("4", "3"), ("house,warning", "house,calendar"),
                                                    ("House to-do overdue", "House to-do due"),
                                                    ("Check HVAC filter\nOverdue since: 2031-07-17",
                                                     "Replace water filter\nDue today: 2031-07-18\n\nUse the café sink filter")):
            req, = call.args
            self.assertEqual(call.kwargs, {"timeout": TIMEOUT})
            self.assertEqual(req.get_method(), "POST")
            self.assertEqual(req.full_url, f"{NTFY}/{TOPIC}")
            self.assertEqual(req.get_header("Authorization"), "Bearer fictional-publish-token")
            self.assertEqual(req.get_header("Content-type"), "text/plain; charset=utf-8")
            self.assertEqual(req.get_header("Title"), title)
            self.assertEqual(req.get_header("Priority"), priority)
            self.assertEqual(req.get_header("Tags"), tags)
            self.assertEqual(req.data, body.encode("utf-8"))
        self.assertEqual(len(calls), 2)
        self.assertIsInstance(self.opener.call_args.args[0], NoRedirects)
        self.assertEqual(self.status()["due_count"], 2)
        self.assertEqual(self.status()["pending_count"], 0)
        self.assertIsNotNone(self.status()["last_sent"])

    def test_dedup_persists_and_recurring_completion_rolls_forward(self):
        task = self.add_task("Replace HVAC filter", due_date="2031-07-18", repeat_mode="fixed",
                             repeat_interval=1, repeat_unit="months")
        self.assertEqual(self.post("check").json["sent"], 1)
        new_app = create_app(self.config)
        client = new_app.test_client()
        headers = self.login(client)
        self.now += timedelta(days=1)
        self.assertEqual(client.post(f"{REMINDERS}/check", json={}, headers=headers).json["checked"], 0)
        result = client.patch(f"{MAINTENANCE}/{task}", json={"done": True}, headers=headers)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(client.post(f"{REMINDERS}/check", json={}, headers=headers).json["checked"], 0)
        self.now += timedelta(days=30)
        self.assertEqual(client.post(f"{REMINDERS}/check", json={}, headers=headers).json["sent"], 1)
        self.assertIn(b"Due today: 2031-08-18", self.open_url.call_args.args[0].data)
        self.assertEqual(self.open_url.call_count, 2)
        self.assertEqual(client.delete(f"{MAINTENANCE}/{task}", json={}, headers=headers).status_code, 200)
        self.assertIsNone(client.get(f"{REMINDERS}/status").json["last_sent"])

    def test_concurrent_checks_across_instances_send_once(self):
        self.add_task("Replace water filter", due_date="2031-07-18")
        other = create_app(self.config).test_client()
        headers = self.login(other)
        barrier = Barrier(2, timeout=5)

        def check(client, request_headers):
            barrier.wait()
            return client.post(f"{REMINDERS}/check", json={}, headers=request_headers).json

        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(check, self.client, self.headers)
            second = pool.submit(check, other, headers)
            self.assertEqual(sorted([first.result()["sent"], second.result()["sent"]]), [0, 1])
        self.open_url.assert_called_once()

    def test_task_changes_can_commit_during_publish(self):
        publishing = self.add_task("Replace HVAC filter", due_date="2031-07-17")
        pending = self.add_task("Replace water filter", due_date="2031-07-18")
        other = create_app(self.config).test_client()
        headers = self.login(other)

        def publish(*args, **kwargs):
            self.assertEqual(other.patch(f"{MAINTENANCE}/{pending}", json={"done": True}, headers=headers).status_code, 200)
            self.assertEqual(other.delete(f"{MAINTENANCE}/{publishing}", json={}, headers=headers).status_code, 200)
            return self.open_url.return_value

        self.open_url.side_effect = publish
        self.assertEqual(self.post("check").json, {"ok": True, "checked": 1, "sent": 1, "failed": 0})
        self.assertIsNone(self.status()["last_sent"])
        self.open_url.assert_called_once()

    def test_failed_send_retries_without_blocking_other_tasks(self):
        self.add_task("Retry next check", due_date="2031-07-17")
        self.add_task("Send on time", due_date="2031-07-18")
        self.open_url.side_effect = [URLError("fictional upstream error"), self.open_url.return_value]
        self.assertEqual(self.post("check").json, {"ok": True, "checked": 2, "sent": 1, "failed": 1})
        self.assertEqual(self.status()["pending_count"], 1)
        self.assertIn("Couldn't send an alert", self.status()["last_error"])
        self.open_url.side_effect = None
        self.response.status = 204
        self.assertEqual(self.post("check").json, {"ok": True, "checked": 1, "sent": 1, "failed": 0})
        self.assertEqual(self.status()["pending_count"], 0)
        self.assertIsNone(self.status()["last_error"])

    def test_test_alert_uses_fallback_and_works_when_automatic_checks_disabled(self):
        self.app.config.update(NTFY_REMINDERS_ENABLED=" NO ", NTFY_REMINDERS_TOPIC="")
        self.assertFalse(self.status()["enabled"])
        response = self.post("test")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json, {"ok": True, "topic": "example-monitoring", "sent_at": response.json["sent_at"]})
        datetime.fromisoformat(response.json["sent_at"])
        req, = self.open_url.call_args.args
        self.assertNotIn("Authorization", req.headers)
        self.assertEqual(req.full_url, f"{NTFY}/example-monitoring")
        self.assertIn(b"test alert", req.data)
        self.assertIsNone(self.status()["last_sent"])
        self.assertEqual(self.post("check").status_code, 200)
        self.response.status = 302
        response = self.post("test")
        self.assertEqual(response.status_code, 502)
        self.assertIn("Check the server settings", response.json["error"])

    def test_database_errors_are_reported_without_upstream_requests(self):
        with patch("reminders.sqlite3.connect", side_effect=sqlite3.OperationalError("fictional db error")):
            self.assertEqual(self.client.get(f"{REMINDERS}/status").status_code, 503)
            self.assertEqual(self.post("check").status_code, 503)
        self.assertIn("Couldn't check House to-dos", self.status()["last_error"])
        self.open_url.assert_not_called()

    def test_owner_only_and_csrf_protected(self):
        guest = self.app.test_client()
        csrf = guest.get("/api/session").json["csrf"]
        self.assertEqual(guest.get(f"{REMINDERS}/status").status_code, 401)
        for endpoint in ("status", "test", "check"):
            self.assertEqual(guest.options(f"{REMINDERS}/{endpoint}").status_code, 401)
        for endpoint in ("test", "check"):
            url = f"{REMINDERS}/{endpoint}"
            self.assertEqual(guest.post(url, json={}, headers={"X-CSRF-Token": csrf}).status_code, 401)
            self.assertEqual(self.client.post(url, json={}).status_code, 403)
        self.assertNotIn(TOPIC, guest.get("/api/guide").get_data(as_text=True))
        self.open_url.assert_not_called()

    def test_background_worker_starts_only_for_enabled_configured_apps(self):
        with patch("reminders.threading.Thread") as thread:
            create_app(self.config)
            create_app({**self.config, "TESTING": False, "NTFY_URL": ""})
            create_app({**self.config, "TESTING": False, "NTFY_REMINDERS_ENABLED": "0"})
            thread.assert_not_called()
            self.add_task("Background reminder", due_date="2031-07-18")
            app = create_app({**self.config, "TESTING": False, "NTFY_REMINDERS_INTERVAL_MINUTES": "12"})
            thread.assert_called_once()
            thread.return_value.start.assert_called_once()
            self.assertTrue(thread.call_args.kwargs["daemon"])
            with patch("reminders.time.sleep", side_effect=lambda _: app.config.update(NTFY_REMINDERS_ENABLED="false")) as sleep:
                thread.call_args.kwargs["target"]()
            sleep.assert_called_once_with(12 * 60)
            self.open_url.assert_called_once()
