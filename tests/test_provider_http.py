"""Shared HTTP rules used by the market reads of every provider."""
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
import unittest

from simmer_master.provider_http import HttpResponse, _status_error


class StatusErrors(unittest.TestCase):
    def wait(self, value):
        error = _status_error(HttpResponse(429, {"Retry-After": value}, b""))
        self.assertEqual((error.code, error.status), ("RATE_LIMITED", 429))
        return error.retry_after_ms

    def test_a_rate_limit_keeps_the_wait_in_both_standard_forms(self):
        self.assertEqual(self.wait("7"), 7000)
        later = datetime.now(timezone.utc) + timedelta(seconds=90)
        self.assertTrue(85_000 <= self.wait(format_datetime(later, usegmt=True)) <= 90_000)
        self.assertEqual(self.wait("Wed, 21 Oct 2015 07:28:00 GMT"), 0)
        for unusable in ("", "soon", "-1", "9" * 11, "x" * 81, "Wed, 21 Oct 2015 07:28:00"):
            self.assertIsNone(self.wait(unusable), unusable)

    def test_every_other_status_is_a_fixed_refusal(self):
        for status, code in ((401, "BLOCKED_AUTHORIZATION"), (403, "BLOCKED_AUTHORIZATION"),
                             (402, "BLOCKED_PROVIDER_CONTRACT"), (302, "POLICY_DENIED"),
                             (408, "UPSTREAM_UNAVAILABLE"), (503, "UPSTREAM_UNAVAILABLE"),
                             (418, "BLOCKED_PROVIDER_CONTRACT")):
            error = _status_error(HttpResponse(status, {}, b"provider text"))
            self.assertEqual((error.code, error.status), (code, status))
            self.assertNotIn("provider text", str(error))
