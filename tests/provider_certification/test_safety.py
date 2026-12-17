from datetime import datetime, timedelta, timezone
import json
import unittest

from provider_certification.fakes import MARKET, PIN
from provider_certification.safety import (
    BuyBudget, CertificationRefused, Pacer, Redactor, SimWriteAuthorization, refuse_in_ci,
    require_live_off, require_no_live_conflict, require_pinned_agent,
)

NOW = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)


def auth_doc(**changes):
    doc = {"schema_version": "1", "run_id": "run-2026-12-17", "agent_id": PIN, "market_id": MARKET,
           "side": "yes", "buy_amount_sim": "1", "max_buys": 1, "expires_at": "2026-12-18T00:00:00Z",
           "cases": ["SW-KILL-01", "SW-LIFE-01"]}
    doc.update(changes)
    return json.dumps(doc)


class GuardTests(unittest.TestCase):
    def test_authentic_modes_refuse_automation(self):
        for marker in ("CI", "GITHUB_ACTIONS", "BUILDKITE"):
            with self.subTest(marker), self.assertRaises(CertificationRefused) as raised:
                refuse_in_ci({marker: "true"})
            self.assertEqual(raised.exception.code, "AUTHENTIC_MODE_IN_AUTOMATION")
        refuse_in_ci({"HOME": "/x"})

    def test_live_flag_must_be_the_boolean_false(self):
        require_live_off({"sdk_real_trading_enabled": False})
        for doc in ({}, {"sdk_real_trading_enabled": True}, {"sdk_real_trading_enabled": None},
                    {"sdk_real_trading_enabled": 0}, {"sdk_real_trading_enabled": "false"}, [], None):
            with self.subTest(doc=doc), self.assertRaises(CertificationRefused):
                require_live_off(doc)

    def test_account_settings_conflict(self):
        require_no_live_conflict({"trading_paused": True})
        require_no_live_conflict({"sdk_real_trading_enabled": False})
        for doc in ({"sdk_real_trading_enabled": True}, {"sdk_real_trading_enabled": None}, None):
            with self.subTest(doc=doc), self.assertRaises(CertificationRefused):
                require_no_live_conflict(doc)

    def test_pinned_claimed_not_suspended_agent(self):
        require_pinned_agent({"agent_id": PIN, "real_trading_enabled": True}, PIN)
        for doc, code in (({"agent_id": "other", "real_trading_enabled": True}, "AGENT_MISMATCH"),
                          ({"agent_id": PIN, "real_trading_enabled": "yes"}, "AGENT_CONTRACT"),
                          ({"agent_id": PIN, "real_trading_enabled": False, "status": "Suspended"},
                           "AGENT_SUSPENDED")):
            with self.subTest(code=code), self.assertRaises(CertificationRefused) as raised:
                require_pinned_agent(doc, PIN)
            self.assertEqual(raised.exception.code, code)

    def test_redaction(self):
        redact = Redactor(["sk-secret-value-123"])
        out = json.dumps(redact({"note": "Bearer abc.def and sk-secret-value-123",
                                 "api_key": "x", "nested": [{"wallet_address": "0x" + "a" * 40}],
                                 "text": "addr 0x" + "b" * 40, "market_id": MARKET}))
        for secret in ("sk-secret-value-123", "abc.def", "a" * 40, "b" * 40):
            self.assertNotIn(secret, out)
        self.assertIn(MARKET, out)


class AuthorizationTests(unittest.TestCase):
    def test_valid(self):
        auth = SimWriteAuthorization.parse(auth_doc(), now=NOW)
        self.assertEqual((auth.max_buys, auth.cases), (1, ("SW-KILL-01", "SW-LIFE-01")))
        auth.require_valid(pin=PIN, now=NOW)
        with self.assertRaises(CertificationRefused):
            auth.require_valid(pin="someone-else", now=NOW)
        with self.assertRaises(CertificationRefused):
            auth.require_valid(pin=PIN, now=NOW + timedelta(days=2))

    def test_invalid(self):
        cases = {
            "extra_field": dict(live=False), "version": dict(schema_version="2"),
            "market": dict(market_id="not-a-uuid"), "side": dict(side="up"),
            "amount_zero": dict(buy_amount_sim="0"), "amount_over_cap": dict(buy_amount_sim="10.5"),
            "amount_number": dict(buy_amount_sim=1), "buys_over_cap": dict(max_buys=4),
            "buys_bool": dict(max_buys=True), "unknown_case": dict(cases=["SW-LIVE-01"]),
            "read_case": dict(cases=["RO-ISO-01"]), "empty_cases": dict(cases=[]),
            "dup_cases": dict(cases=["SW-LIFE-01", "SW-LIFE-01"]), "expired": dict(expires_at="2026-12-17T11:00:00Z"),
            "bad_time": dict(expires_at="tomorrow"), "run_id": dict(run_id="x"),
        }
        for name, change in cases.items():
            raw = auth_doc(**change) if name != "extra_field" else json.dumps({**json.loads(auth_doc()), **change})
            with self.subTest(name), self.assertRaises(CertificationRefused):
                SimWriteAuthorization.parse(raw, now=NOW)
        with self.assertRaises(CertificationRefused):
            SimWriteAuthorization.parse(b"{", now=NOW)


class BudgetPacerTests(unittest.TestCase):
    def test_budget(self):
        budget = BuyBudget(1)
        budget.consume()
        with self.assertRaises(CertificationRefused):
            budget.consume()
        with self.assertRaises(ValueError):
            BuyBudget(4)

    def test_pacer_keeps_the_cooldown(self):
        now, sleeps = [1000.0], []
        pacer = Pacer(clock=lambda: now[0], sleep=lambda s: (sleeps.append(s), now.__setitem__(0, now[0] + s)))
        pacer.wait()
        now[0] += 10
        pacer.wait()
        self.assertEqual(sleeps, [115.0])
        with self.assertRaises(ValueError):
            Pacer(interval=60)


if __name__ == "__main__":
    unittest.main()
