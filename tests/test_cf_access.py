import io
import json
import tempfile
import time
import unittest
from unittest import mock
from urllib.error import URLError

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from app import create_app


ISSUER = "https://access.example.com"
AUDIENCE = "example-access-audience"
EMAIL = "owner@example.com"
OTHER_OWNER = "co-owner@example.com"
PASSWORD = "fictional-owner-password"
HEADER = "Cf-Access-Jwt-Assertion"


class CloudflareAccessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cls.rotated_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.config = {
            "TESTING": True, "DATA_DIR": directory.name, "DEMO_MODE": False, "OWNER_PASSWORD": "",
            "SECRET_KEY": "fictional-secret-for-local-test-sessions", "API_TOKEN": "fictional-shortcuts-bearer",
            "CF_ACCESS_TEAM_DOMAIN": f"{ISSUER}/", "CF_ACCESS_AUD": AUDIENCE,
            "CF_ACCESS_OWNER_EMAILS": f"  OWNER@example.com , , {OTHER_OWNER} ",
            "GUEST_PASSCODE": "fictional-guest-passcode", "HA_URL": "", "HA_TOKEN": "",
        }
        self.client = create_app(self.config).test_client()
        patcher = mock.patch("jwt.jwks_client.urllib.request.build_opener")
        opener = patcher.start()
        self.addCleanup(patcher.stop)
        self.fetch = opener.return_value.open
        self.jwks = self.key_set(self.key, "key-one")
        self.fetch.side_effect = self.fetch_jwks

    @staticmethod
    def key_set(key, kid):
        jwk = jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
        return {"keys": [{**jwk, "kid": kid, "use": "sig", "alg": "RS256"}]}

    def fetch_jwks(self, request, timeout):
        self.assertEqual(request.full_url, f"{ISSUER}/cdn-cgi/access/certs")
        self.assertEqual(timeout, 3)
        return io.BytesIO(json.dumps(self.jwks).encode())

    def assertion(self, key=None, kid="key-one", omit=(), **claims):
        now = int(time.time())
        payload = {"iss": ISSUER, "aud": [AUDIENCE, "another-example-audience"], "email": EMAIL,
                   "iat": now, "nbf": now, "exp": now + 300, **claims}
        for name in omit:
            del payload[name]
        return jwt.encode(payload, key or self.key, algorithm="RS256", headers={"kid": kid})

    def assert_guest(self, headers=None):
        session = self.client.get("/api/session", headers=headers).json
        self.assertEqual(session["role"], "guest")
        self.assertIsNone(session["auth_method"])
        self.assertIsNone(session["owner_email"])
        headers = {**(headers or {}), "X-CSRF-Token": session["csrf"]}
        self.assertEqual(self.client.get("/api/devices", headers=headers).status_code, 401)
        self.assertEqual(self.client.patch("/api/maintenance/filter", json={"done": True}, headers=headers).status_code, 401)

    def test_allowlisted_jwt_is_request_scoped_and_csrf_is_bound_to_verified_owner(self):
        guest_csrf = self.client.get("/api/session").json["csrf"]
        owner = {HEADER: self.assertion(email="  Owner@Example.com  ")}
        signed_in = self.client.get("/api/session", headers=owner).json
        self.assertEqual(signed_in["role"], "owner")
        self.assertEqual(signed_in["auth_method"], "cloudflare_access")
        self.assertEqual(signed_in["owner_email"], EMAIL)
        self.assertFalse(signed_in["password_login"])
        self.assertEqual(self.client.get("/api/guide", headers=owner).status_code, 200)
        self.assertEqual(self.client.get("/api/devices", headers=owner).status_code, 200)

        def change(headers):
            return self.client.patch("/api/maintenance/filter", json={"done": True}, headers=headers)

        csrf = signed_in["csrf"]
        for headers in (owner, {**owner, "X-CSRF-Token": guest_csrf},
                        {HEADER: self.assertion(email=OTHER_OWNER), "X-CSRF-Token": csrf}):
            self.assertEqual(change(headers).status_code, 403)
        self.assertEqual(change({**owner, "X-CSRF-Token": csrf}).status_code, 200)
        self.assert_guest()
        self.assertEqual(self.client.post("/api/logout", json={}, headers={**owner, "X-CSRF-Token": csrf}).status_code, 200)
        self.assertEqual(change({**owner, "X-CSRF-Token": csrf}).status_code, 403)

    def test_cookie_is_used_only_when_the_assertion_header_is_absent(self):
        self.client.set_cookie("CF_Authorization", self.assertion())
        result = self.client.get("/api/session").json
        self.assertEqual(result["auth_method"], "cloudflare_access")
        self.assertEqual(result["owner_email"], EMAIL)
        self.assert_guest({HEADER: "invalid"})

    def test_rejects_wrong_or_missing_claims(self):
        now = int(time.time())
        for label, claims in {
            "wrong audience": {"aud": ["other"]},
            "wrong issuer": {"iss": "https://another.example.com"},
            "expired": {"exp": now - 120},
            "future nbf": {"nbf": now + 120},
            "future iat": {"iat": now + 120},
            "disallowed email": {"email": "guest@example.com"},
            "non-string email": {"email": [EMAIL]},
            "missing exp": {"omit": ("exp",)},
            "missing email": {"omit": ("email",)},
        }.items():
            with self.subTest(label=label):
                self.assert_guest({HEADER: self.assertion(**claims), "Cf-Access-Authenticated-User-Email": EMAIL})

    def test_accepts_small_clock_skew(self):
        now = int(time.time())
        result = self.client.get("/api/session", headers={HEADER: self.assertion(iat=now + 5, nbf=now + 5)})
        self.assertEqual(result.json["role"], "owner")

    def test_guest_cookie_and_forged_email_do_not_grant_owner_access(self):
        unlock = self.client.post("/api/guest/unlock", json={"passcode": self.config["GUEST_PASSCODE"]})
        self.assertEqual(unlock.status_code, 200)
        self.assertEqual(self.client.get("/api/guide").status_code, 200)
        self.assert_guest({"Cf-Access-Authenticated-User-Email": EMAIL})
        self.fetch.assert_not_called()

    def test_rejects_tampered_signature_and_unsigned_token(self):
        body, signature = self.assertion().rsplit(".", 1)
        other = "A" if signature[0] != "A" else "B"
        self.assert_guest({HEADER: f"{body}.{other}{signature[1:]}"})
        unsigned = jwt.encode({"email": EMAIL}, "", algorithm="none", headers={"kid": "key-one"})
        self.assert_guest({HEADER: unsigned})
        self.assertEqual(self.fetch.call_count, 1)

    def test_jwks_cache_expires_and_rotated_kid_refreshes_after_cooldown(self):
        valid = {HEADER: self.assertion()}
        with mock.patch("jwt.jwk_set_cache.time.monotonic", return_value=100) as clock:
            for _ in range(2):
                self.assertEqual(self.client.get("/api/devices", headers=valid).status_code, 200)
            self.assertEqual(self.fetch.call_count, 1)
            clock.return_value += 301
            self.assertEqual(self.client.get("/api/devices", headers=valid).status_code, 200)
            self.assertEqual(self.fetch.call_count, 2)
            self.jwks = self.key_set(self.rotated_key, "key-two")
            rotated = {HEADER: self.assertion(key=self.rotated_key, kid="key-two")}
            clock.return_value += 29
            self.assertEqual(self.client.get("/api/devices", headers=rotated).status_code, 401)
            for kid in ("unknown-one", "unknown-two"):
                unknown = {HEADER: self.assertion(kid=kid)}
                self.assertEqual(self.client.get("/api/devices", headers=unknown).status_code, 401)
            self.assertEqual(self.fetch.call_count, 2)
            clock.return_value += 1
            for _ in range(2):
                self.assertEqual(self.client.get("/api/devices", headers=rotated).status_code, 200)
            self.assertEqual(self.fetch.call_count, 3)
            self.assertEqual(self.client.get("/api/devices", headers=valid).status_code, 401)
            self.assertEqual(self.fetch.call_count, 3)

    def test_unavailable_or_invalid_jwks_fails_closed(self):
        self.fetch.side_effect = URLError("JWKS unavailable")
        self.assert_guest({HEADER: self.assertion()})
        self.fetch.side_effect = self.fetch_jwks
        self.jwks = {"keys": []}
        self.assert_guest({HEADER: self.assertion()})

    def test_missing_access_settings_do_not_authorize_even_a_valid_token(self):
        for setting, value in (("CF_ACCESS_TEAM_DOMAIN", ""), ("CF_ACCESS_AUD", ""), ("CF_ACCESS_OWNER_EMAILS", " , ")):
            with self.subTest(setting=setting):
                self.client = create_app({**self.config, "OWNER_PASSWORD": PASSWORD, setting: value}).test_client()
                self.assert_guest({HEADER: self.assertion()})
        self.fetch.assert_not_called()

    def test_optional_local_password_fallback_and_logout(self):
        csrf = self.client.get("/api/session").json["csrf"]
        self.assertEqual(self.client.post("/api/login", json={"password": PASSWORD},
                                          headers={"X-CSRF-Token": csrf}).status_code, 401)

        self.client = create_app({**self.config, "OWNER_PASSWORD": PASSWORD}).test_client()
        session = self.client.get("/api/session").json
        self.assertTrue(session["password_login"])
        result = self.client.post("/api/login", json={"password": PASSWORD}, headers={"X-CSRF-Token": session["csrf"]})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json["auth_method"], "password")
        self.assertIsNone(result.json["owner_email"])
        self.assertEqual(self.client.get("/api/session").json["auth_method"], "password")
        self.assertEqual(self.client.get("/api/devices").status_code, 200)
        self.assertEqual(self.client.post("/api/logout", json={}, headers={"X-CSRF-Token": result.json["csrf"]}).status_code, 200)
        self.assert_guest()

    def test_shortcuts_bearer_auth_is_separate(self):
        path = "/api/shortcuts/status"
        valid = {HEADER: self.assertion()}
        self.assertEqual(self.client.get(path, headers=valid).status_code, 401)
        bearer = {"Authorization": f"Bearer {self.config['API_TOKEN']}"}
        self.assertEqual(self.client.get(path, headers=bearer).status_code, 200)
        self.assertEqual(self.client.get("/api/devices", headers=bearer).status_code, 401)
        self.fetch.assert_not_called()

    def test_access_owner_bypasses_invite_gate_and_manages_invites(self):
        app = create_app({**self.config, "GUEST_ACCESS_MODE": "invite", "GUEST_PASSCODE": ""})
        client = app.test_client()
        path = "/api/guest/invites"
        valid = {HEADER: self.assertion()}
        self.assertEqual(client.get("/api/guide").status_code, 401)
        self.assertEqual(client.get("/api/guide", headers=valid).status_code, 200)
        session = client.get("/api/session", headers=valid).json
        self.assertTrue(session["guest_gate"])
        self.assertEqual(session["auth_method"], "cloudflare_access")
        owner = {**valid, "X-CSRF-Token": session["csrf"]}
        self.assertEqual(client.post(path, json={"label": "Fictional guests"}, headers=valid).status_code, 403)
        invite = client.post(path, json={"label": "Fictional guests"}, headers=owner)
        self.assertEqual(invite.status_code, 201)
        item = f"{path}/{invite.json['id']}"
        self.assertEqual(client.get(path, headers=valid).json["invites"][0]["id"], invite.json["id"])
        self.assertEqual(client.post("/api/guest/unlock", json={"code": invite.json["code"]}).status_code, 200)
        self.assertEqual(client.get("/api/guide").status_code, 200)
        for method, url in (("GET", path), ("POST", path), ("POST", f"{item}/revoke"), ("DELETE", item)):
            self.assertEqual(client.open(url, method=method, json={}).status_code, 401)
        self.assertEqual(client.post(f"{item}/revoke", headers=valid).status_code, 403)
        self.assertEqual(client.post(f"{item}/revoke", headers=owner).status_code, 200)
        self.assertEqual(client.get("/api/guide").status_code, 401)
        self.assertEqual(client.delete(item, headers=valid).status_code, 403)
        self.assertEqual(client.delete(item, headers=owner).status_code, 200)
        self.assertEqual(client.get(path, headers=valid).json["invites"], [])
