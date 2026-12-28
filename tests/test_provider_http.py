"""Shared HTTP rules used by the market reads of every provider."""
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
import unittest
from dataclasses import FrozenInstanceError
from decimal import Decimal

from simmer_master.provider_http import HttpResponse, ProviderError, _json_object, _status_error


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
                             (402, "BLOCKED_PROVIDER_CONTRACT"), (300, "POLICY_DENIED"),
                             (302, "POLICY_DENIED"), (399, "POLICY_DENIED"), (299, "BLOCKED_PROVIDER_CONTRACT"),
                             (400, "BLOCKED_PROVIDER_CONTRACT"),
                             (408, "UPSTREAM_UNAVAILABLE"), (499, "BLOCKED_PROVIDER_CONTRACT"),
                             (500, "UPSTREAM_UNAVAILABLE"), (503, "UPSTREAM_UNAVAILABLE"),
                             (418, "BLOCKED_PROVIDER_CONTRACT")):
            error = _status_error(HttpResponse(status, {}, b"provider text"))
            self.assertEqual((error.code, error.status), (code, status))
            self.assertNotIn("provider text", str(error))
        self.assertIn("Payment", str(_status_error(HttpResponse(402, {}, b""))))
        # A date that would be valid, but longer than any real header.
        self.assertIsNone(self.wait("Wed, 21 Oct 2015 07:28:00 GMT" + " " * 60))


class JsonBody(unittest.TestCase):
    def read(self, body, content="application/json"):
        return _json_object(HttpResponse(200, {"Content-Type": content}, body))

    def test_an_object_keeps_its_exact_numbers(self):
        self.assertEqual(self.read(b'{"a":1.10,"b":2}', "Application/JSON; charset=utf-8"), {"a": Decimal("1.10"), "b": 2})
        self.assertEqual(str(self.read(b'{"a":1.10}')["a"]), "1.10")
        self.assertEqual(self.read(b"{}" + b" " * (2 ** 20 - 2)), {})

    def test_everything_else_is_one_fixed_refusal(self):
        for name, body, content in (
                ("too long", b"{}" + b" " * (2 ** 20 - 1), "application/json"),
                ("other type", b"{}", "text/html"), ("no type", b"{}", ""),
                ("nested", b'{"a":' + b"[" * 200_000 + b"]" * 200_000 + b"}", "application/json"),
                ("exponent", b'{"a":1e999999999999999999999}', "application/json"),
                ("duplicate", b'{"a":1,"a":2}', "application/json"),
                ("inner duplicate", b'{"a":{"b":1,"b":1}}', "application/json"),
                ("not a number", b'{"a":NaN}', "application/json"), ("infinite", b'{"a":-Infinity}', "application/json"),
                ("not text", b"\xff", "application/json"), ("empty", b"", "application/json"),
                ("list", b"[]", "application/json"), ("null", b"null", "application/json")):
            with self.subTest(name):
                with self.assertRaises(ProviderError) as got:
                    self.read(body, content)
                self.assertEqual(got.exception.code, "SCHEMA_MISMATCH")
                self.assertTrue(got.exception.__suppress_context__ or got.exception.__context__ is None)  # no provider text

    def test_a_response_cannot_change_after_it_was_checked(self):
        with self.assertRaises(FrozenInstanceError):
            HttpResponse(200, {}, b"{}").status = 500
