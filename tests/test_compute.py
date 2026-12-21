"""An available CLI never implies an account, acceptable quote or authority to spend."""

import json
import subprocess
import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from exokern_birch.skill.scripts import compute
from portable import invoke

SCRIPT = "birch-robotics-engineer/scripts/compute.py"


def quote():
    return {
        "provider": "runpod",
        "gpu": "example",
        "region": "test-region",
        "currency": "USD",
        "gpu_count": 2,
        "hourly_per_gpu": "1.25",
        "host_per_hour": "0.10",
        "max_minutes": 61,
        "increment_minutes": 15,
        "storage_max": "2.03",
        "transfer_max": "0.30",
        "other_max": "0.50",
        "budget": "6.08",
        "valid_until": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
    }


class Compute(unittest.TestCase):
    def test_no_probe_even_if_installed_or_credentials_present(self):
        with (
            patch.object(compute.shutil, "which", return_value="/opt/tool"),
            patch.object(compute.subprocess, "run", side_effect=AssertionError),
        ):
            for p in ("runpod", "brev", "hf-jobs"):
                self.assertEqual(compute.access(p, False)["status"], "unverified")
        data = invoke(SCRIPT)
        self.assertEqual(data["authority"], "none")
        self.assertFalse(data["job_submitted"])
        self.assertIn("local", data["providers"])

    def test_unavailable_is_different_from_login_and_invalid_session(self):
        with patch.object(compute.shutil, "which", return_value=None):
            self.assertEqual(compute.access("brev", True)["status"], "cli_missing")
        for body, state in (
            ("api key not configured", "login_required"),
            ("Not logged in", "login_required"),
            ("401 unauthorized", "permission_unverified"),
            ("network timeout", "unverified"),
        ):
            self.assertEqual(self.mock("runpod", body, 1)["status"], state)

    def mock(self, provider, body, code=0):
        r = subprocess.CompletedProcess(["mock"], code, body, "sensitive-token")
        with (
            patch.object(compute.shutil, "which", return_value="/opt/provider"),
            patch.object(compute.subprocess, "run", return_value=r) as run,
        ):
            state = compute.access(provider, True)
            self.assertNotIn("sensitive", json.dumps(state))
            self.assertIn(run.call_args.args[0][1], ("auth", "ls", "user"))
            self.assertIs(run.call_args.kwargs["stdin"], subprocess.DEVNULL)
            return state

    def test_identity_result_is_redacted_and_never_proves_quota(self):
        for k, body in (
            ("runpod", '{"id":"sensitive-user","clientBalance":987}'),
            ("brev", "[]"),
            ("hf-jobs", '{"name":"sensitive-user","type":"user"}'),
        ):
            r = self.mock(k, body)
            self.assertEqual(r["status"], "read_access")
            self.assertEqual(r["quota"], "unverified")
            self.assertNotIn("987", json.dumps(r))
            self.assertEqual(self.mock(k, '{"error":"sensitive"}')["status"], "unverified")

    def test_read_access_never_means_a_job_can_start(self):
        data = invoke(SCRIPT, quote(), options=("--quote",))
        self.assertEqual(data["quote"]["estimate"], "6.08")
        self.assertEqual(data["quote"]["billed_minutes"], 75)
        self.assertEqual(data["quote"]["status"], "within_estimate")
        self.assertEqual(data["authority"], "none")
        self.assertIn("shutdown", data["required"])
        self.assertIn("transfer_approval", data["required"])
        self.assertFalse(data["job_submitted"])

    def test_round_up_overspend_and_expired_or_incomplete_quote(self):
        q = quote()
        q.update(budget="6.08", other_max="0.501")
        r = compute.estimate(q)
        self.assertEqual(r["estimate"], "6.09")
        self.assertEqual(r["status"], "over_budget")
        q["valid_until"] = "2000-01-01T00:00:00Z"
        self.assertEqual(compute.estimate(q)["status"], "expired")
        del q["storage_max"]
        self.assertEqual(compute.estimate(q)["status"], "incomplete")

    def test_reject_unsafe_costs_and_invalid_quote_units(self):
        for key, value in (
            ("budget", "NaN"),
            ("hourly_per_gpu", "-1.0"),
            ("gpu_count", True),
            ("max_minutes", 0),
            ("currency", "US D"),
            ("transfer_max", 0.0),
            ("valid_until", "2022-01-01"),
        ):
            q = quote()
            q[key] = value
            with self.subTest(k=key), self.assertRaises(ValueError):
                compute.estimate(q)

    def test_no_implicit_approval_even_with_manually_set_flag(self):
        self.assertEqual(
            invoke(
                SCRIPT, dict(quote(), approved=True), options=("--quote",), check=False
            ).returncode,
            2,
        )
