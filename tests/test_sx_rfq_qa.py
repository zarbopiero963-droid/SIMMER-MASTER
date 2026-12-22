import asyncio
from dataclasses import replace
import os
from pathlib import Path
import sys
import unittest

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.server.stdio import stdio_server

from simmer_master.multiprovider.core import Environment, Profile
from simmer_master.multiprovider.ledger import Account
from simmer_master.multiprovider.sx_rfq_qa import Binding, CHANNEL, QA, build_qa_server
from simmer_master.multiprovider.sx_safe import TORONTO_CHAIN_ID
from simmer_master.multiprovider.sx_v3_read import TORONTO

PARENT = "0x" + "1" * 64
OTHER = "0x" + "2" * 64
LEGS = [{"marketHash": "0x" + "3" * 64, "bettingOutcomeOne": True},
        {"marketHash": "0x" + "4" * 64, "bettingOutcomeOne": False}]
TOKEN = "0x" + "5" * 40
ACCOUNT = Account(QA, "fixture-account", "fixture-portfolio", "USDC")


def fixture(role="maker", **changes):
    kwargs = {
        "profile": QA, "reference_profile": TORONTO, "chain_id": TORONTO_CHAIN_ID,
        "account": ACCOUNT, "role": role, "scopes": frozenset({"rfq_qa_" + role}),
        "channel": CHANNEL,
        "feed": {"marketHash": PARENT, "baseToken": TOKEN, "legs": LEGS,
                 "requestorId": "pseudonym-1"},
        "snapshot": {"account": ACCOUNT, "chain_id": TORONTO_CHAIN_ID,
                     "parent": PARENT, "token": TOKEN, "legs": LEGS,
                     "observed": 100, "expires": 110, "quote_count": 0},
        "clock": 101, "fresh_since": 99, "fee_account": ACCOUNT,
        "fees": {"makerParlayPayoutFee": "0.017", "takerParlayPayoutFee": None},
    }
    kwargs.update(changes)
    return Binding.from_fixture(**kwargs)


def inspect(bound, parent=PARENT):
    registry = bound.registry()
    name = next(iter(registry.dispatch))
    result = registry.dispatch[name](market_hash=parent)
    assert registry.accepts(name, "outputSchema", result)
    return result


class SXRFQTests(unittest.TestCase):
    def test_isolated_maker_taker_and_fee_inputs(self):
        maker, taker = inspect(fixture()), inspect(fixture("taker"))
        self.assertEqual((maker["allowed_tif"], taker["allowed_tif"]), (["GTC"], ["IOC", "FOK"]))
        self.assertEqual((maker["payout_profit_fee"], taker["payout_profit_fee"]), ("0.017", "0"))
        self.assertIsNone(inspect(fixture(fees={}))["payout_profit_fee"])
        for r in (maker, taker):
            self.assertEqual((r["environment"], r["reference_environment"]), ("FIXTURE", "TORONTO"))
            self.assertEqual((r["settlement_void_push"], r["authentic"]), ("UNRESOLVED", "NOT_RUN"))
            self.assertIsNone(r["request_size"])
            self.assertIsNone(r["chain_version"])
            self.assertEqual(r["observed_quote_count"], 0)
            self.assertNotIn("requestorId", r)

    def test_optionals_do_not_become_limit_or_identity(self):
        feed = {"marketHash": PARENT, "baseToken": TOKEN, "legs": LEGS,
                "requestorId": "not-a-wallet", "requestSize": "900719925474099300001",
                "chainVersion": "SXR"}
        bound = fixture(feed=feed)
        self.assertEqual(inspect(bound)["request_size"], "900719925474099300001")
        self.assertEqual(inspect(bound)["chain_version"], "SXR")
        self.assertNotEqual(bound.feed.pseudonym, ACCOUNT.account)
        with self.assertRaises(ValueError):
            fixture(feed={**feed, "legs": [{**LEGS[0], "bettingOutcomeOne": 1}]})
        with self.assertRaises(ValueError):
            fixture(channel="legacy_channel")

    def test_exact_bootstrap_scope_and_evidence_namespace(self):
        wrong_account = Account(QA, "other-account", "other-portfolio", "USDC")
        toronto_account = Account(TORONTO, "fixture-account", "fixture-portfolio", "USDC")
        for options in ({"profile": TORONTO}, {"reference_profile": QA}, {"chain_id": 4162},
                        {"account": toronto_account}, {"role": "bettor"}, {"scopes": frozenset()},
                        {"scopes": frozenset({"rfq_qa_taker"})}, {"fee_account": wrong_account},
                        {"fees": {"makerParlayPayoutFee": 0.05}}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                fixture(**options)
        with self.assertRaises(ValueError):
            replace(fixture(), parent=replace(fixture().parent, account=wrong_account))
        with self.assertRaises(ValueError):
            replace(fixture(), parent=replace(fixture().parent, chain_id=4162))

    def test_retains_expiry_and_rejects_stale_mismatch(self):
        bound = fixture()
        self.assertEqual(inspect(bound)["expires_at"], 110)
        with self.assertRaises(ValueError):
            inspect(bound, OTHER)
        for replaced in (replace(bound, clock=110), replace(bound, clock=99),
                         replace(bound, fresh_since=101),
                         replace(bound, parent=replace(bound.parent, parent=OTHER)),
                         replace(bound, parent=replace(bound.parent, token="0x" + "6" * 40)),
                         replace(bound, parent=replace(bound.parent, legs=bound.parent.legs[::-1]))):
            with self.subTest(replaced=replaced), self.assertRaises(ValueError):
                inspect(replaced)

    def test_mcp_wire_qa_only(self):
        async def run(role):
            root = Path(__file__).resolve().parents[1]
            params = StdioServerParameters(
                command=sys.executable, args=[str(Path(__file__).resolve()), "--fixture-server", role],
                env={"PYTHONPATH": str(root / "src"), "PATH": os.defpath},
            )
            async with stdio_client(params) as (rd, wr), ClientSession(rd, wr) as client:
                await client.initialize()
                tools = (await client.list_tools()).tools
                self.assertEqual([x.name for x in tools], ["sm_sx_rfq_qa_" + role])
                self.assertTrue(tools[0].annotations.read_only_hint)
                ok = await client.call_tool(tools[0].name, {"market_hash": PARENT})
                self.assertFalse(ok.is_error)
                self.assertEqual(ok.structured_content, inspect(fixture(role)))
                for tool, args in (
                    (tools[0].name, {"market_hash": PARENT, "allow_live": True}),
                    ("sm_sx_rfq_qa_" + ("taker" if role == "maker" else "maker"), {"market_hash": PARENT}),
                    ("sm_sx_rfq_bettor_create", {"market_hash": PARENT}),
                    (tools[0].name, {"market_hash": OTHER}),
                ):
                    denied = await client.call_tool(tool, args)
                    self.assertTrue(denied.is_error)
        for role in ("maker", "taker"):
            with self.subTest(role=role):
                asyncio.run(asyncio.wait_for(run(role), timeout=20))


async def serve_test_fixture(role):
    server = build_qa_server(fixture(role))
    async with stdio_server() as (rd, wr):
        await server.run(rd, wr, server.create_initialization_options())


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--fixture-server":
        asyncio.run(serve_test_fixture(sys.argv[2]))
    else:
        unittest.main()
