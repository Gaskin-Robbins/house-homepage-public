import io
import json
import tempfile
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from app import create_app


PATH = "/api/monitoring/status"
HEALTH = "https://checks-backend.example.com"
HEALTH_PUBLIC = "https://checks.example.com"
NTFY = "https://notify-backend.example.com"
NTFY_PUBLIC = "https://notify.example.com"
TOPIC = "example-alerts"
KEY = "fictional-read-only-key"
TOKEN = "fictional-read-only-token"


def json_body(data):
    return io.BytesIO(json.dumps(data).encode())


def ndjson_body(*items):
    return io.BytesIO("\n".join(json.dumps(item) for item in items).encode())


class MonitoringTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.config = {
            "TESTING": True, "DATA_DIR": directory.name, "DEMO_MODE": True,
            "OWNER_PASSWORD": "", "GUEST_ACCESS_MODE": "", "GUEST_PASSCODE": "",
            "CF_ACCESS_TEAM_DOMAIN": "", "CF_ACCESS_AUD": "", "CF_ACCESS_OWNER_EMAILS": "",
            "HEALTHCHECKS_URL": "", "HEALTHCHECKS_PUBLIC_URL": "", "HEALTHCHECKS_API_KEY": "",
            "NTFY_URL": "", "NTFY_TOPIC": "", "NTFY_PUBLIC_URL": "", "NTFY_TOKEN": "",
        }
        self.app = create_app(self.config)
        self.client = self.app.test_client()
        patcher = patch("monitoring.build_opener")
        opener = patcher.start()
        self.addCleanup(patcher.stop)
        self.open_url = opener.return_value.open

    def login(self):
        csrf = self.client.get("/api/session").json["csrf"]
        result = self.client.post("/api/login", json={"password": "welcome-home"}, headers={"X-CSRF-Token": csrf})
        self.assertEqual(result.status_code, 200)
        return result.json["csrf"]

    def configure(self):
        self.app.config.update(HEALTHCHECKS_URL=f"{HEALTH}/", HEALTHCHECKS_PUBLIC_URL=HEALTH_PUBLIC,
                               HEALTHCHECKS_API_KEY=KEY, NTFY_URL=f"{NTFY}/", NTFY_TOPIC=TOPIC,
                               NTFY_PUBLIC_URL=NTFY_PUBLIC, NTFY_TOKEN=TOKEN)

    def test_local_owner_only_and_never_in_guide(self):
        self.configure()
        for method in ("GET", "HEAD", "OPTIONS"):
            self.assertEqual(self.client.open(PATH, method=method).status_code, 401)
        self.assertEqual(self.client.get("/api/session").json["role"], "guest")
        csrf = self.login()
        self.assertEqual(self.client.options(PATH).status_code, 204)
        self.assertEqual(self.client.post(PATH, json={}, headers={"X-CSRF-Token": csrf}).status_code, 405)
        for guide_client in (self.app.test_client(), self.client):
            guide = guide_client.get("/api/guide")
            self.assertEqual(guide.status_code, 200)
            for private in ("monitoring", "healthchecks", "ntfy", TOPIC, HEALTH_PUBLIC, NTFY_PUBLIC):
                self.assertNotIn(private, guide.get_data(as_text=True))
        self.open_url.assert_not_called()
        self.open_url.side_effect = [json_body({"checks": []}), ndjson_body()]
        result = self.client.get(PATH)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.headers["Cache-Control"], "no-store")
        self.client.post("/api/logout", json={}, headers={"X-CSRF-Token": csrf})
        self.assertEqual(self.client.get(PATH).status_code, 401)
        self.assertEqual(self.open_url.call_count, 2)

    def test_unlocked_guest_is_not_an_owner(self):
        app = create_app({**self.config, "GUEST_PASSCODE": "fictional-guest-passcode", "HEALTHCHECKS_URL": HEALTH,
                          "HEALTHCHECKS_API_KEY": KEY})
        client = app.test_client()
        self.assertEqual(client.get(PATH).status_code, 401)
        self.assertEqual(client.post("/api/guest/unlock", json={"passcode": "fictional-guest-passcode"}).status_code, 200)
        self.assertEqual(client.get("/api/guide").status_code, 200)
        self.assertEqual(client.get(PATH).status_code, 401)
        self.open_url.assert_not_called()

    def test_verified_cloudflare_owner_only(self):
        issuer = "https://access.example.com"
        audience = "fictional-audience"
        email = "owner@example.com"
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        jwk = jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
        app = create_app({**self.config, "CF_ACCESS_TEAM_DOMAIN": issuer, "CF_ACCESS_AUD": audience,
                          "CF_ACCESS_OWNER_EMAILS": email, "HEALTHCHECKS_PUBLIC_URL": HEALTH_PUBLIC})
        client = app.test_client()
        now = int(time.time())

        def assertion(identity):
            return jwt.encode({"iss": issuer, "aud": audience, "email": identity, "iat": now, "nbf": now,
                               "exp": now + 60}, key, algorithm="RS256", headers={"kid": "example-key"})

        with patch("jwt.jwks_client.urllib.request.build_opener") as jwks:
            jwks.return_value.open.return_value = json_body({"keys": [{**jwk, "kid": "example-key"}]})
            self.assertEqual(client.get(PATH, headers={"Cf-Access-Authenticated-User-Email": email}).status_code, 401)
            self.assertEqual(client.get(PATH, headers={"Cf-Access-Jwt-Assertion": assertion("guest@example.com")})
                             .status_code, 401)
            result = client.get(PATH, headers={"Cf-Access-Jwt-Assertion": assertion(email)})
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.json["healthchecks"]["public_url"], HEALTH_PUBLIC)
            self.assertEqual(client.get(PATH).status_code, 401)
        self.open_url.assert_not_called()

    def test_unconfigured_and_link_only(self):
        self.login()
        self.app.config.update(HEALTHCHECKS_API_KEY=KEY, NTFY_TOPIC=TOPIC, NTFY_TOKEN=TOKEN)
        result = self.client.get(PATH).json
        for service in result.values():
            self.assertEqual((service["configured"], service["api_configured"], service["status"], service["public_url"]),
                             (False, False, "unconfigured", ""))
        self.app.config.update(HEALTHCHECKS_API_KEY="", HEALTHCHECKS_URL=HEALTH,
                               NTFY_TOPIC="", NTFY_PUBLIC_URL=NTFY_PUBLIC)
        result = self.client.get(PATH).json
        self.assertEqual(result["healthchecks"], {"configured": True, "api_configured": False, "status": "link_only",
                                                  "public_url": HEALTH, "summary": None, "checks": []})
        self.assertEqual(result["ntfy"], {"configured": True, "api_configured": False, "status": "link_only",
                                          "public_url": NTFY_PUBLIC, "topic": "", "alerts": []})
        self.app.config.update(HEALTHCHECKS_URL="", HEALTHCHECKS_PUBLIC_URL=HEALTH_PUBLIC,
                               NTFY_URL=NTFY, NTFY_PUBLIC_URL="")
        result = self.client.get(PATH).json
        for name, url in (("healthchecks", HEALTH_PUBLIC), ("ntfy", NTFY)):
            self.assertEqual((result[name]["status"], result[name]["public_url"]), ("link_only", url))
        self.open_url.assert_not_called()

    def test_normalized_checks_and_newest_alerts_with_upstream_credentials(self):
        self.login()
        self.configure()
        check = {"name": "Example backup", "status": "up", "last_ping": "2026-01-01T00:00:00Z", "next_ping": None,
                 "tags": "example  backup", "n_pings": 7, "ping_url": f"{HEALTH}/private-ping"}
        alerts = [{"event": "message", "id": f"example-{i}", "time": i, "title": "Example task", "message": "Done",
                   "priority": 4, "tags": ["example", 1], "topic": TOPIC, "click": NTFY} for i in range(1, 13)]
        self.open_url.side_effect = [
            json_body({"checks": [check, {"status": "down"}, {"status": "grace"}, {"status": "paused"},
                                  {"status": "new"}, {"status": "invalid"}, None]}),
            ndjson_body({"event": "open", "time": 100}, *alerts, {"event": "keepalive", "time": 101}),
        ]
        response = self.client.get(PATH, headers={"Authorization": "Bearer inbound-only"})
        health, ntfy = (response.json[key] for key in ("healthchecks", "ntfy"))
        self.assertEqual(health["status"], "connected")
        self.assertEqual(health["summary"], {"up": 1, "down": 1, "grace": 1, "paused": 1, "total": 5})
        self.assertEqual(health["checks"][0], {k: v for k, v in check.items() if k not in {"tags", "ping_url"}}
                         | {"tags": ["example", "backup"]})
        self.assertEqual(health["checks"][-1], {"name": "Unnamed check", "status": "new", "last_ping": None,
                                              "next_ping": None, "tags": [], "n_pings": 0})
        self.assertEqual(health["public_url"], HEALTH_PUBLIC)
        self.assertEqual((ntfy["status"], ntfy["public_url"], ntfy["topic"]), ("connected", NTFY_PUBLIC, TOPIC))
        self.assertEqual([item["time"] for item in ntfy["alerts"]], list(range(12, 2, -1)))
        self.assertEqual(ntfy["alerts"][0], {"id": "example-12", "time": 12, "title": "Example task", "message": "Done",
                                           "priority": 4, "tags": ["example"]})
        for call, url, header, value in zip(self.open_url.call_args_list,
                                            (f"{HEALTH}/api/v3/checks/", f"{NTFY}/{TOPIC}/json?poll=1&since=72h"),
                                            ("X-api-key", "Authorization"), (KEY, f"Bearer {TOKEN}"), strict=True):
            req, = call.args
            self.assertEqual((req.get_method(), req.full_url, dict(req.header_items())),
                             ("GET", url, {header: value}))
            self.assertEqual(call.kwargs, {"timeout": 3})
        self.assertNotIn(KEY, response.get_data(as_text=True))
        self.assertNotIn(TOKEN, response.get_data(as_text=True))

    def test_empty_topic_and_missing_optional_token(self):
        self.login()
        self.app.config.update(NTFY_URL=NTFY, NTFY_TOPIC=TOPIC)
        self.open_url.return_value = ndjson_body({"event": "open"}, {"event": "keepalive"})
        ntfy = self.client.get(PATH).json["ntfy"]
        self.assertEqual((ntfy["status"], ntfy["public_url"], ntfy["alerts"]), ("connected", NTFY, []))
        self.assertEqual(self.open_url.call_args.args[0].header_items(), [])

    def test_errors_degrade_independently_and_cache_until_expiry(self):
        self.login()
        self.configure()
        self.open_url.side_effect = [TimeoutError(KEY), io.BytesIO(b'not json\n{"event":"message","time":2}\n'),
                                     json_body({"checks": []}), HTTPError(NTFY, 503, TOKEN, {}, None)]
        with patch("monitoring.monotonic", return_value=10) as clock:
            result = self.client.get(PATH)
            self.assertEqual(result.status_code, 200)
            self.assertEqual((result.json["healthchecks"]["status"], result.json["ntfy"]["status"]),
                             ("unreachable", "connected"))
            self.assertEqual(result.json["ntfy"]["alerts"], [{"id": "", "time": 2, "title": "", "message": "",
                                                             "priority": 3, "tags": []}])
            clock.return_value = 39.9
            self.assertEqual(self.client.get(PATH).json, result.json)
            self.assertEqual(self.open_url.call_count, 2)
            clock.return_value = 40
            result = self.client.get(PATH)
            self.assertEqual(result.status_code, 200)
            self.assertEqual((result.json["healthchecks"]["status"], result.json["ntfy"]["status"]),
                             ("connected", "unreachable"))
            self.assertEqual(self.open_url.call_count, 4)

    def test_invalid_responses_and_configuration(self):
        self.login()
        self.configure()
        self.open_url.side_effect = [json_body({"checks": None}), io.BytesIO(b"<html>bad gateway</html>")]
        result = self.client.get(PATH).json
        self.assertEqual([service["status"] for service in result.values()], ["unreachable", "unreachable"])
        self.app.config.update(HEALTHCHECKS_URL=f"{HEALTH}?bad=1", HEALTHCHECKS_PUBLIC_URL="javascript:alert(1)",
                               NTFY_TOPIC="../private")
        result = self.client.get(PATH).json
        self.assertEqual([service["status"] for service in result.values()], ["unreachable", "unreachable"])
        self.assertEqual(result["healthchecks"]["public_url"], "")
        self.assertEqual(self.open_url.call_count, 2)
