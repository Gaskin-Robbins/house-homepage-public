import runpy
import subprocess
import unittest
from pathlib import Path
from unittest import mock


guard = runpy.run_path(str(Path(__file__).resolve().parents[1] / ".github" / "check_privacy.py"))


class PrivacyTests(unittest.TestCase):
    def test_new_branch_only_excludes_default_branch(self):
        select = guard["scan_range"]
        with mock.patch.dict(select.__globals__, git=mock.Mock()) as namespace:
            self.assertEqual(select("0" * 40, "main"), "refs/remotes/origin/main..HEAD")
            namespace["git"].assert_not_called()

    def test_missing_previous_tip_falls_back_but_known_tip_is_used(self):
        select = guard["scan_range"]
        missing = subprocess.CalledProcessError(1, "git rev-parse")
        with mock.patch.dict(select.__globals__, git=mock.Mock(side_effect=missing)):
            self.assertEqual(select("missing-tip", "main"), "refs/remotes/origin/main..HEAD")
        with mock.patch.dict(select.__globals__, git=mock.Mock(return_value="known-oid")):
            self.assertEqual(select("known-tip", "main"), "known-oid..HEAD")

    def test_only_example_configs_can_be_tracked(self):
        for path in ("config/house.json", "config/devices.json", ".env", "deploy/.env.prod", "config/override.yml"):
            with self.subTest(path=path):
                self.assertTrue(guard["private_config"](path))
        for path in ("config/house.example.json", "config/devices.example.json", ".env.example"):
            with self.subTest(path=path):
                self.assertFalse(guard["private_config"](path))

    def test_personal_details_and_private_endpoints_are_flagged(self):
        for value, expected in (
            ("owner" + "@mail.invalid", "non-placeholder email"),
            ("(202) " + "867-5309", "potential personal phone number"),
            ("home-node.example" + ".ts" + ".net", "potential private hostname"),
            ("http://100.64." + "12.34:8765", "private network IP"),
            ("fd00:" + ":1", "private network IP"),
            ("123 Example " + "St", "potential street address"),
        ):
            with self.subTest(category=expected):
                self.assertIn(expected, guard["privacy_findings"](value))

    def test_examples_and_localhost_are_allowed(self):
        for value in ("host@example.com", "123+demo@users.noreply.github.com",
                      "+1 (202) 555-0148", "house.home.arpa", "127.0.0.1", "0.0.0.0", "123 Example Street"):
            with self.subTest(value=value):
                self.assertEqual(list(guard["privacy_findings"](value)), [])

    def test_period_after_private_ipv4_is_sentence_punctuation(self):
        address = "192.168." + "1.5"
        self.assertIn("private network IP", guard["privacy_findings"](f"Endpoint: {address}."))
        for value in (f"{address}.2", f"8.{address}"):
            with self.subTest(value=value):
                self.assertEqual(list(guard["privacy_findings"](value)), [])
