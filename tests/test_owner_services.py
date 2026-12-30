import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app import create_app


SAMPLES = Path(__file__).resolve().parents[1] / "config"


class OwnerServiceTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.house_path = Path(directory.name) / "house.json"
        self.house = json.loads((SAMPLES / "house.example.json").read_text(encoding="utf-8"))
        self.house_path.write_text(json.dumps(self.house), encoding="utf-8")
        self.settings = dict(TESTING=True, DATA_DIR=directory.name, HOUSE_CONFIG=self.house_path,
                             DEVICE_CONFIG=SAMPLES / "devices.example.json")

    def make_clients(self, **env):
        with mock.patch.dict(os.environ, env, clear=True):
            app = create_app(self.settings)
        owner, guest = app.test_client(), app.test_client()
        csrf = owner.get("/api/session").json["csrf"]
        self.assertEqual(owner.post("/api/login", json={"password": "welcome-home"},
                                    headers={"X-CSRF-Token": csrf}).status_code, 200)
        return owner, guest

    def test_configured_links_require_owner_and_never_enter_guest_guide(self):
        custom = {"name": "Example library", "url": "https://books.example.com/", "description": "Read books."}
        self.house_path.write_text(json.dumps(dict(self.house, owner_services=[custom])), encoding="utf-8")
        owner, guest = self.make_clients(NUTRITRACE_PUBLIC_URL=" https://nutrition.example.com ",
                                        WGER_PUBLIC_URL="https://fitness.example.com/workouts",
                                        CRONICLE_PUBLIC_URL="https://jobs.example.com",
                                        MEALIE_PUBLIC_URL="https://meals.example.com",
                                        GUEST_PASSCODE="example guest code")
        self.assertEqual(guest.get("/api/owner/services").status_code, 401)
        self.assertEqual(guest.post("/api/guest/unlock", json={"passcode": "example guest code"}).status_code, 200)
        denied = guest.get("/api/owner/services")
        self.assertEqual(denied.status_code, 401)
        response = owner.get("/api/owner/services")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        services = response.json["services"]
        self.assertEqual([(service["name"], service["url"]) for service in services], [
            ("NutriTrace", "https://nutrition.example.com"),
            ("wger", "https://fitness.example.com/workouts"),
            ("Cronicle", "https://jobs.example.com"),
            ("Mealie", "https://meals.example.com"),
            (custom["name"], custom["url"]),
        ])
        self.assertEqual(services[-1], custom)
        self.assertEqual(services[-2]["description"], "Recipes, meal planning, and grocery lists.")
        for client in (guest, owner):
            for path in ("/api/guide", "/", "/guest", "/guest/card"):
                with self.subTest(path=path, client=client), client.get(path) as guide:
                    self.assertEqual(guide.status_code, 200)
                    self.assertNotIn(b"owner_services", guide.data)
                    for service in services:
                        self.assertNotIn(service["name"].encode(), guide.data)
                        self.assertNotIn(service["url"].encode(), guide.data)

    def test_unconfigured_links_yield_no_cards(self):
        owner, guest = self.make_clients()
        self.assertEqual(owner.get("/api/owner/services").json, {"services": []})
        self.assertEqual(guest.get("/api/owner/services").status_code, 401)

    def test_unconfigured_mealie_does_not_hide_other_cards(self):
        owner, _ = self.make_clients(WGER_PUBLIC_URL="https://fitness.example.com")
        services = owner.get("/api/owner/services").json["services"]
        self.assertEqual([service["name"] for service in services], ["wger"])

    def test_invalid_links_are_skipped_without_breaking_valid_links_or_guide(self):
        owner, guest = self.make_clients(NUTRITRACE_PUBLIC_URL="javascript:alert(1)",
                                        WGER_PUBLIC_URL="https://fitness.example.com",
                                        CRONICLE_PUBLIC_URL="//jobs.example.com")
        custom = [
            None,
            {"name": " ", "url": "https://service.example.com"},
            {"name": "Missing host", "url": "https:///"},
            {"name": "Credentials", "url": "https://user@example.com"},
            {"name": " Example library ", "url": "http://books.example.com"},
        ]
        self.house_path.write_text(json.dumps(dict(self.house, owner_services=custom)), encoding="utf-8")
        services = owner.get("/api/owner/services").json["services"]
        self.assertEqual([service["name"] for service in services], ["wger", "Example library"])
        self.assertEqual(services[-1], {"name": "Example library", "url": "http://books.example.com",
                                        "description": ""})
        self.assertEqual(guest.get("/api/guide").status_code, 200)
