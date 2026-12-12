from dataclasses import asdict, replace
import unittest
from unittest.mock import patch

from simmer_master.wallet.profiles import ManagedSIMProfile, WalletProfileError
from simmer_master.wallet.scope_review import (classify_wallet_lane, prepare_approval_review,
                                               review_approval_evidence)
from simmer_master.wallet.typed_review import DOMAINS, DOMAIN_FIELDS, review_envelope

AGENT = "agent_" + "1" * 32
OTHER = "agent_" + "2" * 32
REQUEST = "req_" + "3" * 32
PROFILE = ManagedSIMProfile("tenant_" + "4" * 32, "ledger_" + "5" * 32, frozenset({AGENT}))


def fixture(operation="approval"):
    intent = [
        {"kind": "allowance", "asset": "fictional-collateral", "delegate": "fictional-exchange",
         "units": 100, "native_value": 0},
        {"kind": "operator", "asset": "fictional-positions", "delegate": "fictional-exchange",
         "units": 1, "native_value": 0},
    ] if operation == "approval" else {"side": "yes", "price": "0.12", "tick": "0.01", "quantity": 1}
    env = {"domain": dict(zip(DOMAIN_FIELDS, DOMAINS[operation], strict=True)), "operation": operation,
           "owner_ref": AGENT, "request_ref": REQUEST, "issued_at": 1000, "deadline": 1050, "intent": intent}
    typed = (prepare_approval_review(PROFILE, agent=AGENT, request=REQUEST, wallet="managed",
                                     venue="sim", envelope=env, now=1001) if operation == "approval"
             else review_envelope(env, tenant_ref=PROFILE.tenant_ref, expected_owner=AGENT,
                                  expected_request=REQUEST, now=1001))
    return env, [{"review_digest": typed.digest, "index": i, "status": "observed_fixture"}
                 for i in range(typed.effect_count)]


def review(profile=PROFILE, **changes):
    env, receipts = fixture()
    args = dict(agent=AGENT, request=REQUEST, wallet="managed", venue="sim",
                envelope=env, receipts=receipts, now=1001)
    return review_approval_evidence(profile, **(args | changes))


class ScopeReviewTests(unittest.TestCase):
    def test_all_plan_venue_wallet_combinations_never_grant_execution(self):
        for plan in ("free", "pro", "elite"):
            profile = replace(PROFILE, plan_target=plan)
            for venue in ("sim", "polymarket"):
                for wallet in ("managed", "external", "dedicated"):
                    with self.subTest(plan=plan, venue=venue, wallet=wallet):
                        lane = classify_wallet_lane(profile, agent=AGENT, wallet=wallet, venue=venue)
                        expected = (
                            ("FIXTURE_ONLY" if wallet == "managed" else "POLICY_DENIED")
                            if venue == "sim" else
                            ("BLOCKED_PLAN" if wallet == "dedicated" and plan != "elite"
                             else "BLOCKED_AUTHORIZATION")
                        )
                        self.assertEqual(lane.status, expected)
                        self.assertEqual(lane.minimum_documented_plan, "elite" if wallet == "dedicated" else None)
                        self.assertFalse(lane.executable)
                        self.assertEqual(lane.provider_entitlement, "UNVERIFIED")

    def test_compound_evidence_is_redacted_and_binds_ledger_and_calls(self):
        env, receipts = fixture()
        observed = review()
        self.assertEqual(review(receipts=list(reversed(receipts))), observed)
        self.assertEqual(observed.observed_fixture_count, 2)
        self.assertFalse(observed.executable)
        self.assertFalse(observed.provider_verified)
        self.assertEqual(observed.provenance, "local_fixture")
        for value in (AGENT, REQUEST, PROFILE.tenant_ref, PROFILE.ledger_ref, "fictional"):
            self.assertNotIn(value, repr(asdict(observed)))
        other = replace(PROFILE, ledger_ref="ledger_" + "6" * 32)
        with self.assertRaises(WalletProfileError):
            review(other)
        scoped = prepare_approval_review(other, agent=AGENT, request=REQUEST, wallet="managed",
                                         venue="sim", envelope=env, now=1001)
        self.assertNotEqual(scoped.digest, observed.digest)
        self.assertEqual(review(other, receipts=[r | {"review_digest": scoped.digest}
                                                for r in receipts]).digest, scoped.digest)
        env["intent"][0]["units"] = 101
        with self.assertRaises(WalletProfileError):
            review(envelope=env, receipts=receipts)

    def test_rejects_nonfixture_before_envelope_access(self):
        env, receipts = fixture()
        args = dict(agent=AGENT, request=REQUEST, wallet="managed", venue="sim",
                    envelope=env, receipts=receipts, now=1001)
        with patch("simmer_master.wallet.scope_review.review_envelope") as parse:
            for changes in ({"agent": OTHER}, {"venue":"polymarket"}, {"wallet": "external"},
                            {"wallet":"dedicated"}, {"venue":"live"}, {"wallet":False}):
                with self.assertRaises(WalletProfileError):
                    review_approval_evidence(PROFILE, **(args | changes))
            parse.assert_not_called()

    def test_missing_duplicate_wrong_scope_expired_or_order_not_approval(self):
        order, order_receipts = fixture("order")
        _, receipts = fixture()
        wrong = "req_" + "a" * 32
        for changes in ({"request":wrong}, {"now":1050}, {"receipts":receipts[:1]},
                        {"receipts":[receipts[0],receipts[0]]},
                        {"envelope":order,"receipts":order_receipts}):
            with self.subTest(changes=changes), self.assertRaises(WalletProfileError):
                review(**changes)
