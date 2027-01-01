import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app import create_app


TOKEN = "fictional-shortcuts-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
PREFIX = "/api/shortcuts"
ROOM = f"{PREFIX}/rooms/Living%20room/lights"


class ShortcutsTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        device_path = Path(directory.name) / "fixture.json"
        device_path.write_text(json.dumps([
            {"id": "reading-lamp", "name": "Reading lamp", "room": "Living room", "kind": "light"},
            {"id": "floor-lamp", "name": "Floor lamp", "room": "Living room", "kind": "light"},
            {"id": "example-plug", "name": "Example smart plug", "room": "Living room", "kind": "plug"},
            {"id": "thermostat", "name": "Thermostat", "room": "Living room", "kind": "climate"},
            {"id": "hall-lamp", "name": "Hall lamp", "room": "Hall", "kind": "light"},
            {"id": "desk-fan", "name": "Desk fan", "room": "Study", "kind": "fan"},
            {"id": "loft-lamp", "name": "Loft lamp", "room": "Loft / guest nook", "kind": "light"},
        ]), encoding="utf-8")
        self.config = {
            "TESTING": True, "DATA_DIR": directory.name, "DEVICE_CONFIG": device_path,
            "DEMO_MODE": True, "OWNER_PASSWORD": "", "SECRET_KEY": "shortcuts-test-session-key",
            "HA_URL": "", "HA_TOKEN": "",
        }
        with mock.patch.dict("os.environ", API_TOKEN=TOKEN):
            self.app = create_app(self.config)
        self.client = self.app.test_client()

    def login(self):
        csrf = self.client.get("/api/session").json["csrf"]
        reply = self.client.post("/api/login", json={"password": "welcome-home"}, headers={"X-CSRF-Token": csrf})
        self.assertEqual(reply.status_code, 200)
        return {"X-CSRF-Token": reply.json["csrf"]}

    def devices(self):
        return {item["id"]: item for item in self.app.extensions["devices"].list_devices()}

    def test_token_required_on_every_endpoint(self):
        for method, path, body in (
            ("GET", f"{PREFIX}/status", None),
            ("POST", ROOM, {"action": "off"}),
            ("POST", f"{PREFIX}/devices/reading-lamp", {"action": "on"}),
            ("POST", f"{PREFIX}/scenes/away", None),
        ):
            for header in ({}, {"Authorization": "Bearer wrong"}, {"Authorization": f"Basic {TOKEN}"},
                           {"Authorization": "Bearer é"}):
                with self.subTest(path=path, header=header):
                    reply = self.client.open(path, method=method, json=body, headers=header)
                    self.assertEqual(reply.status_code, 401)
                    self.assertEqual(reply.headers["WWW-Authenticate"], "Bearer")
                    self.assertNotIn(TOKEN, reply.get_data(as_text=True))
        self.assertFalse(self.devices()["reading-lamp"]["on"])

    def test_bearer_token_allows_extra_whitespace_but_not_an_empty_credential(self):
        path = f"{PREFIX}/status"
        self.assertEqual(self.client.get(path, headers={"Authorization": f"bEaReR  {TOKEN}  "}).status_code, 200)
        self.assertEqual(self.client.get(path, headers={"Authorization": "Bearer   "}).status_code, 401)

    def test_unset_token_rejects_even_bearer_requests(self):
        with mock.patch.dict("os.environ") as env:
            env.pop("API_TOKEN", None)
            self.app = create_app(self.config)
        self.client = self.app.test_client()
        self.assertEqual(self.client.get(f"{PREFIX}/status", headers=AUTH).status_code, 401)
        self.assertEqual(self.client.post(ROOM, json={"action": "on"}, headers=AUTH).status_code, 401)
        self.login()
        self.assertFalse(self.client.get("/api/devices").json["shortcuts"]["configured"])

    def test_status_and_owner_setup_expose_only_safe_catalog(self):
        status = self.client.get(f"{PREFIX}/status", headers=AUTH)
        self.assertEqual(status.status_code, 200)
        self.assertEqual(status.headers["Cache-Control"], "no-store")
        self.assertNotIn(TOKEN, status.get_data(as_text=True))
        self.assertNotIn("Set-Cookie", status.headers)
        self.assertIn({"name": "Living room", "lights": ["reading-lamp", "floor-lamp"]}, status.json["rooms"])
        self.assertIn({"name": "Study", "lights": []}, status.json["rooms"])
        self.assertIn("reading-lamp", {item["id"] for item in status.json["devices"]})
        self.assertEqual(status.json["scenes"], ["morning", "evening", "away"])
        self.assertEqual(self.client.get("/api/devices", headers=AUTH).status_code, 401)
        self.assertNotIn("shortcuts", self.client.get("/api/session").json)
        self.login()
        owner = self.client.get("/api/devices")
        self.assertEqual(owner.json["shortcuts"], {"configured": True, **status.json})
        self.assertNotIn(TOKEN, owner.get_data(as_text=True))
        self.assertNotIn(TOKEN, self.client.get("/owner").get_data(as_text=True))

    def test_only_bearer_bypasses_csrf_on_shortcuts(self):
        guest_csrf = self.client.get("/api/session").json["csrf"]
        self.assertEqual(self.client.post(ROOM, json={"action": "on"}, headers={"X-CSRF-Token": guest_csrf}).status_code, 401)
        csrf = self.login()
        self.assertEqual(self.client.post(ROOM, json={"action": "on"}, headers=csrf).status_code, 401)
        self.assertEqual(self.client.post(ROOM, json={"action": "on"}, headers=AUTH).status_code, 200)
        path = "/api/devices/reading-lamp"
        self.assertEqual(self.client.patch(path, json={"on": False}, headers=AUTH).status_code, 403)
        self.assertTrue(self.devices()["reading-lamp"]["on"])
        self.assertEqual(self.client.patch(path, json={"on": False}, headers=csrf).status_code, 200)

    def test_room_power_controls_only_its_lights(self):
        for action, on in (("on", True), ("off", False), ("toggle", True), ("toggle", False)):
            with self.subTest(action=action, on=on):
                reply = self.client.post(ROOM, json={"action": action, "brightness": 35}, headers=AUTH)
                self.assertEqual(reply.status_code, 200)
                self.assertEqual(reply.json, {"ok": True, "message": f"Living room lights turned {'on' if on else 'off'}",
                                              "count": 2})
                devices = self.devices()
                for device_id in ("reading-lamp", "floor-lamp"):
                    self.assertEqual(devices[device_id]["on"], on)
                    self.assertEqual(devices[device_id]["brightness"], 35)
                self.assertFalse(devices["hall-lamp"]["on"])
                self.assertTrue(devices["thermostat"]["on"])
                self.assertFalse(devices["example-plug"]["on"])

    def test_mock_plug_power_actions_and_persistence(self):
        device_id = "example-plug"
        path = f"{PREFIX}/devices/{device_id}"
        plug = self.devices()[device_id]
        self.assertEqual(plug, {"id": device_id, "name": "Example smart plug", "room": "Living room",
                                "kind": "plug", "on": False})
        catalog = self.client.get(f"{PREFIX}/status", headers=AUTH).json
        self.assertIn({key: plug[key] for key in ("id", "name", "room", "kind")}, catalog["devices"])
        for action, on in (("toggle", True), ("toggle", False), ("off", False), ("on", True)):
            with self.subTest(action=action):
                reply = self.client.post(path, json={"action": action}, headers=AUTH)
                self.assertEqual(reply.status_code, 200)
                self.assertIs(self.devices()[device_id]["on"], on)
        for settings in ({"brightness": 0}, {"target": 72}, {"speed": "high"}):
            with self.subTest(settings=settings):
                reply = self.client.post(path, json={"action": "off", **settings}, headers=AUTH)
                self.assertEqual(reply.status_code, 400)
        csrf = self.login()
        for changes in ({}, {"on": 0}, {"brightness": 50}, {"speed": "low"}):
            with self.subTest(changes=changes):
                reply = self.client.patch(f"/api/devices/{device_id}", json=changes, headers=csrf)
                self.assertEqual(reply.status_code, 400)
        self.assertTrue(self.devices()[device_id]["on"])
        self.app = create_app(self.config)
        self.assertTrue(self.devices()[device_id]["on"])

    def test_single_device_power_brightness_and_climate_target(self):
        path = f"{PREFIX}/devices/reading-lamp"
        for action, on in (("on", True), ("toggle", False), ("toggle", True), ("off", False)):
            reply = self.client.post(path, json={"action": action, "brightness": 42}, headers=AUTH)
            self.assertEqual(reply.status_code, 200)
            self.assertEqual(reply.json["device_id"], "reading-lamp")
            self.assertEqual(self.devices()["reading-lamp"]["on"], on)
            self.assertEqual(self.devices()["reading-lamp"]["brightness"], 42)
            self.assertFalse(self.devices()["floor-lamp"]["on"])
        reply = self.client.post(path, json={"action": "on", "brightness": 0}, headers=AUTH)
        self.assertEqual(reply.json["message"], "Reading lamp turned off")
        self.assertFalse(self.devices()["reading-lamp"]["on"])
        reply = self.client.post(f"{PREFIX}/devices/thermostat", json={"action": "on", "target": 75}, headers=AUTH)
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(self.devices()["thermostat"]["target"], 75)

    def test_room_with_a_slash_has_a_query_url(self):
        reply = self.client.post(f"{PREFIX}/rooms/lights", query_string={"room": "Loft / guest nook"},
                                 json={"action": "on"}, headers=AUTH)
        self.assertEqual(reply.status_code, 200)
        self.assertTrue(self.devices()["loft-lamp"]["on"])

    def test_scene_trigger_needs_no_body(self):
        reply = self.client.post(f"{PREFIX}/scenes/evening", headers=AUTH)
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(reply.json, {"ok": True, "message": "Evening scene triggered", "scene_id": "evening"})
        self.assertTrue(self.devices()["hall-lamp"]["on"])
        self.assertEqual(self.devices()["hall-lamp"]["brightness"], 45)

    def test_validation_does_not_mutate_devices(self):
        for body in ({}, [], {"action": "blink"}, {"action": []}, {"action": "on", "brightness": True},
                     {"action": "on", "brightness": 101}, {"action": "on", "target": 70}):
            with self.subTest(body=body):
                self.assertEqual(self.client.post(ROOM, json=body, headers=AUTH).status_code, 400)
        self.assertEqual(self.client.post(ROOM, data="not JSON", headers=AUTH).status_code, 415)
        self.assertEqual(self.client.post(ROOM, data="{", content_type="application/json", headers=AUTH).status_code, 400)
        for path in (f"{PREFIX}/rooms/Missing/lights", f"{PREFIX}/rooms/Study/lights", f"{PREFIX}/devices/missing",
                     f"{PREFIX}/scenes/missing"):
            self.assertEqual(self.client.post(path, json={"action": "on"}, headers=AUTH).status_code, 404)
        self.assertFalse(self.devices()["reading-lamp"]["on"])
